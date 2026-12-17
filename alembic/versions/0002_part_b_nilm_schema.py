"""Part B PostgreSQL schema: appliance types, appliances, NILM models, inference runs, predictions, events.

Revision ID: 0002_part_b_nilm
Revises: 0001_initial_part_a
Create Date: 2026-12-17
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0002_part_b_nilm"
down_revision = "0001_initial_part_a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "appliance_types",
        sa.Column("code", sa.String(64), primary_key=True),
        sa.Column("display_name", sa.String(128), nullable=False),
        sa.Column("category", sa.String(64), nullable=False),
        sa.Column("on_threshold_watts", sa.Float(), nullable=False),
        sa.Column("applicable_domains_json", sa.JSON(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
    )
    op.create_table(
        "appliances",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("building_id", sa.String(64), sa.ForeignKey("buildings.building_id", ondelete="CASCADE"), nullable=False),
        sa.Column("organization_id", sa.String(64), nullable=False),
        sa.Column("appliance_type_code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("rated_power_w", sa.Float(), nullable=True),
        sa.Column("confirmed_by_user", sa.Boolean(), nullable=False),
        sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("idx_app_bld_type", "appliances", ["building_id", "appliance_type_code"])

    op.create_table(
        "nilm_model_versions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("model_name", sa.String(64), nullable=False),
        sa.Column("version", sa.String(32), nullable=False),
        sa.Column("artifact_path", sa.String(256), nullable=False),
        sa.Column("artifact_sha256", sa.String(64), nullable=True),
        sa.Column("supported_domains_json", sa.JSON(), nullable=True),
        sa.Column("max_sampling_interval_seconds", sa.Integer(), nullable=False),
        sa.Column("metrics_json", sa.JSON(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "nilm_inference_runs",
        sa.Column("run_id", sa.String(64), primary_key=True),
        sa.Column("building_id", sa.String(64), sa.ForeignKey("buildings.building_id", ondelete="CASCADE"), nullable=False),
        sa.Column("organization_id", sa.String(64), nullable=False),
        sa.Column("model_version_id", sa.String(64), nullable=False),
        sa.Column("sampling_interval_seconds", sa.Integer(), nullable=False),
        sa.Column("points_analyzed", sa.Integer(), nullable=False),
        sa.Column("aggregate_energy_kwh", sa.Float(), nullable=False),
        sa.Column("disaggregated_energy_kwh", sa.Float(), nullable=False),
        sa.Column("unallocated_residual_kwh", sa.Float(), nullable=False),
        sa.Column("is_measured", sa.Boolean(), nullable=False),
        sa.Column("provenance_disclosure", sa.Text(), nullable=False),
        sa.Column("recommendations_json", sa.JSON(), nullable=True),
        sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("idx_nilm_run_bld", "nilm_inference_runs", ["building_id", "created_at_utc"])

    op.create_table(
        "appliance_predictions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("run_id", sa.String(64), sa.ForeignKey("nilm_inference_runs.run_id", ondelete="CASCADE"), nullable=False),
        sa.Column("building_id", sa.String(64), sa.ForeignKey("buildings.building_id", ondelete="CASCADE"), nullable=False),
        sa.Column("appliance_id", sa.String(64), sa.ForeignKey("appliances.id", ondelete="SET NULL"), nullable=True),
        sa.Column("appliance_type_code", sa.String(64), nullable=False),
        sa.Column("timestamp_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("estimated_power_w", sa.Float(), nullable=False),
        sa.Column("estimated_energy_kwh", sa.Float(), nullable=False),
        sa.Column("operating_state", sa.String(16), nullable=False),
        sa.Column("unallocated_residual_w", sa.Float(), nullable=False),
        sa.Column("is_measured", sa.Boolean(), nullable=False),
        sa.Column("estimation_method", sa.String(64), nullable=False),
    )
    op.create_index("idx_app_pred_bld_ts", "appliance_predictions", ["building_id", "timestamp_utc"])
    op.create_index("idx_app_pred_run_type", "appliance_predictions", ["run_id", "appliance_type_code"])

    op.create_table(
        "appliance_events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("run_id", sa.String(64), sa.ForeignKey("nilm_inference_runs.run_id", ondelete="CASCADE"), nullable=False),
        sa.Column("building_id", sa.String(64), sa.ForeignKey("buildings.building_id", ondelete="CASCADE"), nullable=False),
        sa.Column("appliance_id", sa.String(64), sa.ForeignKey("appliances.id", ondelete="SET NULL"), nullable=True),
        sa.Column("appliance_type_code", sa.String(64), nullable=False),
        sa.Column("start_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_intervals", sa.Integer(), nullable=False),
        sa.Column("peak_power_w", sa.Float(), nullable=False),
        sa.Column("estimated_energy_kwh", sa.Float(), nullable=False),
        sa.Column("is_measured", sa.Boolean(), nullable=False),
    )
    op.create_index("idx_app_evt_bld_start", "appliance_events", ["building_id", "start_utc"])


def downgrade() -> None:
    op.drop_table("appliance_events")
    op.drop_table("appliance_predictions")
    op.drop_table("nilm_inference_runs")
    op.drop_table("nilm_model_versions")
    op.drop_table("appliances")
    op.drop_table("appliance_types")
