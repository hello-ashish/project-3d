from __future__ import annotations

from typing import Any

import numpy as np

from app.services.procedural_3d import (
    _box_mesh,
    _cylinder_mesh,
    _sphere_mesh,
)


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


def build_real_world_model_parts(
    slug: str,
    w: float,
    h: float,
    d: float,
    params: dict[str, Any],
    primary_rgb: list[float] | None,
) -> list[dict[str, Any]] | None:
    """Build genuine multi-part 3D geometry parts for curated real-world starter models."""

    def _pick(default_rgb: list[float]) -> list[float]:
        return [float(c) for c in primary_rgb[:3]] if primary_rgb and len(primary_rgb) >= 3 else default_rgb

    style = str(params.get("style") or "")

    # ---------- LIVING ROOM ----------
    if slug == "furn.armchair":
        return [
            {"name": "Body", "meshes": [
                _box_mesh(0, h * 0.24, 0, w * 0.88, h * 0.26, d * 0.88),
                _box_mesh(0, h * 0.64, -d * 0.36, w * 0.90, h * 0.58, 0.18),
                _box_mesh(-w * 0.43, h * 0.44, 0, 0.14, h * 0.42, d * 0.90),
                _box_mesh(w * 0.43, h * 0.44, 0, 0.14, h * 0.42, d * 0.90),
            ], "material": _mat("Upholstery", _pick([0.52, 0.34, 0.28]), roughness=0.86)},
            {"name": "Cushion", "meshes": [_box_mesh(0, h * 0.40, 0.04, w * 0.66, 0.12, d * 0.70)], "material": _mat("SeatPad", _pick([0.60, 0.42, 0.34]), roughness=0.84)},
            {"name": "Legs", "meshes": [
                _cylinder_mesh(-w * 0.38, 0.07, d * 0.36, 0.028, 0.02, 0.14, 10),
                _cylinder_mesh(w * 0.38, 0.07, d * 0.36, 0.028, 0.02, 0.14, 10),
                _cylinder_mesh(-w * 0.38, 0.07, -d * 0.36, 0.028, 0.02, 0.14, 10),
                _cylinder_mesh(w * 0.38, 0.07, -d * 0.36, 0.028, 0.02, 0.14, 10),
            ], "material": _mat("Walnut", [0.36, 0.22, 0.13], roughness=0.55)},
        ]

    if slug == "furn.coffee_table":
        return [
            {"name": "Top", "meshes": [_box_mesh(0, h - 0.03, 0, w, 0.05, d)], "material": _mat("OakTop", _pick([0.66, 0.45, 0.25]), roughness=0.45)},
            {"name": "Shelf", "meshes": [_box_mesh(0, h * 0.34, 0, w * 0.88, 0.03, d * 0.82)], "material": _mat("LowerShelf", [0.48, 0.32, 0.18], roughness=0.58)},
            {"name": "MetalLegs", "meshes": [
                _box_mesh(-w * 0.44, h * 0.48, d * 0.40, 0.04, h * 0.94, 0.04),
                _box_mesh(w * 0.44, h * 0.48, d * 0.40, 0.04, h * 0.94, 0.04),
                _box_mesh(-w * 0.44, h * 0.48, -d * 0.40, 0.04, h * 0.94, 0.04),
                _box_mesh(w * 0.44, h * 0.48, -d * 0.40, 0.04, h * 0.94, 0.04),
            ], "material": _mat("BlackSteel", [0.16, 0.18, 0.21], metallic=0.68, roughness=0.34)},
        ]

    if slug == "furn.tv_cabinet":
        return [
            {"name": "ConsoleBody", "meshes": [_box_mesh(0, h * 0.56, 0, w, h * 0.72, d)], "material": _mat("Walnut", _pick([0.45, 0.30, 0.19]), roughness=0.55)},
            {"name": "DrawerFronts", "meshes": [
                _box_mesh(-w * 0.31, h * 0.56, d * 0.51, w * 0.30, h * 0.60, 0.02),
                _box_mesh(0, h * 0.56, d * 0.51, w * 0.30, h * 0.60, 0.02),
                _box_mesh(w * 0.31, h * 0.56, d * 0.51, w * 0.30, h * 0.60, 0.02),
            ], "material": _mat("MatteDoor", [0.22, 0.24, 0.28], roughness=0.52)},
            {"name": "Legs", "meshes": [
                _cylinder_mesh(-w * 0.44, h * 0.10, d * 0.38, 0.025, 0.02, h * 0.20, 10),
                _cylinder_mesh(w * 0.44, h * 0.10, d * 0.38, 0.025, 0.02, h * 0.20, 10),
                _cylinder_mesh(-w * 0.44, h * 0.10, -d * 0.38, 0.025, 0.02, h * 0.20, 10),
                _cylinder_mesh(w * 0.44, h * 0.10, -d * 0.38, 0.025, 0.02, h * 0.20, 10),
            ], "material": _mat("Brass", [0.78, 0.64, 0.30], metallic=0.78, roughness=0.28)},
        ]

    if slug == "furn.rug":
        return [
            {"name": "WovenBorder", "meshes": [_box_mesh(0, h * 0.45, 0, w, h, d)], "material": _mat("Border", [0.76, 0.72, 0.66], roughness=0.95)},
            {"name": "InnerWeave", "meshes": [_box_mesh(0, h * 0.55, 0, w * 0.86, h * 0.9, d * 0.84)], "material": _mat("RugPattern", _pick([0.38, 0.48, 0.58]), roughness=0.92)},
        ]

    # ---------- BEDROOM ----------
    if slug == "furn.single_bed":
        return [
            {"name": "Frame", "meshes": [
                _box_mesh(0, 0.20, 0, w, 0.24, d),
                _box_mesh(0, h * 0.55, -d * 0.47, w, h, 0.09),
            ], "material": _mat("OakFrame", [0.58, 0.40, 0.24], roughness=0.58)},
            {"name": "Mattress", "meshes": [_box_mesh(0, 0.39, 0.03, w * 0.91, 0.20, d * 0.90)], "material": _mat("MattressWhite", _pick([0.92, 0.91, 0.88]), roughness=0.88)},
            {"name": "Pillow", "meshes": [_box_mesh(0, 0.52, -d * 0.32, w * 0.62, 0.10, 0.36)], "material": _mat("AccentCloth", [0.36, 0.50, 0.64], roughness=0.86)},
        ]

    if slug == "furn.pillow":
        return [
            {"name": "PillowBody", "meshes": [
                _sphere_mesh(0, h * 0.5, 0, w * 0.48, h * 0.48, d * 0.48, 10, 14),
            ], "material": _mat("Cotton", _pick([0.94, 0.93, 0.90]), roughness=0.90)},
        ]

    if slug == "furn.mattress":
        return [
            {"name": "MattressCore", "meshes": [_box_mesh(0, h * 0.5, 0, w, h, d)], "material": _mat("QuiltedFabric", _pick([0.92, 0.92, 0.90]), roughness=0.88)},
            {"name": "Piping", "meshes": [_box_mesh(0, h * 0.92, 0, w * 1.005, 0.03, d * 1.005)], "material": _mat("Trim", [0.46, 0.54, 0.64], roughness=0.82)},
        ]

    if slug == "furn.bedside_table":
        return [
            {"name": "Cabinet", "meshes": [_box_mesh(0, h * 0.58, 0, w, h * 0.68, d)], "material": _mat("WoodBody", _pick([0.52, 0.35, 0.22]), roughness=0.56)},
            {"name": "Drawers", "meshes": [
                _box_mesh(0, h * 0.74, d * 0.51, w * 0.86, h * 0.26, 0.02),
                _box_mesh(0, h * 0.42, d * 0.51, w * 0.86, h * 0.26, 0.02),
            ], "material": _mat("DrawerFace", [0.64, 0.45, 0.28], roughness=0.52)},
            {"name": "Legs", "meshes": [
                _box_mesh(-w * 0.42, h * 0.12, d * 0.40, 0.04, h * 0.24, 0.04),
                _box_mesh(w * 0.42, h * 0.12, d * 0.40, 0.04, h * 0.24, 0.04),
                _box_mesh(-w * 0.42, h * 0.12, -d * 0.40, 0.04, h * 0.24, 0.04),
                _box_mesh(w * 0.42, h * 0.12, -d * 0.40, 0.04, h * 0.24, 0.04),
            ], "material": _mat("DarkWood", [0.24, 0.16, 0.10], roughness=0.55)},
        ]

    if slug == "furn.dressing_table":
        return [
            {"name": "VanityDesk", "meshes": [
                _box_mesh(0, h * 0.46, 0, w, 0.16, d),
                _box_mesh(-w * 0.44, h * 0.22, 0, 0.06, h * 0.44, d * 0.88),
                _box_mesh(w * 0.44, h * 0.22, 0, 0.06, h * 0.44, d * 0.88),
                _box_mesh(0, h * 0.78, -d * 0.42, w * 0.58, h * 0.46, 0.05),
            ], "material": _mat("LacqueredWood", _pick([0.90, 0.88, 0.84]), roughness=0.38)},
            {"name": "VanityMirror", "meshes": [
                _box_mesh(0, h * 0.78, -d * 0.39, w * 0.50, h * 0.38, 0.015),
            ], "material": _mat("MirrorGlass", [0.76, 0.84, 0.90], metallic=0.92, roughness=0.06)},
        ]

    if slug == "furn.mirror":
        return [
            {"name": "Frame", "meshes": [_box_mesh(0, h * 0.5, 0, w, h, d)], "material": _mat("GoldFrame", _pick([0.78, 0.64, 0.32]), metallic=0.80, roughness=0.28)},
            {"name": "Reflector", "meshes": [_box_mesh(0, h * 0.5, d * 0.35, w * 0.86, h * 0.88, d * 0.4)], "material": _mat("SilverGlass", [0.80, 0.88, 0.94], metallic=0.94, roughness=0.05)},
        ]

    # ---------- KITCHEN ----------
    if slug == "house.oven":
        return [
            {"name": "Body", "meshes": [_box_mesh(0, h * 0.5, 0, w, h, d)], "material": _mat("StainlessSteel", _pick([0.74, 0.77, 0.80]), metallic=0.68, roughness=0.30)},
            {"name": "Window", "meshes": [_box_mesh(0, h * 0.46, d * 0.505, w * 0.72, h * 0.48, 0.02)], "material": _mat("OvenGlass", [0.10, 0.12, 0.15], metallic=0.25, roughness=0.10)},
            {"name": "Handle", "meshes": [_box_mesh(0, h * 0.74, d * 0.53, w * 0.76, 0.03, 0.05)], "material": _mat("Chrome", [0.88, 0.90, 0.92], metallic=0.88, roughness=0.18)},
        ]

    if slug == "furn.kitchen_cabinet":
        return [
            {"name": "LowerCarcass", "meshes": [_box_mesh(0, h * 0.47, 0, w, h * 0.94, d * 0.96)], "material": _mat("CabinetPaint", _pick([0.86, 0.86, 0.84]), roughness=0.52)},
            {"name": "Countertop", "meshes": [_box_mesh(0, h - 0.025, 0.01, w * 1.02, 0.05, d * 1.04)], "material": _mat("QuartzCounter", [0.24, 0.26, 0.30], roughness=0.28)},
        ]

    if slug == "furn.kitchen_sink":
        return [
            {"name": "BaseUnit", "meshes": [_box_mesh(0, h * 0.46, 0, w, h * 0.92, d)], "material": _mat("CabinetWood", [0.84, 0.84, 0.82], roughness=0.55)},
            {"name": "BasinSteel", "meshes": [
                _box_mesh(0, h * 0.94, 0, w * 1.02, 0.04, d * 1.02),
                _cylinder_mesh(0, h * 1.08, -d * 0.34, 0.02, 0.02, 0.24, 12),
                _box_mesh(0, h * 1.19, -d * 0.24, 0.035, 0.03, 0.20),
            ], "material": _mat("BrushedSteel", [0.76, 0.80, 0.84], metallic=0.82, roughness=0.22)},
        ]

    if slug == "house.stove":
        return [
            {"name": "RangeChassis", "meshes": [_box_mesh(0, h * 0.5, 0, w, h, d)], "material": _mat("Enamel", _pick([0.22, 0.24, 0.27]), metallic=0.55, roughness=0.35)},
            {"name": "Burners", "meshes": [
                _cylinder_mesh(-w * 0.24, h + 0.015, -d * 0.22, 0.11, 0.11, 0.03, 14),
                _cylinder_mesh(w * 0.24, h + 0.015, -d * 0.22, 0.11, 0.11, 0.03, 14),
                _cylinder_mesh(-w * 0.24, h + 0.015, d * 0.22, 0.10, 0.10, 0.03, 14),
                _cylinder_mesh(w * 0.24, h + 0.015, d * 0.22, 0.12, 0.12, 0.03, 14),
            ], "material": _mat("CastIron", [0.10, 0.11, 0.12], metallic=0.70, roughness=0.55)},
        ]

    if slug == "furn.dining_chair":
        # Distinct slatted-back timber dining chair silhouette
        return [
            {"name": "TimberFrame", "meshes": [
                _box_mesh(0, h * 0.47, 0, w * 0.90, 0.05, d * 0.88),
                _box_mesh(-w * 0.40, h * 0.23, d * 0.38, 0.045, h * 0.46, 0.045),
                _box_mesh(w * 0.40, h * 0.23, d * 0.38, 0.045, h * 0.46, 0.045),
                _box_mesh(-w * 0.40, h * 0.50, -d * 0.38, 0.045, h, 0.045),
                _box_mesh(w * 0.40, h * 0.50, -d * 0.38, 0.045, h, 0.045),
                _box_mesh(0, h * 0.94, -d * 0.38, w * 0.84, 0.08, 0.045),
                _box_mesh(0, h * 0.72, -d * 0.38, w * 0.76, 0.05, 0.035),
            ], "material": _mat("NaturalAsh", _pick([0.66, 0.46, 0.26]), roughness=0.54)},
        ]

    # ---------- BATHROOM ----------
    if slug == "house.toilet":
        return [
            {"name": "Porcelain", "meshes": [
                _cylinder_mesh(0, h * 0.22, d * 0.12, w * 0.38, w * 0.26, h * 0.44, 18),
                _cylinder_mesh(0, h * 0.46, d * 0.14, w * 0.44, w * 0.38, 0.08, 18),
                _box_mesh(0, h * 0.64, -d * 0.26, w * 0.88, h * 0.72, d * 0.36),
            ], "material": _mat("GlazedCeramic", _pick([0.96, 0.96, 0.95]), roughness=0.16)},
        ]

    if slug == "house.bathtub":
        return [
            {"name": "TubShell", "meshes": [
                _box_mesh(0, h * 0.5, 0, w, h, d),
            ], "material": _mat("AcrylicWhite", _pick([0.95, 0.95, 0.96]), roughness=0.18)},
            {"name": "BasinCavity", "meshes": [
                _box_mesh(0, h * 0.98, 0, w * 0.84, 0.04, d * 0.76),
            ], "material": _mat("WaterSurface", [0.46, 0.78, 0.92], roughness=0.08, alpha=0.72)},
            {"name": "MixerFaucet", "meshes": [
                _cylinder_mesh(w * 0.42, h + 0.08, 0, 0.025, 0.025, 0.16, 12),
                _box_mesh(w * 0.34, h + 0.15, 0, 0.16, 0.03, 0.04),
            ], "material": _mat("Chrome", [0.85, 0.88, 0.92], metallic=0.90, roughness=0.16)},
        ]

    if slug == "house.shower":
        return [
            {"name": "ShowerTray", "meshes": [_box_mesh(0, 0.06, 0, w, 0.12, d)], "material": _mat("PorcelainTray", [0.94, 0.94, 0.94], roughness=0.22)},
            {"name": "GlassScreens", "meshes": [
                _box_mesh(w * 0.48, h * 0.5, 0, 0.02, h * 0.94, d * 0.96),
                _box_mesh(0, h * 0.5, d * 0.48, w * 0.96, h * 0.94, 0.02),
            ], "material": _mat("TemperedGlass", [0.58, 0.84, 0.94], roughness=0.08, alpha=0.40)},
            {"name": "ChromeRails", "meshes": [
                _cylinder_mesh(0, h * 0.72, -d * 0.44, 0.02, 0.02, h * 0.88, 10),
                _cylinder_mesh(0, h * 0.90, -d * 0.25, 0.11, 0.11, 0.03, 16),
            ], "material": _mat("Chrome", [0.86, 0.88, 0.92], metallic=0.90, roughness=0.18)},
        ]

    if slug == "house.washbasin":
        return [
            {"name": "CeramicBasin", "meshes": [
                _cylinder_mesh(0, h * 0.42, -d * 0.10, 0.10, 0.13, h * 0.84, 16),
                _cylinder_mesh(0, h * 0.90, 0, w * 0.48, w * 0.32, h * 0.20, 20),
            ], "material": _mat("Ceramic", _pick([0.96, 0.96, 0.95]), roughness=0.16)},
            {"name": "Tap", "meshes": [_cylinder_mesh(0, h + 0.08, -d * 0.30, 0.02, 0.02, 0.16, 10)], "material": _mat("Chrome", [0.86, 0.89, 0.92], metallic=0.90, roughness=0.15)},
        ]

    if slug == "furn.bathroom_cabinet":
        return [
            {"name": "Vanity", "meshes": [_box_mesh(0, h * 0.5, 0, w, h, d)], "material": _mat("MatteWhite", _pick([0.88, 0.89, 0.90]), roughness=0.42)},
            {"name": "MirrorFront", "meshes": [_box_mesh(0, h * 0.78, d * 0.51, w * 0.88, h * 0.40, 0.02)], "material": _mat("Mirror", [0.76, 0.84, 0.90], metallic=0.92, roughness=0.06)},
        ]

    # ---------- OFFICE ----------
    if slug == "furn.office_chair":
        return [
            {"name": "BaseAndPiston", "meshes": [
                _box_mesh(0, 0.05, 0, w * 0.78, 0.04, 0.07),
                _box_mesh(0, 0.05, 0, 0.07, 0.04, d * 0.78),
                _cylinder_mesh(0, h * 0.24, 0, 0.035, 0.035, h * 0.38, 12),
            ], "material": _mat("ChromeBase", [0.68, 0.72, 0.76], metallic=0.80, roughness=0.26)},
            {"name": "ErgonomicMesh", "meshes": [
                _box_mesh(0, h * 0.45, 0, w * 0.78, 0.08, d * 0.78),
                _box_mesh(0, h * 0.76, -d * 0.34, w * 0.72, h * 0.48, 0.06),
                _box_mesh(-w * 0.42, h * 0.56, 0, 0.05, 0.04, d * 0.46),
                _box_mesh(w * 0.42, h * 0.56, 0, 0.05, 0.04, d * 0.46),
            ], "material": _mat("OfficeMesh", _pick([0.20, 0.22, 0.26]), roughness=0.78)},
        ]

    if slug == "house.monitor":
        return [
            {"name": "StandAndBezel", "meshes": [
                _box_mesh(0, 0.02, 0, w * 0.40, 0.03, d * 0.85),
                _box_mesh(0, h * 0.24, -d * 0.15, 0.06, h * 0.44, 0.05),
                _box_mesh(0, h * 0.62, 0, w, h * 0.72, 0.035),
            ], "material": _mat("AnodizedGray", [0.22, 0.25, 0.30], metallic=0.45, roughness=0.35)},
            {"name": "LCDPanel", "meshes": [
                _box_mesh(0, h * 0.62, 0.02, w * 0.95, h * 0.66, 0.01),
            ], "material": _mat("ActiveDisplay", _pick([0.16, 0.28, 0.42]), roughness=0.14, emissive=[0.05, 0.14, 0.26])},
        ]

    if slug == "furn.filing_cabinet":
        return [
            {"name": "SteelCabinet", "meshes": [_box_mesh(0, h * 0.5, 0, w, h, d)], "material": _mat("PowderCoatSteel", _pick([0.36, 0.40, 0.46]), metallic=0.45, roughness=0.42)},
            {"name": "Drawers", "meshes": [
                _box_mesh(0, h * 0.20, d * 0.505, w * 0.88, h * 0.28, 0.02),
                _box_mesh(0, h * 0.52, d * 0.505, w * 0.88, h * 0.28, 0.02),
                _box_mesh(0, h * 0.84, d * 0.505, w * 0.88, h * 0.24, 0.02),
            ], "material": _mat("DrawerTrim", [0.74, 0.78, 0.82], metallic=0.72, roughness=0.28)},
        ]

    # ---------- ARCHITECTURE EXTRAS ----------
    if slug == "arch.sliding_door":
        return [
            {"name": "TrackFrame", "meshes": [
                _box_mesh(0, h - 0.05, 0, w, 0.10, d),
                _box_mesh(-w * 0.48, h * 0.5, 0, 0.07, h, d),
                _box_mesh(w * 0.48, h * 0.5, 0, 0.07, h, d),
            ], "material": _mat("AluminumFrame", _pick([0.22, 0.25, 0.29]), metallic=0.65, roughness=0.30)},
            {"name": "SlidingLeaves", "meshes": [
                _box_mesh(-w * 0.24, h * 0.48, d * 0.12, w * 0.46, h * 0.90, 0.03),
                _box_mesh(w * 0.24, h * 0.48, -d * 0.12, w * 0.46, h * 0.90, 0.03),
            ], "material": _mat("DoorGlass", [0.46, 0.78, 0.92], roughness=0.08, alpha=0.48)},
        ]

    if slug == "arch.arched_window":
        return [
            {"name": "WindowFrame", "meshes": [
                _box_mesh(0, 0.05, 0, w, 0.09, d),
                _box_mesh(-w * 0.46, h * 0.48, 0, 0.08, h * 0.92, d),
                _box_mesh(w * 0.46, h * 0.48, 0, 0.08, h * 0.92, d),
                _box_mesh(0, h - 0.05, 0, w, 0.09, d),
                _box_mesh(0, h * 0.50, 0, w * 0.88, 0.05, d * 0.7),
                _box_mesh(0, h * 0.50, 0, 0.05, h * 0.88, d * 0.7),
            ], "material": _mat("TimberFrame", _pick([0.56, 0.36, 0.20]), roughness=0.58)},
            {"name": "Glazing", "meshes": [_box_mesh(0, h * 0.50, 0, w * 0.86, h * 0.86, 0.02)], "material": _mat("Glass", [0.44, 0.78, 0.94], roughness=0.08, alpha=0.46)},
        ]

    if slug == "arch.decorative_panel":
        slats = [_box_mesh(-w * 0.44 + i * (w * 0.88 / 7.0), h * 0.5, d * 0.25, 0.04, h * 0.96, d * 0.5) for i in range(8)]
        return [
            {"name": "Backing", "meshes": [_box_mesh(0, h * 0.5, -d * 0.25, w, h, d * 0.4)], "material": _mat("AcousticFelt", [0.16, 0.18, 0.21], roughness=0.92)},
            {"name": "WoodSlats", "meshes": slats, "material": _mat("OakSlats", _pick([0.66, 0.44, 0.24]), roughness=0.56)},
        ]

    if slug == "arch.fence":
        pickets = [_box_mesh(-w * 0.46 + i * (w * 0.92 / 6.0), h * 0.48, 0.03, 0.08, h * 0.94, 0.03) for i in range(7)]
        return [
            {"name": "RailsAndPickets", "meshes": [
                _box_mesh(0, h * 0.78, 0, w, 0.06, d * 0.5),
                _box_mesh(0, h * 0.25, 0, w, 0.06, d * 0.5),
                *pickets,
            ], "material": _mat("CedarFence", _pick([0.62, 0.40, 0.22]), roughness=0.72)},
        ]

    # ---------- OUTDOOR & NATURE ----------
    if slug == "nature.oak_tree":
        return [
            {"name": "Trunk", "meshes": [_cylinder_mesh(0, h * 0.26, 0, w * 0.08, w * 0.13, h * 0.52, 12)], "material": _mat("Bark", [0.38, 0.25, 0.14], roughness=0.90)},
            {"name": "Crown", "meshes": [
                _sphere_mesh(0, h * 0.68, 0, w * 0.44, h * 0.28, d * 0.44, 10, 14),
                _sphere_mesh(-w * 0.22, h * 0.62, d * 0.14, w * 0.28, h * 0.20, d * 0.28, 8, 12),
                _sphere_mesh(w * 0.22, h * 0.64, -d * 0.12, w * 0.26, h * 0.20, d * 0.26, 8, 12),
            ], "material": _mat("OakLeaves", _pick([0.24, 0.54, 0.22]), roughness=0.84)},
        ]

    if slug == "nature.bush":
        return [
            {"name": "Shrub", "meshes": [
                _sphere_mesh(0, h * 0.48, 0, w * 0.44, h * 0.46, d * 0.44, 8, 12),
                _sphere_mesh(w * 0.22, h * 0.36, d * 0.12, w * 0.28, h * 0.34, d * 0.28, 6, 10),
                _sphere_mesh(-w * 0.20, h * 0.38, -d * 0.10, w * 0.28, h * 0.34, d * 0.28, 6, 10),
            ], "material": _mat("ShrubFoliage", _pick([0.20, 0.50, 0.22]), roughness=0.86)},
        ]

    if slug == "outdoor.street_light":
        return [
            {"name": "Pole", "meshes": [
                _cylinder_mesh(0, 0.12, 0, w * 0.34, w * 0.42, 0.24, 14),
                _cylinder_mesh(0, h * 0.52, 0, 0.055, 0.08, h * 0.88, 12),
                _box_mesh(w * 0.22, h * 0.94, 0, w * 0.52, 0.06, 0.08),
            ], "material": _mat("PowderDark", [0.16, 0.19, 0.24], metallic=0.65, roughness=0.38)},
            {"name": "Luminaire", "meshes": [
                _box_mesh(w * 0.42, h * 0.91, 0, 0.24, 0.05, 0.14),
            ], "material": _mat("WarmLED", _pick([0.98, 0.92, 0.72]), roughness=0.25, emissive=[0.55, 0.45, 0.22])},
        ]

    # ---------- VEHICLES (SUV & PICKUP) ----------
    if slug in ("veh.suv", "veh.pickup_truck"):
        wheel_r = 0.39
        cab_len = d * (0.62 if slug == "veh.suv" else 0.42)
        cab_z = -d * (0.04 if slug == "veh.suv" else -0.06)
        parts = [
            {"name": "VehicleBody", "meshes": [
                _box_mesh(0, 0.68, 0, w * 0.94, 0.56, d * 0.96),
                _box_mesh(0, 1.20, cab_z, w * 0.86, 0.50, cab_len),
            ], "material": _mat("AutoPaint", _pick([0.24, 0.34, 0.46] if slug == "veh.suv" else [0.68, 0.22, 0.18]), metallic=0.45, roughness=0.26)},
            {"name": "CabinGlass", "meshes": [
                _box_mesh(0, 1.22, cab_z, w * 0.88, 0.40, cab_len * 0.88),
            ], "material": _mat("TintedGlass", [0.14, 0.26, 0.36], metallic=0.20, roughness=0.10, alpha=0.72)},
            {"name": "Wheels", "meshes": [
                _box_mesh(-w * 0.46, wheel_r, d * 0.30, 0.25, wheel_r * 2.0, wheel_r * 2.0),
                _box_mesh(w * 0.46, wheel_r, d * 0.30, 0.25, wheel_r * 2.0, wheel_r * 2.0),
                _box_mesh(-w * 0.46, wheel_r, -d * 0.30, 0.25, wheel_r * 2.0, wheel_r * 2.0),
                _box_mesh(w * 0.46, wheel_r, -d * 0.30, 0.25, wheel_r * 2.0, wheel_r * 2.0),
            ], "material": _mat("AllTerrainTire", [0.10, 0.11, 0.13], roughness=0.88)},
        ]
        if slug == "veh.pickup_truck":
            parts.append({"name": "BedLiner", "meshes": [_box_mesh(0, 0.92, -d * 0.26, w * 0.82, 0.18, d * 0.40)], "material": _mat("BedLiner", [0.12, 0.13, 0.15], roughness=0.82)})
        return parts

    # ---------- MACHINES ----------
    if slug == "mach.industrial_fan":
        return [
            {"name": "ShroudAndStand", "meshes": [
                _box_mesh(0, 0.06, 0, w * 0.80, 0.12, d * 0.85),
                _cylinder_mesh(0, h * 0.52, 0, w * 0.48, w * 0.48, d * 0.45, 22),
            ], "material": _mat("IndustrialGray", [0.28, 0.32, 0.38], metallic=0.62, roughness=0.38)},
            {"name": "Impeller", "meshes": [
                _box_mesh(0, h * 0.52, 0, w * 0.82, 0.09, 0.04),
                _box_mesh(0, h * 0.52, 0, 0.09, w * 0.82, 0.04),
            ], "material": _mat("WarningBlade", _pick([0.92, 0.62, 0.14]), metallic=0.50, roughness=0.32)},
        ]

    if slug == "mach.industrial_unit":
        return [
            {"name": "Enclosure", "meshes": [
                _box_mesh(0, h * 0.46, 0, w, h * 0.88, d),
                _box_mesh(0, h * 0.94, 0, w * 0.88, h * 0.08, d * 0.88),
            ], "material": _mat("MachineEnamel", _pick([0.34, 0.44, 0.52]), metallic=0.42, roughness=0.36)},
            {"name": "ControlPanel", "meshes": [
                _box_mesh(w * 0.34, h * 0.56, d * 0.51, w * 0.24, h * 0.40, 0.04),
            ], "material": _mat("HMI", [0.14, 0.18, 0.24], metallic=0.30, roughness=0.22, emissive=[0.04, 0.16, 0.24])},
        ]

    if style == "arc" and slug == "house.lamp":
        return [
            {"name": "ArcStem", "meshes": [
                _cylinder_mesh(0, 0.03, 0, 0.22, 0.24, 0.06, 18),
                _cylinder_mesh(0, h * 0.48, -d * 0.22, 0.025, 0.03, h * 0.88, 12),
                _box_mesh(0, h * 0.92, 0, 0.04, 0.04, d * 0.52),
            ], "material": _mat("MatteBlack", [0.16, 0.18, 0.21], metallic=0.65, roughness=0.35)},
            {"name": "DomeShade", "meshes": [_sphere_mesh(0, h * 0.84, d * 0.22, 0.18, 0.14, 0.18, 10, 14)], "material": _mat("BrassShade", _pick([0.92, 0.82, 0.54]), metallic=0.45, roughness=0.35, emissive=[0.30, 0.24, 0.10])},
        ]

    return None
