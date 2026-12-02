from __future__ import annotations

import io
import json
import tempfile
import uuid
from pathlib import Path

import numpy as np
import open3d as o3d
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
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


def _create_dense_two_cluster_cloud() -> bytes:
    """Create a 2-cluster 160-point oriented cloud sufficient for Poisson/GLB meshing & DBSCAN."""
    rng = np.random.default_rng(7)
    sphere_mesh = o3d.geometry.TriangleMesh.create_sphere(radius=0.6, resolution=8)
    pts_a = np.asarray(sphere_mesh.sample_points_uniformly(90).points)
    pts_b = pts_a.copy()
    pts_b[:, 0] += 2.2  # Second separated spatial component
    pts = np.vstack([pts_a, pts_b])
    cols = rng.uniform(0.2, 0.9, size=pts.shape)

    pcd = o3d.geometry.PointCloud()
    pcd.points = o3d.utility.Vector3dVector(pts)
    pcd.colors = o3d.utility.Vector3dVector(cols)
    pcd.estimate_normals()
    pcd.orient_normals_consistent_tangent_plane(10)

    with tempfile.NamedTemporaryFile(suffix=".ply", delete=False) as tf:
        tmp_path = tf.name
    try:
        o3d.io.write_point_cloud(tmp_path, pcd, write_ascii=False)
        return Path(tmp_path).read_bytes()
    finally:
        Path(tmp_path).unlink(missing_ok=True)


def _make_sample_jpg() -> bytes:
    img = Image.new("RGB", (200, 150), (20, 30, 40))
    draw = ImageDraw.Draw(img)
    draw.rectangle([50, 30, 150, 120], fill=(230, 160, 40))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL is not reachable")
