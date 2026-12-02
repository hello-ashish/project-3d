from __future__ import annotations

import base64
import io
import json
import math
import os
import zlib
from typing import Any

import numpy as np
import torch
from fastapi import FastAPI, File, Form, UploadFile
from PIL import Image, ImageOps
from scipy.ndimage import sobel
from transformers import AutoImageProcessor, AutoModelForDepthEstimation

MODEL_ID = os.getenv("AI_DEPTH_MODEL", "depth-anything/Depth-Anything-V2-Small-hf")
PORT = int(os.getenv("AI_RECON_PORT", "8009"))

app = FastAPI(title="STARK Neural AI 3D Reconstruction Sidecar", version="0.1.0")

_DEVICE: str | None = None
_PROCESSOR: Any = None
_MODEL: Any = None


def _get_device() -> str:
    global _DEVICE
    if _DEVICE is None:
        if torch.backends.mps.is_available():
            _DEVICE = "mps"
        elif torch.cuda.is_available():
            _DEVICE = "cuda"
        else:
            _DEVICE = "cpu"
    return _DEVICE


def _load_model() -> tuple[Any, Any, str]:
    global _PROCESSOR, _MODEL
    device = _get_device()
    if _PROCESSOR is None or _MODEL is None:
        _PROCESSOR = AutoImageProcessor.from_pretrained(MODEL_ID)
        _MODEL = AutoModelForDepthEstimation.from_pretrained(MODEL_ID)
        _MODEL.to(device)
        _MODEL.eval()
    return _PROCESSOR, _MODEL, device


def _euler_to_quat_xyzw(yaw_rad: float, pitch_rad: float) -> list[float]:
    # Y-axis yaw then X-axis pitch
    cy, sy = math.cos(yaw_rad * 0.5), math.sin(yaw_rad * 0.5)
    cp, sp = math.cos(pitch_rad * 0.5), math.sin(pitch_rad * 0.5)
    qx = cy * sp
    qy = sy * cp
    qz = -sy * sp
    qw = cy * cp
    return [round(qx, 6), round(qy, 6), round(qz, 6), round(qw, 6)]


def _rot_yaw_pitch(yaw_rad: float, pitch_rad: float) -> np.ndarray:
    cy, sy = math.cos(yaw_rad), math.sin(yaw_rad)
    cp, sp = math.cos(pitch_rad), math.sin(pitch_rad)
    ry = np.array([[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]], dtype=np.float64)
    rx = np.array([[1.0, 0.0, 0.0], [0.0, cp, -sp], [0.0, sp, cp]], dtype=np.float64)
    return ry @ rx


