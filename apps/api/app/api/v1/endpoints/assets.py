from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session
from stark_shared_types import Asset, ImageAnalysisReport

from app.api.deps import AuthenticatedContext, get_current_user, require_csrf
from app.api.v1.endpoints.projects import _get_authorized_project
from app.core.config import get_settings
from app.core.errors import AppError
from app.db.models import (
    AssetModel,
    CaptureSetItemModel,
    CaptureSetModel,
    ProjectModel,
    UserModel,
)
from app.db.session import get_db
from app.schemas.asset import (
    AssetFormatInfo,
    AssetListResponse,
    BatchDeleteAssetsRequest,
    ProjectCaptureQualitySummary,
)
from app.services.asset_formats import ASSET_FORMAT_REGISTRY
from app.services.image_analysis import analyze_image_quality
from app.services.image_validation import (
    build_asset_storage_keys,
    validate_and_normalize_image,
)
from app.services.storage import get_storage_adapter

router = APIRouter(prefix="/projects/{project_id}/assets", tags=["assets"])


def _to_asset_schema(model: AssetModel) -> Asset:
    report = (
        ImageAnalysisReport.model_validate(model.analysis_report)
        if model.analysis_report
        else None
    )
    return Asset(
        id=model.id,
        projectId=model.project_id,
        kind=model.kind,  # type: ignore[arg-type]
        originalFilename=model.filename,
        mimeType=model.content_type,
        fileSize=model.byte_size,
        checksumSha256=model.checksum_sha256,
        perceptualHash=model.perceptual_hash,
        storageBackend=model.storage_backend,  # type: ignore[arg-type]
        storageKey=model.storage_key,
        thumbnailKey=model.thumbnail_key,
        width=model.width,
        height=model.height,
        orientationNormalized=model.orientation_normalized,
        exifMetadata=model.exif_metadata or {},
        cameraMetadata=model.camera_metadata or {},
        analysisReport=report,
        capturedAt=model.captured_at,
        processingStatus=model.processing_status,  # type: ignore[arg-type]
        processingError=model.processing_error,
        metadata=model.metadata_json or {},
        createdAt=model.created_at,
        updatedAt=model.updated_at,
        deletedAt=model.deleted_at,
    )


