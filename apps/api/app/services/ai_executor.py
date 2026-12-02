from __future__ import annotations

import copy
import math
from typing import Any
from uuid import UUID

from sqlalchemy import asc, select
from sqlalchemy.orm import Session
from stark_operation_schema import OperationTarget, StructuredAIOperation
from stark_shared_types import Quaternion, Transform3D, Vector3

from app.api.v1.endpoints.scenes import (
    _apply_node_patch,
    _persist_new_glb_representation,
    _snapshot_node,
)
from app.core.errors import AppError
from app.db.models import (
    AssetDefinitionModel,
    ProjectModel,
    SceneModel,
    SceneNodeModel,
    SceneTemplateModel,
)
from app.services.library_catalog import build_library_asset_glb, ensure_library_seeded
from app.services.material_library import MATERIAL_BY_ID
from app.services.parametric_engine import (
    PARAMETRIC_DEFINITIONS,
    build_parametric_geometry_glb,
    validate_and_normalize_parameters,
)
from app.services.scene_bounds import (
    compute_transformed_world_bounds,
    recompute_node_world_bounds,
)
from app.services.template_catalog import ensure_templates_seeded
from app.services.template_engine import instantiate_template_into_scene


def _euler_deg_to_quat(ry_deg: float) -> dict[str, float]:
    half = math.radians(ry_deg) * 0.5
    return {"x": 0.0, "y": round(math.sin(half), 6), "z": 0.0, "w": round(math.cos(half), 6)}


