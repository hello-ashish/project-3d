from __future__ import annotations

import json
import logging
import socket
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from celery import Task
from celery.signals import worker_ready
from sqlalchemy import select
from stark_shared_types import (
    DEFAULT_COORDINATE_CONVENTION,
    ReconstructionArtifacts,
    ReconstructionManifest,
    ReconstructionSettings,
    Transform3D,
)
from stark_worker_reconstruction import (
    AIVisionDepthEngine,
    ColmapOpen3DEngine,
    InputImageSpec,
    ReconstructionCanceledError,
    ReconstructionContext,
    ReconstructionError,
    VGGTOpen3DEngine,
    detect_hardware_capabilities,
)

from .celery_app import celery_app

logger = logging.getLogger(__name__)

CAPABILITIES_REDIS_KEY = "stark:worker:capabilities"


def _publish_job_event(redis_client: Any, job_id: str, payload: dict[str, Any]) -> None:
    try:
        channel = f"stark:reconstruction:job:{job_id}"
        redis_client.publish(channel, json.dumps(payload))
    except Exception as exc:
        logger.warning("Failed to publish reconstruction SSE event for job=%s: %s", job_id, exc)


def refresh_worker_capabilities() -> dict[str, Any] | None:
    """Detect and cache worker hardware/COLMAP/Open3D capabilities in Redis."""
    try:
        from app.services.redis_client import get_redis_client

        caps = detect_hardware_capabilities()
        redis_client = get_redis_client()
        redis_client.set(
            CAPABILITIES_REDIS_KEY,
            caps.model_dump_json(by_alias=True),
            ex=86400,
        )
        logger.info(
            "Published worker reconstruction capabilities (colmap=%s, open3d=%s, cuda=%s)",
            caps.colmap_version,
            caps.open3d_version,
            caps.cuda_available,
        )
        return caps.model_dump(by_alias=True)
    except Exception as exc:
        logger.warning("Unable to publish worker capabilities: %s", exc)
        return None


@worker_ready.connect
def publish_worker_capabilities(**_: Any) -> None:
    """Cache worker hardware/COLMAP/Open3D capabilities in Redis when worker boots."""
    refresh_worker_capabilities()


