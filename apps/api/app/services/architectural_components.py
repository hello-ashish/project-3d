from __future__ import annotations

import io
import math
from collections import Counter
from typing import Any

import numpy as np
import open3d as o3d
from PIL import Image

from app.core.errors import AppError
from app.services.mesh_texturing import (
    ARCHITECTURAL_MATERIALS,
    bake_open3d_mesh_to_textured_glb,
    encode_textured_glb,
    generate_material_texture_triplet,
    parse_glb_chunk_data,
)

COMPONENT_DEFAULT_MATERIALS: dict[str, str] = {
    "exterior_wall": "painted_wall",
    "interior_wall": "painted_wall",
    "floor": "concrete",
    "ceiling": "painted_wall",
    "roof": "roofing",
    "window": "glass",
    "door": "wood",
    "balcony": "concrete",
    "railing": "metal",
    "column": "stone",
    "stairs": "concrete",
    "garage_door": "metal",
    "terrain": "terrain_grass",
}

COMPONENT_DISPLAY_NAMES: dict[str, str] = {
    "exterior_wall": "Exterior Wall",
    "interior_wall": "Interior Wall",
    "floor": "Floor Slab",
    "ceiling": "Ceiling Slab",
    "roof": "Roof Section",
    "window": "Window Assembly",
    "door": "Door Assembly",
    "balcony": "Balcony Deck",
    "railing": "Railing",
    "column": "Structural Column",
    "stairs": "Staircase",
    "garage_door": "Garage Door",
    "terrain": "Terrain Ground",
}


def _compute_bounds_from_pts(pts: np.ndarray) -> dict[str, Any]:
    mn = pts.min(axis=0)
    mx = pts.max(axis=0)
    return {
        "min": {"x": round(float(mn[0]), 4), "y": round(float(mn[1]), 4), "z": round(float(mn[2]), 4)},
        "max": {"x": round(float(mx[0]), 4), "y": round(float(mx[1]), 4), "z": round(float(mx[2]), 4)},
    }


def _infer_material_from_colors_and_type(
    component_type: str,
    colors: np.ndarray | None,
) -> tuple[str, list[float] | None]:
    default_mat = COMPONENT_DEFAULT_MATERIALS.get(component_type, "concrete")
    if colors is None or len(colors) == 0:
        return default_mat, None

    med = np.median(colors, axis=0)
    r, g, b = float(med[0]), float(med[1]), float(med[2])
    luma = 0.299 * r + 0.587 * g + 0.114 * b
    chroma = max(r, g, b) - min(r, g, b)
    tint = [round(r, 3), round(g, 3), round(b, 3)]

    if component_type == "terrain":
        if g > r * 1.07 and g > b * 1.07:
            return "terrain_grass", tint
        return "concrete", tint
    if component_type == "window":
        return "glass", tint
    if component_type in ("door", "garage_door"):
        if component_type == "door" and r > g + 0.05 and g > b + 0.02:
            return "wood", tint
        if chroma < 0.08 and luma < 0.48:
            return "metal", tint
        return default_mat, tint
    if component_type == "roof":
        if r > g + 0.08 and r > 0.35:
            return "roofing", tint
        return "roofing", tint
    if component_type in ("exterior_wall", "interior_wall", "column"):
        if r > g + 0.06 and g > b + 0.03 and luma < 0.65:
            return "wood", tint
        if chroma > 0.04 and luma > 0.62:
            return "painted_wall", tint
        if chroma < 0.07 and 0.35 <= luma <= 0.65:
            return "stone" if component_type == "column" else "concrete", tint
        return default_mat, tint
    return default_mat, tint


