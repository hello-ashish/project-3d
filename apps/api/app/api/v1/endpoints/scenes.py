from __future__ import annotations

import copy
import uuid
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Response, status
from sqlalchemy import asc, delete as sa_delete, desc, func, select
from sqlalchemy.orm import Session
from stark_operation_schema import EditOperation, GeometryReference, OperationTarget
from stark_scene_schema import Scene, SceneNode
from stark_shared_types import (
    DEFAULT_COORDINATE_CONVENTION,
    CoordinateConventionSpec,
    Quaternion,
    Representation,
    Transform3D,
    Vector3,
)

from app.api.deps import AuthenticatedContext, get_current_user, require_csrf
from app.api.v1.endpoints.projects import _get_authorized_project
from app.core.errors import AppError
from app.db.models import (
    AssetDefinitionModel,
    AssetModel,
    EditOperationModel,
    ProjectModel,
    RepresentationModel,
    SceneModel,
    SceneNodeModel,
    UserModel,
)
from app.db.session import get_db
from app.schemas.scene import (
    AddWallOpeningRequest,
    AlignDistributeRequest,
    BatchTransformRequest,
    BooleanCsgRequest,
    ComponentMasterDetailResponse,
    ComponentVariantSpec,
    CreateAnnotationRequest,
    CreateArchitecturalComponentRequest,
    CreateGroupNodeRequest,
    DuplicateNodeRequest,
    GeometryEditRequest,
    GroupNodesRequest,
    PasteNodesRequest,
    ReplaceAllComponentInstancesRequest,
    ReplaceNodeAssetRequest,
    CreateFloorplanRoomRequest,
    CreateFloorplanWallRequest,
    SceneGraphResponse,
    SplitFloorplanWallRequest,
    SwitchVariantRequest,
    SyncComponentInstancesRequest,
    UngroupNodeRequest,
    UpdateArchitecturalComponentRequest,
    UpdateMasterComponentRequest,
    UpdateNodeParametersRequest,
    UpdateSceneNodeRequest,
)
from app.services.geometry_ops import (
    compute_mesh_measurements,
    crop_point_cloud,
    delete_selected_points,
    merge_point_clouds,
    recalculate_normals,
    recolor_point_cloud,
    remove_noise_outliers,
    split_point_cloud,
    transform_selected_points,
    voxel_downsample_cloud,
)
from app.services.scene_bounds import (
    compute_transformed_world_bounds,
    recompute_node_world_bounds,
)
from app.services.storage import get_storage_adapter

router = APIRouter(prefix="/projects/{project_id}", tags=["scene"])


def _to_scene_schema(model: SceneModel) -> Scene:
    return Scene(
        id=model.id,
        projectId=model.project_id,
        name=model.name,
        description=model.description,
        rootNodeId=model.root_node_id,
        coordinateConvention=CoordinateConventionSpec.model_validate(
            model.coordinate_convention or {}
        ),
        bounds=model.bounds,
        activeVersionId=model.active_version_id,
        metadata=model.metadata_json or {},
        createdAt=model.created_at,
        updatedAt=model.updated_at,
    )


def _to_node_schema(model: SceneNodeModel) -> SceneNode:
    return SceneNode(
        id=model.id,
        sceneId=model.scene_id,
        parentId=model.parent_id,
        name=model.name,
        nodeType=model.node_type,  # type: ignore[arg-type]
        transform=Transform3D.model_validate(model.transform or {}),
        visible=model.visible,
        locked=model.locked,
        representationId=model.representation_id,
        assetDefinitionId=model.asset_definition_id,
        assetVersion=model.asset_version,
        geometryType=model.geometry_type,
        parametricConfig=model.parametric_config,
        materialOverrides=model.material_overrides,
        instanceProperties=model.instance_properties,
        bounds=model.bounds,
        sortOrder=model.sort_order,
        metadata=model.metadata_json or {},
        createdAt=model.created_at,
        updatedAt=model.updated_at,
    )


def _to_rep_schema(model: RepresentationModel) -> Representation:
    return Representation(
        id=model.id,
        projectId=model.project_id,
        sceneId=model.scene_id,
        nodeId=model.node_id,
        sourceRunId=model.source_run_id,
        assetId=model.asset_id,
        kind=model.kind,  # type: ignore[arg-type]
        format=model.format,
        coordinateConvention=CoordinateConventionSpec.model_validate(
            model.coordinate_convention or {}
        ),
        bounds=model.bounds,
        elementCount=model.element_count,
        isPrimary=model.is_primary,
        metadata=model.metadata_json or {},
        createdAt=model.created_at,
        updatedAt=model.updated_at,
    )


def _to_op_schema(model: EditOperationModel) -> EditOperation:
    return EditOperation(
        id=model.id,
        projectId=model.project_id,
        sceneId=model.scene_id,
        versionId=model.version_id,
        sequenceNumber=model.sequence_number,
        operationType=model.operation_type,  # type: ignore[arg-type]
        status=model.status,  # type: ignore[arg-type]
        target=OperationTarget.model_validate(model.target),
        payload=model.payload or {},
        inversePayload=model.inverse_payload,
        originalGeometryRef=(
            GeometryReference.model_validate(model.original_geometry_ref)
            if model.original_geometry_ref
            else None
        ),
        resultGeometryRef=(
            GeometryReference.model_validate(model.result_geometry_ref)
            if model.result_geometry_ref
            else None
        ),
        actorId=model.actor_id,
        createdAt=model.created_at,
        appliedAt=model.applied_at,
    )


def _snapshot_node(node: SceneNodeModel) -> dict[str, Any]:
    return {
        "id": str(node.id),
        "sceneId": str(node.scene_id),
        "parentId": str(node.parent_id) if node.parent_id else None,
        "name": node.name,
        "nodeType": node.node_type,
        "transform": node.transform or Transform3D().model_dump(mode="json"),
        "visible": node.visible,
        "locked": node.locked,
        "representationId": str(node.representation_id) if node.representation_id else None,
        "assetDefinitionId": str(node.asset_definition_id) if node.asset_definition_id else None,
        "assetVersion": node.asset_version,
        "geometryType": node.geometry_type,
        "parametricConfig": node.parametric_config,
        "materialOverrides": node.material_overrides,
        "instanceProperties": node.instance_properties,
        "bounds": node.bounds,
        "sortOrder": node.sort_order,
        "metadata": node.metadata_json or {},
    }


def _restore_node_from_snapshot(db: Session, snap: dict[str, Any]) -> SceneNodeModel:
    node = SceneNodeModel(
        id=UUID(snap["id"]),
        scene_id=UUID(snap["sceneId"]),
        parent_id=UUID(snap["parentId"]) if snap.get("parentId") else None,
        name=snap["name"],
        node_type=snap["nodeType"],
        transform=snap.get("transform") or Transform3D().model_dump(mode="json"),
        visible=bool(snap.get("visible", True)),
        locked=bool(snap.get("locked", False)),
        representation_id=(
            UUID(snap["representationId"]) if snap.get("representationId") else None
        ),
        asset_definition_id=(
            UUID(snap["assetDefinitionId"]) if snap.get("assetDefinitionId") else None
        ),
        asset_version=int(snap["assetVersion"]) if snap.get("assetVersion") is not None else None,
        geometry_type=snap.get("geometryType"),
        parametric_config=snap.get("parametricConfig"),
        material_overrides=snap.get("materialOverrides"),
        instance_properties=snap.get("instanceProperties"),
        bounds=snap.get("bounds"),
        sort_order=int(snap.get("sortOrder", 0)),
        metadata_json=snap.get("metadata") or {},
    )
    db.add(node)
    return node


def _get_active_scene(db: Session, project: ProjectModel) -> SceneModel:
    scene: SceneModel | None = None
    if project.active_scene_id is not None:
        scene = db.scalar(
            select(SceneModel).where(
                SceneModel.id == project.active_scene_id,
                SceneModel.project_id == project.id,
            )
        )
    if scene is None:
        scene = db.scalar(
            select(SceneModel)
            .where(SceneModel.project_id == project.id)
            .order_by(asc(SceneModel.created_at))
        )
    if scene is None:
        raise AppError("Active scene not found.", code="SCENE_NOT_FOUND", status_code=404)
    return scene


def _build_scene_graph_response(
    db: Session, project: ProjectModel, scene: SceneModel
) -> SceneGraphResponse:
    nodes = list(
        db.scalars(
            select(SceneNodeModel)
            .where(SceneNodeModel.scene_id == scene.id)
            .order_by(asc(SceneNodeModel.sort_order), asc(SceneNodeModel.created_at))
        ).all()
    )
    reps = list(
        db.scalars(
            select(RepresentationModel)
            .where(RepresentationModel.scene_id == scene.id)
            .order_by(asc(RepresentationModel.created_at))
        ).all()
    )
    ops = list(
        db.scalars(
            select(EditOperationModel)
            .where(EditOperationModel.scene_id == scene.id)
            .order_by(desc(EditOperationModel.sequence_number))
            .limit(80)
        ).all()
    )
    can_undo = any(op.status == "applied" for op in ops)
    can_redo = any(op.status == "reverted" for op in ops)

    return SceneGraphResponse(
        scene=_to_scene_schema(scene),
        nodes=[_to_node_schema(n) for n in nodes],
        representations=[_to_rep_schema(r) for r in reps],
        operations=[_to_op_schema(o) for o in ops],
        canUndo=can_undo,
        canRedo=can_redo,
    )


def _would_create_cycle(
    db: Session, scene_id: UUID, node_id: UUID, new_parent_id: UUID
) -> bool:
    if new_parent_id == node_id:
        return True
    nodes = db.scalars(
        select(SceneNodeModel).where(SceneNodeModel.scene_id == scene_id)
    ).all()
    parent_map = {n.id: n.parent_id for n in nodes}
    cursor: UUID | None = new_parent_id
    visited: set[UUID] = set()
    while cursor is not None:
        if cursor == node_id or cursor in visited:
            return True
        visited.add(cursor)
        cursor = parent_map.get(cursor)
    return False


def _apply_node_patch(node: SceneNodeModel, patch: dict[str, Any]) -> None:
    if "name" in patch:
        node.name = str(patch["name"])
    if "visible" in patch:
        node.visible = bool(patch["visible"])
    if "locked" in patch:
        node.locked = bool(patch["locked"])
    if "sortOrder" in patch:
        node.sort_order = int(patch["sortOrder"])
    if "parentId" in patch:
        raw_parent = patch["parentId"]
        node.parent_id = UUID(raw_parent) if raw_parent else None
    if "transform" in patch:
        node.transform = patch["transform"]
    if "representationId" in patch:
        raw_rep = patch["representationId"]
        node.representation_id = UUID(raw_rep) if raw_rep else None
    if "assetDefinitionId" in patch:
        raw_def = patch["assetDefinitionId"]
        node.asset_definition_id = UUID(raw_def) if raw_def else None
    if "assetVersion" in patch:
        node.asset_version = int(patch["assetVersion"]) if patch["assetVersion"] is not None else None
    if "geometryType" in patch:
        node.geometry_type = patch["geometryType"]
    if "parametricConfig" in patch:
        node.parametric_config = patch["parametricConfig"]
    if "materialOverrides" in patch:
        node.material_overrides = patch["materialOverrides"]
    if "instanceProperties" in patch:
        node.instance_properties = patch["instanceProperties"]
    if "bounds" in patch:
        node.bounds = patch["bounds"]
    if "metadata" in patch:
        node.metadata_json = patch["metadata"]
    if "hiddenPointIndices" in patch:
        meta = dict(node.metadata_json or {})
        meta["hiddenPointIndices"] = patch["hiddenPointIndices"]
        node.metadata_json = meta
    node.updated_at = datetime.now(timezone.utc)


def _record_operation(
    *,
    db: Session,
    project: ProjectModel,
    scene: SceneModel,
    user_id: UUID,
    op_type: str,
    target: OperationTarget,
    payload: dict[str, Any],
    inverse_payload: dict[str, Any],
    original_geom_ref: dict[str, Any] | None = None,
    result_geom_ref: dict[str, Any] | None = None,
) -> EditOperationModel:
    now = datetime.now(timezone.utc)

    # Clear reverted redo branch
    reverted_ops = db.scalars(
        select(EditOperationModel).where(
            EditOperationModel.scene_id == scene.id,
            EditOperationModel.status == "reverted",
        )
    ).all()
    for rev in reverted_ops:
        db.delete(rev)

    max_seq = (
        db.scalar(
            select(func.max(EditOperationModel.sequence_number)).where(
                EditOperationModel.scene_id == scene.id
            )
        )
        or 0
    )

    op = EditOperationModel(
        project_id=project.id,
        scene_id=scene.id,
        sequence_number=int(max_seq) + 1,
        operation_type=op_type,
        status="applied",
        target=target.model_dump(mode="json", by_alias=True),
        payload=payload,
        inverse_payload=inverse_payload,
        original_geometry_ref=original_geom_ref,
        result_geometry_ref=result_geom_ref,
        actor_id=str(user_id),
        applied_at=now,
    )
    db.add(op)
    db.flush()
    project.updated_at = now
    scene.updated_at = now
    db.add(project)
    db.add(scene)
    return op


def _persist_new_ply_representation(
    *,
    db: Session,
    project: ProjectModel,
    scene: SceneModel,
    source_rep: RepresentationModel | None,
    ply_bytes: bytes,
    bounds: dict[str, Any] | None,
    element_count: int,
    label: str,
    op_tag: str,
) -> tuple[AssetModel, RepresentationModel]:
    storage = get_storage_adapter()
    asset_id = uuid.uuid4()
    storage_key = f"projects/{project.id}/edits/{asset_id}/geometry.ply"
    storage.put_bytes(storage_key, ply_bytes, content_type="application/octet-stream")

    new_asset = AssetModel(
        id=asset_id,
        project_id=project.id,
        kind="point_cloud_ply",
        filename=f"{label}.ply",
        content_type="application/octet-stream",
        byte_size=len(ply_bytes),
        storage_backend=storage.backend_name,
        storage_key=storage_key,
        processing_status="ready",
        metadata_json={"editedFrom": str(source_rep.id) if source_rep else None, "operation": op_tag},
    )
    db.add(new_asset)
    db.flush()

    new_rep = RepresentationModel(
        project_id=project.id,
        scene_id=scene.id,
        source_run_id=source_rep.source_run_id if source_rep else None,
        asset_id=new_asset.id,
        kind="point_cloud",
        format="ply",
        coordinate_convention=DEFAULT_COORDINATE_CONVENTION.model_dump(mode="json", by_alias=True),
        bounds=bounds,
        element_count=element_count,
        is_primary=False,
        metadata_json={
            "isEditedGeometry": True,
            "parentRepresentationId": str(source_rep.id) if source_rep else None,
            "operation": op_tag,
        },
    )
    db.add(new_rep)
    db.flush()
    return new_asset, new_rep


def _persist_new_glb_representation(
    *,
    db: Session,
    project: ProjectModel,
    scene: SceneModel,
    source_rep: RepresentationModel | None,
    glb_bytes: bytes,
    bounds: dict[str, Any] | None,
    triangle_count: int,
    label: str,
    op_tag: str,
) -> tuple[AssetModel, RepresentationModel]:
    storage = get_storage_adapter()
    asset_id = uuid.uuid4()
    storage_key = f"projects/{project.id}/designs/{asset_id}/model.glb"
    storage.put_bytes(storage_key, glb_bytes, content_type="model/gltf-binary")

    new_asset = AssetModel(
        id=asset_id,
        project_id=project.id,
        kind="mesh_glb",
        filename=f"{label}.glb",
        content_type="model/gltf-binary",
        byte_size=len(glb_bytes),
        storage_backend=storage.backend_name,
        storage_key=storage_key,
        processing_status="ready",
        metadata_json={"editedFrom": str(source_rep.id) if source_rep else None, "operation": op_tag},
    )
    db.add(new_asset)
    db.flush()

    new_rep = RepresentationModel(
        project_id=project.id,
        scene_id=scene.id,
        source_run_id=source_rep.source_run_id if source_rep else None,
        asset_id=new_asset.id,
        kind="triangle_mesh",
        format="glb",
        coordinate_convention=DEFAULT_COORDINATE_CONVENTION.model_dump(mode="json", by_alias=True),
        bounds=bounds,
        element_count=triangle_count,
        is_primary=False,
        metadata_json={
            "isProceduralDesign": True,
            "scaleStatus": "calibrated",
            "parentRepresentationId": str(source_rep.id) if source_rep else None,
            "operation": op_tag,
        },
    )
    db.add(new_rep)
    db.flush()
    return new_asset, new_rep


def _load_node_ply_bytes(
    db: Session, project_id: UUID, node: SceneNodeModel
) -> tuple[RepresentationModel, AssetModel, bytes]:
    if not node.representation_id:
        raise AppError(
            f"Node '{node.name}' does not have an attached geometry representation.",
            code="NO_REPRESENTATION",
            status_code=400,
        )
    row = db.execute(
        select(RepresentationModel, AssetModel)
        .join(AssetModel, AssetModel.id == RepresentationModel.asset_id)
        .where(
            RepresentationModel.id == node.representation_id,
            RepresentationModel.project_id == project_id,
        )
    ).first()
    if row is None:
        raise AppError("Node representation not found.", code="REPRESENTATION_NOT_FOUND", status_code=404)
    rep, asset = row
    if rep.format.lower() != "ply":
        raise AppError(
            f"Geometry editing currently requires PLY format; got '{rep.format}'.",
            code="UNSUPPORTED_GEOMETRY_FORMAT",
            status_code=400,
        )
    raw = get_storage_adapter().get_bytes(asset.storage_key)
    return rep, asset, raw


