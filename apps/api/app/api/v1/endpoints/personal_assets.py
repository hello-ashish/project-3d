from __future__ import annotations

import copy
import math
import uuid
from typing import Any, Literal
from uuid import UUID

import numpy as np
import open3d as o3d
from fastapi import APIRouter, Depends, File, Response, UploadFile, status
from sqlalchemy import asc, desc, select
from sqlalchemy.orm import Session
from stark_operation_schema import GeometryReference, OperationTarget
from stark_shared_types import Quaternion, Transform3D, Vector3

from app.api.deps import AuthenticatedContext, get_current_user, require_csrf
from app.api.v1.endpoints.library import _load_user_favs_and_recents, _to_library_asset_out
from app.api.v1.endpoints.projects import _get_authorized_project
from app.api.v1.endpoints.scenes import (
    _build_scene_graph_response,
    _get_active_scene,
    _load_node_ply_bytes,
    _persist_new_glb_representation,
    _persist_new_ply_representation,
    _record_operation,
    _snapshot_node,
)
from app.core.errors import AppError
from app.db.models import (
    AssetDefinitionModel,
    AssetModel,
    RepresentationModel,
    SceneNodeModel,
    UserAssetFolderModel,
    UserModel,
)
from app.db.session import get_db
from app.schemas.personal_assets import (
    CreateAssetFolderRequest,
    Import3DModelConfigRequest,
    Import3DModelResponse,
    Inspect3DModelResponse,
    PersonalAssetItemOut,
    PersonalAssetListResponse,
    SaveNodeAsAssetRequest,
    UpdatePersonalAssetRequest,
    UserAssetFolderOut,
)
from app.services.custom_asset_io import (
    MAX_UPLOAD_BYTES,
    export_glb_to_format,
    inspect_uploaded_model_bytes,
    process_and_optimize_glb,
)
from app.services.library_catalog import render_glb_isometric_svg
from app.services.mesh_texturing import export_scene_hierarchy_to_glb
from app.services.model_lod_builder import build_lod_variants_glb
from app.services.storage import get_storage_adapter

router = APIRouter(tags=["personal-assets"])


def _to_personal_asset_out(
    model: AssetDefinitionModel,
    *,
    favorite_ids: set[UUID],
    usage_map: dict[UUID, Any],
) -> PersonalAssetItemOut:
    base = _to_library_asset_out(model, favorite_ids=favorite_ids, usage_map=usage_map)
    return PersonalAssetItemOut(
        **base.model_dump(by_alias=True),
        folderId=model.folder_id,
        sourceFormat=model.source_format,
        originalStorageKey=model.original_storage_key,
    )


def _get_owned_personal_asset(
    db: Session,
    asset_id: UUID,
    user_id: UUID,
) -> AssetDefinitionModel:
    row = db.scalar(
        select(AssetDefinitionModel).where(
            AssetDefinitionModel.id == asset_id,
            AssetDefinitionModel.source_kind == "user",
            AssetDefinitionModel.owner_id == user_id,
            AssetDefinitionModel.is_active.is_(True),
        )
    )
    if row is None:
        raise AppError("Personal asset not found.", code="PERSONAL_ASSET_NOT_FOUND", status_code=404)
    return row


@router.post(
    "/assets3d/inspect",
    response_model=Inspect3DModelResponse,
    summary="Upload and inspect/validate a custom 3D model (GLB, glTF, OBJ, STL, PLY) before import",
)
async def inspect_3d_model_upload(
    file: UploadFile = File(...),
    auth: AuthenticatedContext = Depends(require_csrf),
) -> Inspect3DModelResponse:
    raw_bytes = await file.read(MAX_UPLOAD_BYTES + 1)
    if not raw_bytes or len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise AppError(
            "Invalid or oversized 3D model upload (max 50 MB).",
            code="INVALID_MODEL_UPLOAD_SIZE",
            status_code=422,
        )
    filename = file.filename or "uploaded_model.glb"
    report = inspect_uploaded_model_bytes(filename=filename, raw_bytes=raw_bytes)

    staging_id = uuid.uuid4()
    ext = report["format"]
    staging_key = f"users/{auth.user.id}/staging/{staging_id}.{ext}"
    storage = get_storage_adapter()
    storage.put_bytes(staging_key, raw_bytes)

    return Inspect3DModelResponse(
        stagingKey=staging_key,
        filename=report["filename"],
        format=report["format"],
        representationKind=report["representationKind"],
        fileSizeBytes=report["fileSizeBytes"],
        meshCount=report["meshCount"],
        vertexCount=report["vertexCount"],
        triangleCount=report["triangleCount"],
        materialCount=report["materialCount"],
        textureCount=report["textureCount"],
        hasTextures=report["hasTextures"],
        hasNormals=report["hasNormals"],
        invalidNormalCount=report["invalidNormalCount"],
        dimensions=report["dimensions"],
        bounds=report["bounds"],
        warnings=report["warnings"],
        valid=True,
    )


