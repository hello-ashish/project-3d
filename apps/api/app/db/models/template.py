from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class SceneTemplateModel(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Built-in or user-owned reusable 3D design template containing editable scene object blueprints."""

    __tablename__ = "scene_templates"

    slug: Mapped[str | None] = mapped_column(String(160), nullable=True, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_kind: Mapped[str] = mapped_column(String(32), nullable=False, default="built_in", index=True)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    is_public: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    unit_system: Mapped[str] = mapped_column(String(24), nullable=False, default="meter")
    coordinate_convention: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    dimensions: Mapped[dict[str, float]] = mapped_column(JSONB, nullable=False, default=dict)
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    included_objects: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    estimated_complexity: Mapped[str] = mapped_column(String(32), nullable=False, default="medium")
    tags: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    use_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    metadata_json: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, nullable=False, default=dict)
