from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class SceneModel(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "scenes"

    project_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    root_node_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey(
            "scene_nodes.id",
            use_alter=True,
            name="fk_scenes_root_node_id_scene_nodes",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    coordinate_convention: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )
    bounds: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    active_version_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey(
            "project_versions.id",
            use_alter=True,
            name="fk_scenes_active_version_id_project_versions",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSONB,
        nullable=False,
        default=dict,
    )


class SceneNodeModel(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "scene_nodes"

    scene_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("scenes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("scene_nodes.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    node_type: Mapped[str] = mapped_column(String(64), nullable=False)
    transform: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    visible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    locked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    representation_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey(
            "representations.id",
            use_alter=True,
            name="fk_scene_nodes_representation_id_representations",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    asset_definition_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey(
            "asset_definitions.id",
            use_alter=True,
            name="fk_scene_nodes_asset_definition_id_asset_definitions",
            ondelete="SET NULL",
        ),
        nullable=True,
        index=True,
    )
    asset_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    geometry_type: Mapped[str | None] = mapped_column(String(48), nullable=True)
    parametric_config: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    material_overrides: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    instance_properties: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    bounds: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSONB,
        nullable=False,
        default=dict,
    )
