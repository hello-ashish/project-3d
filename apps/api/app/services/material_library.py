from __future__ import annotations

import io
import math
from functools import lru_cache
from typing import Any

import numpy as np
from PIL import Image

from app.services.mesh_texturing import _height_to_normal_map, _png_bytes_from_array

MATERIAL_CATEGORIES: list[dict[str, str]] = [
    {"id": "construction", "name": "Construction"},
    {"id": "wood", "name": "Wood"},
    {"id": "metal", "name": "Metal"},
    {"id": "glass", "name": "Glass"},
    {"id": "fabrics", "name": "Fabrics"},
    {"id": "natural", "name": "Natural"},
    {"id": "colors", "name": "Colors"},
]


def _mat_entry(
    mat_id: str,
    name: str,
    category: str,
    base_rgb: list[float],
    *,
    roughness: float = 0.65,
    metallic: float = 0.02,
    opacity: float = 1.0,
    pattern: str = "solid",
    grain: float = 0.05,
    normal_strength: float = 1.5,
    emissive: list[float] | None = None,
    tags: list[str] | None = None,
) -> dict[str, Any]:
    r, g, b = [max(0, min(255, int(round(c * 255)))) for c in base_rgb]
    return {
        "id": mat_id,
        "name": name,
        "category": category,
        "baseColorHex": f"#{r:02x}{g:02x}{b:02x}",
        "baseColorRgb": [round(c, 4) for c in base_rgb],
        "roughness": round(float(roughness), 3),
        "metallic": round(float(metallic), 3),
        "opacity": round(float(opacity), 3),
        "pattern": pattern,
        "grain": grain,
        "normalStrength": normal_strength,
        "emissiveHex": (
            f"#{int(emissive[0]*255):02x}{int(emissive[1]*255):02x}{int(emissive[2]*255):02x}"
            if emissive
            else "#000000"
        ),
        "emissiveIntensity": 0.35 if emissive else 0.0,
        "defaultUvScale": [1.0, 1.0],
        "tags": tags or [category, pattern, name.lower()],
    }


