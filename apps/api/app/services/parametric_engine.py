from __future__ import annotations

import copy
import math
import uuid
from typing import Any

import numpy as np

from app.core.errors import AppError
from app.services.architectural_components import (
    COMPONENT_DEFAULT_MATERIALS,
    _compute_bounds_from_pts,
    _make_uv_box,
    _merge_parts,
)
from app.services.mesh_texturing import (
    ARCHITECTURAL_MATERIALS,
    encode_textured_glb,
    generate_material_texture_triplet,
)
from app.services.procedural_3d import (
    _box_mesh,
    _combine_meshes,
    _cylinder_mesh,
    _encode_multi_material_glb,
    _norm3,
    _sphere_mesh,
)


def _ensure_valid_positive(name: str, val: Any, *, min_val: float = 0.01, max_val: float = 100.0) -> float:
    try:
        num = float(val)
    except (TypeError, ValueError) as exc:
        raise AppError(
            f"Parameter '{name}' must be a valid number.",
            code="INVALID_PARAMETRIC_CONFIG",
            status_code=422,
        ) from exc
    if not math.isfinite(num) or num < min_val or num > max_val:
        raise AppError(
            f"Parameter '{name}' must be between {min_val} and {max_val} (got {val}).",
            code="INVALID_PARAMETRIC_CONFIG",
            status_code=422,
        )
    return round(num, 4)


def _ensure_int_range(name: str, val: Any, *, min_val: int, max_val: int) -> int:
    try:
        num = int(round(float(val)))
    except (TypeError, ValueError) as exc:
        raise AppError(
            f"Parameter '{name}' must be an integer.",
            code="INVALID_PARAMETRIC_CONFIG",
            status_code=422,
        ) from exc
    if num < min_val or num > max_val:
        raise AppError(
            f"Parameter '{name}' must be between {min_val} and {max_val} (got {num}).",
            code="INVALID_PARAMETRIC_CONFIG",
            status_code=422,
        )
    return num


def _field(
    key: str,
    label: str,
    field_type: str,
    default: Any,
    *,
    min_val: float | None = None,
    max_val: float | None = None,
    step: float | None = None,
    unit: str | None = "m",
    options: list[str] | None = None,
    affects_geometry: bool = True,
) -> dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "fieldType": field_type,
        "defaultValue": default,
        "minValue": min_val,
        "maxValue": max_val,
        "step": step,
        "unit": unit,
        "options": options or [],
        "affectsGeometry": affects_geometry,
    }


MATERIAL_OPTION_LIST = list(ARCHITECTURAL_MATERIALS.keys())


