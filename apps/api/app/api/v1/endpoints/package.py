"""Portable .starkproj archive export and secure verified import."""
from __future__ import annotations

import copy
import hashlib
import io
import json
import uuid
import zipfile
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, File, Response, UploadFile, status
from sqlalchemy import asc, select
from sqlalchemy.orm import Session
from stark_operation_schema import OperationTarget

from app.api.deps import AuthenticatedContext, get_current_user, require_csrf
from app.api.v1.endpoints.projects import (
    _get_authorized_project,
    get_project_attribution_report,
)
from app.api.v1.endpoints.scenes import (
    _build_scene_graph_response,
    _get_active_scene,
    _record_operation,
    _snapshot_node,
)
from app.core.errors import AppError
from app.db.models import (
    AssetModel,
    ProjectVersionModel,
    RepresentationModel,
    SceneNodeModel,
    UserModel,
)
from app.db.session import get_db
from app.schemas.scene import SceneGraphResponse
from app.services.storage import get_storage_adapter

router = APIRouter(tags=["package"])

MAX_STARKPROJ_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_STARKPROJ_UNCOMPRESSED_BYTES = 150 * 1024 * 1024
MAX_STARKPROJ_ENTRIES = 500
MAX_STARKPROJ_JSON_BYTES = 25 * 1024 * 1024
MAX_STARKPROJ_REP_BLOB_BYTES = 50 * 1024 * 1024
ALLOWED_STARKPROJ_REP_FORMATS = {"glb", "gltf", "ply", "pcd", "obj", "stl", "json", "bin"}


def _validate_zip_member_path(name: str) -> None:
    if not name or name.startswith("/") or name.startswith("\\") or "\x00" in name:
        raise AppError(
            f"Unsafe path detected inside .starkproj archive: '{name}'.",
            code="UNSAFE_ARCHIVE_PATH",
            status_code=422,
        )
    normalized = name.replace("\\", "/")
    parts = [p for p in normalized.split("/") if p]
    if not parts or any(p in ("..", ".") for p in parts) or (len(parts[0]) >= 2 and parts[0][1] == ":"):
        raise AppError(
            f"Path traversal sequence detected inside .starkproj archive: '{name}'.",
            code="ARCHIVE_PATH_TRAVERSAL",
            status_code=422,
        )


def _read_zip_member_bounded(
    zf: zipfile.ZipFile,
    member_name: str,
    *,
    max_member_bytes: int,
    remaining_budget: int,
) -> tuple[bytes, int]:
    """Stream-read a ZIP entry enforcing strict byte limits regardless of forged ZIP headers."""
    limit = min(max_member_bytes, remaining_budget)
    chunks: list[bytes] = []
    total_read = 0
    with zf.open(member_name, "r") as stream:
        while True:
            chunk = stream.read(65536)
            if not chunk:
                break
            total_read += len(chunk)
            if total_read > limit:
                raise AppError(
                    "Archive uncompressed payload exceeds security limit (150 MB total / 50 MB entry).",
                    code="ARCHIVE_SIZE_LIMIT",
                    status_code=422,
                )
            chunks.append(chunk)
    return b"".join(chunks), remaining_budget - total_read


