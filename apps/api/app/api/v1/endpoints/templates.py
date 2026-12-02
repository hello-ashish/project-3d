from __future__ import annotations

import copy
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import asc, desc, or_, select
from sqlalchemy.orm import Session

from app.api.deps import AuthenticatedContext, get_current_user, require_csrf
from app.api.v1.endpoints.projects import (
    _get_authorized_project,
    _to_project_schema,
    _to_scene_schema,
)
from app.api.v1.endpoints.scenes import _build_scene_graph_response, _get_active_scene
from app.core.errors import AppError
from app.db.models import (
    ProjectMemberModel,
    ProjectModel,
    SceneModel,
    SceneTemplateModel,
    UserModel,
)
from app.db.session import get_db
from app.schemas.templates import (
    CreateProjectFromTemplateRequest,
    CreateProjectFromTemplateResponse,
    InsertTemplateRequest,
    InsertTemplateResponse,
    SaveAsTemplateRequest,
    TemplateCategoryOut,
    TemplateDetailOut,
    TemplateIncludedObjectOut,
    TemplateListResponse,
    TemplatePreflightResponse,
    TemplateSummaryOut,
    UpdateTemplateRequest,
)
from app.services.template_catalog import (
    TEMPLATE_CATEGORIES,
    ensure_templates_seeded,
    render_template_svg,
)
from app.services.template_engine import (
    instantiate_template_into_scene,
    run_template_preflight,
    snapshot_nodes_as_template_blueprint,
)
from stark_shared_types import CoordinateConventionSpec

router = APIRouter(tags=["templates"])

_TEMPLATE_CAT_TO_PROJECT_CAT = {
    "architecture": "building",
    "interior": "interior",
    "construction": "building",
    "outdoor": "landscape",
    "mechanical": "mechanical",
}


def _get_accessible_template(
    db: Session,
    template_id: UUID,
    user_id: UUID,
    *,
    require_owner: bool = False,
) -> SceneTemplateModel:
    ensure_templates_seeded(db)
    tpl = db.scalar(select(SceneTemplateModel).where(SceneTemplateModel.id == template_id))
    if tpl is None:
        raise AppError("Template not found.", code="TEMPLATE_NOT_FOUND", status_code=404)
    if require_owner:
        if tpl.source_kind != "user" or tpl.owner_id != user_id:
            raise AppError("You do not own this template.", code="FORBIDDEN", status_code=403)
    else:
        if tpl.source_kind == "user" and not tpl.is_public and tpl.owner_id != user_id:
            raise AppError("Template not found.", code="TEMPLATE_NOT_FOUND", status_code=404)
    return tpl


def _to_summary(row: SceneTemplateModel, user_id: UUID) -> TemplateSummaryOut:
    items = row.items or []
    obj_count = len([i for i in items if i.get("nodeType") != "group"])
    return TemplateSummaryOut(
        id=row.id,
        slug=row.slug,
        name=row.name,
        description=row.description or "",
        category=row.category,
        sourceKind=row.source_kind,
        ownerId=row.owner_id,
        isOwner=row.owner_id == user_id,
        unitSystem=row.unit_system or "meter",
        dimensions=row.dimensions or {},
        includedObjects=[TemplateIncludedObjectOut.model_validate(o) for o in (row.included_objects or [])],
        objectCount=obj_count,
        estimatedComplexity=row.estimated_complexity or "medium",
        tags=list(row.tags or []),
        useCount=int(row.use_count or 0),
        thumbnailUrl=f"/api/v1/templates/{row.id}/thumbnail",
        createdAt=row.created_at,
        updatedAt=row.updated_at,
    )


def _to_detail(row: SceneTemplateModel, user_id: UUID) -> TemplateDetailOut:
    base = _to_summary(row, user_id)
    return TemplateDetailOut(
        **base.model_dump(by_alias=True),
        coordinateConvention=row.coordinate_convention or {},
        items=list(row.items or []),
    )


