"""Initial Part A PostgreSQL schema (organizations, users, buildings, meters, readings, models, forecasts, tariffs, anomalies, jobs, audit).

Revision ID: 0001_initial_part_a
Revises: 
Create Date: 2026-12-17
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0001_initial_part_a"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("slug", sa.String(64), nullable=False, unique=True),
        sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "users",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("full_name", sa.String(128), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_users_email", "users", ["email"])
    op.create_table(
        "organization_members",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("organization_id", sa.String(64), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(64), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "user_id", name="uq_org_user"),
    )
    op.create_table(
        "api_keys",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("organization_id", sa.String(64), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("key_prefix", sa.String(16), nullable=False),
        sa.Column("key_hash", sa.String(128), nullable=False, unique=True),
        sa.Column("scopes", sa.String(255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at_utc", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "building_categories",
        sa.Column("code", sa.String(32), primary_key=True),
        sa.Column("description", sa.Text(), nullable=False),
    )
    op.create_table(
        "datasets",
        sa.Column("dataset_id", sa.String(64), primary_key=True),
        sa.Column("dataset_name", sa.String(255), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("license", sa.String(255), nullable=False),
        sa.Column("domain", sa.String(64), nullable=False),
        sa.Column("sampling_frequency", sa.String(32), nullable=False),
        sa.Column("energy_unit", sa.String(128), nullable=False),
        sa.Column("checksum_sha256", sa.String(128), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=True),
        sa.Column("registered_at_utc", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "buildings",
        sa.Column("building_id", sa.String(64), primary_key=True),
        sa.Column("organization_id", sa.String(64), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("display_name", sa.String(128), nullable=False),
        sa.Column("building_category", sa.String(32), nullable=False),
        sa.Column("building_subcategory", sa.String(64), nullable=True),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("floor_area_m2", sa.Float(), nullable=True),
        sa.Column("model_building_code", sa.String(64), nullable=True),
        sa.Column("model_applicable", sa.Boolean(), nullable=False),
        sa.Column("forecasting_level", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("idx_buildings_org_cat", "buildings", ["organization_id", "building_category"])
    op.create_table(
        "meters",
        sa.Column("meter_id", sa.String(64), primary_key=True),
        sa.Column("building_id", sa.String(64), sa.ForeignKey("buildings.building_id", ondelete="CASCADE"), nullable=False),
        sa.Column("organization_id", sa.String(64), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("meter_name", sa.String(128), nullable=False),
        sa.Column("sampling_interval_seconds", sa.Integer(), nullable=False),
        sa.Column("unit", sa.String(32), nullable=False),
        sa.Column("ingestion_method", sa.String(32), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_meters_building_id", "meters", ["building_id"])
    op.create_table(
        "energy_readings",
        sa.Column("reading_id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("building_id", sa.String(64), sa.ForeignKey("buildings.building_id", ondelete="CASCADE"), nullable=False),
        sa.Column("meter_id", sa.String(64), sa.ForeignKey("meters.meter_id", ondelete="SET NULL"), nullable=True),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("timestamp_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("interval_duration_seconds", sa.Integer(), nullable=False),
        sa.Column("energy_kwh", sa.Float(), nullable=False),
        sa.Column("average_power_kw", sa.Float(), nullable=True),
        sa.Column("temperature_c", sa.Float(), nullable=True),
        sa.Column("received_at_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("available_at_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("provenance_class", sa.String(32), nullable=False),
        sa.Column("quality_flag", sa.String(32), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("is_latest", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("building_id", "mode", "timestamp_utc", "revision", name="uq_reading_rev"),
        sa.CheckConstraint("energy_kwh >= 0.0", name="ck_energy_nonneg"),
    )
    op.create_index("idx_readings_lookup", "energy_readings", ["building_id", "mode", "is_latest", "timestamp_utc"])
    op.create_index("idx_readings_avail", "energy_readings", ["building_id", "mode", "available_at_utc"])
    op.create_table(
        "model_registry",
        sa.Column("model_id", sa.String(64), primary_key=True),
        sa.Column("model_type", sa.String(64), nullable=False),
        sa.Column("version", sa.String(32), nullable=False),
        sa.Column("building_id", sa.String(64), sa.ForeignKey("buildings.building_id", ondelete="SET NULL"), nullable=True),
        sa.Column("domain_scope", sa.String(64), nullable=False),
        sa.Column("training_cutoff_utc", sa.String(64), nullable=True),
        sa.Column("artifact_path", sa.String(255), nullable=False),
        sa.Column("artifact_sha256", sa.String(128), nullable=False),
        sa.Column("metrics_json", sa.JSON(), nullable=True),
        sa.Column("lifecycle_status", sa.String(32), nullable=False),
        sa.Column("promoted_at_utc", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "forecast_runs",
        sa.Column("run_id", sa.String(64), primary_key=True),
        sa.Column("building_id", sa.String(64), sa.ForeignKey("buildings.building_id", ondelete="CASCADE"), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("forecast_origin_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("forecast_origin_local", sa.String(64), nullable=False),
        sa.Column("target_date_local", sa.String(32), nullable=False),
        sa.Column("generated_at_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("data_as_of_utc", sa.DateTime(timezone=True), nullable=True),
        sa.Column("model_artifact", sa.String(255), nullable=False),
        sa.Column("model_training_cutoff", sa.String(64), nullable=False),
        sa.Column("input_fingerprint", sa.String(128), nullable=False),
        sa.Column("history_hours", sa.Integer(), nullable=False),
        sa.Column("degraded", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("trigger", sa.String(32), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.UniqueConstraint("building_id", "mode", "forecast_origin_utc", "version", name="uq_fc_version"),
    )
    op.create_index("idx_fc_latest", "forecast_runs", ["building_id", "mode", "generated_at_utc"])
    op.create_table(
        "forecast_points",
        sa.Column("run_id", sa.String(64), sa.ForeignKey("forecast_runs.run_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("target_timestamp_utc", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("target_timestamp_local", sa.String(64), nullable=False),
        sa.Column("predicted_kwh", sa.Float(), nullable=False),
        sa.Column("method", sa.String(64), nullable=False),
        sa.Column("clipped", sa.Boolean(), nullable=False),
        sa.Column("baseline_kwh", sa.Float(), nullable=True),
    )
    op.create_table(
        "tariffs",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("organization_id", sa.String(64), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("building_id", sa.String(64), sa.ForeignKey("buildings.building_id", ondelete="CASCADE"), nullable=True),
        sa.Column("tariff_type", sa.String(16), nullable=False),
        sa.Column("currency", sa.String(16), nullable=False),
        sa.Column("flat_rate_per_kwh", sa.Float(), nullable=False),
        sa.Column("peak_rate_per_kwh", sa.Float(), nullable=True),
        sa.Column("offpeak_rate_per_kwh", sa.Float(), nullable=True),
        sa.Column("carbon_factor_kg_per_kwh", sa.Float(), nullable=False),
        sa.Column("assumption_source", sa.Text(), nullable=False),
    )
    op.create_table(
        "anomalies",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("building_id", sa.String(64), sa.ForeignKey("buildings.building_id", ondelete="CASCADE"), nullable=False),
        sa.Column("meter_id", sa.String(64), nullable=False),
        sa.Column("timestamp_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("severity", sa.String(16), nullable=False),
        sa.Column("observed_value", sa.Float(), nullable=True),
        sa.Column("expected_value", sa.Float(), nullable=True),
        sa.Column("detection_method", sa.String(64), nullable=False),
        sa.Column("anomaly_class", sa.String(32), nullable=False),
        sa.Column("supporting_explanation", sa.Text(), nullable=False),
        sa.Column("investigation_status", sa.String(32), nullable=False),
    )
    op.create_index("idx_anom_bld_ts", "anomalies", ["building_id", "timestamp_utc"])
    op.create_table(
        "background_jobs",
        sa.Column("job_id", sa.String(64), primary_key=True),
        sa.Column("job_type", sa.String(64), nullable=False),
        sa.Column("target_id", sa.String(64), nullable=True),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("progress_pct", sa.Float(), nullable=True),
        sa.Column("started_at_utc", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at_utc", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("result_json", sa.JSON(), nullable=True),
    )
    op.create_table(
        "audit_events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("organization_id", sa.String(64), nullable=True),
        sa.Column("actor_id", sa.String(64), nullable=True),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("resource", sa.String(128), nullable=False),
        sa.Column("outcome", sa.String(32), nullable=False),
        sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    for tbl in (
        "audit_events",
        "background_jobs",
        "anomalies",
        "tariffs",
        "forecast_points",
        "forecast_runs",
        "model_registry",
        "energy_readings",
        "meters",
        "buildings",
        "datasets",
        "building_categories",
        "api_keys",
        "organization_members",
        "users",
        "organizations",
    ):
        op.drop_table(tbl)
