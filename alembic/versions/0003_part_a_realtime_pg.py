"""Add scheduler_runs and replay_state tables so /realtime/* operates natively on PostgreSQL.

Revision ID: 0003_part_a_realtime_pg
Revises: 0002_part_b_nilm
Create Date: 2026-12-17
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0003_part_a_realtime_pg"
down_revision = "0002_part_b_nilm"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "scheduler_runs",
        sa.Column("building_id", sa.String(64), sa.ForeignKey("buildings.building_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("mode", sa.String(16), primary_key=True),
        sa.Column("scheduled_origin_utc", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("execution_status", sa.String(32), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("last_execution_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("run_id", sa.String(64), nullable=True),
        sa.Column("failure_reason", sa.Text(), nullable=True),
    )
    op.create_table(
        "replay_state",
        sa.Column("session_id", sa.String(64), primary_key=True),
        sa.Column("start_date", sa.String(32), nullable=False),
        sa.Column("end_date", sa.String(32), nullable=False),
        sa.Column("simulated_time_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("speed", sa.Float(), nullable=False),
        sa.Column("playback_state", sa.String(32), nullable=False),
        sa.Column("warmup_loaded", sa.Boolean(), nullable=False),
        sa.Column("hours_replayed", sa.Integer(), nullable=False),
        sa.Column("total_hours", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("updated_at_utc", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("replay_state")
    op.drop_table("scheduler_runs")
