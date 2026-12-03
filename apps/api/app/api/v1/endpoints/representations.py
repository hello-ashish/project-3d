from __future__ import annotations

import hashlib
import json
import re
import uuid
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

import numpy as np
import open3d as o3d
from fastapi import APIRouter, Depends, File, Form, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import asc, select
from sqlalchemy.orm import Session
from stark_operation_schema import GeometryReference, OperationTarget
from stark_shared_types import DEFAULT_COORDINATE_CONVENTION, Transform3D

from app.api.deps import AuthenticatedContext, get_current_auth, require_csrf
from app.api.v1.endpoints.projects import _get_authorized_project
from app.api.v1.endpoints.scenes import (
    _apply_node_patch,
    _build_scene_graph_response,
    _get_active_scene,
    _load_node_ply_bytes,
    _persist_new_glb_representation,
    _persist_new_ply_representation,
    _record_operation,
    _snapshot_node,
)
from app.core.config import get_settings
from app.core.errors import AppError
from app.db.models import (
    AssetModel,
    RepresentationModel,
    SceneNodeModel,
)
from app.db.session import get_db
from app.schemas.scene import SceneGraphResponse
from app.services.geometry_ops import _bounds_from_geometry, _load_pcd
from app.services.multi_rep import (
    DOMAIN_TAXONOMY,
    align_clouds_icp,
    build_gaussian_splat_ply,
    build_spatial_graph,
    clean_and_export_mesh_to_glb,
    inspect_gaussian_splat_file,
    segment_image_with_prompt,
    segment_point_cloud_to_hierarchy,
)
from app.services.storage import get_storage_adapter

router = APIRouter(prefix="/projects/{project_id}/representations", tags=["representations"])


class GenerateRepresentationRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    source_node_id: UUID = Field(alias="sourceNodeId")
    target_kind: Literal["triangle_mesh", "spatial_graph", "gaussian_splat"] = Field(
        alias="targetKind"
    )
    mesh_method: Literal["poisson", "ball_pivoting"] = Field(
        default="poisson", alias="meshMethod"
    )
    simplify_target_triangles: int | None = Field(
        default=None, ge=4, alias="simplifyTargetTriangles"
    )
    max_graph_neighbors: int = Field(default=4, ge=1, le=12, alias="maxGraphNeighbors")
    generate_textures: bool = Field(default=True, alias="generateTextures")
    texture_resolution: Literal[512, 1024, 2048] = Field(default=1024, alias="textureResolution")


class SegmentSceneRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    node_id: UUID | None = Field(default=None, alias="nodeId")
    asset_id: UUID | None = Field(default=None, alias="assetId")
    prompt_box: list[float] | None = Field(default=None, alias="promptBox")
    prompt_point: list[float] | None = Field(default=None, alias="promptPoint")
    extract_components: bool = Field(default=False, alias="extractComponents")
    texture_resolution: Literal[512, 1024, 2048] = Field(default=1024, alias="textureResolution")


class SegmentSceneResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    scene_graph: SceneGraphResponse = Field(alias="sceneGraph")
    image_mask_preview: dict[str, Any] | None = Field(
        default=None, alias="imageMaskPreview"
    )
    created_segments: int = Field(alias="createdSegments")
    taxonomy_choices: list[str] = Field(alias="taxonomyChoices")


class CorrectSegmentRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    predicted_category: str = Field(min_length=1, max_length=120, alias="predictedCategory")
    new_name: str | None = Field(default=None, min_length=1, max_length=255, alias="newName")
    note: str | None = Field(default=None, max_length=500)


class AlignRepresentationRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    source_node_id: UUID = Field(alias="sourceNodeId")
    target_node_id: UUID = Field(alias="targetNodeId")
    mode: Literal["icp", "explicit"] = "icp"
    transform: Transform3D | None = None


class AlignRepresentationResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    scene_graph: SceneGraphResponse = Field(alias="sceneGraph")
    alignment: dict[str, Any]


