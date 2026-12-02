from __future__ import annotations

import math
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from stark_operation_schema import (
    AIPreviewData,
    AIValidationCheck,
    AIValidationReport,
    StructuredAIOperation,
)

from app.db.models import (
    AssetDefinitionModel,
    EditOperationModel,
    ProjectMemberModel,
    ProjectModel,
    RepresentationModel,
    SceneModel,
    SceneNodeModel,
    SceneTemplateModel,
)
from app.services.ai_context import _node_world_bounds_and_measurements
from app.services.library_catalog import ensure_library_seeded
from app.services.material_library import MATERIAL_BY_ID
from app.services.procedural_3d import DEFAULT_ELEMENT_DIMENSIONS
from app.services.template_catalog import ensure_templates_seeded

MUTATING_AI_OPS = {
    "delete_segment",
    "transform_node",
    "crop_region",
    "hide_node",
    "show_node",
    "merge_segments",
    "split_segment",
    "recolor_region",
    "create_annotation",
    "denoise_region",
    "add_object",
    "duplicate_node",
    "rename_node",
    "create_object",
    "instantiate_asset",
    "create_group",
    "transform_object",
    "update_parameters",
    "apply_material",
    "delete_object",
    "duplicate_object",
    "group_objects",
    "align_objects",
    "create_parametric_wall",
    "create_room",
    "add_wall_opening",
    "create_layout",
    "update_scene_properties",
}

CREATION_AI_OPS = {
    "add_object",
    "create_object",
    "instantiate_asset",
    "create_group",
    "create_parametric_wall",
    "create_room",
    "create_layout",
    "update_scene_properties",
}

POINT_CLOUD_ONLY_OPS = {
    "crop_region",
    "merge_segments",
    "split_segment",
    "denoise_region",
}


def _is_finite_vec3(v: dict[str, Any] | None) -> bool:
    if not isinstance(v, dict):
        return False
    return all(
        isinstance(v.get(k), (int, float)) and math.isfinite(float(v[k]))
        for k in ("x", "y", "z")
    )


