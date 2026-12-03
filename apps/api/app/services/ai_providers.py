from __future__ import annotations

import copy
import json
import math
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.config import Settings
from app.core.errors import AppError

COLOR_KEYWORDS: dict[str, list[float]] = {
    "red": [0.88, 0.20, 0.20],
    "crimson": [0.78, 0.14, 0.22],
    "orange": [0.92, 0.52, 0.14],
    "amber": [0.94, 0.65, 0.12],
    "yellow": [0.93, 0.82, 0.22],
    "green": [0.18, 0.72, 0.40],
    "emerald": [0.10, 0.66, 0.46],
    "cyan": [0.22, 0.74, 0.97],
    "blue": [0.22, 0.48, 0.92],
    "navy": [0.13, 0.22, 0.44],
    "slate": [0.34, 0.42, 0.52],
    "purple": [0.62, 0.36, 0.90],
    "white": [0.94, 0.94, 0.94],
    "cream": [0.93, 0.90, 0.82],
    "beige": [0.84, 0.78, 0.68],
    "gray": [0.55, 0.58, 0.64],
    "grey": [0.55, 0.58, 0.64],
    "black": [0.14, 0.16, 0.19],
    "charcoal": [0.20, 0.22, 0.26],
    "brown": [0.48, 0.30, 0.17],
    "wood": [0.56, 0.35, 0.19],
    "oak": [0.64, 0.43, 0.24],
    "walnut": [0.34, 0.21, 0.13],
    "terracotta": [0.74, 0.34, 0.23],
    "brick": [0.66, 0.26, 0.20],
    "gold": [0.84, 0.68, 0.28],
    "silver": [0.76, 0.79, 0.83],
    "glass": [0.36, 0.74, 0.94],
}

ELEMENT_KEYWORDS: list[tuple[str, str, str]] = [
    ("garage door", "garage_door", "Garage Door"),
    ("double door", "double_door", "Double Entry Door"),
    ("third floor", "floor", "Third Floor Story"),
    ("second floor", "floor", "Second Floor Story"),
    ("extra floor", "floor", "Additional Floor"),
    ("one more floor", "floor", "Additional Floor"),
    ("floor", "floor", "Additional Floor"),
    ("storey", "floor", "Additional Story"),
    ("story", "floor", "Additional Story"),
    ("penthouse", "floor", "Penthouse Story"),
    ("room", "room", "Room Extension"),
    ("extension", "extension", "Building Extension"),
    ("terrace", "terrace", "Roof Terrace"),
    ("pool", "pool", "Swimming Pool"),
    ("windows", "window", "Window"),
    ("window", "window", "Window"),
    ("doors", "door", "Door"),
    ("door", "door", "Entry Door"),
    ("balcony", "balcony", "Front Balcony"),
    ("railing", "railing", "Glass Railing"),
    ("pergola", "pergola", "Pergola"),
    ("canopy", "canopy", "Entry Canopy"),
    ("roof", "roof", "Roof Overhang"),
    ("wall", "wall", "Accent Wall"),
    ("pillars", "pillar", "Architectural Pillar"),
    ("pillar", "pillar", "Architectural Pillar"),
    ("column", "column", "Architectural Column"),
    ("stairs", "stairs", "Entry Stairs"),
    ("steps", "stairs", "Entry Steps"),
    ("planter", "planter", "Planter Box"),
    ("slab", "slab", "Terrace Slab"),
    ("table", "table", "Table"),
    ("chair", "chair", "Chair"),
    ("sofa", "sofa", "Sofa"),
    ("cylinder", "cylinder", "Cylinder"),
    ("sphere", "sphere", "Sphere"),
    ("cone", "cone", "Cone"),
    ("cube", "box", "Block"),
    ("box", "box", "Block"),
]

SYSTEM_PROMPT = """You are STARK INTERFACE's live 3D architectural and spatial design editing interpreter.
You NEVER execute code directly. You MUST respond ONLY with a valid JSON object matching this exact schema:
{
  "status": "proposed" | "needs_clarification",
  "interpretation": "concise technical explanation of what was added or edited",
  "candidates": [{"nodeId": "uuid", "name": "string", "nodeType": "string", "score": 0.9, "reason": "string"}],
  "operations": [
    {
      "operationType": "select_object" | "delete_segment" | "transform_node" | "crop_region" | "hide_node" | "show_node" | "merge_segments" | "split_segment" | "recolor_region" | "measure_distance" | "create_annotation" | "denoise_region" | "add_object" | "duplicate_node" | "rename_node" | "create_object" | "instantiate_asset" | "create_group" | "transform_object" | "update_parameters" | "apply_material" | "delete_object" | "duplicate_object" | "group_objects" | "align_objects" | "create_parametric_wall" | "create_room" | "add_wall_opening" | "create_layout" | "update_scene_properties",
      "targetNodeIds": ["uuid"],
      "targetNames": ["string"],
      "parameters": {},
      "validationRequirements": ["target_exists"],
      "previewRequirement": {"required": true, "previewKind": "scene_diff", "summary": "string"}
    }
  ]
}
CRITICAL DESIGN RULES:
- When the user asks to ADD, CREATE, BUILD, or PLACE 3D elements (e.g. an extra floor/story, room, extension, terrace, pool, windows, doors, garage doors, walls, roofs, balconies, railings, pillars, stairs, canopies, pergolas, planters, tables, chairs, sofas, boxes, cylinders, spheres), ALWAYS propose one or more "add_object" operations directly! NEVER say the system cannot create new geometry.
- IMPORTANT for adding floors / stories ("add one more floor", "add another story", "add third floor", "add penthouse"): ALWAYS use "kind": "floor" (or "story") with "placement": "roof" — NEVER use "kind": "slab" or place it at y=0!
- Do NOT hardcode "dimensions" unless the user specifies exact numbers in their prompt — omit "dimensions" so STARK automatically sizes windows, doors, floors, balconies, and roofs proportionally to the building!
- For "add_object", attach targetNodeIds=[primary building/object nodeId] (if one exists) or [] (if scene has 0 nodes — NEVER put sceneId or projectId in targetNodeIds!), and supply parameters:
  {
    "kind": "floor"|"story"|"room"|"extension"|"terrace"|"pool"|"window"|"door"|"double_door"|"garage_door"|"wall"|"roof"|"balcony"|"railing"|"pillar"|"stairs"|"canopy"|"pergola"|"slab"|"planter"|"table"|"chair"|"sofa"|"box"|"cylinder"|"sphere"|"cone",
    "name": "Descriptive Element Name",
    "placement": "front_ground"|"front_upper"|"front_upper_left"|"front_upper_right"|"front_left"|"front_right"|"back"|"left_wall"|"right_wall"|"roof"|"center",
    "colorRgb": [r, g, b],
    "materialStyle": "glass"|"wood"|"oak"|"walnut"|"metal"|"steel"|"stone"|"concrete"|"plaster"|"fabric",
    "panes": 2,
    "variant": "modern"|"double"|"gabled"|"flat"|"round"
  }
  Optional "dimensions": {"width": w, "height": h, "depth": d} and "position": {"x": x, "y": y, "z": z} ONLY when user explicitly gives dimensions or coordinates.
  For composite prompts like "add windows and doors", emit multiple add_object operations (e.g. Left Upper Window, Right Upper Window, Front Entry Door) using placement hints ("front_upper_left", "front_upper_right", "front_ground").
- "duplicate_node": parameters={"newName": "string", "offset": {"x": 1.5, "y": 0, "z": 0}}
- "rename_node": parameters={"newName": "string"}
- "recolor_region" (works on BOTH point_cloud and mesh nodes!): parameters={"colorRgb": [r, g, b]} (floats 0..1)
- "transform_node": parameters={"dx":0,"dy":0,"dz":0,"scaleFactor":1,"scaleX":1,"scaleY":1,"scaleZ":1,"rotateDegY":0} OR {"transform": {"translation":..., "rotation":..., "scale":...}}.
- When the user says "remaining", "other walls", "all walls", or refers to multiple nodes, emit ONE operation per matching targetNodeId (e.g., separate transform_node ops for Back Wall, Left Wall, Right Wall) rather than stopping after 1 node!
- CONTEXT WINDOW MEMORY: Use recentConversation, recentExecutedActions, lastAction, and lastModifiedNodeIds so short follow-ups like "again", "repeat", "same", "make them wood", "move it up 1m", or "do the rest" work immediately without forcing the user to repeat previous parameters or targets!
- "select_object" / "hide_node" / "show_node" / "delete_segment" / "merge_segments" / "split_segment" / "measure_distance": parameters={}
- "denoise_region": parameters={"nbNeighbors": 16, "stdRatio": 1.6}
- "create_annotation": parameters={"label": "string", "note": "string", "position": {"x":0,"y":0,"z":0}}
"""


def _parse_color_rgb(raw: Any) -> list[float] | None:
    if isinstance(raw, (list, tuple)) and len(raw) == 3:
        vals = [float(c) for c in raw]
        if max(vals) > 1.0:
            vals = [c / 255.0 for c in vals]
        return [round(max(0.0, min(1.0, c)), 4) for c in vals]
    if isinstance(raw, str):
        s = raw.strip().lower()
        if s.startswith("#") and len(s) == 7:
            try:
                return [
                    round(int(s[1:3], 16) / 255.0, 4),
                    round(int(s[3:5], 16) / 255.0, 4),
                    round(int(s[5:7], 16) / 255.0, 4),
                ]
            except ValueError:
                return None
        for cname, rgb in COLOR_KEYWORDS.items():
            if cname in s:
                return list(rgb)
    return None


