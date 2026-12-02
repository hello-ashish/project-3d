from __future__ import annotations

import copy
import json
import math
import struct
from typing import Any

import numpy as np

from app.core.errors import AppError

DEFAULT_ELEMENT_DIMENSIONS: dict[str, tuple[float, float, float]] = {
    "window": (1.20, 0.82, 0.12),
    "door": (0.72, 1.45, 0.12),
    "double_door": (1.40, 1.50, 0.12),
    "garage_door": (1.80, 1.25, 0.12),
    "floor": (4.40, 1.35, 2.70),
    "story": (4.40, 1.35, 2.70),
    "room": (3.00, 1.35, 2.50),
    "extension": (3.20, 1.35, 2.50),
    "terrace": (3.60, 0.90, 2.40),
    "pool": (3.20, 0.18, 1.80),
    "wall": (3.20, 1.45, 0.20),
    "roof": (4.80, 0.24, 3.20),
    "balcony": (2.20, 0.90, 1.05),
    "railing": (2.20, 0.85, 0.08),
    "pillar": (0.36, 1.45, 0.36),
    "column": (0.36, 1.45, 0.36),
    "stairs": (1.20, 1.05, 1.50),
    "canopy": (2.40, 0.18, 1.20),
    "pergola": (3.20, 0.22, 2.20),
    "slab": (3.60, 0.16, 2.60),
    "planter": (1.10, 0.55, 0.50),
    "table": (1.40, 0.72, 0.85),
    "chair": (0.54, 0.80, 0.54),
    "sofa": (1.90, 0.78, 0.85),
    "box": (1.00, 1.00, 1.00),
    "cylinder": (0.70, 1.40, 0.70),
    "sphere": (0.90, 0.90, 0.90),
    "cone": (0.90, 1.30, 0.90),
}

MATERIAL_DEFAULTS: dict[str, dict[str, Any]] = {
    "wood": {"color": [0.60, 0.38, 0.20], "metallic": 0.04, "roughness": 0.62},
    "oak": {"color": [0.68, 0.44, 0.22], "metallic": 0.04, "roughness": 0.58},
    "walnut": {"color": [0.40, 0.25, 0.15], "metallic": 0.04, "roughness": 0.58},
    "metal": {"color": [0.24, 0.28, 0.34], "metallic": 0.28, "roughness": 0.38},
    "steel": {"color": [0.62, 0.67, 0.74], "metallic": 0.35, "roughness": 0.30},
    "brass": {"color": [0.88, 0.72, 0.32], "metallic": 0.45, "roughness": 0.25},
    "glass": {"color": [0.34, 0.74, 0.96], "metallic": 0.08, "roughness": 0.12, "alpha": 0.62, "emissive": [0.06, 0.16, 0.26]},
    "water": {"color": [0.18, 0.68, 0.90], "metallic": 0.05, "roughness": 0.10, "alpha": 0.78, "emissive": [0.04, 0.15, 0.24]},
    "stone": {"color": [0.58, 0.55, 0.50], "metallic": 0.02, "roughness": 0.84},
    "concrete": {"color": [0.72, 0.74, 0.76], "metallic": 0.02, "roughness": 0.80},
    "plaster": {"color": [0.94, 0.92, 0.88], "metallic": 0.02, "roughness": 0.78},
    "fabric": {"color": [0.38, 0.48, 0.60], "metallic": 0.0, "roughness": 0.88},
    "foliage": {"color": [0.24, 0.58, 0.28], "metallic": 0.0, "roughness": 0.84},
}


def _pad4(data: bytes, pad_byte: bytes = b"\x00") -> bytes:
    rem = len(data) % 4
    return data if rem == 0 else data + pad_byte * (4 - rem)