@router.get(
    "/projects/{project_id}/export/starkproj",
    summary="Export project manifest, active scene graph, materials, versions, and geometry into a portable .starkproj archive",
)
def export_starkproj_package(
    project_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    project, _ = _get_authorized_project(db=db, project_id=project_id, user_id=current_user.id)
    scene = _get_active_scene(db, project)
    nodes = list(
        db.scalars(
            select(SceneNodeModel)
            .where(SceneNodeModel.scene_id == scene.id)
            .order_by(asc(SceneNodeModel.sort_order), asc(SceneNodeModel.created_at))
        ).all()
    )
    reps = {
        r.id: r
        for r in db.scalars(
            select(RepresentationModel).where(RepresentationModel.scene_id == scene.id)
        ).all()
    }
    assets_by_id = {
        a.id: a
        for a in db.scalars(
            select(AssetModel).where(
                AssetModel.project_id == project.id,
                AssetModel.deleted_at.is_(None),
            )
        ).all()
    }
    versions = list(
        db.scalars(
            select(ProjectVersionModel)
            .where(ProjectVersionModel.project_id == project.id)
            .order_by(asc(ProjectVersionModel.version_number))
        ).all()
    )

    storage = get_storage_adapter()
    rep_exports: list[dict[str, Any]] = []
    asset_blobs: dict[str, bytes] = {}

    for rep in reps.values():
        asset_row = assets_by_id.get(rep.asset_id) if rep.asset_id else None
        key = asset_row.storage_key if asset_row else None
        archive_path: str | None = None
        if key:
            try:
                blob = storage.get_bytes(key)
                ext = (rep.format or "glb").lower().strip(".")
                archive_path = f"assets/{rep.id}.{ext}"
                asset_blobs[archive_path] = blob
            except FileNotFoundError:
                archive_path = None
        rep_exports.append(
            {
                "id": str(rep.id),
                "kind": rep.kind,
                "format": rep.format,
                "elementCount": rep.element_count,
                "bounds": rep.bounds,
                "metadata": rep.metadata_json or {},
                "archivePath": archive_path,
            }
        )

    manifest = {
        "packageFormat": "starkproj",
        "formatVersion": "1.0",
        "exportedAt": datetime.now(timezone.utc).isoformat(),
        "project": {
            "id": str(project.id),
            "name": project.name,
            "description": project.description,
            "category": project.category,
            "unitSystem": project.unit_system,
            "coordinateConvention": project.coordinate_convention or {},
        },
        "scene": {
            "id": str(scene.id),
            "name": scene.name,
            "nodeCount": len(nodes),
            "representationCount": len(rep_exports),
        },
        "versions": [
            {
                "id": str(v.id),
                "versionNumber": v.version_number,
                "label": v.label,
                "commitMessage": v.commit_message,
                "createdAt": v.created_at.isoformat(),
            }
            for v in versions
        ],
    }

    scene_payload = {
        "sceneId": str(scene.id),
        "sceneName": scene.name,
        "coordinateConvention": scene.coordinate_convention or {},
        "nodes": [_snapshot_node(n) for n in nodes],
        "representations": rep_exports,
    }

    attribution = get_project_attribution_report(
        project_id=project.id, current_user=current_user, db=db
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, indent=2))
        zf.writestr("scene.json", json.dumps(scene_payload, indent=2))
        zf.writestr("attribution_report.json", json.dumps(attribution, indent=2))
        for rel_path, raw in asset_blobs.items():
            zf.writestr(rel_path, raw)

    safe_name = (
        "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in project.name).strip("_")
        or "project"
    )
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}.starkproj"',
            "Cache-Control": "no-store",
        },
    )