@router.post(
    "/projects/{project_id}/assets3d/import",
    response_model=Import3DModelResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Configure, optimize, instantiate into scene, and optionally save an imported 3D asset to My Assets",
)
def import_configured_3d_model(
    project_id: UUID,
    payload: Import3DModelConfigRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> Import3DModelResponse:
    project, membership = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    expected_prefix = f"users/{auth.user.id}/staging/"
    if not payload.staging_key.startswith(expected_prefix):
        raise AppError("Invalid staging key.", code="INVALID_STAGING_KEY", status_code=403)

    storage = get_storage_adapter()
    try:
        raw_bytes = storage.get_bytes(payload.staging_key)
    except FileNotFoundError as exc:
        raise AppError("Staged upload expired or not found; please upload again.", code="STAGING_NOT_FOUND", status_code=404) from exc

    inspected = inspect_uploaded_model_bytes(filename=payload.filename, raw_bytes=raw_bytes)
    scene = _get_active_scene(db, project)

    # Always preserve untouched original upload file
    orig_id = uuid.uuid4()
    orig_key = f"users/{auth.user.id}/originals/{orig_id}_{payload.format}.{payload.format}"
    storage.put_bytes(orig_key, raw_bytes)

    rep_kind = inspected["representationKind"]
    clean_name = payload.name.strip()

    if rep_kind == "point_cloud":
        # Point cloud PLY import
        pcd_bytes = inspected["canonicalBytes"]
        bounds = inspected["bounds"]
        pt_count = int(inspected["vertexCount"])
        _, rep = _persist_new_ply_representation(
            db=db,
            project=project,
            scene=scene,
            source_rep=None,
            ply_bytes=pcd_bytes,
            kind="point_cloud",
            bounds=bounds,
            element_count=pt_count,
            label=clean_name.lower().replace(" ", "_"),
            op_tag="custom_ply_import",
        )
        node = SceneNodeModel(
            scene_id=scene.id,
            parent_id=None,
            name=clean_name,
            node_type="point_cloud",
            transform=Transform3D().model_dump(mode="json"),
            visible=True,
            locked=False,
            representation_id=rep.id,
            bounds=bounds,
            sort_order=25,
            metadata_json={"evidenceType": "custom_import", "sourceFormat": payload.format, "originalStorageKey": orig_key},
        )
        db.add(node)
        db.flush()
        rep.node_id = node.id
        db.add(rep)
        _record_operation(
            db=db,
            project=project,
            scene=scene,
            user_id=auth.user.id,
            op_type="node.create",
            target=OperationTarget(sceneId=scene.id, nodeId=node.id, representationId=rep.id),
            payload={"createdNodeSnapshot": _snapshot_node(node)},
            inverse_payload={"deleteCreatedNodeId": str(node.id)},
        )
        db.commit()
        return Import3DModelResponse(
            insertedNodeId=node.id,
            assetDefinitionId=None,
            sceneGraph=_build_scene_graph_response(db, project, scene),
        )

    # Mesh pipeline (GLB, glTF, OBJ, STL, or mesh PLY)
    canonical_glb, meta = process_and_optimize_glb(
        inspected["canonicalBytes"],
        name=clean_name,
        unit_system=payload.unit_system,
        scale=payload.scale,
        forward_axis=payload.forward_axis,
        up_axis=payload.up_axis,
        pivot_mode=payload.pivot_mode,
        preserve_materials=payload.preserve_materials,
        preserve_textures=payload.preserve_textures,
        repair_normals=payload.repair_normals,
        remove_duplicates=payload.remove_duplicates,
        simplify_ratio=payload.simplify_ratio,
        compress_textures=payload.compress_textures,
    )

    bounds = meta["bounds"]
    dims = meta["dimensions"]
    tri_cnt = int(meta["triangleCount"])
    mat_slots = [{"name": s, "index": i} for i, s in enumerate(meta.get("materialSlots") or ["Surface"])]

    lod_keys: dict[str, str] = {}
    lod_tri_counts: dict[str, int] = {"high": tri_cnt}

    asset_def_id: UUID | None = None
    if payload.save_to_personal_library:
        if payload.folder_id:
            folder = db.scalar(
                select(UserAssetFolderModel).where(
                    UserAssetFolderModel.id == payload.folder_id,
                    UserAssetFolderModel.user_id == auth.user.id,
                )
            )
            if folder is None:
                raise AppError("Asset folder not found.", code="FOLDER_NOT_FOUND", status_code=404)

        def_id = uuid.uuid4()
        model_key = f"users/{auth.user.id}/personal_assets/{def_id}/high.glb"
        thumb_key = f"users/{auth.user.id}/personal_assets/{def_id}/thumb.svg"
        storage.put_bytes(model_key, canonical_glb)
        lod_keys["high"] = model_key

        if payload.generate_lods and tri_cnt > 12:
            lod_bundle = build_lod_variants_glb(canonical_glb)
            for lvl in ("medium", "low"):
                lk = f"users/{auth.user.id}/personal_assets/{def_id}/{lvl}.glb"
                storage.put_bytes(lk, lod_bundle[lvl])
                lod_keys[lvl] = lk
            lod_tri_counts = lod_bundle["lodTriangleCounts"]

        thumb_svg = render_glb_isometric_svg(canonical_glb, title=clean_name)
        storage.put_bytes(
            thumb_key,
            thumb_svg if isinstance(thumb_svg, bytes) else thumb_svg.encode("utf-8"),
        )

        asset_def = AssetDefinitionModel(
            id=def_id,
            slug=f"user.{str(auth.user.id)[:8]}.{def_id.hex[:8]}",
            name=clean_name,
            description=f"Imported {payload.format.upper()} model ({tri_cnt} triangles).",
            source_kind="user",
            asset_type="imported",
            category=payload.category,
            category_id=payload.category,
            subcategory="imported",
            subcategory_id="imported",
            geometry_type="mesh",
            version=1,
            owner_id=auth.user.id,
            project_id=project.id,
            folder_id=payload.folder_id,
            model_storage_key=model_key,
            original_storage_key=orig_key,
            source_format=payload.format,
            thumbnail_key=thumb_key,
            thumbnail_storage_key=thumb_key,
            default_dimensions=dims,
            parameter_schema=[],
            default_parameters={},
            default_material={"name": mat_slots[0]["name"] if mat_slots else "Surface"},
            material_slots=mat_slots,
            variants=[],
            polygon_count=tri_cnt,
            source_type="user_upload",
            license_id="Private-User-Asset",
            license_info={"commercialAllowed": True, "attribution": "Owner"},
            is_public=False,
            is_active=True,
            tags=["custom", payload.format, payload.category],
            metadata_json={
                "bounds": bounds,
                "pivot": payload.pivot_mode,
                "lodKeys": lod_keys,
                "lodTriangleCounts": lod_tri_counts,
                "hasTextures": inspected["hasTextures"] and payload.preserve_textures,
            },
        )
        db.add(asset_def)
        db.flush()
        asset_def_id = asset_def.id

    _, rep = _persist_new_glb_representation(
        db=db,
        project=project,
        scene=scene,
        source_rep=None,
        glb_bytes=canonical_glb,
        bounds=bounds,
        triangle_count=tri_cnt,
        label=clean_name.lower().replace(" ", "_"),
        op_tag="custom_model_import",
    )

    py = round(-float(bounds["min"]["y"]), 4) if payload.pivot_mode != "bottom_center" else 0.0
    node = SceneNodeModel(
        scene_id=scene.id,
        parent_id=None,
        name=clean_name,
        node_type="mesh",
        transform=Transform3D(
            translation=Vector3(x=0.0, y=py, z=0.0),
            rotation=Quaternion(x=0.0, y=0.0, z=0.0, w=1.0),
            scale=Vector3(x=1.0, y=1.0, z=1.0),
        ).model_dump(mode="json"),
        visible=True,
        locked=False,
        representation_id=rep.id,
        asset_definition_id=asset_def_id,
        asset_version=1,
        geometry_type="mesh",
        bounds=bounds,
        sort_order=25,
        metadata_json={
            "evidenceType": "custom_import",
            "sourceFormat": payload.format,
            "originalStorageKey": orig_key,
            "format": "glb",
        },
    )
    db.add(node)
    db.flush()
    rep.node_id = node.id
    db.add(rep)

    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="node.create",
        target=OperationTarget(sceneId=scene.id, nodeId=node.id, representationId=rep.id),
        payload={"createdNodeSnapshot": _snapshot_node(node)},
        inverse_payload={"deleteCreatedNodeId": str(node.id)},
    )
    db.commit()

    return Import3DModelResponse(
        insertedNodeId=node.id,
        assetDefinitionId=asset_def_id,
        sceneGraph=_build_scene_graph_response(db, project, scene),
    )