def normalize_ai_operations(
    operations: list[dict[str, Any]],
    scene_context: dict[str, Any],
) -> list[dict[str, Any]]:
    """Coerce common LLM parameter shapes (scaleFactor, partial transform, etc.) to strict backend contract."""
    node_map = {str(n.get("id")): n for n in (scene_context.get("nodes") or []) if n.get("id")}
    normalized: list[dict[str, Any]] = []
    creation_ops = {
        "add_object",
        "create_object",
        "instantiate_asset",
        "create_parametric_wall",
        "create_room",
        "create_layout",
        "create_group",
        "update_scene_properties",
    }
    for raw_op in operations:
        op = dict(raw_op)
        op_type = op.get("operationType")
        params = dict(op.get("parameters") or {})
        targets = [str(t) for t in (op.get("targetNodeIds") or [])]

        if op_type in creation_ops:
            # Never allow hallucinated sceneId / projectId / non-existent UUIDs to block creation ops
            targets = [t for t in targets if t in node_map]
            op["targetNodeIds"] = targets

        if op_type in ("transform_node", "transform_object") and targets:
            # Expand multi-target transform_node cleanly into per-node operations
            if len(targets) > 1:
                for single_tid in targets:
                    sub_op = copy.deepcopy(op)
                    sub_op["targetNodeIds"] = [single_tid]
                    if single_tid in node_map:
                        sub_op["targetNames"] = [node_map[single_tid].get("name", "Object")]
                    normalized.extend(normalize_ai_operations([sub_op], scene_context))
                continue

            node = node_map.get(targets[0]) or {}
            cur_xf = node.get("transform") or {}
            cur_t = cur_xf.get("translation") or {"x": 0.0, "y": 0.0, "z": 0.0}
            cur_r = cur_xf.get("rotation") or {"x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0}
            cur_s = cur_xf.get("scale") or {"x": 1.0, "y": 1.0, "z": 1.0}

            delta = params.get("delta") if isinstance(params.get("delta"), dict) else {}
            dx = float(delta.get("dx", params.get("dx", 0.0)) or 0.0)
            dy = float(delta.get("dy", params.get("dy", 0.0)) or 0.0)
            dz = float(delta.get("dz", params.get("dz", 0.0)) or 0.0)
            sf_raw = delta.get("scaleFactor", delta.get("scale_factor", params.get("scaleFactor", params.get("scale_factor"))))
            sf = float(sf_raw) if isinstance(sf_raw, (int, float)) else 1.0
            sx_raw = delta.get("scaleX", params.get("scaleX"))
            sy_raw = delta.get("scaleY", params.get("scaleY"))
            sz_raw = delta.get("scaleZ", params.get("scaleZ"))
            sx = float(sx_raw) if isinstance(sx_raw, (int, float)) else sf
            sy = float(sy_raw) if isinstance(sy_raw, (int, float)) else sf
            sz = float(sz_raw) if isinstance(sz_raw, (int, float)) else sf
            rot_y_raw = delta.get("rotateDegY", delta.get("rotate_deg_y", delta.get("angleDeg", params.get("rotateDegY", params.get("rotate_deg_y", params.get("angleDeg", 0.0))))))
            rot_y = float(rot_y_raw) if isinstance(rot_y_raw, (int, float)) else 0.0
            has_delta = (
                abs(dx) > 1e-6
                or abs(dy) > 1e-6
                or abs(dz) > 1e-6
                or abs(sx - 1.0) > 1e-6
                or abs(sy - 1.0) > 1e-6
                or abs(sz - 1.0) > 1e-6
                or abs(rot_y) > 1e-6
            )

            xf = params.get("transform")
            if isinstance(xf, dict) and all(k in xf for k in ("translation", "rotation", "scale")) and not has_delta:
                new_ty = float((xf["translation"] or {}).get("y", cur_t.get("y", 0.0)))
                new_sy = float((xf["scale"] or {}).get("y", cur_s.get("y", 1.0)))
                cur_ty = float(cur_t.get("y", 0.0))
                cur_sy = max(1e-4, float(cur_s.get("y", 1.0)))
                if abs(new_ty - cur_ty) < 1e-4 and abs(new_sy - cur_sy) > 1e-4 and abs(cur_ty) > 1e-3:
                    wb = node.get("worldBounds") or {}
                    wmin_y = (wb.get("min") or {}).get("y") if isinstance(wb, dict) else None
                    if isinstance(wmin_y, (int, float)) and cur_ty > float(wmin_y):
                        h_below = cur_ty - float(wmin_y)
                        new_ty = round(float(wmin_y) + h_below * (new_sy / cur_sy), 5)
                xf = {
                    "translation": {
                        "x": float((xf["translation"] or {}).get("x", cur_t.get("x", 0.0))),
                        "y": new_ty,
                        "z": float((xf["translation"] or {}).get("z", cur_t.get("z", 0.0))),
                    },
                    "rotation": {
                        "x": float((xf["rotation"] or {}).get("x", cur_r.get("x", 0.0))),
                        "y": float((xf["rotation"] or {}).get("y", cur_r.get("y", 0.0))),
                        "z": float((xf["rotation"] or {}).get("z", cur_r.get("z", 0.0))),
                        "w": float((xf["rotation"] or {}).get("w", cur_r.get("w", 1.0))),
                    },
                    "scale": {
                        "x": float((xf["scale"] or {}).get("x", cur_s.get("x", 1.0))),
                        "y": float((xf["scale"] or {}).get("y", cur_s.get("y", 1.0))),
                        "z": float((xf["scale"] or {}).get("z", cur_s.get("z", 1.0))),
                    },
                }
                params["transform"] = xf
            else:
                src = xf if isinstance(xf, dict) else params
                built = _build_relative_transform_for_node(
                    node, dx=dx, dy=dy, dz=dz, scale_factor=sf, scale_xyz=(sx, sy, sz), rotate_deg_y=rot_y
                )
                if not has_delta:
                    if isinstance(src.get("translation"), dict):
                        built["translation"] = {
                            "x": float(src["translation"].get("x", built["translation"]["x"])),
                            "y": float(src["translation"].get("y", built["translation"]["y"])),
                            "z": float(src["translation"].get("z", built["translation"]["z"])),
                        }
                    if isinstance(src.get("rotation"), dict):
                        built["rotation"] = {
                            "x": float(src["rotation"].get("x", built["rotation"]["x"])),
                            "y": float(src["rotation"].get("y", built["rotation"]["y"])),
                            "z": float(src["rotation"].get("z", built["rotation"]["z"])),
                            "w": float(src["rotation"].get("w", built["rotation"]["w"])),
                        }
                    if isinstance(src.get("scale"), dict):
                        built["scale"] = {
                            "x": float(src["scale"].get("x", built["scale"]["x"])),
                            "y": float(src["scale"].get("y", built["scale"]["y"])),
                            "z": float(src["scale"].get("z", built["scale"]["z"])),
                        }
                    elif isinstance(src.get("scale"), (int, float)):
                        sv = float(src["scale"])
                        built["scale"] = {"x": sv, "y": sv, "z": sv}
                params["transform"] = built
                if has_delta:
                    params["delta"] = {
                        "dx": dx,
                        "dy": dy,
                        "dz": dz,
                        "scaleX": sx,
                        "scaleY": sy,
                        "scaleZ": sz,
                        "rotateDegY": rot_y,
                    }

        elif op_type == "recolor_region":
            parsed_col = _parse_color_rgb(params.get("colorRgb", params.get("color")))
            if parsed_col:
                params["colorRgb"] = parsed_col

        elif op_type == "add_object":
            # Never allow hallucinated sceneId / non-existent node UUIDs to block scene-root add_object
            op["targetNodeIds"] = [t for t in targets if t in node_map]
            kind = str(params.get("kind") or params.get("type") or "box").lower().strip().replace(" ", "_")
            if kind in ("exterior_wall", "interior_wall"):
                kind = "wall"
            name_lower = str(params.get("name") or "").lower()
            if kind in ("slab", "box", "level") and any(w in name_lower for w in ("floor", "story", "storey", "level", "penthouse")):
                kind = "floor"
                params["placement"] = "roof"
            if kind in ("floor", "story", "terrace") and not params.get("placement"):
                params["placement"] = "roof"
            params["kind"] = kind
            if not params.get("name"):
                params["name"] = (op.get("targetNames") or [kind.replace("_", " ").title()])[0]
            pos = params.get("position")
            if isinstance(pos, (list, tuple)) and len(pos) == 3:
                params["position"] = {"x": float(pos[0]), "y": float(pos[1]), "z": float(pos[2])}
            dims = params.get("dimensions") or params.get("size")
            if isinstance(dims, (list, tuple)) and len(dims) == 3:
                params["dimensions"] = {"width": float(dims[0]), "height": float(dims[1]), "depth": float(dims[2])}
            elif isinstance(dims, dict):
                params["dimensions"] = {
                    "width": float(dims.get("width", dims.get("w", dims.get("x", 1.2))) or 1.2),
                    "height": float(dims.get("height", dims.get("h", dims.get("y", 1.2))) or 1.2),
                    "depth": float(dims.get("depth", dims.get("d", dims.get("z", 0.2))) or 0.2),
                }
            parsed_col = _parse_color_rgb(params.get("colorRgb", params.get("color")))
            if parsed_col:
                params["colorRgb"] = parsed_col
            if not params.get("yawDeg"):
                plc = str(params.get("placement") or "").lower()
                if "left" in name_lower or "right" in name_lower or "left_wall" in plc or "right_wall" in plc:
                    if not (isinstance(params.get("dimensions"), dict) and float(params["dimensions"].get("depth", 0)) > float(params["dimensions"].get("width", 0))):
                        params["yawDeg"] = 90.0

        elif op_type == "duplicate_node":
            off = params.get("offset")
            if isinstance(off, (list, tuple)) and len(off) == 3:
                params["offset"] = {"x": float(off[0]), "y": float(off[1]), "z": float(off[2])}
            elif not _is_valid_vec3_dict(off):
                params["offset"] = {
                    "x": float(params.get("dx", 1.4) or 1.4),
                    "y": float(params.get("dy", 0.0) or 0.0),
                    "z": float(params.get("dz", 0.0) or 0.0),
                }

        elif op_type == "rename_node":
            new_name = params.get("newName") or params.get("name")
            if new_name:
                params["newName"] = str(new_name).strip()

        elif op_type == "create_annotation" and targets and not _is_valid_vec3_dict(params.get("position")):
            node = node_map.get(targets[0]) or {}
            c = node.get("center") or [0.0, 0.0, 0.0]
            params["position"] = {"x": float(c[0]), "y": float(c[1]), "z": float(c[2])}

        op["parameters"] = params
        normalized.append(op)
    return normalized


def _is_valid_vec3_dict(v: Any) -> bool:
    return isinstance(v, dict) and all(isinstance(v.get(k), (int, float)) for k in ("x", "y", "z"))


@dataclass
class ProviderInterpretationResult:
    provider_name: str
    model_name: str | None
    status: str  # "proposed" | "needs_clarification"
    interpretation: str
    operations: list[dict[str, Any]] = field(default_factory=list)
    candidates: list[dict[str, Any]] = field(default_factory=list)
    variations: list[dict[str, Any]] = field(default_factory=list)
    usage_metrics: dict[str, Any] = field(default_factory=dict)


class BaseAIProviderAdapter(ABC):
    provider_name: str
    model_name: str | None = None

    @abstractmethod
    def interpret(
        self,
        *,
        prompt: str,
        scene_context: dict[str, Any],
        clarify_node_ids: list[str] | None = None,
    ) -> ProviderInterpretationResult:
        raise NotImplementedError


def _tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9_]+", text.lower()) if len(t) >= 2]