def _depth_to_points(
    rgb: np.ndarray,
    disp_map: np.ndarray,
    *,
    max_points: int = 80000,
    z_near: float = 4.0,
    z_far: float = 16.0,
    drop_far_sky: bool = True,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict[str, float]]:
    """Convert predicted inverse-depth map + RGB image into clean COLMAP-frame 3D points + camera-oriented normals."""
    h, w = disp_map.shape
    disp = disp_map.astype(np.float64)
    p2, p98 = np.percentile(disp, [2.0, 98.0])
    span = max(float(p98 - p2), 1e-6)
    disp_norm = np.clip((disp - p2) / span, 0.0, 1.0)

    # Convert normalized disparity to metric-like perspective depth via inverse mapping
    inv_near = 1.0 / z_near
    inv_far = 1.0 / z_far
    inv_z = inv_far + disp_norm * (inv_near - inv_far)
    z_map = 1.0 / np.maximum(inv_z, 1e-4)

    # Full-grid 3D surface positions for exact analytical depth-surface normals
    fx = fy = 1.05 * float(max(w, h))
    cx, cy = w * 0.5, h * 0.5
    yy_full, xx_full = np.mgrid[0:h, 0:w].astype(np.float64)
    X_full = (xx_full - cx) * z_map / fx
    Y_full = (yy_full - cy) * z_map / fy
    Z_full = z_map
    P_full = np.stack([X_full, Y_full, Z_full], axis=-1)

    dP_dx = sobel(P_full, axis=1) / 8.0
    dP_dy = sobel(P_full, axis=0) / 8.0
    N_full = np.cross(dP_dy, dP_dx)
    # Orient all normals to face back toward camera center (0, 0, 0) in camera frame
    flip = np.sum(N_full * (-P_full), axis=-1) < 0.0
    N_full[flip] *= -1.0
    n_len = np.linalg.norm(N_full, axis=-1, keepdims=True) + 1e-8
    N_full = N_full / n_len

    # Suppress steep silhouette-edge flying pixels & distant sky backdrop
    gx = sobel(z_map, axis=1)
    gy = sobel(z_map, axis=0)
    grad_rel = np.hypot(gx, gy) / np.maximum(z_map, 1e-3)
    valid = grad_rel < 0.35
    if drop_far_sky:
        # Remove farthest 3% background (typically uniform sky/horizon)
        valid &= disp_norm > 0.03

    ys, xs = np.where(valid)
    if len(xs) == 0:
        ys, xs = np.mgrid[0:h, 0:w]
        xs = xs.reshape(-1)
        ys = ys.reshape(-1)

    if len(xs) > max_points:
        step = max(1, int(math.sqrt(len(xs) / max_points)))
        ys_grid, xs_grid = np.mgrid[0:h:step, 0:w:step]
        mask_sub = valid[::step, ::step]
        xs = xs_grid[mask_sub]
        ys = ys_grid[mask_sub]

    zs = z_map[ys, xs]
    pts = P_full[ys, xs]
    norms = N_full[ys, xs]
    cols = rgb[ys, xs].astype(np.float64) / 255.0

    stats = {
        "depthMinM": round(float(zs.min()), 3) if len(zs) else 0.0,
        "depthMaxM": round(float(zs.max()), 3) if len(zs) else 0.0,
        "depthMedianM": round(float(np.median(zs)), 3) if len(zs) else 0.0,
        "pointCount": int(len(pts)),
    }
    return pts, cols, norms, stats


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "modelId": MODEL_ID,
        "device": _get_device(),
        "loaded": _MODEL is not None,
    }