PARAMETRIC_DEFINITIONS: dict[str, dict[str, Any]] = {
    # ---------- 13 BASIC GEOMETRIC PRIMITIVES ----------
    "shape.cube": {
        "name": "Cube",
        "assetType": "primitive",
        "category": "shapes",
        "subcategory": "cube",
        "description": "Editable solid cube primitive with optional edge bevels and segments.",
        "defaults": {"width": 1.0, "height": 1.0, "depth": 1.0, "segments": 1, "bevelRadius": 0.0, "material": "painted_wall"},
        "schema": [
            _field("width", "Width", "number", 1.0, min_val=0.05, max_val=50.0, step=0.05),
            _field("height", "Height", "number", 1.0, min_val=0.05, max_val=50.0, step=0.05),
            _field("depth", "Depth", "number", 1.0, min_val=0.05, max_val=50.0, step=0.05),
            _field("segments", "Segments", "integer", 1, min_val=1, max_val=8, step=1, unit=None),
            _field("bevelRadius", "Bevel Radius", "number", 0.0, min_val=0.0, max_val=0.25, step=0.01),
            _field("material", "Material", "enum", "painted_wall", unit=None, options=MATERIAL_OPTION_LIST, affects_geometry=False),
        ],
    },
    "shape.cuboid": {
        "name": "Cuboid",
        "assetType": "primitive",
        "category": "shapes",
        "subcategory": "cube",
        "description": "Arbitrary W × H × D rectangular cuboid block with UV-tiled faces.",
        "defaults": {"width": 1.6, "height": 0.9, "depth": 1.0, "segments": 1, "bevelRadius": 0.0, "material": "concrete"},
        "schema": [
            _field("width", "Width", "number", 1.6, min_val=0.05, max_val=50.0, step=0.05),
            _field("height", "Height", "number", 0.9, min_val=0.05, max_val=50.0, step=0.05),
            _field("depth", "Depth", "number", 1.0, min_val=0.05, max_val=50.0, step=0.05),
            _field("segments", "Segments", "integer", 1, min_val=1, max_val=8, step=1, unit=None),
            _field("bevelRadius", "Bevel Radius", "number", 0.0, min_val=0.0, max_val=0.25, step=0.01),
            _field("material", "Material", "enum", "concrete", unit=None, options=MATERIAL_OPTION_LIST, affects_geometry=False),
        ],
    },
    "shape.sphere": {
        "name": "Sphere",
        "assetType": "primitive",
        "category": "shapes",
        "subcategory": "sphere",
        "description": "Parametric UV sphere with configurable radius and tessellation segments.",
        "defaults": {"radius": 0.5, "widthSegments": 24, "heightSegments": 16, "material": "metal"},
        "schema": [
            _field("radius", "Radius", "number", 0.5, min_val=0.05, max_val=25.0, step=0.05),
            _field("widthSegments", "Width Segments", "integer", 24, min_val=6, max_val=64, step=2, unit=None),
            _field("heightSegments", "Height Segments", "integer", 16, min_val=4, max_val=48, step=2, unit=None),
            _field("material", "Material", "enum", "metal", unit=None, options=MATERIAL_OPTION_LIST, affects_geometry=False),
        ],
    },
    "shape.cylinder": {
        "name": "Cylinder",
        "assetType": "primitive",
        "category": "shapes",
        "subcategory": "cylinder",
        "description": "Parametric cylinder / tapered frustum with top & bottom radius controls.",
        "defaults": {"radiusTop": 0.4, "radiusBottom": 0.4, "height": 1.4, "radialSegments": 24, "material": "concrete"},
        "schema": [
            _field("radiusTop", "Radius Top", "number", 0.4, min_val=0.0, max_val=25.0, step=0.05),
            _field("radiusBottom", "Radius Bottom", "number", 0.4, min_val=0.02, max_val=25.0, step=0.05),
            _field("height", "Height", "number", 1.4, min_val=0.05, max_val=50.0, step=0.05),
            _field("radialSegments", "Radial Segments", "integer", 24, min_val=6, max_val=64, step=2, unit=None),
            _field("material", "Material", "enum", "concrete", unit=None, options=MATERIAL_OPTION_LIST, affects_geometry=False),
        ],
    },
    "shape.cone": {
        "name": "Cone",
        "assetType": "primitive",
        "category": "shapes",
        "subcategory": "cone",
        "description": "Parametric tapered circular cone.",
        "defaults": {"radius": 0.45, "height": 1.3, "radialSegments": 24, "material": "wood"},
        "schema": [
            _field("radius", "Base Radius", "number", 0.45, min_val=0.05, max_val=25.0, step=0.05),
            _field("height", "Height", "number", 1.3, min_val=0.05, max_val=50.0, step=0.05),
            _field("radialSegments", "Radial Segments", "integer", 24, min_val=6, max_val=64, step=2, unit=None),
            _field("material", "Material", "enum", "wood", unit=None, options=MATERIAL_OPTION_LIST, affects_geometry=False),
        ],
    },
    "shape.torus": {
        "name": "Torus",
        "assetType": "primitive",
        "category": "shapes",
        "subcategory": "torus",
        "description": "Continuous parametric torus ring.",
        "defaults": {"majorRadius": 0.45, "minorRadius": 0.14, "radialSegments": 28, "tubularSegments": 14, "material": "metal"},
        "schema": [
            _field("majorRadius", "Major Radius", "number", 0.45, min_val=0.1, max_val=20.0, step=0.05),
            _field("minorRadius", "Minor Radius", "number", 0.14, min_val=0.02, max_val=8.0, step=0.02),
            _field("radialSegments", "Radial Segments", "integer", 28, min_val=8, max_val=64, step=2, unit=None),
            _field("tubularSegments", "Tubular Segments", "integer", 14, min_val=6, max_val=36, step=2, unit=None),
            _field("material", "Material", "enum", "metal", unit=None, options=MATERIAL_OPTION_LIST, affects_geometry=False),
        ],
    },
    "shape.plane": {
        "name": "Plane",
        "assetType": "primitive",
        "category": "shapes",
        "subcategory": "plane",
        "description": "Thin reference ground plane or deck pad.",
        "defaults": {"width": 2.0, "depth": 2.0, "thickness": 0.04, "material": "concrete"},
        "schema": [
            _field("width", "Width", "number", 2.0, min_val=0.1, max_val=100.0, step=0.1),
            _field("depth", "Depth", "number", 2.0, min_val=0.1, max_val=100.0, step=0.1),
            _field("thickness", "Thickness", "number", 0.04, min_val=0.01, max_val=2.0, step=0.01),
            _field("material", "Material", "enum", "concrete", unit=None, options=MATERIAL_OPTION_LIST, affects_geometry=False),
        ],
    },
    "shape.pyramid": {
        "name": "Pyramid",
        "assetType": "primitive",
        "category": "shapes",
        "subcategory": "pyramid",
        "description": "Polygonal architectural pyramid massing volume.",
        "defaults": {"width": 1.2, "height": 1.1, "depth": 1.2, "sides": 4, "material": "stone"},
        "schema": [
            _field("width", "Base Width", "number", 1.2, min_val=0.1, max_val=50.0, step=0.05),
            _field("height", "Height", "number", 1.1, min_val=0.1, max_val=50.0, step=0.05),
            _field("depth", "Base Depth", "number", 1.2, min_val=0.1, max_val=50.0, step=0.05),
            _field("sides", "Base Sides", "integer", 4, min_val=3, max_val=12, step=1, unit=None),
            _field("material", "Material", "enum", "stone", unit=None, options=MATERIAL_OPTION_LIST, affects_geometry=False),
        ],
    },
    "shape.prism": {
        "name": "Triangular Prism",
        "assetType": "primitive",
        "category": "shapes",
        "subcategory": "prism",
        "description": "Extruded triangular prism massing block.",
        "defaults": {"width": 1.4, "height": 0.9, "depth": 1.6, "material": "glass"},
        "schema": [
            _field("width", "Width", "number", 1.4, min_val=0.1, max_val=50.0, step=0.05),
            _field("height", "Height", "number", 0.9, min_val=0.1, max_val=50.0, step=0.05),
            _field("depth", "Depth", "number", 1.6, min_val=0.1, max_val=50.0, step=0.05),
            _field("material", "Material", "enum", "glass", unit=None, options=MATERIAL_OPTION_LIST, affects_geometry=False),
        ],
    },
    "shape.rect_prism": {
        "name": "Rectangular Prism",
        "assetType": "primitive",
        "category": "shapes",
        "subcategory": "prism",
        "description": "Proportionally dimensioned rectangular prism.",
        "defaults": {"width": 1.8, "height": 1.0, "depth": 0.8, "segments": 1, "material": "wood"},
        "schema": [
            _field("width", "Width", "number", 1.8, min_val=0.05, max_val=50.0, step=0.05),
            _field("height", "Height", "number", 1.0, min_val=0.05, max_val=50.0, step=0.05),
            _field("depth", "Depth", "number", 0.8, min_val=0.05, max_val=50.0, step=0.05),
            _field("segments", "Segments", "integer", 1, min_val=1, max_val=8, step=1, unit=None),
            _field("material", "Material", "enum", "wood", unit=None, options=MATERIAL_OPTION_LIST, affects_geometry=False),
        ],
    },
    "shape.capsule": {
        "name": "Capsule",
        "assetType": "primitive",
        "category": "shapes",
        "subcategory": "capsule",
        "description": "Hemisphere-capped cylinder capsule primitive.",
        "defaults": {"radius": 0.35, "height": 1.6, "radialSegments": 20, "material": "metal"},
        "schema": [
            _field("radius", "Radius", "number", 0.35, min_val=0.05, max_val=15.0, step=0.05),
            _field("height", "Total Height", "number", 1.6, min_val=0.2, max_val=50.0, step=0.05),
            _field("radialSegments", "Radial Segments", "integer", 20, min_val=8, max_val=48, step=2, unit=None),
            _field("material", "Material", "enum", "metal", unit=None, options=MATERIAL_OPTION_LIST, affects_geometry=False),
        ],
    },
    "shape.wedge": {
        "name": "Wedge Ramp",
        "assetType": "primitive",
        "category": "shapes",
        "subcategory": "wedge",
        "description": "Inclined right-triangle wedge ramp block.",
        "defaults": {"width": 1.4, "height": 0.8, "depth": 1.8, "material": "concrete"},
        "schema": [
            _field("width", "Width", "number", 1.4, min_val=0.1, max_val=50.0, step=0.05),
            _field("height", "Height", "number", 0.8, min_val=0.05, max_val=50.0, step=0.05),
            _field("depth", "Depth", "number", 1.8, min_val=0.1, max_val=50.0, step=0.05),
            _field("material", "Material", "enum", "concrete", unit=None, options=MATERIAL_OPTION_LIST, affects_geometry=False),
        ],
    },
    "shape.polygon_extrusion": {
        "name": "Custom Polygon Extrusion",
        "assetType": "primitive",
        "category": "shapes",
        "subcategory": "prism",
        "description": "Extruded n-sided or custom planar polygon volume.",
        "defaults": {"sides": 6, "radius": 0.75, "height": 1.2, "material": "stone"},
        "schema": [
            _field("sides", "Polygon Sides", "integer", 6, min_val=3, max_val=24, step=1, unit=None),
            _field("radius", "Radius", "number", 0.75, min_val=0.05, max_val=25.0, step=0.05),
            _field("height", "Extrude Height", "number", 1.2, min_val=0.05, max_val=50.0, step=0.05),
            _field("material", "Material", "enum", "stone", unit=None, options=MATERIAL_OPTION_LIST, affects_geometry=False),
        ],
    },

    # ---------- 9 PARAMETRIC ARCHITECTURAL COMPONENTS ----------
    "arch.wall": {
        "name": "Exterior Wall",
        "assetType": "parametric",
        "category": "architecture",
        "subcategory": "walls",
        "description": "Parametric structural wall supporting real carved door and window openings.",
        "defaults": {"length": 3.2, "height": 2.8, "thickness": 0.25, "material": "painted_wall", "openings": []},
        "schema": [
            _field("length", "Length", "number", 3.2, min_val=0.3, max_val=60.0, step=0.05),
            _field("height", "Height", "number", 2.8, min_val=0.4, max_val=20.0, step=0.05),
            _field("thickness", "Thickness", "number", 0.25, min_val=0.05, max_val=2.5, step=0.01),
            _field("material", "Material", "enum", "painted_wall", unit=None, options=MATERIAL_OPTION_LIST, affects_geometry=False),
        ],
    },
    "arch.interior_wall": {
        "name": "Interior Partition Wall",
        "assetType": "parametric",
        "category": "architecture",
        "subcategory": "walls",
        "description": "Parametric interior partition wall supporting real carved door and window openings.",
        "defaults": {"length": 2.8, "height": 2.6, "thickness": 0.14, "material": "painted_wall", "openings": []},
        "schema": [
            _field("length", "Length", "number", 2.8, min_val=0.3, max_val=60.0, step=0.05),
            _field("height", "Height", "number", 2.6, min_val=0.4, max_val=20.0, step=0.05),
            _field("thickness", "Thickness", "number", 0.14, min_val=0.04, max_val=1.5, step=0.01),
            _field("material", "Material", "enum", "painted_wall", unit=None, options=MATERIAL_OPTION_LIST, affects_geometry=False),
        ],
    },
    "arch.floor": {
        "name": "Floor Slab",
        "assetType": "parametric",
        "category": "architecture",
        "subcategory": "floors",
        "description": "Parametric structural concrete/timber floor slab.",
        "defaults": {"length": 4.4, "width": 3.4, "thickness": 0.22, "elevation": 0.0, "material": "concrete"},
        "schema": [
            _field("length", "Length (X)", "number", 4.4, min_val=0.2, max_val=80.0, step=0.1),
            _field("width", "Width (Z)", "number", 3.4, min_val=0.2, max_val=80.0, step=0.1),
            _field("thickness", "Thickness", "number", 0.22, min_val=0.04, max_val=2.0, step=0.02),
            _field("elevation", "Elevation", "number", 0.0, min_val=-20.0, max_val=50.0, step=0.05),
            _field("material", "Material", "enum", "concrete", unit=None, options=MATERIAL_OPTION_LIST, affects_geometry=False),
        ],
    },
    "arch.ceiling": {
        "name": "Ceiling Slab",
        "assetType": "parametric",
        "category": "architecture",
        "subcategory": "floors",
        "description": "Parametric interior ceiling slab.",
        "defaults": {"length": 4.4, "width": 3.4, "thickness": 0.16, "elevation": 2.8, "material": "painted_wall"},
        "schema": [
            _field("length", "Length (X)", "number", 4.4, min_val=0.2, max_val=80.0, step=0.1),
            _field("width", "Width (Z)", "number", 3.4, min_val=0.2, max_val=80.0, step=0.1),
            _field("thickness", "Thickness", "number", 0.16, min_val=0.04, max_val=2.0, step=0.02),
            _field("elevation", "Elevation", "number", 2.8, min_val=-20.0, max_val=50.0, step=0.05),
            _field("material", "Material", "enum", "painted_wall", unit=None, options=MATERIAL_OPTION_LIST, affects_geometry=False),
        ],
    },
    "arch.roof": {
        "name": "Parametric Roof",
        "assetType": "parametric",
        "category": "architecture",
        "subcategory": "roofs",
        "description": "Flat, single-slope, or pitched gable roof assembly with overhang and slope.",
        "defaults": {"width": 4.6, "length": 3.6, "thickness": 0.22, "roofType": "gable", "slope": 24.0, "overhang": 0.25, "material": "roofing"},
        "schema": [
            _field("width", "Width (Span)", "number", 4.6, min_val=0.4, max_val=60.0, step=0.1),
            _field("length", "Length (Ridge)", "number", 3.6, min_val=0.4, max_val=60.0, step=0.1),
            _field("thickness", "Thickness", "number", 0.22, min_val=0.05, max_val=1.5, step=0.02),
            _field("roofType", "Roof Type", "enum", "gable", unit=None, options=["flat", "single_slope", "gable"]),
            _field("slope", "Slope Angle", "number", 24.0, min_val=0.0, max_val=60.0, step=1.0, unit="deg"),
            _field("overhang", "Eave Overhang", "number", 0.25, min_val=0.0, max_val=1.5, step=0.05),
            _field("material", "Material", "enum", "roofing", unit=None, options=MATERIAL_OPTION_LIST, affects_geometry=False),
        ],
    },
    "arch.door": {
        "name": "Door Frame & Leaf",
        "assetType": "parametric",
        "category": "architecture",
        "subcategory": "doors",
        "description": "Parametric entry door with adjustable jambs, leaf thickness, and swing direction.",
        "defaults": {"width": 1.0, "height": 2.15, "frameThickness": 0.08, "doorThickness": 0.05, "openingDirection": "inward_right", "material": "wood"},
        "schema": [
            _field("width", "Width", "number", 1.0, min_val=0.4, max_val=4.0, step=0.05),
            _field("height", "Height", "number", 2.15, min_val=1.2, max_val=4.5, step=0.05),
            _field("frameThickness", "Frame Thickness", "number", 0.08, min_val=0.03, max_val=0.25, step=0.01),
            _field("doorThickness", "Door Thickness", "number", 0.05, min_val=0.02, max_val=0.15, step=0.01),
            _field("openingDirection", "Opening Direction", "enum", "inward_right", unit=None, options=["inward_right", "inward_left", "outward_right", "outward_left", "sliding"]),
            _field("material", "Material", "enum", "wood", unit=None, options=MATERIAL_OPTION_LIST, affects_geometry=False),
        ],
    },
    "arch.window": {
        "name": "Window Frame",
        "assetType": "parametric",
        "category": "architecture",
        "subcategory": "windows",
        "description": "Parametric window assembly with configurable mullion arrangement, frame material, and glazing.",
        "defaults": {"width": 1.6, "height": 1.3, "frameThickness": 0.07, "paneArrangement": "double_vertical", "frameMaterial": "metal", "glassMaterial": "glass"},
        "schema": [
            _field("width", "Width", "number", 1.6, min_val=0.3, max_val=10.0, step=0.05),
            _field("height", "Height", "number", 1.3, min_val=0.3, max_val=6.0, step=0.05),
            _field("frameThickness", "Frame Thickness", "number", 0.07, min_val=0.02, max_val=0.2, step=0.01),
            _field("paneArrangement", "Pane Arrangement", "enum", "double_vertical", unit=None, options=["single", "double_vertical", "double_horizontal", "grid_2x2", "triple"]),
            _field("frameMaterial", "Frame Material", "enum", "metal", unit=None, options=["metal", "wood", "painted_wall", "concrete"], affects_geometry=False),
            _field("glassMaterial", "Glass Material", "enum", "glass", unit=None, options=["glass"], affects_geometry=False),
        ],
    },
    "arch.column": {
        "name": "Structural Column",
        "assetType": "parametric",
        "category": "architecture",
        "subcategory": "columns",
        "description": "Square or circular load-bearing column with base plinth and capital.",
        "defaults": {"height": 2.8, "width": 0.36, "crossSection": "square", "material": "stone"},
        "schema": [
            _field("height", "Height", "number", 2.8, min_val=0.4, max_val=20.0, step=0.05),
            _field("width", "Width / Diameter", "number", 0.36, min_val=0.1, max_val=3.0, step=0.02),
            _field("crossSection", "Cross-Section", "enum", "square", unit=None, options=["square", "circular"]),
            _field("material", "Material", "enum", "stone", unit=None, options=MATERIAL_OPTION_LIST, affects_geometry=False),
        ],
    },
    "arch.beam": {
        "name": "Structural Beam",
        "assetType": "parametric",
        "category": "architecture",
        "subcategory": "beams",
        "description": "Wide-flange structural span beam.",
        "defaults": {"length": 3.6, "width": 0.22, "height": 0.34, "material": "metal"},
        "schema": [
            _field("length", "Length", "number", 3.6, min_val=0.3, max_val=40.0, step=0.1),
            _field("width", "Flange Width", "number", 0.22, min_val=0.06, max_val=2.0, step=0.02),
            _field("height", "Beam Height", "number", 0.34, min_val=0.08, max_val=3.0, step=0.02),
            _field("material", "Material", "enum", "metal", unit=None, options=MATERIAL_OPTION_LIST, affects_geometry=False),
        ],
    },
    "arch.stairs": {
        "name": "Staircase",
        "assetType": "parametric",
        "category": "architecture",
        "subcategory": "stairs",
        "description": "Parametric architectural stair flight driven by step count, tread depth, and total height.",
        "defaults": {"totalHeight": 1.8, "width": 1.2, "steps": 10, "treadDepth": 0.28, "material": "concrete"},
        "schema": [
            _field("totalHeight", "Total Height", "number", 1.8, min_val=0.3, max_val=12.0, step=0.05),
            _field("width", "Width", "number", 1.2, min_val=0.4, max_val=6.0, step=0.05),
            _field("steps", "Number of Steps", "integer", 10, min_val=2, max_val=40, step=1, unit=None),
            _field("treadDepth", "Tread Depth", "number", 0.28, min_val=0.12, max_val=0.8, step=0.01),
            _field("material", "Material", "enum", "concrete", unit=None, options=MATERIAL_OPTION_LIST, affects_geometry=False),
        ],
    },
    "arch.railing": {
        "name": "Guard Railing",
        "assetType": "parametric",
        "category": "architecture",
        "subcategory": "railings",
        "description": "Balcony/stair guard railing with configurable length, rail thickness, and post spacing.",
        "defaults": {"length": 2.4, "height": 0.95, "railThickness": 0.06, "postSpacing": 0.8, "material": "metal"},
        "schema": [
            _field("length", "Length", "number", 2.4, min_val=0.3, max_val=40.0, step=0.1),
            _field("height", "Height", "number", 0.95, min_val=0.3, max_val=2.5, step=0.05),
            _field("railThickness", "Rail Thickness", "number", 0.06, min_val=0.02, max_val=0.25, step=0.01),
            _field("postSpacing", "Post Spacing", "number", 0.8, min_val=0.2, max_val=3.0, step=0.05),
            _field("material", "Material", "enum", "metal", unit=None, options=MATERIAL_OPTION_LIST, affects_geometry=False),
        ],
    },
    "furn.sofa": {
        "name": "Modern Sofa",
        "assetType": "parametric",
        "category": "furniture",
        "subcategory": "living_room",
        "description": "Parametric upholstered sofa with adjustable width, height, and seat depth.",
        "defaults": {"width": 2.1, "height": 0.82, "depth": 0.92},
        "schema": [
            _field("width", "Width", "number", 2.1, min_val=0.9, max_val=5.0, step=0.05),
            _field("height", "Height", "number", 0.82, min_val=0.55, max_val=1.4, step=0.02),
            _field("depth", "Depth", "number", 0.92, min_val=0.6, max_val=2.0, step=0.02),
        ],
    },
    "furn.chair": {
        "name": "Accent Chair",
        "assetType": "parametric",
        "category": "furniture",
        "subcategory": "dining_room",
        "description": "Parametric studio accent chair with editable width, seat height, and depth.",
        "defaults": {"width": 0.56, "height": 0.84, "depth": 0.56},
        "schema": [
            _field("width", "Width", "number", 0.56, min_val=0.35, max_val=1.5, step=0.02),
            _field("height", "Height", "number", 0.84, min_val=0.5, max_val=1.5, step=0.02),
            _field("depth", "Depth", "number", 0.56, min_val=0.35, max_val=1.4, step=0.02),
        ],
    },
    "furn.table": {
        "name": "Dining Table",
        "assetType": "parametric",
        "category": "furniture",
        "subcategory": "kitchen",
        "description": "Parametric timber and steel table with editable top dimensions and table height.",
        "defaults": {"width": 1.8, "height": 0.75, "depth": 0.95},
        "schema": [
            _field("width", "Width", "number", 1.8, min_val=0.5, max_val=5.0, step=0.05),
            _field("height", "Height", "number", 0.75, min_val=0.35, max_val=1.3, step=0.02),
            _field("depth", "Depth", "number", 0.95, min_val=0.45, max_val=2.5, step=0.05),
        ],
    },
    "furn.desk": {
        "name": "Studio Office Desk",
        "assetType": "parametric",
        "category": "furniture",
        "subcategory": "office",
        "description": "Parametric workstation desk with side pedestal drawers.",
        "defaults": {"width": 1.5, "height": 0.75, "depth": 0.75},
        "schema": [
            _field("width", "Width", "number", 1.5, min_val=0.7, max_val=4.0, step=0.05),
            _field("height", "Height", "number", 0.75, min_val=0.5, max_val=1.3, step=0.02),
            _field("depth", "Depth", "number", 0.75, min_val=0.45, max_val=1.6, step=0.05),
        ],
    },
    "furn.cabinet": {
        "name": "Credenza Cabinet",
        "assetType": "parametric",
        "category": "furniture",
        "subcategory": "living_room",
        "description": "Parametric storage cabinet with configurable width, height, and depth.",
        "defaults": {"width": 1.4, "height": 0.78, "depth": 0.46},
        "schema": [
            _field("width", "Width", "number", 1.4, min_val=0.4, max_val=4.5, step=0.05),
            _field("height", "Height", "number", 0.78, min_val=0.35, max_val=2.8, step=0.05),
            _field("depth", "Depth", "number", 0.46, min_val=0.25, max_val=1.2, step=0.02),
        ],
    },
    "furn.shelves": {
        "name": "Open Bookshelf",
        "assetType": "parametric",
        "category": "furniture",
        "subcategory": "office",
        "description": "Parametric open bookshelf with configurable shelf count and overall dimensions.",
        "defaults": {"width": 0.95, "height": 1.85, "depth": 0.36, "shelfCount": 4},
        "schema": [
            _field("width", "Width", "number", 0.95, min_val=0.4, max_val=3.5, step=0.05),
            _field("height", "Height", "number", 1.85, min_val=0.5, max_val=3.6, step=0.05),
            _field("depth", "Depth", "number", 0.36, min_val=0.2, max_val=1.0, step=0.02),
            _field("shelfCount", "Shelf Count", "integer", 4, min_val=2, max_val=8, step=1, unit=None),
        ],
    },
    "mach.pipe": {
        "name": "Flanged Pipe Section",
        "assetType": "parametric",
        "category": "machines",
        "subcategory": "piping",
        "description": "Parametric industrial flanged pipe controlled by diameter and segment length.",
        "defaults": {"diameter": 0.36, "length": 1.5},
        "schema": [
            _field("diameter", "Pipe Diameter", "number", 0.36, min_val=0.08, max_val=2.0, step=0.02),
            _field("length", "Pipe Length", "number", 1.5, min_val=0.3, max_val=12.0, step=0.1),
        ],
    },
}


