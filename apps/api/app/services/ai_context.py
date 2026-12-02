from __future__ import annotations

import math
import re
from typing import Any
from uuid import UUID

from sqlalchemy import asc, desc, select
from sqlalchemy.orm import Session

from app.db.models import (
    AssetDefinitionModel,
    EditOperationModel,
    ProjectModel,
    ReconstructionRunModel,
    RepresentationModel,
    SceneModel,
    SceneNodeModel,
)


def _extract_semantic_labels(node: SceneNodeModel) -> list[str]:
    labels: list[str] = [node.node_type]
    meta = node.metadata_json or {}
    for key in ("classification", "category", "label", "semanticLabel"):
        val = meta.get(key)
        if isinstance(val, str) and val.strip():
            labels.append(val.strip().lower())
    tags = meta.get("tags") or meta.get("semanticLabels") or meta.get("classifications") or meta.get("aiDetectedObjects")
    if isinstance(tags, list):
        for t in tags:
            if isinstance(t, str) and t.strip():
                labels.append(t.strip().lower())
    # Tokenize object name (e.g. "Calibration Cube" -> ["calibration", "cube"])
    for tok in re.findall(r"[a-z0-9]+", node.name.lower()):
        if tok not in labels:
            labels.append(tok)
    return labels


def _node_world_bounds_and_measurements(
    node: SceneNodeModel, unit_system: str
) -> dict[str, Any]:
    bounds = node.bounds
    transform = node.transform or {}
    tr = transform.get("translation") or {"x": 0.0, "y": 0.0, "z": 0.0}
    scl = transform.get("scale") or {"x": 1.0, "y": 1.0, "z": 1.0}

    tx, ty, tz = float(tr.get("x", 0.0)), float(tr.get("y", 0.0)), float(tr.get("z", 0.0))
    sx, sy, sz = float(scl.get("x", 1.0)), float(scl.get("y", 1.0)), float(scl.get("z", 1.0))

    if bounds and isinstance(bounds.get("min"), dict) and isinstance(bounds.get("max"), dict):
        mn = bounds["min"]
        mx = bounds["max"]
        min_x = float(mn["x"]) * sx + tx
        min_y = float(mn["y"]) * sy + ty
        min_z = float(mn["z"]) * sz + tz
        max_x = float(mx["x"]) * sx + tx
        max_y = float(mx["y"]) * sy + ty
        max_z = float(mx["z"]) * sz + tz
        lo_x, hi_x = min(min_x, max_x), max(min_x, max_x)
        lo_y, hi_y = min(min_y, max_y), max(min_y, max_y)
        lo_z, hi_z = min(min_z, max_z), max(min_z, max_z)
        w = round(hi_x - lo_x, 4)
        h = round(hi_y - lo_y, 4)
        d = round(hi_z - lo_z, 4)
        center = [
            round((lo_x + hi_x) * 0.5, 4),
            round((lo_y + hi_y) * 0.5, 4),
            round((lo_z + hi_z) * 0.5, 4),
        ]
        return {
            "hasBounds": True,
            "worldBounds": {
                "min": {"x": round(lo_x, 4), "y": round(lo_y, 4), "z": round(lo_z, 4)},
                "max": {"x": round(hi_x, 4), "y": round(hi_y, 4), "z": round(hi_z, 4)},
            },
            "dimensions": {"width": w, "height": h, "depth": d, "unit": unit_system},
            "diagonal": round(math.sqrt(w * w + h * h + d * d), 4),
            "center": center,
        }

    return {
        "hasBounds": False,
        "worldBounds": None,
        "dimensions": None,
        "diagonal": None,
        "center": [round(tx, 4), round(ty, 4), round(tz, 4)],
    }


