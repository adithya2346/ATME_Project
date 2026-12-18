"""FastAPI application entrypoint for ENERGIX AI (API + Recommendations)."""

import hashlib
import json
import logging
import math
import os
import re
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, TypeVar

import pandas as pd
from fastapi import FastAPI, HTTPException, Query, Request, Response, status
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from api.realtime_routes import (
    get_runtime_services,
    router as realtime_router,
    shutdown_runtime_services,
)
from api.v1_routes import get_pg_session_factory, v1_router
from api.nilm_routes import nilm_router
from api.location_routes import location_router
from api.virtual_meter_routes import virtual_meter_router
from api.energy_routes import energy_router
from db.repository import recover_stale_background_jobs
from realtime.runtime_health import set_runtime_health
from realtime.scheduler import DayAheadScheduler
from recommend import config as recommend_config
from recommend.engine import RecommendationDataError, generate_recommendations

logger = logging.getLogger(__name__)

FORECAST_CSV_PATH: Path = Path("data/forecast.csv")
CLEAN_CSV_PATH: Path = Path("data/clean.csv")
REQUIRED_FORECAST_COLUMNS = {"timestamp", "building_id", "actual_kwh", "predicted_kwh"}
METRICS_JSON_PATH: Path = Path("data/metrics.json")
SOURCE_JSON_PATH: Path = Path("data/source.json")
REQUIRED_METRICS_FIELDS = ("mape", "baseline_mape")
DEFAULT_CORS_ORIGINS: list[str] = [
    "http://localhost:8501",
    "http://127.0.0.1:8501",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]
_T = TypeVar("_T")


class RootStatusResponse(BaseModel):
    """Response schema for the root health/status endpoint."""

    project: str = Field(..., json_schema_extra={"example": "ENERGIX AI"})
    role: str = Field(..., json_schema_extra={"example": "API + Recommendations"})
    status: str = Field(..., json_schema_extra={"example": "running"})


class BuildingsResponse(BaseModel):
    """Response schema for the buildings listing endpoint."""

    buildings: list[str] = Field(
        ...,
        description="List of available building identifiers.",
        json_schema_extra={
            "example": ["Hog_education_Casandra", "Hog_education_Donnie", "Hog_education_Jewel"]
        },
    )
    data_source: str = Field(
        ...,
        description="Label indicating whether the returned data is real, synthetic, or sample.",
        json_schema_extra={"example": "real"},
    )


class ForecastPoint(BaseModel):
    """Response schema for a single energy forecast time-series point."""

    timestamp: str = Field(..., json_schema_extra={"example": "2018-01-01T00:00:00"})
    actual_kwh: float | None = Field(
        None,
        description="Measured energy consumption in kWh; null for future timestamps.",
        json_schema_extra={"example": None},
    )
    predicted_kwh: float = Field(
        ...,
        description="Forecasted energy consumption in kWh.",
        json_schema_extra={"example": 720.76},
    )


class MetricsResponse(BaseModel):
    """Response schema for Member 1 forecasting model evaluation metrics.

    Both ``mape`` and ``baseline_mape`` are percentages (not fractions) produced by
    Member 1's evaluation pipeline and are never fabricated by the API.
    """

    mape: float = Field(
        ...,
        ge=0.0,
        description=(
            "Primary forecasting pipeline Mean Absolute Percentage Error (MAPE) "
            "expressed as a percentage (e.g., 9.67 means 9.67%)."
        ),
        json_schema_extra={"example": 9.6728},
    )
    baseline_mape: float = Field(
        ...,
        ge=0.0,
        description=(
            "Weekly seasonal baseline Mean Absolute Percentage Error (MAPE) "
            "expressed as a percentage (e.g., 11.89 means 11.89%)."
        ),
        json_schema_extra={"example": 11.8868},
    )


