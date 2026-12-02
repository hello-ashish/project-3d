from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from stark_shared_types import LengthUnit, Vector3

from app.schemas.project import ProjectDetailResponse
from app.schemas.scene import SceneGraphResponse

TemplateCategoryId = Literal[
    "architecture",
    "interior",
    "construction",
    "outdoor",
    "mechanical",
]


class TemplateCategoryOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    name: str
    count: int


class TemplateIncludedObjectOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    label: str
    count: int


class TemplateSummaryOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: UUID
    slug: str | None = None
    name: str
    description: str
    category: str
    source_kind: str = Field(alias="sourceKind")
    owner_id: UUID | None = Field(default=None, alias="ownerId")
    is_owner: bool = Field(default=False, alias="isOwner")
    unit_system: LengthUnit = Field(default="meter", alias="unitSystem")
    dimensions: dict[str, float] = Field(default_factory=dict)
    included_objects: list[TemplateIncludedObjectOut] = Field(
        default_factory=list, alias="includedObjects"
    )
    object_count: int = Field(default=0, alias="objectCount")
    estimated_complexity: str = Field(default="medium", alias="estimatedComplexity")
    tags: list[str] = Field(default_factory=list)
    use_count: int = Field(default=0, alias="useCount")
    thumbnail_url: str = Field(alias="thumbnailUrl")
    created_at: datetime = Field(alias="createdAt")
    updated_at: datetime = Field(alias="updatedAt")


class TemplateDetailOut(TemplateSummaryOut):
    coordinate_convention: dict[str, Any] = Field(
        default_factory=dict, alias="coordinateConvention"
    )
    items: list[dict[str, Any]] = Field(default_factory=list)


class TemplateListResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    categories: list[TemplateCategoryOut]
    items: list[TemplateSummaryOut]
    total: int


class TemplatePreflightResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    template_id: UUID = Field(alias="templateId")
    project_id: UUID = Field(alias="projectId")
    coordinate_compatible: bool = Field(alias="coordinateCompatible")
    unit_compatible: bool = Field(alias="unitCompatible")
    template_unit_system: str = Field(alias="templateUnitSystem")
    project_unit_system: str = Field(alias="projectUnitSystem")
    assets_available: bool = Field(alias="assetsAvailable")
    missing_assets: list[str] = Field(default_factory=list, alias="missingAssets")
    scene_is_empty: bool = Field(alias="sceneIsEmpty")
    existing_node_count: int = Field(alias="existingNodeCount")
    overlap_detected: bool = Field(alias="overlapDetected")
    suggested_origin: Vector3 = Field(alias="suggestedOrigin")
    warnings: list[str] = Field(default_factory=list)
    safe_to_insert: bool = Field(alias="safeToInsert")


class InsertTemplateRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    template_id: UUID = Field(alias="templateId")
    placement_origin: Vector3 = Field(
        default_factory=lambda: Vector3(x=0.0, y=0.0, z=0.0),
        alias="placementOrigin",
    )
    wrap_in_group: bool | None = Field(default=None, alias="wrapInGroup")
    group_name: str | None = Field(default=None, max_length=160, alias="groupName")


class InsertTemplateResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    template_id: UUID = Field(alias="templateId")
    inserted_node_ids: list[UUID] = Field(alias="insertedNodeIds")
    inserted_group_id: UUID | None = Field(default=None, alias="insertedGroupId")
    scene_graph: SceneGraphResponse = Field(alias="sceneGraph")


class CreateProjectFromTemplateRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    unit_system: LengthUnit = Field(default="meter", alias="unitSystem")


class SaveAsTemplateRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    category: TemplateCategoryId = "interior"
    scope: Literal["scene", "group", "selection"] = "scene"
    node_ids: list[UUID] = Field(default_factory=list, alias="nodeIds")
    tags: list[str] = Field(default_factory=list)


class UpdateTemplateRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    category: TemplateCategoryId | None = None
    tags: list[str] | None = None


class CreateProjectFromTemplateResponse(ProjectDetailResponse):
    template_id: UUID = Field(alias="templateId")
    inserted_node_count: int = Field(alias="insertedNodeCount")
