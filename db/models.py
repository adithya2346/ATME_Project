"""SQLAlchemy 2.x PostgreSQL ORM schema for ENERGIX AI 3.0 (Part A entities)."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Declarative base for all ENERGIX AI 3.0 PostgreSQL tables."""


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    slug: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(128), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class OrganizationMember(Base):
    __tablename__ = "organization_members"
    __table_args__ = (UniqueConstraint("organization_id", "user_id", name="uq_org_user"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="member", nullable=False)  # owner | admin | operator | viewer
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class ApiKeyRecord(Base):
    __tablename__ = "api_keys"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    key_prefix: Mapped[str] = mapped_column(String(16), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    scopes: Mapped[str] = mapped_column(String(255), default="read,ingest,forecast", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    revoked_at_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class BuildingCategoryRef(Base):
    __tablename__ = "building_categories"

    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)


class DatasetRecord(Base):
    __tablename__ = "datasets"

    dataset_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dataset_name: Mapped[str] = mapped_column(String(255), nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    license: Mapped[str] = mapped_column(String(255), nullable=False)
    domain: Mapped[str] = mapped_column(String(64), nullable=False)
    sampling_frequency: Mapped[str] = mapped_column(String(32), nullable=False)
    energy_unit: Mapped[str] = mapped_column(String(128), nullable=False)
    checksum_sha256: Mapped[str] = mapped_column(String(128), nullable=False)
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    registered_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class Building(Base):
    __tablename__ = "buildings"
    __table_args__ = (Index("idx_buildings_org_cat", "organization_id", "building_category"),)

    building_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False)
    building_category: Mapped[str] = mapped_column(String(32), nullable=False, default="Unknown")
    building_subcategory: Mapped[str | None] = mapped_column(String(64), nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    floor_area_m2: Mapped[float | None] = mapped_column(Float, nullable=True)
    model_building_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model_applicable: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    forecasting_level: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class Meter(Base):
    __tablename__ = "meters"

    meter_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    building_id: Mapped[str] = mapped_column(ForeignKey("buildings.building_id", ondelete="CASCADE"), nullable=False, index=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    meter_name: Mapped[str] = mapped_column(String(128), nullable=False)
    sampling_interval_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=3600)
    unit: Mapped[str] = mapped_column(String(32), nullable=False, default="kwh")
    ingestion_method: Mapped[str] = mapped_column(String(32), nullable=False, default="api_json")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class EnergyReading(Base):
    __tablename__ = "energy_readings"
    __table_args__ = (
        UniqueConstraint("building_id", "mode", "timestamp_utc", "revision", name="uq_reading_rev"),
        CheckConstraint("energy_kwh >= 0.0", name="ck_energy_nonneg"),
        Index("idx_readings_lookup", "building_id", "mode", "is_latest", "timestamp_utc"),
        Index("idx_readings_avail", "building_id", "mode", "available_at_utc"),
    )

    reading_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    building_id: Mapped[str] = mapped_column(ForeignKey("buildings.building_id", ondelete="CASCADE"), nullable=False)
    meter_id: Mapped[str | None] = mapped_column(ForeignKey("meters.meter_id", ondelete="SET NULL"), nullable=True)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)  # live | replay | historical
    timestamp_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    interval_duration_seconds: Mapped[int] = mapped_column(Integer, default=3600, nullable=False)
    energy_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    average_power_kw: Mapped[float | None] = mapped_column(Float, nullable=True)
    temperature_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    received_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    available_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    provenance_class: Mapped[str] = mapped_column(String(32), nullable=False, default="live_data")
    quality_flag: Mapped[str] = mapped_column(String(32), nullable=False, default="ok")
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_latest: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class ModelRegistryEntry(Base):
    __tablename__ = "model_registry"

    model_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    model_type: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    building_id: Mapped[str | None] = mapped_column(ForeignKey("buildings.building_id", ondelete="SET NULL"), nullable=True)
    domain_scope: Mapped[str] = mapped_column(String(64), nullable=False)
    training_cutoff_utc: Mapped[str | None] = mapped_column(String(64), nullable=True)
    artifact_path: Mapped[str] = mapped_column(String(255), nullable=False)
    artifact_sha256: Mapped[str] = mapped_column(String(128), nullable=False)
    metrics_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    lifecycle_status: Mapped[str] = mapped_column(String(32), nullable=False, default="VALIDATED")  # CANDIDATE|VALIDATED|ACTIVE|ARCHIVED|REJECTED
    promoted_at_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class ForecastRun(Base):
    __tablename__ = "forecast_runs"
    __table_args__ = (
        UniqueConstraint("building_id", "mode", "forecast_origin_utc", "version", name="uq_fc_version"),
        Index("idx_fc_latest", "building_id", "mode", "generated_at_utc"),
    )

    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    building_id: Mapped[str] = mapped_column(ForeignKey("buildings.building_id", ondelete="CASCADE"), nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    forecast_origin_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    forecast_origin_local: Mapped[str] = mapped_column(String(64), nullable=False)
    target_date_local: Mapped[str] = mapped_column(String(32), nullable=False)
    generated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    data_as_of_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    model_artifact: Mapped[str] = mapped_column(String(255), nullable=False)
    model_training_cutoff: Mapped[str] = mapped_column(String(64), nullable=False)
    input_fingerprint: Mapped[str] = mapped_column(String(128), nullable=False)
    history_hours: Mapped[int] = mapped_column(Integer, nullable=False)
    degraded: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    trigger: Mapped[str] = mapped_column(String(32), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class ForecastPoint(Base):
    __tablename__ = "forecast_points"

    run_id: Mapped[str] = mapped_column(ForeignKey("forecast_runs.run_id", ondelete="CASCADE"), primary_key=True)
    target_timestamp_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    target_timestamp_local: Mapped[str] = mapped_column(String(64), nullable=False)
    predicted_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    method: Mapped[str] = mapped_column(String(64), nullable=False)
    clipped: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    baseline_kwh: Mapped[float | None] = mapped_column(Float, nullable=True)


class TariffSetting(Base):
    __tablename__ = "tariffs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    building_id: Mapped[str | None] = mapped_column(ForeignKey("buildings.building_id", ondelete="CASCADE"), nullable=True)
    tariff_type: Mapped[str] = mapped_column(String(16), nullable=False, default="flat")
    currency: Mapped[str] = mapped_column(String(16), nullable=False, default="INR")
    flat_rate_per_kwh: Mapped[float] = mapped_column(Float, nullable=False, default=8.0)
    peak_rate_per_kwh: Mapped[float | None] = mapped_column(Float, nullable=True)
    offpeak_rate_per_kwh: Mapped[float | None] = mapped_column(Float, nullable=True)
    carbon_factor_kg_per_kwh: Mapped[float] = mapped_column(Float, nullable=False, default=0.71)
    assumption_source: Mapped[str] = mapped_column(Text, nullable=False)


class AnomalyEvent(Base):
    __tablename__ = "anomalies"
    __table_args__ = (Index("idx_anom_bld_ts", "building_id", "timestamp_utc"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    building_id: Mapped[str] = mapped_column(ForeignKey("buildings.building_id", ondelete="CASCADE"), nullable=False)
    meter_id: Mapped[str] = mapped_column(String(64), nullable=False)
    timestamp_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    observed_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    expected_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    detection_method: Mapped[str] = mapped_column(String(64), nullable=False)
    anomaly_class: Mapped[str] = mapped_column(String(32), nullable=False)
    supporting_explanation: Mapped[str] = mapped_column(Text, nullable=False)
    investigation_status: Mapped[str] = mapped_column(String(32), nullable=False, default="open")
    resolution_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    acknowledged_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    updated_at_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RecommendationStatus(Base):
    __tablename__ = "recommendation_statuses"
    __table_args__ = (UniqueConstraint("building_id", "rule_key", name="uq_rec_bld_rule"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    building_id: Mapped[str] = mapped_column(ForeignKey("buildings.building_id", ondelete="CASCADE"), nullable=False)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    rule_key: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="open")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class RevokedToken(Base):
    __tablename__ = "revoked_tokens"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    revoked_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    expires_at_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class BackgroundJob(Base):
    __tablename__ = "background_jobs"

    job_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    organization_id: Mapped[str | None] = mapped_column(
        String(64),
        ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    job_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)  # queued|running|completed|failed
    progress_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    started_at_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    result_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    actor_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    resource: Mapped[str] = mapped_column(String(128), nullable=False)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class ApplianceType(Base):
    __tablename__ = "appliance_types"

    code: Mapped[str] = mapped_column(String(64), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    on_threshold_watts: Mapped[float] = mapped_column(Float, nullable=False, default=100.0)
    applicable_domains_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)


class Appliance(Base):
    __tablename__ = "appliances"
    __table_args__ = (Index("idx_app_bld_type", "building_id", "appliance_type_code"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    building_id: Mapped[str] = mapped_column(ForeignKey("buildings.building_id", ondelete="CASCADE"), nullable=False)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    appliance_type_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    rated_power_w: Mapped[float | None] = mapped_column(Float, nullable=True)
    confirmed_by_user: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class NilmModelVersion(Base):
    __tablename__ = "nilm_model_versions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    model_name: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    artifact_path: Mapped[str] = mapped_column(String(256), nullable=False)
    artifact_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    supported_domains_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    max_sampling_interval_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    metrics_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class NilmInferenceRun(Base):
    __tablename__ = "nilm_inference_runs"
    __table_args__ = (Index("idx_nilm_run_bld", "building_id", "created_at_utc"),)

    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    building_id: Mapped[str] = mapped_column(ForeignKey("buildings.building_id", ondelete="CASCADE"), nullable=False)
    organization_id: Mapped[str] = mapped_column(String(64), nullable=False)
    model_version_id: Mapped[str] = mapped_column(String(64), nullable=False)
    sampling_interval_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    points_analyzed: Mapped[int] = mapped_column(Integer, nullable=False)
    aggregate_energy_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    disaggregated_energy_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    unallocated_residual_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    is_measured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    provenance_disclosure: Mapped[str] = mapped_column(Text, nullable=False)
    recommendations_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class AppliancePrediction(Base):
    __tablename__ = "appliance_predictions"
    __table_args__ = (
        Index("idx_app_pred_bld_ts", "building_id", "timestamp_utc"),
        Index("idx_app_pred_run_type", "run_id", "appliance_type_code"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("nilm_inference_runs.run_id", ondelete="CASCADE"), nullable=False)
    building_id: Mapped[str] = mapped_column(ForeignKey("buildings.building_id", ondelete="CASCADE"), nullable=False)
    appliance_id: Mapped[str | None] = mapped_column(ForeignKey("appliances.id", ondelete="SET NULL"), nullable=True)
    appliance_type_code: Mapped[str] = mapped_column(String(64), nullable=False)
    timestamp_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    estimated_power_w: Mapped[float] = mapped_column(Float, nullable=False)
    estimated_energy_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    operating_state: Mapped[str] = mapped_column(String(16), nullable=False)
    unallocated_residual_w: Mapped[float] = mapped_column(Float, nullable=False)
    is_measured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    estimation_method: Mapped[str] = mapped_column(String(64), nullable=False)


class ApplianceEvent(Base):
    __tablename__ = "appliance_events"
    __table_args__ = (Index("idx_app_evt_bld_start", "building_id", "start_utc"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("nilm_inference_runs.run_id", ondelete="CASCADE"), nullable=False)
    building_id: Mapped[str] = mapped_column(ForeignKey("buildings.building_id", ondelete="CASCADE"), nullable=False)
    appliance_id: Mapped[str | None] = mapped_column(ForeignKey("appliances.id", ondelete="SET NULL"), nullable=True)
    appliance_type_code: Mapped[str] = mapped_column(String(64), nullable=False)
    start_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    duration_intervals: Mapped[int] = mapped_column(Integer, nullable=False)
    peak_power_w: Mapped[float] = mapped_column(Float, nullable=False)
    estimated_energy_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    is_measured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class SchedulerRunRecord(Base):
    __tablename__ = "scheduler_runs"

    building_id: Mapped[str] = mapped_column(ForeignKey("buildings.building_id", ondelete="CASCADE"), primary_key=True)
    mode: Mapped[str] = mapped_column(String(16), primary_key=True)
    scheduled_origin_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    execution_status: Mapped[str] = mapped_column(String(32), nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    last_execution_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    run_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class ReplayStateRecord(Base):
    __tablename__ = "replay_state"

    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    start_date: Mapped[str] = mapped_column(String(32), nullable=False)
    end_date: Mapped[str] = mapped_column(String(32), nullable=False)
    simulated_time_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    speed: Mapped[float] = mapped_column(Float, nullable=False)
    playback_state: Mapped[str] = mapped_column(String(32), nullable=False)
    warmup_loaded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    hours_replayed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