@celery_app.task(name="reconstruction.run_job", bind=True)
def run_reconstruction_job(self: Task, job_id_str: str, run_id_str: str) -> dict[str, Any]:
    """Execute COLMAP + Open3D reconstruction pipeline asynchronously in worker."""
    from app.db.models import (
        AssetModel,
        ProjectModel,
        ReconstructionJobModel,
        ReconstructionRunModel,
        RepresentationModel,
        SceneModel,
        SceneNodeModel,
    )
    from app.db.session import get_session_factory
    from app.services.redis_client import get_redis_client
    from app.services.storage import get_storage_adapter

    job_id = uuid.UUID(job_id_str)
    run_id = uuid.UUID(run_id_str)
    session_factory = get_session_factory()
    storage = get_storage_adapter()
    redis_client = get_redis_client()
    refresh_worker_capabilities()
    worker_id = f"{socket.gethostname()}:{self.request.id or 'local'}"

    def update_state(stage: str, progress: float, message: str) -> None:
        now = datetime.now(timezone.utc)
        with session_factory() as db:
            job = db.scalar(select(ReconstructionJobModel).where(ReconstructionJobModel.id == job_id))
            run = db.scalar(select(ReconstructionRunModel).where(ReconstructionRunModel.id == run_id))
            if job is not None:
                job.status = stage
                job.stage_message = message
                job.updated_at = now
                db.add(job)
            if run is not None:
                run.status = stage
                run.current_stage = stage
                run.progress_percent = progress
                stage_prog = dict(run.stage_progress or {})
                stage_prog[stage] = {"progress": progress, "message": message, "timestamp": now.isoformat()}
                run.stage_progress = stage_prog
                db.add(run)
            db.commit()

        _publish_job_event(
            redis_client,
            job_id_str,
            {
                "jobId": job_id_str,
                "runId": run_id_str,
                "status": stage,
                "stage": stage,
                "progressPercent": progress,
                "message": message,
                "timestamp": now.isoformat(),
            },
        )

    def should_cancel() -> bool:
        with session_factory() as db:
            job = db.scalar(select(ReconstructionJobModel).where(ReconstructionJobModel.id == job_id))
            if job is None:
                return True
            return bool(job.cancel_requested or job.status == "canceled")

    # Initialize run metadata & verify not pre-canceled
    with session_factory() as db:
        job = db.scalar(select(ReconstructionJobModel).where(ReconstructionJobModel.id == job_id))
        run = db.scalar(select(ReconstructionRunModel).where(ReconstructionRunModel.id == run_id))
        if job is None or run is None:
            logger.error("Reconstruction job=%s or run=%s not found in DB", job_id, run_id)
            return {"status": "missing"}

        if job.cancel_requested or job.status == "canceled":
            now = datetime.now(timezone.utc)
            job.status = "canceled"
            job.canceled_at = job.canceled_at or now
            run.status = "canceled"
            run.current_stage = "canceled"
            run.finished_at = now
            db.add(job)
            db.add(run)
            db.commit()
            _publish_job_event(
                redis_client,
                job_id_str,
                {"jobId": job_id_str, "runId": run_id_str, "status": "canceled", "progressPercent": 0.0, "message": "Canceled before execution."},
            )
            return {"status": "canceled"}

        run.worker_id = worker_id
        run.celery_task_id = self.request.id
        run.started_at = datetime.now(timezone.utc)
        db.add(run)

        input_uuids = [uuid.UUID(aid) for aid in (job.input_asset_ids or [])]
        asset_rows = db.scalars(
            select(AssetModel).where(
                AssetModel.project_id == job.project_id,
                AssetModel.id.in_(input_uuids),
                AssetModel.deleted_at.is_(None),
            )
        ).all()

        inputs = [
            InputImageSpec(
                asset_id=a.id,
                filename=a.filename,
                storage_key=a.storage_key,
                mime_type=a.content_type,
                width=a.width,
                height=a.height,
            )
            for a in asset_rows
        ]
        settings = ReconstructionSettings.model_validate(job.parameters or {})
        project_id = job.project_id
        scene_id = job.scene_id
        capture_set_id = job.capture_set_id
        project_category = "general"
        proj_row = db.scalar(select(ProjectModel).where(ProjectModel.id == project_id))
        if proj_row is not None and proj_row.category:
            project_category = proj_row.category
        db.commit()

    # Refresh worker capabilities cache cleanly
    publish_worker_capabilities()

    artifact_prefix = f"projects/{project_id}/reconstructions/{job_id}/{run_id}"
    log_storage_key = f"{artifact_prefix}/reconstruction.log"

    with tempfile.TemporaryDirectory(prefix=f"stark_recon_{job_id}_") as tmp_dir:
        ctx = ReconstructionContext(
            job_id=job_id,
            run_id=run_id,
            project_id=project_id,
            capture_set_id=capture_set_id,
            workspace_dir=Path(tmp_dir),
            storage=storage,
            inputs=inputs,
            settings=settings,
            on_stage=update_state,
            should_cancel=should_cancel,
        )

        # Stage 1: Vision AI Image Pre-Analysis (when enabled or using ai_vision_depth)
        engine_kind = getattr(settings, "engine", "colmap")
        ai_report = None
        if getattr(settings, "ai_analyze_first", True) or engine_kind == "ai_vision_depth":
            try:
                from app.services.ai_vision import analyze_capture_images_with_ai

                update_state("ai_analysis", 8.0, "AI inspecting images for objects, viewpoints & consistency...")
                raw_images = [
                    (item.asset_id, item.filename, storage.get_bytes(item.storage_key))
                    for item in inputs
                ]

                def _on_ai_progress(idx: int, total: int, msg: str) -> None:
                    pct = 8.0 + (idx / max(1, total)) * 12.0
                    update_state("ai_analysis", round(pct, 1), msg)

                ai_report = analyze_capture_images_with_ai(
                    images=raw_images,
                    project_category=project_category,
                    on_progress=_on_ai_progress,
                    unload_after=(engine_kind == "ai_vision_depth"),
                )
                ctx.extra["aiAnalysisReport"] = ai_report
                ctx.log(
                    f"[AI-VISION] {ai_report.provider}/{ai_report.model}: "
                    f"consistency={ai_report.geometric_consistency}, "
                    f"selected={len(ai_report.recommended_asset_ids)}/{len(inputs)} views, "
                    f"objects={ai_report.detected_objects}"
                )
            except Exception as exc:
                ctx.log(f"[AI-VISION] Pre-analysis skipped with warning: {exc}")

        if engine_kind == "ai_vision_depth":
            engine = AIVisionDepthEngine()
        elif engine_kind == "vggt":
            engine = VGGTOpen3DEngine()
        else:
            engine = ColmapOpen3DEngine()
        try:
            outputs = engine.execute(ctx)
            if outputs.quality_report is not None and ai_report is not None and outputs.quality_report.ai_analysis is None:
                outputs.quality_report.ai_analysis = ai_report

            has_valid_pcd = bool(
                outputs.post_processed_point_count > 0
                and outputs.processed_point_cloud_ply_path is not None
                and outputs.processed_point_cloud_ply_path.is_file()
                and outputs.processed_point_cloud_ply_path.stat().st_size > 0
            )
            has_valid_glb = bool(
                outputs.mesh_triangle_count > 0
                and outputs.mesh_glb_path is not None
                and outputs.mesh_glb_path.is_file()
                and outputs.mesh_glb_path.stat().st_size >= 12
                and outputs.mesh_glb_path.read_bytes()[:4] == b"glTF"
            )
            if not has_valid_pcd and not has_valid_glb:
                raise ReconstructionError(
                    "Reconstruction produced empty geometry output (0 points and 0 triangles).",
                    stage="post_processing",
                )
            if outputs.mesh_glb_path is not None and outputs.mesh_glb_path.is_file():
                if outputs.mesh_glb_path.stat().st_size < 12 or outputs.mesh_glb_path.read_bytes()[:4] != b"glTF":
                    raise ReconstructionError(
                        "Generated mesh.glb failed glTF binary header validation.",
                        stage="mesh_generation",
                    )

            # Upload all generated output artifacts to StorageAdapter
            def _upload_file(path: Path | None, key_suffix: str, content_type: str) -> str | None:
                if path is None or not path.is_file():
                    return None
                key = f"{artifact_prefix}/{key_suffix}"
                storage.put_bytes(key, path.read_bytes(), content_type=content_type)
                return key

            sparse_key = _upload_file(outputs.sparse_ply_path, "sparse.ply", "application/octet-stream")
            raw_key = _upload_file(
                outputs.raw_point_cloud_ply_path, "raw_point_cloud.ply", "application/octet-stream"
            )
            processed_key = _upload_file(
                outputs.processed_point_cloud_ply_path,
                "processed_point_cloud.ply",
                "application/octet-stream",
            )
            mesh_key = _upload_file(outputs.mesh_ply_path, "mesh.ply", "application/octet-stream")
            mesh_glb_key = _upload_file(outputs.mesh_glb_path, "mesh.glb", "model/gltf-binary")
            spatial_graph_key = _upload_file(
                outputs.spatial_graph_json_path, "spatial_graph.json", "application/json"
            )
            gaussian_splat_key = _upload_file(
                outputs.gaussian_splat_ply_path, "gaussian_splat.ply", "application/octet-stream"
            )

            cameras_key = f"{artifact_prefix}/cameras.json"
            storage.put_bytes(
                cameras_key,
                json.dumps(
                    [pose.model_dump(mode="json", by_alias=True) for pose in outputs.camera_poses],
                    indent=2,
                ).encode("utf-8"),
                content_type="application/json",
            )

            quality_key = f"{artifact_prefix}/quality_report.json"
            if outputs.quality_report is not None:
                storage.put_bytes(
                    quality_key,
                    outputs.quality_report.model_dump_json(by_alias=True, indent=2).encode("utf-8"),
                    content_type="application/json",
                )

            storage.put_bytes(
                log_storage_key,
                "\n".join(ctx.log_lines).encode("utf-8"),
                content_type="text/plain",
            )

            manifest = ReconstructionManifest(
                jobId=job_id,
                runId=run_id,
                projectId=project_id,
                captureSetId=capture_set_id,
                generatedAt=datetime.now(timezone.utc),
                artifacts=ReconstructionArtifacts(
                    sparsePlyKey=sparse_key,
                    rawPointCloudPlyKey=raw_key,
                    processedPointCloudPlyKey=processed_key,
                    meshPlyKey=mesh_key,
                    meshGlbKey=mesh_glb_key,
                    spatialGraphJsonKey=spatial_graph_key,
                    gaussianSplatPlyKey=gaussian_splat_key,
                    camerasJsonKey=cameras_key,
                    qualityReportJsonKey=quality_key,
                    logTextKey=log_storage_key,
                    manifestJsonKey=f"{artifact_prefix}/manifest.json",
                ),
            )
            storage.put_bytes(
                f"{artifact_prefix}/manifest.json",
                manifest.model_dump_json(by_alias=True, indent=2).encode("utf-8"),
                content_type="application/json",
            )

            now = datetime.now(timezone.utc)
            with session_factory() as db:
                job = db.scalar(select(ReconstructionJobModel).where(ReconstructionJobModel.id == job_id))
                run = db.scalar(select(ReconstructionRunModel).where(ReconstructionRunModel.id == run_id))
                project = db.scalar(select(ProjectModel).where(ProjectModel.id == project_id))

                # Register generated PLY (and optional mesh) as Asset + Representation + SceneNodes
                target_scene_id = scene_id or (project.active_scene_id if project else None)
                group_node: SceneNodeModel | None = None
                default_transform = Transform3D().model_dump(mode="json")
                bounds_dict = outputs.bounds.model_dump(mode="json") if outputs.bounds else None

                if target_scene_id is not None:
                    scene_obj = db.scalar(select(SceneModel).where(SceneModel.id == target_scene_id))
                    if scene_obj is not None and bounds_dict is not None:
                        scene_obj.bounds = bounds_dict
                        scene_obj.updated_at = now
                        db.add(scene_obj)

                    group_meta: dict[str, Any] = {"jobId": str(job_id), "runId": str(run_id)}
                    if ai_report is not None:
                        group_meta["aiSubjectSummary"] = ai_report.subject_summary
                        group_meta["aiDetectedObjects"] = ai_report.detected_objects
                        group_meta["classifications"] = ai_report.detected_objects

                    group_node = SceneNodeModel(
                        scene_id=target_scene_id,
                        parent_id=None,
                        name=f"Reconstruction {str(job_id)[:8]}",
                        node_type="group",
                        transform=default_transform,
                        visible=True,
                        locked=False,
                        bounds=bounds_dict,
                        sort_order=0,
                        metadata_json=group_meta,
                    )
                    db.add(group_node)
                    db.flush()

                has_textured_mesh = bool(
                    mesh_glb_key and outputs.mesh_glb_path and outputs.mesh_triangle_count > 0
                )

                if processed_key and target_scene_id is not None and outputs.processed_point_cloud_ply_path:
                    pcd_bytes_len = outputs.processed_point_cloud_ply_path.stat().st_size
                    pcd_asset = AssetModel(
                        project_id=project_id,
                        kind="point_cloud_ply",
                        filename=f"reconstruction_{str(job_id)[:8]}.ply",
                        content_type="application/octet-stream",
                        byte_size=pcd_bytes_len,
                        storage_backend=storage.backend_name,
                        storage_key=processed_key,
                        processing_status="ready",
                        metadata_json={"sourceRunId": str(run_id), "generated": True},
                    )
                    db.add(pcd_asset)
                    db.flush()

                    pcd_rep = RepresentationModel(
                        project_id=project_id,
                        scene_id=target_scene_id,
                        source_run_id=run_id,
                        asset_id=pcd_asset.id,
                        kind="point_cloud",
                        format="ply",
                        coordinate_convention=DEFAULT_COORDINATE_CONVENTION.model_dump(mode="json", by_alias=True),
                        bounds=bounds_dict,
                        element_count=outputs.post_processed_point_count,
                        is_primary=not has_textured_mesh,
                        metadata_json={
                            "scaleStatus": outputs.scale_metadata.status if outputs.scale_metadata else "arbitrary",
                            "rawPointCloudPlyKey": raw_key,
                            "provenance": {
                                "evidenceType": "ai_estimated" if engine_kind in ("vggt", "ai_vision_depth") else "photogrammetric",
                                "sourceEngine": engine_kind,
                                "modelVersion": outputs.quality_report.colmap_version if outputs.quality_report else ctx.extra.get("aiDepthModelId"),
                                "confidence": outputs.quality_report.camera_registration_coverage if outputs.quality_report else None,
                            },
                        },
                    )
                    db.add(pcd_rep)
                    db.flush()

                    pcd_node = SceneNodeModel(
                        scene_id=target_scene_id,
                        parent_id=group_node.id if group_node else None,
                        name=f"Point Cloud ({outputs.post_processed_point_count:,} pts)",
                        node_type="point_cloud",
                        transform=default_transform,
                        visible=not has_textured_mesh,
                        locked=False,
                        representation_id=pcd_rep.id,
                        bounds=bounds_dict,
                        sort_order=1,
                        metadata_json={
                            "jobId": str(job_id),
                            "format": "ply",
                            "evidenceType": "ai_estimated" if engine_kind in ("vggt", "ai_vision_depth") else "photogrammetric",
                            "confidence": outputs.quality_report.camera_registration_coverage if outputs.quality_report else None,
                            "classifications": ai_report.detected_objects if ai_report is not None else [],
                        },
                    )
                    db.add(pcd_node)
                    db.flush()
                    pcd_rep.node_id = pcd_node.id
                    db.add(pcd_rep)

                mesh_node: SceneNodeModel | None = None
                mesh_rep_obj: RepresentationModel | None = None
                if mesh_key and target_scene_id is not None and outputs.mesh_ply_path:
                    prefer_glb = bool(mesh_glb_key and outputs.mesh_glb_path)
                    mesh_path_use = outputs.mesh_glb_path if prefer_glb else outputs.mesh_ply_path
                    mesh_key_use = mesh_glb_key if prefer_glb else mesh_key
                    mesh_fmt = "glb" if prefer_glb else "ply"
                    assert mesh_path_use is not None and mesh_key_use is not None

                    mesh_asset = AssetModel(
                        project_id=project_id,
                        kind="mesh_glb" if prefer_glb else "mesh",
                        filename=f"reconstruction_mesh_{str(job_id)[:8]}.{mesh_fmt}",
                        content_type="model/gltf-binary" if prefer_glb else "application/octet-stream",
                        byte_size=mesh_path_use.stat().st_size,
                        storage_backend=storage.backend_name,
                        storage_key=mesh_key_use,
                        processing_status="ready",
                        metadata_json={
                            "sourceRunId": str(run_id),
                            "generated": True,
                            "inferredSurface": True,
                            "textured": bool(outputs.texture_stats),
                        },
                    )
                    db.add(mesh_asset)
                    db.flush()

                    mesh_rep = RepresentationModel(
                        project_id=project_id,
                        scene_id=target_scene_id,
                        source_run_id=run_id,
                        asset_id=mesh_asset.id,
                        kind="triangle_mesh",
                        format=mesh_fmt,
                        coordinate_convention=DEFAULT_COORDINATE_CONVENTION.model_dump(mode="json", by_alias=True),
                        bounds=bounds_dict,
                        element_count=outputs.mesh_triangle_count,
                        is_primary=has_textured_mesh,
                        metadata_json={
                            "inferredSurface": True,
                            "meshPlyKey": mesh_key,
                            "meshGlbKey": mesh_glb_key,
                            "textureStats": outputs.texture_stats,
                            "provenance": {
                                "evidenceType": "ai_estimated",
                                "sourceEngine": f"open3d_{getattr(settings, 'mesh_method', 'poisson')}",
                                "confidence": 0.78 if outputs.texture_stats.get("photoProjectedTexels") else 0.72,
                            },
                        },
                    )
                    db.add(mesh_rep)
                    db.flush()
                    mesh_rep_obj = mesh_rep

                    mesh_node = SceneNodeModel(
                        scene_id=target_scene_id,
                        parent_id=group_node.id if group_node else None,
                        name=f"Textured Building Mesh ({outputs.mesh_triangle_count:,} tris)" if has_textured_mesh else f"Surface Mesh ({outputs.mesh_triangle_count:,} tris)",
                        node_type="mesh",
                        transform=default_transform,
                        visible=True,
                        locked=False,
                        representation_id=mesh_rep.id,
                        bounds=bounds_dict,
                        sort_order=0 if has_textured_mesh else 2,
                        metadata_json={
                            "jobId": str(job_id),
                            "format": mesh_fmt,
                            "inferredSurface": True,
                            "isUnifiedBuildingMesh": True,
                            "textureStats": outputs.texture_stats,
                            "evidenceType": "ai_estimated",
                            "confidence": 0.78 if outputs.texture_stats.get("photoProjectedTexels") else 0.72,
                        },
                    )
                    db.add(mesh_node)
                    db.flush()
                    mesh_rep.node_id = mesh_node.id
                    db.add(mesh_rep)

                if outputs.extracted_components and target_scene_id is not None:
                    comp_group = SceneNodeModel(
                        scene_id=target_scene_id,
                        parent_id=group_node.id if group_node else None,
                        name="Architectural Components",
                        node_type="group",
                        transform=default_transform,
                        visible=True,
                        locked=False,
                        bounds=bounds_dict,
                        sort_order=1,
                        metadata_json={
                            "jobId": str(job_id),
                            "componentGroup": True,
                            "monolithicMeshNodeId": str(mesh_node.id) if mesh_node else None,
                            "evidenceType": "reconstructed_geometry",
                        },
                    )
                    db.add(comp_group)
                    db.flush()

                    for c_idx, comp in enumerate(outputs.extracted_components):
                        c_path = Path(str(comp.get("glbPath") or ""))
                        if not c_path.is_file():
                            continue
                        c_bytes = c_path.read_bytes()
                        c_key = f"{artifact_prefix}/components/component_{c_idx + 1}_{comp['componentType']}.glb"
                        storage.put_bytes(c_key, c_bytes, content_type="model/gltf-binary")
                        c_asset = AssetModel(
                            project_id=project_id,
                            kind="mesh_glb",
                            filename=f"component_{c_idx + 1}_{comp['componentType']}.glb",
                            content_type="model/gltf-binary",
                            byte_size=len(c_bytes),
                            storage_backend=storage.backend_name,
                            storage_key=c_key,
                            processing_status="ready",
                            metadata_json={"sourceRunId": str(run_id), "componentType": comp["componentType"]},
                        )
                        db.add(c_asset)
                        db.flush()

                        param_spec = dict(comp.get("parametric") or {})
                        c_rep = RepresentationModel(
                            project_id=project_id,
                            scene_id=target_scene_id,
                            source_run_id=run_id,
                            asset_id=c_asset.id,
                            kind="triangle_mesh",
                            format="glb",
                            coordinate_convention=DEFAULT_COORDINATE_CONVENTION.model_dump(mode="json", by_alias=True),
                            bounds=comp.get("localBounds") or bounds_dict,
                            element_count=int(comp.get("triangleCount") or 0),
                            is_primary=False,
                            metadata_json={
                                "componentType": comp["componentType"],
                                "textureStats": comp.get("textureStats") or {},
                                "parentRepresentationId": str(mesh_rep_obj.id) if mesh_rep_obj else None,
                            },
                        )
                        db.add(c_rep)
                        db.flush()
                        param_spec["linkedRepresentationId"] = str(c_rep.id)

                        c_node = SceneNodeModel(
                            scene_id=target_scene_id,
                            parent_id=comp_group.id,
                            name=comp["label"],
                            node_type="mesh",
                            transform=comp.get("transform") or default_transform,
                            visible=True,
                            locked=False,
                            representation_id=c_rep.id,
                            bounds=comp.get("bounds") or bounds_dict,
                            sort_order=c_idx,
                            metadata_json={
                                "jobId": str(job_id),
                                "format": "glb",
                                "componentType": comp["componentType"],
                                "predictedCategory": comp["componentType"],
                                "material": param_spec.get("material"),
                                "parametricComponent": param_spec,
                                "isExtractedComponent": True,
                                "monolithicMeshNodeId": str(mesh_node.id) if mesh_node else None,
                                "manuallyCorrected": False,
                                "confidence": comp.get("confidence", 0.72),
                                "evidenceType": "reconstructed_geometry",
                                "sourceEvidence": "reconstructed_geometry",
                            },
                        )
                        db.add(c_node)
                        db.flush()
                        c_rep.node_id = c_node.id
                        db.add(c_rep)

                if spatial_graph_key and target_scene_id is not None and outputs.spatial_graph_json_path:
                    sg_payload = json.loads(outputs.spatial_graph_json_path.read_text("utf-8"))
                    sg_edge_count = int((sg_payload.get("stats") or {}).get("edgeCount", 0))
                    sg_asset = AssetModel(
                        project_id=project_id,
                        kind="other",
                        filename=f"spatial_graph_{str(job_id)[:8]}.json",
                        content_type="application/json",
                        byte_size=outputs.spatial_graph_json_path.stat().st_size,
                        storage_backend=storage.backend_name,
                        storage_key=spatial_graph_key,
                        processing_status="ready",
                        metadata_json={"sourceRunId": str(run_id), "generated": True, "representationKind": "spatial_graph"},
                    )
                    db.add(sg_asset)
                    db.flush()

                    sg_rep = RepresentationModel(
                        project_id=project_id,
                        scene_id=target_scene_id,
                        source_run_id=run_id,
                        asset_id=sg_asset.id,
                        kind="spatial_graph",
                        format="json",
                        coordinate_convention=DEFAULT_COORDINATE_CONVENTION.model_dump(mode="json", by_alias=True),
                        bounds=bounds_dict,
                        element_count=sg_edge_count,
                        is_primary=False,
                        metadata_json={
                            "stats": sg_payload.get("stats") or {},
                            "provenance": {
                                "evidenceType": "ai_estimated",
                                "sourceEngine": "open3d_kdtree_spatial_graph",
                                "confidence": 0.78,
                            },
                        },
                    )
                    db.add(sg_rep)
                    db.flush()

                    sg_node = SceneNodeModel(
                        scene_id=target_scene_id,
                        parent_id=group_node.id if group_node else None,
                        name=f"Spatial Graph ({sg_edge_count} edges)",
                        node_type="spatial_graph",
                        transform=default_transform,
                        visible=False,
                        locked=False,
                        representation_id=sg_rep.id,
                        bounds=bounds_dict,
                        sort_order=3,
                        metadata_json={
                            "jobId": str(job_id),
                            "format": "json",
                            "evidenceType": "ai_estimated",
                            "confidence": 0.78,
                        },
                    )
                    db.add(sg_node)
                    db.flush()
                    sg_rep.node_id = sg_node.id
                    db.add(sg_rep)

                if gaussian_splat_key and target_scene_id is not None and outputs.gaussian_splat_ply_path:
                    splat_asset = AssetModel(
                        project_id=project_id,
                        kind="gaussian_splat",
                        filename=f"gaussian_splat_{str(job_id)[:8]}.ply",
                        content_type="application/octet-stream",
                        byte_size=outputs.gaussian_splat_ply_path.stat().st_size,
                        storage_backend=storage.backend_name,
                        storage_key=gaussian_splat_key,
                        processing_status="ready",
                        metadata_json={"sourceRunId": str(run_id), "generated": True, "representationKind": "gaussian_splat"},
                    )
                    db.add(splat_asset)
                    db.flush()

                    splat_rep = RepresentationModel(
                        project_id=project_id,
                        scene_id=target_scene_id,
                        source_run_id=run_id,
                        asset_id=splat_asset.id,
                        kind="gaussian_splat",
                        format="ply",
                        coordinate_convention=DEFAULT_COORDINATE_CONVENTION.model_dump(mode="json", by_alias=True),
                        bounds=bounds_dict,
                        element_count=outputs.post_processed_point_count,
                        is_primary=False,
                        metadata_json={
                            "canConvertDirectlyToEditableMesh": False,
                            "attributeLayout": ["f_dc_0..2", "opacity", "scale_0..2", "rot_0..3"],
                            "cameraCount": len(outputs.camera_poses),
                            "provenance": {
                                "evidenceType": "ai_estimated",
                                "sourceEngine": "stark_3dgs_radiance_exporter",
                                "confidence": outputs.quality_report.camera_registration_coverage if outputs.quality_report else 0.7,
                            },
                        },
                    )
                    db.add(splat_rep)
                    db.flush()

                    splat_node = SceneNodeModel(
                        scene_id=target_scene_id,
                        parent_id=group_node.id if group_node else None,
                        name=f"Gaussian Splat ({outputs.post_processed_point_count:,} splats)",
                        node_type="gaussian_splat",
                        transform=default_transform,
                        visible=False,
                        locked=False,
                        representation_id=splat_rep.id,
                        bounds=bounds_dict,
                        sort_order=4,
                        metadata_json={
                            "jobId": str(job_id),
                            "format": "ply",
                            "evidenceType": "ai_estimated",
                            "confidence": 0.7,
                        },
                    )
                    db.add(splat_node)
                    db.flush()
                    splat_rep.node_id = splat_node.id
                    db.add(splat_rep)

                if target_scene_id is not None and outputs.camera_poses:
                    registered_count = sum(1 for p in outputs.camera_poses if p.registered)
                    cam_node = SceneNodeModel(
                        scene_id=target_scene_id,
                        parent_id=group_node.id if group_node else None,
                        name=f"Registered Cameras ({registered_count})",
                        node_type="camera",
                        transform=default_transform,
                        visible=True,
                        locked=False,
                        bounds=None,
                        sort_order=3,
                        metadata_json={
                            "jobId": str(job_id),
                            "cameraPoses": [
                                p.model_dump(mode="json", by_alias=True) for p in outputs.camera_poses
                            ],
                        },
                    )
                    db.add(cam_node)

                if job is not None:
                    job.status = "completed"
                    job.stage_message = "Reconstruction completed"
                    job.updated_at = now
                    db.add(job)

                if run is not None:
                    run.status = "completed"
                    run.current_stage = "completed"
                    run.progress_percent = 100.0
                    run.quality_report = (
                        outputs.quality_report.model_dump(mode="json", by_alias=True)
                        if outputs.quality_report
                        else None
                    )
                    run.manifest = manifest.model_dump(mode="json", by_alias=True)
                    run.camera_poses = [
                        p.model_dump(mode="json", by_alias=True) for p in outputs.camera_poses
                    ]
                    run.scale_metadata = (
                        outputs.scale_metadata.model_dump(mode="json", by_alias=True)
                        if outputs.scale_metadata
                        else None
                    )
                    run.log_storage_key = log_storage_key
                    run.duration_sec = (
                        outputs.quality_report.processing_duration_sec
                        if outputs.quality_report
                        else None
                    )
                    run.finished_at = now
                    run.metrics = {
                        "sparsePoints": outputs.sparse_point_count,
                        "densePoints": outputs.dense_point_count,
                        "processedPoints": outputs.post_processed_point_count,
                        "meshTriangles": outputs.mesh_triangle_count,
                        "extractedComponents": len(outputs.extracted_components),
                        "textureResolution": outputs.texture_stats.get("textureResolution"),
                        "registeredCameras": sum(1 for p in outputs.camera_poses if p.registered),
                    }
                    db.add(run)

                if project is not None:
                    project.updated_at = now
                    db.add(project)

                db.commit()

            _publish_job_event(
                redis_client,
                job_id_str,
                {
                    "jobId": job_id_str,
                    "runId": run_id_str,
                    "status": "completed",
                    "stage": "completed",
                    "progressPercent": 100.0,
                    "message": "Reconstruction completed successfully.",
                    "timestamp": now.isoformat(),
                },
            )
            return {"status": "completed", "jobId": job_id_str, "runId": run_id_str}

        except ReconstructionCanceledError as exc:
            now = datetime.now(timezone.utc)
            if ctx.log_lines:
                storage.put_bytes(
                    log_storage_key,
                    "\n".join(ctx.log_lines).encode("utf-8"),
                    content_type="text/plain",
                )
            with session_factory() as db:
                job = db.scalar(select(ReconstructionJobModel).where(ReconstructionJobModel.id == job_id))
                run = db.scalar(select(ReconstructionRunModel).where(ReconstructionRunModel.id == run_id))
                if job is not None:
                    job.status = "canceled"
                    job.stage_message = str(exc)
                    job.canceled_at = job.canceled_at or now
                    job.updated_at = now
                    db.add(job)
                if run is not None:
                    run.status = "canceled"
                    run.current_stage = "canceled"
                    run.log_storage_key = log_storage_key if ctx.log_lines else None
                    run.finished_at = now
                    db.add(run)
                db.commit()

            _publish_job_event(
                redis_client,
                job_id_str,
                {
                    "jobId": job_id_str,
                    "runId": run_id_str,
                    "status": "canceled",
                    "stage": "canceled",
                    "progressPercent": 0.0,
                    "message": str(exc),
                    "timestamp": now.isoformat(),
                },
            )
            return {"status": "canceled", "jobId": job_id_str}

        except (ReconstructionError, Exception) as exc:
            logger.exception("Reconstruction job=%s failed: %s", job_id, exc)
            now = datetime.now(timezone.utc)
            ctx.log(f"ERROR: {exc}")
            try:
                storage.put_bytes(
                    log_storage_key,
                    "\n".join(ctx.log_lines).encode("utf-8"),
                    content_type="text/plain",
                )
            except Exception:
                pass

            err_msg = str(exc)
            with session_factory() as db:
                job = db.scalar(select(ReconstructionJobModel).where(ReconstructionJobModel.id == job_id))
                run = db.scalar(select(ReconstructionRunModel).where(ReconstructionRunModel.id == run_id))
                if job is not None:
                    job.status = "failed"
                    job.error_message = err_msg
                    job.stage_message = "Failed"
                    job.updated_at = now
                    db.add(job)
                if run is not None:
                    run.status = "failed"
                    run.error_detail = err_msg
                    run.log_storage_key = log_storage_key
                    run.finished_at = now
                    db.add(run)
                db.commit()

            _publish_job_event(
                redis_client,
                job_id_str,
                {
                    "jobId": job_id_str,
                    "runId": run_id_str,
                    "status": "failed",
                    "stage": "failed",
                    "progressPercent": 0.0,
                    "message": err_msg,
                    "timestamp": now.isoformat(),
                },
            )
            return {"status": "failed", "jobId": job_id_str, "error": err_msg}