MATERIAL_LIBRARY: list[dict[str, Any]] = [
    # 1. CONSTRUCTION
    _mat_entry("mat.concrete", "Raw Concrete", "construction", [0.64, 0.66, 0.68], roughness=0.86, metallic=0.02, pattern="speckle", grain=0.08, normal_strength=2.2),
    _mat_entry("mat.plaster", "Smooth Plaster", "construction", [0.92, 0.90, 0.86], roughness=0.78, metallic=0.01, pattern="stucco", grain=0.03, normal_strength=1.2),
    _mat_entry("mat.brick", "Kiln Brick", "construction", [0.62, 0.27, 0.20], roughness=0.88, metallic=0.02, pattern="brick", grain=0.09, normal_strength=3.2),
    _mat_entry("mat.stone", "Ashlar Stone", "construction", [0.56, 0.53, 0.48], roughness=0.88, metallic=0.02, pattern="block", grain=0.10, normal_strength=2.8),
    _mat_entry("mat.marble", "Carrara Marble", "construction", [0.93, 0.93, 0.94], roughness=0.22, metallic=0.04, pattern="marble", grain=0.08, normal_strength=0.6),
    _mat_entry("mat.ceramic", "Glazed Ceramic Tile", "construction", [0.88, 0.90, 0.92], roughness=0.18, metallic=0.05, pattern="tile", grain=0.04, normal_strength=1.8),
    _mat_entry("mat.roof_shingle", "Architectural Roof Shingle", "construction", [0.28, 0.30, 0.34], roughness=0.84, metallic=0.04, pattern="block", grain=0.09, normal_strength=2.4),
    _mat_entry("mat.asphalt", "Road Asphalt", "construction", [0.18, 0.19, 0.21], roughness=0.92, metallic=0.02, pattern="speckle", grain=0.12, normal_strength=3.0),

    # 2. WOOD
    _mat_entry("mat.light_oak", "Light Oak", "wood", [0.76, 0.58, 0.36], roughness=0.58, metallic=0.03, pattern="plank", grain=0.09, normal_strength=1.6),
    _mat_entry("mat.dark_oak", "Dark Smoked Oak", "wood", [0.38, 0.25, 0.15], roughness=0.60, metallic=0.03, pattern="plank", grain=0.09, normal_strength=1.6),
    _mat_entry("mat.walnut", "Rich Walnut", "wood", [0.46, 0.28, 0.17], roughness=0.52, metallic=0.04, pattern="plank", grain=0.10, normal_strength=1.5),
    _mat_entry("mat.pine", "Warm Pine", "wood", [0.82, 0.66, 0.42], roughness=0.64, metallic=0.02, pattern="plank", grain=0.08, normal_strength=1.4),
    _mat_entry("mat.birch", "Nordic Birch", "wood", [0.86, 0.78, 0.64], roughness=0.54, metallic=0.02, pattern="plank", grain=0.05, normal_strength=1.1),
    _mat_entry("mat.plywood", "Engineered Plywood", "wood", [0.78, 0.67, 0.50], roughness=0.68, metallic=0.01, pattern="plank", grain=0.07, normal_strength=1.3),
    _mat_entry("mat.painted_wood", "Painted Wood", "wood", [0.84, 0.86, 0.85], roughness=0.48, metallic=0.03, pattern="plank", grain=0.03, normal_strength=0.9),

    # 3. METAL
    _mat_entry("mat.stainless_steel", "Stainless Steel", "metal", [0.78, 0.81, 0.85], roughness=0.24, metallic=0.90, pattern="brushed", grain=0.03, normal_strength=0.8),
    _mat_entry("mat.chrome", "Mirror Chrome", "metal", [0.90, 0.92, 0.95], roughness=0.08, metallic=0.98, pattern="smooth", grain=0.01, normal_strength=0.2),
    _mat_entry("mat.brushed_aluminum", "Brushed Aluminum", "metal", [0.72, 0.75, 0.79], roughness=0.34, metallic=0.85, pattern="brushed", grain=0.04, normal_strength=1.0),
    _mat_entry("mat.iron", "Cast Iron", "metal", [0.22, 0.24, 0.27], roughness=0.52, metallic=0.82, pattern="speckle", grain=0.06, normal_strength=2.0),
    _mat_entry("mat.copper", "Burnished Copper", "metal", [0.78, 0.45, 0.30], roughness=0.28, metallic=0.92, pattern="brushed", grain=0.03, normal_strength=0.8),
    _mat_entry("mat.brass", "Satin Brass", "metal", [0.82, 0.66, 0.28], roughness=0.26, metallic=0.92, pattern="brushed", grain=0.03, normal_strength=0.7),
    _mat_entry("mat.gold", "Brushed Gold", "metal", [0.88, 0.72, 0.30], roughness=0.24, metallic=0.95, pattern="brushed", grain=0.025, normal_strength=0.7),
    _mat_entry("mat.painted_metal", "Powder-Coat Metal", "metal", [0.20, 0.36, 0.54], roughness=0.36, metallic=0.65, pattern="stucco", grain=0.02, normal_strength=0.5),

    # 4. GLASS
    _mat_entry("mat.clear_glass", "Clear Glass", "glass", [0.72, 0.88, 0.96], roughness=0.05, metallic=0.10, opacity=0.38, pattern="smooth", grain=0.01, normal_strength=0.1),
    _mat_entry("mat.frosted_glass", "Frosted Glass", "glass", [0.84, 0.90, 0.94], roughness=0.42, metallic=0.06, opacity=0.65, pattern="stucco", grain=0.03, normal_strength=0.8),
    _mat_entry("mat.tinted_glass", "Architectural Tinted Glass", "glass", [0.18, 0.36, 0.48], roughness=0.08, metallic=0.15, opacity=0.55, pattern="smooth", grain=0.01, normal_strength=0.1),
    _mat_entry("mat.reflective_glass", "Reflective Mirror Glass", "glass", [0.64, 0.78, 0.88], roughness=0.04, metallic=0.78, opacity=0.72, pattern="smooth", grain=0.01, normal_strength=0.1),

    # 5. FABRICS
    _mat_entry("mat.cotton", "Woven Cotton", "fabrics", [0.88, 0.86, 0.82], roughness=0.90, metallic=0.0, pattern="weave", grain=0.06, normal_strength=1.8),
    _mat_entry("mat.linen", "Natural Linen", "fabrics", [0.84, 0.80, 0.73], roughness=0.88, metallic=0.0, pattern="weave", grain=0.08, normal_strength=2.0),
    _mat_entry("mat.wool", "Textured Boucle Wool", "fabrics", [0.74, 0.72, 0.68], roughness=0.94, metallic=0.0, pattern="stucco", grain=0.10, normal_strength=2.3),
    _mat_entry("mat.leather", "Saddle Leather", "fabrics", [0.46, 0.25, 0.14], roughness=0.46, metallic=0.02, pattern="stucco", grain=0.06, normal_strength=1.6),
    _mat_entry("mat.velvet", "Deep Velvet", "fabrics", [0.26, 0.34, 0.52], roughness=0.82, metallic=0.0, pattern="smooth", grain=0.04, normal_strength=0.9),
    _mat_entry("mat.upholstery", "Slate Upholstery", "fabrics", [0.42, 0.46, 0.52], roughness=0.88, metallic=0.0, pattern="weave", grain=0.08, normal_strength=2.2),
    _mat_entry("mat.carpet", "Loop Pile Carpet", "fabrics", [0.62, 0.58, 0.52], roughness=0.95, metallic=0.0, pattern="speckle", grain=0.11, normal_strength=2.6),

    # 6. NATURAL
    _mat_entry("mat.grass", "Lawn Grass", "natural", [0.27, 0.53, 0.23], roughness=0.92, metallic=0.0, pattern="grass", grain=0.12, normal_strength=2.4),
    _mat_entry("mat.foliage", "Broadleaf Foliage", "natural", [0.20, 0.48, 0.22], roughness=0.82, metallic=0.0, pattern="grass", grain=0.10, normal_strength=2.0),
    _mat_entry("mat.soil", "Rich Loam Soil", "natural", [0.32, 0.22, 0.15], roughness=0.95, metallic=0.0, pattern="speckle", grain=0.12, normal_strength=2.8),
    _mat_entry("mat.sand", "Coastal Sand", "natural", [0.84, 0.76, 0.58], roughness=0.88, metallic=0.0, pattern="stucco", grain=0.07, normal_strength=1.6),
    _mat_entry("mat.rock", "Weathered Rock", "natural", [0.48, 0.48, 0.50], roughness=0.90, metallic=0.02, pattern="block", grain=0.12, normal_strength=3.0),
    _mat_entry("mat.water", "Clear Rippled Water", "natural", [0.16, 0.58, 0.80], roughness=0.08, metallic=0.08, opacity=0.68, pattern="smooth", grain=0.02, normal_strength=0.9),
    _mat_entry("mat.bark", "Tree Bark", "natural", [0.36, 0.24, 0.14], roughness=0.92, metallic=0.0, pattern="bark", grain=0.12, normal_strength=3.2),

    # 7. SOLID COLORS
    _mat_entry("mat.color_white", "Pure Architectural White", "colors", [0.95, 0.95, 0.94], roughness=0.55, metallic=0.02, pattern="solid", grain=0.01, normal_strength=0.2),
    _mat_entry("mat.color_charcoal", "Matte Charcoal", "colors", [0.16, 0.18, 0.21], roughness=0.65, metallic=0.04, pattern="solid", grain=0.01, normal_strength=0.2),
    _mat_entry("mat.color_cyan", "Stark Cyan", "colors", [0.22, 0.74, 0.97], roughness=0.42, metallic=0.08, pattern="solid", grain=0.01, normal_strength=0.2),
    _mat_entry("mat.color_terracotta", "Terracotta Matte", "colors", [0.76, 0.35, 0.24], roughness=0.68, metallic=0.02, pattern="solid", grain=0.01, normal_strength=0.2),
    _mat_entry("mat.color_sage", "Sage Olive", "colors", [0.40, 0.55, 0.42], roughness=0.64, metallic=0.02, pattern="solid", grain=0.01, normal_strength=0.2),
]