@router.post(
    "/projects/{project_id}/import/starkproj",
    response_model=SceneGraphResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Import scene hierarchy and geometry assets from a portable .starkproj package into the active scene (undoable)",
)
async def import_starkproj_package(
    project_id: UUID,
    file: UploadFile = File(...),
    auth: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SceneGraphResponse:
    project, membership = _get_authorized_project(
        db=db, project_id=project_id, user_id=auth.user.id
    )
    if membership.role not in ("owner", "editor"):
        raise AppError("Permission denied.", code="FORBIDDEN", status_code=403)

    raw_bytes = await file.read(MAX_STARKPROJ_UPLOAD_BYTES + 1)
    if not raw_bytes or len(raw_bytes) > MAX_STARKPROJ_UPLOAD_BYTES:
        raise AppError(
            "Invalid or oversized .starkproj package (max 50 MB).",
            code="INVALID_PACKAGE_SIZE",
            status_code=422,
        )

    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_bytes))
    except zipfile.BadZipFile as exc:
        raise AppError("File is not a valid .starkproj ZIP archive.", code="INVALID_STARKPROJ", status_code=422) from exc

    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_STARKPROJ_ENTRIES:
            raise AppError("Archive exceeds maximum allowed entry count.", code="ARCHIVE_TOO_MANY_ENTRIES", status_code=422)

        total_uncompressed = 0
        for info in infos:
            _validate_zip_member_path(info.filename)
            # Reject UNIX symlinks inside uploaded archives
            if ((info.external_attr >> 16) & 0o170000) == 0o120000:
                raise AppError(
                    f"Symbolic link detected inside .starkproj archive: '{info.filename}'.",
                    code="UNSAFE_ARCHIVE_SYMLINK",
                    status_code=422,
                )
            total_uncompressed += int(info.file_size or 0)
            if total_uncompressed > MAX_STARKPROJ_UNCOMPRESSED_BYTES:
                raise AppError(
                    "Archive uncompressed payload exceeds security limit (150 MB).",
                    code="ARCHIVE_SIZE_LIMIT",
                    status_code=422,
                )

        names = set(zf.namelist())
        if "manifest.json" not in names or "scene.json" not in names:
            raise AppError(
                "Invalid .starkproj package: missing manifest.json or scene.json.",
                code="INVALID_STARKPROJ_STRUCTURE",
                status_code=422,
            )

        remaining_budget = MAX_STARKPROJ_UNCOMPRESSED_BYTES
        manifest_bytes, remaining_budget = _read_zip_member_bounded(
            zf,
            "manifest.json",
            max_member_bytes=MAX_STARKPROJ_JSON_BYTES,
            remaining_budget=remaining_budget,
        )
        try:
            manifest = json.loads(manifest_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AppError("Corrupt manifest.json inside .starkproj package.", code="INVALID_STARKPROJ_MANIFEST", status_code=422) from exc
        if not isinstance(manifest, dict) or manifest.get("packageFormat") != "starkproj":
            raise AppError("Unsupported archive packageFormat.", code="INVALID_STARKPROJ_MANIFEST", status_code=422)

        scene_bytes, remaining_budget = _read_zip_member_bounded(
            zf,
            "scene.json",
            max_member_bytes=MAX_STARKPROJ_JSON_BYTES,
            remaining_budget=remaining_budget,
        )
        try:
            scene_payload = json.loads(scene_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AppError("Corrupt scene.json inside .starkproj package.", code="INVALID_STARKPROJ_SCENE", status_code=422) from exc
        if not isinstance(scene_payload, dict):
            raise AppError("Invalid scene.json structure inside .starkproj package.", code="INVALID_STARKPROJ_SCENE", status_code=422)
        incoming_nodes: list[dict[str, Any]] = list(scene_payload.get("nodes") or [])
        incoming_reps: list[dict[str, Any]] = list(scene_payload.get("representations") or [])

        scene = _get_active_scene(db, project)
        storage = get_storage_adapter()

        # Import referenced representations safely into storage + DB
        rep_id_map: dict[str, UUID] = {}
        for rep_spec in incoming_reps:
            old_rep_id = str(rep_spec.get("id") or "")
            arch_path = rep_spec.get("archivePath")
            if not old_rep_id or not arch_path or arch_path not in names:
                continue
            _validate_zip_member_path(arch_path)
            ext = str(rep_spec.get("format") or "glb").strip().lower()
            if ext not in ALLOWED_STARKPROJ_REP_FORMATS:
                raise AppError(
                    f"Unsupported representation format '{ext}' inside .starkproj package.",
                    code="INVALID_REPRESENTATION_FORMAT",
                    status_code=422,
                )
            blob, remaining_budget = _read_zip_member_bounded(
                zf,
                arch_path,
                max_member_bytes=MAX_STARKPROJ_REP_BLOB_BYTES,
                remaining_budget=remaining_budget,
            )
            sha = hashlib.sha256(blob).hexdigest()
            new_asset_id = uuid.uuid4()
            storage_key = f"projects/{project.id}/packages/{new_asset_id}.{ext}"
            storage.put_bytes(storage_key, blob)

            asset_row = AssetModel(
                id=new_asset_id,
                project_id=project.id,
                kind="mesh" if ext == "glb" else "point_cloud",
                filename=f"imported_{new_asset_id.hex[:8]}.{ext}",
                content_type="model/gltf-binary" if ext == "glb" else "application/octet-stream",
                byte_size=len(blob),
                checksum_sha256=sha,
                storage_backend="local",
                storage_key=storage_key,
                processing_status="ready",
                metadata_json={"importedFromStarkproj": True},
            )
            db.add(asset_row)
            db.flush()

            new_rep = RepresentationModel(
                project_id=project.id,
                scene_id=scene.id,
                asset_id=asset_row.id,
                kind=str(rep_spec.get("kind") or ("mesh" if ext == "glb" else "point_cloud")),
                format=ext,
                coordinate_convention=copy.deepcopy(project.coordinate_convention or {}),
                is_primary=False,
                element_count=int(rep_spec.get("elementCount") or 0),
                bounds=rep_spec.get("bounds"),
                metadata_json=copy.deepcopy(rep_spec.get("metadata") or {}),
            )
            db.add(new_rep)
            db.flush()
            rep_id_map[old_rep_id] = new_rep.id

        # Create remapped SceneNodeModel entries preserving hierarchy
        node_id_map: dict[str, UUID] = {
            str(n["id"]): uuid.uuid4() for n in incoming_nodes if n.get("id")
        }
        created_snapshots: list[dict[str, Any]] = []
        created_ids: list[str] = []

        node_rows_by_id: dict[UUID, SceneNodeModel] = {}
        pending_parents: list[tuple[UUID, UUID]] = []
        pending_rep_links: list[tuple[UUID, UUID]] = []

        for idx, n in enumerate(incoming_nodes):
            old_id = str(n.get("id") or "")
            new_id = node_id_map.get(old_id) or uuid.uuid4()
            old_parent = n.get("parentId")
            new_parent = node_id_map.get(str(old_parent)) if old_parent else None
            old_rep = n.get("representationId")
            new_rep_id = rep_id_map.get(str(old_rep)) if old_rep else None

            raw_def = n.get("assetDefinitionId")
            try:
                def_uuid = UUID(str(raw_def)) if raw_def else None
            except ValueError:
                def_uuid = None

            node_row = SceneNodeModel(
                id=new_id,
                scene_id=scene.id,
                parent_id=None,
                name=str(n.get("name") or f"Imported Object {idx + 1}"),
                node_type=str(n.get("nodeType") or "mesh"),
                transform=copy.deepcopy(n.get("transform") or {}),
                visible=bool(n.get("visible", True)),
                locked=bool(n.get("locked", False)),
                representation_id=new_rep_id,
                asset_definition_id=def_uuid,
                asset_version=n.get("assetVersion"),
                geometry_type=n.get("geometryType"),
                parametric_config=copy.deepcopy(n.get("parametricConfig")),
                material_overrides=copy.deepcopy(n.get("materialOverrides")),
                instance_properties=copy.deepcopy(n.get("instanceProperties")),
                bounds=copy.deepcopy(n.get("bounds")),
                sort_order=int(n.get("sortOrder") or idx),
                metadata_json={
                    **copy.deepcopy(n.get("metadata") or {}),
                    "importedFromStarkproj": True,
                },
            )
            db.add(node_row)
            node_rows_by_id[new_id] = node_row
            if new_parent and new_parent != new_id:
                pending_parents.append((new_id, new_parent))
            if new_rep_id:
                pending_rep_links.append((new_rep_id, new_id))

        db.flush()
        for child_id, parent_id in pending_parents:
            child_row = node_rows_by_id.get(child_id)
            if child_row is not None and parent_id in node_rows_by_id:
                child_row.parent_id = parent_id
                db.add(child_row)
        for link_rep_id, link_node_id in pending_rep_links:
            rep_obj = db.scalar(
                select(RepresentationModel).where(RepresentationModel.id == link_rep_id)
            )
            if rep_obj is not None:
                rep_obj.node_id = link_node_id
                db.add(rep_obj)
        db.flush()

        for node_row in node_rows_by_id.values():
            created_snapshots.append(_snapshot_node(node_row))
            created_ids.append(str(node_row.id))

        if created_snapshots:
            _record_operation(
                db=db,
                project=project,
                scene=scene,
                user_id=auth.user.id,
                op_type="node.create",
                target=OperationTarget(sceneId=scene.id),
                payload={"createdNodeSnapshots": created_snapshots},
                inverse_payload={"deleteCreatedNodeIds": created_ids},
            )
        db.commit()

    return _build_scene_graph_response(db, project, scene)
