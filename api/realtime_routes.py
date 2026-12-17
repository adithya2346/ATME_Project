"""FastAPI real-time ingestion, dynamic forecasting, rolling metrics, and replay routes."""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Body, Header, HTTPException, Query, Request, status

from db.realtime_pg import PostgresRealtimeStore
from db.session import get_database_url
from realtime.config import RealtimeConfig, load_config
from realtime.inference import InferenceError, generate_forecast_for_building, get_model_registry
from realtime.ingestion import IngestionError, ingest_csv_payload, ingest_readings_payload
from realtime.metrics import compute_rolling_metrics, compute_system_status
from realtime.recommendations import compute_dynamic_recommendations
from realtime.replay import ReplayController, ReplayError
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


def _validate_building(storage: RealtimeStorage, raw_building_id: str) -> dict[str, Any]:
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
    return building


def _to_run_summary(row: dict[str, Any]) -> ForecastRunSummary:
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
) -> dict[str, Any]:
    """Return latest persisted readings for a building in live or replay mode."""
    _, storage, _ = get_runtime_services()
    building = _validate_building(storage, building_id)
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


@router.post("/forecast/run", tags=["Forecasting"])
def post_forecast_run(
    body: ForecastRunRequest = Body(default_factory=ForecastRunRequest),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> dict[str, Any]:
    """Trigger day-ahead forecast generation manually (authenticated)."""
    cfg, storage, _ = get_runtime_services()
    verify_api_key(x_api_key, cfg)

    origin_dt: datetime | None = None
    if body.origin:
        try:
            origin_dt = parse_utc_iso(body.origin)
        except TimestampValidationError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if body.building_id:
        building = _validate_building(storage, body.building_id)
        targets = [building["building_id"]]
    else:
        targets = [
            b["building_id"]
            for b in storage.list_buildings(enabled_only=True)
            if b["model_applicable"]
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
) -> LatestForecastResponse:
    """Return latest generated day-ahead forecast run and matched actuals if available."""
    _, storage, _ = get_runtime_services()
    building = _validate_building(storage, building_id)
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
) -> ForecastHistoryResponse:
    """Return versioned audit history of forecast runs for a building."""
    _, storage, _ = get_runtime_services()
    building = _validate_building(storage, building_id)
    rows = storage.list_forecast_history(building_id=building["building_id"], mode=mode, limit=limit)
    return ForecastHistoryResponse(
        mode=mode,
        building_id=building["building_id"],
        runs=[_to_run_summary(r) for r in rows],
    )


@router.get("/status", response_model=SystemStatusResponse, tags=["Status"])
def get_system_status(mode: DynamicMode = Query("live")) -> SystemStatusResponse:
    """Return operating mode, model availability, DB health, and per-building freshness state."""
    cfg, storage, _ = get_runtime_services()
    status_dict = compute_system_status(storage, cfg, mode=mode, registry=get_model_registry())
    return SystemStatusResponse(**status_dict)


@router.get("/metrics/rolling", response_model=RollingMetricsResponse, tags=["Evaluation"])
def get_rolling_metrics(
    mode: DynamicMode = Query("replay"),
    building_id: str | None = Query(None),
) -> RollingMetricsResponse:
    """Return rolling out-of-sample MAE, RMSE, MAPE, and weekly baseline comparison."""
    _, storage, _ = get_runtime_services()
    resolved_bid: str | None = None
    if building_id is not None and building_id.strip():
        resolved_bid = _validate_building(storage, building_id)["building_id"]
    payload = compute_rolling_metrics(storage, mode=mode, building_id=resolved_bid)
    return RollingMetricsResponse(**payload)


@router.get("/recommendations/latest", response_model=DynamicRecommendationsResponse, tags=["Recommendations"])
def get_latest_recommendations(
    building_id: str = Query(...),
    mode: DynamicMode = Query("live"),
) -> DynamicRecommendationsResponse:
    """Return dynamic energy recommendations computed from latest mode readings and forecasts."""
    cfg, storage, _ = get_runtime_services()
    building = _validate_building(storage, building_id)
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
def get_replay_status() -> ReplayStatusResponse:
    _, _, replay = get_runtime_services()
    return ReplayStatusResponse(**replay.status())


@router.post("/replay/start", response_model=ReplayStatusResponse, tags=["Replay"])
def post_replay_start(
    body: ReplayControlRequest = Body(default_factory=ReplayControlRequest),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> ReplayStatusResponse:
    cfg, _, replay = get_runtime_services()
    verify_api_key(x_api_key, cfg)
    try:
        return ReplayStatusResponse(
            **replay.start(speed=body.speed, start_date=body.start_date, end_date=body.end_date)
        )
    except ReplayError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/replay/pause", response_model=ReplayStatusResponse, tags=["Replay"])
def post_replay_pause(x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> ReplayStatusResponse:
    cfg, _, replay = get_runtime_services()
    verify_api_key(x_api_key, cfg)
    return ReplayStatusResponse(**replay.pause())


@router.post("/replay/resume", response_model=ReplayStatusResponse, tags=["Replay"])
def post_replay_resume(
    body: ReplayControlRequest = Body(default_factory=ReplayControlRequest),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> ReplayStatusResponse:
    cfg, _, replay = get_runtime_services()
    verify_api_key(x_api_key, cfg)
    try:
        return ReplayStatusResponse(**replay.resume(speed=body.speed))
    except ReplayError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/replay/step", response_model=ReplayStatusResponse, tags=["Replay"])
def post_replay_step(
    body: ReplayControlRequest = Body(default_factory=ReplayControlRequest),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> ReplayStatusResponse:
    cfg, _, replay = get_runtime_services()
    verify_api_key(x_api_key, cfg)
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
    body: ReplayControlRequest = Body(default_factory=ReplayControlRequest),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> ReplayStatusResponse:
    cfg, _, replay = get_runtime_services()
    verify_api_key(x_api_key, cfg)
    try:
        return ReplayStatusResponse(
            **replay.reset(start_date=body.start_date, end_date=body.end_date, speed=body.speed)
        )
    except ReplayError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
