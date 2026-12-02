"""Phase 8 personal asset folders and custom 3D import metadata

Revision ID: 20261130_0010
Revises: 20261130_0009
Create Date: 2026-12-01 01:30:00+00:00
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261130_0010"
down_revision = "20261130_0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_asset_folders",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "name", name="uq_user_asset_folder_name"),
    )
    op.create_index("ix_user_asset_folders_user_id", "user_asset_folders", ["user_id"])

    op.add_column("asset_definitions", sa.Column("original_storage_key", sa.String(1024), nullable=True))
    op.add_column("asset_definitions", sa.Column("source_format", sa.String(32), nullable=True))
    op.add_column(
        "asset_definitions",
        sa.Column(
            "folder_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("user_asset_folders.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_asset_definitions_folder_id", "asset_definitions", ["folder_id"])


def downgrade() -> None:
    op.drop_index("ix_asset_definitions_folder_id", table_name="asset_definitions")
    op.drop_column("asset_definitions", "folder_id")
    op.drop_column("asset_definitions", "source_format")
    op.drop_column("asset_definitions", "original_storage_key")
    op.drop_table("user_asset_folders")
