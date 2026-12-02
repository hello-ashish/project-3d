from __future__ import annotations

import copy
import math
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session
from stark_operation_schema import OperationTarget
from stark_shared_types import Quaternion, Transform3D, Vector3

from app.core.errors import AppError
from app.db.models import (
    AssetDefinitionModel,
    ProjectModel,
    SceneModel,
    SceneNodeModel,
    SceneTemplateModel,
)
from app.services.library_catalog import build_library_asset_glb, ensure_library_seeded
from app.services.parametric_engine import (
    PARAMETRIC_DEFINITIONS,
    validate_and_normalize_parameters,
)
from app.services.template_catalog import ensure_templates_seeded


def _euler_deg_to_quat_xyzw(rx_deg: float, ry_deg: float, rz_deg: float) -> tuple[float, float, float, float]:
    rx = math.radians(rx_deg) * 0.5
    ry = math.radians(ry_deg) * 0.5
    rz = math.radians(rz_deg) * 0.5
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    return (
        round(sx * cy * cz + cx * sy * sz, 6),
        round(cx * sy * cz - sx * cy * sz, 6),
        round(cx * cy * sz + sx * sy * cz, 6),
        round(cx * cy * cz - sx * sy * sz, 6),
    )


def _quat_to_euler_deg(q: dict[str, Any]) -> dict[str, float]:
    qx = float(q.get("x", 0.0))
    qy = float(q.get("y", 0.0))
    qz = float(q.get("z", 0.0))
    qw = float(q.get("w", 1.0))
    sinr_cosp = 2.0 * (qw * qx + qy * qz)
    cosr_cosp = 1.0 - 2.0 * (qx * qx + qy * qy)
    roll = math.degrees(math.atan2(sinr_cosp, cosr_cosp))
    sinp = 2.0 * (qw * qy - qz * qx)
    pitch = math.degrees(math.copysign(math.pi / 2, sinp) if abs(sinp) >= 1 else math.asin(sinp))
    siny_cosp = 2.0 * (qw * qz + qx * qy)
    cosy_cosp = 1.0 - 2.0 * (qy * qy + qz * qz)
    yaw = math.degrees(math.atan2(siny_cosp, cosy_cosp))
    return {"x": round(roll, 2), "y": round(pitch, 2), "z": round(yaw, 2)}


def _scene_occupied_extents(nodes: list[SceneNodeModel]) -> tuple[bool, dict[str, float] | None]:
    active = [n for n in nodes if n.visible and n.bounds and n.node_type in ("mesh", "point_cloud")]
    if not active:
        return False, None
    min_x = min(float((n.bounds.get("min") or {}).get("x", 0.0)) for n in active)
    max_x = max(float((n.bounds.get("max") or {}).get("x", 0.0)) for n in active)
    min_y = min(float((n.bounds.get("min") or {}).get("y", 0.0)) for n in active)
    max_y = max(float((n.bounds.get("max") or {}).get("y", 0.0)) for n in active)
    min_z = min(float((n.bounds.get("min") or {}).get("z", 0.0)) for n in active)
    max_z = max(float((n.bounds.get("max") or {}).get("z", 0.0)) for n in active)
    return True, {"minX": min_x, "maxX": max_x, "minY": min_y, "maxY": max_y, "minZ": min_z, "maxZ": max_z}


