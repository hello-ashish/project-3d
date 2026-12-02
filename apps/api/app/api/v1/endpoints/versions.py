from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session
from stark_operation_schema import OperationTarget

from app.api.deps import AuthenticatedContext, get_current_user, require_csrf
from app.api.v1.endpoints.projects import _get_authorized_project
from app.api.v1.endpoints.scenes import (
    _apply_operation_direction,
    _build_scene_graph_response,
    _get_active_scene,
    _record_operation,
    _snapshot_node,
)
from app.core.errors import AppError
from app.db.models import EditOperationModel, ProjectVersionModel, SceneNodeModel, UserModel
from app.db.session import get_db
from app.schemas.scene import SceneGraphResponse
from app.services.storage import get_storage_adapter

router = APIRouter(tags=["versions"])


class ProjectVersionOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: UUID
    project_id: UUID = Field(alias="projectId")
    scene_id: UUID = Field(alias="sceneId")
    version_number: int = Field(alias="versionNumber")
    label: str | None = None
    commit_message: str | None = Field(default=None, alias="commitMessage")
    node_count: int = Field(default=0, alias="nodeCount")
    created_by: str | None = Field(default=None, alias="createdBy")
    is_active: bool = Field(default=False, alias="isActive")
    created_at: datetime = Field(alias="createdAt")


class ProjectVersionListResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    items: list[ProjectVersionOut]
    total: int


class CreateVersionRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    label: str = Field(default="Manual Save", min_length=1, max_length=255)
    commit_message: str | None = Field(default=None, max_length=2000, alias="commitMessage")


def _to_version_out(
    model: ProjectVersionModel,
    *,
    active_version_id: UUID | None,
    node_count: int = 0,
) -> ProjectVersionOut:
    return ProjectVersionOut(
        id=model.id,
        projectId=model.project_id,
        sceneId=model.scene_id,
        versionNumber=model.version_number,
        label=model.label,
        commitMessage=model.commit_message,
        nodeCount=node_count,
        createdBy=model.created_by,
        isActive=(active_version_id == model.id),
        createdAt=model.created_at,
    )