def _box_mesh(
    cx: float,
    cy: float,
    cz: float,
    sx: float,
    sy: float,
    sz: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return 24-vertex box (positions, normals, indices) with crisp per-face normals."""
    hx, hy, hz = abs(sx) * 0.5, abs(sy) * 0.5, abs(sz) * 0.5
    faces = [
        # +Z front
        ([(-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)], (0.0, 0.0, 1.0)),
        # -Z back
        ([(hx, -hy, -hz), (-hx, -hy, -hz), (-hx, hy, -hz), (hx, hy, -hz)], (0.0, 0.0, -1.0)),
        # +X right
        ([(hx, -hy, hz), (hx, -hy, -hz), (hx, hy, -hz), (hx, hy, hz)], (1.0, 0.0, 0.0)),
        # -X left
        ([(-hx, -hy, -hz), (-hx, -hy, hz), (-hx, hy, hz), (-hx, hy, -hz)], (-1.0, 0.0, 0.0)),
        # +Y top
        ([(-hx, hy, hz), (hx, hy, hz), (hx, hy, -hz), (-hx, hy, -hz)], (0.0, 1.0, 0.0)),
        # -Y bottom
        ([(-hx, -hy, -hz), (hx, -hy, -hz), (hx, -hy, hz), (-hx, -hy, hz)], (0.0, -1.0, 0.0)),
    ]
    pos_list: list[tuple[float, float, float]] = []
    norm_list: list[tuple[float, float, float]] = []
    idx_list: list[int] = []
    for corners, normal in faces:
        base = len(pos_list)
        for vx, vy, vz in corners:
            pos_list.append((vx + cx, vy + cy, vz + cz))
            norm_list.append(normal)
        idx_list.extend([base, base + 1, base + 2, base, base + 2, base + 3])
    return (
        np.asarray(pos_list, dtype=np.float32),
        np.asarray(norm_list, dtype=np.float32),
        np.asarray(idx_list, dtype=np.uint32),
    )


def _cylinder_mesh(
    cx: float,
    cy: float,
    cz: float,
    r_top: float,
    r_bottom: float,
    height: float,
    segments: int = 20,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return cylinder/cone positions, normals, and triangle indices centered at (cx, cy, cz)."""
    hy = height * 0.5
    pos: list[tuple[float, float, float]] = []
    nrm: list[tuple[float, float, float]] = []
    idx: list[int] = []

    slope_y = (r_bottom - r_top) / max(1e-5, height)
    # Side quads
    for i in range(segments):
        a0 = (2.0 * math.pi * i) / segments
        a1 = (2.0 * math.pi * (i + 1)) / segments
        c0, s0 = math.cos(a0), math.sin(a0)
        c1, s1 = math.cos(a1), math.sin(a1)
        nx0, ny0, nz0 = _norm3(c0, slope_y, s0)
        nx1, ny1, nz1 = _norm3(c1, slope_y, s1)

        base = len(pos)
        pos.extend([
            (cx + r_bottom * c0, cy - hy, cz + r_bottom * s0),
            (cx + r_bottom * c1, cy - hy, cz + r_bottom * s1),
            (cx + r_top * c1, cy + hy, cz + r_top * s1),
            (cx + r_top * c0, cy + hy, cz + r_top * s0),
        ])
        nrm.extend([(nx0, ny0, nz0), (nx1, ny1, nz1), (nx1, ny1, nz1), (nx0, ny0, nz0)])
        idx.extend([base, base + 2, base + 1, base, base + 3, base + 2])

    # Top cap
    if r_top > 1e-4:
        tc = len(pos)
        pos.append((cx, cy + hy, cz))
        nrm.append((0.0, 1.0, 0.0))
        for i in range(segments):
            a = (2.0 * math.pi * i) / segments
            pos.append((cx + r_top * math.cos(a), cy + hy, cz + r_top * math.sin(a)))
            nrm.append((0.0, 1.0, 0.0))
        for i in range(segments):
            nxt = (i + 1) % segments
            idx.extend([tc, tc + 1 + nxt, tc + 1 + i])

    # Bottom cap
    if r_bottom > 1e-4:
        bc = len(pos)
        pos.append((cx, cy - hy, cz))
        nrm.append((0.0, -1.0, 0.0))
        for i in range(segments):
            a = (2.0 * math.pi * i) / segments
            pos.append((cx + r_bottom * math.cos(a), cy - hy, cz + r_bottom * math.sin(a)))
            nrm.append((0.0, -1.0, 0.0))
        for i in range(segments):
            nxt = (i + 1) % segments
            idx.extend([bc, bc + 1 + i, bc + 1 + nxt])

    return (
        np.asarray(pos, dtype=np.float32),
        np.asarray(nrm, dtype=np.float32),
        np.asarray(idx, dtype=np.uint32),
    )


def _sphere_mesh(
    cx: float,
    cy: float,
    cz: float,
    rx: float,
    ry: float,
    rz: float,
    rings: int = 12,
    sectors: int = 18,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    pos: list[tuple[float, float, float]] = []
    nrm: list[tuple[float, float, float]] = []
    idx: list[int] = []
    for r in range(rings + 1):
        phi = math.pi * r / rings
        sp, cp = math.sin(phi), math.cos(phi)
        for s in range(sectors + 1):
            theta = 2.0 * math.pi * s / sectors
            ct, st = math.cos(theta), math.sin(theta)
            nx, ny, nz = ct * sp, cp, st * sp
            pos.append((cx + rx * nx, cy + ry * ny, cz + rz * nz))
            nrm.append(_norm3(nx / max(1e-4, rx), ny / max(1e-4, ry), nz / max(1e-4, rz)))
    stride = sectors + 1
    for r in range(rings):
        for s in range(sectors):
            i0 = r * stride + s
            i1 = i0 + 1
            i2 = (r + 1) * stride + s
            i3 = i2 + 1
            idx.extend([i0, i2, i1, i1, i2, i3])
    return (
        np.asarray(pos, dtype=np.float32),
        np.asarray(nrm, dtype=np.float32),
        np.asarray(idx, dtype=np.uint32),
    )


def _gable_prism_mesh(
    cx: float,
    cy: float,
    cz: float,
    sx: float,
    sy: float,
    sz: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return pitched triangular prism roof spanning [-sx/2..sx/2], [-sy/2..sy/2], [-sz/2..sz/2]."""
    hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
    p_fl = (cx - hx, cy - hy, cz + hz)
    p_fr = (cx + hx, cy - hy, cz + hz)
    p_ft = (cx, cy + hy, cz + hz)
    p_bl = (cx - hx, cy - hy, cz - hz)
    p_br = (cx + hx, cy - hy, cz - hz)
    p_bt = (cx, cy + hy, cz - hz)

    tris = [
        (p_fl, p_fr, p_ft),  # front gable
        (p_br, p_bl, p_bt),  # back gable
        (p_fl, p_ft, p_bt),  # left slope 1
        (p_fl, p_bt, p_bl),  # left slope 2
        (p_fr, p_bt, p_ft),  # right slope 1
        (p_fr, p_br, p_bt),  # right slope 2
        (p_fl, p_bl, p_br),  # bottom 1
        (p_fl, p_br, p_fr),  # bottom 2
    ]
    pos: list[tuple[float, float, float]] = []
    nrm: list[tuple[float, float, float]] = []
    idx: list[int] = []
    for a, b, c in tris:
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        nx, ny, nz = _norm3(uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx)
        base = len(pos)
        pos.extend([a, b, c])
        nrm.extend([(nx, ny, nz)] * 3)
        idx.extend([base, base + 1, base + 2])
    return (
        np.asarray(pos, dtype=np.float32),
        np.asarray(nrm, dtype=np.float32),
        np.asarray(idx, dtype=np.uint32),
    )


def _norm3(x: float, y: float, z: float) -> tuple[float, float, float]:
    length = math.sqrt(x * x + y * y + z * z)
    if length < 1e-8:
        return (0.0, 1.0, 0.0)
    return (x / length, y / length, z / length)


def _combine_meshes(
    meshes: list[tuple[np.ndarray, np.ndarray, np.ndarray]],
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if not meshes:
        return _box_mesh(0.0, 0.0, 0.0, 1.0, 1.0, 1.0)
    all_pos: list[np.ndarray] = []
    all_nrm: list[np.ndarray] = []
    all_idx: list[np.ndarray] = []
    offset = 0
    for pos, nrm, idx in meshes:
        all_pos.append(pos)
        all_nrm.append(nrm)
        all_idx.append(idx + offset)
        offset += len(pos)
    return np.vstack(all_pos), np.vstack(all_nrm), np.concatenate(all_idx)


def _encode_multi_material_glb(
    parts: list[dict[str, Any]],
) -> tuple[bytes, dict[str, Any], int]:
    """Encode multi-primitive glTF 2.0 binary (.glb) from procedural mesh parts.

    Each part: {name, meshes: [(pos, nrm, idx), ...], material: {name, colorRgb, alpha?, metallic?, roughness?}}
    """
    bin_chunks: list[bytes] = []
    buffer_views: list[dict[str, Any]] = []
    accessors: list[dict[str, Any]] = []
    materials: list[dict[str, Any]] = []
    primitives: list[dict[str, Any]] = []

    byte_cursor = 0
    total_tris = 0
    global_min = np.array([math.inf, math.inf, math.inf], dtype=np.float64)
    global_max = np.array([-math.inf, -math.inf, -math.inf], dtype=np.float64)

    for mat_idx, part in enumerate(parts):
        pos, nrm, idx = _combine_meshes(part["meshes"])
        if len(pos) == 0 or len(idx) == 0:
            continue
        total_tris += len(idx) // 3
        p_min = pos.min(axis=0)
        p_max = pos.max(axis=0)
        global_min = np.minimum(global_min, p_min)
        global_max = np.maximum(global_max, p_max)

        pos_bytes = pos.astype(np.float32).tobytes()
        nrm_bytes = nrm.astype(np.float32).tobytes()
        abs_n = np.abs(nrm)
        uv = np.zeros((len(pos), 2), dtype=np.float32)
        y_dom = (abs_n[:, 1] >= abs_n[:, 0]) & (abs_n[:, 1] >= abs_n[:, 2])
        x_dom = (abs_n[:, 0] > abs_n[:, 1]) & (abs_n[:, 0] >= abs_n[:, 2])
        z_dom = ~(y_dom | x_dom)
        uv[y_dom, 0] = pos[y_dom, 0] * 0.5 + 0.5
        uv[y_dom, 1] = pos[y_dom, 2] * 0.5 + 0.5
        uv[x_dom, 0] = pos[x_dom, 2] * 0.5 + 0.5
        uv[x_dom, 1] = pos[x_dom, 1] * 0.5 + 0.5
        uv[z_dom, 0] = pos[z_dom, 0] * 0.5 + 0.5
        uv[z_dom, 1] = pos[z_dom, 1] * 0.5 + 0.5
        uv_bytes = uv.astype(np.float32).tobytes()
        idx_bytes = idx.astype(np.uint32).tobytes()

        pos_bv = len(buffer_views)
        buffer_views.append(
            {"buffer": 0, "byteOffset": byte_cursor, "byteLength": len(pos_bytes), "target": 34962}
        )
        bin_chunks.append(pos_bytes)
        byte_cursor += len(pos_bytes)

        nrm_bv = len(buffer_views)
        buffer_views.append(
            {"buffer": 0, "byteOffset": byte_cursor, "byteLength": len(nrm_bytes), "target": 34962}
        )
        bin_chunks.append(nrm_bytes)
        byte_cursor += len(nrm_bytes)

        uv_bv = len(buffer_views)
        buffer_views.append(
            {"buffer": 0, "byteOffset": byte_cursor, "byteLength": len(uv_bytes), "target": 34962}
        )
        bin_chunks.append(uv_bytes)
        byte_cursor += len(uv_bytes)

        idx_bv = len(buffer_views)
        buffer_views.append(
            {"buffer": 0, "byteOffset": byte_cursor, "byteLength": len(idx_bytes), "target": 34963}
        )
        bin_chunks.append(idx_bytes)
        byte_cursor += len(idx_bytes)

        pos_acc = len(accessors)
        accessors.append(
            {
                "bufferView": pos_bv,
                "componentType": 5126,
                "count": int(len(pos)),
                "type": "VEC3",
                "min": [float(x) for x in p_min],
                "max": [float(x) for x in p_max],
            }
        )
        nrm_acc = len(accessors)
        accessors.append(
            {
                "bufferView": nrm_bv,
                "componentType": 5126,
                "count": int(len(nrm)),
                "type": "VEC3",
            }
        )
        uv_acc = len(accessors)
        accessors.append(
            {
                "bufferView": uv_bv,
                "componentType": 5126,
                "count": int(len(uv)),
                "type": "VEC2",
            }
        )
        idx_acc = len(accessors)
        accessors.append(
            {
                "bufferView": idx_bv,
                "componentType": 5125,
                "count": int(len(idx)),
                "type": "SCALAR",
            }
        )

        mat_spec = part["material"]
        rgb = [float(max(0.0, min(1.0, c))) for c in mat_spec.get("colorRgb", [0.75, 0.78, 0.84])]
        alpha = float(max(0.05, min(1.0, mat_spec.get("alpha", 1.0))))
        mat_def: dict[str, Any] = {
            "name": mat_spec.get("name", f"Material_{mat_idx}"),
            "doubleSided": True,
            "pbrMetallicRoughness": {
                "baseColorFactor": [rgb[0], rgb[1], rgb[2], alpha],
                "metallicFactor": float(mat_spec.get("metallic", 0.08)),
                "roughnessFactor": float(mat_spec.get("roughness", 0.6)),
            },
        }
        if isinstance(mat_spec.get("emissive"), list) and len(mat_spec["emissive"]) == 3:
            mat_def["emissiveFactor"] = [float(x) for x in mat_spec["emissive"]]
        if alpha < 0.99:
            mat_def["alphaMode"] = "BLEND"

        real_mat_idx = len(materials)
        materials.append(mat_def)
        primitives.append(
            {
                "attributes": {"POSITION": pos_acc, "NORMAL": nrm_acc, "TEXCOORD_0": uv_acc},
                "indices": idx_acc,
                "material": real_mat_idx,
            }
        )

    if not primitives:
        raise AppError("Failed to generate procedural 3D geometry.", code="PROCEDURAL_GEOM_EMPTY", status_code=400)

    bin_blob = _pad4(b"".join(bin_chunks), b"\x00")
    gltf_json = {
        "asset": {"version": "2.0", "generator": "STARK INTERFACE Procedural 3D Designer"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": "ProceduralDesignElement"}],
        "materials": materials,
        "meshes": [{"primitives": primitives}],
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(bin_blob)}],
    }

    json_bytes = _pad4(json.dumps(gltf_json, separators=(",", ":")).encode("utf-8"), b" ")
    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_blob)
    glb_bytes = (
        struct.pack("<III", 0x46546C67, 2, total_len)
        + struct.pack("<II", len(json_bytes), 0x4E4F534A)
        + json_bytes
        + struct.pack("<II", len(bin_blob), 0x004E4942)
        + bin_blob
    )
    bounds = {
        "min": {
            "x": round(float(global_min[0]), 5),
            "y": round(float(global_min[1]), 5),
            "z": round(float(global_min[2]), 5),
        },
        "max": {
            "x": round(float(global_max[0]), 5),
            "y": round(float(global_max[1]), 5),
            "z": round(float(global_max[2]), 5),
        },
    }
    return glb_bytes, bounds, total_tris


def _resolve_material(
    color_rgb: list[float] | None,
    material_style: str | None,
    fallback_style: str,
) -> dict[str, Any]:
    style_key = (material_style or fallback_style).lower()
    base = dict(MATERIAL_DEFAULTS.get(style_key, MATERIAL_DEFAULTS["plaster"]))
    if color_rgb and len(color_rgb) == 3:
        base["color"] = [float(max(0.0, min(1.0, c))) for c in color_rgb]
    return {
        "name": f"Stark_{style_key.title()}",
        "colorRgb": base["color"],
        "metallic": base.get("metallic", 0.08),
        "roughness": base.get("roughness", 0.65),
        "alpha": base.get("alpha", 1.0),
        "emissive": base.get("emissive"),
    }


def build_procedural_design_glb(spec: dict[str, Any]) -> tuple[bytes, dict[str, Any], int]:
    """Generate a rich multi-material binary .glb for an architectural or 3D design element."""
    kind = str(spec.get("kind") or "box").lower().strip().replace(" ", "_")
    variant = str(spec.get("variant") or "modern").lower().strip()
    dims = spec.get("dimensions") or {}
    dw, dh, dd = DEFAULT_ELEMENT_DIMENSIONS.get(kind, (1.2, 1.2, 1.2))
    w = max(0.08, float(dims.get("width", dw) or dw))
    h = max(0.08, float(dims.get("height", dh) or dh))
    d = max(0.04, float(dims.get("depth", dd) or dd))
    panes = max(1, min(6, int(spec.get("panes", 2) or 2)))

    color_rgb = spec.get("colorRgb") if isinstance(spec.get("colorRgb"), list) else None
    mat_style = spec.get("materialStyle")
    frame_color = spec.get("frameColorRgb") if isinstance(spec.get("frameColorRgb"), list) else None

    parts: list[dict[str, Any]] = []

    if kind == "window":
        frame_t = min(0.075, min(w, h) * 0.12)
        sill_h = frame_t * 0.9
        frame_mat = _resolve_material(frame_color, "metal", "metal")
        glass_mat = _resolve_material(color_rgb, "glass", "glass")
        glass_mat["alpha"] = 0.45

        frame_meshes = [
            _box_mesh(0.0, h * 0.5 - frame_t * 0.5, 0.0, w, frame_t, d),  # top header
            _box_mesh(0.0, -h * 0.5 + sill_h * 0.5, d * 0.15, w + frame_t * 0.8, sill_h, d * 1.35),  # sill
            _box_mesh(-w * 0.5 + frame_t * 0.5, 0.0, 0.0, frame_t, h, d),  # left jamb
            _box_mesh(w * 0.5 - frame_t * 0.5, 0.0, 0.0, frame_t, h, d),  # right jamb
        ]
        # Vertical mullions for multi-pane modern window
        inner_w = max(0.1, w - 2.0 * frame_t)
        inner_h = max(0.1, h - frame_t - sill_h)
        for i in range(1, panes):
            mx = -inner_w * 0.5 + (inner_w * i) / panes
            frame_meshes.append(_box_mesh(mx, (frame_t - sill_h) * 0.0, 0.0, frame_t * 0.55, inner_h, d * 0.72))

        parts.append({"name": "WindowFrame", "meshes": frame_meshes, "material": frame_mat})
        parts.append(
            {
                "name": "WindowGlazing",
                "meshes": [_box_mesh(0.0, (sill_h - frame_t) * 0.25, 0.0, inner_w, inner_h, max(0.02, d * 0.28))],
                "material": glass_mat,
            }
        )

    elif kind in ("door", "double_door", "garage_door"):
        if kind == "garage_door":
            panel_mat = _resolve_material(color_rgb, mat_style or "metal", "metal")
            trim_mat = _resolve_material(frame_color or [0.16, 0.18, 0.22], "metal", "metal")
            frame_t = 0.07
            slat_count = 4
            slat_h = (h - frame_t) / slat_count
            door_meshes = [
                _box_mesh(0.0, -h * 0.5 + frame_t * 0.5 + slat_h * (i + 0.5), 0.0, w - 2 * frame_t, slat_h * 0.88, d * 0.65)
                for i in range(slat_count)
            ]
            trim_meshes = [
                _box_mesh(0.0, h * 0.5 - frame_t * 0.5, 0.0, w, frame_t, d),
                _box_mesh(-w * 0.5 + frame_t * 0.5, 0.0, 0.0, frame_t, h, d),
                _box_mesh(w * 0.5 - frame_t * 0.5, 0.0, 0.0, frame_t, h, d),
            ]
            parts.append({"name": "GaragePanels", "meshes": door_meshes, "material": panel_mat})
            parts.append({"name": "GarageFrame", "meshes": trim_meshes, "material": trim_mat})
        else:
            is_double = kind == "double_door" or variant == "double"
            frame_t = min(0.07, w * 0.08)
            frame_mat = _resolve_material(frame_color or [0.18, 0.20, 0.23], "metal", "metal")
            leaf_mat = _resolve_material(color_rgb, mat_style or "oak", "oak")
            hw_mat = _resolve_material(None, "brass", "brass")

            frame_meshes = [
                _box_mesh(0.0, h * 0.5 - frame_t * 0.5, 0.0, w, frame_t, d * 1.15),
                _box_mesh(-w * 0.5 + frame_t * 0.5, 0.0, 0.0, frame_t, h, d * 1.15),
                _box_mesh(w * 0.5 - frame_t * 0.5, 0.0, 0.0, frame_t, h, d * 1.15),
                _box_mesh(0.0, -h * 0.5 + 0.02, 0.0, w, 0.04, d * 1.25),  # threshold
            ]
            inner_w = max(0.2, w - 2 * frame_t)
            inner_h = max(0.3, h - frame_t - 0.04)
            leaf_meshes = []
            hw_meshes = []
            if is_double:
                lw = inner_w * 0.49
                leaf_meshes.append(_box_mesh(-inner_w * 0.255, 0.0, 0.0, lw, inner_h, d * 0.65))
                leaf_meshes.append(_box_mesh(inner_w * 0.255, 0.0, 0.0, lw, inner_h, d * 0.65))
                hw_meshes.append(_box_mesh(-0.07, -0.05, d * 0.45, 0.03, 0.16, 0.05))
                hw_meshes.append(_box_mesh(0.07, -0.05, d * 0.45, 0.03, 0.16, 0.05))
            else:
                leaf_meshes.append(_box_mesh(0.0, 0.0, 0.0, inner_w, inner_h, d * 0.65))
                hw_meshes.append(_box_mesh(inner_w * 0.36, -0.05, d * 0.45, 0.11, 0.03, 0.05))
                hw_meshes.append(_box_mesh(inner_w * 0.36, -0.05, -d * 0.45, 0.11, 0.03, 0.05))

            parts.append({"name": "DoorLeaf", "meshes": leaf_meshes, "material": leaf_mat})
            parts.append({"name": "DoorFrame", "meshes": frame_meshes, "material": frame_mat})
            parts.append({"name": "DoorHardware", "meshes": hw_meshes, "material": hw_mat})

    elif kind in ("balcony", "railing"):
        deck_h = min(0.14, h * 0.18)
        rail_h = max(0.55, h - deck_h)
        post_w = 0.05
        deck_mat = _resolve_material(color_rgb, mat_style or "concrete", "concrete")
        metal_mat = _resolve_material(frame_color or [0.18, 0.21, 0.25], "metal", "metal")
        glass_mat = _resolve_material(None, "glass", "glass")

        deck_meshes = [_box_mesh(0.0, -h * 0.5 + deck_h * 0.5, 0.0, w, deck_h, d)]
        post_meshes = [
            _box_mesh(0.0, h * 0.5 - 0.03, d * 0.5 - 0.03, w, 0.05, 0.06),  # front handrail
            _box_mesh(-w * 0.5 + 0.03, h * 0.5 - 0.03, 0.0, 0.06, 0.05, d),  # left handrail
            _box_mesh(w * 0.5 - 0.03, h * 0.5 - 0.03, 0.0, 0.06, 0.05, d),  # right handrail
        ]
        for px in (-w * 0.5 + post_w * 0.6, 0.0, w * 0.5 - post_w * 0.6):
            post_meshes.append(_box_mesh(px, -h * 0.5 + deck_h + rail_h * 0.5, d * 0.5 - 0.03, post_w, rail_h, post_w))
        glass_meshes = [
            _box_mesh(0.0, -h * 0.5 + deck_h + rail_h * 0.46, d * 0.5 - 0.03, max(0.2, w - 0.1), rail_h * 0.85, 0.02),
        ]
        if d > 0.25:
            glass_meshes.extend([
                _box_mesh(-w * 0.5 + 0.03, -h * 0.5 + deck_h + rail_h * 0.46, 0.0, 0.02, rail_h * 0.85, max(0.2, d - 0.1)),
                _box_mesh(w * 0.5 - 0.03, -h * 0.5 + deck_h + rail_h * 0.46, 0.0, 0.02, rail_h * 0.85, max(0.2, d - 0.1)),
            ])

        if kind == "balcony":
            parts.append({"name": "BalconySlab", "meshes": deck_meshes, "material": deck_mat})
        parts.append({"name": "BalconyRailing", "meshes": post_meshes, "material": metal_mat})
        parts.append({"name": "BalconyGlass", "meshes": glass_meshes, "material": glass_mat})

    elif kind in ("floor", "story", "room", "extension"):
        wall_mat = _resolve_material(color_rgb, mat_style or "plaster", "plaster")
        roof_mat = _resolve_material(frame_color or [0.22, 0.25, 0.30], "metal", "metal")
        trim_mat = _resolve_material([0.52, 0.36, 0.22], "oak", "oak")
        glass_mat = _resolve_material(None, "glass", "glass")

        slab_h = min(0.11, h * 0.10)
        roof_h = min(0.12, h * 0.11)
        body_h = max(0.35, h - slab_h - roof_h)
        wall_w = w * 0.94
        wall_d = d * 0.92
        body_cy = (slab_h - roof_h) * 0.5

        parts.append({
            "name": "StoryWalls",
            "meshes": [_box_mesh(0.0, body_cy, 0.0, wall_w, body_h, wall_d)],
            "material": wall_mat,
        })
        parts.append({
            "name": "StoryFloorAndRoof",
            "meshes": [
                _box_mesh(0.0, -h * 0.5 + slab_h * 0.5, 0.0, w, slab_h, d),
                _box_mesh(0.0, h * 0.5 - roof_h * 0.5, 0.0, w * 1.06, roof_h, d * 1.08),
            ],
            "material": roof_mat,
        })
        # Soffit trim under overhang + architectural front & back windows
        win_w = wall_w * 0.32
        win_h = body_h * 0.58
        fz = wall_d * 0.5 + 0.025
        bz = -wall_d * 0.5 - 0.025
        parts.append({
            "name": "StorySoffitTrim",
            "meshes": [_box_mesh(0.0, h * 0.5 - roof_h - 0.02, 0.0, w * 1.02, 0.04, d * 1.04)],
            "material": trim_mat,
        })
        parts.append({
            "name": "StoryWindows",
            "meshes": [
                _box_mesh(-wall_w * 0.24, body_cy, fz, win_w, win_h, 0.04),
                _box_mesh(wall_w * 0.24, body_cy, fz, win_w, win_h, 0.04),
                _box_mesh(0.0, body_cy, bz, wall_w * 0.55, win_h, 0.04),
            ],
            "material": glass_mat,
        })

    elif kind == "terrace":
        deck_mat = _resolve_material(color_rgb, mat_style or "oak", "oak")
        metal_mat = _resolve_material(frame_color or [0.22, 0.25, 0.30], "metal", "metal")
        glass_mat = _resolve_material(None, "glass", "glass")
        deck_h = min(0.12, h * 0.16)
        rail_h = max(0.35, h - deck_h)
        parts.append({"name": "TerraceDeck", "meshes": [_box_mesh(0.0, -h * 0.5 + deck_h * 0.5, 0.0, w, deck_h, d)], "material": deck_mat})
        parts.append({
            "name": "TerracePosts",
            "meshes": [
                _box_mesh(0.0, h * 0.5 - 0.03, d * 0.5 - 0.03, w, 0.05, 0.05),
                _box_mesh(-w * 0.5 + 0.03, h * 0.5 - 0.03, 0.0, 0.05, 0.05, d),
                _box_mesh(w * 0.5 - 0.03, h * 0.5 - 0.03, 0.0, 0.05, 0.05, d),
            ],
            "material": metal_mat,
        })
        parts.append({
            "name": "TerraceGlass",
            "meshes": [_box_mesh(0.0, -h * 0.5 + deck_h + rail_h * 0.45, d * 0.5 - 0.03, w - 0.08, rail_h * 0.85, 0.02)],
            "material": glass_mat,
        })

    elif kind == "pool":
        rim_mat = _resolve_material(frame_color or [0.76, 0.78, 0.80], "concrete", "concrete")
        water_mat = _resolve_material(color_rgb, "water", "water")
        rim_t = 0.18
        parts.append({
            "name": "PoolCoping",
            "meshes": [
                _box_mesh(0.0, 0.0, -d * 0.5 + rim_t * 0.5, w, h, rim_t),
                _box_mesh(0.0, 0.0, d * 0.5 - rim_t * 0.5, w, h, rim_t),
                _box_mesh(-w * 0.5 + rim_t * 0.5, 0.0, 0.0, rim_t, h, d),
                _box_mesh(w * 0.5 - rim_t * 0.5, 0.0, 0.0, rim_t, h, d),
            ],
            "material": rim_mat,
        })
        parts.append({
            "name": "PoolWater",
            "meshes": [_box_mesh(0.0, 0.01, 0.0, max(0.3, w - 2 * rim_t), h * 0.75, max(0.3, d - 2 * rim_t))],
            "material": water_mat,
        })

    elif kind == "roof":
        roof_mat = _resolve_material(color_rgb, mat_style or "metal", "metal")
        if variant in ("gabled", "gable", "pitched"):
            parts.append({"name": "GableRoof", "meshes": [_gable_prism_mesh(0.0, 0.0, 0.0, w, h, d)], "material": roof_mat})
        else:
            soffit_mat = _resolve_material([0.46, 0.32, 0.21], "oak", "oak")
            cap_h = h * 0.68
            soffit_h = h * 0.32
            parts.append({"name": "RoofCap", "meshes": [_box_mesh(0.0, soffit_h * 0.5, 0.0, w, cap_h, d)], "material": roof_mat})
            parts.append({"name": "RoofSoffit", "meshes": [_box_mesh(0.0, -cap_h * 0.5, 0.0, w * 0.96, soffit_h, d * 0.96)], "material": soffit_mat})

    elif kind in ("canopy", "pergola"):
        beam_mat = _resolve_material(color_rgb, mat_style or "oak", "oak")
        frame_mat = _resolve_material(frame_color or [0.18, 0.20, 0.24], "metal", "metal")
        frame_meshes = [
            _box_mesh(-w * 0.5 + 0.06, 0.0, 0.0, 0.10, h, d),
            _box_mesh(w * 0.5 - 0.06, 0.0, 0.0, 0.10, h, d),
            _box_mesh(0.0, 0.0, d * 0.5 - 0.06, w, h, 0.10),
            _box_mesh(0.0, 0.0, -d * 0.5 + 0.06, w, h, 0.10),
        ]
        slat_n = max(4, min(10, int(round(w / 0.35))))
        slat_meshes = [
            _box_mesh(-w * 0.44 + (w * 0.88 * i) / max(1, slat_n - 1), 0.02, 0.0, 0.06, h * 0.72, d * 0.94)
            for i in range(slat_n)
        ]
        parts.append({"name": "PergolaRafters", "meshes": slat_meshes, "material": beam_mat})
        parts.append({"name": "PergolaPerimeter", "meshes": frame_meshes, "material": frame_mat})

    elif kind in ("pillar", "column"):
        col_mat = _resolve_material(color_rgb, mat_style or "stone", "stone")
        cap_h = min(0.14, h * 0.08)
        shaft_h = max(0.1, h - 2 * cap_h)
        meshes = [
            _box_mesh(0.0, -h * 0.5 + cap_h * 0.5, 0.0, w * 1.15, cap_h, d * 1.15),
            _cylinder_mesh(0.0, 0.0, 0.0, w * 0.44, w * 0.48, shaft_h) if variant == "round" else _box_mesh(0.0, 0.0, 0.0, w * 0.88, shaft_h, d * 0.88),
            _box_mesh(0.0, h * 0.5 - cap_h * 0.5, 0.0, w * 1.15, cap_h, d * 1.15),
        ]
        parts.append({"name": "ArchitecturalColumn", "meshes": meshes, "material": col_mat})

    elif kind == "stairs":
        step_mat = _resolve_material(color_rgb, mat_style or "concrete", "concrete")
        steps = max(3, min(12, int(spec.get("steps", 5) or 5)))
        step_h = h / steps
        step_d = d / steps
        meshes = []
        for i in range(steps):
            sh = step_h * (i + 1)
            cy = -h * 0.5 + sh * 0.5
            cz = d * 0.5 - step_d * (i + 0.5)
            meshes.append(_box_mesh(0.0, cy, cz, w, sh, step_d * 1.02))
        parts.append({"name": "StairFlight", "meshes": meshes, "material": step_mat})

    elif kind == "planter":
        box_mat = _resolve_material(color_rgb, mat_style or "stone", "stone")
        leaf_mat = _resolve_material(None, "foliage", "foliage")
        parts.append({"name": "PlanterBox", "meshes": [_box_mesh(0.0, -h * 0.22, 0.0, w, h * 0.56, d)], "material": box_mat})
        bush = _sphere_mesh(0.0, h * 0.22, 0.0, w * 0.38, h * 0.28, d * 0.38)
        parts.append({"name": "PlanterFoliage", "meshes": [bush], "material": leaf_mat})

    elif kind == "table":
        top_mat = _resolve_material(color_rgb, mat_style or "oak", "oak")
        leg_mat = _resolve_material(frame_color or [0.18, 0.20, 0.24], "metal", "metal")
        top_h = min(0.07, h * 0.12)
        leg_h = max(0.1, h - top_h)
        lx, lz = w * 0.5 - 0.07, d * 0.5 - 0.07
        parts.append({"name": "TableTop", "meshes": [_box_mesh(0.0, h * 0.5 - top_h * 0.5, 0.0, w, top_h, d)], "material": top_mat})
        parts.append({
            "name": "TableLegs",
            "meshes": [
                _box_mesh(-lx, -top_h * 0.5, -lz, 0.06, leg_h, 0.06),
                _box_mesh(lx, -top_h * 0.5, -lz, 0.06, leg_h, 0.06),
                _box_mesh(-lx, -top_h * 0.5, lz, 0.06, leg_h, 0.06),
                _box_mesh(lx, -top_h * 0.5, lz, 0.06, leg_h, 0.06),
            ],
            "material": leg_mat,
        })

    elif kind == "chair":
        seat_mat = _resolve_material(color_rgb, mat_style or "oak", "oak")
        leg_mat = _resolve_material(frame_color or [0.22, 0.24, 0.28], "metal", "metal")
        seat_y = -h * 0.05
        leg_h = h * 0.45
        lx, lz = w * 0.5 - 0.05, d * 0.5 - 0.05
        parts.append({
            "name": "ChairBody",
            "meshes": [
                _box_mesh(0.0, seat_y, 0.0, w, 0.06, d),
                _box_mesh(0.0, seat_y + h * 0.28, -d * 0.5 + 0.035, w, h * 0.48, 0.06),
            ],
            "material": seat_mat,
        })
        parts.append({
            "name": "ChairLegs",
            "meshes": [
                _box_mesh(-lx, -h * 0.5 + leg_h * 0.5, -lz, 0.045, leg_h, 0.045),
                _box_mesh(lx, -h * 0.5 + leg_h * 0.5, -lz, 0.045, leg_h, 0.045),
                _box_mesh(-lx, -h * 0.5 + leg_h * 0.5, lz, 0.045, leg_h, 0.045),
                _box_mesh(lx, -h * 0.5 + leg_h * 0.5, lz, 0.045, leg_h, 0.045),
            ],
            "material": leg_mat,
        })

    elif kind == "sofa":
        body_mat = _resolve_material(color_rgb, mat_style or "fabric", "fabric")
        meshes = [
            _box_mesh(0.0, -h * 0.24, 0.0, w, h * 0.44, d),
            _box_mesh(0.0, h * 0.14, -d * 0.36, w, h * 0.64, d * 0.26),
            _box_mesh(-w * 0.44, -0.02, 0.0, w * 0.12, h * 0.58, d),
            _box_mesh(w * 0.44, -0.02, 0.0, w * 0.12, h * 0.58, d),
        ]
        parts.append({"name": "SofaUpholstery", "meshes": meshes, "material": body_mat})

    elif kind == "cylinder":
        mat = _resolve_material(color_rgb, mat_style or "concrete", "concrete")
        parts.append({"name": "Cylinder", "meshes": [_cylinder_mesh(0.0, 0.0, 0.0, min(w, d) * 0.5, min(w, d) * 0.5, h)], "material": mat})

    elif kind == "cone":
        mat = _resolve_material(color_rgb, mat_style or "metal", "metal")
        parts.append({"name": "Cone", "meshes": [_cylinder_mesh(0.0, 0.0, 0.0, 0.0, min(w, d) * 0.5, h)], "material": mat})

    elif kind == "sphere":
        mat = _resolve_material(color_rgb, mat_style or "plaster", "plaster")
        parts.append({"name": "Sphere", "meshes": [_sphere_mesh(0.0, 0.0, 0.0, w * 0.5, h * 0.5, d * 0.5)], "material": mat})

    else:
        # wall, slab, box, or general rectangular architectural component
        fallback = "plaster" if kind == "wall" else ("concrete" if kind == "slab" else "metal")
        mat = _resolve_material(color_rgb, mat_style or fallback, fallback)
        parts.append({"name": kind.title(), "meshes": [_box_mesh(0.0, 0.0, 0.0, w, h, d)], "material": mat})

    return _encode_multi_material_glb(parts)


def recolor_glb_bytes(glb_bytes: bytes, color_rgb: list[float]) -> bytes:
    """Update primary (opaque) material baseColorFactor in a binary .glb cleanly."""
    if len(glb_bytes) < 20 or len(color_rgb) != 3:
        raise AppError("Invalid GLB or RGB color payload.", code="INVALID_GLB", status_code=400)

    magic, version, _total_len = struct.unpack_from("<III", glb_bytes, 0)
    if magic != 0x46546C67 or version != 2:
        raise AppError("Unsupported GLB header version.", code="INVALID_GLB", status_code=400)

    json_len, json_type = struct.unpack_from("<II", glb_bytes, 12)
    if json_type != 0x4E4F534A:
        raise AppError("Missing glTF JSON chunk.", code="INVALID_GLB", status_code=400)

    json_start = 20
    json_end = json_start + json_len
    gltf = json.loads(glb_bytes[json_start:json_end].decode("utf-8"))
    bin_rest = glb_bytes[json_end:]

    rgb = [float(max(0.0, min(1.0, c))) for c in color_rgb]
    mats = gltf.get("materials") or []
    if not mats:
        mats = [{"name": "RecoloredMaterial", "doubleSided": True, "pbrMetallicRoughness": {"baseColorFactor": [rgb[0], rgb[1], rgb[2], 1.0]}}]
        gltf["materials"] = mats
    else:
        # Prefer recoloring opaque primary material(s), falling back to all if only transparent glass exists
        updated = False
        for m in mats:
            pbr = m.setdefault("pbrMetallicRoughness", {})
            cur = pbr.get("baseColorFactor", [1.0, 1.0, 1.0, 1.0])
            alpha = float(cur[3]) if isinstance(cur, list) and len(cur) == 4 else 1.0
            if m.get("alphaMode") != "BLEND" and alpha >= 0.95:
                pbr["baseColorFactor"] = [rgb[0], rgb[1], rgb[2], alpha]
                updated = True
                break
        if not updated:
            for m in mats:
                pbr = m.setdefault("pbrMetallicRoughness", {})
                cur = pbr.get("baseColorFactor", [1.0, 1.0, 1.0, 1.0])
                alpha = float(cur[3]) if isinstance(cur, list) and len(cur) == 4 else 1.0
                pbr["baseColorFactor"] = [rgb[0], rgb[1], rgb[2], alpha]

    new_json_bytes = _pad4(json.dumps(gltf, separators=(",", ":")).encode("utf-8"), b" ")
    new_total = 12 + 8 + len(new_json_bytes) + len(bin_rest)
    return (
        struct.pack("<III", 0x46546C67, 2, new_total)
        + struct.pack("<II", len(new_json_bytes), 0x4E4F534A)
        + new_json_bytes
        + bin_rest
    )


def _extract_structure_metrics(
    target_world_bounds: dict[str, Any] | None,
    target_points: np.ndarray | None,
) -> tuple[dict[str, float], np.ndarray | None]:
    """Extract core building structure dimensions & floor height, filtering out yard/ground points."""
    if not target_world_bounds:
        return (
            {
                "min_x": -2.2,
                "max_x": 2.2,
                "min_y": 0.0,
                "max_y": 3.0,
                "min_z": -1.4,
                "max_z": 1.4,
                "cx": 0.0,
                "cz": 0.0,
                "struct_w": 4.4,
                "struct_d": 2.8,
                "struct_h": 3.0,
                "floor_h": 1.45,
                "ground_y": 0.0,
            },
            target_points,
        )

    mn = target_world_bounds["min"]
    mx = target_world_bounds["max"]
    min_x, max_x = float(mn["x"]), float(mx["x"])
    min_y, max_y = float(mn["y"]), float(mx["y"])
    min_z, max_z = float(mn["z"]), float(mx["z"])
    span_x = max(0.5, max_x - min_x)
    span_y = max(0.5, max_y - min_y)
    span_z = max(0.5, max_z - min_z)

    struct_pts: np.ndarray | None = None
    s_min_x, s_max_x = min_x + span_x * 0.14, max_x - span_x * 0.14
    s_min_z, s_max_z = min_z + span_z * 0.18, max_z - span_z * 0.18
    ground_y = min_y + min(0.14, span_y * 0.05)

    if target_points is not None and len(target_points) > 20:
        ground_cut = min_y + max(0.18, span_y * 0.14)
        above = target_points[target_points[:, 1] > ground_cut]
        if len(above) > 15:
            struct_pts = above
            # Use central structure band to avoid side trees/yard edges
            mid_band = above[(above[:, 1] >= min_y + span_y * 0.25) & (above[:, 1] <= min_y + span_y * 0.92)]
            ref = mid_band if len(mid_band) >= 20 else above
            s_min_x = float(np.percentile(ref[:, 0], 5.0))
            s_max_x = float(np.percentile(ref[:, 0], 95.0))
            s_min_z = float(np.percentile(ref[:, 2], 4.0))
            s_max_z = float(np.percentile(ref[:, 2], 96.0))
            ground_y = float(np.percentile(target_points[:, 1], 4.0)) + 0.08

    struct_w = max(0.6, s_max_x - s_min_x)
    struct_d = max(0.6, s_max_z - s_min_z)
    struct_h = max(0.6, max_y - ground_y)
    # Infer typical floor height (~1.4m for 2-story scale models or ~2.8m for full scale)
    if struct_h <= 2.2:
        floor_h = struct_h * 0.92
    elif struct_h <= 4.6:
        floor_h = struct_h * 0.47
    else:
        floors = max(2, round(struct_h / 2.8))
        floor_h = struct_h / floors

    return (
        {
            "min_x": s_min_x,
            "max_x": s_max_x,
            "min_y": min_y,
            "max_y": max_y,
            "min_z": s_min_z,
            "max_z": s_max_z,
            "cx": (s_min_x + s_max_x) * 0.5,
            "cz": (s_min_z + s_max_z) * 0.5,
            "struct_w": struct_w,
            "struct_d": struct_d,
            "struct_h": struct_h,
            "floor_h": floor_h,
            "ground_y": ground_y,
        },
        struct_pts,
    )


def resolve_proportional_spec_and_placement(
    *,
    kind: str,
    spec: dict[str, Any],
    target_world_bounds: dict[str, Any] | None,
    target_points: np.ndarray | None = None,
    respect_explicit_dimensions: bool = False,
) -> tuple[dict[str, Any], dict[str, float], float]:
    """Scale architectural element proportionally to building envelope and compute facade/roof placement."""
    out_spec = copy.deepcopy(spec)
    metrics, struct_pts = _extract_structure_metrics(target_world_bounds, target_points)
    fh = metrics["floor_h"]
    sw = metrics["struct_w"]
    sd = metrics["struct_d"]

    # Compute building-proportional dimensions when user did not pass explicit measurements
    dw, dh, dd = DEFAULT_ELEMENT_DIMENSIONS.get(kind, (1.2, 1.2, 1.2))
    raw_dims = out_spec.get("dimensions") if isinstance(out_spec.get("dimensions"), dict) else {}

    if respect_explicit_dimensions and all(isinstance(raw_dims.get(k), (int, float)) for k in ("width", "height", "depth")):
        w = max(0.08, float(raw_dims["width"]))
        h = max(0.08, float(raw_dims["height"]))
        d = max(0.04, float(raw_dims["depth"]))
    elif target_world_bounds is not None:
        if kind == "door":
            h = round(max(0.75, min(2.2, fh * 0.84)), 3)
            w = round(h * 0.52, 3)
            d = 0.12
        elif kind == "double_door":
            h = round(max(0.75, min(2.2, fh * 0.86)), 3)
            w = round(h * 0.92, 3)
            d = 0.12
        elif kind == "garage_door":
            h = round(max(0.75, min(2.2, fh * 0.80)), 3)
            w = round(min(sw * 0.42, h * 1.45), 3)
            d = 0.12
        elif kind == "window":
            h = round(max(0.45, min(1.35, fh * 0.54)), 3)
            w = round(max(0.65, min(1.75, sw * 0.26)), 3)
            d = 0.11
        elif kind in ("floor", "story"):
            w = round(sw * 0.95, 3)
            h = round(max(0.8, fh), 3)
            d = round(sd * 0.96, 3)
        elif kind in ("room", "extension"):
            w = round(sw * 0.62, 3)
            h = round(max(0.8, fh), 3)
            d = round(sd * 0.85, 3)
        elif kind == "roof":
            w = round(sw * 1.04, 3)
            h = round(max(0.18, fh * 0.22), 3)
            d = round(sd * 1.06, 3)
        elif kind in ("pergola", "terrace"):
            w = round(sw * 0.82, 3)
            h = round(max(0.22, fh * (0.62 if kind == "terrace" else 0.18)), 3)
            d = round(sd * 0.78, 3)
        elif kind in ("balcony", "railing"):
            w = round(max(1.2, min(3.2, sw * 0.48)), 3)
            h = round(max(0.55, min(1.1, fh * 0.68)), 3)
            d = round(max(0.65, min(1.35, sd * 0.34)), 3) if kind == "balcony" else 0.08
        elif kind in ("pillar", "column"):
            w = round(max(0.22, min(0.55, fh * 0.24)), 3)
            h = round(fh * 0.96, 3)
            d = w
        elif kind == "stairs":
            w = round(max(0.7, min(1.6, sw * 0.25)), 3)
            h = round(max(0.4, fh * 0.55), 3)
            d = round(max(0.7, h * 1.3), 3)
        elif kind == "slab":
            w = round(sw * 0.96, 3)
            h = 0.14
            d = round(sd * 0.96, 3)
        else:
            w, h, d = dw, dh, dd
    else:
        w = float(raw_dims.get("width", dw) or dw)
        h = float(raw_dims.get("height", dh) or dh)
        d = float(raw_dims.get("depth", dd) or dd)

    out_spec["dimensions"] = {"width": w, "height": h, "depth": d}

    pos_raw = out_spec.get("position")
    has_explicit_pos = (
        isinstance(pos_raw, dict)
        and all(isinstance(pos_raw.get(k), (int, float)) for k in ("x", "y", "z"))
    )
    placement = str(out_spec.get("placement") or "").lower().strip()
    yaw_deg = float(out_spec.get("yawDeg", 0.0) or 0.0)

    if has_explicit_pos and not placement and respect_explicit_dimensions:
        return (
            out_spec,
            {"x": round(float(pos_raw["x"]), 4), "y": round(float(pos_raw["y"]), 4), "z": round(float(pos_raw["z"]), 4)},
            yaw_deg,
        )

    if not target_world_bounds:
        if has_explicit_pos:
            pos = {
                "x": round(float(pos_raw["x"]), 4),
                "y": round(float(pos_raw["y"]), 4),
                "z": round(float(pos_raw["z"]), 4),
            }
        elif kind == "wall":
            # Arrange unanchored room walls by placement/name around origin cleanly
            el_name = str(out_spec.get("name") or "").lower()
            plc = placement or el_name
            span = max(3.0, w)
            if "front" in plc:
                pos = {"x": 0.0, "y": round(h * 0.5, 4), "z": round(span * 0.5, 4)}
            elif "back" in plc or "rear" in plc:
                pos = {"x": 0.0, "y": round(h * 0.5, 4), "z": round(-span * 0.5, 4)}
            elif "left" in plc:
                pos = {"x": round(-span * 0.5, 4), "y": round(h * 0.5, 4), "z": 0.0}
                if abs(yaw_deg) < 1e-3 and w >= d:
                    yaw_deg = 90.0
            elif "right" in plc:
                pos = {"x": round(span * 0.5, 4), "y": round(h * 0.5, 4), "z": 0.0}
                if abs(yaw_deg) < 1e-3 and w >= d:
                    yaw_deg = 90.0
            else:
                pos = {"x": 0.0, "y": round(h * 0.5, 4), "z": 0.0}
        else:
            pos = {"x": 0.0, "y": round(h * 0.5, 4), "z": 0.0}
        return (out_spec, pos, yaw_deg)

    cx, cz = metrics["cx"], metrics["cz"]
    ground_y, max_y, struct_h = metrics["ground_y"], metrics["max_y"], metrics["struct_h"]

    x = float(pos_raw["x"]) if (has_explicit_pos and respect_explicit_dimensions) else cx
    y = float(pos_raw["y"]) if (has_explicit_pos and respect_explicit_dimensions) else (ground_y + h * 0.5)
    z = float(pos_raw["z"]) if (has_explicit_pos and respect_explicit_dimensions) else cz

    # Horizontal sub-region hints anchored to actual structural width (not lawn edge!)
    if "left" in placement and "wall" not in placement:
        x = cx - sw * 0.25
    elif "right" in placement and "wall" not in placement:
        x = cx + sw * 0.25

    # Vertical floor placement rules
    if kind in ("floor", "story", "roof", "pergola", "terrace") or "roof" in placement or "top" in placement:
        y = max_y + h * 0.44 - (0.06 if kind in ("floor", "story") else 0.02)
        if kind in ("floor", "story", "roof", "pergola", "terrace"):
            z = cz
    elif kind in ("room", "extension"):
        if "left" in placement:
            x = metrics["min_x"] - w * 0.46
            y = ground_y + h * 0.5
        elif "right" in placement:
            x = metrics["max_x"] + w * 0.46
            y = ground_y + h * 0.5
        else:
            y = max_y + h * 0.44 - 0.06
            z = cz
    elif kind == "pool":
        y = ground_y + h * 0.35
        z = metrics["max_z"] + sd * 0.52
    elif "upper" in placement or "second" in placement or "2nd" in placement:
        y = ground_y + struct_h * 0.72
    elif kind == "window" and "ground" not in placement:
        y = ground_y + struct_h * 0.72
    elif kind in ("door", "double_door", "garage_door", "stairs", "planter", "pillar", "column", "table", "chair", "sofa"):
        y = ground_y + h * 0.5 + 0.02
    elif kind == "balcony":
        y = ground_y + struct_h * 0.50

    # Snap facade-mounted elements flush against structural wall plane
    pts_ref = struct_pts if struct_pts is not None else target_points
    if kind not in ("floor", "story", "roof", "pergola", "terrace", "room", "extension", "pool"):
        if "back" in placement or "rear" in placement:
            yaw_deg = 180.0
            z = _probe_facade_coord(pts_ref, x=x, y=y, axis=2, side="min", fallback=metrics["min_z"]) - d * 0.32
        elif "left_wall" in placement or placement == "left":
            yaw_deg = -90.0
            x = _probe_facade_coord(pts_ref, x=z, y=y, axis=0, side="min", fallback=metrics["min_x"], query_axis=2) - d * 0.32
        elif "right_wall" in placement or placement == "right":
            yaw_deg = 90.0
            x = _probe_facade_coord(pts_ref, x=z, y=y, axis=0, side="max", fallback=metrics["max_x"], query_axis=2) + d * 0.32
        elif "front" in placement or kind in ("window", "door", "double_door", "garage_door", "balcony", "stairs"):
            wall_z = _probe_facade_coord(pts_ref, x=x, y=y, axis=2, side="max", fallback=metrics["max_z"])
            outset = d * 0.45 if kind in ("balcony", "stairs", "canopy") else d * 0.32
            z = wall_z + outset

    return (out_spec, {"x": round(x, 4), "y": round(y, 4), "z": round(z, 4)}, round(yaw_deg, 2))


def snap_element_placement(
    *,
    kind: str,
    spec: dict[str, Any],
    target_world_bounds: dict[str, Any] | None,
    target_points: np.ndarray | None = None,
) -> tuple[dict[str, float], float]:
    """Backwards-compatible wrapper returning (position, yawDeg)."""
    _, pos, yaw = resolve_proportional_spec_and_placement(
        kind=kind,
        spec=spec,
        target_world_bounds=target_world_bounds,
        target_points=target_points,
        respect_explicit_dimensions=True,
    )
    return pos, yaw


def _probe_facade_coord(
    pts: np.ndarray | None,
    *,
    x: float,
    y: float,
    axis: int,
    side: str,
    fallback: float,
    query_axis: int = 0,
) -> float:
    """Find outer wall coordinate in a tight floor-band spatial window around (x, y)."""
    if pts is None or len(pts) == 0:
        return fallback
    mask = (np.abs(pts[:, query_axis] - x) <= 0.75) & (np.abs(pts[:, 1] - y) <= 0.38)
    local = pts[mask]
    if len(local) < 12:
        mask_y = np.abs(pts[:, 1] - y) <= 0.42
        local = pts[mask_y]
    if len(local) < 12:
        local = pts
    vals = local[:, axis]
    pct = 88.0 if side == "max" else 12.0
    return float(np.percentile(vals, pct))