def _build_material_patch(material_id: str | None, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if material_id:
        preset = MATERIAL_BY_ID.get(material_id)
        if preset is None:
            raise AppError(f"Material '{material_id}' not found.", code="MATERIAL_NOT_FOUND", status_code=404)
        out.update(
            {
                "materialId": preset["id"],
                "materialName": preset["name"],
                "baseColorHex": preset["baseColorHex"],
                "baseColorRgb": list(preset["baseColorRgb"]),
                "roughness": preset["roughness"],
                "metallic": preset["metallic"],
                "opacity": preset["opacity"],
                "useTextures": preset["pattern"] not in ("solid", "smooth"),
            }
        )
    if overrides:
        out.update(overrides)
    return out


def _instantiate_asset_node_in_tx(
    *,
    db: Session,
    project: ProjectModel,
    scene: SceneModel,
    slug: str,
    name: str | None = None,
    position: dict[str, Any] | None = None,
    rot_y_deg: float = 0.0,
    parametric_config: dict[str, Any] | None = None,
    material_id: str | None = None,
    material_overrides: dict[str, Any] | None = None,
    parent_id: UUID | None = None,
    exact_center_y: bool = False,
) -> SceneNodeModel:
    ensure_library_seeded(db)
    asset_def = db.scalar(select(AssetDefinitionModel).where(AssetDefinitionModel.slug == slug))
    if asset_def is None:
        raise AppError(f"Catalog asset '{slug}' not found.", code="LIBRARY_ASSET_NOT_FOUND", status_code=404)

    params = copy.deepcopy(asset_def.default_parameters or {})
    if parametric_config:
        params.update(parametric_config)
    if asset_def.slug in PARAMETRIC_DEFINITIONS:
        params = validate_and_normalize_parameters(asset_def.slug, params)

    mat_ov: dict[str, Any] | None = None
    if material_id or material_overrides:
        mat_ov = _build_material_patch(material_id, material_overrides)

    glb_bytes, gen_meta = build_library_asset_glb(
        asset_def.slug,
        params,
        variant_overrides=mat_ov,
    )
    tri_count = int(gen_meta.get("triangleCount") or asset_def.polygon_count or 12)
    local_bounds = gen_meta.get("bounds") or {
        "min": {"x": -0.5, "y": -0.5, "z": -0.5},
        "max": {"x": 0.5, "y": 0.5, "z": 0.5},
    }

    pos = position or {"x": 0.0, "y": 0.0, "z": 0.0}
    px = float(pos.get("x", 0.0))
    pz = float(pos.get("z", 0.0))
    py = (
        float(pos.get("y", 0.0))
        if exact_center_y
        else round(float(pos.get("y", 0.0)) + (-float(local_bounds["min"]["y"])), 4)
    )

    _, rep = _persist_new_glb_representation(
        db=db,
        project=project,
        scene=scene,
        source_rep=None,
        glb_bytes=glb_bytes,
        bounds=local_bounds,
        triangle_count=tri_count,
        label=f"ai_{asset_def.slug.replace('.', '_')}",
        op_tag="ai_catalog_instantiate",
    )

    xf = Transform3D(
        translation=Vector3(x=px, y=py, z=pz),
        rotation=Quaternion(**_euler_deg_to_quat(rot_y_deg)),
        scale=Vector3(x=1.0, y=1.0, z=1.0),
    ).model_dump(mode="json")

    if abs(rot_y_deg % 180.0 - 90.0) < 1e-3:
        eff_local_bounds = {
            "min": {
                "x": round(float(local_bounds["min"]["z"]), 4),
                "y": round(float(local_bounds["min"]["y"]), 4),
                "z": round(float(local_bounds["min"]["x"]), 4),
            },
            "max": {
                "x": round(float(local_bounds["max"]["z"]), 4),
                "y": round(float(local_bounds["max"]["y"]), 4),
                "z": round(float(local_bounds["max"]["x"]), 4),
            },
        }
    else:
        eff_local_bounds = local_bounds

    node = SceneNodeModel(
        scene_id=scene.id,
        parent_id=parent_id,
        name=(name or asset_def.name).strip(),
        node_type="mesh",
        transform=xf,
        visible=True,
        locked=False,
        representation_id=rep.id,
        asset_definition_id=asset_def.id,
        asset_version=asset_def.version,
        geometry_type=asset_def.geometry_type,
        parametric_config=params,
        material_overrides=mat_ov,
        instance_properties={"lod": "high", "createdBy": "ai_assistant"},
        bounds=eff_local_bounds,
        sort_order=35,
        metadata_json={
            "librarySlug": asset_def.slug,
            "categoryId": asset_def.category_id or asset_def.category,
            "subcategoryId": asset_def.subcategory_id or asset_def.subcategory,
            "assetType": asset_def.asset_type,
            "evidenceType": "ai_catalog_instance",
            "format": "glb",
        },
    )
    db.add(node)
    db.flush()
    rep.node_id = node.id
    db.add(rep)
    return node


def _regenerate_parametric_node_in_tx(
    *,
    db: Session,
    project: ProjectModel,
    scene: SceneModel,
    node: SceneNodeModel,
    param_patch: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    slug = str((node.metadata_json or {}).get("librarySlug") or "")
    if not slug or slug not in PARAMETRIC_DEFINITIONS:
        raise AppError(f"Node '{node.name}' is not a parametric library component.", code="NOT_PARAMETRIC", status_code=400)

    old_snap = {
        "parametricConfig": copy.deepcopy(node.parametric_config),
        "representationId": str(node.representation_id) if node.representation_id else None,
        "bounds": copy.deepcopy(node.bounds),
    }
    next_params = copy.deepcopy(node.parametric_config or {})
    next_params.update(param_patch)
    normalized_params = validate_and_normalize_parameters(slug, next_params)
    tint_rgb = (node.material_overrides or {}).get("baseColorRgb") if isinstance(node.material_overrides, dict) else None

    glb_bytes, meta, normalized_params = build_parametric_geometry_glb(
        slug,
        normalized_params,
        label=node.name,
        tint_rgb=tint_rgb if isinstance(tint_rgb, list) else None,
    )
    loc_b = meta["bounds"]
    tri_cnt = int(meta["triangleCount"])
    _, new_rep = _persist_new_glb_representation(
        db=db,
        project=project,
        scene=scene,
        source_rep=None,
        glb_bytes=glb_bytes,
        bounds=loc_b,
        triangle_count=tri_cnt,
        label=f"param_{slug.replace('.', '_')}",
        op_tag="ai_parametric_update",
    )
    new_rep.node_id = node.id
    db.add(new_rep)

    world_b = compute_transformed_world_bounds(loc_b, node.transform) or {
        "min": {"x": float(loc_b["min"]["x"]), "y": float(loc_b["min"]["y"]), "z": float(loc_b["min"]["z"])},
        "max": {"x": float(loc_b["max"]["x"]), "y": float(loc_b["max"]["y"]), "z": float(loc_b["max"]["z"])},
    }

    node.parametric_config = normalized_params
    node.representation_id = new_rep.id
    node.bounds = world_b
    db.add(node)
    db.flush()

    fwd_snap = {
        "parametricConfig": copy.deepcopy(normalized_params),
        "representationId": str(new_rep.id),
        "bounds": copy.deepcopy(world_b),
    }
    return old_snap, fwd_snap


def execute_phase7_ai_operation(
    *,
    db: Session,
    project: ProjectModel,
    scene: SceneModel,
    user_id: UUID,
    ai_op: StructuredAIOperation,
    created_nodes_acc: list[SceneNodeModel],
    deleted_snaps_acc: list[dict[str, Any]],
    patch_fwd_acc: list[dict[str, Any]],
    patch_inv_acc: list[dict[str, Any]],
    selected_node_ids: list[UUID],
) -> bool:
    """Execute one Phase 7 AI operation inside an uncommitted DB transaction.

    Returns True if handled here, False if legacy AI execution in ai.py should handle it.
    """
    op_type = ai_op.operation_type
    params = ai_op.parameters or {}
    targets = ai_op.target_node_ids

    if op_type in ("instantiate_asset", "create_object", "create_parametric_wall"):
        slug = str(
            params.get("assetSlug")
            or ("arch.wall" if op_type == "create_parametric_wall" else "shape.cube")
        )
        node = _instantiate_asset_node_in_tx(
            db=db,
            project=project,
            scene=scene,
            slug=slug,
            name=params.get("name"),
            position=params.get("position"),
            rot_y_deg=float(params.get("rotationYDeg", 0.0)),
            parametric_config=params.get("parametricConfig"),
            material_id=params.get("materialId"),
            material_overrides=params.get("materialOverrides"),
        )
        created_nodes_acc.append(node)
        selected_node_ids.append(node.id)
        return True

    if op_type == "create_room":
        w = float(params.get("width", 5.0))
        l = float(params.get("length", 4.0))
        h = float(params.get("height", 3.0))
        th = float(params.get("wallThickness", 0.18))
        ft = 0.16
        wall_mat = str(params.get("wallMaterialId") or "mat.plaster")
        floor_mat = str(params.get("floorMaterialId") or "mat.light_oak")

        floor_n = _instantiate_asset_node_in_tx(
            db=db,
            project=project,
            scene=scene,
            slug="arch.floor",
            name="Room Floor Slab",
            position={"x": 0.0, "y": 0.0, "z": 0.0},
            parametric_config={"length": w, "width": l, "thickness": ft, "elevation": 0.0},
            material_id=floor_mat,
        )
        created_nodes_acc.append(floor_n)

        hx, hz = w * 0.5, l * 0.5
        side_len = max(0.8, round(l - 2.0 * th, 3))
        north_openings = (
            [{"id": "op_w1", "type": "window", "xOffset": 0.0, "sillHeight": 0.9, "width": min(1.6, w * 0.4), "height": 1.2, "panes": 2}]
            if params.get("includeWindow")
            else []
        )
        south_openings = (
            [{"id": "op_d1", "type": "door", "xOffset": 0.0, "sillHeight": 0.0, "width": 0.96, "height": min(2.1, h - 0.25), "openingDirection": "inward_right"}]
            if params.get("includeDoor")
            else []
        )

        wall_specs = [
            ("North Wall", 0.0, -hz + th * 0.5, 0.0, w, north_openings),
            ("South Wall", 0.0, hz - th * 0.5, 0.0, w, south_openings),
            ("West Wall", -hx + th * 0.5, 0.0, 90.0, side_len, []),
            ("East Wall", hx - th * 0.5, 0.0, 90.0, side_len, []),
        ]
        for wname, wx, wz, wrot, wlen, wopen in wall_specs:
            wn = _instantiate_asset_node_in_tx(
                db=db,
                project=project,
                scene=scene,
                slug="arch.wall",
                name=wname,
                position={"x": round(wx, 4), "y": ft, "z": round(wz, 4)},
                rot_y_deg=wrot,
                parametric_config={"length": wlen, "height": h, "thickness": th, "openings": wopen},
                material_id=wall_mat,
            )
            created_nodes_acc.append(wn)
            selected_node_ids.append(wn.id)

        if params.get("includeWindow"):
            win_n = _instantiate_asset_node_in_tx(
                db=db,
                project=project,
                scene=scene,
                slug="arch.window",
                name="Room Window",
                position={"x": 0.0, "y": ft + 0.9, "z": round(-hz + th * 0.5, 4)},
                parametric_config={"width": min(1.6, w * 0.4), "height": 1.2},
            )
            created_nodes_acc.append(win_n)
        if params.get("includeDoor"):
            door_n = _instantiate_asset_node_in_tx(
                db=db,
                project=project,
                scene=scene,
                slug="arch.door",
                name="Room Door",
                position={"x": 0.0, "y": ft, "z": round(hz - th * 0.5, 4)},
                parametric_config={"width": 0.96, "height": min(2.1, h - 0.25)},
            )
            created_nodes_acc.append(door_n)
        return True

    if op_type == "create_layout":
        ensure_templates_seeded(db)
        tpl_slug = str(params.get("templateSlug") or "")
        tpl = db.scalar(select(SceneTemplateModel).where(SceneTemplateModel.slug == tpl_slug))
        if tpl is None:
            raise AppError(f"Layout template '{tpl_slug}' not found.", code="TEMPLATE_NOT_FOUND", status_code=404)
        # Check current scene nodes before inserting so instantiate creates nodes cleanly without internal commit
        pre_ids = set(db.scalars(select(SceneNodeModel.id).where(SceneNodeModel.scene_id == scene.id)).all())
        inserted_ids, _ = instantiate_template_into_scene(
            db=db,
            project=project,
            scene=scene,
            template=tpl,
            user_id=user_id,
            wrap_in_group=False,
        )
        new_nodes = list(
            db.scalars(
                select(SceneNodeModel)
                .where(SceneNodeModel.scene_id == scene.id, SceneNodeModel.id.in_(inserted_ids))
                .order_by(asc(SceneNodeModel.sort_order))
            ).all()
        )
        for nn in new_nodes:
            if nn.id not in pre_ids:
                created_nodes_acc.append(nn)
        selected_node_ids.extend(inserted_ids[:4])
        return True

    if op_type == "transform_object":
        xf = params.get("transform") or {}
        for tid in targets:
            node = db.scalar(select(SceneNodeModel).where(SceneNodeModel.id == tid, SceneNodeModel.scene_id == scene.id))
            if node is None:
                raise AppError("Target node not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)
            old_xf = copy.deepcopy(node.transform)
            old_b = copy.deepcopy(node.bounds)
            new_b = recompute_node_world_bounds(db, node, xf, old_transform=old_xf)
            patch_inv_acc.append({"nodeId": str(node.id), "patch": {"transform": old_xf, "bounds": old_b}})
            patch_fwd_acc.append({"nodeId": str(node.id), "patch": {"transform": xf, "bounds": new_b}})
            _apply_node_patch(node, {"transform": xf, "bounds": new_b})
            db.add(node)
            selected_node_ids.append(node.id)
        return True

    if op_type == "update_parameters":
        cfg_patch = params.get("parametricConfig") or {}
        for tid in targets:
            node = db.scalar(select(SceneNodeModel).where(SceneNodeModel.id == tid, SceneNodeModel.scene_id == scene.id))
            if node is None:
                raise AppError("Target node not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)
            old_snap, fwd_snap = _regenerate_parametric_node_in_tx(
                db=db,
                project=project,
                scene=scene,
                node=node,
                param_patch=cfg_patch,
            )
            patch_inv_acc.append({"nodeId": str(node.id), "patch": old_snap})
            patch_fwd_acc.append({"nodeId": str(node.id), "patch": fwd_snap})
            selected_node_ids.append(node.id)
        return True

    if op_type == "add_wall_opening":
        for tid in targets:
            node = db.scalar(select(SceneNodeModel).where(SceneNodeModel.id == tid, SceneNodeModel.scene_id == scene.id))
            if node is None:
                raise AppError("Target wall not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)
            cur_cfg = copy.deepcopy(node.parametric_config or {})
            openings = list(cur_cfg.get("openings") or [])
            new_op = {
                "id": f"op_{len(openings) + 1}_{str(node.id)[:4]}",
                "type": str(params.get("type") or "window"),
                "xOffset": float(params.get("xOffset", 0.0)),
                "sillHeight": float(params.get("sillHeight", 0.9)),
                "width": float(params.get("width", 1.2)),
                "height": float(params.get("height", 1.2)),
                "panes": int(params.get("panes", 2)),
            }
            openings.append(new_op)
            old_snap, fwd_snap = _regenerate_parametric_node_in_tx(
                db=db,
                project=project,
                scene=scene,
                node=node,
                param_patch={"openings": openings},
            )
            patch_inv_acc.append({"nodeId": str(node.id), "patch": old_snap})
            patch_fwd_acc.append({"nodeId": str(node.id), "patch": fwd_snap})
            selected_node_ids.append(node.id)
        return True

    if op_type == "apply_material":
        mat_ov = _build_material_patch(params.get("materialId"), params.get("overrides"))
        for tid in targets:
            node = db.scalar(select(SceneNodeModel).where(SceneNodeModel.id == tid, SceneNodeModel.scene_id == scene.id))
            if node is None:
                raise AppError("Target node not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)
            old_ov = copy.deepcopy(node.material_overrides)
            patch_inv_acc.append({"nodeId": str(node.id), "patch": {"materialOverrides": old_ov}})
            patch_fwd_acc.append({"nodeId": str(node.id), "patch": {"materialOverrides": mat_ov}})
            node.material_overrides = mat_ov
            db.add(node)
            selected_node_ids.append(node.id)
        return True

    if op_type == "delete_object":
        for tid in targets:
            node = db.scalar(select(SceneNodeModel).where(SceneNodeModel.id == tid, SceneNodeModel.scene_id == scene.id))
            if node is not None:
                deleted_snaps_acc.append(_snapshot_node(node))
                db.delete(node)
                db.flush()
        return True

    if op_type in ("create_group", "group_objects"):
        grp = SceneNodeModel(
            scene_id=scene.id,
            parent_id=None,
            name=str(params.get("name") or "AI Group"),
            node_type="group",
            transform=Transform3D().model_dump(mode="json"),
            visible=True,
            locked=False,
            sort_order=20,
            metadata_json={"createdBy": "ai_assistant"},
        )
        db.add(grp)
        db.flush()
        created_nodes_acc.append(grp)
        for tid in targets:
            n = db.scalar(select(SceneNodeModel).where(SceneNodeModel.id == tid, SceneNodeModel.scene_id == scene.id))
            if n is not None:
                patch_inv_acc.append({"nodeId": str(n.id), "patch": {"parentId": str(n.parent_id) if n.parent_id else None}})
                patch_fwd_acc.append({"nodeId": str(n.id), "patch": {"parentId": str(grp.id)}})
                n.parent_id = grp.id
                db.add(n)
        selected_node_ids.append(grp.id)
        return True

    if op_type == "align_objects":
        mode = str(params.get("mode") or "symmetric_x")
        target_nodes = list(
            db.scalars(
                select(SceneNodeModel).where(SceneNodeModel.scene_id == scene.id, SceneNodeModel.id.in_(targets))
            ).all()
        )
        if len(target_nodes) >= 2:
            if mode == "symmetric_x":
                avg_z = sum(float(((n.transform or {}).get("translation") or {}).get("z", 0.0)) for n in target_nodes) / len(target_nodes)
                sorted_nodes = sorted(target_nodes, key=lambda n: float(((n.transform or {}).get("translation") or {}).get("x", 0.0)))
                span = max(2.0, (len(sorted_nodes) - 1) * 1.6)
                for idx, n in enumerate(sorted_nodes):
                    old_xf = copy.deepcopy(n.transform or {})
                    new_xf = copy.deepcopy(old_xf)
                    new_t = dict(new_xf.get("translation") or {"x": 0.0, "y": 0.0, "z": 0.0})
                    new_t["x"] = round(-span * 0.5 + idx * (span / (len(sorted_nodes) - 1)), 4)
                    new_t["z"] = round(avg_z, 4)
                    new_xf["translation"] = new_t
                    old_b = copy.deepcopy(n.bounds)
                    new_b = recompute_node_world_bounds(db, n, new_xf, old_transform=old_xf)
                    patch_inv_acc.append({"nodeId": str(n.id), "patch": {"transform": old_xf, "bounds": old_b}})
                    patch_fwd_acc.append({"nodeId": str(n.id), "patch": {"transform": new_xf, "bounds": new_b}})
                    _apply_node_patch(n, {"transform": new_xf, "bounds": new_b})
                    db.add(n)
            selected_node_ids.extend(n.id for n in target_nodes)
        return True

    if op_type == "duplicate_object":
        src = db.scalar(select(SceneNodeModel).where(SceneNodeModel.id == targets[0], SceneNodeModel.scene_id == scene.id))
        if src is None:
            raise AppError("Source node not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)
        off = params.get("offset") or {"x": 1.4, "y": 0.0, "z": 0.0}
        xf = copy.deepcopy(src.transform or {})
        tr = dict(xf.get("translation") or {"x": 0.0, "y": 0.0, "z": 0.0})
        tr["x"] = round(float(tr.get("x", 0.0)) + float(off.get("x", 0.0)), 4)
        tr["y"] = round(float(tr.get("y", 0.0)) + float(off.get("y", 0.0)), 4)
        tr["z"] = round(float(tr.get("z", 0.0)) + float(off.get("z", 0.0)), 4)
        xf["translation"] = tr
        dup = SceneNodeModel(
            scene_id=scene.id,
            parent_id=src.parent_id,
            name=f"{src.name} (Copy)",
            node_type=src.node_type,
            transform=xf,
            visible=True,
            locked=False,
            representation_id=src.representation_id,
            asset_definition_id=src.asset_definition_id,
            asset_version=src.asset_version,
            geometry_type=src.geometry_type,
            parametric_config=copy.deepcopy(src.parametric_config),
            material_overrides=copy.deepcopy(src.material_overrides),
            bounds=copy.deepcopy(src.bounds),
            sort_order=src.sort_order + 1,
            metadata_json=copy.deepcopy(src.metadata_json or {}),
        )
        db.add(dup)
        db.flush()
        created_nodes_acc.append(dup)
        selected_node_ids.append(dup.id)
        return True

    if op_type == "update_scene_properties":
        meta = copy.deepcopy(scene.metadata_json or {})
        meta.update(params.get("metadata") or {})
        scene.metadata_json = meta
        db.add(scene)
        return True

    return False
