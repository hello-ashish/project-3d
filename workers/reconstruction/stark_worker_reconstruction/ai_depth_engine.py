from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import open3d as o3d
from PIL import Image, ImageOps
from stark_shared_types import (
    AICaptureAnalysisReport,
    CameraPoseRecord,
    FilteringStats,
    ObservedVsInferredSummary,
    ReconstructionQualityReport,
)

from .engine import (
    ReconstructionContext,
    ReconstructionEngine,
    ReconstructionError,
)
from .open3d_processor import post_process_point_cloud


def is_ai_depth_available() -> tuple[bool, str | None]:
    endpoint = os.getenv("AI_RECON_ENDPOINT", "").strip() or os.getenv("VGGT_ENDPOINT", "").strip()
    model_id = os.getenv("AI_DEPTH_MODEL", "depth-anything/Depth-Anything-V2-Small-hf")
    if not endpoint:
        return False, model_id
    try:
        with httpx.Client(timeout=2.0) as client:
            resp = client.get(f"{endpoint.rstrip('/')}/health")
            if resp.status_code == 200:
                data = resp.json()
                return True, str(data.get("modelId") or model_id)
    except Exception:
        pass
    return bool(endpoint), model_id


class AIVisionDepthEngine(ReconstructionEngine):
    """Two-stage AI reconstruction: (1) Vision AI image analysis -> (2) Neural depth 3D unprojection + Open3D."""

    def validate_inputs(self, ctx: ReconstructionContext) -> None:
        endpoint = os.getenv("AI_RECON_ENDPOINT", "").strip() or os.getenv("VGGT_ENDPOINT", "").strip()
        if not endpoint:
            raise ReconstructionError(
                "AI_RECON_ENDPOINT is not configured. Start the host Neural AI reconstruction service "
                "(workers/ai/ai_recon_server.py on port 8009) and set AI_RECON_ENDPOINT=http://host.docker.internal:8009."
            )
        if len(ctx.inputs) < 1:
            raise ReconstructionError("AI reconstruction requires at least 1 valid input image.")
        ctx.extra["aiReconEndpoint"] = endpoint.rstrip("/")

    def preprocess_images(self, ctx: ReconstructionContext) -> None:
        t0 = time.monotonic()
        ctx.on_stage("preprocessing", 25.0, "Normalizing image orientations for AI analysis & depth...")
        img_dir = ctx.workspace_dir / "images"
        img_dir.mkdir(parents=True, exist_ok=True)

        for idx, item in enumerate(ctx.inputs):
            ctx.check_canceled()
            raw = ctx.storage.get_bytes(item.storage_key)
            with Image.open(__import__("io").BytesIO(raw)) as im:
                im = ImageOps.exif_transpose(im)
                if im.mode != "RGB":
                    im = im.convert("RGB")
                out_name = f"{idx:04d}_{Path(item.filename).stem}.jpg"
                out_path = img_dir / out_name
                im.save(out_path, format="JPEG", quality=92)
                ctx.valid_inputs.append((item, out_path))

        ctx.stage_durations_sec["preprocessing"] = round(time.monotonic() - t0, 3)

    def estimate_cameras_and_sparse(self, ctx: ReconstructionContext) -> None:
        t0 = time.monotonic()
        ctx.on_stage(
            "camera_alignment",
            45.0,
            "Running Neural AI depth & camera alignment...",
        )
        endpoint = str(ctx.extra.get("aiReconEndpoint") or "").rstrip("/")
        ai_report: AICaptureAnalysisReport | None = ctx.extra.get("aiAnalysisReport")

        ai_payload_str = (
            ai_report.model_dump_json(by_alias=True) if ai_report is not None else ""
        )

        # Match order of valid_inputs to perImageInsights if present
        files = [
            ("files", (p.name, p.read_bytes(), "image/jpeg"))
            for _, p in ctx.valid_inputs
        ]
        ctx.log(
            f"[AI-3D] Sending {len(files)} view(s) to {endpoint}/infer (aiAnalysis={'yes' if ai_payload_str else 'no'})"
        )
        try:
            with httpx.Client(timeout=240.0) as client:
                resp = client.post(
                    f"{endpoint}/infer",
                    files=files,
                    data={"aiAnalysis": ai_payload_str},
                )
                resp.raise_for_status()
                payload = resp.json()
        except Exception as exc:
            raise ReconstructionError(
                f"Neural AI 3D sidecar ({endpoint}) inference failed: {exc}"
            ) from exc

        pts = np.asarray(payload.get("points") or [], dtype=np.float64)
        cols = np.asarray(payload.get("colors") or [], dtype=np.float64)
        nrms = np.asarray(payload.get("normals") or [], dtype=np.float64)
        if len(pts) == 0:
            raise ReconstructionError("Neural AI 3D service returned 0 points.")

        pcd = o3d.geometry.PointCloud()
        pcd.points = o3d.utility.Vector3dVector(pts)
        if len(cols) == len(pts):
            if cols.max() > 1.0:
                cols = cols / 255.0
            pcd.colors = o3d.utility.Vector3dVector(np.clip(cols, 0.0, 1.0))
        if len(nrms) == len(pts):
            pcd.normals = o3d.utility.Vector3dVector(nrms)

        raw_ply = ctx.workspace_dir / "ai_depth_raw.ply"
        o3d.io.write_point_cloud(str(raw_ply), pcd)
        ctx.outputs.raw_point_cloud_ply_path = raw_ply
        ctx.outputs.sparse_point_count = len(pts)
        ctx.outputs.dense_point_count = len(pts)

        for idx, pose_raw in enumerate(payload.get("cameraPoses") or []):
            img_id = int(pose_raw.get("imageId", idx + 1))
            src_idx = max(0, min(len(ctx.valid_inputs) - 1, img_id - 1))
            item = ctx.valid_inputs[src_idx][0]
            ctx.outputs.camera_poses.append(
                CameraPoseRecord(
                    imageId=img_id,
                    assetId=item.asset_id,
                    filename=item.filename,
                    cameraId=1,
                    cameraModel="AI_DEPTH_PINHOLE",
                    width=int(pose_raw.get("width", 640)),
                    height=int(pose_raw.get("height", 480)),
                    focalLengthPx=pose_raw.get("focalLengthPx"),
                    rotationQuaternionXYZW=pose_raw.get(
                        "rotationQuaternionXYZW", [0.0, 0.0, 0.0, 1.0]
                    ),
                    translation=pose_raw.get("translation", [0.0, 0.0, 0.0]),
                    cameraCenter=pose_raw.get("cameraCenter", [0.0, 0.0, 0.0]),
                    registered=bool(pose_raw.get("registered", True)),
                )
            )

        ctx.extra["aiDepthModelId"] = payload.get("modelId") or os.getenv(
            "AI_DEPTH_MODEL", "depth-anything/Depth-Anything-V2-Small-hf"
        )
        ctx.extra["aiDepthSummary"] = payload.get("depthSummary") or {}
        ctx.extra["aiTrackSummary"] = payload.get("trackSummary") or {}
        ctx.outputs.warnings.append(
            "AI Vision + Neural Depth generates estimated 3D geometry from image depth maps; "
            "metric scale is inferred unless calibrated with a known reference span."
        )
        ctx.stage_durations_sec["camera_alignment"] = round(time.monotonic() - t0, 3)

    def run_dense_reconstruction(self, ctx: ReconstructionContext) -> None:
        ctx.on_stage(
            "dense_reconstruction",
            68.0,
            f"Assembled {ctx.outputs.dense_point_count:,} dense AI 3D points.",
        )

    def post_process_geometry(self, ctx: ReconstructionContext) -> None:
        t0 = time.monotonic()
        ctx.on_stage(
            "geometry_optimization",
            82.0,
            "Optimizing AI 3D point cloud, normals, mesh & splat with Open3D...",
        )
        if not ctx.outputs.raw_point_cloud_ply_path:
            raise ReconstructionError("No raw AI point cloud available for Open3D post-processing.")

        camera_views: list[dict[str, Any]] = []
        try:
            from PIL import Image, ImageOps
            from app.services.mesh_texturing import _quat_xyzw_to_rot_matrix

            path_by_asset = {item.asset_id: img_path for item, img_path in ctx.valid_inputs}
            for pose in ctx.outputs.camera_poses:
                if not pose.registered or pose.asset_id not in path_by_asset:
                    continue
                img_path = path_by_asset[pose.asset_id]
                with Image.open(img_path) as im:
                    im = ImageOps.exif_transpose(im).convert("RGB")
                    if pose.width > 0 and pose.height > 0:
                        im = im.resize((pose.width, pose.height), Image.Resampling.BILINEAR)
                    arr = np.asarray(im, dtype=np.uint8)
                R_c2w = _quat_xyzw_to_rot_matrix(pose.rotation_quaternion_xyzw)
                camera_views.append(
                    {
                        "imageArray": arr,
                        "focalLengthPx": pose.focal_length_px,
                        "rotationMatrix": R_c2w.T,
                        "translationVec": np.asarray(pose.translation, dtype=np.float64),
                        "cameraCenterVec": np.asarray(pose.camera_center, dtype=np.float64),
                    }
                )
        except Exception:
            camera_views = []

        res = post_process_point_cloud(
            raw_ply_path=ctx.outputs.raw_point_cloud_ply_path,
            output_dir=ctx.workspace_dir / "post",
            settings=ctx.settings,
            camera_views=camera_views or None,
        )
        ctx.outputs.processed_point_cloud_ply_path = res.processed_ply_path
        ctx.outputs.mesh_ply_path = res.mesh_ply_path
        ctx.outputs.mesh_glb_path = res.mesh_glb_path
        ctx.outputs.spatial_graph_json_path = res.spatial_graph_json_path
        ctx.outputs.gaussian_splat_ply_path = res.gaussian_splat_ply_path
        ctx.outputs.post_processed_point_count = res.processed_point_count
        ctx.outputs.statistical_removed = res.statistical_removed
        ctx.outputs.radius_removed = res.radius_removed
        ctx.outputs.removed_outlier_count = res.statistical_removed + res.radius_removed
        ctx.outputs.voxel_downsampled_from = res.voxel_downsampled_from
        ctx.outputs.voxel_downsampled_to = res.voxel_downsampled_to
        ctx.outputs.mesh_vertex_count = res.mesh_vertex_count
        ctx.outputs.mesh_triangle_count = res.mesh_triangle_count
        ctx.outputs.bounds = res.bounds
        ctx.outputs.scale_metadata = res.scale_metadata
        ctx.outputs.texture_stats = res.texture_stats
        ctx.outputs.extracted_components = res.extracted_components
        ctx.outputs.warnings.extend(res.warnings)
        ctx.stage_durations_sec["geometry_optimization"] = round(time.monotonic() - t0, 3)

    def evaluate_quality(self, ctx: ReconstructionContext) -> None:
        ctx.on_stage("quality_evaluation", 94.0, "Generating AI reconstruction quality report...")
        registered = sum(1 for p in ctx.outputs.camera_poses if p.registered)
        total_v = len(ctx.valid_inputs) or 1
        ai_report: AICaptureAnalysisReport | None = ctx.extra.get("aiAnalysisReport")
        model_id = ctx.extra.get("aiDepthModelId")

        observed_notes = [
            f"Neural depth estimation ({model_id}) across {registered} AI-selected view(s)",
            f"Open3D dense unprojection yielding {ctx.outputs.post_processed_point_count:,} valid 3D points",
        ]
        if ai_report is not None:
            observed_notes.insert(
                0,
                f"Vision AI ({ai_report.provider}/{ai_report.model}): {ai_report.subject_summary}",
            )

        inferred_notes = [
            "Perspective inverse-depth to metric-like camera coordinates",
            "AI-estimated camera viewpoints & Open3D normal/surface reconstruction",
        ]

        ctx.outputs.quality_report = ReconstructionQualityReport(
            inputImageCount=len(ctx.inputs),
            validImageCount=len(ctx.valid_inputs),
            registeredImageCount=registered,
            cameraRegistrationCoverage=round(registered / total_v, 4),
            sparsePointCount=ctx.outputs.sparse_point_count,
            densePointCount=ctx.outputs.dense_point_count,
            postProcessedPointCount=ctx.outputs.post_processed_point_count,
            removedOutlierCount=ctx.outputs.removed_outlier_count,
            meshVertexCount=ctx.outputs.mesh_vertex_count,
            meshTriangleCount=ctx.outputs.mesh_triangle_count,
            processingDurationSec=round(time.monotonic() - ctx.started_monotonic, 3),
            stageDurationsSec=ctx.stage_durations_sec,
            filteringStats=FilteringStats(
                statisticalRemoved=ctx.outputs.statistical_removed,
                radiusRemoved=ctx.outputs.radius_removed,
                voxelDownsampledFrom=ctx.outputs.voxel_downsampled_from,
                voxelDownsampledTo=ctx.outputs.voxel_downsampled_to,
            ),
            scaleStatus=ctx.outputs.scale_metadata.status if ctx.outputs.scale_metadata else "arbitrary",
            cudaUsed=False,
            colmapVersion=None,
            open3dVersion=getattr(o3d, "__version__", None),
            observedVsInferred=ObservedVsInferredSummary(
                observedGeometry=observed_notes,
                inferredGeometry=inferred_notes,
            ),
            aiAnalysis=ai_report,
            warnings=ctx.outputs.warnings,
            generatedAt=datetime.now(timezone.utc),
        )