def validate_and_preview_ai_operations(
    db: Session,
    project: ProjectModel,
    scene: SceneModel,
    membership: ProjectMemberModel,
    operations: list[StructuredAIOperation],
    *,
    expected_scene_version: int | None = None,
    scale_status: str = "arbitrary",
) -> tuple[AIValidationReport, AIPreviewData]:
    """Validate structured AI operations strictly and generate before/after preview metadata."""
    current_seq = (
        db.scalar(
            select(func.max(EditOperationModel.sequence_number)).where(
                EditOperationModel.scene_id == scene.id
            )
        )
        or 0
    )

    nodes = list(
        db.scalars(select(SceneNodeModel).where(SceneNodeModel.scene_id == scene.id)).all()
    )
    node_map: dict[UUID, SceneNodeModel] = {n.id: n for n in nodes}

    reps = list(
        db.scalars(
            select(RepresentationModel).where(RepresentationModel.scene_id == scene.id)
        ).all()
    )
    rep_map: dict[UUID, RepresentationModel] = {r.id: r for r in reps}

    checks: list[AIValidationCheck] = []
    warnings: list[str] = []
    errors: list[str] = []

    if scale_status == "arbitrary":
        warnings.append(
            "Scene scale is uncalibrated (arbitrary SfM units). Numeric distances reflect relative units."
        )

    if not operations:
        errors.append("No structured operations were proposed.")
        checks.append(AIValidationCheck(name="operations_non_empty", passed=False, message="Operations list is empty."))
        return (
            AIValidationReport(
                valid=False,
                checks=checks,
                warnings=warnings,
                errors=errors,
                sceneVersionSequence=int(current_seq),
            ),
            AIPreviewData(summary="Invalid empty proposal.", warnings=warnings),
        )

    # 1. Permission check
    requires_edit = any(op.operation_type in MUTATING_AI_OPS for op in operations)
    can_edit = membership.role in ("owner", "editor")
    if requires_edit and not can_edit:
        errors.append("Your project role does not have edit permission.")
        checks.append(AIValidationCheck(name="permission", passed=False, message="Read-only member cannot mutate scene."))
    else:
        checks.append(AIValidationCheck(name="permission", passed=True, message="User role authorized for requested operations."))

    # 2. Scene version freshness check
    if expected_scene_version is not None and int(current_seq) != int(expected_scene_version):
        errors.append(
            f"Scene version changed ({expected_scene_version} -> {current_seq}). Regenerate proposal against current scene state."
        )
        checks.append(AIValidationCheck(name="scene_version", passed=False, message="Stale scene version detected."))
    else:
        checks.append(AIValidationCheck(name="scene_version", passed=True, message=f"Scene sequence #{current_seq} is current."))

    affected_objects: list[dict[str, Any]] = []
    seen_affected: set[UUID] = set()
    before_nodes: dict[str, Any] = {}
    after_nodes: dict[str, Any] = {}
    estimated_changes: dict[str, Any] = {}
    summaries: list[str] = []

    for op in operations:
        op_type = op.operation_type
        params = op.parameters or {}

        # 3. Target existence check (optional for scene-root creation & layout ops)
        if not op.target_node_ids and op_type not in CREATION_AI_OPS:
            errors.append(f"Operation '{op_type}' is missing targetNodeIds.")
            checks.append(AIValidationCheck(name=f"targets_{op_type}", passed=False, message="No target node IDs provided."))
            continue

        resolved_targets: list[SceneNodeModel] = []
        missing_ids: list[str] = []
        for tid in op.target_node_ids:
            n = node_map.get(tid)
            if n is None:
                if op_type not in CREATION_AI_OPS:
                    missing_ids.append(str(tid))
            else:
                resolved_targets.append(n)

        if missing_ids:
            errors.append(f"Target node(s) missing or deleted: {', '.join(missing_ids)}.")
            checks.append(AIValidationCheck(name=f"targets_{op_type}", passed=False, message="Target node not found in active scene."))
            continue
        checks.append(
            AIValidationCheck(
                name=f"targets_{op_type}",
                passed=True,
                message=f"Verified {len(resolved_targets)} target node(s)." if resolved_targets else "Scene-root procedural creation.",
            )
        )

        # Collect affected objects snapshot
        for n in resolved_targets:
            rep = rep_map.get(n.representation_id) if n.representation_id else None
            if n.id not in seen_affected:
                seen_affected.add(n.id)
                affected_objects.append(
                    {
                        "nodeId": str(n.id),
                        "name": n.name,
                        "nodeType": n.node_type,
                        "visible": n.visible,
                        "locked": n.locked,
                        "elementCount": rep.element_count if rep else None,
                    }
                )
            before_nodes[str(n.id)] = {
                "name": n.name,
                "visible": n.visible,
                "transform": n.transform,
                "bounds": n.bounds,
                "elementCount": rep.element_count if rep else None,
            }

        # 4. Lock check for mutating ops (visibility toggle & creation allowed)
        lock_sensitive = op_type in (MUTATING_AI_OPS - {"hide_node", "show_node", "create_annotation", "duplicate_node", "duplicate_object"} - CREATION_AI_OPS)
        locked_targets = [n.name for n in resolved_targets if n.locked]
        if lock_sensitive and locked_targets:
            errors.append(f"Target node(s) locked: {', '.join(locked_targets)}. Unlock before modifying.")
            checks.append(AIValidationCheck(name=f"lock_{op_type}", passed=False, message=f"Locked: {', '.join(locked_targets)}"))
        else:
            checks.append(AIValidationCheck(name=f"lock_{op_type}", passed=True, message="Lock constraints satisfied."))

        # 5. Operation compatibility & parameter integrity checks
        if op_type in POINT_CLOUD_ONLY_OPS:
            non_pc = [n.name for n in resolved_targets if n.node_type != "point_cloud" or not n.representation_id]
            if non_pc:
                errors.append(f"Operation '{op_type}' requires point_cloud nodes with geometry; incompatible: {', '.join(non_pc)}.")
                checks.append(AIValidationCheck(name=f"compat_{op_type}", passed=False, message="Node type incompatible."))
                continue

        if op_type == "recolor_region":
            non_recolorable = [
                n.name for n in resolved_targets
                if n.node_type not in ("point_cloud", "mesh") or not n.representation_id
            ]
            if non_recolorable:
                errors.append(f"Operation 'recolor_region' requires point_cloud or mesh geometry; incompatible: {', '.join(non_recolorable)}.")
                checks.append(AIValidationCheck(name="compat_recolor_region", passed=False, message="Node type incompatible."))
                continue

        if op_type == "merge_segments" and len(resolved_targets) < 2:
            errors.append("merge_segments requires at least 2 point_cloud nodes.")
            checks.append(AIValidationCheck(name="compat_merge", passed=False, message="Fewer than 2 merge inputs."))
            continue

        if op_type in ("transform_node", "transform_object"):
            xf = params.get("transform") or {}
            tr = xf.get("translation")
            scl = xf.get("scale")
            rot = xf.get("rotation")
            valid_xf = (
                _is_finite_vec3(tr)
                and _is_finite_vec3(scl)
                and isinstance(rot, dict)
                and all(math.isfinite(float(rot.get(k, 0.0))) for k in ("x", "y", "z", "w"))
                and all(abs(float(scl[k])) > 1e-4 for k in ("x", "y", "z"))
            )
            if not valid_xf:
                errors.append("Invalid or degenerate transform values (zero scale or non-finite coordinate).")
                checks.append(AIValidationCheck(name="transform_valid", passed=False, message="Invalid transform matrix values."))
            else:
                checks.append(AIValidationCheck(name="transform_valid", passed=True, message="Finite non-degenerate transform."))
                t0 = resolved_targets[0]
                after_nodes[str(t0.id)] = {**(before_nodes[str(t0.id)]), "transform": xf}
                summaries.append(f"Transform '{t0.name}'")

        elif op_type in ("hide_node", "show_node"):
            new_vis = op_type == "show_node"
            for t in resolved_targets:
                after_nodes[str(t.id)] = {**(before_nodes[str(t.id)]), "visible": new_vis}
            summaries.append(f"{'Show' if new_vis else 'Hide'} {', '.join(t.name for t in resolved_targets)}")

        elif op_type == "delete_segment":
            t0 = resolved_targets[0]
            indices = params.get("indices") or []
            min_b = params.get("minBound")
            max_b = params.get("maxBound")
            rep = rep_map.get(t0.representation_id) if t0.representation_id else None
            if (indices or (min_b and max_b)) and rep and rep.element_count is not None:
                if len(indices) >= int(rep.element_count):
                    errors.append("Cannot delete 100% of points in segment.")
                    checks.append(AIValidationCheck(name="geometry_integrity", passed=False, message="Deletion would empty point cloud."))
                else:
                    estimated_changes["estimatedPointsRemoved"] = len(indices) if indices else "region"
                    after_nodes[str(t0.id)] = {
                        **(before_nodes[str(t0.id)]),
                        "elementCount": max(1, int(rep.element_count) - len(indices)),
                    }
            else:
                after_nodes[str(t0.id)] = {"deleted": True, "name": t0.name}
                estimated_changes["deletedNode"] = t0.name
            summaries.append(f"Delete segment '{t0.name}'")

        elif op_type in ("crop_region", "recolor_region", "denoise_region", "split_segment"):
            t0 = resolved_targets[0]
            rep = rep_map.get(t0.representation_id) if t0.representation_id else None
            if min_b := params.get("minBound"):
                max_b = params.get("maxBound")
                if not (isinstance(min_b, list) and isinstance(max_b, list) and len(min_b) == 3 and len(max_b) == 3):
                    errors.append("Invalid bounding box parameters.")
                    checks.append(AIValidationCheck(name="bounds_valid", passed=False, message="minBound/maxBound must have 3 floats."))
                else:
                    checks.append(AIValidationCheck(name="bounds_valid", passed=True, message="Bounding box valid."))
            if rep and rep.element_count is not None and op_type == "denoise_region" and rep.element_count <= 4:
                errors.append("Point cloud too small for outlier denoising.")
                checks.append(AIValidationCheck(name="geometry_integrity", passed=False, message="Too few points."))
            after_nodes[str(t0.id)] = {**(before_nodes[str(t0.id)]), "modifiedBy": op_type}
            summaries.append(f"{op_type} on '{t0.name}'")

        elif op_type == "merge_segments":
            total_pts = sum(
                int(rep_map[t.representation_id].element_count or 0)
                for t in resolved_targets
                if t.representation_id and t.representation_id in rep_map
            )
            estimated_changes["mergedElementCount"] = total_pts
            summaries.append(f"Merge {len(resolved_targets)} segments ({total_pts} pts)")

        elif op_type == "measure_distance":
            if len(resolved_targets) < 2:
                errors.append("measure_distance requires 2 target nodes.")
                checks.append(AIValidationCheck(name="measure_targets", passed=False, message="Need 2 nodes."))
            else:
                a, b = resolved_targets[0], resolved_targets[1]
                ma = _node_world_bounds_and_measurements(a, project.unit_system)
                mb = _node_world_bounds_and_measurements(b, project.unit_system)
                ca = ma["center"]
                cb = mb["center"]
                dist = math.sqrt(sum((ca[i] - cb[i]) ** 2 for i in range(3)))
                estimated_changes["centerDistance"] = round(dist, 4)
                estimated_changes["unitSystem"] = project.unit_system
                estimated_changes["scaleStatus"] = scale_status
                estimated_changes["fromCenter"] = ca
                estimated_changes["toCenter"] = cb
                estimated_changes["fromNodeName"] = a.name
                estimated_changes["toNodeName"] = b.name
                summaries.append(
                    f"Distance({a.name} ↔ {b.name}) ≈ {dist:.4f} {project.unit_system}"
                )

        elif op_type == "create_annotation":
            pos = params.get("position")
            if not _is_finite_vec3(pos):
                errors.append("Annotation position coordinates must be finite numbers.")
                checks.append(AIValidationCheck(name="annotation_pos", passed=False, message="Invalid annotation position."))
            else:
                estimated_changes["annotationLabel"] = params.get("label", "AI Note")
                estimated_changes["annotationPosition"] = pos
                summaries.append(f"Create annotation '{params.get('label', 'AI Note')}'")

        elif op_type == "select_object":
            estimated_changes["selectedNodeIds"] = [str(t.id) for t in resolved_targets]
            summaries.append(f"Select {', '.join(t.name for t in resolved_targets)}")

        elif op_type == "add_object":
            kind = str(params.get("kind") or "box").lower()
            el_name = str(params.get("name") or kind.replace("_", " ").title())
            dims = params.get("dimensions") or {}
            dw, dh, dd = DEFAULT_ELEMENT_DIMENSIONS.get(kind, (1.2, 1.2, 1.2))
            w = float(dims.get("width", dw) or dw)
            h = float(dims.get("height", dh) or dh)
            d = float(dims.get("depth", dd) or dd)
            if not (w > 0 and h > 0 and d > 0 and math.isfinite(w) and math.isfinite(h) and math.isfinite(d)):
                errors.append(f"Invalid dimensions for '{el_name}'.")
                checks.append(AIValidationCheck(name="dimensions_valid", passed=False, message="Dimensions must be positive finite numbers."))
            else:
                checks.append(AIValidationCheck(name="dimensions_valid", passed=True, message=f"Generated {kind} dimensions ({w:.2f}x{h:.2f}x{d:.2f}) valid."))
                added_list = estimated_changes.setdefault("addedObjects", [])
                added_list.append({"kind": kind, "name": el_name, "width": round(w, 3), "height": round(h, 3), "depth": round(d, 3)})
                summaries.append(f"Add {el_name} ({kind})")

        elif op_type == "duplicate_node":
            t0 = resolved_targets[0]
            new_name = str(params.get("newName") or f"{t0.name} (Copy)")
            estimated_changes["duplicatedFrom"] = t0.name
            estimated_changes["newName"] = new_name
            summaries.append(f"Duplicate '{t0.name}' as '{new_name}'")

        elif op_type == "rename_node":
            t0 = resolved_targets[0]
            new_name = str(params.get("newName") or "").strip()
            if not new_name:
                errors.append("rename_node requires a non-empty newName.")
                checks.append(AIValidationCheck(name="rename_valid", passed=False, message="Empty target name."))
            else:
                after_nodes[str(t0.id)] = {**(before_nodes[str(t0.id)]), "name": new_name}
                summaries.append(f"Rename '{t0.name}' -> '{new_name}'")

        elif op_type in ("instantiate_asset", "create_object", "create_parametric_wall"):
            ensure_library_seeded(db)
            slug = str(
                params.get("assetSlug")
                or ("arch.wall" if op_type == "create_parametric_wall" else "shape.cube")
            )
            asset_def = db.scalar(
                select(AssetDefinitionModel).where(
                    AssetDefinitionModel.slug == slug,
                    AssetDefinitionModel.is_active.is_(True),
                )
            )
            if asset_def is None:
                errors.append(f"Catalog asset '{slug}' is unavailable.")
                checks.append(AIValidationCheck(name=f"asset_{slug}", passed=False, message="Asset unavailable in catalog."))
            else:
                checks.append(AIValidationCheck(name=f"asset_{slug}", passed=True, message=f"Verified catalog asset '{asset_def.name}'."))
                dd = asset_def.default_dimensions or {"width": 1.2, "height": 1.2, "depth": 1.2}
                pos = params.get("position") or {"x": 0.0, "y": 0.0, "z": 0.0}
                el_name = str(params.get("name") or asset_def.name)
                added_list = estimated_changes.setdefault("addedObjects", [])
                added_list.append({
                    "kind": slug,
                    "name": el_name,
                    "width": float((params.get("parametricConfig") or {}).get("length") or dd.get("width", 1.2)),
                    "height": float((params.get("parametricConfig") or {}).get("height") or dd.get("height", 1.2)),
                    "depth": float((params.get("parametricConfig") or {}).get("thickness") or dd.get("depth", 1.2)),
                    "position": pos,
                    "materialId": params.get("materialId"),
                })
                summaries.append(f"Create '{el_name}' ({slug})")

        elif op_type == "create_room":
            rw = float(params.get("width", 5.0))
            rl = float(params.get("length", 4.0))
            rh = float(params.get("height", 3.0))
            if not (rw > 0.5 and rl > 0.5 and rh > 1.0):
                errors.append("Room dimensions must be positive (width > 0.5, length > 0.5, height > 1.0).")
                checks.append(AIValidationCheck(name="room_dims", passed=False, message="Invalid room dimensions."))
            else:
                checks.append(AIValidationCheck(name="room_dims", passed=True, message=f"Validated room plan ({rw:.2f}m × {rl:.2f}m × {rh:.2f}m)."))
                added_list = estimated_changes.setdefault("addedObjects", [])
                added_list.extend([
                    {"kind": "arch.floor", "name": "Room Floor Slab", "width": rw, "height": 0.16, "depth": rl},
                    {"kind": "arch.wall", "name": "North Wall", "width": rw, "height": rh, "depth": 0.18},
                    {"kind": "arch.wall", "name": "South Wall", "width": rw, "height": rh, "depth": 0.18},
                    {"kind": "arch.wall", "name": "West Wall", "width": rl, "height": rh, "depth": 0.18},
                    {"kind": "arch.wall", "name": "East Wall", "width": rl, "height": rh, "depth": 0.18},
                ])
                summaries.append(f"Create {rw}m × {rl}m × {rh}m Room (Floor + 4 Walls)")

        elif op_type == "create_layout":
            ensure_templates_seeded(db)
            tpl_slug = str(params.get("templateSlug") or "")
            tpl = db.scalar(select(SceneTemplateModel).where(SceneTemplateModel.slug == tpl_slug))
            if tpl is None:
                errors.append(f"Layout template '{tpl_slug}' not found.")
                checks.append(AIValidationCheck(name="layout_template", passed=False, message="Template missing."))
            else:
                checks.append(AIValidationCheck(name="layout_template", passed=True, message=f"Verified layout kit '{tpl.name}' ({len(tpl.items or [])} elements)."))
                added_list = estimated_changes.setdefault("addedObjects", [])
                for item in (tpl.items or [])[:16]:
                    added_list.append({"kind": item.get("assetSlug") or "group", "name": item.get("name") or "Object"})
                summaries.append(f"Construct layout '{tpl.name}'")

        elif op_type == "update_parameters":
            t0 = resolved_targets[0]
            cfg_patch = params.get("parametricConfig") or {}
            bad = [k for k, v in cfg_patch.items() if isinstance(v, (int, float)) and (not math.isfinite(float(v)) or float(v) <= 0)]
            if bad:
                errors.append(f"Parametric dimensions must be > 0 for: {', '.join(bad)}.")
                checks.append(AIValidationCheck(name="param_valid", passed=False, message="Non-positive parameter value."))
            else:
                checks.append(AIValidationCheck(name="param_valid", passed=True, message="Parametric update valid."))
                after_nodes[str(t0.id)] = {**(before_nodes[str(t0.id)]), "parametricConfig": cfg_patch}
                summaries.append(f"Update parameters on '{t0.name}'")

        elif op_type == "add_wall_opening":
            t0 = resolved_targets[0]
            w_len = float((t0.parametric_config or {}).get("length") or 4.0)
            op_w = float(params.get("width", 1.2))
            if op_w <= 0.2 or op_w >= w_len:
                errors.append(f"Opening width ({op_w:.2f}m) does not fit inside wall length ({w_len:.2f}m).")
                checks.append(AIValidationCheck(name="opening_fit", passed=False, message="Opening exceeds wall length."))
            else:
                checks.append(AIValidationCheck(name="opening_fit", passed=True, message="Opening fits inside wall bounds."))
                after_nodes[str(t0.id)] = {**(before_nodes[str(t0.id)]), "openingAdded": params.get("type", "window")}
                summaries.append(f"Add {params.get('type', 'window')} opening to '{t0.name}'")

        elif op_type == "apply_material":
            mid = params.get("materialId")
            if mid and mid not in MATERIAL_BY_ID:
                errors.append(f"Material '{mid}' not found in Material Library.")
                checks.append(AIValidationCheck(name="material_valid", passed=False, message="Unknown material ID."))
            else:
                checks.append(AIValidationCheck(name="material_valid", passed=True, message="Material verified."))
                for t in resolved_targets:
                    after_nodes[str(t.id)] = {**(before_nodes[str(t.id)]), "materialId": mid}
                summaries.append(f"Apply material '{mid}' to {', '.join(t.name for t in resolved_targets)}")

        elif op_type in ("delete_object", "duplicate_object", "create_group", "group_objects", "align_objects", "update_scene_properties"):
            if op_type == "delete_object":
                for t in resolved_targets:
                    after_nodes[str(t.id)] = {"deleted": True, "name": t.name}
                summaries.append(f"Delete {', '.join(t.name for t in resolved_targets)}")
            elif op_type == "align_objects":
                for t in resolved_targets:
                    after_nodes[str(t.id)] = {**(before_nodes[str(t.id)]), "aligned": params.get("mode", "symmetric_x")}
                summaries.append(f"Align {len(resolved_targets)} objects ({params.get('mode', 'symmetric_x')})")
            elif op_type in ("create_group", "group_objects"):
                summaries.append(f"Group {len(resolved_targets)} objects")
            elif op_type == "duplicate_object":
                summaries.append(f"Duplicate '{resolved_targets[0].name}'")
            else:
                summaries.append("Update scene properties")

    is_valid = len(errors) == 0
    report = AIValidationReport(
        valid=is_valid,
        checks=checks,
        warnings=warnings,
        errors=errors,
        sceneVersionSequence=int(current_seq),
    )
    preview = AIPreviewData(
        summary="; ".join(summaries) if summaries else "Proposal validation summary",
        affectedObjects=affected_objects,
        beforeState={"nodes": before_nodes},
        afterState={"nodes": after_nodes},
        estimatedChanges=estimated_changes,
        warnings=warnings,
    )
    return report, preview
