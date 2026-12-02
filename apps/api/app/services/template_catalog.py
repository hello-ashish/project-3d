from __future__ import annotations

import copy
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import SceneTemplateModel

TEMPLATE_CATEGORIES: list[dict[str, str]] = [
    {"id": "architecture", "name": "Architecture"},
    {"id": "interior", "name": "Interior Design"},
    {"id": "construction", "name": "Construction"},
    {"id": "outdoor", "name": "Outdoor"},
    {"id": "mechanical", "name": "Mechanical & Industrial"},
]


def _it(
    temp_id: str,
    slug: str | None,
    name: str,
    x: float,
    y_bottom: float,
    z: float,
    *,
    rot_y: float = 0.0,
    parent_temp_id: str | None = None,
    node_type: str = "mesh",
    params: dict[str, Any] | None = None,
    material_overrides: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
    exact_center_y: float | None = None,
) -> dict[str, Any]:
    return {
        "tempId": temp_id,
        "parentTempId": parent_temp_id,
        "nodeType": node_type,
        "assetSlug": slug,
        "name": name,
        "position": {"x": round(x, 4), "y": round(y_bottom, 4), "z": round(z, 4)},
        "exactCenterY": round(exact_center_y, 4) if exact_center_y is not None else None,
        "rotationDeg": {"x": 0.0, "y": round(rot_y, 2), "z": 0.0},
        "parametricConfig": copy.deepcopy(params or {}),
        "materialOverrides": copy.deepcopy(material_overrides) if material_overrides else None,
        "metadata": copy.deepcopy(metadata or {}),
    }


def _mat_tint(material_id: str, name: str, hex_col: str, rough: float, metal: float = 0.03, opacity: float = 1.0) -> dict[str, Any]:
    hx = hex_col.lstrip("#")
    rgb = [round(int(hx[0:2], 16) / 255.0, 4), round(int(hx[2:4], 16) / 255.0, 4), round(int(hx[4:6], 16) / 255.0, 4)]
    return {
        "materialId": material_id,
        "materialName": name,
        "baseColorHex": hex_col,
        "baseColorRgb": rgb,
        "roughness": rough,
        "metallic": metal,
        "opacity": opacity,
        "useTextures": True,
    }


def _room_enclosure(
    prefix: str,
    width: float,
    length: float,
    height: float,
    *,
    base_y: float = 0.0,
    floor_thickness: float = 0.16,
    wall_thickness: float = 0.18,
    floor_mat: dict[str, Any] | None = None,
    wall_mat: dict[str, Any] | None = None,
    door_on_front: bool = True,
    window_on_back: bool = True,
    window_on_right: bool = False,
    omit_front_wall: bool = False,
    roof_type: str | None = None,
) -> list[dict[str, Any]]:
    """Build parametric floor slab + 4 walls (+ optional openings & roof) with flush floor contact."""
    items: list[dict[str, Any]] = []
    floor_top = round(base_y + floor_thickness, 4)
    hx = width / 2.0
    hz = length / 2.0

    items.append(
        _it(
            f"{prefix}_floor",
            "arch.floor",
            "Floor Slab",
            0.0,
            base_y,
            0.0,
            params={"length": width, "width": length, "thickness": floor_thickness, "elevation": 0.0, "material": "wood"},
            material_overrides=floor_mat or _mat_tint("mat.light_oak", "Light Oak", "#c2945c", 0.58),
        )
    )

    back_openings = (
        [{"id": "op_win_back", "type": "window", "xOffset": 0.0, "sillHeight": 0.9, "width": min(1.8, width * 0.42), "height": 1.25, "panes": 2}]
        if window_on_back
        else []
    )
    items.append(
        _it(
            f"{prefix}_wall_back",
            "arch.wall",
            "North Wall",
            0.0,
            floor_top,
            -hz + wall_thickness * 0.5,
            params={"length": width, "height": height, "thickness": wall_thickness, "material": "painted_wall", "openings": back_openings},
            material_overrides=wall_mat or _mat_tint("mat.plaster", "Smooth Plaster", "#ebe6dc", 0.78),
        )
    )
    if window_on_back:
        items.append(
            _it(
                f"{prefix}_win_back",
                "arch.window",
                "Back Window",
                0.0,
                floor_top + 0.9,
                -hz + wall_thickness * 0.5,
                params={"width": min(1.8, width * 0.42), "height": 1.25, "frameThickness": 0.06, "paneArrangement": "double_vertical"},
            )
        )

    if not omit_front_wall:
        front_openings = (
            [{"id": "op_door_front", "type": "door", "xOffset": round(-width * 0.24, 3), "sillHeight": 0.0, "width": 0.96, "height": 2.1, "openingDirection": "inward_right"}]
            if door_on_front
            else []
        )
        items.append(
            _it(
                f"{prefix}_wall_front",
                "arch.wall",
                "South Wall",
                0.0,
                floor_top,
                hz - wall_thickness * 0.5,
                params={"length": width, "height": height, "thickness": wall_thickness, "material": "painted_wall", "openings": front_openings},
                material_overrides=wall_mat or _mat_tint("mat.plaster", "Smooth Plaster", "#ebe6dc", 0.78),
            )
        )
        if door_on_front:
            items.append(
                _it(
                    f"{prefix}_door_front",
                    "arch.door",
                    "Entrance Door",
                    round(-width * 0.24, 3),
                    floor_top,
                    hz - wall_thickness * 0.5,
                    params={"width": 0.96, "height": 2.1, "frameThickness": 0.07, "doorThickness": 0.05, "openingDirection": "inward_right"},
                )
            )

    # Left & Right walls fit cleanly between Front & Back
    side_len = max(1.0, round(length - 2 * wall_thickness, 3))
    items.append(
        _it(
            f"{prefix}_wall_left",
            "arch.wall",
            "West Wall",
            -hx + wall_thickness * 0.5,
            floor_top,
            0.0,
            rot_y=90.0,
            params={"length": side_len, "height": height, "thickness": wall_thickness, "material": "painted_wall", "openings": []},
            material_overrides=wall_mat or _mat_tint("mat.plaster", "Smooth Plaster", "#ebe6dc", 0.78),
        )
    )
    right_openings = (
        [{"id": "op_win_right", "type": "window", "xOffset": 0.0, "sillHeight": 0.9, "width": min(1.6, side_len * 0.45), "height": 1.2, "panes": 2}]
        if window_on_right
        else []
    )
    items.append(
        _it(
            f"{prefix}_wall_right",
            "arch.wall",
            "East Wall",
            hx - wall_thickness * 0.5,
            floor_top,
            0.0,
            rot_y=90.0,
            params={"length": side_len, "height": height, "thickness": wall_thickness, "material": "painted_wall", "openings": right_openings},
            material_overrides=wall_mat or _mat_tint("mat.plaster", "Smooth Plaster", "#ebe6dc", 0.78),
        )
    )
    if window_on_right:
        items.append(
            _it(
                f"{prefix}_win_right",
                "arch.window",
                "East Window",
                hx - wall_thickness * 0.5,
                floor_top + 0.9,
                0.0,
                rot_y=90.0,
                params={"width": min(1.6, side_len * 0.45), "height": 1.2, "frameThickness": 0.06, "paneArrangement": "double_vertical"},
            )
        )

    if roof_type:
        items.append(
            _it(
                f"{prefix}_roof",
                "arch.roof",
                "Roof Structure",
                0.0,
                floor_top + height,
                0.0,
                params={"width": width + 0.3, "length": length + 0.3, "thickness": 0.22, "roofType": roof_type, "slope": 22.0 if roof_type != "flat" else 0.0, "overhang": 0.25},
                material_overrides=_mat_tint("mat.stone", "Roof Slate", "#475569", 0.85),
            )
        )
    return items


