from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, status
from sqlalchemy import asc, select
from sqlalchemy.orm import Session
from stark_shared_types import AICaptureAnalysisReport, CaptureSet, CaptureSetCoverageStatus

from app.api.deps import AuthenticatedContext, get_current_user, require_csrf
from app.api.v1.endpoints.projects import _get_authorized_project
from app.core.errors import AppError
from app.db.models import (
    AssetModel,
    CaptureSetItemModel,
    CaptureSetModel,
    UserModel,
)
from app.db.session import get_db
from app.schemas.asset import (
    CaptureSetAssetsRequest,
    CaptureSetListResponse,
    CreateCaptureSetRequest,
    UpdateCaptureSetRequest,
)
from app.services.ai_vision import analyze_capture_images_with_ai
from app.services.storage import get_storage_adapter

router = APIRouter(prefix="/projects/{project_id}/capture-sets", tags=["capture-sets"])


def _compute_coverage(assets: list[AssetModel]) -> CaptureSetCoverageStatus:
    total = len(assets)
    ready = sum(1 for a in assets if a.processing_status == "ready")
    blurry = 0
    near_dups = 0
    sharpness_vals: list[float] = []
    quality_vals: list[int] = []

    for a in assets:
        rep = a.analysis_report or {}
        if rep.get("isBlurry"):
            blurry += 1
        if rep.get("nearDuplicateAssetIds"):
            near_dups += 1
        if isinstance(rep.get("sharpnessScore"), (int, float)):
            sharpness_vals.append(float(rep["sharpnessScore"]))
        if isinstance(rep.get("qualityScore"), (int, float)):
            quality_vals.append(int(rep["qualityScore"]))

    warnings: list[str] = []
    if total == 0:
        level = "empty"
        warnings.append("Capture set has no assigned images.")
    elif total < 8:
        level = "insufficient"
        warnings.append("Fewer than 8 images; multi-view overlap is likely insufficient.")
    elif total < 20:
        level = "minimal"
        warnings.append("Minimal image count (8–19); additional angles recommended.")
    elif total < 50:
        level = "moderate"
    else:
        level = "good"

    if blurry > 0:
        warnings.append(f"{blurry} blurry image(s) in set.")
    if near_dups > 0:
        warnings.append(f"{near_dups} near-duplicate image(s) in set.")

    return CaptureSetCoverageStatus(
        level=level,  # type: ignore[arg-type]
        totalImages=total,
        readyImages=ready,
        blurryImages=blurry,
        nearDuplicateImages=near_dups,
        averageSharpness=(
            round(sum(sharpness_vals) / len(sharpness_vals), 2)
            if sharpness_vals
            else None
        ),
        averageQualityScore=(
            round(sum(quality_vals) / len(quality_vals), 1)
            if quality_vals
            else None
        ),
        warnings=warnings,
    )


def _serialize_capture_set(db: Session, capture_set: CaptureSetModel) -> CaptureSet:
    rows = db.execute(
        select(AssetModel)
        .join(CaptureSetItemModel, CaptureSetItemModel.asset_id == AssetModel.id)
        .where(
            CaptureSetItemModel.capture_set_id == capture_set.id,
            AssetModel.deleted_at.is_(None),
        )
        .order_by(asc(CaptureSetItemModel.added_at))
    ).scalars().all()

    return CaptureSet(
        id=capture_set.id,
        projectId=capture_set.project_id,
        name=capture_set.name,
        description=capture_set.description,
        assetIds=[a.id for a in rows],
        coverageStatus=_compute_coverage(list(rows)),
        createdAt=capture_set.created_at,
        updatedAt=capture_set.updated_at,
    )


