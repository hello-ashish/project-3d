from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.db.session import check_database_health
from app.main import app


def _db_available() -> bool:
    ok, _, _ = check_database_health()
    return ok


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL is not reachable")
def test_phase3_drag_place_transform_resize_duplicate_align_group_ungroup_and_undo_redo() -> None:
    client = TestClient(app)
    email = f"phase3-edit-{uuid.uuid4()}@example.com"
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "displayName": "Scene Arranger",
            "password": "StarkPassword123!",
        },
    )
    assert reg.status_code == 201
    headers = {"X-CSRF-Token": reg.json()["csrfToken"]}

    proj = client.post(
        "/api/v1/projects",
        json={
            "name": "Phase3 Composition Studio",
            "description": "Drag place & arrangement verification",
            "category": "interior",
            "unitSystem": "meter",
        },
        headers=headers,
    )
    assert proj.status_code == 201
    project_id = proj.json()["project"]["id"]

    lib = client.get("/api/v1/library/search", params={"q": "cube"})
    assert lib.status_code == 200
    cube_asset = next(i for i in lib.json()["items"] if i["slug"] == "shape.cube")

    # 1-3. Place Cube cleanly on the ground at (1.0, 0.5, 0.5)
    ins_1 = client.post(
        f"/api/v1/projects/{project_id}/scene/instances",
        json={"assetId": cube_asset["id"], "position": {"x": 1.0, "y": 0.5, "z": 0.5}},
        headers=headers,
    )
    assert ins_1.status_code == 201
    cube1_id = ins_1.json()["insertedNodeId"]

    # 4 & 5. Move and Rotate Cube 1
    tr_res = client.patch(
        f"/api/v1/projects/{project_id}/scene/nodes/{cube1_id}",
        json={
            "transform": {
                "translation": {"x": 2.0, "y": 0.5, "z": -1.0},
                "rotation": {"x": 0.0, "y": 0.382683, "z": 0.0, "w": 0.92388},
                "scale": {"x": 1.0, "y": 1.0, "z": 1.0},
            }
        },
        headers=headers,
    )
    assert tr_res.status_code == 200

    # 6. Parametric-aware Resize (changes underlying dimensions rather than stretching scale)
    rs_res = client.patch(
        f"/api/v1/projects/{project_id}/scene/nodes/{cube1_id}/parameters",
        json={"parametricConfig": {"width": 1.6, "height": 1.2, "depth": 1.4}},
        headers=headers,
    )
    assert rs_res.status_code == 200
    c1_resized = next(n for n in rs_res.json()["nodes"] if n["id"] == cube1_id)
    assert c1_resized["parametricConfig"]["width"] == pytest.approx(1.6, abs=1e-3)
    assert c1_resized["transform"]["scale"]["x"] == pytest.approx(1.0, abs=1e-4)

    # 7. Duplicate Cube
    dup_res = client.post(
        f"/api/v1/projects/{project_id}/scene/nodes/{cube1_id}/duplicate",
        json={"offset": {"x": 2.5, "y": 0.0, "z": 1.0}, "name": "Cube 2"},
        headers=headers,
    )
    assert dup_res.status_code == 201
    nodes_after_dup = dup_res.json()["nodes"]
    cube2 = next(n for n in nodes_after_dup if n["name"] == "Cube 2")
    cube2_id = cube2["id"]
    assert cube2_id != cube1_id
    assert cube2["representationId"] != c1_resized["representationId"]
    assert cube2["transform"]["translation"]["x"] == pytest.approx(4.5, abs=1e-3)

    # Place a 3rd Cube so align/distribute can space all 3 cleanly
    ins_3 = client.post(
        f"/api/v1/projects/{project_id}/scene/instances",
        json={"assetId": cube_asset["id"], "position": {"x": -1.0, "y": 0.5, "z": 2.0}, "name": "Cube 3"},
        headers=headers,
    )
    assert ins_3.status_code == 201
    cube3_id = ins_3.json()["insertedNodeId"]

    # 8 & 9. Select multiple objects & Align Left (min X across all 3)
    align_res = client.post(
        f"/api/v1/projects/{project_id}/scene/align",
        json={"nodeIds": [cube1_id, cube2_id, cube3_id], "mode": "center_x"},
        headers=headers,
    )
    assert align_res.status_code == 200
    aligned_nodes = {n["id"]: n for n in align_res.json()["nodes"]}
    assert aligned_nodes[cube1_id]["transform"]["translation"]["x"] == pytest.approx(
        aligned_nodes[cube2_id]["transform"]["translation"]["x"], abs=1e-2
    )
    assert aligned_nodes[cube2_id]["transform"]["translation"]["x"] == pytest.approx(
        aligned_nodes[cube3_id]["transform"]["translation"]["x"], abs=1e-2
    )

    # Multi-object batch transform
    batch_res = client.post(
        f"/api/v1/projects/{project_id}/scene/batch-transform",
        json={
            "updates": [
                {"nodeId": cube1_id, "transform": {**aligned_nodes[cube1_id]["transform"], "translation": {"x": 3.0, "y": 0.5, "z": 0.0}}},
                {"nodeId": cube2_id, "transform": {**aligned_nodes[cube2_id]["transform"], "translation": {"x": 5.0, "y": 0.5, "z": 0.0}}},
            ]
        },
        headers=headers,
    )
    assert batch_res.status_code == 200

    # 10. Group them
    grp_res = client.post(
        f"/api/v1/projects/{project_id}/scene/group",
        json={"nodeIds": [cube1_id, cube2_id], "name": "Cubes Pair"},
        headers=headers,
    )
    assert grp_res.status_code == 201
    grp_nodes = grp_res.json()["nodes"]
    group_node = next(n for n in grp_nodes if n["name"] == "Cubes Pair" and n["nodeType"] == "group")
    group_id = group_node["id"]
    assert group_node["transform"]["translation"]["x"] == pytest.approx(4.0, abs=1e-3)
    c1_in_grp = next(n for n in grp_nodes if n["id"] == cube1_id)
    assert c1_in_grp["parentId"] == group_id
    # Local offset relative to group centroid (4.0) should be -1.0 for x=3.0!
    assert c1_in_grp["transform"]["translation"]["x"] == pytest.approx(-1.0, abs=1e-3)

    # 11. Ungroup them & confirm world positions preserved
    ungrp_res = client.post(
        f"/api/v1/projects/{project_id}/scene/ungroup",
        json={"groupNodeId": group_id},
        headers=headers,
    )
    assert ungrp_res.status_code == 200
    ungrp_nodes = {n["id"]: n for n in ungrp_res.json()["nodes"]}
    assert group_id not in ungrp_nodes
    assert ungrp_nodes[cube1_id]["parentId"] is None
    assert ungrp_nodes[cube1_id]["transform"]["translation"]["x"] == pytest.approx(3.0, abs=1e-3)
    assert ungrp_nodes[cube2_id]["transform"]["translation"]["x"] == pytest.approx(5.0, abs=1e-3)

    # Undo Ungroup -> restores group + nested children!
    undo_grp = client.post(f"/api/v1/projects/{project_id}/scene/undo", headers=headers)
    assert undo_grp.status_code == 200
    undone_nodes = {n["id"]: n for n in undo_grp.json()["nodes"]}
    assert group_id in undone_nodes
    assert undone_nodes[cube1_id]["parentId"] == group_id

    # Redo Ungroup -> removes group cleanly again
    redo_ungrp = client.post(f"/api/v1/projects/{project_id}/scene/redo", headers=headers)
    assert redo_ungrp.status_code == 200
    assert all(n["id"] != group_id for n in redo_ungrp.json()["nodes"])

    # 12 & 13. Delete Cube 2 -> Undo -> Redo
    del_res = client.delete(f"/api/v1/projects/{project_id}/scene/nodes/{cube2_id}", headers=headers)
    assert del_res.status_code == 200
    assert all(n["id"] != cube2_id for n in del_res.json()["nodes"])

    undo_del = client.post(f"/api/v1/projects/{project_id}/scene/undo", headers=headers)
    assert undo_del.status_code == 200
    assert any(n["id"] == cube2_id for n in undo_del.json()["nodes"])

    redo_del = client.post(f"/api/v1/projects/{project_id}/scene/redo", headers=headers)
    assert redo_del.status_code == 200
    assert all(n["id"] != cube2_id for n in redo_del.json()["nodes"])

    # 14 & 15. Reload scene & verify final persisted state
    reloaded = client.get(f"/api/v1/projects/{project_id}/scene")
    assert reloaded.status_code == 200
    final_nodes = {n["id"]: n for n in reloaded.json()["nodes"]}
    assert cube1_id in final_nodes
    assert cube3_id in final_nodes
    assert cube2_id not in final_nodes
    assert final_nodes[cube1_id]["transform"]["translation"]["x"] == pytest.approx(3.0, abs=1e-3)