def _summarize_template(raw_items: list[dict[str, Any]], dims: dict[str, float]) -> tuple[list[dict[str, Any]], str]:
    counts: dict[str, int] = {}
    for item in raw_items:
        if item.get("nodeType") == "group":
            continue
        label = str(item.get("name") or item.get("assetSlug") or "Object")
        counts[label] = counts.get(label, 0) + 1
    included = [{"label": k, "count": v} for k, v in counts.items()]
    n = len([i for i in raw_items if i.get("nodeType") != "group"])
    complexity = "low" if n <= 10 else ("medium" if n <= 22 else "high")
    return included, complexity


def _tpl(
    slug: str,
    name: str,
    category: str,
    description: str,
    dims: dict[str, float],
    items: list[dict[str, Any]],
    tags: list[str],
) -> dict[str, Any]:
    included, complexity = _summarize_template(items, dims)
    return {
        "slug": slug,
        "name": name,
        "category": category,
        "description": description,
        "dimensions": dims,
        "items": items,
        "includedObjects": included,
        "estimatedComplexity": complexity,
        "tags": tags,
    }


def _build_builtin_templates() -> list[dict[str, Any]]:
    t: list[dict[str, Any]] = []
    ft = 0.16

    # ---------------- 1. ARCHITECTURE (7 templates) ----------------
    t.append(
        _tpl(
            "tpl.arch.modern_house_blockout",
            "Modern House Blockout",
            "architecture",
            "Contemporary cantilevered two-volume residential massing with flat roof, courtyard terrace, and glazed storefront entry.",
            {"width": 10.0, "length": 8.0, "height": 6.2},
            [
                *_room_enclosure("mh_g", 10.0, 8.0, 3.0, floor_mat=_mat_tint("mat.concrete", "Concrete Slab", "#94a3b8", 0.82), roof_type="flat", window_on_right=True),
                *_room_enclosure("mh_u", 6.2, 5.2, 2.8, base_y=3.16, floor_mat=_mat_tint("mat.concrete", "Upper Slab", "#cbd5e1", 0.8), wall_mat=_mat_tint("mat.plaster", "White Stucco", "#f8fafc", 0.72), door_on_front=False, roof_type="flat"),
                _it("mh_st", "arch.stairs", "Exterior Entry Steps", -2.4, 0.0, 4.4, params={"totalHeight": 0.45, "width": 1.4, "steps": 3, "treadDepth": 0.35}),
                _it("mh_tr", "nature.tree", "Courtyard Tree", 3.6, ft, 2.5),
            ],
            ["modern", "house", "blockout", "architecture", "flat roof"],
        )
    )

    t.append(
        _tpl(
            "tpl.arch.small_house",
            "Small Residential House",
            "architecture",
            "Single-story gabled home with parametric walls, door & window openings, interior divider, and starter living furnishings.",
            {"width": 8.0, "length": 6.0, "height": 3.9},
            [
                *_room_enclosure("sh", 8.0, 6.0, 2.8, roof_type="gable", window_on_right=True),
                _it("sh_part", "arch.interior_wall", "Interior Partition Wall", 1.2, ft, -0.4, rot_y=90.0, params={"length": 3.4, "height": 2.75, "thickness": 0.14}),
                _it("sh_sofa", "furn.sofa", "Living Sofa", -1.8, ft, -1.6),
                _it("sh_bed", "furn.bed", "Master Bed", 2.6, ft, -1.5),
                _it("sh_table", "furn.coffee_table", "Coffee Table", -1.8, ft, 0.2),
            ],
            ["residential", "small house", "gable", "home"],
        )
    )

    t.append(
        _tpl(
            "tpl.arch.two_story_house",
            "Two-Story House",
            "architecture",
            "Full two-level house shell with interior stairs, upper landing railing, dual-level windows, and pitched gable roof.",
            {"width": 9.0, "length": 7.0, "height": 6.6},
            [
                *_room_enclosure("ts1", 9.0, 7.0, 3.0, window_on_right=True),
                *_room_enclosure("ts2", 9.0, 7.0, 2.8, base_y=3.16, door_on_front=False, window_on_right=True, roof_type="gable"),
                _it("ts_stairs", "arch.stairs", "Main Staircase", -2.6, ft, 0.0, params={"totalHeight": 3.0, "width": 1.2, "steps": 14, "treadDepth": 0.26}),
                _it("ts_rail", "arch.railing", "Upper Landing Railing", -1.2, 3.32, 0.0, rot_y=90.0, params={"length": 2.6, "height": 0.95}),
            ],
            ["two-story", "house", "stairs", "residential"],
        )
    )

    t.append(
        _tpl(
            "tpl.arch.office_building",
            "Office Building",
            "architecture",
            "Two-level commercial office building block with perimeter structural columns, beams, sliding glass entrance, and flat roof.",
            {"width": 12.0, "length": 10.0, "height": 7.0},
            [
                *_room_enclosure("ob1", 12.0, 10.0, 3.4, floor_mat=_mat_tint("mat.concrete", "Concrete Floor", "#94a3b8", 0.7), wall_mat=_mat_tint("mat.stone", "Cladding", "#64748b", 0.72), door_on_front=False, window_on_right=True),
                *_room_enclosure("ob2", 12.0, 10.0, 3.2, base_y=3.56, floor_mat=_mat_tint("mat.concrete", "Level 2 Slab", "#94a3b8", 0.7), wall_mat=_mat_tint("mat.stone", "Upper Cladding", "#64748b", 0.72), door_on_front=False, window_on_right=True, roof_type="flat"),
                _it("ob_col1", "arch.column", "Entry Column West", -2.5, ft, 5.2, params={"height": 3.4, "width": 0.45}),
                _it("ob_col2", "arch.column", "Entry Column East", 2.5, ft, 5.2, params={"height": 3.4, "width": 0.45}),
                _it("ob_beam", "arch.beam", "Canopy Beam", 0.0, ft + 3.1, 5.2, params={"length": 5.6, "width": 0.35, "height": 0.36}),
                _it("ob_door", "arch.sliding_door", "Main Sliding Lobby Door", 0.0, ft, 4.9),
            ],
            ["office", "commercial", "building", "columns"],
        )
    )

    t.append(
        _tpl(
            "tpl.arch.commercial_storefront",
            "Commercial Storefront",
            "architecture",
            "Retail storefront shell with wide display windows, sliding glass entry, canopy beam, and interior display shelving.",
            {"width": 8.0, "length": 6.0, "height": 4.0},
            [
                *_room_enclosure("cs", 8.0, 6.0, 3.4, floor_mat=_mat_tint("mat.marble", "Polished Tile", "#e2e8f0", 0.25), wall_mat=_mat_tint("mat.brick", "Brick Facade", "#994533", 0.85), door_on_front=False, roof_type="flat"),
                _it("cs_sdoor", "arch.sliding_door", "Storefront Entrance", 0.0, ft, 2.9),
                _it("cs_dwin", "arch.window", "Display Window Left", -2.3, ft + 0.5, 2.9, params={"width": 2.0, "height": 1.8}),
                _it("cs_shelf", "furn.shelves", "Merchandise Shelving", -2.5, ft, -1.8),
                _it("cs_cab", "furn.cabinet", "Checkout Counter", 1.8, ft, 0.2),
            ],
            ["storefront", "retail", "commercial", "shop"],
        )
    )

    t.append(
        _tpl(
            "tpl.arch.garage",
            "Garage",
            "architecture",
            "Single/double vehicle garage with concrete slab, wide open bay, parked sedan, workbench cabinet, and pitched roof.",
            {"width": 6.0, "length": 6.0, "height": 3.2},
            [
                *_room_enclosure("gr", 6.0, 6.0, 2.7, floor_mat=_mat_tint("mat.concrete", "Garage Concrete", "#64748b", 0.85), wall_mat=_mat_tint("mat.plaster", "Garage Wall", "#cbd5e1", 0.8), door_on_front=False, omit_front_wall=True, roof_type="gable"),
                _it("gr_car", "veh.car", "Parked Sedan", -0.6, ft, 0.3),
                _it("gr_bench", "furn.cabinet", "Tool Workbench", 1.8, ft, -2.0),
                _it("gr_shelf", "furn.shelves", "Storage Rack", -2.1, ft, -2.1),
            ],
            ["garage", "car", "storage", "workshop"],
        )
    )

    t.append(
        _tpl(
            "tpl.arch.small_warehouse",
            "Small Warehouse",
            "architecture",
            "High-bay steel & concrete warehouse with structural columns, overhead beams, racks, crates, and loading bay.",
            {"width": 12.0, "length": 10.0, "height": 5.2},
            [
                *_room_enclosure("wh", 12.0, 10.0, 4.6, floor_mat=_mat_tint("mat.concrete", "Industrial Slab", "#64748b", 0.86), wall_mat=_mat_tint("mat.painted_metal", "Metal Cladding", "#334155", 0.45, 0.6), door_on_front=False, omit_front_wall=True, roof_type="single_slope"),
                _it("wh_col1", "arch.column", "Steel Column NW", -4.5, ft, -3.5, params={"height": 4.6, "width": 0.38}),
                _it("wh_col2", "arch.column", "Steel Column NE", 4.5, ft, -3.5, params={"height": 4.6, "width": 0.38}),
                _it("wh_beam", "arch.beam", "Roof Truss Beam", 0.0, ft + 4.2, -3.5, params={"length": 9.4, "width": 0.3, "height": 0.4}),
                _it("wh_rack1", "furn.shelves", "Pallet Rack A", -3.8, ft, -2.2),
                _it("wh_rack2", "furn.shelves", "Pallet Rack B", -3.8, ft, 0.5),
                _it("wh_crate1", "const.site_crate", "Cargo Crate 1", 2.2, ft, -1.8),
                _it("wh_crate2", "const.site_crate", "Cargo Crate 2", 3.4, ft, -1.8),
            ],
            ["warehouse", "industrial", "logistics", "architecture"],
        )
    )

    # ---------------- 2. INTERIOR DESIGN (7 templates) ----------------
    t.append(
        _tpl(
            "tpl.interior.living_room",
            "Living Room",
            "interior",
            "5m × 4m × 3m furnished living room with 4 parametric walls, door & window openings, sofa, coffee table, armchair, TV setup, lamp, and rug.",
            {"width": 5.0, "length": 4.0, "height": 3.0},
            [
                *_room_enclosure("lr", 5.0, 4.0, 2.84, window_on_right=True),
                _it("lr_rug", "furn.rug", "Area Rug", -0.2, ft, 0.0),
                _it("lr_sofa", "furn.sofa", "Main Sofa", -0.3, ft, -0.95, material_overrides=_mat_tint("mat.upholstery", "Warm Grey Upholstery", "#64748b", 0.88)),
                _it("lr_coffee", "furn.coffee_table", "Coffee Table", -0.3, ft, 0.15, material_overrides=_mat_tint("mat.walnut", "Walnut Coffee Table", "#75472b", 0.52)),
                _it("lr_chair", "furn.armchair", "Lounge Armchair", 1.35, ft, -0.1, rot_y=-55.0),
                _it("lr_tvcab", "furn.tv_cabinet", "TV Media Console", 0.2, ft, 1.45, rot_y=180.0),
                _it("lr_tv", "house.television", "Smart TV", 0.2, ft + 0.54, 1.45, rot_y=180.0),
                _it("lr_lamp", "house.lamp", "Corner Floor Lamp", -1.95, ft, -1.35),
                _it("lr_plant", "nature.plant", "Indoor Plant Pot", 1.9, ft, -1.35),
                _it("lr_art", "decor.wall_art", "Framed Wall Art", -0.3, ft + 1.4, -1.8),
            ],
            ["living room", "sofa", "interior", "furniture", "5x4"],
        )
    )

    t.append(
        _tpl(
            "tpl.interior.bedroom",
            "Bedroom",
            "interior",
            "4.5m × 4m × 2.9m master bedroom with double bed, nightstands, wardrobe, dressing table, mirror, lamp, and area rug.",
            {"width": 4.5, "length": 4.0, "height": 2.9},
            [
                *_room_enclosure("br", 4.5, 4.0, 2.74, window_on_right=True),
                _it("br_rug", "furn.rug", "Bedroom Rug", 0.0, ft, 0.1),
                _it("br_bed", "furn.bed", "Double Bed", 0.0, ft, -0.6),
                _it("br_ns1", "furn.bedside_table", "Nightstand Left", -1.25, ft, -1.2),
                _it("br_ns2", "furn.bedside_table", "Nightstand Right", 1.25, ft, -1.2),
                _it("br_ward", "furn.wardrobe", "Wardrobe Closet", -1.5, ft, 1.2, rot_y=90.0),
                _it("br_dress", "furn.dressing_table", "Dressing Table", 1.45, ft, 1.15, rot_y=-90.0),
                _it("br_mirr", "furn.mirror", "Vanity Mirror", 1.85, ft + 0.78, 1.15, rot_y=-90.0),
                _it("br_lamp", "house.lamp", "Bedroom Lamp", -1.8, ft, -1.35),
            ],
            ["bedroom", "bed", "wardrobe", "interior"],
        )
    )

    t.append(
        _tpl(
            "tpl.interior.kitchen",
            "Kitchen",
            "interior",
            "4.5m × 3.6m × 2.8m modern kitchen with tiled floor, cabinetry, sink, stove, oven, refrigerator, and breakfast table set.",
            {"width": 4.5, "length": 3.6, "height": 2.8},
            [
                *_room_enclosure("kt", 4.5, 3.6, 2.64, floor_mat=_mat_tint("mat.ceramic", "Kitchen Ceramic Tile", "#dbe4ee", 0.22)),
                _it("kt_fridge", "house.refrigerator", "Refrigerator", -1.65, ft, -1.25),
                _it("kt_cab1", "furn.kitchen_cabinet", "Counter Cabinet", -0.55, ft, -1.3),
                _it("kt_sink", "furn.kitchen_sink", "Kitchen Sink", 0.65, ft, -1.3),
                _it("kt_stove", "house.stove", "Cooktop Stove", 1.65, ft, -1.3),
                _it("kt_oven", "house.oven", "Built-in Oven", 1.65, ft, -0.2, rot_y=-90.0),
                _it("kt_table", "furn.table", "Breakfast Table", -0.3, ft, 0.6),
                _it("kt_ch1", "furn.dining_chair", "Kitchen Chair A", -0.8, ft, 0.05),
                _it("kt_ch2", "furn.dining_chair", "Kitchen Chair B", 0.2, ft, 0.05),
            ],
            ["kitchen", "appliances", "cabinets", "interior"],
        )
    )

    t.append(
        _tpl(
            "tpl.interior.dining_room",
            "Dining Room",
            "interior",
            "4.5m × 4m × 2.9m dining room featuring central dining table, 4 dining chairs, sideboard cabinet, rug, floor lamp, and wall art.",
            {"width": 4.5, "length": 4.0, "height": 2.9},
            [
                *_room_enclosure("dr", 4.5, 4.0, 2.74, window_on_right=True),
                _it("dr_rug", "furn.rug", "Dining Rug", 0.0, ft, 0.0),
                _it("dr_table", "furn.table", "Dining Table", 0.0, ft, 0.0),
                _it("dr_ch1", "furn.dining_chair", "Chair North", -0.45, ft, -0.75),
                _it("dr_ch2", "furn.dining_chair", "Chair North-East", 0.45, ft, -0.75),
                _it("dr_ch3", "furn.dining_chair", "Chair South-West", -0.45, ft, 0.75, rot_y=180.0),
                _it("dr_ch4", "furn.dining_chair", "Chair South-East", 0.45, ft, 0.75, rot_y=180.0),
                _it("dr_cab", "furn.cabinet", "Sideboard Buffet", -1.5, ft, -1.3),
                _it("dr_art", "decor.wall_art", "Dining Wall Art", 0.0, ft + 1.35, -1.8),
                _it("dr_lamp", "house.lamp", "Ambient Lamp", 1.75, ft, -1.45),
            ],
            ["dining room", "table", "chairs", "interior"],
        )
    )

    t.append(
        _tpl(
            "tpl.interior.bathroom",
            "Bathroom",
            "interior",
            "3.2m × 2.8m × 2.7m full bathroom with ceramic floor, bathtub, glass shower enclosure, washbasin vanity, mirror, toilet, and cabinet.",
            {"width": 3.2, "length": 2.8, "height": 2.7},
            [
                *_room_enclosure("ba", 3.2, 2.8, 2.54, floor_mat=_mat_tint("mat.ceramic", "Tile Floor", "#e2e8f0", 0.2)),
                _it("ba_tub", "house.bathtub", "Soaking Bathtub", -0.6, ft, -0.75),
                _it("ba_shower", "house.shower", "Walk-in Shower", 0.9, ft, -0.65),
                _it("ba_basin", "house.washbasin", "Washbasin Vanity", -0.9, ft, 0.65, rot_y=90.0),
                _it("ba_mirror", "furn.mirror", "Vanity Mirror", -1.35, ft + 1.05, 0.65, rot_y=90.0),
                _it("ba_toilet", "house.toilet", "Toilet", 0.1, ft, 0.9, rot_y=180.0),
                _it("ba_cab", "furn.bathroom_cabinet", "Linen Cabinet", 1.0, ft, 0.8, rot_y=180.0),
            ],
            ["bathroom", "fixtures", "interior"],
        )
    )

    t.append(
        _tpl(
            "tpl.interior.home_office",
            "Home Office",
            "interior",
            "3.8m × 3.4m × 2.8m workspace with desk, ergonomic office chair, wide monitor, bookshelf, filing cabinet, lamp, and plant.",
            {"width": 3.8, "length": 3.4, "height": 2.8},
            [
                *_room_enclosure("ho", 3.8, 3.4, 2.64, window_on_right=True),
                _it("ho_rug", "furn.rug", "Office Rug", 0.0, ft, 0.1),
                _it("ho_desk", "furn.desk", "Workstation Desk", 0.0, ft, -0.95),
                _it("ho_mon", "house.monitor", "Desktop Monitor", 0.0, ft + 0.75, -1.05),
                _it("ho_chair", "furn.office_chair", "Ergonomic Chair", 0.0, ft, -0.15, rot_y=180.0),
                _it("ho_shelf", "furn.shelves", "Bookshelf", -1.35, ft, -1.05),
                _it("ho_file", "furn.filing_cabinet", "Filing Cabinet", 1.25, ft, -1.0),
                _it("ho_lamp", "house.lamp", "Desk Floor Lamp", -1.4, ft, 0.9),
                _it("ho_plant", "nature.plant", "Office Plant", 1.35, ft, 0.9),
            ],
            ["home office", "desk", "workspace", "interior"],
        )
    )

    t.append(
        _tpl(
            "tpl.interior.studio_apartment",
            "Studio Apartment",
            "interior",
            "7m × 5m × 3m open-concept studio combining sleeping, living, work desk, and kitchenette zones inside one apartment shell.",
            {"width": 7.0, "length": 5.0, "height": 3.0},
            [
                *_room_enclosure("sa", 7.0, 5.0, 2.84, window_on_right=True),
                _it("sa_bed", "furn.bed", "Studio Bed", -2.2, ft, -1.1),
                _it("sa_ward", "furn.wardrobe", "Wardrobe", -2.6, ft, 1.35, rot_y=90.0),
                _it("sa_sofa", "furn.sofa", "Living Sofa", 0.5, ft, -1.3),
                _it("sa_coffee", "furn.coffee_table", "Coffee Table", 0.5, ft, -0.25),
                _it("sa_desk", "furn.desk", "Study Desk", 0.5, ft, 1.6, rot_y=180.0),
                _it("sa_chair", "furn.office_chair", "Study Chair", 0.5, ft, 0.8),
                _it("sa_fridge", "house.refrigerator", "Kitchenette Fridge", 2.7, ft, -1.75),
                _it("sa_sink", "furn.kitchen_sink", "Kitchenette Sink", 2.6, ft, -0.6, rot_y=-90.0),
            ],
            ["studio", "apartment", "multi-zone", "interior"],
        )
    )

    # ---------------- 3. CONSTRUCTION (5 templates) ----------------
    t.append(
        _tpl(
            "tpl.const.empty_room",
            "Empty Room",
            "construction",
            "Clean 5m × 4m × 3m parametric room shell with concrete floor slab, 4 walls, door opening, and window opening.",
            {"width": 5.0, "length": 4.0, "height": 3.0},
            _room_enclosure("er", 5.0, 4.0, 2.84, floor_mat=_mat_tint("mat.concrete", "Concrete Slab", "#94a3b8", 0.85), window_on_right=True),
            ["empty room", "shell", "walls", "construction", "5x4"],
        )
    )

    t.append(
        _tpl(
            "tpl.const.multi_room_floor",
            "Multi-Room Floor Layout",
            "construction",
            "8m × 6m × 3m architectural floor plan split into 3 zones using parametric interior partition walls and doors.",
            {"width": 8.0, "length": 6.0, "height": 3.0},
            [
                *_room_enclosure("mr", 8.0, 6.0, 2.84, floor_mat=_mat_tint("mat.concrete", "Subfloor", "#94a3b8", 0.85), window_on_right=True),
                _it("mr_pw1", "arch.interior_wall", "Center Partition Wall", 0.0, ft, -0.9, rot_y=90.0, params={"length": 3.8, "height": 2.84, "thickness": 0.14}),
                _it("mr_pw2", "arch.interior_wall", "Hallway Divider Wall", 1.8, ft, 0.9, params={"length": 4.0, "height": 2.84, "thickness": 0.14, "openings": [{"id": "op_int_d", "type": "door", "xOffset": -0.9, "sillHeight": 0.0, "width": 0.9, "height": 2.1, "openingDirection": "inward_right"}]}),
                _it("mr_door2", "arch.door", "Interior Room Door", 0.9, ft, 0.9, params={"width": 0.9, "height": 2.1, "frameThickness": 0.07, "doorThickness": 0.05}),
            ],
            ["multi-room", "floor plan", "partition", "construction"],
        )
    )

    t.append(
        _tpl(
            "tpl.const.small_workshop",
            "Small Workshop Construction",
            "construction",
            "6m × 5m × 3.2m framed workshop structure under construction with perimeter walls, scaffold tower, and site crates.",
            {"width": 6.0, "length": 5.0, "height": 3.2},
            [
                *_room_enclosure("sw", 6.0, 5.0, 3.0, floor_mat=_mat_tint("mat.concrete", "Workshop Concrete", "#64748b", 0.88), wall_mat=_mat_tint("mat.brick", "Brick Masonry", "#994533", 0.88)),
                _it("sw_scaff", "const.scaffold", "Work Scaffold", -1.4, ft, -1.0),
                _it("sw_crate1", "const.site_crate", "Material Crate A", 1.5, ft, -1.2),
                _it("sw_crate2", "const.site_crate", "Material Crate B", 1.5, ft, 0.2),
            ],
            ["workshop", "scaffold", "construction"],
        )
    )

    t.append(
        _tpl(
            "tpl.const.storage_room",
            "Storage Room",
            "construction",
            "4m × 3.5m × 2.9m utility & storage room fitted with heavy shelving racks, crates, and access door.",
            {"width": 4.0, "length": 3.5, "height": 2.9},
            [
                *_room_enclosure("sr", 4.0, 3.5, 2.74, floor_mat=_mat_tint("mat.concrete", "Concrete Floor", "#64748b", 0.86)),
                _it("sr_sh1", "furn.shelves", "Storage Shelving North", -0.8, ft, -1.1),
                _it("sr_sh2", "furn.shelves", "Storage Shelving East", 0.8, ft, -1.1),
                _it("sr_cr1", "const.site_crate", "Storage Crate", 1.1, ft, 0.4),
            ],
            ["storage", "utility", "shelving", "construction"],
        )
    )

    t.append(
        _tpl(
            "tpl.const.open_plan_layout",
            "Open-Plan Building Layout",
            "construction",
            "10m × 8m × 3.4m column-and-beam open-plan structural grid ready for commercial or residential interior fit-out.",
            {"width": 10.0, "length": 8.0, "height": 3.4},
            [
                *_room_enclosure("op", 10.0, 8.0, 3.2, floor_mat=_mat_tint("mat.concrete", "Structural Slab", "#94a3b8", 0.82), window_on_right=True),
                _it("op_c1", "arch.column", "Grid Column West", -2.2, ft, 0.0, params={"height": 3.2, "width": 0.4}),
                _it("op_c2", "arch.column", "Grid Column East", 2.2, ft, 0.0, params={"height": 3.2, "width": 0.4}),
                _it("op_b1", "arch.beam", "Center Span Beam", 0.0, ft + 2.85, 0.0, params={"length": 4.8, "width": 0.3, "height": 0.35}),
            ],
            ["open plan", "columns", "beams", "structural", "construction"],
        )
    )

    # ---------------- 4. OUTDOOR (4 templates) ----------------
    t.append(
        _tpl(
            "tpl.outdoor.residential_garden",
            "Residential Garden",
            "outdoor",
            "10m × 8m landscaped residential garden with lawn terrain, oak & ornamental trees, shrubs, boulders, fence, bench, and path lamp.",
            {"width": 10.0, "length": 8.0, "height": 4.8},
            [
                _it("rg_ground", "nature.landscape", "Garden Lawn Terrain", 0.0, 0.0, 0.0, material_overrides=_mat_tint("mat.grass", "Lush Grass", "#3f7d3a", 0.92)),
                _it("rg_oak", "nature.oak_tree", "Canopy Oak Tree", -2.8, 0.14, -2.0),
                _it("rg_tree", "nature.tree", "Garden Tree", 2.9, 0.14, -2.2),
                _it("rg_bush1", "nature.bush", "Hedge Bush West", -3.4, 0.14, 1.4),
                _it("rg_bush2", "nature.bush", "Hedge Bush East", 3.2, 0.14, 1.2),
                _it("rg_rock", "nature.rock", "Landscape Boulder", 2.0, 0.14, 0.4),
                _it("rg_bench", "furn.outdoor_bench", "Garden Bench", 0.0, 0.14, -0.6),
                _it("rg_fence", "arch.fence", "Perimeter Fence", 0.0, 0.14, -3.5),
                _it("rg_light", "outdoor.street_light", "Pathway Lamp Post", -1.8, 0.14, 2.2),
            ],
            ["garden", "landscape", "trees", "outdoor"],
        )
    )

    t.append(
        _tpl(
            "tpl.outdoor.backyard_patio",
            "Backyard Patio",
            "outdoor",
            "7m × 6m stone backyard patio deck enclosed with privacy fencing, outdoor bench, lounge chairs, table, and greenery.",
            {"width": 7.0, "length": 6.0, "height": 3.5},
            [
                _it("bp_deck", "arch.floor", "Stone Patio Deck", 0.0, 0.0, 0.0, params={"length": 7.0, "width": 6.0, "thickness": 0.14}, material_overrides=_mat_tint("mat.stone", "Patio Stone", "#8b8378", 0.85)),
                _it("bp_bench", "furn.outdoor_bench", "Patio Bench", -1.4, 0.14, -1.2),
                _it("bp_table", "furn.coffee_table", "Patio Table", 0.0, 0.14, 0.0),
                _it("bp_ch1", "furn.chair", "Patio Chair A", 1.3, 0.14, -0.3, rot_y=-90.0),
                _it("bp_ch2", "furn.chair", "Patio Chair B", 1.3, 0.14, 0.6, rot_y=-90.0),
                _it("bp_fence", "arch.fence", "Backyard Fence", 0.0, 0.14, -2.7),
                _it("bp_plant", "nature.plant", "Patio Planter", -2.5, 0.14, 1.9),
                _it("bp_bush", "nature.bush", "Corner Shrub", 2.4, 0.14, -1.9),
            ],
            ["patio", "backyard", "deck", "outdoor"],
        )
    )

    t.append(
        _tpl(
            "tpl.outdoor.parking_area",
            "Parking Area",
            "outdoor",
            "10m × 8m paved asphalt parking bay with safety wheel barriers, street lights, parked car, and SUV.",
            {"width": 10.0, "length": 8.0, "height": 4.2},
            [
                _it("pa_lot", "arch.floor", "Asphalt Lot Surface", 0.0, 0.0, 0.0, params={"length": 10.0, "width": 8.0, "thickness": 0.14}, material_overrides=_mat_tint("mat.asphalt", "Road Asphalt", "#2e3238", 0.92)),
                _it("pa_bar1", "const.barrier", "Parking Barrier North", -2.2, 0.14, -2.8),
                _it("pa_bar2", "const.barrier", "Parking Barrier South", 2.2, 0.14, -2.8),
                _it("pa_car", "veh.car", "Parked Car", -2.2, 0.14, 0.0),
                _it("pa_suv", "veh.suv", "Parked SUV", 2.2, 0.14, 0.1),
                _it("pa_light1", "outdoor.street_light", "Lot Light West", -4.2, 0.14, -2.6),
                _it("pa_light2", "outdoor.street_light", "Lot Light East", 4.2, 0.14, 2.6, rot_y=180.0),
            ],
            ["parking", "asphalt", "vehicles", "outdoor"],
        )
    )

    t.append(
        _tpl(
            "tpl.outdoor.outdoor_seating",
            "Small Outdoor Seating Area",
            "outdoor",
            "6m × 5m park-style outdoor seating plaza with perimeter railing, facing benches, coffee table, shade tree, and shrubs.",
            {"width": 6.0, "length": 5.0, "height": 3.5},
            [
                _it("os_pad", "arch.floor", "Plaza Stone Pad", 0.0, 0.0, 0.0, params={"length": 6.0, "width": 5.0, "thickness": 0.14}, material_overrides=_mat_tint("mat.stone", "Plaza Stone", "#9ca3af", 0.82)),
                _it("os_b1", "furn.outdoor_bench", "Bench West", -1.4, 0.14, 0.0, rot_y=90.0),
                _it("os_b2", "furn.outdoor_bench", "Bench East", 1.4, 0.14, 0.0, rot_y=-90.0),
                _it("os_tbl", "furn.coffee_table", "Center Table", 0.0, 0.14, 0.0),
                _it("os_rail", "arch.railing", "Safety Balustrade", 0.0, 0.14, -2.2),
                _it("os_tree", "nature.tree", "Shade Tree", -2.1, 0.14, -1.7),
                _it("os_bush", "nature.bush", "Ornamental Bush", 2.1, 0.14, 1.7),
            ],
            ["seating", "plaza", "bench", "outdoor"],
        )
    )

    # ---------------- 5. MECHANICAL & INDUSTRIAL (3 templates) ----------------
    t.append(
        _tpl(
            "tpl.mech.workshop_layout",
            "Basic Workshop Layout",
            "mechanical",
            "7m × 6m × 3.4m industrial mechanical shop floor with gantry frame, machinery unit, drive motor, tool cabinets, and safety barriers.",
            {"width": 7.0, "length": 6.0, "height": 3.4},
            [
                _it("mw_floor", "arch.floor", "Shop Concrete Floor", 0.0, 0.0, 0.0, params={"length": 7.0, "width": 6.0, "thickness": 0.16}, material_overrides=_mat_tint("mat.concrete", "Shop Concrete", "#64748b", 0.85)),
                _it("mw_frame", "mach.industrial_frame", "Gantry Frame", -1.4, 0.16, -1.0),
                _it("mw_unit", "mach.industrial_unit", "Primary Machine Unit", 1.5, 0.16, -1.0),
                _it("mw_motor", "mach.motor", "Electric Drive Motor", 0.2, 0.16, 1.2),
                _it("mw_cab", "furn.cabinet", "Tool Cabinet", -2.2, 0.16, 1.6),
                _it("mw_crate", "const.site_crate", "Parts Crate", 2.2, 0.16, 1.5),
                _it("mw_bar", "const.barrier", "Safety Barrier", 0.0, 0.16, 2.3),
            ],
            ["workshop", "mechanical", "industrial", "machinery"],
        )
    )

    t.append(
        _tpl(
            "tpl.mech.workbench_area",
            "Industrial Workbench Area",
            "mechanical",
            "5m × 4m × 2.8m engineering assembly bench cell with workbench table, motor & gear assemblies, tool shelving, filing cabinet, and task lamp.",
            {"width": 5.0, "length": 4.0, "height": 2.8},
            [
                _it("wb_floor", "arch.floor", "Work Cell Floor", 0.0, 0.0, 0.0, params={"length": 5.0, "width": 4.0, "thickness": 0.16}, material_overrides=_mat_tint("mat.concrete", "Epoxy Slab", "#475569", 0.65)),
                _it("wb_desk", "furn.desk", "Heavy Workbench", 0.0, 0.16, -0.7),
                _it("wb_motor", "mach.motor", "Test Bench Motor", -0.35, 0.91, -0.7),
                _it("wb_gear", "mach.gear", "Spur Gear Assembly", 0.4, 0.91, -0.7),
                _it("wb_chair", "furn.office_chair", "Technician Stool", 0.0, 0.16, 0.45, rot_y=180.0),
                _it("wb_shelf", "furn.shelves", "Parts Rack", -1.65, 0.16, -0.9),
                _it("wb_file", "furn.filing_cabinet", "Drawer Cabinet", 1.55, 0.16, -0.8),
                _it("wb_lamp", "house.lamp", "Work Light", 1.6, 0.16, 0.8),
            ],
            ["workbench", "engineering", "mechanical", "parts"],
        )
    )

    t.append(
        _tpl(
            "tpl.mech.machine_assembly",
            "Machine Assembly Workspace",
            "mechanical",
            "8m × 6m × 3.8m multi-station mechanical assembly bay with dual gantry frames, motors, gears, piping manifold, industrial fan, and crates.",
            {"width": 8.0, "length": 6.0, "height": 3.8},
            [
                _it("ma_floor", "arch.floor", "Assembly Bay Slab", 0.0, 0.0, 0.0, params={"length": 8.0, "width": 6.0, "thickness": 0.16}, material_overrides=_mat_tint("mat.concrete", "Industrial Floor", "#64748b", 0.85)),
                _it("ma_f1", "mach.industrial_frame", "Assembly Frame A", -2.0, 0.16, -0.8),
                _it("ma_f2", "mach.industrial_frame", "Assembly Frame B", 2.0, 0.16, -0.8),
                _it("ma_unit", "mach.industrial_unit", "Control Enclosure", 0.0, 0.16, -1.6),
                _it("ma_m1", "mach.motor", "Drive Motor 1", -2.0, 0.16, 1.3),
                _it("ma_g1", "mach.gear", "Reduction Gear", -0.9, 0.16, 1.3),
                _it("ma_pipe", "mach.pipe", "Cooling Pipe Manifold", 0.5, 0.16, 1.2),
                _it("ma_fan", "mach.industrial_fan", "Exhaust Blower Fan", 2.2, 0.16, 1.3),
                _it("ma_crate", "const.site_crate", "Shipping Crate", 3.1, 0.16, 2.0),
            ],
            ["assembly", "mechanical", "pipes", "gears", "industrial"],
        )
    )

    return t


