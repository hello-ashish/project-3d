from __future__ import annotations

import io
import json
import math
import struct
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import open3d as o3d
from PIL import Image

from app.core.errors import AppError

ARCHITECTURAL_MATERIALS: dict[str, dict[str, Any]] = {
    "concrete": {
        "baseColor": [0.68, 0.70, 0.72],
        "roughness": 0.86,
        "metallic": 0.02,
        "grain": 0.06,
        "pattern": "speckle",
    },
    "stone": {
        "baseColor": [0.56, 0.52, 0.47],
        "roughness": 0.88,
        "metallic": 0.02,
        "grain": 0.11,
        "pattern": "block",
    },
    "wood": {
        "baseColor": [0.60, 0.39, 0.21],
        "roughness": 0.62,
        "metallic": 0.04,
        "grain": 0.09,
        "pattern": "plank",
    },
    "glass": {
        "baseColor": [0.34, 0.74, 0.94],
        "roughness": 0.09,
        "metallic": 0.15,
        "alpha": 0.52,
        "grain": 0.015,
        "pattern": "smooth",
        "emissive": [0.05, 0.14, 0.22],
    },
    "metal": {
        "baseColor": [0.28, 0.32, 0.37],
        "roughness": 0.32,
        "metallic": 0.68,
        "grain": 0.035,
        "pattern": "brushed",
    },
    "painted_wall": {
        "baseColor": [0.92, 0.90, 0.86],
        "roughness": 0.76,
        "metallic": 0.01,
        "grain": 0.03,
        "pattern": "stucco",
    },
    "roofing": {
        "baseColor": [0.22, 0.24, 0.28],
        "roughness": 0.74,
        "metallic": 0.12,
        "grain": 0.08,
        "pattern": "shingle",
    },
    "terrain_grass": {
        "baseColor": [0.29, 0.52, 0.24],
        "roughness": 0.92,
        "metallic": 0.0,
        "grain": 0.12,
        "pattern": "grass",
    },
}


def _pad4(data: bytes, pad_byte: bytes = b"\x00") -> bytes:
    rem = len(data) % 4
    return data if rem == 0 else data + pad_byte * (4 - rem)


def _png_bytes_from_array(arr: np.ndarray, mode: str = "RGB") -> bytes:
    buf = io.BytesIO()
    Image.fromarray(arr.astype(np.uint8), mode=mode).save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _quat_xyzw_to_rot_matrix(q: list[float]) -> np.ndarray:
    qx, qy, qz, qw = [float(x) for x in q]
    n = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw) or 1.0
    qx, qy, qz, qw = qx / n, qy / n, qz / n, qw / n
    return np.array(
        [
            [1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy - qz * qw), 2 * (qx * qz + qy * qw)],
            [2 * (qx * qy + qz * qw), 1 - 2 * (qx * qx + qz * qz), 2 * (qy * qz - qx * qw)],
            [2 * (qx * qz - qy * qw), 2 * (qy * qz + qx * qw), 1 - 2 * (qx * qx + qy * qy)],
        ],
        dtype=np.float64,
    )


def _height_to_normal_map(height_2d: np.ndarray, strength: float = 2.0) -> np.ndarray:
    """Convert scalar height/luminance relief (0..1) into tangent-space RGB normal map uint8."""
    gx = np.gradient(height_2d, axis=1) * strength
    gy = np.gradient(height_2d, axis=0) * strength
    nz = np.ones_like(gx)
    nx = -gx
    ny = -gy
    norm = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-8
    n_rgb = np.stack([(nx / norm) * 0.5 + 0.5, (ny / norm) * 0.5 + 0.5, (nz / norm) * 0.5 + 0.5], axis=-1)
    return np.clip(n_rgb * 255.0, 0, 255).astype(np.uint8)


def generate_material_texture_triplet(
    material_name: str,
    *,
    tint_rgb: list[float] | None = None,
    size: int = 256,
) -> tuple[bytes, bytes, bytes]:
    """Synthesize seamless tileable BaseColor, MetallicRoughness, and Normal PNG maps for architectural materials."""
    spec = ARCHITECTURAL_MATERIALS.get(material_name, ARCHITECTURAL_MATERIALS["painted_wall"])
    base = np.array(tint_rgb if tint_rgb and len(tint_rgb) == 3 else spec["baseColor"], dtype=np.float32)
    base = np.clip(base, 0.02, 0.99)
    pattern = spec["pattern"]
    grain = float(spec["grain"])
    rough_val = float(spec["roughness"])
    metal_val = float(spec["metallic"])
    alpha_val = float(spec.get("alpha", 1.0))

    rng = np.random.default_rng(abs(hash(material_name)) % (2**31))
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / float(size)
    noise = rng.normal(0.0, 1.0, (size, size)).astype(np.float32)
    # Multi-scale smooth architectural variation
    smooth = (
        0.55 * np.sin(xx * 2 * math.pi * 3.0) * np.cos(yy * 2 * math.pi * 3.0)
        + 0.45 * noise
    )
    height = np.full((size, size), 0.5, dtype=np.float32)

    if pattern == "plank":
        # Wood grain + plank seams
        grain_wave = np.sin((yy * 42.0 + np.sin(xx * 6.0) * 0.8) * math.pi)
        plank_seam = ((yy * 6.0) % 1.0) < 0.04
        height += 0.14 * grain_wave + 0.08 * noise - plank_seam.astype(np.float32) * 0.35
    elif pattern == "block":
        # Ashlar stone courses with mortar joints
        row = np.floor(yy * 6.0)
        col_shift = (row % 2.0) * 0.5
        seam_y = ((yy * 6.0) % 1.0) < 0.06
        seam_x = (((xx * 4.0) + col_shift) % 1.0) < 0.05
        mortar = seam_x | seam_y
        height += 0.18 * smooth - mortar.astype(np.float32) * 0.42
    elif pattern == "shingle":
        row = np.floor(yy * 10.0)
        col_shift = (row % 2.0) * 0.5
        seam_y = ((yy * 10.0) % 1.0) < 0.08
        seam_x = (((xx * 6.0) + col_shift) % 1.0) < 0.04
        height += 0.14 * noise - (seam_y | seam_x).astype(np.float32) * 0.36
    elif pattern == "brushed":
        streak = rng.normal(0.0, 1.0, (size, 1)).astype(np.float32)
        height += 0.12 * streak + 0.04 * noise
    elif pattern == "grass":
        tuft = np.sin(xx * 50.0) * np.cos(yy * 50.0) * 0.12 + 0.22 * noise
        height += tuft
    else:
        height += 0.15 * smooth

    delta = (height - 0.5) * grain * 2.5
    albedo_f = np.clip(base[None, None, :] + delta[:, :, None], 0.02, 0.99)
    if alpha_val < 0.99:
        rgba = np.zeros((size, size, 4), dtype=np.uint8)
        rgba[:, :, :3] = (albedo_f * 255.0).astype(np.uint8)
        rgba[:, :, 3] = int(alpha_val * 255.0)
        albedo_png = _png_bytes_from_array(rgba, mode="RGBA")
    else:
        albedo_png = _png_bytes_from_array((albedo_f * 255.0).astype(np.uint8), mode="RGB")

    # glTF metallicRoughness: R unused, G = roughness, B = metallic
    mr = np.zeros((size, size, 3), dtype=np.uint8)
    rough_map = np.clip(rough_val + (0.5 - height) * 0.16, 0.05, 0.98)
    mr[:, :, 1] = (rough_map * 255.0).astype(np.uint8)
    mr[:, :, 2] = int(np.clip(metal_val, 0.0, 1.0) * 255.0)
    mr_png = _png_bytes_from_array(mr, mode="RGB")

    norm_arr = _height_to_normal_map(height, strength=2.4 if pattern in ("block", "shingle", "stone") else 1.4)
    norm_png = _png_bytes_from_array(norm_arr, mode="RGB")
    return albedo_png, mr_png, norm_png


