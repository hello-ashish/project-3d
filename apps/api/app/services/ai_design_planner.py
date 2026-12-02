from __future__ import annotations

import copy
import re
from typing import Any

from app.services.material_library import MATERIAL_LIBRARY

_CATALOG_SYNONYMS: dict[str, list[str]] = {
    "couch": ["sofa", "furn.sofa"],
    "sofa": ["furn.sofa", "sofa"],
    "sectional": ["furn.sofa", "sofa"],
    "armchair": ["furn.armchair", "armchair"],
    "chair": ["furn.office_chair", "furn.dining_chair", "furn.chair"],
    "dining chair": ["furn.dining_chair"],
    "office chair": ["furn.office_chair"],
    "coffee table": ["furn.coffee_table"],
    "dining table": ["furn.table"],
    "table": ["furn.table", "furn.coffee_table"],
    "desk": ["furn.desk"],
    "bed": ["furn.bed", "furn.single_bed"],
    "single bed": ["furn.single_bed"],
    "double bed": ["furn.bed"],
    "wardrobe": ["furn.wardrobe"],
    "closet": ["furn.wardrobe"],
    "bookshelf": ["furn.shelves", "shelves"],
    "shelf": ["furn.shelves"],
    "shelves": ["furn.shelves"],
    "cabinet": ["furn.cabinet", "furn.kitchen_cabinet"],
    "tv cabinet": ["furn.tv_cabinet"],
    "tv": ["house.television"],
    "television": ["house.television"],
    "fridge": ["house.refrigerator"],
    "refrigerator": ["house.refrigerator"],
    "oven": ["house.oven"],
    "stove": ["house.stove"],
    "sink": ["furn.kitchen_sink", "house.washbasin"],
    "bathtub": ["house.bathtub"],
    "shower": ["house.shower"],
    "toilet": ["house.toilet"],
    "lamp": ["house.lamp"],
    "rug": ["furn.rug"],
    "carpet": ["furn.rug"],
    "plant": ["nature.plant"],
    "tree": ["nature.tree", "nature.oak_tree"],
    "oak tree": ["nature.oak_tree"],
    "bush": ["nature.bush"],
    "bench": ["furn.outdoor_bench"],
    "car": ["veh.car"],
    "suv": ["veh.suv"],
    "truck": ["veh.pickup_truck"],
    "motorcycle": ["veh.motorcycle"],
    "bicycle": ["veh.bicycle"],
    "staircase": ["arch.stairs"],
    "stairs": ["arch.stairs"],
    "wall": ["arch.wall", "arch.interior_wall"],
    "door": ["arch.door", "arch.sliding_door"],
    "window": ["arch.window", "arch.arched_window"],
    "roof": ["arch.roof"],
    "floor slab": ["arch.floor"],
    "column": ["arch.column"],
    "pillar": ["arch.column"],
    "beam": ["arch.beam"],
    "railing": ["arch.railing"],
    "fence": ["arch.fence"],
    "motor": ["mach.motor"],
    "gear": ["mach.gear"],
    "pipe": ["mach.pipe"],
    "crate": ["const.site_crate"],
    "scaffold": ["const.scaffold"],
}

_MATERIAL_KEYWORDS: list[tuple[str, str]] = [
    ("stainless steel", "mat.stainless_steel"),
    ("brushed aluminum", "mat.brushed_aluminum"),
    ("aluminum", "mat.brushed_aluminum"),
    ("steel", "mat.stainless_steel"),
    ("iron", "mat.iron"),
    ("copper", "mat.copper"),
    ("gold", "mat.gold"),
    ("light oak", "mat.light_oak"),
    ("dark oak", "mat.dark_oak"),
    ("oak", "mat.light_oak"),
    ("walnut", "mat.walnut"),
    ("pine", "mat.pine"),
    ("wood", "mat.light_oak"),
    ("timber", "mat.light_oak"),
    ("frosted glass", "mat.frosted_glass"),
    ("tinted glass", "mat.tinted_glass"),
    ("glass", "mat.clear_glass"),
    ("concrete", "mat.concrete"),
    ("plaster", "mat.plaster"),
    ("brick", "mat.brick"),
    ("stone", "mat.stone"),
    ("marble", "mat.marble"),
    ("ceramic", "mat.ceramic"),
    ("asphalt", "mat.asphalt"),
    ("leather", "mat.leather"),
    ("velvet", "mat.velvet"),
    ("cotton", "mat.cotton"),
    ("upholstery", "mat.upholstery"),
    ("fabric", "mat.upholstery"),
    ("grass", "mat.grass"),
    ("sand", "mat.sand"),
    ("rock", "mat.rock"),
    ("white", "mat.color_white"),
    ("black", "mat.color_charcoal"),
    ("charcoal", "mat.color_charcoal"),
    ("cyan", "mat.color_cyan"),
    ("terracotta", "mat.color_terracotta"),
    ("sage", "mat.color_sage"),
]


def _mat_by_id(mid: str) -> dict[str, Any] | None:
    for m in MATERIAL_LIBRARY:
        if m["id"] == mid:
            return m
    return None


