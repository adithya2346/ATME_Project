"""Pydantic request and response schemas for ENERGIX AI real-time & replay APIs."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


OperatingMode = Literal["historical", "replay", "live"]
DynamicMode = Literal["replay", "live"]


class ReadingIn(BaseModel):
    """Single hourly electricity meter observation submitted via JSON ingestion."""

    building_id: str = Field(..., min_length=1, max_length=64)
    timestamp: str = Field(..., min_length=10, max_length=64, description="Timezone-aware ISO 8601 timestamp.")
    kwh: float = Field(..., ge=0.0, le=1_000_000.0)
    temp_c: float | None = Field(None, ge=-60.0, le=65.0)
    source: str = Field("meter_api", min_length=1, max_length=64)
    quality_flag: str = Field("ok", min_length=1, max_length=32)

    @field_validator("building_id", "timestamp", "source", "quality_flag")
    @classmethod
    def _strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned


class ReadingBatchIn(BaseModel):
    """Batch JSON payload accepting either `readings` list or single reading wrapper."""

    readings: list[ReadingIn] = Field(..., min_length=1)


class ReadingOut(BaseModel):
    """Persisted hourly reading returned by inspection endpoints."""

    building_id: str
    timestamp_utc: str
    timestamp_local: str
    kwh: float
    temp_c: float | None
    received_at_utc: str
    available_at_utc: str
    mode: DynamicMode
    source: str
    quality_flag: str
    revision: int


class IngestResponse(BaseModel):
    """Result summary for JSON or CSV reading ingestion."""

    mode: DynamicMode
    received: int
    inserted: int
    updated: int
    duplicates: int
    rejected: int
    buildings: list[str]
    warnings: list[str] = Field(default_factory=list)


class ForecastRunRequest(BaseModel):
    """Manual forecast generation request."""

    building_id: str | None = Field(None, min_length=1, max_length=64)
    mode: DynamicMode = "live"
    origin: str | None = Field(None, description="Optional ISO 8601 origin; defaults to latest eligible 23:00 local origin.")


class ForecastPointOut(BaseModel):
    """Single point within a persisted day-ahead forecast run."""

    timestamp_utc: str
    timestamp_local: str
    actual_kwh: float | None
    predicted_kwh: float
    method: str
    clipped: bool


class ForecastRunSummary(BaseModel):
    """Metadata header for a single immutable forecast run version."""

    run_id: str
    building_id: str
    mode: DynamicMode
    version: int
    forecast_origin_utc: str
    forecast_origin_local: str
    target_date_local: str
    generated_at_utc: str
    data_as_of_utc: str | None
    model_artifact: str
    model_training_cutoff: str
    input_fingerprint: str
    history_hours: int
    degraded: bool
    status: str
    trigger: str
    notes: str | None = None
    model_scope_label: str | None = None


class LatestForecastResponse(BaseModel):
    """Latest persisted forecast run plus matched actuals (when available)."""

    mode: DynamicMode
    building_id: str
    run: ForecastRunSummary
    points: list[ForecastPointOut]


class ForecastHistoryResponse(BaseModel):
    """Historical audit trail of forecast runs issued for a building."""

    mode: DynamicMode
    building_id: str
    runs: list[ForecastRunSummary]


class BuildingStatusItem(BaseModel):
    """Health, freshness, and latest run status for a single building."""

    building_id: str
    display_name: str
    timezone: str
    model_building_code: str | None
    model_applicable: bool
    health_state: str
    latest_reading_utc: str | None
    latest_reading_local: str | None
    freshness_minutes: float | None
    history_hours: int
    latest_forecast_origin_local: str | None
    latest_target_date_local: str | None
    data_source: str | None
    degraded_reason: str | None = None


class SystemStatusResponse(BaseModel):
    """Overall system health, operating mode, model availability, and building statuses."""

    mode: DynamicMode
    system_time_utc: str
    simulated_time_utc: str | None
    scheduler_enabled: bool
    scheduler_running: bool = False
    model_loaded: bool
    evaluation_model_loaded: bool
    database_ok: bool
    degraded: bool = False
    overall_health: str
    status_detail: str | None = None
    buildings: list[BuildingStatusItem]


class RollingMetricsResponse(BaseModel):
    """Evaluated accuracy across completed forecasted hours in replay or live mode."""

    mode: DynamicMode
    building_id: str | None
    evaluated_points: int
    mape_points: int
    mae: float | None
    rmse: float | None
    mape: float | None
    baseline_mae: float | None
    baseline_rmse: float | None
    baseline_mape: float | None
    relative_mape_reduction_pct: float | None
    coverage_pct: float
    window_start_utc: str | None
    window_end_utc: str | None
    model_artifact: str | None
    is_out_of_sample: bool
    note: str


class DynamicRecommendationItem(BaseModel):
    """Data-backed energy recommendation generated dynamically from persisted mode data."""

    title: str
    reason: str
    saving_kwh: float
    saving_inr: float
    daily_saving_kwh: float | None = None
    daily_saving_inr: float | None = None
    estimated_co2_kg: float | None = None


class DynamicRecommendationsResponse(BaseModel):
    """Dynamic recommendations response with explicit period & methodology metadata."""

    mode: DynamicMode
    building_id: str
    analysis_window_start: str | None
    analysis_window_end: str | None
    forecast_origin: str | None
    tariff_inr_per_kwh: float
    carbon_factor_kg_per_kwh: float
    assumptions_note: str
    recommendations: list[DynamicRecommendationItem]


class ReplayControlRequest(BaseModel):
    """Replay configuration / playback request."""

    speed: float | None = Field(None, ge=0.1, le=5000.0)
    start_date: str | None = Field(None, description="ISO date YYYY-MM-DD, default 2017-12-01")
    end_date: str | None = Field(None, description="ISO date YYYY-MM-DD, default 2017-12-31")
    steps: int = Field(1, ge=1, le=744, description="Number of hourly ticks for /replay/step")


class ReplayStatusResponse(BaseModel):
    """Current status of Historical Simulation Replay session."""

    session_id: str
    playback_state: Literal["idle", "running", "paused", "completed"]
    start_date: str
    end_date: str
    simulated_time: str
    speed: float
    warmup_loaded: bool
    hours_replayed: int
    total_hours: int
    progress_pct: float
    forecast_runs_generated: int
    last_error: str | None = None
