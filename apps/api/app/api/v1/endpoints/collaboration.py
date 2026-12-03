from __future__ import annotations

import base64
import json
import secrets
import uuid
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import asc, desc, select
from sqlalchemy.orm import Session
from stark_shared_types import Vector3

from app.api.deps import AuthenticatedContext, get_current_user, require_csrf
from app.api.v1.endpoints.projects import _get_authorized_project
from app.api.v1.endpoints.scenes import _build_scene_graph_response, _get_active_scene
from app.core.errors import AppError
from app.db.models import (
    AssetModel,
    CameraViewModel,
    ProjectCommentModel,
    ProjectMemberModel,
    ProjectModel,
    ProjectRenderModel,
    ProjectShareModel,
    RepresentationModel,
    SceneNodeModel,
    UserModel,
)
from app.db.session import get_db
from app.schemas.collaboration import (
    CameraViewOut,
    CreateCameraViewRequest,
    CreateCommentRequest,
    CreateProjectRenderRequest,
    CreateProjectShareRequest,
    InviteMemberRequest,
    PresenceHeartbeatRequest,
    PresenceParticipantOut,
    ProjectCommentOut,
    ProjectMemberOut,
    ProjectRenderOut,
    ProjectShareOut,
    PublicSharedViewerResponse,
    UpdateCommentRequest,
    UpdateMemberRoleRequest,
)
from app.services.redis_client import get_redis_client
from app.services.storage import get_storage_adapter

router = APIRouter(tags=["collaboration"])

_MEMORY_PRESENCE: dict[str, dict[str, dict[str, Any]]] = {}
_PRESENCE_PALETTE = [
    "#38bdf8",
    "#10b981",
    "#f59e0b",
    "#ec4899",
    "#a855f7",
    "#ef4444",
]


def _color_for_user(user_id: UUID) -> str:
    idx = int(user_id.hex[-4:], 16) % len(_PRESENCE_PALETTE)
    return _PRESENCE_PALETTE[idx]


# ---------------- Project Members & Permissions ----------------


@router.get(
    "/projects/{project_id}/members",
    response_model=list[ProjectMemberOut],
    summary="List collaborators and access roles on a project",
)
def list_project_members(
    project_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ProjectMemberOut]:
    project, _ = _get_authorized_project(db=db, project_id=project_id, user_id=current_user.id)
    rows = db.execute(
        select(ProjectMemberModel, UserModel)
        .join(UserModel, UserModel.id == ProjectMemberModel.user_id)
        .where(ProjectMemberModel.project_id == project.id)
        .order_by(asc(ProjectMemberModel.created_at))
    ).all()
    out: list[ProjectMemberOut] = []
    for member, user in rows:
        out.append(
            ProjectMemberOut(
                id=member.id,
                userId=member.user_id,
                email=user.email,
                displayName=user.display_name,
                role=member.role,  # type: ignore[arg-type]
                createdAt=member.created_at.isoformat(),
            )
        )
    return out