BUILTIN_TEMPLATES: list[dict[str, Any]] = _build_builtin_templates()


def ensure_templates_seeded(db: Session) -> None:
    """Idempotently seed all 26 built-in 3D templates into ``scene_templates``."""
    existing = {
        row.slug: row
        for row in db.scalars(
            select(SceneTemplateModel).where(SceneTemplateModel.source_kind == "built_in")
        ).all()
        if row.slug
    }

    changed = False
    for spec in BUILTIN_TEMPLATES:
        slug = spec["slug"]
        if slug not in existing:
            db.add(
                SceneTemplateModel(
                    slug=slug,
                    name=spec["name"],
                    description=spec["description"],
                    category=spec["category"],
                    source_kind="built_in",
                    owner_id=None,
                    is_public=True,
                    unit_system="meter",
                    coordinate_convention={"upAxis": "Y", "handedness": "right", "linearUnit": "meter"},
                    dimensions=spec["dimensions"],
                    items=spec["items"],
                    included_objects=spec["includedObjects"],
                    estimated_complexity=spec["estimatedComplexity"],
                    tags=spec["tags"],
                    use_count=0,
                    metadata_json={"schemaVersion": "1.0"},
                )
            )
            changed = True
    if changed:
        db.commit()


def render_template_svg(
    *,
    name: str,
    category: str,
    dimensions: dict[str, float],
    items: list[dict[str, Any]],
) -> str:
    """Generate a clean blueprint / top-down 2.5D schematic SVG preview from template objects."""
    palette = {
        "architecture": ("#091322", "#38bdf8", "#1e3a5f"),
        "interior": ("#101322", "#a78bfa", "#312e81"),
        "construction": ("#14120c", "#f59e0b", "#451a03"),
        "outdoor": ("#0a1a12", "#4ade80", "#14532d"),
        "mechanical": ("#111827", "#22d3ee", "#164e63"),
    }.get(category, ("#0b1120", "#38bdf8", "#1e293b"))
    bg, accent, grid_col = palette

    w_dim = max(2.0, float(dimensions.get("width") or 6.0))
    l_dim = max(2.0, float(dimensions.get("length") or 5.0))
    h_dim = max(1.0, float(dimensions.get("height") or 3.0))

    scale = min(220.0 / w_dim, 140.0 / l_dim)
    cx, cy = 160.0, 102.0

    shapes: list[str] = []
    # Floor boundary footprint
    fw = w_dim * scale
    fl = l_dim * scale
    shapes.append(
        f'<rect x="{cx - fw / 2:.1f}" y="{cy - fl / 2:.1f}" width="{fw:.1f}" height="{fl:.1f}" '
        f'fill="{grid_col}" fill-opacity="0.32" stroke="{accent}" stroke-width="1.4" stroke-dasharray="4 2" />'
    )

    for idx, item in enumerate(items[:40]):
        if item.get("nodeType") == "group":
            continue
        pos = item.get("position") or {}
        px = float(pos.get("x") or 0.0)
        pz = float(pos.get("z") or 0.0)
        slug = str(item.get("assetSlug") or "")
        cfg = item.get("parametricConfig") or {}

        sx = cx + px * scale
        sy = cy + pz * scale
        if "floor" in slug or "landscape" in slug:
            continue
        if "wall" in slug:
            wlen = float(cfg.get("length") or 3.0) * scale
            wth = max(3.0, float(cfg.get("thickness") or 0.18) * scale)
            rot = float((item.get("rotationDeg") or {}).get("y") or 0.0)
            shapes.append(
                f'<rect x="{sx - wlen / 2:.1f}" y="{sy - wth / 2:.1f}" width="{wlen:.1f}" height="{wth:.1f}" '
                f'transform="rotate({rot:.1f} {sx:.1f} {sy:.1f})" fill="#e2e8f0" fill-opacity="0.88" />'
            )
        elif "door" in slug or "window" in slug:
            dw = max(8.0, float(cfg.get("width") or 1.1) * scale)
            rot = float((item.get("rotationDeg") or {}).get("y") or 0.0)
            col = "#38bdf8" if "window" in slug else "#fbbf24"
            shapes.append(
                f'<rect x="{sx - dw / 2:.1f}" y="{sy - 2.5:.1f}" width="{dw:.1f}" height="5" '
                f'transform="rotate({rot:.1f} {sx:.1f} {sy:.1f})" fill="{col}" />'
            )
        elif "tree" in slug or "bush" in slug or "plant" in slug:
            r = 12.0 if "tree" in slug else 6.0
            shapes.append(
                f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="{r:.1f}" fill="#4ade80" fill-opacity="0.55" stroke="#86efac" stroke-width="1" />'
            )
        else:
            bw = 14.0 if ("sofa" in slug or "bed" in slug or "car" in slug or "suv" in slug or "frame" in slug) else 9.0
            bh = 10.0 if ("bed" in slug or "car" in slug or "suv" in slug) else 8.0
            shapes.append(
                f'<rect x="{sx - bw / 2:.1f}" y="{sy - bh / 2:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="1.5" '
                f'fill="{accent}" fill-opacity="0.58" stroke="#f8fafc" stroke-width="0.8" />'
            )

    dim_label = f"{w_dim:.1f}m × {l_dim:.1f}m × {h_dim:.1f}m"
    safe_title = name.replace("&", "&amp;").replace("<", "&lt;")[:34]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 200" width="320" height="200">'
        f'<rect width="320" height="200" fill="{bg}" />'
        f'<path d="M0 40H320 M0 80H320 M0 120H320 M0 160H320 M64 0V200 M128 0V200 M192 0V200 M256 0V200" '
        f'stroke="{grid_col}" stroke-width="0.6" stroke-opacity="0.45" />'
        f'{"".join(shapes)}'
        f'<rect x="0" y="172" width="320" height="28" fill="#020617" fill-opacity="0.82" />'
        f'<text x="10" y="190" fill="#f8fafc" font-family="monospace" font-size="10.5" font-weight="bold">{safe_title}</text>'
        f'<text x="310" y="190" text-anchor="end" fill="{accent}" font-family="monospace" font-size="9.5">{dim_label}</text>'
        f"</svg>"
    )