@router.get(
    "",
    response_model=CaptureSetListResponse,
    summary="List capture sets and their coverage status",
)
def list_capture_sets(
    project_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CaptureSetListResponse:
    project, _ = _get_authorized_project(
        db=db, project_id=project_id, user_id=current_user.id
    )
    sets = db.scalars(
        select(CaptureSetModel)
        .where(CaptureSetModel.project_id == project.id)
        .order_by(asc(CaptureSetModel.created_at))
    ).all()
    items = [_serialize_capture_set(db, cs) for cs in sets]
    return CaptureSetListResponse(items=items, total=len(items))


@router.post(
    "",
    response_model=CaptureSet,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new capture set in the project",
)
def create_capture_set(
    project_id: UUID,
    payload: CreateCaptureSetRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> CaptureSet:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    capture_set = CaptureSetModel(
        project_id=project.id,
        name=payload.name.strip(),
        description=payload.description.strip() if payload.description else None,
    )
    db.add(capture_set)
    db.flush()

    if payload.asset_ids:
        valid_assets = db.scalars(
            select(AssetModel.id).where(
                AssetModel.project_id == project.id,
                AssetModel.deleted_at.is_(None),
                AssetModel.id.in_(payload.asset_ids),
            )
        ).all()
        for aid in valid_assets:
            db.add(
                CaptureSetItemModel(
                    capture_set_id=capture_set.id,
                    asset_id=aid,
                )
            )

    db.commit()
    db.refresh(capture_set)
    return _serialize_capture_set(db, capture_set)


def _get_capture_set(
    db: Session, project_id: UUID, capture_set_id: UUID
) -> CaptureSetModel:
    cs = db.scalar(
        select(CaptureSetModel).where(
            CaptureSetModel.id == capture_set_id,
            CaptureSetModel.project_id == project_id,
        )
    )
    if cs is None:
        raise AppError(
            "Capture set not found.",
            code="CAPTURE_SET_NOT_FOUND",
            status_code=404,
        )
    return cs


@router.patch(
    "/{capture_set_id}",
    response_model=CaptureSet,
    summary="Rename or update a capture set",
)
def update_capture_set(
    project_id: UUID,
    capture_set_id: UUID,
    payload: UpdateCaptureSetRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> CaptureSet:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    cs = _get_capture_set(db, project.id, capture_set_id)
    if payload.name is not None:
        cs.name = payload.name.strip()
    if payload.description is not None:
        cs.description = payload.description.strip() or None
    cs.updated_at = datetime.now(timezone.utc)
    db.add(cs)
    db.commit()
    db.refresh(cs)
    return _serialize_capture_set(db, cs)


@router.post(
    "/{capture_set_id}/assets",
    response_model=CaptureSet,
    summary="Add assets to a capture set",
)
def add_assets_to_capture_set(
    project_id: UUID,
    capture_set_id: UUID,
    payload: CaptureSetAssetsRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> CaptureSet:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    cs = _get_capture_set(db, project.id, capture_set_id)
    valid_asset_ids = set(
        db.scalars(
            select(AssetModel.id).where(
                AssetModel.project_id == project.id,
                AssetModel.deleted_at.is_(None),
                AssetModel.id.in_(payload.asset_ids),
            )
        ).all()
    )
    existing_ids = set(
        db.scalars(
            select(CaptureSetItemModel.asset_id).where(
                CaptureSetItemModel.capture_set_id == cs.id
            )
        ).all()
    )

    for aid in valid_asset_ids - existing_ids:
        db.add(CaptureSetItemModel(capture_set_id=cs.id, asset_id=aid))

    cs.updated_at = datetime.now(timezone.utc)
    db.add(cs)
    db.commit()
    db.refresh(cs)
    return _serialize_capture_set(db, cs)


@router.delete(
    "/{capture_set_id}/assets",
    response_model=CaptureSet,
    summary="Remove assets from a capture set",
)
def remove_assets_from_capture_set(
    project_id: UUID,
    capture_set_id: UUID,
    asset_id: UUID | None = Query(default=None, alias="assetId"),
    payload: CaptureSetAssetsRequest | None = Body(default=None),
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> CaptureSet:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    cs = _get_capture_set(db, project.id, capture_set_id)
    target_ids: list[UUID] = []
    if asset_id is not None:
        target_ids.append(asset_id)
    if payload is not None:
        target_ids.extend(payload.asset_ids)

    if target_ids:
        items = db.scalars(
            select(CaptureSetItemModel).where(
                CaptureSetItemModel.capture_set_id == cs.id,
                CaptureSetItemModel.asset_id.in_(target_ids),
            )
        ).all()
        for item in items:
            db.delete(item)
        cs.updated_at = datetime.now(timezone.utc)
        db.add(cs)
        db.commit()
        db.refresh(cs)

    return _serialize_capture_set(db, cs)


@router.delete(
    "/{capture_set_id}",
    summary="Delete a capture set without deleting underlying source assets",
)
def delete_capture_set(
    project_id: UUID,
    capture_set_id: UUID,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    cs = _get_capture_set(db, project.id, capture_set_id)
    db.delete(cs)
    db.commit()
    return {"status": "deleted", "captureSetId": str(capture_set_id)}


@router.post(
    "/{capture_set_id}/ai-analyze",
    response_model=AICaptureAnalysisReport,
    summary="Run Vision AI pre-analysis on capture set images before 3D reconstruction",
)
def ai_analyze_capture_set(
    project_id: UUID,
    capture_set_id: UUID,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> AICaptureAnalysisReport:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    cs = _get_capture_set(db, project.id, capture_set_id)
    assets = list(
        db.scalars(
            select(AssetModel)
            .join(CaptureSetItemModel, CaptureSetItemModel.asset_id == AssetModel.id)
            .where(
                CaptureSetItemModel.capture_set_id == cs.id,
                AssetModel.kind == "image",
                AssetModel.processing_status == "ready",
                AssetModel.deleted_at.is_(None),
            )
            .order_by(asc(CaptureSetItemModel.added_at))
        ).all()
    )
    if not assets:
        raise AppError(
            "Capture set has no ready images to analyze.",
            code="EMPTY_CAPTURE_SET",
            status_code=400,
        )

    storage = get_storage_adapter()
    payload_images = [
        (a.id, a.filename, storage.get_bytes(a.storage_key))
        for a in assets
    ]
    return analyze_capture_images_with_ai(
        images=payload_images,
        project_category=project.category or "general",
        unload_after=False,
    )
