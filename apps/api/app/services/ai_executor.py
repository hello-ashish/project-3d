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
    asset_definition_id: str | UUID | None = None,
    name: str | None = None,
    position: dict[str, Any] | None = None,
    rot_y_deg: float = 0.0,
    parametric_config: dict[str, Any] | None = None,
    dimensions: dict[str, Any] | None = None,
    material_id: str | None = None,
    material_overrides: dict[str, Any] | None = None,
    parent_id: UUID | None = None,
    exact_center_y: bool = False,
) -> SceneNodeModel:
    ensure_library_seeded(db)
    asset_def: AssetDefinitionModel | None = None
    if asset_definition_id:
        asset_def = db.scalar(
            select(AssetDefinitionModel).where(
                AssetDefinitionModel.id == asset_definition_id,
                AssetDefinitionModel.is_active.is_(True),
            )
        )
    if asset_def is None:
        asset_def = db.scalar(
            select(AssetDefinitionModel).where(
                AssetDefinitionModel.slug == slug,
                AssetDefinitionModel.is_active.is_(True),
            )
        )
    if asset_def is None:
        raise AppError(f"Catalog asset '{slug}' not found.", code="LIBRARY_ASSET_NOT_FOUND", status_code=404)
    if not asset_def.is_public and asset_def.owner_id and asset_def.owner_id != project.owner_id:
        raise AppError("Asset is private to another user.", code="FORBIDDEN", status_code=403)

    params = copy.deepcopy(asset_def.default_parameters or {})
    if parametric_config:
        params.update(parametric_config)
    if dimensions and asset_def.slug in PARAMETRIC_DEFINITIONS:
        for k in ("width", "height", "depth", "length"):
            if dimensions.get(k) is not None and k in (asset_def.default_parameters or {}):
                params[k] = dimensions[k]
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
    local_bounds = gen_meta.get("bounds") or asset_def.bounding_box or {
        "min": {"x": -0.5, "y": -0.5, "z": -0.5},
        "max": {"x": 0.5, "y": 0.5, "z": 0.5},
    }
    if asset_def.model_storage_key and asset_def.slug not in PARAMETRIC_DEFINITIONS:
        try:
            from app.services.storage import get_storage_adapter
            stored_glb = get_storage_adapter().get_bytes(asset_def.model_storage_key)
            if stored_glb[:4] == b"glTF":
                glb_bytes = stored_glb
        except Exception:
            pass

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

    world_bounds = compute_transformed_world_bounds(local_bounds, xf) or local_bounds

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
        bounds=world_bounds,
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
            asset_definition_id=params.get("assetDefinitionId"),
            name=params.get("name"),
            position=params.get("position"),
            rot_y_deg=float(params.get("rotationYDeg", 0.0)),
            parametric_config=params.get("parametricConfig"),
            dimensions=params.get("dimensions"),
            material_id=params.get("materialId"),
            material_overrides=params.get("materialOverrides"),
        )
        created_nodes_acc.append(node)
        selected_node_ids.append(node.id)
        return True

    if op_type == "replace_object":
        ensure_library_seeded(db)
        slug = str(params.get("assetSlug") or "")
        asset_def_id = params.get("assetDefinitionId")
        target_def: AssetDefinitionModel | None = None
        if asset_def_id:
            target_def = db.scalar(
                select(AssetDefinitionModel).where(
                    AssetDefinitionModel.id == asset_def_id,
                    AssetDefinitionModel.is_active.is_(True),
                )
            )
        if target_def is None and slug:
            target_def = db.scalar(
                select(AssetDefinitionModel).where(
                    AssetDefinitionModel.slug == slug,
                    AssetDefinitionModel.is_active.is_(True),
                )
            )
        if target_def is None:
            raise AppError("Replacement asset not found.", code="LIBRARY_ASSET_NOT_FOUND", status_code=404)
        for tid in targets:
            node = db.scalar(select(SceneNodeModel).where(SceneNodeModel.id == tid, SceneNodeModel.scene_id == scene.id))
            if node is None:
                raise AppError("Target node not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)
            old_snap = {
                "name": node.name,
                "assetDefinitionId": str(node.asset_definition_id) if node.asset_definition_id else None,
                "assetVersion": node.asset_version,
                "geometryType": node.geometry_type,
                "parametricConfig": copy.deepcopy(node.parametric_config),
                "representationId": str(node.representation_id) if node.representation_id else None,
                "bounds": copy.deepcopy(node.bounds),
                "materialOverrides": copy.deepcopy(node.material_overrides),
                "metadata": copy.deepcopy(node.metadata_json),
            }
            new_params = copy.deepcopy(target_def.default_parameters or {})
            if isinstance(params.get("parametricConfig"), dict):
                new_params.update(params["parametricConfig"])
            if target_def.slug in PARAMETRIC_DEFINITIONS:
                new_params = validate_and_normalize_parameters(target_def.slug, new_params)
            preserve_mat = bool(params.get("preserveMaterial", True))
            next_mat_ov = (
                copy.deepcopy(node.material_overrides)
                if preserve_mat and node.material_overrides
                else (_build_material_patch(params.get("materialId"), params.get("materialOverrides")) if (params.get("materialId") or params.get("materialOverrides")) else None)
            )
            glb_bytes, gen_meta = build_library_asset_glb(target_def.slug, new_params, variant_overrides=next_mat_ov)
            loc_b = gen_meta.get("bounds") or target_def.bounding_box or {"min": {"x": -0.5, "y": -0.5, "z": -0.5}, "max": {"x": 0.5, "y": 0.5, "z": 0.5}}
            tri_count = int(gen_meta.get("triangleCount") or target_def.polygon_count or 12)
            _, new_rep = _persist_new_glb_representation(
                db=db,
                project=project,
                scene=scene,
                source_rep=None,
                glb_bytes=glb_bytes,
                bounds=loc_b,
                triangle_count=tri_count,
                label=f"replace_{target_def.slug.replace('.', '_')}",
                op_tag="ai_replace_object",
            )
            new_rep.node_id = node.id
            db.add(new_rep)
            world_b = compute_transformed_world_bounds(loc_b, node.transform) or loc_b
            new_name = str(params.get("name") or target_def.name)
            new_meta = {
                **(node.metadata_json or {}),
                "librarySlug": target_def.slug,
                "categoryId": target_def.category_id or target_def.category,
                "replacedByAi": True,
            }
            fwd_snap = {
                "name": new_name,
                "assetDefinitionId": str(target_def.id),
                "assetVersion": target_def.version,
                "geometryType": target_def.geometry_type,
                "parametricConfig": copy.deepcopy(new_params),
                "representationId": str(new_rep.id),
                "bounds": copy.deepcopy(world_b),
                "materialOverrides": copy.deepcopy(next_mat_ov),
                "metadata": copy.deepcopy(new_meta),
            }
            _apply_node_patch(node, fwd_snap)
            db.add(node)
            db.flush()
            patch_inv_acc.append({"nodeId": str(node.id), "patch": old_snap})
            patch_fwd_acc.append({"nodeId": str(node.id), "patch": fwd_snap})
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
        base_elev = float(params.get("elevation", 0.0))
        skip_floor = bool(params.get("skipFloor", False))
        door_wall = str(params.get("doorWall") or "south").lower()

        if not skip_floor:
            floor_n = _instantiate_asset_node_in_tx(
                db=db,
                project=project,
                scene=scene,
                slug="arch.floor",
                name=str(params.get("floorName") or "Room Floor Slab"),
                position={"x": float(params.get("centerX", 0.0)), "y": base_elev, "z": float(params.get("centerZ", 0.0))},
                parametric_config={"length": w, "width": l, "thickness": ft, "elevation": 0.0},
                material_id=floor_mat,
            )
            created_nodes_acc.append(floor_n)
        cx_off = float(params.get("centerX", 0.0))
        cz_off = float(params.get("centerZ", 0.0))
        wall_base_y = base_elev + (0.0 if skip_floor else ft)

        hx, hz = w * 0.5, l * 0.5
        side_len = max(0.8, round(l - 2.0 * th, 3))
        win_count = max(
            0,
            min(
                6,
                int(params["windowCount"])
                if params.get("windowCount") is not None
                else (1 if params.get("includeWindow") else 0),
            ),
        )
        door_count = max(
            0,
            min(
                4,
                int(params["doorCount"])
                if params.get("doorCount") is not None
                else (1 if params.get("includeDoor") else 0),
            ),
        )

        north_win_count = min(2, win_count)
        east_win_count = 1 if win_count >= 3 else 0
        west_win_count = 1 if win_count >= 4 else 0
        extra_north = max(0, win_count - 4)
        north_win_count += extra_north

        win_h = min(1.2, max(0.6, h - 1.3))
        north_win_w = round(min(1.4, max(0.75, (w - 0.9) / max(1, north_win_count) * 0.65)), 3)
        north_offsets = (
            [round((i - (north_win_count - 1) * 0.5) * (w / (north_win_count + 0.5)), 3) for i in range(north_win_count)]
            if north_win_count > 1
            else ([0.0] if north_win_count == 1 else [])
        )
        north_openings = [
            {
                "id": f"op_w_n{i + 1}",
                "type": "window",
                "xOffset": off,
                "sillHeight": 0.9,
                "width": north_win_w,
                "height": win_h,
                "panes": 2,
            }
            for i, off in enumerate(north_offsets)
        ]

        side_win_w = round(min(1.4, max(0.75, side_len * 0.38)), 3)
        east_openings = (
            [{"id": "op_w_e1", "type": "window", "xOffset": 0.0, "sillHeight": 0.9, "width": side_win_w, "height": win_h, "panes": 2}]
            if east_win_count
            else []
        )
        west_openings = (
            [{"id": "op_w_w1", "type": "window", "xOffset": 0.0, "sillHeight": 0.9, "width": side_win_w, "height": win_h, "panes": 2}]
            if west_win_count
            else []
        )

        south_door_count = 1 if (door_count >= 1 and door_wall == "south") else 0
        north_door_count = 1 if (door_count >= 1 and door_wall == "north") else 0
        extra_door_east = (door_count >= 2 or door_wall == "east") and door_count >= 1 and not east_openings
        door_h = min(2.1, max(1.5, h - 0.25))
        door_w = float(params.get("doorWidth", 0.96))
        south_openings = (
            [{"id": "op_d1", "type": "door", "xOffset": 0.0, "sillHeight": 0.0, "width": door_w, "height": door_h, "openingDirection": "inward_right"}]
            if south_door_count
            else []
        )
        if north_door_count:
            north_openings.append(
                {"id": "op_d_n1", "type": "door", "xOffset": 0.0, "sillHeight": 0.0, "width": door_w, "height": door_h, "openingDirection": "inward_right"}
            )
        if extra_door_east:
            east_openings.append(
                {"id": "op_d2", "type": "door", "xOffset": 0.0, "sillHeight": 0.0, "width": 0.96, "height": door_h, "openingDirection": "inward_right"}
            )

        wall_specs = [
            ("North Wall", cx_off + 0.0, cz_off - hz + th * 0.5, 0.0, w, north_openings),
            ("South Wall", cx_off + 0.0, cz_off + hz - th * 0.5, 0.0, w, south_openings),
            ("West Wall", cx_off - hx + th * 0.5, cz_off + 0.0, 90.0, side_len, west_openings),
            ("East Wall", cx_off + hx - th * 0.5, cz_off + 0.0, 90.0, side_len, east_openings),
        ]
        for wname, wx, wz, wrot, wlen, wopen in wall_specs:
            wn = _instantiate_asset_node_in_tx(
                db=db,
                project=project,
                scene=scene,
                slug="arch.wall",
                name=wname,
                position={"x": round(wx, 4), "y": wall_base_y, "z": round(wz, 4)},
                rot_y_deg=wrot,
                parametric_config={"length": wlen, "height": h, "thickness": th, "openings": wopen},
                material_id=wall_mat,
            )
            created_nodes_acc.append(wn)
            selected_node_ids.append(wn.id)

        win_placements: list[tuple[float, float, float, float]] = [
            (cx_off + off, round(cz_off - hz + th * 0.5, 4), 0.0, north_win_w) for off in north_offsets
        ]
        if east_win_count:
            win_placements.append((round(cx_off + hx - th * 0.5, 4), cz_off + 0.0, 90.0, side_win_w))
        if west_win_count:
            win_placements.append((round(cx_off - hx + th * 0.5, 4), cz_off + 0.0, 90.0, side_win_w))
        for idx, (wx_pos, wz_pos, w_rot, ww) in enumerate(win_placements, start=1):
            win_label = "Room Window" if len(win_placements) == 1 else f"Room Window {idx}"
            win_n = _instantiate_asset_node_in_tx(
                db=db,
                project=project,
                scene=scene,
                slug="arch.window",
                name=win_label,
                position={"x": wx_pos, "y": wall_base_y + 0.9, "z": wz_pos},
                rot_y_deg=w_rot,
                parametric_config={"width": ww, "height": win_h},
            )
            created_nodes_acc.append(win_n)

        door_placements: list[tuple[float, float, float]] = []
        if south_door_count:
            door_placements.append((cx_off + 0.0, round(cz_off + hz - th * 0.5, 4), 0.0))
        if north_door_count:
            door_placements.append((cx_off + 0.0, round(cz_off - hz + th * 0.5, 4), 0.0))
        if extra_door_east:
            door_placements.append((round(cx_off + hx - th * 0.5, 4), cz_off + 0.0, 90.0))
        for idx, (dx_pos, dz_pos, d_rot) in enumerate(door_placements, start=1):
            door_label = "Room Door" if len(door_placements) == 1 else f"Room Door {idx}"
            door_n = _instantiate_asset_node_in_tx(
                db=db,
                project=project,
                scene=scene,
                slug="arch.door",
                name=door_label,
                position={"x": dx_pos, "y": wall_base_y, "z": dz_pos},
                rot_y_deg=d_rot,
                parametric_config={"width": door_w if idx == 1 else 0.96, "height": door_h},
            )
            created_nodes_acc.append(door_n)
        if bool(params.get("includeRoof")):
            roof_n = _instantiate_asset_node_in_tx(
                db=db,
                project=project,
                scene=scene,
                slug="arch.roof",
                name="Room Flat Roof",
                position={"x": cx_off, "y": wall_base_y + h, "z": cz_off},
                parametric_config={"width": w + 0.4, "length": l + 0.4, "height": 0.28, "pitchDeg": 0.0},
                material_id=str(params.get("roofMaterialId") or "mat.roof_shingle"),
            )
            created_nodes_acc.append(roof_n)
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
            old_ip = copy.deepcopy(node.instance_properties or {})
            next_ip = {**old_ip, "hasMaterialOverride": True}
            patch_inv_acc.append({"nodeId": str(node.id), "patch": {"materialOverrides": old_ov, "instanceProperties": old_ip}})
            patch_fwd_acc.append({"nodeId": str(node.id), "patch": {"materialOverrides": mat_ov, "instanceProperties": next_ip}})
            node.material_overrides = mat_ov
            node.instance_properties = next_ip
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

    if op_type == "ungroup_objects":
        for tid in targets:
            grp = db.scalar(select(SceneNodeModel).where(SceneNodeModel.id == tid, SceneNodeModel.scene_id == scene.id))
            if grp is None or grp.node_type != "group":
                continue
            children = list(
                db.scalars(select(SceneNodeModel).where(SceneNodeModel.scene_id == scene.id, SceneNodeModel.parent_id == grp.id)).all()
            )
            for ch in children:
                patch_inv_acc.append({"nodeId": str(ch.id), "patch": {"parentId": str(grp.id)}})
                patch_fwd_acc.append({"nodeId": str(ch.id), "patch": {"parentId": str(grp.parent_id) if grp.parent_id else None}})
                ch.parent_id = grp.parent_id
                db.add(ch)
                selected_node_ids.append(ch.id)
            deleted_snaps_acc.append(_snapshot_node(grp))
            db.delete(grp)
            db.flush()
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
            elif mode in (
                "left",
                "right",
                "front",
                "back",
                "top",
                "bottom",
                "center_x",
                "center_y",
                "center_z",
                "distribute_x",
                "distribute_y",
                "distribute_z",
            ):
                all_scene_nodes = list(
                    db.scalars(select(SceneNodeModel).where(SceneNodeModel.scene_id == scene.id)).all()
                )
                world_mats = _compute_world_matrix_map(all_scene_nodes)
                aabbs = {n.id: _node_world_aabb(n, world_mats[n.id]) for n in target_nodes}
                deltas: dict[UUID, tuple[float, float, float]] = {}
                if mode == "left":
                    tx = min(aabbs[n.id][0][0] for n in target_nodes)
                    deltas = {n.id: (tx - aabbs[n.id][0][0], 0.0, 0.0) for n in target_nodes}
                elif mode == "right":
                    tx = max(aabbs[n.id][1][0] for n in target_nodes)
                    deltas = {n.id: (tx - aabbs[n.id][1][0], 0.0, 0.0) for n in target_nodes}
                elif mode == "center_x":
                    ax = sum((aabbs[n.id][0][0] + aabbs[n.id][1][0]) * 0.5 for n in target_nodes) / len(target_nodes)
                    deltas = {n.id: (ax - (aabbs[n.id][0][0] + aabbs[n.id][1][0]) * 0.5, 0.0, 0.0) for n in target_nodes}
                elif mode == "bottom":
                    ty = min(aabbs[n.id][0][1] for n in target_nodes)
                    deltas = {n.id: (0.0, ty - aabbs[n.id][0][1], 0.0) for n in target_nodes}
                elif mode == "top":
                    ty = max(aabbs[n.id][1][1] for n in target_nodes)
                    deltas = {n.id: (0.0, ty - aabbs[n.id][1][1], 0.0) for n in target_nodes}
                elif mode == "center_y":
                    ay = sum((aabbs[n.id][0][1] + aabbs[n.id][1][1]) * 0.5 for n in target_nodes) / len(target_nodes)
                    deltas = {n.id: (0.0, ay - (aabbs[n.id][0][1] + aabbs[n.id][1][1]) * 0.5, 0.0) for n in target_nodes}
                elif mode == "back":
                    tz = min(aabbs[n.id][0][2] for n in target_nodes)
                    deltas = {n.id: (0.0, 0.0, tz - aabbs[n.id][0][2]) for n in target_nodes}
                elif mode == "front":
                    tz = max(aabbs[n.id][1][2] for n in target_nodes)
                    deltas = {n.id: (0.0, 0.0, tz - aabbs[n.id][1][2]) for n in target_nodes}
                elif mode == "center_z":
                    az = sum((aabbs[n.id][0][2] + aabbs[n.id][1][2]) * 0.5 for n in target_nodes) / len(target_nodes)
                    deltas = {n.id: (0.0, 0.0, az - (aabbs[n.id][0][2] + aabbs[n.id][1][2]) * 0.5) for n in target_nodes}
                else:
                    axis_idx = {"distribute_x": 0, "distribute_y": 1, "distribute_z": 2}[mode]
                    ordered = sorted(
                        target_nodes,
                        key=lambda n: (aabbs[n.id][0][axis_idx] + aabbs[n.id][1][axis_idx]) * 0.5,
                    )
                    s_c = (aabbs[ordered[0].id][0][axis_idx] + aabbs[ordered[0].id][1][axis_idx]) * 0.5
                    e_c = (aabbs[ordered[-1].id][0][axis_idx] + aabbs[ordered[-1].id][1][axis_idx]) * 0.5
                    for i, n in enumerate(ordered):
                        cur_c = (aabbs[n.id][0][axis_idx] + aabbs[n.id][1][axis_idx]) * 0.5
                        want_c = s_c + ((e_c - s_c) * i / float(len(ordered) - 1))
                        vec = [0.0, 0.0, 0.0]
                        vec[axis_idx] = want_c - cur_c
                        deltas[n.id] = (vec[0], vec[1], vec[2])

                for n in target_nodes:
                    dx, dy, dz = deltas[n.id]
                    old_xf = copy.deepcopy(n.transform or {})
                    new_xf = copy.deepcopy(old_xf)
                    new_t = dict(new_xf.get("translation") or {"x": 0.0, "y": 0.0, "z": 0.0})
                    new_t["x"] = round(float(new_t.get("x", 0.0)) + dx, 4)
                    new_t["y"] = round(float(new_t.get("y", 0.0)) + dy, 4)
                    new_t["z"] = round(float(new_t.get("z", 0.0)) + dz, 4)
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
        off = params.get("offset") or {"x": 1.4, "y": 0.0, "z": 0.0}
        for idx, src_id in enumerate(targets):
            src = db.scalar(select(SceneNodeModel).where(SceneNodeModel.id == src_id, SceneNodeModel.scene_id == scene.id))
            if src is None:
                raise AppError("Source node not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)
            step = idx + 1
            xf = copy.deepcopy(src.transform or {})
            tr = dict(xf.get("translation") or {"x": 0.0, "y": 0.0, "z": 0.0})
            tr["x"] = round(float(tr.get("x", 0.0)) + float(off.get("x", 0.0)) * step, 4)
            tr["y"] = round(float(tr.get("y", 0.0)) + float(off.get("y", 0.0)) * step, 4)
            tr["z"] = round(float(tr.get("z", 0.0)) + float(off.get("z", 0.0)) * step, 4)
            xf["translation"] = tr
            dup = SceneNodeModel(
                scene_id=scene.id,
                parent_id=src.parent_id,
                name=str(params.get("newName") or f"{src.name} (Copy)"),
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
                bounds=compute_transformed_world_bounds(src.bounds, xf) or copy.deepcopy(src.bounds),
                sort_order=src.sort_order + 1 + idx,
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
