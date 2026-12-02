from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import open3d as o3d
from PIL import Image, ImageOps
from stark_shared_types import (
    CameraPoseRecord,
    FilteringStats,
    ObservedVsInferredSummary,
    ReconstructionQualityReport,
)

from .engine import (
    ReconstructionContext,
    ReconstructionEngine,
    ReconstructionError,
    ReconstructionOutputs,
)
from .open3d_processor import post_process_point_cloud


def is_vggt_available() -> tuple[bool, str | None]:
    endpoint = os.getenv("VGGT_ENDPOINT", "").strip()
    model_id = os.getenv("VGGT_MODEL_ID", "facebook/VGGT-1B")
    local_ok = importlib.util.find_spec("vggt") is not None and importlib.util.find_spec("torch") is not None
    if local_ok or endpoint:
        return True, model_id
    return False, model_id


class VGGTOpen3DEngine(ReconstructionEngine):
    """Alternative AI-assisted feed-forward reconstruction adapter for VGGT (camera + depth + point maps + tracks)."""

    def validate_inputs(self, ctx: ReconstructionContext) -> None:
        avail, model_id = is_vggt_available()
        if not avail:
            raise ReconstructionError(
                f"VGGT engine ({model_id}) is not enabled in this runtime. "
                "Configure VGGT_ENDPOINT to point to a GPU VGGT inference service or install torch+vggt in the worker image."
            )
        if len(ctx.inputs) < 2:
            raise ReconstructionError("VGGT requires at least 2 input images.")

    def preprocess_images(self, ctx: ReconstructionContext) -> None:
        t0 = time.monotonic()
        ctx.on_stage("preprocessing", 15.0, "Preparing images for VGGT...")
        img_dir = ctx.workspace_dir / "images"
        img_dir.mkdir(parents=True, exist_ok=True)
        for idx, item in enumerate(ctx.inputs):
            ctx.check_canceled()
            raw = ctx.storage.get_bytes(item.storage_key)
            with Image.open(Path(tempfile.NamedTemporaryFile(delete=False).name)) if False else Image.open(
                __import__("io").BytesIO(raw)
            ) as im:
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
        ctx.on_stage("camera_alignment", 40.0, "Running VGGT camera, depth, point-map & track inference...")
        endpoint = os.getenv("VGGT_ENDPOINT", "").strip()
        model_id = os.getenv("VGGT_MODEL_ID", "facebook/VGGT-1B")
        ctx.log(f"[VGGT] Model={model_id} Endpoint={endpoint or 'local'}")

        if endpoint:
            files = [
                ("files", (p.name, p.read_bytes(), "image/jpeg"))
                for _, p in ctx.valid_inputs
            ]
            with httpx.Client(timeout=180.0) as client:
                resp = client.post(f"{endpoint.rstrip('/')}/infer", files=files, data={"modelId": model_id})
                resp.raise_for_status()
                payload = resp.json()
        else:
            raise ReconstructionError("Local PyTorch VGGT weight execution requires CUDA GPU or VGGT_ENDPOINT.")

        # Expect cameraPoses, points ([N,3]), colors ([N,3]), depthSummary, trackSummary
        pts = np.asarray(payload.get("points") or [], dtype=np.float64)
        cols = np.asarray(payload.get("colors") or [], dtype=np.float64)
        if len(pts) == 0:
            raise ReconstructionError("VGGT returned 0 3D points.")

        pcd = o3d.geometry.PointCloud()
        pcd.points = o3d.utility.Vector3dVector(pts)
        if len(cols) == len(pts):
            if cols.max() > 1.0:
                cols = cols / 255.0
            pcd.colors = o3d.utility.Vector3dVector(np.clip(cols, 0.0, 1.0))

        raw_ply = ctx.workspace_dir / "vggt_raw.ply"
        o3d.io.write_point_cloud(str(raw_ply), pcd)
        ctx.outputs.raw_point_cloud_ply_path = raw_ply
        ctx.outputs.sparse_point_count = len(pts)
        ctx.outputs.dense_point_count = len(pts)

        for idx, pose_raw in enumerate(payload.get("cameraPoses") or []):
            ctx.outputs.camera_poses.append(
                CameraPoseRecord(
                    imageId=idx + 1,
                    assetId=ctx.valid_inputs[idx][0].asset_id if idx < len(ctx.valid_inputs) else None,
                    filename=ctx.valid_inputs[idx][0].filename if idx < len(ctx.valid_inputs) else f"view_{idx}",
                    cameraId=1,
                    cameraModel="VGGT_PINHOLE",
                    width=int(pose_raw.get("width", 640)),
                    height=int(pose_raw.get("height", 480)),
                    focalLengthPx=pose_raw.get("focalLengthPx"),
                    rotationQuaternionXYZW=pose_raw.get("rotationQuaternionXYZW", [0, 0, 0, 1]),
                    translation=pose_raw.get("translation", [0, 0, 0]),
                    cameraCenter=pose_raw.get("cameraCenter", [0, 0, 0]),
                    registered=True,
                )
            )

        ctx.extra["vggtDepthSummary"] = payload.get("depthSummary") or {}
        ctx.extra["vggtTrackSummary"] = payload.get("trackSummary") or {}
        ctx.extra["vggtModelId"] = model_id
        ctx.outputs.warnings.append(
            "VGGT estimates normalized camera poses & point maps; metric scale is NOT guaranteed without external calibration."
        )
        ctx.stage_durations_sec["camera_alignment"] = round(time.monotonic() - t0, 3)

    def run_dense_reconstruction(self, ctx: ReconstructionContext) -> None:
        ctx.on_stage("dense_reconstruction", 65.0, "VGGT point & depth maps merged.")

    def post_process_geometry(self, ctx: ReconstructionContext) -> None:
        t0 = time.monotonic()
        ctx.on_stage("geometry_optimization", 80.0, "Post-processing VGGT geometry with Open3D...")
        if not ctx.outputs.raw_point_cloud_ply_path:
            raise ReconstructionError("No raw VGGT point cloud available.")
        res = post_process_point_cloud(
            raw_ply_path=ctx.outputs.raw_point_cloud_ply_path,
            output_dir=ctx.workspace_dir / "post",
            settings=ctx.settings,
        )
        ctx.outputs.processed_point_cloud_ply_path = res.processed_ply_path
        ctx.outputs.mesh_ply_path = res.mesh_ply_path
        ctx.outputs.mesh_glb_path = res.mesh_glb_path
        ctx.outputs.spatial_graph_json_path = res.spatial_graph_json_path
        ctx.outputs.gaussian_splat_ply_path = res.gaussian_splat_ply_path
        ctx.outputs.post_processed_point_count = res.processed_point_count
        ctx.outputs.mesh_vertex_count = res.mesh_vertex_count
        ctx.outputs.mesh_triangle_count = res.mesh_triangle_count
        ctx.outputs.bounds = res.bounds
        ctx.outputs.scale_metadata = res.scale_metadata
        ctx.outputs.warnings.extend(res.warnings)
        ctx.stage_durations_sec["geometry_optimization"] = round(time.monotonic() - t0, 3)

    def evaluate_quality(self, ctx: ReconstructionContext) -> None:
        ctx.on_stage("quality_evaluation", 94.0, "Recording VGGT quality & provenance metrics...")
        registered = sum(1 for p in ctx.outputs.camera_poses if p.registered)
        total_v = len(ctx.valid_inputs) or 1
        ctx.outputs.quality_report = ReconstructionQualityReport(
            inputImageCount=len(ctx.inputs),
            validImageCount=len(ctx.valid_inputs),
            registeredImageCount=registered,
            cameraRegistrationCoverage=round(registered / total_v, 4),
            sparsePointCount=ctx.outputs.sparse_point_count,
            densePointCount=ctx.outputs.dense_point_count,
            postProcessedPointCount=ctx.outputs.post_processed_point_count,
            removedOutlierCount=0,
            meshVertexCount=ctx.outputs.mesh_vertex_count,
            meshTriangleCount=ctx.outputs.mesh_triangle_count,
            processingDurationSec=round(time.monotonic() - ctx.started_monotonic, 3),
            stageDurationsSec=ctx.stage_durations_sec,
            filteringStats=FilteringStats(),
            scaleStatus="arbitrary",
            cudaUsed=False,
            colmapVersion=None,
            open3dVersion=getattr(o3d, "__version__", None),
            observedVsInferred=ObservedVsInferredSummary(
                observedGeometry=[f"AI-predicted VGGT ({ctx.extra.get('vggtModelId')}) point & depth maps"],
                inferredGeometry=["AI-estimated camera extrinsics, depth maps, and surface reconstructions"],
            ),
            warnings=ctx.outputs.warnings,
            generatedAt=__import__("datetime").datetime.now(__import__("datetime").timezone.utc),
        )

    def execute(self, ctx: ReconstructionContext) -> ReconstructionOutputs:
        self.validate_inputs(ctx)
        self.preprocess_images(ctx)
        self.estimate_cameras_and_sparse(ctx)
        self.run_dense_reconstruction(ctx)
        self.post_process_geometry(ctx)
        self.evaluate_quality(ctx)
        return ctx.outputs
