from __future__ import annotations

import shutil
import subprocess
from datetime import datetime, timezone

from fastapi import APIRouter, Response, status
from sqlalchemy import desc, func, select
from stark_shared_types import (
    DependencyHealth,
    HardwareCapabilities,
    HealthResponse,
    QueueErrorSummary,
    QueueTelemetry,
)

from app.core.config import get_settings
from app.core.logging import redact_secrets
from app.db.models import ReconstructionJobModel
from app.db.session import check_database_health, get_session_factory
from app.services.celery_client import check_worker_health
from app.services.redis_client import check_redis_health, get_redis_client
from app.services.storage import check_storage_health

router = APIRouter(tags=["health"])

CAPABILITIES_REDIS_KEY = "stark:worker:capabilities"


def _read_cached_worker_capabilities(redis_ok: bool) -> HardwareCapabilities | None:
    if not redis_ok:
        return None
    try:
        cached = get_redis_client().get(CAPABILITIES_REDIS_KEY)
        if cached:
            return HardwareCapabilities.model_validate_json(cached)
    except Exception:
        return None
    return None


def _probe_extended_services(
    *,
    redis_ok: bool = False,
    worker_state: str = "degraded",
) -> dict[str, DependencyHealth]:
    """Probe AI provider, reconstruction engines, and optional GPU availability."""
    settings = get_settings()

    # AI Provider status
    if not settings.AI_ENABLED or settings.AI_PROVIDER == "disabled":
        ai_health = DependencyHealth(
            name="aiProvider",
            status="unconfigured",
            detail="AI assistant disabled via configuration.",
        )
    else:
        has_external = bool(
            settings.AI_API_KEY
            or settings.OPENAI_API_KEY
            or settings.GROQ_API_KEY
            or settings.ANTHROPIC_API_KEY
            or settings.GEMINI_API_KEY
        )
        mode_note = (
            f"Provider mode '{settings.AI_PROVIDER}' active with configured external credentials."
            if has_external
            else f"Deterministic built-in planner ready (provider='{settings.AI_PROVIDER}'; no external API key required for offline mode)."
        )
        ai_health = DependencyHealth(
            name="aiProvider",
            status="healthy" if has_external else "unconfigured",
            detail=mode_note,
        )

    # Reconstruction engine & GPU capability probe:
    # Prefer worker-published telemetry from Redis (`stark:worker:capabilities`) because
    # COLMAP and GPU runtimes live on `stark_worker`, not inside the API container.
    worker_caps = _read_cached_worker_capabilities(redis_ok)
    if worker_caps is not None:
        colmap_ok = bool(worker_caps.colmap_available)
        o3d_ok = bool(worker_caps.open3d_available)
        version_parts: list[str] = []
        if worker_caps.colmap_version:
            version_parts.append(f"COLMAP {worker_caps.colmap_version}")
        elif colmap_ok:
            version_parts.append("COLMAP")
        if worker_caps.open3d_version:
            version_parts.append(f"Open3D {worker_caps.open3d_version}")
        elif o3d_ok:
            version_parts.append("Open3D")
        stack_desc = " and ".join(version_parts) if version_parts else "None"

        if colmap_ok and o3d_ok:
            if worker_state == "healthy":
                recon_health = DependencyHealth(
                    name="reconstructionEngine",
                    status="healthy",
                    detail=f"Worker runtime ready ({stack_desc}).",
                )
            else:
                recon_health = DependencyHealth(
                    name="reconstructionEngine",
                    status="degraded",
                    detail=f"Worker engines cached ({stack_desc}), but worker heartbeat is {worker_state}.",
                )
        elif o3d_ok or colmap_ok:
            recon_health = DependencyHealth(
                name="reconstructionEngine",
                status="degraded",
                detail=f"Partial worker stack available (colmap={colmap_ok}, open3d={o3d_ok}).",
            )
        else:
            recon_health = DependencyHealth(
                name="reconstructionEngine",
                status="unhealthy",
                detail="Neither COLMAP nor Open3D detected on worker.",
            )

        if worker_caps.cuda_available:
            gpu_health = DependencyHealth(
                name="gpuWorker",
                status="healthy" if worker_state == "healthy" else "degraded",
                detail=f"Worker GPU detected: {worker_caps.gpu_name or 'CUDA GPU'}",
            )
        else:
            gpu_health = DependencyHealth(
                name="gpuWorker",
                status="unconfigured",
                detail="CPU worker mode active (no CUDA GPU configured on worker).",
            )
    else:
        colmap_ok = shutil.which("colmap") is not None
        try:
            import open3d as o3d  # noqa: F401

            o3d_ok = True
        except Exception:
            o3d_ok = False

        if colmap_ok and o3d_ok:
            recon_health = DependencyHealth(
                name="reconstructionEngine",
                status="healthy",
                detail="COLMAP CLI and Open3D geometry kernel available.",
            )
        elif o3d_ok or colmap_ok:
            recon_health = DependencyHealth(
                name="reconstructionEngine",
                status="degraded",
                detail=(
                    f"Partial local stack available (colmap={colmap_ok}, open3d={o3d_ok}); "
                    "worker capabilities not cached."
                ),
            )
        else:
            recon_health = DependencyHealth(
                name="reconstructionEngine",
                status="unhealthy",
                detail="Neither COLMAP nor Open3D detected in API container or worker cache.",
            )

        nvidia_smi = shutil.which("nvidia-smi")
        gpu_health = DependencyHealth(
            name="gpuWorker",
            status="unconfigured",
            detail="CPU worker mode active (no CUDA GPU configured).",
        )
        if nvidia_smi:
            try:
                proc = subprocess.run(
                    [nvidia_smi, "--query-gpu=name", "--format=csv,noheader"],
                    capture_output=True,
                    text=True,
                    timeout=2,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    gpu_health = DependencyHealth(
                        name="gpuWorker",
                        status="healthy",
                        detail=f"GPU detected: {proc.stdout.strip().splitlines()[0].strip()}",
                    )
            except Exception:
                pass

    return {
        "aiProvider": ai_health,
        "reconstructionEngine": recon_health,
        "gpuWorker": gpu_health,
    }


def _collect_queue_telemetry() -> QueueTelemetry:
    """Summarize reconstruction queue state without exposing private project names or file paths."""
    session_factory = get_session_factory()
    with session_factory() as db:
        queued_count = int(
            db.scalar(
                select(func.count(ReconstructionJobModel.id)).where(
                    ReconstructionJobModel.status == "queued"
                )
            )
            or 0
        )
        running_count = int(
            db.scalar(
                select(func.count(ReconstructionJobModel.id)).where(
                    ReconstructionJobModel.status.not_in(
                        ["queued", "completed", "failed", "canceled", "aborted"]
                    )
                )
            )
            or 0
        )
        failed_count = int(
            db.scalar(
                select(func.count(ReconstructionJobModel.id)).where(
                    ReconstructionJobModel.status == "failed"
                )
            )
            or 0
        )
        recent_rows = list(
            db.scalars(
                select(ReconstructionJobModel)
                .where(ReconstructionJobModel.status == "failed")
                .order_by(desc(ReconstructionJobModel.updated_at))
                .limit(5)
            ).all()
        )
        errors = [
            QueueErrorSummary(
                jobId=str(row.id)[:8],
                status=row.status,
                summary=redact_secrets((row.error_message or row.stage_message or "Job failed")[:140]),
                updatedAt=row.updated_at,
            )
            for row in recent_rows
        ]
        return QueueTelemetry(
            queuedCount=queued_count,
            runningCount=running_count,
            failedCount=failed_count,
            recentErrors=errors,
        )


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Verify API health, dependency telemetry, and background queue state",
)
def get_health(response: Response) -> HealthResponse:
    settings = get_settings()

    pg_ok, pg_ms, pg_detail = check_database_health()
    redis_ok, redis_ms, redis_detail = check_redis_health()
    storage_ok, storage_ms, storage_detail = check_storage_health()
    worker_state, worker_ms, worker_detail = check_worker_health()

    dependencies = {
        "postgres": DependencyHealth(
            name="postgres",
            status="healthy" if pg_ok else "unhealthy",
            latencyMs=pg_ms,
            detail=pg_detail,
        ),
        "redis": DependencyHealth(
            name="redis",
            status="healthy" if redis_ok else "unhealthy",
            latencyMs=redis_ms,
            detail=redis_detail,
        ),
        "storage": DependencyHealth(
            name="storage",
            status="healthy" if storage_ok else "unhealthy",
            latencyMs=storage_ms,
            detail=storage_detail,
        ),
        "worker": DependencyHealth(
            name="worker",
            status=worker_state,  # type: ignore[arg-type]
            latencyMs=worker_ms,
            detail=worker_detail,
        ),
    }

    services = _probe_extended_services(redis_ok=redis_ok, worker_state=worker_state)
    queue_telemetry: QueueTelemetry | None = None
    if pg_ok:
        try:
            queue_telemetry = _collect_queue_telemetry()
        except Exception:
            queue_telemetry = None

    core_ok = pg_ok and redis_ok and storage_ok
    if not core_ok:
        overall_status = "unhealthy"
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    elif worker_state != "healthy":
        overall_status = "degraded"
        response.status_code = status.HTTP_200_OK
    else:
        overall_status = "healthy"
        response.status_code = status.HTTP_200_OK

    return HealthResponse(
        status=overall_status,
        service=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.ENVIRONMENT,
        timestamp=datetime.now(timezone.utc),
        dependencies=dependencies,
        services=services,
        queue=queue_telemetry,
    )
