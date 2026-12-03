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


class CustomMaterialLayerOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    name: str
    enabled: bool = True
    blend_weight: float = Field(default=0.5, ge=0.0, le=1.0, alias="blendWeight")
    color_hex: str | None = Field(default=None, alias="colorHex")
    roughness: float | None = Field(default=None, ge=0.0, le=1.0)
    metallic: float | None = Field(default=None, ge=0.0, le=1.0)
    opacity: float | None = Field(default=None, ge=0.05, le=1.0)


class CustomMaterialPresetEntry(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    name: str
    base_color_hex: str = Field(default="#cbd5e1", alias="baseColorHex")
    roughness: float = Field(default=0.55, ge=0.0, le=1.0)
    metallic: float = Field(default=0.05, ge=0.0, le=1.0)
    opacity: float = Field(default=1.0, ge=0.05, le=1.0)
    emissive_hex: str = Field(default="#000000", alias="emissiveHex")
    emissive_intensity: float = Field(default=0.0, ge=0.0, le=10.0, alias="emissiveIntensity")
    normal_scale: float = Field(default=1.0, ge=0.0, le=4.0, alias="normalScale")
    ao_intensity: float = Field(default=1.0, ge=0.0, le=2.0, alias="aoIntensity")
    double_sided: bool = Field(default=True, alias="doubleSided")
    material_id: str | None = Field(default=None, alias="materialId")
    use_textures: bool = Field(default=True, alias="useTextures")
    uv_scale: list[float] = Field(default_factory=lambda: [1.0, 1.0], alias="uvScale")
    uv_rotation_deg: float = Field(default=0.0, alias="uvRotationDeg")
    custom_textures: dict[str, str] = Field(default_factory=dict, alias="customTextures")
    layers: list[CustomMaterialLayerOut] = Field(default_factory=list)


class ProjectColorPaletteEntry(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    name: str
    colors: list[str]


class ProjectPalettesResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    custom_colors: list[str] = Field(default_factory=list, alias="customColors")
    palettes: list[ProjectColorPaletteEntry] = Field(default_factory=list)
    custom_materials: list[CustomMaterialPresetEntry] = Field(
        default_factory=list, alias="customMaterials"
    )


class UpdateProjectPalettesRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    custom_colors: list[str] | None = Field(default=None, alias="customColors")
    palettes: list[ProjectColorPaletteEntry] | None = None
    custom_materials: list[CustomMaterialPresetEntry] | None = Field(
        default=None, alias="customMaterials"
    )


class CustomTextureUploadResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    texture_id: str = Field(alias="textureId")
    url: str
    filename: str
    format: str
    width: int
    height: int


class DesignKitEntry(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    name: str
    description: str = ""
    is_built_in: bool = Field(default=False, alias="isBuiltIn")
    palette_colors: list[str] = Field(default_factory=list, alias="paletteColors")
    wall_material_id: str = Field(default="mat.plaster", alias="wallMaterialId")
    floor_material_id: str = Field(default="mat.light_oak", alias="floorMaterialId")
    accent_material_id: str = Field(default="mat.stainless_steel", alias="accentMaterialId")
    preferred_unit: str = Field(default="meter", alias="preferredUnit")
    typography: str = "Inter / JetBrains Mono"
    naming_prefix: str = Field(default="MOD", alias="namingPrefix")
    component_slugs: list[str] = Field(default_factory=list, alias="componentSlugs")


class DesignKitListResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    kits: list[DesignKitEntry]
    active_kit_id: str | None = Field(default=None, alias="activeKitId")
    project_style: dict[str, Any] = Field(default_factory=dict, alias="projectStyle")


class CreateDesignKitRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    palette_colors: list[str] = Field(default_factory=list, alias="paletteColors")
    wall_material_id: str = Field(default="mat.plaster", alias="wallMaterialId")
    floor_material_id: str = Field(default="mat.light_oak", alias="floorMaterialId")
    accent_material_id: str = Field(default="mat.stainless_steel", alias="accentMaterialId")
    preferred_unit: str = Field(default="meter", alias="preferredUnit")
    typography: str = Field(default="Inter / JetBrains Mono", max_length=120)
    naming_prefix: str = Field(default="CUSTOM", max_length=32, alias="namingPrefix")
    component_slugs: list[str] = Field(default_factory=list, alias="componentSlugs")


class ApplyDesignKitRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    kit_id: str = Field(alias="kitId")
    preserve_custom_materials: bool = Field(default=True, alias="preserveCustomMaterials")
