from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class AssetDefinitionModel(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Master reusable asset definition in the centralized STARK Asset Registry.

    Scene nodes reference these definitions non-destructively via ``asset_definition_id``
    and keep per-instance overrides isolated in ``scene_nodes``.
    """

    __tablename__ = "asset_definitions"

    slug: Mapped[str] = mapped_column(String(160), nullable=False, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    source_kind: Mapped[str] = mapped_column(String(48), nullable=False, default="built_in", index=True)
    asset_type: Mapped[str] = mapped_column(String(48), nullable=False, default="procedural", index=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    category_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    subcategory: Mapped[str | None] = mapped_column(String(64), nullable=True)
    subcategory_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    geometry_type: Mapped[str] = mapped_column(String(48), nullable=False, default="parametric")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    source_asset_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("assets.id", ondelete="SET NULL"),
        nullable=True,
    )
    model_storage_key: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    original_storage_key: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    source_format: Mapped[str | None] = mapped_column(String(32), nullable=True)
    folder_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("user_asset_folders.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    thumbnail_key: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    thumbnail_storage_key: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    preview_storage_key: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    default_dimensions: Mapped[dict[str, float]] = mapped_column(JSONB, nullable=False, default=dict)
    parameter_schema: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    default_parameters: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    default_material: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    material_slots: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    variants: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    polygon_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    source_type: Mapped[str] = mapped_column(String(64), nullable=False, default="stark_builtin")
    license_id: Mapped[str] = mapped_column(String(120), nullable=False, default="STARK-BuiltIn-1.0")
    license_info: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    is_public: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    popularity_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tags: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    metadata_json: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, nullable=False, default=dict)


class UserFavoriteAssetModel(Base, UUIDPrimaryKeyMixin):
    """Per-user bookmarked/favorite library asset."""

    __tablename__ = "user_favorite_assets"
    __table_args__ = (
        UniqueConstraint("user_id", "asset_definition_id", name="uq_user_favorite_asset"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    asset_definition_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("asset_definitions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )


class RecentAssetUsageModel(Base, UUIDPrimaryKeyMixin):
    """Tracks recently inserted assets per user and per project."""

    __tablename__ = "recent_asset_usages"
    __table_args__ = (
        UniqueConstraint("user_id", "project_id", "asset_definition_id", name="uq_recent_asset_usage"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    asset_definition_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("asset_definitions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    use_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    last_used_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )


class UserAssetFolderModel(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Personal folder for organizing user-imported or saved 3D assets."""

    __tablename__ = "user_asset_folders"
    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_user_asset_folder_name"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
