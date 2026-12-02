"""Phase 0 reusable asset registry foundation and scene node instance columns

Revision ID: 20261130_0007
Revises: 20261129_0006
Create Date: 2026-11-30 23:47:00+00:00
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261130_0007"
down_revision = "20261129_0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "asset_definitions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("slug", sa.String(160), nullable=False, unique=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("source_kind", sa.String(48), nullable=False, server_default="built_in"),
        sa.Column("category", sa.String(64), nullable=False),
        sa.Column("subcategory", sa.String(64), nullable=True),
        sa.Column("geometry_type", sa.String(48), nullable=False, server_default="parametric"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "owner_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "source_asset_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("assets.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "parameter_schema",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="[]",
        ),
        sa.Column(
            "default_parameters",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="{}",
        ),
        sa.Column(
            "default_material",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="{}",
        ),
        sa.Column("thumbnail_key", sa.String(1024), nullable=True),
        sa.Column(
            "license_info",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="{}",
        ),
        sa.Column("is_public", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "tags",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="[]",
        ),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="{}",
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_asset_definitions_slug", "asset_definitions", ["slug"], unique=True)
    op.create_index("ix_asset_definitions_source_kind", "asset_definitions", ["source_kind"])
    op.create_index("ix_asset_definitions_category", "asset_definitions", ["category"])
    op.create_index("ix_asset_definitions_owner_id", "asset_definitions", ["owner_id"])
    op.create_index("ix_asset_definitions_project_id", "asset_definitions", ["project_id"])

    op.add_column(
        "scene_nodes",
        sa.Column("asset_definition_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_scene_nodes_asset_definition_id_asset_definitions",
        "scene_nodes",
        "asset_definitions",
        ["asset_definition_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_scene_nodes_asset_definition_id", "scene_nodes", ["asset_definition_id"]
    )
    op.add_column("scene_nodes", sa.Column("asset_version", sa.Integer(), nullable=True))
    op.add_column("scene_nodes", sa.Column("geometry_type", sa.String(48), nullable=True))
    op.add_column(
        "scene_nodes",
        sa.Column("parametric_config", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "scene_nodes",
        sa.Column("material_overrides", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "scene_nodes",
        sa.Column("instance_properties", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("scene_nodes", "instance_properties")
    op.drop_column("scene_nodes", "material_overrides")
    op.drop_column("scene_nodes", "parametric_config")
    op.drop_column("scene_nodes", "geometry_type")
    op.drop_column("scene_nodes", "asset_version")
    op.drop_index("ix_scene_nodes_asset_definition_id", table_name="scene_nodes")
    op.drop_constraint(
        "fk_scene_nodes_asset_definition_id_asset_definitions",
        "scene_nodes",
        type_="foreignkey",
    )
    op.drop_column("scene_nodes", "asset_definition_id")

    op.drop_index("ix_asset_definitions_project_id", table_name="asset_definitions")
    op.drop_index("ix_asset_definitions_owner_id", table_name="asset_definitions")
    op.drop_index("ix_asset_definitions_category", table_name="asset_definitions")
    op.drop_index("ix_asset_definitions_source_kind", table_name="asset_definitions")
    op.drop_index("ix_asset_definitions_slug", table_name="asset_definitions")
    op.drop_table("asset_definitions")