MATERIAL_BY_ID: dict[str, dict[str, Any]] = {m["id"]: m for m in MATERIAL_LIBRARY}


@lru_cache(maxsize=64)
def generate_pbr_maps_for_material(
    material_id: str, size: int = 256
) -> dict[str, bytes]:
    """Generate cached seamless 256px albedo, normal, roughness, and ambient occlusion PNG maps."""
    spec = MATERIAL_BY_ID.get(material_id, MATERIAL_LIBRARY[0])
    base = np.array(spec["baseColorRgb"], dtype=np.float32)
    pattern = spec["pattern"]
    grain = float(spec["grain"])
    rough_val = float(spec["roughness"])
    normal_strength = float(spec["normalStrength"])

    rng = np.random.default_rng(abs(hash(material_id)) % (2**31))
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / float(size)
    noise = rng.normal(0.0, 1.0, (size, size)).astype(np.float32)
    smooth = 0.55 * np.sin(xx * 2 * math.pi * 3.0) * np.cos(yy * 2 * math.pi * 3.0) + 0.45 * noise
    height = np.full((size, size), 0.5, dtype=np.float32)

    if pattern == "brick":
        row = (yy * 8.0).astype(np.int32)
        col_shift = (row % 2) * 0.5
        mortar_y = np.abs((yy * 8.0) % 1.0 - 0.5) > 0.44
        mortar_x = np.abs(((xx * 4.0 + col_shift) % 1.0) - 0.5) > 0.46
        mortar = mortar_y | mortar_x
        delta = noise * grain
        height = np.where(mortar, 0.18, 0.65 + noise * 0.12)
        albedo_f = np.clip(
            np.where(mortar[..., None], np.array([0.80, 0.78, 0.74], dtype=np.float32), base + delta[..., None]),
            0.02,
            0.99,
        )
    elif pattern == "plank":
        plank_band = ((yy * 6.0) % 1.0) < 0.04
        rings = np.sin(yy * 42.0 + np.sin(xx * 6.283) * 1.4)
        delta = rings * grain * 0.65 + noise * grain * 0.35
        height = np.where(plank_band, 0.15, 0.55 + rings * 0.10 + noise * 0.04)
        albedo_f = np.clip(base + delta[..., None], 0.02, 0.99) * np.where(plank_band[..., None], 0.60, 1.0)
    elif pattern == "marble":
        vein = np.abs(np.sin((xx * 3.0 + yy * 2.0 + smooth * 0.45) * math.pi * 2.0)) ** 6
        albedo_f = np.clip(base * (1.0 - vein[..., None] * 0.32) + noise[..., None] * grain * 0.25, 0.02, 0.99)
        height = 0.52 - vein * 0.06
    elif pattern == "tile":
        grout = (((xx * 4.0) % 1.0) < 0.04) | (((yy * 4.0) % 1.0) < 0.04)
        height = np.where(grout, 0.20, 0.62)
        albedo_f = np.clip(np.where(grout[..., None], np.array([0.45, 0.47, 0.50], dtype=np.float32), base + noise[..., None] * 0.015), 0.02, 0.99)
    elif pattern == "block":
        seam = (((xx * 3.0) % 1.0) < 0.04) | (((yy * 5.0) % 1.0) < 0.04)
        height = np.where(seam, 0.22, 0.58 + smooth * 0.12)
        albedo_f = np.clip(base + smooth[..., None] * grain, 0.02, 0.99) * np.where(seam[..., None], 0.68, 1.0)
    elif pattern == "brushed":
        streak = rng.normal(0.0, 1.0, (size, 1)).repeat(size, axis=1).astype(np.float32)
        height = 0.50 + streak * 0.08
        albedo_f = np.clip(base + streak[..., None] * grain, 0.02, 0.99)
    elif pattern == "weave":
        w_x = np.sin(xx * 2.0 * math.pi * 28.0)
        w_y = np.sin(yy * 2.0 * math.pi * 28.0)
        weave = w_x * w_y
        height = 0.50 + weave * 0.18
        albedo_f = np.clip(base + weave[..., None] * grain, 0.02, 0.99)
    elif pattern == "bark":
        furrow = np.sin(xx * 2.0 * math.pi * 14.0 + np.sin(yy * 6.283) * 1.2)
        height = 0.48 + furrow * 0.22 + noise * 0.08
        albedo_f = np.clip(base + (furrow * 0.7 + noise * 0.3)[..., None] * grain, 0.02, 0.99)
    elif pattern == "grass":
        blades = noise * 0.7 + smooth * 0.3
        height = 0.50 + blades * 0.18
        albedo_f = np.clip(base + blades[..., None] * grain, 0.02, 0.99)
    elif pattern == "solid" or pattern == "smooth":
        height = np.full((size, size), 0.5, dtype=np.float32)
        albedo_f = np.clip(np.broadcast_to(base, (size, size, 3)) + noise[..., None] * grain * 0.2, 0.02, 0.99)
    else:
        height = 0.50 + smooth * 0.14
        albedo_f = np.clip(base + smooth[..., None] * grain, 0.02, 0.99)

    albedo_rgb = (albedo_f * 255.0).astype(np.uint8)
    normal_rgb = _height_to_normal_map(height, strength=normal_strength)

    # Roughness & AO maps
    rough_arr = np.clip((rough_val + (0.5 - height) * 0.22) * 255.0, 8, 250).astype(np.uint8)
    rough_rgb = np.stack([rough_arr, rough_arr, rough_arr], axis=-1)

    ao_arr = np.clip((0.82 + (height - 0.5) * 0.45) * 255.0, 90, 255).astype(np.uint8)
    ao_rgb = np.stack([ao_arr, ao_arr, ao_arr], axis=-1)

    return {
        "albedo": _png_bytes_from_array(albedo_rgb, mode="RGB"),
        "normal": _png_bytes_from_array(normal_rgb, mode="RGB"),
        "roughness": _png_bytes_from_array(rough_rgb, mode="RGB"),
        "ao": _png_bytes_from_array(ao_rgb, mode="RGB"),
    }