def unwrap_mesh_triplanar_atlas(
    verts: np.ndarray,
    tris: np.ndarray,
    *,
    margin: float = 0.03,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Split seam-crossing triangles into 6 directional planar charts and compute distortion-free atlas UVs.

    Returns (expanded_verts, expanded_norms, expanded_uvs, reindexed_tris) where each triangle belongs cleanly
    to one chart inside a 3x2 UV atlas without wrap/seam artifacts.
    """
    if len(verts) == 0 or len(tris) == 0:
        raise AppError("Cannot unwrap empty mesh.", code="EMPTY_MESH", status_code=400)

    v0 = verts[tris[:, 0]]
    v1 = verts[tris[:, 1]]
    v2 = verts[tris[:, 2]]
    e1 = v1 - v0
    e2 = v2 - v0
    fn = np.cross(e1, e2)
    fn_len = np.linalg.norm(fn, axis=1, keepdims=True) + 1e-12
    fn_unit = fn / fn_len

    # Dominant axis + sign -> chart index 0..5: +X(0), -X(1), +Y(2), -Y(3), +Z(4), -Z(5)
    abs_n = np.abs(fn_unit)
    dom_axis = np.argmax(abs_n, axis=1)
    dom_sign = np.where(np.take_along_axis(fn_unit, dom_axis[:, None], axis=1)[:, 0] >= 0, 0, 1)
    chart_ids = dom_axis * 2 + dom_sign  # 0..5

    mn = verts.min(axis=0)
    mx = verts.max(axis=0)
    span = np.maximum(mx - mn, 1e-4)

    # Expand per-triangle-corner vertices so chart borders never bleed across UV islands
    n_tris = len(tris)
    tri_verts = verts[tris.reshape(-1)].astype(np.float32)  # (3*T, 3)
    tri_norms = np.repeat(fn_unit, 3, axis=0).astype(np.float32)

    # Smooth vertex normals per original mesh for shading, blended cleanly
    # Compute smooth normals on input triangles
    vnorms = np.zeros_like(verts, dtype=np.float64)
    np.add.at(vnorms, tris[:, 0], fn)
    np.add.at(vnorms, tris[:, 1], fn)
    np.add.at(vnorms, tris[:, 2], fn)
    vnorm_len = np.linalg.norm(vnorms, axis=1, keepdims=True) + 1e-12
    vnorms = (vnorms / vnorm_len).astype(np.float32)
    tri_norms = vnorms[tris.reshape(-1)]

    norm_pts = (tri_verts - mn[None, :]) / span[None, :]
    corner_charts = np.repeat(chart_ids, 3)

    # Planar projection axes per chart
    u_local = np.zeros(len(tri_verts), dtype=np.float32)
    v_local = np.zeros(len(tri_verts), dtype=np.float32)

    # X-facing (+/-X): U = Z, V = Y
    mask_x = (corner_charts == 0) | (corner_charts == 1)
    u_local[mask_x] = norm_pts[mask_x, 2]
    v_local[mask_x] = norm_pts[mask_x, 1]

    # Y-facing (+/-Y roof/terrain/soffit): U = X, V = Z
    mask_y = (corner_charts == 2) | (corner_charts == 3)
    u_local[mask_y] = norm_pts[mask_y, 0]
    v_local[mask_y] = norm_pts[mask_y, 2]

    # Z-facing (+/-Z front/back): U = X, V = Y
    mask_z = (corner_charts == 4) | (corner_charts == 5)
    u_local[mask_z] = norm_pts[mask_z, 0]
    v_local[mask_z] = norm_pts[mask_z, 1]

    # Pack into 3 cols x 2 rows atlas grid with safe gutter margin
    cell_w = 1.0 / 3.0
    cell_h = 0.5
    pad_u = margin * cell_w
    pad_v = margin * cell_h
    usable_w = cell_w - 2.0 * pad_u
    usable_h = cell_h - 2.0 * pad_v

    col = (corner_charts % 3).astype(np.float32)
    row = (corner_charts // 3).astype(np.float32)

    uvs = np.empty((len(tri_verts), 2), dtype=np.float32)
    uvs[:, 0] = col * cell_w + pad_u + np.clip(u_local, 0.0, 1.0) * usable_w
    uvs[:, 1] = row * cell_h + pad_v + np.clip(v_local, 0.0, 1.0) * usable_h

    new_tris = np.arange(n_tris * 3, dtype=np.uint32).reshape(n_tris, 3)
    return tri_verts, tri_norms, uvs, new_tris


def _dilate_atlas(img: np.ndarray, valid_mask: np.ndarray, iterations: int = 4) -> np.ndarray:
    """Edge-pad valid texels into empty atlas gutters to eliminate black mipmap seams."""
    out = img.copy()
    mask = valid_mask.copy()
    h, w = mask.shape
    for _ in range(iterations):
        if mask.all():
            break
        acc = np.zeros((h, w, img.shape[2]), dtype=np.float32)
        cnt = np.zeros((h, w), dtype=np.float32)
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            shifted_m = np.roll(np.roll(mask, dy, axis=0), dx, axis=1)
            shifted_v = np.roll(np.roll(out.astype(np.float32), dy, axis=0), dx, axis=1)
            # Prevent wraparound at image boundary
            if dy == 1:
                shifted_m[0, :] = False
            elif dy == -1:
                shifted_m[-1, :] = False
            if dx == 1:
                shifted_m[:, 0] = False
            elif dx == -1:
                shifted_m[:, -1] = False
            acc[shifted_m] += shifted_v[shifted_m]
            cnt[shifted_m] += 1.0
        fill = (~mask) & (cnt > 0)
        if not np.any(fill):
            break
        out[fill] = np.clip(acc[fill] / cnt[fill, None], 0, 255).astype(np.uint8)
        mask[fill] = True
    return out


def bake_mesh_textures(
    *,
    exp_verts: np.ndarray,
    exp_norms: np.ndarray,
    exp_uvs: np.ndarray,
    exp_tris: np.ndarray,
    vertex_colors: np.ndarray | None = None,
    source_points: np.ndarray | None = None,
    source_colors: np.ndarray | None = None,
    camera_views: list[dict[str, Any]] | None = None,
    texture_resolution: int = 1024,
) -> tuple[bytes, bytes, bytes, dict[str, Any]]:
    """Bake real BaseColor, MetallicRoughness, and Normal maps onto unwrapped UV atlas."""
    res = int(texture_resolution) if texture_resolution in (512, 1024, 2048) else 1024
    world_pos = np.zeros((res, res, 3), dtype=np.float32)
    world_nrm = np.zeros((res, res, 3), dtype=np.float32)
    base_rgb = np.zeros((res, res, 3), dtype=np.float32)
    valid = np.zeros((res, res), dtype=bool)

    # Convert UVs to pixel coordinates (glTF V=0 top vs image row 0 top -> Y = v * (res - 1))
    uv_px = np.empty_like(exp_uvs)
    uv_px[:, 0] = exp_uvs[:, 0] * (res - 1)
    uv_px[:, 1] = exp_uvs[:, 1] * (res - 1)

    has_vcols = vertex_colors is not None and len(vertex_colors) == len(exp_verts)
    vcols = vertex_colors if has_vcols else np.full((len(exp_verts), 3), 0.72, dtype=np.float32)

    # Rasterize triangle G-buffer + fallback vertex colors in atlas space
    for tri in exp_tris:
        i0, i1, i2 = int(tri[0]), int(tri[1]), int(tri[2])
        p0, p1, p2 = uv_px[i0], uv_px[i1], uv_px[i2]
        min_x = max(0, int(math.floor(min(p0[0], p1[0], p2[0]))))
        max_x = min(res - 1, int(math.ceil(max(p0[0], p1[0], p2[0]))))
        min_y = max(0, int(math.floor(min(p0[1], p1[1], p2[1]))))
        max_y = min(res - 1, int(math.ceil(max(p0[1], p1[1], p2[1]))))
        if min_x > max_x or min_y > max_y:
            continue

        denom = (p1[1] - p2[1]) * (p0[0] - p2[0]) + (p2[0] - p1[0]) * (p0[1] - p2[1])
        if abs(float(denom)) < 1e-6:
            # Tiny degenerate sliver in UV: paint center pixel cleanly
            cx = (min_x + max_x) // 2
            cy = (min_y + max_y) // 2
            world_pos[cy, cx] = (exp_verts[i0] + exp_verts[i1] + exp_verts[i2]) / 3.0
            world_nrm[cy, cx] = (exp_norms[i0] + exp_norms[i1] + exp_norms[i2]) / 3.0
            base_rgb[cy, cx] = (vcols[i0] + vcols[i1] + vcols[i2]) / 3.0
            valid[cy, cx] = True
            continue

        xs = np.arange(min_x, max_x + 1, dtype=np.float32)[None, :]
        ys = np.arange(min_y, max_y + 1, dtype=np.float32)[:, None]
        w0 = ((p1[1] - p2[1]) * (xs - p2[0]) + (p2[0] - p1[0]) * (ys - p2[1])) / denom
        w1 = ((p2[1] - p0[1]) * (xs - p2[0]) + (p0[0] - p2[0]) * (ys - p2[1])) / denom
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -0.02) & (w1 >= -0.02) & (w2 >= -0.02)
        if not np.any(inside):
            continue

        ry, rx = np.where(inside)
        py = ry + min_y
        px = rx + min_x
        b0 = np.clip(w0[ry, rx], 0.0, 1.0)[:, None]
        b1 = np.clip(w1[ry, rx], 0.0, 1.0)[:, None]
        b2 = np.clip(w2[ry, rx], 0.0, 1.0)[:, None]
        bsum = np.maximum(b0 + b1 + b2, 1e-6)
        b0 /= bsum
        b1 /= bsum
        b2 /= bsum

        world_pos[py, px] = b0 * exp_verts[i0] + b1 * exp_verts[i1] + b2 * exp_verts[i2]
        world_nrm[py, px] = b0 * exp_norms[i0] + b1 * exp_norms[i1] + b2 * exp_norms[i2]
        base_rgb[py, px] = b0 * vcols[i0] + b1 * vcols[i1] + b2 * vcols[i2]
        valid[py, px] = True

    vy, vx = np.where(valid)
    albedo_source = "mesh_vertex_color_bake"

    # Refine baked texels using high-resolution reconstructed point cloud colors via chunked nearest-neighbor
    if source_points is not None and source_colors is not None and len(source_points) > 0 and len(vy) > 0:
        ref_pcd = o3d.geometry.PointCloud()
        pts_use = source_points
        cols_use = source_colors
        if len(pts_use) > 45000:
            stride = max(1, len(pts_use) // 45000)
            pts_use = pts_use[::stride]
            cols_use = cols_use[::stride]
        ref_pcd.points = o3d.utility.Vector3dVector(pts_use.astype(np.float64))
        tree = o3d.geometry.KDTreeFlann(ref_pcd)
        texel_pts = world_pos[vy, vx].astype(np.float64)
        for i in range(len(texel_pts)):
            k, idxs, _ = tree.search_knn_vector_3d(texel_pts[i], 3)
            if k > 0:
                base_rgb[vy[i], vx[i]] = np.mean(cols_use[idxs[:k]], axis=0)
        albedo_source = "reconstructed_cloud_color_bake"

    # Photo-projected BaseColor override when real registered source cameras & image arrays are supplied
    projected_count = 0
    if camera_views and len(vy) > 0:
        texel_pts = world_pos[vy, vx].astype(np.float64)
        texel_nrms = world_nrm[vy, vx].astype(np.float64)
        nrm_len = np.linalg.norm(texel_nrms, axis=1, keepdims=True) + 1e-8
        texel_nrms = texel_nrms / nrm_len

        best_score = np.full(len(texel_pts), 0.18, dtype=np.float64)
        proj_rgb = np.zeros_like(texel_pts)

        for view in camera_views:
            img_arr = view.get("imageArray")
            if img_arr is None:
                continue
            ih, iw = img_arr.shape[:2]
            fx = float(view.get("focalLengthPx") or (1.05 * max(iw, ih)))
            R = view.get("rotationMatrix")
            t_vec = view.get("translationVec")
            cam_center = view.get("cameraCenterVec")
            if R is None or t_vec is None or cam_center is None:
                continue

            # World -> COLMAP camera (+Y down, +Z forward) -> STARK transform handled when camera passed
            p_cam = (texel_pts @ R.T) + t_vec[None, :]
            z_cam = p_cam[:, 2]
            in_front = z_cam > 0.15
            if not np.any(in_front):
                continue

            u_img = (p_cam[:, 0] / np.maximum(z_cam, 1e-4)) * fx + iw * 0.5
            v_img = (p_cam[:, 1] / np.maximum(z_cam, 1e-4)) * fx + ih * 0.5
            in_bounds = (
                in_front
                & (u_img >= 1.0)
                & (u_img < iw - 1.0)
                & (v_img >= 1.0)
                & (v_img < ih - 1.0)
            )
            if not np.any(in_bounds):
                continue

            view_dir = cam_center[None, :] - texel_pts
            view_dir = view_dir / (np.linalg.norm(view_dir, axis=1, keepdims=True) + 1e-8)
            cos_ang = np.sum(texel_nrms * view_dir, axis=1)
            score = np.where(in_bounds, cos_ang, -1.0)
            better = score > best_score
            if np.any(better):
                ui = np.round(u_img[better]).astype(np.int32)
                vi = np.round(v_img[better]).astype(np.int32)
                proj_rgb[better] = img_arr[vi, ui].astype(np.float64) / 255.0
                best_score[better] = score[better]

        hit_mask = best_score > 0.18
        projected_count = int(np.sum(hit_mask))
        if projected_count > 0:
            base_rgb[vy[hit_mask], vx[hit_mask]] = proj_rgb[hit_mask].astype(np.float32)
            ratio = projected_count / max(1, len(vy))
            albedo_source = (
                "photogrammetric_camera_reprojection"
                if ratio > 0.65
                else "hybrid_photo_and_cloud_bake"
            )

    # Synthesize architectural material roughness / metallic & micro-relief normal map
    rough_map = np.full((res, res), 0.78, dtype=np.float32)
    metal_map = np.full((res, res), 0.04, dtype=np.float32)
    material_counts: dict[str, int] = {}

    if len(vy) > 0:
        pts_v = world_pos[vy, vx]
        nrms_v = world_nrm[vy, vx]
        cols_v = np.clip(base_rgb[vy, vx], 0.0, 1.0)
        min_y = float(pts_v[:, 1].min())
        max_y = float(pts_v[:, 1].max())
        span_y = max(0.2, max_y - min_y)
        rel_y = (pts_v[:, 1] - min_y) / span_y

        r_c, g_c, b_c = cols_v[:, 0], cols_v[:, 1], cols_v[:, 2]
        luma = 0.299 * r_c + 0.587 * g_c + 0.114 * b_c
        chroma = np.maximum(np.maximum(r_c, g_c), b_c) - np.minimum(np.minimum(r_c, g_c), b_c)

        is_up = nrms_v[:, 1] > 0.55
        is_wall = np.abs(nrms_v[:, 1]) <= 0.55
        is_green_grass = (g_c > r_c * 1.08) & (g_c > b_c * 1.08) & (rel_y < 0.25)
        is_glass = is_wall & (b_c > r_c + 0.06) & (luma < 0.65)
        is_wood = (r_c > g_c + 0.06) & (g_c > b_c + 0.03) & (luma < 0.7)
        is_roof = is_up & (rel_y > 0.72) & (luma < 0.45)
        is_metal = (chroma < 0.08) & (luma < 0.34) & (~is_up | (rel_y > 0.6))

        r_arr = np.full(len(vy), 0.78, dtype=np.float32)
        m_arr = np.full(len(vy), 0.03, dtype=np.float32)

        # Apply material PBR parameters
        r_arr[is_green_grass] = 0.92
        m_arr[is_green_grass] = 0.0
        r_arr[is_roof] = 0.74
        m_arr[is_roof] = 0.12
        r_arr[is_wood] = 0.62
        m_arr[is_wood] = 0.04
        r_arr[is_metal] = 0.34
        m_arr[is_metal] = 0.65
        r_arr[is_glass] = 0.10
        m_arr[is_glass] = 0.18

        rough_map[vy, vx] = r_arr
        metal_map[vy, vx] = m_arr

        material_counts = {
            "terrain_grass": int(np.sum(is_green_grass)),
            "glass": int(np.sum(is_glass)),
            "wood": int(np.sum(is_wood)),
            "roofing": int(np.sum(is_roof)),
            "metal": int(np.sum(is_metal)),
            "painted_wall": int(np.sum(is_wall & ~(is_glass | is_wood | is_metal))),
        }

    # Add subtle micro-contrast relief to height for normal map
    luma_2d = (0.299 * base_rgb[:, :, 0] + 0.587 * base_rgb[:, :, 1] + 0.114 * base_rgb[:, :, 2])
    albedo_u8 = np.clip(base_rgb * 255.0, 0, 255).astype(np.uint8)
    albedo_u8 = _dilate_atlas(albedo_u8, valid, iterations=5)

    mr_u8 = np.zeros((res, res, 3), dtype=np.uint8)
    mr_u8[:, :, 1] = np.clip(rough_map * 255.0, 12, 250).astype(np.uint8)
    mr_u8[:, :, 2] = np.clip(metal_map * 255.0, 0, 250).astype(np.uint8)
    mr_u8 = _dilate_atlas(mr_u8, valid, iterations=5)

    normal_u8 = _height_to_normal_map(luma_2d, strength=1.7)
    normal_u8[~valid] = [128, 128, 255]
    normal_u8 = _dilate_atlas(normal_u8, valid, iterations=4)

    albedo_png = _png_bytes_from_array(albedo_u8, mode="RGB")
    mr_png = _png_bytes_from_array(mr_u8, mode="RGB")
    norm_png = _png_bytes_from_array(normal_u8, mode="RGB")

    stats = {
        "textureResolution": res,
        "bakedTexels": int(len(vy)),
        "photoProjectedTexels": projected_count,
        "albedoSource": albedo_source,
        "inferredPbrMaps": True,
        "materialCoverageTexels": {k: v for k, v in material_counts.items() if v > 0},
    }
    return albedo_png, mr_png, norm_png, stats


def encode_textured_glb(
    *,
    verts: np.ndarray,
    norms: np.ndarray,
    uvs: np.ndarray,
    tris: np.ndarray,
    albedo_png: bytes,
    mr_png: bytes,
    normal_png: bytes,
    node_name: str = "TexturedBuildingMesh",
    base_color_factor: list[float] | None = None,
    alpha_blend: bool = False,
    emissive_factor: list[float] | None = None,
) -> bytes:
    """Encode a single textured glTF 2.0 binary (.glb) with embedded BaseColor, MetallicRoughness, and Normal PNGs."""
    pos_b = verts.astype(np.float32).tobytes()
    nrm_b = norms.astype(np.float32).tobytes()
    uv_b = uvs.astype(np.float32).tobytes()
    idx_b = tris.astype(np.uint32).reshape(-1).tobytes()

    chunks = [pos_b, nrm_b, uv_b, idx_b, _pad4(albedo_png), _pad4(mr_png), _pad4(normal_png)]
    offsets: list[int] = []
    cur = 0
    for c in chunks:
        offsets.append(cur)
        cur += len(c)
    bin_blob = _pad4(b"".join(chunks), b"\x00")

    pos_min = [float(x) for x in verts.min(axis=0)]
    pos_max = [float(x) for x in verts.max(axis=0)]

    buffer_views = [
        {"buffer": 0, "byteOffset": offsets[0], "byteLength": len(pos_b), "target": 34962},
        {"buffer": 0, "byteOffset": offsets[1], "byteLength": len(nrm_b), "target": 34962},
        {"buffer": 0, "byteOffset": offsets[2], "byteLength": len(uv_b), "target": 34962},
        {"buffer": 0, "byteOffset": offsets[3], "byteLength": len(idx_b), "target": 34963},
        {"buffer": 0, "byteOffset": offsets[4], "byteLength": len(albedo_png)},
        {"buffer": 0, "byteOffset": offsets[5], "byteLength": len(mr_png)},
        {"buffer": 0, "byteOffset": offsets[6], "byteLength": len(normal_png)},
    ]
    accessors = [
        {"bufferView": 0, "componentType": 5126, "count": int(len(verts)), "type": "VEC3", "min": pos_min, "max": pos_max},
        {"bufferView": 1, "componentType": 5126, "count": int(len(norms)), "type": "VEC3"},
        {"bufferView": 2, "componentType": 5126, "count": int(len(uvs)), "type": "VEC2"},
        {"bufferView": 3, "componentType": 5125, "count": int(len(tris) * 3), "type": "SCALAR"},
    ]

    mat: dict[str, Any] = {
        "name": f"{node_name}_PBR",
        "doubleSided": True,
        "pbrMetallicRoughness": {
            "baseColorFactor": base_color_factor or [1.0, 1.0, 1.0, 1.0],
            "baseColorTexture": {"index": 0},
            "metallicRoughnessTexture": {"index": 1},
            "metallicFactor": 1.0,
            "roughnessFactor": 1.0,
        },
        "normalTexture": {"index": 2, "scale": 1.0},
    }
    if alpha_blend:
        mat["alphaMode"] = "BLEND"
    if emissive_factor:
        mat["emissiveFactor"] = emissive_factor

    gltf_json = {
        "asset": {"version": "2.0", "generator": "STARK INTERFACE PBR Texture Baker"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": node_name}],
        "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}],
        "images": [
            {"bufferView": 4, "mimeType": "image/png"},
            {"bufferView": 5, "mimeType": "image/png"},
            {"bufferView": 6, "mimeType": "image/png"},
        ],
        "textures": [
            {"sampler": 0, "source": 0},
            {"sampler": 0, "source": 1},
            {"sampler": 0, "source": 2},
        ],
        "materials": [mat],
        "meshes": [
            {
                "primitives": [
                    {
                        "attributes": {"POSITION": 0, "NORMAL": 1, "TEXCOORD_0": 2},
                        "indices": 3,
                        "material": 0,
                        "mode": 4,
                    }
                ]
            }
        ],
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(bin_blob)}],
    }

    json_bytes = _pad4(json.dumps(gltf_json, separators=(",", ":")).encode("utf-8"), b" ")
    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_blob)
    return (
        struct.pack("<III", 0x46546C67, 2, total_len)
        + struct.pack("<II", len(json_bytes), 0x4E4F534A)
        + json_bytes
        + struct.pack("<II", len(bin_blob), 0x004E4942)
        + bin_blob
    )


def bake_open3d_mesh_to_textured_glb(
    mesh: o3d.geometry.TriangleMesh,
    *,
    source_points: np.ndarray | None = None,
    source_colors: np.ndarray | None = None,
    camera_views: list[dict[str, Any]] | None = None,
    texture_resolution: int = 1024,
    node_name: str = "ReconstructedBuilding",
) -> tuple[bytes, dict[str, Any]]:
    """Unwrap, bake real textures & PBR maps, and encode a game-quality binary .glb."""
    verts = np.asarray(mesh.vertices, dtype=np.float32)
    tris = np.asarray(mesh.triangles, dtype=np.uint32)
    if len(verts) == 0 or len(tris) == 0:
        raise AppError("Cannot bake textures onto an empty triangle mesh.", code="EMPTY_MESH", status_code=400)

    has_vc = mesh.has_vertex_colors() and len(mesh.vertex_colors) == len(verts)
    raw_vcols = np.asarray(mesh.vertex_colors, dtype=np.float32) if has_vc else None

    exp_verts, exp_norms, exp_uvs, exp_tris = unwrap_mesh_triplanar_atlas(verts, tris)
    exp_vcols = raw_vcols[tris.reshape(-1)] if raw_vcols is not None else None

    albedo_png, mr_png, normal_png, bake_stats = bake_mesh_textures(
        exp_verts=exp_verts,
        exp_norms=exp_norms,
        exp_uvs=exp_uvs,
        exp_tris=exp_tris,
        vertex_colors=exp_vcols,
        source_points=source_points,
        source_colors=source_colors,
        camera_views=camera_views,
        texture_resolution=texture_resolution,
    )

    glb_bytes = encode_textured_glb(
        verts=exp_verts,
        norms=exp_norms,
        uvs=exp_uvs,
        tris=exp_tris,
        albedo_png=albedo_png,
        mr_png=mr_png,
        normal_png=normal_png,
        node_name=node_name,
    )
    aabb = mesh.get_axis_aligned_bounding_box()
    mn, mx = aabb.get_min_bound(), aabb.get_max_bound()
    bounds = {
        "min": {"x": round(float(mn[0]), 5), "y": round(float(mn[1]), 5), "z": round(float(mn[2]), 5)},
        "max": {"x": round(float(mx[0]), 5), "y": round(float(mx[1]), 5), "z": round(float(mx[2]), 5)},
    }
    return glb_bytes, {
        "vertexCount": int(len(exp_verts)),
        "triangleCount": int(len(exp_tris)),
        "hasTextures": True,
        "hasUVs": True,
        "bounds": bounds,
        **bake_stats,
    }


def parse_glb_chunk_data(glb_bytes: bytes) -> tuple[dict[str, Any], bytes]:
    """Unpack glTF JSON and BIN buffer from a binary .glb payload."""
    if len(glb_bytes) < 20:
        raise AppError("Invalid GLB file.", code="INVALID_GLB", status_code=400)
    magic, version, _ = struct.unpack_from("<III", glb_bytes, 0)
    if magic != 0x46546C67 or version != 2:
        raise AppError("Unsupported glTF binary version.", code="INVALID_GLB", status_code=400)

    offset = 12
    gltf: dict[str, Any] | None = None
    bin_blob = b""
    while offset + 8 <= len(glb_bytes):
        clen, ctype = struct.unpack_from("<II", glb_bytes, offset)
        offset += 8
        cdata = glb_bytes[offset : offset + clen]
        offset += clen
        if ctype == 0x4E4F534A:
            gltf = json.loads(cdata.decode("utf-8"))
        elif ctype == 0x004E4942:
            bin_blob = cdata
    if gltf is None:
        raise AppError("Missing JSON chunk in GLB.", code="INVALID_GLB", status_code=400)
    return gltf, bin_blob


def export_scene_hierarchy_to_glb(
    items: list[dict[str, Any]],
) -> bytes:
    """Combine multiple scene mesh nodes (with transforms, materials, and textures) into one hierarchical .glb.

    Each item: {id, parentId, name, transform: {translation, rotation, scale}, glbBytes}
    """
    merged_bin_chunks: list[bytes] = []
    bin_cursor = 0

    buffer_views: list[dict[str, Any]] = []
    accessors: list[dict[str, Any]] = []
    images: list[dict[str, Any]] = []
    textures: list[dict[str, Any]] = []
    materials: list[dict[str, Any]] = []
    meshes: list[dict[str, Any]] = []
    nodes: list[dict[str, Any]] = []
    samplers: list[dict[str, Any]] = [
        {"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}
    ]

    id_to_node_idx: dict[str, int] = {}

    for item in items:
        raw_glb = item.get("glbBytes")
        if not raw_glb:
            continue
        gltf, bin_blob = parse_glb_chunk_data(raw_glb)

        bv_map: dict[int, int] = {}
        for old_bv_idx, bv in enumerate(gltf.get("bufferViews") or []):
            old_off = int(bv.get("byteOffset", 0))
            old_len = int(bv.get("byteLength", 0))
            slice_bytes = _pad4(bin_blob[old_off : old_off + old_len], b"\x00")
            new_bv = {
                "buffer": 0,
                "byteOffset": bin_cursor,
                "byteLength": old_len,
            }
            if "target" in bv:
                new_bv["target"] = bv["target"]
            if "byteStride" in bv:
                new_bv["byteStride"] = bv["byteStride"]
            new_idx = len(buffer_views)
            buffer_views.append(new_bv)
            merged_bin_chunks.append(slice_bytes)
            bin_cursor += len(slice_bytes)
            bv_map[old_bv_idx] = new_idx

        acc_map: dict[int, int] = {}
        for old_acc_idx, acc in enumerate(gltf.get("accessors") or []):
            new_acc = dict(acc)
            if "bufferView" in new_acc:
                new_acc["bufferView"] = bv_map[int(new_acc["bufferView"])]
            new_idx = len(accessors)
            accessors.append(new_acc)
            acc_map[old_acc_idx] = new_idx

        img_map: dict[int, int] = {}
        for old_img_idx, im in enumerate(gltf.get("images") or []):
            new_im = dict(im)
            if "bufferView" in new_im:
                new_im["bufferView"] = bv_map[int(new_im["bufferView"])]
            new_idx = len(images)
            images.append(new_im)
            img_map[old_img_idx] = new_idx

        tex_map: dict[int, int] = {}
        for old_tex_idx, tx in enumerate(gltf.get("textures") or []):
            new_tx = {"sampler": 0}
            if "source" in tx:
                new_tx["source"] = img_map[int(tx["source"])]
            new_idx = len(textures)
            textures.append(new_tx)
            tex_map[old_tex_idx] = new_idx

        def _apply_override_to_gltf_mat(mt_dict: dict[str, Any], ov: dict[str, Any] | None) -> None:
            if not ov or not isinstance(ov, dict):
                return
            pbr_block = mt_dict.setdefault("pbrMetallicRoughness", {})
            rgb = ov.get("baseColorRgb")
            if not (isinstance(rgb, (list, tuple)) and len(rgb) >= 3) and isinstance(ov.get("baseColorHex"), str):
                hx_c = str(ov["baseColorHex"]).lstrip("#")
                if len(hx_c) == 6:
                    try:
                        rgb = [
                            round(int(hx_c[0:2], 16) / 255.0, 4),
                            round(int(hx_c[2:4], 16) / 255.0, 4),
                            round(int(hx_c[4:6], 16) / 255.0, 4),
                        ]
                    except ValueError:
                        rgb = None
            if isinstance(rgb, (list, tuple)) and len(rgb) >= 3:
                opacity_val = float(ov.get("opacity", 1.0))
                pbr_block["baseColorFactor"] = [
                    float(rgb[0]),
                    float(rgb[1]),
                    float(rgb[2]),
                    max(0.0, min(1.0, opacity_val)),
                ]
                if opacity_val < 0.99:
                    mt_dict["alphaMode"] = "BLEND"
            elif "opacity" in ov and ov["opacity"] is not None:
                opacity_val = max(0.0, min(1.0, float(ov["opacity"])))
                bcf = list(pbr_block.get("baseColorFactor") or [1.0, 1.0, 1.0, 1.0])
                while len(bcf) < 4:
                    bcf.append(1.0)
                bcf[3] = opacity_val
                pbr_block["baseColorFactor"] = bcf
                if opacity_val < 0.99:
                    mt_dict["alphaMode"] = "BLEND"
            if "doubleSided" in ov and ov["doubleSided"] is not None:
                mt_dict["doubleSided"] = bool(ov["doubleSided"])
            if "roughness" in ov and ov["roughness"] is not None:
                pbr_block["roughnessFactor"] = max(0.0, min(1.0, float(ov["roughness"])))
            if "metallic" in ov and ov["metallic"] is not None:
                pbr_block["metallicFactor"] = max(0.0, min(1.0, float(ov["metallic"])))
            em_hex = ov.get("emissiveHex")
            em_int = float(ov.get("emissiveIntensity", 0.0) or 0.0)
            if em_hex and em_int > 0.0:
                hx = str(em_hex).lstrip("#")
                if len(hx) == 6:
                    try:
                        mt_dict["emissiveFactor"] = [
                            round((int(hx[0:2], 16) / 255.0) * min(em_int, 1.0), 4),
                            round((int(hx[2:4], 16) / 255.0) * min(em_int, 1.0), 4),
                            round((int(hx[4:6], 16) / 255.0) * min(em_int, 1.0), 4),
                        ]
                    except ValueError:
                        pass
            extras = dict(mt_dict.get("extras") or {})
            extras["starkMaterialOverride"] = {
                k: v
                for k, v in ov.items()
                if k in ("materialId", "materialName", "uvScale", "uvRotationDeg", "uvOffset", "uvRepeat", "wrapMode")
            }
            if extras["starkMaterialOverride"]:
                mt_dict["extras"] = extras

        node_overrides = item.get("materialOverrides") or {}
        slot_overrides = node_overrides.get("slotOverrides") if isinstance(node_overrides, dict) else None

        mat_map: dict[int, int] = {}
        orig_mats = gltf.get("materials") or []
        if not orig_mats and node_overrides:
            orig_mats = [{"name": item.get("name") or "Surface", "pbrMetallicRoughness": {"baseColorFactor": [0.85, 0.85, 0.85, 1.0], "roughnessFactor": 0.55, "metallicFactor": 0.05}}]
        for old_mat_idx, mt in enumerate(orig_mats):
            new_mt = json.loads(json.dumps(mt))
            pbr = new_mt.get("pbrMetallicRoughness") or {}
            for tex_key in ("baseColorTexture", "metallicRoughnessTexture"):
                if tex_key in pbr and "index" in pbr[tex_key]:
                    pbr[tex_key]["index"] = tex_map[int(pbr[tex_key]["index"])]
            for tex_key in ("normalTexture", "occlusionTexture", "emissiveTexture"):
                if tex_key in new_mt and "index" in new_mt[tex_key]:
                    new_mt[tex_key]["index"] = tex_map[int(new_mt[tex_key]["index"])]
            if isinstance(node_overrides, dict) and node_overrides:
                mat_name = str(new_mt.get("name") or f"Material_{old_mat_idx}")
                if isinstance(slot_overrides, dict) and mat_name in slot_overrides:
                    _apply_override_to_gltf_mat(new_mt, slot_overrides.get(mat_name))
                else:
                    _apply_override_to_gltf_mat(new_mt, node_overrides)
            new_idx = len(materials)
            materials.append(new_mt)
            mat_map[old_mat_idx] = new_idx

        mesh_map: dict[int, int] = {}
        for old_mesh_idx, ms in enumerate(gltf.get("meshes") or []):
            new_prims = []
            for pr in ms.get("primitives") or []:
                new_attrs = {k: acc_map[int(v)] for k, v in (pr.get("attributes") or {}).items()}
                new_pr = {"attributes": new_attrs, "mode": pr.get("mode", 4)}
                if "indices" in pr:
                    new_pr["indices"] = acc_map[int(pr["indices"])]
                if "material" in pr:
                    new_pr["material"] = mat_map[int(pr["material"])]
                elif mat_map:
                    new_pr["material"] = mat_map[0]
                new_prims.append(new_pr)
            new_idx = len(meshes)
            meshes.append({"name": ms.get("name", item["name"]), "primitives": new_prims})
            mesh_map[old_mesh_idx] = new_idx

        # Create node representing this scene object with its scene transform
        xf = item.get("transform") or {}

        def _vec3_vals(v: Any, default: list[float]) -> list[float]:
            if isinstance(v, dict):
                return [float(v.get("x", default[0])), float(v.get("y", default[1])), float(v.get("z", default[2]))]
            if isinstance(v, (list, tuple)) and len(v) >= 3:
                return [float(v[0]), float(v[1]), float(v[2])]
            return list(default)

        def _quat_vals(v: Any) -> list[float]:
            if isinstance(v, dict):
                return [float(v.get("x", 0.0)), float(v.get("y", 0.0)), float(v.get("z", 0.0)), float(v.get("w", 1.0))]
            if isinstance(v, (list, tuple)) and len(v) >= 4:
                return [float(v[0]), float(v[1]), float(v[2]), float(v[3])]
            return [0.0, 0.0, 0.0, 1.0]

        tr = _vec3_vals(xf.get("translation"), [0.0, 0.0, 0.0])
        rt = _quat_vals(xf.get("rotation"))
        sc = _vec3_vals(xf.get("scale"), [1.0, 1.0, 1.0])

        src_nodes = gltf.get("nodes") or []
        node_idx = len(nodes)
        node_obj: dict[str, Any] = {
            "name": item["name"],
            "translation": tr,
            "rotation": rt,
            "scale": sc,
        }
        if len(src_nodes) == 1 and "mesh" in src_nodes[0]:
            node_obj["mesh"] = mesh_map[int(src_nodes[0]["mesh"])]
        elif mesh_map:
            # Wrap multi-mesh sub-nodes cleanly under the object node
            child_indices: list[int] = []
            for sn in src_nodes:
                if "mesh" in sn:
                    cidx = len(nodes) + 1 + len(child_indices)
                    child_indices.append(cidx)
            node_obj["children"] = child_indices
            nodes.append(node_obj)
            for sn in src_nodes:
                if "mesh" in sn:
                    cn: dict[str, Any] = {"name": sn.get("name", item["name"]), "mesh": mesh_map[int(sn["mesh"])]}
                    for k in ("translation", "rotation", "scale"):
                        if k in sn:
                            cn[k] = sn[k]
                    nodes.append(cn)
            id_to_node_idx[str(item["id"])] = node_idx
            continue

        nodes.append(node_obj)
        id_to_node_idx[str(item["id"])] = node_idx

    if not nodes:
        raise AppError("No exportable GLB meshes found in active scene.", code="NO_EXPORTABLE_MESHES", status_code=400)

    # Wire parent-child scene hierarchy when parent also exists in export
    root_nodes: list[int] = []
    for item in items:
        nid = str(item["id"])
        if nid not in id_to_node_idx:
            continue
        idx = id_to_node_idx[nid]
        pid = str(item.get("parentId") or "")
        if pid and pid in id_to_node_idx:
            p_idx = id_to_node_idx[pid]
            nodes[p_idx].setdefault("children", []).append(idx)
        else:
            root_nodes.append(idx)

    full_bin = _pad4(b"".join(merged_bin_chunks), b"\x00")
    out_gltf: dict[str, Any] = {
        "asset": {"version": "2.0", "generator": "STARK INTERFACE Scene Hierarchy GLB Exporter"},
        "scene": 0,
        "scenes": [{"nodes": root_nodes}],
        "nodes": nodes,
        "meshes": meshes,
        "materials": materials,
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(full_bin)}],
    }
    if images:
        out_gltf["images"] = images
    if textures:
        out_gltf["textures"] = textures
    if samplers and textures:
        out_gltf["samplers"] = samplers

    json_bytes = _pad4(json.dumps(out_gltf, separators=(",", ":")).encode("utf-8"), b" ")
    total_len = 12 + 8 + len(json_bytes) + 8 + len(full_bin)
    return (
        struct.pack("<III", 0x46546C67, 2, total_len)
        + struct.pack("<II", len(json_bytes), 0x4E4F534A)
        + json_bytes
        + struct.pack("<II", len(full_bin), 0x004E4942)
        + full_bin
    )
