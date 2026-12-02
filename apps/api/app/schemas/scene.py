from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from stark_operation_schema import EditOperation
from stark_scene_schema import Scene, SceneNode
from stark_shared_types import (
    ArchitecturalComponentType,
    ArchitecturalMaterialType,
    Representation,
    Transform3D,
    Vector3,
)


class UpdateSceneNodeRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str | None = Field(default=None, min_length=1, max_length=255)
    visible: bool | None = None
    locked: bool | None = None
    parent_id: UUID | None = Field(default=None, alias="parentId")
    clear_parent: bool = Field(default=False, alias="clearParent")
    transform: Transform3D | None = None
    sort_order: int | None = Field(default=None, alias="sortOrder")


class CreateGroupNodeRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str = Field(min_length=1, max_length=255)
    parent_id: UUID | None = Field(default=None, alias="parentId")


class CreateAnnotationRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    label: str = Field(min_length=1, max_length=160)
    note: str | None = Field(default=None, max_length=1000)
    position: Vector3
    parent_id: UUID | None = Field(default=None, alias="parentId")
    scale_status: str | None = Field(default=None, alias="scaleStatus")


class GeometryEditRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    operation: Literal[
        "delete_points",
        "hide_points",
        "reveal_points",
        "crop",
        "duplicate",
        "merge",
        "split",
        "recalculate_normals",
        "remove_noise",
        "voxel_downsample",
        "transform_points",
        "recolor",
    ]
    node_id: UUID | None = Field(default=None, alias="nodeId")
    node_ids: list[UUID] = Field(default_factory=list, alias="nodeIds")
    indices: list[int] = Field(default_factory=list)
    min_bound: list[float] | None = Field(default=None, alias="minBound")
    max_bound: list[float] | None = Field(default=None, alias="maxBound")
    nb_neighbors: int = Field(default=20, ge=4, le=100, alias="nbNeighbors")
    std_ratio: float = Field(default=2.0, ge=0.5, le=5.0, alias="stdRatio")
    voxel_size: float = Field(default=0.05, gt=0.0, le=5.0, alias="voxelSize")
    transform: Transform3D | None = None
    color_rgb: list[float] | None = Field(default=None, alias="colorRgb")
    new_name: str | None = Field(default=None, alias="newName")


class SceneGraphResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    scene: Scene
    nodes: list[SceneNode]
    representations: list[Representation]
    operations: list[EditOperation]
    can_undo: bool = Field(alias="canUndo")
    can_redo: bool = Field(alias="canRedo")


class CreateArchitecturalComponentRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    component_type: ArchitecturalComponentType = Field(alias="componentType")
    name: str | None = Field(default=None, min_length=1, max_length=255)
    width: float = Field(default=1.4, gt=0.05, le=100.0)
    height: float = Field(default=1.4, gt=0.05, le=100.0)
    thickness: float = Field(default=0.2, gt=0.02, le=50.0)
    position: Vector3 = Field(default_factory=Vector3)
    rotation_deg: Vector3 = Field(default_factory=Vector3, alias="rotationDeg")
    material: ArchitecturalMaterialType = "painted_wall"
    color_rgb: list[float] | None = Field(default=None, alias="colorRgb")
    parent_id: UUID | None = Field(default=None, alias="parentId")
    variant: str = "modern"


class UpdateArchitecturalComponentRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    component_type: ArchitecturalComponentType | None = Field(default=None, alias="componentType")
    name: str | None = Field(default=None, min_length=1, max_length=255)
    width: float | None = Field(default=None, gt=0.05, le=100.0)
    height: float | None = Field(default=None, gt=0.05, le=100.0)
    thickness: float | None = Field(default=None, gt=0.02, le=50.0)
    position: Vector3 | None = None
    rotation_deg: Vector3 | None = Field(default=None, alias="rotationDeg")
    material: ArchitecturalMaterialType | None = None
    color_rgb: list[float] | None = Field(default=None, alias="colorRgb")
    variant: str | None = None


class UpdateNodeParametersRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    parametric_config: dict[str, Any] = Field(alias="parametricConfig")
    material_overrides: dict[str, Any] | None = Field(default=None, alias="materialOverrides")
    name: str | None = Field(default=None, min_length=1, max_length=255)
    transform: Transform3D | None = None


class AddWallOpeningRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    type: Literal["door", "window"] = "window"
    x_offset: float = Field(default=0.0, alias="xOffset")
    sill_height: float | None = Field(default=None, alias="sillHeight")
    width: float = Field(default=1.1, gt=0.1, le=20.0)
    height: float = Field(default=1.1, gt=0.1, le=15.0)
    panes: int = Field(default=2, ge=1, le=4)
    frame_thickness: float = Field(default=0.06, gt=0.01, le=0.25, alias="frameThickness")
    opening_direction: str = Field(default="inward_right", alias="openingDirection")


class DuplicateNodeRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    offset: Vector3 | None = None
    name: str | None = Field(default=None, min_length=1, max_length=255)


class GroupNodesRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    node_ids: list[UUID] = Field(min_length=1, alias="nodeIds")
    name: str = Field(default="Group", min_length=1, max_length=255)


class UngroupNodeRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    group_node_id: UUID = Field(alias="groupNodeId")


class BatchTransformItem(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    node_id: UUID = Field(alias="nodeId")
    transform: Transform3D


class BatchTransformRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    updates: list[BatchTransformItem] = Field(min_length=1)


class AlignDistributeRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    node_ids: list[UUID] = Field(min_length=2, alias="nodeIds")
    mode: Literal[
        "left",
        "right",
        "front",
        "back",
        "top",
        "bottom",
        "center_x",
        "center_y",
        "center_z",
        "distribute_x",
        "distribute_y",
        "distribute_z",
    ]
