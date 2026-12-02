from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from stark_shared_types import AssetParameterFieldSpec, Vector3

from app.schemas.scene import SceneGraphResponse


class LibrarySubcategoryOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    name: str
    asset_count: int = Field(default=0, alias="assetCount")


class LibraryCategoryOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    name: str
    description: str
    asset_count: int = Field(default=0, alias="assetCount")
    subcategories: list[LibrarySubcategoryOut] = Field(default_factory=list)


class LibraryCategoriesResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    categories: list[LibraryCategoryOut]
    total_assets: int = Field(alias="totalAssets")


class LibraryVariantOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    name: str
    overrides: dict[str, Any] = Field(default_factory=dict)


class LibraryAssetOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: UUID
    slug: str
    name: str
    description: str
    category_id: str = Field(alias="categoryId")
    subcategory_id: str | None = Field(default=None, alias="subcategoryId")
    asset_type: str = Field(alias="assetType")
    geometry_type: str = Field(alias="geometryType")
    version: int = 1
    default_dimensions: dict[str, float] = Field(default_factory=dict, alias="defaultDimensions")
    parameter_schema: list[AssetParameterFieldSpec] = Field(default_factory=list, alias="parameterSchema")
    default_parameters: dict[str, Any] = Field(default_factory=dict, alias="defaultParameters")
    default_material: dict[str, Any] = Field(default_factory=dict, alias="defaultMaterial")
    material_slots: list[dict[str, Any]] = Field(default_factory=list, alias="materialSlots")
    variants: list[LibraryVariantOut] = Field(default_factory=list)
    polygon_count: int = Field(default=0, alias="polygonCount")
    lod_levels: list[str] = Field(default_factory=lambda: ["high", "medium", "low"], alias="lodLevels")
    lod_triangle_counts: dict[str, int] = Field(default_factory=dict, alias="lodTriangleCounts")
    pivot: str = "center"
    bounding_box: dict[str, Any] | None = Field(default=None, alias="boundingBox")
    quality: dict[str, Any] = Field(default_factory=dict)
    source_type: str = Field(default="stark_builtin", alias="sourceType")
    license_id: str = Field(default="STARK-BuiltIn-1.0", alias="licenseId")
    license_info: dict[str, Any] = Field(default_factory=dict, alias="licenseInfo")
    popularity_score: int = Field(default=0, alias="popularityScore")
    tags: list[str] = Field(default_factory=list)
    thumbnail_url: str = Field(alias="thumbnailUrl")
    model_url: str = Field(alias="modelUrl")
    is_favorite: bool = Field(default=False, alias="isFavorite")
    recent_use_count: int = Field(default=0, alias="recentUseCount")
    last_used_at: datetime | None = Field(default=None, alias="lastUsedAt")
    created_at: datetime = Field(alias="createdAt")
    updated_at: datetime = Field(alias="updatedAt")


class LibraryAssetListResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    items: list[LibraryAssetOut]
    total: int
    page: int
    page_size: int = Field(alias="pageSize")
    total_pages: int = Field(alias="totalPages")


class UserFavoriteAssetRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    asset_id: UUID = Field(alias="assetId")


class UserFavoriteAssetResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    asset_id: UUID = Field(alias="assetId")
    is_favorite: bool = Field(alias="isFavorite")


class InstantiateLibraryAssetRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    asset_id: UUID = Field(alias="assetId")
    name: str | None = Field(default=None, min_length=1, max_length=255)
    parent_id: UUID | None = Field(default=None, alias="parentId")
    variant_id: str | None = Field(default=None, alias="variantId")
    lod: Literal["high", "medium", "low"] = "high"
    position: Vector3 | None = None
    rotation_deg: Vector3 | None = Field(default=None, alias="rotationDeg")
    parametric_config: dict[str, Any] | None = Field(default=None, alias="parametricConfig")
    material_overrides: dict[str, Any] | None = Field(default=None, alias="materialOverrides")
    instance_properties: dict[str, Any] | None = Field(default=None, alias="instanceProperties")


class InstantiateLibraryAssetResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    inserted_node_id: UUID = Field(alias="insertedNodeId")
    asset_definition_id: UUID = Field(alias="assetDefinitionId")
    scene_graph: SceneGraphResponse = Field(alias="sceneGraph")
