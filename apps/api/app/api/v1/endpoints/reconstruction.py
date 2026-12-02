from __future__ import annotations

import asyncio
import json
import os
import shutil
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session
from stark_shared_types import (
    CameraPoseRecord,
    CoordinateConventionSpec,
    HardwareCapabilities,
    ReconstructionJob,
    ReconstructionManifest,
    ReconstructionQualityReport,
    ReconstructionRun,
    Representation,
    ScaleMetadata,
)

from app.api.deps import AuthenticatedContext, get_current_user, require_csrf
from app.api.v1.endpoints.projects import _get_authorized_project
from app.core.errors import AppError
from app.db.models import (
    AssetModel,
    CaptureSetItemModel,
    CaptureSetModel,
    ReconstructionJobModel,
    ReconstructionRunModel,
    RepresentationModel,
    UserModel,
)
from app.db.session import get_db, get_session_factory
from app.schemas.reconstruction import (
    CreateReconstructionRequest,
    PointCloudPreviewResponse,
    ReconstructionJobDetailResponse,
    ReconstructionJobListResponse,
)
from app.services.celery_client import get_celery_client
from app.services.redis_client import get_redis_client
from app.services.storage import get_storage_adapter

router = APIRouter(tags=["reconstruction"])

CAPABILITIES_REDIS_KEY = "stark:worker:capabilities"
TERMINAL_STATES = {"completed", "failed", "canceled", "aborted"}


def _read_hardware_capabilities() -> HardwareCapabilities:
    try:
        redis_client = get_redis_client()
        cached = redis_client.get(CAPABILITIES_REDIS_KEY)
        if cached:
            return HardwareCapabilities.model_validate_json(cached)
    except Exception:
        pass

    cpu_cores = os.cpu_count() or 1
    colmap_available = shutil.which("colmap") is not None
    open3d_available = False
    open3d_version = None
    try:
        import open3d as o3d  # type: ignore[import-not-found]

        open3d_available = True
        open3d_version = getattr(o3d, "__version__", None)
    except Exception:
        pass

    notes = [
        f"API host reports {cpu_cores} CPU core(s).",
        "Worker capabilities cache not yet populated; ensure the reconstruction worker is running.",
    ]
    ai_vision_avail = False
    ai_vision_mod: str | None = None
    try:
        from app.services.ai_vision import resolve_vision_runtime

        prov, mod = resolve_vision_runtime()
        ai_vision_avail = prov != "none" and mod is not None
        ai_vision_mod = f"{prov}:{mod}" if ai_vision_avail else None
    except Exception:
        pass
    ai_recon_ep = os.getenv("AI_RECON_ENDPOINT", "").strip() or os.getenv("VGGT_ENDPOINT", "").strip()
    ai_depth_mod = os.getenv("AI_DEPTH_MODEL", "depth-anything/Depth-Anything-V2-Small-hf")
    return HardwareCapabilities(
        cpuCores=cpu_cores,
        cudaAvailable=False,
        gpuName=None,
        colmapAvailable=colmap_available,
        colmapVersion=None,
        open3dAvailable=open3d_available,
        open3dVersion=open3d_version,
        aiVisionAvailable=ai_vision_avail,
        aiVisionModel=ai_vision_mod,
        aiDepthAvailable=bool(ai_recon_ep),
        aiDepthModel=ai_depth_mod,
        supportsDenseStereo=False,
        recommendedProfile="balanced_cpu",
        hardwareNotes=notes,
    )


def _to_job_schema(model: ReconstructionJobModel) -> ReconstructionJob:
    return ReconstructionJob(
        id=model.id,
        projectId=model.project_id,
        sceneId=model.scene_id,
        captureSetId=model.capture_set_id,
        targetRepresentationKind=model.target_representation_kind,  # type: ignore[arg-type]
        profile=model.profile,  # type: ignore[arg-type]
        status=model.status,  # type: ignore[arg-type]
        stageMessage=model.stage_message,
        priority=model.priority,
        inputAssetIds=[UUID(aid) for aid in (model.input_asset_ids or [])],
        parameters=model.parameters or {},
        cancelRequested=model.cancel_requested,
        errorMessage=model.error_message,
        createdAt=model.created_at,
        updatedAt=model.updated_at,
        canceledAt=model.canceled_at,
    )