def _compute_quality_summary(assets: list[AssetModel]) -> ProjectCaptureQualitySummary:
    total = len(assets)
    ready = sum(1 for a in assets if a.processing_status == "ready")
    blurry = 0
    near_dups = 0
    exposure_issues = 0
    sharpness_vals: list[float] = []
    quality_vals: list[int] = []

    for a in assets:
        rep = a.analysis_report or {}
        if rep.get("isBlurry"):
            blurry += 1
        if rep.get("nearDuplicateAssetIds"):
            near_dups += 1
        if rep.get("exposureStatus") in ("underexposed", "overexposed", "low_contrast"):
            exposure_issues += 1
        if isinstance(rep.get("sharpnessScore"), (int, float)):
            sharpness_vals.append(float(rep["sharpnessScore"]))
        if isinstance(rep.get("qualityScore"), (int, float)):
            quality_vals.append(int(rep["qualityScore"]))

    warnings: list[str] = []
    if total == 0:
        warnings.append("No source assets uploaded yet.")
    elif total < 8:
        warnings.append("Fewer than 8 images uploaded; multi-view coverage is likely insufficient.")
    if blurry > 0:
        warnings.append(f"{blurry} image(s) detected with significant motion or focus blur.")
    if near_dups > 0:
        warnings.append(f"{near_dups} near-duplicate image(s) detected.")
    if exposure_issues > 0:
        warnings.append(f"{exposure_issues} image(s) have exposure or contrast warnings.")

    return ProjectCaptureQualitySummary(
        totalAssets=total,
        readyAssets=ready,
        blurryCount=blurry,
        nearDuplicateCount=near_dups,
        exposureIssueCount=exposure_issues,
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


@router.get(
    "/formats",
    response_model=list[AssetFormatInfo],
    summary="List supported and future-compatible asset formats",
)
def list_supported_formats(
    project_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AssetFormatInfo]:
    _get_authorized_project(db=db, project_id=project_id, user_id=current_user.id)
    return [
        AssetFormatInfo(
            extension=spec.extension,
            kind=spec.kind,
            mimeTypes=list(spec.mime_types),
            supportedForUpload=spec.supported_for_upload,
            statusLabel=spec.status_label,
            notes=spec.notes,
        )
        for spec in ASSET_FORMAT_REGISTRY
    ]


@router.get(
    "",
    response_model=AssetListResponse,
    summary="List project assets with filtering, sorting, and quality summary",
)
def list_assets(
    project_id: UUID,
    search: str | None = Query(default=None, max_length=200),
    capture_set_id: UUID | None = Query(default=None, alias="captureSetId"),
    quality_filter: Literal["all", "good", "issues"] = Query(
        default="all", alias="qualityFilter"
    ),
    sort_by: Literal["created_at", "filename", "file_size", "sharpness", "quality_score"] = Query(
        default="created_at", alias="sortBy"
    ),
    sort_order: Literal["asc", "desc"] = Query(default="desc", alias="sortOrder"),
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AssetListResponse:
    project, _ = _get_authorized_project(
        db=db, project_id=project_id, user_id=current_user.id
    )

    all_active = db.scalars(
        select(AssetModel).where(
            AssetModel.project_id == project.id,
            AssetModel.deleted_at.is_(None),
        )
    ).all()
    quality_summary = _compute_quality_summary(list(all_active))

    filtered = list(all_active)

    if capture_set_id is not None:
        set_asset_ids = set(
            db.scalars(
                select(CaptureSetItemModel.asset_id)
                .join(
                    CaptureSetModel,
                    CaptureSetModel.id == CaptureSetItemModel.capture_set_id,
                )
                .where(
                    CaptureSetModel.id == capture_set_id,
                    CaptureSetModel.project_id == project.id,
                )
            ).all()
        )
        filtered = [a for a in filtered if a.id in set_asset_ids]

    if search and search.strip():
        needle = search.strip().lower()
        filtered = [a for a in filtered if needle in a.filename.lower()]

    if quality_filter == "issues":
        filtered = [
            a
            for a in filtered
            if bool((a.analysis_report or {}).get("warnings"))
            or bool((a.analysis_report or {}).get("isBlurry"))
        ]
    elif quality_filter == "good":
        filtered = [
            a
            for a in filtered
            if (a.analysis_report or {}).get("qualityGrade") == "good"
        ]

    reverse = sort_order == "desc"

    def _sort_key(a: AssetModel):
        rep = a.analysis_report or {}
        if sort_by == "filename":
            return a.filename.lower()
        if sort_by == "file_size":
            return a.byte_size
        if sort_by == "sharpness":
            return float(rep.get("sharpnessScore") or 0.0)
        if sort_by == "quality_score":
            return int(rep.get("qualityScore") or 0)
        return a.created_at

    filtered.sort(key=_sort_key, reverse=reverse)
    items = [_to_asset_schema(a) for a in filtered]
    return AssetListResponse(
        items=items,
        total=len(items),
        qualitySummary=quality_summary,
    )


@router.post(
    "",
    response_model=Asset,
    status_code=status.HTTP_201_CREATED,
    summary="Upload, validate, normalize, analyze, and store an image asset",
)
async def upload_asset(
    project_id: UUID,
    file: UploadFile = File(...),
    capture_set_id: UUID | None = Form(default=None, alias="captureSetId"),
    allow_duplicate: bool = Query(default=False, alias="allowDuplicate"),
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> Asset:
    settings = get_settings()
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    if membership.role not in ("owner", "editor"):
        raise AppError(
            "You do not have permission to upload assets to this project.",
            code="FORBIDDEN",
            status_code=403,
        )

    if capture_set_id is not None:
        capture_set = db.scalar(
            select(CaptureSetModel).where(
                CaptureSetModel.id == capture_set_id,
                CaptureSetModel.project_id == project.id,
            )
        )
        if capture_set is None:
            raise AppError(
                "Target capture set was not found in this project.",
                code="CAPTURE_SET_NOT_FOUND",
                status_code=404,
            )

    # Read bounded bytes (+1 byte sentinel to reject oversized payloads early)
    raw_bytes = await file.read(settings.MAX_UPLOAD_FILE_BYTES + 1)
    if len(raw_bytes) > settings.MAX_UPLOAD_FILE_BYTES:
        max_mb = round(settings.MAX_UPLOAD_FILE_BYTES / (1024 * 1024), 1)
        raise AppError(
            f"File exceeds maximum allowed upload limit of {max_mb} MB.",
            code="FILE_TOO_LARGE",
            status_code=413,
            details={"maxBytes": settings.MAX_UPLOAD_FILE_BYTES},
        )

    validated = validate_and_normalize_image(
        raw_bytes=raw_bytes,
        filename=file.filename,
        declared_content_type=file.content_type,
    )

    if not allow_duplicate:
        existing_dup = db.scalar(
            select(AssetModel).where(
                AssetModel.project_id == project.id,
                AssetModel.deleted_at.is_(None),
                AssetModel.checksum_sha256 == validated.raw_checksum_sha256,
            )
        )
        if existing_dup is not None:
            raise AppError(
                f"Duplicate image detected: matches existing asset '{existing_dup.filename}'.",
                code="DUPLICATE_ASSET",
                status_code=409,
                details={"existingAssetId": str(existing_dup.id)},
            )

    existing_hashes = list(
        db.execute(
            select(AssetModel.id, AssetModel.perceptual_hash).where(
                AssetModel.project_id == project.id,
                AssetModel.deleted_at.is_(None),
                AssetModel.perceptual_hash.is_not(None),
            )
        ).all()
    )

    dhash, analysis_report = analyze_image_quality(
        image=validated.normalized_image,
        width=validated.width,
        height=validated.height,
        exif_metadata=validated.exif_metadata,
        existing_hashes=[(row[0], row[1]) for row in existing_hashes],
    )

    asset_id = uuid.uuid4()
    storage_key, thumbnail_key = build_asset_storage_keys(
        project_id=project.id,
        asset_id=asset_id,
        canonical_ext=validated.canonical_ext,
    )

    adapter = get_storage_adapter()
    adapter.put_bytes(
        storage_key,
        validated.normalized_bytes,
        content_type=validated.mime_type,
    )
    try:
        adapter.put_bytes(
            thumbnail_key,
            validated.thumbnail_bytes,
            content_type="image/webp",
        )
    except Exception:
        adapter.delete(storage_key)
        raise

    now = datetime.now(timezone.utc)
    asset = AssetModel(
        id=asset_id,
        project_id=project.id,
        kind="image",
        filename=validated.sanitized_filename,
        content_type=validated.mime_type,
        byte_size=len(validated.normalized_bytes),
        checksum_sha256=validated.raw_checksum_sha256,
        perceptual_hash=dhash,
        storage_backend=adapter.backend_name,
        storage_key=storage_key,
        thumbnail_key=thumbnail_key,
        width=validated.width,
        height=validated.height,
        orientation_normalized=validated.orientation_normalized,
        exif_metadata=validated.exif_metadata,
        camera_metadata=validated.camera_metadata,
        analysis_report=analysis_report,
        captured_at=validated.captured_at,
        processing_status="ready",
        processing_error=None,
        metadata_json={"originalRawSize": len(raw_bytes)},
    )

    try:
        db.add(asset)
        db.flush()

        if capture_set_id is not None:
            db.add(
                CaptureSetItemModel(
                    capture_set_id=capture_set_id,
                    asset_id=asset.id,
                )
            )

        # Update project modified timestamp
        project.updated_at = now
        if not project.thumbnail_url:
            project.thumbnail_url = (
                f"/api/v1/projects/{project.id}/assets/{asset.id}/thumbnail"
            )
        db.add(project)
        db.commit()
        db.refresh(asset)
    except Exception:
        db.rollback()
        adapter.delete(storage_key)
        adapter.delete(thumbnail_key)
        raise

    return _to_asset_schema(asset)


def _get_authorized_asset(
    *,
    db: Session,
    project_id: UUID,
    asset_id: UUID,
    user_id: UUID,
) -> tuple[ProjectModel, AssetModel, str]:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=user_id
    )
    asset = db.scalar(
        select(AssetModel).where(
            AssetModel.id == asset_id,
            AssetModel.project_id == project.id,
            AssetModel.deleted_at.is_(None),
        )
    )
    if asset is None:
        raise AppError("Asset not found.", code="ASSET_NOT_FOUND", status_code=404)
    return project, asset, membership.role


@router.get(
    "/{asset_id}",
    response_model=Asset,
    summary="Fetch single asset metadata and analysis report",
)
def get_asset(
    project_id: UUID,
    asset_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Asset:
    _, asset, _ = _get_authorized_asset(
        db=db, project_id=project_id, asset_id=asset_id, user_id=current_user.id
    )
    return _to_asset_schema(asset)


@router.get(
    "/{asset_id}/file",
    summary="Stream normalized source image file from storage",
)
def get_asset_file(
    project_id: UUID,
    asset_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    _, asset, _ = _get_authorized_asset(
        db=db, project_id=project_id, asset_id=asset_id, user_id=current_user.id
    )
    adapter = get_storage_adapter()
    try:
        content = adapter.get_bytes(asset.storage_key)
    except FileNotFoundError as exc:
        raise AppError(
            "Stored asset binary not found.",
            code="STORAGE_OBJECT_MISSING",
            status_code=404,
        ) from exc

    return Response(
        content=content,
        media_type=asset.content_type,
        headers={
            "Cache-Control": "private, max-age=300",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get(
    "/{asset_id}/thumbnail",
    summary="Stream generated asset thumbnail from storage",
)
def get_asset_thumbnail(
    project_id: UUID,
    asset_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    _, asset, _ = _get_authorized_asset(
        db=db, project_id=project_id, asset_id=asset_id, user_id=current_user.id
    )
    adapter = get_storage_adapter()
    key = asset.thumbnail_key or asset.storage_key
    media_type = "image/webp" if asset.thumbnail_key else asset.content_type
    try:
        content = adapter.get_bytes(key)
    except FileNotFoundError as exc:
        raise AppError(
            "Stored thumbnail binary not found.",
            code="STORAGE_OBJECT_MISSING",
            status_code=404,
        ) from exc

    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Cache-Control": "private, max-age=300",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post(
    "/batch-delete",
    summary="Delete multiple selected assets from the project",
)
def batch_delete_assets(
    project_id: UUID,
    payload: BatchDeleteAssetsRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    if membership.role not in ("owner", "editor"):
        raise AppError(
            "You do not have permission to delete project assets.",
            code="FORBIDDEN",
            status_code=403,
        )

    assets = db.scalars(
        select(AssetModel).where(
            AssetModel.project_id == project.id,
            AssetModel.id.in_(payload.asset_ids),
            AssetModel.deleted_at.is_(None),
        )
    ).all()

    adapter = get_storage_adapter()
    deleted_count = 0
    for asset in assets:
        adapter.delete(asset.storage_key)
        if asset.thumbnail_key:
            adapter.delete(asset.thumbnail_key)
        db.delete(asset)
        deleted_count += 1

    project.updated_at = datetime.now(timezone.utc)
    db.add(project)
    db.commit()
    return {"deletedCount": deleted_count}


@router.delete(
    "/{asset_id}",
    summary="Delete an individual asset and its stored binary files",
)
def delete_asset(
    project_id: UUID,
    asset_id: UUID,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    project, asset, role = _get_authorized_asset(
        db=db, project_id=project_id, asset_id=asset_id, user_id=auth.user.id
    )
    if role not in ("owner", "editor"):
        raise AppError(
            "You do not have permission to delete project assets.",
            code="FORBIDDEN",
            status_code=403,
        )

    adapter = get_storage_adapter()
    adapter.delete(asset.storage_key)
    if asset.thumbnail_key:
        adapter.delete(asset.thumbnail_key)

    db.delete(asset)
    project.updated_at = datetime.now(timezone.utc)
    if project.thumbnail_url and str(asset_id) in project.thumbnail_url:
        project.thumbnail_url = None
    db.add(project)
    db.commit()
    return {"status": "deleted", "assetId": str(asset_id)}