def build_compact_scene_context(
    db: Session,
    project: ProjectModel,
    scene: SceneModel,
    *,
    selected_node_ids: list[UUID] | None = None,
    selected_point_indices: list[int] | None = None,
) -> dict[str, Any]:
    """Assemble compact structured scene metadata for AI reasoning without raw point arrays."""
    nodes = list(
        db.scalars(
            select(SceneNodeModel)
            .where(SceneNodeModel.scene_id == scene.id)
            .order_by(asc(SceneNodeModel.sort_order), asc(SceneNodeModel.created_at))
        ).all()
    )
    reps = list(
        db.scalars(
            select(RepresentationModel)
            .where(RepresentationModel.scene_id == scene.id)
            .order_by(asc(RepresentationModel.created_at))
        ).all()
    )
    rep_map = {str(r.id): r for r in reps}

    ops = list(
        db.scalars(
            select(EditOperationModel)
            .where(EditOperationModel.scene_id == scene.id)
            .order_by(desc(EditOperationModel.sequence_number))
            .limit(12)
        ).all()
    )
    current_seq = max((op.sequence_number for op in ops), default=0)

    latest_run = db.scalar(
        select(ReconstructionRunModel)
        .join(RepresentationModel, RepresentationModel.source_run_id == ReconstructionRunModel.id)
        .where(RepresentationModel.scene_id == scene.id)
        .order_by(desc(ReconstructionRunModel.created_at))
        .limit(1)
    )
    scale_status = "arbitrary"
    if latest_run and latest_run.scale_metadata:
        scale_status = str(latest_run.scale_metadata.get("status", "arbitrary"))

    selected_set = {str(nid) for nid in (selected_node_ids or [])}
    node_summaries: list[dict[str, Any]] = []
    known_measurements: list[dict[str, Any]] = []

    for n in nodes:
        nid = str(n.id)
        rep = rep_map.get(str(n.representation_id)) if n.representation_id else None
        hidden_pts = (n.metadata_json or {}).get("hiddenPointIndices") or []
        geom_meas = _node_world_bounds_and_measurements(n, project.unit_system)
        classifications = _extract_semantic_labels(n)

        node_summaries.append(
            {
                "id": nid,
                "parentId": str(n.parent_id) if n.parent_id else None,
                "name": n.name,
                "nodeType": n.node_type,
                "classifications": classifications,
                "visible": n.visible,
                "locked": n.locked,
                "selected": nid in selected_set,
                "sortOrder": n.sort_order,
                "transform": n.transform,
                "bounds": n.bounds,
                "worldBounds": geom_meas["worldBounds"],
                "dimensions": geom_meas["dimensions"],
                "center": geom_meas["center"],
                "assetDefinitionId": str(n.asset_definition_id) if n.asset_definition_id else None,
                "librarySlug": (n.metadata_json or {}).get("librarySlug"),
                "parametricConfig": n.parametric_config,
                "materialOverrides": n.material_overrides,
                "representationId": str(n.representation_id) if n.representation_id else None,
                "representationKind": rep.kind if rep else None,
                "representationFormat": rep.format if rep else None,
                "elementCount": rep.element_count if rep else None,
                "hiddenPointCount": len(hidden_pts) if isinstance(hidden_pts, list) else 0,
            }
        )

        if geom_meas["hasBounds"]:
            wb = geom_meas["worldBounds"]
            mn, mx = wb["min"], wb["max"]
            span_y = max(0.2, float(mx["y"]) - float(mn["y"]))
            known_measurements.append(
                {
                    "nodeId": nid,
                    "name": n.name,
                    "dimensions": geom_meas["dimensions"],
                    "diagonal": geom_meas["diagonal"],
                    "center": geom_meas["center"],
                    "worldBounds": wb,
                    "suggestedPlacements": {
                        "groundFloorY": round(float(mn["y"]) + min(1.05, span_y * 0.28), 3),
                        "upperFloorY": round(float(mn["y"]) + span_y * 0.68, 3),
                        "roofY": round(float(mx["y"]), 3),
                        "frontBoundsZ": round(float(mx["z"]), 3),
                        "backBoundsZ": round(float(mn["z"]), 3),
                    },
                    "scaleStatus": scale_status,
                }
            )

    from app.services.library_catalog import ensure_library_seeded
    from app.services.material_library import MATERIAL_LIBRARY

    ensure_library_seeded(db)
    catalog_rows = list(
        db.scalars(
            select(AssetDefinitionModel)
            .where(AssetDefinitionModel.is_active.is_(True))
            .order_by(asc(AssetDefinitionModel.slug))
        ).all()
    )

    return {
        "projectId": str(project.id),
        "projectName": project.name,
        "projectCategory": project.category,
        "unitSystem": project.unit_system,
        "scaleStatus": scale_status,
        "sceneId": str(scene.id),
        "sceneName": scene.name,
        "sceneVersionSequence": current_seq,
        "coordinateConvention": scene.coordinate_convention,
        "selectedNodeIds": [str(x) for x in (selected_node_ids or [])],
        "selectedPointCount": len(selected_point_indices or []),
        "selectedPointIndices": (selected_point_indices or [])[:5000],
        "nodes": node_summaries,
        "catalogAssets": [
            {
                "id": str(a.id),
                "slug": a.slug,
                "name": a.name,
                "category": a.category_id or a.category,
                "subcategory": a.subcategory_id or a.subcategory,
                "assetType": a.asset_type,
                "defaultDimensions": a.default_dimensions,
                "tags": (a.tags or [])[:6],
                "variants": [
                    {"id": v.get("id"), "name": v.get("name")}
                    for v in (a.variants or [])[:4]
                    if isinstance(v, dict)
                ],
            }
            for a in catalog_rows
        ],
        "availableMaterials": [
            {"id": m["id"], "name": m["name"], "category": m["category"]}
            for m in MATERIAL_LIBRARY
        ],
        "representations": [
            {
                "id": str(r.id),
                "kind": r.kind,
                "format": r.format,
                "elementCount": r.element_count,
                "bounds": r.bounds,
            }
            for r in reps
        ],
        "knownMeasurements": known_measurements,
        "recentOperations": [
            {
                "sequenceNumber": op.sequence_number,
                "operationType": op.operation_type,
                "status": op.status,
                "targetNodeId": (op.target or {}).get("nodeId"),
            }
            for op in ops
        ],
    }