def run_template_preflight(
    *,
    db: Session,
    template: SceneTemplateModel,
    project: ProjectModel,
    scene: SceneModel,
    origin_x: float = 0.0,
    origin_y: float = 0.0,
    origin_z: float = 0.0,
) -> dict[str, Any]:
    ensure_library_seeded(db)
    ensure_templates_seeded(db)

    required_slugs = sorted({str(i["assetSlug"]) for i in (template.items or []) if i.get("assetSlug")})
    found_slugs = set(
        db.scalars(
            select(AssetDefinitionModel.slug).where(
                AssetDefinitionModel.slug.in_(required_slugs),
                AssetDefinitionModel.is_active.is_(True),
            )
        ).all()
    ) if required_slugs else set()
    missing_assets = [s for s in required_slugs if s not in found_slugs]

    nodes = list(db.scalars(select(SceneNodeModel).where(SceneNodeModel.scene_id == scene.id)).all())
    has_existing, extents = _scene_occupied_extents(nodes)

    tpl_conv = template.coordinate_convention or {"upAxis": "Y", "handedness": "right"}
    sc_conv = scene.coordinate_convention or {"upAxis": "Y", "handedness": "right"}
    coord_ok = tpl_conv.get("upAxis", "Y") == sc_conv.get("upAxis", "Y")
    unit_ok = (template.unit_system or "meter") == (project.unit_system or "meter")

    tpl_w = float((template.dimensions or {}).get("width") or 4.0)
    tpl_l = float((template.dimensions or {}).get("length") or 4.0)
    overlap = False
    suggested_x, suggested_y, suggested_z = 0.0, 0.0, 0.0

    if has_existing and extents is not None:
        t_min_x, t_max_x = origin_x - tpl_w * 0.5, origin_x + tpl_w * 0.5
        t_min_z, t_max_z = origin_z - tpl_l * 0.5, origin_z + tpl_l * 0.5
        overlap = (
            t_min_x < extents["maxX"] + 0.4
            and t_max_x > extents["minX"] - 0.4
            and t_min_z < extents["maxZ"] + 0.4
            and t_max_z > extents["minZ"] - 0.4
        )
        suggested_x = round(extents["maxX"] + tpl_w * 0.5 + 1.5, 2)
        suggested_y = 0.0
        suggested_z = 0.0

    warnings: list[str] = []
    if not unit_ok:
        warnings.append(
            f"Template dimensions use '{template.unit_system}' while project uses '{project.unit_system}'. Canonical meter geometry will be preserved."
        )
    if missing_assets:
        warnings.append(f"Missing asset definitions: {', '.join(missing_assets)}")
    if overlap:
        warnings.append(
            f"Origin ({origin_x:.1f}, {origin_z:.1f}) overlaps existing scene geometry. Suggested clear origin: ({suggested_x:.1f}, 0, {suggested_z:.1f})."
        )

    return {
        "templateId": template.id,
        "projectId": project.id,
        "coordinateCompatible": coord_ok,
        "unitCompatible": unit_ok,
        "templateUnitSystem": template.unit_system or "meter",
        "projectUnitSystem": project.unit_system or "meter",
        "assetsAvailable": len(missing_assets) == 0,
        "missingAssets": missing_assets,
        "sceneIsEmpty": len(nodes) == 0,
        "existingNodeCount": len(nodes),
        "overlapDetected": overlap,
        "suggestedOrigin": {"x": suggested_x, "y": suggested_y, "z": suggested_z},
        "warnings": warnings,
        "safeToInsert": coord_ok and len(missing_assets) == 0,
    }


