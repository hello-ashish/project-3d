"""Phase 2 asset metadata, image analysis, and capture sets

Revision ID: 20261129_0003
Revises: 20261129_0002
Create Date: 2026-11-29 15:35:00+00:00
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261129_0003"
down_revision = "20261129_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("assets", sa.Column("perceptual_hash", sa.String(length=32), nullable=True))
    op.add_column("assets", sa.Column("thumbnail_key", sa.String(length=1024), nullable=True))
    op.add_column("assets", sa.Column("width", sa.Integer(), nullable=True))
    op.add_column("assets", sa.Column("height", sa.Integer(), nullable=True))
    op.add_column(
        "assets",
        sa.Column("orientation_normalized", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "assets",
        sa.Column(
            "exif_metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "assets",
        sa.Column(
            "camera_metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "assets",
        sa.Column("analysis_report", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column("assets", sa.Column("captured_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "assets",
        sa.Column("processing_status", sa.String(length=32), nullable=False, server_default="ready"),
    )
    op.add_column("assets", sa.Column("processing_error", sa.Text(), nullable=True))
    op.add_column("assets", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))

    op.create_index("ix_assets_checksum_sha256", "assets", ["checksum_sha256"])
    op.create_index("ix_assets_perceptual_hash", "assets", ["perceptual_hash"])
    op.create_index("ix_assets_deleted_at", "assets", ["deleted_at"])

    op.create_table(
        "capture_sets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_capture_sets_project_id", "capture_sets", ["project_id"])

    op.create_table(
        "capture_set_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("capture_set_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("asset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["capture_set_id"], ["capture_sets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["asset_id"], ["assets.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("capture_set_id", "asset_id", name="uq_capture_set_items_set_asset"),
    )
    op.create_index("ix_capture_set_items_capture_set_id", "capture_set_items", ["capture_set_id"])
    op.create_index("ix_capture_set_items_asset_id", "capture_set_items", ["asset_id"])


def downgrade() -> None:
    op.drop_table("capture_set_items")
    op.drop_table("capture_sets")

    op.drop_index("ix_assets_deleted_at", table_name="assets")
    op.drop_index("ix_assets_perceptual_hash", table_name="assets")
    op.drop_index("ix_assets_checksum_sha256", table_name="assets")
    op.drop_column("assets", "deleted_at")
    op.drop_column("assets", "processing_error")
    op.drop_column("assets", "processing_status")
    op.drop_column("assets", "captured_at")
    op.drop_column("assets", "analysis_report")
    op.drop_column("assets", "camera_metadata")
    op.drop_column("assets", "exif_metadata")
    op.drop_column("assets", "orientation_normalized")
    op.drop_column("assets", "height")
    op.drop_column("assets", "width")
    op.drop_column("assets", "thumbnail_key")
    op.drop_column("assets", "perceptual_hash")
