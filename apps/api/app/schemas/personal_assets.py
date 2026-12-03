from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from stark_shared_types import LengthUnit

from app.schemas.library import LibraryAssetOut
from app.schemas.scene import SceneGraphResponse


class Inspect3DModelResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    staging_key: str = Field(alias="stagingKey")
    filename: str
    format: str
    representation_kind: str = Field(alias="representationKind")
    file_size_bytes: int = Field(alias="fileSizeBytes")
    mesh_count: int = Field(alias="meshCount")
    vertex_count: int = Field(alias="vertexCount")
    triangle_count: int = Field(alias="triangleCount")
    material_count: int = Field(alias="materialCount")
    texture_count: int = Field(alias="textureCount")
    has_textures: bool = Field(alias="hasTextures")
    has_normals: bool = Field(alias="hasNormals")
    invalid_normal_count: int = Field(alias="invalidNormalCount")
    dimensions: dict[str, float]
    bounds: dict[str, Any]
    warnings: list[str] = Field(default_factory=list)
    valid: bool = True


class Import3DModelConfigRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    staging_key: str = Field(alias="stagingKey")
    filename: str
    format: str
    name: str = Field(min_length=1, max_length=255)
    category: str = Field(default="custom")
    unit_system: LengthUnit = Field(default="meter", alias="unitSystem")
    scale: float = Field(default=1.0, gt=0.0, le=1000.0)
    forward_axis: Literal["+Z", "-Z", "+X", "-X"] = Field(default="+Z", alias="forwardAxis")
    up_axis: Literal["+Y", "+Z", "-Y"] = Field(default="+Y", alias="upAxis")
    pivot_mode: Literal["center", "bottom_center", "origin"] = Field(default="center", alias="pivotMode")
    preserve_materials: bool = Field(default=True, alias="preserveMaterials")
    preserve_textures: bool = Field(default=True, alias="preserveTextures")
    save_to_personal_library: bool = Field(default=True, alias="saveToPersonalLibrary")
    folder_id: UUID | None = Field(default=None, alias="folderId")
    repair_normals: bool = Field(default=False, alias="repairNormals")
    remove_duplicates: bool = Field(default=False, alias="removeDuplicates")
    simplify_ratio: float | None = Field(default=None, ge=0.1, le=1.0, alias="simplifyRatio")
    compress_textures: bool = Field(default=False, alias="compressTextures")
    generate_lods: bool = Field(default=False, alias="generateLods")


class Import3DModelResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    inserted_node_id: UUID = Field(alias="insertedNodeId")
    asset_definition_id: UUID | None = Field(default=None, alias="assetDefinitionId")
    scene_graph: SceneGraphResponse = Field(alias="sceneGraph")


class SaveNodeAsAssetRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    node_ids: list[UUID] = Field(min_length=1, alias="nodeIds")
    name: str = Field(min_length=1, max_length=255)
    description: str = Field(default="", max_length=2000)
    category: str = Field(default="custom")
    folder_id: UUID | None = Field(default=None, alias="folderId")
    tags: list[str] = Field(default_factory=list)
    convert_selection_to_component: bool = Field(default=True, alias="convertSelectionToComponent")


class UserAssetFolderOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True, from_attributes=True)

    id: UUID
    name: str
    asset_count: int = Field(default=0, alias="assetCount")
    created_at: datetime = Field(alias="createdAt")
    updated_at: datetime = Field(alias="updatedAt")


class PersonalAssetItemOut(LibraryAssetOut):
    folder_id: UUID | None = Field(default=None, alias="folderId")
    source_format: str | None = Field(default=None, alias="sourceFormat")
    original_storage_key: str | None = Field(default=None, alias="originalStorageKey")


class PersonalAssetListResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    folders: list[UserAssetFolderOut]
    items: list[PersonalAssetItemOut]
    total: int


class UpdatePersonalAssetRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    category: str | None = None
    folder_id: UUID | None = Field(default=None, alias="folderId")
    clear_folder: bool = Field(default=False, alias="clearFolder")
    tags: list[str] | None = None


class CreateAssetFolderRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str = Field(min_length=1, max_length=120)