def _score_node_match(prompt_lower: str, prompt_tokens: set[str], node: dict[str, Any]) -> tuple[float, str]:
    name = str(node.get("name", ""))
    name_lower = name.lower()
    if name_lower and name_lower in prompt_lower:
        return (1.0, f"Exact name match '{name}'")

    name_tokens = set(_tokenize(name_lower))
    class_tokens = set(str(c).lower() for c in (node.get("classifications") or []))
    # Ignore generic node type words unless directly prompted
    stop = {"point", "cloud", "mesh", "node", "object", "segment", "model", "reconstruction", "the", "this", "that"}
    meaningful_name = name_tokens - stop
    overlap = meaningful_name & prompt_tokens
    if overlap:
        ratio = len(overlap) / max(1, len(meaningful_name))
        return (0.68 + 0.25 * ratio, f"Matched tokens: {', '.join(sorted(overlap))}")

    class_overlap = (class_tokens - stop) & prompt_tokens
    if class_overlap:
        return (0.62, f"Matched label: {', '.join(sorted(class_overlap))}")

    # Direct node type mention
    ntype = str(node.get("nodeType", "")).replace("_", " ")
    if ntype and ntype in prompt_lower:
        return (0.45, f"Matched type '{ntype}'")

    return (0.0, "")


def _build_relative_transform_for_node(
    node: dict[str, Any],
    *,
    dx: float = 0.0,
    dy: float = 0.0,
    dz: float = 0.0,
    scale_factor: float = 1.0,
    scale_xyz: tuple[float, float, float] | None = None,
    rotate_deg_y: float = 0.0,
) -> dict[str, Any]:
    cur = node.get("transform") or {}
    t = cur.get("translation") or {"x": 0.0, "y": 0.0, "z": 0.0}
    r = cur.get("rotation") or {"x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0}
    s = cur.get("scale") or {"x": 1.0, "y": 1.0, "z": 1.0}

    sx, sy, sz = scale_xyz if scale_xyz else (scale_factor, scale_factor, scale_factor)
    cur_y = float(t.get("y", 0.0))
    new_y = cur_y + dy
    if abs(dy) < 1e-6 and abs(sy - 1.0) > 1e-4 and abs(cur_y) > 1e-3:
        # Keep ground-resting objects pinned at their bottom elevation when scaling vertically
        wb = node.get("worldBounds") or {}
        wmin_y = (wb.get("min") or {}).get("y") if isinstance(wb, dict) else None
        if isinstance(wmin_y, (int, float)) and cur_y > float(wmin_y):
            h_below = cur_y - float(wmin_y)
            new_y = float(wmin_y) + h_below * sy

    new_t = {
        "x": round(float(t.get("x", 0.0)) + dx, 5),
        "y": round(new_y, 5),
        "z": round(float(t.get("z", 0.0)) + dz, 5),
    }
    new_s = {
        "x": round(float(s.get("x", 1.0)) * sx, 5),
        "y": round(float(s.get("y", 1.0)) * sy, 5),
        "z": round(float(s.get("z", 1.0)) * sz, 5),
    }

    if abs(rotate_deg_y) > 1e-6:
        half = math.radians(rotate_deg_y) * 0.5
        ry = math.sin(half)
        rw = math.cos(half)
        qx, qy, qz, qw = float(r.get("x", 0.0)), float(r.get("y", 0.0)), float(r.get("z", 0.0)), float(r.get("w", 1.0))
        # Quaternion multiply (delta_y * current)
        new_r = {
            "x": round(rw * qx + ry * qz, 6),
            "y": round(rw * qy + ry * qw, 6),
            "z": round(rw * qz - ry * qx, 6),
            "w": round(rw * qw - ry * qy, 6),
        }
    else:
        new_r = {
            "x": float(r.get("x", 0.0)),
            "y": float(r.get("y", 0.0)),
            "z": float(r.get("z", 0.0)),
            "w": float(r.get("w", 1.0)),
        }

    return {"translation": new_t, "rotation": new_r, "scale": new_s}


def try_resolve_contextual_continuation(
    *,
    prompt: str,
    scene_context: dict[str, Any],
    provider_name: str = "context_window_resolver",
    model_name: str | None = "stark-context-v1",
) -> ProviderInterpretationResult | None:
    """Resolve short follow-up prompts ('again', 'same', 'remaining sides', 'them') from multi-turn context."""
    p_low = prompt.strip().lower()
    if not p_low:
        return None
    words = set(_tokenize(p_low))
    explicit_design_nouns = {
        "floor", "story", "storey", "level", "penthouse", "window", "windows",
        "door", "doors", "wall", "walls", "roof", "balcony", "railing", "stairs",
        "pillar", "column", "terrace", "pergola", "pool", "garage", "table",
        "chair", "sofa", "canopy", "extension", "room",
    }
    has_new_design_noun = bool(words & explicit_design_nouns)
    is_repeat_or_remaining = (
        bool(words & {"again", "repeat", "ditto"})
        or (bool(words & {"same", "remaining", "rest"}) and not has_new_design_noun)
        or (
            not has_new_design_noun
            and any(
                phrase in p_low
                for phrase in (
                    "do it again",
                    "do the same",
                    "same thing",
                    "one more",
                    "apply to others",
                    "other sides",
                    "other walls",
                    "the rest",
                )
            )
        )
        or any(
            phrase in p_low
            for phrase in (
                "in remaining sides",
                "for remaining",
                "to remaining",
                "remaining sides",
                "remaining walls",
                "other walls",
                "same for",
            )
        )
    )
    if not is_repeat_or_remaining:
        return None

    last_action = scene_context.get("lastAction")
    recent_actions: list[dict[str, Any]] = scene_context.get("recentExecutedActions") or []
    if not last_action and recent_actions:
        last_action = recent_actions[-1]
    if not isinstance(last_action, dict):
        return None
    prev_ops = [op for op in (last_action.get("operations") or []) if isinstance(op, dict)]
    if not prev_ops:
        return None

    nodes: list[dict[str, Any]] = scene_context.get("nodes") or []
    editable_nodes = [n for n in nodes if n.get("nodeType") != "camera" and n.get("visible", True)]
    node_map = {str(n.get("id")): n for n in editable_nodes if n.get("id")}
    selected_ids = [str(x) for x in (scene_context.get("selectedNodeIds") or []) if str(x) in node_map]

    # Collect nodes already touched by this same operation type in recent turns
    first_op = prev_ops[0]
    prev_type = str(first_op.get("operationType") or "")
    touched_ids: set[str] = set()
    for act in recent_actions[-3:]:
        for aop in (act.get("operations") or []):
            if aop.get("operationType") == prev_type:
                for tid in (aop.get("targetNodeIds") or []):
                    touched_ids.add(str(tid))

    wants_remaining = bool(
        words & {"remaining", "rest", "others"}
        or any(ph in p_low for ph in ("other sides", "other walls", "the rest"))
    )

    if prev_type == "add_object":
        ops_out: list[dict[str, Any]] = []
        for idx, src_op in enumerate(prev_ops):
            p = copy.deepcopy(src_op.get("parameters") or {})
            kind = str(p.get("kind") or "box")
            base_name = str(p.get("name") or kind.title())
            p["name"] = f"{base_name} (Copy)"
            if kind not in ("floor", "story", "roof"):
                pos = p.get("position")
                if isinstance(pos, dict) and all(k in pos for k in ("x", "y", "z")):
                    pos["x"] = round(float(pos["x"]) + 1.5, 4)
            ops_out.append(
                {
                    "operationType": "add_object",
                    "targetNodeIds": list(src_op.get("targetNodeIds") or []),
                    "targetNames": [p["name"]],
                    "parameters": p,
                    "validationRequirements": ["dimensions_valid"],
                    "previewRequirement": {
                        "required": True,
                        "previewKind": "scene_diff",
                        "summary": f"Repeat add {p['name']}",
                    },
                }
            )
        return ProviderInterpretationResult(
            provider_name=provider_name,
            model_name=model_name,
            status="proposed",
            interpretation=f"Repeating previous creation from context ({last_action.get('prompt', '')}).",
            operations=ops_out,
        )

    # Resolve target nodes for mutating ops (transform_node, recolor_region, hide_node, show_node, etc.)
    named_targets = [
        n for n in editable_nodes
        if n.get("name") and str(n["name"]).lower() in p_low
    ]
    if named_targets:
        target_nodes = named_targets
    elif wants_remaining:
        # Pick sibling nodes of matching nodeType not yet touched by recent identical op
        ref_types = {
            str(node_map[str(tid)].get("nodeType"))
            for sop in prev_ops
            for tid in (sop.get("targetNodeIds") or [])
            if str(tid) in node_map
        }
        target_nodes = [
            n for n in editable_nodes
            if str(n.get("id")) not in touched_ids
            and (not ref_types or str(n.get("nodeType")) in ref_types)
        ]
    elif selected_ids:
        target_nodes = [node_map[sid] for sid in selected_ids if sid in node_map]
    else:
        target_nodes = [
            node_map[str(tid)]
            for sop in prev_ops
            for tid in (sop.get("targetNodeIds") or [])
            if str(tid) in node_map
        ]

    if not target_nodes:
        return None

    ops_out = []
    if prev_type == "transform_node":
        src_params = dict(first_op.get("parameters") or {})
        delta = src_params.get("delta") if isinstance(src_params.get("delta"), dict) else {}
        dx = float(delta.get("dx", src_params.get("dx", 0.0)) or 0.0)
        dy = float(delta.get("dy", src_params.get("dy", 0.0)) or 0.0)
        dz = float(delta.get("dz", src_params.get("dz", 0.0)) or 0.0)
        sx = float(delta.get("scaleX", src_params.get("scaleX", 1.0)) or 1.0)
        sy = float(delta.get("scaleY", src_params.get("scaleY", 1.0)) or 1.0)
        sz = float(delta.get("scaleZ", src_params.get("scaleZ", 1.0)) or 1.0)
        ry = float(delta.get("rotateDegY", src_params.get("rotateDegY", 0.0)) or 0.0)

        # Fallback: infer relative scale/translation delta when only absolute transform was stored
        if (
            abs(dx) < 1e-6 and abs(dy) < 1e-6 and abs(dz) < 1e-6
            and abs(sx - 1.0) < 1e-6 and abs(sy - 1.0) < 1e-6 and abs(sz - 1.0) < 1e-6
            and abs(ry) < 1e-6
        ):
            src_xf = src_params.get("transform") or {}
            src_scale = src_xf.get("scale") or {}
            if isinstance(src_scale, dict) and any(abs(float(src_scale.get(k, 1.0)) - 1.0) > 1e-4 for k in ("x", "y", "z")):
                sx = float(src_scale.get("x", 1.0))
                sy = float(src_scale.get("y", 1.0))
                sz = float(src_scale.get("z", 1.0))

        for tn in target_nodes:
            ops_out.append(
                {
                    "operationType": "transform_node",
                    "targetNodeIds": [str(tn["id"])],
                    "targetNames": [tn.get("name", "Object")],
                    "parameters": {
                        "dx": dx,
                        "dy": dy,
                        "dz": dz,
                        "scaleX": sx,
                        "scaleY": sy,
                        "scaleZ": sz,
                        "rotateDegY": ry,
                    },
                    "validationRequirements": ["target_exists", "unlocked"],
                    "previewRequirement": {
                        "required": True,
                        "previewKind": "scene_diff",
                        "summary": f"Apply contextual transform to {tn.get('name', 'Object')}",
                    },
                }
            )
    else:
        for tn in target_nodes:
            ops_out.append(
                {
                    "operationType": prev_type,
                    "targetNodeIds": [str(tn["id"])],
                    "targetNames": [tn.get("name", "Object")],
                    "parameters": copy.deepcopy(first_op.get("parameters") or {}),
                    "validationRequirements": ["target_exists"],
                    "previewRequirement": {
                        "required": True,
                        "previewKind": "scene_diff",
                        "summary": f"Repeat {prev_type} on {tn.get('name', 'Object')}",
                    },
                }
            )

    if not ops_out:
        return None

    return ProviderInterpretationResult(
        provider_name=provider_name,
        model_name=model_name,
        status="proposed",
        interpretation=(
            f"Applied context from '{last_action.get('prompt', prev_type)}' to "
            f"{', '.join(tn.get('name', 'Object') for tn in target_nodes)}."
        ),
        operations=ops_out,
    )


class DeterministicSceneInterpreter(BaseAIProviderAdapter):
    """Built-in deterministic natural-language interpreter backed by structured scene context."""

    provider_name = "deterministic_scene_nlp"
    model_name = "stark-spatial-parser-v1"

    def interpret(
        self,
        *,
        prompt: str,
        scene_context: dict[str, Any],
        clarify_node_ids: list[str] | None = None,
    ) -> ProviderInterpretationResult:
        p_low = prompt.strip().lower()
        ctx_repeat = try_resolve_contextual_continuation(
            prompt=prompt,
            scene_context=scene_context,
            provider_name=self.provider_name,
            model_name=self.model_name,
        )
        if ctx_repeat is not None:
            return ctx_repeat

        from app.services.ai_design_planner import plan_phase7_design_request

        p7_plan = plan_phase7_design_request(
            prompt=prompt,
            scene_context=scene_context,
            clarify_node_ids=clarify_node_ids,
        )
        if p7_plan is not None:
            return ProviderInterpretationResult(
                provider_name=self.provider_name,
                model_name=self.model_name,
                status=p7_plan["status"],
                interpretation=p7_plan["interpretation"],
                operations=p7_plan.get("operations") or [],
                candidates=p7_plan.get("candidates") or [],
                variations=p7_plan.get("variations") or [],
                usage_metrics={
                    "provider": self.provider_name,
                    "estimatedTokens": max(1, len(prompt) // 4),
                    "estimatedCostUsd": 0.0,
                },
            )

        tokens = set(_tokenize(p_low))
        nodes: list[dict[str, Any]] = scene_context.get("nodes") or []
        editable_nodes = [n for n in nodes if n.get("nodeType") != "camera"]
        selected_ids: list[str] = [str(x) for x in (scene_context.get("selectedNodeIds") or [])]
        selected_pts: list[int] = list(scene_context.get("selectedPointIndices") or [])
        clarified = [str(x) for x in (clarify_node_ids or [])]

        # Score candidate targets
        scored: list[tuple[float, dict[str, Any], str]] = []
        for n in editable_nodes:
            score, reason = _score_node_match(p_low, tokens, n)
            if score > 0:
                scored.append((score, n, reason))
        scored.sort(key=lambda item: item[0], reverse=True)

        def pick_targets(min_count: int = 1, max_count: int = 1) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
            if clarified:
                chosen = [n for n in editable_nodes if n["id"] in clarified]
                return (chosen, [])

            if max_count == 2 and len(selected_ids) >= 2 and ("these" in tokens or "selected" in tokens or "two" in tokens):
                chosen = [n for n in editable_nodes if n["id"] in selected_ids[:2]]
                if len(chosen) >= 2:
                    return (chosen[:2], [])

            # Check if prompt explicitly refers to "selected" or "this" / "it"
            refers_selection = any(w in tokens for w in ("selected", "selection", "current"))
            if refers_selection and selected_ids:
                chosen = [n for n in editable_nodes if n["id"] in selected_ids]
                if chosen:
                    return (chosen[:max_count], [])

            if scored:
                top_score = scored[0][0]
                near_top = [item for item in scored if top_score - item[0] <= 0.15 and item[0] >= 0.4]
                if max_count == 1 and len(near_top) > 1:
                    cands = [
                        {
                            "nodeId": item[1]["id"],
                            "name": item[1]["name"],
                            "nodeType": item[1]["nodeType"],
                            "score": round(item[0], 2),
                            "reason": item[2],
                        }
                        for item in near_top[:5]
                    ]
                    return ([], cands)
                if max_count == 2 and len(scored) >= 2 and scored[1][0] >= 0.45:
                    return ([scored[0][1], scored[1][1]], [])
                return ([item[1] for item in near_top[:max_count]], [])

            # Fallback to current user selection if unambiguous
            if selected_ids and len(selected_ids) >= min_count:
                chosen = [n for n in editable_nodes if n["id"] in selected_ids]
                if chosen:
                    return (chosen[:max_count], [])

            # If only one primary geometry node exists and action doesn't require choosing among multiples
            geom_nodes = [n for n in editable_nodes if n.get("nodeType") in ("point_cloud", "mesh")]
            if len(geom_nodes) == 1 and min_count == 1 and max_count == 1 and not any(
                w in tokens for w in ("something", "anything", "object", "that", "it")
            ):
                return ([geom_nodes[0]], [])

            # Ambiguous: return candidates for user selection
            cands = [
                {
                    "nodeId": n["id"],
                    "name": n["name"],
                    "nodeType": n["nodeType"],
                    "score": 0.3,
                    "reason": f"Candidate {n['nodeType']} node in scene",
                }
                for n in editable_nodes[:6]
            ]
            return ([], cands)

        # 0. Add / Create 3D design elements (windows, doors, balcony, roof, pillar, stairs, furniture, shapes)
        add_verbs = {"add", "create", "place", "put", "build", "insert", "install"}
        if tokens & add_verbs and "annotation" not in tokens and "note" not in tokens:
            found_elements: list[tuple[str, str]] = []
            used_kinds: set[str] = set()
            for kw, kind, default_label in ELEMENT_KEYWORDS:
                if re.search(rf"\b{re.escape(kw)}\b", p_low) and kind not in used_kinds:
                    found_elements.append((kind, default_label))
                    used_kinds.add(kind)

            if found_elements:
                anchor = next((n for n in editable_nodes if n["id"] in selected_ids and n.get("bounds")), None)
                if anchor is None:
                    anchor = next((n for n in editable_nodes if n.get("visible", True) and n.get("bounds") and n.get("nodeType") in ("point_cloud", "mesh")), None)
                anchor_ids = [anchor["id"]] if anchor else []
                anchor_names = [anchor["name"]] if anchor else []

                chosen_rgb = _parse_color_rgb(p_low)
                placement = "front_upper" if ("upper" in tokens or "second" in tokens or "2nd" in tokens) else (
                    "back" if ("back" in tokens or "rear" in tokens) else (
                        "left_wall" if ("left" in tokens and "wall" in tokens) else (
                            "right_wall" if ("right" in tokens and "wall" in tokens) else (
                                "roof" if ("roof" in tokens or "top" in tokens) else ""
                            )
                        )
                    )
                )
                ops_out: list[dict[str, Any]] = []
                for kind, default_label in found_elements:
                    if kind == "window" and ("windows" in tokens or len(found_elements) > 1 or "two" in tokens or "2" in tokens):
                        for side, label_prefix in (("front_upper_left", "Upper Left Window"), ("front_upper_right", "Upper Right Window")):
                            p: dict[str, Any] = {
                                "kind": "window",
                                "name": label_prefix,
                                "placement": side if not placement else f"{placement}_{'left' if 'left' in side else 'right'}",
                                "panes": 2,
                                "materialStyle": "glass",
                            }
                            if chosen_rgb:
                                p["colorRgb"] = chosen_rgb
                            ops_out.append({
                                "operationType": "add_object",
                                "targetNodeIds": anchor_ids,
                                "targetNames": anchor_names or [label_prefix],
                                "parameters": p,
                                "validationRequirements": ["dimensions_valid"],
                                "previewRequirement": {
                                    "required": True,
                                    "previewKind": "scene_diff",
                                    "summary": f"Add 3D {label_prefix}",
                                },
                            })
                    else:
                        el_placement = placement
                        if not el_placement:
                            el_placement = "roof" if kind in ("roof", "pergola") else ("front_ground" if kind in ("door", "double_door", "garage_door", "stairs", "canopy") else ("front_upper" if kind in ("window", "balcony", "railing") else "front"))
                        p = {
                            "kind": kind,
                            "name": default_label,
                            "placement": el_placement,
                        }
                        if chosen_rgb:
                            p["colorRgb"] = chosen_rgb
                        ops_out.append({
                            "operationType": "add_object",
                            "targetNodeIds": anchor_ids,
                            "targetNames": anchor_names or [default_label],
                            "parameters": p,
                            "validationRequirements": ["dimensions_valid"],
                            "previewRequirement": {
                                "required": True,
                                "previewKind": "scene_diff",
                                "summary": f"Add 3D {default_label}",
                            },
                        })

                return ProviderInterpretationResult(
                    provider_name=self.provider_name,
                    model_name=self.model_name,
                    status="proposed",
                    interpretation=f"Generate and place {len(ops_out)} procedural 3D architectural element(s): {', '.join(op['parameters']['name'] for op in ops_out)}.",
                    operations=ops_out,
                )

        # 0b. Duplicate / Clone object
        if tokens & {"duplicate", "clone", "copy"}:
            targets, cands = pick_targets(min_count=1, max_count=1)
            if not targets:
                return ProviderInterpretationResult(
                    provider_name=self.provider_name,
                    model_name=self.model_name,
                    status="needs_clarification",
                    interpretation="Which object should be duplicated?",
                    candidates=cands,
                )
            t = targets[0]
            dx = -1.6 if "left" in tokens else (1.6 if "right" in tokens else 1.4)
            dz = 1.4 if "front" in tokens else (-1.4 if "back" in tokens else 0.0)
            dy = 1.2 if "above" in tokens or "up" in tokens else 0.0
            new_name = f"{t['name']} (Copy)"
            return ProviderInterpretationResult(
                provider_name=self.provider_name,
                model_name=self.model_name,
                status="proposed",
                interpretation=f"Duplicate '{t['name']}' as '{new_name}' offset by ({dx:.1f}, {dy:.1f}, {dz:.1f}).",
                operations=[
                    {
                        "operationType": "duplicate_node",
                        "targetNodeIds": [t["id"]],
                        "targetNames": [t["name"]],
                        "parameters": {"newName": new_name, "offset": {"x": dx, "y": dy, "z": dz}},
                        "validationRequirements": ["target_exists"],
                        "previewRequirement": {
                            "required": True,
                            "previewKind": "scene_diff",
                            "summary": f"Duplicate {t['name']}",
                        },
                    }
                ],
            )

        # 0c. Rename object ("rename X to Y")
        if "rename" in tokens:
            m_rename = re.search(r"\bto\s+[\"']?([a-zA-Z0-9 _\-().#]+)[\"']?$", prompt.strip(), flags=re.IGNORECASE)
            targets, cands = pick_targets(min_count=1, max_count=1)
            if targets and m_rename:
                t = targets[0]
                new_name = m_rename.group(1).strip()
                return ProviderInterpretationResult(
                    provider_name=self.provider_name,
                    model_name=self.model_name,
                    status="proposed",
                    interpretation=f"Rename '{t['name']}' to '{new_name}'.",
                    operations=[
                        {
                            "operationType": "rename_node",
                            "targetNodeIds": [t["id"]],
                            "targetNames": [t["name"]],
                            "parameters": {"newName": new_name},
                            "validationRequirements": ["target_exists", "node_unlocked"],
                            "previewRequirement": {
                                "required": True,
                                "previewKind": "scene_diff",
                                "summary": f"Rename {t['name']} -> {new_name}",
                            },
                        }
                    ],
                )

        # 1. Measure distance between two objects
        if "measure" in tokens or "distance" in tokens:
            targets, cands = pick_targets(min_count=2, max_count=2)
            if len(targets) < 2:
                all_cands = cands or [
                    {
                        "nodeId": n["id"],
                        "name": n["name"],
                        "nodeType": n["nodeType"],
                        "score": 0.4,
                        "reason": "Select two objects to measure distance between them",
                    }
                    for n in editable_nodes[:6]
                ]
                return ProviderInterpretationResult(
                    provider_name=self.provider_name,
                    model_name=self.model_name,
                    status="needs_clarification",
                    interpretation="Please choose the two scene objects between which you want to measure spatial distance.",
                    candidates=all_cands,
                )
            return ProviderInterpretationResult(
                provider_name=self.provider_name,
                model_name=self.model_name,
                status="proposed",
                interpretation=f"Measure spatial distance between '{targets[0]['name']}' and '{targets[1]['name']}'.",
                operations=[
                    {
                        "operationType": "measure_distance",
                        "targetNodeIds": [targets[0]["id"], targets[1]["id"]],
                        "targetNames": [targets[0]["name"], targets[1]["name"]],
                        "parameters": {"unitSystem": scene_context.get("unitSystem", "meter")},
                        "validationRequirements": ["targets_exist", "targets_have_spatial_position"],
                        "previewRequirement": {
                            "required": True,
                            "previewKind": "measurement",
                            "summary": f"Compute 3D center and surface clearance between {targets[0]['name']} and {targets[1]['name']}",
                        },
                    }
                ],
            )

        # 2. Show only / Isolate object
        if ("only" in tokens and "show" in tokens) or "isolate" in tokens:
            targets, cands = pick_targets(min_count=1, max_count=1)
            if not targets:
                return ProviderInterpretationResult(
                    provider_name=self.provider_name,
                    model_name=self.model_name,
                    status="needs_clarification",
                    interpretation="Multiple or unclear object match. Which object should remain visible?",
                    candidates=cands,
                )
            keep = targets[0]
            ops: list[dict[str, Any]] = [
                {
                    "operationType": "show_node",
                    "targetNodeIds": [keep["id"]],
                    "targetNames": [keep["name"]],
                    "parameters": {"visible": True},
                    "validationRequirements": ["target_exists"],
                    "previewRequirement": {
                        "required": True,
                        "previewKind": "visibility",
                        "summary": f"Show {keep['name']}",
                    },
                }
            ]
            for other in editable_nodes:
                if other["id"] != keep["id"] and other.get("visible", True):
                    ops.append(
                        {
                            "operationType": "hide_node",
                            "targetNodeIds": [other["id"]],
                            "targetNames": [other["name"]],
                            "parameters": {"visible": False},
                            "validationRequirements": ["target_exists"],
                            "previewRequirement": {
                                "required": True,
                                "previewKind": "visibility",
                                "summary": f"Hide {other['name']}",
                            },
                        }
                    )
            return ProviderInterpretationResult(
                provider_name=self.provider_name,
                model_name=self.model_name,
                status="proposed",
                interpretation=f"Isolate '{keep['name']}' and hide {len(ops) - 1} other visible object(s).",
                operations=ops,
            )

        # 3. Denoise / remove noisy points
        if "denoise" in tokens or "noisy" in tokens or "noise" in tokens or "outlier" in tokens or "outliers" in tokens:
            targets, cands = pick_targets(min_count=1, max_count=1)
            if not targets:
                return ProviderInterpretationResult(
                    provider_name=self.provider_name,
                    model_name=self.model_name,
                    status="needs_clarification",
                    interpretation="Which point cloud object should be denoised?",
                    candidates=cands,
                )
            t = targets[0]
            return ProviderInterpretationResult(
                provider_name=self.provider_name,
                model_name=self.model_name,
                status="proposed",
                interpretation=f"Run Open3D statistical outlier removal on '{t['name']}'.",
                operations=[
                    {
                        "operationType": "denoise_region",
                        "targetNodeIds": [t["id"]],
                        "targetNames": [t["name"]],
                        "parameters": {"nbNeighbors": 16, "stdRatio": 2.0},
                        "validationRequirements": ["target_exists", "node_unlocked", "point_cloud_compatible"],
                        "previewRequirement": {
                            "required": True,
                            "previewKind": "geometry_diff",
                            "summary": f"Filter statistical noise outliers from {t['name']}",
                        },
                    }
                ],
            )

        # 4. Merge segments
        if "merge" in tokens or "combine" in tokens:
            targets, cands = pick_targets(min_count=2, max_count=2)
            if len(targets) < 2:
                return ProviderInterpretationResult(
                    provider_name=self.provider_name,
                    model_name=self.model_name,
                    status="needs_clarification",
                    interpretation="Please choose at least two point-cloud segments to merge.",
                    candidates=cands,
                )
            return ProviderInterpretationResult(
                provider_name=self.provider_name,
                model_name=self.model_name,
                status="proposed",
                interpretation=f"Merge '{targets[0]['name']}' and '{targets[1]['name']}' into a combined point cloud.",
                operations=[
                    {
                        "operationType": "merge_segments",
                        "targetNodeIds": [t["id"] for t in targets],
                        "targetNames": [t["name"] for t in targets],
                        "parameters": {"newName": f"AI Merged ({targets[0]['name']} + {targets[1]['name']})"},
                        "validationRequirements": ["targets_exist", "point_cloud_compatible"],
                        "previewRequirement": {
                            "required": True,
                            "previewKind": "geometry_diff",
                            "summary": f"Combine {len(targets)} clouds non-destructively",
                        },
                    }
                ],
            )

        # 5. Split / Separate components
        if "split" in tokens or "separate" in tokens:
            targets, cands = pick_targets(min_count=1, max_count=1)
            if not targets:
                return ProviderInterpretationResult(
                    provider_name=self.provider_name,
                    model_name=self.model_name,
                    status="needs_clarification",
                    interpretation="Which point cloud or segment should be split?",
                    candidates=cands,
                )
            t = targets[0]
            split_params: dict[str, Any] = {"newName": f"{t['name']} — Split Component"}
            if selected_pts:
                split_params["indices"] = selected_pts
            else:
                split_params["splitHalfAxis"] = "x"
            return ProviderInterpretationResult(
                provider_name=self.provider_name,
                model_name=self.model_name,
                status="proposed",
                interpretation=f"Split a component segment out of '{t['name']}'.",
                operations=[
                    {
                        "operationType": "split_segment",
                        "targetNodeIds": [t["id"]],
                        "targetNames": [t["name"]],
                        "parameters": split_params,
                        "validationRequirements": ["target_exists", "node_unlocked", "point_cloud_compatible"],
                        "previewRequirement": {
                            "required": True,
                            "previewKind": "geometry_diff",
                            "summary": f"Extract separated segment node from {t['name']}",
                        },
                    }
                ],
            )

        # 6. Crop region
        if "crop" in tokens or "trim" in tokens:
            targets, cands = pick_targets(min_count=1, max_count=1)
            if not targets:
                return ProviderInterpretationResult(
                    provider_name=self.provider_name,
                    model_name=self.model_name,
                    status="needs_clarification",
                    interpretation="Which object do you want to crop?",
                    candidates=cands,
                )
            t = targets[0]
            bounds = t.get("bounds")
            crop_params: dict[str, Any] = {}
            if selected_pts:
                crop_params["indices"] = selected_pts
            elif bounds:
                mn = bounds["min"]
                mx = bounds["max"]
                cx = (mn["x"] + mx["x"]) * 0.5
                cy = (mn["y"] + mx["y"]) * 0.5
                cz = (mn["z"] + mx["z"]) * 0.5
                hx = max(0.05, (mx["x"] - mn["x"]) * 0.35)
                hy = max(0.05, (mx["y"] - mn["y"]) * 0.35)
                hz = max(0.05, (mx["z"] - mn["z"]) * 0.35)
                crop_params["minBound"] = [round(cx - hx, 4), round(cy - hy, 4), round(cz - hz, 4)]
                crop_params["maxBound"] = [round(cx + hx, 4), round(cy + hy, 4), round(cz + hz, 4)]
            return ProviderInterpretationResult(
                provider_name=self.provider_name,
                model_name=self.model_name,
                status="proposed",
                interpretation=f"Crop '{t['name']}' non-destructively to the target region.",
                operations=[
                    {
                        "operationType": "crop_region",
                        "targetNodeIds": [t["id"]],
                        "targetNames": [t["name"]],
                        "parameters": crop_params,
                        "validationRequirements": ["target_exists", "node_unlocked", "bounds_valid"],
                        "previewRequirement": {
                            "required": True,
                            "previewKind": "geometry_diff",
                            "summary": f"Crop {t['name']} to target region",
                        },
                    }
                ],
            )

        # 7. Recolor region / surface
        transform_words = {"larger", "bigger", "smaller", "shrink", "enlarge", "wider", "narrower", "taller", "shorter", "deeper", "move", "translate", "rotate", "scale"}
        if "recolor" in tokens or "color" in tokens or "paint" in tokens or "tint" in tokens or (
            ("make" in tokens or "change" in tokens or "set" in tokens)
            and not (tokens & transform_words)
            and any(c in tokens for c in COLOR_KEYWORDS)
        ):
            targets, cands = pick_targets(min_count=1, max_count=1)
            if not targets:
                return ProviderInterpretationResult(
                    provider_name=self.provider_name,
                    model_name=self.model_name,
                    status="needs_clarification",
                    interpretation="Which object should be recolored?",
                    candidates=cands,
                )
            t = targets[0]
            chosen_rgb = [0.22, 0.74, 0.97]
            for cname, rgb in COLOR_KEYWORDS.items():
                if cname in tokens:
                    chosen_rgb = rgb
                    break
            params: dict[str, Any] = {"colorRgb": chosen_rgb}
            if selected_pts:
                params["indices"] = selected_pts
            return ProviderInterpretationResult(
                provider_name=self.provider_name,
                model_name=self.model_name,
                status="proposed",
                interpretation=f"Recolor '{t['name']}' vertex colors to RGB({chosen_rgb[0]:.2f}, {chosen_rgb[1]:.2f}, {chosen_rgb[2]:.2f}).",
                operations=[
                    {
                        "operationType": "recolor_region",
                        "targetNodeIds": [t["id"]],
                        "targetNames": [t["name"]],
                        "parameters": params,
                        "validationRequirements": ["target_exists", "node_unlocked", "point_cloud_compatible"],
                        "previewRequirement": {
                            "required": True,
                            "previewKind": "appearance_diff",
                            "summary": f"Apply RGB color update to {t['name']}",
                        },
                    }
                ],
            )

        # 8. Create annotation
        if "annotate" in tokens or "annotation" in tokens or "note" in tokens or "pin" in tokens or "label" in tokens:
            targets, cands = pick_targets(min_count=1, max_count=1)
            if not targets:
                return ProviderInterpretationResult(
                    provider_name=self.provider_name,
                    model_name=self.model_name,
                    status="needs_clarification",
                    interpretation="Which object should receive the 3D annotation pin?",
                    candidates=cands,
                )
            t = targets[0]
            center = t.get("center") or [0.0, 0.0, 0.0]
            return ProviderInterpretationResult(
                provider_name=self.provider_name,
                model_name=self.model_name,
                status="proposed",
                interpretation=f"Place a 3D engineering annotation on '{t['name']}'.",
                operations=[
                    {
                        "operationType": "create_annotation",
                        "targetNodeIds": [t["id"]],
                        "targetNames": [t["name"]],
                        "parameters": {
                            "label": f"AI Note: {t['name']}",
                            "note": prompt.strip(),
                            "position": {"x": center[0], "y": center[1], "z": center[2]},
                            "scaleStatus": scene_context.get("scaleStatus", "arbitrary"),
                        },
                        "validationRequirements": ["target_exists"],
                        "previewRequirement": {
                            "required": True,
                            "previewKind": "annotation",
                            "summary": f"Place annotation pin on {t['name']}",
                        },
                    }
                ],
            )

        # 9. Hide node
        if "hide" in tokens or "invisible" in tokens:
            targets, cands = pick_targets(min_count=1, max_count=1)
            if not targets:
                return ProviderInterpretationResult(
                    provider_name=self.provider_name,
                    model_name=self.model_name,
                    status="needs_clarification",
                    interpretation="Which object should be hidden?",
                    candidates=cands,
                )
            t = targets[0]
            return ProviderInterpretationResult(
                provider_name=self.provider_name,
                model_name=self.model_name,
                status="proposed",
                interpretation=f"Hide scene node '{t['name']}' without deleting geometry.",
                operations=[
                    {
                        "operationType": "hide_node",
                        "targetNodeIds": [t["id"]],
                        "targetNames": [t["name"]],
                        "parameters": {"visible": False},
                        "validationRequirements": ["target_exists"],
                        "previewRequirement": {
                            "required": True,
                            "previewKind": "visibility",
                            "summary": f"Hide {t['name']}",
                        },
                    }
                ],
            )

        # 10. Show node
        if "show" in tokens or "reveal" in tokens or "unhide" in tokens:
            targets, cands = pick_targets(min_count=1, max_count=1)
            if not targets:
                return ProviderInterpretationResult(
                    provider_name=self.provider_name,
                    model_name=self.model_name,
                    status="needs_clarification",
                    interpretation="Which hidden object should be shown?",
                    candidates=cands,
                )
            t = targets[0]
            return ProviderInterpretationResult(
                provider_name=self.provider_name,
                model_name=self.model_name,
                status="proposed",
                interpretation=f"Make scene node '{t['name']}' visible.",
                operations=[
                    {
                        "operationType": "show_node",
                        "targetNodeIds": [t["id"]],
                        "targetNames": [t["name"]],
                        "parameters": {"visible": True},
                        "validationRequirements": ["target_exists"],
                        "previewRequirement": {
                            "required": True,
                            "previewKind": "visibility",
                            "summary": f"Show {t['name']}",
                        },
                    }
                ],
            )

        # 11. Delete / Remove segment
        if "delete" in tokens or "remove" in tokens or "erase" in tokens:
            targets, cands = pick_targets(min_count=1, max_count=1)
            if not targets:
                return ProviderInterpretationResult(
                    provider_name=self.provider_name,
                    model_name=self.model_name,
                    status="needs_clarification",
                    interpretation="Ambiguous target. Please select which object or segment should be deleted.",
                    candidates=cands,
                )
            t = targets[0]
            params: dict[str, Any] = {}
            if selected_pts and t.get("nodeType") == "point_cloud":
                params["indices"] = selected_pts
                summary = f"Delete {len(selected_pts)} selected points from {t['name']}"
            else:
                params["deleteMode"] = "node"
                summary = f"Remove scene segment '{t['name']}' (reversible via Undo)"
            return ProviderInterpretationResult(
                provider_name=self.provider_name,
                model_name=self.model_name,
                status="proposed",
                interpretation=summary,
                operations=[
                    {
                        "operationType": "delete_segment",
                        "targetNodeIds": [t["id"]],
                        "targetNames": [t["name"]],
                        "parameters": params,
                        "validationRequirements": ["target_exists", "node_unlocked", "editor_permission"],
                        "previewRequirement": {
                            "required": True,
                            "previewKind": "deletion",
                            "summary": summary,
                        },
                    }
                ],
            )

        # 12. Transform node (move / closer / scale / larger / smaller / wider / taller / rotate)
        if any(
            w in tokens
            for w in ("move", "translate", "closer", "scale", "larger", "bigger", "smaller", "shrink", "enlarge", "wider", "narrower", "taller", "shorter", "deeper", "rotate", "turn", "lift", "raise", "lower")
        ):
            # Support "Move A closer to B"
            if ("closer" in tokens or "toward" in tokens or "towards" in tokens) and len(scored) >= 2 and not clarified:
                mover = scored[0][1]
                anchor = scored[1][1]
                c_m = mover.get("center") or [0.0, 0.0, 0.0]
                c_a = anchor.get("center") or [0.0, 0.0, 0.0]
                vec = [c_a[0] - c_m[0], c_a[1] - c_m[1], c_a[2] - c_m[2]]
                # Move 35% of vector toward anchor (or nudge 0.5 along X if coincident)
                if math.sqrt(sum(v * v for v in vec)) < 1e-4:
                    dx, dy, dz = 0.5, 0.0, 0.0
                else:
                    dx, dy, dz = vec[0] * 0.35, vec[1] * 0.35, vec[2] * 0.35
                new_xform = _build_relative_transform_for_node(mover, dx=dx, dy=dy, dz=dz)
                return ProviderInterpretationResult(
                    provider_name=self.provider_name,
                    model_name=self.model_name,
                    status="proposed",
                    interpretation=f"Translate '{mover['name']}' closer to '{anchor['name']}' by ({dx:.3f}, {dy:.3f}, {dz:.3f}).",
                    operations=[
                        {
                            "operationType": "transform_node",
                            "targetNodeIds": [mover["id"]],
                            "targetNames": [mover["name"]],
                            "parameters": {"transform": new_xform},
                            "validationRequirements": ["target_exists", "node_unlocked", "transform_valid"],
                            "previewRequirement": {
                                "required": True,
                                "previewKind": "transform_diff",
                                "summary": f"Move {mover['name']} closer to {anchor['name']}",
                            },
                        }
                    ],
                )

            targets, cands = pick_targets(min_count=1, max_count=1)
            if not targets:
                return ProviderInterpretationResult(
                    provider_name=self.provider_name,
                    model_name=self.model_name,
                    status="needs_clarification",
                    interpretation="Which object should be transformed? Select a target below.",
                    candidates=cands,
                )
            t = targets[0]
            nums = [float(x) for x in re.findall(r"[-+]?\d*\.?\d+", p_low)]
            dx = dy = dz = 0.0
            scale_factor = 1.0
            sx = sy = sz = 1.0
            rot_y = 0.0

            if any(w in tokens for w in ("larger", "bigger", "enlarge", "scale")):
                scale_factor = nums[0] if (nums and 0.05 <= nums[0] <= 20.0) else 1.5
                sx = sy = sz = scale_factor
            elif any(w in tokens for w in ("smaller", "shrink")):
                scale_factor = nums[0] if (nums and 0.05 <= nums[0] < 1.0) else 0.65
                sx = sy = sz = scale_factor
            elif "wider" in tokens:
                sx = nums[0] if (nums and 0.1 <= nums[0] <= 10.0) else 1.35
            elif "narrower" in tokens:
                sx = nums[0] if (nums and 0.1 <= nums[0] < 1.0) else 0.72
            elif "taller" in tokens:
                sy = nums[0] if (nums and 0.1 <= nums[0] <= 10.0) else 1.35
            elif "shorter" in tokens:
                sy = nums[0] if (nums and 0.1 <= nums[0] < 1.0) else 0.72
            elif "deeper" in tokens:
                sz = nums[0] if (nums and 0.1 <= nums[0] <= 10.0) else 1.35
            elif "rotate" in tokens or "turn" in tokens:
                rot_y = nums[0] if nums else 45.0
            else:
                step = nums[0] if nums else 1.0
                if "up" in tokens or "raise" in tokens or "lift" in tokens or "y" in tokens:
                    dy = step
                elif "down" in tokens or "lower" in tokens:
                    dy = -step
                elif "left" in tokens:
                    dx = -step
                elif "right" in tokens or "x" in tokens:
                    dx = step
                elif "forward" in tokens or "z" in tokens:
                    dz = step
                elif "back" in tokens:
                    dz = -step
                else:
                    dx = step

            new_xform = _build_relative_transform_for_node(
                t, dx=dx, dy=dy, dz=dz, scale_factor=scale_factor, scale_xyz=(sx, sy, sz), rotate_deg_y=rot_y
            )
            return ProviderInterpretationResult(
                provider_name=self.provider_name,
                model_name=self.model_name,
                status="proposed",
                interpretation=f"Transform '{t['name']}' (dPos=({dx:.2f}, {dy:.2f}, {dz:.2f}), scaleFactor={scale_factor:.2f}, rotY={rot_y:.1f}°).",
                operations=[
                    {
                        "operationType": "transform_node",
                        "targetNodeIds": [t["id"]],
                        "targetNames": [t["name"]],
                        "parameters": {"transform": new_xform},
                        "validationRequirements": ["target_exists", "node_unlocked", "transform_valid"],
                        "previewRequirement": {
                            "required": True,
                            "previewKind": "transform_diff",
                            "summary": f"Apply transform to {t['name']}",
                        },
                    }
                ],
            )

        # 13. Select object
        if "select" in tokens or "focus" in tokens or "highlight" in tokens or "find" in tokens:
            targets, cands = pick_targets(min_count=1, max_count=1)
            if not targets:
                return ProviderInterpretationResult(
                    provider_name=self.provider_name,
                    model_name=self.model_name,
                    status="needs_clarification",
                    interpretation="Which object would you like to select?",
                    candidates=cands,
                )
            t = targets[0]
            return ProviderInterpretationResult(
                provider_name=self.provider_name,
                model_name=self.model_name,
                status="proposed",
                interpretation=f"Select scene node '{t['name']}' ({t['nodeType']}).",
                operations=[
                    {
                        "operationType": "select_object",
                        "targetNodeIds": [t["id"]],
                        "targetNames": [t["name"]],
                        "parameters": {"focusCamera": "focus" in tokens},
                        "validationRequirements": ["target_exists"],
                        "previewRequirement": {
                            "required": True,
                            "previewKind": "selection",
                            "summary": f"Select {t['name']}",
                        },
                    }
                ],
            )

        # Unknown / ambiguous prompt -> ask user cleanly without inventing edits
        cands = [
            {
                "nodeId": n["id"],
                "name": n["name"],
                "nodeType": n["nodeType"],
                "score": 0.25,
                "reason": "Select an object or specify an action (select, hide, show, move, scale, delete, denoise, measure, annotate, recolor, split, merge)",
            }
            for n in editable_nodes[:6]
        ]
        return ProviderInterpretationResult(
            provider_name=self.provider_name,
            model_name=self.model_name,
            status="needs_clarification",
            interpretation="Could not uniquely determine the intended operation or target object from that prompt. Please specify an action and choose a target object.",
            candidates=cands,
        )


def _extract_json_block(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?", "", cleaned).strip()
        cleaned = re.sub(r"```$", "", cleaned).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        cleaned = cleaned[start : end + 1]
    return json.loads(cleaned)


def _build_llm_user_message(
    prompt: str,
    scene_context: dict[str, Any],
    clarify_node_ids: list[str] | None,
) -> str:
    """Serialize a slim scene context for external LLM adapters without exceeding TPM limits."""
    all_nodes = scene_context.get("nodes") or []
    # Keep visible/selected/primary nodes concise to save Groq/OpenAI TPM tokens
    filtered_nodes = [
        n for n in all_nodes
        if n.get("visible", True) or n.get("selected") or n.get("nodeType") == "point_cloud"
    ][:24]
    node_summaries: list[dict[str, Any]] = []
    for n in filtered_nodes:
        wb = n.get("worldBounds") or {}
        wmin = wb.get("min") or {}
        wmax = wb.get("max") or {}
        size = (
            [
                round(abs(float(wmax.get("x", 0)) - float(wmin.get("x", 0))), 3),
                round(abs(float(wmax.get("y", 0)) - float(wmin.get("y", 0))), 3),
                round(abs(float(wmax.get("z", 0)) - float(wmin.get("z", 0))), 3),
            ]
            if wmin and wmax
            else None
        )
        node_summaries.append(
            {
                "id": n.get("id"),
                "name": n.get("name"),
                "nodeType": n.get("nodeType"),
                "librarySlug": n.get("librarySlug"),
                "classifications": (n.get("classifications") or [])[:4],
                "visible": n.get("visible"),
                "selected": n.get("selected"),
                "center": n.get("center"),
                "size": size,
                "scale": (n.get("transform") or {}).get("scale"),
            }
        )

    from app.services.ai_design_planner import retrieve_catalog_assets

    matched_catalog = retrieve_catalog_assets(
        prompt,
        scene_context.get("catalogAssets") or [],
        limit=8,
        reusable_components=scene_context.get("reusableComponents") or [],
    )
    compact_ctx = {
        "projectName": re.sub(r"[\x00-\x1f]+", " ", str(scene_context.get("projectName") or ""))[:120],
        "projectCategory": scene_context.get("projectCategory"),
        "unitSystem": scene_context.get("unitSystem"),
        "contextScope": scene_context.get("contextScope") or "auto",
        "selectedNodeIds": scene_context.get("selectedNodeIds") or [],
        "selectedObjectDetails": scene_context.get("selectedObjectDetails") or [],
        "selectedPointCount": scene_context.get("selectedPointCount") or 0,
        "roomBoundaries": scene_context.get("roomBoundaries"),
        "wallRelationships": (scene_context.get("wallRelationships") or [])[:8],
        "floorLevels": scene_context.get("floorLevels") or [0.0],
        "lastModifiedNodeIds": scene_context.get("lastModifiedNodeIds") or [],
        "lastAction": scene_context.get("lastAction"),
        "recentExecutedActions": (scene_context.get("recentExecutedActions") or [])[-3:],
        "nodes": node_summaries,
        "matchedCatalogAssets": [
            {"slug": c.get("slug"), "name": c.get("name"), "dimensions": c.get("defaultDimensions")}
            for c in matched_catalog
        ],
        "knownMeasurements": (scene_context.get("knownMeasurements") or [])[:4],
    }
    return json.dumps(
        {
            "userPrompt": prompt,
            "clarifiedNodeIds": clarify_node_ids or [],
            "sceneContext": compact_ctx,
        },
        ensure_ascii=False,
    )


def _build_llm_chat_messages(
    prompt: str,
    scene_context: dict[str, Any],
    clarify_node_ids: list[str] | None,
) -> list[dict[str, str]]:
    """Build multi-turn chat message array preserving prior conversation turns + latest scene state."""
    messages: list[dict[str, str]] = []
    for turn in (scene_context.get("recentConversation") or [])[-10:]:
        role = "assistant" if turn.get("role") == "assistant" else "user"
        content = str(turn.get("content") or "").strip()
        if not content:
            continue
        if messages and messages[-1]["role"] == role:
            messages[-1]["content"] = f"{messages[-1]['content']}\n{content}"
        else:
            messages.append({"role": role, "content": content})

    final_user = _build_llm_user_message(prompt, scene_context, clarify_node_ids)
    if messages and messages[-1]["role"] == "user":
        messages.append({"role": "assistant", "content": "Understood. Continuing in current scene context."})
    messages.append({"role": "user", "content": final_user})
    return messages


class OpenAICompatibleAdapter(BaseAIProviderAdapter):
    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str,
        timeout: float,
        provider_name: str = "openai",
    ) -> None:
        self.provider_name = provider_name
        self.api_key = api_key
        self.model_name = model or (
            "openai/gpt-oss-20b"
            if provider_name == "groq"
            else "gpt-4o-mini"
        )
        default_url = (
            "https://api.groq.com/openai/v1"
            if provider_name == "groq"
            else "https://api.openai.com/v1"
        )
        self.base_url = (base_url or default_url).rstrip("/")
        self.timeout = timeout

    def interpret(
        self,
        *,
        prompt: str,
        scene_context: dict[str, Any],
        clarify_node_ids: list[str] | None = None,
    ) -> ProviderInterpretationResult:
        chat_turns = _build_llm_chat_messages(prompt, scene_context, clarify_node_ids)
        content = ""
        use_json_mode = True
        with httpx.Client(timeout=self.timeout) as client:
            for attempt in range(3):
                body: dict[str, Any] = {
                    "model": self.model_name,
                    "temperature": 0.1,
                    "max_tokens": 2048,
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        *chat_turns,
                    ],
                }
                if use_json_mode:
                    body["response_format"] = {"type": "json_object"}
                resp = client.post(
                    f"{self.base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json=body,
                )
                if resp.status_code == 429 and attempt == 0:
                    wait_s = float(resp.headers.get("retry-after") or 2.0)
                    time.sleep(min(wait_s, 3.0))
                    continue
                if resp.status_code == 400 and use_json_mode and attempt < 2:
                    use_json_mode = False
                    continue
                resp.raise_for_status()
                content = resp.json()["choices"][0]["message"]["content"]
                break
        parsed = _extract_json_block(content)
        usage = resp.json().get("usage") if "resp" in locals() else None
        return ProviderInterpretationResult(
            provider_name=self.provider_name,
            model_name=self.model_name,
            status=str(parsed.get("status", "proposed")),
            interpretation=str(parsed.get("interpretation", "")),
            operations=list(parsed.get("operations") or []),
            candidates=list(parsed.get("candidates") or []),
            variations=list(parsed.get("variations") or []),
            usage_metrics={
                "provider": self.provider_name,
                "model": self.model_name,
                **(usage if isinstance(usage, dict) else {}),
            },
        )


class AnthropicAdapter(BaseAIProviderAdapter):
    def __init__(self, api_key: str, model: str, timeout: float) -> None:
        self.provider_name = "anthropic"
        self.api_key = api_key
        self.model_name = model or "claude-3-5-sonnet-latest"
        self.timeout = timeout

    def interpret(
        self,
        *,
        prompt: str,
        scene_context: dict[str, Any],
        clarify_node_ids: list[str] | None = None,
    ) -> ProviderInterpretationResult:
        chat_turns = _build_llm_chat_messages(prompt, scene_context, clarify_node_ids)
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": self.api_key,
                    "anthropic-version": "2023-06-01",
                },
                json={
                    "model": self.model_name,
                    "max_tokens": 1400,
                    "system": SYSTEM_PROMPT,
                    "messages": chat_turns,
                },
            )
            resp.raise_for_status()
            content = resp.json()["content"][0]["text"]
        parsed = _extract_json_block(content)
        usage = resp.json().get("usage") if "resp" in locals() else None
        return ProviderInterpretationResult(
            provider_name=self.provider_name,
            model_name=self.model_name,
            status=str(parsed.get("status", "proposed")),
            interpretation=str(parsed.get("interpretation", "")),
            operations=list(parsed.get("operations") or []),
            candidates=list(parsed.get("candidates") or []),
            variations=list(parsed.get("variations") or []),
            usage_metrics={
                "provider": self.provider_name,
                "model": self.model_name,
                **(usage if isinstance(usage, dict) else {}),
            },
        )


