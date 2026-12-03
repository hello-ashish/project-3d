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

    type: Literal["door", "window", "opening"] = "window"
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


class PasteNodeSnapshotItem(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    source_id: UUID | None = Field(default=None, alias="sourceId")
    parent_id: UUID | None = Field(default=None, alias="parentId")
    name: str = Field(min_length=1, max_length=255)
    node_type: str = Field(default="mesh", alias="nodeType")
    transform: Transform3D = Field(default_factory=Transform3D)
    visible: bool = True
    locked: bool = False
    representation_id: UUID | None = Field(default=None, alias="representationId")
    asset_definition_id: UUID | None = Field(default=None, alias="assetDefinitionId")
    asset_version: int | None = Field(default=None, alias="assetVersion")
    geometry_type: str | None = Field(default=None, alias="geometryType")
    parametric_config: dict[str, Any] | None = Field(default=None, alias="parametricConfig")
    material_overrides: dict[str, Any] | None = Field(default=None, alias="materialOverrides")
    instance_properties: dict[str, Any] | None = Field(default=None, alias="instanceProperties")
    bounds: dict[str, Any] | None = None
    sort_order: int = Field(default=25, alias="sortOrder")
    metadata: dict[str, Any] = Field(default_factory=dict)


class PasteNodesRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    items: list[PasteNodeSnapshotItem] = Field(min_length=1)
    offset: Vector3 = Field(default_factory=lambda: Vector3(x=0.6, y=0.0, z=0.6))


class ReplaceNodeAssetRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    library_asset_id: UUID = Field(alias="libraryAssetId")
    preserve_name: bool = Field(default=False, alias="preserveName")
    preserve_materials: bool = Field(default=True, alias="preserveMaterials")
    variant_id: str | None = Field(default=None, alias="variantId")


class ReplaceAllComponentInstancesRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    source_asset_definition_id: UUID = Field(alias="sourceAssetDefinitionId")
    target_library_asset_id: UUID = Field(alias="targetLibraryAssetId")
    preserve_materials: bool = Field(default=True, alias="preserveMaterials")


class CreateFloorplanWallRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    ax: float
    az: float
    bx: float
    bz: float
    height: float = Field(default=2.8, ge=0.4, le=12.0)
    thickness: float = Field(default=0.18, ge=0.05, le=1.5)
    interior: bool = False
    material: str = Field(default="painted_wall", max_length=64)
    elevation: float = Field(default=0.0, ge=-20.0, le=50.0)
    floor_level: int = Field(default=0, alias="floorLevel", ge=-5, le=20)
    name: str | None = Field(default=None, max_length=255)


class CreateFloorplanRoomRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    center_x: float = Field(default=0.0, alias="centerX")
    center_z: float = Field(default=0.0, alias="centerZ")
    width: float = Field(default=5.0, gt=0.5, le=80.0)
    depth: float = Field(default=4.0, gt=0.5, le=80.0)
    wall_height: float = Field(default=2.8, gt=0.4, le=12.0, alias="wallHeight")
    wall_thickness: float = Field(default=0.18, ge=0.05, le=1.5, alias="wallThickness")
    elevation: float = Field(default=0.0, ge=-20.0, le=50.0)
    floor_level: int = Field(default=0, alias="floorLevel", ge=-5, le=20)
    room_type: str | None = Field(default=None, alias="roomType", max_length=64)
    floor_material: str = Field(default="wood", alias="floorMaterial", max_length=64)
    wall_material: str = Field(default="painted_wall", alias="wallMaterial", max_length=64)
    include_ceiling: bool = Field(default=False, alias="includeCeiling")
    polygon_points: list[list[float] | dict[str, float]] | None = Field(default=None, alias="polygonPoints")
    name: str = Field(default="Room", min_length=1, max_length=160)


class SplitFloorplanWallRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    split_t: float = Field(default=0.5, gt=0.1, lt=0.9, alias="splitT")


class BooleanCsgRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    primary_node_id: UUID = Field(alias="primaryNodeId")
    secondary_node_id: UUID = Field(alias="secondaryNodeId")
    operation: Literal["union", "subtract", "intersect"] = "subtract"
    delete_inputs: bool = Field(default=True, alias="deleteInputs")
    name: str | None = Field(default=None, max_length=255)


class SyncComponentInstancesRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    override_policy: Literal["preserve_instance_materials", "sync_all"] = Field(
        default="preserve_instance_materials", alias="overridePolicy"
    )


class SwitchVariantRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    variant_id: str = Field(min_length=1, max_length=120, alias="variantId")
    preserve_custom_material: bool = Field(default=True, alias="preserveCustomMaterial")


class ComponentVariantSpec(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str = Field(min_length=1, max_length=120)
    name: str = Field(min_length=1, max_length=160)
    overrides: dict[str, Any] = Field(default_factory=dict)


class UpdateMasterComponentRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    default_parameters: dict[str, Any] | None = Field(default=None, alias="defaultParameters")
    default_material: dict[str, Any] | None = Field(default=None, alias="defaultMaterial")
    variants: list[ComponentVariantSpec] | None = None
    component_parts: list[dict[str, Any]] | None = Field(default=None, alias="componentParts")
    add_primitive_part: dict[str, Any] | None = Field(default=None, alias="addPrimitivePart")
    remove_part_id: str | None = Field(default=None, alias="removePartId")
    propagate_to_scene: bool = Field(default=True, alias="propagateToScene")
    override_policy: Literal["preserve_instance_materials", "sync_all"] = Field(
        default="preserve_instance_materials", alias="overridePolicy"
    )


class ComponentMasterDetailResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: UUID
    slug: str
    name: str
    description: str
    category_id: str = Field(alias="categoryId")
    geometry_type: str = Field(alias="geometryType")
    source_kind: str = Field(alias="sourceKind")
    source_type: str = Field(alias="sourceType")
    version: int
    is_owner: bool = Field(alias="isOwner")
    is_public: bool = Field(alias="isPublic")
    license_id: str = Field(alias="licenseId")
    provenance: dict[str, Any] = Field(default_factory=dict)
    default_dimensions: dict[str, float] = Field(default_factory=dict, alias="defaultDimensions")
    parameter_schema: list[dict[str, Any]] = Field(default_factory=list, alias="parameterSchema")
    default_parameters: dict[str, Any] = Field(default_factory=dict, alias="defaultParameters")
    default_material: dict[str, Any] = Field(default_factory=dict, alias="defaultMaterial")
    material_slots: list[dict[str, Any]] = Field(default_factory=list, alias="materialSlots")
    variants: list[ComponentVariantSpec] = Field(default_factory=list)
    component_parts: list[dict[str, Any]] = Field(default_factory=list, alias="componentParts")
    thumbnail_url: str = Field(alias="thumbnailUrl")
    created_at: str = Field(alias="createdAt")
    updated_at: str = Field(alias="updatedAt")