@router.get(
    "/taxonomy",
    summary="Return domain-specific semantic category predictions taxonomy for project",
)
def get_project_taxonomy(
    project_id: UUID,
    auth: AuthenticatedContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    project, _ = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    choices = DOMAIN_TAXONOMY.get(
        project.category, DOMAIN_TAXONOMY["general"]
    )
    return {
        "projectCategory": project.category,
        "categories": choices,
    }


@router.post(
    "/generate",
    response_model=SceneGraphResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate an independent mesh (GLB/PLY), spatial graph, or Gaussian splat representation",
)
def generate_representation(
    project_id: UUID,
    payload: GenerateRepresentationRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    src_node = db.scalar(
        select(SceneNodeModel).where(
            SceneNodeModel.id == payload.source_node_id,
            SceneNodeModel.scene_id == scene.id,
        )
    )
    if src_node is None:
        raise AppError("Source scene node not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)

    src_rep, _, raw_ply = _load_node_ply_bytes(db, project.id, src_node)
    storage = get_storage_adapter()
    asset_id = uuid.uuid4()
    rep_kind = payload.target_kind
    default_transform = src_node.transform or Transform3D().model_dump(mode="json")

    if rep_kind == "spatial_graph":
        all_nodes = list(
            db.scalars(
                select(SceneNodeModel)
                .where(SceneNodeModel.scene_id == scene.id)
                .order_by(asc(SceneNodeModel.sort_order))
            ).all()
        )
        obj_summaries = [
            {
                "id": str(n.id),
                "name": n.name,
                "bounds": n.bounds,
                "predictedCategory": (n.metadata_json or {}).get("predictedCategory"),
            }
            for n in all_nodes
            if n.node_type in ("point_cloud", "mesh") and n.bounds
        ]
        out_bytes, stats = build_spatial_graph(
            raw_ply,
            object_nodes=obj_summaries,
            max_neighbors_per_node=payload.max_graph_neighbors,
        )
        storage_key = f"projects/{project.id}/representations/{asset_id}.json"
        storage.put_bytes(storage_key, out_bytes, content_type="application/json")
        asset = AssetModel(
            project_id=project.id,
            kind="other",
            filename=f"spatial_graph_{str(asset_id)[:8]}.json",
            content_type="application/json",
            byte_size=len(out_bytes),
            checksum_sha256=hashlib.sha256(out_bytes).hexdigest(),
            storage_backend=storage.backend_name,
            storage_key=storage_key,
            processing_status="ready",
            metadata_json={"representationKind": "spatial_graph", "generated": True},
        )
        db.add(asset)
        db.flush()
        new_rep = RepresentationModel(
            project_id=project.id,
            scene_id=scene.id,
            source_run_id=src_rep.source_run_id,
            asset_id=asset.id,
            kind="spatial_graph",
            format="json",
            coordinate_convention=DEFAULT_COORDINATE_CONVENTION.model_dump(mode="json", by_alias=True),
            bounds=stats.get("bounds") or src_node.bounds,
            element_count=int(stats["edgeCount"]),
            is_primary=False,
            metadata_json={
                "stats": stats,
                "provenance": {
                    "evidenceType": "ai_estimated",
                    "sourceEngine": "open3d_kdtree_spatial_graph",
                    "confidence": 0.78,
                },
            },
        )
        db.add(new_rep)
        db.flush()
        new_node = SceneNodeModel(
            scene_id=scene.id,
            parent_id=src_node.parent_id,
            name=f"Spatial Graph ({stats['edgeCount']} edges)",
            node_type="spatial_graph",
            transform=default_transform,
            visible=True,
            locked=False,
            representation_id=new_rep.id,
            bounds=new_rep.bounds,
            sort_order=src_node.sort_order + 1,
            metadata_json={"evidenceType": "ai_estimated", "confidence": 0.78, "format": "json"},
        )
    elif rep_kind == "gaussian_splat":
        splat_bytes, stats = build_gaussian_splat_ply(raw_ply)
        storage_key = f"projects/{project.id}/representations/{asset_id}_splat.ply"
        storage.put_bytes(storage_key, splat_bytes, content_type="application/octet-stream")
        asset = AssetModel(
            project_id=project.id,
            kind="gaussian_splat",
            filename=f"gaussian_splat_{str(asset_id)[:8]}.ply",
            content_type="application/octet-stream",
            byte_size=len(splat_bytes),
            checksum_sha256=hashlib.sha256(splat_bytes).hexdigest(),
            storage_backend=storage.backend_name,
            storage_key=storage_key,
            processing_status="ready",
            metadata_json={"representationKind": "gaussian_splat", "generated": True},
        )
        db.add(asset)
        db.flush()
        new_rep = RepresentationModel(
            project_id=project.id,
            scene_id=scene.id,
            source_run_id=src_rep.source_run_id,
            asset_id=asset.id,
            kind="gaussian_splat",
            format="ply",
            coordinate_convention=DEFAULT_COORDINATE_CONVENTION.model_dump(mode="json", by_alias=True),
            bounds=stats.get("bounds") or src_node.bounds,
            element_count=int(stats["splatCount"]),
            is_primary=False,
            metadata_json={
                **stats,
                "provenance": {
                    "evidenceType": "ai_estimated",
                    "sourceEngine": "stark_3dgs_radiance_exporter",
                    "confidence": 0.72,
                },
            },
        )
        db.add(new_rep)
        db.flush()
        new_node = SceneNodeModel(
            scene_id=scene.id,
            parent_id=src_node.parent_id,
            name=f"Gaussian Splat ({stats['splatCount']:,} splats)",
            node_type="gaussian_splat",
            transform=default_transform,
            visible=True,
            locked=False,
            representation_id=new_rep.id,
            bounds=new_rep.bounds,
            sort_order=src_node.sort_order + 1,
            metadata_json={"evidenceType": "ai_estimated", "confidence": 0.72, "format": "ply"},
        )
    else:
        # triangle_mesh -> GLB
        pcd = _load_pcd(raw_ply)
        if len(pcd.points) < 30:
            raise AppError(
                f"Point cloud has only {len(pcd.points)} points; insufficient density to reconstruct a reliable triangle mesh.",
                code="INSUFFICIENT_POINTS_FOR_MESH",
                status_code=400,
            )
        if not pcd.has_normals():
            aabb = pcd.get_axis_aligned_bounding_box()
            diag = max(0.05, float(np.linalg.norm(aabb.get_extent())))
            pcd.estimate_normals(
                search_param=o3d.geometry.KDTreeSearchParamHybrid(radius=diag * 0.1, max_nn=24)
            )
            try:
                pcd.orient_normals_consistent_tangent_plane(min(12, len(pcd.points) - 1))
            except Exception:
                pass
        if payload.mesh_method == "ball_pivoting":
            dists = np.asarray(pcd.compute_nearest_neighbor_distance())
            avg = float(np.mean(dists)) if len(dists) > 0 else 0.05
            mesh = o3d.geometry.TriangleMesh.create_from_point_cloud_ball_pivoting(
                pcd, o3d.utility.DoubleVector([avg * 1.6, avg * 3.2])
            )
        else:
            mesh, densities = o3d.geometry.TriangleMesh.create_from_point_cloud_poisson(pcd, depth=7)
            dens_arr = np.asarray(densities)
            if len(dens_arr) > 0:
                mesh.remove_vertices_by_mask(dens_arr < float(np.quantile(dens_arr, 0.12)))
        if len(mesh.triangles) == 0:
            raise AppError(
                "Surface reconstruction produced 0 triangles from current geometry.",
                code="EMPTY_MESH",
                status_code=400,
            )
        import tempfile
        from pathlib import Path

        with tempfile.NamedTemporaryFile(suffix=".ply") as tmp:
            o3d.io.write_triangle_mesh(tmp.name, mesh)
            raw_mesh_ply = Path(tmp.name).read_bytes()

        src_pts = np.asarray(pcd.points, dtype=np.float64)
        src_cols = np.asarray(pcd.colors, dtype=np.float64) if pcd.has_colors() else None
        glb_bytes, glb_stats = clean_and_export_mesh_to_glb(
            raw_mesh_ply,
            simplify_target_triangles=payload.simplify_target_triangles or 25000,
            generate_textures=payload.generate_textures,
            texture_resolution=payload.texture_resolution,
            source_points=src_pts,
            source_colors=src_cols,
            node_name="Surface Mesh GLB",
        )
        storage_key = f"projects/{project.id}/representations/{asset_id}.glb"
        storage.put_bytes(storage_key, glb_bytes, content_type="model/gltf-binary")
        asset = AssetModel(
            project_id=project.id,
            kind="mesh_glb",
            filename=f"surface_mesh_{str(asset_id)[:8]}.glb",
            content_type="model/gltf-binary",
            byte_size=len(glb_bytes),
            checksum_sha256=hashlib.sha256(glb_bytes).hexdigest(),
            storage_backend=storage.backend_name,
            storage_key=storage_key,
            processing_status="ready",
            metadata_json={"representationKind": "triangle_mesh", "generated": True, "inferredSurface": True},
        )
        db.add(asset)
        db.flush()
        new_rep = RepresentationModel(
            project_id=project.id,
            scene_id=scene.id,
            source_run_id=src_rep.source_run_id,
            asset_id=asset.id,
            kind="triangle_mesh",
            format="glb",
            coordinate_convention=DEFAULT_COORDINATE_CONVENTION.model_dump(mode="json", by_alias=True),
            bounds=glb_stats.get("bounds") or src_node.bounds,
            element_count=int(glb_stats["triangleCount"]),
            is_primary=False,
            metadata_json={
                **glb_stats,
                "inferredSurface": True,
                "provenance": {
                    "evidenceType": "ai_estimated",
                    "sourceEngine": f"open3d_{payload.mesh_method}",
                    "confidence": 0.72,
                },
            },
        )
        db.add(new_rep)
        db.flush()
        new_node = SceneNodeModel(
            scene_id=scene.id,
            parent_id=src_node.parent_id,
            name=f"Surface Mesh GLB ({glb_stats['triangleCount']:,} tris)",
            node_type="mesh",
            transform=default_transform,
            visible=True,
            locked=False,
            representation_id=new_rep.id,
            bounds=new_rep.bounds,
            sort_order=src_node.sort_order + 1,
            metadata_json={"evidenceType": "ai_estimated", "confidence": 0.72, "format": "glb"},
        )

    db.add(new_node)
    db.flush()
    new_rep.node_id = new_node.id
    db.add(new_rep)

    snap = _snapshot_node(new_node)
    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="node.create",
        target=OperationTarget(sceneId=scene.id, nodeId=new_node.id, representationId=new_rep.id),
        payload={"createdNodeSnapshot": snap},
        inverse_payload={"deleteCreatedNodeId": str(new_node.id)},
        result_geom_ref=GeometryReference(
            representationId=new_rep.id,
            assetId=asset.id,
            storageKey=storage_key,
            elementCount=new_rep.element_count,
        ).model_dump(mode="json", by_alias=True),
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)


MAX_REPRESENTATION_UPLOAD_BYTES = 100 * 1024 * 1024


@router.post(
    "/import",
    response_model=SceneGraphResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Import a Gaussian Splat (.ply/.splat), Triangle Mesh (.glb/.ply), or Point Cloud representation",
)
async def import_representation(
    project_id: UUID,
    file: UploadFile = File(...),
    kind: Literal["gaussian_splat", "triangle_mesh", "point_cloud"] = Form("gaussian_splat"),
    name: str | None = Form(None),
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    raw_bytes = await file.read(MAX_REPRESENTATION_UPLOAD_BYTES + 1)
    if not raw_bytes or len(raw_bytes) > MAX_REPRESENTATION_UPLOAD_BYTES:
        raise AppError(
            "Invalid or oversized representation upload (max 100 MB).",
            code="INVALID_REPRESENTATION_UPLOAD_SIZE",
            status_code=422,
        )
    raw_name = Path(file.filename or "imported_rep.ply").name
    filename = re.sub(r"[^A-Za-z0-9._-]", "_", raw_name)[:120] or "imported_rep.ply"
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "ply"

    meta: dict[str, Any] = {}
    element_count = 0
    bounds = None

    if kind == "gaussian_splat":
        info = inspect_gaussian_splat_file(raw_bytes, filename)
        element_count = int(info["elementCount"])
        bounds = info["bounds"]
        meta = {**info, "imported": True}
        fmt = info["format"]
        asset_kind = "gaussian_splat"
        node_type = "gaussian_splat"
        ctype = "application/octet-stream"
    elif kind == "triangle_mesh":
        if ext == "glb":
            if raw_bytes[:4] != b"glTF":
                raise AppError("Invalid binary GLB header.", code="INVALID_GLB", status_code=400)
            fmt = "glb"
            ctype = "model/gltf-binary"
            asset_kind = "mesh_glb"
        else:
            fmt = "ply"
            ctype = "application/octet-stream"
            asset_kind = "mesh"
        node_type = "mesh"
        meta = {"imported": True}
    else:
        pcd = _load_pcd(raw_bytes)
        element_count = len(pcd.points)
        bounds = _bounds_from_geometry(pcd)
        fmt = "ply"
        ctype = "application/octet-stream"
        asset_kind = "point_cloud_ply"
        node_type = "point_cloud"
        meta = {"imported": True}

    storage = get_storage_adapter()
    asset_id = uuid.uuid4()
    storage_key = f"projects/{project.id}/imported/{asset_id}_{filename}"
    storage.put_bytes(storage_key, raw_bytes, content_type=ctype)

    scene = _get_active_scene(db, project)
    asset = AssetModel(
        project_id=project.id,
        kind=asset_kind,
        filename=filename,
        content_type=ctype,
        byte_size=len(raw_bytes),
        checksum_sha256=hashlib.sha256(raw_bytes).hexdigest(),
        storage_backend=storage.backend_name,
        storage_key=storage_key,
        processing_status="ready",
        metadata_json={"importedRepresentation": True},
    )
    db.add(asset)
    db.flush()

    rep = RepresentationModel(
        project_id=project.id,
        scene_id=scene.id,
        asset_id=asset.id,
        kind=kind,
        format=fmt,
        coordinate_convention=DEFAULT_COORDINATE_CONVENTION.model_dump(mode="json", by_alias=True),
        bounds=bounds,
        element_count=element_count or None,
        is_primary=False,
        metadata_json={
            **meta,
            "provenance": {
                "evidenceType": "ai_estimated" if kind == "gaussian_splat" else "directly_observed",
                "sourceEngine": "external_import",
                "confidence": None,
            },
        },
    )
    db.add(rep)
    db.flush()

    node = SceneNodeModel(
        scene_id=scene.id,
        parent_id=None,
        name=name or filename,
        node_type=node_type,
        transform=Transform3D().model_dump(mode="json"),
        visible=True,
        locked=False,
        representation_id=rep.id,
        bounds=bounds,
        sort_order=10,
        metadata_json={
            "format": fmt,
            "imported": True,
            "evidenceType": "ai_estimated" if kind == "gaussian_splat" else "directly_observed",
        },
    )
    db.add(node)
    db.flush()
    rep.node_id = node.id
    db.add(rep)

    snap = _snapshot_node(node)
    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="node.create",
        target=OperationTarget(sceneId=scene.id, nodeId=node.id, representationId=rep.id),
        payload={"createdNodeSnapshot": snap},
        inverse_payload={"deleteCreatedNodeId": str(node.id)},
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)


@router.post(
    "/segment",
    response_model=SegmentSceneResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Segment image masks & reconstructed 3D geometry into a semantic object hierarchy",
)
def run_object_segmentation(
    project_id: UUID,
    payload: SegmentSceneRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SegmentSceneResponse:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    settings = get_settings()
    storage = get_storage_adapter()
    scene = _get_active_scene(db, project)

    # Optional 2D image mask preview via SAM 2 or geometric-chromatic region mask
    image_mask_preview: dict[str, Any] | None = None
    if payload.asset_id is not None:
        img_asset = db.scalar(
            select(AssetModel).where(
                AssetModel.id == payload.asset_id,
                AssetModel.project_id == project.id,
                AssetModel.deleted_at.is_(None),
            )
        )
        if img_asset is None:
            raise AppError("Source image asset not found.", code="ASSET_NOT_FOUND", status_code=404)
        img_bytes = storage.get_bytes(img_asset.storage_key)
        image_mask_preview = segment_image_with_prompt(
            img_bytes,
            prompt_box=payload.prompt_box,
            prompt_point=payload.prompt_point,
            sam2_endpoint=settings.SAM2_ENDPOINT,
        )

    # Find target mesh (if extractComponents requested or node is a mesh) or point cloud node
    target_node: SceneNodeModel | None = None
    if payload.node_id is not None:
        target_node = db.scalar(
            select(SceneNodeModel).where(
                SceneNodeModel.id == payload.node_id,
                SceneNodeModel.scene_id == scene.id,
            )
        )
    elif payload.extract_components:
        target_node = db.scalar(
            select(SceneNodeModel)
            .where(
                SceneNodeModel.scene_id == scene.id,
                SceneNodeModel.node_type == "mesh",
            )
            .order_by(asc(SceneNodeModel.sort_order))
        )
    if target_node is None:
        target_node = db.scalar(
            select(SceneNodeModel)
            .where(
                SceneNodeModel.scene_id == scene.id,
                SceneNodeModel.node_type == "point_cloud",
            )
            .order_by(asc(SceneNodeModel.sort_order))
        )
    if target_node is None:
        raise AppError("No point-cloud or mesh node found to segment.", code="SCENE_NODE_NOT_FOUND", status_code=404)

    # Branch A: Semantic architectural component extraction on a textured GLB/PLY mesh
    if target_node.node_type == "mesh":
        from app.services.architectural_components import (
            extract_architectural_components_from_mesh,
            glb_bytes_to_o3d_mesh,
        )

        src_rep, src_asset, raw_mesh_bytes = _load_node_ply_bytes(db, project.id, target_node)
        if src_rep.format.lower() == "glb":
            o3d_mesh = glb_bytes_to_o3d_mesh(raw_mesh_bytes)
        else:
            import tempfile
            from pathlib import Path

            with tempfile.NamedTemporaryFile(suffix=".ply") as tmp:
                tmp.write(raw_mesh_bytes)
                tmp.flush()
                o3d_mesh = o3d.io.read_triangle_mesh(tmp.name)

        components = extract_architectural_components_from_mesh(
            o3d_mesh,
            texture_resolution=payload.texture_resolution,
        )
        group_node = SceneNodeModel(
            scene_id=scene.id,
            parent_id=target_node.parent_id,
            name="Architectural Components",
            node_type="group",
            transform=target_node.transform or Transform3D().model_dump(mode="json"),
            visible=True,
            locked=False,
            bounds=target_node.bounds,
            sort_order=target_node.sort_order + 1,
            metadata_json={
                "evidenceType": "ai_estimated",
                "segmentationSourceNodeId": str(target_node.id),
                "componentGroup": True,
            },
        )
        db.add(group_node)
        db.flush()

        for idx, comp in enumerate(components):
            _, comp_rep = _persist_new_glb_representation(
                db=db,
                project=project,
                scene=scene,
                source_rep=src_rep,
                glb_bytes=comp["glbBytes"],
                bounds=comp["localBounds"],
                triangle_count=comp["triangleCount"],
                label=f"comp_{comp['componentType']}_{idx + 1}",
                op_tag="architectural_component",
            )
            param_spec = dict(comp["parametric"])
            param_spec["linkedRepresentationId"] = str(comp_rep.id)
            comp_node = SceneNodeModel(
                scene_id=scene.id,
                parent_id=group_node.id,
                name=comp["label"],
                node_type="mesh",
                transform=comp["transform"],
                visible=True,
                locked=False,
                representation_id=comp_rep.id,
                bounds=comp["bounds"],
                sort_order=idx,
                metadata_json={
                    "predictedCategory": comp["componentType"],
                    "componentType": comp["componentType"],
                    "material": param_spec["material"],
                    "parametricComponent": param_spec,
                    "confidence": comp["confidence"],
                    "evidenceType": "reconstructed_geometry",
                    "sourceEvidence": "reconstructed_geometry",
                    "manuallyCorrected": False,
                    "format": "glb",
                    "textureStats": comp["textureStats"],
                },
            )
            db.add(comp_node)
            db.flush()
            comp_rep.node_id = comp_node.id
            db.add(comp_rep)

        _record_operation(
            db=db,
            project=project,
            scene=scene,
            user_id=auth.user.id,
            op_type="node.group.create",
            target=OperationTarget(sceneId=scene.id, nodeId=group_node.id),
            payload={"createdNodeSnapshot": _snapshot_node(group_node)},
            inverse_payload={"deleteCreatedNodeId": str(group_node.id)},
        )
        db.commit()
        return SegmentSceneResponse(
            sceneGraph=_build_scene_graph_response(db, project, scene),
            imageMaskPreview=image_mask_preview,
            createdSegments=len(components),
            taxonomyChoices=DOMAIN_TAXONOMY.get(project.category, DOMAIN_TAXONOMY["general"]),
        )

    src_rep, _, raw_ply = _load_node_ply_bytes(db, project.id, target_node)

    # Gather camera poses if present in scene
    cam_node = db.scalar(
        select(SceneNodeModel).where(
            SceneNodeModel.scene_id == scene.id,
            SceneNodeModel.node_type == "camera",
        )
    )
    cam_poses = (cam_node.metadata_json or {}).get("cameraPoses") if cam_node else None

    segments = segment_point_cloud_to_hierarchy(
        raw_ply,
        project_category=project.category,
        camera_poses=cam_poses,
    )

    group_node = SceneNodeModel(
        scene_id=scene.id,
        parent_id=target_node.parent_id,
        name=f"Segmented Objects ({project.category})",
        node_type="group",
        transform=target_node.transform or Transform3D().model_dump(mode="json"),
        visible=True,
        locked=False,
        bounds=target_node.bounds,
        sort_order=target_node.sort_order + 1,
        metadata_json={
            "evidenceType": "ai_estimated",
            "segmentationSourceNodeId": str(target_node.id),
        },
    )
    db.add(group_node)
    db.flush()

    created_snapshots: list[dict[str, Any]] = [_snapshot_node(group_node)]
    created_ids: list[str] = [str(group_node.id)]

    for seg in segments:
        _, seg_rep = _persist_new_ply_representation(
            db=db,
            project=project,
            scene=scene,
            source_rep=src_rep,
            ply_bytes=seg["plyBytes"],
            bounds=seg["bounds"],
            element_count=seg["pointCount"],
            label=f"seg_{seg['segmentIndex']}",
            op_tag="semantic_segment",
        )
        seg_node = SceneNodeModel(
            scene_id=scene.id,
            parent_id=group_node.id,
            name=seg["name"],
            node_type="point_cloud",
            transform=Transform3D().model_dump(mode="json"),
            visible=True,
            locked=False,
            representation_id=seg_rep.id,
            bounds=seg["bounds"],
            sort_order=seg["segmentIndex"],
            metadata_json={
                "predictedCategory": seg["predictedCategory"],
                "confidence": seg["confidence"],
                "classificationReason": seg["classificationReason"],
                "evidenceType": seg["evidenceType"],
                "sourceImages": seg["sourceImages"],
                "manuallyCorrected": False,
                "format": "ply",
            },
        )
        db.add(seg_node)
        db.flush()
        seg_rep.node_id = seg_node.id
        db.add(seg_rep)
        created_snapshots.append(_snapshot_node(seg_node))
        created_ids.append(str(seg_node.id))

    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="node.group.create",
        target=OperationTarget(sceneId=scene.id, nodeId=group_node.id),
        payload={"createdNodeSnapshot": group_node_snap if False else created_snapshots[0]},
        inverse_payload={"deleteCreatedNodeId": str(group_node.id)},
    )
    db.commit()

    return SegmentSceneResponse(
        sceneGraph=_build_scene_graph_response(db, project, scene),
        imageMaskPreview=image_mask_preview,
        createdSegments=len(segments),
        taxonomyChoices=DOMAIN_TAXONOMY.get(project.category, DOMAIN_TAXONOMY["general"]),
    )


@router.patch(
    "/segments/{node_id}/correct",
    response_model=SceneGraphResponse,
    summary="Manually correct predicted semantic category or label on a segmented node",
)
def correct_segment_classification(
    project_id: UUID,
    node_id: UUID,
    payload: CorrectSegmentRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    node = db.scalar(
        select(SceneNodeModel).where(
            SceneNodeModel.id == node_id,
            SceneNodeModel.scene_id == scene.id,
        )
    )
    if node is None:
        raise AppError("Segment node not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)

    prev_name = node.name
    prev_meta = dict(node.metadata_json or {})
    new_meta = {
        **prev_meta,
        "predictedCategory": payload.predicted_category,
        "classification": payload.predicted_category,
        "confidence": 1.0,
        "evidenceType": "directly_observed",
        "manuallyCorrected": True,
    }
    if payload.note is not None:
        new_meta["correctionNote"] = payload.note

    new_name = payload.new_name or f"{payload.predicted_category} (Verified)"
    node.name = new_name
    node.metadata_json = new_meta
    db.add(node)

    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="node.rename",
        target=OperationTarget(sceneId=scene.id, nodeId=node.id, representationId=node.representation_id),
        payload={"name": new_name, "metadata": new_meta},
        inverse_payload={"name": prev_name, "metadata": prev_meta},
    )
    db.commit()
    return _build_scene_graph_response(db, project, scene)


@router.post(
    "/align",
    response_model=AlignRepresentationResponse,
    summary="Align a representation node to a reference node using ICP or explicit transform",
)
def align_representation_node(
    project_id: UUID,
    payload: AlignRepresentationRequest,
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> AlignRepresentationResponse:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    scene = _get_active_scene(db, project)
    src_node = db.scalar(
        select(SceneNodeModel).where(
            SceneNodeModel.id == payload.source_node_id,
            SceneNodeModel.scene_id == scene.id,
        )
    )
    tgt_node = db.scalar(
        select(SceneNodeModel).where(
            SceneNodeModel.id == payload.target_node_id,
            SceneNodeModel.scene_id == scene.id,
        )
    )
    if src_node is None or tgt_node is None:
        raise AppError("Source or target node not found.", code="SCENE_NODE_NOT_FOUND", status_code=404)
    if src_node.locked:
        raise AppError("Source node is locked; unlock before aligning.", code="NODE_LOCKED", status_code=409)

    if payload.mode == "explicit" and payload.transform is not None:
        new_xf = payload.transform.model_dump(mode="json")
        alignment_info = {
            "method": "explicit_transform",
            "confidence": 1.0,
            "fitness": 1.0,
            "inlierRmse": 0.0,
            "targetNodeId": str(tgt_node.id),
            "transform": new_xf,
        }
    else:
        _, _, src_ply = _load_node_ply_bytes(db, project.id, src_node)
        _, _, tgt_ply = _load_node_ply_bytes(db, project.id, tgt_node)
        alignment_info = align_clouds_icp(
            src_ply, tgt_ply, init_transform=src_node.transform
        )
        alignment_info["targetNodeId"] = str(tgt_node.id)
        new_xf = alignment_info["transform"]

    prev_xf = src_node.transform
    prev_meta = dict(src_node.metadata_json or {})
    new_meta = {**prev_meta, "alignment": alignment_info}

    _apply_node_patch(src_node, {"transform": new_xf})
    src_node.metadata_json = new_meta
    db.add(src_node)

    _record_operation(
        db=db,
        project=project,
        scene=scene,
        user_id=auth.user.id,
        op_type="node.transform",
        target=OperationTarget(sceneId=scene.id, nodeId=src_node.id, representationId=src_node.representation_id),
        payload={"transform": new_xf, "alignment": alignment_info},
        inverse_payload={"transform": prev_xf},
    )
    db.commit()
    return AlignRepresentationResponse(
        sceneGraph=_build_scene_graph_response(db, project, scene),
        alignment=alignment_info,
    )
