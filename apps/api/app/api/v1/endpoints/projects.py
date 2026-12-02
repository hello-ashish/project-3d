from __future__ import annotations

import copy
import uuid
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.orm import Session
from stark_scene_schema import Scene
from stark_shared_types import CoordinateConventionSpec, Project, ProjectRole

from app.api.deps import AuthenticatedContext, get_current_user, require_csrf
from app.core.errors import AppError
from app.db.models import (
    AssetDefinitionModel,
    AssetModel,
    ProjectMemberModel,
    ProjectModel,
    RepresentationModel,
    SceneModel,
    SceneNodeModel,
    UserModel,
)
from app.db.session import get_db
from app.schemas.project import (
    CreateProjectRequest,
    ProjectDetailResponse,
    ProjectListResponse,
    SceneListResponse,
    UpdateProjectRequest,
)

router = APIRouter(prefix="/projects", tags=["projects"])


def _to_project_schema(model: ProjectModel) -> Project:
    return Project(
        id=model.id,
        ownerId=model.owner_id,
        name=model.name,
        description=model.description,
        category=model.category,  # type: ignore[arg-type]
        unitSystem=model.unit_system,  # type: ignore[arg-type]
        status=model.status,  # type: ignore[arg-type]
        coordinateConvention=CoordinateConventionSpec.model_validate(
            model.coordinate_convention or {}
        ),
        activeSceneId=model.active_scene_id,
        activeVersionId=model.active_version_id,
        thumbnailUrl=model.thumbnail_url,
        metadata=model.metadata_json or {},
        createdAt=model.created_at,
        updatedAt=model.updated_at,
        deletedAt=model.deleted_at,
    )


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


def _get_authorized_project(
    *,
    db: Session,
    project_id: UUID,
    user_id: UUID,
) -> tuple[ProjectModel, ProjectMemberModel]:
    stmt = (
        select(ProjectModel, ProjectMemberModel)
        .join(ProjectMemberModel, ProjectMemberModel.project_id == ProjectModel.id)
        .where(
            ProjectModel.id == project_id,
            ProjectModel.deleted_at.is_(None),
            ProjectMemberModel.user_id == user_id,
        )
    )
    row = db.execute(stmt).first()
    if row is None:
        raise AppError(
            "Project not found.",
            code="PROJECT_NOT_FOUND",
            status_code=404,
        )
    return row[0], row[1]


@router.get(
    "",
    response_model=ProjectListResponse,
    summary="List projects accessible to the authenticated user",
)
def list_projects(
    search: str | None = Query(default=None, max_length=160),
    sort_by: Literal["name", "updated_at", "created_at"] = Query(
        default="updated_at",
        alias="sortBy",
    ),
    sort_order: Literal["asc", "desc"] = Query(default="desc", alias="sortOrder"),
    project_status: Literal["active", "archived", "all"] = Query(
        default="active",
        alias="status",
    ),
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectListResponse:
    stmt = (
        select(ProjectModel)
        .join(ProjectMemberModel, ProjectMemberModel.project_id == ProjectModel.id)
        .where(
            ProjectMemberModel.user_id == current_user.id,
            ProjectModel.deleted_at.is_(None),
        )
    )

    if project_status != "all":
        stmt = stmt.where(ProjectModel.status == project_status)

    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                ProjectModel.name.ilike(pattern),
                ProjectModel.description.ilike(pattern),
            )
        )

    sort_columns = {
        "name": ProjectModel.name,
        "updated_at": ProjectModel.updated_at,
        "created_at": ProjectModel.created_at,
    }
    sort_col = sort_columns[sort_by]
    order_fn = asc if sort_order == "asc" else desc
    stmt = stmt.order_by(order_fn(sort_col), desc(ProjectModel.created_at))

    rows = db.scalars(stmt).all()
    items = [_to_project_schema(row) for row in rows]
    return ProjectListResponse(items=items, total=len(items))