def _submesh_for_triangles(
    verts: np.ndarray,
    tris: np.ndarray,
    vcols: np.ndarray | None,
    tri_indices: np.ndarray,
) -> tuple[o3d.geometry.TriangleMesh, np.ndarray]:
    """Build an Open3D TriangleMesh centered at its bbox center from selected triangles."""
    sel_tris = tris[tri_indices]
    uniq_v, inverse = np.unique(sel_tris.reshape(-1), return_inverse=True)
    sub_verts_world = verts[uniq_v]
    center = (sub_verts_world.min(axis=0) + sub_verts_world.max(axis=0)) * 0.5
    local_verts = sub_verts_world - center
    local_tris = inverse.reshape(-1, 3)

    sub = o3d.geometry.TriangleMesh()
    sub.vertices = o3d.utility.Vector3dVector(local_verts)
    sub.triangles = o3d.utility.Vector3iVector(local_tris)
    if vcols is not None and len(vcols) == len(verts):
        sub.vertex_colors = o3d.utility.Vector3dVector(vcols[uniq_v])
    sub.compute_vertex_normals()
    return sub, center


def extract_architectural_components_from_mesh(
    mesh: o3d.geometry.TriangleMesh,
    *,
    texture_resolution: int = 1024,
    max_components: int = 16,
) -> list[dict[str, Any]]:
    """Segment a reconstructed building mesh into real, geometry-grounded editable architectural components.

    Never invents arbitrary components: only emits components with sufficient real triangle support.
    Returns list of dicts with: label, componentType, bounds, transform, parametric, glbBytes, stats.
    """
    verts = np.asarray(mesh.vertices, dtype=np.float64)
    tris = np.asarray(mesh.triangles, dtype=np.int64)
    if len(verts) < 12 or len(tris) < 12:
        return []

    vcols = np.asarray(mesh.vertex_colors, dtype=np.float64) if mesh.has_vertex_colors() else None
    if not mesh.has_triangle_normals():
        mesh.compute_triangle_normals()
    tri_norms = np.asarray(mesh.triangle_normals, dtype=np.float64)

    # Triangle centroids and RGB
    tri_pts = verts[tris].mean(axis=1)
    tri_cols = vcols[tris].mean(axis=1) if vcols is not None and len(vcols) == len(verts) else None

    bmin = verts.min(axis=0)
    bmax = verts.max(axis=0)
    extent = np.maximum(bmax - bmin, 1e-3)
    cx_all, _, cz_all = ((bmin + bmax) * 0.5).tolist()
    rel_y = (tri_pts[:, 1] - bmin[1]) / extent[1]
    ny = tri_norms[:, 1]
    nx = tri_norms[:, 0]
    nz = tri_norms[:, 2]

    # Classify each triangle structurally before spatial component clustering
    # Labels: terrain, roof, floor_ceiling, wall_px, wall_nx, wall_pz, wall_nz, interior, slope
    tri_kind = np.full(len(tris), "exterior_wall", dtype=object)

    for i in range(len(tris)):
        ny_i = float(ny[i])
        ry_i = float(rel_y[i])
        pt = tri_pts[i]
        col = tri_cols[i] if tri_cols is not None else None
        is_green = bool(col is not None and col[1] > col[0] * 1.08 and col[1] > col[2] * 1.08)

        # Horizontal / sloped surfaces
        if ny_i > 0.58:
            if ry_i < 0.17 or (ry_i < 0.28 and is_green):
                tri_kind[i] = "terrain"
            elif ry_i > 0.64:
                tri_kind[i] = "roof"
            else:
                tri_kind[i] = "floor"
            continue
        if ny_i < -0.58:
            if ry_i > 0.18:
                tri_kind[i] = "ceiling"
            else:
                tri_kind[i] = "terrain"
            continue
        if 0.28 <= ny_i <= 0.58 and ry_i > 0.62:
            tri_kind[i] = "roof"
            continue

        # Vertical facade surfaces -> group by outward radial orientation & glazed/door cues
        ax, az = abs(float(nx[i])), abs(float(nz[i]))
        dx_c = abs(float(pt[0]) - cx_all) / max(extent[0] * 0.5, 0.25)
        dz_c = abs(float(pt[2]) - cz_all) / max(extent[2] * 0.5, 0.25)
        is_interior = dx_c < 0.42 and dz_c < 0.42

        if col is not None:
            r_c, g_c, b_c = float(col[0]), float(col[1]), float(col[2])
            luma = 0.299 * r_c + 0.587 * g_c + 0.114 * b_c
            if (b_c > r_c + 0.08) and luma < 0.62 and 0.18 < ry_i < 0.88:
                tri_kind[i] = "window"
                continue
            if ry_i < 0.48 and luma < 0.30 and (r_c + g_c + b_c) > 0.05 and not is_interior:
                # Could be a recessed door or garage opening
                tri_kind[i] = "door_candidate"
                continue

        if is_interior and ry_i < 0.72:
            tri_kind[i] = "interior_wall"
        elif ax >= az:
            tri_kind[i] = "wall_east" if nx[i] >= 0 else "wall_west"
        else:
            tri_kind[i] = "wall_south" if nz[i] >= 0 else "wall_north"

    # Build connected triangle clusters using Open3D cluster_connected_triangles within each structural group
    min_tris_threshold = max(24, int(len(tris) * 0.008))
    candidates: list[dict[str, Any]] = []
    comp_tex_res = min(int(texture_resolution), 512)

    kind_order = [
        "terrain",
        "roof",
        "floor",
        "ceiling",
        "wall_north",
        "wall_south",
        "wall_east",
        "wall_west",
        "interior_wall",
        "window",
        "door_candidate",
    ]

    type_counters: Counter[str] = Counter()

    for raw_kind in kind_order:
        mask = np.where(tri_kind == raw_kind)[0]
        if len(mask) < min_tris_threshold:
            continue

        # Run connected component clustering inside this structural group so separate windows/walls/columns split
        sub_all = o3d.geometry.TriangleMesh()
        sub_all.vertices = o3d.utility.Vector3dVector(verts)
        sub_all.triangles = o3d.utility.Vector3iVector(tris[mask])
        tri_clusters, cluster_n_tris, _ = sub_all.cluster_connected_triangles()
        tri_clusters_np = np.asarray(tri_clusters, dtype=np.int64)
        cluster_sizes = np.asarray(cluster_n_tris, dtype=np.int64)

        # Sort clusters largest first; merge tiny fragments of the same large shell (roof/terrain/wall) into primary if needed
        sorted_cids = [int(c) for c in np.argsort(-cluster_sizes) if int(cluster_sizes[c]) >= min_tris_threshold]
        if not sorted_cids and len(mask) >= max(36, min_tris_threshold * 2):
            # Geometry is fragmented but collectively significant -> keep as single structural group
            sorted_cids = [-1]

        for cid in sorted_cids[:3]:
            if cid == -1:
                tri_indices = mask
            else:
                tri_indices = mask[tri_clusters_np == cid]
            if len(tri_indices) < min_tris_threshold:
                continue

            sub_mesh, center_world = _submesh_for_triangles(verts, tris, vcols, tri_indices)
            sub_pts_local = np.asarray(sub_mesh.vertices, dtype=np.float64)
            dims = np.maximum(sub_pts_local.max(axis=0) - sub_pts_local.min(axis=0), 0.04)
            dx, dy, dz = float(dims[0]), float(dims[1]), float(dims[2])
            min_horiz = min(dx, dz)
            max_horiz = max(dx, dz)

            # Refine semantic type from real geometry dimensions
            comp_type = raw_kind
            if raw_kind in ("wall_north", "wall_south", "wall_east", "wall_west"):
                if max_horiz < 0.85 and dy > 1.2:
                    comp_type = "column"
                elif 0.35 <= dy <= 1.25 and min_horiz < 0.28 and (float(center_world[1]) - bmin[1]) / extent[1] > 0.38:
                    comp_type = "railing"
                else:
                    comp_type = "exterior_wall"
            elif raw_kind == "door_candidate":
                if max_horiz >= 2.0 and dy >= 1.7:
                    comp_type = "garage_door"
                else:
                    comp_type = "door"
            elif raw_kind == "floor":
                # Check if peripheral slab overhang -> balcony
                dist_c = math.hypot(float(center_world[0]) - cx_all, float(center_world[2]) - cz_all)
                if dist_c > min(extent[0], extent[2]) * 0.36 and (float(center_world[1]) - bmin[1]) / extent[1] > 0.35:
                    comp_type = "balcony"
                else:
                    comp_type = "floor"

            # Infer material from cluster vertex colors
            cluster_cols = tri_cols[tri_indices] if tri_cols is not None else None
            material, tint_rgb = _infer_material_from_colors_and_type(comp_type, cluster_cols)

            type_counters[comp_type] += 1
            idx_num = type_counters[comp_type]
            direction_tag = ""
            if raw_kind.startswith("wall_") and comp_type == "exterior_wall":
                direction_tag = f" ({raw_kind.split('_')[1].title()})"
            base_title = COMPONENT_DISPLAY_NAMES.get(comp_type, comp_type.replace("_", " ").title())
            label = f"{base_title}{direction_tag}" if idx_num == 1 and direction_tag else f"{base_title} {idx_num}"

            glb_bytes, tex_stats = bake_open3d_mesh_to_textured_glb(
                sub_mesh,
                texture_resolution=comp_tex_res,
                node_name=label,
            )

            # Compute world bounds matching local mesh + center_world translation
            world_bounds = _compute_bounds_from_pts(sub_pts_local + center_world)
            tri_share = len(tri_indices) / float(len(tris))
            conf = round(min(0.95, 0.58 + tri_share * 0.65), 2)

            parametric = {
                "componentType": comp_type,
                "label": label,
                "width": round(dx, 3),
                "height": round(dy, 3),
                "thickness": round(dz, 3),
                "position": [round(float(v), 4) for v in center_world],
                "rotationDeg": [0.0, 0.0, 0.0],
                "material": material,
                "tintRgb": tint_rgb,
                "confidence": conf,
                "sourceEvidence": "reconstructed_geometry",
            }

            candidates.append(
                {
                    "label": label,
                    "componentType": comp_type,
                    "triangleCount": int(len(tri_indices)),
                    "vertexCount": int(len(sub_pts_local)),
                    "confidence": conf,
                    "bounds": world_bounds,
                    "localBounds": _compute_bounds_from_pts(sub_pts_local),
                    "transform": {
                        "translation": {
                            "x": round(float(center_world[0]), 4),
                            "y": round(float(center_world[1]), 4),
                            "z": round(float(center_world[2]), 4),
                        },
                        "rotation": {"x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0},
                        "scale": {"x": 1.0, "y": 1.0, "z": 1.0},
                    },
                    "parametric": parametric,
                    "glbBytes": glb_bytes,
                    "textureStats": tex_stats,
                }
            )
            if len(candidates) >= max_components:
                break
        if len(candidates) >= max_components:
            break

    return candidates


def _make_uv_box(
    cx: float,
    cy: float,
    cz: float,
    sx: float,
    sy: float,
    sz: float,
    uv_scale: float = 1.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Create a 24-vertex sharp-normal UV-mapped architectural box centered at (cx, cy, cz)."""
    hx, hy, hz = max(sx * 0.5, 0.005), max(sy * 0.5, 0.005), max(sz * 0.5, 0.005)
    # 6 faces x 4 corners
    faces = [
        # +Z front
        ([cx - hx, cy - hy, cz + hz], [cx + hx, cy - hy, cz + hz], [cx + hx, cy + hy, cz + hz], [cx - hx, cy + hy, cz + hz], [0, 0, 1], sx, sy),
        # -Z back
        ([cx + hx, cy - hy, cz - hz], [cx - hx, cy - hy, cz - hz], [cx - hx, cy + hy, cz - hz], [cx + hx, cy + hy, cz - hz], [0, 0, -1], sx, sy),
        # +X right
        ([cx + hx, cy - hy, cz + hz], [cx + hx, cy - hy, cz - hz], [cx + hx, cy + hy, cz - hz], [cx + hx, cy + hy, cz + hz], [1, 0, 0], sz, sy),
        # -X left
        ([cx - hx, cy - hy, cz - hz], [cx - hx, cy - hy, cz + hz], [cx - hx, cy + hy, cz + hz], [cx - hx, cy + hy, cz - hz], [-1, 0, 0], sz, sy),
        # +Y top
        ([cx - hx, cy + hy, cz + hz], [cx + hx, cy + hy, cz + hz], [cx + hx, cy + hy, cz - hz], [cx - hx, cy + hy, cz - hz], [0, 1, 0], sx, sz),
        # -Y bottom
        ([cx - hx, cy - hy, cz - hz], [cx + hx, cy - hy, cz - hz], [cx + hx, cy - hy, cz + hz], [cx - hx, cy - hy, cz + hz], [0, -1, 0], sx, sz),
    ]
    v_list: list[list[float]] = []
    n_list: list[list[float]] = []
    uv_list: list[list[float]] = []
    t_list: list[list[int]] = []
    for p0, p1, p2, p3, nrm, u_len, v_len in faces:
        base = len(v_list)
        v_list.extend([p0, p1, p2, p3])
        n_list.extend([nrm, nrm, nrm, nrm])
        us = max(0.25, u_len * uv_scale)
        vs = max(0.25, v_len * uv_scale)
        uv_list.extend([[0.0, 0.0], [us, 0.0], [us, vs], [0.0, vs]])
        t_list.append([base, base + 1, base + 2])
        t_list.append([base, base + 2, base + 3])
    return (
        np.array(v_list, dtype=np.float32),
        np.array(n_list, dtype=np.float32),
        np.array(uv_list, dtype=np.float32),
        np.array(t_list, dtype=np.uint32),
    )


def _merge_parts(
    parts: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]],
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    vs, ns, uvs, ts = [], [], [], []
    offset = 0
    for v, n, uv, t in parts:
        vs.append(v)
        ns.append(n)
        uvs.append(uv)
        ts.append(t + offset)
        offset += len(v)
    return np.vstack(vs), np.vstack(ns), np.vstack(uvs), np.vstack(ts)


def build_parametric_component_glb(spec: dict[str, Any]) -> tuple[bytes, dict[str, Any]]:
    """Build a crisp textured architectural GLB mesh for a parametric component centered at origin (0, 0, 0)."""
    comp_type = str(spec.get("componentType") or "exterior_wall")
    w = max(0.08, float(spec.get("width") or 2.4))
    h = max(0.08, float(spec.get("height") or 2.8))
    d = max(0.04, float(spec.get("thickness") or 0.25))
    mat_name = str(spec.get("material") or COMPONENT_DEFAULT_MATERIALS.get(comp_type, "concrete"))
    if mat_name not in ARCHITECTURAL_MATERIALS:
        mat_name = COMPONENT_DEFAULT_MATERIALS.get(comp_type, "concrete")
    tint_rgb = spec.get("tintRgb")
    label = str(spec.get("label") or COMPONENT_DISPLAY_NAMES.get(comp_type, "Architectural Component"))

    parts: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = []
    if comp_type == "window":
        ft = min(0.07, w * 0.08, h * 0.08)
        fd = max(d, 0.12)
        # Outer frame jambs + sill + header + center mullion + recessed glazing pane
        parts.append(_make_uv_box(0.0, h * 0.5 - ft * 0.5, 0.0, w, ft, fd))
        parts.append(_make_uv_box(0.0, -h * 0.5 + ft * 0.5, 0.0, w, ft * 1.3, fd * 1.18))
        parts.append(_make_uv_box(-w * 0.5 + ft * 0.5, 0.0, 0.0, ft, h - 2 * ft, fd))
        parts.append(_make_uv_box(w * 0.5 - ft * 0.5, 0.0, 0.0, ft, h - 2 * ft, fd))
        parts.append(_make_uv_box(0.0, 0.0, 0.0, ft * 0.7, h - 2 * ft, fd * 0.7))
        parts.append(_make_uv_box(0.0, 0.0, 0.0, max(0.1, w - 2 * ft), max(0.1, h - 2 * ft), fd * 0.28))
    elif comp_type == "door":
        ft = min(0.09, w * 0.09)
        fd = max(d, 0.14)
        # Frame + main leaf + brass handle + threshold
        parts.append(_make_uv_box(0.0, h * 0.5 - ft * 0.5, 0.0, w, ft, fd))
        parts.append(_make_uv_box(-w * 0.5 + ft * 0.5, 0.0, 0.0, ft, h, fd))
        parts.append(_make_uv_box(w * 0.5 - ft * 0.5, 0.0, 0.0, ft, h, fd))
        parts.append(_make_uv_box(0.0, -ft * 0.4, 0.0, max(0.2, w - 2 * ft), max(0.4, h - ft), fd * 0.45))
        parts.append(_make_uv_box(w * 0.34, -h * 0.04, fd * 0.32, 0.10, 0.035, 0.07))
    elif comp_type == "garage_door":
        slats = 4
        slat_h = (h - 0.08) / slats
        parts.append(_make_uv_box(0.0, h * 0.5 - 0.04, 0.0, w, 0.08, max(d, 0.18)))
        parts.append(_make_uv_box(-w * 0.5 + 0.05, 0.0, 0.0, 0.1, h, max(d, 0.18)))
        parts.append(_make_uv_box(w * 0.5 - 0.05, 0.0, 0.0, 0.1, h, max(d, 0.18)))
        for idx in range(slats):
            yc = -h * 0.5 + slat_h * (idx + 0.5)
            parts.append(_make_uv_box(0.0, yc, 0.0, max(0.4, w - 0.18), slat_h * 0.90, max(d * 0.55, 0.08)))
    elif comp_type == "column":
        # Base plinth + central shaft + top capital
        plinth_h = min(0.18, h * 0.12)
        parts.append(_make_uv_box(0.0, -h * 0.5 + plinth_h * 0.5, 0.0, w * 1.16, plinth_h, d * 1.16))
        parts.append(_make_uv_box(0.0, 0.0, 0.0, w, max(0.2, h - 2 * plinth_h), d))
        parts.append(_make_uv_box(0.0, h * 0.5 - plinth_h * 0.5, 0.0, w * 1.16, plinth_h, d * 1.16))
    elif comp_type == "stairs":
        steps = max(4, min(14, int(round(h / 0.18))))
        step_h = h / steps
        step_d = d / steps
        for s in range(steps):
            yc = -h * 0.5 + step_h * (s + 0.5)
            zc = -d * 0.5 + step_d * (s + 0.5)
            parts.append(_make_uv_box(0.0, yc, zc, w, step_h, step_d))
    elif comp_type == "railing":
        posts = max(2, min(8, int(round(w / 0.9)) + 1))
        parts.append(_make_uv_box(0.0, h * 0.5 - 0.03, 0.0, w, 0.06, max(d, 0.08)))
        parts.append(_make_uv_box(0.0, -h * 0.25, 0.0, w, 0.04, max(d * 0.7, 0.05)))
        for p in range(posts):
            px = 0.0 if posts == 1 else -w * 0.5 + 0.04 + (w - 0.08) * (p / float(posts - 1))
            parts.append(_make_uv_box(px, 0.0, 0.0, 0.06, h, max(d * 0.85, 0.06)))
    elif comp_type == "roof":
        # Stepped fascia + main pitched/tier cap
        fascia_h = min(0.22, h * 0.45)
        parts.append(_make_uv_box(0.0, -h * 0.5 + fascia_h * 0.5, 0.0, w, fascia_h, d))
        parts.append(_make_uv_box(0.0, fascia_h * 0.25, 0.0, w * 0.92, max(0.08, h - fascia_h), d * 0.92))
    else:
        # exterior_wall, interior_wall, floor, ceiling, balcony, terrain
        parts.append(_make_uv_box(0.0, 0.0, 0.0, w, h, d, uv_scale=0.65))

    verts, norms, uvs, tris = _merge_parts(parts)
    albedo_png, mr_png, norm_png = generate_material_texture_triplet(
        mat_name,
        tint_rgb=tint_rgb if isinstance(tint_rgb, list) else None,
        size=256,
    )
    mat_spec = ARCHITECTURAL_MATERIALS[mat_name]
    alpha_blend = mat_name == "glass"
    glb_bytes = encode_textured_glb(
        verts=verts,
        norms=norms,
        uvs=uvs,
        tris=tris,
        albedo_png=albedo_png,
        mr_png=mr_png,
        normal_png=norm_png,
        node_name=label,
        base_color_factor=[1.0, 1.0, 1.0, float(mat_spec.get("alpha", 1.0))],
        alpha_blend=alpha_blend,
        emissive_factor=mat_spec.get("emissive"),
    )
    bounds = _compute_bounds_from_pts(verts.astype(np.float64))
    meta = {
        "bounds": bounds,
        "triangleCount": int(len(tris)),
        "vertexCount": int(len(verts)),
        "material": mat_name,
        "inferredPbrMaps": True,
    }
    return glb_bytes, meta


def apply_material_to_glb(
    glb_bytes: bytes,
    material_name: str,
    *,
    tint_rgb: list[float] | None = None,
    texture_size: int = 256,
) -> bytes:
    """Re-skin an existing GLB's surface material cleanly without modifying its geometry, UVs, or topology."""
    if material_name not in ARCHITECTURAL_MATERIALS:
        raise AppError(
            f"Unsupported architectural material '{material_name}'.",
            code="INVALID_MATERIAL",
            status_code=400,
        )
    gltf, bin_blob = parse_glb_chunk_data(glb_bytes)
    meshes = gltf.get("meshes") or []
    if not meshes:
        raise AppError("GLB contains no mesh primitives.", code="INVALID_GLB", status_code=400)
    prim = meshes[0]["primitives"][0]
    attrs = prim.get("attributes") or {}

    def _read_accessor(acc_idx: int, dtype: np.dtype, cols: int) -> np.ndarray:
        acc = gltf["accessors"][acc_idx]
        bv = gltf["bufferViews"][acc["bufferView"]]
        off = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
        cnt = int(acc["count"])
        raw = bin_blob[off : off + cnt * np.dtype(dtype).itemsize * cols]
        arr = np.frombuffer(raw, dtype=dtype)
        return arr.reshape(cnt, cols) if cols > 1 else arr

    verts = _read_accessor(attrs["POSITION"], np.float32, 3)
    if "NORMAL" in attrs:
        norms = _read_accessor(attrs["NORMAL"], np.float32, 3)
    else:
        norms = np.tile(np.array([[0.0, 1.0, 0.0]], dtype=np.float32), (len(verts), 1))

    if "TEXCOORD_0" in attrs:
        uvs = _read_accessor(attrs["TEXCOORD_0"], np.float32, 2)
    else:
        # Tri-planar planar projection fallback so UVs are valid for tileable PBR maps
        span = np.maximum(verts.max(axis=0) - verts.min(axis=0), 0.1)
        uvs = np.stack([(verts[:, 0] + verts[:, 2]) * 0.5 / max(span[0], span[2]), verts[:, 1] / span[1]], axis=-1).astype(np.float32)

    idx_acc = gltf["accessors"][prim["indices"]]
    idx_dtype = np.uint16 if int(idx_acc.get("componentType", 5125)) == 5123 else np.uint32
    tris = _read_accessor(prim["indices"], idx_dtype, 1).astype(np.uint32).reshape(-1, 3)

    albedo_png, mr_png, norm_png = generate_material_texture_triplet(
        material_name,
        tint_rgb=tint_rgb,
        size=texture_size,
    )
    mat_spec = ARCHITECTURAL_MATERIALS[material_name]
    alpha_blend = material_name == "glass"
    node_name = str((gltf.get("nodes") or [{}])[0].get("name") or "MaterialEditedMesh")
    return encode_textured_glb(
        verts=verts,
        norms=norms,
        uvs=uvs,
        tris=tris,
        albedo_png=albedo_png,
        mr_png=mr_png,
        normal_png=norm_png,
        node_name=node_name,
        base_color_factor=[1.0, 1.0, 1.0, float(mat_spec.get("alpha", 1.0))],
        alpha_blend=alpha_blend,
        emissive_factor=mat_spec.get("emissive"),
    )


def glb_bytes_to_o3d_mesh(glb_bytes: bytes) -> o3d.geometry.TriangleMesh:
    """Decode a binary .glb mesh (including embedded BaseColor texture sampling) into an Open3D TriangleMesh."""
    gltf, bin_blob = parse_glb_chunk_data(glb_bytes)
    meshes = gltf.get("meshes") or []
    if not meshes:
        raise AppError("GLB contains no mesh geometry.", code="INVALID_GLB", status_code=400)
    prim = meshes[0]["primitives"][0]
    attrs = prim.get("attributes") or {}

    def _read_acc(acc_idx: int, dtype: np.dtype, cols: int) -> np.ndarray:
        acc = gltf["accessors"][acc_idx]
        bv = gltf["bufferViews"][acc["bufferView"]]
        off = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
        cnt = int(acc["count"])
        raw = bin_blob[off : off + cnt * np.dtype(dtype).itemsize * cols]
        arr = np.frombuffer(raw, dtype=dtype)
        return arr.reshape(cnt, cols) if cols > 1 else arr

    verts = _read_acc(attrs["POSITION"], np.float32, 3).astype(np.float64)
    idx_acc = gltf["accessors"][prim["indices"]]
    idx_dtype = np.uint16 if int(idx_acc.get("componentType", 5125)) == 5123 else np.uint32
    tris = _read_acc(prim["indices"], idx_dtype, 1).astype(np.int32).reshape(-1, 3)

    mesh = o3d.geometry.TriangleMesh()
    mesh.vertices = o3d.utility.Vector3dVector(verts)
    mesh.triangles = o3d.utility.Vector3iVector(tris)
    if "NORMAL" in attrs:
        norms = _read_acc(attrs["NORMAL"], np.float32, 3).astype(np.float64)
        if len(norms) == len(verts):
            mesh.vertex_normals = o3d.utility.Vector3dVector(norms)

    if "COLOR_0" in attrs:
        vcols = _read_acc(attrs["COLOR_0"], np.float32, 3).astype(np.float64)
        if len(vcols) == len(verts):
            mesh.vertex_colors = o3d.utility.Vector3dVector(np.clip(vcols, 0.0, 1.0))
    elif "TEXCOORD_0" in attrs and (gltf.get("materials") or []):
        # Sample embedded BaseColor PNG at vertex UVs for geometric/chromatic component classification
        uvs = _read_acc(attrs["TEXCOORD_0"], np.float32, 2)
        mat0 = gltf["materials"][int(prim.get("material", 0))]
        tex_info = ((mat0.get("pbrMetallicRoughness") or {}).get("baseColorTexture") or {})
        tex_idx = tex_info.get("index")
        if tex_idx is not None:
            img_idx = int(gltf["textures"][int(tex_idx)]["source"])
            img_def = gltf["images"][img_idx]
            bv = gltf["bufferViews"][int(img_def["bufferView"])]
            off = int(bv.get("byteOffset", 0))
            length = int(bv.get("byteLength", 0))
            pil_img = Image.open(io.BytesIO(bin_blob[off : off + length])).convert("RGB")
            arr = np.asarray(pil_img, dtype=np.float64) / 255.0
            h, w, _ = arr.shape
            px = np.clip((np.mod(uvs[:, 0], 1.0) * (w - 1)).astype(np.int32), 0, w - 1)
            py = np.clip((np.mod(uvs[:, 1], 1.0) * (h - 1)).astype(np.int32), 0, h - 1)
            mesh.vertex_colors = o3d.utility.Vector3dVector(arr[py, px])

    mesh.compute_vertex_normals()
    return mesh

