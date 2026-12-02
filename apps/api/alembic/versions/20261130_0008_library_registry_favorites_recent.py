"""Phase 1 library asset metadata, user favorites, and recently used tracking

Revision ID: 20261130_0008
Revises: 20261130_0007
Create Date: 2026-12-01 00:05:00+00:00
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261130_0008"
down_revision = "20261130_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("asset_definitions", sa.Column("description", sa.Text(), nullable=False, server_default=""))
    op.add_column("asset_definitions", sa.Column("asset_type", sa.String(48), nullable=False, server_default="procedural"))
    op.add_column("asset_definitions", sa.Column("category_id", sa.String(64), nullable=True))
    op.add_column("asset_definitions", sa.Column("subcategory_id", sa.String(64), nullable=True))
    op.add_column("asset_definitions", sa.Column("model_storage_key", sa.String(1024), nullable=True))
    op.add_column("asset_definitions", sa.Column("thumbnail_storage_key", sa.String(1024), nullable=True))
    op.add_column("asset_definitions", sa.Column("preview_storage_key", sa.String(1024), nullable=True))
    op.add_column(
        "asset_definitions",
        sa.Column("default_dimensions", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="{}"),
    )
    op.add_column(
        "asset_definitions",
        sa.Column("material_slots", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
    )
    op.add_column(
        "asset_definitions",
        sa.Column("variants", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
    )
    op.add_column("asset_definitions", sa.Column("polygon_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("asset_definitions", sa.Column("source_type", sa.String(64), nullable=False, server_default="stark_builtin"))
    op.add_column("asset_definitions", sa.Column("license_id", sa.String(120), nullable=False, server_default="STARK-BuiltIn-1.0"))
    op.add_column("asset_definitions", sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")))
    op.add_column("asset_definitions", sa.Column("popularity_score", sa.Integer(), nullable=False, server_default="0"))

    op.create_index("ix_asset_definitions_asset_type", "asset_definitions", ["asset_type"])
    op.create_index("ix_asset_definitions_category_id", "asset_definitions", ["category_id"])
    op.create_index("ix_asset_definitions_subcategory_id", "asset_definitions", ["subcategory_id"])
    op.create_index("ix_asset_definitions_is_active", "asset_definitions", ["is_active"])

    op.create_table(
        "user_favorite_assets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("asset_definition_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("asset_definitions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "asset_definition_id", name="uq_user_favorite_asset"),
    )
    op.create_index("ix_user_favorite_assets_user_id", "user_favorite_assets", ["user_id"])
    op.create_index("ix_user_favorite_assets_asset_definition_id", "user_favorite_assets", ["asset_definition_id"])

    op.create_table(
        "recent_asset_usages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=True),
        sa.Column("asset_definition_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("asset_definitions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("use_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "project_id", "asset_definition_id", name="uq_recent_asset_usage"),
    )
    op.create_index("ix_recent_asset_usages_user_id", "recent_asset_usages", ["user_id"])
    op.create_index("ix_recent_asset_usages_project_id", "recent_asset_usages", ["project_id"])
    op.create_index("ix_recent_asset_usages_asset_definition_id", "recent_asset_usages", ["asset_definition_id"])


def downgrade() -> None:
    op.drop_table("recent_asset_usages")
    op.drop_table("user_favorite_assets")
    op.drop_index("ix_asset_definitions_is_active", table_name="asset_definitions")
    op.drop_index("ix_asset_definitions_subcategory_id", table_name="asset_definitions")
    op.drop_index("ix_asset_definitions_category_id", table_name="asset_definitions")
    op.drop_index("ix_asset_definitions_asset_type", table_name="asset_definitions")
    for col in (
        "popularity_score",
        "is_active",
        "license_id",
        "source_type",
        "polygon_count",
        "variants",
        "material_slots",
        "default_dimensions",
        "preview_storage_key",
        "thumbnail_storage_key",
        "model_storage_key",
        "subcategory_id",
        "category_id",
        "asset_type",
        "description",
    ):
        op.drop_column("asset_definitions", col)