@router.post(
    "",
    response_model=ProjectDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new project with an associated empty scene and owner membership",
)
def create_project(
    payload: CreateProjectRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> ProjectDetailResponse:
    convention = CoordinateConventionSpec(linearUnit=payload.unit_system).model_dump(
        by_alias=True
    )
    clean_name = payload.name.strip()
    clean_desc = payload.description.strip() if payload.description else None

    project = ProjectModel(
        owner_id=auth.user.id,
        name=clean_name,
        description=clean_desc or None,
        category=payload.category,
        unit_system=payload.unit_system,
        status="active",
        coordinate_convention=convention,
        metadata_json={},
    )
    db.add(project)
    db.flush()

    scene = SceneModel(
        project_id=project.id,
        name=f"{clean_name} — Primary Scene",
        description="Empty initial workspace scene.",
        coordinate_convention=convention,
        metadata_json={},
    )
    db.add(scene)
    db.flush()

    project.active_scene_id = scene.id

    owner_membership = ProjectMemberModel(
        project_id=project.id,
        user_id=auth.user.id,
        role="owner",
    )
    db.add(owner_membership)
    db.flush()

    created_node_count = 0
    if payload.template_id is not None:
        from app.db.models import SceneTemplateModel
        from app.services.template_catalog import ensure_templates_seeded
        from app.services.template_engine import instantiate_template_into_scene

        ensure_templates_seeded(db)
        tpl = db.scalar(
            select(SceneTemplateModel).where(SceneTemplateModel.id == payload.template_id)
        )
        if tpl is None or (tpl.source_kind == "user" and not tpl.is_public and tpl.owner_id != auth.user.id):
            raise AppError("Template not found.", code="TEMPLATE_NOT_FOUND", status_code=404)
        inserted_ids, _ = instantiate_template_into_scene(
            db=db,
            project=project,
            scene=scene,
            template=tpl,
            user_id=auth.user.id,
            wrap_in_group=False,
        )
        created_node_count = len(inserted_ids)

    db.commit()
    db.refresh(project)
    db.refresh(scene)

    return ProjectDetailResponse(
        project=_to_project_schema(project),
        activeScene=_to_scene_schema(scene),
        sceneCount=1,
        nodeCount=created_node_count,
        role="owner",
    )


@router.get(
    "/{project_id}",
    response_model=ProjectDetailResponse,
    summary="Fetch a project and its active scene",
)
def get_project(
    project_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectDetailResponse:
    project, membership = _get_authorized_project(
        db=db,
        project_id=project_id,
        user_id=current_user.id,
    )

    active_scene: SceneModel | None = None
    if project.active_scene_id is not None:
        active_scene = db.scalar(
            select(SceneModel).where(
                SceneModel.id == project.active_scene_id,
                SceneModel.project_id == project.id,
            )
        )
    if active_scene is None:
        active_scene = db.scalar(
            select(SceneModel)
            .where(SceneModel.project_id == project.id)
            .order_by(asc(SceneModel.created_at))
        )

    scene_count = db.scalar(
        select(func.count(SceneModel.id)).where(SceneModel.project_id == project.id)
    ) or 0

    node_count = 0
    if active_scene is not None:
        node_count = (
            db.scalar(
                select(func.count(SceneNodeModel.id)).where(
                    SceneNodeModel.scene_id == active_scene.id
                )
            )
            or 0
        )

    role: ProjectRole = membership.role  # type: ignore[assignment]
    return ProjectDetailResponse(
        project=_to_project_schema(project),
        activeScene=_to_scene_schema(active_scene) if active_scene else None,
        sceneCount=int(scene_count),
        nodeCount=int(node_count),
        role=role,
    )


@router.get(
    "/{project_id}/scenes",
    response_model=SceneListResponse,
    summary="List scenes belonging to an authorized project",
)
def list_project_scenes(
    project_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SceneListResponse:
    project, _ = _get_authorized_project(
        db=db,
        project_id=project_id,
        user_id=current_user.id,
    )
    scenes = db.scalars(
        select(SceneModel)
        .where(SceneModel.project_id == project.id)
        .order_by(asc(SceneModel.created_at))
    ).all()
    items = [_to_scene_schema(s) for s in scenes]
    return SceneListResponse(items=items, total=len(items))


@router.patch(
    "/{project_id}",
    response_model=ProjectDetailResponse,
    summary="Update project name, description, or status",
)
def update_project(
    project_id: UUID,
    payload: UpdateProjectRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> ProjectDetailResponse:
    project, membership = _get_authorized_project(
        db=db,
        project_id=project_id,
        user_id=auth.user.id,
    )
    if membership.role not in ("owner", "editor"):
        raise AppError(
            "You do not have permission to modify this project.",
            code="FORBIDDEN",
            status_code=403,
        )

    if payload.name is not None:
        project.name = payload.name.strip()
    if payload.description is not None:
        project.description = payload.description.strip() or None
    if payload.category is not None:
        project.category = payload.category
    if payload.status is not None:
        project.status = payload.status
    project.updated_at = datetime.now(timezone.utc)

    db.add(project)
    db.commit()
    db.refresh(project)

    return get_project(project_id=project.id, current_user=auth.user, db=db)


@router.post(
    "/{project_id}/duplicate",
    response_model=ProjectDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Duplicate a project and clone its active scene graph non-destructively",
)
def duplicate_project(
    project_id: UUID,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> ProjectDetailResponse:
    src_project, _ = _get_authorized_project(
        db=db,
        project_id=project_id,
        user_id=auth.user.id,
    )

    new_project = ProjectModel(
        owner_id=auth.user.id,
        name=f"{src_project.name} (Copy)"[:160],
        description=src_project.description,
        category=src_project.category,
        unit_system=src_project.unit_system,
        status="active",
        coordinate_convention=copy.deepcopy(src_project.coordinate_convention),
        metadata_json=copy.deepcopy(src_project.metadata_json or {}),
    )
    db.add(new_project)
    db.flush()

    src_scene = None
    if src_project.active_scene_id is not None:
        src_scene = db.scalar(select(SceneModel).where(SceneModel.id == src_project.active_scene_id))
    if src_scene is None:
        src_scene = db.scalar(
            select(SceneModel).where(SceneModel.project_id == src_project.id).order_by(asc(SceneModel.created_at))
        )

    new_scene = SceneModel(
        project_id=new_project.id,
        name=f"{new_project.name} — Primary Scene"[:160],
        description=src_scene.description if src_scene else "Duplicated scene.",
        coordinate_convention=copy.deepcopy(
            src_scene.coordinate_convention if src_scene else src_project.coordinate_convention
        ),
        bounds=copy.deepcopy(src_scene.bounds) if src_scene and src_scene.bounds else None,
        metadata_json=copy.deepcopy(src_scene.metadata_json or {}) if src_scene else {},
    )
    db.add(new_scene)
    db.flush()

    new_project.active_scene_id = new_scene.id
    db.add(
        ProjectMemberModel(
            project_id=new_project.id,
            user_id=auth.user.id,
            role="owner",
        )
    )

    if src_scene is not None:
        src_nodes = list(
            db.scalars(
                select(SceneNodeModel)
                .where(SceneNodeModel.scene_id == src_scene.id)
                .order_by(SceneNodeModel.sort_order, SceneNodeModel.created_at)
            ).all()
        )
        node_id_map = {n.id: uuid.uuid4() for n in src_nodes}
        rep_id_map: dict[UUID, UUID] = {}
        asset_id_map: dict[UUID, UUID] = {}

        for src_node in src_nodes:
            new_rep_id: UUID | None = None
            if src_node.representation_id is not None:
                if src_node.representation_id in rep_id_map:
                    new_rep_id = rep_id_map[src_node.representation_id]
                else:
                    src_rep = db.scalar(
                        select(RepresentationModel).where(RepresentationModel.id == src_node.representation_id)
                    )
                    if src_rep is not None:
                        new_asset_id: UUID | None = None
                        if src_rep.asset_id is not None:
                            if src_rep.asset_id in asset_id_map:
                                new_asset_id = asset_id_map[src_rep.asset_id]
                            else:
                                src_asset = db.scalar(
                                    select(AssetModel).where(AssetModel.id == src_rep.asset_id)
                                )
                                if src_asset is not None:
                                    cloned_asset = AssetModel(
                                        project_id=new_project.id,
                                        kind=src_asset.kind,
                                        filename=src_asset.filename,
                                        content_type=src_asset.content_type,
                                        byte_size=src_asset.byte_size,
                                        storage_backend=src_asset.storage_backend,
                                        storage_key=src_asset.storage_key,
                                        checksum_sha256=src_asset.checksum_sha256,
                                        processing_status=src_asset.processing_status,
                                        metadata_json=copy.deepcopy(src_asset.metadata_json or {}),
                                    )
                                    db.add(cloned_asset)
                                    db.flush()
                                    asset_id_map[src_rep.asset_id] = cloned_asset.id
                                    new_asset_id = cloned_asset.id
                        cloned_rep = RepresentationModel(
                            project_id=new_project.id,
                            scene_id=new_scene.id,
                            node_id=None,
                            asset_id=new_asset_id,
                            kind=src_rep.kind,
                            format=src_rep.format,
                            coordinate_convention=copy.deepcopy(src_rep.coordinate_convention or {}),
                            is_primary=src_rep.is_primary,
                            element_count=src_rep.element_count,
                            bounds=copy.deepcopy(src_rep.bounds),
                            metadata_json=copy.deepcopy(src_rep.metadata_json or {}),
                        )
                        db.add(cloned_rep)
                        db.flush()
                        rep_id_map[src_node.representation_id] = cloned_rep.id
                        new_rep_id = cloned_rep.id

            cloned_node = SceneNodeModel(
                id=node_id_map[src_node.id],
                scene_id=new_scene.id,
                parent_id=None,
                name=src_node.name,
                node_type=src_node.node_type,
                transform=copy.deepcopy(src_node.transform),
                visible=src_node.visible,
                locked=src_node.locked,
                representation_id=new_rep_id,
                asset_definition_id=src_node.asset_definition_id,
                asset_version=src_node.asset_version,
                geometry_type=src_node.geometry_type,
                parametric_config=copy.deepcopy(src_node.parametric_config),
                material_overrides=copy.deepcopy(src_node.material_overrides),
                instance_properties=copy.deepcopy(src_node.instance_properties),
                bounds=copy.deepcopy(src_node.bounds),
                sort_order=src_node.sort_order,
                metadata_json=copy.deepcopy(src_node.metadata_json or {}),
            )
            db.add(cloned_node)

        db.flush()
        for src_node in src_nodes:
            if src_node.parent_id and src_node.parent_id in node_id_map:
                child = db.scalar(select(SceneNodeModel).where(SceneNodeModel.id == node_id_map[src_node.id]))
                if child is not None:
                    child.parent_id = node_id_map[src_node.parent_id]
                    db.add(child)
            if src_node.representation_id and src_node.representation_id in rep_id_map:
                rep_obj = db.scalar(
                    select(RepresentationModel).where(
                        RepresentationModel.id == rep_id_map[src_node.representation_id]
                    )
                )
                if rep_obj is not None:
                    rep_obj.node_id = node_id_map[src_node.id]
                    db.add(rep_obj)

    db.commit()
    return get_project(project_id=new_project.id, current_user=auth.user, db=db)


@router.delete(
    "/{project_id}",
    summary="Safely soft-delete a project owned by the user",
)
def delete_project(
    project_id: UUID,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    project, membership = _get_authorized_project(
        db=db,
        project_id=project_id,
        user_id=auth.user.id,
    )
    if membership.role != "owner":
        raise AppError(
            "Only the project owner can delete this project.",
            code="FORBIDDEN",
            status_code=403,
        )

    now = datetime.now(timezone.utc)
    project.deleted_at = now
    project.status = "deleted"
    project.updated_at = now
    db.add(project)
    db.commit()

    return {"status": "deleted", "projectId": str(project.id)}


class CreateSceneRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=1000)
    set_active: bool = Field(default=True, alias="setActive")


class UpdateSceneRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=1000)
    set_active: bool | None = Field(default=None, alias="setActive")


@router.get(
    "/{project_id}/scenes",
    response_model=SceneListResponse,
    summary="List all scenes belonging to a project",
)
def list_project_scenes(
    project_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SceneListResponse:
    project, _ = _get_authorized_project(db=db, project_id=project_id, user_id=current_user.id)
    scenes = list(
        db.scalars(
            select(SceneModel)
            .where(SceneModel.project_id == project.id)
            .order_by(asc(SceneModel.created_at))
        ).all()
    )
    return SceneListResponse(items=[_to_scene_schema(s) for s in scenes])


@router.post(
    "/{project_id}/scenes",
    response_model=ProjectDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new scene inside a project and optionally set it active",
)
def create_project_scene(
    project_id: UUID,
    payload: CreateSceneRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> ProjectDetailResponse:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = SceneModel(
        project_id=project.id,
        name=payload.name.strip(),
        description=(payload.description.strip() if payload.description else None),
        coordinate_convention=copy.deepcopy(project.coordinate_convention or {}),
        metadata_json={},
    )
    db.add(scene)
    db.flush()
    if payload.set_active or project.active_scene_id is None:
        project.active_scene_id = scene.id
    project.updated_at = datetime.now(timezone.utc)
    db.add(project)
    db.commit()
    return get_project(project_id=project.id, current_user=auth.user, db=db)


@router.patch(
    "/{project_id}/scenes/{scene_id}",
    response_model=ProjectDetailResponse,
    summary="Rename or activate a scene within a project",
)
def update_project_scene(
    project_id: UUID,
    scene_id: UUID,
    payload: UpdateSceneRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> ProjectDetailResponse:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = db.scalar(
        select(SceneModel).where(SceneModel.id == scene_id, SceneModel.project_id == project.id)
    )
    if scene is None:
        raise AppError("Scene not found in project.", code="SCENE_NOT_FOUND", status_code=404)

    now = datetime.now(timezone.utc)
    if payload.name is not None:
        scene.name = payload.name.strip()
    if payload.description is not None:
        scene.description = payload.description.strip() or None
    scene.updated_at = now
    db.add(scene)

    if payload.set_active:
        project.active_scene_id = scene.id
    project.updated_at = now
    db.add(project)
    db.commit()
    return get_project(project_id=project.id, current_user=auth.user, db=db)


@router.get(
    "/{project_id}/attribution-report",
    summary="Generate an asset provenance, origin, and license attribution report for the project",
)
def get_project_attribution_report(
    project_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    project, _ = _get_authorized_project(db=db, project_id=project_id, user_id=current_user.id)
    scene = (
        db.scalar(select(SceneModel).where(SceneModel.id == project.active_scene_id))
        if project.active_scene_id
        else None
    )
    nodes = (
        list(db.scalars(select(SceneNodeModel).where(SceneNodeModel.scene_id == scene.id)).all())
        if scene
        else []
    )
    def_ids = {n.asset_definition_id for n in nodes if n.asset_definition_id is not None}
    defs_by_id = (
        {
            d.id: d
            for d in db.scalars(
                select(AssetDefinitionModel).where(AssetDefinitionModel.id.in_(list(def_ids)))
            ).all()
        }
        if def_ids
        else {}
    )
    reps_by_id = (
        {
            r.id: r
            for r in db.scalars(
                select(RepresentationModel).where(RepresentationModel.scene_id == scene.id)
            ).all()
        }
        if scene
        else {}
    )

    items = []
    origin_counts: dict[str, int] = {}
    for node in nodes:
        meta = node.metadata_json or {}
        rep = reps_by_id.get(node.representation_id) if node.representation_id else None
        asset_def = defs_by_id.get(node.asset_definition_id) if node.asset_definition_id else None

        if asset_def is not None:
            origin = asset_def.source_kind or "built_in"
            lic_info = asset_def.license_info or {}
            creator = lic_info.get("creator") or lic_info.get("attribution") or "STARK Library"
            license_id = asset_def.license_id
            source_url = lic_info.get("sourceUrl")
            license_url = lic_info.get("licenseUrl")
            commercial_allowed = bool(lic_info.get("commercialAllowed", True))
            redistribution_allowed = bool(lic_info.get("redistributionAllowed", True))
            attribution_required = bool(lic_info.get("attributionRequired", False))
            version = asset_def.version
        elif rep is not None and (rep.metadata_json or {}).get("jobId"):
            origin = "reconstructed"
            creator = "Project Capture Pipeline"
            license_id = "Project-Owned-Capture"
            source_url = None
            license_url = None
            commercial_allowed = True
            redistribution_allowed = True
            attribution_required = False
            version = node.asset_version or 1
        elif meta.get("aiGenerated") or meta.get("source") == "ai":
            origin = "ai_generated"
            creator = "STARK AI Assistant"
            license_id = "Project-Generated"
            source_url = None
            license_url = None
            commercial_allowed = True
            redistribution_allowed = True
            attribution_required = False
            version = node.asset_version or 1
        elif meta.get("importedCustom"):
            origin = "user_uploaded"
            creator = "Project Owner"
            license_id = "User-Supplied"
            source_url = None
            license_url = None
            commercial_allowed = True
            redistribution_allowed = True
            attribution_required = False
            version = node.asset_version or 1
        else:
            origin = "procedural_scene"
            creator = "STARK Scene Engine"
            license_id = "STARK-BuiltIn-1.0"
            source_url = None
            license_url = None
            commercial_allowed = True
            redistribution_allowed = True
            attribution_required = False
            version = node.asset_version or 1

        origin_counts[origin] = origin_counts.get(origin, 0) + 1
        items.append(
            {
                "nodeId": str(node.id),
                "nodeName": node.name,
                "nodeType": node.node_type,
                "origin": origin,
                "creator": creator,
                "licenseName": license_id,
                "licenseUrl": license_url,
                "sourceUrl": source_url,
                "commercialUseAllowed": commercial_allowed,
                "redistributionAllowed": redistribution_allowed,
                "attributionRequired": attribution_required,
                "assetVersion": version,
            }
        )

    return {
        "projectId": str(project.id),
        "projectName": project.name,
        "sceneId": str(scene.id) if scene else None,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "totalNodes": len(items),
        "originSummary": origin_counts,
        "items": items,
    }