@router.get(
    "/projects/{project_id}/versions",
    response_model=ProjectVersionListResponse,
    summary="List saved scene checkpoints / project versions",
)
def list_project_versions(
    project_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectVersionListResponse:
    project, _ = _get_authorized_project(db=db, project_id=project_id, user_id=current_user.id)
    rows = list(
        db.scalars(
            select(ProjectVersionModel)
            .where(ProjectVersionModel.project_id == project.id)
            .order_by(desc(ProjectVersionModel.version_number))
        ).all()
    )
    storage = get_storage_adapter()
    out: list[ProjectVersionOut] = []
    for row in rows:
        cnt = 0
        if row.snapshot_uri:
            try:
                snap_data = json.loads(storage.get_bytes(row.snapshot_uri).decode("utf-8"))
                cnt = int(snap_data.get("nodeCount") or len(snap_data.get("nodes") or []))
            except Exception:
                cnt = 0
        out.append(_to_version_out(row, active_version_id=project.active_version_id, node_count=cnt))
    return ProjectVersionListResponse(items=out, total=len(out))


@router.post(
    "/projects/{project_id}/versions",
    response_model=ProjectVersionOut,
    status_code=status.HTTP_201_CREATED,
    summary="Explicitly save a durable versioned checkpoint of the active scene",
)
def create_project_version(
    project_id: UUID,
    payload: CreateVersionRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> ProjectVersionOut:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    nodes = list(
        db.scalars(
            select(SceneNodeModel)
            .where(SceneNodeModel.scene_id == scene.id)
            .order_by(SceneNodeModel.sort_order, SceneNodeModel.created_at)
        ).all()
    )
    snapshots = [_snapshot_node(n) for n in nodes]

    max_ver = db.scalar(
        select(func.max(ProjectVersionModel.version_number)).where(
            ProjectVersionModel.project_id == project.id
        )
    )
    next_ver = int(max_ver or 0) + 1
    version_id = uuid.uuid4()

    op_ids = [
        str(oid)
        for oid in db.scalars(
            select(EditOperationModel.id)
            .where(EditOperationModel.scene_id == scene.id, EditOperationModel.status == "applied")
            .order_by(EditOperationModel.sequence_number)
        ).all()
    ]

    snapshot_key = f"projects/{project.id}/versions/{version_id}/scene_snapshot.json"
    snapshot_payload: dict[str, Any] = {
        "versionId": str(version_id),
        "versionNumber": next_ver,
        "sceneId": str(scene.id),
        "nodeCount": len(snapshots),
        "nodes": snapshots,
        "savedAt": datetime.now(timezone.utc).isoformat(),
    }
    storage = get_storage_adapter()
    storage.put_bytes(snapshot_key, json.dumps(snapshot_payload).encode("utf-8"))

    version = ProjectVersionModel(
        id=version_id,
        project_id=project.id,
        scene_id=scene.id,
        parent_version_id=project.active_version_id,
        version_number=next_ver,
        label=payload.label.strip(),
        commit_message=(payload.commit_message or "").strip() or None,
        snapshot_uri=snapshot_key,
        operation_ids=op_ids,
        created_by=auth.user.display_name or auth.user.email,
    )
    db.add(version)
    db.flush()

    project.active_version_id = version.id
    scene.updated_at = datetime.now(timezone.utc)
    project.updated_at = datetime.now(timezone.utc)
    db.add(project)
    db.add(scene)
    db.commit()
    db.refresh(version)

    return _to_version_out(version, active_version_id=project.active_version_id, node_count=len(snapshots))


@router.post(
    "/projects/{project_id}/versions/{version_id}/restore",
    response_model=SceneGraphResponse,
    summary="Restore the active scene to a previously saved version checkpoint (undoable)",
)
def restore_project_version(
    project_id: UUID,
    version_id: UUID,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    version = db.scalar(
        select(ProjectVersionModel).where(
            ProjectVersionModel.id == version_id,
            ProjectVersionModel.project_id == project.id,
        )
    )
    if version is None or not version.snapshot_uri:
        raise AppError("Project version checkpoint not found.", code="VERSION_NOT_FOUND", status_code=404)

    storage = get_storage_adapter()
    try:
        snapshot_data = json.loads(storage.get_bytes(version.snapshot_uri).decode("utf-8"))
    except Exception as exc:
        raise AppError("Version snapshot data could not be loaded.", code="VERSION_SNAPSHOT_MISSING", status_code=500) from exc

    target_snaps: list[dict[str, Any]] = list(snapshot_data.get("nodes") or [])
    scene = _get_active_scene(db, project)

    current_nodes = list(
        db.scalars(
            select(SceneNodeModel)
            .where(SceneNodeModel.scene_id == scene.id)
            .order_by(SceneNodeModel.sort_order, SceneNodeModel.created_at)
        ).all()
    )
    before_snaps = [_snapshot_node(n) for n in current_nodes]

    _apply_operation_direction(
        db=db,
        scene=scene,
        op_payload={"replaceSceneSnapshots": target_snaps},
        target_node_id=None,
    )

    project.active_version_id = version.id
    scene.updated_at = datetime.now(timezone.utc)
    project.updated_at = datetime.now(timezone.utc)
    db.add(project)
    db.add(scene)

    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="scene.metadata",
        target=OperationTarget(sceneId=scene.id),
        payload={
            "restoredVersionId": str(version.id),
            "versionNumber": version.version_number,
            "replaceSceneSnapshots": target_snaps,
        },
        inverse_payload={
            "replaceSceneSnapshots": before_snaps,
        },
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)


@router.get(
    "/projects/{project_id}/versions/{version_id}/compare",
    summary="Compare a saved checkpoint against the active scene nodes",
)
def compare_project_version(
    project_id: UUID,
    version_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    project, _ = _get_authorized_project(db=db, project_id=project_id, user_id=current_user.id)
    version = db.scalar(
        select(ProjectVersionModel).where(
            ProjectVersionModel.id == version_id,
            ProjectVersionModel.project_id == project.id,
        )
    )
    if version is None or not version.snapshot_uri:
        raise AppError("Project version checkpoint not found.", code="VERSION_NOT_FOUND", status_code=404)

    storage = get_storage_adapter()
    try:
        snapshot_data = json.loads(storage.get_bytes(version.snapshot_uri).decode("utf-8"))
    except Exception as exc:
        raise AppError("Version snapshot data could not be loaded.", code="VERSION_SNAPSHOT_MISSING", status_code=500) from exc

    saved_nodes = list(snapshot_data.get("nodes") or [])
    saved_by_id = {str(n.get("id")): n for n in saved_nodes if n.get("id")}

    scene = _get_active_scene(db, project)
    current_nodes = list(db.scalars(select(SceneNodeModel).where(SceneNodeModel.scene_id == scene.id)).all())
    current_snaps = [_snapshot_node(n) for n in current_nodes]
    current_by_id = {str(n.get("id")): n for n in current_snaps if n.get("id")}

    added = [current_by_id[k].get("name", k) for k in current_by_id if k not in saved_by_id]
    removed = [saved_by_id[k].get("name", k) for k in saved_by_id if k not in current_by_id]
    modified: list[str] = []
    unchanged_count = 0

    for nid in current_by_id:
        if nid not in saved_by_id:
            continue
        cur = current_by_id[nid]
        old = saved_by_id[nid]
        if (
            cur.get("name") != old.get("name")
            or cur.get("transform") != old.get("transform")
            or cur.get("materialOverrides") != old.get("materialOverrides")
            or cur.get("parametricConfig") != old.get("parametricConfig")
            or cur.get("visible") != old.get("visible")
            or cur.get("locked") != old.get("locked")
            or cur.get("parentId") != old.get("parentId")
        ):
            modified.append(str(cur.get("name") or nid))
        else:
            unchanged_count += 1

    return {
        "versionId": str(version.id),
        "versionNumber": version.version_number,
        "label": version.label,
        "savedNodeCount": len(saved_by_id),
        "currentNodeCount": len(current_by_id),
        "addedCount": len(added),
        "removedCount": len(removed),
        "modifiedCount": len(modified),
        "unchangedCount": unchanged_count,
        "addedNames": added[:25],
        "removedNames": removed[:25],
        "modifiedNames": modified[:25],
    }
