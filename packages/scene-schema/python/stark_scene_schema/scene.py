from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from stark_shared_types import (
    BoundingBox3D,
    CoordinateConventionSpec,
    Transform3D,
)

SceneNodeType = Literal[
    "group",
    "mesh",
    "point_cloud",
    "spatial_graph",
    "gaussian_splat",
    "camera",
    "light",
    "annotation",
    "reference_frame",
]


class SceneNode(BaseModel):
    model_config = ConfigDict(populate_by_name=True, from_attributes=True)

    id: UUID
    scene_id: UUID = Field(alias="sceneId")
    parent_id: UUID | None = Field(default=None, alias="parentId")
    name: str
    node_type: SceneNodeType = Field(alias="nodeType")
    transform: Transform3D = Field(default_factory=Transform3D)
    visible: bool = True
    locked: bool = False
    representation_id: UUID | None = Field(default=None, alias="representationId")
    asset_definition_id: UUID | None = Field(default=None, alias="assetDefinitionId")
    asset_version: int | None = Field(default=None, ge=1, alias="assetVersion")
    geometry_type: str | None = Field(default=None, alias="geometryType")
    parametric_config: dict[str, Any] | None = Field(default=None, alias="parametricConfig")
    material_overrides: dict[str, Any] | None = Field(default=None, alias="materialOverrides")
    instance_properties: dict[str, Any] | None = Field(default=None, alias="instanceProperties")
    bounds: BoundingBox3D | None = None
    sort_order: int = Field(default=0, alias="sortOrder")
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(alias="createdAt")
    updated_at: datetime = Field(alias="updatedAt")


class Scene(BaseModel):
    model_config = ConfigDict(populate_by_name=True, from_attributes=True)

    id: UUID
    project_id: UUID = Field(alias="projectId")
    name: str
    description: str | None = None
    root_node_id: UUID | None = Field(default=None, alias="rootNodeId")
    coordinate_convention: CoordinateConventionSpec = Field(
        default_factory=CoordinateConventionSpec,
        alias="coordinateConvention",
    )
    bounds: BoundingBox3D | None = None
    active_version_id: UUID | None = Field(default=None, alias="activeVersionId")
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(alias="createdAt")
    updated_at: datetime = Field(alias="updatedAt")