def instantiate_template_into_scene(
    *,
    db: Session,
    project: ProjectModel,
    scene: SceneModel,
    template: SceneTemplateModel,
    user_id: UUID,
    placement_origin: Vector3 | None = None,
    wrap_in_group: bool | None = None,
    group_name: str | None = None,
) -> tuple[list[UUID], UUID | None]:
    """Instantiate every item in a 3D template as real, editable SceneNodeModel + GLB entities."""
    from app.api.v1.endpoints.scenes import _persist_new_glb_representation, _record_operation, _snapshot_node

    ensure_library_seeded(db)
    ensure_templates_seeded(db)

    origin = placement_origin or Vector3(x=0.0, y=0.0, z=0.0)
    ox, oy, oz = float(origin.x), float(origin.y), float(origin.z)

    existing_count = len(list(db.scalars(select(SceneNodeModel.id).where(SceneNodeModel.scene_id == scene.id)).all()))
    should_wrap = wrap_in_group if wrap_in_group is not None else (existing_count > 0)

    required_slugs = {str(i["assetSlug"]) for i in (template.items or []) if i.get("assetSlug")}
    assets_by_slug = {
        row.slug: row
        for row in db.scalars(select(AssetDefinitionModel).where(AssetDefinitionModel.slug.in_(required_slugs))).all()
    } if required_slugs else {}

    missing = sorted(s for s in required_slugs if s not in assets_by_slug)
    if missing:
        raise AppError(
            f"Template references unavailable asset(s): {', '.join(missing)}",
            code="TEMPLATE_MISSING_ASSETS",
            status_code=422,
        )

    created_nodes: list[SceneNodeModel] = []
    temp_to_node_id: dict[str, UUID] = {}
    root_group_id: UUID | None = None

    if should_wrap:
        grp = SceneNodeModel(
            scene_id=scene.id,
            parent_id=None,
            name=(group_name or template.name).strip(),
            node_type="group",
            transform=Transform3D(
                translation=Vector3(x=ox, y=oy, z=oz),
                rotation=Quaternion(x=0.0, y=0.0, z=0.0, w=1.0),
                scale=Vector3(x=1.0, y=1.0, z=1.0),
            ).model_dump(mode="json"),
            visible=True,
            locked=False,
            sort_order=20,
            metadata_json={"templateId": str(template.id), "templateSlug": template.slug, "isTemplateGroup": True},
        )
        db.add(grp)
        db.flush()
        root_group_id = grp.id
        created_nodes.append(grp)

    # Offset children by origin only if not already parented to wrapper group (which carries origin!)
    child_ox, child_oy, child_oz = (0.0, 0.0, 0.0) if root_group_id else (ox, oy, oz)

    for idx, item in enumerate(template.items or []):
        temp_id = str(item.get("tempId") or f"item_{idx}")
        parent_temp = item.get("parentTempId")
        parent_uuid = temp_to_node_id.get(str(parent_temp)) if parent_temp else root_group_id

        pos = item.get("position") or {}
        rot_deg = item.get("rotationDeg") or {}
        rx, ry, rz = float(rot_deg.get("x", 0.0)), float(rot_deg.get("y", 0.0)), float(rot_deg.get("z", 0.0))
        quat = _euler_deg_to_quat_xyzw(rx, ry, rz)
        scale_raw = item.get("scale") or {}
        sx, sy, sz = float(scale_raw.get("x", 1.0)), float(scale_raw.get("y", 1.0)), float(scale_raw.get("z", 1.0))

        px = float(pos.get("x", 0.0)) + (0.0 if parent_temp else child_ox)
        pz = float(pos.get("z", 0.0)) + (0.0 if parent_temp else child_oz)
        y_base = float(pos.get("y", 0.0)) + (0.0 if parent_temp else child_oy)

        node_type = str(item.get("nodeType") or "mesh")
        if node_type == "group" or not item.get("assetSlug"):
            grp_node = SceneNodeModel(
                scene_id=scene.id,
                parent_id=parent_uuid,
                name=str(item.get("name") or "Group"),
                node_type="group",
                transform=Transform3D(
                    translation=Vector3(x=px, y=y_base, z=pz),
                    rotation=Quaternion(x=quat[0], y=quat[1], z=quat[2], w=quat[3]),
                    scale=Vector3(x=sx, y=sy, z=sz),
                ).model_dump(mode="json"),
                visible=True,
                locked=False,
                sort_order=25 + idx,
                metadata_json={"templateId": str(template.id), **(item.get("metadata") or {})},
            )
            db.add(grp_node)
            db.flush()
            temp_to_node_id[temp_id] = grp_node.id
            created_nodes.append(grp_node)
            continue

        slug = str(item["assetSlug"])
        asset_def = assets_by_slug[slug]
        params = copy.deepcopy(asset_def.default_parameters or {})
        params.update(item.get("parametricConfig") or {})
        if asset_def.slug in PARAMETRIC_DEFINITIONS:
            params = validate_and_normalize_parameters(asset_def.slug, params)

        mat_overrides = copy.deepcopy(item.get("materialOverrides"))
        glb_bytes, gen_meta = build_library_asset_glb(
            asset_def.slug,
            params,
            variant_overrides=mat_overrides if isinstance(mat_overrides, dict) else None,
        )
        tri_count = int(gen_meta.get("triangleCount") or asset_def.polygon_count or 12)
        local_bounds = gen_meta.get("bounds") or {
            "min": {"x": -0.5, "y": -0.5, "z": -0.5},
            "max": {"x": 0.5, "y": 0.5, "z": 0.5},
        }
        exact_cy = item.get("exactCenterY")
        py = (
            float(exact_cy) + (0.0 if parent_temp else child_oy)
            if exact_cy is not None
            else round(y_base + (-float(local_bounds["min"]["y"]) * sy), 4)
        )

        _, rep = _persist_new_glb_representation(
            db=db,
            project=project,
            scene=scene,
            source_rep=None,
            glb_bytes=glb_bytes,
            bounds=local_bounds,
            triangle_count=tri_count,
            label=f"tpl_{asset_def.slug.replace('.', '_')}",
            op_tag="template_instantiate",
        )

        # World bounds approximation including group wrapper offset
        wx_off = ox if root_group_id else 0.0
        wy_off = oy if root_group_id else 0.0
        wz_off = oz if root_group_id else 0.0
        world_bounds = {
            "min": {
                "x": round(float(local_bounds["min"]["x"]) * sx + px + wx_off, 4),
                "y": round(float(local_bounds["min"]["y"]) * sy + py + wy_off, 4),
                "z": round(float(local_bounds["min"]["z"]) * sz + pz + wz_off, 4),
            },
            "max": {
                "x": round(float(local_bounds["max"]["x"]) * sx + px + wx_off, 4),
                "y": round(float(local_bounds["max"]["y"]) * sy + py + wy_off, 4),
                "z": round(float(local_bounds["max"]["z"]) * sz + pz + wz_off, 4),
            },
        }

        node = SceneNodeModel(
            scene_id=scene.id,
            parent_id=parent_uuid,
            name=str(item.get("name") or asset_def.name),
            node_type="mesh",
            transform=Transform3D(
                translation=Vector3(x=px, y=py, z=pz),
                rotation=Quaternion(x=quat[0], y=quat[1], z=quat[2], w=quat[3]),
                scale=Vector3(x=sx, y=sy, z=sz),
            ).model_dump(mode="json"),
            visible=True,
            locked=False,
            representation_id=rep.id,
            asset_definition_id=asset_def.id,
            asset_version=asset_def.version,
            geometry_type=asset_def.geometry_type,
            parametric_config=params,
            material_overrides=mat_overrides,
            instance_properties={"lod": "high", "fromTemplateId": str(template.id)},
            bounds=world_bounds,
            sort_order=25 + idx,
            metadata_json={
                "librarySlug": asset_def.slug,
                "categoryId": asset_def.category_id or asset_def.category,
                "subcategoryId": asset_def.subcategory_id or asset_def.subcategory,
                "assetType": asset_def.asset_type,
                "evidenceType": "template_instance",
                "templateId": str(template.id),
                "format": "glb",
                **(item.get("metadata") or {}),
            },
        )
        db.add(node)
        db.flush()
        rep.node_id = node.id
        db.add(rep)
        temp_to_node_id[temp_id] = node.id
        created_nodes.append(node)

    template.use_count = int(template.use_count or 0) + 1
    db.add(template)

    if created_nodes:
        snapshots = [_snapshot_node(n) for n in created_nodes]
        delete_ids = [str(n.id) for n in reversed(created_nodes)]
        _record_operation(
            db=db,
            project=project,
            scene=scene,
            user_id=user_id,
            op_type="node.create",
            target=OperationTarget(sceneId=scene.id, nodeId=created_nodes[0].id, representationId=None),
            payload={"restoreNodeSnapshots": snapshots},
            inverse_payload={"deleteNodeIds": delete_ids},
        )

    return [n.id for n in created_nodes], root_group_id