def _to_run_schema(model: ReconstructionRunModel) -> ReconstructionRun:
    return ReconstructionRun(
        id=model.id,
        jobId=model.job_id,
        attemptNumber=model.attempt_number,
        workerId=model.worker_id,
        celeryTaskId=model.celery_task_id,
        status=model.status,  # type: ignore[arg-type]
        currentStage=model.current_stage,
        progressPercent=model.progress_percent,
        stageProgress=model.stage_progress or {},
        metrics=model.metrics or {},
        qualityReport=(
            ReconstructionQualityReport.model_validate(model.quality_report)
            if model.quality_report
            else None
        ),
        manifest=(
            ReconstructionManifest.model_validate(model.manifest)
            if model.manifest
            else None
        ),
        cameraPoses=[
            CameraPoseRecord.model_validate(p) for p in (model.camera_poses or [])
        ],
        scaleMetadata=(
            ScaleMetadata.model_validate(model.scale_metadata)
            if model.scale_metadata
            else None
        ),
        logStorageKey=model.log_storage_key,
        durationSec=model.duration_sec,
        startedAt=model.started_at,
        finishedAt=model.finished_at,
        errorDetail=model.error_detail,
        createdAt=model.created_at,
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


def _build_job_detail(
    db: Session, job: ReconstructionJobModel
) -> ReconstructionJobDetailResponse:
    run = db.scalar(
        select(ReconstructionRunModel)
        .where(ReconstructionRunModel.job_id == job.id)
        .order_by(desc(ReconstructionRunModel.attempt_number))
    )
    reps: list[RepresentationModel] = []
    if run is not None:
        reps = list(
            db.scalars(
                select(RepresentationModel).where(
                    RepresentationModel.source_run_id == run.id
                )
            ).all()
        )
    return ReconstructionJobDetailResponse(
        job=_to_job_schema(job),
        latestRun=_to_run_schema(run) if run else None,
        representations=[_to_rep_schema(r) for r in reps],
    )


def _get_authorized_job(
    db: Session, project_id: UUID, job_id: UUID, user_id: UUID
) -> tuple[ReconstructionJobModel, str]:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=user_id
    )
    job = db.scalar(
        select(ReconstructionJobModel).where(
            ReconstructionJobModel.id == job_id,
            ReconstructionJobModel.project_id == project.id,
        )
    )
    if job is None:
        raise AppError(
            "Reconstruction job not found.",
            code="RECONSTRUCTION_JOB_NOT_FOUND",
            status_code=404,
        )
    return job, membership.role


@router.get(
    "/reconstruction/capabilities",
    response_model=HardwareCapabilities,
    summary="Report reconstruction worker hardware, COLMAP, and Open3D capabilities",
)
def get_reconstruction_capabilities(
    _: UserModel = Depends(get_current_user),
) -> HardwareCapabilities:
    return _read_hardware_capabilities()


