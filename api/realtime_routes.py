"""FastAPI real-time ingestion, dynamic forecasting, rolling metrics, and replay routes."""

from __future__ import annotations

import hmac
import json
import os
import threading
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query, Request, status

from api.v1_routes import (
    AuthContext,
    SESSION_COOKIE_NAME,
    VALID_API_KEY_SCOPES,
    enforce_endpoint_rate_limit,
    get_pg_session,
    require_auth,
    require_scope,
)

from db.realtime_pg import PostgresRealtimeStore
from db.session import get_database_url
from realtime.config import RealtimeConfig, load_config
from realtime.inference import InferenceError, generate_forecast_for_building, get_model_registry
from realtime.ingestion import IngestionError, ingest_csv_payload, ingest_readings_payload
from realtime.metrics import compute_rolling_metrics, compute_system_status
from realtime.recommendations import compute_dynamic_recommendations
from realtime.replay import ReplayController, ReplayError
from realtime.runtime_health import get_runtime_health
from realtime.schemas import (
    DynamicMode,
    DynamicRecommendationsResponse,
    ForecastHistoryResponse,
    ForecastPointOut,
    ForecastRunRequest,
    ForecastRunSummary,
    IngestResponse,
    LatestForecastResponse,
    ReadingOut,
    ReplayControlRequest,
    ReplayStatusResponse,
    RollingMetricsResponse,
    SystemStatusResponse,
)
from realtime.security import (
    enforce_request_size,
    require_content_type,
    sanitize_identifier,
    verify_api_key,
)
from realtime.storage import RealtimeStorage
from realtime.time_utils import (
    TimestampValidationError,
    UnsupportedDSTDayError,
    format_local,
    parse_utc_iso,
    resolve_timezone,
)

router = APIRouter()

_SERVICES_LOCK = threading.Lock()
_STORAGES: dict[str, RealtimeStorage | PostgresRealtimeStore] = {}
_REPLAY_CONTROLLERS: dict[str, ReplayController] = {}


def get_runtime_services() -> tuple[RealtimeConfig, RealtimeStorage | PostgresRealtimeStore, ReplayController]:
    """Resolve operational PostgreSQL store (default) or explicit SQLite test fixture override."""
    cfg = load_config()
    explicit_sqlite = (os.getenv("ENERGIX_DB_PATH") or "").strip()
    force_pg = (os.getenv("ENERGIX_REALTIME_BACKEND") or "").strip().lower() == "postgres"

    if explicit_sqlite and not force_pg:
        env_mode = (os.getenv("ENERGIX_ENV") or "development").strip().lower()
        if env_mode in {"production", "prod", "staging", "stage"}:
            raise RuntimeError("SQLite (ENERGIX_DB_PATH) is forbidden in staging and production; configure PostgreSQL.")
        key = f"sqlite::{cfg.db_path.resolve()}"
        with _SERVICES_LOCK:
            storage = _STORAGES.get(key)
            if storage is None:
                storage = RealtimeStorage(cfg.db_path)
                storage.initialize()
                _STORAGES[key] = storage
            replay = _REPLAY_CONTROLLERS.get(key)
            if replay is None:
                replay = ReplayController(storage, cfg)
                _REPLAY_CONTROLLERS[key] = replay
            else:
                replay.config = cfg
        return cfg, storage, replay

    db_url = get_database_url()
    key = f"pg::{db_url}"
    with _SERVICES_LOCK:
        storage = _STORAGES.get(key)
        if storage is None:
            pg_store = PostgresRealtimeStore(db_url)
            try:
                pg_store.initialize()
            except Exception as exc:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=f"PostgreSQL unavailable for realtime operations: {exc}",
                ) from exc
            storage = pg_store
            _STORAGES[key] = storage
        replay = _REPLAY_CONTROLLERS.get(key)
        if replay is None:
            replay = ReplayController(storage, cfg)  # type: ignore[arg-type]
            _REPLAY_CONTROLLERS[key] = replay
        else:
            replay.config = cfg
    return cfg, storage, replay


def shutdown_runtime_services() -> None:
    """Stop any background replay loops cleanly on application shutdown."""
    with _SERVICES_LOCK:
        for ctrl in _REPLAY_CONTROLLERS.values():
            ctrl.stop_background()