def _detect_material_id(text_lower: str) -> str | None:
    for kw, mid in _MATERIAL_KEYWORDS:
        if re.search(rf"\b{re.escape(kw)}\b", text_lower):
            return mid
    return None


def retrieve_catalog_assets(
    query: str,
    catalog_assets: list[dict[str, Any]],
    *,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Rank real AssetDefinition catalog entries matching a natural-language phrase."""
    q_lower = query.lower().strip()
    tokens = [t for t in re.findall(r"[a-z0-9]+", q_lower) if t not in {"a", "an", "the", "add", "create", "place", "put", "insert", "modern", "simple", "new", "one", "some"}]
    preferred_slugs: list[str] = []
    for phrase, slugs in _CATALOG_SYNONYMS.items():
        if re.search(rf"\b{re.escape(phrase)}\b", q_lower):
            preferred_slugs.extend(slugs)

    scored: list[tuple[float, dict[str, Any]]] = []
    for item in catalog_assets:
        slug = str(item.get("slug") or "")
        name = str(item.get("name") or "").lower()
        cat = str(item.get("category") or "").lower()
        tags = [str(t).lower() for t in (item.get("tags") or [])]
        score = 0.0
        if slug in preferred_slugs:
            score += 12.0 - preferred_slugs.index(slug) * 0.5
        if q_lower == name or q_lower == slug:
            score += 15.0
        for tok in tokens:
            if tok in name:
                score += 4.0
            if tok in slug:
                score += 3.5
            if any(tok in t for t in tags):
                score += 2.0
            if tok in cat:
                score += 1.0
        if score > 0:
            scored.append((score, item))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [pair[1] for pair in scored[:limit]]


def _extract_dimensions_w_l_h(prompt_lower: str) -> tuple[float | None, float | None, float | None]:
    """Extract room/object dimensions like '5m x 4m', '5 metres by 4 metres with 3-metre-high', 'size(3x4)'."""
    w: float | None = None
    l: float | None = None
    h: float | None = None

    m_pair = re.search(
        r"(\d+(?:\.\d+)?)\s*(?:m|meter|meters|metre|metres)?\s*(?:x|×|by)\s*(\d+(?:\.\d+)?)\s*(?:m|meter|meters|metre|metres)?(?:\s*(?:x|×|by)\s*(\d+(?:\.\d+)?))?",
        prompt_lower,
    )
    if m_pair:
        w = float(m_pair.group(1))
        l = float(m_pair.group(2))
        if m_pair.group(3):
            h = float(m_pair.group(3))

    m_h = re.search(
        r"(?:height(?:\s+(?:of|to|=))?|high|tall)\s*(?:-|\s)*(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*(?:-|\s)*(?:m|meter|meters|metre|metres)?\s*(?:-|\s)*(?:high|tall)\b",
        prompt_lower,
    )
    if m_h:
        h = float(m_h.group(1) or m_h.group(2))

    m_w = re.search(r"(?:width|wide)\s*(?:of|to|=)?\s*(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*(?:m|meter|meters|metre|metres)?\s*wide", prompt_lower)
    if m_w and w is None:
        w = float(m_w.group(1) or m_w.group(2))

    m_l = re.search(r"(?:length|long|deep|depth)\s*(?:of|to|=)?\s*(\d+(?:\.\d+)?)", prompt_lower)
    if m_l and l is None:
        l = float(m_l.group(1))

    return w, l, h


def _find_free_floor_spot(nodes: list[dict[str, Any]], width: float = 1.2, depth: float = 1.2) -> tuple[float, float]:
    """Pick an uncluttered spot near origin or inside an existing floor slab."""
    occupied: list[tuple[float, float, float, float]] = []
    floor_node: dict[str, Any] | None = None
    for n in nodes:
        if n.get("nodeType") != "mesh" or not n.get("visible", True):
            continue
        slug = str(n.get("librarySlug") or "")
        nm = str(n.get("name") or "").lower()
        wb = n.get("worldBounds")
        if not wb:
            continue
        mn, mx = wb.get("min") or {}, wb.get("max") or {}
        if "floor" in slug or "floor" in nm:
            floor_node = n
            continue
        occupied.append((float(mn.get("x", 0)), float(mx.get("x", 0)), float(mn.get("z", 0)), float(mx.get("z", 0))))

    candidates = [(0.0, 0.0), (1.6, 0.0), (-1.6, 0.0), (0.0, 1.6), (0.0, -1.6), (2.4, 1.6), (-2.4, -1.6)]
    if floor_node and floor_node.get("center"):
        fc = floor_node["center"]
        cx, cz = float(fc[0]), float(fc[2])
        candidates = [(cx + dx, cz + dz) for dx, dz in [(0.0, 0.0), (1.1, 0.0), (-1.1, 0.0), (0.0, 1.0), (0.0, -1.0)]]

    for cx, cz in candidates:
        x0, x1 = cx - width * 0.5, cx + width * 0.5
        z0, z1 = cz - depth * 0.5, cz + depth * 0.5
        if not any(x0 < ox1 and x1 > ox0 and z0 < oz1 and z1 > oz0 for ox0, ox1, oz0, oz1 in occupied):
            return round(cx, 3), round(cz, 3)

    max_x = max((ox1 for _, ox1, _, _ in occupied), default=0.0)
    return round(max_x + width * 0.5 + 0.8, 3), 0.0


def _match_scene_nodes_by_term(nodes: list[dict[str, Any]], term: str) -> list[dict[str, Any]]:
    t = term.lower().strip()
    matches: list[tuple[int, dict[str, Any]]] = []
    for n in nodes:
        nm = str(n.get("name") or "").lower()
        slug = str(n.get("librarySlug") or "").lower()
        clss = [str(c).lower() for c in (n.get("classifications") or [])]
        score = 0
        if t in nm:
            score += 5
        if t in slug:
            score += 4
        if t in clss:
            score += 3
        if score > 0:
            matches.append((score, n))
    matches.sort(key=lambda p: p[0], reverse=True)
    return [p[1] for p in matches]


def plan_phase7_design_request(
    *,
    prompt: str,
    scene_context: dict[str, Any],
    clarify_node_ids: list[str] | None = None,
) -> dict[str, Any] | None:
    """Structured Phase 7 planner handling catalog retrieval, rooms, openings, arrangement, and selected edits.

    Returns a dict matching ``AIInterpretResult`` fields when Phase 7 planner handles the prompt cleanly,
    or ``None`` to let the legacy point-cloud / exterior building interpreter handle specialized prompts.
    """
    text = prompt.strip()
    p_low = text.lower()
    nodes = list(scene_context.get("nodes") or [])
    catalog = list(scene_context.get("catalogAssets") or [])
    selected_ids = list(clarify_node_ids or scene_context.get("selectedNodeIds") or [])
    selected_nodes = [n for n in nodes if str(n.get("id")) in selected_ids]

    # 1. Remove / Delete Selected Mesh Object (let legacy handler process point-cloud "segment" deletion)
    if (
        re.search(r"\b(remove|delete)\b", p_low)
        and ("selected" in p_low or selected_nodes)
        and "point" not in p_low
        and "segment" not in p_low
    ):
        targets = [t for t in selected_nodes if t.get("nodeType") != "point_cloud"]
        if not targets and not selected_nodes:
            return {
                "status": "needs_clarification",
                "interpretation": "No object is currently selected. Select the object you want to delete.",
                "candidates": [
                    {"nodeId": n["id"], "name": n["name"], "nodeType": n["nodeType"], "score": 0.7, "reason": "Available scene object"}
                    for n in nodes[:5]
                ],
                "operations": [],
            }
        if targets:
            return {
                "status": "proposed",
                "interpretation": f"Delete selected object(s): {', '.join(t['name'] for t in targets)}.",
                "candidates": [],
                "operations": [
                    {
                        "operationId": f"op_del_{idx}",
                        "operationType": "delete_object",
                        "targetNodeIds": [str(t["id"])],
                        "targetNames": [t["name"]],
                        "parameters": {},
                        "validationRequirements": ["target_exists", "not_locked"],
                        "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Delete '{t['name']}'"},
                    }
                    for idx, t in enumerate(targets)
                ],
            }

    # 2. Arrange selected objects symmetrically / align
    if any(w in p_low for w in ("symmetrical", "symmetrically", "symmetry", "align ", "distribute ")):
        targets = selected_nodes if len(selected_nodes) >= 2 else [n for n in nodes if n.get("nodeType") == "mesh"]
        if len(targets) < 2:
            return {
                "status": "needs_clarification",
                "interpretation": "Select at least two objects to arrange symmetrically or align.",
                "candidates": [],
                "operations": [],
            }
        mode = "symmetric_x" if ("symmetr" in p_low) else ("distribute_x" if "distribute" in p_low else "center_z")
        return {
            "status": "proposed",
            "interpretation": f"Arrange {len(targets)} objects using '{mode}' alignment.",
            "candidates": [],
            "operations": [
                {
                    "operationId": "op_align_1",
                    "operationType": "align_objects",
                    "targetNodeIds": [str(t["id"]) for t in targets],
                    "targetNames": [t["name"] for t in targets],
                    "parameters": {"mode": mode},
                    "validationRequirements": ["target_exists"],
                    "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Arrange {len(targets)} objects ({mode})"},
                }
            ],
        }

    # 3. Material change command ("change roof material", "apply brick material", "paint wall walnut")
    detected_mat = _detect_material_id(p_low)
    has_resize_word = any(w in p_low for w in ("larger", "smaller", "bigger", "wider", "taller", "shorter", "height", "width", "length", "thick", "resize", "scale"))
    explicit_mat_intent = (
        any(w in p_low for w in ("material", "texture", "finish", "paint", "recolor"))
        or bool(re.search(r"\bto\s+(?:" + "|".join(re.escape(k) for k, _ in _MATERIAL_KEYWORDS) + r")\b", p_low))
    )
    if detected_mat and explicit_mat_intent and not has_resize_word and not any(w in p_low for w in ("create ", "add ", "build ", "room", "4 walls")):
        targets = list(selected_nodes)
        if not targets:
            for term in ("roof", "wall", "floor", "sofa", "table", "door", "window", "chair", "cabinet"):
                if term in p_low:
                    targets = _match_scene_nodes_by_term(nodes, term)
                    break
        if len(targets) > 1 and not selected_nodes and any(w in p_low for w in ("its", "the wall", "a wall")):
            return {
                "status": "needs_clarification",
                "interpretation": f"Multiple matching objects found ({len(targets)}). Select which object(s) should receive '{detected_mat}'.",
                "candidates": [
                    {"nodeId": str(n["id"]), "name": n["name"], "nodeType": n["nodeType"], "score": 0.9, "reason": "Matching object in scene"}
                    for n in targets[:5]
                ],
                "operations": [],
            }
        if targets:
            mat_info = _mat_by_id(detected_mat)
            mat_label = mat_info["name"] if mat_info else detected_mat
            return {
                "status": "proposed",
                "interpretation": f"Apply '{mat_label}' PBR material to {', '.join(t['name'] for t in targets)}.",
                "candidates": [],
                "operations": [
                    {
                        "operationId": "op_mat_1",
                        "operationType": "apply_material",
                        "targetNodeIds": [str(t["id"]) for t in targets],
                        "targetNames": [t["name"] for t in targets],
                        "parameters": {"materialId": detected_mat, "slotName": "all"},
                        "validationRequirements": ["target_exists", "material_exists"],
                        "previewRequirement": {
                            "required": True,
                            "previewKind": "material_diff",
                            "summary": f"Apply {mat_label} to {', '.join(t['name'] for t in targets)}",
                        },
                    }
                ],
            }

    # 4. Selected or Named Parametric / Dimension Edit ("increase its height to 3.5 metres", "make the table wider")
    if any(w in p_low for w in ("height", "wider", "width", "taller", "shorter", "length", "longer", "thicker", "thickness", "resize")):
        targets = list(selected_nodes)
        if not targets:
            for term in ("wall", "table", "sofa", "desk", "door", "window", "floor", "roof", "cabinet", "shelf"):
                if term in p_low:
                    targets = _match_scene_nodes_by_term(nodes, term)
                    break
        if not targets and nodes:
            return {
                "status": "needs_clarification",
                "interpretation": "Please clarify which object's dimensions you want to modify.",
                "candidates": [
                    {"nodeId": str(n["id"]), "name": n["name"], "nodeType": n["nodeType"], "score": 0.85, "reason": "Scene object"}
                    for n in nodes[:5]
                ],
                "operations": [],
            }
        if len(targets) > 1 and not selected_nodes and any(w in p_low for w in ("its ", "this ", "the wall", "a wall")):
            return {
                "status": "needs_clarification",
                "interpretation": "Multiple matching objects exist in the scene. Clarify which one to resize.",
                "candidates": [
                    {"nodeId": str(n["id"]), "name": n["name"], "nodeType": n["nodeType"], "score": 0.9, "reason": "Ambiguous match"}
                    for n in targets[:5]
                ],
                "operations": [],
            }
        if targets:
            t0 = targets[0]
            cfg = dict(t0.get("parametricConfig") or {})
            dims = t0.get("dimensions") or {}
            m_num = re.search(r"(\d+(?:\.\d+)?)\s*(?:m|meter|meters|metre|metres)?", p_low)
            explicit_num = float(m_num.group(1)) if m_num else None

            slug = str(t0.get("librarySlug") or "")
            if cfg and slug:
                patch: dict[str, Any] = {}
                if "height" in p_low or "tall" in p_low or "short" in p_low:
                    cur_h = float(cfg.get("height", dims.get("height", 2.8)))
                    patch["height"] = round(explicit_num if explicit_num else (cur_h + 0.6 if "increase" in p_low or "taller" in p_low else max(0.5, cur_h - 0.5)), 3)
                if "wider" in p_low or "width" in p_low or "longer" in p_low or "length" in p_low:
                    key = "length" if "length" in cfg else "width"
                    cur_w = float(cfg.get(key, dims.get("width", 1.8)))
                    patch[key] = round(explicit_num if explicit_num else (cur_w * 1.25), 3)
                if "thick" in p_low and "thickness" in cfg:
                    cur_th = float(cfg.get("thickness", 0.18))
                    patch["thickness"] = round(explicit_num if explicit_num else cur_th * 1.35, 3)
                if patch:
                    return {
                        "status": "proposed",
                        "interpretation": f"Update parametric dimensions on '{t0['name']}': {patch}.",
                        "candidates": [],
                        "operations": [
                            {
                                "operationId": "op_param_1",
                                "operationType": "update_parameters",
                                "targetNodeIds": [str(t0["id"])],
                                "targetNames": [t0["name"]],
                                "parameters": {"parametricConfig": patch},
                                "validationRequirements": ["target_exists", "positive_dimensions"],
                                "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Resize '{t0['name']}' ({patch})"},
                            }
                        ],
                    }

            # Fallback to transform scale if non-parametric GLB
            cur_xf = t0.get("transform") or {}
            cur_s = dict(cur_xf.get("scale") or {"x": 1.0, "y": 1.0, "z": 1.0})
            cur_t = dict(cur_xf.get("translation") or {"x": 0.0, "y": 0.0, "z": 0.0})
            cur_r = dict(cur_xf.get("rotation") or {"x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0})
            if "height" in p_low or "tall" in p_low:
                cur_h = max(0.2, float(dims.get("height", 1.0)))
                factor = (explicit_num / cur_h) if explicit_num else 1.25
                cur_s["y"] = round(float(cur_s["y"]) * factor, 4)
            else:
                cur_w = max(0.2, float(dims.get("width", 1.0)))
                factor = (explicit_num / cur_w) if explicit_num else 1.3
                cur_s["x"] = round(float(cur_s["x"]) * factor, 4)
            return {
                "status": "proposed",
                "interpretation": f"Scale '{t0['name']}' dimensions cleanly.",
                "candidates": [],
                "operations": [
                    {
                        "operationId": "op_xf_scale",
                        "operationType": "transform_object",
                        "targetNodeIds": [str(t0["id"])],
                        "targetNames": [t0["name"]],
                        "parameters": {"transform": {"translation": cur_t, "rotation": cur_r, "scale": cur_s}},
                        "validationRequirements": ["target_exists"],
                        "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Resize '{t0['name']}'"},
                    }
                ],
            }

    # 5. Contextual Furniture Arrangement ("put the sofa against the left wall and the coffee table in front of it", "move the chair closer to the desk")
    if "against" in p_low and "wall" in p_low and "sofa" in p_low:
        sofas = _match_scene_nodes_by_term(nodes, "sofa")
        tables = _match_scene_nodes_by_term(nodes, "coffee table") or _match_scene_nodes_by_term(nodes, "table")
        walls = _match_scene_nodes_by_term(nodes, "wall")
        if not sofas or not walls:
            return {
                "status": "needs_clarification",
                "interpretation": "Scene requires both a sofa and at least one wall before arranging the sofa against the wall.",
                "candidates": [],
                "operations": [],
            }
        # Find left-most wall (minimum center.x)
        left_wall = min(walls, key=lambda w: float((w.get("center") or [0, 0, 0])[0]))
        sofa = sofas[0]
        wall_tr = ((left_wall.get("transform") or {}).get("translation") or {})
        wall_th = float((left_wall.get("parametricConfig") or {}).get("thickness") or 0.18)
        w_max_x = float(wall_tr.get("x", -2.41)) + wall_th * 0.5
        w_center_z = float(wall_tr.get("z", 0.0))
        sofa_dims = sofa.get("dimensions") or {"width": 2.1, "height": 0.82, "depth": 0.92}
        sofa_depth = float(sofa_dims.get("depth") or 0.92)
        sofa_y = float(((sofa.get("transform") or {}).get("translation") or {}).get("y", 0.56))

        sofa_x = round(w_max_x + sofa_depth * 0.5 + 0.08, 3)
        sofa_z = round(w_center_z, 3)
        # Rotate sofa +90 deg Y so its front (+Z local) faces +X (into room)
        ops: list[dict[str, Any]] = [
            {
                "operationId": "op_arr_sofa",
                "operationType": "transform_object",
                "targetNodeIds": [str(sofa["id"])],
                "targetNames": [sofa["name"]],
                "parameters": {
                    "transform": {
                        "translation": {"x": sofa_x, "y": sofa_y, "z": sofa_z},
                        "rotation": {"x": 0.0, "y": 0.707107, "z": 0.0, "w": 0.707107},
                        "scale": (sofa.get("transform") or {}).get("scale") or {"x": 1.0, "y": 1.0, "z": 1.0},
                    }
                },
                "validationRequirements": ["target_exists"],
                "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Place '{sofa['name']}' flush against '{left_wall['name']}'"},
            }
        ]
        if tables and ("table" in p_low):
            tbl = tables[0]
            tbl_dims = tbl.get("dimensions") or {"width": 1.2, "height": 0.44, "depth": 0.68}
            tbl_depth = float(tbl_dims.get("depth") or 0.68)
            tbl_y = float(((tbl.get("transform") or {}).get("translation") or {}).get("y", 0.38))
            tbl_x = round(sofa_x + sofa_depth * 0.5 + tbl_depth * 0.5 + 0.42, 3)
            ops.append(
                {
                    "operationId": "op_arr_table",
                    "operationType": "transform_object",
                    "targetNodeIds": [str(tbl["id"])],
                    "targetNames": [tbl["name"]],
                    "parameters": {
                        "transform": {
                            "translation": {"x": tbl_x, "y": tbl_y, "z": sofa_z},
                            "rotation": {"x": 0.0, "y": 0.707107, "z": 0.0, "w": 0.707107},
                            "scale": (tbl.get("transform") or {}).get("scale") or {"x": 1.0, "y": 1.0, "z": 1.0},
                        }
                    },
                    "dependencies": ["op_arr_sofa"],
                    "validationRequirements": ["target_exists"],
                    "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Place '{tbl['name']}' in front of '{sofa['name']}'"},
                }
            )
        return {
            "status": "proposed",
            "interpretation": f"Arranged '{sofa['name']}' against '{left_wall['name']}' and positioned the coffee table in front of it without overlap.",
            "candidates": [],
            "operations": ops,
        }

    if "closer to" in p_low and any(w in p_low for w in ("move", "bring", "shift")):
        m_cl = re.search(r"(?:move|bring|shift)\s+(?:the\s+)?([a-z\s]+?)\s+closer\s+to\s+(?:the\s+)?([a-z\s]+)", p_low)
        if m_cl:
            src_matches = _match_scene_nodes_by_term(nodes, m_cl.group(1).strip())
            dst_matches = _match_scene_nodes_by_term(nodes, m_cl.group(2).strip())
            if src_matches and dst_matches:
                src, dst = src_matches[0], dst_matches[0]
                sc = src.get("center") or [0.0, 0.0, 0.0]
                dc = dst.get("center") or [0.0, 0.0, 0.0]
                cur_xf = src.get("transform") or {}
                cur_t = dict(cur_xf.get("translation") or {"x": sc[0], "y": sc[1], "z": sc[2]})
                nx = round(float(cur_t["x"]) + (dc[0] - sc[0]) * 0.45, 3)
                nz = round(float(cur_t["z"]) + (dc[2] - sc[2]) * 0.45, 3)
                return {
                    "status": "proposed",
                    "interpretation": f"Move '{src['name']}' closer to '{dst['name']}'.",
                    "candidates": [],
                    "operations": [
                        {
                            "operationId": "op_move_closer",
                            "operationType": "transform_object",
                            "targetNodeIds": [str(src["id"])],
                            "targetNames": [src["name"]],
                            "parameters": {
                                "transform": {
                                    "translation": {"x": nx, "y": float(cur_t["y"]), "z": nz},
                                    "rotation": cur_xf.get("rotation") or {"x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0},
                                    "scale": cur_xf.get("scale") or {"x": 1.0, "y": 1.0, "z": 1.0},
                                }
                            },
                            "validationRequirements": ["target_exists"],
                            "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Move '{src['name']}' toward '{dst['name']}'"},
                        }
                    ],
                }

    # 6. Replace object with another catalog variant/asset ("replace the sofa")
    if re.search(r"\breplace\b", p_low):
        m_rep = re.search(r"replace\s+(?:the\s+)?([a-z\s]+?)(?:\s+with\s+(?:a\s+|an\s+|the\s+)?([a-z\s]+))?$", p_low)
        src_term = (m_rep.group(1) if m_rep else "sofa").strip()
        dst_term = (m_rep.group(2) if m_rep and m_rep.group(2) else src_term).strip()
        matches = selected_nodes or _match_scene_nodes_by_term(nodes, src_term)
        cat_hits = retrieve_catalog_assets(dst_term, catalog, limit=2)
        if matches and cat_hits:
            t0 = matches[0]
            chosen = cat_hits[0]
            pos = (t0.get("transform") or {}).get("translation") or {"x": 0.0, "y": 0.5, "z": 0.0}
            return {
                "status": "proposed",
                "interpretation": f"Replace '{t0['name']}' with catalog asset '{chosen['name']}'.",
                "candidates": [],
                "operations": [
                    {
                        "operationId": "op_rep_del",
                        "operationType": "delete_object",
                        "targetNodeIds": [str(t0["id"])],
                        "targetNames": [t0["name"]],
                        "parameters": {},
                        "validationRequirements": ["target_exists"],
                        "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Remove '{t0['name']}'"},
                    },
                    {
                        "operationId": "op_rep_add",
                        "operationType": "instantiate_asset",
                        "targetNodeIds": [],
                        "targetNames": [chosen["name"]],
                        "parameters": {"assetSlug": chosen["slug"], "name": chosen["name"], "position": pos},
                        "dependencies": ["op_rep_del"],
                        "validationRequirements": ["asset_available"],
                        "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Instantiate '{chosen['name']}'"},
                    },
                ],
            }

    # 7. Parametric Wall Openings ("add two windows along one wall", "add a door to the south wall")
    if any(w in p_low for w in ("window", "windows", "door")) and any(w in p_low for w in ("add", "cut", "carve", "put", "place", "along", "wall")):
        parametric_walls = [
            n for n in (selected_nodes or nodes)
            if str(n.get("librarySlug") or "") in ("arch.wall", "arch.interior_wall")
        ]
        if parametric_walls:
            target_wall = max(parametric_walls, key=lambda w: float((w.get("parametricConfig") or {}).get("length", 3.0)))
            w_cfg = target_wall.get("parametricConfig") or {}
            w_len = float(w_cfg.get("length") or 4.0)
            is_door = "door" in p_low and "window" not in p_low
            count = 2 if re.search(r"\b(two|2|pair)\b", p_low) else (3 if re.search(r"\b(three|3)\b", p_low) else 1)
            open_w = 0.96 if is_door else min(1.35, max(0.8, (w_len - 0.8) / max(1, count) * 0.65))
            open_h = 2.1 if is_door else 1.2
            sill_h = 0.0 if is_door else 0.9

            offsets = (
                [round((i - (count - 1) / 2.0) * (w_len / (count + 0.5)), 3) for i in range(count)]
                if count > 1
                else [0.0]
            )
            ops = []
            for idx, x_off in enumerate(offsets):
                ops.append(
                    {
                        "operationId": f"op_open_{idx}",
                        "operationType": "add_wall_opening",
                        "targetNodeIds": [str(target_wall["id"])],
                        "targetNames": [target_wall["name"]],
                        "parameters": {
                            "type": "door" if is_door else "window",
                            "xOffset": x_off,
                            "sillHeight": sill_h,
                            "width": round(open_w, 3),
                            "height": open_h,
                            "panes": 2,
                        },
                        "validationRequirements": ["target_exists", "opening_fits_wall"],
                        "previewRequirement": {
                            "required": True,
                            "previewKind": "scene_diff",
                            "summary": f"Carve {'door' if is_door else 'window'} opening in '{target_wall['name']}'",
                        },
                    }
                )
            return {
                "status": "proposed",
                "interpretation": f"Carve {count} parametric {'door' if is_door else 'window'} opening(s) along '{target_wall['name']}'.",
                "candidates": [],
                "operations": ops,
            }

    # 8. Parametric Room / 4 Walls Creation ("create 4 walls, size(3x4)", "Create a rectangular room measuring 5m by 4m with 3m high walls")
    is_room_or_walls = bool(
        re.search(r"\b(room|4 walls|four walls)\b", p_low)
        and re.search(r"\b(create|build|make|design|construct|add)\b", p_low)
        and not any(k in p_low for k in ("living room", "bedroom", "kitchen", "bathroom", "dining room", "home office", "studio"))
    )
    if is_room_or_walls:
        w, l, h = _extract_dimensions_w_l_h(p_low)
        room_w = round(max(1.5, min(40.0, w or 5.0)), 3)
        room_l = round(max(1.5, min(40.0, l or 4.0)), 3)
        room_h = round(max(1.8, min(12.0, h or 3.0)), 3)
        has_window = "window" in p_low
        has_door = "door" in p_low
        return {
            "status": "proposed",
            "interpretation": f"Architectural plan: create parametric {room_w}m × {room_l}m × {room_h}m room with concrete/oak floor slab and 4 corner-aligned walls.",
            "candidates": [],
            "operations": [
                {
                    "operationId": "op_create_room",
                    "operationType": "create_room",
                    "targetNodeIds": [],
                    "targetNames": ["Parametric Room"],
                    "parameters": {
                        "width": room_w,
                        "length": room_l,
                        "height": room_h,
                        "wallThickness": 0.18,
                        "includeDoor": has_door,
                        "includeWindow": has_window,
                        "wallMaterialId": detected_mat or "mat.plaster",
                        "floorMaterialId": "mat.light_oak",
                    },
                    "validationRequirements": ["positive_dimensions"],
                    "previewRequirement": {
                        "required": True,
                        "previewKind": "scene_diff",
                        "summary": f"Create {room_w}m × {room_l}m × {room_h}m room (floor slab + 4 walls)",
                    },
                }
            ],
        }

    # 9. Complete Architectural / Interior / Outdoor / Workshop Layouts
    layout_map = [
        ("living room", "tpl.interior.living_room", "Modern Living Room Layout"),
        ("kitchen", "tpl.interior.kitchen", "Kitchen Layout"),
        ("office layout", "tpl.interior.home_office", "Office Layout"),
        ("home office", "tpl.interior.home_office", "Home Office Layout"),
        ("bedroom", "tpl.interior.bedroom", "Bedroom Layout"),
        ("bathroom", "tpl.interior.bathroom", "Bathroom Layout"),
        ("dining room", "tpl.interior.dining_room", "Dining Room Layout"),
        ("modern house", "tpl.arch.modern_house_blockout", "Modern House Blockout"),
        ("small house", "tpl.arch.small_house", "Small Residential House"),
        ("parking area", "tpl.outdoor.parking_area", "Parking Area Layout"),
        ("parking", "tpl.outdoor.parking_area", "Parking Area Layout"),
        ("workshop", "tpl.mech.workshop_layout", "Small Workshop Layout"),
        ("garden", "tpl.outdoor.residential_garden", "Residential Garden Layout"),
    ]
    if re.search(r"\b(create|build|make|add|design)\b", p_low):
        for kw, tpl_slug, label in layout_map:
            if kw in p_low:
                # Special handling: "Add a kitchen inside the room" when room already exists -> place kitchenette items inside existing floor!
                inside_existing = kw == "kitchen" and nodes and ("inside" in p_low or "room" in p_low)
                if inside_existing:
                    cx, cz = _find_free_floor_spot(nodes, width=2.2, depth=1.2)
                    kitchen_slugs = [
                        ("furn.kitchen_cabinet", "Kitchen Counter Cabinet", cx - 0.6, cz - 0.6),
                        ("furn.kitchen_sink", "Kitchen Sink", cx + 0.5, cz - 0.6),
                        ("house.stove", "Kitchen Stove", cx + 1.4, cz - 0.6),
                        ("house.refrigerator", "Refrigerator", cx - 1.5, cz - 0.6),
                    ]
                    return {
                        "status": "proposed",
                        "interpretation": "Install modular kitchen fixtures (cabinet, sink, stove, refrigerator) inside the existing room.",
                        "candidates": [],
                        "operations": [
                            {
                                "operationId": f"op_kit_{i}",
                                "operationType": "instantiate_asset",
                                "targetNodeIds": [],
                                "targetNames": [nm],
                                "parameters": {"assetSlug": slug, "name": nm, "position": {"x": round(px, 3), "y": 0.16, "z": round(pz, 3)}},
                                "validationRequirements": ["asset_available"],
                                "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Add {nm} inside room"},
                            }
                            for i, (slug, nm, px, pz) in enumerate(kitchen_slugs)
                        ],
                    }

                return {
                    "status": "proposed",
                    "interpretation": f"Construct multi-object '{label}' using real catalog assets and parametric geometry.",
                    "candidates": [],
                    "operations": [
                        {
                            "operationId": "op_layout_1",
                            "operationType": "create_layout",
                            "targetNodeIds": [],
                            "targetNames": [label],
                            "parameters": {"templateSlug": tpl_slug, "name": label},
                            "validationRequirements": ["assets_available"],
                            "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Build {label}"},
                        }
                    ],
                }

    # 10. Catalog Asset Retrieval & Instantiation ("Add a modern sofa", "Create a staircase", "Add an oak table")
    has_pc_without_walls = any(n.get("nodeType") == "point_cloud" for n in nodes) and not any(
        str(n.get("librarySlug") or "") in ("arch.wall", "arch.interior_wall") for n in nodes
    )
    is_facade_addon = any(w in p_low for w in ("window", "windows", "door", "doors", "roof", "balcony", "pergola", "terrace", "garage door", "canopy", "pool", "extra floor", "more floor", "second floor", "third floor", "floor", "story", "storey"))
    if re.search(r"\b(add|create|insert|place|put)\b", p_low) and not any(
        w in p_low for w in ("annotation", "note", "balcony", "terrace", "pool", "extra floor", "story", "storey")
    ) and not (has_pc_without_walls and is_facade_addon):
        matches = retrieve_catalog_assets(text, catalog, limit=3)
        if matches:
            chosen = matches[0]
            dd = chosen.get("defaultDimensions") or {}
            cx, cz = _find_free_floor_spot(nodes, width=float(dd.get("width", 1.2)), depth=float(dd.get("depth", 1.2)))
            params_out: dict[str, Any] = {
                "assetSlug": chosen["slug"],
                "name": chosen["name"],
                "position": {"x": cx, "y": 0.0, "z": cz},
            }
            if detected_mat:
                params_out["materialId"] = detected_mat
            w, l, h = _extract_dimensions_w_l_h(p_low)
            if w or l or h:
                pcfg: dict[str, Any] = {}
                if chosen["slug"] in ("arch.wall", "arch.interior_wall"):
                    if w:
                        pcfg["length"] = w
                    if h:
                        pcfg["height"] = h
                    if l:
                        pcfg["thickness"] = min(1.0, l)
                else:
                    if w:
                        pcfg["width"] = w
                    if h:
                        pcfg["height"] = h
                    if l:
                        pcfg["depth"] = l
                if pcfg:
                    params_out["parametricConfig"] = pcfg

            return {
                "status": "proposed",
                "interpretation": f"Retrieved '{chosen['name']}' ({chosen['slug']}) from Elements Catalog and prepared placement.",
                "candidates": [
                    {
                        "nodeId": chosen["id"],
                        "name": m["name"],
                        "nodeType": "mesh",
                        "score": round(0.95 - idx * 0.1, 2),
                        "reason": f"Catalog match ({m['slug']})",
                    }
                    for idx, m in enumerate(matches)
                ],
                "operations": [
                    {
                        "operationId": "op_cat_1",
                        "operationType": "instantiate_asset",
                        "targetNodeIds": [],
                        "targetNames": [chosen["name"]],
                        "parameters": params_out,
                        "validationRequirements": ["asset_available"],
                        "previewRequirement": {
                            "required": True,
                            "previewKind": "scene_diff",
                            "summary": f"Instantiate '{chosen['name']}' from catalog at ({cx}, 0, {cz})",
                        },
                    }
                ],
            }

        # Check if user asked for an object NOT in catalog & non-point-cloud -> honestly report unavailability
        if len(nodes) == 0 and not any(w in p_low for w in ("roof", "window", "door", "wall", "floor", "cube", "sphere", "cylinder", "cone", "box", "pyramid", "torus")):
            return {
                "status": "needs_clarification",
                "interpretation": f"No matching 3D asset for \"{text}\" was found in STARK's catalog. Try browsing the Elements Library or specify a supported object (e.g., sofa, table, wall, room, car, tree, or geometric primitives).",
                "candidates": [],
                "operations": [],
            }

    return None