def snapshot_nodes_as_template_blueprint(
    *,
    db: Session,
    scene: SceneModel,
    scope: str,
    node_ids: list[UUID],
) -> tuple[list[dict[str, Any]], dict[str, float], list[dict[str, Any]], str]:
    """Capture existing scene nodes (whole scene, group, or selection) into a normalized template blueprint."""
    all_nodes = list(
        db.scalars(select(SceneNodeModel).where(SceneNodeModel.scene_id == scene.id)).all()
    )
    by_id = {n.id: n for n in all_nodes}
    children_map: dict[UUID | None, list[SceneNodeModel]] = {}
    for n in all_nodes:
        children_map.setdefault(n.parent_id, []).append(n)

    def _collect_subtree(roots: list[SceneNodeModel]) -> list[SceneNodeModel]:
        res: list[SceneNodeModel] = []
        seen: set[UUID] = set()

        def _walk(cur: SceneNodeModel) -> None:
            if cur.id in seen:
                return
            seen.add(cur.id)
            res.append(cur)
            for ch in children_map.get(cur.id, []):
                _walk(ch)

        for r in roots:
            _walk(r)
        return res

    if scope == "scene":
        selected = [n for n in all_nodes if n.node_type in ("mesh", "group")]
    else:
        roots = [by_id[nid] for nid in node_ids if nid in by_id]
        if not roots:
            raise AppError("Select at least one object or group to save as a template.", code="TEMPLATE_EMPTY_SELECTION", status_code=400)
        selected = _collect_subtree(roots)

    # Filter out system root group if present without assets, keep real user groups + mesh nodes with librarySlug
    exportable: list[SceneNodeModel] = []
    for n in selected:
        slug = (n.metadata_json or {}).get("librarySlug")
        if n.node_type == "group" or slug:
            exportable.append(n)

    if not exportable:
        raise AppError(
            "No reusable library/parametric objects found in selection to save as a template.",
            code="TEMPLATE_NO_REUSABLE_OBJECTS",
            status_code=400,
        )

    asset_def_ids = {n.asset_definition_id for n in exportable if n.asset_definition_id}
    def_slugs = {
        row.id: row.slug
        for row in db.scalars(select(AssetDefinitionModel).where(AssetDefinitionModel.id.in_(asset_def_ids))).all()
    } if asset_def_ids else {}

    selected_id_set = {n.id for n in exportable}
    mesh_nodes = [n for n in exportable if n.node_type == "mesh"]

    # Compute centroid XZ and min Y to center the template cleanly at origin (0,0,0)
    xs = [float(((n.transform or {}).get("translation") or {}).get("x", 0.0)) for n in mesh_nodes] or [0.0]
    zs = [float(((n.transform or {}).get("translation") or {}).get("z", 0.0)) for n in mesh_nodes] or [0.0]
    cx = (min(xs) + max(xs)) * 0.5
    cz = (min(zs) + max(zs)) * 0.5

    b_min_xs, b_max_xs, b_min_ys, b_max_ys, b_min_zs, b_max_zs = [], [], [], [], [], []
    for n in mesh_nodes:
        b = n.bounds or {}
        bmin, bmax = b.get("min") or {}, b.get("max") or {}
        if bmin and bmax:
            b_min_xs.append(float(bmin.get("x", 0.0)))
            b_max_xs.append(float(bmax.get("x", 0.0)))
            b_min_ys.append(float(bmin.get("y", 0.0)))
            b_max_ys.append(float(bmax.get("y", 0.0)))
            b_min_zs.append(float(bmin.get("z", 0.0)))
            b_max_zs.append(float(bmax.get("z", 0.0)))

    min_y = min(b_min_ys) if b_min_ys else 0.0
    dims = {
        "width": round(max(1.0, (max(b_max_xs) - min(b_min_xs)) if b_min_xs else 3.0), 2),
        "length": round(max(1.0, (max(b_max_zs) - min(b_min_zs)) if b_min_zs else 3.0), 2),
        "height": round(max(0.5, (max(b_max_ys) - min_y) if b_min_ys else 2.5), 2),
    }

    items: list[dict[str, Any]] = []
    counts: dict[str, int] = {}
    for idx, n in enumerate(exportable):
        slug = (n.metadata_json or {}).get("librarySlug") or (
            def_slugs.get(n.asset_definition_id) if n.asset_definition_id else None
        )
        xf = n.transform or {}
        tr = xf.get("translation") or {}
        rot = _quat_to_euler_deg(xf.get("rotation") or {})
        scl = xf.get("scale") or {"x": 1.0, "y": 1.0, "z": 1.0}
        has_local_parent = n.parent_id in selected_id_set
        px = float(tr.get("x", 0.0)) - (0.0 if has_local_parent else cx)
        py = float(tr.get("y", 0.0)) - (0.0 if has_local_parent else min_y)
        pz = float(tr.get("z", 0.0)) - (0.0 if has_local_parent else cz)

        items.append(
            {
                "tempId": str(n.id),
                "parentTempId": str(n.parent_id) if has_local_parent else None,
                "nodeType": n.node_type,
                "assetSlug": slug,
                "name": n.name,
                "position": {"x": round(px, 4), "y": round(py, 4), "z": round(pz, 4)},
                "exactCenterY": round(py, 4),
                "rotationDeg": rot,
                "scale": {
                    "x": round(float(scl.get("x", 1.0)), 4),
                    "y": round(float(scl.get("y", 1.0)), 4),
                    "z": round(float(scl.get("z", 1.0)), 4),
                },
                "parametricConfig": copy.deepcopy(n.parametric_config or {}),
                "materialOverrides": copy.deepcopy(n.material_overrides),
                "metadata": {},
            }
        )
        if n.node_type != "group":
            counts[n.name] = counts.get(n.name, 0) + 1

    included = [{"label": k, "count": v} for k, v in counts.items()]
    complexity = "low" if len(mesh_nodes) <= 10 else ("medium" if len(mesh_nodes) <= 22 else "high")
    return items, dims, included, complexity