def _require_realtime_auth(
    request: Request,
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> AuthContext:
    """Authenticate realtime GET/POST callers via server X-API-Key (works in SQLite too) or PG JWT/cookie/org key."""
    cfg = load_config()
    if x_api_key and x_api_key.strip() and cfg.api_key and hmac.compare_digest(x_api_key.strip(), cfg.api_key):
        return AuthContext(
            actor_id="server_admin_key",
            org_id="org_default",
            role="admin",
            credential_type="server_api_key",
            scopes=sorted(VALID_API_KEY_SCOPES),
        )
    has_bearer = bool(authorization and authorization.strip().lower().startswith("bearer "))
    has_cookie = bool((request.cookies.get(SESSION_COOKIE_NAME) or "").strip())
    has_api_key = bool(x_api_key and x_api_key.strip())
    if has_bearer or has_cookie or has_api_key:
        pg_gen = get_pg_session()
        session = next(pg_gen)
        try:
            ctx = require_auth(
                request=request,
                authorization=authorization,
                x_api_key=x_api_key,
                session=session,
            )
            return ctx
        finally:
            try:
                next(pg_gen)
            except StopIteration:
                pass
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required for realtime telemetry routes.",
    )


def _validate_building(storage: RealtimeStorage, raw_building_id: str, ctx: AuthContext | None = None) -> dict[str, Any]:
    try:
        bid = sanitize_identifier(raw_building_id, "building_id")
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    building = storage.get_building(bid)
    if building is None or not building["enabled"]:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Building '{bid}' is not registered or is disabled.",
        )
    if ctx is not None:
        bld_org = str(building.get("organization_id") or "org_default")
        if bld_org != ctx.org_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Forbidden: building belongs to a different organization.",
            )
    return building


def _to_run_summary(row: dict[str, Any]) -> ForecastRunSummary:
    notes_txt = str(row.get("notes") or "")
    art_txt = str(row.get("model_artifact") or "")
    scope_label = (
        "universal model, not building-specific"
        if ("universal model, not building-specific" in notes_txt.lower() or "universal/" in art_txt or art_txt == "domain_median_baseline")
        else None
    )
    return ForecastRunSummary(
        run_id=row["run_id"],
        building_id=row["building_id"],
        mode=row["mode"],
        version=int(row["version"]),
        forecast_origin_utc=row["forecast_origin_utc"],
        forecast_origin_local=row["forecast_origin_local"],
        target_date_local=row["target_date_local"],
        generated_at_utc=row["generated_at_utc"],
        data_as_of_utc=row["data_as_of_utc"],
        model_artifact=row["model_artifact"],
        model_training_cutoff=row["model_training_cutoff"],
        input_fingerprint=row["input_fingerprint"],
        history_hours=int(row["history_hours"]),
        degraded=bool(row["degraded"]),
        status=row["status"],
        trigger=row["trigger"],
        notes=row["notes"],
        model_scope_label=scope_label,
    )


@router.post("/readings", response_model=IngestResponse, tags=["Ingestion"])
async def post_readings(
    request: Request,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> IngestResponse:
    """Ingest one or a batch of live hourly meter readings (authenticated)."""
    cfg, storage, _ = get_runtime_services()
    verify_api_key(x_api_key, cfg)
    require_content_type(request.headers.get("content-type"), ("application/json",))
    enforce_request_size(request.headers.get("content-length"), None, cfg)

    raw_bytes = await request.body()
    enforce_request_size(None, len(raw_bytes), cfg)
    try:
        payload = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid JSON payload: {exc}") from exc

    if isinstance(payload, dict) and "readings" in payload and isinstance(payload["readings"], list):
        rows = payload["readings"]
    elif isinstance(payload, list):
        rows = payload
    elif isinstance(payload, dict):
        rows = [payload]
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="JSON body must be a reading object, a list of readings, or {'readings': [...]}.",
        )

    try:
        result = ingest_readings_payload(storage, rows, cfg, mode="live")
    except IngestionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return IngestResponse(**result)


