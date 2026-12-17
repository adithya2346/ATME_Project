"""Add anomaly workflow columns, recommendation_statuses, and revoked_tokens tables.

Revision ID: 0004_v4_workflows_reports_security
Revises: 0003_part_a_realtime_pg
Create Date: 2026-12-17
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0004_v4_workflows_reports"
down_revision = "0003_part_a_realtime_pg"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("anomalies", sa.Column("resolution_notes", sa.Text(), nullable=True))
    op.add_column("anomalies", sa.Column("acknowledged_by", sa.String(64), nullable=True))
    op.add_column("anomalies", sa.Column("updated_at_utc", sa.DateTime(timezone=True), nullable=True))

    op.create_table(
        "recommendation_statuses",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("building_id", sa.String(64), sa.ForeignKey("buildings.building_id", ondelete="CASCADE"), nullable=False),
        sa.Column("organization_id", sa.String(64), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("rule_key", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("updated_by", sa.String(64), nullable=True),
        sa.Column("updated_at_utc", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("building_id", "rule_key", name="uq_rec_bld_rule"),
    )
    op.create_table(
        "revoked_tokens",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column("revoked_at_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at_utc", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("revoked_tokens")
    op.drop_table("recommendation_statuses")
    op.drop_column("anomalies", "updated_at_utc")
    op.drop_column("anomalies", "acknowledged_by")
    op.drop_column("anomalies", "resolution_notes")