@router.post(
    "/projects/{project_id}/members",
    response_model=ProjectMemberOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add or update a collaborator on a project by email (Owner only)",
)
def invite_project_member(
    project_id: UUID,
    payload: InviteMemberRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> ProjectMemberOut:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role != "owner":
        raise AppError("Only project owners can manage collaborators.", code="FORBIDDEN", status_code=403)

    target_user = db.scalar(
        select(UserModel).where(UserModel.email == payload.email.strip().lower())
    )
    if target_user is None:
        raise AppError("No STARK account found with that email address.", code="USER_NOT_FOUND", status_code=404)
    if target_user.id == project.owner_id:
        raise AppError("Project owner already has full permissions.", code="CANNOT_MODIFY_OWNER", status_code=400)

    existing = db.scalar(
        select(ProjectMemberModel).where(
            ProjectMemberModel.project_id == project.id,
            ProjectMemberModel.user_id == target_user.id,
        )
    )
    next_role = "editor" if payload.role == "editor" else "viewer"
    if existing is not None:
        existing.role = next_role
        db.add(existing)
        member = existing
    else:
        member = ProjectMemberModel(
            project_id=project.id,
            user_id=target_user.id,
            role=next_role,
        )
        db.add(member)
    db.commit()
    db.refresh(member)

    return ProjectMemberOut(
        id=member.id,
        userId=target_user.id,
        email=target_user.email,
        displayName=target_user.display_name,
        role=member.role,  # type: ignore[arg-type]
        createdAt=member.created_at.isoformat(),
    )


@router.patch(
    "/projects/{project_id}/members/{member_id}",
    response_model=ProjectMemberOut,
    summary="Update collaborator access role (Owner only)",
)
def update_project_member_role(
    project_id: UUID,
    member_id: UUID,
    payload: UpdateMemberRoleRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> ProjectMemberOut:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role != "owner":
        raise AppError("Only project owners can manage collaborators.", code="FORBIDDEN", status_code=403)

    member = db.scalar(
        select(ProjectMemberModel).where(
            ProjectMemberModel.id == member_id,
            ProjectMemberModel.project_id == project.id,
        )
    )
    if member is None:
        raise AppError("Member not found.", code="MEMBER_NOT_FOUND", status_code=404)
    if member.user_id == project.owner_id:
        raise AppError("Cannot downgrade project owner.", code="CANNOT_MODIFY_OWNER", status_code=400)

    member.role = "editor" if payload.role == "editor" else "viewer"
    db.add(member)
    db.commit()
    user = db.scalar(select(UserModel).where(UserModel.id == member.user_id))
    assert user is not None
    return ProjectMemberOut(
        id=member.id,
        userId=user.id,
        email=user.email,
        displayName=user.display_name,
        role=member.role,  # type: ignore[arg-type]
        createdAt=member.created_at.isoformat(),
    )


@router.delete(
    "/projects/{project_id}/members/{member_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a collaborator from a project (Owner only)",
)
def remove_project_member(
    project_id: UUID,
    member_id: UUID,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> Response:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role != "owner":
        raise AppError("Only project owners can manage collaborators.", code="FORBIDDEN", status_code=403)
    member = db.scalar(
        select(ProjectMemberModel).where(
            ProjectMemberModel.id == member_id,
            ProjectMemberModel.project_id == project.id,
        )
    )
    if member is None:
        raise AppError("Member not found.", code="MEMBER_NOT_FOUND", status_code=404)
    if member.user_id == project.owner_id:
        raise AppError("Cannot remove project owner.", code="CANNOT_MODIFY_OWNER", status_code=400)
    db.delete(member)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------- Object-Anchored Threaded Comments ----------------


def _comment_to_schema(c: ProjectCommentModel, author_name: str) -> ProjectCommentOut:
    pos = None
    if isinstance(c.anchor_position, dict) and "x" in c.anchor_position:
        pos = Vector3(
            x=float(c.anchor_position.get("x", 0.0)),
            y=float(c.anchor_position.get("y", 0.0)),
            z=float(c.anchor_position.get("z", 0.0)),
        )
    return ProjectCommentOut(
        id=c.id,
        projectId=c.project_id,
        sceneId=c.scene_id,
        nodeId=c.node_id,
        parentCommentId=c.parent_comment_id,
        authorId=c.author_id,
        authorName=author_name,
        anchorPosition=pos,
        body=c.body,
        resolved=c.resolved,
        createdAt=c.created_at.isoformat(),
    )


@router.get(
    "/projects/{project_id}/comments",
    response_model=list[ProjectCommentOut],
    summary="List project and object-anchored threaded comments",
)
def list_project_comments(
    project_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ProjectCommentOut]:
    project, _ = _get_authorized_project(db=db, project_id=project_id, user_id=current_user.id)
    rows = db.execute(
        select(ProjectCommentModel, UserModel.display_name)
        .join(UserModel, UserModel.id == ProjectCommentModel.author_id)
        .where(ProjectCommentModel.project_id == project.id)
        .order_by(asc(ProjectCommentModel.created_at))
    ).all()
    return [_comment_to_schema(c, name) for c, name in rows]


@router.post(
    "/projects/{project_id}/comments",
    response_model=ProjectCommentOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create an object-anchored or project comment",
)
def create_project_comment(
    project_id: UUID,
    payload: CreateCommentRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> ProjectCommentOut:
    project, _ = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    scene = _get_active_scene(db, project)

    anchor = payload.anchor_position.model_dump(mode="json") if payload.anchor_position else None
    if payload.node_id and anchor is None:
        node = db.scalar(
            select(SceneNodeModel).where(
                SceneNodeModel.id == payload.node_id,
                SceneNodeModel.scene_id == scene.id,
            )
        )
        if node is not None and isinstance(node.transform, dict):
            tr = node.transform.get("translation") or {}
            anchor = {
                "x": float(tr.get("x", 0.0)),
                "y": float(tr.get("y", 0.0)) + 0.6,
                "z": float(tr.get("z", 0.0)),
            }

    comment = ProjectCommentModel(
        project_id=project.id,
        scene_id=scene.id,
        node_id=payload.node_id,
        parent_comment_id=payload.parent_comment_id,
        author_id=auth.user.id,
        anchor_position=anchor,
        body=payload.body.strip(),
        resolved=False,
    )
    db.add(comment)
    db.commit()
    db.refresh(comment)
    return _comment_to_schema(comment, auth.user.display_name)


@router.patch(
    "/projects/{project_id}/comments/{comment_id}",
    response_model=ProjectCommentOut,
    summary="Resolve, reopen, or edit a comment",
)
def update_project_comment(
    project_id: UUID,
    comment_id: UUID,
    payload: UpdateCommentRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> ProjectCommentOut:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    comment = db.scalar(
        select(ProjectCommentModel).where(
            ProjectCommentModel.id == comment_id,
            ProjectCommentModel.project_id == project.id,
        )
    )
    if comment is None:
        raise AppError("Comment not found.", code="COMMENT_NOT_FOUND", status_code=404)
    if payload.body is not None:
        if comment.author_id != auth.user.id and membership.role != "owner":
            raise AppError("Only the author can edit this comment.", code="FORBIDDEN", status_code=403)
        comment.body = payload.body.strip()
    if payload.resolved is not None:
        comment.resolved = payload.resolved
    db.add(comment)
    db.commit()
    author = db.scalar(select(UserModel).where(UserModel.id == comment.author_id))
    return _comment_to_schema(comment, author.display_name if author else "User")


@router.delete(
    "/projects/{project_id}/comments/{comment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a project comment",
)
def delete_project_comment(
    project_id: UUID,
    comment_id: UUID,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> Response:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    comment = db.scalar(
        select(ProjectCommentModel).where(
            ProjectCommentModel.id == comment_id,
            ProjectCommentModel.project_id == project.id,
        )
    )
    if comment is None:
        raise AppError("Comment not found.", code="COMMENT_NOT_FOUND", status_code=404)
    if comment.author_id != auth.user.id and membership.role != "owner":
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)
    db.delete(comment)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------- Named Camera Views & Presentation Tour ----------------


@router.get(
    "/projects/{project_id}/views",
    response_model=list[CameraViewOut],
    summary="List saved named camera views for presentation and navigation",
)
def list_camera_views(
    project_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CameraViewOut]:
    project, _ = _get_authorized_project(db=db, project_id=project_id, user_id=current_user.id)
    views = list(
        db.scalars(
            select(CameraViewModel)
            .where(CameraViewModel.project_id == project.id)
            .order_by(asc(CameraViewModel.sort_order), asc(CameraViewModel.created_at))
        ).all()
    )
    return [
        CameraViewOut(
            id=v.id,
            projectId=v.project_id,
            sceneId=v.scene_id,
            name=v.name,
            description=v.description,
            position=Vector3(**v.position),
            target=Vector3(**v.target),
            fov=float(v.fov),
            cameraMode=v.camera_mode,
            renderMode=v.render_mode,
            sortOrder=v.sort_order,
            createdAt=v.created_at.isoformat(),
        )
        for v in views
    ]


@router.post(
    "/projects/{project_id}/views",
    response_model=CameraViewOut,
    status_code=status.HTTP_201_CREATED,
    summary="Save current camera viewpoint as a named presentation scene",
)
def create_camera_view(
    project_id: UUID,
    payload: CreateCameraViewRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> CameraViewOut:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)
    scene = _get_active_scene(db, project)
    existing_count = len(
        db.scalars(select(CameraViewModel.id).where(CameraViewModel.project_id == project.id)).all()
    )
    view = CameraViewModel(
        project_id=project.id,
        scene_id=scene.id,
        created_by_id=auth.user.id,
        name=payload.name.strip(),
        description=payload.description.strip() if payload.description else None,
        position=payload.position.model_dump(mode="json"),
        target=payload.target.model_dump(mode="json"),
        fov=float(payload.fov),
        camera_mode=payload.camera_mode,
        render_mode=payload.render_mode,
        sort_order=existing_count,
    )
    db.add(view)
    db.commit()
    db.refresh(view)
    return CameraViewOut(
        id=view.id,
        projectId=view.project_id,
        sceneId=view.scene_id,
        name=view.name,
        description=view.description,
        position=Vector3(**view.position),
        target=Vector3(**view.target),
        fov=float(view.fov),
        cameraMode=view.camera_mode,
        renderMode=view.render_mode,
        sortOrder=view.sort_order,
        createdAt=view.created_at.isoformat(),
    )


@router.delete(
    "/projects/{project_id}/views/{view_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a saved camera view",
)
def delete_camera_view(
    project_id: UUID,
    view_id: UUID,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> Response:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)
    view = db.scalar(
        select(CameraViewModel).where(
            CameraViewModel.id == view_id,
            CameraViewModel.project_id == project.id,
        )
    )
    if view is None:
        raise AppError("Camera view not found.", code="CAMERA_VIEW_NOT_FOUND", status_code=404)
    db.delete(view)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------- Studio Renders Gallery ----------------


@router.get(
    "/projects/{project_id}/renders",
    response_model=list[ProjectRenderOut],
    summary="List saved high-resolution studio renders",
)
def list_project_renders(
    project_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ProjectRenderOut]:
    project, _ = _get_authorized_project(db=db, project_id=project_id, user_id=current_user.id)
    renders = list(
        db.scalars(
            select(ProjectRenderModel)
            .where(ProjectRenderModel.project_id == project.id)
            .order_by(desc(ProjectRenderModel.created_at))
        ).all()
    )
    return [
        ProjectRenderOut(
            id=r.id,
            projectId=r.project_id,
            sceneId=r.scene_id,
            title=r.title,
            width=r.width,
            height=r.height,
            imageUrl=f"/api/v1/projects/{project.id}/renders/{r.id}/image",
            createdAt=r.created_at.isoformat(),
        )
        for r in renders
    ]


@router.post(
    "/projects/{project_id}/renders",
    response_model=ProjectRenderOut,
    status_code=status.HTTP_201_CREATED,
    summary="Persist a high-resolution studio render snapshot",
)
def create_project_render(
    project_id: UUID,
    payload: CreateProjectRenderRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> ProjectRenderOut:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)
    scene = _get_active_scene(db, project)

    raw_url = payload.image_data_url.strip()
    if not raw_url.startswith("data:image/png;base64,"):
        raise AppError("Render upload must be a valid base64 PNG data URL.", code="INVALID_RENDER_DATA", status_code=422)
    b64_part = raw_url.split(",", 1)[1]
    try:
        img_bytes = base64.b64decode(b64_part, validate=True)
    except Exception as exc:
        raise AppError("Malformed PNG image encoding.", code="INVALID_RENDER_DATA", status_code=422) from exc
    if len(img_bytes) > 15 * 1024 * 1024:
        raise AppError("Render image exceeds 15MB limit.", code="RENDER_TOO_LARGE", status_code=413)

    render_id = uuid.uuid4()
    storage_key = f"projects/{project.id}/renders/{render_id}.png"
    get_storage_adapter().put_bytes(storage_key, img_bytes)

    render_row = ProjectRenderModel(
        id=render_id,
        project_id=project.id,
        scene_id=scene.id,
        created_by_id=auth.user.id,
        title=payload.title.strip(),
        width=int(payload.width),
        height=int(payload.height),
        image_storage_key=storage_key,
    )
    db.add(render_row)
    db.commit()
    db.refresh(render_row)
    return ProjectRenderOut(
        id=render_row.id,
        projectId=render_row.project_id,
        sceneId=render_row.scene_id,
        title=render_row.title,
        width=render_row.width,
        height=render_row.height,
        imageUrl=f"/api/v1/projects/{project.id}/renders/{render_row.id}/image",
        createdAt=render_row.created_at.isoformat(),
    )


@router.get(
    "/projects/{project_id}/renders/{render_id}/image",
    summary="Serve stored PNG image of a studio render",
)
def get_project_render_image(
    project_id: UUID,
    render_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    project, _ = _get_authorized_project(db=db, project_id=project_id, user_id=current_user.id)
    render_row = db.scalar(
        select(ProjectRenderModel).where(
            ProjectRenderModel.id == render_id,
            ProjectRenderModel.project_id == project.id,
        )
    )
    if render_row is None:
        raise AppError("Render not found.", code="RENDER_NOT_FOUND", status_code=404)
    try:
        content = get_storage_adapter().get_bytes(render_row.image_storage_key)
    except FileNotFoundError as exc:
        raise AppError("Render binary missing.", code="RENDER_NOT_FOUND", status_code=404) from exc
    return Response(
        content=content,
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.delete(
    "/projects/{project_id}/renders/{render_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a saved render",
)
def delete_project_render(
    project_id: UUID,
    render_id: UUID,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> Response:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)
    render_row = db.scalar(
        select(ProjectRenderModel).where(
            ProjectRenderModel.id == render_id,
            ProjectRenderModel.project_id == project.id,
        )
    )
    if render_row is None:
        raise AppError("Render not found.", code="RENDER_NOT_FOUND", status_code=404)
    db.delete(render_row)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------- Share Links, Public Viewer & Embed API ----------------


def _share_to_out(s: ProjectShareModel) -> ProjectShareOut:
    return ProjectShareOut(
        id=s.id,
        projectId=s.project_id,
        token=s.token,
        label=s.label,
        role=s.role,  # type: ignore[arg-type]
        allowEmbed=s.allow_embed,
        allowDownload=s.allow_download,
        revoked=s.revoked,
        createdAt=s.created_at.isoformat(),
    )


@router.get(
    "/projects/{project_id}/shares",
    response_model=list[ProjectShareOut],
    summary="List shareable read-only viewer & embed links",
)
def list_project_shares(
    project_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ProjectShareOut]:
    project, _ = _get_authorized_project(db=db, project_id=project_id, user_id=current_user.id)
    shares = list(
        db.scalars(
            select(ProjectShareModel)
            .where(ProjectShareModel.project_id == project.id, ProjectShareModel.revoked.is_(False))
            .order_by(desc(ProjectShareModel.created_at))
        ).all()
    )
    return [_share_to_out(s) for s in shares]


@router.post(
    "/projects/{project_id}/shares",
    response_model=ProjectShareOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create a revocable read-only share & embed link",
)
def create_project_share(
    project_id: UUID,
    payload: CreateProjectShareRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> ProjectShareOut:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)
    token = secrets.token_urlsafe(24)
    share = ProjectShareModel(
        project_id=project.id,
        created_by_id=auth.user.id,
        token=token,
        label=payload.label.strip(),
        role="viewer",
        allow_embed=payload.allow_embed,
        allow_download=payload.allow_download,
        revoked=False,
    )
    db.add(share)
    db.commit()
    db.refresh(share)
    return _share_to_out(share)


@router.delete(
    "/projects/{project_id}/shares/{share_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke a shareable link",
)
def revoke_project_share(
    project_id: UUID,
    share_id: UUID,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> Response:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)
    share = db.scalar(
        select(ProjectShareModel).where(
            ProjectShareModel.id == share_id,
            ProjectShareModel.project_id == project.id,
        )
    )
    if share is None:
        raise AppError("Share link not found.", code="SHARE_NOT_FOUND", status_code=404)
    share.revoked = True
    db.add(share)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _get_active_share(db: Session, token: str) -> tuple[ProjectShareModel, ProjectModel]:
    share = db.scalar(
        select(ProjectShareModel).where(
            ProjectShareModel.token == token,
            ProjectShareModel.revoked.is_(False),
        )
    )
    if share is None:
        raise AppError("Shared presentation link not found or revoked.", code="SHARE_NOT_FOUND", status_code=404)
    if share.expires_at and share.expires_at < datetime.now(timezone.utc):
        raise AppError("Shared presentation link has expired.", code="SHARE_EXPIRED", status_code=410)
    project = db.scalar(
        select(ProjectModel).where(
            ProjectModel.id == share.project_id,
            ProjectModel.deleted_at.is_(None),
        )
    )
    if project is None:
        raise AppError("Shared project is unavailable.", code="PROJECT_NOT_FOUND", status_code=404)
    return share, project


@router.get(
    "/public/shares/{token}",
    response_model=PublicSharedViewerResponse,
    summary="Load read-only 3D scene data, camera views, and comments via share token",
)
def get_public_shared_project(
    token: str,
    db: Session = Depends(get_db),
) -> PublicSharedViewerResponse:
    share, project = _get_active_share(db, token)
    scene = _get_active_scene(db, project)
    scene_payload = _build_scene_graph_response(db, project, scene).model_dump(mode="json", by_alias=True)
    views = list_camera_views_raw(db, project.id)
    comments_rows = db.execute(
        select(ProjectCommentModel, UserModel.display_name)
        .join(UserModel, UserModel.id == ProjectCommentModel.author_id)
        .where(ProjectCommentModel.project_id == project.id)
        .order_by(asc(ProjectCommentModel.created_at))
    ).all()
    return PublicSharedViewerResponse(
        share=_share_to_out(share),
        projectName=project.name,
        unitSystem=project.unit_system,
        scene=scene_payload,
        views=views,
        comments=[_comment_to_schema(c, name) for c, name in comments_rows],
    )


def list_camera_views_raw(db: Session, project_id: UUID) -> list[CameraViewOut]:
    views = list(
        db.scalars(
            select(CameraViewModel)
            .where(CameraViewModel.project_id == project_id)
            .order_by(asc(CameraViewModel.sort_order), asc(CameraViewModel.created_at))
        ).all()
    )
    return [
        CameraViewOut(
            id=v.id,
            projectId=v.project_id,
            sceneId=v.scene_id,
            name=v.name,
            description=v.description,
            position=Vector3(**v.position),
            target=Vector3(**v.target),
            fov=float(v.fov),
            cameraMode=v.camera_mode,
            renderMode=v.render_mode,
            sortOrder=v.sort_order,
            createdAt=v.created_at.isoformat(),
        )
        for v in views
    ]


@router.get(
    "/public/shares/{token}/representations/{rep_id}/content",
    summary="Stream GLB/PLY geometry binary authorized strictly by a valid read-only share token",
)
def get_public_shared_representation_content(
    token: str,
    rep_id: UUID,
    db: Session = Depends(get_db),
) -> Response:
    _, project = _get_active_share(db, token)
    scene = _get_active_scene(db, project)
    node_rep = db.scalar(
        select(SceneNodeModel).where(
            SceneNodeModel.scene_id == scene.id,
            SceneNodeModel.representation_id == rep_id,
        )
    )
    rep = db.scalar(select(RepresentationModel).where(RepresentationModel.id == rep_id))
    if node_rep is None or rep is None:
        raise AppError("Shared geometry representation not found.", code="REPRESENTATION_NOT_FOUND", status_code=404)
    asset = db.scalar(select(AssetModel).where(AssetModel.id == rep.asset_id))
    if asset is None:
        raise AppError("Backing asset missing.", code="ASSET_NOT_FOUND", status_code=404)
    content = get_storage_adapter().get_bytes(asset.storage_key)
    media = "model/gltf-binary" if rep.format.lower() == "glb" else "application/octet-stream"
    return Response(content=content, media_type=media, headers={"Cache-Control": "public, max-age=300"})


# ---------------- Live Collaborator Presence & Cursors ----------------


@router.post(
    "/projects/{project_id}/presence",
    response_model=list[PresenceParticipantOut],
    summary="Update current collaborator cursor/selection presence and return active participants",
)
def update_project_presence(
    project_id: UUID,
    payload: PresenceHeartbeatRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> list[PresenceParticipantOut]:
    project, _ = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    now_iso = datetime.now(timezone.utc).isoformat()
    now_ts = datetime.now(timezone.utc).timestamp()
    entry = {
        "userId": str(auth.user.id),
        "displayName": auth.user.display_name,
        "color": _color_for_user(auth.user.id),
        "cursorPosition": (
            payload.cursor_position.model_dump(mode="json")
            if payload.cursor_position
            else None
        ),
        "selectedNodeIds": list(payload.selected_node_ids or []),
        "updatedAt": now_iso,
        "ts": now_ts,
    }
    return _upsert_and_read_presence(str(project.id), str(auth.user.id), entry)


@router.get(
    "/projects/{project_id}/presence",
    response_model=list[PresenceParticipantOut],
    summary="Fetch active collaborator cursors and selected objects",
)
def get_project_presence(
    project_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[PresenceParticipantOut]:
    project, _ = _get_authorized_project(db=db, project_id=project_id, user_id=current_user.id)
    return _upsert_and_read_presence(str(project.id), None, None)


def _upsert_and_read_presence(
    project_key: str,
    user_key: str | None,
    entry: dict[str, Any] | None,
) -> list[PresenceParticipantOut]:
    now_ts = datetime.now(timezone.utc).timestamp()
    cutoff = now_ts - 18.0
    redis_hash_key = f"stark:presence:{project_key}"
    try:
        r = get_redis_client()
        if user_key and entry:
            r.hset(redis_hash_key, user_key, json.dumps(entry))
            r.expire(redis_hash_key, 30)
        raw_all = r.hgetall(redis_hash_key) or {}
        participants: list[PresenceParticipantOut] = []
        stale_keys: list[str] = []
        for k, raw_val in raw_all.items():
            k_str = k.decode("utf-8") if isinstance(k, bytes) else str(k)
            v_str = raw_val.decode("utf-8") if isinstance(raw_val, bytes) else str(raw_val)
            try:
                parsed = json.loads(v_str)
            except json.JSONDecodeError:
                stale_keys.append(k_str)
                continue
            if float(parsed.get("ts", 0.0)) < cutoff:
                stale_keys.append(k_str)
                continue
            participants.append(
                PresenceParticipantOut(
                    userId=str(parsed["userId"]),
                    displayName=str(parsed["displayName"]),
                    color=str(parsed["color"]),
                    cursorPosition=parsed.get("cursorPosition"),
                    selectedNodeIds=list(parsed.get("selectedNodeIds") or []),
                    updatedAt=str(parsed["updatedAt"]),
                )
            )
        if stale_keys:
            r.hdel(redis_hash_key, *stale_keys)
        return participants
    except Exception:
        bucket = _MEMORY_PRESENCE.setdefault(project_key, {})
        if user_key and entry:
            bucket[user_key] = entry
        for k in [k for k, v in bucket.items() if float(v.get("ts", 0.0)) < cutoff]:
            bucket.pop(k, None)
        return [
            PresenceParticipantOut(
                userId=str(v["userId"]),
                displayName=str(v["displayName"]),
                color=str(v["color"]),
                cursorPosition=v.get("cursorPosition"),
                selectedNodeIds=list(v.get("selectedNodeIds") or []),
                updatedAt=str(v["updatedAt"]),
            )
            for v in bucket.values()
        ]
