from __future__ import annotations

import base64
import io
import math
import os
import shutil
import subprocess
import time
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

import numpy as np

from PIL import Image, ImageOps
from stark_shared_types import (
    FilteringStats,
    ObservedVsInferredSummary,
    ReconstructionQualityReport,
)

from .capabilities import detect_hardware_capabilities
from .colmap_parser import parse_colmap_txt_model
from .engine import (
    ReconstructionCanceledError,
    ReconstructionContext,
    ReconstructionEngine,
    ReconstructionError,
)
from .open3d_processor import post_process_point_cloud

_PROFILE_LIMITS = {
    "fast_cpu": {"max_image_size": 1200, "max_num_features": 4096},
    "balanced_cpu": {"max_image_size": 2000, "max_num_features": 8192},
    "high_quality_cuda": {"max_image_size": 3200, "max_num_features": 16384},
}


class ColmapOpen3DEngine(ReconstructionEngine):
    """Production COLMAP + Open3D image-to-3D photogrammetry reconstruction engine."""

    def __init__(self) -> None:
        self.capabilities = detect_hardware_capabilities()

    def _run_cmd(
        self,
        ctx: ReconstructionContext,
        args: list[str],
        *,
        step_label: str,
    ) -> str:
        ctx.log(f"$ {' '.join(args)}")
        env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
        proc = subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env=env,
        )
        captured: list[str] = []
        assert proc.stdout is not None
        while True:
            if ctx.should_cancel():
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                raise ReconstructionCanceledError(
                    f"Reconstruction canceled during {step_label}."
                )
            line = proc.stdout.readline()
            if line:
                clean = line.rstrip("\n")
                captured.append(clean)
                ctx.log(clean)
            elif proc.poll() is not None:
                break
        rc = proc.wait()
        output = "\n".join(captured)
        if rc != 0:
            tail = "\n".join(captured[-20:])
            raise ReconstructionError(
                f"COLMAP {step_label} failed (exit code {rc}):\n{tail}"
            )
        return output

    def validate_inputs(self, ctx: ReconstructionContext) -> None:
        if len(ctx.inputs) < 3:
            raise ReconstructionError(
                f"At least 3 overlapping images are required for multi-view reconstruction; got {len(ctx.inputs)}."
            )
        if not self.capabilities.colmap_available:
            raise ReconstructionError(
                "COLMAP executable is not available in the worker environment."
            )
        if not self.capabilities.open3d_available:
            raise ReconstructionError(
                "Open3D library is not available in the worker environment."
            )
        if ctx.settings.require_dense_cuda and not self.capabilities.supports_dense_stereo:
            raise ReconstructionError(
                "Dense CUDA stereo reconstruction was explicitly required, but no CUDA-enabled COLMAP/GPU was detected."
            )

        for item in ctx.inputs:
            if not ctx.storage.exists(item.storage_key):
                raise ReconstructionError(
                    f"Source asset '{item.filename}' ({item.storage_key}) is missing from storage."
                )

        ctx.log(
            f"Validated {len(ctx.inputs)} source image(s). "
            f"COLMAP={self.capabilities.colmap_version}, Open3D={self.capabilities.open3d_version}, "
            f"CUDA={self.capabilities.cuda_available}."
        )

    def preprocess_images(self, ctx: ReconstructionContext) -> None:
        images_dir = ctx.workspace_dir / "images"
        images_dir.mkdir(parents=True, exist_ok=True)
        filename_map: dict[str, tuple[UUID, str]] = {}

        for idx, item in enumerate(ctx.inputs, start=1):
            ctx.check_canceled()
            raw_bytes = ctx.storage.get_bytes(item.storage_key)
            with Image.open(io.BytesIO(raw_bytes)) as img:
                img.load()
                normalized = ImageOps.exif_transpose(img).convert("RGB")
                safe_name = f"img_{idx:04d}.jpg"
                dest_path = images_dir / safe_name
                normalized.save(dest_path, format="JPEG", quality=95)
                ctx.valid_inputs.append((item, dest_path))
                filename_map[safe_name] = (item.asset_id, item.filename)

        ctx.extra["images_dir"] = images_dir
        ctx.extra["filename_map"] = filename_map
        ctx.log(f"Prepared {len(ctx.valid_inputs)} normalized images in {images_dir}")

    def estimate_cameras_and_sparse(self, ctx: ReconstructionContext) -> None:
        colmap_bin = shutil.which("colmap")
        assert colmap_bin is not None

        images_dir: Path = ctx.extra["images_dir"]
        db_path = ctx.workspace_dir / "database.db"
        sparse_root = ctx.workspace_dir / "sparse"
        sparse_root.mkdir(parents=True, exist_ok=True)

        preset = _PROFILE_LIMITS.get(ctx.settings.profile, _PROFILE_LIMITS["balanced_cpu"])
        use_gpu = "1" if self.capabilities.cuda_available else "0"
        cpu_threads = str(max(1, min(8, self.capabilities.cpu_cores)))

        # 1. Feature Extraction
        ctx.on_stage("camera_alignment", 35.0, "Extracting SIFT visual features")
        self._run_cmd(
            ctx,
            [
                colmap_bin,
                "feature_extractor",
                "--database_path",
                str(db_path),
                "--image_path",
                str(images_dir),
                "--ImageReader.camera_model",
                ctx.settings.camera_model,
                "--ImageReader.single_camera",
                "1" if ctx.settings.single_camera else "0",
                "--SiftExtraction.use_gpu",
                use_gpu,
                "--SiftExtraction.num_threads",
                cpu_threads,
                "--SiftExtraction.max_image_size",
                str(preset["max_image_size"]),
                "--SiftExtraction.max_num_features",
                str(preset["max_num_features"]),
            ],
            step_label="feature_extractor",
        )

        ctx.check_canceled()

        # 2. Feature Matching
        ctx.on_stage("camera_alignment", 46.0, "Matching features across overlapping views")
        matcher_cmd = (
            "sequential_matcher"
            if ctx.settings.matcher_type == "sequential"
            else "exhaustive_matcher"
        )
        self._run_cmd(
            ctx,
            [
                colmap_bin,
                matcher_cmd,
                "--database_path",
                str(db_path),
                "--SiftMatching.use_gpu",
                use_gpu,
                "--SiftMatching.num_threads",
                cpu_threads,
            ],
            step_label=matcher_cmd,
        )

        ctx.check_canceled()

        # 3. Incremental Structure-from-Motion
        ctx.on_stage("sparse_reconstruction", 55.0, "Running incremental Structure-from-Motion")
        self._run_cmd(
            ctx,
            [
                colmap_bin,
                "mapper",
                "--database_path",
                str(db_path),
                "--image_path",
                str(images_dir),
                "--output_path",
                str(sparse_root),
                "--Mapper.num_threads",
                cpu_threads,
                "--Mapper.min_num_matches",
                "10",
            ],
            step_label="mapper",
        )

        # Pick largest reconstructed sparse sub-model
        candidate_models = sorted(
            [p for p in sparse_root.iterdir() if p.is_dir() and (p / "images.bin").is_file()],
            key=lambda p: (p / "points3D.bin").stat().st_size
            if (p / "points3D.bin").is_file()
            else 0,
            reverse=True,
        )
        if not candidate_models:
            raise ReconstructionError(
                "COLMAP Structure-from-Motion could not register enough overlapping views to build a sparse model. "
                "Ensure photographs share sufficient texture and 60–80% visual overlap."
            )

        best_model = candidate_models[0]
        ctx.extra["sparse_model_dir"] = best_model

        # 4. Export sparse PLY & TXT camera/point tables
        sparse_txt_dir = ctx.workspace_dir / "sparse_txt"
        sparse_txt_dir.mkdir(parents=True, exist_ok=True)
        self._run_cmd(
            ctx,
            [
                colmap_bin,
                "model_converter",
                "--input_path",
                str(best_model),
                "--output_path",
                str(sparse_txt_dir),
                "--output_type",
                "TXT",
            ],
            step_label="model_converter_txt",
        )

        sparse_ply_path = ctx.workspace_dir / "sparse.ply"
        self._run_cmd(
            ctx,
            [
                colmap_bin,
                "model_converter",
                "--input_path",
                str(best_model),
                "--output_path",
                str(sparse_ply_path),
                "--output_type",
                "PLY",
            ],
            step_label="model_converter_ply",
        )

        poses, sparse_point_count = parse_colmap_txt_model(
            txt_dir=sparse_txt_dir,
            filename_to_asset=ctx.extra["filename_map"],
        )

        if sparse_point_count == 0:
            raise ReconstructionError(
                "COLMAP registered cameras but triangulated 0 sparse 3D points."
            )

        ctx.outputs.sparse_ply_path = sparse_ply_path
        ctx.outputs.raw_point_cloud_ply_path = sparse_ply_path
        ctx.outputs.camera_poses = poses
        ctx.outputs.sparse_point_count = sparse_point_count
        ctx.extra["sparse_txt_dir"] = sparse_txt_dir
        ctx.log(
            f"Sparse model complete: {sum(1 for p in poses if p.registered)}/{len(poses)} "
            f"cameras registered, {sparse_point_count} sparse 3D points."
        )

    def run_dense_reconstruction(self, ctx: ReconstructionContext) -> None:
        colmap_bin = shutil.which("colmap")
        assert colmap_bin is not None

        images_dir: Path = ctx.extra["images_dir"]
        sparse_model_dir: Path = ctx.extra["sparse_model_dir"]
        dense_dir = ctx.workspace_dir / "dense"
        dense_dir.mkdir(parents=True, exist_ok=True)

        # Step 6: Image Undistortion (supported on both CPU and GPU)
        self._run_cmd(
            ctx,
            [
                colmap_bin,
                "image_undistorter",
                "--image_path",
                str(images_dir),
                "--input_path",
                str(sparse_model_dir),
                "--output_path",
                str(dense_dir),
                "--output_type",
                "COLMAP",
            ],
            step_label="image_undistorter",
        )

        if ctx.settings.point_cloud_density == "sparse":
            ctx.outputs.warnings.append(
                "Sparse-only profile selected; skipped dense stereo fusion."
            )
            return

        ctx.extra["dense_dir"] = dense_dir

        if not self.capabilities.supports_dense_stereo:
            dense_aligned = self._densify_with_aligned_neural_depths(ctx, dense_dir)
            if dense_aligned is not None:
                return
            msg = (
                "COLMAP dense stereo (patch_match_stereo) requires an NVIDIA CUDA GPU; "
                "completed CPU sparse SfM + undistortion and proceeding with Open3D processing on sparse triangulated points."
            )
            ctx.log(msg)
            ctx.outputs.warnings.append(msg)
            return

        ctx.check_canceled()
        ctx.on_stage("dense_reconstruction", 72.0, "Running CUDA dense patch-match stereo")
        self._run_cmd(
            ctx,
            [
                colmap_bin,
                "patch_match_stereo",
                "--workspace_path",
                str(dense_dir),
                "--workspace_format",
                "COLMAP",
                "--PatchMatchStereo.geom_consistency",
                "true",
            ],
            step_label="patch_match_stereo",
        )

        ctx.check_canceled()
        ctx.on_stage("dense_reconstruction", 78.0, "Fusing dense depth maps into point cloud")
        fused_ply = dense_dir / "fused.ply"
        self._run_cmd(
            ctx,
            [
                colmap_bin,
                "stereo_fusion",
                "--workspace_path",
                str(dense_dir),
                "--workspace_format",
                "COLMAP",
                "--input_type",
                "geometric",
                "--output_path",
                str(fused_ply),
            ],
            step_label="stereo_fusion",
        )

        if fused_ply.is_file():
            import open3d as o3d

            dense_pcd = o3d.io.read_point_cloud(str(fused_ply))
            dense_count = len(dense_pcd.points)
            if dense_count > 0:
                ctx.outputs.raw_point_cloud_ply_path = fused_ply
                ctx.outputs.dense_point_count = dense_count
                ctx.outputs.cuda_used = True
                ctx.log(f"Dense stereo fusion produced {dense_count} 3D points.")
            else:
                ctx.outputs.warnings.append(
                    "Dense stereo fusion produced 0 points; falling back to sparse SfM cloud."
                )

    def _build_colmap_camera_views(
        self,
        ctx: ReconstructionContext,
    ) -> list[dict[str, Any]]:
        """Collect undistorted/source images with COLMAP world-to-camera matrices for texture baking."""
        from app.services.mesh_texturing import _quat_xyzw_to_rot_matrix

        dense_dir: Path | None = ctx.extra.get("dense_dir")
        undist_dir = dense_dir / "images" if dense_dir else None
        src_dir: Path | None = ctx.extra.get("images_dir")

        views: list[dict[str, Any]] = []
        for pose in ctx.outputs.camera_poses:
            if not pose.registered:
                continue
            cand_path = None
            if undist_dir and (undist_dir / pose.filename).is_file():
                cand_path = undist_dir / pose.filename
            elif src_dir and (src_dir / pose.filename).is_file():
                cand_path = src_dir / pose.filename
            if cand_path is None:
                continue
            try:
                with Image.open(cand_path) as im:
                    im = ImageOps.exif_transpose(im).convert("RGB")
                    if pose.width > 0 and pose.height > 0 and im.size != (pose.width, pose.height):
                        im = im.resize((pose.width, pose.height), Image.Resampling.BILINEAR)
                    arr = np.asarray(im, dtype=np.uint8)
                R = _quat_xyzw_to_rot_matrix(pose.rotation_quaternion_xyzw)
                t = np.asarray(pose.translation, dtype=np.float64)
                cam_center_colmap = -R.T @ t
                views.append(
                    {
                        "filename": pose.filename,
                        "imageArray": arr,
                        "focalLengthPx": pose.focal_length_px or (1.05 * max(arr.shape[1], arr.shape[0])),
                        "rotationMatrix": R,
                        "translationVec": t,
                        "cameraCenterVec": cam_center_colmap,
                    }
                )
            except Exception:
                continue
        return views

    def _densify_with_aligned_neural_depths(
        self,
        ctx: ReconstructionContext,
        dense_dir: Path,
    ) -> Path | None:
        """Align monocular neural depth maps to COLMAP sparse 3D points on CPU-only hosts for dense building clouds."""
        sparse_ply = ctx.outputs.sparse_ply_path
        if sparse_ply is None or not sparse_ply.is_file():
            return None

        views = self._build_colmap_camera_views(ctx)
        if not views:
            return None

        endpoint = (os.getenv("AI_RECON_ENDPOINT") or "http://host.docker.internal:8009").rstrip("/")
        undist_dir = dense_dir / "images"
        src_dir: Path = ctx.extra.get("images_dir") or dense_dir

        try:
            import httpx
            import open3d as o3d

            sparse_pcd = o3d.io.read_point_cloud(str(sparse_ply))
            sparse_pts = np.asarray(sparse_pcd.points, dtype=np.float64)
            if len(sparse_pts) < 12:
                return None

            files_payload: list[tuple[str, tuple[str, bytes, str]]] = []
            ordered_views: list[dict[str, Any]] = []
            for v in views[:10]:
                fpath = undist_dir / v["filename"] if (undist_dir / v["filename"]).is_file() else src_dir / v["filename"]
                if not fpath.is_file():
                    continue
                files_payload.append(("files", (v["filename"], fpath.read_bytes(), "image/jpeg")))
                ordered_views.append(v)

            if not files_payload:
                return None

            ctx.on_stage(
                "dense_reconstruction",
                72.0,
                f"Aligning neural depth maps to {len(sparse_pts):,} COLMAP sparse anchors across {len(files_payload)} views...",
            )
            with httpx.Client(timeout=180.0) as client:
                resp = client.post(f"{endpoint}/infer_depths", files=files_payload)
                resp.raise_for_status()
                d_payload = resp.json()
        except Exception as exc:
            ctx.log(f"[COLMAP-AI-DENSE] Sidecar alignment unavailable ({exc}); continuing with sparse cloud.")
            return None

        depth_entries = d_payload.get("depths") or []
        if not depth_entries:
            return None

        all_pts: list[np.ndarray] = [sparse_pts]
        sparse_cols = (
            np.asarray(sparse_pcd.colors, dtype=np.float64)
            if sparse_pcd.has_colors()
            else np.full_like(sparse_pts, 0.7)
        )
        all_cols: list[np.ndarray] = [sparse_cols]
        all_nrms: list[np.ndarray] = [np.zeros_like(sparse_pts)]

        per_view_cap = max(14000, 95000 // max(1, len(depth_entries)))
        aligned_views = 0

        for idx, d_item in enumerate(depth_entries):
            if idx >= len(ordered_views):
                break
            view = ordered_views[idx]
            dw, dh = int(d_item["width"]), int(d_item["height"])
            raw_disp = zlib.decompress(base64.b64decode(d_item["dispNormZlibB64"]))
            disp_norm = np.frombuffer(raw_disp, dtype=np.float32).reshape(dh, dw).astype(np.float64)

            img_arr = view["imageArray"]
            ih, iw = img_arr.shape[:2]
            fx_orig = float(view["focalLengthPx"])
            sx = dw / max(1.0, float(iw))
            sy = dh / max(1.0, float(ih))
            fx = fx_orig * sx
            fy = fx_orig * sy
            cx, cy = dw * 0.5, dh * 0.5

            R = np.asarray(view["rotationMatrix"], dtype=np.float64)
            t = np.asarray(view["translationVec"], dtype=np.float64)
            cam_center = np.asarray(view["cameraCenterVec"], dtype=np.float64)

            # Project COLMAP sparse points into resized depth frame to fit metric scale+shift: 1/z = a*disp + b
            p_cam = (sparse_pts @ R.T) + t[None, :]
            z_s = p_cam[:, 2]
            in_front = z_s > 0.15
            u_s = (p_cam[:, 0] / np.maximum(z_s, 1e-4)) * fx + cx
            v_s = (p_cam[:, 1] / np.maximum(z_s, 1e-4)) * fy + cy
            valid_anchor = in_front & (u_s >= 1) & (u_s < dw - 1) & (v_s >= 1) & (v_s < dh - 1)
            if np.sum(valid_anchor) < 6:
                continue

            ui = np.round(u_s[valid_anchor]).astype(np.int32)
            vi = np.round(v_s[valid_anchor]).astype(np.int32)
            disp_samples = disp_norm[vi, ui]
            inv_z_samples = 1.0 / np.maximum(z_s[valid_anchor], 0.15)

            # Robust linear fit (least squares with MAD residual trimming)
            a, b = 1.0, 0.05
            if np.std(disp_samples) > 1e-3:
                A = np.stack([disp_samples, np.ones_like(disp_samples)], axis=1)
                coef, _, _, _ = np.linalg.lstsq(A, inv_z_samples, rcond=None)
                pred = coef[0] * disp_samples + coef[1]
                resid = np.abs(pred - inv_z_samples)
                inliers = resid <= max(float(np.median(resid)) * 2.2, 1e-3)
                if np.sum(inliers) >= 4:
                    coef, _, _, _ = np.linalg.lstsq(A[inliers], inv_z_samples[inliers], rcond=None)
                if coef[0] > 1e-4:
                    a, b = float(coef[0]), float(coef[1])
                else:
                    med_inv = float(np.median(inv_z_samples))
                    a, b = med_inv * 0.5, med_inv * 0.5
            else:
                med_inv = float(np.median(inv_z_samples))
                a, b = med_inv * 0.5, med_inv * 0.5

            inv_z_map = np.maximum(a * disp_norm + b, 1e-3)
            z_map = 1.0 / inv_z_map
            z_med_anchor = float(np.median(z_s[valid_anchor]))
            z_map = np.clip(z_map, z_med_anchor * 0.25, z_med_anchor * 3.5)

            yy, xx = np.mgrid[0:dh, 0:dw].astype(np.float64)
            X_c = (xx - cx) * z_map / fx
            Y_c = (yy - cy) * z_map / fy
            P_cam = np.stack([X_c, Y_c, z_map], axis=-1)

            # Grid gradient depth surface normals oriented toward camera
            dPx = np.gradient(P_cam, axis=1)
            dPy = np.gradient(P_cam, axis=0)
            N_cam = np.cross(dPy, dPx)
            flip_n = np.sum(N_cam * (-P_cam), axis=-1) < 0.0
            N_cam[flip_n] *= -1.0
            N_cam /= np.linalg.norm(N_cam, axis=-1, keepdims=True) + 1e-8

            gx = np.abs(np.gradient(z_map, axis=1))
            gy = np.abs(np.gradient(z_map, axis=0))
            grad_rel = np.hypot(gx, gy) / np.maximum(z_map, 1e-3)
            keep = (grad_rel < 0.28) & (disp_norm > 0.04)

            step = max(1, int(math.sqrt(max(1, int(np.sum(keep))) / per_view_cap)))
            ys_k, xs_k = np.where(keep[::step, ::step])
            ys_k = ys_k * step
            xs_k = xs_k * step
            if len(xs_k) == 0:
                continue

            P_sel = P_cam[ys_k, xs_k]
            N_sel = N_cam[ys_k, xs_k]
            P_world = (P_sel - t[None, :]) @ R
            N_world = N_sel @ R

            pil_resized = Image.fromarray(img_arr).resize((dw, dh), Image.Resampling.BILINEAR)
            rgb_d = np.asarray(pil_resized, dtype=np.float64) / 255.0
            C_sel = rgb_d[ys_k, xs_k]

            # Set sparse anchor points normal direction toward nearest camera too
            all_pts.append(P_world)
            all_cols.append(C_sel)
            all_nrms.append(N_world)
            aligned_views += 1

        if aligned_views == 0:
            return None

        import open3d as o3d

        # Orient the small initial sparse_pts normals toward first camera center so full cloud has consistent normals
        c0 = np.asarray(ordered_views[0]["cameraCenterVec"], dtype=np.float64)
        sp_nrm = c0[None, :] - sparse_pts
        sp_nrm /= np.linalg.norm(sp_nrm, axis=-1, keepdims=True) + 1e-8
        all_nrms[0] = sp_nrm

        merged_pts = np.vstack(all_pts)
        merged_cols = np.vstack(all_cols)
        merged_nrms = np.vstack(all_nrms)

        dense_ply = dense_dir / "dense_aligned.ply"
        out_pcd = o3d.geometry.PointCloud()
        out_pcd.points = o3d.utility.Vector3dVector(merged_pts)
        out_pcd.colors = o3d.utility.Vector3dVector(np.clip(merged_cols, 0.0, 1.0))
        out_pcd.normals = o3d.utility.Vector3dVector(merged_nrms)
        o3d.io.write_point_cloud(str(dense_ply), out_pcd)

        ctx.outputs.raw_point_cloud_ply_path = dense_ply
        ctx.outputs.dense_point_count = int(len(merged_pts))
        msg = (
            f"Aligned neural depth maps across {aligned_views} COLMAP-calibrated views to sparse anchors "
            f"({len(merged_pts):,} dense 3D points; CUDA patch_match unavailable on host)."
        )
        ctx.log(msg)
        ctx.outputs.warnings.append(msg)
        return dense_ply

    def post_process_geometry(self, ctx: ReconstructionContext) -> None:
        raw_ply = ctx.outputs.raw_point_cloud_ply_path
        if raw_ply is None or not raw_ply.is_file():
            raise ReconstructionError("No raw PLY point cloud available for Open3D post-processing.")

        # Preserve unmodified raw PLY separately
        raw_copy = ctx.workspace_dir / "raw_point_cloud.ply"
        if raw_ply.resolve() != raw_copy.resolve():
            shutil.copy2(raw_ply, raw_copy)
        ctx.outputs.raw_point_cloud_ply_path = raw_copy

        camera_views = self._build_colmap_camera_views(ctx)
        result = post_process_point_cloud(
            raw_ply_path=raw_copy,
            output_dir=ctx.workspace_dir,
            settings=ctx.settings,
            camera_views=camera_views or None,
        )

        ctx.outputs.processed_point_cloud_ply_path = result.processed_ply_path
        ctx.outputs.mesh_ply_path = result.mesh_ply_path
        ctx.outputs.mesh_glb_path = result.mesh_glb_path
        ctx.outputs.spatial_graph_json_path = result.spatial_graph_json_path
        ctx.outputs.gaussian_splat_ply_path = result.gaussian_splat_ply_path
        ctx.outputs.post_processed_point_count = result.processed_point_count
        ctx.outputs.statistical_removed = result.statistical_removed
        ctx.outputs.radius_removed = result.radius_removed
        ctx.outputs.removed_outlier_count = result.statistical_removed + result.radius_removed
        ctx.outputs.voxel_downsampled_from = result.voxel_downsampled_from
        ctx.outputs.voxel_downsampled_to = result.voxel_downsampled_to
        ctx.outputs.mesh_vertex_count = result.mesh_vertex_count
        ctx.outputs.mesh_triangle_count = result.mesh_triangle_count
        ctx.outputs.bounds = result.bounds
        ctx.outputs.scale_metadata = result.scale_metadata
        ctx.outputs.texture_stats = result.texture_stats
        ctx.outputs.extracted_components = result.extracted_components
        ctx.outputs.warnings.extend(result.warnings)

        ctx.log(
            f"Open3D post-processing complete: raw={result.raw_point_count}, "
            f"processed={result.processed_point_count}, outliers_removed={ctx.outputs.removed_outlier_count}."
        )

    def evaluate_quality(self, ctx: ReconstructionContext) -> None:
        total_duration = round(time.monotonic() - ctx.started_monotonic, 3)
        registered_count = sum(1 for p in ctx.outputs.camera_poses if p.registered)
        valid_count = len(ctx.valid_inputs)
        coverage = round((registered_count / valid_count), 4) if valid_count > 0 else 0.0

        if coverage < 0.7:
            ctx.outputs.warnings.append(
                f"Only {registered_count}/{valid_count} input images were registered by COLMAP."
            )

        observed = [
            f"{registered_count} registered camera poses via COLMAP Structure-from-Motion",
            f"{ctx.outputs.sparse_point_count} triangulated sparse 3D tie points",
        ]
        if ctx.outputs.dense_point_count > 0:
            observed.append(
                f"{ctx.outputs.dense_point_count} multi-view depth-fused dense points"
            )

        inferred = [
            f"Open3D statistical/radius filtering removed {ctx.outputs.removed_outlier_count} outlier points",
        ]
        if ctx.settings.estimate_normals:
            inferred.append("Estimated local surface normals via Open3D k-NN tangent planes")
        if ctx.outputs.mesh_triangle_count > 0:
            inferred.append(
                f"Poisson surface mesh ({ctx.outputs.mesh_triangle_count} triangles) interpolated from point cloud"
            )
        if ctx.outputs.scale_metadata and ctx.outputs.scale_metadata.status == "arbitrary":
            inferred.append("Unscaled relative scene coordinates (arbitrary scale)")

        ctx.outputs.quality_report = ReconstructionQualityReport(
            inputImageCount=len(ctx.inputs),
            validImageCount=valid_count,
            registeredImageCount=registered_count,
            cameraRegistrationCoverage=coverage,
            sparsePointCount=ctx.outputs.sparse_point_count,
            densePointCount=ctx.outputs.dense_point_count,
            postProcessedPointCount=ctx.outputs.post_processed_point_count,
            removedOutlierCount=ctx.outputs.removed_outlier_count,
            meshVertexCount=ctx.outputs.mesh_vertex_count,
            meshTriangleCount=ctx.outputs.mesh_triangle_count,
            processingDurationSec=total_duration,
            stageDurationsSec=ctx.stage_durations_sec,
            filteringStats=FilteringStats(
                statisticalRemoved=ctx.outputs.statistical_removed,
                radiusRemoved=ctx.outputs.radius_removed,
                voxelDownsampledFrom=ctx.outputs.voxel_downsampled_from,
                voxelDownsampledTo=ctx.outputs.voxel_downsampled_to,
            ),
            scaleStatus=(
                ctx.outputs.scale_metadata.status
                if ctx.outputs.scale_metadata
                else "arbitrary"
            ),
            cudaUsed=ctx.outputs.cuda_used,
            colmapVersion=self.capabilities.colmap_version,
            open3dVersion=self.capabilities.open3d_version,
            observedVsInferred=ObservedVsInferredSummary(
                observedGeometry=observed,
                inferredGeometry=inferred,
            ),
            warnings=ctx.outputs.warnings,
            generatedAt=datetime.now(timezone.utc),
        )