@router.get(
    "/templates",
    response_model=TemplateListResponse,
    summary="List built-in 3D templates and private personal templates",
)
def list_templates(
    category: str | None = None,
    scope: str = "all",
    q: str | None = None,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TemplateListResponse:
    ensure_templates_seeded(db)
    stmt = select(SceneTemplateModel).where(
        or_(
            SceneTemplateModel.source_kind == "built_in",
            SceneTemplateModel.owner_id == current_user.id,
        )
    )
    if scope == "built_in":
        stmt = stmt.where(SceneTemplateModel.source_kind == "built_in")
    elif scope == "mine":
        stmt = stmt.where(
            SceneTemplateModel.source_kind == "user",
            SceneTemplateModel.owner_id == current_user.id,
        )

    rows = list(db.scalars(stmt.order_by(desc(SceneTemplateModel.source_kind == "user"), asc(SceneTemplateModel.name))).all())

    counts: dict[str, int] = {}
    for r in rows:
        counts[r.category] = counts.get(r.category, 0) + 1

    cats_out = [
        TemplateCategoryOut(id=c["id"], name=c["name"], count=counts.get(c["id"], 0))
        for c in TEMPLATE_CATEGORIES
    ]

    q_norm = (q or "").strip().lower()
    cat_norm = (category or "").strip().lower()
    filtered = []
    for r in rows:
        if cat_norm and cat_norm != "all" and r.category.lower() != cat_norm:
            continue
        if q_norm:
            hay = " ".join([r.name.lower(), r.description.lower(), r.category.lower(), " ".join(r.tags or [])])
            if q_norm not in hay:
                continue
        filtered.append(_to_summary(r, current_user.id))

    return TemplateListResponse(categories=cats_out, items=filtered, total=len(filtered))


@router.get(
    "/templates/{template_id}",
    response_model=TemplateDetailOut,
    summary="Inspect template blueprint metadata, dimensions, and included object list",
)
def get_template_detail(
    template_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TemplateDetailOut:
    tpl = _get_accessible_template(db, template_id, current_user.id)
    return _to_detail(tpl, current_user.id)


@router.get(
    "/templates/{template_id}/thumbnail",
    summary="Serve dynamically rendered blueprint SVG preview for a 3D template",
)
def get_template_thumbnail(
    template_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    tpl = _get_accessible_template(db, template_id, current_user.id)
    svg = render_template_svg(
        name=tpl.name,
        category=tpl.category,
        dimensions=tpl.dimensions or {},
        items=tpl.items or [],
    )
    return Response(
        content=svg,
        media_type="image/svg+xml",
        headers={"Cache-Control": "no-store"},
    )


@router.get(
    "/templates/{template_id}/preflight",
    response_model=TemplatePreflightResponse,
    summary="Run unit, coordinate frame, asset availability, and overlap safety checks before template insertion",
)
def preflight_template(
    template_id: UUID,
    project_id: UUID,
    origin_x: float = 0.0,
    origin_y: float = 0.0,
    origin_z: float = 0.0,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TemplatePreflightResponse:
    tpl = _get_accessible_template(db, template_id, current_user.id)
    project, _ = _get_authorized_project(db=db, project_id=project_id, user_id=current_user.id)
    scene = _get_active_scene(db, project)
    res = run_template_preflight(
        db=db,
        template=tpl,
        project=project,
        scene=scene,
        origin_x=origin_x,
        origin_y=origin_y,
        origin_z=origin_z,
    )
    return TemplatePreflightResponse.model_validate(res)


@router.post(
    "/templates/{template_id}/create-project",
    response_model=CreateProjectFromTemplateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new project initialized directly from a 3D template",
)
def create_project_from_template(
    template_id: UUID,
    payload: CreateProjectFromTemplateRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> CreateProjectFromTemplateResponse:
    tpl = _get_accessible_template(db, template_id, auth.user.id)
    convention = CoordinateConventionSpec(linearUnit=payload.unit_system).model_dump(by_alias=True)
    clean_name = payload.name.strip()
    clean_desc = payload.description.strip() if payload.description else tpl.description
    proj_cat = _TEMPLATE_CAT_TO_PROJECT_CAT.get(tpl.category, "general")

    project = ProjectModel(
        owner_id=auth.user.id,
        name=clean_name,
        description=clean_desc or None,
        category=proj_cat,
        unit_system=payload.unit_system,
        status="active",
        coordinate_convention=convention,
        metadata_json={"createdFromTemplateId": str(tpl.id), "createdFromTemplateName": tpl.name},
    )
    db.add(project)
    db.flush()

    scene = SceneModel(
        project_id=project.id,
        name=f"{clean_name} — {tpl.name}",
        description=f"Initialized from template '{tpl.name}'.",
        coordinate_convention=convention,
        metadata_json={"templateId": str(tpl.id)},
    )
    db.add(scene)
    db.flush()
    project.active_scene_id = scene.id

    db.add(ProjectMemberModel(project_id=project.id, user_id=auth.user.id, role="owner"))
    db.flush()

    inserted_ids, _ = instantiate_template_into_scene(
        db=db,
        project=project,
        scene=scene,
        template=tpl,
        user_id=auth.user.id,
        wrap_in_group=False,
    )
    db.commit()
    db.refresh(project)
    db.refresh(scene)

    return CreateProjectFromTemplateResponse(
        project=_to_project_schema(project),
        activeScene=_to_scene_schema(scene),
        sceneCount=1,
        nodeCount=len(inserted_ids),
        role="owner",
        templateId=tpl.id,
        insertedNodeCount=len(inserted_ids),
    )


@router.post(
    "/projects/{project_id}/scene/templates/insert",
    response_model=InsertTemplateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Insert all editable 3D objects from a template into an existing project scene",
)
def insert_template_into_project_scene(
    project_id: UUID,
    payload: InsertTemplateRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> InsertTemplateResponse:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)
    tpl = _get_accessible_template(db, payload.template_id, auth.user.id)
    scene = _get_active_scene(db, project)

    inserted_ids, group_id = instantiate_template_into_scene(
        db=db,
        project=project,
        scene=scene,
        template=tpl,
        user_id=auth.user.id,
        placement_origin=payload.placement_origin,
        wrap_in_group=payload.wrap_in_group,
        group_name=payload.group_name,
    )
    db.commit()
    return InsertTemplateResponse(
        templateId=tpl.id,
        insertedNodeIds=inserted_ids,
        insertedGroupId=group_id,
        sceneGraph=_build_scene_graph_response(db, project, scene),
    )


@router.post(
    "/projects/{project_id}/templates/save",
    response_model=TemplateDetailOut,
    status_code=status.HTTP_201_CREATED,
    summary="Save an entire scene, group, or selected objects as a reusable personal template",
)
def save_scene_as_template(
    project_id: UUID,
    payload: SaveAsTemplateRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> TemplateDetailOut:
    project, _ = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    scene = _get_active_scene(db, project)

    items, dims, included, complexity = snapshot_nodes_as_template_blueprint(
        db=db,
        scene=scene,
        scope=payload.scope,
        node_ids=payload.node_ids,
    )

    tpl = SceneTemplateModel(
        slug=None,
        name=payload.name.strip(),
        description=payload.description.strip() or f"Saved from {project.name} ({payload.scope}).",
        category=payload.category,
        source_kind="user",
        owner_id=auth.user.id,
        is_public=False,
        unit_system=project.unit_system or "meter",
        coordinate_convention=scene.coordinate_convention or {"upAxis": "Y", "handedness": "right"},
        dimensions=dims,
        items=items,
        included_objects=included,
        estimated_complexity=complexity,
        tags=payload.tags or [payload.category, "custom"],
        use_count=0,
        metadata_json={"sourceProjectId": str(project.id), "scope": payload.scope},
    )
    db.add(tpl)
    db.commit()
    db.refresh(tpl)
    return _to_detail(tpl, auth.user.id)


@router.patch(
    "/templates/{template_id}",
    response_model=TemplateDetailOut,
    summary="Rename, recategorize, or update description/tags on a personal template",
)
def update_personal_template(
    template_id: UUID,
    payload: UpdateTemplateRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> TemplateDetailOut:
    tpl = _get_accessible_template(db, template_id, auth.user.id, require_owner=True)
    if payload.name is not None:
        tpl.name = payload.name.strip()
    if payload.description is not None:
        tpl.description = payload.description.strip()
    if payload.category is not None:
        tpl.category = payload.category
    if payload.tags is not None:
        tpl.tags = list(payload.tags)
    db.add(tpl)
    db.commit()
    db.refresh(tpl)
    return _to_detail(tpl, auth.user.id)


@router.post(
    "/templates/{template_id}/duplicate",
    response_model=TemplateDetailOut,
    status_code=status.HTTP_201_CREATED,
    summary="Duplicate any accessible template into My Templates",
)
def duplicate_template(
    template_id: UUID,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> TemplateDetailOut:
    src = _get_accessible_template(db, template_id, auth.user.id)
    dup = SceneTemplateModel(
        slug=None,
        name=f"{src.name} Copy",
        description=src.description,
        category=src.category,
        source_kind="user",
        owner_id=auth.user.id,
        is_public=False,
        unit_system=src.unit_system,
        coordinate_convention=copy.deepcopy(src.coordinate_convention or {}),
        dimensions=copy.deepcopy(src.dimensions or {}),
        items=copy.deepcopy(src.items or []),
        included_objects=copy.deepcopy(src.included_objects or []),
        estimated_complexity=src.estimated_complexity,
        tags=list(src.tags or []),
        use_count=0,
        metadata_json={"duplicatedFromId": str(src.id)},
    )
    db.add(dup)
    db.commit()
    db.refresh(dup)
    return _to_detail(dup, auth.user.id)


@router.delete(
    "/templates/{template_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a personal template owned by the current user",
)
def delete_personal_template(
    template_id: UUID,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> Response:
    tpl = _get_accessible_template(db, template_id, auth.user.id, require_owner=True)
    db.delete(tpl)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
