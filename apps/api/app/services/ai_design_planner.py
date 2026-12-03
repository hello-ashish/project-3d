from __future__ import annotations

import copy
import re
from typing import Any

from app.services.material_library import MATERIAL_LIBRARY

_CATALOG_SYNONYMS: dict[str, list[str]] = {
    "couch": ["furn.sofa", "sofa"],
    "l-shaped sofa": ["furn.sofa"],
    "sectional sofa": ["furn.sofa"],
    "sofa": ["furn.sofa", "sofa"],
    "sectional": ["furn.sofa", "sofa"],
    "armchair": ["furn.armchair", "armchair"],
    "dining chair": ["furn.dining_chair"],
    "office chair": ["furn.office_chair"],
    "chair": ["furn.office_chair", "furn.dining_chair", "furn.chair"],
    "coffee table": ["furn.coffee_table"],
    "bedside table": ["furn.bedside_table", "furn.cabinet", "furn.coffee_table"],
    "nightstand": ["furn.bedside_table", "furn.cabinet", "furn.coffee_table"],
    "side table": ["furn.bedside_table", "furn.coffee_table"],
    "dining table": ["furn.table"],
    "round table": ["furn.table"],
    "wooden table": ["furn.table"],
    "table": ["furn.table", "furn.coffee_table"],
    "workstation": ["furn.desk"],
    "desk": ["furn.desk"],
    "king bed": ["furn.bed"],
    "queen bed": ["furn.bed"],
    "double bed": ["furn.bed"],
    "single bed": ["furn.single_bed"],
    "bed": ["furn.bed", "furn.single_bed"],
    "wardrobe": ["furn.wardrobe"],
    "closet": ["furn.wardrobe"],
    "bookshelf": ["furn.shelves", "shelves"],
    "shelf": ["furn.shelves"],
    "shelves": ["furn.shelves"],
    "kitchen island": ["furn.cabinet", "furn.kitchen_cabinet"],
    "island": ["furn.cabinet", "furn.kitchen_cabinet"],
    "kitchen cabinet": ["furn.kitchen_cabinet"],
    "cabinet": ["furn.cabinet", "furn.kitchen_cabinet"],
    "tv cabinet": ["furn.tv_cabinet"],
    "tv": ["house.television"],
    "television": ["house.television"],
    "fridge": ["house.refrigerator"],
    "refrigerator": ["house.refrigerator"],
    "oven": ["house.oven", "house.stove"],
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
    "garage door": ["arch.door"],
    "sliding door": ["arch.sliding_door"],
    "door": ["arch.door", "arch.sliding_door"],
    "large window": ["arch.window"],
    "window": ["arch.window", "arch.arched_window"],
    "flat roof": ["arch.roof"],
    "roof": ["arch.roof"],
    "floor slab": ["arch.floor"],
    "structural column": ["arch.column"],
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

STYLE_PRESETS: dict[str, dict[str, Any]] = {
    "modern minimal": {
        "label": "Modern Minimal",
        "wallMaterialId": "mat.plaster",
        "floorMaterialId": "mat.light_oak",
        "accentMaterialId": "mat.stainless_steel",
        "furnitureMaterialId": "mat.linen",
        "palette": ["#f8fafc", "#e2e8f0", "#334155"],
        "description": "Clean plaster planes, light oak flooring, matte neutrals, and brushed steel accents.",
    },
    "scandinavian": {
        "label": "Scandinavian",
        "wallMaterialId": "mat.color_white",
        "floorMaterialId": "mat.birch",
        "accentMaterialId": "mat.linen",
        "furnitureMaterialId": "mat.birch",
        "palette": ["#fafaf9", "#e7e5e4", "#a8a29e"],
        "description": "Nordic birch surfaces, bright white walls, woven linen upholstery, and soft daylight clarity.",
    },
    "industrial": {
        "label": "Industrial",
        "wallMaterialId": "mat.brick",
        "floorMaterialId": "mat.concrete",
        "accentMaterialId": "mat.iron",
        "furnitureMaterialId": "mat.leather",
        "palette": ["#7c2d12", "#475569", "#1e293b"],
        "description": "Exposed masonry brick, honed concrete floors, cast iron frames, and worn leather seating.",
    },
    "contemporary": {
        "label": "Contemporary",
        "wallMaterialId": "mat.plaster",
        "floorMaterialId": "mat.walnut",
        "accentMaterialId": "mat.chrome",
        "furnitureMaterialId": "mat.velvet",
        "palette": ["#f1f5f9", "#475569", "#0f172a"],
        "description": "Balanced walnut timber, crisp architectural surfaces, polished chrome, and velvet upholstery.",
    },
    "traditional": {
        "label": "Traditional",
        "wallMaterialId": "mat.cream" if False else "mat.plaster",
        "floorMaterialId": "mat.dark_oak",
        "accentMaterialId": "mat.brass",
        "furnitureMaterialId": "mat.wool",
        "palette": ["#f5f5f4", "#78350f", "#ca8a04"],
        "description": "Rich dark oak joinery, warm plaster walls, woven wool textiles, and satin brass hardware.",
    },
    "rustic": {
        "label": "Rustic",
        "wallMaterialId": "mat.stone",
        "floorMaterialId": "mat.pine",
        "accentMaterialId": "mat.iron",
        "furnitureMaterialId": "mat.leather",
        "palette": ["#78716c", "#92400e", "#292524"],
        "description": "Natural stone masonry, warm knotty pine flooring, wrought iron, and tactile leather finishes.",
    },
    "luxury modern": {
        "label": "Luxury Modern",
        "wallMaterialId": "mat.marble",
        "floorMaterialId": "mat.dark_oak",
        "accentMaterialId": "mat.brass",
        "furnitureMaterialId": "mat.velvet",
        "palette": ["#fafaf9", "#1e293b", "#d97706"],
        "description": "Veined Carrara marble walls, dark smoked oak floors, brass accents, and deep velvet upholstery.",
    },
    "mid-century modern": {
        "label": "Mid-Century Modern",
        "wallMaterialId": "mat.plaster",
        "floorMaterialId": "mat.walnut",
        "accentMaterialId": "mat.brass",
        "furnitureMaterialId": "mat.color_terracotta",
        "palette": ["#fef3c7", "#9a3412", "#78350f"],
        "description": "Warm walnut timber, terracotta focal tones, clean tapered silhouettes, and brushed brass.",
    },
    "futuristic": {
        "label": "Futuristic",
        "wallMaterialId": "mat.brushed_aluminum",
        "floorMaterialId": "mat.concrete",
        "accentMaterialId": "mat.color_cyan",
        "furnitureMaterialId": "mat.color_charcoal",
        "palette": ["#0f172a", "#38bdf8", "#cbd5e1"],
        "description": "Brushed metallic panels, cool monolith concrete, charcoal seating, and luminous cyan accents.",
    },
    "organic": {
        "label": "Organic",
        "wallMaterialId": "mat.plaster",
        "floorMaterialId": "mat.birch",
        "accentMaterialId": "mat.foliage",
        "furnitureMaterialId": "mat.linen",
        "palette": ["#f5f5f4", "#65a30d", "#d6d3d1"],
        "description": "Earthy birch wood, soft plaster curves, woven linen fabrics, and natural botanical tones.",
    },
    "minimalist workspace": {
        "label": "Minimalist Workspace",
        "wallMaterialId": "mat.color_white",
        "floorMaterialId": "mat.plywood",
        "accentMaterialId": "mat.brushed_aluminum",
        "furnitureMaterialId": "mat.color_charcoal",
        "palette": ["#ffffff", "#e2e8f0", "#334155"],
        "description": "Focused distraction-free studio surfaces with birch plywood, matte white, and aluminum hardware.",
    },
}


def _detect_style_preset(prompt_lower: str) -> tuple[str, dict[str, Any]] | None:
    aliases = [
        ("mid-century modern", "mid-century modern"),
        ("mid century", "mid-century modern"),
        ("luxury modern", "luxury modern"),
        ("luxurious", "luxury modern"),
        ("luxury", "luxury modern"),
        ("minimalist workspace", "minimalist workspace"),
        ("modern minimal", "modern minimal"),
        ("more minimal", "modern minimal"),
        ("minimalist", "modern minimal"),
        ("minimal", "modern minimal"),
        ("scandinavian", "scandinavian"),
        ("nordic", "scandinavian"),
        ("industrial", "industrial"),
        ("contemporary", "contemporary"),
        ("traditional", "traditional"),
        ("classic", "traditional"),
        ("rustic", "rustic"),
        ("futuristic", "futuristic"),
        ("organic", "organic"),
    ]
    for kw, key in aliases:
        if kw in prompt_lower:
            return key, STYLE_PRESETS[key]
    return None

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
    reusable_components: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Rank real AssetDefinition catalog + reusable component entries matching natural language."""
    q_lower = query.lower().strip()
    stop = {"a", "an", "the", "add", "create", "place", "put", "insert", "modern", "simple", "new", "one", "some", "with", "for", "and", "comfortable", "large"}
    tokens = [t for t in re.findall(r"[a-z0-9]+", q_lower) if t not in stop]
    preferred_slugs: list[str] = []
    for phrase in sorted(_CATALOG_SYNONYMS.keys(), key=len, reverse=True):
        if re.search(rf"\b{re.escape(phrase)}\b", q_lower):
            preferred_slugs.extend(_CATALOG_SYNONYMS[phrase])

    pool = list(reusable_components or []) + list(catalog_assets)
    scored: list[tuple[float, dict[str, Any]]] = []
    for item in pool:
        slug = str(item.get("slug") or "")
        name = str(item.get("name") or "").lower()
        cat = str(item.get("category") or "").lower()
        tags = [str(t).lower() for t in (item.get("tags") or [])]
        score = 0.0
        if slug in preferred_slugs:
            score += 14.0 - preferred_slugs.index(slug) * 0.5
        if q_lower == name or q_lower == slug:
            score += 16.0
        if reusable_components and item in reusable_components and any(tok in name for tok in tokens):
            score += 6.0
        for tok in tokens:
            if tok in name:
                score += 4.5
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


_WORD_NUMBER_MAP: dict[str, int] = {
    "no": 0,
    "zero": 0,
    "a": 1,
    "an": 1,
    "one": 1,
    "single": 1,
    "two": 2,
    "pair": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
}

_STRUCTURAL_ROOM_PHRASES = {
    "wall", "door", "garage door", "sliding door", "window", "large window",
    "roof", "flat roof", "floor slab", "staircase", "stairs",
    "column", "structural column", "pillar", "beam", "railing", "fence",
}


def _extract_feature_count(prompt_lower: str, singular: str, *, default_if_present: int = 1, max_count: int = 6) -> int:
    """Extract requested integer count for a named feature such as 'two large windows' or 'one door'."""
    if not re.search(rf"\b{re.escape(singular)}s?\b", prompt_lower):
        return 0
    if re.search(rf"\b(?:no|without)\s+(?:a\s+|an\s+|any\s+)?(?:[a-z\-]+\s+){{0,2}}{re.escape(singular)}s?\b", prompt_lower):
        return 0
    m = re.search(
        rf"\b(no|zero|one|single|a|an|two|pair(?:\s+of)?|three|four|five|six|\d+)\s+(?:[a-z\-]+\s+){{0,2}}{re.escape(singular)}s?\b",
        prompt_lower,
    )
    if not m:
        return default_if_present
    token = m.group(1).strip().split()[0]
    if token.isdigit():
        return max(0, min(max_count, int(token)))
    return max(0, min(max_count, _WORD_NUMBER_MAP.get(token, default_if_present)))


def _extract_room_furniture_ops(
    prompt_lower: str,
    catalog: list[dict[str, Any]],
    *,
    room_w: float,
    room_l: float,
    wall_thickness: float,
    floor_top_y: float = 0.16,
    detected_mat: str | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Plan non-overlapping interior catalog objects requested inside a room creation prompt."""
    # Match longest phrases first and avoid overlapping span duplicates (e.g., 'coffee table' before 'table').
    sorted_phrases = sorted(
        (p for p in _CATALOG_SYNONYMS if p not in _STRUCTURAL_ROOM_PHRASES),
        key=len,
        reverse=True,
    )
    matched_requests: list[tuple[int, str, int]] = []
    used_spans: list[tuple[int, int]] = []

    for phrase in sorted_phrases:
        for match in re.finditer(rf"\b{re.escape(phrase)}s?\b", prompt_lower):
            start, end = match.span()
            if any(start < ue and end > us for us, ue in used_spans):
                continue
            used_spans.append((start, end))
            prefix_slice = prompt_lower[max(0, start - 20) : start]
            cnt = 1
            m_cnt = re.search(r"\b(one|a|an|two|pair|three|four|\d+)\s*$", prefix_slice)
            if m_cnt:
                tok = m_cnt.group(1)
                cnt = int(tok) if tok.isdigit() else _WORD_NUMBER_MAP.get(tok, 1)
            cnt = max(1, min(4, cnt))
            matched_requests.append((start, phrase, cnt))

    matched_requests.sort(key=lambda item: item[0])
    if not matched_requests:
        return [], []

    # Reserve perimeter wall clearance and south door walkway inside the room.
    margin_x = min(0.55, room_w * 0.18)
    margin_z = min(0.55, room_l * 0.18)
    inner_half_w = max(0.4, room_w * 0.5 - wall_thickness - 0.12)
    inner_half_l = max(0.4, room_l * 0.5 - wall_thickness - 0.12)
    occupied: list[tuple[float, float, float, float]] = []

    ops: list[dict[str, Any]] = []
    added_names: list[str] = []
    op_counter = 0
    sofa_center: tuple[float, float, float] | None = None
    bed_anchor: tuple[float, float, float, float] | None = None  # (bx, bz, bw, bd)

    for _, phrase, count in matched_requests:
        matches = retrieve_catalog_assets(phrase, catalog, limit=1)
        if not matches:
            continue
        chosen = matches[0]
        dd = chosen.get("defaultDimensions") or {}
        item_w = max(0.35, min(inner_half_w * 1.8, float(dd.get("width", 1.0))))
        item_d = max(0.35, min(inner_half_l * 1.8, float(dd.get("depth", 0.9))))

        for instance_idx in range(count):
            op_counter += 1
            name = chosen["name"] if count == 1 else f"{chosen['name']} {instance_idx + 1}"

            # Build sensible interior candidate spots ordered by room ergonomics
            candidates: list[tuple[float, float]] = []
            if phrase in ("coffee table", "rug", "carpet") and sofa_center is not None:
                sx, sz, sd = sofa_center
                candidates.append((sx, min(inner_half_l - item_d * 0.5, sz + sd * 0.5 + 0.38 + item_d * 0.5)))
            elif phrase in ("bed", "king bed", "queen bed", "double bed", "single bed"):
                candidates.append((0.0, round(-inner_half_l + item_d * 0.5 + 0.08, 3)))
            elif phrase in ("bedside table", "nightstand", "side table") and bed_anchor is not None:
                bx, bz, bw, bd = bed_anchor
                flank_z = round(bz - bd * 0.5 + item_d * 0.5 + 0.05, 3)
                flank_off = bw * 0.5 + item_w * 0.5 + 0.14
                if instance_idx % 2 == 0:
                    candidates.extend([(bx - flank_off, flank_z), (bx + flank_off, flank_z)])
                else:
                    candidates.extend([(bx + flank_off, flank_z), (bx - flank_off, flank_z)])
            elif phrase in ("wardrobe", "closet"):
                candidates.extend([
                    (round(-inner_half_w + item_w * 0.5 + 0.08, 3), round(inner_half_l - item_d * 0.5 - 0.15, 3)),
                    (round(inner_half_w - item_w * 0.5 - 0.08, 3), round(inner_half_l - item_d * 0.5 - 0.15, 3)),
                    (round(-inner_half_w + item_w * 0.5 + 0.08, 3), 0.2),
                    (round(inner_half_w - item_w * 0.5 - 0.08, 3), 0.2),
                ])

            candidates.extend([
                (0.0, round(-inner_half_l * 0.35, 3)),
                (0.0, 0.0),
                (0.0, round(inner_half_l * 0.25, 3)),
                (round(-inner_half_w * 0.55, 3), 0.0),
                (round(inner_half_w * 0.55, 3), 0.0),
                (round(-inner_half_w * 0.55, 3), round(-inner_half_l * 0.45, 3)),
                (round(inner_half_w * 0.55, 3), round(-inner_half_l * 0.45, 3)),
                (round(-inner_half_w * 0.55, 3), round(inner_half_l * 0.45, 3)),
                (round(inner_half_w * 0.55, 3), round(inner_half_l * 0.45, 3)),
            ])
            # Dense grid scan fallback strictly inside room bounds
            gx_steps = [round(t * (inner_half_w - item_w * 0.5 - 0.05), 3) for t in (-1.0, -0.6, -0.2, 0.2, 0.6, 1.0)]
            gz_steps = [round(t * (inner_half_l - item_d * 0.5 - 0.05), 3) for t in (-1.0, -0.5, 0.0, 0.5, 1.0)]
            for gz in gz_steps:
                for gx in gx_steps:
                    candidates.append((gx, gz))

            chosen_x, chosen_z = 0.0, 0.0
            for cx, cz in candidates:
                clamped_x = max(-inner_half_w + item_w * 0.5, min(inner_half_w - item_w * 0.5, cx))
                clamped_z = max(-inner_half_l + item_d * 0.5, min(inner_half_l - item_d * 0.5, cz))
                x0, x1 = clamped_x - item_w * 0.5 - 0.08, clamped_x + item_w * 0.5 + 0.08
                z0, z1 = clamped_z - item_d * 0.5 - 0.08, clamped_z + item_d * 0.5 + 0.08
                is_rug = chosen["slug"] == "furn.rug"
                if is_rug or not any(x0 < ox1 and x1 > ox0 and z0 < oz1 and z1 > oz0 for ox0, ox1, oz0, oz1 in occupied):
                    chosen_x, chosen_z = round(clamped_x, 3), round(clamped_z, 3)
                    if not is_rug:
                        occupied.append((x0, x1, z0, z1))
                    break
            else:
                chosen_x = round(min(inner_half_w - item_w * 0.5, 0.4 * op_counter), 3)
                chosen_z = 0.0
                if chosen["slug"] != "furn.rug":
                    occupied.append((chosen_x - item_w * 0.5, chosen_x + item_w * 0.5, chosen_z - item_d * 0.5, chosen_z + item_d * 0.5))

            if phrase in ("sofa", "couch", "sectional"):
                sofa_center = (chosen_x, chosen_z, item_d)
            elif phrase in ("bed", "king bed", "queen bed", "double bed", "single bed"):
                bed_anchor = (chosen_x, chosen_z, item_w, item_d)

            params_out: dict[str, Any] = {
                "assetSlug": chosen["slug"],
                "name": name,
                "position": {"x": chosen_x, "y": floor_top_y, "z": chosen_z},
            }
            if detected_mat and phrase not in ("plant", "tree", "tv", "television", "lamp"):
                params_out["materialId"] = detected_mat

            ops.append(
                {
                    "operationId": f"op_room_item_{op_counter}",
                    "operationType": "instantiate_asset",
                    "targetNodeIds": [],
                    "targetNames": [name],
                    "parameters": params_out,
                    "validationRequirements": ["asset_available"],
                    "previewRequirement": {
                        "required": True,
                        "previewKind": "scene_diff",
                        "summary": f"Place {name} inside the room at ({chosen_x}, {floor_top_y}, {chosen_z})",
                    },
                }
            )
            added_names.append(name)

    return ops, added_names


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


def _extract_word_or_int_count(text_lower: str, default: int = 1, max_val: int = 12) -> int:
    ext = {
        **_WORD_NUMBER_MAP,
        "seven": 7,
        "eight": 8,
        "ten": 10,
        "twelve": 12,
    }
    m = re.search(r"\b(\d+|one|two|three|four|five|six|seven|eight|ten|twelve)\b", text_lower)
    if not m:
        return default
    tok = m.group(1)
    val = int(tok) if tok.isdigit() else ext.get(tok, default)
    return max(1, min(max_val, val))


def _build_dining_set_ops(
    chair_count: int,
    cx: float = 0.0,
    cz: float = 0.0,
    floor_y: float = 0.0,
    mat_id: str | None = None,
) -> list[dict[str, Any]]:
    import math
    table_w = max(1.4, round(chair_count * 0.38, 2))
    table_d = 0.95
    ops: list[dict[str, Any]] = [
        {
            "operationId": "op_dining_table",
            "operationType": "instantiate_asset",
            "targetNodeIds": [],
            "targetNames": ["Dining Table"],
            "parameters": {
                "assetSlug": "furn.table",
                "name": "Dining Table",
                "position": {"x": cx, "y": floor_y, "z": cz},
                "parametricConfig": {"width": table_w, "depth": table_d, "height": 0.76},
                **({"materialId": mat_id} if mat_id else {}),
            },
            "validationRequirements": ["asset_available"],
            "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Create {table_w}m dining table"},
        }
    ]
    side_pairs = max(1, (chair_count + 1) // 2)
    step = table_w / max(1, side_pairs)
    for i in range(chair_count):
        if chair_count >= 4 and i == chair_count - 2 and chair_count % 2 == 0 and side_pairs * 2 > chair_count - 2:
            pass
        on_top = i % 2 == 0
        col = i // 2
        if i >= (chair_count - 2) and chair_count >= 6 and chair_count % 2 == 0 and col >= (chair_count // 2) - 1:
            # Head chairs on left/right ends
            end_sign = -1.0 if i == chair_count - 2 else 1.0
            px = round(cx + end_sign * (table_w * 0.5 + 0.42), 3)
            pz = round(cz, 3)
            rot = 90.0 if end_sign < 0 else -90.0
        else:
            per_side = math.ceil((chair_count - (2 if chair_count >= 6 else 0)) * 0.5)
            x_off = (col - (max(1, per_side) - 1) * 0.5) * max(0.62, step * 0.9)
            px = round(cx + x_off, 3)
            pz = round(cz + (-0.75 if on_top else 0.75), 3)
            rot = 0.0 if on_top else 180.0
        ops.append(
            {
                "operationId": f"op_dining_chair_{i + 1}",
                "operationType": "instantiate_asset",
                "targetNodeIds": [],
                "targetNames": [f"Dining Chair {i + 1}"],
                "parameters": {
                    "assetSlug": "furn.dining_chair",
                    "name": f"Dining Chair {i + 1}",
                    "position": {"x": px, "y": floor_y, "z": pz},
                    "rotationYDeg": rot,
                    **({"materialId": mat_id} if mat_id else {}),
                },
                "validationRequirements": ["asset_available"],
                "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Place Dining Chair {i + 1}"},
            }
        )
    return ops


def plan_phase7_design_request(
    *,
    prompt: str,
    scene_context: dict[str, Any],
    clarify_node_ids: list[str] | None = None,
) -> dict[str, Any] | None:
    """Structured Phase 5/7 planner handling catalog retrieval, multi-storey architecture, styles, variations, and contextual edits."""
    text = prompt.strip()
    p_low = text.lower()
    nodes = list(scene_context.get("nodes") or [])
    catalog = list(scene_context.get("catalogAssets") or [])
    reusable = list(scene_context.get("reusableComponents") or [])
    selected_ids = list(clarify_node_ids or scene_context.get("selectedNodeIds") or [])
    selected_nodes = [n for n in nodes if str(n.get("id")) in selected_ids]
    style_hit = _detect_style_preset(p_low)
    style_key, style_cfg = style_hit if style_hit else (None, None)
    detected_mat_early = _detect_material_id(p_low)

    # Floor Y detection when inside an existing room
    has_floor = any(str(n.get("librarySlug") or "") == "arch.floor" for n in nodes)
    floor_top_y = 0.16 if has_floor else 0.0

    # 0A. Design Variations ("Give me three living room designs", "Create three variations of this table")
    if re.search(r"\b(three|3|multiple|variations|options|designs)\b", p_low) and any(
        w in p_low for w in ("variation", "variations", "designs", "options", "concepts")
    ):
        if selected_nodes and any(w in p_low for w in ("this", "table", "chair", "sofa", "object", "variation")):
            t0 = selected_nodes[0]
            var_specs = [
                ("var_walnut", "Warm Walnut Finish", "walnut", "mat.walnut", "#78350f", "Rich satin walnut finish with subtle grain.", 1.0),
                ("var_minimal_oak", "Minimalist White Oak", "scandinavian", "mat.light_oak", "#d6b88e", "Light Scandinavian oak surface for bright interiors.", 1.05),
                ("var_brushed_steel", "Industrial Steel & Slate", "industrial", "mat.stainless_steel", "#64748b", "Architectural stainless finish paired with dark charcoal accent.", 0.95),
            ]
            variations = []
            for vid, title, vstyle, vmat, vhex, desc, scale_f in var_specs:
                v_ops = [
                    {
                        "operationId": f"op_{vid}_mat",
                        "operationType": "apply_material",
                        "targetNodeIds": [str(t0["id"])],
                        "targetNames": [t0["name"]],
                        "parameters": {"materialId": vmat, "overrides": {"baseColorHex": vhex}},
                        "validationRequirements": ["target_exists", "material_exists"],
                        "previewRequirement": {"required": True, "previewKind": "material_diff", "summary": f"Apply {title}"},
                    }
                ]
                variations.append(
                    {
                        "id": vid,
                        "title": title,
                        "description": desc,
                        "style": vstyle,
                        "assetChoices": [str(t0["name"])],
                        "materialChoices": [vmat],
                        "dimensions": t0.get("dimensions") or {},
                        "assumptions": [f"Applies finish only to selected instance '{t0['name']}'"],
                        "operations": v_ops,
                    }
                )
            return {
                "status": "proposed",
                "interpretation": f"Prepared 3 editable material/finish variations for '{t0['name']}'. Preview or Apply any option.",
                "candidates": [],
                "operations": variations[0]["operations"],
                "variations": variations,
            }

        room_kind = "living room" if "living room" in p_low else ("bedroom" if "bedroom" in p_low else ("office" if "office" in p_low else "room"))
        preset_keys = ["modern minimal", "scandinavian", "industrial"]
        variations = []
        for idx, skey in enumerate(preset_keys):
            sc = STYLE_PRESETS[skey]
            furn_phrase = "bed two bedside table wardrobe" if room_kind == "bedroom" else ("desk office chair bookshelf" if room_kind == "office" else "sofa coffee table armchair rug lamp")
            f_ops, f_names = _extract_room_furniture_ops(
                furn_phrase,
                catalog,
                room_w=5.5,
                room_l=4.5,
                wall_thickness=0.18,
                floor_top_y=0.16,
                detected_mat=sc["furnitureMaterialId"],
            )
            r_op = {
                "operationId": f"op_var_{idx}_room",
                "operationType": "create_room",
                "targetNodeIds": [],
                "targetNames": [f"{sc['label']} {room_kind.title()}"],
                "parameters": {
                    "width": 5.5,
                    "length": 4.5,
                    "height": 3.0,
                    "wallThickness": 0.18,
                    "includeDoor": True,
                    "includeWindow": True,
                    "doorCount": 1,
                    "windowCount": 2,
                    "wallMaterialId": sc["wallMaterialId"],
                    "floorMaterialId": sc["floorMaterialId"],
                },
                "validationRequirements": ["positive_dimensions"],
                "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Create {sc['label']} 5.5×4.5m {room_kind}"},
            }
            v_ops = [r_op, *f_ops]
            variations.append(
                {
                    "id": f"var_{skey.replace(' ', '_')}",
                    "title": f"{sc['label']} {room_kind.title()}",
                    "description": sc["description"],
                    "style": skey,
                    "assetChoices": ["Floor & 4 Walls", "2 Windows + Door", *f_names],
                    "materialChoices": [sc["wallMaterialId"], sc["floorMaterialId"], sc["furnitureMaterialId"]],
                    "dimensions": {"width": 5.5, "length": 4.5, "height": 3.0},
                    "assumptions": ["Default footprint 5.5m × 4.5m × 3.0m", "2 north windows, 1 south entry door"],
                    "operations": v_ops,
                }
            )
        return {
            "status": "proposed",
            "interpretation": f"Generated 3 isolated editable {room_kind} variations (Modern Minimal, Scandinavian, Industrial). Preview each before applying.",
            "candidates": [],
            "operations": variations[0]["operations"],
            "variations": variations,
        }

    # 0B. Specialized Multi-Object Architectural Typologies
    if re.search(r"\b(two-storey|two storey|2-storey|2 storey)\b", p_low) and "house" in p_low:
        wall_mat = (style_cfg["wallMaterialId"] if style_cfg else None) or detected_mat_early or "mat.plaster"
        floor_mat = (style_cfg["floorMaterialId"] if style_cfg else None) or "mat.light_oak"
        ops_house: list[dict[str, Any]] = [
            {
                "operationId": "op_house_g",
                "operationType": "create_room",
                "targetNodeIds": [],
                "targetNames": ["Ground Floor Main Wing"],
                "parameters": {
                    "width": 7.0, "length": 5.5, "height": 3.0, "elevation": 0.0,
                    "includeDoor": True, "includeWindow": True, "doorCount": 1, "windowCount": 2,
                    "wallMaterialId": wall_mat, "floorMaterialId": floor_mat, "floorName": "Ground Floor Slab",
                },
                "validationRequirements": ["positive_dimensions"],
                "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": "Build 7×5.5m Ground Floor"},
            },
            {
                "operationId": "op_house_u",
                "operationType": "create_room",
                "targetNodeIds": [],
                "targetNames": ["Second Floor Story"],
                "parameters": {
                    "width": 7.0, "length": 5.5, "height": 2.9, "elevation": 3.16,
                    "includeDoor": False, "includeWindow": True, "doorCount": 0, "windowCount": 3,
                    "wallMaterialId": wall_mat, "floorMaterialId": floor_mat, "includeRoof": True,
                    "floorName": "Upper Floor Slab",
                },
                "validationRequirements": ["positive_dimensions"],
                "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": "Build Second Floor & Roof"},
            },
            {
                "operationId": "op_house_stairs",
                "operationType": "instantiate_asset",
                "targetNodeIds": [],
                "targetNames": ["Interior Staircase"],
                "parameters": {"assetSlug": "arch.stairs", "name": "Interior Staircase", "position": {"x": -2.1, "y": 0.16, "z": 0.2}},
                "validationRequirements": ["asset_available"],
                "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": "Place staircase between floors"},
            },
        ]
        if "garage" in p_low:
            ops_house.append(
                {
                    "operationId": "op_house_garage",
                    "operationType": "create_room",
                    "targetNodeIds": [],
                    "targetNames": ["Attached Garage"],
                    "parameters": {
                        "width": 4.0, "length": 5.5, "height": 2.9, "elevation": 0.0,
                        "centerX": 5.5, "centerZ": 0.0, "doorWidth": 2.6,
                        "includeDoor": True, "includeWindow": False, "doorCount": 1, "windowCount": 0,
                        "wallMaterialId": wall_mat, "floorMaterialId": "mat.concrete", "includeRoof": True,
                        "floorName": "Garage Floor Slab",
                    },
                    "validationRequirements": ["positive_dimensions"],
                    "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": "Attach 4×5.5m Garage with 2.6m bay door"},
                }
            )
        return {
            "status": "proposed",
            "interpretation": "Construct parametric two-storey residence with staircase" + (" and attached garage." if "garage" in p_low else "."),
            "candidates": [],
            "operations": ops_house,
        }

    if "warehouse" in p_low and re.search(r"\b(create|build|make|design)\b", p_low):
        w_w, w_l, w_h = _extract_dimensions_w_l_h(p_low)
        rw, rl, rh = round(w_w or 12.0, 2), round(w_l or 8.0, 2), round(w_h or 4.8, 2)
        ops_wh: list[dict[str, Any]] = [
            {
                "operationId": "op_wh_shell",
                "operationType": "create_room",
                "targetNodeIds": [],
                "targetNames": ["Warehouse Envelope"],
                "parameters": {
                    "width": rw, "length": rl, "height": rh, "wallThickness": 0.24,
                    "includeDoor": True, "includeWindow": True, "doorCount": 1, "windowCount": 4,
                    "doorWidth": 2.8, "wallMaterialId": "mat.concrete", "floorMaterialId": "mat.concrete",
                    "roofMaterialId": "mat.stainless_steel", "includeRoof": True,
                },
                "validationRequirements": ["positive_dimensions"],
                "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Build {rw}×{rl}×{rh}m Warehouse Shell"},
            }
        ]
        col_xs = [-rw * 0.28, 0.0, rw * 0.28]
        col_zs = [-rl * 0.25, rl * 0.25]
        c_idx = 0
        for cx in col_xs:
            for cz in col_zs:
                c_idx += 1
                ops_wh.append(
                    {
                        "operationId": f"op_wh_col_{c_idx}",
                        "operationType": "instantiate_asset",
                        "targetNodeIds": [],
                        "targetNames": [f"Structural Column {c_idx}"],
                        "parameters": {
                            "assetSlug": "arch.column",
                            "name": f"Structural Column {c_idx}",
                            "position": {"x": round(cx, 2), "y": 0.16, "z": round(cz, 2)},
                            "parametricConfig": {"height": round(rh - 0.16, 2), "radius": 0.22},
                            "materialId": "mat.stainless_steel",
                        },
                        "validationRequirements": ["asset_available"],
                        "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Structural Column {c_idx}"},
                    }
                )
        return {
            "status": "proposed",
            "interpretation": f"Create parametric {rw}m × {rl}m × {rh}m structural warehouse with concrete envelope, bay door, roof, and {c_idx} steel columns.",
            "candidates": [],
            "operations": ops_wh,
        }

    if "modern exterior" in p_low or ("flat roof" in p_low and "window" in p_low):
        rw, rl, rh = _extract_dimensions_w_l_h(p_low)
        w, l, h = round(rw or 8.0, 2), round(rl or 6.0, 2), round(rh or 3.4, 2)
        return {
            "status": "proposed",
            "interpretation": f"Construct modern {w}m × {l}m × {h}m architectural exterior with flat cantilevered roof and large glazed openings.",
            "candidates": [],
            "operations": [
                {
                    "operationId": "op_mod_ext",
                    "operationType": "create_room",
                    "targetNodeIds": [],
                    "targetNames": ["Modern Exterior"],
                    "parameters": {
                        "width": w, "length": l, "height": h,
                        "includeDoor": True, "includeWindow": True, "doorCount": 1, "windowCount": 4,
                        "includeRoof": True,
                        "wallMaterialId": (style_cfg["wallMaterialId"] if style_cfg else None) or detected_mat_early or "mat.plaster",
                        "floorMaterialId": "mat.stone",
                        "roofMaterialId": "mat.concrete",
                    },
                    "validationRequirements": ["positive_dimensions"],
                    "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": "Build modern exterior with flat roof & large windows"},
                }
            ],
        }

    if ("dining table" in p_low or "table" in p_low) and "chair" in p_low and not any(w in p_low for w in ("room", "bedroom", "living")):
        c_cnt = _extract_word_or_int_count(p_low[p_low.find("table"):], default=4, max_val=10)
        cx, cz = _find_free_floor_spot(nodes, width=2.4, depth=2.0)
        d_ops = _build_dining_set_ops(c_cnt, cx=cx, cz=cz, floor_y=floor_top_y, mat_id=detected_mat_early)
        return {
            "status": "proposed",
            "interpretation": f"Create parametric dining table surrounded by {c_cnt} dining chairs using catalog furniture assets.",
            "candidates": [],
            "operations": d_ops,
        }

    if "kitchen" in p_low and "island" in p_low:
        rw, rl, rh = _extract_dimensions_w_l_h(p_low)
        w, l, h = round(rw or 5.5, 2), round(rl or 4.5, 2), round(rh or 3.0, 2)
        k_ops: list[dict[str, Any]] = [
            {
                "operationId": "op_kit_room",
                "operationType": "create_room",
                "targetNodeIds": [],
                "targetNames": ["Kitchen Space"],
                "parameters": {
                    "width": w, "length": l, "height": h, "includeDoor": True, "includeWindow": True,
                    "doorCount": 1, "windowCount": 2,
                    "wallMaterialId": (style_cfg["wallMaterialId"] if style_cfg else None) or "mat.plaster",
                    "floorMaterialId": (style_cfg["floorMaterialId"] if style_cfg else None) or "mat.ceramic",
                },
                "validationRequirements": ["positive_dimensions"],
                "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Create {w}×{l}m Kitchen"},
            },
            {"operationId": "op_kit_cab1", "operationType": "instantiate_asset", "targetNodeIds": [], "targetNames": ["Counter Cabinet Left"], "parameters": {"assetSlug": "furn.kitchen_cabinet", "name": "Counter Cabinet Left", "position": {"x": -1.35, "y": 0.16, "z": -1.55}}, "validationRequirements": ["asset_available"], "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": "Place Kitchen Cabinet"}},
            {"operationId": "op_kit_oven", "operationType": "instantiate_asset", "targetNodeIds": [], "targetNames": ["Oven"], "parameters": {"assetSlug": "house.oven", "name": "Oven", "position": {"x": -0.2, "y": 0.16, "z": -1.55}}, "validationRequirements": ["asset_available"], "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": "Place Oven"}},
            {"operationId": "op_kit_fridge", "operationType": "instantiate_asset", "targetNodeIds": [], "targetNames": ["Refrigerator"], "parameters": {"assetSlug": "house.refrigerator", "name": "Refrigerator", "position": {"x": 1.15, "y": 0.16, "z": -1.55}}, "validationRequirements": ["asset_available"], "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": "Place Refrigerator"}},
            {"operationId": "op_kit_island", "operationType": "instantiate_asset", "targetNodeIds": [], "targetNames": ["Kitchen Island"], "parameters": {"assetSlug": "furn.cabinet", "name": "Kitchen Island", "position": {"x": 0.0, "y": 0.16, "z": 0.25}, "parametricConfig": {"width": 1.9, "height": 0.92, "depth": 0.9}, "materialId": "mat.marble"}, "validationRequirements": ["asset_available"], "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": "Place central Kitchen Island"}},
        ]
        return {
            "status": "proposed",
            "interpretation": "Create kitchen room with perimeter cabinets, refrigerator, oven, and central marble island with clear walkways.",
            "candidates": [],
            "operations": k_ops,
        }

    if ("workstation" in p_low or "workstations" in p_low) and re.search(r"\b(make|create|build|design)\b", p_low):
        ws_cnt = _extract_word_or_int_count(p_low, default=2, max_val=6)
        w = max(4.2, ws_cnt * 2.1)
        off_ops: list[dict[str, Any]] = [
            {
                "operationId": "op_off_room",
                "operationType": "create_room",
                "targetNodeIds": [],
                "targetNames": ["Office Space"],
                "parameters": {
                    "width": w, "length": 3.8, "height": 2.9, "includeDoor": True, "includeWindow": True,
                    "doorCount": 1, "windowCount": 2,
                    "wallMaterialId": (style_cfg["wallMaterialId"] if style_cfg else None) or "mat.color_white",
                    "floorMaterialId": (style_cfg["floorMaterialId"] if style_cfg else None) or "mat.light_oak",
                },
                "validationRequirements": ["positive_dimensions"],
                "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Create {w}×3.8m Office"},
            }
        ]
        for i in range(ws_cnt):
            sx = round((i - (ws_cnt - 1) * 0.5) * 1.95, 2)
            off_ops.append({"operationId": f"op_ws_desk_{i}", "operationType": "instantiate_asset", "targetNodeIds": [], "targetNames": [f"Workstation Desk {i+1}"], "parameters": {"assetSlug": "furn.desk", "name": f"Workstation Desk {i+1}", "position": {"x": sx, "y": 0.16, "z": -0.75}}, "validationRequirements": ["asset_available"], "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Place Desk {i+1}"}})
            off_ops.append({"operationId": f"op_ws_chair_{i}", "operationType": "instantiate_asset", "targetNodeIds": [], "targetNames": [f"Office Chair {i+1}"], "parameters": {"assetSlug": "furn.office_chair", "name": f"Office Chair {i+1}", "position": {"x": sx, "y": 0.16, "z": 0.1}, "rotationYDeg": 180.0}, "validationRequirements": ["asset_available"], "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Place Chair {i+1}"}})
        return {
            "status": "proposed",
            "interpretation": f"Create office room equipped with {ws_cnt} paired desk-and-chair workstations.",
            "candidates": [],
            "operations": off_ops,
        }

    # 0C. Non-destructive Style Transformation on Existing Room ("Make this room more minimal", "Apply Scandinavian style")
    if style_cfg and nodes and not re.search(r"\b(create|build|new)\b", p_low):
        style_ops: list[dict[str, Any]] = []
        for n in nodes:
            if n.get("nodeType") != "mesh":
                continue
            slug = str(n.get("librarySlug") or "")
            nl = str(n.get("name") or "").lower()
            mat_id: str | None = None
            if slug in ("arch.wall", "arch.interior_wall") or "wall" in nl:
                mat_id = style_cfg["wallMaterialId"]
            elif slug == "arch.floor" or "floor" in nl:
                mat_id = style_cfg["floorMaterialId"]
            elif slug.startswith("furn.") and not (n.get("materialOverrides") or {}).get("baseColorHex"):
                mat_id = style_cfg["furnitureMaterialId"]
            if mat_id:
                style_ops.append(
                    {
                        "operationId": f"op_style_{len(style_ops) + 1}",
                        "operationType": "apply_material",
                        "targetNodeIds": [str(n["id"])],
                        "targetNames": [n["name"]],
                        "parameters": {"materialId": mat_id, "slotName": "all"},
                        "validationRequirements": ["target_exists", "material_exists"],
                        "previewRequirement": {"required": True, "previewKind": "material_diff", "summary": f"Style '{n['name']}' with {mat_id}"},
                    }
                )
        if style_ops:
            style_ops.append(
                {
                    "operationId": "op_style_meta",
                    "operationType": "update_scene_properties",
                    "targetNodeIds": [],
                    "targetNames": ["Scene Style"],
                    "parameters": {"metadata": {"projectStyle": {"styleName": style_cfg["label"], "palette": style_cfg["palette"]}}},
                    "validationRequirements": [],
                    "previewRequirement": {"required": True, "previewKind": "material_diff", "summary": f"Apply '{style_cfg['label']}' style theme"},
                }
            )
            return {
                "status": "proposed",
                "interpretation": f"Restyle existing scene cleanly to '{style_cfg['label']}' ({style_cfg['description']}) while preserving layout and object positions.",
                "candidates": [],
                "operations": style_ops,
            }

    # 0D. Conversational Relative & Selection-Aware Edits
    # Percentage scaling: "make this object approximately 20 percent smaller"
    m_pct = re.search(r"(\d+(?:\.\d+)?)\s*(?:%|percent)\s*(smaller|larger|bigger)", p_low)
    if m_pct and (selected_nodes or nodes):
        pct = max(5.0, min(80.0, float(m_pct.group(1))))
        is_smaller = m_pct.group(2) == "smaller"
        factor = (1.0 - pct / 100.0) if is_smaller else (1.0 + pct / 100.0)
        targets = selected_nodes or [nodes[0]]
        t0 = targets[0]
        cur_xf = t0.get("transform") or {}
        cur_s = dict(cur_xf.get("scale") or {"x": 1.0, "y": 1.0, "z": 1.0})
        new_s = {k: round(float(cur_s.get(k, 1.0)) * factor, 4) for k in ("x", "y", "z")}
        return {
            "status": "proposed",
            "interpretation": f"Scale selected '{t0['name']}' by {round(factor * 100, 1)}% ({'smaller' if is_smaller else 'larger'}) on this instance only.",
            "candidates": [],
            "operations": [
                {
                    "operationId": "op_pct_scale",
                    "operationType": "transform_object",
                    "targetNodeIds": [str(t0["id"])],
                    "targetNames": [t0["name"]],
                    "parameters": {"transform": {"translation": cur_xf.get("translation") or {"x": 0, "y": 0, "z": 0}, "rotation": cur_xf.get("rotation") or {"x": 0, "y": 0, "z": 0, "w": 1}, "scale": new_s}},
                    "validationRequirements": ["target_exists"],
                    "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Resize '{t0['name']}' by {pct:.0f}%"},
                }
            ],
        }

    # Matching companion / duplicate chairs ("Create a matching bedside table", "Duplicate these chairs")
    if any(w in p_low for w in ("duplicate these", "matching bedside", "matching chair", "matching table", "duplicate this")):
        targets = list(selected_nodes)
        if not targets:
            for term in ("chair", "bedside", "nightstand", "table", "sofa", "lamp"):
                if term in p_low:
                    targets = _match_scene_nodes_by_term(nodes, term)
                    if targets:
                        break
        if targets:
            return {
                "status": "proposed",
                "interpretation": f"Duplicate {len(targets)} item(s) ({', '.join(t['name'] for t in targets)}) cleanly at offset spacing.",
                "candidates": [],
                "operations": [
                    {
                        "operationId": "op_dup_multi",
                        "operationType": "duplicate_object",
                        "targetNodeIds": [str(t["id"]) for t in targets],
                        "targetNames": [t["name"] for t in targets],
                        "parameters": {"offset": {"x": 1.1, "y": 0.0, "z": 0.0}},
                        "validationRequirements": ["target_exists"],
                        "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Duplicate {', '.join(t['name'] for t in targets)}"},
                    }
                ],
            }

    # Opposite side of room / move furniture farther from walls
    if ("opposite side" in p_low or "opposite wall" in p_low) and nodes:
        t_targets = list(selected_nodes)
        if not t_targets:
            for term in ("wardrobe", "sofa", "desk", "table", "bed", "cabinet"):
                if term in p_low:
                    t_targets = _match_scene_nodes_by_term(nodes, term)
                    if t_targets:
                        break
        if t_targets:
            t0 = t_targets[0]
            xf = t0.get("transform") or {}
            tr = dict(xf.get("translation") or {"x": 0.0, "y": 0.16, "z": 0.0})
            nx = round(-float(tr.get("x", 0.0)), 3)
            nz = round(-float(tr.get("z", 0.0)), 3) if abs(float(tr.get("x", 0.0))) < 0.25 else round(float(tr.get("z", 0.0)), 3)
            return {
                "status": "proposed",
                "interpretation": f"Relocate '{t0['name']}' to the opposite side of the room ({nx}, {nz}).",
                "candidates": [],
                "operations": [
                    {
                        "operationId": "op_opp_side",
                        "operationType": "transform_object",
                        "targetNodeIds": [str(t0["id"])],
                        "targetNames": [t0["name"]],
                        "parameters": {"transform": {"translation": {"x": nx, "y": float(tr.get("y", 0.16)), "z": nz}, "rotation": xf.get("rotation") or {"x": 0, "y": 0, "z": 0, "w": 1}, "scale": xf.get("scale") or {"x": 1, "y": 1, "z": 1}}},
                        "validationRequirements": ["target_exists"],
                        "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Move '{t0['name']}' to opposite side"},
                    }
                ],
            }

    if "farther from" in p_low and "wall" in p_low and nodes:
        furn_nodes = [
            n for n in nodes
            if n.get("nodeType") == "mesh" and not str(n.get("librarySlug") or "").startswith("arch.")
        ]
        if furn_nodes:
            nudge_ops = []
            for idx, fn in enumerate(furn_nodes):
                xf = fn.get("transform") or {}
                tr = dict(xf.get("translation") or {"x": 0.0, "y": 0.16, "z": 0.0})
                px, pz = float(tr.get("x", 0.0)), float(tr.get("z", 0.0))
                nx = round(px * 0.82, 3)
                nz = round(pz * 0.82, 3)
                nudge_ops.append(
                    {
                        "operationId": f"op_nudge_{idx}",
                        "operationType": "transform_object",
                        "targetNodeIds": [str(fn["id"])],
                        "targetNames": [fn["name"]],
                        "parameters": {"transform": {"translation": {"x": nx, "y": float(tr.get("y", 0.16)), "z": nz}, "rotation": xf.get("rotation") or {"x": 0, "y": 0, "z": 0, "w": 1}, "scale": xf.get("scale") or {"x": 1, "y": 1, "z": 1}}},
                        "validationRequirements": ["target_exists"],
                        "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Nudge '{fn['name']}' inward away from walls"},
                    }
                )
            return {
                "status": "proposed",
                "interpretation": f"Repositioned {len(furn_nodes)} furniture items slightly inward away from perimeter walls.",
                "candidates": [],
                "operations": nudge_ops,
            }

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

    # 4. Selected or Named Parametric / Dimension Edit ("increase its height to 3.5 metres", "make the table wider", "Increase the room width to 6 metres")
    if any(w in p_low for w in ("height", "wider", "width", "taller", "shorter", "length", "longer", "thicker", "thickness", "resize")):
        m_num = re.search(r"(\d+(?:\.\d+)?)\s*(?:m|meter|meters|metre|metres)?", p_low)
        explicit_num = float(m_num.group(1)) if m_num else None

        # Multi-node room envelope resize ("Increase the room width to 6 metres")
        if "room" in p_low and explicit_num is not None and nodes:
            floor_nodes = [n for n in nodes if str(n.get("librarySlug") or "") == "arch.floor" or "floor slab" in str(n.get("name") or "").lower()]
            wall_nodes = [n for n in nodes if str(n.get("librarySlug") or "") in ("arch.wall", "arch.interior_wall")]
            if floor_nodes or wall_nodes:
                resize_ops: list[dict[str, Any]] = []
                want_length_axis = ("length" in p_low or "longer" in p_low or "depth" in p_low) and "width" not in p_low
                target_dim = round(max(1.8, min(40.0, explicit_num)), 3)
                th_est = 0.18
                for wn in wall_nodes:
                    th_est = float((wn.get("parametricConfig") or {}).get("thickness", 0.18))
                    break

                for fn in floor_nodes:
                    f_cfg = dict(fn.get("parametricConfig") or {})
                    f_key = "width" if want_length_axis else "length"
                    resize_ops.append(
                        {
                            "operationId": f"op_room_floor_{len(resize_ops) + 1}",
                            "operationType": "update_parameters",
                            "targetNodeIds": [str(fn["id"])],
                            "targetNames": [fn["name"]],
                            "parameters": {"parametricConfig": {f_key: target_dim}},
                            "validationRequirements": ["target_exists", "positive_dimensions"],
                            "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Resize '{fn['name']}' {f_key} to {target_dim}m"},
                        }
                    )

                for wn in wall_nodes:
                    w_name = str(wn.get("name") or "").lower()
                    w_xf = dict(wn.get("transform") or {})
                    w_tr = dict(w_xf.get("translation") or {"x": 0.0, "y": 0.16, "z": 0.0})
                    w_rot = dict(w_xf.get("rotation") or {"x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0})
                    w_sc = dict(w_xf.get("scale") or {"x": 1.0, "y": 1.0, "z": 1.0})
                    # Identify X-aligned walls (North/South or rot y ~ 0) vs Z-aligned walls (East/West)
                    qy = abs(float(w_rot.get("y", 0.0)))
                    is_ew_wall = ("east" in w_name or "west" in w_name) or (0.45 < qy < 0.92 and "north" not in w_name and "south" not in w_name)
                    if not want_length_axis:
                        if not is_ew_wall:
                            resize_ops.append(
                                {
                                    "operationId": f"op_room_w_{len(resize_ops) + 1}",
                                    "operationType": "update_parameters",
                                    "targetNodeIds": [str(wn["id"])],
                                    "targetNames": [wn["name"]],
                                    "parameters": {"parametricConfig": {"length": target_dim}},
                                    "validationRequirements": ["target_exists", "positive_dimensions"],
                                    "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Resize '{wn['name']}' to {target_dim}m"},
                                }
                            )
                        else:
                            sign_x = -1.0 if ("west" in w_name or float(w_tr.get("x", 0.0)) < 0.0) else 1.0
                            new_tr = {**w_tr, "x": round(sign_x * (target_dim * 0.5 - th_est * 0.5), 4)}
                            resize_ops.append(
                                {
                                    "operationId": f"op_room_shift_{len(resize_ops) + 1}",
                                    "operationType": "transform_object",
                                    "targetNodeIds": [str(wn["id"])],
                                    "targetNames": [wn["name"]],
                                    "parameters": {"transform": {"translation": new_tr, "rotation": w_rot, "scale": w_sc}},
                                    "validationRequirements": ["target_exists"],
                                    "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Reposition '{wn['name']}' for {target_dim}m room width"},
                                }
                            )
                    else:
                        if is_ew_wall:
                            resize_ops.append(
                                {
                                    "operationId": f"op_room_w_{len(resize_ops) + 1}",
                                    "operationType": "update_parameters",
                                    "targetNodeIds": [str(wn["id"])],
                                    "targetNames": [wn["name"]],
                                    "parameters": {"parametricConfig": {"length": max(0.8, round(target_dim - 2.0 * th_est, 3))}},
                                    "validationRequirements": ["target_exists", "positive_dimensions"],
                                    "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Resize '{wn['name']}' for {target_dim}m room length"},
                                }
                            )
                        else:
                            sign_z = -1.0 if ("north" in w_name or float(w_tr.get("z", 0.0)) < 0.0) else 1.0
                            new_tr = {**w_tr, "z": round(sign_z * (target_dim * 0.5 - th_est * 0.5), 4)}
                            resize_ops.append(
                                {
                                    "operationId": f"op_room_shift_{len(resize_ops) + 1}",
                                    "operationType": "transform_object",
                                    "targetNodeIds": [str(wn["id"])],
                                    "targetNames": [wn["name"]],
                                    "parameters": {"transform": {"translation": new_tr, "rotation": w_rot, "scale": w_sc}},
                                    "validationRequirements": ["target_exists"],
                                    "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Reposition '{wn['name']}' for {target_dim}m room length"},
                                }
                            )

                if resize_ops:
                    axis_label = "length" if want_length_axis else "width"
                    return {
                        "status": "proposed",
                        "interpretation": f"Update room {axis_label} to {target_dim}m across floor slab and perimeter walls.",
                        "candidates": [],
                        "operations": resize_ops,
                    }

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

    # 6. Replace object with another catalog variant/asset ("Replace the existing dining table with a round wooden table")
    if re.search(r"\breplace\b", p_low):
        m_rep = re.search(r"replace\s+(?:the\s+(?:existing\s+)?)?([a-z\s]+?)(?:\s+with\s+(?:a\s+|an\s+|the\s+)?([a-z0-9\s\-]+))?$", p_low)
        src_term = (m_rep.group(1) if m_rep else "sofa").strip()
        dst_term = (m_rep.group(2) if m_rep and m_rep.group(2) else src_term).strip()
        matches = selected_nodes or _match_scene_nodes_by_term(nodes, src_term)
        cat_hits = retrieve_catalog_assets(dst_term, catalog, limit=2, reusable_components=reusable)
        if matches and cat_hits:
            t0 = matches[0]
            chosen = cat_hits[0]
            rep_mat = _detect_material_id(dst_term) or detected_mat_early
            return {
                "status": "proposed",
                "interpretation": f"Replace '{t0['name']}' cleanly in-place with catalog asset '{chosen['name']}'.",
                "candidates": [],
                "operations": [
                    {
                        "operationId": "op_rep_inplace",
                        "operationType": "replace_object",
                        "targetNodeIds": [str(t0["id"])],
                        "targetNames": [t0["name"]],
                        "parameters": {
                            "assetSlug": chosen["slug"],
                            **({"assetDefinitionId": chosen["id"]} if chosen in reusable else {}),
                            "name": chosen["name"],
                            "preserveMaterial": rep_mat is None,
                            **({"materialId": rep_mat} if rep_mat else {}),
                        },
                        "validationRequirements": ["target_exists", "asset_available"],
                        "previewRequirement": {"required": True, "previewKind": "scene_diff", "summary": f"Replace '{t0['name']}' with '{chosen['name']}'"},
                    }
                ],
            }

    # Determine whether prompt explicitly requests creating a room envelope before wall-opening rule runs.
    dim_w, dim_l, dim_h = _extract_dimensions_w_l_h(p_low)
    has_explicit_room_dims = dim_w is not None or dim_l is not None
    is_open_plan_combo = ("open-plan" in p_low or "open plan" in p_low) or (
        "kitchen" in p_low and "living room" in p_low
    )
    is_room_or_walls = bool(
        re.search(r"\b(room|bedroom|living room|kitchen|bathroom|dining room|home office|studio|4 walls|four walls)\b", p_low)
        and re.search(r"\b(create|build|make|design|construct|add)\b", p_low)
        and (
            is_open_plan_combo
            or has_explicit_room_dims
            or not any(k in p_low for k in ("living room", "bedroom", "kitchen", "bathroom", "dining room", "home office", "studio"))
        )
    )

    # 7. Parametric Wall Openings ("add two windows to the north wall", "Add a 1 metre door on the eastern wall", "add an opening to the west wall")
    if (
        not is_room_or_walls
        and any(w in p_low for w in ("window", "windows", "door", "doors", "opening", "pass-through", "archway"))
        and any(w in p_low for w in ("add", "cut", "carve", "put", "place", "along", "wall", "north", "south", "east", "west"))
    ):
        parametric_walls = [
            n for n in (selected_nodes or nodes)
            if str(n.get("librarySlug") or "") in ("arch.wall", "arch.interior_wall")
        ]
        if parametric_walls:
            def _wall_pos(w_node: dict[str, Any]) -> tuple[float, float]:
                tr = (w_node.get("transform") or {}).get("translation") or {}
                return float(tr.get("x", 0.0)), float(tr.get("z", 0.0))

            target_wall: dict[str, Any] | None = None
            if any(k in p_low for k in ("north", "northern")):
                by_name = [w for w in parametric_walls if "north" in str(w.get("name") or "").lower()]
                target_wall = by_name[0] if by_name else min(parametric_walls, key=lambda w: _wall_pos(w)[1])
            elif any(k in p_low for k in ("south", "southern")):
                by_name = [w for w in parametric_walls if "south" in str(w.get("name") or "").lower()]
                target_wall = by_name[0] if by_name else max(parametric_walls, key=lambda w: _wall_pos(w)[1])
            elif any(k in p_low for k in ("east", "eastern")):
                by_name = [w for w in parametric_walls if "east" in str(w.get("name") or "").lower()]
                target_wall = by_name[0] if by_name else max(parametric_walls, key=lambda w: _wall_pos(w)[0])
            elif any(k in p_low for k in ("west", "western")):
                by_name = [w for w in parametric_walls if "west" in str(w.get("name") or "").lower()]
                target_wall = by_name[0] if by_name else min(parametric_walls, key=lambda w: _wall_pos(w)[0])
            else:
                target_wall = max(parametric_walls, key=lambda w: float((w.get("parametricConfig") or {}).get("length", 3.0)))

            w_cfg = target_wall.get("parametricConfig") or {}
            w_len = float(w_cfg.get("length") or 4.0)
            is_opening = any(k in p_low for k in ("pass-through", "archway")) or (
                "opening" in p_low and "door" not in p_low and "window" not in p_low
            )
            is_door = ("door" in p_low or "doors" in p_low) and "window" not in p_low and not is_opening
            op_kind = "opening" if is_opening else ("door" if is_door else "window")
            count = 2 if re.search(r"\b(two|2|pair)\b", p_low) else (3 if re.search(r"\b(three|3)\b", p_low) else 1)

            m_open_w = re.search(r"(\d+(?:\.\d+)?)\s*(?:m|meter|meters|metre|metres)\b", p_low)
            explicit_open_w = float(m_open_w.group(1)) if m_open_w else None
            default_w = 0.96 if is_door else (1.1 if is_opening else min(1.35, max(0.8, (w_len - 0.8) / max(1, count) * 0.65)))
            open_w = min(max(0.4, w_len - 0.35), max(0.45, explicit_open_w)) if explicit_open_w else default_w
            open_h = 2.1 if (is_door or is_opening) else 1.2
            sill_h = 0.0 if (is_door or is_opening) else 0.9

            existing_ops = list(w_cfg.get("openings") or [])
            pad = 0.14
            usable_min = -w_len * 0.5 + pad
            usable_max = w_len * 0.5 - pad
            occupied_spans = sorted(
                (float(eo.get("xOffset", 0.0)) - float(eo.get("width", 1.0)) * 0.5 - pad,
                 float(eo.get("xOffset", 0.0)) + float(eo.get("width", 1.0)) * 0.5 + pad)
                for eo in existing_ops
            )
            free_gaps: list[tuple[float, float]] = []
            cursor = usable_min
            for occ_l, occ_r in occupied_spans:
                if occ_l - cursor >= 0.45:
                    free_gaps.append((cursor, occ_l))
                cursor = max(cursor, occ_r)
            if usable_max - cursor >= 0.45:
                free_gaps.append((cursor, usable_max))

            placed_slots: list[tuple[float, float]] = []  # (xOffset, width)
            if free_gaps:
                remaining = count
                # Distribute slots across largest available gaps proportionally
                gaps_sorted = sorted(free_gaps, key=lambda g: g[1] - g[0], reverse=True)
                for g_idx, (gl, gr) in enumerate(gaps_sorted):
                    if remaining <= 0:
                        break
                    span = gr - gl
                    take = min(remaining, max(1, round(remaining * (span / max(0.5, sum(b - a for a, b in gaps_sorted[g_idx:]))))))
                    slot_w = min(open_w, max(0.45, (span - pad * max(0, take - 1)) / take * 0.9))
                    step = span / take
                    for k in range(take):
                        cx = round(gl + step * (k + 0.5), 3)
                        placed_slots.append((cx, round(slot_w, 3)))
                    remaining -= take

            if not placed_slots:
                fallback_offsets = (
                    [round((i - (count - 1) / 2.0) * (w_len / (count + 0.5)), 3) for i in range(count)]
                    if count > 1
                    else [0.0]
                )
                placed_slots = [(cx, round(open_w, 3)) for cx in fallback_offsets]

            ops = []
            for idx, (x_off, slot_w) in enumerate(placed_slots):
                ops.append(
                    {
                        "operationId": f"op_open_{idx}",
                        "operationType": "add_wall_opening",
                        "targetNodeIds": [str(target_wall["id"])],
                        "targetNames": [target_wall["name"]],
                        "parameters": {
                            "type": op_kind,
                            "xOffset": x_off,
                            "sillHeight": sill_h,
                            "width": slot_w,
                            "height": open_h,
                            "panes": 2,
                        },
                        "validationRequirements": ["target_exists", "opening_fits_wall"],
                        "previewRequirement": {
                            "required": True,
                            "previewKind": "scene_diff",
                            "summary": f"Carve {round(open_w, 2)}m {op_kind} opening in '{target_wall['name']}'",
                        },
                    }
                )
            return {
                "status": "proposed",
                "interpretation": f"Carve {count} parametric {round(open_w, 2)}m {op_kind} opening(s) along '{target_wall['name']}'.",
                "candidates": [],
                "operations": ops,
            }

    # 8. Parametric Room / 4 Walls / Dimensioned Interior Room Creation
    if is_room_or_walls:
        default_w = 7.5 if is_open_plan_combo else 5.0
        default_l = 5.0 if is_open_plan_combo else 4.0
        room_w = round(max(1.5, min(40.0, dim_w or default_w)), 3)
        room_l = round(max(1.5, min(40.0, dim_l or default_l)), 3)
        room_h = round(max(1.8, min(12.0, dim_h or 3.0)), 3)
        wall_thickness = 0.18
        has_window_kw = "window" in p_low
        has_door_kw = "door" in p_low
        window_count = (
            _extract_feature_count(p_low, "window", default_if_present=1, max_count=6)
            if has_window_kw
            else (2 if is_open_plan_combo else (1 if ("bedroom" in p_low or "living room" in p_low) else 0))
        )
        door_count = (
            _extract_feature_count(p_low, "door", default_if_present=1, max_count=4)
            if has_door_kw
            else (1 if (is_open_plan_combo or "bedroom" in p_low or "living room" in p_low) else 0)
        )
        furnish_prompt = p_low
        if is_open_plan_combo and not any(k in p_low for k in ("sofa", "cabinet", "sink", "stove")):
            furnish_prompt = f"{p_low} sofa coffee table kitchen cabinet sink stove"
        elif "bedroom" in p_low and "bed" not in p_low:
            furnish_prompt = f"{p_low} bed nightstand lamp"
        elif "living room" in p_low and not any(k in p_low for k in ("sofa", "couch", "table")):
            furnish_prompt = f"{p_low} sofa coffee table"

        furniture_ops, furniture_names = _extract_room_furniture_ops(
            furnish_prompt,
            catalog,
            room_w=room_w,
            room_l=room_l,
            wall_thickness=wall_thickness,
            floor_top_y=0.16,
            detected_mat=detected_mat,
        )
        wall_mat = (style_cfg["wallMaterialId"] if style_cfg else None) or ("mat.plaster" if not detected_mat else "mat.plaster")
        floor_mat = (style_cfg["floorMaterialId"] if style_cfg else None) or (detected_mat if detected_mat and "floor" in p_low else "mat.light_oak")
        # Keep explicit wall material when user didn't only ask for oak flooring
        if detected_mat and "floor" not in p_low:
            wall_mat = detected_mat
        ops_out: list[dict[str, Any]] = [
            {
                "operationId": "op_create_room",
                "operationType": "create_room",
                "targetNodeIds": [],
                "targetNames": ["Parametric Room"],
                "parameters": {
                    "width": room_w,
                    "length": room_l,
                    "height": room_h,
                    "wallThickness": wall_thickness,
                    "includeDoor": door_count > 0,
                    "includeWindow": window_count > 0,
                    "doorCount": door_count,
                    "windowCount": window_count,
                    "wallMaterialId": wall_mat,
                    "floorMaterialId": floor_mat,
                },
                "validationRequirements": ["positive_dimensions"],
                "previewRequirement": {
                    "required": True,
                    "previewKind": "scene_diff",
                    "summary": (
                        f"Create {room_w}m × {room_l}m × {room_h}m room "
                        f"(floor, 4 walls, {window_count} window(s), {door_count} door(s))"
                    ),
                },
            }
        ]
        ops_out.extend(furniture_ops)
        extra_desc = f", plus {', '.join(furniture_names)}" if furniture_names else ""
        return {
            "status": "proposed",
            "interpretation": (
                f"Architectural plan: create parametric {room_w}m × {room_l}m × {room_h}m room "
                f"with floor slab, 4 corner-aligned walls, {window_count} window(s), {door_count} door(s){extra_desc}."
            ),
            "candidates": [],
            "operations": ops_out,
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
        matches = retrieve_catalog_assets(text, catalog, limit=3, reusable_components=reusable)
        if matches:
            chosen = matches[0]
            dd = chosen.get("defaultDimensions") or {}
            cx, cz = _find_free_floor_spot(nodes, width=float(dd.get("width", 1.2)), depth=float(dd.get("depth", 1.2)))
            params_out: dict[str, Any] = {
                "assetSlug": chosen["slug"],
                **({"assetDefinitionId": chosen["id"]} if chosen in reusable else {}),
                "name": chosen["name"],
                "position": {"x": cx, "y": floor_top_y, "z": cz},
            }
            if detected_mat:
                params_out["materialId"] = detected_mat
            if "grey" in p_low or "gray" in p_low:
                params_out["materialOverrides"] = {"baseColorHex": "#94a3b8", "roughness": 0.72}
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