@router.post(
    "/projects/{project_id}/scene/nodes/save-as-asset",
    response_model=PersonalAssetItemOut,
    status_code=status.HTTP_201_CREATED,
    summary="Package a selected scene object or group (preserving parametric definition or child hierarchy & materials) into My Assets",
)
def save_scene_selection_as_asset(
    project_id: UUID,
    payload: SaveNodeAsAssetRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> PersonalAssetItemOut:
    project, _ = _get_authorized_project(db=db, project_id=project_id, user_id=auth.user.id)
    scene = _get_active_scene(db, project)

    all_nodes = list(db.scalars(select(SceneNodeModel).where(SceneNodeModel.scene_id == scene.id)).all())
    by_id = {n.id: n for n in all_nodes}
    children_map: dict[UUID | None, list[SceneNodeModel]] = {}
    for n in all_nodes:
        children_map.setdefault(n.parent_id, []).append(n)

    roots = [by_id[nid] for nid in payload.node_ids if nid in by_id]
    if not roots:
        raise AppError("Selected node(s) not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)

    # Collect subtree preserving hierarchy
    collected: list[SceneNodeModel] = []
    seen: set[UUID] = set()

    def _walk(cur: SceneNodeModel) -> None:
        if cur.id in seen:
            return
        seen.add(cur.id)
        collected.append(cur)
        for ch in children_map.get(cur.id, []):
            _walk(ch)

    for r in roots:
        _walk(r)

    reps = {r.id: r for r in db.scalars(select(RepresentationModel).where(RepresentationModel.scene_id == scene.id)).all()}
    assets = {a.id: a for a in db.scalars(select(AssetModel).where(AssetModel.project_id == project.id)).all()}
    storage = get_storage_adapter()

    # Determine if saving a single parametric object (preserve parametric schema & defaults!)
    single_node = collected[0] if len(collected) == 1 else None
    is_parametric = bool(single_node and single_node.parametric_config and (single_node.metadata_json or {}).get("librarySlug"))

    export_items: list[dict[str, Any]] = []
    min_x = min_y = min_z = 1e9
    max_x = max_y = max_z = -1e9
    total_tris = 0

    # Normalize root relative translation to (0, 0, 0) cleanly so saved asset inserts centered
    root_tr = (roots[0].transform or {}).get("translation") or {"x": 0.0, "y": 0.0, "z": 0.0}
    rx0, ry0, rz0 = float(root_tr.get("x", 0.0)), float(root_tr.get("y", 0.0)), float(root_tr.get("z", 0.0))

    collected_ids = {n.id for n in collected}
    for n in collected:
        if not n.representation_id or n.representation_id not in reps:
            continue
        rep = reps[n.representation_id]
        if rep.format.lower() != "glb" or rep.asset_id not in assets:
            continue
        try:
            glb_bytes = storage.get_bytes(assets[rep.asset_id].storage_key)
        except FileNotFoundError:
            continue

        total_tris += int(rep.element_count or 12)
        xf = copy.deepcopy(n.transform or {"translation": {"x": 0, "y": 0, "z": 0}, "rotation": {"x": 0, "y": 0, "z": 0, "w": 1}, "scale": {"x": 1, "y": 1, "z": 1}})
        if n.parent_id not in collected_ids:
            t = dict(xf.get("translation") or {"x": 0, "y": 0, "z": 0})
            t["x"] = round(float(t.get("x", 0.0)) - rx0, 4)
            t["y"] = round(float(t.get("y", 0.0)) - ry0, 4)
            t["z"] = round(float(t.get("z", 0.0)) - rz0, 4)
            xf["translation"] = t

        b = n.bounds or {"min": {"x": -0.5, "y": -0.5, "z": -0.5}, "max": {"x": 0.5, "y": 0.5, "z": 0.5}}
        min_x = min(min_x, float(b["min"]["x"]))
        min_y = min(min_y, float(b["min"]["y"]))
        min_z = min(min_z, float(b["min"]["z"]))
        max_x = max(max_x, float(b["max"]["x"]))
        max_y = max(max_y, float(b["max"]["y"]))
        max_z = max(max_z, float(b["max"]["z"]))

        export_items.append(
            {
                "id": str(n.id),
                "parentId": str(n.parent_id) if n.parent_id in collected_ids else None,
                "name": n.name,
                "visible": bool(n.visible),
                "librarySlug": (n.metadata_json or {}).get("librarySlug"),
                "transform": xf,
                "materialOverrides": n.material_overrides,
                "glbBytes": glb_bytes,
            }
        )

    if not export_items:
        raise AppError("Selected object(s) contain no exportable 3D mesh geometry.", code="NO_EXPORTABLE_MESH", status_code=422)

    packaged_glb = export_items[0]["glbBytes"] if len(export_items) == 1 and not export_items[0]["materialOverrides"] else export_scene_hierarchy_to_glb(export_items)
    if len(export_items) == 1 and export_items[0]["materialOverrides"]:
        packaged_glb = export_scene_hierarchy_to_glb(
            [{**export_items[0], "transform": {"translation": [0, 0, 0], "rotation": [0, 0, 0, 1], "scale": [1, 1, 1]}}]
        )

    def_id = uuid.uuid4()
    clean_name = payload.name.strip()
    model_key = f"users/{auth.user.id}/personal_assets/{def_id}/high.glb"
    thumb_key = f"users/{auth.user.id}/personal_assets/{def_id}/thumb.svg"
    storage.put_bytes(model_key, packaged_glb)
    pkg_thumb_svg = render_glb_isometric_svg(packaged_glb, title=clean_name)
    storage.put_bytes(
        thumb_key,
        pkg_thumb_svg if isinstance(pkg_thumb_svg, bytes) else pkg_thumb_svg.encode("utf-8"),
    )

    if min_x > max_x:
        min_x, min_y, min_z, max_x, max_y, max_z = -0.5, -0.5, -0.5, 0.5, 0.5, 0.5
    bounds = {"min": {"x": round(min_x, 4), "y": round(min_y, 4), "z": round(min_z, 4)}, "max": {"x": round(max_x, 4), "y": round(max_y, 4), "z": round(max_z, 4)}}
    dims = {"width": round(max(0.1, max_x - min_x), 4), "height": round(max(0.1, max_y - min_y), 4), "depth": round(max(0.1, max_z - min_z), 4)}

    src_def = None
    if single_node and single_node.asset_definition_id:
        src_def = db.scalar(select(AssetDefinitionModel).where(AssetDefinitionModel.id == single_node.asset_definition_id))

    component_parts = [
        {
            "id": item["id"],
            "parentId": item["parentId"],
            "name": item["name"],
            "visible": item.get("visible", True),
            "librarySlug": item.get("librarySlug"),
            "transform": item["transform"],
            "materialOverrides": copy.deepcopy(item["materialOverrides"]),
        }
        for item in export_items
    ]

    asset_def = AssetDefinitionModel(
        id=def_id,
        slug=f"user.{str(auth.user.id)[:8]}.{def_id.hex[:8]}",
        name=clean_name,
        description=payload.description.strip() or f"Saved from {project.name}.",
        source_kind="user",
        asset_type="parametric" if is_parametric else "custom_package",
        category=payload.category,
        category_id=payload.category,
        subcategory="saved",
        subcategory_id="saved",
        geometry_type="parametric" if is_parametric else "mesh",
        version=1,
        owner_id=auth.user.id,
        project_id=project.id,
        folder_id=payload.folder_id,
        model_storage_key=model_key,
        original_storage_key=model_key,
        source_format="glb",
        thumbnail_key=thumb_key,
        thumbnail_storage_key=thumb_key,
        default_dimensions=dims,
        parameter_schema=copy.deepcopy(src_def.parameter_schema if src_def else []),
        default_parameters=copy.deepcopy(single_node.parametric_config if is_parametric and single_node else {}),
        default_material=copy.deepcopy(single_node.material_overrides or (src_def.default_material if src_def else {})) if single_node else {},
        material_slots=copy.deepcopy(src_def.material_slots if src_def else [{"name": "Surface", "index": 0}]),
        variants=copy.deepcopy(src_def.variants if src_def and src_def.variants else []),
        polygon_count=total_tris,
        source_type="user_saved",
        license_id="Private-User-Asset",
        license_info={
            "licenseId": "Private-User-Asset",
            "commercialAllowed": True,
            "attribution": auth.user.display_name,
            "creatorId": str(auth.user.id),
            "creatorName": auth.user.display_name,
        },
        is_public=False,
        is_active=True,
        tags=payload.tags or [payload.category, "personal"],
        metadata_json={
            "bounds": bounds,
            "pivot": "center",
            "sourceSlug": (single_node.metadata_json or {}).get("librarySlug") if single_node else None,
            "savedMaterialOverrides": copy.deepcopy(single_node.material_overrides) if single_node else None,
            "partCount": len(export_items),
            "componentParts": component_parts,
            "provenance": {
                "creatorId": str(auth.user.id),
                "creatorName": auth.user.display_name,
                "sourceProjectId": str(project.id),
                "sourceProjectName": project.name,
                "sourceNodeIds": [str(nid) for nid in payload.node_ids],
                "originalSource": "scene_selection",
            },
        },
    )
    db.add(asset_def)
    db.flush()

    if payload.convert_selection_to_component and len(roots) == 1 and roots[0].node_type in ("mesh", "group"):
        root_node = roots[0]
        if root_node.node_type == "mesh":
            root_node.asset_definition_id = asset_def.id
            root_node.asset_version = asset_def.version
            root_node.instance_properties = {
                **(root_node.instance_properties or {}),
                "componentName": clean_name,
                "componentVersion": asset_def.version,
                "hasMaterialOverride": bool(root_node.material_overrides),
            }
            db.add(root_node)
        elif root_node.node_type == "group":
            root_node.asset_definition_id = asset_def.id
            root_node.asset_version = asset_def.version
            root_node.instance_properties = {
                **(root_node.instance_properties or {}),
                "componentName": clean_name,
                "componentVersion": asset_def.version,
            }
            db.add(root_node)

    db.commit()
    db.refresh(asset_def)

    fav_ids, usage_map = _load_user_favs_and_recents(db, auth.user.id, project.id)
    return _to_personal_asset_out(asset_def, favorite_ids=fav_ids, usage_map=usage_map)


@router.get(
    "/my-assets",
    response_model=PersonalAssetListResponse,
    summary="List personal assets and folders belonging strictly to the signed-in user",
)
def list_my_personal_assets(
    folder_id: UUID | None = None,
    category: str | None = None,
    q: str | None = None,
    favorites_only: bool = False,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PersonalAssetListResponse:
    rows = list(
        db.scalars(
            select(AssetDefinitionModel)
            .where(
                AssetDefinitionModel.source_kind == "user",
                AssetDefinitionModel.owner_id == current_user.id,
                AssetDefinitionModel.is_active.is_(True),
            )
            .order_by(desc(AssetDefinitionModel.created_at))
        ).all()
    )
    folders = list(
        db.scalars(
            select(UserAssetFolderModel)
            .where(UserAssetFolderModel.user_id == current_user.id)
            .order_by(asc(UserAssetFolderModel.name))
        ).all()
    )

    folder_counts: dict[UUID, int] = {}
    for r in rows:
        if r.folder_id:
            folder_counts[r.folder_id] = folder_counts.get(r.folder_id, 0) + 1

    fav_ids, usage_map = _load_user_favs_and_recents(db, current_user.id, None)
    q_norm = (q or "").strip().lower()
    cat_norm = (category or "").strip().lower()

    items_out: list[PersonalAssetItemOut] = []
    for r in rows:
        if folder_id and r.folder_id != folder_id:
            continue
        if cat_norm and cat_norm != "all" and (r.category_id or r.category).lower() != cat_norm:
            continue
        if favorites_only and r.id not in fav_ids:
            continue
        if q_norm:
            hay = " ".join([r.name.lower(), (r.description or "").lower(), r.category.lower(), " ".join(r.tags or [])])
            if q_norm not in hay:
                continue
        items_out.append(_to_personal_asset_out(r, favorite_ids=fav_ids, usage_map=usage_map))

    folders_out = [
        UserAssetFolderOut(
            id=f.id,
            name=f.name,
            assetCount=folder_counts.get(f.id, 0),
            createdAt=f.created_at,
            updatedAt=f.updated_at,
        )
        for f in folders
    ]
    return PersonalAssetListResponse(folders=folders_out, items=items_out, total=len(items_out))


@router.patch(
    "/my-assets/{asset_id}",
    response_model=PersonalAssetItemOut,
    summary="Rename, recategorize, or move a personal asset into a folder",
)
def update_personal_asset(
    asset_id: UUID,
    payload: UpdatePersonalAssetRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> PersonalAssetItemOut:
    row = _get_owned_personal_asset(db, asset_id, auth.user.id)
    if payload.name is not None:
        row.name = payload.name.strip()
    if payload.description is not None:
        row.description = payload.description.strip()
    if payload.category is not None:
        row.category = payload.category
        row.category_id = payload.category
    if payload.clear_folder:
        row.folder_id = None
    elif payload.folder_id is not None:
        folder = db.scalar(
            select(UserAssetFolderModel).where(
                UserAssetFolderModel.id == payload.folder_id,
                UserAssetFolderModel.user_id == auth.user.id,
            )
        )
        if folder is None:
            raise AppError("Folder not found.", code="FOLDER_NOT_FOUND", status_code=404)
        row.folder_id = payload.folder_id
    if payload.tags is not None:
        row.tags = list(payload.tags)
    db.add(row)
    db.commit()
    db.refresh(row)

    fav_ids, usage_map = _load_user_favs_and_recents(db, auth.user.id, None)
    return _to_personal_asset_out(row, favorite_ids=fav_ids, usage_map=usage_map)


@router.delete(
    "/my-assets/{asset_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a personal asset owned by the signed-in user",
)
def delete_personal_asset(
    asset_id: UUID,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> Response:
    row = _get_owned_personal_asset(db, asset_id, auth.user.id)
    db.delete(row)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/my-assets/folders",
    response_model=UserAssetFolderOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create a personal folder in My Assets",
)
def create_asset_folder(
    payload: CreateAssetFolderRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> UserAssetFolderOut:
    nm = payload.name.strip()
    existing = db.scalar(
        select(UserAssetFolderModel).where(
            UserAssetFolderModel.user_id == auth.user.id,
            UserAssetFolderModel.name == nm,
        )
    )
    if existing is not None:
        raise AppError(f"Folder '{nm}' already exists.", code="FOLDER_EXISTS", status_code=409)
    folder = UserAssetFolderModel(user_id=auth.user.id, name=nm)
    db.add(folder)
    db.commit()
    db.refresh(folder)
    return UserAssetFolderOut(
        id=folder.id,
        name=folder.name,
        assetCount=0,
        createdAt=folder.created_at,
        updatedAt=folder.updated_at,
    )


@router.patch(
    "/my-assets/folders/{folder_id}",
    response_model=UserAssetFolderOut,
    summary="Rename a personal folder in My Assets",
)
def rename_asset_folder(
    folder_id: UUID,
    payload: CreateAssetFolderRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> UserAssetFolderOut:
    folder = db.scalar(
        select(UserAssetFolderModel).where(
            UserAssetFolderModel.id == folder_id,
            UserAssetFolderModel.user_id == auth.user.id,
        )
    )
    if folder is None:
        raise AppError("Folder not found.", code="FOLDER_NOT_FOUND", status_code=404)
    folder.name = payload.name.strip()
    db.add(folder)
    db.commit()
    db.refresh(folder)
    return UserAssetFolderOut(
        id=folder.id,
        name=folder.name,
        assetCount=0,
        createdAt=folder.created_at,
        updatedAt=folder.updated_at,
    )


@router.delete(
    "/my-assets/folders/{folder_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a personal folder in My Assets (keeps contained assets unfiled)",
)
def delete_asset_folder(
    folder_id: UUID,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> Response:
    folder = db.scalar(
        select(UserAssetFolderModel).where(
            UserAssetFolderModel.id == folder_id,
            UserAssetFolderModel.user_id == auth.user.id,
        )
    )
    if folder is None:
        raise AppError("Folder not found.", code="FOLDER_NOT_FOUND", status_code=404)
    db.delete(folder)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/projects/{project_id}/scene/nodes/{node_id}/export",
    summary="Export an individual 3D object (mesh or point cloud) in GLB, glTF, OBJ, STL, or PLY format",
)
def export_single_node_model(
    project_id: UUID,
    node_id: UUID,
    format: Literal["glb", "gltf", "obj", "stl", "ply"] = "glb",
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    project, _ = _get_authorized_project(db=db, project_id=project_id, user_id=current_user.id)
    scene = _get_active_scene(db, project)
    node = db.scalar(select(SceneNodeModel).where(SceneNodeModel.id == node_id, SceneNodeModel.scene_id == scene.id))
    if node is None:
        raise AppError("Scene node not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)
    if not node.representation_id:
        raise AppError("Selected node has no geometry representation.", code="NO_EXPORTABLE_MESH", status_code=404)

    rep = db.scalar(select(RepresentationModel).where(RepresentationModel.id == node.representation_id))
    asset = db.scalar(select(AssetModel).where(AssetModel.id == rep.asset_id)) if rep else None
    if rep is None or asset is None:
        raise AppError("Node asset storage record missing.", code="ASSET_NOT_FOUND", status_code=404)

    storage = get_storage_adapter()
    raw_bytes = storage.get_bytes(asset.storage_key)
    safe_name = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in node.name).strip("_") or "object"

    if rep.format.lower() == "ply":
        if format != "ply":
            raise AppError("Point cloud objects can only be exported as .ply to preserve point attributes.", code="POINT_CLOUD_EXPORT_PLY_ONLY", status_code=400)
        return Response(
            content=raw_bytes,
            media_type="application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}.ply"', "Cache-Control": "no-store"},
        )

    # Bake node materialOverrides cleanly into exported mesh
    if node.material_overrides:
        raw_bytes = export_scene_hierarchy_to_glb(
            [{
                "id": str(node.id),
                "parentId": None,
                "name": node.name,
                "transform": {"translation": [0, 0, 0], "rotation": [0, 0, 0, 1], "scale": [1, 1, 1]},
                "materialOverrides": node.material_overrides,
                "glbBytes": raw_bytes,
            }]
        )

    out_bytes, mime = export_glb_to_format(raw_bytes, format)
    return Response(
        content=out_bytes,
        media_type=mime,
        headers={"Content-Disposition": f'attachment; filename="{safe_name}.{format}"', "Cache-Control": "no-store"},
    )


@router.get(
    "/projects/{project_id}/scene/export",
    summary="Export the entire active 3D scene in GLB, glTF, OBJ, STL, or PLY format",
)
def export_project_scene_multi_format(
    project_id: UUID,
    format: Literal["glb", "gltf", "obj", "stl", "ply"] = "glb",
    include_hidden: bool = False,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    project, _ = _get_authorized_project(db=db, project_id=project_id, user_id=current_user.id)
    scene = _get_active_scene(db, project)
    nodes = list(db.scalars(select(SceneNodeModel).where(SceneNodeModel.scene_id == scene.id).order_by(asc(SceneNodeModel.sort_order))).all())
    reps = {r.id: r for r in db.scalars(select(RepresentationModel).where(RepresentationModel.scene_id == scene.id)).all()}
    assets = {a.id: a for a in db.scalars(select(AssetModel).where(AssetModel.project_id == project.id, AssetModel.deleted_at.is_(None))).all()}
    storage = get_storage_adapter()

    export_items: list[dict[str, Any]] = []
    for n in nodes:
        if not include_hidden and not n.visible:
            continue
        if not n.representation_id or n.representation_id not in reps:
            continue
        rep = reps[n.representation_id]
        if rep.format.lower() != "glb" or rep.asset_id not in assets:
            continue
        try:
            glb_bytes = storage.get_bytes(assets[rep.asset_id].storage_key)
        except FileNotFoundError:
            continue
        export_items.append(
            {
                "id": str(n.id),
                "parentId": str(n.parent_id) if n.parent_id else None,
                "name": n.name,
                "transform": n.transform or {"translation": [0, 0, 0], "rotation": [0, 0, 0, 1], "scale": [1, 1, 1]},
                "materialOverrides": n.material_overrides,
                "glbBytes": glb_bytes,
            }
        )

    if not export_items:
        raise AppError("No exportable GLB meshes found in scene.", code="NO_EXPORTABLE_MESH", status_code=404)

    combined_glb = export_scene_hierarchy_to_glb(export_items)
    out_bytes, mime = export_glb_to_format(combined_glb, format)
    safe_name = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in project.name).strip("_") or "stark_scene"
    return Response(
        content=out_bytes,
        media_type=mime,
        headers={"Content-Disposition": f'attachment; filename="{safe_name}_scene.{format}"', "Cache-Control": "no-store"},
    )
