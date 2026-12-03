from __future__ import annotations

import logging
import math
from html import escape
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AssetDefinitionModel
from app.services.library_generators import build_library_asset_glb
from app.services.mesh_texturing import parse_glb_chunk_data
from app.services.model_lod_builder import build_lod_variants_glb
from app.services.parametric_engine import PARAMETRIC_DEFINITIONS
from app.services.storage import get_storage_adapter

logger = logging.getLogger(__name__)

LIBRARY_CATEGORIES: list[dict[str, Any]] = [
    {
        "id": "shapes",
        "name": "Shapes",
        "description": "Geometric primitives and fundamental 3D forms",
        "subcategories": [
            {"id": "cube", "name": "Cube"},
            {"id": "sphere", "name": "Sphere"},
            {"id": "cylinder", "name": "Cylinder"},
            {"id": "cone", "name": "Cone"},
            {"id": "torus", "name": "Torus"},
            {"id": "plane", "name": "Plane"},
            {"id": "pyramid", "name": "Pyramid"},
            {"id": "prism", "name": "Prism"},
            {"id": "capsule", "name": "Capsule"},
            {"id": "wedge", "name": "Wedge"},
        ],
    },
    {
        "id": "architecture",
        "name": "Architecture",
        "description": "Parametric walls, openings, slabs, stairs, and structural members",
        "subcategories": [
            {"id": "walls", "name": "Walls"},
            {"id": "doors", "name": "Doors"},
            {"id": "windows", "name": "Windows"},
            {"id": "roofs", "name": "Roofs"},
            {"id": "floors", "name": "Floors"},
            {"id": "stairs", "name": "Stairs"},
            {"id": "columns", "name": "Columns"},
            {"id": "beams", "name": "Beams"},
            {"id": "railings", "name": "Railings"},
            {"id": "panels", "name": "Decorative Panels"},
            {"id": "fences", "name": "Fences"},
        ],
    },
    {
        "id": "furniture",
        "name": "Furniture",
        "description": "Living room, bedroom, kitchen, bathroom, office & outdoor furnishings",
        "subcategories": [
            {"id": "living_room", "name": "Living Room"},
            {"id": "bedroom", "name": "Bedroom"},
            {"id": "kitchen", "name": "Kitchen"},
            {"id": "bathroom", "name": "Bathroom"},
            {"id": "office", "name": "Office"},
            {"id": "dining_room", "name": "Dining Room"},
            {"id": "outdoor_furniture", "name": "Outdoor Furniture"},
        ],
    },
    {
        "id": "household",
        "name": "Household",
        "description": "Appliances, lighting fixtures, climate units, and home electronics",
        "subcategories": [
            {"id": "lighting", "name": "Lighting"},
            {"id": "appliances", "name": "Appliances"},
            {"id": "climate", "name": "Climate"},
            {"id": "electronics", "name": "Electronics"},
        ],
    },
    {
        "id": "machines",
        "name": "Machines",
        "description": "Mechanical gears, piping sections, industrial frames, and motors",
        "subcategories": [
            {"id": "gears", "name": "Gears"},
            {"id": "piping", "name": "Piping"},
            {"id": "frames", "name": "Industrial Frames"},
            {"id": "components", "name": "Components"},
        ],
    },
    {
        "id": "vehicles",
        "name": "Vehicles",
        "description": "Cars, motorcycles, and bicycles scaled in real-world meters",
        "subcategories": [
            {"id": "cars", "name": "Cars"},
            {"id": "two_wheelers", "name": "Two-Wheelers"},
        ],
    },
    {
        "id": "nature",
        "name": "Nature",
        "description": "Trees, potted plants, boulders, and turf landscape patches",
        "subcategories": [
            {"id": "trees", "name": "Trees"},
            {"id": "plants", "name": "Plants"},
            {"id": "rocks", "name": "Rocks"},
            {"id": "landscape", "name": "Landscape"},
        ],
    },
    {
        "id": "people",
        "name": "People",
        "description": "Human scale references and articulated studio figures",
        "subcategories": [
            {"id": "scale_figures", "name": "Scale Figures"},
            {"id": "mannequins", "name": "Mannequins"},
        ],
    },
    {
        "id": "construction",
        "name": "Construction",
        "description": "Scaffolding towers, safety barriers, and worksite props",
        "subcategories": [
            {"id": "scaffolding", "name": "Scaffolding"},
            {"id": "barriers", "name": "Barriers"},
            {"id": "site_equipment", "name": "Site Equipment"},
        ],
    },
    {
        "id": "decorative",
        "name": "Decorative Objects",
        "description": "Framed wall art, ceramic vases, and modern interior sculptures",
        "subcategories": [
            {"id": "wall_art", "name": "Wall Art"},
            {"id": "vases", "name": "Vases & Planters"},
            {"id": "sculptures", "name": "Sculptures"},
        ],
    },
]


def _dim_schema(w: float, h: float, d: float) -> list[dict[str, Any]]:
    return [
        {"key": "width", "label": "Width", "fieldType": "number", "defaultValue": w, "minValue": 0.05, "maxValue": 50.0, "step": 0.05, "unit": "m", "affectsGeometry": True},
        {"key": "height", "label": "Height", "fieldType": "number", "defaultValue": h, "minValue": 0.02, "maxValue": 50.0, "step": 0.05, "unit": "m", "affectsGeometry": True},
        {"key": "depth", "label": "Depth", "fieldType": "number", "defaultValue": d, "minValue": 0.05, "maxValue": 50.0, "step": 0.05, "unit": "m", "affectsGeometry": True},
    ]