def _segments_intersect_2d(
    a1: tuple[float, float],
    a2: tuple[float, float],
    b1: tuple[float, float],
    b2: tuple[float, float],
) -> bool:
    def _orient(p: tuple[float, float], q: tuple[float, float], r: tuple[float, float]) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    o1 = _orient(a1, a2, b1)
    o2 = _orient(a1, a2, b2)
    o3 = _orient(b1, b2, a1)
    o4 = _orient(b1, b2, a2)
    return (o1 * o2 < -1e-9) and (o3 * o4 < -1e-9)


def validate_polygon_boundary_2d(raw_pts: Any) -> list[tuple[float, float]]:
    if not isinstance(raw_pts, list) or len(raw_pts) < 3:
        raise AppError(
            "Polygon room boundary requires at least 3 vertices.",
            code="INVALID_ROOM_BOUNDARY",
            status_code=422,
        )
    pts: list[tuple[float, float]] = []
    for idx, p in enumerate(raw_pts):
        if isinstance(p, dict) and "x" in p and "z" in p:
            fx, fz = float(p["x"]), float(p["z"])
        elif isinstance(p, (list, tuple)) and len(p) >= 2:
            fx, fz = float(p[0]), float(p[1])
        else:
            raise AppError(
                f"Polygon vertex #{idx + 1} must be [x, z] or {{x, z}}.",
                code="INVALID_ROOM_BOUNDARY",
                status_code=422,
            )
        if not (math.isfinite(fx) and math.isfinite(fz)):
            raise AppError(
                "Polygon vertices must be finite numbers.",
                code="INVALID_ROOM_BOUNDARY",
                status_code=422,
            )
        if not pts or math.hypot(fx - pts[-1][0], fz - pts[-1][1]) > 1e-4:
            pts.append((fx, fz))
    if len(pts) >= 2 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) <= 1e-4:
        pts.pop()
    if len(pts) < 3:
        raise AppError(
            "Polygon room boundary has fewer than 3 distinct vertices.",
            code="INVALID_ROOM_BOUNDARY",
            status_code=422,
        )

    n = len(pts)
    det_sum = sum(
        pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1]
        for i in range(n)
    )
    if abs(det_sum) * 0.5 < 0.25:
        raise AppError(
            "Polygon room area must be at least 0.25 m².",
            code="INVALID_ROOM_BOUNDARY",
            status_code=422,
        )

    for i in range(n):
        a1, a2 = pts[i], pts[(i + 1) % n]
        if math.hypot(a2[0] - a1[0], a2[1] - a1[1]) < 0.1:
            raise AppError(
                "Polygon edges must be at least 0.10m long.",
                code="INVALID_ROOM_BOUNDARY",
                status_code=422,
            )
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            b1, b2 = pts[j], pts[(j + 1) % n]
            if _segments_intersect_2d(a1, a2, b1, b2):
                raise AppError(
                    "Polygon room boundary cannot self-intersect.",
                    code="INVALID_ROOM_BOUNDARY",
                    status_code=422,
                )
    return pts


