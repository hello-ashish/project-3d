from __future__ import annotations

import math
from typing import Any

import numpy as np

from app.services.architectural_components import build_parametric_component_glb
from app.services.procedural_3d import (
    _box_mesh,
    _combine_meshes,
    _cylinder_mesh,
    _encode_multi_material_glb,
    _gable_prism_mesh,
    _norm3,
    _sphere_mesh,
)


def _torus_mesh(
    cx: float,
    cy: float,
    cz: float,
    major_r: float,
    minor_r: float,
    major_seg: int = 28,
    minor_seg: int = 14,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    pos: list[tuple[float, float, float]] = []
    nrm: list[tuple[float, float, float]] = []
    idx: list[int] = []
    for i in range(major_seg + 1):
        u = (2.0 * math.pi * i) / major_seg
        cu, su = math.cos(u), math.sin(u)
        for j in range(minor_seg + 1):
            v = (2.0 * math.pi * j) / minor_seg
            cv, sv = math.cos(v), math.sin(v)
            r = major_r + minor_r * cv
            x = cx + r * cu
            y = cy + minor_r * sv
            z = cz + r * su
            nx, ny, nz = cu * cv, sv, su * cv
            pos.append((x, y, z))
            nrm.append(_norm3(nx, ny, nz))
    stride = minor_seg + 1
    for i in range(major_seg):
        for j in range(minor_seg):
            a = i * stride + j
            b = (i + 1) * stride + j
            c = b + 1
            d = a + 1
            idx.extend([a, c, b, a, d, c])
    return (
        np.asarray(pos, dtype=np.float32),
        np.asarray(nrm, dtype=np.float32),
        np.asarray(idx, dtype=np.uint32),
    )


def _pyramid_mesh(
    cx: float,
    cy: float,
    cz: float,
    sx: float,
    sy: float,
    sz: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
    top = (cx, cy + hy, cz)
    bl = (cx - hx, cy - hy, cz - hz)
    br = (cx + hx, cy - hy, cz - hz)
    fr = (cx + hx, cy - hy, cz + hz)
    fl = (cx - hx, cy - hy, cz + hz)
    tris = [
        (fl, fr, top),
        (fr, br, top),
        (br, bl, top),
        (bl, fl, top),
        (fl, bl, br),
        (fl, br, fr),
    ]
    pos: list[tuple[float, float, float]] = []
    nrm: list[tuple[float, float, float]] = []
    idx: list[int] = []
    for a, b, c in tris:
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        n = _norm3(uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx)
        base = len(pos)
        pos.extend([a, b, c])
        nrm.extend([n] * 3)
        idx.extend([base, base + 1, base + 2])
    return (
        np.asarray(pos, dtype=np.float32),
        np.asarray(nrm, dtype=np.float32),
        np.asarray(idx, dtype=np.uint32),
    )


def _wedge_mesh(
    cx: float,
    cy: float,
    cz: float,
    sx: float,
    sy: float,
    sz: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
    p_fl_b = (cx - hx, cy - hy, cz + hz)
    p_fr_b = (cx + hx, cy - hy, cz + hz)
    p_bl_b = (cx - hx, cy - hy, cz - hz)
    p_br_b = (cx + hx, cy - hy, cz - hz)
    p_bl_t = (cx - hx, cy + hy, cz - hz)
    p_br_t = (cx + hx, cy + hy, cz - hz)
    tris = [
        (p_fl_b, p_fr_b, p_br_t),
        (p_fl_b, p_br_t, p_bl_t),
        (p_br_b, p_bl_b, p_bl_t),
        (p_br_b, p_bl_t, p_br_t),
        (p_fl_b, p_bl_t, p_bl_b),
        (p_fr_b, p_br_b, p_br_t),
        (p_fl_b, p_bl_b, p_br_b),
        (p_fl_b, p_br_b, p_fr_b),
    ]
    pos: list[tuple[float, float, float]] = []
    nrm: list[tuple[float, float, float]] = []
    idx: list[int] = []
    for a, b, c in tris:
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        n = _norm3(uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx)
        base = len(pos)
        pos.extend([a, b, c])
        nrm.extend([n] * 3)
        idx.extend([base, base + 1, base + 2])
    return (
        np.asarray(pos, dtype=np.float32),
        np.asarray(nrm, dtype=np.float32),
        np.asarray(idx, dtype=np.uint32),
    )


def _capsule_mesh(
    cx: float,
    cy: float,
    cz: float,
    radius: float,
    height: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    cyl_h = max(0.05, height - 2.0 * radius)
    return _combine_meshes(
        [
            _cylinder_mesh(cx, cy, cz, radius, radius, cyl_h, segments=20),
            _sphere_mesh(cx, cy + cyl_h * 0.5, cz, radius, radius, radius, rings=10, sectors=20),
            _sphere_mesh(cx, cy - cyl_h * 0.5, cz, radius, radius, radius, rings=10, sectors=20),
        ]
    )


def _center_parts(parts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ensure combined multi-material assembly has bounding box centered at origin (0, 0, 0)."""
    all_pts = [m[0] for p in parts for m in p["meshes"] if len(m[0]) > 0]
    if not all_pts:
        return parts
    stacked = np.vstack(all_pts)
    center = (stacked.min(axis=0) + stacked.max(axis=0)) * 0.5
    if np.allclose(center, 0.0, atol=1e-4):
        return parts
    centered: list[dict[str, Any]] = []
    for part in parts:
        new_meshes = [
            (pos - center.astype(np.float32), nrm, idx) for pos, nrm, idx in part["meshes"]
        ]
        centered.append({"name": part["name"], "meshes": new_meshes, "material": part["material"]})
    return centered


def _mat(
    name: str,
    color_rgb: list[float],
    *,
    metallic: float = 0.08,
    roughness: float = 0.65,
    alpha: float = 1.0,
    emissive: list[float] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "name": name,
        "colorRgb": color_rgb,
        "metallic": metallic,
        "roughness": roughness,
        "alpha": alpha,
    }
    if emissive:
        out["emissive"] = emissive
    return out


def build_library_asset_glb(
    slug: str,
    params: dict[str, Any] | None = None,
    variant_overrides: dict[str, Any] | None = None,
) -> tuple[bytes, dict[str, Any]]:
    """Build real multi-part textured/shaded GLB geometry for any STARK 3D Library asset."""
    p = {**(params or {})}
    if variant_overrides:
        p.update(variant_overrides)

    from app.services.parametric_engine import (
        PARAMETRIC_DEFINITIONS,
        build_parametric_geometry_glb,
    )

    if slug in PARAMETRIC_DEFINITIONS:
        glb_bytes, meta, _ = build_parametric_geometry_glb(slug, p)
        return glb_bytes, meta

    return build_catalog_mesh_glb(slug, p)


def build_catalog_mesh_glb(
    slug: str,
    p: dict[str, Any],
) -> tuple[bytes, dict[str, Any]]:
    """Build multi-material catalog mesh geometry directly without re-entering parametric_engine."""
    w = max(0.05, float(p.get("width", p.get("diameter", 1.0))))
    h = max(0.02, float(p.get("height", p.get("length", 1.0))))
    d = max(0.05, float(p.get("depth", p.get("diameter", 1.0))))
    primary_rgb = p.get("colorRgb") if isinstance(p.get("colorRgb"), list) else None

    def _pick(default_rgb: list[float]) -> list[float]:
        return [float(c) for c in primary_rgb[:3]] if primary_rgb and len(primary_rgb) >= 3 else default_rgb

    parts: list[dict[str, Any]] = []

    # 1. SHAPES (10 Primitives)
    if slug == "shape.cube":
        parts.append({"name": "Cube", "meshes": [_box_mesh(0, 0, 0, w, h, d)], "material": _mat("Primary", _pick([0.38, 0.68, 0.92]), roughness=0.45)})
    elif slug == "shape.sphere":
        parts.append({"name": "Sphere", "meshes": [_sphere_mesh(0, 0, 0, w * 0.5, h * 0.5, d * 0.5, rings=16, sectors=24)], "material": _mat("Primary", _pick([0.38, 0.68, 0.92]), roughness=0.38)})
    elif slug == "shape.cylinder":
        r = min(w, d) * 0.5
        parts.append({"name": "Cylinder", "meshes": [_cylinder_mesh(0, 0, 0, r, r, h, segments=26)], "material": _mat("Primary", _pick([0.38, 0.68, 0.92]), roughness=0.45)})
    elif slug == "shape.cone":
        r = min(w, d) * 0.5
        parts.append({"name": "Cone", "meshes": [_cylinder_mesh(0, 0, 0, 0.0, r, h, segments=26)], "material": _mat("Primary", _pick([0.92, 0.58, 0.28]), roughness=0.48)})
    elif slug == "shape.torus":
        maj = max(0.15, w * 0.36)
        min_r = max(0.05, w * 0.14)
        parts.append({"name": "Torus", "meshes": [_torus_mesh(0, 0, 0, maj, min_r, 30, 14)], "material": _mat("Primary", _pick([0.65, 0.50, 0.92]), roughness=0.35, metallic=0.25)})
    elif slug == "shape.plane":
        parts.append({"name": "Plane", "meshes": [_box_mesh(0, 0, 0, w, max(0.02, h), d)], "material": _mat("Surface", _pick([0.62, 0.68, 0.76]), roughness=0.65)})
    elif slug == "shape.pyramid":
        parts.append({"name": "Pyramid", "meshes": [_pyramid_mesh(0, 0, 0, w, h, d)], "material": _mat("Sandstone", _pick([0.85, 0.72, 0.44]), roughness=0.72)})
    elif slug == "shape.prism":
        parts.append({"name": "Prism", "meshes": [_gable_prism_mesh(0, 0, 0, w, h, d)], "material": _mat("GlassTint", _pick([0.34, 0.80, 0.95]), roughness=0.22, metallic=0.12)})
    elif slug == "shape.capsule":
        r = min(w, d) * 0.5
        parts.append({"name": "Capsule", "meshes": [_capsule_mesh(0, 0, 0, r, h)], "material": _mat("Primary", _pick([0.32, 0.78, 0.62]), roughness=0.40)})
    elif slug == "shape.wedge":
        parts.append({"name": "Wedge", "meshes": [_wedge_mesh(0, 0, 0, w, h, d)], "material": _mat("Primary", _pick([0.86, 0.44, 0.36]), roughness=0.55)})

    # 2. ARCHITECTURE (Beam extras)
    elif slug == "arch.beam":
        parts.append({"name": "I_Beam", "meshes": [
            _box_mesh(0, h * 0.40, 0, w, h * 0.20, d),
            _box_mesh(0, 0, 0, w, h * 0.60, d * 0.32),
            _box_mesh(0, -h * 0.40, 0, w, h * 0.20, d),
        ], "material": _mat("Steel", _pick([0.34, 0.39, 0.46]), metallic=0.65, roughness=0.35)})

    # 3. FURNITURE
    elif slug == "furn.sofa":
        leg_h = 0.12
        seat_h = 0.26
        fab = _mat("Fabric", _pick([0.30, 0.42, 0.56]), roughness=0.88, metallic=0.0)
        cushion = _mat("Cushion", _pick([0.38, 0.50, 0.65]), roughness=0.85, metallic=0.0)
        wood = _mat("WoodLegs", [0.42, 0.26, 0.14], roughness=0.58)
        parts.extend([
            {"name": "BaseFrame", "meshes": [
                _box_mesh(0, leg_h + seat_h * 0.45, 0, w - 0.16, seat_h * 0.7, d - 0.08),
                _box_mesh(0, leg_h + h * 0.42, -d * 0.38, w, h - leg_h, 0.22),
                _box_mesh(-w * 0.45, leg_h + (h - leg_h) * 0.34, 0, 0.20, (h - leg_h) * 0.68, d),
                _box_mesh(w * 0.45, leg_h + (h - leg_h) * 0.34, 0, 0.20, (h - leg_h) * 0.68, d),
            ], "material": fab},
            {"name": "Cushions", "meshes": [
                _box_mesh(-w * 0.21, leg_h + seat_h + 0.04, 0.05, (w - 0.44) * 0.49, 0.14, d - 0.24),
                _box_mesh(w * 0.21, leg_h + seat_h + 0.04, 0.05, (w - 0.44) * 0.49, 0.14, d - 0.24),
            ], "material": cushion},
            {"name": "Legs", "meshes": [
                _cylinder_mesh(-w * 0.44, leg_h * 0.5, d * 0.40, 0.03, 0.025, leg_h, 10),
                _cylinder_mesh(w * 0.44, leg_h * 0.5, d * 0.40, 0.03, 0.025, leg_h, 10),
                _cylinder_mesh(-w * 0.44, leg_h * 0.5, -d * 0.40, 0.03, 0.025, leg_h, 10),
                _cylinder_mesh(w * 0.44, leg_h * 0.5, -d * 0.40, 0.03, 0.025, leg_h, 10),
            ], "material": wood},
        ])
    elif slug == "furn.chair":
        parts.extend([
            {"name": "Upholstery", "meshes": [
                _box_mesh(0, h * 0.52, 0, w * 0.88, 0.09, d * 0.88),
                _box_mesh(0, h * 0.78, -d * 0.38, w * 0.84, h * 0.44, 0.08),
            ], "material": _mat("ChairFabric", _pick([0.36, 0.48, 0.58]), roughness=0.82)},
            {"name": "Frame", "meshes": [
                _box_mesh(-w * 0.38, h * 0.24, d * 0.36, 0.05, h * 0.48, 0.05),
                _box_mesh(w * 0.38, h * 0.24, d * 0.36, 0.05, h * 0.48, 0.05),
                _box_mesh(-w * 0.38, h * 0.24, -d * 0.36, 0.05, h * 0.48, 0.05),
                _box_mesh(w * 0.38, h * 0.24, -d * 0.36, 0.05, h * 0.48, 0.05),
            ], "material": _mat("OakWood", [0.58, 0.38, 0.20], roughness=0.58)},
        ])
    elif slug in ("furn.table", "furn.desk"):
        top_t = 0.06
        parts.extend([
            {"name": "TableTop", "meshes": [_box_mesh(0, h - top_t * 0.5, 0, w, top_t, d)], "material": _mat("TableWood", _pick([0.64, 0.42, 0.22]), roughness=0.54)},
            {"name": "Legs", "meshes": [
                _box_mesh(-w * 0.44, (h - top_t) * 0.5, d * 0.40, 0.06, h - top_t, 0.06),
                _box_mesh(w * 0.44, (h - top_t) * 0.5, d * 0.40, 0.06, h - top_t, 0.06),
                _box_mesh(-w * 0.44, (h - top_t) * 0.5, -d * 0.40, 0.06, h - top_t, 0.06),
                _box_mesh(w * 0.44, (h - top_t) * 0.5, -d * 0.40, 0.06, h - top_t, 0.06),
            ], "material": _mat("SteelFrame", [0.22, 0.25, 0.30], metallic=0.55, roughness=0.38)},
        ])
        if slug == "furn.desk":
            parts.append({"name": "DrawerUnit", "meshes": [_box_mesh(w * 0.28, h * 0.52, 0, w * 0.30, h * 0.50, d * 0.80)], "material": _mat("Cabinet", [0.28, 0.31, 0.36], roughness=0.52)})
    elif slug == "furn.bed":
        parts.extend([
            {"name": "Frame", "meshes": [
                _box_mesh(0, 0.22, 0, w, 0.26, d),
                _box_mesh(0, h * 0.55, -d * 0.47, w, h, 0.10),
            ], "material": _mat("WalnutFrame", [0.38, 0.24, 0.14], roughness=0.58)},
            {"name": "Mattress", "meshes": [_box_mesh(0, 0.42, 0.04, w * 0.92, 0.22, d * 0.90)], "material": _mat("Linen", _pick([0.90, 0.90, 0.88]), roughness=0.90)},
            {"name": "Pillows", "meshes": [
                _box_mesh(-w * 0.22, 0.56, -d * 0.32, w * 0.34, 0.11, 0.38),
                _box_mesh(w * 0.22, 0.56, -d * 0.32, w * 0.34, 0.11, 0.38),
            ], "material": _mat("AccentCloth", [0.34, 0.46, 0.58], roughness=0.86)},
        ])
    elif slug in ("furn.wardrobe", "furn.cabinet", "furn.shelves"):
        parts.append({"name": "Body", "meshes": [_box_mesh(0, h * 0.5, 0, w, h, d)], "material": _mat("WoodBody", _pick([0.55, 0.37, 0.22]), roughness=0.60)})
        if slug == "furn.shelves":
            sc = max(2, min(8, int(p.get("shelfCount", 4))))
            fracs = [0.15 + (0.80 * i) / max(1, sc - 1) for i in range(sc)]
            shelf_meshes = [_box_mesh(0, h * frac, 0.03, w * 0.90, 0.035, d * 0.92) for frac in fracs]
            parts.append({"name": "Shelves", "meshes": shelf_meshes, "material": _mat("ShelfAccent", [0.74, 0.56, 0.36], roughness=0.54)})
        else:
            parts.append({"name": "Handles", "meshes": [
                _box_mesh(-0.04, h * 0.55, d * 0.51, 0.02, 0.22, 0.03),
                _box_mesh(0.04, h * 0.55, d * 0.51, 0.02, 0.22, 0.03),
            ], "material": _mat("MetalHardware", [0.75, 0.77, 0.80], metallic=0.75, roughness=0.25)})
    elif slug == "furn.outdoor_bench":
        parts.extend([
            {"name": "Slats", "meshes": [
                _box_mesh(0, h * 0.48, -0.10, w, 0.045, 0.18),
                _box_mesh(0, h * 0.48, 0.12, w, 0.045, 0.18),
                _box_mesh(0, h * 0.82, -d * 0.38, w, 0.26, 0.05),
            ], "material": _mat("TeakWood", _pick([0.62, 0.40, 0.20]), roughness=0.62)},
            {"name": "CastLegs", "meshes": [
                _box_mesh(-w * 0.42, h * 0.25, 0, 0.06, h * 0.50, d * 0.82),
                _box_mesh(w * 0.42, h * 0.25, 0, 0.06, h * 0.50, d * 0.82),
            ], "material": _mat("CastIron", [0.18, 0.20, 0.24], metallic=0.65, roughness=0.45)},
        ])

    # 4. HOUSEHOLD
    elif slug == "house.lamp" and str(p.get("style") or "") != "arc":
        parts.extend([
            {"name": "Stand", "meshes": [
                _cylinder_mesh(0, 0.02, 0, w * 0.42, w * 0.45, 0.04, 18),
                _cylinder_mesh(0, h * 0.44, 0, 0.025, 0.025, h * 0.84, 12),
            ], "material": _mat("BrushedBrass", [0.78, 0.64, 0.30], metallic=0.75, roughness=0.30)},
            {"name": "Shade", "meshes": [_cylinder_mesh(0, h * 0.84, 0, w * 0.34, w * 0.50, h * 0.28, 22)], "material": _mat("WarmShade", _pick([0.96, 0.90, 0.74]), roughness=0.75, emissive=[0.24, 0.20, 0.10])},
        ])
    elif slug == "house.refrigerator":
        parts.extend([
            {"name": "Cabinet", "meshes": [_box_mesh(0, h * 0.5, 0, w, h, d)], "material": _mat("BrushedSteel", _pick([0.74, 0.77, 0.81]), metallic=0.60, roughness=0.28)},
            {"name": "Handles", "meshes": [
                _box_mesh(-w * 0.36, h * 0.70, d * 0.52, 0.03, 0.42, 0.04),
                _box_mesh(-w * 0.36, h * 0.30, d * 0.52, 0.03, 0.32, 0.04),
            ], "material": _mat("Chrome", [0.85, 0.88, 0.92], metallic=0.85, roughness=0.20)},
        ])
    elif slug == "house.fan":
        parts.extend([
            {"name": "Pedestal", "meshes": [
                _cylinder_mesh(0, 0.03, 0, w * 0.40, w * 0.42, 0.06, 18),
                _cylinder_mesh(0, h * 0.42, 0, 0.03, 0.03, h * 0.78, 12),
            ], "material": _mat("DarkMetal", [0.24, 0.28, 0.34], metallic=0.50, roughness=0.35)},
            {"name": "Blades", "meshes": [
                _sphere_mesh(0, h * 0.82, 0, 0.08, 0.08, 0.12, 8, 12),
                _box_mesh(0, h * 0.82, 0.06, w * 0.92, 0.07, 0.015),
                _box_mesh(0, h * 0.82, 0.06, 0.07, w * 0.92, 0.015),
            ], "material": _mat("FanBlade", _pick([0.82, 0.86, 0.92]), metallic=0.25, roughness=0.40)},
        ])
    elif slug == "house.television":
        parts.extend([
            {"name": "Bezel", "meshes": [
                _box_mesh(0, h * 0.56, 0, w, h * 0.76, 0.05),
                _box_mesh(0, 0.04, 0, w * 0.45, 0.04, d),
                _box_mesh(0, h * 0.14, -0.02, 0.09, h * 0.20, 0.06),
            ], "material": _mat("MatteBlack", [0.10, 0.12, 0.15], metallic=0.30, roughness=0.42)},
            {"name": "DisplayPanel", "meshes": [_box_mesh(0, h * 0.56, 0.03, w * 0.94, h * 0.70, 0.01)], "material": _mat("Screen", _pick([0.14, 0.22, 0.34]), metallic=0.15, roughness=0.12, emissive=[0.05, 0.12, 0.22])},
        ])
    elif slug == "house.microwave":
        parts.extend([
            {"name": "Chassis", "meshes": [_box_mesh(0, h * 0.5, 0, w, h, d)], "material": _mat("SteelShell", _pick([0.72, 0.75, 0.80]), metallic=0.55, roughness=0.32)},
            {"name": "DoorGlass", "meshes": [_box_mesh(-w * 0.12, h * 0.5, d * 0.505, w * 0.62, h * 0.72, 0.015)], "material": _mat("DarkGlass", [0.10, 0.14, 0.20], metallic=0.2, roughness=0.15)},
        ])

    # 5. NATURE
    elif slug == "nature.tree":
        parts.extend([
            {"name": "Trunk", "meshes": [_cylinder_mesh(0, h * 0.28, 0, w * 0.09, w * 0.14, h * 0.56, 12)], "material": _mat("Bark", [0.42, 0.27, 0.15], roughness=0.88)},
            {"name": "Canopy", "meshes": [
                _cylinder_mesh(0, h * 0.56, 0, w * 0.14, w * 0.48, h * 0.36, 14),
                _cylinder_mesh(0, h * 0.76, 0, w * 0.06, w * 0.36, h * 0.32, 14),
                _cylinder_mesh(0, h * 0.92, 0, 0.0, w * 0.22, h * 0.22, 14),
            ], "material": _mat("Foliage", _pick([0.22, 0.56, 0.26]), roughness=0.84)},
        ])
    elif slug == "nature.plant":
        parts.extend([
            {"name": "PlanterPot", "meshes": [_cylinder_mesh(0, h * 0.20, 0, w * 0.36, w * 0.26, h * 0.40, 16)], "material": _mat("Terracotta", [0.68, 0.36, 0.22], roughness=0.82)},
            {"name": "Foliage", "meshes": [
                _sphere_mesh(0, h * 0.60, 0, w * 0.36, h * 0.32, d * 0.36, 8, 12),
                _sphere_mesh(-w * 0.18, h * 0.52, d * 0.12, w * 0.22, h * 0.24, d * 0.22, 6, 10),
                _sphere_mesh(w * 0.18, h * 0.55, -d * 0.10, w * 0.20, h * 0.22, d * 0.20, 6, 10),
            ], "material": _mat("LeafGreen", _pick([0.24, 0.62, 0.28]), roughness=0.78)},
        ])
    elif slug == "nature.rock":
        parts.append({"name": "Boulder", "meshes": [
            _sphere_mesh(0, h * 0.44, 0, w * 0.48, h * 0.42, d * 0.44, 4, 6),
            _sphere_mesh(w * 0.22, h * 0.30, d * 0.16, w * 0.28, h * 0.28, d * 0.26, 4, 6),
        ], "material": _mat("Granite", _pick([0.50, 0.52, 0.54]), roughness=0.92)})
    elif slug == "nature.landscape":
        parts.append({"name": "TurfPad", "meshes": [_box_mesh(0, h * 0.5, 0, w, h, d)], "material": _mat("Lawn", _pick([0.28, 0.54, 0.24]), roughness=0.94)})

    # 6. VEHICLES
    elif slug == "veh.car":
        wheel_r = 0.34
        parts.extend([
            {"name": "CarBody", "meshes": [
                _box_mesh(0, 0.58, 0, w * 0.94, 0.52, d * 0.96),
                _box_mesh(0, 1.06, -d * 0.05, w * 0.84, 0.46, d * 0.50),
            ], "material": _mat("CarPaint", _pick([0.18, 0.48, 0.82]), metallic=0.45, roughness=0.25)},
            {"name": "CabinGlass", "meshes": [
                _box_mesh(0, 1.07, -d * 0.05, w * 0.86, 0.38, d * 0.44),
            ], "material": _mat("TintedGlass", [0.16, 0.28, 0.38], metallic=0.20, roughness=0.10, alpha=0.72)},
            {"name": "Wheels", "meshes": [
                _box_mesh(-w * 0.46, wheel_r, d * 0.30, 0.22, wheel_r * 2.0, wheel_r * 2.0),
                _box_mesh(w * 0.46, wheel_r, d * 0.30, 0.22, wheel_r * 2.0, wheel_r * 2.0),
                _box_mesh(-w * 0.46, wheel_r, -d * 0.30, 0.22, wheel_r * 2.0, wheel_r * 2.0),
                _box_mesh(w * 0.46, wheel_r, -d * 0.30, 0.22, wheel_r * 2.0, wheel_r * 2.0),
            ], "material": _mat("RubberTire", [0.10, 0.11, 0.13], roughness=0.86)},
        ])
    elif slug in ("veh.motorcycle", "veh.bicycle"):
        wheel_r = 0.33
        parts.extend([
            {"name": "Chassis", "meshes": [
                _box_mesh(0, 0.56, 0, 0.24 if slug == "veh.motorcycle" else 0.12, 0.36, d * 0.62),
                _box_mesh(0, 0.88, d * 0.28, 0.58, 0.08, 0.12),
            ], "material": _mat("FramePaint", _pick([0.82, 0.24, 0.20] if slug == "veh.motorcycle" else [0.22, 0.68, 0.56]), metallic=0.48, roughness=0.30)},
            {"name": "Wheels", "meshes": [
                _box_mesh(0, wheel_r, d * 0.36, 0.12, wheel_r * 2.0, wheel_r * 2.0),
                _box_mesh(0, wheel_r, -d * 0.36, 0.12, wheel_r * 2.0, wheel_r * 2.0),
            ], "material": _mat("Tire", [0.12, 0.13, 0.15], roughness=0.85)},
        ])

    # 7. MACHINES
    elif slug == "mach.gear":
        teeth = max(8, min(20, int(p.get("teeth", 12))))
        r_body = w * 0.38
        gear_meshes = [_cylinder_mesh(0, 0, 0, r_body, r_body, h, 24)]
        for t in range(teeth):
            ang = (2.0 * math.pi * t) / teeth
            tx = math.cos(ang) * (r_body + w * 0.06)
            tz = math.sin(ang) * (r_body + w * 0.06)
            gear_meshes.append(_box_mesh(tx, 0, tz, w * 0.12, h * 0.92, w * 0.12))
        parts.append({"name": "GearBody", "meshes": gear_meshes, "material": _mat("MachinedSteel", _pick([0.62, 0.66, 0.72]), metallic=0.80, roughness=0.28)})
    elif slug == "mach.pipe":
        diam = max(0.05, float(p.get("diameter", min(w, d))))
        pipe_len = max(0.2, float(p.get("length", h)))
        r = diam * 0.5
        parts.extend([
            {"name": "PipeTube", "meshes": [_cylinder_mesh(0, 0, 0, r, r, pipe_len, 22)], "material": _mat("CopperPipe", _pick([0.74, 0.44, 0.28]), metallic=0.72, roughness=0.32)},
            {"name": "Flanges", "meshes": [
                _cylinder_mesh(0, pipe_len * 0.46, 0, r * 1.38, r * 1.38, 0.08, 22),
                _cylinder_mesh(0, -pipe_len * 0.46, 0, r * 1.38, r * 1.38, 0.08, 22),
            ], "material": _mat("SteelFlange", [0.36, 0.40, 0.46], metallic=0.65, roughness=0.35)},
        ])
    elif slug == "mach.industrial_frame":
        post = 0.09
        parts.append({"name": "SteelTruss", "meshes": [
            _box_mesh(-w * 0.45, h * 0.5, d * 0.45, post, h, post),
            _box_mesh(w * 0.45, h * 0.5, d * 0.45, post, h, post),
            _box_mesh(-w * 0.45, h * 0.5, -d * 0.45, post, h, post),
            _box_mesh(w * 0.45, h * 0.5, -d * 0.45, post, h, post),
            _box_mesh(0, h - post * 0.5, d * 0.45, w, post, post),
            _box_mesh(0, h - post * 0.5, -d * 0.45, w, post, post),
            _box_mesh(-w * 0.45, h - post * 0.5, 0, post, post, d),
            _box_mesh(w * 0.45, h - post * 0.5, 0, post, post, d),
        ], "material": _mat("SafetyYellow", _pick([0.92, 0.68, 0.14]), metallic=0.35, roughness=0.44)})
    elif slug == "mach.motor":
        parts.extend([
            {"name": "Stator", "meshes": [
                _cylinder_mesh(0, h * 0.48, 0, w * 0.36, w * 0.36, h * 0.72, 22),
                _box_mesh(0, 0.06, 0, w * 0.85, 0.12, d * 0.85),
            ], "material": _mat("IndustrialBlue", _pick([0.18, 0.40, 0.64]), metallic=0.45, roughness=0.38)},
            {"name": "DriveShaft", "meshes": [_cylinder_mesh(0, h * 0.90, 0, 0.06, 0.06, h * 0.24, 14)], "material": _mat("PolishedSteel", [0.80, 0.84, 0.88], metallic=0.88, roughness=0.20)},
        ])

    # 8. PEOPLE
    elif slug in ("people.scale_figure", "people.mannequin"):
        body_color = [0.28, 0.56, 0.82] if slug == "people.scale_figure" else [0.82, 0.74, 0.62]
        parts.extend([
            {"name": "TorsoAndLimbs", "meshes": [
                _box_mesh(-0.10, h * 0.24, 0, 0.12, h * 0.48, 0.14),
                _box_mesh(0.10, h * 0.24, 0, 0.12, h * 0.48, 0.14),
                _box_mesh(0, h * 0.64, 0, 0.36, h * 0.34, 0.20),
                _box_mesh(-0.24, h * 0.62, 0, 0.09, h * 0.34, 0.10),
                _box_mesh(0.24, h * 0.62, 0, 0.09, h * 0.34, 0.10),
            ], "material": _mat("FigureBody", _pick(body_color), roughness=0.65)},
            {"name": "Head", "meshes": [_sphere_mesh(0, h * 0.90, 0, 0.10, 0.11, 0.10, 10, 14)], "material": _mat("FigureHead", [0.88, 0.78, 0.68], roughness=0.58)},
        ])

    # 9. CONSTRUCTION
    elif slug == "const.scaffold":
        p_t = 0.06
        parts.extend([
            {"name": "Poles", "meshes": [
                _box_mesh(-w * 0.46, h * 0.5, d * 0.44, p_t, h, p_t),
                _box_mesh(w * 0.46, h * 0.5, d * 0.44, p_t, h, p_t),
                _box_mesh(-w * 0.46, h * 0.5, -d * 0.44, p_t, h, p_t),
                _box_mesh(w * 0.46, h * 0.5, -d * 0.44, p_t, h, p_t),
            ], "material": _mat("GalvanizedSteel", [0.70, 0.74, 0.78], metallic=0.70, roughness=0.35)},
            {"name": "Decks", "meshes": [
                _box_mesh(0, h * 0.48, 0, w * 0.94, 0.06, d * 0.88),
                _box_mesh(0, h * 0.94, 0, w * 0.94, 0.06, d * 0.88),
            ], "material": _mat("TimberPlank", _pick([0.66, 0.46, 0.24]), roughness=0.75)},
        ])
    elif slug == "const.barrier":
        parts.extend([
            {"name": "JerseyBlock", "meshes": [
                _box_mesh(0, h * 0.18, 0, w, h * 0.36, d),
                _box_mesh(0, h * 0.65, 0, w, h * 0.62, d * 0.45),
            ], "material": _mat("SafetyOrange", _pick([0.94, 0.40, 0.12]), roughness=0.68)},
        ])
    elif slug == "const.site_crate":
        parts.append({"name": "SupplyCrate", "meshes": [
            _box_mesh(0, h * 0.5, 0, w, h, d),
        ], "material": _mat("PineCrate", _pick([0.70, 0.52, 0.30]), roughness=0.78)})

    # 10. DECORATIVE OBJECTS
    elif slug == "decor.wall_art":
        parts.extend([
            {"name": "Frame", "meshes": [_box_mesh(0, 0, 0, w, h, d)], "material": _mat("DarkFrame", [0.16, 0.15, 0.14], roughness=0.45)},
            {"name": "Canvas", "meshes": [_box_mesh(0, 0, d * 0.35, w * 0.84, h * 0.82, d * 0.5)], "material": _mat("Artwork", _pick([0.24, 0.58, 0.78]), roughness=0.80)},
        ])
    elif slug == "decor.vase":
        parts.append({"name": "Ceramic", "meshes": [
            _cylinder_mesh(0, h * 0.36, 0, w * 0.46, w * 0.30, h * 0.72, 20),
            _cylinder_mesh(0, h * 0.85, 0, w * 0.28, w * 0.22, h * 0.28, 20),
        ], "material": _mat("GlazedCeramic", _pick([0.84, 0.78, 0.68]), roughness=0.22, metallic=0.05)})
    elif slug == "decor.sculpture":
        parts.extend([
            {"name": "Plinth", "meshes": [_box_mesh(0, h * 0.20, 0, w * 0.80, h * 0.40, d * 0.80)], "material": _mat("DarkMarble", [0.18, 0.20, 0.24], roughness=0.28)},
            {"name": "Sculpture", "meshes": [_torus_mesh(0, h * 0.68, 0, w * 0.26, w * 0.09, 24, 12)], "material": _mat("Bronze", _pick([0.76, 0.56, 0.26]), metallic=0.82, roughness=0.26)},
        ])
    else:
        from app.services.real_world_models import build_real_world_model_parts

        rw_parts = build_real_world_model_parts(slug, w, h, d, p, primary_rgb)
        if rw_parts:
            parts.extend(rw_parts)
        else:
            parts.append({"name": "FallbackBox", "meshes": [_box_mesh(0, 0, 0, w, h, d)], "material": _mat("Default", _pick([0.62, 0.68, 0.75]))})

    centered = _center_parts(parts)
    glb_bytes, bounds, tri_count = _encode_multi_material_glb(centered)
    meta = {
        "bounds": bounds,
        "triangleCount": int(tri_count),
        "materialSlots": [p_item["material"] for p_item in centered],
    }
    return glb_bytes, meta
