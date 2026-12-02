"""Phase 3 reconstruction engine job/run fields, manifests, poses, and quality reports

Revision ID: 20261129_0004
Revises: 20261129_0003
Create Date: 2026-11-29 15:45:00+00:00
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261129_0004"
down_revision = "20261129_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "reconstruction_jobs",
        sa.Column("capture_set_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "reconstruction_jobs",
        sa.Column("profile", sa.String(length=64), nullable=False, server_default="balanced_cpu"),
    )
    op.add_column("reconstruction_jobs", sa.Column("stage_message", sa.Text(), nullable=True))
    op.add_column(
        "reconstruction_jobs",
        sa.Column("cancel_requested", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "reconstruction_jobs",
        sa.Column("canceled_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_reconstruction_jobs_capture_set_id", "reconstruction_jobs", ["capture_set_id"])
    op.create_foreign_key(
        "fk_reconstruction_jobs_capture_set_id_capture_sets",
        "reconstruction_jobs",
        "capture_sets",
        ["capture_set_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.add_column(
        "reconstruction_runs",
        sa.Column("current_stage", sa.String(length=64), nullable=False, server_default="queued"),
    )
    op.add_column(
        "reconstruction_runs",
        sa.Column(
            "stage_progress",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "reconstruction_runs",
        sa.Column("quality_report", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "reconstruction_runs",
        sa.Column("manifest", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "reconstruction_runs",
        sa.Column(
            "camera_poses",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "reconstruction_runs",
        sa.Column("scale_metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column("reconstruction_runs", sa.Column("log_storage_key", sa.String(length=1024), nullable=True))
    op.add_column("reconstruction_runs", sa.Column("duration_sec", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("reconstruction_runs", "duration_sec")
    op.drop_column("reconstruction_runs", "log_storage_key")
    op.drop_column("reconstruction_runs", "scale_metadata")
    op.drop_column("reconstruction_runs", "camera_poses")
    op.drop_column("reconstruction_runs", "manifest")
    op.drop_column("reconstruction_runs", "quality_report")
    op.drop_column("reconstruction_runs", "stage_progress")
    op.drop_column("reconstruction_runs", "current_stage")

    op.drop_constraint(
        "fk_reconstruction_jobs_capture_set_id_capture_sets",
        "reconstruction_jobs",
        type_="foreignkey",
    )
    op.drop_index("ix_reconstruction_jobs_capture_set_id", table_name="reconstruction_jobs")
    op.drop_column("reconstruction_jobs", "canceled_at")
    op.drop_column("reconstruction_jobs", "cancel_requested")
    op.drop_column("reconstruction_jobs", "stage_message")
    op.drop_column("reconstruction_jobs", "profile")
    op.drop_column("reconstruction_jobs", "capture_set_id")