def _make_polygon_slab_uv_parts(
    pts_in: list[tuple[float, float]], *, thickness: float, uv_scale: float = 0.65
) -> list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]:
    pts = list(pts_in)
    n = len(pts)
    det_sum = sum(
        pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1]
        for i in range(n)
    )
    # In Three.js XZ plane (+Y up), negative det_sum ensures (p1-p0)x(p2-p0) points +Y
    if det_sum > 0:
        pts.reverse()

    # Ear clipping on CCW XZ polygon
    idx_ring = list(range(len(pts)))
    ear_tris: list[tuple[int, int, int]] = []

    def _cross_y(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> float:
        return (b[1] - a[1]) * (c[0] - a[0]) - (b[0] - a[0]) * (c[1] - a[1])

    def _pt_in_tri(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> bool:
        c1 = _cross_y(a, b, p)
        c2 = _cross_y(b, c, p)
        c3 = _cross_y(c, a, p)
        return c1 >= -1e-9 and c2 >= -1e-9 and c3 >= -1e-9

    guard = 0
    while len(idx_ring) > 3 and guard < len(pts) * len(pts) + 10:
        guard += 1
        found = False
        m = len(idx_ring)
        for k in range(m):
            ia = idx_ring[(k - 1) % m]
            ib = idx_ring[k]
            ic = idx_ring[(k + 1) % m]
            pa, pb, pc = pts[ia], pts[ib], pts[ic]
            if _cross_y(pa, pb, pc) <= 1e-9:
                continue
            inside = any(
                idx_ring[t] not in (ia, ib, ic) and _pt_in_tri(pts[idx_ring[t]], pa, pb, pc)
                for t in range(m)
            )
            if inside:
                continue
            ear_tris.append((ia, ib, ic))
            idx_ring.pop(k)
            found = True
            break
        if not found:
            break
    if len(idx_ring) == 3:
        ear_tris.append((idx_ring[0], idx_ring[1], idx_ring[2]))

    hy = thickness * 0.5
    verts: list[list[float]] = []
    norms: list[list[float]] = []
    uvs: list[list[float]] = []
    tris: list[list[int]] = []

    for ia, ib, ic in ear_tris:
        pa, pb, pc = pts[ia], pts[ib], pts[ic]
        base = len(verts)
        for px, pz in (pa, pb, pc):
            verts.append([px, hy, pz])
            norms.append([0.0, 1.0, 0.0])
            uvs.append([px * uv_scale, pz * uv_scale])
        tris.append([base, base + 1, base + 2])

        base_b = len(verts)
        for px, pz in (pa, pc, pb):
            verts.append([px, -hy, pz])
            norms.append([0.0, -1.0, 0.0])
            uvs.append([px * uv_scale, pz * uv_scale])
        tris.append([base_b, base_b + 1, base_b + 2])

    for i in range(len(pts)):
        x0, z0 = pts[i]
        x1, z1 = pts[(i + 1) % len(pts)]
        dx, dz = x1 - x0, z1 - z0
        elen = max(1e-5, math.hypot(dx, dz))
        nx, nz = -dz / elen, dx / elen
        base = len(verts)
        verts.extend([
            [x0, -hy, z0],
            [x1, -hy, z1],
            [x1, hy, z1],
            [x0, hy, z0],
        ])
        norms.extend([[nx, 0.0, nz]] * 4)
        uvs.extend([
            [0.0, 0.0],
            [elen * uv_scale, 0.0],
            [elen * uv_scale, thickness * uv_scale],
            [0.0, thickness * uv_scale],
        ])
        tris.extend([[base, base + 1, base + 2], [base, base + 2, base + 3]])

    return [(
        np.asarray(verts, dtype=np.float32),
        np.asarray(norms, dtype=np.float32),
        np.asarray(uvs, dtype=np.float32),
        np.asarray(tris, dtype=np.uint32),
    )]


def validate_wall_openings(
    openings_raw: Any, *, wall_length: float, wall_height: float
) -> list[dict[str, Any]]:
    if not openings_raw:
        return []
    if not isinstance(openings_raw, list):
        raise AppError("Wall openings must be a list.", code="INVALID_PARAMETRIC_CONFIG", status_code=422)

    validated: list[dict[str, Any]] = []
    half_l = wall_length * 0.5
    margin_x = 0.04
    margin_top = 0.04

    for idx, item in enumerate(openings_raw):
        if not isinstance(item, dict):
            raise AppError(f"Opening #{idx + 1} must be an object.", code="INVALID_PARAMETRIC_CONFIG", status_code=422)
        op_type = str(item.get("type") or "window").lower()
        if op_type not in ("door", "window", "opening"):
            raise AppError(f"Unsupported opening type '{op_type}'.", code="INVALID_PARAMETRIC_CONFIG", status_code=422)

        ow = _ensure_valid_positive(f"opening[{idx}].width", item.get("width", 1.1 if op_type == "window" else 0.95), min_val=0.15, max_val=20.0)
        oh = _ensure_valid_positive(f"opening[{idx}].height", item.get("height", 1.1 if op_type == "window" else 2.05), min_val=0.15, max_val=15.0)
        sill = float(item.get("sillHeight", 0.95 if op_type == "window" else 0.0))
        if op_type in ("door", "opening"):
            sill = max(0.0, float(item.get("sillHeight", 0.0)))
        if sill < 0.0 or not math.isfinite(sill):
            raise AppError("Opening sillHeight must be >= 0.", code="INVALID_PARAMETRIC_CONFIG", status_code=422)
        x_off = float(item.get("xOffset", 0.0))
        if not math.isfinite(x_off):
            raise AppError("Opening xOffset must be finite.", code="INVALID_PARAMETRIC_CONFIG", status_code=422)

        left = x_off - ow * 0.5
        right = x_off + ow * 0.5
        bottom = sill
        top = sill + oh

        if left < -half_l + margin_x or right > half_l - margin_x:
            raise AppError(
                f"{op_type.title()} opening width ({ow:.2f}m at offset {x_off:.2f}m) exceeds host wall length ({wall_length:.2f}m).",
                code="OPENING_EXCEEDS_WALL",
                status_code=422,
            )
        if top > wall_height - margin_top:
            raise AppError(
                f"{op_type.title()} opening top ({top:.2f}m) exceeds host wall height ({wall_height:.2f}m).",
                code="OPENING_EXCEEDS_WALL",
                status_code=422,
            )

        panes = _ensure_int_range(f"opening[{idx}].panes", item.get("panes", 2), min_val=1, max_val=4)
        frame_t = _ensure_valid_positive(f"opening[{idx}].frameThickness", item.get("frameThickness", 0.06), min_val=0.02, max_val=0.2)

        for prev in validated:
            p_left = prev["xOffset"] - prev["width"] * 0.5
            p_right = prev["xOffset"] + prev["width"] * 0.5
            p_bot = prev["sillHeight"]
            p_top = prev["sillHeight"] + prev["height"]
            if right > p_left + 0.02 and p_right > left + 0.02 and top > p_bot + 0.02 and p_top > bottom + 0.02:
                raise AppError(
                    "Wall openings cannot overlap each other.",
                    code="OVERLAPPING_OPENINGS",
                    status_code=422,
                )

        validated.append(
            {
                "id": str(item.get("id") or f"op-{uuid.uuid4().hex[:8]}"),
                "type": op_type,
                "xOffset": round(x_off, 4),
                "sillHeight": round(sill, 4),
                "width": ow,
                "height": oh,
                "panes": panes,
                "frameThickness": frame_t,
                "openingDirection": str(item.get("openingDirection") or "inward_right"),
            }
        )

    return validated


def validate_and_normalize_parameters(
    slug: str, raw_params: dict[str, Any] | None
) -> dict[str, Any]:
    """Validate and normalize parameter configuration deterministically for any parametric slug."""
    defn = PARAMETRIC_DEFINITIONS.get(slug)
    if defn is None:
        return copy.deepcopy(raw_params or {})

    merged = copy.deepcopy(defn["defaults"])
    if raw_params:
        for k, v in raw_params.items():
            if v is not None:
                merged[k] = v

    # Alias legacy width/depth -> length for walls/beams/railings cleanly
    if slug in ("arch.wall", "arch.interior_wall"):
        if "length" not in (raw_params or {}) and raw_params and "width" in raw_params:
            merged["length"] = raw_params["width"]
        length = _ensure_valid_positive("length", merged.get("length"), min_val=0.3, max_val=60.0)
        height = _ensure_valid_positive("height", merged.get("height"), min_val=0.4, max_val=20.0)
        thickness = _ensure_valid_positive("thickness", merged.get("thickness"), min_val=0.04, max_val=2.5)
        openings = validate_wall_openings(
            merged.get("openings") or [], wall_length=length, wall_height=height
        )
        merged.update(
            {
                "length": length,
                "width": length,
                "height": height,
                "thickness": thickness,
                "openings": openings,
            }
        )
    elif slug in ("shape.cube", "shape.cuboid", "shape.rect_prism"):
        w = _ensure_valid_positive("width", merged.get("width"), min_val=0.05, max_val=50.0)
        h = _ensure_valid_positive("height", merged.get("height"), min_val=0.05, max_val=50.0)
        d = _ensure_valid_positive("depth", merged.get("depth"), min_val=0.05, max_val=50.0)
        segs = _ensure_int_range("segments", merged.get("segments", 1), min_val=1, max_val=8)
        bev = _ensure_valid_positive("bevelRadius", merged.get("bevelRadius", 0.0), min_val=0.0, max_val=0.25)
        if bev > min(w, h, d) * 0.35:
            raise AppError("bevelRadius must be <= 35% of smallest box dimension.", code="INVALID_PARAMETRIC_CONFIG", status_code=422)
        merged.update({"width": w, "height": h, "depth": d, "segments": segs, "bevelRadius": bev})
    elif slug == "shape.sphere":
        r = _ensure_valid_positive("radius", merged.get("radius"), min_val=0.05, max_val=25.0)
        ws = _ensure_int_range("widthSegments", merged.get("widthSegments", 24), min_val=6, max_val=64)
        hs = _ensure_int_range("heightSegments", merged.get("heightSegments", 16), min_val=4, max_val=48)
        merged.update({"radius": r, "widthSegments": ws, "heightSegments": hs})
    elif slug == "shape.cylinder":
        rt = _ensure_valid_positive("radiusTop", merged.get("radiusTop"), min_val=0.0, max_val=25.0)
        rb = _ensure_valid_positive("radiusBottom", merged.get("radiusBottom"), min_val=0.02, max_val=25.0)
        if rt == 0.0 and rb == 0.0:
            raise AppError("Cylinder top and bottom radii cannot both be zero.", code="INVALID_PARAMETRIC_CONFIG", status_code=422)
        h = _ensure_valid_positive("height", merged.get("height"), min_val=0.05, max_val=50.0)
        rs = _ensure_int_range("radialSegments", merged.get("radialSegments", 24), min_val=6, max_val=64)
        merged.update({"radiusTop": rt, "radiusBottom": rb, "height": h, "radialSegments": rs})
    elif slug == "shape.cone":
        r = _ensure_valid_positive("radius", merged.get("radius"), min_val=0.05, max_val=25.0)
        h = _ensure_valid_positive("height", merged.get("height"), min_val=0.05, max_val=50.0)
        rs = _ensure_int_range("radialSegments", merged.get("radialSegments", 24), min_val=6, max_val=64)
        merged.update({"radius": r, "height": h, "radialSegments": rs})
    elif slug == "shape.torus":
        maj = _ensure_valid_positive("majorRadius", merged.get("majorRadius"), min_val=0.1, max_val=20.0)
        min_r = _ensure_valid_positive("minorRadius", merged.get("minorRadius"), min_val=0.02, max_val=8.0)
        if min_r >= maj:
            raise AppError("Torus minorRadius must be strictly smaller than majorRadius.", code="INVALID_PARAMETRIC_CONFIG", status_code=422)
        rs = _ensure_int_range("radialSegments", merged.get("radialSegments", 28), min_val=8, max_val=64)
        ts = _ensure_int_range("tubularSegments", merged.get("tubularSegments", 14), min_val=6, max_val=36)
        merged.update({"majorRadius": maj, "minorRadius": min_r, "radialSegments": rs, "tubularSegments": ts})
    elif slug == "shape.plane":
        w = _ensure_valid_positive("width", merged.get("width"), min_val=0.1, max_val=100.0)
        d = _ensure_valid_positive("depth", merged.get("depth"), min_val=0.1, max_val=100.0)
        t = _ensure_valid_positive("thickness", merged.get("thickness", 0.04), min_val=0.01, max_val=2.0)
        merged.update({"width": w, "depth": d, "thickness": t})
    elif slug == "shape.pyramid":
        w = _ensure_valid_positive("width", merged.get("width"), min_val=0.1, max_val=50.0)
        h = _ensure_valid_positive("height", merged.get("height"), min_val=0.1, max_val=50.0)
        d = _ensure_valid_positive("depth", merged.get("depth"), min_val=0.1, max_val=50.0)
        sides = _ensure_int_range("sides", merged.get("sides", 4), min_val=3, max_val=12)
        merged.update({"width": w, "height": h, "depth": d, "sides": sides})
    elif slug in ("shape.prism", "shape.wedge"):
        w = _ensure_valid_positive("width", merged.get("width"), min_val=0.1, max_val=50.0)
        h = _ensure_valid_positive("height", merged.get("height"), min_val=0.05, max_val=50.0)
        d = _ensure_valid_positive("depth", merged.get("depth"), min_val=0.1, max_val=50.0)
        merged.update({"width": w, "height": h, "depth": d})
    elif slug == "shape.capsule":
        r = _ensure_valid_positive("radius", merged.get("radius"), min_val=0.05, max_val=15.0)
        h = _ensure_valid_positive("height", merged.get("height"), min_val=r * 2.0 + 0.05, max_val=50.0)
        rs = _ensure_int_range("radialSegments", merged.get("radialSegments", 20), min_val=8, max_val=48)
        merged.update({"radius": r, "height": h, "radialSegments": rs})
    elif slug == "shape.polygon_extrusion":
        sides = _ensure_int_range("sides", merged.get("sides", 6), min_val=3, max_val=24)
        r = _ensure_valid_positive("radius", merged.get("radius"), min_val=0.05, max_val=25.0)
        h = _ensure_valid_positive("height", merged.get("height"), min_val=0.05, max_val=50.0)
        merged.update({"sides": sides, "radius": r, "height": h})
    elif slug in ("arch.floor", "arch.ceiling"):
        l = _ensure_valid_positive("length", merged.get("length"), min_val=0.2, max_val=80.0)
        w = _ensure_valid_positive("width", merged.get("width"), min_val=0.2, max_val=80.0)
        t = _ensure_valid_positive("thickness", merged.get("thickness"), min_val=0.04, max_val=2.0)
        elev = float(merged.get("elevation", 0.0))
        if not math.isfinite(elev) or elev < -20.0 or elev > 50.0:
            raise AppError("elevation must be between -20 and 50m.", code="INVALID_PARAMETRIC_CONFIG", status_code=422)
        poly_raw = merged.get("polygonPoints")
        if poly_raw is not None:
            pts = validate_polygon_boundary_2d(poly_raw)
            xs = [p[0] for p in pts]
            zs = [p[1] for p in pts]
            l = max(0.2, round(max(xs) - min(xs), 4))
            w = max(0.2, round(max(zs) - min(zs), 4))
            merged["polygonPoints"] = [[round(p[0], 4), round(p[1], 4)] for p in pts]
        merged.update({"length": l, "width": w, "thickness": t, "elevation": round(elev, 4)})
    elif slug == "arch.roof":
        w = _ensure_valid_positive("width", merged.get("width"), min_val=0.4, max_val=60.0)
        l = _ensure_valid_positive("length", merged.get("length"), min_val=0.4, max_val=60.0)
        t = _ensure_valid_positive("thickness", merged.get("thickness"), min_val=0.05, max_val=1.5)
        rt = str(merged.get("roofType") or "gable")
        if rt not in ("flat", "single_slope", "gable"):
            raise AppError("roofType must be 'flat', 'single_slope', or 'gable'.", code="INVALID_PARAMETRIC_CONFIG", status_code=422)
        slope = _ensure_valid_positive("slope", merged.get("slope", 24.0), min_val=0.0, max_val=60.0)
        overhang = _ensure_valid_positive("overhang", merged.get("overhang", 0.25), min_val=0.0, max_val=1.5)
        merged.update({"width": w, "length": l, "thickness": t, "roofType": rt, "slope": slope, "overhang": overhang})
    elif slug == "arch.door":
        w = _ensure_valid_positive("width", merged.get("width"), min_val=0.4, max_val=4.0)
        h = _ensure_valid_positive("height", merged.get("height"), min_val=1.2, max_val=4.5)
        ft = _ensure_valid_positive("frameThickness", merged.get("frameThickness", 0.08), min_val=0.03, max_val=0.25)
        dt = _ensure_valid_positive("doorThickness", merged.get("doorThickness", 0.05), min_val=0.02, max_val=0.15)
        od = str(merged.get("openingDirection") or "inward_right")
        if od not in ("inward_right", "inward_left", "outward_right", "outward_left", "sliding"):
            raise AppError("Invalid door openingDirection.", code="INVALID_PARAMETRIC_CONFIG", status_code=422)
        merged.update({"width": w, "height": h, "frameThickness": ft, "doorThickness": dt, "openingDirection": od})
    elif slug == "arch.window":
        w = _ensure_valid_positive("width", merged.get("width"), min_val=0.3, max_val=10.0)
        h = _ensure_valid_positive("height", merged.get("height"), min_val=0.3, max_val=6.0)
        ft = _ensure_valid_positive("frameThickness", merged.get("frameThickness", 0.07), min_val=0.02, max_val=0.2)
        pa = str(merged.get("paneArrangement") or "double_vertical")
        if pa not in ("single", "double_vertical", "double_horizontal", "grid_2x2", "triple"):
            raise AppError("Invalid window paneArrangement.", code="INVALID_PARAMETRIC_CONFIG", status_code=422)
        merged.update({"width": w, "height": h, "frameThickness": ft, "paneArrangement": pa})
    elif slug == "arch.column":
        h = _ensure_valid_positive("height", merged.get("height"), min_val=0.4, max_val=20.0)
        w = _ensure_valid_positive("width", merged.get("width"), min_val=0.1, max_val=3.0)
        cs = str(merged.get("crossSection") or "square")
        if cs not in ("square", "circular"):
            raise AppError("crossSection must be 'square' or 'circular'.", code="INVALID_PARAMETRIC_CONFIG", status_code=422)
        merged.update({"height": h, "width": w, "crossSection": cs})
    elif slug == "arch.beam":
        l = _ensure_valid_positive("length", merged.get("length"), min_val=0.3, max_val=40.0)
        w = _ensure_valid_positive("width", merged.get("width"), min_val=0.06, max_val=2.0)
        h = _ensure_valid_positive("height", merged.get("height"), min_val=0.08, max_val=3.0)
        merged.update({"length": l, "width": w, "height": h})
    elif slug == "arch.stairs":
        th = _ensure_valid_positive("totalHeight", merged.get("totalHeight"), min_val=0.3, max_val=12.0)
        w = _ensure_valid_positive("width", merged.get("width"), min_val=0.4, max_val=6.0)
        steps = _ensure_int_range("steps", merged.get("steps", 10), min_val=2, max_val=40)
        td = _ensure_valid_positive("treadDepth", merged.get("treadDepth", 0.28), min_val=0.12, max_val=0.8)
        riser_h = round(th / steps, 4)
        merged.update({"totalHeight": th, "width": w, "steps": steps, "treadDepth": td, "riserHeight": riser_h})
    elif slug == "arch.railing":
        l = _ensure_valid_positive("length", merged.get("length"), min_val=0.3, max_val=40.0)
        h = _ensure_valid_positive("height", merged.get("height"), min_val=0.3, max_val=2.5)
        rt = _ensure_valid_positive("railThickness", merged.get("railThickness", 0.06), min_val=0.02, max_val=0.25)
        ps = _ensure_valid_positive("postSpacing", merged.get("postSpacing", 0.8), min_val=0.2, max_val=3.0)
        merged.update({"length": l, "height": h, "railThickness": rt, "postSpacing": ps})
    elif slug in ("furn.sofa", "furn.chair", "furn.table", "furn.desk", "furn.cabinet", "furn.shelves"):
        spec_d = PARAMETRIC_DEFINITIONS[slug]["defaults"]
        w = _ensure_valid_positive("width", merged.get("width", spec_d["width"]), min_val=0.25, max_val=8.0)
        h = _ensure_valid_positive("height", merged.get("height", spec_d["height"]), min_val=0.25, max_val=5.0)
        d = _ensure_valid_positive("depth", merged.get("depth", spec_d["depth"]), min_val=0.2, max_val=4.0)
        merged.update({"width": w, "height": h, "depth": d})
        if slug == "furn.shelves":
            sc = _ensure_int_range("shelfCount", merged.get("shelfCount", 4), min_val=2, max_val=8)
            merged["shelfCount"] = sc
    elif slug == "mach.pipe":
        diam = _ensure_valid_positive("diameter", merged.get("diameter", 0.36), min_val=0.08, max_val=2.0)
        plen = _ensure_valid_positive("length", merged.get("length", 1.5), min_val=0.3, max_val=12.0)
        merged.update({"diameter": diam, "length": plen})

    return merged


def _build_polygon_prism_mesh(
    pts_xz: list[tuple[float, float]], height: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Extrude a CCW planar polygon in XZ across [-height/2, +height/2]."""
    hy = height * 0.5
    n = len(pts_xz)
    pos: list[tuple[float, float, float]] = []
    nrm: list[tuple[float, float, float]] = []
    idx: list[int] = []

    # Side quads
    for i in range(n):
        x0, z0 = pts_xz[i]
        x1, z1 = pts_xz[(i + 1) % n]
        dx, dz = x1 - x0, z1 - z0
        sn = _norm3(-dz, 0.0, dx)
        b = len(pos)
        pos.extend([(x0, -hy, z0), (x1, -hy, z1), (x1, hy, z1), (x0, hy, z0)])
        nrm.extend([sn] * 4)
        idx.extend([b, b + 1, b + 2, b, b + 2, b + 3])

    # Top fan cap (+Y)
    top_center_idx = len(pos)
    pos.append((0.0, hy, 0.0))
    nrm.append((0.0, 1.0, 0.0))
    for i in range(n):
        pos.append((pts_xz[i][0], hy, pts_xz[i][1]))
        nrm.append((0.0, 1.0, 0.0))
    for i in range(n):
        nxt = (i + 1) % n
        idx.extend([top_center_idx, top_center_idx + 1 + nxt, top_center_idx + 1 + i])

    # Bottom fan cap (-Y)
    bot_center_idx = len(pos)
    pos.append((0.0, -hy, 0.0))
    nrm.append((0.0, -1.0, 0.0))
    for i in range(n):
        pos.append((pts_xz[i][0], -hy, pts_xz[i][1]))
        nrm.append((0.0, -1.0, 0.0))
    for i in range(n):
        nxt = (i + 1) % n
        idx.extend([bot_center_idx, bot_center_idx + 1 + i, bot_center_idx + 1 + nxt])

    return (
        np.asarray(pos, dtype=np.float32),
        np.asarray(nrm, dtype=np.float32),
        np.asarray(idx, dtype=np.uint32),
    )


def _textured_glb_from_uv_parts(
    parts: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]],
    *,
    mat_name: str,
    label: str,
    tint_rgb: list[float] | None = None,
) -> tuple[bytes, dict[str, Any]]:
    verts, norms, uvs, tris = _merge_parts(parts)
    safe_mat = mat_name if mat_name in ARCHITECTURAL_MATERIALS else "concrete"
    albedo_png, mr_png, norm_png = generate_material_texture_triplet(
        safe_mat,
        tint_rgb=tint_rgb if isinstance(tint_rgb, list) else None,
        size=256,
    )
    mat_spec = ARCHITECTURAL_MATERIALS[safe_mat]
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
        alpha_blend=(safe_mat == "glass"),
        emissive_factor=mat_spec.get("emissive"),
    )
    bounds = _compute_bounds_from_pts(verts.astype(np.float64))
    return glb_bytes, {
        "bounds": bounds,
        "triangleCount": int(len(tris)),
        "vertexCount": int(len(verts)),
        "material": safe_mat,
        "materialSlots": [{"name": safe_mat}],
    }


def _generate_wall_with_openings_glb(params: dict[str, Any], label: str) -> tuple[bytes, dict[str, Any]]:
    """Build real solid 3D wall geometry with carved rectilinear openings + framed doors/windows."""
    L = float(params["length"])
    H = float(params["height"])
    T = float(params["thickness"])
    openings: list[dict[str, Any]] = params.get("openings") or []
    mat_name = str(params.get("material") or "painted_wall")
    tint_rgb = params.get("colorRgb") if isinstance(params.get("colorRgb"), list) else None

    if not openings:
        parts = [_make_uv_box(0.0, 0.0, 0.0, L, H, T, uv_scale=0.65)]
        return _textured_glb_from_uv_parts(parts, mat_name=mat_name, label=label, tint_rgb=tint_rgb)

    # Rectilinear partition of [-L/2, L/2] x [-H/2, H/2] around all carved openings
    xs = sorted({round(-L * 0.5, 4), round(L * 0.5, 4)} | {
        round(val, 4)
        for o in openings
        for val in (o["xOffset"] - o["width"] * 0.5, o["xOffset"] + o["width"] * 0.5)
    })
    ys = sorted({round(-H * 0.5, 4), round(H * 0.5, 4)} | {
        round(val, 4)
        for o in openings
        for val in (o["sillHeight"] - H * 0.5, o["sillHeight"] + o["height"] - H * 0.5)
    })

    def _is_covered(cx: float, cy: float) -> bool:
        for o in openings:
            ol = o["xOffset"] - o["width"] * 0.5
            oright = o["xOffset"] + o["width"] * 0.5
            ob = o["sillHeight"] - H * 0.5
            ot = o["sillHeight"] + o["height"] - H * 0.5
            if ol < cx < oright and ob < cy < ot:
                return True
        return False

    wall_uv_parts: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = []
    for xi in range(len(xs) - 1):
        cw = xs[xi + 1] - xs[xi]
        if cw <= 1e-4:
            continue
        cx = (xs[xi] + xs[xi + 1]) * 0.5
        for yi in range(len(ys) - 1):
            ch = ys[yi + 1] - ys[yi]
            if ch <= 1e-4:
                continue
            cy = (ys[yi] + ys[yi + 1]) * 0.5
            if not _is_covered(cx, cy):
                wall_uv_parts.append(_make_uv_box(cx, cy, 0.0, cw, ch, T, uv_scale=0.65))

    # Build multi-material GLB combining textured wall cells + trim frames + glass panes/door leaves
    w_verts, w_norms, _, w_tris = _merge_parts(wall_uv_parts)
    mat_spec = ARCHITECTURAL_MATERIALS.get(mat_name, ARCHITECTURAL_MATERIALS["painted_wall"])
    wall_col = tint_rgb[:3] if tint_rgb and len(tint_rgb) >= 3 else mat_spec["baseColor"]

    frame_meshes: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    glass_meshes: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    door_meshes: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []

    for o in openings:
        ox = float(o["xOffset"])
        ow = float(o["width"])
        oh = float(o["height"])
        oy = float(o["sillHeight"]) + oh * 0.5 - H * 0.5
        ft = float(o.get("frameThickness", 0.06))
        fd = max(T * 1.08, 0.08)

        if o["type"] == "window":
            # Jambs, sill, header
            frame_meshes.append(_box_mesh(ox, oy + oh * 0.5 - ft * 0.5, 0.0, ow, ft, fd))
            frame_meshes.append(_box_mesh(ox, oy - oh * 0.5 + ft * 0.5, 0.0, ow, ft * 1.15, fd * 1.1))
            frame_meshes.append(_box_mesh(ox - ow * 0.5 + ft * 0.5, oy, 0.0, ft, oh - 2 * ft, fd))
            frame_meshes.append(_box_mesh(ox + ow * 0.5 - ft * 0.5, oy, 0.0, ft, oh - 2 * ft, fd))
            panes = int(o.get("panes", 2))
            if panes >= 2:
                for p in range(1, panes):
                    mx = ox - ow * 0.5 + (ow * p) / panes
                    frame_meshes.append(_box_mesh(mx, oy, 0.0, ft * 0.65, oh - 2 * ft, fd * 0.75))
            glass_meshes.append(_box_mesh(ox, oy, 0.0, max(0.08, ow - 2 * ft), max(0.08, oh - 2 * ft), 0.02))
        elif o["type"] == "opening":
            # Cased pass-through opening (jambs & header, no solid door leaf)
            frame_meshes.append(_box_mesh(ox, oy + oh * 0.5 - ft * 0.5, 0.0, ow, ft, fd))
            frame_meshes.append(_box_mesh(ox - ow * 0.5 + ft * 0.5, oy, 0.0, ft, oh, fd))
            frame_meshes.append(_box_mesh(ox + ow * 0.5 - ft * 0.5, oy, 0.0, ft, oh, fd))
        else:
            # Door frame + slightly recessed door panel
            frame_meshes.append(_box_mesh(ox, oy + oh * 0.5 - ft * 0.5, 0.0, ow, ft, fd))
            frame_meshes.append(_box_mesh(ox - ow * 0.5 + ft * 0.5, oy, 0.0, ft, oh, fd))
            frame_meshes.append(_box_mesh(ox + ow * 0.5 - ft * 0.5, oy, 0.0, ft, oh, fd))
            door_meshes.append(_box_mesh(ox, oy - ft * 0.3, 0.0, max(0.15, ow - 2 * ft), max(0.3, oh - ft), 0.045))

    multi_parts: list[dict[str, Any]] = [
        {
            "name": "WallStructure",
            "meshes": [(w_verts, w_norms, w_tris.reshape(-1).astype(np.uint32))],
            "material": {
                "name": mat_name,
                "colorRgb": wall_col,
                "metallic": float(mat_spec["metallic"]),
                "roughness": float(mat_spec["roughness"]),
            },
        }
    ]
    if frame_meshes:
        multi_parts.append(
            {
                "name": "OpeningFrames",
                "meshes": frame_meshes,
                "material": {"name": "FrameMetal", "colorRgb": [0.22, 0.25, 0.30], "metallic": 0.45, "roughness": 0.35},
            }
        )
    if glass_meshes:
        multi_parts.append(
            {
                "name": "WindowGlazing",
                "meshes": glass_meshes,
                "material": {"name": "glass", "colorRgb": [0.38, 0.76, 0.94], "metallic": 0.1, "roughness": 0.08, "alpha": 0.45},
            }
        )
    if door_meshes:
        multi_parts.append(
            {
                "name": "DoorLeaf",
                "meshes": door_meshes,
                "material": {"name": "wood", "colorRgb": [0.58, 0.38, 0.21], "metallic": 0.04, "roughness": 0.60},
            }
        )

    glb_bytes, bounds, tri_count = _encode_multi_material_glb(multi_parts)
    return glb_bytes, {
        "bounds": bounds,
        "triangleCount": int(tri_count),
        "vertexCount": int(len(w_verts)),
        "material": mat_name,
        "materialSlots": [p["material"] for p in multi_parts],
    }


def _generate_gable_or_sloped_roof(params: dict[str, Any], label: str) -> tuple[bytes, dict[str, Any]]:
    w = float(params["width"]) + 2.0 * float(params.get("overhang", 0.25))
    l = float(params["length"]) + 2.0 * float(params.get("overhang", 0.25))
    t = float(params["thickness"])
    rt = str(params.get("roofType") or "gable")
    slope_deg = float(params.get("slope", 24.0))
    mat_name = str(params.get("material") or "roofing")
    mat_spec = ARCHITECTURAL_MATERIALS.get(mat_name, ARCHITECTURAL_MATERIALS["roofing"])

    if rt == "flat" or slope_deg <= 0.5:
        parts = [
            _make_uv_box(0.0, -t * 0.2, 0.0, w, t * 0.6, l, uv_scale=0.65),
            _make_uv_box(0.0, t * 0.25, 0.0, w * 0.94, t * 0.5, l * 0.94, uv_scale=0.65),
        ]
        return _textured_glb_from_uv_parts(parts, mat_name=mat_name, label=label)

    rise = max(0.12, math.tan(math.radians(slope_deg)) * (w * 0.5 if rt == "gable" else w))
    hx, hz, hy = w * 0.5, l * 0.5, rise * 0.5

    if rt == "single_slope":
        # Monopitch wedge rising toward -X or +X
        p0 = (-hx, -hy, hz)
        p1 = (hx, -hy, hz)
        p2 = (hx, hy, hz)
        p3 = (-hx, -hy, -hz)
        p4 = (hx, -hy, -hz)
        p5 = (hx, hy, -hz)
        tris_v = [(p0, p1, p2), (p4, p3, p5), (p0, p2, p5), (p0, p5, p3), (p1, p4, p5), (p1, p5, p2), (p0, p3, p4), (p0, p4, p1)]
    else:
        # Gable roof along Z ridge
        p_fl = (-hx, -hy, hz)
        p_fr = (hx, -hy, hz)
        p_ft = (0.0, hy, hz)
        p_bl = (-hx, -hy, -hz)
        p_br = (hx, -hy, -hz)
        p_bt = (0.0, hy, -hz)
        tris_v = [
            (p_fl, p_fr, p_ft),
            (p_br, p_bl, p_bt),
            (p_fl, p_ft, p_bt),
            (p_fl, p_bt, p_bl),
            (p_fr, p_bt, p_ft),
            (p_fr, p_br, p_bt),
            (p_fl, p_bl, p_br),
            (p_fl, p_br, p_fr),
        ]

    pos: list[tuple[float, float, float]] = []
    nrm: list[tuple[float, float, float]] = []
    idx: list[int] = []
    for a, b, c in tris_v:
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        n = _norm3(uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx)
        base = len(pos)
        pos.extend([a, b, c])
        nrm.extend([n] * 3)
        idx.extend([base, base + 1, base + 2])

    gable_mesh = (
        np.asarray(pos, dtype=np.float32),
        np.asarray(nrm, dtype=np.float32),
        np.asarray(idx, dtype=np.uint32),
    )
    fascia = _box_mesh(0.0, -hy - t * 0.3, 0.0, w, t * 0.6, l)
    multi = [
        {
            "name": "RoofSlope",
            "meshes": [gable_mesh, fascia],
            "material": {
                "name": mat_name,
                "colorRgb": list(mat_spec["baseColor"]),
                "metallic": float(mat_spec["metallic"]),
                "roughness": float(mat_spec["roughness"]),
            },
        }
    ]
    glb_bytes, bounds, tri_count = _encode_multi_material_glb(multi)
    return glb_bytes, {
        "bounds": bounds,
        "triangleCount": int(tri_count),
        "material": mat_name,
        "materialSlots": [multi[0]["material"]],
    }


def _generate_parametric_window_glb(params: dict[str, Any], label: str) -> tuple[bytes, dict[str, Any]]:
    w = float(params["width"])
    h = float(params["height"])
    ft = float(params.get("frameThickness", 0.07))
    pa = str(params.get("paneArrangement") or "double_vertical")
    frame_mat = str(params.get("frameMaterial") or "metal")
    frame_spec = ARCHITECTURAL_MATERIALS.get(frame_mat, ARCHITECTURAL_MATERIALS["metal"])
    fd = 0.14

    frame_meshes = [
        _box_mesh(0.0, h * 0.5 - ft * 0.5, 0.0, w, ft, fd),
        _box_mesh(0.0, -h * 0.5 + ft * 0.5, 0.0, w, ft * 1.25, fd * 1.15),
        _box_mesh(-w * 0.5 + ft * 0.5, 0.0, 0.0, ft, h - 2 * ft, fd),
        _box_mesh(w * 0.5 - ft * 0.5, 0.0, 0.0, ft, h - 2 * ft, fd),
    ]
    if pa in ("double_vertical", "grid_2x2"):
        frame_meshes.append(_box_mesh(0.0, 0.0, 0.0, ft * 0.7, h - 2 * ft, fd * 0.75))
    if pa in ("double_horizontal", "grid_2x2"):
        frame_meshes.append(_box_mesh(0.0, 0.0, 0.0, w - 2 * ft, ft * 0.7, fd * 0.75))
    if pa == "triple":
        frame_meshes.append(_box_mesh(-w / 6.0, 0.0, 0.0, ft * 0.65, h - 2 * ft, fd * 0.75))
        frame_meshes.append(_box_mesh(w / 6.0, 0.0, 0.0, ft * 0.65, h - 2 * ft, fd * 0.75))

    glass_meshes = [_box_mesh(0.0, 0.0, 0.0, max(0.1, w - 2 * ft), max(0.1, h - 2 * ft), 0.025)]
    multi = [
        {
            "name": "WindowFrame",
            "meshes": frame_meshes,
            "material": {"name": frame_mat, "colorRgb": list(frame_spec["baseColor"]), "metallic": float(frame_spec["metallic"]), "roughness": float(frame_spec["roughness"])},
        },
        {
            "name": "WindowGlazing",
            "meshes": glass_meshes,
            "material": {"name": "glass", "colorRgb": [0.34, 0.74, 0.94], "metallic": 0.12, "roughness": 0.08, "alpha": 0.48},
        },
    ]
    glb_bytes, bounds, tri_count = _encode_multi_material_glb(multi)
    return glb_bytes, {
        "bounds": bounds,
        "triangleCount": int(tri_count),
        "material": frame_mat,
        "materialSlots": [m["material"] for m in multi],
    }


def _generate_parametric_door_glb(params: dict[str, Any], label: str) -> tuple[bytes, dict[str, Any]]:
    w = float(params["width"])
    h = float(params["height"])
    ft = float(params.get("frameThickness", 0.08))
    dt = float(params.get("doorThickness", 0.05))
    od = str(params.get("openingDirection") or "inward_right")
    mat_name = str(params.get("material") or "wood")
    mat_spec = ARCHITECTURAL_MATERIALS.get(mat_name, ARCHITECTURAL_MATERIALS["wood"])
    fd = max(0.14, dt + 0.08)

    frame_meshes = [
        _box_mesh(0.0, h * 0.5 - ft * 0.5, 0.0, w, ft, fd),
        _box_mesh(-w * 0.5 + ft * 0.5, 0.0, 0.0, ft, h, fd),
        _box_mesh(w * 0.5 - ft * 0.5, 0.0, 0.0, ft, h, fd),
    ]
    leaf_w = max(0.2, w - 2 * ft)
    leaf_h = max(0.4, h - ft)
    if od == "sliding":
        leaf_x, leaf_z = leaf_w * 0.25, fd * 0.35
    elif "outward" in od:
        leaf_x, leaf_z = 0.0, fd * 0.22
    else:
        leaf_x, leaf_z = 0.0, -fd * 0.15

    leaf_meshes = [_box_mesh(leaf_x, -ft * 0.4, leaf_z, leaf_w, leaf_h, dt)]
    handle_x = leaf_x + (leaf_w * 0.38 if "left" in od else -leaf_w * 0.38)
    handle_meshes = [
        _box_mesh(handle_x, -h * 0.04, leaf_z + dt * 0.7, 0.10, 0.035, 0.05),
        _box_mesh(handle_x, -h * 0.04, leaf_z - dt * 0.7, 0.10, 0.035, 0.05),
    ]
    multi = [
        {"name": "DoorFrame", "meshes": frame_meshes, "material": {"name": "Frame", "colorRgb": [0.35, 0.24, 0.15], "metallic": 0.08, "roughness": 0.55}},
        {"name": "DoorLeaf", "meshes": leaf_meshes, "material": {"name": mat_name, "colorRgb": list(mat_spec["baseColor"]), "metallic": float(mat_spec["metallic"]), "roughness": float(mat_spec["roughness"])}},
        {"name": "Hardware", "meshes": handle_meshes, "material": {"name": "Brass", "colorRgb": [0.85, 0.70, 0.30], "metallic": 0.85, "roughness": 0.24}},
    ]
    glb_bytes, bounds, tri_count = _encode_multi_material_glb(multi)
    return glb_bytes, {
        "bounds": bounds,
        "triangleCount": int(tri_count),
        "material": mat_name,
        "materialSlots": [m["material"] for m in multi],
    }


def build_parametric_geometry_glb(
    slug: str,
    raw_params: dict[str, Any] | None = None,
    *,
    label: str | None = None,
    tint_rgb: list[float] | None = None,
) -> tuple[bytes, dict[str, Any], dict[str, Any]]:
    """Deterministic generator returning (glb_bytes, meta, validated_normalized_params)."""
    params = validate_and_normalize_parameters(slug, raw_params)
    if tint_rgb and isinstance(tint_rgb, list):
        params["colorRgb"] = tint_rgb
    node_label = str(label or PARAMETRIC_DEFINITIONS.get(slug, {}).get("name") or slug)
    mat_name = str(params.get("material") or "concrete")
    t_rgb = params.get("colorRgb") if isinstance(params.get("colorRgb"), list) else None

    if slug in ("arch.wall", "arch.interior_wall"):
        glb, meta = _generate_wall_with_openings_glb(params, node_label)
        return glb, meta, params

    if slug in ("arch.floor", "arch.ceiling"):
        poly_pts = params.get("polygonPoints")
        if isinstance(poly_pts, list) and len(poly_pts) >= 3:
            parts = _make_polygon_slab_uv_parts(
                [(float(p[0]), float(p[1])) for p in poly_pts],
                thickness=float(params["thickness"]),
                uv_scale=0.65,
            )
        else:
            parts = [_make_uv_box(0.0, 0.0, 0.0, float(params["length"]), float(params["thickness"]), float(params["width"]), uv_scale=0.65)]
        glb, meta = _textured_glb_from_uv_parts(parts, mat_name=mat_name, label=node_label, tint_rgb=t_rgb)
        return glb, meta, params

    if slug == "arch.roof":
        glb, meta = _generate_gable_or_sloped_roof(params, node_label)
        return glb, meta, params

    if slug == "arch.window":
        glb, meta = _generate_parametric_window_glb(params, node_label)
        return glb, meta, params

    if slug == "arch.door":
        glb, meta = _generate_parametric_door_glb(params, node_label)
        return glb, meta, params

    if slug == "arch.column":
        h = float(params["height"])
        w = float(params["width"])
        plinth_h = min(0.18, h * 0.12)
        if params.get("crossSection") == "circular":
            r = w * 0.5
            mat_spec = ARCHITECTURAL_MATERIALS.get(mat_name, ARCHITECTURAL_MATERIALS["stone"])
            multi = [{
                "name": "Column",
                "meshes": [
                    _box_mesh(0.0, -h * 0.5 + plinth_h * 0.5, 0.0, w * 1.18, plinth_h, w * 1.18),
                    _cylinder_mesh(0.0, 0.0, 0.0, r, r, max(0.2, h - 2 * plinth_h), 24),
                    _box_mesh(0.0, h * 0.5 - plinth_h * 0.5, 0.0, w * 1.18, plinth_h, w * 1.18),
                ],
                "material": {"name": mat_name, "colorRgb": list(mat_spec["baseColor"]), "metallic": float(mat_spec["metallic"]), "roughness": float(mat_spec["roughness"])},
            }]
            glb, bounds, tris = _encode_multi_material_glb(multi)
            return glb, {"bounds": bounds, "triangleCount": int(tris), "material": mat_name, "materialSlots": [multi[0]["material"]]}, params
        parts = [
            _make_uv_box(0.0, -h * 0.5 + plinth_h * 0.5, 0.0, w * 1.16, plinth_h, w * 1.16),
            _make_uv_box(0.0, 0.0, 0.0, w, max(0.2, h - 2 * plinth_h), w),
            _make_uv_box(0.0, h * 0.5 - plinth_h * 0.5, 0.0, w * 1.16, plinth_h, w * 1.16),
        ]
        glb, meta = _textured_glb_from_uv_parts(parts, mat_name=mat_name, label=node_label, tint_rgb=t_rgb)
        return glb, meta, params

    if slug == "arch.beam":
        l, w, h = float(params["length"]), float(params["width"]), float(params["height"])
        parts = [
            _make_uv_box(0.0, h * 0.40, 0.0, l, h * 0.20, w),
            _make_uv_box(0.0, 0.0, 0.0, l, h * 0.60, w * 0.34),
            _make_uv_box(0.0, -h * 0.40, 0.0, l, h * 0.20, w),
        ]
        glb, meta = _textured_glb_from_uv_parts(parts, mat_name=mat_name, label=node_label, tint_rgb=t_rgb)
        return glb, meta, params

    if slug == "arch.stairs":
        th = float(params["totalHeight"])
        w = float(params["width"])
        steps = int(params["steps"])
        td = float(params["treadDepth"])
        total_d = td * steps
        step_h = th / steps
        parts = [
            _make_uv_box(0.0, -th * 0.5 + step_h * (s + 0.5), -total_d * 0.5 + td * (s + 0.5), w, step_h, td)
            for s in range(steps)
        ]
        glb, meta = _textured_glb_from_uv_parts(parts, mat_name=mat_name, label=node_label, tint_rgb=t_rgb)
        return glb, meta, params

    if slug == "arch.railing":
        l = float(params["length"])
        h = float(params["height"])
        rt = float(params["railThickness"])
        ps = float(params["postSpacing"])
        posts = max(2, int(round(l / ps)) + 1)
        parts = [
            _make_uv_box(0.0, h * 0.5 - rt * 0.5, 0.0, l, rt, rt * 1.2),
            _make_uv_box(0.0, -h * 0.20, 0.0, l, rt * 0.7, rt),
        ]
        for p_idx in range(posts):
            px = -l * 0.5 + rt * 0.5 + (l - rt) * (p_idx / float(posts - 1))
            parts.append(_make_uv_box(px, 0.0, 0.0, rt, h, rt))
        glb, meta = _textured_glb_from_uv_parts(parts, mat_name=mat_name, label=node_label, tint_rgb=t_rgb)
        return glb, meta, params

    if slug in ("furn.sofa", "furn.chair", "furn.table", "furn.desk", "furn.cabinet", "furn.shelves", "mach.pipe"):
        from app.services.library_generators import build_catalog_mesh_glb

        glb, meta = build_catalog_mesh_glb(slug, params)
        return glb, meta, params

    # ---------- PRIMITIVES ----------
    mat_spec = ARCHITECTURAL_MATERIALS.get(mat_name, ARCHITECTURAL_MATERIALS["concrete"])
    col_rgb = t_rgb[:3] if t_rgb and len(t_rgb) >= 3 else list(mat_spec["baseColor"])

    if slug in ("shape.cube", "shape.cuboid", "shape.rect_prism"):
        w, h, d = float(params["width"]), float(params["height"]), float(params["depth"])
        segs = int(params.get("segments", 1))
        bev = float(params.get("bevelRadius", 0.0))
        if bev > 0.005:
            # Core body + corner chamfer ribs when bevel > 0
            parts = [
                _make_uv_box(0.0, 0.0, 0.0, w - 2 * bev, h, d - 2 * bev),
                _make_uv_box(0.0, 0.0, 0.0, w, h - 2 * bev, d - 2 * bev),
                _make_uv_box(0.0, 0.0, 0.0, w - 2 * bev, h - 2 * bev, d),
            ]
        else:
            # Split into segments along X/Y when segs > 1
            parts = []
            sw = w / segs
            sh = h / segs
            for ix in range(segs):
                for iy in range(segs):
                    cx = -w * 0.5 + sw * (ix + 0.5)
                    cy = -h * 0.5 + sh * (iy + 0.5)
                    parts.append(_make_uv_box(cx, cy, 0.0, sw, sh, d))
        glb, meta = _textured_glb_from_uv_parts(parts, mat_name=mat_name, label=node_label, tint_rgb=t_rgb)
        return glb, meta, params

    if slug == "shape.plane":
        parts = [_make_uv_box(0.0, 0.0, 0.0, float(params["width"]), float(params["thickness"]), float(params["depth"]))]
        glb, meta = _textured_glb_from_uv_parts(parts, mat_name=mat_name, label=node_label, tint_rgb=t_rgb)
        return glb, meta, params

    mesh_single: tuple[np.ndarray, np.ndarray, np.ndarray]
    if slug == "shape.sphere":
        r = float(params["radius"])
        mesh_single = _sphere_mesh(0.0, 0.0, 0.0, r, r, r, rings=int(params["heightSegments"]), sectors=int(params["widthSegments"]))
    elif slug == "shape.cylinder":
        mesh_single = _cylinder_mesh(0.0, 0.0, 0.0, float(params["radiusTop"]), float(params["radiusBottom"]), float(params["height"]), segments=int(params["radialSegments"]))
    elif slug == "shape.cone":
        mesh_single = _cylinder_mesh(0.0, 0.0, 0.0, 0.0, float(params["radius"]), float(params["height"]), segments=int(params["radialSegments"]))
    elif slug == "shape.torus":
        from app.services.library_generators import _torus_mesh
        mesh_single = _torus_mesh(0.0, 0.0, 0.0, float(params["majorRadius"]), float(params["minorRadius"]), int(params["radialSegments"]), int(params["tubularSegments"]))
    elif slug == "shape.pyramid":
        sides = int(params.get("sides", 4))
        w, h, d = float(params["width"]), float(params["height"]), float(params["depth"])
        if sides == 4:
            from app.services.library_generators import _pyramid_mesh
            mesh_single = _pyramid_mesh(0.0, 0.0, 0.0, w, h, d)
        else:
            mesh_single = _cylinder_mesh(0.0, 0.0, 0.0, 0.0, max(w, d) * 0.5, h, segments=sides)
    elif slug == "shape.prism":
        from app.services.procedural_3d import _gable_prism_mesh
        mesh_single = _gable_prism_mesh(0.0, 0.0, 0.0, float(params["width"]), float(params["height"]), float(params["depth"]))
    elif slug == "shape.capsule":
        from app.services.library_generators import _capsule_mesh
        mesh_single = _capsule_mesh(0.0, 0.0, 0.0, float(params["radius"]), float(params["height"]))
    elif slug == "shape.wedge":
        from app.services.library_generators import _wedge_mesh
        mesh_single = _wedge_mesh(0.0, 0.0, 0.0, float(params["width"]), float(params["height"]), float(params["depth"]))
    elif slug == "shape.polygon_extrusion":
        sides = int(params.get("sides", 6))
        rad = float(params.get("radius", 0.75))
        pts_xz = [
            (rad * math.cos((2.0 * math.pi * i) / sides), rad * math.sin((2.0 * math.pi * i) / sides))
            for i in range(sides)
        ]
        mesh_single = _build_polygon_prism_mesh(pts_xz, float(params["height"]))
    else:
        mesh_single = _box_mesh(0.0, 0.0, 0.0, 1.0, 1.0, 1.0)

    multi = [{
        "name": node_label,
        "meshes": [mesh_single],
        "material": {
            "name": mat_name,
            "colorRgb": col_rgb,
            "metallic": float(mat_spec["metallic"]),
            "roughness": float(mat_spec["roughness"]),
            "alpha": float(mat_spec.get("alpha", 1.0)),
        },
    }]
    glb, bounds, tri_count = _encode_multi_material_glb(multi)
    return glb, {
        "bounds": bounds,
        "triangleCount": int(tri_count),
        "material": mat_name,
        "materialSlots": [multi[0]["material"]],
    }, params
