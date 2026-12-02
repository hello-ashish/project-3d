from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class MaterialCategoryOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    name: str
    count: int


class MaterialItemOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    name: str
    category: str
    base_color_hex: str = Field(alias="baseColorHex")
    base_color_rgb: list[float] = Field(alias="baseColorRgb")
    roughness: float
    metallic: float
    opacity: float
    pattern: str
    normal_strength: float = Field(alias="normalStrength")
    emissive_hex: str = Field(alias="emissiveHex")
    emissive_intensity: float = Field(alias="emissiveIntensity")
    default_uv_scale: list[float] = Field(alias="defaultUvScale")
    tags: list[str]
    thumbnail_url: str = Field(alias="thumbnailUrl")
    maps: dict[str, str]


class MaterialListResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    categories: list[MaterialCategoryOut]
    items: list[MaterialItemOut]
    total: int


class ApplyMaterialOverrideRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    node_ids: list[UUID] = Field(min_length=1, alias="nodeIds")
    material_id: str | None = Field(default=None, alias="materialId")
    slot_name: str = Field(default="all", alias="slotName")
    restore_original: bool = Field(default=False, alias="restoreOriginal")
    overrides: dict[str, Any] = Field(default_factory=dict)


class ProjectColorPaletteEntry(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    name: str
    colors: list[str]


class ProjectPalettesResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    custom_colors: list[str] = Field(default_factory=list, alias="customColors")
    palettes: list[ProjectColorPaletteEntry] = Field(default_factory=list)


class UpdateProjectPalettesRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    custom_colors: list[str] | None = Field(default=None, alias="customColors")
    palettes: list[ProjectColorPaletteEntry] | None = None