class GeminiAdapter(BaseAIProviderAdapter):
    def __init__(self, api_key: str, model: str, timeout: float) -> None:
        self.provider_name = "gemini"
        self.api_key = api_key
        self.model_name = model or "gemini-2.0-flash"
        self.timeout = timeout

    def interpret(
        self,
        *,
        prompt: str,
        scene_context: dict[str, Any],
        clarify_node_ids: list[str] | None = None,
    ) -> ProviderInterpretationResult:
        chat_turns = _build_llm_chat_messages(prompt, scene_context, clarify_node_ids)
        gemini_contents = [
            {
                "role": "model" if m["role"] == "assistant" else "user",
                "parts": [{"text": m["content"]}],
            }
            for m in chat_turns
        ]
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model_name}:generateContent?key={self.api_key}"
        )
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(
                url,
                json={
                    "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                    "contents": gemini_contents,
                    "generationConfig": {"responseMimeType": "application/json"},
                },
            )
            resp.raise_for_status()
            content = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        parsed = _extract_json_block(content)
        usage = resp.json().get("usage") if "resp" in locals() else None
        return ProviderInterpretationResult(
            provider_name=self.provider_name,
            model_name=self.model_name,
            status=str(parsed.get("status", "proposed")),
            interpretation=str(parsed.get("interpretation", "")),
            operations=list(parsed.get("operations") or []),
            candidates=list(parsed.get("candidates") or []),
            variations=list(parsed.get("variations") or []),
            usage_metrics={
                "provider": self.provider_name,
                "model": self.model_name,
                **(usage if isinstance(usage, dict) else {}),
            },
        )