class RecommendationItem(BaseModel):
    """Response schema for an individual energy optimization recommendation."""

    title: str = Field(..., json_schema_extra={"example": "Reduce Night-Time Base Load"})
    reason: str = Field(
        ..., json_schema_extra={"example": "Average night-time consumption exceeds baseline."}
    )
    saving_kwh: float = Field(..., ge=0.0, json_schema_extra={"example": 10.0})
    saving_inr: float = Field(..., ge=0.0, json_schema_extra={"example": 80.0})


class BuildingSummary(BaseModel):
    """Future 24-hour forecast summary derived from the authoritative forecast_origin."""

    forecast_date: str = Field(..., json_schema_extra={"example": "2018-01-01"})
    building_id: str = Field(..., json_schema_extra={"example": "Hog_education_Casandra"})
    daily_predicted_kwh: float = Field(..., ge=0.0, json_schema_extra={"example": 17531.1})
    peak_hourly_kwh: float = Field(..., ge=0.0, json_schema_extra={"example": 762.43})
    peak_timestamp: str = Field(..., json_schema_extra={"example": "2018-01-01T14:00:00"})
    average_hourly_kwh: float = Field(..., ge=0.0, json_schema_extra={"example": 730.46})
    data_source: str = Field(..., json_schema_extra={"example": "real"})


class ErrorResponse(BaseModel):
    """Standard error response schema."""

    detail: str