@app.post("/infer")
async def infer(
    files: list[UploadFile] = File(...),
    modelId: str = Form(default=MODEL_ID),
    aiAnalysis: str = Form(default=""),
) -> dict[str, Any]:
    processor, model, device = _load_model()

    analysis: dict[str, Any] = {}
    if aiAnalysis.strip():
        try:
            analysis = json.loads(aiAnalysis)
        except Exception:
            analysis = {}

    insights = analysis.get("perImageInsights") or []
    consistency = str(analysis.get("geometricConsistency") or "partial_overlap")

    # Select included views when AI analysis ran
    selected_indices: list[int] = []
    for idx in range(len(files)):
        if idx < len(insights):
            if insights[idx].get("includeInReconstruction", True):
                selected_indices.append(idx)
        else:
            selected_indices.append(idx)

    if not selected_indices:
        selected_indices = [0]

    # Limit multi-view fusion to up to 6 diverse-angle views on 8GB edge hardware
    if consistency == "synthetic_or_inconsistent":
        selected_indices = selected_indices[:1]
    else:
        # Sort by consistency score descending, then pick views separated by >= 20 deg yaw
        def _score_idx(i: int) -> float:
            return float(insights[i].get("consistencyScore", 0.5)) if i < len(insights) else 0.5

        def _yaw_idx(i: int) -> float:
            return float(insights[i].get("yawDegEstimate", 0.0)) if i < len(insights) else 0.0

        ranked = sorted(selected_indices, key=_score_idx, reverse=True)
        chosen: list[int] = []
        for idx_cand in ranked:
            yc = _yaw_idx(idx_cand)
            if not chosen or all(abs(((yc - _yaw_idx(k) + 180.0) % 360.0) - 180.0) >= 20.0 for k in chosen):
                chosen.append(idx_cand)
            if len(chosen) >= 6:
                break
        if len(chosen) < min(3, len(selected_indices)):
            for idx_cand in ranked:
                if idx_cand not in chosen:
                    chosen.append(idx_cand)
                if len(chosen) >= 6:
                    break
        selected_indices = chosen

    per_view_cap = 90000 if len(selected_indices) == 1 else max(22000, 120000 // len(selected_indices))

    all_pts: list[np.ndarray] = []
    all_cols: list[np.ndarray] = []
    all_nrms: list[np.ndarray] = []
    camera_poses: list[dict[str, Any]] = []
    depth_summaries: list[dict[str, Any]] = []

    # Read all uploaded bytes first
    raw_uploads: list[tuple[str, bytes]] = []
    for uf in files:
        raw_uploads.append((uf.filename or "image.jpg", await uf.read()))

    ref_width_span: float | None = None
    ref_y_ground: float | None = None

    for rank, idx in enumerate(selected_indices):
        fname, raw_bytes = raw_uploads[idx]
        with Image.open(io.BytesIO(raw_bytes)) as im:
            im = ImageOps.exif_transpose(im)
            if im.mode != "RGB":
                im = im.convert("RGB")
            # Cap inference resolution to keep aspect ratio sharp while fast on M1
            im.thumbnail((768, 768), Image.Resampling.BICUBIC)
            w, h = im.size
            rgb = np.asarray(im, dtype=np.uint8)
            inputs = processor(images=im, return_tensors="pt")
            inputs = {k: v.to(device) for k, v in inputs.items()}

        with torch.no_grad():
            outputs = model(**inputs)
            pred_depth = outputs.predicted_depth
            interp = torch.nn.functional.interpolate(
                pred_depth.unsqueeze(1),
                size=(h, w),
                mode="bicubic",
                align_corners=False,
            ).squeeze()
            disp_np = interp.detach().cpu().numpy()

        pts_cam, cols, nrms_cam, dstats = _depth_to_points(
            rgb,
            disp_np,
            max_points=per_view_cap,
            drop_far_sky=True,
        )

        # Normalize foreground center and ground baseline across views so multi-view facades align cleanly
        if len(pts_cam) >= 16:
            cx_med = float(np.median(pts_cam[:, 0]))
            cz_med = float(np.median(pts_cam[:, 2]))
            y_ground = float(np.percentile(pts_cam[:, 1], 92))
            x_span = max(0.5, float(np.percentile(pts_cam[:, 0], 90) - np.percentile(pts_cam[:, 0], 10)))
            if ref_width_span is None:
                ref_width_span = x_span
            if ref_y_ground is None:
                ref_y_ground = y_ground
            rel_scale = np.clip(ref_width_span / x_span, 0.75, 1.35) if len(selected_indices) > 1 else 1.0
            pts_centered = pts_cam.copy()
            pts_centered[:, 0] = (pts_centered[:, 0] - cx_med) * rel_scale
            pts_centered[:, 1] = (pts_centered[:, 1] - y_ground) * rel_scale + ref_y_ground
            pts_centered[:, 2] = (pts_centered[:, 2] - cz_med) * rel_scale
            pivot = np.array([cx_med, y_ground - ref_y_ground / rel_scale, cz_med], dtype=np.float64)
        else:
            pts_centered = pts_cam
            pivot = np.array([0.0, 0.0, 9.0], dtype=np.float64)

        insight = insights[idx] if idx < len(insights) else {}
        yaw_deg = float(insight.get("yawDegEstimate") or 0.0) if len(selected_indices) > 1 else 0.0
        pitch_deg = float(insight.get("pitchDegEstimate") or 0.0) if len(selected_indices) > 1 else 0.0
        yaw_rad = math.radians(yaw_deg)
        pitch_rad = math.radians(pitch_deg)

        rot = _rot_yaw_pitch(yaw_rad, pitch_rad)
        pts_world = pts_centered @ rot.T
        nrms_world = nrms_cam @ rot.T

        cam_center = (-pivot) @ rot.T
        all_pts.append(pts_world)
        all_cols.append(cols)
        all_nrms.append(nrms_world)

        fx = round(1.05 * float(max(w, h)), 2)
        camera_poses.append(
            {
                "imageId": idx + 1,
                "filename": fname,
                "width": w,
                "height": h,
                "focalLengthPx": fx,
                "rotationQuaternionXYZW": _euler_to_quat_xyzw(yaw_rad, pitch_rad),
                "translation": [round(float(x), 4) for x in pivot],
                "cameraCenter": [round(float(x), 4) for x in cam_center],
                "registered": True,
            }
        )
        depth_summaries.append({"filename": fname, "yawDeg": yaw_deg, **dstats})

    merged_pts = np.vstack(all_pts) if all_pts else np.zeros((0, 3), dtype=np.float64)
    merged_cols = np.vstack(all_cols) if all_cols else np.zeros((0, 3), dtype=np.float64)
    merged_nrms = np.vstack(all_nrms) if all_nrms else np.zeros((0, 3), dtype=np.float64)

    return {
        "modelId": MODEL_ID,
        "device": device,
        "points": np.round(merged_pts, 4).tolist(),
        "colors": np.round(merged_cols, 4).tolist(),
        "normals": np.round(merged_nrms, 4).tolist(),
        "cameraPoses": camera_poses,
        "depthSummary": {
            "viewsProcessed": len(selected_indices),
            "consistencyMode": consistency,
            "perView": depth_summaries,
        },
        "trackSummary": {
            "aiGuided": bool(analysis),
            "selectedIndices": selected_indices,
            "totalPoints": int(len(merged_pts)),
        },
    }


@app.post("/infer_depths")
async def infer_depths(files: list[UploadFile] = File(...)) -> dict[str, Any]:
    """Return compressed relative inverse-depth maps (0..1 float32) per uploaded view for COLMAP sparse-to-dense fusion."""
    processor, model, device = _load_model()
    maps: list[dict[str, Any]] = []
    for uf in files:
        raw_bytes = await uf.read()
        with Image.open(io.BytesIO(raw_bytes)) as im:
            im = ImageOps.exif_transpose(im)
            if im.mode != "RGB":
                im = im.convert("RGB")
            orig_w, orig_h = im.size
            im.thumbnail((512, 512), Image.Resampling.BICUBIC)
            w, h = im.size
            inputs = processor(images=im, return_tensors="pt")
            inputs = {k: v.to(device) for k, v in inputs.items()}

        with torch.no_grad():
            outputs = model(**inputs)
            pred_depth = outputs.predicted_depth
            interp = torch.nn.functional.interpolate(
                pred_depth.unsqueeze(1),
                size=(h, w),
                mode="bicubic",
                align_corners=False,
            ).squeeze()
            disp = interp.detach().cpu().numpy().astype(np.float32)

        p2, p98 = np.percentile(disp, [2.0, 98.0])
        span = max(float(p98 - p2), 1e-6)
        disp_norm = np.clip((disp - p2) / span, 0.0, 1.0).astype(np.float32)
        blob = base64.b64encode(zlib.compress(disp_norm.tobytes(), level=4)).decode("ascii")
        maps.append(
            {
                "filename": uf.filename or "image.jpg",
                "width": int(w),
                "height": int(h),
                "origWidth": int(orig_w),
                "origHeight": int(orig_h),
                "dispNormZlibB64": blob,
            }
        )
    return {"modelId": MODEL_ID, "device": device, "depths": maps}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=PORT)