class OllamaAdapter(BaseAIProviderAdapter):
    def __init__(self, base_url: str, model: str, timeout: float) -> None:
        self.provider_name = "ollama"
        self.base_url = base_url.rstrip("/")
        self.model_name = model or "qwen2.5:7b-instruct"
        self.timeout = timeout

    def interpret(
        self,
        *,
        prompt: str,
        scene_context: dict[str, Any],
        clarify_node_ids: list[str] | None = None,
    ) -> ProviderInterpretationResult:
        chat_turns = _build_llm_chat_messages(prompt, scene_context, clarify_node_ids)
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(
                f"{self.base_url}/api/chat",
                json={
                    "model": self.model_name,
                    "format": "json",
                    "think": False,
                    "stream": False,
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        *chat_turns,
                    ],
                },
            )
            resp.raise_for_status()
            content = resp.json()["message"]["content"]
        parsed = _extract_json_block(content)
        usage = resp.json().get("usage") if "resp" in locals() else None
        return ProviderInterpretationResult(
            provider_name=self.provider_name,
            model_name=self.model_name,
            status=str(parsed.get("status", "proposed")),
            interpretation=str(parsed.get("interpretation", "")),
            operations=list(parsed.get("operations") or []),
            candidates=list(parsed.get("candidates") or []),
            variations=list(parsed.get("variations") or []),
            usage_metrics={
                "provider": self.provider_name,
                "model": self.model_name,
                **(usage if isinstance(usage, dict) else {}),
            },
        )