def _configured_cors_origins() -> list[str]:
    raw = os.getenv("ENERGIX_ALLOWED_ORIGINS") or os.getenv("ENERGIX_CORS_ORIGINS", "")
    if raw.strip():
        origins = [item.strip() for item in raw.split(",") if item.strip() and item.strip() != "*"]
        if origins:
            return origins
    return list(DEFAULT_CORS_ORIGINS)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Initialize operational PostgreSQL storage (or isolated SQLite fixture) & manage scheduler/replay."""
    scheduler: DayAheadScheduler | None = None
    env_mode = (os.getenv("ENERGIX_ENV") or "development").strip().lower()
    strict_env = env_mode in {"production", "prod", "staging", "stage"}
    try:
        cfg, storage, _ = get_runtime_services()
        scheduler = DayAheadScheduler(storage, cfg)  # type: ignore[arg-type]
        scheduler.start()
        set_runtime_health(
            database_reachable=True,
            scheduler_running=bool(cfg.scheduler_enabled),
            degraded=False,
            detail=None,
        )
        try:
            pg_factory = get_pg_session_factory()
            s_rec = pg_factory()
            try:
                recovered = recover_stale_background_jobs(
                    s_rec,
                    max_age_minutes=0,
                    job_types=("energy_analysis",),
                    terminal_status="failed",
                )
                s_rec.commit()
                if recovered:
                    logger.warning(
                        "Marked %d interrupted energy_analysis background job(s) failed on startup.",
                        recovered,
                    )
            finally:
                s_rec.close()
        except Exception as rec_exc:
            logger.warning("Startup recovery check for energy_analysis jobs skipped: %s", rec_exc)
    except Exception as exc:
        if strict_env:
            set_runtime_health(
                database_reachable=False,
                scheduler_running=False,
                degraded=True,
                detail="PostgreSQL/scheduler startup failed in strict mode.",
            )
            logger.error("Fatal startup failure in %s mode (PostgreSQL/scheduler required): %s", env_mode, exc)
            raise
        set_runtime_health(
            database_reachable=False,
            scheduler_running=False,
            degraded=True,
            detail="PostgreSQL unavailable at startup; scheduler disabled.",
        )
        logger.warning("Realtime operational storage initialization skipped/degraded at startup (scheduler off): %s", exc)

    prewarm = strict_env or (os.getenv("ENERGIX_PREWARM_MODELS", "").strip().lower() in {"1", "true", "yes"})
    if prewarm and not os.getenv("PYTEST_CURRENT_TEST"):
        try:
            from nilm.models import load_deployed_cnn
            from universal.virtual_meter import get_cached_forecaster

            fc_cached = get_cached_forecaster()
            fc_cached._get_xgb_model()
            fc_cached._get_coldstart_booster()
            load_deployed_cnn()
            logger.info("Pre-warmed Forecasting (XGBoost/LightGBM) and NILM (PyTorch) models at startup.")
        except Exception as warm_exc:
            logger.warning("Startup model pre-warm skipped: %s", warm_exc)

    try:
        yield
    finally:
        if scheduler is not None:
            scheduler.stop()
        shutdown_runtime_services()


app = FastAPI(
    title="ENERGIX AI API",
    description="AI-Based Energy Consumption Forecasting and Optimization Platform (API + Recommendations).",
    version="0.2.0",
    lifespan=lifespan,
)

# Restrict CORS to explicit origin allowlist & headers (required when allow_credentials=True).
app.add_middleware(
    CORSMiddleware,
    allow_origins=_configured_cors_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-API-Key", "X-CSRF-Token", "X-Auth-Transport"],
)

app.include_router(realtime_router)
app.include_router(v1_router)
app.include_router(nilm_router)
app.include_router(location_router)
app.include_router(energy_router)
app.include_router(virtual_meter_router)


def _json_safe(value: Any) -> Any:
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _sanitize_location_errors(errors: Any) -> Any:
    """Strip raw input payloads and sensitive values from /api/v1/location validation errors."""
    if not isinstance(errors, list):
        return _json_safe(errors)
    cleaned: list[dict[str, Any]] = []
    for item in errors:
        if not isinstance(item, dict):
            cleaned.append({"msg": "Invalid request payload."})
            continue
        entry = {
            "type": item.get("type"),
            "loc": item.get("loc"),
            "msg": item.get("msg"),
        }
        cleaned.append(_json_safe(entry))
    return cleaned


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Preserve default FastAPI 422 contract globally while redacting sensitive location inputs and handling non-finite floats."""
    if request.url.path.startswith("/api/v1/location"):
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"detail": _sanitize_location_errors(exc.errors())},
        )
    try:
        return await request_validation_exception_handler(request, exc)
    except (ValueError, TypeError):
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"detail": _json_safe(exc.errors())},
        )


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    """Handle FastAPI HTTP exceptions with a consistent JSON structure."""
    return JSONResponse(
        status_code=exc.status_code,
        content=ErrorResponse(detail=str(exc.detail)).model_dump(),
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Catch-all handler for unexpected server errors."""
    logger.exception("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=ErrorResponse(detail="Internal server error.").model_dump(),
    )


@app.get(
    "/",
    response_model=RootStatusResponse,
    summary="Service status",
    tags=["Status"],
)
def read_root() -> RootStatusResponse:
    """Return basic service metadata and running status for ENERGIX AI."""
    return RootStatusResponse(
        project="ENERGIX AI",
        role="API + Recommendations",
        status="running",
    )


def _require_verified_source(
    source_path: Path,
    artifacts: dict[str, Path] | None = None,
) -> dict[str, Any] | None:
    """Validate source.json status, metrics_verified flag, and artifact SHA-256 digests."""
    if not source_path.exists():
        return None
    try:
        payload = json.loads(source_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Invalid source metadata '{source_path}': {exc}",
        ) from exc
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Source metadata '{source_path}' must be a JSON object.",
        )

    mode = str(payload.get("mode", "")).strip()
    if mode not in {"real", "synthetic"}:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Source metadata '{source_path}' has invalid mode '{mode}'.",
        )

    training_status = str(payload.get("training_status", "")).strip()
    metrics_verified = payload.get("metrics_verified") is True
    if training_status != "completed" or not metrics_verified:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Model outputs are not verified for serving "
                f"(training_status={training_status or 'unknown'}, metrics_verified={metrics_verified})."
            ),
        )

    checksums = payload.get("output_sha256")
    if artifacts and isinstance(checksums, dict):
        for name, artifact_path in artifacts.items():
            expected_sha = checksums.get(name)
            if not expected_sha:
                continue
            if not artifact_path.exists():
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=f"Verified artifact '{artifact_path}' is missing.",
                )
            raw_bytes = artifact_path.read_bytes()
            actual_sha = hashlib.sha256(raw_bytes).hexdigest()
            crlf_sha = hashlib.sha256(
                raw_bytes.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
            ).hexdigest()
            if actual_sha != expected_sha and crlf_sha != expected_sha:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=f"Checksum mismatch for '{artifact_path.name}'; data may be corrupted or out of sync.",
                )
    return payload


def _read_with_consistent_run_id(
    source_path: Path,
    artifacts: dict[str, Path],
    reader: Callable[[], _T],
) -> tuple[dict[str, Any] | None, _T]:
    """Read artifacts while verifying source.json status, checksums, and stable run_id."""
    for _ in range(2):
        before = _require_verified_source(source_path, artifacts)
        data = reader()
        if before is None or not before.get("run_id"):
            return before, data
        after = _require_verified_source(source_path, None)
        if after is not None and after.get("run_id") == before.get("run_id"):
            return before, data
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Pipeline outputs changed concurrently during read; please retry.",
    )


def _any_live_artifact_exists(include_metrics: bool = True) -> bool:
    paths = [SOURCE_JSON_PATH, FORECAST_CSV_PATH, recommend_config.CLEAN_CSV_PATH, CLEAN_CSV_PATH]
    if include_metrics:
        paths.append(METRICS_JSON_PATH)
    return any(p.exists() for p in paths)


def get_buildings_handler_guard() -> None:
    if not SOURCE_JSON_PATH.exists() and _any_live_artifact_exists(include_metrics=False):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Source metadata 'data/source.json' is missing while dataset artifacts exist.",
        )


def _load_buildings_from_csvs(clean_path: Path, forecast_path: Path) -> list[str]:
    """Collect sorted unique building IDs from available Member 1 CSV files."""
    building_ids: set[str] = set()
    for csv_path in (clean_path, forecast_path):
        if not csv_path.exists():
            continue
        try:
            df = pd.read_csv(csv_path, usecols=["building_id"])
        except (OSError, ValueError, pd.errors.EmptyDataError, pd.errors.ParserError) as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to read buildings from '{csv_path}': {exc}",
            ) from exc
        building_ids.update(
            b for b in df["building_id"].astype(str).str.strip() if b and b.lower() != "nan"
        )
    return sorted(building_ids)


@app.get(
    "/buildings",
    response_model=BuildingsResponse,
    summary="List available buildings",
    tags=["Buildings"],
    responses={
        404: {"model": ErrorResponse, "description": "No buildings found"},
        500: {"model": ErrorResponse, "description": "Corrupted or missing verified source data"},
        503: {"model": ErrorResponse, "description": "Model outputs unverified or updating"},
    },
)
def get_buildings(response: Response) -> BuildingsResponse:
    """Return verified building IDs from dataset artifacts; never falls back to fake sample data."""
    get_buildings_handler_guard()
    clean_path = recommend_config.CLEAN_CSV_PATH
    forecast_path = FORECAST_CSV_PATH

    if SOURCE_JSON_PATH.exists():
        def _read_buildings_from_source_or_csvs() -> list[str]:
            payload = json.loads(SOURCE_JSON_PATH.read_text(encoding="utf-8"))
            if "building_ids" in payload:
                ids = payload.get("building_ids")
                if not isinstance(ids, list) or not all(isinstance(b, str) and b.strip() for b in ids):
                    raise HTTPException(
                        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                        detail="source.json 'building_ids' must be a non-empty list of strings.",
                    )
                return [b.strip() for b in ids]
            if clean_path.exists() or forecast_path.exists():
                return _load_buildings_from_csvs(clean_path, forecast_path)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Verified CSVs and 'building_ids' are missing while source metadata exists.",
            )

        source, buildings = _read_with_consistent_run_id(
            SOURCE_JSON_PATH,
            {},
            _read_buildings_from_source_or_csvs,
        )
        if not buildings:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No buildings available.")
        mode = str((source or {}).get("mode", "real")).strip() or "real"
        response.headers["X-Data-Mode"] = mode
        response.headers["X-Metrics-Verified"] = "true"
        return BuildingsResponse(buildings=buildings, data_source=mode)

    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="Verified dataset metadata 'data/source.json' is missing; sample fallback is disabled.",
    )


def _load_forecast_dataframe(csv_path: Path) -> pd.DataFrame:
    """Read and validate forecast CSV data from disk."""
    try:
        df = pd.read_csv(csv_path)
    except pd.errors.EmptyDataError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Forecast CSV '{csv_path}' is empty.",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to parse forecast CSV '{csv_path}': {exc}",
        ) from exc

    missing_cols = sorted(REQUIRED_FORECAST_COLUMNS - set(df.columns))
    if missing_cols:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Forecast CSV is missing required columns: {', '.join(missing_cols)}",
        )

    return df


def _parse_forecast_rows(df: pd.DataFrame, building_id: str) -> list[ForecastPoint]:
    """Filter forecast DataFrame by building_id, validate numerics, and convert to ForecastPoint list."""
    filtered = df[df["building_id"].astype(str).str.strip() == building_id].copy()
    if filtered.empty:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Building '{building_id}' not found in forecast data.",
        )

    if filtered["timestamp"].isna().any() or (filtered["timestamp"].astype(str).str.strip() == "").any():
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Forecast CSV contains empty or invalid timestamp values.",
        )
    try:
        pd.to_datetime(filtered["timestamp"], errors="raise")
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Forecast CSV contains unparseable timestamp values.",
        ) from exc

    try:
        predicted_series = pd.to_numeric(filtered["predicted_kwh"], errors="raise")
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Forecast CSV contains non-numeric 'predicted_kwh' values.",
        ) from exc

    if predicted_series.isna().any() or not predicted_series.map(math.isfinite).all():
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Forecast CSV contains missing or non-finite 'predicted_kwh' values.",
        )

    # Validate actual_kwh: allow nulls (future records), reject non-numeric or non-finite strings.
    actual_raw = filtered["actual_kwh"]
    try:
        actual_series = pd.to_numeric(actual_raw, errors="raise")
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Forecast CSV contains non-numeric 'actual_kwh' values.",
        ) from exc

    non_null_actuals = actual_series.dropna()
    if not non_null_actuals.empty and not non_null_actuals.map(math.isfinite).all():
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Forecast CSV contains non-finite 'actual_kwh' values.",
        )

    points: list[ForecastPoint] = []
    for ts, actual_val, pred_val in zip(
        filtered["timestamp"].astype(str).str.strip(),
        actual_series,
        predicted_series,
    ):
        points.append(
            ForecastPoint(
                timestamp=ts,
                actual_kwh=None if pd.isna(actual_val) else float(actual_val),
                predicted_kwh=float(pred_val),
            )
        )
    return points


@app.get(
    "/forecast",
    response_model=list[ForecastPoint],
    summary="Get energy forecast for a building",
    tags=["Forecast"],
    responses={
        404: {"model": ErrorResponse, "description": "Building ID not found"},
        500: {"model": ErrorResponse, "description": "Malformed forecast CSV data"},
    },
)
def get_forecast(
    response: Response,
    building_id: str = Query(
        ...,
        min_length=1,
        description="Building identifier (e.g., Hog_education_Casandra).",
        examples=["Hog_education_Casandra"],
    ),
) -> list[ForecastPoint]:
    """Return actual and predicted energy consumption for the requested building.

    Reads strictly from verified ``data/forecast.csv`` and fails closed when unavailable.
    """
    normalized_id = building_id.strip()
    if not normalized_id or not BUILDING_ID_PATTERN.fullmatch(normalized_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid 'building_id'. Use alphanumeric characters, '_' or '-'.",
        )

    if FORECAST_CSV_PATH.exists():
        if not SOURCE_JSON_PATH.exists():
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Source metadata 'data/source.json' is missing while forecast.csv exists.",
            )
        source, points = _read_with_consistent_run_id(
            SOURCE_JSON_PATH,
            {"forecast.csv": FORECAST_CSV_PATH},
            lambda: _parse_forecast_rows(_load_forecast_dataframe(FORECAST_CSV_PATH), normalized_id),
        )
        response.headers["X-Data-Mode"] = str((source or {}).get("mode", "real")).strip() or "real"
        response.headers["X-Metrics-Verified"] = "true"
        return points

    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail=f"Verified forecast data '{FORECAST_CSV_PATH}' is missing; fake sample fallback is removed.",
    )


def _validate_metric_value(payload: dict[str, Any], field_name: str) -> float:
    """Validate that a metric field exists and is a finite, non-negative number."""
    if field_name not in payload:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Metrics JSON is missing required field: '{field_name}'.",
        )

    value = payload[field_name]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Metric '{field_name}' must be a numeric value.",
        )

    numeric_value = float(value)
    if not math.isfinite(numeric_value):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Metric '{field_name}' must be a finite number.",
        )

    if numeric_value < 0.0:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Metric '{field_name}' must be non-negative.",
        )

    return numeric_value


def _load_metrics_json(json_path: Path) -> MetricsResponse:
    """Read and validate model performance metrics from a JSON file."""
    try:
        raw_text = json_path.read_text(encoding="utf-8")
        payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Malformed metrics JSON in '{json_path}': {exc}",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to read metrics JSON '{json_path}': {exc}",
        ) from exc

    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Metrics JSON must be a JSON object.",
        )

    mape = _validate_metric_value(payload, "mape")
    baseline_mape = _validate_metric_value(payload, "baseline_mape")
    return MetricsResponse(mape=mape, baseline_mape=baseline_mape)


@app.get(
    "/metrics",
    response_model=MetricsResponse,
    summary="Get model performance metrics",
    tags=["Metrics"],
    responses={
        404: {"model": ErrorResponse, "description": "Metrics file not found"},
        500: {"model": ErrorResponse, "description": "Malformed or invalid metrics JSON"},
    },
)
def get_metrics(response: Response) -> MetricsResponse:
    """Return Member 1's forecasting model evaluation metrics.

    - ``mape``: Primary forecasting pipeline's Mean Absolute Percentage Error
      (MAPE), expressed as a percentage (not a fraction).
    - ``baseline_mape``: Weekly seasonal baseline's MAPE, expressed as a
      percentage (not a fraction).

    Verification metadata from ``data/source.json`` (``metrics_verified``,
    ``mode``, and ``training_status``) is surfaced in the ``X-Metrics-Verified``,
    ``X-Data-Mode``, and ``X-Training-Status`` response headers without altering
    the two-key JSON response contract.
    """
    if not METRICS_JSON_PATH.exists():
        if SOURCE_JSON_PATH.exists():
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Metrics JSON '{METRICS_JSON_PATH}' is missing while source metadata exists.",
            )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                f"Model metrics file '{METRICS_JSON_PATH}' is unavailable. "
                "Evaluation metrics have not been generated yet."
            ),
        )

    if not SOURCE_JSON_PATH.exists():
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Source metadata 'data/source.json' is missing; cannot verify metrics.",
        )

    source, metrics = _read_with_consistent_run_id(
        SOURCE_JSON_PATH,
        {"metrics.json": METRICS_JSON_PATH},
        lambda: _load_metrics_json(METRICS_JSON_PATH),
    )
    response.headers["X-Metrics-Verified"] = "true"
    response.headers["X-Data-Mode"] = str((source or {}).get("mode", "real")).strip() or "real"
    response.headers["X-Training-Status"] = str((source or {}).get("training_status", "completed")).strip() or "completed"
    return metrics


BUILDING_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")


def _building_exists_in_sources(
    building_id: str,
    clean_path: Path,
    forecast_path: Path,
) -> bool:
    """Check whether building_id exists in available CSV inputs."""
    if not clean_path.exists() and not forecast_path.exists():
        return False

    for csv_path in (clean_path, forecast_path):
        if not csv_path.exists():
            continue
        try:
            df = pd.read_csv(csv_path, usecols=["building_id"])
        except (OSError, ValueError, pd.errors.EmptyDataError, pd.errors.ParserError) as exc:
            raise RecommendationDataError(
                f"Failed to read building list from '{csv_path}': {exc}"
            ) from exc
        if building_id in set(df["building_id"].astype(str).str.strip()):
            return True

    return False


@app.get(
    "/recommendations",
    response_model=list[RecommendationItem],
    summary="Get energy optimization recommendations for a building",
    tags=["Recommendations"],
    responses={
        400: {"model": ErrorResponse, "description": "Invalid building_id"},
        404: {"model": ErrorResponse, "description": "Building not found"},
        500: {"model": ErrorResponse, "description": "Malformed or unreadable input data"},
    },
)
def get_recommendations(
    response: Response,
    building_id: str = Query(
        ...,
        description="Building identifier (e.g., Hog_education_Casandra).",
        examples=["Hog_education_Casandra"],
    ),
) -> list[RecommendationItem]:
    """Return explainable energy optimization recommendations for a building."""
    normalized_id = building_id.strip()
    if not normalized_id or not BUILDING_ID_PATTERN.fullmatch(normalized_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid 'building_id'. Use alphanumeric characters, '_' or '-'.",
        )

    clean_path = recommend_config.CLEAN_CSV_PATH
    forecast_path = recommend_config.FORECAST_CSV_PATH
    if clean_path == CLEAN_CSV_PATH and forecast_path == FORECAST_CSV_PATH:
        source_path = SOURCE_JSON_PATH
    else:
        source_path = (
            clean_path.parent / "source.json"
            if (clean_path.parent / "source.json").exists()
            else forecast_path.parent / "source.json"
        )

    def _compute_recommendations() -> list[dict[str, Any]]:
        exists = _building_exists_in_sources(normalized_id, clean_path, forecast_path)
        if not exists:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Building '{normalized_id}' not found.",
            )
        return generate_recommendations(
            building_id=normalized_id,
            clean_csv_path=clean_path,
            forecast_csv_path=forecast_path,
        )

    try:
        if source_path.exists():
            if not clean_path.exists() and not forecast_path.exists():
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Verified CSV inputs are missing while source metadata exists.",
                )
            source, raw_recs = _read_with_consistent_run_id(
                source_path,
                {"clean.csv": clean_path, "forecast.csv": forecast_path},
                _compute_recommendations,
            )
            response.headers["X-Data-Mode"] = str((source or {}).get("mode", "real")).strip() or "real"
            response.headers["X-Metrics-Verified"] = "true"
        else:
            if clean_path == CLEAN_CSV_PATH and forecast_path == FORECAST_CSV_PATH:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Verified source metadata 'data/source.json' is missing; sample mode is disabled.",
                )
            elif not clean_path.exists() and not forecast_path.exists():
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Recommendation CSV inputs are missing.",
                )
            raw_recs = _compute_recommendations()
            response.headers["X-Data-Mode"] = "custom"
    except HTTPException:
        raise
    except RecommendationDataError as exc:
        logger.warning("Recommendation data error for '%s': %s", normalized_id, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc

    return [RecommendationItem(**rec) for rec in raw_recs]


@app.get(
    "/summary",
    response_model=list[BuildingSummary],
    summary="Get 24-hour future forecast summary from authoritative forecast_origin",
    tags=["Forecast"],
    responses={
        400: {"model": ErrorResponse, "description": "Invalid building_id"},
        404: {"model": ErrorResponse, "description": "Building not found"},
        500: {"model": ErrorResponse, "description": "Corrupted or missing forecast/source data"},
        503: {"model": ErrorResponse, "description": "Model outputs unverified or updating"},
    },
)
def get_summary(
    response: Response,
    building_id: str | None = Query(
        default=None,
        description="Optional building identifier to filter the summary.",
        examples=["Hog_education_Casandra"],
    ),
) -> list[BuildingSummary]:
    """Summarize the authoritative future 24-hour forecast window per building."""
    normalized_id: str | None = None
    if building_id is not None:
        normalized_id = building_id.strip()
        if not normalized_id or not BUILDING_ID_PATTERN.fullmatch(normalized_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid 'building_id'. Use alphanumeric characters, '_' or '-'.",
            )

    if not SOURCE_JSON_PATH.exists() or not FORECAST_CSV_PATH.exists():
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Verified source.json and forecast.csv are required for /summary.",
        )

    def _build_summaries() -> tuple[str, list[BuildingSummary]]:
        src = json.loads(SOURCE_JSON_PATH.read_text(encoding="utf-8"))
        raw_origin = src.get("forecast_origin")
        origin = pd.to_datetime(raw_origin, errors="coerce") if raw_origin else pd.NaT
        if pd.isna(origin):
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="source.json is missing a valid 'forecast_origin'.",
            )
        mode = str(src.get("mode", "real")).strip() or "real"
        df = _load_forecast_dataframe(FORECAST_CSV_PATH)
        df = df.copy()
        df["building_id"] = df["building_id"].astype(str).str.strip()
        try:
            df["_ts"] = pd.to_datetime(df["timestamp"], errors="raise")
            df["_pred"] = pd.to_numeric(df["predicted_kwh"], errors="raise")
        except (ValueError, TypeError) as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Invalid timestamp or predicted_kwh in forecast CSV: {exc}",
            ) from exc
        if df["_pred"].isna().any() or not df["_pred"].map(math.isfinite).all():
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Forecast CSV contains missing or non-finite predicted_kwh values.",
            )

        if normalized_id is not None:
            if normalized_id not in set(df["building_id"]):
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Building '{normalized_id}' not found in forecast data.",
                )
            target_buildings = [normalized_id]
        else:
            target_buildings = sorted(df["building_id"].unique().tolist())

        summaries: list[BuildingSummary] = []
        for bld in target_buildings:
            future = df[(df["building_id"] == bld) & (df["_ts"] > pd.Timestamp(origin))].sort_values("_ts")
            if future.empty:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=f"No future forecast records after forecast_origin for '{bld}'.",
                )
            peak_row = future.loc[future["_pred"].idxmax()]
            summaries.append(
                BuildingSummary(
                    forecast_date=future["_ts"].min().strftime("%Y-%m-%d"),
                    building_id=bld,
                    daily_predicted_kwh=round(float(future["_pred"].sum()), 2),
                    peak_hourly_kwh=round(float(peak_row["_pred"]), 2),
                    peak_timestamp=str(peak_row["timestamp"]).strip(),
                    average_hourly_kwh=round(float(future["_pred"].mean()), 2),
                    data_source=mode,
                )
            )
        return mode, summaries

    _, (mode, summaries) = _read_with_consistent_run_id(
        SOURCE_JSON_PATH,
        {"forecast.csv": FORECAST_CSV_PATH},
        _build_summaries,
    )
    response.headers["X-Data-Mode"] = mode
    response.headers["X-Metrics-Verified"] = "true"
    return summaries
