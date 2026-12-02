from __future__ import annotations

import hashlib
import tempfile
import uuid
from pathlib import Path

import numpy as np
import open3d as o3d
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.db.models import (
    AssetModel,
    RepresentationModel,
    SceneModel,
    SceneNodeModel,
    UserModel,
)
from app.db.session import check_database_health, get_session_factory
from app.main import app
from app.services.storage import get_storage_adapter


def _db_available() -> bool:
    ok, _, _ = check_database_health()
    return ok


def _create_ply_cloud_bytes(num_points: int = 40) -> bytes:
    pts = np.zeros((num_points, 3), dtype=np.float64)
    for i in range(num_points):
        pts[i] = [i * 0.1, (i % 5) * 0.15, (i // 5) * 0.12]
    cols = np.full((num_points, 3), [0.2, 0.7, 0.95], dtype=np.float64)
    pcd = o3d.geometry.PointCloud()
    pcd.points = o3d.utility.Vector3dVector(pts)
    pcd.colors = o3d.utility.Vector3dVector(cols)
    pcd.estimate_normals()
    with tempfile.NamedTemporaryFile(suffix=".ply", delete=False) as tf:
        tmp_path = tf.name
    try:
        o3d.io.write_point_cloud(tmp_path, pcd, write_ascii=False)
        return Path(tmp_path).read_bytes()
    finally:
        Path(tmp_path).unlink(missing_ok=True)


def _create_ply_box_mesh_bytes() -> bytes:
    mesh = o3d.geometry.TriangleMesh.create_box(width=2.0, height=2.0, depth=2.0)
    mesh.compute_vertex_normals()
    with tempfile.NamedTemporaryFile(suffix=".ply", delete=False) as tf:
        tmp_path = tf.name
    try:
        o3d.io.write_triangle_mesh(tmp_path, mesh, write_ascii=False)
        return Path(tmp_path).read_bytes()
    finally:
        Path(tmp_path).unlink(missing_ok=True)


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL is not reachable")
def test_phase5_manual_geometry_editing_hierarchy_measurements_and_undo_redo() -> None:
    email = f"phase5-{uuid.uuid4()}@example.com"
    password = "StrongPassword!123"
    client = TestClient(app)

    created_keys: list[str] = []
    project_uuid: uuid.UUID | None = None

    try:
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": email, "displayName": "Phase5 Engineer", "password": password},
        )
        assert reg.status_code == 201
        csrf = client.cookies.get("stark_csrf") or ""

        proj_res = client.post(
            "/api/v1/projects",
            headers={"X-CSRF-Token": csrf},
            json={"name": "Phase 5 Unit Rig", "category": "machine", "unitSystem": "meter"},
        )
        assert proj_res.status_code == 201
        project_id = proj_res.json()["project"]["id"]
        scene_id = proj_res.json()["activeScene"]["id"]
        project_uuid = uuid.UUID(project_id)

        # Seed a real Open3D point cloud and box mesh into storage + DB
        adapter = get_storage_adapter()
        cloud_bytes = _create_ply_cloud_bytes(40)
        mesh_bytes = _create_ply_box_mesh_bytes()
        orig_sha = hashlib.sha256(cloud_bytes).hexdigest()

        cloud_key = f"projects/{project_id}/test/cloud_{uuid.uuid4()}.ply"
        mesh_key = f"projects/{project_id}/test/mesh_{uuid.uuid4()}.ply"
        adapter.put_bytes(cloud_key, cloud_bytes)
        adapter.put_bytes(mesh_key, mesh_bytes)
        created_keys.extend([cloud_key, mesh_key])

        with get_session_factory()() as db:
            pc_asset = AssetModel(
                project_id=project_uuid,
                kind="point_cloud",
                filename="test_cloud.ply",
                content_type="application/octet-stream",
                byte_size=len(cloud_bytes),
                checksum_sha256=orig_sha,
                storage_backend=adapter.backend_name,
                storage_key=cloud_key,
                processing_status="ready",
            )
            mesh_asset = AssetModel(
                project_id=project_uuid,
                kind="mesh",
                filename="test_mesh.ply",
                content_type="application/octet-stream",
                byte_size=len(mesh_bytes),
                checksum_sha256=hashlib.sha256(mesh_bytes).hexdigest(),
                storage_backend=adapter.backend_name,
                storage_key=mesh_key,
                processing_status="ready",
            )
            db.add_all([pc_asset, mesh_asset])
            db.flush()

            pc_rep = RepresentationModel(
                project_id=project_uuid,
                scene_id=uuid.UUID(scene_id),
                asset_id=pc_asset.id,
                kind="point_cloud",
                format="ply",
                element_count=40,
                is_primary=True,
                metadata_json={"scaleStatus": "calibrated"},
            )
            mesh_rep = RepresentationModel(
                project_id=project_uuid,
                scene_id=uuid.UUID(scene_id),
                asset_id=mesh_asset.id,
                kind="triangle_mesh",
                format="ply",
                element_count=12,
                is_primary=True,
                metadata_json={"scaleStatus": "calibrated"},
            )
            db.add_all([pc_rep, mesh_rep])
            db.flush()

            pc_node = SceneNodeModel(
                scene_id=uuid.UUID(scene_id),
                name="Primary Cloud",
                node_type="point_cloud",
                representation_id=pc_rep.id,
                transform={"translation": {"x": 0, "y": 0, "z": 0}, "rotation": {"x": 0, "y": 0, "z": 0, "w": 1}, "scale": {"x": 1, "y": 1, "z": 1}},
                sort_order=0,
            )
            mesh_node = SceneNodeModel(
                scene_id=uuid.UUID(scene_id),
                name="Calibration Cube",
                node_type="mesh",
                representation_id=mesh_rep.id,
                transform={"translation": {"x": 0, "y": 0, "z": 0}, "rotation": {"x": 0, "y": 0, "z": 0, "w": 1}, "scale": {"x": 1, "y": 1, "z": 1}},
                sort_order=1,
            )
            db.add_all([pc_node, mesh_node])
            db.commit()
            pc_node_id = str(pc_node.id)
            orig_pc_rep_id = str(pc_rep.id)
            mesh_rep_id = str(mesh_rep.id)

        # 1. Mesh surface area measurement (2x2x2 cube -> area = 24.0)
        meas_res = client.get(
            f"/api/v1/projects/{project_id}/representations/{mesh_rep_id}/measurements"
        )
        assert meas_res.status_code == 200
        assert meas_res.json()["surfaceArea"] == pytest.approx(24.0, abs=1e-3)
        assert meas_res.json()["scaleStatus"] == "calibrated"

        # 2. Create group, annotation, and move/reorder node
        grp_res = client.post(
            f"/api/v1/projects/{project_id}/scene/groups",
            headers={"X-CSRF-Token": csrf},
            json={"name": "Assembly"},
        )
        assert grp_res.status_code == 201
        grp_id = [n for n in grp_res.json()["nodes"] if n["nodeType"] == "group"][0]["id"]

        ann_res = client.post(
            f"/api/v1/projects/{project_id}/scene/annotations",
            headers={"X-CSRF-Token": csrf},
            json={
                "label": "Origin Pin",
                "note": "Face center",
                "position": {"x": 1.0, "y": 1.0, "z": 1.0},
                "parentId": grp_id,
                "scaleStatus": "calibrated",
            },
        )
        assert ann_res.status_code == 201
        assert len([n for n in ann_res.json()["nodes"] if n["nodeType"] == "annotation"]) == 1

        # 3. Non-destructive point hide / reveal
        hide_res = client.post(
            f"/api/v1/projects/{project_id}/scene/geometry/edit",
            headers={"X-CSRF-Token": csrf},
            json={"operation": "hide_points", "nodeId": pc_node_id, "indices": [0, 1, 2, 3]},
        )
        assert hide_res.status_code == 200
        pc_data = next(n for n in hide_res.json()["nodes"] if n["id"] == pc_node_id)
        assert pc_data["metadata"]["hiddenPointIndices"] == [0, 1, 2, 3]

        rev_res = client.post(
            f"/api/v1/projects/{project_id}/scene/geometry/edit",
            headers={"X-CSRF-Token": csrf},
            json={"operation": "reveal_points", "nodeId": pc_node_id},
        )
        assert rev_res.status_code == 200
        assert not next(n for n in rev_res.json()["nodes"] if n["id"] == pc_node_id)["metadata"].get("hiddenPointIndices")

        # 4. Delete selected points non-destructively (creates new representation + records geometry refs)
        del_res = client.post(
            f"/api/v1/projects/{project_id}/scene/geometry/edit",
            headers={"X-CSRF-Token": csrf},
            json={"operation": "delete_points", "nodeId": pc_node_id, "indices": [0, 1, 2, 3, 4]},
        )
        assert del_res.status_code == 200
        del_body = del_res.json()
        edited_rep_id = next(n for n in del_body["nodes"] if n["id"] == pc_node_id)["representationId"]
        assert edited_rep_id != orig_pc_rep_id
        assert next(r for r in del_body["representations"] if r["id"] == edited_rep_id)["elementCount"] == 35
        op = del_body["operations"][0]
        assert op["originalGeometryRef"]["representationId"] == orig_pc_rep_id
        assert op["resultGeometryRef"]["representationId"] == edited_rep_id

        # 5. Undo and Redo restore exact representation references
        undo_res = client.post(
            f"/api/v1/projects/{project_id}/scene/undo",
            headers={"X-CSRF-Token": csrf},
        )
        assert undo_res.status_code == 200
        assert next(n for n in undo_res.json()["nodes"] if n["id"] == pc_node_id)["representationId"] == orig_pc_rep_id

        redo_res = client.post(
            f"/api/v1/projects/{project_id}/scene/redo",
            headers={"X-CSRF-Token": csrf},
        )
        assert redo_res.status_code == 200
        assert next(n for n in redo_res.json()["nodes"] if n["id"] == pc_node_id)["representationId"] == edited_rep_id

        # 6. Original reconstruction content remains bit-for-bit untouched
        orig_content_res = client.get(
            f"/api/v1/projects/{project_id}/representations/{orig_pc_rep_id}/content"
        )
        assert orig_content_res.status_code == 200
        assert hashlib.sha256(orig_content_res.content).hexdigest() == orig_sha

    finally:
        adapter = get_storage_adapter()
        with get_session_factory()() as db:
            if project_uuid is not None:
                proj_keys = list(
                    db.scalars(
                        select(AssetModel.storage_key).where(AssetModel.project_id == project_uuid)
                    )
                )
                created_keys.extend(proj_keys)
                db.execute(delete(SceneNodeModel).where(SceneNodeModel.scene_id.in_(select(SceneModel.id).where(SceneModel.project_id == project_uuid))))
                db.execute(delete(RepresentationModel).where(RepresentationModel.project_id == project_uuid))
                db.execute(delete(AssetModel).where(AssetModel.project_id == project_uuid))
            u = db.scalar(select(UserModel).where(UserModel.email == email))
            if u is not None:
                db.delete(u)
            db.commit()
        for k in set(created_keys):
            adapter.delete(k)