def _item(
    slug: str,
    name: str,
    category_id: str,
    subcategory_id: str,
    description: str,
    w: float,
    h: float,
    d: float,
    *,
    asset_type: str = "procedural",
    geometry_type: str = "procedural",
    tags: list[str] | None = None,
    variants: list[dict[str, Any]] | None = None,
    popularity: int = 10,
    extra_params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    param_def = PARAMETRIC_DEFINITIONS.get(slug)
    if param_def:
        params = dict(param_def["defaults"])
        schema = list(param_def["schema"])
        resolved_type = param_def["assetType"]
        resolved_desc = param_def["description"]
    else:
        params = {"width": w, "height": h, "depth": d, **(extra_params or {})}
        schema = _dim_schema(w, h, d)
        resolved_type = asset_type
        resolved_desc = description
    return {
        "slug": slug,
        "name": name,
        "description": resolved_desc,
        "category_id": category_id,
        "subcategory_id": subcategory_id,
        "asset_type": resolved_type,
        "geometry_type": geometry_type,
        "default_dimensions": {"width": w, "height": h, "depth": d},
        "default_parameters": params,
        "parameter_schema": schema,
        "variants": variants or [],
        "tags": tags or [category_id, subcategory_id],
        "popularity_score": popularity,
    }


STARTER_LIBRARY_CATALOG: list[dict[str, Any]] = [
    # 1. SHAPES (13 parametric/editable primitives)
    _item("shape.cube", "Cube", "shapes", "cube", "Unit solid cube primitive with crisp UV-mapped faces.", 1.0, 1.0, 1.0, asset_type="primitive", geometry_type="parametric", tags=["box", "cube", "block", "primitive"], popularity=95, variants=[
        {"id": "cyan", "name": "Stark Cyan", "overrides": {"colorRgb": [0.38, 0.68, 0.92]}},
        {"id": "graphite", "name": "Graphite Slate", "overrides": {"colorRgb": [0.36, 0.40, 0.48]}},
    ]),
    _item("shape.cuboid", "Cuboid", "shapes", "cube", "Arbitrary WxHxD cuboid primitive.", 1.6, 0.9, 1.0, asset_type="primitive", geometry_type="parametric", tags=["cuboid", "box", "block"], popularity=78),
    _item("shape.sphere", "Sphere", "shapes", "sphere", "Smooth UV-sphere primitive ideal for domes, hubs, and spatial markers.", 1.0, 1.0, 1.0, asset_type="primitive", geometry_type="parametric", tags=["ball", "sphere", "orb"], popularity=82),
    _item("shape.cylinder", "Cylinder", "shapes", "cylinder", "Circular vertical cylinder with flat end caps.", 0.8, 1.4, 0.8, asset_type="primitive", geometry_type="parametric", tags=["tube", "pillar", "cylinder"], popularity=80),
    _item("shape.cone", "Cone", "shapes", "cone", "Tapered circular cone pointing along +Y.", 0.9, 1.3, 0.9, asset_type="primitive", geometry_type="parametric", tags=["cone", "spire", "funnel"], popularity=60),
    _item("shape.torus", "Torus", "shapes", "torus", "Continuous ring torus mesh for collars, tires, or sculptural arcs.", 1.2, 0.36, 1.2, asset_type="primitive", geometry_type="parametric", tags=["ring", "donut", "torus"], popularity=62),
    _item("shape.plane", "Plane", "shapes", "plane", "Flat ground pad or reference plane strip.", 2.0, 0.04, 2.0, asset_type="primitive", geometry_type="parametric", tags=["surface", "pad", "plane", "tile"], popularity=75),
    _item("shape.pyramid", "Pyramid", "shapes", "pyramid", "Four-sided architectural pyramid massing block.", 1.2, 1.1, 1.2, asset_type="primitive", geometry_type="parametric", tags=["pyramid", "roof", "apex"], popularity=58),
    _item("shape.prism", "Triangular Prism", "shapes", "prism", "Extruded triangular prism usable as gable roof massing or beam.", 1.4, 0.9, 1.6, asset_type="primitive", geometry_type="parametric", tags=["prism", "gable", "triangle"], popularity=56),
    _item("shape.rect_prism", "Rectangular Prism", "shapes", "prism", "Extruded rectangular prism.", 1.8, 1.0, 0.8, asset_type="primitive", geometry_type="parametric", tags=["rectangular", "prism", "beam"], popularity=55),
    _item("shape.capsule", "Capsule", "shapes", "capsule", "Rounded-end capsule volume suitable for collision hulls and tanks.", 0.7, 1.6, 0.7, asset_type="primitive", geometry_type="parametric", tags=["capsule", "pill", "tank"], popularity=54),
    _item("shape.wedge", "Wedge Ramp", "shapes", "wedge", "Sloped right-triangle wedge ramp block.", 1.4, 0.8, 1.8, asset_type="primitive", geometry_type="parametric", tags=["ramp", "slope", "wedge"], popularity=65),
    _item("shape.polygon_extrusion", "Custom Polygon Extrusion", "shapes", "prism", "Extruded custom regular polygon volume.", 1.5, 1.2, 1.5, asset_type="primitive", geometry_type="parametric", tags=["polygon", "extrusion", "hexagon"], popularity=61),

    # 2. ARCHITECTURE
    _item("arch.wall", "Exterior Wall", "architecture", "walls", "Parametric structural exterior wall segment with PBR surface map.", 3.2, 2.8, 0.25, asset_type="parametric", geometry_type="parametric", tags=["wall", "facade", "exterior", "partition"], popularity=98, variants=[
        {"id": "painted", "name": "Stucco White", "overrides": {"material": "painted_wall"}},
        {"id": "concrete", "name": "Raw Concrete", "overrides": {"material": "concrete"}},
        {"id": "stone", "name": "Architectural Stone", "overrides": {"material": "stone"}},
    ]),
    _item("arch.interior_wall", "Interior Partition Wall", "architecture", "walls", "Slim drywall/plaster partition wall for room layout.", 2.8, 2.6, 0.14, asset_type="parametric", geometry_type="parametric", tags=["wall", "interior", "room", "drywall"], popularity=88),
    _item("arch.floor", "Floor Slab", "architecture", "floors", "Structural reinforced floor plate.", 4.4, 0.22, 3.4, asset_type="parametric", geometry_type="parametric", tags=["floor", "slab", "deck", "foundation"], popularity=90),
    _item("arch.roof", "Stepped Roof Section", "architecture", "roofs", "Two-tier cornice fascia and cap roof assembly.", 4.6, 0.45, 3.6, asset_type="parametric", geometry_type="parametric", tags=["roof", "fascia", "canopy"], popularity=84),
    _item("arch.door", "Door Frame & Leaf", "architecture", "doors", "Framed architectural entry door with hardware handle.", 1.0, 2.2, 0.16, asset_type="parametric", geometry_type="parametric", tags=["door", "entry", "frame"], popularity=92, variants=[
        {"id": "single", "name": "Single Entry Door", "overrides": {"width": 1.0, "openingDirection": "inward_right"}},
        {"id": "double", "name": "Double Entry Door", "overrides": {"width": 1.8, "openingDirection": "inward_right"}},
        {"id": "sliding", "name": "Sliding Door", "overrides": {"width": 1.6, "openingDirection": "sliding"}},
        {"id": "oak", "name": "Warm Oak", "overrides": {"material": "wood"}},
        {"id": "graphite", "name": "Steel Matte", "overrides": {"material": "metal"}},
    ]),
    _item("arch.window", "Window Frame", "architecture", "windows", "Multi-member architectural window assembly with central mullion and glass.", 1.6, 1.3, 0.14, asset_type="parametric", geometry_type="parametric", tags=["window", "glazing", "glass", "facade"], popularity=93, variants=[
        {"id": "single", "name": "Single Pane Window", "overrides": {"width": 0.95, "paneArrangement": "single"}},
        {"id": "double", "name": "Double Vertical Window", "overrides": {"width": 1.6, "paneArrangement": "double_vertical"}},
        {"id": "wide", "name": "Wide Picture Window", "overrides": {"width": 2.4, "paneArrangement": "triple"}},
    ]),
    _item("arch.column", "Structural Column", "architecture", "columns", "Plinth, shaft, and capital structural building column.", 0.40, 2.8, 0.40, asset_type="parametric", geometry_type="parametric", tags=["column", "pillar", "support"], popularity=78),
    _item("arch.beam", "Steel I-Beam", "architecture", "beams", "Structural wide-flange steel span beam.", 3.6, 0.34, 0.22, asset_type="parametric", geometry_type="parametric", tags=["beam", "girder", "steel"], popularity=70),
    _item("arch.stairs", "Staircase", "architecture", "stairs", "Multi-step architectural stair flight.", 1.2, 1.5, 2.2, asset_type="parametric", geometry_type="parametric", tags=["stairs", "steps", "staircase"], popularity=86),
    _item("arch.railing", "Guard Railing", "architecture", "railings", "Balcony and stair guard railing with vertical stanchions.", 2.2, 0.95, 0.08, asset_type="parametric", geometry_type="parametric", tags=["railing", "balustrade", "balcony"], popularity=74),

    # 2. ARCHITECTURE (Extras)
    _item("arch.sliding_door", "Sliding Glass Door", "architecture", "doors", "Aluminum-framed dual sliding patio glass door.", 2.2, 2.2, 0.14, asset_type="static_mesh", geometry_type="mesh_glb", tags=["door", "sliding", "patio", "glass"], popularity=80),
    _item("arch.arched_window", "Window Grid Variation", "architecture", "windows", "Timber-framed multi-pane architectural window variation.", 1.5, 1.4, 0.14, asset_type="static_mesh", geometry_type="mesh_glb", tags=["window", "grid", "timber"], popularity=77),
    _item("arch.decorative_panel", "Slatted Acoustic Panel", "architecture", "panels", "Architectural slatted oak wall accent panel on acoustic felt backing.", 1.2, 2.4, 0.06, asset_type="static_mesh", geometry_type="mesh_glb", tags=["panel", "wall", "slat", "decor"], popularity=70),
    _item("arch.fence", "Cedar Garden Fence", "architecture", "fences", "Segmented exterior timber picket fence bay.", 2.2, 1.25, 0.10, asset_type="static_mesh", geometry_type="mesh_glb", tags=["fence", "outdoor", "yard"], popularity=69),

    # 3. FURNITURE — LIVING ROOM
    _item("furn.sofa", "Modern Sofa", "furniture", "living_room", "Three-seat upholstered living room sofa with separate cushions and wood legs.", 2.1, 0.82, 0.92, asset_type="parametric", geometry_type="parametric", tags=["sofa", "couch", "seating", "living"], popularity=96, variants=[
        {"id": "two_seat", "name": "Two-Seat Loveseat", "overrides": {"width": 1.55, "depth": 0.88}},
        {"id": "three_seat", "name": "Three-Seat Lounge", "overrides": {"width": 2.1, "depth": 0.92}},
        {"id": "corner", "name": "Corner Deep Lounge", "overrides": {"width": 2.65, "depth": 1.25}},
        {"id": "slate_blue", "name": "Slate Blue", "overrides": {"colorRgb": [0.30, 0.42, 0.56]}},
        {"id": "warm_sand", "name": "Warm Sand", "overrides": {"colorRgb": [0.74, 0.68, 0.58]}},
        {"id": "charcoal", "name": "Charcoal Fabric", "overrides": {"colorRgb": [0.22, 0.24, 0.28]}},
    ]),
    _item("furn.armchair", "Lounge Armchair", "furniture", "living_room", "Deep cushioned living room lounge armchair with armrests and wood legs.", 0.92, 0.84, 0.88, asset_type="static_mesh", geometry_type="mesh_glb", tags=["armchair", "chair", "lounge", "living"], popularity=89, variants=[
        {"id": "terracotta", "name": "Terracotta Fabric", "overrides": {"colorRgb": [0.62, 0.34, 0.26]}},
        {"id": "forest", "name": "Forest Green", "overrides": {"colorRgb": [0.24, 0.44, 0.34]}},
    ]),
    _item("furn.coffee_table", "Coffee Table", "furniture", "living_room", "Two-tier oak and steel coffee table for living spaces.", 1.2, 0.44, 0.68, asset_type="static_mesh", geometry_type="mesh_glb", tags=["table", "coffee", "living"], popularity=84),
    _item("furn.tv_cabinet", "TV Media Cabinet", "furniture", "living_room", "Low walnut media console cabinet with three storage fronts and brass feet.", 1.8, 0.54, 0.45, asset_type="static_mesh", geometry_type="mesh_glb", tags=["tv", "cabinet", "media", "console"], popularity=79),
    _item("furn.rug", "Living Area Rug", "furniture", "living_room", "Woven bordered low-pile living room area rug.", 2.4, 0.03, 1.7, asset_type="static_mesh", geometry_type="mesh_glb", tags=["rug", "carpet", "floor", "living"], popularity=76),
    _item("furn.cabinet", "Credenza Cabinet", "furniture", "living_room", "Low-profile sideboard storage cabinet.", 1.4, 0.78, 0.46, asset_type="parametric", geometry_type="parametric", tags=["cabinet", "sideboard", "storage"], popularity=68, variants=[
        {"id": "compact", "name": "Compact 1.0m", "overrides": {"width": 1.0, "height": 0.76, "depth": 0.42}},
        {"id": "credenza", "name": "Standard 1.4m", "overrides": {"width": 1.4, "height": 0.78, "depth": 0.46}},
        {"id": "tall", "name": "Tall Storage", "overrides": {"width": 1.2, "height": 1.85, "depth": 0.48}},
    ]),

    # 3B. FURNITURE — DINING & OUTDOOR
    _item("furn.chair", "Accent Chair", "furniture", "dining_room", "Upholstered accent studio chair with timber legs and padded seat.", 0.56, 0.84, 0.56, asset_type="parametric", geometry_type="parametric", tags=["chair", "seat", "dining", "studio"], popularity=94, variants=[
        {"id": "black", "name": "Charcoal Black", "overrides": {"colorRgb": [0.16, 0.18, 0.21]}},
        {"id": "white", "name": "Studio White", "overrides": {"colorRgb": [0.92, 0.92, 0.90]}},
        {"id": "wood", "name": "Warm Timber", "overrides": {"colorRgb": [0.64, 0.44, 0.24]}},
        {"id": "navy", "name": "Nordic Blue", "overrides": {"colorRgb": [0.28, 0.40, 0.54]}},
        {"id": "olive", "name": "Sage Green", "overrides": {"colorRgb": [0.34, 0.48, 0.36]}},
    ]),
    _item("furn.dining_chair", "Slatted Dining Chair", "furniture", "kitchen", "Natural ash dining chair with slatted wooden backrest.", 0.48, 0.90, 0.50, asset_type="static_mesh", geometry_type="mesh_glb", tags=["chair", "dining", "kitchen", "wood"], popularity=82),
    _item("furn.table", "Dining Table", "furniture", "kitchen", "Four-leg timber & steel dining table.", 1.8, 0.75, 0.95, asset_type="parametric", geometry_type="parametric", tags=["table", "dining", "kitchen", "wood"], popularity=87, variants=[
        {"id": "bistro", "name": "Compact 1.2m", "overrides": {"width": 1.2, "depth": 0.8}},
        {"id": "dining_6", "name": "6-Seat 1.8m", "overrides": {"width": 1.8, "depth": 0.95}},
        {"id": "banquet", "name": "Large 2.4m", "overrides": {"width": 2.4, "depth": 1.05}},
    ]),
    _item("furn.outdoor_bench", "Garden Bench", "furniture", "outdoor_furniture", "Slatted teak outdoor park/patio bench.", 1.6, 0.84, 0.62, asset_type="static_mesh", geometry_type="mesh_glb", tags=["bench", "patio", "outdoor"], popularity=66),

    # 3C. FURNITURE — BEDROOM
    _item("furn.bed", "Double Platform Bed", "furniture", "bedroom", "Queen double platform bed with headboard, mattress, and dual pillows.", 1.65, 1.05, 2.15, asset_type="static_mesh", geometry_type="mesh_glb", tags=["bed", "double", "bedroom", "mattress"], popularity=85),
    _item("furn.single_bed", "Single Bed", "furniture", "bedroom", "Single-sleeper timber bed frame with mattress and pillow.", 1.05, 0.95, 2.05, asset_type="static_mesh", geometry_type="mesh_glb", tags=["bed", "single", "bedroom"], popularity=77),
    _item("furn.pillow", "Bed Pillow", "furniture", "bedroom", "Contoured cotton bedroom pillow.", 0.62, 0.16, 0.42, asset_type="static_mesh", geometry_type="mesh_glb", tags=["pillow", "bedroom", "cushion"], popularity=58),
    _item("furn.mattress", "Spring Mattress", "furniture", "bedroom", "Quilted standard queen spring mattress.", 1.55, 0.26, 2.0, asset_type="static_mesh", geometry_type="mesh_glb", tags=["mattress", "bed", "bedroom"], popularity=61),
    _item("furn.wardrobe", "Double Wardrobe", "furniture", "bedroom", "Tall bedroom closet cabinet with twin vertical handles.", 1.2, 2.1, 0.60, asset_type="static_mesh", geometry_type="mesh_glb", tags=["wardrobe", "closet", "bedroom", "storage"], popularity=72),
    _item("furn.bedside_table", "Bedside Nightstand", "furniture", "bedroom", "Two-drawer bedroom bedside table on tapered legs.", 0.52, 0.58, 0.44, asset_type="static_mesh", geometry_type="mesh_glb", tags=["bedside", "nightstand", "table", "bedroom"], popularity=74),
    _item("furn.dressing_table", "Dressing Table & Mirror", "furniture", "bedroom", "Bedroom vanity table with upright mirror frame.", 1.15, 1.42, 0.48, asset_type="static_mesh", geometry_type="mesh_glb", tags=["dressing", "vanity", "mirror", "bedroom"], popularity=67),
    _item("furn.mirror", "Framed Wall Mirror", "furniture", "bedroom", "Metallic-framed rectangular bedroom/entry mirror.", 0.72, 1.20, 0.05, asset_type="static_mesh", geometry_type="mesh_glb", tags=["mirror", "bedroom", "decor"], popularity=64),

    # 3D. FURNITURE — KITCHEN & BATHROOM
    _item("furn.kitchen_cabinet", "Kitchen Base Cabinet", "furniture", "kitchen", "Countertop base cabinet module with quartz worktop.", 1.2, 0.90, 0.62, asset_type="static_mesh", geometry_type="mesh_glb", tags=["kitchen", "cabinet", "counter"], popularity=80),
    _item("furn.kitchen_sink", "Kitchen Sink Unit", "furniture", "kitchen", "Stainless kitchen basin and gooseneck mixer integrated in cabinet.", 1.1, 1.15, 0.62, asset_type="static_mesh", geometry_type="mesh_glb", tags=["sink", "kitchen", "faucet"], popularity=75),
    _item("furn.bathroom_cabinet", "Bathroom Vanity Cabinet", "furniture", "bathroom", "Wall/floor vanity cabinet with integrated mirror front.", 0.85, 1.65, 0.44, asset_type="static_mesh", geometry_type="mesh_glb", tags=["bathroom", "cabinet", "vanity"], popularity=71),

    # 3E. FURNITURE — OFFICE
    _item("furn.desk", "Studio Office Desk", "furniture", "office", "Workstation desk with side pedestal drawer block.", 1.5, 0.75, 0.75, asset_type="parametric", geometry_type="parametric", tags=["desk", "workstation", "office"], popularity=83),
    _item("furn.office_chair", "Ergonomic Office Chair", "furniture", "office", "Swivel task chair with rolling base, armrest, and mesh backrest.", 0.64, 1.05, 0.64, asset_type="static_mesh", geometry_type="mesh_glb", tags=["chair", "office", "ergonomic", "swivel"], popularity=88),
    _item("furn.shelves", "Open Bookshelf", "furniture", "office", "Four-tier open shelving unit for office or living room.", 0.95, 1.85, 0.36, asset_type="parametric", geometry_type="parametric", tags=["shelf", "bookshelf", "office", "living"], popularity=76),
    _item("furn.filing_cabinet", "Filing Cabinet", "furniture", "office", "Three-drawer vertical powder-coated steel office filing cabinet.", 0.48, 1.06, 0.60, asset_type="static_mesh", geometry_type="mesh_glb", tags=["filing", "cabinet", "office", "storage"], popularity=65),

    # 4. HOUSEHOLD & APPLIANCES / BATHROOM FIXTURES
    _item("house.lamp", "Floor Lamp", "household", "lighting", "Standing brass floor lamp with warm illuminated drum shade.", 0.42, 1.65, 0.42, asset_type="static_mesh", geometry_type="mesh_glb", tags=["lamp", "light", "lighting", "living"], popularity=79, variants=[
        {"id": "drum", "name": "Brass Drum Shade", "overrides": {"style": "drum"}},
        {"id": "arc", "name": "Modern Arc Lamp", "overrides": {"style": "arc"}},
    ]),
    _item("house.refrigerator", "Refrigerator", "household", "appliances", "Brushed steel two-door kitchen refrigerator.", 0.85, 1.85, 0.78, asset_type="static_mesh", geometry_type="mesh_glb", tags=["fridge", "refrigerator", "kitchen", "appliance"], popularity=86),
    _item("house.oven", "Built-In Wall Oven", "household", "appliances", "Stainless steel kitchen oven with tempered viewing window and handle.", 0.65, 0.82, 0.60, asset_type="static_mesh", geometry_type="mesh_glb", tags=["oven", "kitchen", "appliance"], popularity=72),
    _item("house.stove", "Gas & Induction Range", "household", "appliances", "Kitchen stove range with four cast-iron burner rings.", 0.80, 0.90, 0.62, asset_type="static_mesh", geometry_type="mesh_glb", tags=["stove", "range", "kitchen", "cooktop"], popularity=73),
    _item("house.fan", "Pedestal Fan", "household", "climate", "Standing studio cooling fan with twin blades.", 0.48, 1.28, 0.40, asset_type="static_mesh", geometry_type="mesh_glb", tags=["fan", "cooling", "climate"], popularity=64),
    _item("house.television", "Flat-Screen TV", "household", "electronics", "Thin-bezel widescreen display monitor on tabletop stand.", 1.35, 0.82, 0.24, asset_type="static_mesh", geometry_type="mesh_glb", tags=["tv", "television", "screen", "living"], popularity=84),
    _item("house.monitor", "Computer Monitor", "household", "electronics", "Ultrawide ergonomic desktop computer monitor on stand.", 0.68, 0.46, 0.20, asset_type="static_mesh", geometry_type="mesh_glb", tags=["monitor", "computer", "office", "screen"], popularity=78),
    _item("house.microwave", "Microwave Oven", "household", "appliances", "Countertop stainless steel microwave appliance.", 0.54, 0.32, 0.40, asset_type="static_mesh", geometry_type="mesh_glb", tags=["microwave", "oven", "kitchen"], popularity=55),
    _item("house.toilet", "Ceramic Toilet", "household", "appliances", "Glazed porcelain two-piece bathroom toilet fixture.", 0.44, 0.78, 0.68, asset_type="static_mesh", geometry_type="mesh_glb", tags=["toilet", "bathroom", "wc"], popularity=74),
    _item("house.bathtub", "Modern Bathtub", "household", "appliances", "Acrylic soaking bathtub with water basin and chrome mixer.", 1.70, 0.56, 0.82, asset_type="static_mesh", geometry_type="mesh_glb", tags=["bathtub", "tub", "bathroom"], popularity=76),
    _item("house.shower", "Glass Shower Enclosure", "household", "appliances", "Walk-in corner glass shower cubicle with chrome rainfall head.", 1.0, 2.1, 1.0, asset_type="static_mesh", geometry_type="mesh_glb", tags=["shower", "bathroom", "glass"], popularity=73),
    _item("house.washbasin", "Pedestal Washbasin", "household", "appliances", "Porcelain bathroom sink basin on tapered pedestal.", 0.56, 0.86, 0.48, asset_type="static_mesh", geometry_type="mesh_glb", tags=["washbasin", "sink", "bathroom"], popularity=70),

    # 5. MACHINES
    _item("mach.gear", "Spur Gear", "machines", "gears", "12-tooth machined steel mechanical drive gear.", 0.72, 0.18, 0.72, asset_type="static_mesh", geometry_type="mesh_glb", tags=["gear", "cog", "mechanical", "machine"], popularity=73, extra_params={"teeth": 12}),
    _item("mach.pipe", "Flanged Pipe Section", "machines", "piping", "Industrial copper pipe segment with bolted end flanges.", 0.42, 1.5, 0.42, asset_type="parametric", geometry_type="parametric", tags=["pipe", "conduit", "plumbing", "flange"], popularity=67),
    _item("mach.industrial_frame", "Industrial Safety Frame", "machines", "frames", "Four-post structural gantry bay frame.", 2.2, 2.2, 1.8, asset_type="static_mesh", geometry_type="mesh_glb", tags=["frame", "gantry", "machine", "rack"], popularity=69),
    _item("mach.motor", "Electric Drive Motor", "machines", "components", "Mounted cylindrical industrial motor with top drive shaft.", 0.65, 0.85, 0.65, asset_type="static_mesh", geometry_type="mesh_glb", tags=["motor", "engine", "actuator"], popularity=68),
    _item("mach.industrial_fan", "Industrial Exhaust Fan", "machines", "components", "Heavy shroud industrial ventilation fan with high-visibility blades.", 0.95, 1.05, 0.52, asset_type="static_mesh", geometry_type="mesh_glb", tags=["fan", "exhaust", "hvac", "machine"], popularity=65),
    _item("mach.industrial_unit", "Industrial CNC / Equipment", "machines", "components", "Enclosed industrial machinery cabinet with HMI control screen.", 1.8, 1.65, 1.35, asset_type="static_mesh", geometry_type="mesh_glb", tags=["cnc", "machine", "industrial", "equipment"], popularity=67),

    # 6. VEHICLES
    _item("veh.car", "Compact Sedan", "vehicles", "cars", "Realistic 1:1 meter scale sedan with cabin glazing and 4 wheels.", 1.85, 1.48, 4.35, asset_type="static_mesh", geometry_type="mesh_glb", tags=["car", "sedan", "auto", "vehicle"], popularity=91, variants=[
        {"id": "cobalt", "name": "Cobalt Blue", "overrides": {"colorRgb": [0.18, 0.48, 0.82]}},
        {"id": "silver", "name": "Metallic Silver", "overrides": {"colorRgb": [0.74, 0.78, 0.82]}},
        {"id": "crimson", "name": "Track Red", "overrides": {"colorRgb": [0.78, 0.20, 0.22]}},
    ]),
    _item("veh.suv", "Family SUV", "vehicles", "cars", "Extended-cabin 1:1m sport utility vehicle.", 1.98, 1.76, 4.75, asset_type="static_mesh", geometry_type="mesh_glb", tags=["suv", "car", "4x4", "vehicle"], popularity=84),
    _item("veh.pickup_truck", "Pickup Truck", "vehicles", "cars", "Full-size crew pickup truck with open cargo bed.", 2.02, 1.82, 5.20, asset_type="static_mesh", geometry_type="mesh_glb", tags=["truck", "pickup", "cargo", "vehicle"], popularity=82),
    _item("veh.motorcycle", "Sport Motorcycle", "vehicles", "two_wheelers", "Two-wheeled motorcycle scaled to standard parking bay dimensions.", 0.76, 1.12, 2.05, asset_type="static_mesh", geometry_type="mesh_glb", tags=["motorcycle", "moto", "bike"], popularity=71),
    _item("veh.bicycle", "City Bicycle", "vehicles", "two_wheelers", "Lightweight commuter bicycle.", 0.56, 1.05, 1.72, asset_type="static_mesh", geometry_type="mesh_glb", tags=["bicycle", "bike", "cycle"], popularity=63),

    # 7. NATURE & OUTDOOR
    _item("nature.tree", "Pine Tree", "nature", "trees", "Three-tier evergreen pine tree with timber trunk.", 2.1, 4.2, 2.1, asset_type="static_mesh", geometry_type="mesh_glb", tags=["tree", "pine", "foliage", "outdoor"], popularity=90, variants=[
        {"id": "evergreen", "name": "Evergreen Pine", "overrides": {"colorRgb": [0.20, 0.52, 0.24]}},
        {"id": "frosted", "name": "Alpine Spruce", "overrides": {"colorRgb": [0.28, 0.56, 0.44]}},
    ]),
    _item("nature.oak_tree", "Broadleaf Oak Tree", "nature", "trees", "Full-canopy deciduous broadleaf oak tree.", 3.2, 4.8, 3.2, asset_type="static_mesh", geometry_type="mesh_glb", tags=["tree", "oak", "deciduous", "outdoor"], popularity=85, variants=[
        {"id": "summer", "name": "Summer Canopy", "overrides": {"colorRgb": [0.24, 0.54, 0.22]}},
        {"id": "autumn", "name": "Autumn Maple", "overrides": {"colorRgb": [0.76, 0.36, 0.14]}},
    ]),
    _item("nature.bush", "Garden Bush", "nature", "plants", "Trimmed multi-cluster outdoor garden hedge shrub.", 1.1, 0.85, 1.1, asset_type="static_mesh", geometry_type="mesh_glb", tags=["bush", "shrub", "hedge", "outdoor"], popularity=70),
    _item("nature.plant", "Potted Plant", "nature", "plants", "Terracotta pot with multi-cluster green foliage.", 0.62, 0.95, 0.62, asset_type="static_mesh", geometry_type="mesh_glb", tags=["plant", "pot", "living", "decor"], popularity=82),
    _item("nature.rock", "Granite Boulder", "nature", "rocks", "Multi-lobed landscape rock formation.", 1.35, 0.88, 1.15, asset_type="static_mesh", geometry_type="mesh_glb", tags=["rock", "stone", "boulder", "outdoor"], popularity=60),
    _item("nature.landscape", "Turf Ground Patch", "nature", "landscape", "Modular lawn/terrain ground pad.", 4.5, 0.14, 4.5, asset_type="static_mesh", geometry_type="mesh_glb", tags=["grass", "lawn", "terrain", "outdoor"], popularity=74),
    _item("outdoor.street_light", "Street Light Lamp", "nature", "landscape", "Cast pole roadway street lamp with warm LED luminaire arm.", 0.95, 4.2, 0.45, asset_type="static_mesh", geometry_type="mesh_glb", tags=["street light", "lamp", "outdoor"], popularity=75),

    # 8. PEOPLE
    _item("people.scale_figure", "Human Scale Figure (1.75m)", "people", "scale_figures", "Proportional 1.75m human figure for architectural scale calibration.", 0.58, 1.75, 0.30, asset_type="static_mesh", geometry_type="procedural", tags=["person", "human", "scale", "figure"], popularity=86),
    _item("people.mannequin", "Studio Mannequin", "people", "mannequins", "Neutral wooden reference mannequin figure.", 0.56, 1.72, 0.28, asset_type="static_mesh", geometry_type="procedural", tags=["mannequin", "character", "model"], popularity=57),

    # 9. CONSTRUCTION
    _item("const.scaffold", "Scaffolding Bay", "construction", "scaffolding", "Galvanized construction scaffold tower with two timber work decks.", 1.9, 2.8, 1.1, asset_type="procedural", geometry_type="procedural", tags=["scaffold", "site", "construction"], popularity=68),
    _item("const.barrier", "Safety Barrier", "construction", "barriers", "Stepped concrete/polymer workzone barrier block.", 1.6, 0.85, 0.55, asset_type="procedural", geometry_type="procedural", tags=["barrier", "jersey", "safety"], popularity=61),
    _item("const.site_crate", "Timber Supply Crate", "construction", "site_equipment", "Heavy-duty worksite shipping and material crate.", 0.95, 0.85, 0.95, asset_type="static_mesh", geometry_type="procedural", tags=["crate", "box", "cargo"], popularity=58),

    # 10. DECORATIVE OBJECTS
    _item("decor.wall_art", "Framed Wall Artwork", "decorative", "wall_art", "Recessed gallery picture frame ready for interior walls.", 1.1, 0.82, 0.06, asset_type="procedural", geometry_type="procedural", tags=["art", "frame", "painting", "wall"], popularity=66),
    _item("decor.vase", "Ceramic Planter Vase", "decorative", "vases", "Turned ceramic decorative amphora vase.", 0.34, 0.58, 0.34, asset_type="procedural", geometry_type="procedural", tags=["vase", "ceramic", "pot"], popularity=62),
    _item("decor.sculpture", "Gallery Bronze Sculpture", "decorative", "sculptures", "Marble plinth topped with a bronze torus ring.", 0.65, 1.35, 0.65, asset_type="procedural", geometry_type="procedural", tags=["sculpture", "statue", "plinth"], popularity=64),
]


def render_glb_isometric_svg(glb_bytes: bytes, *, title: str) -> bytes:
    """Project real 3D GLB triangles into an isometric shaded vector SVG thumbnail."""
    gltf, bin_blob = parse_glb_chunk_data(glb_bytes)
    meshes = gltf.get("meshes") or []
    accessors = gltf.get("accessors") or []
    buffer_views = gltf.get("bufferViews") or []
    materials = gltf.get("materials") or []

    def _read_acc(acc_idx: int, dtype: np.dtype, cols: int) -> np.ndarray:
        acc = accessors[acc_idx]
        bv = buffer_views[acc["bufferView"]]
        off = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
        cnt = int(acc["count"])
        raw = bin_blob[off : off + cnt * np.dtype(dtype).itemsize * cols]
        arr = np.frombuffer(raw, dtype=dtype)
        return arr.reshape(cnt, cols) if cols > 1 else arr

    # Isometric camera rotation: yaw -38 deg around Y, pitch 26 deg around X
    yaw = math.radians(-38.0)
    pitch = math.radians(24.0)
    cy, sy = math.cos(yaw), math.sin(yaw)
    cp, sp = math.cos(pitch), math.sin(pitch)
    rot_y = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=np.float32)
    rot_x = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]], dtype=np.float32)
    cam_mat = rot_x @ rot_y
    light_dir = np.array([0.45, 0.78, 0.44], dtype=np.float32)
    light_dir /= np.linalg.norm(light_dir)

    all_verts_view: list[np.ndarray] = []
    poly_records: list[tuple[float, np.ndarray, str]] = []

    raw_tris: list[tuple[np.ndarray, np.ndarray, tuple[float, float, float]]] = []
    all_raw_pts: list[np.ndarray] = []

    for mesh in meshes:
        for prim in mesh.get("primitives") or []:
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs or "indices" not in prim:
                continue
            pos = _read_acc(attrs["POSITION"], np.float32, 3)
            idx_acc = accessors[prim["indices"]]
            idx_dt = np.uint16 if int(idx_acc.get("componentType", 5125)) == 5123 else np.uint32
            tris = _read_acc(prim["indices"], idx_dt, 1).reshape(-1, 3)

            base_col = (0.58, 0.74, 0.90)
            mat_idx = prim.get("material")
            if mat_idx is not None and 0 <= int(mat_idx) < len(materials):
                pbr = materials[int(mat_idx)].get("pbrMetallicRoughness") or {}
                bcf = pbr.get("baseColorFactor")
                if isinstance(bcf, list) and len(bcf) >= 3:
                    base_col = (float(bcf[0]), float(bcf[1]), float(bcf[2]))

            # Subsample smoothly if high-poly sphere/torus so SVG remains compact (< 400 tris)
            step = max(1, len(tris) // 360)
            sampled = tris[::step]
            all_raw_pts.append(pos)
            tri_pts = pos[sampled]  # (N, 3, 3)
            for t in tri_pts:
                raw_tris.append((t, cam_mat @ t.T, base_col))

    if not raw_tris or not all_raw_pts:
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128"><rect width="128" height="128" fill="#0b1220"/><text x="64" y="68" fill="#38bdf8" font-size="11" text-anchor="middle">{escape(title[:14])}</text></svg>'
        return svg.encode("utf-8")

    # Normalize to view coordinates across full mesh
    stacked_cam = np.vstack([(cam_mat @ pts.T).T for pts in all_raw_pts])
    vmin = stacked_cam.min(axis=0)
    vmax = stacked_cam.max(axis=0)
    center = (vmin + vmax) * 0.5
    span = float(max(vmax[0] - vmin[0], vmax[1] - vmin[1], 1e-4))
    scale = 88.0 / span

    for orig_tri, cam_tri_t, base_col in raw_tris:
        cam_tri = cam_tri_t.T  # (3, 3)
        e1 = orig_tri[1] - orig_tri[0]
        e2 = orig_tri[2] - orig_tri[0]
        n = np.cross(e1, e2)
        n_len = float(np.linalg.norm(n))
        if n_len < 1e-7:
            continue
        n /= n_len
        n_cam = cam_mat @ n
        if n_cam[2] < -0.15:
            continue  # backface cull toward camera +Z

        ndotl = max(0.28, float(np.dot(n, light_dir)) * 0.55 + 0.45)
        r = min(255, max(12, int(base_col[0] * ndotl * 255)))
        g = min(255, max(12, int(base_col[1] * ndotl * 255)))
        b = min(255, max(12, int(base_col[2] * ndotl * 255)))
        fill = f"#{r:02x}{g:02x}{b:02x}"

        sx = 64.0 + (cam_tri[:, 0] - center[0]) * scale
        sy = 64.0 - (cam_tri[:, 1] - center[1]) * scale
        depth = float(cam_tri[:, 2].mean())
        pts_str = f"{sx[0]:.1f},{sy[0]:.1f} {sx[1]:.1f},{sy[1]:.1f} {sx[2]:.1f},{sy[2]:.1f}"
        poly_records.append((depth, cam_tri, f'<polygon points="{pts_str}" fill="{fill}" stroke="#09111f" stroke-opacity="0.32" stroke-width="0.6" stroke-linejoin="round"/>'))

    poly_records.sort(key=lambda item: item[0])
    polygons_svg = "".join(rec[2] for rec in poly_records)
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">'
        '<defs><radialGradient id="bg" cx="50%" cy="45%" r="65%">'
        '<stop offset="0%" stop-color="#17253d"/><stop offset="100%" stop-color="#090f1a"/>'
        '</radialGradient></defs>'
        '<rect width="128" height="128" fill="url(#bg)"/>'
        '<line x1="16" y1="108" x2="112" y2="108" stroke="#1e293b" stroke-width="1"/>'
        f"{polygons_svg}"
        "</svg>"
    )
    return svg.encode("utf-8")