@router.post("/readings/csv", response_model=IngestResponse, tags=["Ingestion"])
async def post_readings_csv(
    request: Request,
    building_id: str | None = Query(default=None, description="Optional override building_id if omitted from CSV."),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> IngestResponse:
    """Ingest live hourly meter readings from UTF-8 CSV payload (authenticated)."""
    cfg, storage, _ = get_runtime_services()
    verify_api_key(x_api_key, cfg)
    require_content_type(request.headers.get("content-type"), ("text/csv", "application/csv", "text/plain"))
    enforce_request_size(request.headers.get("content-length"), None, cfg)

    raw_bytes = await request.body()
    enforce_request_size(None, len(raw_bytes), cfg)
    try:
        result = ingest_csv_payload(storage, raw_bytes, cfg, building_id_override=building_id)
    except IngestionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return IngestResponse(**result)


@router.get("/readings/latest", tags=["Readings"])
def get_latest_readings(
    building_id: str = Query(..., description="Registered building identifier."),
    mode: DynamicMode = Query("live", description="Operating mode: 'live' or 'replay'."),
    limit: int = Query(168, ge=1, le=2000),
    ctx: AuthContext = Depends(_require_realtime_auth),
) -> dict[str, Any]:
    """Return latest persisted readings for a building in live or replay mode."""
    require_scope(ctx, "read")
    _, storage, _ = get_runtime_services()
    building = _validate_building(storage, building_id, ctx)
    tz = resolve_timezone(str(building["timezone"]), mode=mode)
    rows = storage.get_readings_as_of(building_id=building["building_id"], mode=mode, limit=limit)
    out = [
        ReadingOut(
            building_id=r["building_id"],
            timestamp_utc=r["timestamp_utc"],
            timestamp_local=format_local(parse_utc_iso(r["timestamp_utc"]), tz),
            kwh=float(r["kwh"]),
            temp_c=None if r["temp_c"] is None else float(r["temp_c"]),
            received_at_utc=r["received_at_utc"],
            available_at_utc=r["available_at_utc"],
            mode=r["mode"],
            source=r["source"],
            quality_flag=r["quality_flag"],
            revision=int(r["revision"]),
        ).model_dump()
        for r in rows
    ]
    return {
        "mode": mode,
        "building_id": building["building_id"],
        "count": len(out),
        "latest_reading_utc": out[-1]["timestamp_utc"] if out else None,
        "readings": out,
    }


def _require_realtime_control_auth(
    request: Request,
    authorization: str | None,
    x_api_key: str | None,
    cfg: RealtimeConfig,
    *,
    scope: str = "ingest",
) -> AuthContext | None:
    """Authorize mutating realtime/replay controls via user session/JWT+role OR server X-API-Key."""
    has_user_cred = bool(
        (authorization and authorization.strip())
        or (request.cookies.get(SESSION_COOKIE_NAME) or "").strip()
        or (x_api_key and not (cfg.api_key and hmac.compare_digest(x_api_key.strip(), cfg.api_key)))
    )
    if has_user_cred:
        with next(get_pg_session()) as pg_sess:
            ctx = require_auth(request=request, authorization=authorization, x_api_key=x_api_key, session=pg_sess)
        require_scope(ctx, scope)
        return ctx
    verify_api_key(x_api_key, cfg)
    return None


@router.post("/forecast/run", tags=["Forecasting"])
def post_forecast_run(
    request: Request,
    body: ForecastRunRequest = Body(default_factory=ForecastRunRequest),
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> dict[str, Any]:
    """Trigger day-ahead forecast generation manually (JWT/session cookie or X-API-Key)."""
    cfg, storage, _ = get_runtime_services()
    ctx = _require_realtime_control_auth(request, authorization, x_api_key, cfg, scope="forecast")
    enforce_endpoint_rate_limit(
        request,
        bucket="forecast",
        env_var="ENERGIX_FORECAST_RATE_LIMIT_PER_MIN",
        default_limit=60,
        label="forecast requests",
    )

    origin_dt: datetime | None = None
    if body.origin:
        try:
            origin_dt = parse_utc_iso(body.origin)
        except TimestampValidationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if body.building_id:
        building = _validate_building(storage, body.building_id, ctx)
        targets = [building["building_id"]]
    else:
        targets = [
            b["building_id"]
            for b in storage.list_buildings(enabled_only=True)
            if b["model_applicable"] and (ctx is None or str(b.get("organization_id") or "org_default") == ctx.org_id)
        ]

    runs: list[dict[str, Any]] = []
    for bid in targets:
        try:
            res = generate_forecast_for_building(
                storage,
                building_id=bid,
                mode=body.mode,
                config=cfg,
                origin_utc=origin_dt,
                trigger="manual",
                force_new_version=True,
            )
            runs.append(
                {
                    "run": _to_run_summary(res["run"]).model_dump(),
                    "points_count": len(res["points"]),
                }
            )
        except (InferenceError,) as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
        except (TimestampValidationError, UnsupportedDSTDayError) as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc

    return {"mode": body.mode, "generated": len(runs), "runs": runs}


@router.get("/forecast/latest", response_model=LatestForecastResponse, tags=["Forecasting"])
def get_latest_forecast(
    building_id: str = Query(...),
    mode: DynamicMode = Query("live"),
    ctx: AuthContext = Depends(_require_realtime_auth),
) -> LatestForecastResponse:
    """Return latest generated day-ahead forecast run and matched actuals if available."""
    require_scope(ctx, "read")
    _, storage, _ = get_runtime_services()
    building = _validate_building(storage, building_id, ctx)
    latest = storage.get_latest_forecast(building_id=building["building_id"], mode=mode)
    if latest is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No {mode} forecast run has been generated yet for '{building['building_id']}'.",
        )
    run_row, pt_rows = latest
    return LatestForecastResponse(
        mode=mode,
        building_id=building["building_id"],
        run=_to_run_summary(run_row),
        points=[
            ForecastPointOut(
                timestamp_utc=p["target_timestamp_utc"],
                timestamp_local=p["target_timestamp_local"],
                actual_kwh=None if p["actual_kwh"] is None else float(p["actual_kwh"]),
                predicted_kwh=float(p["predicted_kwh"]),
                method=p["method"],
                clipped=bool(p["clipped"]),
            )
            for p in pt_rows
        ],
    )


@router.get("/forecast/history", response_model=ForecastHistoryResponse, tags=["Forecasting"])
def get_forecast_history(
    building_id: str = Query(...),
    mode: DynamicMode = Query("live"),
    limit: int = Query(50, ge=1, le=200),
    ctx: AuthContext = Depends(_require_realtime_auth),
) -> ForecastHistoryResponse:
    """Return versioned audit history of forecast runs for a building."""
    require_scope(ctx, "read")
    _, storage, _ = get_runtime_services()
    building = _validate_building(storage, building_id, ctx)
    rows = storage.list_forecast_history(building_id=building["building_id"], mode=mode, limit=limit)
    return ForecastHistoryResponse(
        mode=mode,
        building_id=building["building_id"],
        runs=[_to_run_summary(r) for r in rows],
    )


@router.get("/status", response_model=SystemStatusResponse, tags=["Status"])
def get_system_status(
    mode: DynamicMode = Query("live"),
    ctx: AuthContext = Depends(_require_realtime_auth),
) -> SystemStatusResponse:
    """Return operating mode, model availability, DB health, and per-building freshness state."""
    require_scope(ctx, "read")
    rt_health = get_runtime_health()
    try:
        cfg, storage, _ = get_runtime_services()
    except HTTPException as exc:
        if exc.status_code == status.HTTP_503_SERVICE_UNAVAILABLE:
            return SystemStatusResponse(
                mode=mode,
                system_time_utc=datetime.now().astimezone().isoformat(),
                simulated_time_utc=None,
                scheduler_enabled=False,
                scheduler_running=False,
                model_loaded=get_model_registry().model_loaded("deployment"),
                evaluation_model_loaded=get_model_registry().model_loaded("evaluation"),
                database_ok=False,
                degraded=True,
                overall_health="DATABASE_UNAVAILABLE",
                status_detail=rt_health.get("detail") or str(exc.detail),
                buildings=[],
            )
        raise
    status_dict = compute_system_status(storage, cfg, mode=mode, registry=get_model_registry())
    status_dict["scheduler_running"] = bool(rt_health.get("scheduler_running", False) and status_dict.get("database_ok", False))
    status_dict["degraded"] = bool(rt_health.get("degraded", False) or not status_dict.get("database_ok", True))
    status_dict["status_detail"] = rt_health.get("detail")
    status_dict["buildings"] = [
        b
        for b in status_dict.get("buildings", [])
        if str(
            (storage.get_building(b["building_id"]) or {}).get("organization_id") or "org_default"
        )
        == ctx.org_id
    ]
    return SystemStatusResponse(**status_dict)


@router.get("/metrics/rolling", response_model=RollingMetricsResponse, tags=["Evaluation"])
def get_rolling_metrics(
    mode: DynamicMode = Query("replay"),
    building_id: str | None = Query(None),
    ctx: AuthContext = Depends(_require_realtime_auth),
) -> RollingMetricsResponse:
    """Return rolling out-of-sample MAE, RMSE, MAPE, and weekly baseline comparison."""
    require_scope(ctx, "read")
    _, storage, _ = get_runtime_services()
    resolved_bid: str | None = None
    if building_id is not None and building_id.strip():
        resolved_bid = _validate_building(storage, building_id, ctx)["building_id"]
    payload = compute_rolling_metrics(storage, mode=mode, building_id=resolved_bid)
    return RollingMetricsResponse(**payload)


@router.get("/recommendations/latest", response_model=DynamicRecommendationsResponse, tags=["Recommendations"])
def get_latest_recommendations(
    building_id: str = Query(...),
    mode: DynamicMode = Query("live"),
    ctx: AuthContext = Depends(_require_realtime_auth),
) -> DynamicRecommendationsResponse:
    """Return dynamic energy recommendations computed from latest mode readings and forecasts."""
    require_scope(ctx, "read")
    cfg, storage, _ = get_runtime_services()
    building = _validate_building(storage, building_id, ctx)
    payload = compute_dynamic_recommendations(
        storage,
        building_id=building["building_id"],
        mode=mode,
        config=cfg,
    )
    return DynamicRecommendationsResponse(**payload)


# ------------------------------------------------------------------
# Simulation Replay Controls
# ------------------------------------------------------------------
@router.get("/replay/status", response_model=ReplayStatusResponse, tags=["Replay"])
def get_replay_status(ctx: AuthContext = Depends(_require_realtime_auth)) -> ReplayStatusResponse:
    require_scope(ctx, "read")
    _, _, replay = get_runtime_services()
    return ReplayStatusResponse(**replay.status())


@router.post("/replay/start", response_model=ReplayStatusResponse, tags=["Replay"])
def post_replay_start(
    request: Request,
    body: ReplayControlRequest = Body(default_factory=ReplayControlRequest),
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> ReplayStatusResponse:
    cfg, _, replay = get_runtime_services()
    _require_realtime_control_auth(request, authorization, x_api_key, cfg, scope="ingest")
    try:
        return ReplayStatusResponse(
            **replay.start(speed=body.speed, start_date=body.start_date, end_date=body.end_date)
        )
    except ReplayError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/replay/pause", response_model=ReplayStatusResponse, tags=["Replay"])
def post_replay_pause(
    request: Request,
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> ReplayStatusResponse:
    cfg, _, replay = get_runtime_services()
    _require_realtime_control_auth(request, authorization, x_api_key, cfg, scope="ingest")
    return ReplayStatusResponse(**replay.pause())


@router.post("/replay/resume", response_model=ReplayStatusResponse, tags=["Replay"])
def post_replay_resume(
    request: Request,
    body: ReplayControlRequest = Body(default_factory=ReplayControlRequest),
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> ReplayStatusResponse:
    cfg, _, replay = get_runtime_services()
    _require_realtime_control_auth(request, authorization, x_api_key, cfg, scope="ingest")
    try:
        return ReplayStatusResponse(**replay.resume(speed=body.speed))
    except ReplayError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/replay/step", response_model=ReplayStatusResponse, tags=["Replay"])
def post_replay_step(
    request: Request,
    body: ReplayControlRequest = Body(default_factory=ReplayControlRequest),
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> ReplayStatusResponse:
    cfg, _, replay = get_runtime_services()
    _require_realtime_control_auth(request, authorization, x_api_key, cfg, scope="ingest")
    try:
        return ReplayStatusResponse(
            **replay.step(
                steps=body.steps,
                start_date=body.start_date,
                end_date=body.end_date,
                speed=body.speed,
            )
        )
    except ReplayError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/replay/reset", response_model=ReplayStatusResponse, tags=["Replay"])
def post_replay_reset(
    request: Request,
    body: ReplayControlRequest = Body(default_factory=ReplayControlRequest),
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> ReplayStatusResponse:
    cfg, _, replay = get_runtime_services()
    _require_realtime_control_auth(request, authorization, x_api_key, cfg, scope="ingest")
    try:
        return ReplayStatusResponse(
            **replay.reset(start_date=body.start_date, end_date=body.end_date, speed=body.speed)
        )
    except ReplayError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