@router.get(
    "/scene",
    response_model=SceneGraphResponse,
    summary="Fetch active scene hierarchy, representations, and edit operations",
)
def get_active_scene_graph(
    project_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    project, _ = _get_authorized_project(
        db=db, project_id=project_id, user_id=current_user.id
    )
    scene = _get_active_scene(db, project)
    return _build_scene_graph_response(db, project, scene)


@router.post(
    "/scene/groups",
    response_model=SceneGraphResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new group node in the scene hierarchy",
)
def create_scene_group(
    project_id: UUID,
    payload: CreateGroupNodeRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    group = SceneNodeModel(
        scene_id=scene.id,
        parent_id=payload.parent_id,
        name=payload.name.strip(),
        node_type="group",
        transform=Transform3D().model_dump(mode="json"),
        visible=True,
        locked=False,
        sort_order=10,
        metadata_json={},
    )
    db.add(group)
    db.flush()

    snap = _snapshot_node(group)
    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="node.group.create",
        target=OperationTarget(sceneId=scene.id, nodeId=group.id, representationId=None),
        payload={"createdNodeSnapshot": snap},
        inverse_payload={"deleteCreatedNodeId": str(group.id)},
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)


@router.post(
    "/scene/annotations",
    response_model=SceneGraphResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a persistent 3D spatial annotation node",
)
def create_annotation_node(
    project_id: UUID,
    payload: CreateAnnotationRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    transform = Transform3D(translation=payload.position).model_dump(mode="json")
    ann = SceneNodeModel(
        scene_id=scene.id,
        parent_id=payload.parent_id,
        name=payload.label.strip(),
        node_type="annotation",
        transform=transform,
        visible=True,
        locked=False,
        sort_order=50,
        metadata_json={
            "note": payload.note.strip() if payload.note else "",
            "scaleStatus": payload.scale_status or "arbitrary",
        },
    )
    db.add(ann)
    db.flush()

    snap = _snapshot_node(ann)
    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="annotation.create",
        target=OperationTarget(sceneId=scene.id, nodeId=ann.id, representationId=None),
        payload={"createdNodeSnapshot": snap},
        inverse_payload={"deleteCreatedNodeId": str(ann.id)},
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)


@router.patch(
    "/scene/nodes/{node_id}",
    response_model=SceneGraphResponse,
    summary="Update a scene node (visibility, lock, rename, parent, or transform) and record EditOperation",
)
def update_scene_node(
    project_id: UUID,
    node_id: UUID,
    payload: UpdateSceneNodeRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    node = db.scalar(
        select(SceneNodeModel).where(
            SceneNodeModel.id == node_id,
            SceneNodeModel.scene_id == scene.id,
        )
    )
    if node is None:
        raise AppError("Scene node not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)

    mutating_locked_fields = any(
        [
            payload.name is not None,
            payload.transform is not None,
            payload.parent_id is not None,
            payload.clear_parent,
            payload.sort_order is not None,
        ]
    )
    if node.locked and mutating_locked_fields:
        raise AppError(
            f"Node '{node.name}' is locked. Unlock it before editing name, hierarchy, or transform.",
            code="NODE_LOCKED",
            status_code=409,
        )

    forward: dict[str, Any] = {}
    inverse: dict[str, Any] = {}
    op_type = "scene.metadata"

    if payload.name is not None and payload.name.strip() != node.name:
        inverse["name"] = node.name
        forward["name"] = payload.name.strip()
        op_type = "node.rename"

    if payload.visible is not None and payload.visible != node.visible:
        inverse["visible"] = node.visible
        forward["visible"] = payload.visible
        op_type = "node.visibility"

    if payload.locked is not None and payload.locked != node.locked:
        inverse["locked"] = node.locked
        forward["locked"] = payload.locked
        op_type = "node.lock"

    if payload.sort_order is not None and payload.sort_order != node.sort_order:
        inverse["sortOrder"] = node.sort_order
        forward["sortOrder"] = payload.sort_order
        op_type = "node.reparent"

    if payload.clear_parent and node.parent_id is not None:
        inverse["parentId"] = str(node.parent_id)
        forward["parentId"] = None
        op_type = "node.reparent"
    elif payload.parent_id is not None and payload.parent_id != node.parent_id:
        if _would_create_cycle(db, scene.id, node.id, payload.parent_id):
            raise AppError(
                "Cannot reparent a node inside itself or its descendants.",
                code="INVALID_HIERARCHY_CYCLE",
                status_code=400,
            )
        parent_exists = db.scalar(
            select(SceneNodeModel.id).where(
                SceneNodeModel.id == payload.parent_id,
                SceneNodeModel.scene_id == scene.id,
            )
        )
        if parent_exists is None:
            raise AppError("Target parent node not found.", code="PARENT_NOT_FOUND", status_code=404)
        inverse["parentId"] = str(node.parent_id) if node.parent_id else None
        forward["parentId"] = str(payload.parent_id)
        op_type = "node.reparent"

    if payload.transform is not None:
        old_xf = node.transform or Transform3D().model_dump(mode="json")
        new_xf = payload.transform.model_dump(mode="json")
        inverse["transform"] = old_xf
        forward["transform"] = new_xf
        updated_bounds = recompute_node_world_bounds(
            db, node, new_xf, old_transform=old_xf
        )
        if updated_bounds is not None:
            inverse["bounds"] = copy.deepcopy(node.bounds) if node.bounds else None
            forward["bounds"] = updated_bounds
        op_type = "node.transform"

    if forward:
        _apply_node_patch(node, forward)
        db.add(node)
        _record_operation(
            db=db,
            project=project,
            scene=scene,
            user_id=auth.user.id,
            op_type=op_type,
            target=OperationTarget(
                sceneId=scene.id,
                nodeId=node.id,
                representationId=node.representation_id,
            ),
            payload=forward,
            inverse_payload=inverse,
        )
        db.commit()

    return _build_scene_graph_response(db, project, scene)


@router.delete(
    "/scene/nodes/{node_id}",
    response_model=SceneGraphResponse,
    summary="Remove a scene node non-destructively (recording snapshot for undo)",
)
def delete_scene_node(
    project_id: UUID,
    node_id: UUID,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    node = db.scalar(
        select(SceneNodeModel).where(
            SceneNodeModel.id == node_id,
            SceneNodeModel.scene_id == scene.id,
        )
    )
    if node is None:
        raise AppError("Scene node not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)
    if node.locked:
        raise AppError("Unlock node before deleting.", code="NODE_LOCKED", status_code=409)

    all_nodes = list(
        db.scalars(select(SceneNodeModel).where(SceneNodeModel.scene_id == scene.id)).all()
    )
    children_by_parent: dict[UUID | None, list[SceneNodeModel]] = {}
    for candidate in all_nodes:
        children_by_parent.setdefault(candidate.parent_id, []).append(candidate)

    subtree: list[SceneNodeModel] = []
    queue: list[SceneNodeModel] = [node]
    while queue:
        cur = queue.pop(0)
        subtree.append(cur)
        queue.extend(children_by_parent.get(cur.id, []))

    subtree_snaps = [_snapshot_node(item) for item in subtree]
    delete_ids = [s["id"] for s in reversed(subtree_snaps)]
    op_type = "annotation.delete" if node.node_type == "annotation" else "node.delete"
    _delete_nodes_by_ids(db, scene.id, [item.id for item in subtree])
    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type=op_type,
        target=OperationTarget(
            sceneId=scene.id,
            nodeId=node_id,
            nodeIds=[item.id for item in subtree] if len(subtree) > 1 else [],
            representationId=UUID(subtree_snaps[0]["representationId"])
            if subtree_snaps[0]["representationId"]
            else None,
        ),
        payload={"deleteNodeIds": delete_ids},
        inverse_payload={"restoreNodeSnapshots": subtree_snaps},
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)


@router.post(
    "/scene/geometry/edit",
    response_model=SceneGraphResponse,
    summary="Execute a non-destructive 3D geometry edit operation backed by Open3D",
)
def execute_geometry_edit(
    project_id: UUID,
    payload: GeometryEditRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    op_kind = payload.operation

    # Merge operates on multiple nodes
    if op_kind == "merge":
        if len(payload.node_ids) < 2:
            raise AppError("Select at least 2 point-cloud nodes to merge.", code="INVALID_MERGE", status_code=400)
        nodes = list(
            db.scalars(
                select(SceneNodeModel).where(
                    SceneNodeModel.scene_id == scene.id,
                    SceneNodeModel.id.in_(payload.node_ids),
                )
            ).all()
        )
        if len(nodes) < 2:
            raise AppError("Target nodes for merge not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)

        merge_inputs: list[tuple[bytes, dict[str, Any] | None]] = []
        for n in nodes:
            _, _, raw_ply = _load_node_ply_bytes(db, project.id, n)
            merge_inputs.append((raw_ply, n.transform))

        result = merge_point_clouds(merge_inputs)
        _, new_rep = _persist_new_ply_representation(
            db=db,
            project=project,
            scene=scene,
            source_rep=None,
            ply_bytes=result.ply_bytes,
            bounds=result.bounds,
            element_count=result.element_count,
            label=f"merged_{str(uuid.uuid4())[:6]}",
            op_tag="merge",
        )
        merged_node = SceneNodeModel(
            scene_id=scene.id,
            parent_id=nodes[0].parent_id,
            name=payload.new_name or f"Merged Cloud ({result.element_count:,} pts)",
            node_type="point_cloud",
            transform=Transform3D().model_dump(mode="json"),
            visible=True,
            locked=False,
            representation_id=new_rep.id,
            bounds=result.bounds,
            sort_order=20,
            metadata_json={"mergedFromNodeIds": [str(n.id) for n in nodes]},
        )
        db.add(merged_node)
        db.flush()
        new_rep.node_id = merged_node.id
        db.add(new_rep)

        snap = _snapshot_node(merged_node)
        _record_operation(
            db=db,
            project=project,
            scene=scene,
            user_id=auth.user.id,
            op_type="geometry.merge",
            target=OperationTarget(
                sceneId=scene.id,
                nodeId=merged_node.id,
                nodeIds=[n.id for n in nodes],
                representationId=new_rep.id,
            ),
            payload={"createdNodeSnapshot": snap, "stats": result.stats},
            inverse_payload={"deleteCreatedNodeId": str(merged_node.id)},
            result_geom_ref=GeometryReference(
                representationId=new_rep.id,
                assetId=new_rep.asset_id,
                elementCount=result.element_count,
            ).model_dump(mode="json", by_alias=True),
        )
        db.commit()
        return _build_scene_graph_response(db, project, scene)

    # All remaining operations target a primary nodeId
    if not payload.node_id:
        raise AppError("nodeId is required for this geometry operation.", code="MISSING_NODE_ID", status_code=400)

    node = db.scalar(
        select(SceneNodeModel).where(
            SceneNodeModel.id == payload.node_id,
            SceneNodeModel.scene_id == scene.id,
        )
    )
    if node is None:
        raise AppError("Target scene node not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)
    if node.locked and op_kind != "duplicate":
        raise AppError(f"Node '{node.name}' is locked.", code="NODE_LOCKED", status_code=409)

    if op_kind == "duplicate":
        dup_node = SceneNodeModel(
            scene_id=scene.id,
            parent_id=node.parent_id,
            name=payload.new_name or f"{node.name} (Copy)",
            node_type=node.node_type,
            transform=dict(node.transform or Transform3D().model_dump(mode="json")),
            visible=True,
            locked=False,
            representation_id=node.representation_id,
            asset_definition_id=node.asset_definition_id,
            asset_version=node.asset_version,
            geometry_type=node.geometry_type,
            parametric_config=dict(node.parametric_config) if node.parametric_config else None,
            material_overrides=dict(node.material_overrides) if node.material_overrides else None,
            instance_properties=dict(node.instance_properties) if node.instance_properties else None,
            bounds=dict(node.bounds) if node.bounds else None,
            sort_order=node.sort_order + 1,
            metadata_json=dict(node.metadata_json or {}),
        )
        db.add(dup_node)
        db.flush()
        snap = _snapshot_node(dup_node)
        _record_operation(
            db=db,
            project=project,
            scene=scene,
            user_id=auth.user.id,
            op_type="geometry.duplicate",
            target=OperationTarget(
                sceneId=scene.id,
                nodeId=dup_node.id,
                nodeIds=[node.id, dup_node.id],
                representationId=node.representation_id,
            ),
            payload={"createdNodeSnapshot": snap},
            inverse_payload={"deleteCreatedNodeId": str(dup_node.id)},
        )
        db.commit()
        return _build_scene_graph_response(db, project, scene)

    if op_kind == "hide_points":
        if not payload.indices:
            raise AppError("Select points before hiding.", code="NO_POINTS_SELECTED", status_code=400)
        prev_hidden = list((node.metadata_json or {}).get("hiddenPointIndices") or [])
        merged_hidden = sorted(set(prev_hidden).union(int(i) for i in payload.indices))
        _apply_node_patch(node, {"hiddenPointIndices": merged_hidden})
        db.add(node)
        _record_operation(
            db=db,
            project=project,
            scene=scene,
            user_id=auth.user.id,
            op_type="geometry.hide_points",
            target=OperationTarget(
                sceneId=scene.id,
                nodeId=node.id,
                representationId=node.representation_id,
            ),
            payload={"hiddenPointIndices": merged_hidden, "newlyHiddenCount": len(payload.indices)},
            inverse_payload={"hiddenPointIndices": prev_hidden},
        )
        db.commit()
        return _build_scene_graph_response(db, project, scene)

    if op_kind == "reveal_points":
        prev_hidden = list((node.metadata_json or {}).get("hiddenPointIndices") or [])
        _apply_node_patch(node, {"hiddenPointIndices": []})
        db.add(node)
        _record_operation(
            db=db,
            project=project,
            scene=scene,
            user_id=auth.user.id,
            op_type="geometry.reveal_points",
            target=OperationTarget(
                sceneId=scene.id,
                nodeId=node.id,
                representationId=node.representation_id,
            ),
            payload={"hiddenPointIndices": []},
            inverse_payload={"hiddenPointIndices": prev_hidden},
        )
        db.commit()
        return _build_scene_graph_response(db, project, scene)

    # Operations requiring PLY geometry processing via Open3D
    source_rep, source_asset, raw_ply = _load_node_ply_bytes(db, project.id, node)
    orig_ref = GeometryReference(
        representationId=source_rep.id,
        assetId=source_asset.id,
        storageKey=source_asset.storage_key,
        elementCount=source_rep.element_count,
    ).model_dump(mode="json", by_alias=True)

    if op_kind == "split":
        extracted_res, remainder_res = split_point_cloud(raw_ply, payload.indices)
        _, seg_rep = _persist_new_ply_representation(
            db=db,
            project=project,
            scene=scene,
            source_rep=source_rep,
            ply_bytes=extracted_res.ply_bytes,
            bounds=extracted_res.bounds,
            element_count=extracted_res.element_count,
            label=f"split_seg_{str(uuid.uuid4())[:6]}",
            op_tag="split_segment",
        )
        _, rem_rep = _persist_new_ply_representation(
            db=db,
            project=project,
            scene=scene,
            source_rep=source_rep,
            ply_bytes=remainder_res.ply_bytes,
            bounds=remainder_res.bounds,
            element_count=remainder_res.element_count,
            label=f"split_rem_{str(uuid.uuid4())[:6]}",
            op_tag="split_remainder",
        )

        seg_node = SceneNodeModel(
            scene_id=scene.id,
            parent_id=node.parent_id,
            name=payload.new_name or f"{node.name} — Segment ({extracted_res.element_count:,} pts)",
            node_type="point_cloud",
            transform=node.transform or Transform3D().model_dump(mode="json"),
            visible=True,
            locked=False,
            representation_id=seg_rep.id,
            bounds=extracted_res.bounds,
            sort_order=node.sort_order + 1,
            metadata_json={"splitFromNodeId": str(node.id)},
        )
        db.add(seg_node)
        db.flush()
        seg_rep.node_id = seg_node.id
        db.add(seg_rep)

        prev_rep_id = str(source_rep.id)
        prev_bounds = node.bounds
        prev_hidden = list((node.metadata_json or {}).get("hiddenPointIndices") or [])
        _apply_node_patch(
            node,
            {
                "representationId": str(rem_rep.id),
                "bounds": remainder_res.bounds,
                "hiddenPointIndices": [],
            },
        )
        db.add(node)

        seg_snap = _snapshot_node(seg_node)
        _record_operation(
            db=db,
            project=project,
            scene=scene,
            user_id=auth.user.id,
            op_type="geometry.split",
            target=OperationTarget(
                sceneId=scene.id,
                nodeId=node.id,
                nodeIds=[node.id, seg_node.id],
                representationId=rem_rep.id,
            ),
            payload={
                "representationId": str(rem_rep.id),
                "bounds": remainder_res.bounds,
                "hiddenPointIndices": [],
                "createdNodeSnapshot": seg_snap,
            },
            inverse_payload={
                "representationId": prev_rep_id,
                "bounds": prev_bounds,
                "hiddenPointIndices": prev_hidden,
                "deleteCreatedNodeId": str(seg_node.id),
            },
            original_geom_ref=orig_ref,
            result_geom_ref=GeometryReference(
                representationId=rem_rep.id,
                assetId=rem_rep.asset_id,
                storageKey=None,
                elementCount=remainder_res.element_count,
            ).model_dump(mode="json", by_alias=True),
        )
        db.commit()
        return _build_scene_graph_response(db, project, scene)

    # Single-node replacement geometry ops
    if op_kind == "delete_points":
        geom_res = delete_selected_points(
            raw_ply,
            indices=payload.indices or None,
            min_bound=payload.min_bound,
            max_bound=payload.max_bound,
        )
    elif op_kind == "crop":
        geom_res = crop_point_cloud(
            raw_ply,
            indices=payload.indices or None,
            min_bound=payload.min_bound,
            max_bound=payload.max_bound,
        )
    elif op_kind == "recolor":
        if not payload.color_rgb:
            raise AppError("colorRgb is required for recolor.", code="MISSING_COLOR", status_code=400)
        geom_res = recolor_point_cloud(
            raw_ply,
            payload.color_rgb,
            indices=payload.indices or None,
            min_bound=payload.min_bound,
            max_bound=payload.max_bound,
        )
    elif op_kind == "recalculate_normals":
        geom_res = recalculate_normals(raw_ply)
    elif op_kind == "remove_noise":
        geom_res = remove_noise_outliers(
            raw_ply, nb_neighbors=payload.nb_neighbors, std_ratio=payload.std_ratio
        )
    elif op_kind == "voxel_downsample":
        geom_res = voxel_downsample_cloud(raw_ply, voxel_size=payload.voxel_size)
    elif op_kind == "transform_points":
        if payload.transform is None:
            raise AppError("transform is required for transform_points.", code="MISSING_TRANSFORM", status_code=400)
        geom_res = transform_selected_points(
            raw_ply, payload.indices, payload.transform.model_dump(mode="json")
        )
    else:
        raise AppError(f"Unsupported geometry operation: {op_kind}", code="UNSUPPORTED_OPERATION", status_code=400)

    new_asset, new_rep = _persist_new_ply_representation(
        db=db,
        project=project,
        scene=scene,
        source_rep=source_rep,
        ply_bytes=geom_res.ply_bytes,
        bounds=geom_res.bounds,
        element_count=geom_res.element_count,
        label=f"{op_kind}_{str(uuid.uuid4())[:6]}",
        op_tag=op_kind,
    )

    prev_rep_id = str(source_rep.id)
    prev_bounds = node.bounds
    prev_hidden = list((node.metadata_json or {}).get("hiddenPointIndices") or [])

    _apply_node_patch(
        node,
        {
            "representationId": str(new_rep.id),
            "bounds": geom_res.bounds,
            "hiddenPointIndices": [],
        },
    )
    db.add(node)

    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type=f"geometry.{op_kind}",
        target=OperationTarget(
            sceneId=scene.id,
            nodeId=node.id,
            representationId=new_rep.id,
        ),
        payload={
            "representationId": str(new_rep.id),
            "bounds": geom_res.bounds,
            "hiddenPointIndices": [],
            "stats": geom_res.stats,
        },
        inverse_payload={
            "representationId": prev_rep_id,
            "bounds": prev_bounds,
            "hiddenPointIndices": prev_hidden,
        },
        original_geom_ref=orig_ref,
        result_geom_ref=GeometryReference(
            representationId=new_rep.id,
            assetId=new_asset.id,
            storageKey=new_asset.storage_key,
            elementCount=geom_res.element_count,
        ).model_dump(mode="json", by_alias=True),
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)


def _delete_nodes_by_ids(db: Session, scene_id: UUID, node_ids: list[UUID]) -> None:
    if not node_ids:
        return
    id_set = set(node_ids)
    db.execute(
        sa_delete(SceneNodeModel).where(
            SceneNodeModel.scene_id == scene_id,
            SceneNodeModel.id.in_(node_ids),
        )
    )
    for cached_obj in list(db.identity_map.values()):
        if isinstance(cached_obj, SceneNodeModel) and cached_obj.id in id_set:
            db.expunge(cached_obj)
    db.flush()


def _apply_operation_direction(
    db: Session,
    scene: SceneModel,
    op_payload: dict[str, Any],
    target_node_id: str | None,
) -> None:
    if isinstance(op_payload.get("replaceSceneSnapshots"), list):
        db.execute(sa_delete(SceneNodeModel).where(SceneNodeModel.scene_id == scene.id))
        for cached_obj in list(db.identity_map.values()):
            if isinstance(cached_obj, SceneNodeModel) and cached_obj.scene_id == scene.id:
                db.expunge(cached_obj)
        db.flush()

        # Topological pass: create roots first, or strip parentId on pass 1 and link pass 2
        snaps: list[dict[str, Any]] = list(op_payload["replaceSceneSnapshots"])
        created_map: dict[UUID, SceneNodeModel] = {}
        parent_links: list[tuple[SceneNodeModel, UUID]] = []
        for snap in snaps:
            s_copy = dict(snap)
            raw_parent = s_copy.get("parentId")
            s_copy["parentId"] = None
            node_obj = _restore_node_from_snapshot(db, s_copy)
            created_map[node_obj.id] = node_obj
            if raw_parent:
                parent_links.append((node_obj, UUID(str(raw_parent))))
        db.flush()
        for node_obj, p_uuid in parent_links:
            if p_uuid in created_map:
                node_obj.parent_id = p_uuid
                db.add(node_obj)
        db.flush()

    if op_payload.get("createdNodeSnapshot"):
        snap = op_payload["createdNodeSnapshot"]
        existing = db.scalar(
            select(SceneNodeModel).where(SceneNodeModel.id == UUID(snap["id"]))
        )
        if existing is None:
            _restore_node_from_snapshot(db, snap)
            db.flush()

    if isinstance(op_payload.get("restoreNodeSnapshots"), list):
        for snap in op_payload["restoreNodeSnapshots"]:
            existing = db.scalar(
                select(SceneNodeModel).where(SceneNodeModel.id == UUID(snap["id"]))
            )
            if existing is None:
                _restore_node_from_snapshot(db, snap)
                db.flush()

    if isinstance(op_payload.get("multiNodePatch"), list):
        for entry in op_payload["multiNodePatch"]:
            n_id = UUID(str(entry["nodeId"]))
            node = db.scalar(
                select(SceneNodeModel).where(
                    SceneNodeModel.id == n_id,
                    SceneNodeModel.scene_id == scene.id,
                )
            )
            if node is not None:
                _apply_node_patch(node, entry.get("patch") or {})
                db.add(node)
        db.flush()

    if target_node_id:
        node = db.scalar(
            select(SceneNodeModel).where(
                SceneNodeModel.id == UUID(str(target_node_id)),
                SceneNodeModel.scene_id == scene.id,
            )
        )
        if node is not None:
            _apply_node_patch(node, op_payload)
            db.add(node)

    if op_payload.get("deleteCreatedNodeId"):
        del_id = UUID(str(op_payload["deleteCreatedNodeId"]))
        existing = db.scalar(
            select(SceneNodeModel).where(
                SceneNodeModel.id == del_id,
                SceneNodeModel.scene_id == scene.id,
            )
        )
        if existing is not None:
            db.delete(existing)
            db.flush()

    if isinstance(op_payload.get("deleteNodeIds"), list):
        _delete_nodes_by_ids(
            db, scene.id, [UUID(str(raw_id)) for raw_id in op_payload["deleteNodeIds"]]
        )

    if isinstance(op_payload.get("sceneMetadataPatch"), dict):
        scene.metadata_json = copy.deepcopy(op_payload["sceneMetadataPatch"])
        db.add(scene)
        db.flush()

    if isinstance(op_payload.get("assetDefPatch"), dict):
        ad_patch = op_payload["assetDefPatch"]
        raw_ad_id = ad_patch.get("id")
        if raw_ad_id:
            ad_row = db.scalar(
                select(AssetDefinitionModel).where(
                    AssetDefinitionModel.id == UUID(str(raw_ad_id))
                )
            )
            if ad_row is not None:
                for col_key, attr in (
                    ("name", "name"),
                    ("description", "description"),
                    ("version", "version"),
                    ("defaultParameters", "default_parameters"),
                    ("defaultMaterial", "default_material"),
                    ("variants", "variants"),
                    ("modelStorageKey", "model_storage_key"),
                    ("polygonCount", "polygon_count"),
                    ("defaultDimensions", "default_dimensions"),
                    ("metadata", "metadata_json"),
                ):
                    if col_key in ad_patch:
                        setattr(ad_row, attr, copy.deepcopy(ad_patch[col_key]))
                db.add(ad_row)
                db.flush()


@router.post(
    "/scene/undo",
    response_model=SceneGraphResponse,
    summary="Undo the latest applied scene or geometry edit operation",
)
def undo_scene_operation(
    project_id: UUID,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    op = db.scalar(
        select(EditOperationModel)
        .where(
            EditOperationModel.scene_id == scene.id,
            EditOperationModel.status == "applied",
        )
        .order_by(desc(EditOperationModel.sequence_number))
    )
    if op is None:
        return _build_scene_graph_response(db, project, scene)

    target_node_id = (op.target or {}).get("nodeId")
    if op.inverse_payload:
        _apply_operation_direction(db, scene, op.inverse_payload, target_node_id)

    op.status = "reverted"
    db.add(op)
    now = datetime.now(timezone.utc)
    project.updated_at = now
    scene.updated_at = now
    db.add(project)
    db.add(scene)
    db.commit()

    return _build_scene_graph_response(db, project, scene)


@router.post(
    "/scene/redo",
    response_model=SceneGraphResponse,
    summary="Redo the next reverted scene or geometry edit operation",
)
def redo_scene_operation(
    project_id: UUID,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    op = db.scalar(
        select(EditOperationModel)
        .where(
            EditOperationModel.scene_id == scene.id,
            EditOperationModel.status == "reverted",
        )
        .order_by(asc(EditOperationModel.sequence_number))
    )
    if op is None:
        return _build_scene_graph_response(db, project, scene)

    target_node_id = (op.target or {}).get("nodeId")
    if op.payload:
        _apply_operation_direction(db, scene, op.payload, target_node_id)

    now = datetime.now(timezone.utc)
    op.status = "applied"
    op.applied_at = now
    db.add(op)
    project.updated_at = now
    scene.updated_at = now
    db.add(project)
    db.add(scene)
    db.commit()

    return _build_scene_graph_response(db, project, scene)


@router.get(
    "/representations/{rep_id}/content",
    summary="Stream binary PLY or GLB representation file for 3D viewport loading",
)
def stream_representation_content(
    project_id: UUID,
    rep_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    project, _ = _get_authorized_project(
        db=db, project_id=project_id, user_id=current_user.id
    )
    row = db.execute(
        select(RepresentationModel, AssetModel)
        .join(AssetModel, AssetModel.id == RepresentationModel.asset_id)
        .where(
            RepresentationModel.id == rep_id,
            RepresentationModel.project_id == project.id,
            AssetModel.deleted_at.is_(None),
        )
    ).first()
    if row is None:
        raise AppError("Representation not found.", code="REPRESENTATION_NOT_FOUND", status_code=404)

    rep, asset = row
    storage = get_storage_adapter()
    try:
        data = storage.get_bytes(asset.storage_key)
    except FileNotFoundError as exc:
        raise AppError(
            "Representation binary file is missing from storage.",
            code="STORAGE_OBJECT_MISSING",
            status_code=404,
        ) from exc

    fmt_low = rep.format.lower()
    media_type = (
        "model/gltf-binary"
        if fmt_low == "glb"
        else "application/json"
        if fmt_low == "json"
        else "application/octet-stream"
    )
    return Response(
        content=data,
        media_type=media_type,
        headers={
            "Cache-Control": "private, max-age=300",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get(
    "/representations/{rep_id}/measurements",
    summary="Compute surface area, volume, and bounds for a mesh representation via Open3D",
)
def get_representation_measurements(
    project_id: UUID,
    rep_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    project, _ = _get_authorized_project(
        db=db, project_id=project_id, user_id=current_user.id
    )
    row = db.execute(
        select(RepresentationModel, AssetModel)
        .join(AssetModel, AssetModel.id == RepresentationModel.asset_id)
        .where(
            RepresentationModel.id == rep_id,
            RepresentationModel.project_id == project.id,
            AssetModel.deleted_at.is_(None),
        )
    ).first()
    if row is None:
        raise AppError("Representation not found.", code="REPRESENTATION_NOT_FOUND", status_code=404)

    rep, asset = row
    if rep.kind != "triangle_mesh":
        raise AppError("Surface area measurement is only supported on triangle meshes.", code="NOT_A_MESH", status_code=400)

    raw_bytes = get_storage_adapter().get_bytes(asset.storage_key)
    metrics = compute_mesh_measurements(raw_bytes)
    metrics["unitSystem"] = project.unit_system
    metrics["scaleStatus"] = (rep.metadata_json or {}).get("scaleStatus", "arbitrary")
    return metrics


def _euler_deg_to_quat_xyzw(rx_deg: float, ry_deg: float, rz_deg: float) -> list[float]:
    import math

    hx, hy, hz = math.radians(rx_deg) * 0.5, math.radians(ry_deg) * 0.5, math.radians(rz_deg) * 0.5
    cx, sx = math.cos(hx), math.sin(hx)
    cy, sy = math.cos(hy), math.sin(hy)
    cz, sz = math.cos(hz), math.sin(hz)
    # XYZ intrinsic Euler -> quaternion [x, y, z, w]
    qw = cx * cy * cz - sx * sy * sz
    qx = sx * cy * cz + cx * sy * sz
    qy = cx * sy * cz - sx * cy * sz
    qz = cx * cy * sz + sx * sy * cz
    return [round(qx, 6), round(qy, 6), round(qz, 6), round(qw, 6)]


@router.post(
    "/scene/components",
    response_model=SceneGraphResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a parametric textured architectural component (wall, door, window, floor, roof, column, etc.)",
)
def create_architectural_component(
    project_id: UUID,
    payload: CreateArchitecturalComponentRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    from app.services.architectural_components import (
        COMPONENT_DISPLAY_NAMES,
        build_parametric_component_glb,
    )

    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    label = (payload.name or COMPONENT_DISPLAY_NAMES.get(payload.component_type, payload.component_type)).strip()
    spec = {
        "componentType": payload.component_type,
        "label": label,
        "width": float(payload.width),
        "height": float(payload.height),
        "thickness": float(payload.thickness),
        "position": [float(payload.position.x), float(payload.position.y), float(payload.position.z)],
        "rotationDeg": [float(payload.rotation_deg.x), float(payload.rotation_deg.y), float(payload.rotation_deg.z)],
        "material": payload.material,
        "tintRgb": payload.color_rgb,
        "variant": payload.variant,
        "confidence": 1.0,
        "sourceEvidence": "manual_parametric",
    }
    glb_bytes, meta = build_parametric_component_glb(spec)
    _, rep = _persist_new_glb_representation(
        db=db,
        project=project,
        scene=scene,
        source_rep=None,
        glb_bytes=glb_bytes,
        bounds=meta["bounds"],
        triangle_count=int(meta["triangleCount"]),
        label=f"param_{payload.component_type}",
        op_tag="parametric_create",
    )
    spec["linkedRepresentationId"] = str(rep.id)
    quat = _euler_deg_to_quat_xyzw(payload.rotation_deg.x, payload.rotation_deg.y, payload.rotation_deg.z)
    transform = Transform3D(
        translation=Vector3(x=float(payload.position.x), y=float(payload.position.y), z=float(payload.position.z)),
        rotation=Quaternion(x=quat[0], y=quat[1], z=quat[2], w=quat[3]),
        scale=Vector3(x=1.0, y=1.0, z=1.0),
    ).model_dump(mode="json")

    loc_b = meta["bounds"]
    px, py, pz = spec["position"]
    world_bounds = {
        "min": {
            "x": round(float(loc_b["min"]["x"]) + px, 4),
            "y": round(float(loc_b["min"]["y"]) + py, 4),
            "z": round(float(loc_b["min"]["z"]) + pz, 4),
        },
        "max": {
            "x": round(float(loc_b["max"]["x"]) + px, 4),
            "y": round(float(loc_b["max"]["y"]) + py, 4),
            "z": round(float(loc_b["max"]["z"]) + pz, 4),
        },
    }

    node = SceneNodeModel(
        scene_id=scene.id,
        parent_id=payload.parent_id,
        name=label,
        node_type="mesh",
        transform=transform,
        visible=True,
        locked=False,
        representation_id=rep.id,
        bounds=world_bounds,
        sort_order=25,
        metadata_json={
            "componentType": payload.component_type,
            "predictedCategory": payload.component_type,
            "material": payload.material,
            "parametricComponent": spec,
            "evidenceType": "manual_parametric",
            "sourceEvidence": "manual_parametric",
            "confidence": 1.0,
            "format": "glb",
        },
    )
    db.add(node)
    db.flush()
    rep.node_id = node.id
    db.add(rep)

    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="node.create",
        target=OperationTarget(sceneId=scene.id, nodeId=node.id, representationId=rep.id),
        payload={"createdNodeSnapshot": _snapshot_node(node)},
        inverse_payload={"deleteCreatedNodeId": str(node.id)},
        result_geom_ref=GeometryReference(
            representationId=rep.id,
            assetId=rep.asset_id,
            elementCount=rep.element_count,
        ).model_dump(mode="json", by_alias=True),
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)


@router.patch(
    "/scene/components/{node_id}",
    response_model=SceneGraphResponse,
    summary="Modify an architectural component's parameters, material, type, transform, or replace it cleanly (with Undo/Redo)",
)
def update_architectural_component(
    project_id: UUID,
    node_id: UUID,
    payload: UpdateArchitecturalComponentRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    from app.services.architectural_components import (
        apply_material_to_glb,
        build_parametric_component_glb,
    )

    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    node = db.scalar(
        select(SceneNodeModel).where(
            SceneNodeModel.id == node_id,
            SceneNodeModel.scene_id == scene.id,
        )
    )
    if node is None:
        raise AppError("Scene node not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)
    if node.locked:
        raise AppError("Scene node is locked.", code="NODE_LOCKED", status_code=409)

    old_meta = dict(node.metadata_json or {})
    old_transform = dict(node.transform or Transform3D().model_dump(mode="json"))
    old_bounds = dict(node.bounds or {}) if node.bounds else None
    old_rep_id = str(node.representation_id) if node.representation_id else None
    old_name = node.name

    prev_spec = dict(old_meta.get("parametricComponent") or {})
    bmin = (old_bounds or {}).get("min")
    bmax = (old_bounds or {}).get("max")
    if isinstance(bmin, dict) and isinstance(bmax, dict):
        dims = [
            abs(float(bmax.get("x", 1.0)) - float(bmin.get("x", -1.0))) or 1.4,
            abs(float(bmax.get("y", 1.2)) - float(bmin.get("y", -1.2))) or 2.4,
            abs(float(bmax.get("z", 0.125)) - float(bmin.get("z", -0.125))) or 0.25,
        ]
    else:
        dims = [2.0, 2.4, 0.25]

    raw_trans = old_transform.get("translation")
    if isinstance(raw_trans, dict):
        trans = [float(raw_trans.get("x", 0.0)), float(raw_trans.get("y", 0.0)), float(raw_trans.get("z", 0.0))]
    elif isinstance(raw_trans, list) and len(raw_trans) >= 3:
        trans = [float(raw_trans[0]), float(raw_trans[1]), float(raw_trans[2])]
    else:
        trans = [0.0, 0.0, 0.0]

    new_spec = {
        "componentType": payload.component_type or prev_spec.get("componentType") or old_meta.get("componentType") or "exterior_wall",
        "label": (payload.name or prev_spec.get("label") or node.name).strip(),
        "width": float(payload.width if payload.width is not None else prev_spec.get("width") or dims[0] or 1.4),
        "height": float(payload.height if payload.height is not None else prev_spec.get("height") or dims[1] or 2.4),
        "thickness": float(payload.thickness if payload.thickness is not None else prev_spec.get("thickness") or dims[2] or 0.25),
        "position": (
            [float(payload.position.x), float(payload.position.y), float(payload.position.z)]
            if payload.position is not None
            else list(prev_spec.get("position") or trans)
        ),
        "rotationDeg": (
            [float(payload.rotation_deg.x), float(payload.rotation_deg.y), float(payload.rotation_deg.z)]
            if payload.rotation_deg is not None
            else list(prev_spec.get("rotationDeg") or [0.0, 0.0, 0.0])
        ),
        "material": payload.material or prev_spec.get("material") or old_meta.get("material") or "concrete",
        "tintRgb": payload.color_rgb if payload.color_rgb is not None else prev_spec.get("tintRgb"),
        "variant": payload.variant or prev_spec.get("variant") or "modern",
        "confidence": float(prev_spec.get("confidence", 0.9)),
        "sourceEvidence": prev_spec.get("sourceEvidence") or old_meta.get("sourceEvidence") or "manual_parametric",
    }

    geometry_params_changed = any(
        val is not None
        for val in (payload.component_type, payload.width, payload.height, payload.thickness, payload.variant)
    )
    material_changed = payload.material is not None or payload.color_rgb is not None

    src_rep = (
        db.scalar(select(RepresentationModel).where(RepresentationModel.id == node.representation_id))
        if node.representation_id
        else None
    )

    new_rep = src_rep
    local_bounds = old_bounds or {
        "min": {"x": -new_spec["width"] * 0.5, "y": -new_spec["height"] * 0.5, "z": -new_spec["thickness"] * 0.5},
        "max": {"x": new_spec["width"] * 0.5, "y": new_spec["height"] * 0.5, "z": new_spec["thickness"] * 0.5},
    }

    # Preserve non-destructive original geometry when only re-skinning a reconstructed GLB mesh
    if material_changed and not geometry_params_changed and src_rep and src_rep.format.lower() == "glb":
        src_asset = db.scalar(select(AssetModel).where(AssetModel.id == src_rep.asset_id))
        if src_asset is not None:
            raw_glb = get_storage_adapter().get_bytes(src_asset.storage_key)
            reskinned = apply_material_to_glb(
                raw_glb,
                new_spec["material"],
                tint_rgb=new_spec["tintRgb"],
            )
            _, new_rep = _persist_new_glb_representation(
                db=db,
                project=project,
                scene=scene,
                source_rep=src_rep,
                glb_bytes=reskinned,
                bounds=src_rep.bounds or local_bounds,
                triangle_count=int(src_rep.element_count or 0),
                label=f"mat_{new_spec['material']}",
                op_tag="material_change",
            )
            new_rep.node_id = node.id
            db.add(new_rep)
            local_bounds = new_rep.bounds or local_bounds
    elif geometry_params_changed or src_rep is None or new_spec.get("sourceEvidence") == "manual_parametric":
        if geometry_params_changed or material_changed or src_rep is None:
            glb_bytes, meta = build_parametric_component_glb(new_spec)
            _, new_rep = _persist_new_glb_representation(
                db=db,
                project=project,
                scene=scene,
                source_rep=src_rep,
                glb_bytes=glb_bytes,
                bounds=meta["bounds"],
                triangle_count=int(meta["triangleCount"]),
                label=f"param_{new_spec['componentType']}",
                op_tag="parametric_update",
            )
            new_rep.node_id = node.id
            db.add(new_rep)
            local_bounds = meta["bounds"]
            new_spec["sourceEvidence"] = "manual_parametric"

    if new_rep is not None:
        new_spec["linkedRepresentationId"] = str(new_rep.id)

    if payload.rotation_deg is not None:
        q = _euler_deg_to_quat_xyzw(*new_spec["rotationDeg"])
        new_rot = {"x": q[0], "y": q[1], "z": q[2], "w": q[3]}
    else:
        raw_rot = old_transform.get("rotation")
        new_rot = raw_rot if isinstance(raw_rot, dict) else {"x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0}

    raw_scale = old_transform.get("scale")
    new_scale = raw_scale if isinstance(raw_scale, dict) else {"x": 1.0, "y": 1.0, "z": 1.0}

    new_transform = {
        "translation": {
            "x": round(float(new_spec["position"][0]), 4),
            "y": round(float(new_spec["position"][1]), 4),
            "z": round(float(new_spec["position"][2]), 4),
        },
        "rotation": new_rot,
        "scale": new_scale,
    }

    new_world_bounds = (
        compute_transformed_world_bounds(local_bounds, new_transform)
        if local_bounds is not None
        else old_bounds
    )

    new_meta = {
        **old_meta,
        "componentType": new_spec["componentType"],
        "predictedCategory": new_spec["componentType"],
        "material": new_spec["material"],
        "parametricComponent": new_spec,
        "manuallyCorrected": True,
        "sourceEvidence": new_spec["sourceEvidence"],
        "format": "glb",
    }
    new_rep_id = str(new_rep.id) if new_rep else old_rep_id

    forward_patch = {
        "name": new_spec["label"],
        "transform": new_transform,
        "bounds": new_world_bounds,
        "representationId": new_rep_id,
        "metadata": new_meta,
    }
    inverse_patch = {
        "name": old_name,
        "transform": old_transform,
        "bounds": old_bounds,
        "representationId": old_rep_id,
        "metadata": old_meta,
    }
    _apply_node_patch(node, forward_patch)
    db.add(node)

    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="representation.attach" if new_rep_id != old_rep_id else "node.transform",
        target=OperationTarget(sceneId=scene.id, nodeId=node.id, representationId=new_rep.id if new_rep else None),
        payload=forward_patch,
        inverse_payload=inverse_patch,
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)


@router.get(
    "/scene/export/glb",
    summary="Export the editable 3D scene hierarchy (meshes, materials, textures, transforms) as a combined .glb",
)
def export_scene_glb(
    project_id: UUID,
    include_hidden: bool = False,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    from app.services.mesh_texturing import export_scene_hierarchy_to_glb

    project, _ = _get_authorized_project(
        db=db, project_id=project_id, user_id=current_user.id
    )
    scene = _get_active_scene(db, project)
    nodes = list(
        db.scalars(
            select(SceneNodeModel)
            .where(SceneNodeModel.scene_id == scene.id)
            .order_by(asc(SceneNodeModel.sort_order))
        ).all()
    )
    reps = {
        r.id: r
        for r in db.scalars(
            select(RepresentationModel).where(RepresentationModel.scene_id == scene.id)
        ).all()
    }
    assets = {
        a.id: a
        for a in db.scalars(
            select(AssetModel).where(AssetModel.project_id == project.id, AssetModel.deleted_at.is_(None))
        ).all()
    }
    storage = get_storage_adapter()

    export_items: list[dict[str, Any]] = []
    # Prefer decomposed/component & parametric meshes when visible, or fallback to primary GLB mesh
    for n in nodes:
        if not include_hidden and not n.visible:
            continue
        if not n.representation_id or n.representation_id not in reps:
            continue
        rep = reps[n.representation_id]
        if rep.format.lower() != "glb" or rep.asset_id not in assets:
            continue
        asset = assets[rep.asset_id]
        try:
            glb_bytes = storage.get_bytes(asset.storage_key)
        except FileNotFoundError:
            continue
        export_items.append(
            {
                "id": str(n.id),
                "parentId": str(n.parent_id) if n.parent_id else None,
                "name": n.name,
                "transform": n.transform or {"translation": [0, 0, 0], "rotation": [0, 0, 0, 1], "scale": [1, 1, 1]},
                "materialOverrides": n.material_overrides,
                "glbBytes": glb_bytes,
            }
        )

    if not export_items:
        raise AppError(
            "No GLB mesh representations are currently available to export.",
            code="NO_EXPORTABLE_MESH",
            status_code=404,
        )

    combined = export_scene_hierarchy_to_glb(export_items)
    safe_name = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in project.name).strip("_") or "stark_scene"
    return Response(
        content=combined,
        media_type="model/gltf-binary",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}_building.glb"',
            "Cache-Control": "no-store",
        },
    )


def _apply_parametric_regeneration(
    *,
    db: Session,
    project: ProjectModel,
    scene: SceneModel,
    node: SceneNodeModel,
    user_id: UUID,
    slug: str,
    next_params: dict[str, Any],
    next_material_overrides: dict[str, Any] | None,
    next_name: str | None = None,
    next_transform: dict[str, Any] | None = None,
) -> SceneGraphResponse:
    from app.services.parametric_engine import (
        build_parametric_geometry_glb,
        validate_and_normalize_parameters,
    )

    old_params = dict(node.parametric_config or {})
    old_mat_overrides = dict(node.material_overrides) if node.material_overrides else None
    old_transform = dict(node.transform or Transform3D().model_dump(mode="json"))
    old_bounds = dict(node.bounds) if node.bounds else None
    old_rep_id = str(node.representation_id) if node.representation_id else None
    old_name = node.name

    normalized_params = validate_and_normalize_parameters(slug, next_params)
    tint_rgb = (next_material_overrides or {}).get("colorRgb") if isinstance(next_material_overrides, dict) else None
    label = (next_name or node.name).strip()

    # Check if geometry or material actually changed (performance guard)
    changed_geometry = normalized_params != old_params or (next_material_overrides or None) != (old_mat_overrides or None)
    new_rep_id = old_rep_id
    new_transform = next_transform if next_transform is not None else old_transform
    new_bounds = (
        recompute_node_world_bounds(db, node, new_transform, old_transform=old_transform)
        if next_transform is not None
        else old_bounds
    )
    rep_obj_id = node.representation_id
    rep_asset_id = None
    rep_elem_cnt = None

    if changed_geometry or node.representation_id is None:
        glb_bytes, meta, normalized_params = build_parametric_geometry_glb(
            slug,
            normalized_params,
            label=label,
            tint_rgb=tint_rgb if isinstance(tint_rgb, list) else None,
        )
        loc_b = meta["bounds"]
        tri_cnt = int(meta["triangleCount"])
        _, new_rep = _persist_new_glb_representation(
            db=db,
            project=project,
            scene=scene,
            source_rep=None,
            glb_bytes=glb_bytes,
            bounds=loc_b,
            triangle_count=tri_cnt,
            label=f"param_{slug.replace('.', '_')}",
            op_tag="parametric_update",
        )
        new_rep.node_id = node.id
        db.add(new_rep)
        new_rep_id = str(new_rep.id)
        rep_obj_id = new_rep.id
        rep_asset_id = new_rep.asset_id
        rep_elem_cnt = new_rep.element_count

        # Adjust Y elevation cleanly for floor slabs or ground-rested objects if elevation/height changed
        pos = dict(new_transform.get("translation") or {"x": 0.0, "y": 0.0, "z": 0.0})
        px = float(pos.get("x", 0.0))
        py = float(pos.get("y", 0.0))
        pz = float(pos.get("z", 0.0))
        if next_transform is None and slug == "arch.floor" and "elevation" in normalized_params:
            py = round(float(normalized_params["elevation"]) + abs(float(loc_b["max"]["y"]) - float(loc_b["min"]["y"])) * 0.5, 4)
            new_transform = {**new_transform, "translation": {"x": px, "y": py, "z": pz}}

        new_bounds = (
            compute_transformed_world_bounds(loc_b, new_transform)
            or old_bounds
        )

    forward_patch: dict[str, Any] = {
        "name": label,
        "parametricConfig": normalized_params,
        "materialOverrides": next_material_overrides,
        "representationId": new_rep_id,
        "transform": new_transform,
        "bounds": new_bounds,
    }
    inverse_patch: dict[str, Any] = {
        "name": old_name,
        "parametricConfig": old_params,
        "materialOverrides": old_mat_overrides,
        "representationId": old_rep_id,
        "transform": old_transform,
        "bounds": old_bounds,
    }

    _apply_node_patch(node, forward_patch)
    db.add(node)

    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=user_id,
        op_type="representation.attach" if new_rep_id != old_rep_id else "node.transform",
        target=OperationTarget(sceneId=scene.id, nodeId=node.id, representationId=rep_obj_id),
        payload=forward_patch,
        inverse_payload=inverse_patch,
        result_geom_ref=(
            GeometryReference(representationId=rep_obj_id, assetId=rep_asset_id, elementCount=rep_elem_cnt).model_dump(mode="json", by_alias=True)
            if rep_obj_id and rep_asset_id
            else None
        ),
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)


def _resolve_node_parametric_slug(db: Session, node: SceneNodeModel) -> str:
    meta = node.metadata_json or {}
    slug = meta.get("librarySlug")
    if isinstance(slug, str) and slug:
        return slug
    if node.asset_definition_id:
        asset_def = db.scalar(select(AssetDefinitionModel).where(AssetDefinitionModel.id == node.asset_definition_id))
        if asset_def:
            return asset_def.slug
    raise AppError(
        "This scene node is not linked to a parametric asset definition.",
        code="NOT_PARAMETRIC_NODE",
        status_code=400,
    )


@router.patch(
    "/scene/nodes/{node_id}/parameters",
    response_model=SceneGraphResponse,
    summary="Update parametric configuration of a primitive or construction node and regenerate deterministic 3D GLB",
)
def update_node_parameters(
    project_id: UUID,
    node_id: UUID,
    payload: UpdateNodeParametersRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    node = db.scalar(
        select(SceneNodeModel).where(SceneNodeModel.id == node_id, SceneNodeModel.scene_id == scene.id)
    )
    if node is None:
        raise AppError("Scene node not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)
    if node.locked:
        raise AppError("Unlock node before editing parameters.", code="NODE_LOCKED", status_code=409)

    slug = _resolve_node_parametric_slug(db, node)
    merged_params = {**(node.parametric_config or {}), **payload.parametric_config}
    next_mat = payload.material_overrides if payload.material_overrides is not None else node.material_overrides

    return _apply_parametric_regeneration(
        db=db,
        project=project,
        scene=scene,
        node=node,
        user_id=auth.user.id,
        slug=slug,
        next_params=merged_params,
        next_material_overrides=next_mat,
        next_name=payload.name,
        next_transform=(
            payload.transform.model_dump(mode="json")
            if payload.transform is not None
            else None
        ),
    )


@router.post(
    "/scene/nodes/{node_id}/openings",
    response_model=SceneGraphResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Carve a validated door or window opening into a parametric wall node",
)
def add_wall_opening(
    project_id: UUID,
    node_id: UUID,
    payload: AddWallOpeningRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    node = db.scalar(
        select(SceneNodeModel).where(SceneNodeModel.id == node_id, SceneNodeModel.scene_id == scene.id)
    )
    if node is None:
        raise AppError("Scene node not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)
    if node.locked:
        raise AppError("Unlock wall before adding openings.", code="NODE_LOCKED", status_code=409)

    slug = _resolve_node_parametric_slug(db, node)
    if slug not in ("arch.wall", "arch.interior_wall"):
        raise AppError("Openings can only be added to parametric wall nodes.", code="NOT_A_WALL", status_code=400)

    params = dict(node.parametric_config or {})
    openings = list(params.get("openings") or [])
    new_opening = {
        "id": f"op-{uuid.uuid4().hex[:8]}",
        "type": payload.type,
        "xOffset": float(payload.x_offset),
        "sillHeight": float(payload.sill_height) if payload.sill_height is not None else (0.95 if payload.type == "window" else 0.0),
        "width": float(payload.width),
        "height": float(payload.height),
        "panes": int(payload.panes),
        "frameThickness": float(payload.frame_thickness),
        "openingDirection": payload.opening_direction,
    }
    openings.append(new_opening)
    params["openings"] = openings

    return _apply_parametric_regeneration(
        db=db,
        project=project,
        scene=scene,
        node=node,
        user_id=auth.user.id,
        slug=slug,
        next_params=params,
        next_material_overrides=node.material_overrides,
    )

def _transform_dict_to_mat4(tr: dict[str, Any] | None) -> Any:
    import math
    import numpy as np

    tr = tr or {}
    t = tr.get("translation") or {}
    r = tr.get("rotation") or {}
    s = tr.get("scale") or {}
    tx, ty, tz = float(t.get("x", 0.0)), float(t.get("y", 0.0)), float(t.get("z", 0.0))
    qx, qy, qz, qw = float(r.get("x", 0.0)), float(r.get("y", 0.0)), float(r.get("z", 0.0)), float(r.get("w", 1.0))
    n = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw) or 1.0
    qx, qy, qz, qw = qx / n, qy / n, qz / n, qw / n
    sx, sy, sz = float(s.get("x", 1.0)), float(s.get("y", 1.0)), float(s.get("z", 1.0))

    rot = np.array(
        [
            [1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy - qz * qw), 2 * (qx * qz + qy * qw)],
            [2 * (qx * qy + qz * qw), 1 - 2 * (qx * qx + qz * qz), 2 * (qy * qz - qx * qw)],
            [2 * (qx * qz - qy * qw), 2 * (qy * qz + qx * qw), 1 - 2 * (qx * qx + qy * qy)],
        ],
        dtype=np.float64,
    )
    mat = np.eye(4, dtype=np.float64)
    mat[:3, :3] = rot @ np.diag([sx, sy, sz])
    mat[:3, 3] = [tx, ty, tz]
    return mat


def _mat4_to_transform_dict(mat: Any) -> dict[str, Any]:
    import math
    import numpy as np

    tx, ty, tz = float(mat[0, 3]), float(mat[1, 3]), float(mat[2, 3])
    m = mat[:3, :3]
    sx = float(np.linalg.norm(m[:, 0])) or 1.0
    sy = float(np.linalg.norm(m[:, 1])) or 1.0
    sz = float(np.linalg.norm(m[:, 2])) or 1.0
    if float(np.linalg.det(m)) < 0:
        sx = -sx
    rot = np.column_stack([m[:, 0] / sx, m[:, 1] / sy, m[:, 2] / sz])

    tr = rot[0, 0] + rot[1, 1] + rot[2, 2]
    if tr > 0:
        S = math.sqrt(tr + 1.0) * 2.0
        qw = 0.25 * S
        qx = (rot[2, 1] - rot[1, 2]) / S
        qy = (rot[0, 2] - rot[2, 0]) / S
        qz = (rot[1, 0] - rot[0, 1]) / S
    elif rot[0, 0] > rot[1, 1] and rot[0, 0] > rot[2, 2]:
        S = math.sqrt(1.0 + rot[0, 0] - rot[1, 1] - rot[2, 2]) * 2.0
        qw = (rot[2, 1] - rot[1, 2]) / S
        qx = 0.25 * S
        qy = (rot[0, 1] + rot[1, 0]) / S
        qz = (rot[0, 2] + rot[2, 0]) / S
    elif rot[1, 1] > rot[2, 2]:
        S = math.sqrt(1.0 + rot[1, 1] - rot[0, 0] - rot[2, 2]) * 2.0
        qw = (rot[0, 2] - rot[2, 0]) / S
        qx = (rot[0, 1] + rot[1, 0]) / S
        qy = 0.25 * S
        qz = (rot[1, 2] + rot[2, 1]) / S
    else:
        S = math.sqrt(1.0 + rot[2, 2] - rot[0, 0] - rot[1, 1]) * 2.0
        qw = (rot[1, 0] - rot[0, 1]) / S
        qx = (rot[0, 2] + rot[2, 0]) / S
        qy = (rot[1, 2] + rot[2, 1]) / S
        qz = 0.25 * S

    return {
        "translation": {"x": round(tx, 5), "y": round(ty, 5), "z": round(tz, 5)},
        "rotation": {"x": round(qx, 6), "y": round(qy, 6), "z": round(qz, 6), "w": round(qw, 6)},
        "scale": {"x": round(sx, 5), "y": round(sy, 5), "z": round(sz, 5)},
    }


def _compute_world_matrix_map(nodes: list[SceneNodeModel]) -> dict[UUID, Any]:
    import numpy as np

    by_id = {n.id: n for n in nodes}
    cache: dict[UUID, Any] = {}

    def _world(nid: UUID, seen: set[UUID]) -> Any:
        if nid in cache:
            return cache[nid]
        node = by_id[nid]
        local_m = _transform_dict_to_mat4(node.transform)
        if node.parent_id and node.parent_id in by_id and node.parent_id not in seen:
            seen.add(nid)
            m = _world(node.parent_id, seen) @ local_m
        else:
            m = local_m
        cache[nid] = m
        return m

    for n in nodes:
        _world(n.id, set())
    return cache


def _node_world_aabb(node: SceneNodeModel, world_m: Any) -> tuple[list[float], list[float]]:
    tx, ty, tz = float(world_m[0, 3]), float(world_m[1, 3]), float(world_m[2, 3])
    if node.bounds and isinstance(node.bounds.get("min"), dict) and isinstance(node.bounds.get("max"), dict):
        bmin = node.bounds["min"]
        bmax = node.bounds["max"]
        hx = max(0.05, abs(float(bmax.get("x", 0.5)) - float(bmin.get("x", -0.5))) * 0.5)
        hy = max(0.05, abs(float(bmax.get("y", 0.5)) - float(bmin.get("y", -0.5))) * 0.5)
        hz = max(0.05, abs(float(bmax.get("z", 0.5)) - float(bmin.get("z", -0.5))) * 0.5)
        cx = (float(bmax.get("x", tx)) + float(bmin.get("x", tx))) * 0.5
        cy = (float(bmax.get("y", ty)) + float(bmin.get("y", ty))) * 0.5
        cz = (float(bmax.get("z", tz)) + float(bmin.get("z", tz))) * 0.5
        return ([cx - hx, cy - hy, cz - hz], [cx + hx, cy + hy, cz + hz])
    return ([tx - 0.5, ty - 0.5, tz - 0.5], [tx + 0.5, ty + 0.5, tz + 0.5])


@router.post(
    "/scene/nodes/{node_id}/duplicate",
    response_model=SceneGraphResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Duplicate any scene node (or mesh representation) independently with Undo/Redo",
)
def duplicate_scene_node(
    project_id: UUID,
    node_id: UUID,
    payload: DuplicateNodeRequest | None = None,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    import copy

    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    src = db.scalar(select(SceneNodeModel).where(SceneNodeModel.id == node_id, SceneNodeModel.scene_id == scene.id))
    if src is None:
        raise AppError("Scene node not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)

    off = (payload.offset if payload and payload.offset else Vector3(x=1.25, y=0.0, z=0.0))
    all_nodes = list(
        db.scalars(select(SceneNodeModel).where(SceneNodeModel.scene_id == scene.id)).all()
    )
    children_by_parent: dict[UUID | None, list[SceneNodeModel]] = {}
    for candidate in all_nodes:
        children_by_parent.setdefault(candidate.parent_id, []).append(candidate)

    subtree: list[SceneNodeModel] = []
    queue: list[SceneNodeModel] = [src]
    while queue:
        cur = queue.pop(0)
        subtree.append(cur)
        queue.extend(
            sorted(children_by_parent.get(cur.id, []), key=lambda item: item.sort_order)
        )

    id_map: dict[UUID, UUID] = {}
    created_nodes: list[SceneNodeModel] = []
    created_snaps: list[dict[str, Any]] = []
    primary_rep_id: UUID | None = None

    for idx, orig in enumerate(subtree):
        tr = copy.deepcopy(orig.transform or Transform3D().model_dump(mode="json"))
        if idx == 0:
            t_dict = tr.setdefault("translation", {"x": 0.0, "y": 0.0, "z": 0.0})
            t_dict["x"] = round(float(t_dict.get("x", 0.0)) + float(off.x), 4)
            t_dict["y"] = round(float(t_dict.get("y", 0.0)) + float(off.y), 4)
            t_dict["z"] = round(float(t_dict.get("z", 0.0)) + float(off.z), 4)
            new_bounds = recompute_node_world_bounds(
                db, orig, tr, old_transform=orig.transform
            )
            cloned_parent_id = orig.parent_id
            cloned_name = (
                payload.name.strip()
                if payload and payload.name
                else f"{orig.name} (Copy)"
            )
            cloned_sort = orig.sort_order + 1
        else:
            cloned_parent_id = id_map.get(orig.parent_id, orig.parent_id) if orig.parent_id else None
            cloned_name = orig.name
            cloned_sort = orig.sort_order
            if isinstance(orig.bounds, dict) and orig.bounds.get("min") and orig.bounds.get("max"):
                b_min = orig.bounds["min"]
                b_max = orig.bounds["max"]
                new_bounds = {
                    "min": {
                        "x": round(float(b_min.get("x", 0.0)) + float(off.x), 4),
                        "y": round(float(b_min.get("y", 0.0)) + float(off.y), 4),
                        "z": round(float(b_min.get("z", 0.0)) + float(off.z), 4),
                    },
                    "max": {
                        "x": round(float(b_max.get("x", 0.0)) + float(off.x), 4),
                        "y": round(float(b_max.get("y", 0.0)) + float(off.y), 4),
                        "z": round(float(b_max.get("z", 0.0)) + float(off.z), 4),
                    },
                }
            else:
                new_bounds = copy.deepcopy(orig.bounds)

        new_rep_id = None
        src_rep = (
            db.scalar(
                select(RepresentationModel).where(RepresentationModel.id == orig.representation_id)
            )
            if orig.representation_id
            else None
        )
        if src_rep is not None:
            src_asset = db.scalar(select(AssetModel).where(AssetModel.id == src_rep.asset_id))
            if src_asset is not None:
                raw_bytes = get_storage_adapter().get_bytes(src_asset.storage_key)
                if src_rep.format.lower() == "glb":
                    _, rep_copy = _persist_new_glb_representation(
                        db=db,
                        project=project,
                        scene=scene,
                        source_rep=src_rep,
                        glb_bytes=raw_bytes,
                        bounds=src_rep.bounds,
                        triangle_count=int(src_rep.element_count or 0),
                        label=f"copy_{orig.name[:24].replace(' ', '_')}",
                        op_tag="duplicate",
                    )
                else:
                    _, rep_copy = _persist_new_ply_representation(
                        db=db,
                        project=project,
                        scene=scene,
                        source_rep=src_rep,
                        ply_bytes=raw_bytes,
                        bounds=src_rep.bounds,
                        element_count=int(src_rep.element_count or 0),
                        label=f"copy_{orig.name[:24].replace(' ', '_')}",
                        op_tag="duplicate",
                    )
                new_rep_id = rep_copy.id

        copy_node = SceneNodeModel(
            scene_id=scene.id,
            parent_id=cloned_parent_id,
            name=cloned_name,
            node_type=orig.node_type,
            transform=tr,
            visible=orig.visible,
            locked=False,
            representation_id=new_rep_id,
            asset_definition_id=orig.asset_definition_id,
            asset_version=orig.asset_version,
            geometry_type=orig.geometry_type,
            parametric_config=copy.deepcopy(orig.parametric_config),
            material_overrides=copy.deepcopy(orig.material_overrides),
            instance_properties=copy.deepcopy(orig.instance_properties),
            bounds=new_bounds,
            sort_order=cloned_sort,
            metadata_json=copy.deepcopy(orig.metadata_json or {}),
        )
        db.add(copy_node)
        db.flush()
        id_map[orig.id] = copy_node.id
        if idx == 0:
            primary_rep_id = new_rep_id
        if new_rep_id:
            rep_row = db.scalar(
                select(RepresentationModel).where(RepresentationModel.id == new_rep_id)
            )
            if rep_row:
                rep_row.node_id = copy_node.id
                db.add(rep_row)
        created_nodes.append(copy_node)
        created_snaps.append(_snapshot_node(copy_node))

    root_copy = created_nodes[0]
    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="geometry.duplicate",
        target=OperationTarget(
            sceneId=scene.id,
            nodeId=root_copy.id,
            nodeIds=[item.id for item in created_nodes] if len(created_nodes) > 1 else [],
            representationId=primary_rep_id,
        ),
        payload={"restoreNodeSnapshots": created_snaps},
        inverse_payload={"deleteNodeIds": [s["id"] for s in reversed(created_snaps)]},
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)


@router.post(
    "/scene/group",
    response_model=SceneGraphResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Group multiple selected nodes into a parent group while preserving world transforms",
)
def group_scene_nodes(
    project_id: UUID,
    payload: GroupNodesRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    import numpy as np

    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    all_nodes = list(db.scalars(select(SceneNodeModel).where(SceneNodeModel.scene_id == scene.id)).all())
    by_id = {n.id: n for n in all_nodes}
    targets = [by_id[nid] for nid in payload.node_ids if nid in by_id]
    if not targets:
        raise AppError("Target nodes for grouping not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)

    world_mats = _compute_world_matrix_map(all_nodes)
    centroid = np.mean([world_mats[t.id][:3, 3] for t in targets], axis=0)
    common_parent_id = targets[0].parent_id if all(t.parent_id == targets[0].parent_id for t in targets) else None

    parent_world = world_mats[common_parent_id] if (common_parent_id and common_parent_id in world_mats) else np.eye(4, dtype=np.float64)
    group_world = np.eye(4, dtype=np.float64)
    group_world[:3, 3] = centroid
    group_local = _mat4_to_transform_dict(np.linalg.inv(parent_world) @ group_world)

    group = SceneNodeModel(
        scene_id=scene.id,
        parent_id=common_parent_id,
        name=payload.name.strip(),
        node_type="group",
        transform=group_local,
        visible=True,
        locked=False,
        sort_order=min(t.sort_order for t in targets),
        metadata_json={},
    )
    db.add(group)
    db.flush()

    inv_group_world = np.linalg.inv(group_world)
    forward_patches: list[dict[str, Any]] = []
    inverse_patches: list[dict[str, Any]] = []

    for child in targets:
        new_local = _mat4_to_transform_dict(inv_group_world @ world_mats[child.id])
        inverse_patches.append({
            "nodeId": str(child.id),
            "patch": {
                "parentId": str(child.parent_id) if child.parent_id else None,
                "transform": child.transform,
            },
        })
        forward_patches.append({
            "nodeId": str(child.id),
            "patch": {
                "parentId": str(group.id),
                "transform": new_local,
            },
        })
        child.parent_id = group.id
        child.transform = new_local
        db.add(child)

    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="node.group.create",
        target=OperationTarget(sceneId=scene.id, nodeId=group.id, representationId=None),
        payload={"createdNodeSnapshot": _snapshot_node(group), "multiNodePatch": forward_patches},
        inverse_payload={"multiNodePatch": inverse_patches, "deleteCreatedNodeId": str(group.id)},
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)


@router.post(
    "/scene/ungroup",
    response_model=SceneGraphResponse,
    summary="Ungroup a group node onto its parent while preserving children's world transforms",
)
def ungroup_scene_node(
    project_id: UUID,
    payload: UngroupNodeRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    import numpy as np

    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    all_nodes = list(db.scalars(select(SceneNodeModel).where(SceneNodeModel.scene_id == scene.id)).all())
    by_id = {n.id: n for n in all_nodes}
    group = by_id.get(payload.group_node_id)
    if group is None or group.node_type != "group":
        raise AppError("Group node not found.", code="GROUP_NOT_FOUND", status_code=404)

    world_mats = _compute_world_matrix_map(all_nodes)
    grandparent_world = (
        world_mats[group.parent_id]
        if (group.parent_id and group.parent_id in world_mats)
        else np.eye(4, dtype=np.float64)
    )
    inv_grandparent = np.linalg.inv(grandparent_world)

    children = [n for n in all_nodes if n.parent_id == group.id]
    forward_patches: list[dict[str, Any]] = []
    inverse_patches: list[dict[str, Any]] = []
    group_snap = _snapshot_node(group)

    for child in children:
        new_local = _mat4_to_transform_dict(inv_grandparent @ world_mats[child.id])
        inverse_patches.append({
            "nodeId": str(child.id),
            "patch": {"parentId": str(group.id), "transform": child.transform},
        })
        forward_patches.append({
            "nodeId": str(child.id),
            "patch": {
                "parentId": str(group.parent_id) if group.parent_id else None,
                "transform": new_local,
            },
        })
        child.parent_id = group.parent_id
        child.transform = new_local
        db.add(child)

    db.flush()
    db.delete(group)

    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="node.reparent",
        target=OperationTarget(sceneId=scene.id, nodeId=None, representationId=None),
        payload={"multiNodePatch": forward_patches, "deleteCreatedNodeId": str(payload.group_node_id)},
        inverse_payload={"createdNodeSnapshot": group_snap, "multiNodePatch": inverse_patches},
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)


@router.post(
    "/scene/batch-transform",
    response_model=SceneGraphResponse,
    summary="Apply simultaneous transform updates across multiple selected nodes with atomic Undo/Redo",
)
def batch_transform_nodes(
    project_id: UUID,
    payload: BatchTransformRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    forward_patches: list[dict[str, Any]] = []
    inverse_patches: list[dict[str, Any]] = []

    for upd in payload.updates:
        node = db.scalar(
            select(SceneNodeModel).where(SceneNodeModel.id == upd.node_id, SceneNodeModel.scene_id == scene.id)
        )
        if node is None or node.locked:
            continue
        old_tr = dict(node.transform or Transform3D().model_dump(mode="json"))
        new_tr = upd.transform.model_dump(mode="json")

        old_bounds = dict(node.bounds) if node.bounds else None
        new_bounds = recompute_node_world_bounds(
            db, node, new_tr, old_transform=old_tr
        )

        inverse_patches.append({
            "nodeId": str(node.id),
            "patch": {"transform": old_tr, "bounds": old_bounds},
        })
        forward_patches.append({
            "nodeId": str(node.id),
            "patch": {"transform": new_tr, "bounds": new_bounds},
        })
        node.transform = new_tr
        if new_bounds is not None:
            node.bounds = new_bounds
        db.add(node)

    if forward_patches:
        _record_operation(
            db=db,
            project=project,
            scene=scene,
            user_id=auth.user.id,
            op_type="node.transform",
            target=OperationTarget(sceneId=scene.id, nodeId=None, representationId=None),
            payload={"multiNodePatch": forward_patches},
            inverse_payload={"multiNodePatch": inverse_patches},
        )
        db.commit()

    return _build_scene_graph_response(db, project, scene)


@router.post(
    "/scene/align",
    response_model=SceneGraphResponse,
    summary="Align or distribute multiple selected scene nodes with atomic Undo/Redo",
)
def align_or_distribute_nodes(
    project_id: UUID,
    payload: AlignDistributeRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    import copy

    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    all_nodes = list(db.scalars(select(SceneNodeModel).where(SceneNodeModel.scene_id == scene.id)).all())
    by_id = {n.id: n for n in all_nodes}
    targets = [by_id[nid] for nid in payload.node_ids if nid in by_id and not by_id[nid].locked]
    if len(targets) < 2:
        raise AppError("Select at least 2 unlocked nodes to align.", code="INSUFFICIENT_NODES", status_code=400)

    world_mats = _compute_world_matrix_map(all_nodes)
    aabbs = {n.id: _node_world_aabb(n, world_mats[n.id]) for n in targets}
    mode = payload.mode

    deltas: dict[UUID, tuple[float, float, float]] = {}
    if mode == "left":
        target_x = min(aabbs[n.id][0][0] for n in targets)
        for n in targets:
            deltas[n.id] = (target_x - aabbs[n.id][0][0], 0.0, 0.0)
    elif mode == "right":
        target_x = max(aabbs[n.id][1][0] for n in targets)
        for n in targets:
            deltas[n.id] = (target_x - aabbs[n.id][1][0], 0.0, 0.0)
    elif mode == "center_x":
        avg_x = sum((aabbs[n.id][0][0] + aabbs[n.id][1][0]) * 0.5 for n in targets) / len(targets)
        for n in targets:
            cx = (aabbs[n.id][0][0] + aabbs[n.id][1][0]) * 0.5
            deltas[n.id] = (avg_x - cx, 0.0, 0.0)
    elif mode == "bottom":
        target_y = min(aabbs[n.id][0][1] for n in targets)
        for n in targets:
            deltas[n.id] = (0.0, target_y - aabbs[n.id][0][1], 0.0)
    elif mode == "top":
        target_y = max(aabbs[n.id][1][1] for n in targets)
        for n in targets:
            deltas[n.id] = (0.0, target_y - aabbs[n.id][1][1], 0.0)
    elif mode == "center_y":
        avg_y = sum((aabbs[n.id][0][1] + aabbs[n.id][1][1]) * 0.5 for n in targets) / len(targets)
        for n in targets:
            cy = (aabbs[n.id][0][1] + aabbs[n.id][1][1]) * 0.5
            deltas[n.id] = (0.0, avg_y - cy, 0.0)
    elif mode == "back":
        target_z = min(aabbs[n.id][0][2] for n in targets)
        for n in targets:
            deltas[n.id] = (0.0, 0.0, target_z - aabbs[n.id][0][2])
    elif mode == "front":
        target_z = max(aabbs[n.id][1][2] for n in targets)
        for n in targets:
            deltas[n.id] = (0.0, 0.0, target_z - aabbs[n.id][1][2])
    elif mode == "center_z":
        avg_z = sum((aabbs[n.id][0][2] + aabbs[n.id][1][2]) * 0.5 for n in targets) / len(targets)
        for n in targets:
            cz = (aabbs[n.id][0][2] + aabbs[n.id][1][2]) * 0.5
            deltas[n.id] = (0.0, 0.0, avg_z - cz)
    elif mode in ("distribute_x", "distribute_y", "distribute_z"):
        axis_idx = {"distribute_x": 0, "distribute_y": 1, "distribute_z": 2}[mode]
        ordered = sorted(targets, key=lambda n: (aabbs[n.id][0][axis_idx] + aabbs[n.id][1][axis_idx]) * 0.5)
        start_c = (aabbs[ordered[0].id][0][axis_idx] + aabbs[ordered[0].id][1][axis_idx]) * 0.5
        end_c = (aabbs[ordered[-1].id][0][axis_idx] + aabbs[ordered[-1].id][1][axis_idx]) * 0.5
        span = end_c - start_c
        for i, n in enumerate(ordered):
            cur_c = (aabbs[n.id][0][axis_idx] + aabbs[n.id][1][axis_idx]) * 0.5
            want_c = start_c + (span * i / float(len(ordered) - 1))
            d_vec = [0.0, 0.0, 0.0]
            d_vec[axis_idx] = want_c - cur_c
            deltas[n.id] = (d_vec[0], d_vec[1], d_vec[2])

    forward_patches: list[dict[str, Any]] = []
    inverse_patches: list[dict[str, Any]] = []
    for n in targets:
        dx, dy, dz = deltas[n.id]
        old_tr = copy.deepcopy(n.transform or Transform3D().model_dump(mode="json"))
        new_tr = copy.deepcopy(old_tr)
        nt = new_tr.setdefault("translation", {"x": 0.0, "y": 0.0, "z": 0.0})
        nt["x"] = round(float(nt.get("x", 0.0)) + dx, 4)
        nt["y"] = round(float(nt.get("y", 0.0)) + dy, 4)
        nt["z"] = round(float(nt.get("z", 0.0)) + dz, 4)

        old_bounds = copy.deepcopy(n.bounds)
        new_bounds = None
        if old_bounds and isinstance(old_bounds.get("min"), dict) and isinstance(old_bounds.get("max"), dict):
            new_bounds = {
                "min": {
                    "x": round(float(old_bounds["min"]["x"]) + dx, 4),
                    "y": round(float(old_bounds["min"]["y"]) + dy, 4),
                    "z": round(float(old_bounds["min"]["z"]) + dz, 4),
                },
                "max": {
                    "x": round(float(old_bounds["max"]["x"]) + dx, 4),
                    "y": round(float(old_bounds["max"]["y"]) + dy, 4),
                    "z": round(float(old_bounds["max"]["z"]) + dz, 4),
                },
            }

        inverse_patches.append({"nodeId": str(n.id), "patch": {"transform": old_tr, "bounds": old_bounds}})
        forward_patches.append({"nodeId": str(n.id), "patch": {"transform": new_tr, "bounds": new_bounds}})
        n.transform = new_tr
        if new_bounds is not None:
            n.bounds = new_bounds
        db.add(n)

    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="node.transform",
        target=OperationTarget(sceneId=scene.id, nodeId=None, representationId=None),
        payload={"multiNodePatch": forward_patches},
        inverse_payload={"multiNodePatch": inverse_patches},
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)


@router.delete(
    "/scene/nodes/{node_id}/openings/{opening_id}",
    response_model=SceneGraphResponse,
    summary="Remove a carved opening from a parametric wall node and regenerate solid wall geometry",
)
def delete_wall_opening(
    project_id: UUID,
    node_id: UUID,
    opening_id: str,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    node = db.scalar(
        select(SceneNodeModel).where(SceneNodeModel.id == node_id, SceneNodeModel.scene_id == scene.id)
    )
    if node is None:
        raise AppError("Scene node not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)
    if node.locked:
        raise AppError("Unlock wall before removing openings.", code="NODE_LOCKED", status_code=409)

    slug = _resolve_node_parametric_slug(db, node)
    params = dict(node.parametric_config or {})
    orig = list(params.get("openings") or [])
    filtered = [o for o in orig if isinstance(o, dict) and o.get("id") != opening_id]
    if len(filtered) == len(orig):
        raise AppError("Wall opening not found.", code="OPENING_NOT_FOUND", status_code=404)
    params["openings"] = filtered

    return _apply_parametric_regeneration(
        db=db,
        project=project,
        scene=scene,
        node=node,
        user_id=auth.user.id,
        slug=slug,
        next_params=params,
        next_material_overrides=node.material_overrides,
    )


@router.post(
    "/scene/nodes/paste",
    response_model=SceneGraphResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Paste copied or cut scene node snapshots into the active scene with atomic Undo/Redo",
)
def paste_scene_nodes(
    project_id: UUID,
    payload: PasteNodesRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    existing_ids = set(
        db.scalars(select(SceneNodeModel.id).where(SceneNodeModel.scene_id == scene.id)).all()
    )
    storage = get_storage_adapter()
    id_remap: dict[UUID, UUID] = {}
    created_nodes: list[SceneNodeModel] = []
    off = payload.offset

    for item in payload.items:
        tr = item.transform.model_dump(mode="json")
        # Offset only top-level pasted roots (children inherit parent transform offset)
        is_child_of_pasted = item.parent_id is not None and any(
            it.source_id == item.parent_id for it in payload.items
        )
        if not is_child_of_pasted:
            tr["translation"]["x"] = round(float(tr["translation"].get("x", 0.0)) + float(off.x), 4)
            tr["translation"]["y"] = round(float(tr["translation"].get("y", 0.0)) + float(off.y), 4)
            tr["translation"]["z"] = round(float(tr["translation"].get("z", 0.0)) + float(off.z), 4)

        new_rep_id: UUID | None = None
        src_rep = (
            db.scalar(select(RepresentationModel).where(RepresentationModel.id == item.representation_id))
            if item.representation_id
            else None
        )
        if src_rep is not None:
            src_asset = db.scalar(select(AssetModel).where(AssetModel.id == src_rep.asset_id))
            if src_asset is not None:
                try:
                    raw_bytes = storage.get_bytes(src_asset.storage_key)
                except FileNotFoundError:
                    raw_bytes = None
                if raw_bytes is not None:
                    if src_rep.format.lower() == "glb":
                        _, rep_copy = _persist_new_glb_representation(
                            db=db,
                            project=project,
                            scene=scene,
                            source_rep=src_rep,
                            glb_bytes=raw_bytes,
                            bounds=src_rep.bounds,
                            triangle_count=int(src_rep.element_count or 0),
                            label=f"paste_{item.name[:24].replace(' ', '_')}",
                            op_tag="paste",
                        )
                    else:
                        _, rep_copy = _persist_new_ply_representation(
                            db=db,
                            project=project,
                            scene=scene,
                            source_rep=src_rep,
                            ply_bytes=raw_bytes,
                            bounds=src_rep.bounds,
                            element_count=int(src_rep.element_count or 0),
                            label=f"paste_{item.name[:24].replace(' ', '_')}",
                            op_tag="paste",
                        )
                    new_rep_id = rep_copy.id

        resolved_parent: UUID | None = None
        if item.parent_id and item.parent_id in id_remap:
            resolved_parent = id_remap[item.parent_id]
        elif item.parent_id and item.parent_id in existing_ids:
            resolved_parent = item.parent_id

        new_bounds = copy.deepcopy(item.bounds)
        if not is_child_of_pasted and new_bounds and isinstance(new_bounds.get("min"), dict):
            new_bounds = {
                "min": {
                    "x": round(float(new_bounds["min"]["x"]) + float(off.x), 4),
                    "y": round(float(new_bounds["min"]["y"]) + float(off.y), 4),
                    "z": round(float(new_bounds["min"]["z"]) + float(off.z), 4),
                },
                "max": {
                    "x": round(float(new_bounds["max"]["x"]) + float(off.x), 4),
                    "y": round(float(new_bounds["max"]["y"]) + float(off.y), 4),
                    "z": round(float(new_bounds["max"]["z"]) + float(off.z), 4),
                },
            }

        pasted = SceneNodeModel(
            scene_id=scene.id,
            parent_id=resolved_parent,
            name=(item.name if item.name.endswith("(Copy)") else f"{item.name} (Copy)"),
            node_type=item.node_type,
            transform=tr,
            visible=item.visible,
            locked=False,
            representation_id=new_rep_id,
            asset_definition_id=item.asset_definition_id,
            asset_version=item.asset_version,
            geometry_type=item.geometry_type,
            parametric_config=copy.deepcopy(item.parametric_config),
            material_overrides=copy.deepcopy(item.material_overrides),
            instance_properties=copy.deepcopy(item.instance_properties),
            bounds=new_bounds,
            sort_order=item.sort_order + 1,
            metadata_json=copy.deepcopy(item.metadata or {}),
        )
        db.add(pasted)
        db.flush()
        if item.source_id:
            id_remap[item.source_id] = pasted.id
        if new_rep_id:
            rep_row = db.scalar(select(RepresentationModel).where(RepresentationModel.id == new_rep_id))
            if rep_row:
                rep_row.node_id = pasted.id
                db.add(rep_row)
        created_nodes.append(pasted)

    snaps = [_snapshot_node(n) for n in created_nodes]
    created_ids = [str(n.id) for n in created_nodes]
    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="node.create",
        target=OperationTarget(sceneId=scene.id, nodeId=created_nodes[0].id if len(created_nodes) == 1 else None, representationId=None),
        payload={"restoreNodeSnapshots": snaps},
        inverse_payload={"deleteNodeIds": created_ids},
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)


def _resolve_asset_glb_and_meta(
    db: Session,
    asset_def: AssetDefinitionModel,
    variant_id: str | None = None,
    override_materials: dict[str, Any] | None = None,
) -> tuple[bytes, dict[str, Any], int, dict[str, Any], str, dict[str, Any], str]:
    from app.services.library_catalog import build_library_asset_glb
    from app.services.parametric_engine import (
        PARAMETRIC_DEFINITIONS,
        validate_and_normalize_parameters,
    )

    variant_overrides: dict[str, Any] = {}
    variant_label = ""
    if variant_id:
        for v in asset_def.variants or []:
            if isinstance(v, dict) and v.get("id") == variant_id:
                variant_overrides = copy.deepcopy(v.get("overrides") or {})
                variant_label = str(v.get("name") or "")
                break

    params = copy.deepcopy(asset_def.default_parameters or {})
    params.update(variant_overrides)
    asset_meta = asset_def.metadata_json or {}
    effective_slug = asset_meta.get("sourceSlug") or asset_def.slug
    if effective_slug in PARAMETRIC_DEFINITIONS:
        params = validate_and_normalize_parameters(effective_slug, params)

    mat_overrides = (
        copy.deepcopy(override_materials)
        if override_materials is not None
        else (copy.deepcopy(variant_overrides) if variant_overrides else None)
    )
    tri_count = int(asset_def.polygon_count or 12)
    local_bounds = asset_meta.get("bounds") or {
        "min": {"x": -0.5, "y": -0.5, "z": -0.5},
        "max": {"x": 0.5, "y": 0.5, "z": 0.5},
    }
    if asset_def.source_kind == "user" and asset_def.geometry_type != "parametric" and asset_def.model_storage_key:
        try:
            glb_bytes = get_storage_adapter().get_bytes(asset_def.model_storage_key)
        except FileNotFoundError as exc:
            raise AppError(
                "Stored asset model binary is unavailable.",
                code="PERSONAL_ASSET_FILE_MISSING",
                status_code=404,
            ) from exc
    else:
        glb_bytes, gen_meta = build_library_asset_glb(
            effective_slug,
            params,
            variant_overrides=(mat_overrides or None),
        )
        tri_count = int(gen_meta.get("triangleCount") or tri_count)
        local_bounds = gen_meta.get("bounds") or local_bounds

    return glb_bytes, local_bounds, tri_count, params, effective_slug, (mat_overrides or {}), variant_label


@router.post(
    "/scene/nodes/{node_id}/replace-asset",
    response_model=SceneGraphResponse,
    summary="Replace an existing scene node with another library or personal asset while preserving its transform",
)
def replace_node_asset(
    project_id: UUID,
    node_id: UUID,
    payload: ReplaceNodeAssetRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    node = db.scalar(
        select(SceneNodeModel).where(SceneNodeModel.id == node_id, SceneNodeModel.scene_id == scene.id)
    )
    if node is None:
        raise AppError("Scene node not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)
    if node.locked:
        raise AppError("Unlock node before replacing its asset.", code="NODE_LOCKED", status_code=409)

    asset_def = db.scalar(
        select(AssetDefinitionModel).where(AssetDefinitionModel.id == payload.library_asset_id)
    )
    if asset_def is None:
        raise AppError("Replacement library asset not found.", code="LIBRARY_ASSET_NOT_FOUND", status_code=404)
    if not asset_def.is_public and asset_def.owner_id != auth.user.id:
        raise AppError("You do not have permission to access this asset.", code="FORBIDDEN", status_code=403)

    override_mats = node.material_overrides if (payload.preserve_materials and node.material_overrides) else None
    glb_bytes, local_bounds, tri_count, params, effective_slug, mat_overrides, variant_label = _resolve_asset_glb_and_meta(
        db=db,
        asset_def=asset_def,
        variant_id=payload.variant_id,
        override_materials=override_mats,
    )

    _, rep = _persist_new_glb_representation(
        db=db,
        project=project,
        scene=scene,
        source_rep=None,
        glb_bytes=glb_bytes,
        bounds=local_bounds,
        triangle_count=tri_count,
        label=f"replace_{asset_def.slug.replace('.', '_')}",
        op_tag="replace_asset",
    )
    rep.node_id = node.id
    db.add(rep)

    cur_tr = copy.deepcopy(node.transform or Transform3D().model_dump(mode="json"))
    new_bounds = compute_transformed_world_bounds(local_bounds, cur_tr)
    next_name = node.name if payload.preserve_name else asset_def.name
    next_inst = {
        **(node.instance_properties or {}),
        "variantId": payload.variant_id,
        "variantName": variant_label or None,
    }
    next_meta = {
        **(node.metadata_json or {}),
        "librarySlug": effective_slug,
        "categoryId": asset_def.category_id or asset_def.category,
        "subcategoryId": asset_def.subcategory_id or asset_def.subcategory,
        "assetType": asset_def.asset_type,
        "evidenceType": "library_asset",
        "format": "glb",
    }

    old_patch = {
        "name": node.name,
        "representationId": str(node.representation_id) if node.representation_id else None,
        "assetDefinitionId": str(node.asset_definition_id) if node.asset_definition_id else None,
        "assetVersion": node.asset_version,
        "geometryType": node.geometry_type,
        "parametricConfig": copy.deepcopy(node.parametric_config),
        "materialOverrides": copy.deepcopy(node.material_overrides),
        "instanceProperties": copy.deepcopy(node.instance_properties),
        "bounds": copy.deepcopy(node.bounds),
        "metadata": copy.deepcopy(node.metadata_json),
    }
    new_patch = {
        "name": next_name,
        "representationId": str(rep.id),
        "assetDefinitionId": str(asset_def.id),
        "assetVersion": asset_def.version,
        "geometryType": asset_def.geometry_type,
        "parametricConfig": params,
        "materialOverrides": mat_overrides or None,
        "instanceProperties": next_inst,
        "bounds": new_bounds,
        "metadata": next_meta,
    }

    _apply_node_patch(node, new_patch)
    db.add(node)
    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="representation.attach",
        target=OperationTarget(sceneId=scene.id, nodeId=node.id, representationId=rep.id),
        payload={"multiNodePatch": [{"nodeId": str(node.id), "patch": new_patch}]},
        inverse_payload={"multiNodePatch": [{"nodeId": str(node.id), "patch": old_patch}]},
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)


@router.post(
    "/scene/nodes/{node_id}/make-unique",
    response_model=SceneGraphResponse,
    summary="Detach an instance into its own unique personal component definition",
)
def make_component_unique(
    project_id: UUID,
    node_id: UUID,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    node = db.scalar(
        select(SceneNodeModel).where(SceneNodeModel.id == node_id, SceneNodeModel.scene_id == scene.id)
    )
    if node is None:
        raise AppError("Scene node not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)
    if node.locked:
        raise AppError("Unlock node before making it unique.", code="NODE_LOCKED", status_code=409)
    if not node.asset_definition_id:
        raise AppError("Node is not linked to a shared component definition.", code="NOT_A_COMPONENT", status_code=400)

    src_def = db.scalar(
        select(AssetDefinitionModel).where(AssetDefinitionModel.id == node.asset_definition_id)
    )
    if src_def is None:
        raise AppError("Source component definition not found.", code="LIBRARY_ASSET_NOT_FOUND", status_code=404)

    storage = get_storage_adapter()
    new_model_key: str | None = None
    if node.representation_id:
        rep = db.scalar(select(RepresentationModel).where(RepresentationModel.id == node.representation_id))
        if rep is not None:
            asset_row = db.scalar(select(AssetModel).where(AssetModel.id == rep.asset_id))
            if asset_row is not None:
                try:
                    raw = storage.get_bytes(asset_row.storage_key)
                    new_model_key = f"personal_assets/{auth.user.id}/unique_{uuid.uuid4().hex[:12]}.glb"
                    storage.put_bytes(new_model_key, raw)
                except FileNotFoundError:
                    new_model_key = None

    unique_slug = f"user.unique.{uuid.uuid4().hex[:10]}"
    meta_copy = copy.deepcopy(src_def.metadata_json or {})
    meta_copy["sourceSlug"] = meta_copy.get("sourceSlug") or src_def.slug
    meta_copy["uniqueFromDefinitionId"] = str(src_def.id)
    unique_def = AssetDefinitionModel(
        slug=unique_slug,
        name=f"{node.name} (Unique)",
        description=src_def.description or "Unique component fork",
        category=src_def.category,
        subcategory=src_def.subcategory,
        category_id=src_def.category_id or src_def.category,
        subcategory_id=src_def.subcategory_id or src_def.subcategory,
        tags=list(src_def.tags or []),
        geometry_type=node.geometry_type or src_def.geometry_type,
        default_parameters=copy.deepcopy(node.parametric_config or src_def.default_parameters or {}),
        default_dimensions=copy.deepcopy(src_def.default_dimensions or {}),
        asset_type=src_def.asset_type,
        source_kind="user",
        owner_id=auth.user.id,
        is_public=False,
        model_storage_key=new_model_key or src_def.model_storage_key,
        polygon_count=src_def.polygon_count,
        variants=[],
        metadata_json=meta_copy,
    )
    db.add(unique_def)
    db.flush()

    old_patch = {
        "assetDefinitionId": str(node.asset_definition_id),
        "instanceProperties": copy.deepcopy(node.instance_properties),
    }
    new_inst = {
        **(node.instance_properties or {}),
        "uniqueFromDefinitionId": str(node.asset_definition_id),
        "isUniqueCopy": True,
    }
    new_patch = {
        "assetDefinitionId": str(unique_def.id),
        "instanceProperties": new_inst,
    }
    _apply_node_patch(node, new_patch)
    db.add(node)

    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="node.transform",
        target=OperationTarget(sceneId=scene.id, nodeId=node.id, representationId=node.representation_id),
        payload={"multiNodePatch": [{"nodeId": str(node.id), "patch": new_patch}]},
        inverse_payload={"multiNodePatch": [{"nodeId": str(node.id), "patch": old_patch}]},
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)


@router.post(
    "/scene/nodes/{node_id}/sync-instances",
    response_model=SceneGraphResponse,
    summary="Push geometry, scale, parametric config, and material overrides from one instance to all compatible sibling instances",
)
def sync_component_instances(
    project_id: UUID,
    node_id: UUID,
    payload: SyncComponentInstancesRequest | None = Body(default=None),
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    src = db.scalar(
        select(SceneNodeModel).where(SceneNodeModel.id == node_id, SceneNodeModel.scene_id == scene.id)
    )
    if src is None:
        raise AppError("Scene node not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)
    if not src.asset_definition_id:
        raise AppError("Node has no shared component definition.", code="NOT_A_COMPONENT", status_code=400)

    siblings = list(
        db.scalars(
            select(SceneNodeModel).where(
                SceneNodeModel.scene_id == scene.id,
                SceneNodeModel.asset_definition_id == src.asset_definition_id,
                SceneNodeModel.id != src.id,
            )
        ).all()
    )
    unlocked_siblings = [s for s in siblings if not s.locked]
    if not unlocked_siblings:
        return _build_scene_graph_response(db, project, scene)

    src_rep = (
        db.scalar(select(RepresentationModel).where(RepresentationModel.id == src.representation_id))
        if src.representation_id
        else None
    )
    src_bytes: bytes | None = None
    if src_rep is not None:
        src_asset = db.scalar(select(AssetModel).where(AssetModel.id == src_rep.asset_id))
        if src_asset is not None:
            try:
                src_bytes = get_storage_adapter().get_bytes(src_asset.storage_key)
            except FileNotFoundError:
                src_bytes = None

    src_scale = (src.transform or {}).get("scale") or {"x": 1.0, "y": 1.0, "z": 1.0}
    forward_patches: list[dict[str, Any]] = []
    inverse_patches: list[dict[str, Any]] = []

    override_policy = payload.override_policy if payload else "preserve_instance_materials"

    for sib in unlocked_siblings:
        old_patch = {
            "representationId": str(sib.representation_id) if sib.representation_id else None,
            "parametricConfig": copy.deepcopy(sib.parametric_config),
            "materialOverrides": copy.deepcopy(sib.material_overrides),
            "instanceProperties": copy.deepcopy(sib.instance_properties),
            "transform": copy.deepcopy(sib.transform),
            "bounds": copy.deepcopy(sib.bounds),
        }
        new_rep_id = sib.representation_id
        local_bounds = src_rep.bounds if src_rep else None
        if src_rep is not None and src_bytes is not None:
            _, rep_copy = _persist_new_glb_representation(
                db=db,
                project=project,
                scene=scene,
                source_rep=src_rep,
                glb_bytes=src_bytes,
                bounds=src_rep.bounds,
                triangle_count=int(src_rep.element_count or 0),
                label=f"sync_{sib.name[:24].replace(' ', '_')}",
                op_tag="sync_instance",
            )
            rep_copy.node_id = sib.id
            db.add(rep_copy)
            new_rep_id = rep_copy.id

        next_tr = copy.deepcopy(sib.transform or Transform3D().model_dump(mode="json"))
        next_tr["scale"] = copy.deepcopy(src_scale)
        next_bounds = (
            compute_transformed_world_bounds(local_bounds, next_tr)
            if local_bounds
            else recompute_node_world_bounds(db, sib, next_tr, old_transform=sib.transform)
        )
        sib_has_custom_mat = bool((sib.instance_properties or {}).get("hasMaterialOverride"))
        next_mat_ov = (
            copy.deepcopy(src.material_overrides)
            if (override_policy == "sync_all" or not sib_has_custom_mat)
            else copy.deepcopy(sib.material_overrides)
        )
        next_inst_props = copy.deepcopy(sib.instance_properties or {})
        if override_policy == "sync_all":
            next_inst_props["hasMaterialOverride"] = False
        new_patch = {
            "representationId": str(new_rep_id) if new_rep_id else None,
            "parametricConfig": copy.deepcopy(src.parametric_config),
            "materialOverrides": next_mat_ov,
            "instanceProperties": next_inst_props,
            "transform": next_tr,
            "bounds": next_bounds,
        }
        _apply_node_patch(sib, new_patch)
        db.add(sib)
        inverse_patches.append({"nodeId": str(sib.id), "patch": old_patch})
        forward_patches.append({"nodeId": str(sib.id), "patch": new_patch})

    # Also update personal AssetDefinition defaults when user owns the component definition
    asset_def = db.scalar(select(AssetDefinitionModel).where(AssetDefinitionModel.id == src.asset_definition_id))
    if asset_def is not None and asset_def.owner_id == auth.user.id:
        if src.parametric_config:
            asset_def.default_parameters = copy.deepcopy(src.parametric_config)
        meta = copy.deepcopy(asset_def.metadata_json or {})
        if src.material_overrides is not None:
            meta["savedMaterialOverrides"] = copy.deepcopy(src.material_overrides)
        asset_def.metadata_json = meta
        db.add(asset_def)

    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="node.transform",
        target=OperationTarget(sceneId=scene.id, nodeId=src.id, representationId=src.representation_id),
        payload={"multiNodePatch": forward_patches},
        inverse_payload={"multiNodePatch": inverse_patches},
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)


@router.post(
    "/scene/components/replace-all",
    response_model=SceneGraphResponse,
    summary="Replace all unlocked instances of a shared component definition with another catalog or personal asset",
)
def replace_all_component_instances(
    project_id: UUID,
    payload: ReplaceAllComponentInstancesRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    targets = [
        n
        for n in db.scalars(
            select(SceneNodeModel).where(
                SceneNodeModel.scene_id == scene.id,
                SceneNodeModel.asset_definition_id == payload.source_asset_definition_id,
            )
        ).all()
        if not n.locked
    ]
    if not targets:
        raise AppError("No unlocked component instances found to replace.", code="SCENE_NODE_NOT_FOUND", status_code=404)

    asset_def = db.scalar(
        select(AssetDefinitionModel).where(AssetDefinitionModel.id == payload.target_library_asset_id)
    )
    if asset_def is None:
        raise AppError("Replacement library asset not found.", code="LIBRARY_ASSET_NOT_FOUND", status_code=404)
    if not asset_def.is_public and asset_def.owner_id != auth.user.id:
        raise AppError("You do not have permission to access this asset.", code="FORBIDDEN", status_code=403)

    glb_bytes, local_bounds, tri_count, params, effective_slug, _, _ = _resolve_asset_glb_and_meta(
        db=db,
        asset_def=asset_def,
    )

    forward_patches: list[dict[str, Any]] = []
    inverse_patches: list[dict[str, Any]] = []
    for idx, node in enumerate(targets):
        _, rep = _persist_new_glb_representation(
            db=db,
            project=project,
            scene=scene,
            source_rep=None,
            glb_bytes=glb_bytes,
            bounds=local_bounds,
            triangle_count=tri_count,
            label=f"replace_all_{asset_def.slug.replace('.', '_')}_{idx + 1}",
            op_tag="replace_all",
        )
        rep.node_id = node.id
        db.add(rep)
        cur_tr = copy.deepcopy(node.transform or Transform3D().model_dump(mode="json"))
        new_bounds = compute_transformed_world_bounds(local_bounds, cur_tr)
        next_meta = {
            **(node.metadata_json or {}),
            "librarySlug": effective_slug,
            "categoryId": asset_def.category_id or asset_def.category,
            "subcategoryId": asset_def.subcategory_id or asset_def.subcategory,
            "assetType": asset_def.asset_type,
            "evidenceType": "library_asset",
            "format": "glb",
        }
        old_patch = {
            "name": node.name,
            "representationId": str(node.representation_id) if node.representation_id else None,
            "assetDefinitionId": str(node.asset_definition_id) if node.asset_definition_id else None,
            "assetVersion": node.asset_version,
            "geometryType": node.geometry_type,
            "parametricConfig": copy.deepcopy(node.parametric_config),
            "materialOverrides": copy.deepcopy(node.material_overrides),
            "bounds": copy.deepcopy(node.bounds),
            "metadata": copy.deepcopy(node.metadata_json),
        }
        new_patch = {
            "name": f"{asset_def.name} ({idx + 1})" if len(targets) > 1 else asset_def.name,
            "representationId": str(rep.id),
            "assetDefinitionId": str(asset_def.id),
            "assetVersion": asset_def.version,
            "geometryType": asset_def.geometry_type,
            "parametricConfig": params,
            "materialOverrides": copy.deepcopy(node.material_overrides) if payload.preserve_materials else None,
            "bounds": new_bounds,
            "metadata": next_meta,
        }
        _apply_node_patch(node, new_patch)
        db.add(node)
        inverse_patches.append({"nodeId": str(node.id), "patch": old_patch})
        forward_patches.append({"nodeId": str(node.id), "patch": new_patch})

    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="representation.attach",
        target=OperationTarget(sceneId=scene.id, nodeId=None, representationId=None),
        payload={"multiNodePatch": forward_patches},
        inverse_payload={"multiNodePatch": inverse_patches},
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)


def _create_parametric_floorplan_node(
    *,
    db: Session,
    project: ProjectModel,
    scene: SceneModel,
    slug: str,
    name: str,
    params: dict[str, Any],
    translation: Vector3,
    yaw_deg: float = 0.0,
    parent_id: UUID | None = None,
    extra_metadata: dict[str, Any] | None = None,
) -> SceneNodeModel:
    from app.services.parametric_engine import (
        build_parametric_geometry_glb,
        validate_and_normalize_parameters,
    )

    normalized = validate_and_normalize_parameters(slug, params)
    glb_bytes, gen_meta, final_params = build_parametric_geometry_glb(
        slug, normalized, label=name
    )
    local_bounds = gen_meta.get("bounds") or {
        "min": {"x": -0.5, "y": -0.5, "z": -0.5},
        "max": {"x": 0.5, "y": 0.5, "z": 0.5},
    }
    tri_count = int(gen_meta.get("triangleCount") or 12)
    asset_def = db.scalar(
        select(AssetDefinitionModel).where(AssetDefinitionModel.slug == slug)
    )
    _, rep = _persist_new_glb_representation(
        db=db,
        project=project,
        scene=scene,
        source_rep=None,
        glb_bytes=glb_bytes,
        bounds=local_bounds,
        triangle_count=tri_count,
        label=f"plan_{slug.replace('.', '_')}",
        op_tag="floorplan_create",
    )

    quat = _euler_deg_to_quat_xyzw(0.0, yaw_deg, 0.0)
    tr = Transform3D(
        translation=translation,
        rotation=Quaternion(x=quat[0], y=quat[1], z=quat[2], w=quat[3]),
        scale=Vector3(x=1.0, y=1.0, z=1.0),
    ).model_dump(mode="json")

    temp_node = SceneNodeModel(
        scene_id=scene.id,
        parent_id=parent_id,
        name=name,
        node_type="mesh",
        transform=tr,
        visible=True,
        locked=False,
        representation_id=rep.id,
        asset_definition_id=asset_def.id if asset_def else None,
        asset_version=asset_def.version if asset_def else 1,
        geometry_type="parametric",
        parametric_config=final_params,
        bounds=local_bounds,
        sort_order=20,
        metadata_json={
            "librarySlug": slug,
            "categoryId": "architecture",
            "assetType": "parametric",
            "evidenceType": "library_asset",
            "format": "glb",
            "createdFrom": "floorplan_2d",
            **(extra_metadata or {}),
        },
    )
    temp_node.bounds = compute_transformed_world_bounds(local_bounds, tr)
    db.add(temp_node)
    db.flush()
    rep.node_id = temp_node.id
    db.add(rep)
    return temp_node


@router.post(
    "/scene/floorplan/wall",
    response_model=SceneGraphResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a parametric wall node between two 2D floor-plan endpoints (shared scene graph)",
)
def create_floorplan_wall(
    project_id: UUID,
    payload: CreateFloorplanWallRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    import math

    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    dx = float(payload.bx) - float(payload.ax)
    dz = float(payload.bz) - float(payload.az)
    length = math.hypot(dx, dz)
    if length < 0.3:
        raise AppError("Wall length must be at least 0.30m.", code="INVALID_WALL_LENGTH", status_code=422)

    scene = _get_active_scene(db, project)
    slug = "arch.interior_wall" if payload.interior else "arch.wall"
    yaw_deg = math.degrees(math.atan2(-dz, dx))
    cx = (float(payload.ax) + float(payload.bx)) * 0.5
    cz = (float(payload.az) + float(payload.bz)) * 0.5
    wall_count = len(
        [
            n
            for n in db.scalars(select(SceneNodeModel).where(SceneNodeModel.scene_id == scene.id)).all()
            if isinstance(n.metadata_json, dict)
            and n.metadata_json.get("librarySlug") in ("arch.wall", "arch.interior_wall")
        ]
    )
    label = (payload.name or "").strip() or f"Wall {wall_count + 1}"
    elev = round(float(payload.elevation), 4)
    node = _create_parametric_floorplan_node(
        db=db,
        project=project,
        scene=scene,
        slug=slug,
        name=label,
        params={
            "length": round(length, 4),
            "height": round(float(payload.height), 4),
            "thickness": round(float(payload.thickness), 4),
            "material": payload.material or "painted_wall",
            "openings": [],
        },
        translation=Vector3(
            x=round(cx, 4),
            y=round(elev + float(payload.height) * 0.5, 4),
            z=round(cz, 4),
        ),
        yaw_deg=yaw_deg,
        extra_metadata={"floorLevel": int(payload.floor_level), "elevation": elev},
    )
    snap = _snapshot_node(node)
    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="node.create",
        target=OperationTarget(sceneId=scene.id, nodeId=node.id, representationId=node.representation_id),
        payload={"restoreNodeSnapshots": [snap]},
        inverse_payload={"deleteNodeIds": [str(node.id)]},
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)


@router.post(
    "/scene/floorplan/wall/{node_id}/split",
    response_model=SceneGraphResponse,
    summary="Split a parametric wall into two connected walls while preserving openings cleanly",
)
def split_floorplan_wall(
    project_id: UUID,
    node_id: UUID,
    payload: SplitFloorplanWallRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    import math

    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    src = db.scalar(
        select(SceneNodeModel).where(SceneNodeModel.id == node_id, SceneNodeModel.scene_id == scene.id)
    )
    if src is None:
        raise AppError("Wall node not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)
    if src.locked:
        raise AppError("Unlock wall before splitting.", code="NODE_LOCKED", status_code=409)

    slug = _resolve_node_parametric_slug(db, src)
    if slug not in ("arch.wall", "arch.interior_wall"):
        raise AppError("Only parametric walls can be split.", code="NOT_A_WALL", status_code=400)

    cfg = dict(src.parametric_config or {})
    total_len = float(cfg.get("length", 3.0))
    if total_len < 0.7:
        raise AppError("Wall is too short to split.", code="INVALID_WALL_LENGTH", status_code=422)

    t_split = float(payload.split_t)
    len_a = round(total_len * t_split, 4)
    len_b = round(total_len - len_a, 4)
    if len_a < 0.3 or len_b < 0.3:
        raise AppError("Split wall segments must each be at least 0.30m.", code="INVALID_WALL_LENGTH", status_code=422)

    tr = src.transform or {}
    pos = tr.get("translation") or {}
    rot = tr.get("rotation") or {}
    cx = float(pos.get("x", 0.0))
    cy = float(pos.get("y", 1.4))
    cz = float(pos.get("z", 0.0))
    qy = float(rot.get("y", 0.0))
    qw = float(rot.get("w", 1.0))
    yaw_rad = 2.0 * math.atan2(qy, qw)
    ux = math.cos(yaw_rad)
    uz = -math.sin(yaw_rad)
    ax, az = cx - ux * total_len * 0.5, cz - uz * total_len * 0.5
    mx, mz = ax + ux * len_a, az + uz * len_a
    bx, bz = cx + ux * total_len * 0.5, cz + uz * total_len * 0.5

    wall_h = float(cfg.get("height", 2.8))
    wall_t = float(cfg.get("thickness", 0.18))
    wall_mat = str(cfg.get("material", "painted_wall"))
    split_local_x = -total_len * 0.5 + len_a

    ops_a: list[dict[str, Any]] = []
    ops_b: list[dict[str, Any]] = []
    for o in list(cfg.get("openings") or []):
        ox = float(o.get("xOffset", 0.0))
        ow = float(o.get("width", 1.0))
        if ox + ow * 0.5 <= split_local_x - 0.04:
            cloned = dict(o)
            cloned["xOffset"] = round(ox + (total_len - len_a) * 0.5, 4)
            ops_a.append(cloned)
        elif ox - ow * 0.5 >= split_local_x + 0.04:
            cloned = dict(o)
            cloned["xOffset"] = round(ox - len_a * 0.5, 4)
            ops_b.append(cloned)

    old_snap = _snapshot_node(src)
    meta = dict(src.metadata_json or {})
    extra_meta = {
        k: meta[k]
        for k in ("floorLevel", "elevation")
        if k in meta
    }
    yaw_deg = math.degrees(yaw_rad)
    _delete_nodes_by_ids(db, scene.id, [src.id])

    wall_a = _create_parametric_floorplan_node(
        db=db,
        project=project,
        scene=scene,
        slug=slug,
        name=f"{src.name} A",
        params={"length": len_a, "height": wall_h, "thickness": wall_t, "material": wall_mat, "openings": ops_a},
        translation=Vector3(x=round((ax + mx) * 0.5, 4), y=cy, z=round((az + mz) * 0.5, 4)),
        yaw_deg=yaw_deg,
        extra_metadata=extra_meta,
    )
    wall_b = _create_parametric_floorplan_node(
        db=db,
        project=project,
        scene=scene,
        slug=slug,
        name=f"{src.name} B",
        params={"length": len_b, "height": wall_h, "thickness": wall_t, "material": wall_mat, "openings": ops_b},
        translation=Vector3(x=round((mx + bx) * 0.5, 4), y=cy, z=round((mz + bz) * 0.5, 4)),
        yaw_deg=yaw_deg,
        extra_metadata=extra_meta,
    )
    new_snaps = [_snapshot_node(wall_a), _snapshot_node(wall_b)]
    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="geometry.split",
        target=OperationTarget(sceneId=scene.id, nodeId=wall_a.id, nodeIds=[wall_a.id, wall_b.id]),
        payload={"deleteNodeIds": [str(src.id)], "restoreNodeSnapshots": new_snaps},
        inverse_payload={"deleteNodeIds": [str(wall_a.id), str(wall_b.id)], "restoreNodeSnapshots": [old_snap]},
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)


@router.post(
    "/scene/floorplan/room",
    response_model=SceneGraphResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a parametric rectangular or polygonal room (floor + ceiling + connected perimeter walls) atomically",
)
def create_floorplan_room(
    project_id: UUID,
    payload: CreateFloorplanRoomRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    import math
    from app.services.parametric_engine import validate_polygon_boundary_2d

    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    h = float(payload.wall_height)
    t = float(payload.wall_thickness)
    elev = round(float(payload.elevation), 4)
    fl_level = int(payload.floor_level)
    room_name = payload.name.strip()
    floor_thick = 0.18
    existing_nodes = list(
        db.scalars(select(SceneNodeModel).where(SceneNodeModel.scene_id == scene.id)).all()
    )

    def _matching_wall_exists(wx: float, wz: float, span: float, yaw_deg: float) -> bool:
        for en in existing_nodes:
            if not isinstance(en.metadata_json, dict):
                continue
            if en.metadata_json.get("librarySlug") not in ("arch.wall", "arch.interior_wall"):
                continue
            epos = (en.transform or {}).get("translation") or {}
            ecfg = en.parametric_config or {}
            if abs(float(epos.get("y", 0.0)) - (elev + h * 0.5)) > 0.35:
                continue
            if math.hypot(float(epos.get("x", 0.0)) - wx, float(epos.get("z", 0.0)) - wz) < 0.25 and abs(float(ecfg.get("length", 0.0)) - span) < 0.25:
                return True
        return False

    created: list[SceneNodeModel] = []
    poly_pts_world: list[tuple[float, float]] | None = None
    if payload.polygon_points:
        poly_pts_world = validate_polygon_boundary_2d(payload.polygon_points)
        n_pts = len(poly_pts_world)
        cx = sum(p[0] for p in poly_pts_world) / n_pts
        cz = sum(p[1] for p in poly_pts_world) / n_pts
        local_poly = [[round(p[0] - cx, 4), round(p[1] - cz, 4)] for p in poly_pts_world]
        xs = [p[0] for p in poly_pts_world]
        zs = [p[1] for p in poly_pts_world]
        w = max(0.5, round(max(xs) - min(xs), 4))
        d = max(0.5, round(max(zs) - min(zs), 4))
        det_sum = sum(
            poly_pts_world[i][0] * poly_pts_world[(i + 1) % n_pts][1]
            - poly_pts_world[(i + 1) % n_pts][0] * poly_pts_world[i][1]
            for i in range(n_pts)
        )
        area_sqm = round(abs(det_sum) * 0.5, 2)
        perimeter_m = round(
            sum(
                math.hypot(
                    poly_pts_world[(i + 1) % n_pts][0] - poly_pts_world[i][0],
                    poly_pts_world[(i + 1) % n_pts][1] - poly_pts_world[i][1],
                )
                for i in range(n_pts)
            ),
            2,
        )
        floor_params: dict[str, Any] = {
            "length": w,
            "width": d,
            "thickness": floor_thick,
            "elevation": elev,
            "material": payload.floor_material or "wood",
            "polygonPoints": local_poly,
        }
    else:
        w = float(payload.width)
        d = float(payload.depth)
        cx = float(payload.center_x)
        cz = float(payload.center_z)
        area_sqm = round(w * d, 2)
        perimeter_m = round(2.0 * (w + d), 2)
        floor_params = {
            "length": round(w, 4),
            "width": round(d, 4),
            "thickness": floor_thick,
            "elevation": elev,
            "material": payload.floor_material or "wood",
        }

    room_meta = {
        "floorLevel": fl_level,
        "elevation": elev,
        "roomType": payload.room_type or "room",
        "areaSqm": area_sqm,
        "perimeterM": perimeter_m,
    }
    floor_node = _create_parametric_floorplan_node(
        db=db,
        project=project,
        scene=scene,
        slug="arch.floor",
        name=f"{room_name} Floor",
        params=floor_params,
        translation=Vector3(x=round(cx, 4), y=round(elev - floor_thick * 0.5, 4), z=round(cz, 4)),
        yaw_deg=0.0,
        extra_metadata=room_meta,
    )
    created.append(floor_node)

    if payload.include_ceiling:
        ceil_params = dict(floor_params)
        ceil_params["material"] = "plaster"
        ceil_node = _create_parametric_floorplan_node(
            db=db,
            project=project,
            scene=scene,
            slug="arch.ceiling",
            name=f"{room_name} Ceiling",
            params=ceil_params,
            translation=Vector3(x=round(cx, 4), y=round(elev + h + floor_thick * 0.5, 4), z=round(cz, 4)),
            yaw_deg=0.0,
            extra_metadata={"floorLevel": fl_level, "elevation": elev},
        )
        created.append(ceil_node)

    wall_specs: list[tuple[str, float, float, float, float]] = []
    if poly_pts_world is not None:
        n_pts = len(poly_pts_world)
        for idx in range(n_pts):
            ax, az = poly_pts_world[idx]
            bx, bz = poly_pts_world[(idx + 1) % n_pts]
            dx, dz = bx - ax, bz - az
            span = math.hypot(dx, dz)
            if span < 0.3:
                continue
            yaw = math.degrees(math.atan2(-dz, dx))
            wall_specs.append((f"Wall {idx + 1}", span, (ax + bx) * 0.5, (az + bz) * 0.5, yaw))
    else:
        wall_specs = [
            ("North Wall", w, cx, cz - d * 0.5, 0.0),
            ("South Wall", w, cx, cz + d * 0.5, 0.0),
            ("West Wall", d, cx - w * 0.5, cz, 90.0),
            ("East Wall", d, cx + w * 0.5, cz, 90.0),
        ]

    for suffix, span, wx, wz, yaw in wall_specs:
        if _matching_wall_exists(wx, wz, span, yaw):
            continue
        wall = _create_parametric_floorplan_node(
            db=db,
            project=project,
            scene=scene,
            slug="arch.wall",
            name=f"{room_name} {suffix}",
            params={
                "length": round(span, 4),
                "height": round(h, 4),
                "thickness": round(t, 4),
                "material": payload.wall_material or "painted_wall",
                "openings": [],
            },
            translation=Vector3(x=round(wx, 4), y=round(elev + h * 0.5, 4), z=round(wz, 4)),
            yaw_deg=yaw,
            extra_metadata={"floorLevel": fl_level, "elevation": elev},
        )
        created.append(wall)

    snaps = [_snapshot_node(n) for n in created]
    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="node.create",
        target=OperationTarget(sceneId=scene.id, nodeId=None, representationId=None),
        payload={"restoreNodeSnapshots": snaps},
        inverse_payload={"deleteNodeIds": [str(n.id) for n in created]},
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)


@router.post(
    "/scene/boolean",
    response_model=SceneGraphResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Execute real 3D mesh Boolean CSG (Union, Subtract, Intersect) via Open3D with atomic Undo/Redo",
)
def execute_boolean_csg(
    project_id: UUID,
    payload: BooleanCsgRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    import numpy as np
    import open3d as o3d

    from app.services.custom_asset_io import (
        _compute_smooth_normals,
        _encode_clean_glb,
        _extract_merged_primitives_from_glb,
    )

    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)
    if payload.primary_node_id == payload.secondary_node_id:
        raise AppError("Select two distinct mesh objects for Boolean CSG.", code="INVALID_CSG_TARGET", status_code=400)

    scene = _get_active_scene(db, project)
    all_nodes = list(db.scalars(select(SceneNodeModel).where(SceneNodeModel.scene_id == scene.id)).all())
    by_id = {n.id: n for n in all_nodes}
    n_a = by_id.get(payload.primary_node_id)
    n_b = by_id.get(payload.secondary_node_id)
    if n_a is None or n_b is None:
        raise AppError("Selected mesh objects not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)
    if (n_a.locked or n_b.locked) and payload.delete_inputs:
        raise AppError("Unlock selected objects before running destructive Boolean CSG.", code="NODE_LOCKED", status_code=409)
    if not n_a.representation_id or not n_b.representation_id:
        raise AppError("Both objects must have 3D mesh representations for Boolean CSG.", code="MISSING_REPRESENTATION", status_code=400)

    rep_a = db.scalar(select(RepresentationModel).where(RepresentationModel.id == n_a.representation_id))
    rep_b = db.scalar(select(RepresentationModel).where(RepresentationModel.id == n_b.representation_id))
    if not rep_a or not rep_b or rep_a.format.lower() != "glb" or rep_b.format.lower() != "glb":
        raise AppError("Boolean CSG requires GLB mesh representations.", code="UNSUPPORTED_CSG_FORMAT", status_code=422)

    asset_a = db.scalar(select(AssetModel).where(AssetModel.id == rep_a.asset_id))
    asset_b = db.scalar(select(AssetModel).where(AssetModel.id == rep_b.asset_id))
    if not asset_a or not asset_b:
        raise AppError("Backing mesh binary missing.", code="ASSET_NOT_FOUND", status_code=404)

    storage = get_storage_adapter()
    glb_a = storage.get_bytes(asset_a.storage_key)
    glb_b = storage.get_bytes(asset_b.storage_key)
    world_mats = _compute_world_matrix_map(all_nodes)

    def _to_o3d_tensor_mesh(glb_bytes: bytes, world_mat: np.ndarray) -> o3d.t.geometry.TriangleMesh:
        parts = _extract_merged_primitives_from_glb(glb_bytes)
        all_v: list[np.ndarray] = []
        all_t: list[np.ndarray] = []
        offset = 0
        for part in parts:
            v = np.asarray(part["verts"], dtype=np.float64)
            t = np.asarray(part["tris"], dtype=np.int32).reshape(-1, 3)
            if len(v) == 0 or len(t) == 0:
                continue
            hom = np.hstack([v, np.ones((len(v), 1), dtype=np.float64)])
            v_world = (world_mat @ hom.T).T[:, :3]
            all_v.append(v_world)
            all_t.append(t + offset)
            offset += len(v_world)
        if not all_v:
            raise AppError("Mesh has no valid triangles for Boolean CSG.", code="EMPTY_MESH", status_code=422)
        verts_cat = np.vstack(all_v).astype(np.float32)
        tris_cat = np.vstack(all_t).astype(np.int32)
        legacy = o3d.geometry.TriangleMesh(
            vertices=o3d.utility.Vector3dVector(verts_cat.astype(np.float64)),
            triangles=o3d.utility.Vector3iVector(tris_cat),
        )
        legacy.remove_duplicated_vertices()
        legacy.remove_degenerate_triangles()
        return o3d.t.geometry.TriangleMesh.from_legacy(legacy)

    mesh_a = _to_o3d_tensor_mesh(glb_a, world_mats[n_a.id])
    mesh_b = _to_o3d_tensor_mesh(glb_b, world_mats[n_b.id])

    try:
        if payload.operation == "union":
            res_mesh = mesh_a.boolean_union(mesh_b)
        elif payload.operation == "intersect":
            res_mesh = mesh_a.boolean_intersection(mesh_b)
        else:
            res_mesh = mesh_a.boolean_difference(mesh_b)
    except Exception as exc:
        raise AppError(f"Boolean CSG failed: {exc}", code="BOOLEAN_CSG_ERROR", status_code=422) from exc

    res_verts = np.asarray(res_mesh.vertex.positions.numpy(), dtype=np.float32)
    res_tris = np.asarray(res_mesh.triangle.indices.numpy(), dtype=np.uint32).reshape(-1, 3)
    if len(res_verts) < 3 or len(res_tris) < 1:
        raise AppError("Boolean operation resulted in empty geometry.", code="BOOLEAN_EMPTY", status_code=422)

    vmin_w = res_verts.min(axis=0)
    vmax_w = res_verts.max(axis=0)
    center_w = (vmin_w + vmax_w) * 0.5
    local_verts = (res_verts - center_w).astype(np.float32)
    local_norms = _compute_smooth_normals(local_verts, res_tris)

    lmin = local_verts.min(axis=0)
    lmax = local_verts.max(axis=0)
    local_bounds = {
        "min": {"x": float(lmin[0]), "y": float(lmin[1]), "z": float(lmin[2])},
        "max": {"x": float(lmax[0]), "y": float(lmax[1]), "z": float(lmax[2])},
    }
    res_name = (payload.name or "").strip() or f"{n_a.name} ({payload.operation.upper()})"
    out_glb = _encode_clean_glb(
        [
            {
                "name": res_name,
                "verts": local_verts,
                "norms": local_norms,
                "tris": res_tris,
            }
        ],
        root_name=res_name,
    )

    _, out_rep = _persist_new_glb_representation(
        db=db,
        project=project,
        scene=scene,
        source_rep=None,
        glb_bytes=out_glb,
        bounds=local_bounds,
        triangle_count=int(len(res_tris)),
        label=f"csg_{payload.operation}",
        op_tag=f"boolean_{payload.operation}",
    )

    out_tr = Transform3D(
        translation=Vector3(
            x=round(float(center_w[0]), 4),
            y=round(float(center_w[1]), 4),
            z=round(float(center_w[2]), 4),
        ),
        rotation=Quaternion(x=0.0, y=0.0, z=0.0, w=1.0),
        scale=Vector3(x=1.0, y=1.0, z=1.0),
    ).model_dump(mode="json")

    world_bounds = {
        "min": {"x": round(float(vmin_w[0]), 4), "y": round(float(vmin_w[1]), 4), "z": round(float(vmin_w[2]), 4)},
        "max": {"x": round(float(vmax_w[0]), 4), "y": round(float(vmax_w[1]), 4), "z": round(float(vmax_w[2]), 4)},
    }
    out_node = SceneNodeModel(
        scene_id=scene.id,
        parent_id=n_a.parent_id,
        name=res_name,
        node_type="mesh",
        transform=out_tr,
        visible=True,
        locked=False,
        representation_id=out_rep.id,
        geometry_type="csg_boolean",
        bounds=world_bounds,
        sort_order=n_a.sort_order,
        metadata_json={
            "csgOperation": payload.operation,
            "sourceNodeIds": [str(n_a.id), str(n_b.id)],
            "evidenceType": "csg_boolean",
            "format": "glb",
        },
    )
    db.add(out_node)
    db.flush()
    out_rep.node_id = out_node.id
    db.add(out_rep)

    deleted_snaps: list[dict[str, Any]] = []
    deleted_ids: list[str] = []
    if payload.delete_inputs:
        deleted_snaps = [_snapshot_node(n_a), _snapshot_node(n_b)]
        deleted_ids = [str(n_a.id), str(n_b.id)]
        db.delete(n_a)
        db.delete(n_b)
        db.flush()

    created_snap = _snapshot_node(out_node)
    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="representation.attach",
        target=OperationTarget(sceneId=scene.id, nodeId=out_node.id, representationId=out_rep.id),
        payload={"createdNodeSnapshot": created_snap, "deleteNodeIds": deleted_ids},
        inverse_payload={"deleteCreatedNodeId": str(out_node.id), "restoreNodeSnapshots": deleted_snaps},
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)


@router.post(
    "/scene/nodes/{node_id}/switch-variant",
    response_model=SceneGraphResponse,
    summary="Switch a component instance to one of its master component variants while preserving transform",
)
def switch_component_variant(
    project_id: UUID,
    node_id: UUID,
    payload: SwitchVariantRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    node = db.scalar(
        select(SceneNodeModel).where(SceneNodeModel.id == node_id, SceneNodeModel.scene_id == scene.id)
    )
    if node is None:
        raise AppError("Scene node not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)
    if node.locked:
        raise AppError("Unlock component instance before changing variant.", code="NODE_LOCKED", status_code=409)
    if not node.asset_definition_id:
        raise AppError("Node has no linked component definition.", code="NOT_A_COMPONENT", status_code=400)

    asset_def = db.scalar(select(AssetDefinitionModel).where(AssetDefinitionModel.id == node.asset_definition_id))
    if asset_def is None:
        raise AppError("Master component definition not found.", code="LIBRARY_ASSET_NOT_FOUND", status_code=404)

    matched_var: dict[str, Any] | None = None
    for v in asset_def.variants or []:
        if isinstance(v, dict) and str(v.get("id")) == payload.variant_id:
            matched_var = copy.deepcopy(v)
            break
    if matched_var is None:
        raise AppError(f"Variant '{payload.variant_id}' not found on component.", code="VARIANT_NOT_FOUND", status_code=404)

    var_overrides = dict(matched_var.get("overrides") or {})
    glb_bytes, local_bounds, tri_count, params, effective_slug, _, var_label = _resolve_asset_glb_and_meta(
        db=db,
        asset_def=asset_def,
        variant_id=payload.variant_id,
    )
    # Apply explicit baseColorRgb/material from variant if present
    new_mat_ov = copy.deepcopy(node.material_overrides)
    has_custom_ov = bool((node.instance_properties or {}).get("hasMaterialOverride"))
    if not (payload.preserve_custom_material and has_custom_ov):
        if isinstance(var_overrides.get("materialOverrides"), dict):
            new_mat_ov = copy.deepcopy(var_overrides["materialOverrides"])
        elif isinstance(var_overrides.get("colorRgb"), list) and len(var_overrides["colorRgb"]) >= 3:
            rgb = [float(c) for c in var_overrides["colorRgb"][:3]]
            r_i, g_i, b_i = [max(0, min(255, int(round(c * 255)))) for c in rgb]
            new_mat_ov = {
                **(new_mat_ov or {}),
                "materialName": var_label or payload.variant_id,
                "baseColorRgb": rgb,
                "baseColorHex": f"#{r_i:02x}{g_i:02x}{b_i:02x}",
                "useTextures": False,
            }

    _, rep = _persist_new_glb_representation(
        db=db,
        project=project,
        scene=scene,
        source_rep=None,
        glb_bytes=glb_bytes,
        bounds=local_bounds,
        triangle_count=tri_count,
        label=f"var_{asset_def.slug.replace('.', '_')}_{payload.variant_id}",
        op_tag="variant_switch",
    )
    rep.node_id = node.id
    db.add(rep)

    cur_tr = copy.deepcopy(node.transform or Transform3D().model_dump(mode="json"))
    new_bounds = compute_transformed_world_bounds(local_bounds, cur_tr)
    next_inst = {
        **(node.instance_properties or {}),
        "variantId": payload.variant_id,
        "variantName": var_label or payload.variant_id,
    }
    old_patch = {
        "representationId": str(node.representation_id) if node.representation_id else None,
        "parametricConfig": copy.deepcopy(node.parametric_config),
        "materialOverrides": copy.deepcopy(node.material_overrides),
        "instanceProperties": copy.deepcopy(node.instance_properties),
        "bounds": copy.deepcopy(node.bounds),
    }
    new_patch = {
        "representationId": str(rep.id),
        "parametricConfig": params,
        "materialOverrides": new_mat_ov,
        "instanceProperties": next_inst,
        "bounds": new_bounds,
    }
    _apply_node_patch(node, new_patch)
    db.add(node)

    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="node.transform",
        target=OperationTarget(sceneId=scene.id, nodeId=node.id, representationId=rep.id),
        payload={"multiNodePatch": [{"nodeId": str(node.id), "patch": new_patch}]},
        inverse_payload={"multiNodePatch": [{"nodeId": str(node.id), "patch": old_patch}]},
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)


@router.post(
    "/scene/nodes/{node_id}/reset-to-master",
    response_model=SceneGraphResponse,
    summary="Reset a component instance to its master definition geometry, parameters, and default materials while keeping transform",
)
def reset_component_instance_to_master(
    project_id: UUID,
    node_id: UUID,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    node = db.scalar(
        select(SceneNodeModel).where(SceneNodeModel.id == node_id, SceneNodeModel.scene_id == scene.id)
    )
    if node is None:
        raise AppError("Scene node not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)
    if node.locked:
        raise AppError("Unlock component instance before resetting.", code="NODE_LOCKED", status_code=409)
    if not node.asset_definition_id:
        raise AppError("Node is not linked to a master component.", code="NOT_A_COMPONENT", status_code=400)

    asset_def = db.scalar(select(AssetDefinitionModel).where(AssetDefinitionModel.id == node.asset_definition_id))
    if asset_def is None:
        raise AppError("Master component definition unavailable.", code="LIBRARY_ASSET_NOT_FOUND", status_code=404)

    glb_bytes, local_bounds, tri_count, params, _, _, _ = _resolve_asset_glb_and_meta(db=db, asset_def=asset_def)
    _, rep = _persist_new_glb_representation(
        db=db,
        project=project,
        scene=scene,
        source_rep=None,
        glb_bytes=glb_bytes,
        bounds=local_bounds,
        triangle_count=tri_count,
        label=f"reset_{asset_def.slug.replace('.', '_')}",
        op_tag="reset_to_master",
    )
    rep.node_id = node.id
    db.add(rep)

    cur_tr = copy.deepcopy(node.transform or Transform3D().model_dump(mode="json"))
    cur_tr["scale"] = {"x": 1.0, "y": 1.0, "z": 1.0}
    new_bounds = compute_transformed_world_bounds(local_bounds, cur_tr)
    saved_def_mat = copy.deepcopy(
        (asset_def.metadata_json or {}).get("savedMaterialOverrides")
        or (asset_def.default_material if (asset_def.default_material or {}).get("baseColorHex") or (asset_def.default_material or {}).get("materialId") else None)
    )
    next_inst = {
        **(node.instance_properties or {}),
        "hasMaterialOverride": False,
        "componentVersion": asset_def.version,
    }
    next_inst.pop("variantId", None)
    next_inst.pop("variantName", None)

    old_patch = {
        "representationId": str(node.representation_id) if node.representation_id else None,
        "assetVersion": node.asset_version,
        "parametricConfig": copy.deepcopy(node.parametric_config),
        "materialOverrides": copy.deepcopy(node.material_overrides),
        "instanceProperties": copy.deepcopy(node.instance_properties),
        "transform": copy.deepcopy(node.transform),
        "bounds": copy.deepcopy(node.bounds),
    }
    new_patch = {
        "representationId": str(rep.id),
        "assetVersion": asset_def.version,
        "parametricConfig": params,
        "materialOverrides": saved_def_mat,
        "instanceProperties": next_inst,
        "transform": cur_tr,
        "bounds": new_bounds,
    }
    _apply_node_patch(node, new_patch)
    db.add(node)

    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="node.transform",
        target=OperationTarget(sceneId=scene.id, nodeId=node.id, representationId=rep.id),
        payload={"multiNodePatch": [{"nodeId": str(node.id), "patch": new_patch}]},
        inverse_payload={"multiNodePatch": [{"nodeId": str(node.id), "patch": old_patch}]},
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)


@router.get(
    "/components/{asset_def_id}",
    response_model=ComponentMasterDetailResponse,
    summary="Inspect a reusable master component definition, child parts, variants, and provenance",
)
def get_master_component_detail(
    project_id: UUID,
    asset_def_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ComponentMasterDetailResponse:
    _get_authorized_project(db=db, project_id=project_id, user_id=current_user.id)
    ad = db.scalar(select(AssetDefinitionModel).where(AssetDefinitionModel.id == asset_def_id))
    if ad is None or not ad.is_active:
        raise AppError("Component definition not found.", code="COMPONENT_NOT_FOUND", status_code=404)
    if not ad.is_public and ad.owner_id != current_user.id:
        raise AppError("Access denied to private component.", code="FORBIDDEN", status_code=403)

    meta = ad.metadata_json or {}
    return ComponentMasterDetailResponse(
        id=ad.id,
        slug=ad.slug,
        name=ad.name,
        description=ad.description or "",
        categoryId=ad.category_id or ad.category,
        geometryType=ad.geometry_type,
        sourceKind=ad.source_kind,
        sourceType=ad.source_type or "user_saved",
        version=int(ad.version or 1),
        isOwner=bool(ad.owner_id == current_user.id),
        isPublic=bool(ad.is_public),
        licenseId=ad.license_id or "Private-User-Asset",
        provenance=dict(meta.get("provenance") or {"creatorName": (ad.license_info or {}).get("creatorName", "STARK")}),
        defaultDimensions={k: float(v) for k, v in (ad.default_dimensions or {}).items()},
        parameterSchema=list(ad.parameter_schema or []),
        defaultParameters=dict(ad.default_parameters or {}),
        defaultMaterial=dict(ad.default_material or {}),
        materialSlots=list(ad.material_slots or []),
        variants=[
            ComponentVariantSpec(id=str(v.get("id")), name=str(v.get("name")), overrides=dict(v.get("overrides") or {}))
            for v in (ad.variants or [])
            if isinstance(v, dict) and v.get("id")
        ],
        componentParts=list(meta.get("componentParts") or []),
        thumbnailUrl=f"/api/v1/library/assets/{ad.id}/thumbnail",
        createdAt=ad.created_at.isoformat(),
        updatedAt=ad.updated_at.isoformat(),
    )


@router.post(
    "/components/{asset_def_id}/update-master",
    response_model=SceneGraphResponse,
    summary="Edit master component definition, regenerate geometry, and safely propagate to linked instances preserving custom instance materials",
)
def update_master_component(
    project_id: UUID,
    asset_def_id: UUID,
    payload: UpdateMasterComponentRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    from app.services.library_catalog import render_glb_isometric_svg
    from app.services.mesh_texturing import export_scene_hierarchy_to_glb
    from app.services.parametric_engine import (
        PARAMETRIC_DEFINITIONS,
        build_parametric_geometry_glb,
        validate_and_normalize_parameters,
    )

    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    ad = db.scalar(select(AssetDefinitionModel).where(AssetDefinitionModel.id == asset_def_id))
    if ad is None or not ad.is_active:
        raise AppError("Component definition not found.", code="COMPONENT_NOT_FOUND", status_code=404)
    if ad.owner_id != auth.user.id:
        raise AppError("Only the component owner can modify the master definition directly. Use Make Unique first.", code="FORBIDDEN", status_code=403)

    old_ad_snap = {
        "id": str(ad.id),
        "name": ad.name,
        "description": ad.description,
        "version": int(ad.version or 1),
        "defaultParameters": copy.deepcopy(ad.default_parameters),
        "defaultMaterial": copy.deepcopy(ad.default_material),
        "variants": copy.deepcopy(ad.variants),
        "modelStorageKey": ad.model_storage_key,
        "polygonCount": int(ad.polygon_count or 0),
        "defaultDimensions": copy.deepcopy(ad.default_dimensions),
        "metadata": copy.deepcopy(ad.metadata_json),
    }

    meta = copy.deepcopy(ad.metadata_json or {})
    effective_slug = str(meta.get("sourceSlug") or ad.slug)
    storage = get_storage_adapter()

    if payload.name is not None:
        ad.name = payload.name.strip()
    if payload.description is not None:
        ad.description = payload.description.strip()
    if payload.default_parameters is not None:
        merged_p = {**(ad.default_parameters or {}), **payload.default_parameters}
        if effective_slug in PARAMETRIC_DEFINITIONS:
            merged_p = validate_and_normalize_parameters(effective_slug, merged_p)
        ad.default_parameters = merged_p
    if payload.default_material is not None:
        ad.default_material = copy.deepcopy(payload.default_material)
        meta["savedMaterialOverrides"] = copy.deepcopy(payload.default_material)
    if payload.variants is not None:
        ad.variants = [v.model_dump(mode="json") for v in payload.variants]

    parts_list = copy.deepcopy(meta.get("componentParts") or [])
    if payload.component_parts is not None:
        parts_list = copy.deepcopy(payload.component_parts)
    if payload.remove_part_id:
        parts_list = [p for p in parts_list if str(p.get("id")) != payload.remove_part_id]

    added_part_bytes: dict[str, bytes] = {}
    if payload.add_primitive_part and isinstance(payload.add_primitive_part, dict):
        part_slug = str(payload.add_primitive_part.get("slug") or "shape.cube")
        if part_slug not in PARAMETRIC_DEFINITIONS:
            part_slug = "shape.cube"
        part_id = str(payload.add_primitive_part.get("id") or f"part_{uuid.uuid4().hex[:8]}")
        part_name = str(payload.add_primitive_part.get("name") or "Added Part")
        part_pos = payload.add_primitive_part.get("position") or {"x": 0.0, "y": 0.5, "z": 0.0}
        part_params = validate_and_normalize_parameters(
            part_slug,
            payload.add_primitive_part.get("params") or {"width": 0.4, "height": 0.4, "depth": 0.4},
        )
        p_glb, _, _ = build_parametric_geometry_glb(part_slug, part_params, label=part_name)
        added_part_bytes[part_id] = p_glb
        parts_list.append(
            {
                "id": part_id,
                "parentId": None,
                "name": part_name,
                "visible": True,
                "librarySlug": part_slug,
                "transform": {
                    "translation": {
                        "x": float(part_pos.get("x", 0.0)),
                        "y": float(part_pos.get("y", 0.5)),
                        "z": float(part_pos.get("z", 0.0)),
                    },
                    "rotation": {"x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0},
                    "scale": {"x": 1.0, "y": 1.0, "z": 1.0},
                },
                "materialOverrides": payload.add_primitive_part.get("materialOverrides"),
            }
        )

    meta["componentParts"] = parts_list
    meta["partCount"] = len(parts_list)

    # Rebuild master GLB cleanly when parametric or child assembly changed
    new_glb_bytes: bytes | None = None
    local_bounds = meta.get("bounds") or {"min": {"x": -0.5, "y": -0.5, "z": -0.5}, "max": {"x": 0.5, "y": 0.5, "z": 0.5}}
    tri_count = int(ad.polygon_count or 12)

    if effective_slug in PARAMETRIC_DEFINITIONS and not added_part_bytes and not payload.remove_part_id and not (len(parts_list) > 1):
        new_glb_bytes, gen_meta, _ = build_parametric_geometry_glb(effective_slug, ad.default_parameters or {}, label=ad.name)
        local_bounds = gen_meta.get("bounds") or local_bounds
        tri_count = int(gen_meta.get("triangleCount") or tri_count)
    elif added_part_bytes or payload.remove_part_id or payload.component_parts is not None or (ad.default_material and ad.model_storage_key):
        base_items: list[dict[str, Any]] = []
        if ad.model_storage_key:
            try:
                existing_glb = storage.get_bytes(ad.model_storage_key)
                if not payload.remove_part_id:
                    base_items.append(
                        {
                            "id": "master_base",
                            "parentId": None,
                            "name": ad.name,
                            "transform": {"translation": {"x": 0, "y": 0, "z": 0}, "rotation": {"x": 0, "y": 0, "z": 0, "w": 1}, "scale": {"x": 1, "y": 1, "z": 1}},
                            "materialOverrides": ad.default_material or None,
                            "glbBytes": existing_glb,
                        }
                    )
            except FileNotFoundError:
                pass
        for pid_str, p_bytes in added_part_bytes.items():
            matched_part = next((p for p in parts_list if str(p.get("id")) == pid_str), None)
            if matched_part and matched_part.get("visible", True):
                base_items.append(
                    {
                        "id": pid_str,
                        "parentId": None,
                        "name": str(matched_part.get("name") or "Part"),
                        "transform": matched_part.get("transform") or {"translation": {"x": 0, "y": 0, "z": 0}, "rotation": {"x": 0, "y": 0, "z": 0, "w": 1}, "scale": {"x": 1, "y": 1, "z": 1}},
                        "materialOverrides": matched_part.get("materialOverrides") or ad.default_material or None,
                        "glbBytes": p_bytes,
                    }
                )
        if base_items:
            new_glb_bytes = export_scene_hierarchy_to_glb(base_items)

    if new_glb_bytes is None and ad.model_storage_key:
        new_glb_bytes = storage.get_bytes(ad.model_storage_key)
    if new_glb_bytes is None:
        new_glb_bytes, gen_meta, _, _, _, _, _ = _resolve_asset_glb_and_meta(db=db, asset_def=ad)
        local_bounds = gen_meta

    next_ver = int(ad.version or 1) + 1
    ad.version = next_ver
    new_model_key = f"users/{auth.user.id}/personal_assets/{ad.id}/v{next_ver}.glb"
    storage.put_bytes(new_model_key, new_glb_bytes)
    ad.model_storage_key = new_model_key
    ad.polygon_count = tri_count
    meta["bounds"] = local_bounds
    ad.metadata_json = meta
    if local_bounds:
        mn, mx = local_bounds["min"], local_bounds["max"]
        ad.default_dimensions = {
            "width": round(max(0.1, float(mx["x"]) - float(mn["x"])), 4),
            "height": round(max(0.1, float(mx["y"]) - float(mn["y"])), 4),
            "depth": round(max(0.1, float(mx["z"]) - float(mn["z"])), 4),
        }
    svg_thumb = render_glb_isometric_svg(new_glb_bytes, title=ad.name)
    if ad.thumbnail_storage_key:
        storage.put_bytes(ad.thumbnail_storage_key, svg_thumb if isinstance(svg_thumb, bytes) else svg_thumb.encode("utf-8"))
    ad.updated_at = datetime.now(timezone.utc)
    db.add(ad)
    db.flush()

    new_ad_snap = {
        "id": str(ad.id),
        "name": ad.name,
        "description": ad.description,
        "version": int(ad.version),
        "defaultParameters": copy.deepcopy(ad.default_parameters),
        "defaultMaterial": copy.deepcopy(ad.default_material),
        "variants": copy.deepcopy(ad.variants),
        "modelStorageKey": ad.model_storage_key,
        "polygonCount": int(ad.polygon_count),
        "defaultDimensions": copy.deepcopy(ad.default_dimensions),
        "metadata": copy.deepcopy(ad.metadata_json),
    }

    scene = _get_active_scene(db, project)
    forward_patches: list[dict[str, Any]] = []
    inverse_patches: list[dict[str, Any]] = []

    if payload.propagate_to_scene:
        linked = list(
            db.scalars(
                select(SceneNodeModel).where(
                    SceneNodeModel.scene_id == scene.id,
                    SceneNodeModel.asset_definition_id == ad.id,
                )
            ).all()
        )
        master_mat = copy.deepcopy(ad.default_material) if ad.default_material else None
        for idx, inst in enumerate(linked):
            if inst.locked:
                continue
            old_patch = {
                "representationId": str(inst.representation_id) if inst.representation_id else None,
                "assetVersion": inst.asset_version,
                "parametricConfig": copy.deepcopy(inst.parametric_config),
                "materialOverrides": copy.deepcopy(inst.material_overrides),
                "instanceProperties": copy.deepcopy(inst.instance_properties),
                "bounds": copy.deepcopy(inst.bounds),
            }
            _, inst_rep = _persist_new_glb_representation(
                db=db,
                project=project,
                scene=scene,
                source_rep=None,
                glb_bytes=new_glb_bytes,
                bounds=local_bounds,
                triangle_count=tri_count,
                label=f"master_v{next_ver}_{idx + 1}",
                op_tag="master_component_update",
            )
            inst_rep.node_id = inst.id
            db.add(inst_rep)

            cur_tr = copy.deepcopy(inst.transform or Transform3D().model_dump(mode="json"))
            new_bounds = compute_transformed_world_bounds(local_bounds, cur_tr)
            has_mat_ov = bool((inst.instance_properties or {}).get("hasMaterialOverride"))
            next_ov = (
                master_mat
                if (payload.override_policy == "sync_all" or not has_mat_ov)
                else copy.deepcopy(inst.material_overrides)
            )
            next_inst_props = {
                **(inst.instance_properties or {}),
                "componentName": ad.name,
                "componentVersion": next_ver,
            }
            if payload.override_policy == "sync_all":
                next_inst_props["hasMaterialOverride"] = False
            new_patch = {
                "representationId": str(inst_rep.id),
                "assetVersion": next_ver,
                "parametricConfig": copy.deepcopy(ad.default_parameters),
                "materialOverrides": next_ov,
                "instanceProperties": next_inst_props,
                "bounds": new_bounds,
            }
            _apply_node_patch(inst, new_patch)
            db.add(inst)
            inverse_patches.append({"nodeId": str(inst.id), "patch": old_patch})
            forward_patches.append({"nodeId": str(inst.id), "patch": new_patch})

    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="node.transform",
        target=OperationTarget(sceneId=scene.id, nodeId=None, representationId=None),
        payload={"multiNodePatch": forward_patches, "assetDefPatch": new_ad_snap},
        inverse_payload={"multiNodePatch": inverse_patches, "assetDefPatch": old_ad_snap},
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)