def _extract_polygon_count(glb_bytes: bytes) -> int:
    gltf, _ = parse_glb_chunk_data(glb_bytes)
    accessors = gltf.get("accessors") or []
    total = 0
    for mesh in gltf.get("meshes") or []:
        for prim in mesh.get("primitives") or []:
            idx = prim.get("indices")
            if idx is not None and 0 <= int(idx) < len(accessors):
                total += int(accessors[int(idx)].get("count", 0)) // 3
    return total


def ensure_library_seeded(db: Session) -> None:
    """Idempotently seed all 10 categories of real 3D starter assets + cached GLB/SVG thumbnails."""
    existing = {
        row.slug: row
        for row in db.scalars(
            select(AssetDefinitionModel).where(AssetDefinitionModel.source_type == "stark_builtin")
        ).all()
    }
    storage = get_storage_adapter()
    changed = False

    for entry in STARTER_LIBRARY_CATALOG:
        slug = entry["slug"]
        if slug in existing:
            row = existing[slug]
            # Upgrade parameter_schema, variants, or build multi-LOD GLB files if missing on existing rows
            row_meta = dict(row.metadata_json or {})
            needs_lod = not isinstance(row_meta.get("lodKeys"), dict)
            needs_update = (
                row.variants != entry["variants"]
                or row.asset_type != entry["asset_type"]
                or row.geometry_type != entry["geometry_type"]
                or row.subcategory_id != entry["subcategory_id"]
                or (slug in PARAMETRIC_DEFINITIONS and (
                    row.parameter_schema != entry["parameter_schema"]
                    or row.default_parameters != entry["default_parameters"]
                ))
            )
            if needs_lod:
                glb_bytes, meta = build_library_asset_glb(slug, entry["default_parameters"])
                lod_bundle = build_lod_variants_glb(glb_bytes)
                safe_slug = slug.replace(".", "_")
                lod_keys = {}
                for lvl in ("high", "medium", "low"):
                    lk = f"library/models/{safe_slug}__{lvl}.glb"
                    storage.put_bytes(lk, lod_bundle[lvl])
                    lod_keys[lvl] = lk
                storage.put_bytes(f"library/models/{safe_slug}.glb", lod_bundle["high"])
                row.polygon_count = lod_bundle["lodTriangleCounts"]["high"]
                row_meta["lodKeys"] = lod_keys
                row_meta["lodTriangleCounts"] = lod_bundle["lodTriangleCounts"]
                row_meta["quality"] = lod_bundle["quality"]
                row_meta["bounds"] = meta.get("bounds")
                row.metadata_json = row_meta
                changed = True
            if needs_update:
                row.parameter_schema = entry["parameter_schema"]
                row.default_parameters = entry["default_parameters"]
                row.description = entry["description"]
                row.asset_type = entry["asset_type"]
                row.geometry_type = entry["geometry_type"]
                row.subcategory = entry["subcategory_id"]
                row.subcategory_id = entry["subcategory_id"]
                row.variants = entry["variants"]
                row.tags = entry["tags"]
                changed = True
            if needs_lod or needs_update:
                db.add(row)
            continue

        glb_bytes, meta = build_library_asset_glb(slug, entry["default_parameters"])
        lod_bundle = build_lod_variants_glb(glb_bytes)
        poly_count = int(lod_bundle["lodTriangleCounts"]["high"] or _extract_polygon_count(glb_bytes))
        svg_bytes = render_glb_isometric_svg(glb_bytes, title=entry["name"])

        safe_slug = slug.replace(".", "_")
        model_key = f"library/models/{safe_slug}.glb"
        thumb_key = f"library/thumbnails/{safe_slug}.svg"
        storage.put_bytes(model_key, lod_bundle["high"])
        storage.put_bytes(thumb_key, svg_bytes)
        lod_keys: dict[str, str] = {}
        for lvl in ("high", "medium", "low"):
            lk = f"library/models/{safe_slug}__{lvl}.glb"
            storage.put_bytes(lk, lod_bundle[lvl])
            lod_keys[lvl] = lk

        mat_slots = meta.get("materialSlots") or []
        if not mat_slots and meta.get("material"):
            mat_slots = [{"name": str(meta["material"])}]

        model = AssetDefinitionModel(
            slug=slug,
            name=entry["name"],
            description=entry["description"],
            source_kind="built_in",
            asset_type=entry["asset_type"],
            category=entry["category_id"],
            category_id=entry["category_id"],
            subcategory=entry["subcategory_id"],
            subcategory_id=entry["subcategory_id"],
            geometry_type=entry["geometry_type"],
            version=1,
            model_storage_key=model_key,
            thumbnail_key=thumb_key,
            thumbnail_storage_key=thumb_key,
            preview_storage_key=model_key,
            default_dimensions=entry["default_dimensions"],
            parameter_schema=entry["parameter_schema"],
            default_parameters=entry["default_parameters"],
            default_material={"material": (mat_slots[0].get("name") if mat_slots else "default")},
            material_slots=mat_slots,
            variants=entry["variants"],
            polygon_count=poly_count,
            source_type="stark_builtin",
            license_id="STARK-BuiltIn-1.0",
            license_info={
                "licenseId": "STARK-BuiltIn-1.0",
                "attribution": "STARK Procedural 3D Model Collection (Legally Distributable)",
                "commercialAllowed": True,
            },
            is_public=True,
            is_active=True,
            popularity_score=int(entry["popularity_score"]),
            tags=entry["tags"],
            metadata_json={
                "bounds": meta.get("bounds"),
                "lodKeys": lod_keys,
                "lodTriangleCounts": lod_bundle["lodTriangleCounts"],
                "quality": lod_bundle["quality"],
                "pivot": "center",
            },
        )
        db.add(model)
        changed = True

    if changed:
        db.commit()
        logger.info("Seeded STARK 3D Elements Library catalog (%d items)", len(STARTER_LIBRARY_CATALOG))