def resolve_ai_runtime(settings: Settings) -> tuple[dict[str, Any], BaseAIProviderAdapter | None]:
    if not settings.AI_ENABLED or settings.AI_PROVIDER == "disabled":
        return (
            {
                "enabled": False,
                "provider": "disabled",
                "model": None,
                "externalLlmConfigured": False,
                "reason": "AI assistant is disabled via backend configuration.",
            },
            None,
        )

    pref = settings.AI_PROVIDER
    openai_key = settings.OPENAI_API_KEY or (settings.AI_API_KEY if pref == "openai" else None)
    groq_key = settings.GROQ_API_KEY or (settings.AI_API_KEY if pref == "groq" else None)
    anthropic_key = settings.ANTHROPIC_API_KEY or (settings.AI_API_KEY if pref == "anthropic" else None)
    gemini_key = settings.GEMINI_API_KEY or (settings.AI_API_KEY if pref == "gemini" else None)

    if pref == "openai":
        if not openai_key:
            raise AppError("OPENAI_API_KEY or AI_API_KEY must be set for OpenAI provider.", code="AI_NOT_CONFIGURED", status_code=503)
        adapter = OpenAICompatibleAdapter(openai_key, settings.AI_MODEL, settings.AI_BASE_URL, settings.AI_REQUEST_TIMEOUT_SEC)
        return (
            {"enabled": True, "provider": "openai", "model": adapter.model_name, "externalLlmConfigured": True, "reason": None},
            adapter,
        )
    if pref == "groq":
        if not groq_key:
            raise AppError("GROQ_API_KEY or AI_API_KEY must be set for Groq provider.", code="AI_NOT_CONFIGURED", status_code=503)
        adapter = OpenAICompatibleAdapter(
            groq_key,
            settings.AI_MODEL,
            settings.AI_BASE_URL or "https://api.groq.com/openai/v1",
            settings.AI_REQUEST_TIMEOUT_SEC,
            provider_name="groq",
        )
        return (
            {"enabled": True, "provider": "groq", "model": adapter.model_name, "externalLlmConfigured": True, "reason": None},
            adapter,
        )
    if pref == "anthropic":
        if not anthropic_key:
            raise AppError("ANTHROPIC_API_KEY or AI_API_KEY must be set for Anthropic provider.", code="AI_NOT_CONFIGURED", status_code=503)
        adapter = AnthropicAdapter(anthropic_key, settings.AI_MODEL, settings.AI_REQUEST_TIMEOUT_SEC)
        return (
            {"enabled": True, "provider": "anthropic", "model": adapter.model_name, "externalLlmConfigured": True, "reason": None},
            adapter,
        )
    if pref == "gemini":
        if not gemini_key:
            raise AppError("GEMINI_API_KEY or AI_API_KEY must be set for Gemini provider.", code="AI_NOT_CONFIGURED", status_code=503)
        adapter = GeminiAdapter(gemini_key, settings.AI_MODEL, settings.AI_REQUEST_TIMEOUT_SEC)
        return (
            {"enabled": True, "provider": "gemini", "model": adapter.model_name, "externalLlmConfigured": True, "reason": None},
            adapter,
        )
    if pref == "ollama":
        adapter = OllamaAdapter(settings.OLLAMA_BASE_URL, settings.AI_MODEL, settings.AI_REQUEST_TIMEOUT_SEC)
        return (
            {"enabled": True, "provider": "ollama", "model": adapter.model_name, "externalLlmConfigured": True, "reason": None},
            adapter,
        )
    if pref == "auto":
        if groq_key:
            adapter = OpenAICompatibleAdapter(
                groq_key,
                settings.AI_MODEL,
                settings.AI_BASE_URL or "https://api.groq.com/openai/v1",
                settings.AI_REQUEST_TIMEOUT_SEC,
                provider_name="groq",
            )
            return (
                {"enabled": True, "provider": "groq", "model": adapter.model_name, "externalLlmConfigured": True, "reason": None},
                adapter,
            )
        if openai_key:
            adapter = OpenAICompatibleAdapter(openai_key, settings.AI_MODEL, settings.AI_BASE_URL, settings.AI_REQUEST_TIMEOUT_SEC)
            return (
                {"enabled": True, "provider": "openai", "model": adapter.model_name, "externalLlmConfigured": True, "reason": None},
                adapter,
            )
        if anthropic_key:
            adapter = AnthropicAdapter(anthropic_key, settings.AI_MODEL, settings.AI_REQUEST_TIMEOUT_SEC)
            return (
                {"enabled": True, "provider": "anthropic", "model": adapter.model_name, "externalLlmConfigured": True, "reason": None},
                adapter,
            )
        if gemini_key:
            adapter = GeminiAdapter(gemini_key, settings.AI_MODEL, settings.AI_REQUEST_TIMEOUT_SEC)
            return (
                {"enabled": True, "provider": "gemini", "model": adapter.model_name, "externalLlmConfigured": True, "reason": None},
                adapter,
            )

    fallback = DeterministicSceneInterpreter()
    return (
        {
            "enabled": True,
            "provider": fallback.provider_name,
            "model": fallback.model_name,
            "externalLlmConfigured": False,
            "reason": "Using built-in deterministic spatial interpreter (set AI_PROVIDER and provider API key to attach an external LLM).",
        },
        fallback,
    )