@lru_cache(maxsize=64)
def render_material_sphere_svg(material_id: str) -> bytes:
    """Render a shaded PBR preview sphere SVG thumbnail for the Materials browser."""
    spec = MATERIAL_BY_ID.get(material_id, MATERIAL_LIBRARY[0])
    r, g, b = [max(0, min(255, int(c * 255))) for c in spec["baseColorRgb"]]
    hi_r = min(255, int(r + (255 - r) * (0.68 if spec["metallic"] > 0.4 else 0.48)))
    hi_g = min(255, int(g + (255 - g) * (0.68 if spec["metallic"] > 0.4 else 0.48)))
    hi_b = min(255, int(b + (255 - b) * (0.68 if spec["metallic"] > 0.4 else 0.48)))
    sh_r, sh_g, sh_b = int(r * 0.35), int(g * 0.35), int(b * 0.35)
    alpha = float(spec["opacity"])

    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 96">'
        '<defs><radialGradient id="sph" cx="35%" cy="30%" r="68%">'
        f'<stop offset="0%" stop-color="rgb({hi_r},{hi_g},{hi_b})"/>'
        f'<stop offset="55%" stop-color="rgb({r},{g},{b})"/>'
        f'<stop offset="100%" stop-color="rgb({sh_r},{sh_g},{sh_b})"/>'
        '</radialGradient></defs>'
        '<rect width="96" height="96" fill="#090f1a"/>'
        '<path d="M12 72 L48 84 L84 72 L48 60 Z" fill="#141e30" opacity="0.65"/>'
        f'<circle cx="48" cy="46" r="30" fill="url(#sph)" fill-opacity="{alpha:.2f}" stroke="#1e293b" stroke-width="1"/>'
        "</svg>"
    )
    return svg.encode("utf-8")