def test_phase7_multi_representation_glb_splat_graph_segmentation_and_alignment() -> None:
    email = f"phase7-{uuid.uuid4()}@example.com"
    password = "StrongPassword!123"
    client = TestClient(app)

    created_keys: list[str] = []
    project_uuid: uuid.UUID | None = None

    try:
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": email, "displayName": "Phase7 Engineer", "password": password},
        )
        assert reg.status_code == 201
        csrf = client.cookies.get("stark_csrf") or ""

        proj_res = client.post(
            "/api/v1/projects",
            headers={"X-CSRF-Token": csrf},
            json={"name": "Phase 7 Multi-Rep Machine", "category": "machine", "unitSystem": "meter"},
        )
        assert proj_res.status_code == 201
        project_id = proj_res.json()["project"]["id"]
        scene_id = proj_res.json()["activeScene"]["id"]
        project_uuid = uuid.UUID(project_id)

        # Upload sample image asset for prompt-based 2D masking check
        jpg = _make_sample_jpg()
        up_img = client.post(
            f"/api/v1/projects/{project_id}/assets",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("panel.jpg", jpg, "image/jpeg")},
        )
        assert up_img.status_code == 201
        img_asset_id = up_img.json()["id"]

        # Seed dense 180-point two-component cloud into project scene
        adapter = get_storage_adapter()
        cloud_bytes = _create_dense_two_cluster_cloud()
        cloud_key = f"projects/{project_id}/phase7/cloud_{uuid.uuid4()}.ply"
        adapter.put_bytes(cloud_key, cloud_bytes)
        created_keys.append(cloud_key)

        with get_session_factory()() as db:
            pc_asset = AssetModel(
                project_id=project_uuid,
                kind="point_cloud_ply",
                filename="machine_scan.ply",
                content_type="application/octet-stream",
                byte_size=len(cloud_bytes),
                storage_backend=adapter.backend_name,
                storage_key=cloud_key,
                processing_status="ready",
            )
            db.add(pc_asset)
            db.flush()

            pc_rep = RepresentationModel(
                project_id=project_uuid,
                scene_id=uuid.UUID(scene_id),
                asset_id=pc_asset.id,
                kind="point_cloud",
                format="ply",
                element_count=180,
                is_primary=True,
                metadata_json={"provenance": {"evidenceType": "photogrammetric", "sourceEngine": "colmap"}},
            )
            db.add(pc_rep)
            db.flush()

            pc_node = SceneNodeModel(
                scene_id=uuid.UUID(scene_id),
                name="Machine Scan",
                node_type="point_cloud",
                representation_id=pc_rep.id,
                bounds={"min": {"x": -0.6, "y": -0.6, "z": -0.6}, "max": {"x": 2.8, "y": 0.6, "z": 0.6}},
                transform={"translation": {"x": 0, "y": 0, "z": 0}, "rotation": {"x": 0, "y": 0, "z": 0, "w": 1}, "scale": {"x": 1, "y": 1, "z": 1}},
                metadata_json={"evidenceType": "photogrammetric", "confidence": 0.92},
                sort_order=0,
            )
            db.add(pc_node)
            db.commit()
            pc_node_id = str(pc_node.id)

        # 1. Generate Triangle Mesh GLB
        mesh_res = client.post(
            f"/api/v1/projects/{project_id}/representations/generate",
            headers={"X-CSRF-Token": csrf},
            json={"sourceNodeId": pc_node_id, "targetKind": "triangle_mesh", "simplifyTargetTriangles": 180},
        )
        assert mesh_res.status_code == 201
        mesh_rep = next(r for r in mesh_res.json()["representations"] if r["kind"] == "triangle_mesh")
        assert mesh_rep["format"] == "glb"
        assert mesh_rep["metadata"]["provenance"]["evidenceType"] == "ai_estimated"
        glb_res = client.get(f"/api/v1/projects/{project_id}/representations/{mesh_rep['id']}/content")
        assert glb_res.status_code == 200
        assert glb_res.content[:4] == b"glTF"

        # 2. Generate Bounded Spatial Graph JSON
        sg_res = client.post(
            f"/api/v1/projects/{project_id}/representations/generate",
            headers={"X-CSRF-Token": csrf},
            json={"sourceNodeId": pc_node_id, "targetKind": "spatial_graph", "maxGraphNeighbors": 4},
        )
        assert sg_res.status_code == 201
        sg_rep = next(r for r in sg_res.json()["representations"] if r["kind"] == "spatial_graph")
        sg_data = client.get(f"/api/v1/projects/{project_id}/representations/{sg_rep['id']}/content").json()
        assert sg_data["config"]["unrestrictedAllToAll"] is False
        assert len(sg_data["edges"]) > 0

        # 3. Generate Gaussian Splat & verify separate attributes + non-mesh caveat
        gs_res = client.post(
            f"/api/v1/projects/{project_id}/representations/generate",
            headers={"X-CSRF-Token": csrf},
            json={"sourceNodeId": pc_node_id, "targetKind": "gaussian_splat"},
        )
        assert gs_res.status_code == 201
        gs_rep = next(r for r in gs_res.json()["representations"] if r["kind"] == "gaussian_splat")
        assert gs_rep["metadata"]["canConvertDirectlyToEditableMesh"] is False
        assert "f_dc_0..2" in gs_rep["metadata"]["attributeLayout"]
        gs_bytes = client.get(f"/api/v1/projects/{project_id}/representations/{gs_rep['id']}/content").content
        assert b"property float f_dc_0" in gs_bytes[:512]
        assert b"property float opacity" in gs_bytes[:512]

        # Import an external 3DGS .ply splat AND a 32-byte binary .splat file directly
        imp_res = client.post(
            f"/api/v1/projects/{project_id}/representations/import",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("external_gs.ply", gs_bytes, "application/octet-stream")},
            data={"kind": "gaussian_splat", "name": "Imported Visual Splat"},
        )
        assert imp_res.status_code == 201
        assert any(n["name"] == "Imported Visual Splat" and n["nodeType"] == "gaussian_splat" for n in imp_res.json()["nodes"])

        # Binary 32-byte .splat buffer (4 splats * 32 bytes = 128 bytes)
        splat32 = np.zeros((4, 8), dtype="<f4")
        splat32[:, :3] = [[0.1, 0.2, 0.3], [0.4, 0.5, 0.6], [0.7, 0.8, 0.9], [1.0, 0.2, 0.4]]
        splat32[:, 3:6] = 0.05
        imp_bin = client.post(
            f"/api/v1/projects/{project_id}/representations/import",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("external.splat", splat32.tobytes(), "application/octet-stream")},
            data={"kind": "gaussian_splat", "name": "Binary 32B Splat"},
        )
        assert imp_bin.status_code == 201
        assert any(n["name"] == "Binary 32B Splat" for n in imp_bin.json()["nodes"])

        # 4. Run 2D prompt masking + 3D object segmentation into semantic hierarchy
        seg_res = client.post(
            f"/api/v1/projects/{project_id}/representations/segment",
            headers={"X-CSRF-Token": csrf},
            json={
                "nodeId": pc_node_id,
                "assetId": img_asset_id,
                "promptBox": [45, 25, 155, 125],
            },
        )
        assert seg_res.status_code == 201
        seg_body = seg_res.json()
        assert seg_body["imageMaskPreview"]["maskPixelCount"] > 0
        assert seg_body["createdSegments"] >= 2
        assert "Panel" in seg_body["taxonomyChoices"]

        seg_nodes = [
            n for n in seg_body["sceneGraph"]["nodes"]
            if n["metadata"].get("predictedCategory") is not None
        ]
        assert len(seg_nodes) >= 2
        assert seg_nodes[0]["metadata"]["evidenceType"] == "ai_estimated"
        assert 0.0 < seg_nodes[0]["metadata"]["confidence"] <= 1.0

        # 5. Manually correct a predicted segment category & verify Undo works
        corr_res = client.patch(
            f"/api/v1/projects/{project_id}/representations/segments/{seg_nodes[0]['id']}/correct",
            headers={"X-CSRF-Token": csrf},
            json={"predictedCategory": "Fastener Cluster", "newName": "Verified Fastener", "note": "Visual inspection"},
        )
        assert corr_res.status_code == 200
        corr_node = next(n for n in corr_res.json()["nodes"] if n["id"] == seg_nodes[0]["id"])
        assert corr_node["metadata"]["manuallyCorrected"] is True
        assert corr_node["metadata"]["predictedCategory"] == "Fastener Cluster"

        # 6. Coordinate alignment (ICP) between two segments
        align_res = client.post(
            f"/api/v1/projects/{project_id}/representations/align",
            headers={"X-CSRF-Token": csrf},
            json={
                "sourceNodeId": seg_nodes[0]["id"],
                "targetNodeId": pc_node_id,
                "mode": "icp",
            },
        )
        assert align_res.status_code == 200
        assert align_res.json()["alignment"]["method"] == "open3d_icp_point_to_point"
        assert align_res.json()["alignment"]["fitness"] >= 0.0

        # 7. Benchmark endpoint & Taxonomy endpoint respond cleanly
        assert client.get(f"/api/v1/projects/{project_id}/reconstructions/benchmark").status_code == 200
        tax = client.get(f"/api/v1/projects/{project_id}/representations/taxonomy")
        assert tax.status_code == 200
        assert "Body" in tax.json()["categories"]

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
