"""Add organization_id to background_jobs and backfill from buildings.

Revision ID: 0005_job_organization_id
Revises: 0004_v4_workflows_reports
Create Date: 2026-12-18
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0005_job_organization_id"
down_revision = "0004_v4_workflows_reports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "background_jobs",
        sa.Column(
            "organization_id",
            sa.String(64),
            sa.ForeignKey("organizations.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_background_jobs_organization_id", "background_jobs", ["organization_id"])
    op.execute(
        """
        UPDATE background_jobs bj
        SET organization_id = b.organization_id
        FROM buildings b
        WHERE bj.target_id = b.building_id
          AND bj.organization_id IS NULL
        """
    )


def downgrade() -> None:
    op.drop_index("ix_background_jobs_organization_id", table_name="background_jobs")
    op.drop_column("background_jobs", "organization_id")