@router.get(
    "/projects/{project_id}/reconstructions",
    response_model=ReconstructionJobListResponse,
    summary="List reconstruction jobs for the project",
)
def list_reconstructions(
    project_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReconstructionJobListResponse:
    project, _ = _get_authorized_project(
        db=db, project_id=project_id, user_id=current_user.id
    )
    jobs = db.scalars(
        select(ReconstructionJobModel)
        .where(ReconstructionJobModel.project_id == project.id)
        .order_by(desc(ReconstructionJobModel.created_at))
    ).all()
    items = [_build_job_detail(db, job) for job in jobs]
    return ReconstructionJobListResponse(items=items, total=len(items))


@router.post(
    "/projects/{project_id}/reconstructions",
    response_model=ReconstructionJobDetailResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Validate inputs and queue an asynchronous 3D reconstruction job",
)
def create_reconstruction_job(
    project_id: UUID,
    payload: CreateReconstructionRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> ReconstructionJobDetailResponse:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    if membership.role not in ("owner", "editor"):
        raise AppError(
            "You do not have permission to start reconstruction jobs in this project.",
            code="FORBIDDEN",
            status_code=403,
        )

    # 1. Resolve input assets from capture set or explicit assetIds
    candidate_asset_ids: list[UUID] = []
    if payload.capture_set_id is not None:
        capture_set = db.scalar(
            select(CaptureSetModel).where(
                CaptureSetModel.id == payload.capture_set_id,
                CaptureSetModel.project_id == project.id,
            )
        )
        if capture_set is None:
            raise AppError(
                "Selected capture set was not found in this project.",
                code="CAPTURE_SET_NOT_FOUND",
                status_code=404,
            )
        candidate_asset_ids = list(
            db.scalars(
                select(CaptureSetItemModel.asset_id).where(
                    CaptureSetItemModel.capture_set_id == capture_set.id
                )
            ).all()
        )
    elif payload.asset_ids:
        candidate_asset_ids = list(dict.fromkeys(payload.asset_ids))
    else:
        raise AppError(
            "Select a capture set or supply input assetIds to start reconstruction.",
            code="MISSING_CAPTURE_INPUTS",
            status_code=400,
        )

    assets = list(
        db.scalars(
            select(AssetModel).where(
                AssetModel.project_id == project.id,
                AssetModel.id.in_(candidate_asset_ids),
                AssetModel.kind == "image",
                AssetModel.processing_status == "ready",
                AssetModel.deleted_at.is_(None),
            )
        ).all()
    )

    min_required = 1 if payload.settings.engine == "ai_vision_depth" else (2 if payload.settings.engine == "vggt" else 3)
    if len(assets) < min_required:
        raise AppError(
            f"At least {min_required} ready photograph(s) are required for {payload.settings.engine}; found {len(assets)}.",
            code="INSUFFICIENT_IMAGES",
            status_code=400,
            details={"readyImageCount": len(assets), "minimumRequired": min_required},
        )

    # 2. Verify physical objects exist in storage
    storage = get_storage_adapter()
    for asset in assets:
        if not storage.exists(asset.storage_key):
            raise AppError(
                f"Source file for '{asset.filename}' is missing from storage.",
                code="SOURCE_FILE_MISSING",
                status_code=422,
            )

    # 3. Check hardware profile requirement
    caps = _read_hardware_capabilities()
    if payload.settings.require_dense_cuda and not caps.supports_dense_stereo:
        raise AppError(
            "The selected profile requires CUDA dense stereo reconstruction, but no CUDA-enabled COLMAP worker is available.",
            code="CUDA_REQUIRED_UNAVAILABLE",
            status_code=422,
        )

    # 3b. Guard against duplicate active reconstruction submission on identical inputs
    existing_active = list(
        db.scalars(
            select(ReconstructionJobModel).where(
                ReconstructionJobModel.project_id == project.id,
                ReconstructionJobModel.status.notin_(list(TERMINAL_STATES)),
            )
        ).all()
    )
    target_ids = [str(a.id) for a in assets]
    for active in existing_active:
        if (
            active.capture_set_id == payload.capture_set_id
            and list(active.input_asset_ids or []) == target_ids
            and (active.parameters or {}).get("engine") == payload.settings.engine
            and active.profile == payload.settings.profile
        ):
            raise AppError(
                "An identical reconstruction job is already queued or running for these captures.",
                code="DUPLICATE_RECONSTRUCTION_JOB",
                status_code=409,
                details={"existingJobId": str(active.id), "status": active.status},
            )

    # 4. Create job + initial run records
    job = ReconstructionJobModel(
        project_id=project.id,
        scene_id=project.active_scene_id,
        capture_set_id=payload.capture_set_id,
        target_representation_kind="point_cloud",
        profile=payload.settings.profile,
        status="queued",
        stage_message="Queued for reconstruction worker",
        input_asset_ids=[str(a.id) for a in assets],
        parameters=payload.settings.model_dump(mode="json", by_alias=True),
        cancel_requested=False,
    )
    db.add(job)
    db.flush()

    run = ReconstructionRunModel(
        job_id=job.id,
        attempt_number=1,
        status="queued",
        current_stage="queued",
        progress_percent=0.0,
        stage_progress={
            "queued": {
                "progress": 0.0,
                "message": "Queued for worker execution",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        },
    )
    db.add(run)
    db.commit()
    db.refresh(job)
    db.refresh(run)

    # 5. Enqueue Celery task on isolated reconstruction queue
    celery_client = get_celery_client()
    async_result = celery_client.send_task(
        "reconstruction.run_job",
        args=[str(job.id), str(run.id)],
        queue="reconstruction",
    )
    run.celery_task_id = async_result.id
    db.add(run)
    db.commit()

    return _build_job_detail(db, job)


@router.get(
    "/projects/{project_id}/reconstructions/benchmark",
    summary="Compare completed reconstruction runs (e.g. COLMAP vs VGGT) for benchmarking",
)
def benchmark_project_reconstructions(
    project_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _get_authorized_project(db=db, project_id=project_id, user_id=current_user.id)
    jobs = list(
        db.scalars(
            select(ReconstructionJobModel)
            .where(ReconstructionJobModel.project_id == project_id)
            .order_by(desc(ReconstructionJobModel.created_at))
        ).all()
    )
    entries: list[dict[str, Any]] = []
    for j in jobs:
        run = db.scalar(
            select(ReconstructionRunModel)
            .where(ReconstructionRunModel.job_id == j.id)
            .order_by(desc(ReconstructionRunModel.attempt_number))
        )
        if run is None or not run.quality_report:
            continue
        qr = run.quality_report
        params = j.parameters or {}
        entries.append(
            {
                "jobId": str(j.id),
                "runId": str(run.id),
                "engine": params.get("engine", "colmap"),
                "profile": j.profile,
                "status": j.status,
                "durationSec": qr.get("processingDurationSec"),
                "registeredImages": qr.get("registeredImageCount"),
                "validImages": qr.get("validImageCount"),
                "cameraCoverage": qr.get("cameraRegistrationCoverage"),
                "sparsePoints": qr.get("sparsePointCount"),
                "densePoints": qr.get("densePointCount"),
                "processedPoints": qr.get("postProcessedPointCount"),
                "meshTriangles": qr.get("meshTriangleCount"),
                "scaleStatus": qr.get("scaleStatus"),
                "colmapVersion": qr.get("colmapVersion"),
                "createdAt": j.created_at.isoformat(),
            }
        )
    return {
        "projectId": str(project_id),
        "totalBenchmarkedRuns": len(entries),
        "runs": entries,
    }


@router.get(
    "/projects/{project_id}/reconstructions/{job_id}",
    response_model=ReconstructionJobDetailResponse,
    summary="Fetch reconstruction job status, run metrics, poses, and manifest",
)
def get_reconstruction_job(
    project_id: UUID,
    job_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReconstructionJobDetailResponse:
    job, _ = _get_authorized_job(db, project_id, job_id, current_user.id)
    return _build_job_detail(db, job)


@router.post(
    "/projects/{project_id}/reconstructions/{job_id}/cancel",
    response_model=ReconstructionJobDetailResponse,
    summary="Request cancellation of a queued or running reconstruction job",
)
def cancel_reconstruction_job(
    project_id: UUID,
    job_id: UUID,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> ReconstructionJobDetailResponse:
    job, role = _get_authorized_job(db, project_id, job_id, auth.user.id)
    if role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    if job.status in TERMINAL_STATES:
        return _build_job_detail(db, job)

    now = datetime.now(timezone.utc)
    job.cancel_requested = True
    job.updated_at = now

    run = db.scalar(
        select(ReconstructionRunModel)
        .where(ReconstructionRunModel.job_id == job.id)
        .order_by(desc(ReconstructionRunModel.attempt_number))
    )

    if job.status == "queued":
        job.status = "canceled"
        job.stage_message = "Canceled before worker pickup"
        job.canceled_at = now
        if run is not None:
            run.status = "canceled"
            run.current_stage = "canceled"
            run.finished_at = now
            if run.celery_task_id:
                try:
                    get_celery_client().control.revoke(run.celery_task_id, terminate=False)
                except Exception:
                    pass
            db.add(run)
    else:
        job.stage_message = "Cancellation requested; halting at safe checkpoint"

    db.add(job)
    db.commit()
    db.refresh(job)

    try:
        get_redis_client().publish(
            f"stark:reconstruction:job:{job.id}",
            json.dumps(
                {
                    "jobId": str(job.id),
                    "runId": str(run.id) if run else None,
                    "status": job.status,
                    "stage": job.status,
                    "progressPercent": run.progress_percent if run else 0.0,
                    "message": job.stage_message,
                    "timestamp": now.isoformat(),
                }
            ),
        )
    except Exception:
        pass

    return _build_job_detail(db, job)


@router.post(
    "/projects/{project_id}/reconstructions/{job_id}/retry",
    response_model=ReconstructionJobDetailResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Retry a failed, canceled, or aborted reconstruction job using preserved source inputs",
)
def retry_reconstruction_job(
    project_id: UUID,
    job_id: UUID,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> ReconstructionJobDetailResponse:
    job, role = _get_authorized_job(db, project_id, job_id, auth.user.id)
    if role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    if job.status not in {"failed", "canceled", "aborted"}:
        raise AppError(
            f"Only failed, canceled, or aborted jobs can be retried (current status: '{job.status}').",
            code="JOB_NOT_RETRYABLE",
            status_code=409,
        )

    max_attempt = db.scalar(
        select(func.max(ReconstructionRunModel.attempt_number)).where(
            ReconstructionRunModel.job_id == job.id
        )
    )
    next_attempt = int(max_attempt or 0) + 1
    now = datetime.now(timezone.utc)

    job.status = "queued"
    job.cancel_requested = False
    job.error_message = None
    job.canceled_at = None
    job.stage_message = f"Retry #{next_attempt} queued for reconstruction worker"
    job.updated_at = now
    db.add(job)

    run = ReconstructionRunModel(
        job_id=job.id,
        attempt_number=next_attempt,
        status="queued",
        current_stage="queued",
        progress_percent=0.0,
        stage_progress={
            "queued": {
                "progress": 0.0,
                "message": f"Retry #{next_attempt} queued for worker execution",
                "timestamp": now.isoformat(),
            }
        },
    )
    db.add(run)
    db.commit()
    db.refresh(job)
    db.refresh(run)

    celery_client = get_celery_client()
    async_result = celery_client.send_task(
        "reconstruction.run_job",
        args=[str(job.id), str(run.id)],
        queue="reconstruction",
    )
    run.celery_task_id = async_result.id
    db.add(run)
    db.commit()

    return _build_job_detail(db, job)


@router.get(
    "/projects/{project_id}/reconstructions/{job_id}/events",
    summary="Stream real-time reconstruction progress updates via Server-Sent Events (SSE)",
)
async def stream_reconstruction_events(
    project_id: UUID,
    job_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    job, _ = _get_authorized_job(db, project_id, job_id, current_user.id)
    initial_detail = _build_job_detail(db, job)

    async def event_generator():
        initial_payload = {
            "jobId": str(job.id),
            "runId": str(initial_detail.latest_run.id) if initial_detail.latest_run else None,
            "status": job.status,
            "stage": initial_detail.latest_run.current_stage if initial_detail.latest_run else job.status,
            "progressPercent": initial_detail.latest_run.progress_percent if initial_detail.latest_run else 0.0,
            "message": job.stage_message or job.status,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        yield f"data: {json.dumps(initial_payload)}\n\n"

        if job.status in TERMINAL_STATES:
            return

        pubsub = None
        try:
            redis_client = get_redis_client()
            pubsub = redis_client.pubsub()
            pubsub.subscribe(f"stark:reconstruction:job:{job.id}")
        except Exception:
            pubsub = None

        last_status = job.status
        last_progress = initial_payload["progressPercent"]
        session_factory = get_session_factory()

        try:
            for _ in range(900):  # up to ~15 min max stream lifetime
                if pubsub is not None:
                    msg = await asyncio.to_thread(
                        pubsub.get_message, ignore_subscribe_messages=True, timeout=1.0
                    )
                    if msg and msg.get("type") == "message":
                        raw = msg.get("data")
                        if isinstance(raw, bytes):
                            raw = raw.decode("utf-8")
                        yield f"data: {raw}\n\n"
                        try:
                            parsed = json.loads(raw)
                            last_status = parsed.get("status", last_status)
                            last_progress = parsed.get("progressPercent", last_progress)
                            if last_status in TERMINAL_STATES:
                                return
                        except Exception:
                            pass
                        continue
                else:
                    await asyncio.sleep(1.0)

                # DB fallback check so client never misses completion
                with session_factory() as check_db:
                    current_job = check_db.scalar(
                        select(ReconstructionJobModel).where(ReconstructionJobModel.id == job_id)
                    )
                    current_run = check_db.scalar(
                        select(ReconstructionRunModel)
                        .where(ReconstructionRunModel.job_id == job_id)
                        .order_by(desc(ReconstructionRunModel.attempt_number))
                    )
                    if current_job is None:
                        return
                    prog = current_run.progress_percent if current_run else 0.0
                    if current_job.status != last_status or prog != last_progress:
                        last_status = current_job.status
                        last_progress = prog
                        payload = {
                            "jobId": str(current_job.id),
                            "runId": str(current_run.id) if current_run else None,
                            "status": current_job.status,
                            "stage": current_run.current_stage if current_run else current_job.status,
                            "progressPercent": prog,
                            "message": current_job.stage_message or current_job.status,
                            "timestamp": datetime.now(timezone.utc).isoformat(),
                        }
                        yield f"data: {json.dumps(payload)}\n\n"
                    if current_job.status in TERMINAL_STATES:
                        return
        finally:
            if pubsub is not None:
                try:
                    pubsub.close()
                except Exception:
                    pass

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get(
    "/projects/{project_id}/reconstructions/{job_id}/logs",
    summary="Fetch COLMAP/Open3D execution log for a reconstruction run",
)
def get_reconstruction_logs(
    project_id: UUID,
    job_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    job, _ = _get_authorized_job(db, project_id, job_id, current_user.id)
    run = db.scalar(
        select(ReconstructionRunModel)
        .where(ReconstructionRunModel.job_id == job.id)
        .order_by(desc(ReconstructionRunModel.attempt_number))
    )
    if run is None or not run.log_storage_key:
        return {"logText": job.stage_message or "Logs are not available yet."}

    storage = get_storage_adapter()
    try:
        text = storage.get_bytes(run.log_storage_key).decode("utf-8", errors="replace")
        return {"logText": text}
    except FileNotFoundError:
        return {"logText": "Log file not found in storage."}


@router.get(
    "/projects/{project_id}/reconstructions/{job_id}/artifacts/{artifact_name}",
    summary="Download generated PLY, mesh, camera, manifest, or quality report artifact",
)
def download_reconstruction_artifact(
    project_id: UUID,
    job_id: UUID,
    artifact_name: Literal[
        "sparse_ply",
        "raw_point_cloud",
        "processed_point_cloud",
        "mesh_ply",
        "mesh_glb",
        "spatial_graph",
        "gaussian_splat",
        "cameras",
        "quality_report",
        "manifest",
        "log",
    ],
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    job, _ = _get_authorized_job(db, project_id, job_id, current_user.id)
    run = db.scalar(
        select(ReconstructionRunModel)
        .where(ReconstructionRunModel.job_id == job.id)
        .order_by(desc(ReconstructionRunModel.attempt_number))
    )
    if run is None or not run.manifest:
        raise AppError("Reconstruction manifest not yet available.", code="ARTIFACT_NOT_READY", status_code=404)

    artifacts = (run.manifest or {}).get("artifacts") or {}
    key_map = {
        "sparse_ply": ("sparsePlyKey", "application/octet-stream", "sparse.ply"),
        "raw_point_cloud": ("rawPointCloudPlyKey", "application/octet-stream", "raw_point_cloud.ply"),
        "processed_point_cloud": ("processedPointCloudPlyKey", "application/octet-stream", "processed_point_cloud.ply"),
        "mesh_ply": ("meshPlyKey", "application/octet-stream", "mesh.ply"),
        "mesh_glb": ("meshGlbKey", "model/gltf-binary", "mesh.glb"),
        "spatial_graph": ("spatialGraphJsonKey", "application/json", "spatial_graph.json"),
        "gaussian_splat": ("gaussianSplatPlyKey", "application/octet-stream", "gaussian_splat.ply"),
        "cameras": ("camerasJsonKey", "application/json", "cameras.json"),
        "quality_report": ("qualityReportJsonKey", "application/json", "quality_report.json"),
        "manifest": ("manifestJsonKey", "application/json", "manifest.json"),
        "log": ("logTextKey", "text/plain", "reconstruction.log"),
    }
    field_key, media_type, download_name = key_map[artifact_name]
    storage_key = artifacts.get(field_key)
    if not storage_key:
        raise AppError(f"Artifact '{artifact_name}' was not produced for this run.", code="ARTIFACT_NOT_FOUND", status_code=404)

    storage = get_storage_adapter()
    data = storage.get_bytes(storage_key)
    return Response(
        content=data,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{download_name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


def _parse_ply_preview(raw_ply_bytes: bytes, max_points: int = 12000) -> tuple[int, list[list[float]], list[list[int]]]:
    """Parse ASCII or binary little-endian PLY vertices and RGB colors for viewport preview."""
    header_end = raw_ply_bytes.find(b"end_header\n")
    if header_end == -1:
        header_end = raw_ply_bytes.find(b"end_header\r\n")
        sep_len = len(b"end_header\r\n")
    else:
        sep_len = len(b"end_header\n")
    if header_end == -1:
        return 0, [], []

    header_lines = raw_ply_bytes[:header_end].decode("ascii", errors="ignore").splitlines()
    body = raw_ply_bytes[header_end + sep_len :]

    fmt = "ascii"
    vertex_count = 0
    props: list[tuple[str, str]] = []
    in_vertex = False

    for line in header_lines:
        parts = line.strip().split()
        if not parts:
            continue
        if parts[0] == "format":
            fmt = parts[1]
        elif parts[0] == "element":
            in_vertex = parts[1] == "vertex"
            if in_vertex:
                vertex_count = int(parts[2])
        elif parts[0] == "property" and in_vertex and len(parts) >= 3:
            props.append((parts[1], parts[2]))

    if vertex_count == 0 or not props:
        return 0, [], []

    prop_names = [name for _, name in props]
    try:
        ix, iy, iz = prop_names.index("x"), prop_names.index("y"), prop_names.index("z")
    except ValueError:
        return 0, [], []

    ir = prop_names.index("red") if "red" in prop_names else -1
    ig = prop_names.index("green") if "green" in prop_names else -1
    ib = prop_names.index("blue") if "blue" in prop_names else -1

    step = max(1, vertex_count // max_points)
    points: list[list[float]] = []
    colors: list[list[int]] = []

    if fmt == "ascii":
        text_lines = body.decode("ascii", errors="ignore").splitlines()
        for idx in range(0, min(vertex_count, len(text_lines)), step):
            vals = text_lines[idx].split()
            if len(vals) < len(props):
                continue
            points.append([float(vals[ix]), float(vals[iy]), float(vals[iz])])
            if ir >= 0 and ig >= 0 and ib >= 0:
                colors.append([int(float(vals[ir])), int(float(vals[ig])), int(float(vals[ib]))])
            else:
                colors.append([56, 189, 248])
    elif fmt == "binary_little_endian":
        import struct

        type_map = {
            "float": ("f", 4),
            "float32": ("f", 4),
            "double": ("d", 8),
            "float64": ("d", 8),
            "uchar": ("B", 1),
            "uint8": ("B", 1),
            "char": ("b", 1),
            "int8": ("b", 1),
            "ushort": ("H", 2),
            "uint16": ("H", 2),
            "short": ("h", 2),
            "int16": ("h", 2),
            "uint": ("I", 4),
            "uint32": ("I", 4),
            "int": ("i", 4),
            "int32": ("i", 4),
        }
        struct_fmt = "<" + "".join(type_map.get(ptype, ("f", 4))[0] for ptype, _ in props)
        stride = struct.calcsize(struct_fmt)
        for idx in range(0, vertex_count, step):
            offset = idx * stride
            if offset + stride > len(body):
                break
            row = struct.unpack_from(struct_fmt, body, offset)
            points.append([float(row[ix]), float(row[iy]), float(row[iz])])
            if ir >= 0 and ig >= 0 and ib >= 0:
                colors.append([int(row[ir]), int(row[ig]), int(row[ib])])
            else:
                colors.append([56, 189, 248])

    return vertex_count, points, colors


@router.get(
    "/projects/{project_id}/reconstructions/{job_id}/preview-points",
    response_model=PointCloudPreviewResponse,
    summary="Return sampled 3D vertices and colors from the reconstructed PLY for viewport inspection",
)
def get_reconstruction_preview_points(
    project_id: UUID,
    job_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PointCloudPreviewResponse:
    job, _ = _get_authorized_job(db, project_id, job_id, current_user.id)
    run = db.scalar(
        select(ReconstructionRunModel)
        .where(ReconstructionRunModel.job_id == job.id)
        .order_by(desc(ReconstructionRunModel.attempt_number))
    )
    if run is None or not run.manifest:
        raise AppError("Reconstruction output not yet ready.", code="ARTIFACT_NOT_READY", status_code=404)

    artifacts = (run.manifest or {}).get("artifacts") or {}
    key = artifacts.get("processedPointCloudPlyKey") or artifacts.get("rawPointCloudPlyKey")
    if not key:
        raise AppError("No PLY point cloud found in manifest.", code="ARTIFACT_NOT_FOUND", status_code=404)

    raw_bytes = get_storage_adapter().get_bytes(key)
    total_pts, points, colors = _parse_ply_preview(raw_bytes)
    return PointCloudPreviewResponse(
        totalPoints=total_pts,
        sampledPoints=len(points),
        points=points,
        colors=colors,
    )
