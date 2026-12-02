from __future__ import annotations

import tempfile
import uuid
from pathlib import Path

import numpy as np
import open3d as o3d
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.core.config import get_settings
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


def _make_cloud_ply(offset_x: float = 0.0, num_points: int = 40) -> bytes:
    pts = np.zeros((num_points, 3), dtype=np.float64)
    for i in range(num_points):
        pts[i] = [offset_x + (i % 5) * 0.12, (i // 5) * 0.1, (i % 3) * 0.15]
    # Add two outliers to verify real statistical denoising
    pts[-1] = [offset_x + 4.5, 4.5, 4.5]
    pts[-2] = [offset_x - 4.5, -4.5, -4.5]
    cols = np.full((num_points, 3), [0.3, 0.7, 0.9], dtype=np.float64)
    pcd = o3d.geometry.PointCloud()
    pcd.points = o3d.utility.Vector3dVector(pts)
    pcd.colors = o3d.utility.Vector3dVector(cols)
    with tempfile.NamedTemporaryFile(suffix=".ply", delete=False) as tf:
        tmp_path = tf.name
    try:
        o3d.io.write_point_cloud(tmp_path, pcd, write_ascii=False)
        return Path(tmp_path).read_bytes()
    finally:
        Path(tmp_path).unlink(missing_ok=True)


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL is not reachable")
def test_phase6_ai_scene_understanding_proposals_validation_execution_and_undo(monkeypatch) -> None:
    email = f"phase6-{uuid.uuid4()}@example.com"
    password = "StrongPassword!123"
    monkeypatch.setenv("AI_PROVIDER", "rule_based")
    get_settings.cache_clear()
    client = TestClient(app)

    created_keys: list[str] = []
    project_uuid: uuid.UUID | None = None

    try:
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": email, "displayName": "Phase6 AI Tester", "password": password},
        )
        assert reg.status_code == 201
        csrf = client.cookies.get("stark_csrf") or ""

        proj_res = client.post(
            "/api/v1/projects",
            headers={"X-CSRF-Token": csrf},
            json={"name": "Phase 6 Living Room", "category": "interior", "unitSystem": "meter"},
        )
        assert proj_res.status_code == 201
        project_id = proj_res.json()["project"]["id"]
        scene_id = proj_res.json()["activeScene"]["id"]
        project_uuid = uuid.UUID(project_id)

        adapter = get_storage_adapter()
        sofa_bytes = _make_cloud_ply(offset_x=0.0, num_points=40)
        table_bytes = _make_cloud_ply(offset_x=3.0, num_points=40)
        sofa_left_bytes = _make_cloud_ply(offset_x=-3.0, num_points=30)

        sofa_key = f"projects/{project_id}/ai_test/sofa_{uuid.uuid4()}.ply"
        table_key = f"projects/{project_id}/ai_test/table_{uuid.uuid4()}.ply"
        ceiling_key = f"projects/{project_id}/ai_test/ceiling_{uuid.uuid4()}.ply"
        adapter.put_bytes(sofa_key, sofa_bytes)
        adapter.put_bytes(table_key, table_bytes)
        adapter.put_bytes(ceiling_key, sofa_left_bytes)
        created_keys.extend([sofa_key, table_key, ceiling_key])

        with get_session_factory()() as db:
            a1 = AssetModel(project_id=project_uuid, kind="point_cloud", filename="sofa.ply", content_type="application/octet-stream", byte_size=len(sofa_bytes), storage_backend=adapter.backend_name, storage_key=sofa_key, processing_status="ready")
            a2 = AssetModel(project_id=project_uuid, kind="point_cloud", filename="table.ply", content_type="application/octet-stream", byte_size=len(table_bytes), storage_backend=adapter.backend_name, storage_key=table_key, processing_status="ready")
            a3 = AssetModel(project_id=project_uuid, kind="point_cloud", filename="ceiling.ply", content_type="application/octet-stream", byte_size=len(sofa_left_bytes), storage_backend=adapter.backend_name, storage_key=ceiling_key, processing_status="ready")
            db.add_all([a1, a2, a3])
            db.flush()

            r1 = RepresentationModel(project_id=project_uuid, scene_id=uuid.UUID(scene_id), asset_id=a1.id, kind="point_cloud", format="ply", element_count=40, is_primary=True)
            r2 = RepresentationModel(project_id=project_uuid, scene_id=uuid.UUID(scene_id), asset_id=a2.id, kind="point_cloud", format="ply", element_count=40, is_primary=True)
            r3 = RepresentationModel(project_id=project_uuid, scene_id=uuid.UUID(scene_id), asset_id=a3.id, kind="point_cloud", format="ply", element_count=30, is_primary=True)
            db.add_all([r1, r2, r3])
            db.flush()

            sofa_node = SceneNodeModel(scene_id=uuid.UUID(scene_id), name="Lounge Sofa", node_type="point_cloud", representation_id=r1.id, bounds={"min": {"x": -4.5, "y": -4.5, "z": -4.5}, "max": {"x": 4.5, "y": 4.5, "z": 4.5}}, transform={"translation": {"x": 0, "y": 0, "z": 0}, "rotation": {"x": 0, "y": 0, "z": 0, "w": 1}, "scale": {"x": 1, "y": 1, "z": 1}}, metadata_json={"classification": "furniture"}, sort_order=0)
            table_node = SceneNodeModel(scene_id=uuid.UUID(scene_id), name="Oak Table", node_type="point_cloud", representation_id=r2.id, bounds={"min": {"x": 2.5, "y": -0.5, "z": -0.5}, "max": {"x": 3.5, "y": 0.8, "z": 0.8}}, transform={"translation": {"x": 0, "y": 0, "z": 0}, "rotation": {"x": 0, "y": 0, "z": 0, "w": 1}, "scale": {"x": 1, "y": 1, "z": 1}}, metadata_json={"classification": "furniture"}, sort_order=1)
            ceiling_node = SceneNodeModel(scene_id=uuid.UUID(scene_id), name="Ceiling Panel", node_type="point_cloud", representation_id=r3.id, bounds={"min": {"x": -3.5, "y": 2.2, "z": -0.5}, "max": {"x": -2.5, "y": 2.5, "z": 0.5}}, transform={"translation": {"x": 0, "y": 0, "z": 0}, "rotation": {"x": 0, "y": 0, "z": 0, "w": 1}, "scale": {"x": 1, "y": 1, "z": 1}}, metadata_json={"classification": "architecture"}, sort_order=2)
            db.add_all([sofa_node, table_node, ceiling_node])
            db.commit()
            sofa_id = str(sofa_node.id)
            table_id = str(table_node.id)
            ceiling_id = str(ceiling_node.id)

        # AI Status check
        st_res = client.get(f"/api/v1/projects/{project_id}/ai/status")
        assert st_res.status_code == 200
        assert st_res.json()["enabled"] is True

        # 1. Select named object
        p1 = client.post(
            f"/api/v1/projects/{project_id}/ai/propose",
            headers={"X-CSRF-Token": csrf},
            json={"prompt": "Select the Oak Table"},
        )
        assert p1.status_code == 201
        prop1 = p1.json()["proposal"]
        assert prop1["status"] == "pending_review"
        assert prop1["proposedOperations"][0]["operationType"] == "select_object"
        a1_res = client.post(
            f"/api/v1/projects/{project_id}/ai/proposals/{prop1['id']}/approve",
            headers={"X-CSRF-Token": csrf},
        )
        assert a1_res.status_code == 200
        assert a1_res.json()["selectedNodeIds"] == [table_id]

        # 2. Hide named object (and verify rejected proposal touches nothing first!)
        p_rej = client.post(
            f"/api/v1/projects/{project_id}/ai/propose",
            headers={"X-CSRF-Token": csrf},
            json={"prompt": "Hide the Ceiling Panel"},
        )
        assert p_rej.status_code == 201
        rej_id = p_rej.json()["proposal"]["id"]
        rej_res = client.post(
            f"/api/v1/projects/{project_id}/ai/proposals/{rej_id}/reject",
            headers={"X-CSRF-Token": csrf},
        )
        assert rej_res.status_code == 200
        assert rej_res.json()["proposal"]["status"] == "rejected"
        scene_check = client.get(f"/api/v1/projects/{project_id}/scene").json()
        assert next(n for n in scene_check["nodes"] if n["id"] == ceiling_id)["visible"] is True

        # Now propose and approve Hide Ceiling Panel
        p2 = client.post(
            f"/api/v1/projects/{project_id}/ai/propose",
            headers={"X-CSRF-Token": csrf},
            json={"prompt": "Hide the Ceiling Panel"},
        )
        prop2 = p2.json()["proposal"]
        a2_res = client.post(
            f"/api/v1/projects/{project_id}/ai/proposals/{prop2['id']}/approve",
            headers={"X-CSRF-Token": csrf},
        )
        assert a2_res.status_code == 200
        assert next(n for n in a2_res.json()["sceneGraph"]["nodes"] if n["id"] == ceiling_id)["visible"] is False

        # 3. Transform an object ("Make Oak Table larger") + Undo check
        p3 = client.post(
            f"/api/v1/projects/{project_id}/ai/propose",
            headers={"X-CSRF-Token": csrf},
            json={"prompt": "Make the Oak Table larger"},
        )
        prop3 = p3.json()["proposal"]
        assert prop3["proposedOperations"][0]["operationType"] == "transform_node"
        a3_res = client.post(
            f"/api/v1/projects/{project_id}/ai/proposals/{prop3['id']}/approve",
            headers={"X-CSRF-Token": csrf},
        )
        assert a3_res.status_code == 200
        scaled_node = next(n for n in a3_res.json()["sceneGraph"]["nodes"] if n["id"] == table_id)
        assert scaled_node["transform"]["scale"]["x"] == pytest.approx(1.5)

        # Undo AI transform restores original 1.0 scale
        undo_res = client.post(
            f"/api/v1/projects/{project_id}/scene/undo",
            headers={"X-CSRF-Token": csrf},
        )
        assert undo_res.status_code == 200
        assert next(n for n in undo_res.json()["nodes"] if n["id"] == table_id)["transform"]["scale"]["x"] == pytest.approx(1.0)

        # 4. Measure spatial distance between Lounge Sofa and Oak Table
        p4 = client.post(
            f"/api/v1/projects/{project_id}/ai/propose",
            headers={"X-CSRF-Token": csrf},
            json={"prompt": "Measure the distance between Lounge Sofa and Oak Table"},
        )
        prop4 = p4.json()["proposal"]
        assert prop4["proposedOperations"][0]["operationType"] == "measure_distance"
        assert prop4["previewData"]["estimatedChanges"]["centerDistance"] > 0
        a4_res = client.post(
            f"/api/v1/projects/{project_id}/ai/proposals/{prop4['id']}/approve",
            headers={"X-CSRF-Token": csrf},
        )
        assert a4_res.status_code == 200
        assert a4_res.json()["measurementResult"]["distance"] > 0

        # 5. Denoise & Recolor point cloud via Open3D
        p_den = client.post(
            f"/api/v1/projects/{project_id}/ai/propose",
            headers={"X-CSRF-Token": csrf},
            json={"prompt": "Remove noisy points from Lounge Sofa"},
        )
        assert p_den.json()["proposal"]["proposedOperations"][0]["operationType"] == "denoise_region"
        a_den = client.post(
            f"/api/v1/projects/{project_id}/ai/proposals/{p_den.json()['proposal']['id']}/approve",
            headers={"X-CSRF-Token": csrf},
        )
        assert a_den.status_code == 200
        sofa_rep_after = next(
            r for r in a_den.json()["sceneGraph"]["representations"]
            if r["id"] == next(n for n in a_den.json()["sceneGraph"]["nodes"] if n["id"] == sofa_id)["representationId"]
        )
        assert sofa_rep_after["elementCount"] < 40  # Outliers were removed

        # 6. Ambiguous prompt triggers clarification instead of arbitrary mutation
        p_amb = client.post(
            f"/api/v1/projects/{project_id}/ai/propose",
            headers={"X-CSRF-Token": csrf},
            json={"prompt": "Remove the furniture"},
        )
        assert p_amb.status_code == 201
        amb_prop = p_amb.json()["proposal"]
        assert amb_prop["status"] == "needs_clarification"
        assert len(amb_prop["candidates"]) >= 2

        # Clarifying by selecting Ceiling Panel deletes segment cleanly & is undoable
        p_del = client.post(
            f"/api/v1/projects/{project_id}/ai/propose",
            headers={"X-CSRF-Token": csrf},
            json={"prompt": "Delete the segment", "clarifyNodeIds": [ceiling_id]},
        )
        assert p_del.json()["proposal"]["proposedOperations"][0]["operationType"] == "delete_segment"
        a_del = client.post(
            f"/api/v1/projects/{project_id}/ai/proposals/{p_del.json()['proposal']['id']}/approve",
            headers={"X-CSRF-Token": csrf},
        )
        assert a_del.status_code == 200
        assert all(n["id"] != ceiling_id for n in a_del.json()["sceneGraph"]["nodes"])

        # Undo delete restores Ceiling Panel!
        undo_del = client.post(
            f"/api/v1/projects/{project_id}/scene/undo",
            headers={"X-CSRF-Token": csrf},
        )
        assert any(n["id"] == ceiling_id for n in undo_del.json()["nodes"])

        # 6b. Live 3D Design Creation & Editing ("add windows and doors", recolor GLB, duplicate, rename, undo)
        p_design = client.post(
            f"/api/v1/projects/{project_id}/ai/propose",
            headers={"X-CSRF-Token": csrf},
            json={"prompt": "add windows and doors"},
        )
        assert p_design.status_code == 201
        prop_design = p_design.json()["proposal"]
        assert prop_design["status"] == "pending_review"
        assert any(op["operationType"] == "add_object" for op in prop_design["proposedOperations"])

        a_design = client.post(
            f"/api/v1/projects/{project_id}/ai/proposals/{prop_design['id']}/approve",
            headers={"X-CSRF-Token": csrf},
        )
        assert a_design.status_code == 200
        created_meshes = [n for n in a_design.json()["sceneGraph"]["nodes"] if n["nodeType"] == "mesh"]
        assert len(created_meshes) >= 3
        door_node = next(n for n in created_meshes if "door" in n["name"].lower())
        glb_res = client.get(f"/api/v1/projects/{project_id}/representations/{door_node['representationId']}/content")
        assert glb_res.status_code == 200
        assert glb_res.content[:4] == b"glTF"

        # Recolor GLB mesh door cleanly
        p_col = client.post(
            f"/api/v1/projects/{project_id}/ai/propose",
            headers={"X-CSRF-Token": csrf},
            json={"prompt": f"paint {door_node['name']} red", "selectedNodeIds": [door_node["id"]]},
        )
        assert p_col.status_code == 201
        a_col = client.post(
            f"/api/v1/projects/{project_id}/ai/proposals/{p_col.json()['proposal']['id']}/approve",
            headers={"X-CSRF-Token": csrf},
        )
        assert a_col.status_code == 200
        updated_door = next(n for n in a_col.json()["sceneGraph"]["nodes"] if n["id"] == door_node["id"])
        assert updated_door["representationId"] != door_node["representationId"]

        # Duplicate and rename door
        p_dup = client.post(
            f"/api/v1/projects/{project_id}/ai/propose",
            headers={"X-CSRF-Token": csrf},
            json={"prompt": f"duplicate {door_node['name']}", "selectedNodeIds": [door_node["id"]]},
        )
        assert p_dup.status_code == 201
        a_dup = client.post(
            f"/api/v1/projects/{project_id}/ai/proposals/{p_dup.json()['proposal']['id']}/approve",
            headers={"X-CSRF-Token": csrf},
        )
        assert a_dup.status_code == 200
        assert any("copy" in n["name"].lower() for n in a_dup.json()["sceneGraph"]["nodes"])

        p_ren = client.post(
            f"/api/v1/projects/{project_id}/ai/propose",
            headers={"X-CSRF-Token": csrf},
            json={"prompt": f"rename {door_node['name']} to Front Oak Door", "selectedNodeIds": [door_node["id"]]},
        )
        assert p_ren.status_code == 201
        a_ren = client.post(
            f"/api/v1/projects/{project_id}/ai/proposals/{p_ren.json()['proposal']['id']}/approve",
            headers={"X-CSRF-Token": csrf},
        )
        assert a_ren.status_code == 200
        assert any(n["name"] == "Front Oak Door" for n in a_ren.json()["sceneGraph"]["nodes"])

        # Undo rename works cleanly
        undo_ren = client.post(
            f"/api/v1/projects/{project_id}/scene/undo",
            headers={"X-CSRF-Token": csrf},
        )
        assert undo_ren.status_code == 200
        assert any(n["id"] == door_node["id"] and n["name"] == door_node["name"] for n in undo_ren.json()["nodes"])

        # Live autoApprove single-step design edit: "add one more floor" places a floor story ON TOP (y > 0)
        p_floor = client.post(
            f"/api/v1/projects/{project_id}/ai/propose",
            headers={"X-CSRF-Token": csrf},
            json={"prompt": "add one more floor", "autoApprove": True},
        )
        assert p_floor.status_code == 201
        floor_body = p_floor.json()
        assert floor_body["proposal"]["status"] == "approved"
        assert floor_body["sceneGraph"] is not None
        floor_node = next(n for n in floor_body["sceneGraph"]["nodes"] if "floor" in n["name"].lower())
        assert floor_node["transform"]["translation"]["y"] > 0.75

        # 7. AI Disabled config behavior leaves editor working cleanly
        monkeypatch.setenv("AI_ENABLED", "false")
        get_settings.cache_clear()
        dis_status = client.get(f"/api/v1/projects/{project_id}/ai/status")
        assert dis_status.status_code == 200
        assert dis_status.json()["enabled"] is False
        dis_propose = client.post(
            f"/api/v1/projects/{project_id}/ai/propose",
            headers={"X-CSRF-Token": csrf},
            json={"prompt": "Select Oak Table"},
        )
        assert dis_propose.status_code == 503
        # Manual scene endpoint still works when AI is disabled
        assert client.get(f"/api/v1/projects/{project_id}/scene").status_code == 200

        monkeypatch.delenv("AI_ENABLED", raising=False)
        get_settings.cache_clear()

        # 8. Verify full AI history persistence
        hist = client.get(f"/api/v1/projects/{project_id}/ai/history")
        assert hist.status_code == 200
        assert len(hist.json()["proposals"]) >= 6
        assert any(p["status"] == "approved" and len(p["resultingOperationIds"]) >= 1 for p in hist.json()["proposals"])
        assert any(p["status"] == "rejected" for p in hist.json()["proposals"])

    finally:
        get_settings.cache_clear()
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
