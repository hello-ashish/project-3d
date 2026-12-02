from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.db.session import check_database_health
from app.main import app


def _db_available() -> bool:
    ok, _, _ = check_database_health()
    return ok


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL is not reachable")
def test_phase7_ai_catalog_rooms_openings_arrangement_preview_reject_apply_undo_and_reload(monkeypatch) -> None:
    monkeypatch.setenv("AI_PROVIDER", "rule_based")
    get_settings.cache_clear()
    client = TestClient(app)
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"phase7-ai-{uuid.uuid4()}@example.com",
            "displayName": "AI Architect",
            "password": "StarkPassword123!",
        },
    )
    assert reg.status_code == 201
    headers = {"X-CSRF-Token": reg.json()["csrfToken"]}

    # Blank project test: "create 4 walls, size(3x4)" (autoApprove=True)
    p0 = client.post(
        "/api/v1/projects",
        json={"name": "Blank 3x4 Room AI Test", "category": "interior", "unitSystem": "meter"},
        headers=headers,
    ).json()["project"]["id"]
    r_3x4 = client.post(
        f"/api/v1/projects/{p0}/ai/propose",
        json={"prompt": "create 4 walls, size(3x4)", "autoApprove": True},
        headers=headers,
    )
    assert r_3x4.status_code in (200, 201)
    assert r_3x4.json()["proposal"]["status"] == "approved"
    p0_nodes = r_3x4.json()["sceneGraph"]["nodes"]
    assert len([n for n in p0_nodes if "Wall" in n["name"]]) == 4

    # Main Phase 7 Showcase Project
    proj_id = client.post(
        "/api/v1/projects",
        json={"name": "Phase7 AI Design Studio", "category": "interior", "unitSystem": "meter"},
        headers=headers,
    ).json()["project"]["id"]

    # 1 & 2. Ask AI to add a sofa -> uses real catalog asset 'furn.sofa'
    add_sofa = client.post(
        f"/api/v1/projects/{proj_id}/ai/propose",
        json={"prompt": "Add a modern sofa", "autoApprove": True},
        headers=headers,
    )
    assert add_sofa.status_code in (200, 201)
    sofa_prop = add_sofa.json()["proposal"]
    assert sofa_prop["status"] == "approved"
    assert sofa_prop["proposedOperations"][0]["operationType"] == "instantiate_asset"
    assert sofa_prop["proposedOperations"][0]["parameters"]["assetSlug"] == "furn.sofa"
    sofa_nodes = [n for n in add_sofa.json()["sceneGraph"]["nodes"] if n["metadata"].get("librarySlug") == "furn.sofa"]
    assert len(sofa_nodes) == 1
    assert sofa_nodes[0]["assetDefinitionId"] is not None

    # Verify unavailable item honesty (does not claim missing catalog asset exists)
    unavail = client.post(
        f"/api/v1/projects/{proj_id}/ai/propose",
        json={"prompt": "Add a flying saucer", "autoApprove": False},
        headers=headers,
    )
    assert unavail.status_code in (200, 201)
    assert unavail.json()["proposal"]["status"] == "needs_clarification"

    # 3 & 4. Create rectangular room 5m x 4m with 3m high walls
    room_resp = client.post(
        f"/api/v1/projects/{proj_id}/ai/propose",
        json={"prompt": "Create a rectangular room measuring 5 metres by 4 metres with 3-metre-high walls", "autoApprove": True},
        headers=headers,
    )
    assert room_resp.status_code in (200, 201)
    assert room_resp.json()["proposal"]["status"] == "approved"
    nodes = room_resp.json()["sceneGraph"]["nodes"]
    walls = [n for n in nodes if n["metadata"].get("librarySlug") == "arch.wall"]
    floors = [n for n in nodes if n["metadata"].get("librarySlug") == "arch.floor"]
    assert len(walls) == 4
    assert len(floors) == 1
    assert all(w["parametricConfig"]["height"] == 3.0 for w in walls)

    # 5 & 6. Add two windows along one wall -> real carved openings inside parametric wall
    win_resp = client.post(
        f"/api/v1/projects/{proj_id}/ai/propose",
        json={"prompt": "Add two windows along one wall", "autoApprove": True},
        headers=headers,
    )
    assert win_resp.status_code in (200, 201)
    assert win_resp.json()["proposal"]["status"] == "approved"
    win_walls = [n for n in win_resp.json()["sceneGraph"]["nodes"] if n["metadata"].get("librarySlug") == "arch.wall" and len(n["parametricConfig"].get("openings") or []) == 2]
    assert len(win_walls) == 1

    # 7 & 8. Add coffee table then arrange sofa against left wall + table in front of it
    tbl_resp = client.post(
        f"/api/v1/projects/{proj_id}/ai/propose",
        json={"prompt": "Add a coffee table", "autoApprove": True},
        headers=headers,
    )
    assert tbl_resp.status_code in (200, 201)
    arr_resp = client.post(
        f"/api/v1/projects/{proj_id}/ai/propose",
        json={"prompt": "Put the sofa against the left wall and the coffee table in front of it", "autoApprove": True},
        headers=headers,
    )
    assert arr_resp.status_code in (200, 201)
    assert arr_resp.json()["proposal"]["status"] == "approved"
    arr_nodes_list = arr_resp.json()["sceneGraph"]["nodes"]
    arr_nodes = {n["name"]: n for n in arr_nodes_list}
    sofa_node = next(n for n in arr_nodes_list if n["metadata"].get("librarySlug") == "furn.sofa")
    table_node = next(n for n in arr_nodes_list if n["metadata"].get("librarySlug") == "furn.coffee_table")
    west_x = arr_nodes["West Wall"]["transform"]["translation"]["x"]
    sofa_x = sofa_node["transform"]["translation"]["x"]
    table_x = table_node["transform"]["translation"]["x"]
    assert west_x < sofa_x < table_x

    # 9. Modify a selected wall ("Increase its height to 3.5 metres") -> updates that exact wall
    north_wall = arr_nodes["North Wall"]
    wall_mod = client.post(
        f"/api/v1/projects/{proj_id}/ai/propose",
        json={
            "prompt": "Increase its height to 3.5 metres",
            "selectedNodeIds": [north_wall["id"]],
            "autoApprove": True,
        },
        headers=headers,
    )
    assert wall_mod.status_code in (200, 201)
    updated_north = next(n for n in wall_mod.json()["sceneGraph"]["nodes"] if n["id"] == north_wall["id"])
    assert updated_north["parametricConfig"]["height"] == 3.5

    # 10 & 11. Preview complex construction request ("Build a simple modern house") & Reject
    node_count_before_reject = len(wall_mod.json()["sceneGraph"]["nodes"])
    house_prev = client.post(
        f"/api/v1/projects/{proj_id}/ai/propose",
        json={"prompt": "Build a simple modern house", "autoApprove": False},
        headers=headers,
    )
    assert house_prev.status_code in (200, 201)
    hp_id = house_prev.json()["proposal"]["id"]
    assert house_prev.json()["proposal"]["status"] == "pending_review"
    assert len(house_prev.json()["proposal"]["previewData"]["estimatedChanges"]["addedObjects"]) > 5

    rej = client.post(f"/api/v1/projects/{proj_id}/ai/proposals/{hp_id}/reject", headers=headers)
    assert rej.status_code == 200
    assert rej.json()["proposal"]["status"] == "rejected"
    assert len(client.get(f"/api/v1/projects/{proj_id}/scene").json()["nodes"]) == node_count_before_reject

    # 12. Preview & Apply another complex request ("Create a parking area")
    park_prev = client.post(
        f"/api/v1/projects/{proj_id}/ai/propose",
        json={"prompt": "Create a parking area", "autoApprove": False},
        headers=headers,
    )
    assert park_prev.status_code in (200, 201)
    park_id = park_prev.json()["proposal"]["id"]
    app_park = client.post(f"/api/v1/projects/{proj_id}/ai/proposals/{park_id}/approve", headers=headers)
    assert app_park.status_code == 200
    assert app_park.json()["proposal"]["status"] == "approved"
    count_after_park = len(app_park.json()["sceneGraph"]["nodes"])
    assert count_after_park > node_count_before_reject + 4

    # 13. Undo completed multi-object AI design in one click -> count reverts cleanly
    undo_resp = client.post(f"/api/v1/projects/{proj_id}/scene/undo", headers=headers)
    assert undo_resp.status_code == 200
    assert len(undo_resp.json()["nodes"]) == node_count_before_reject

    # 14. Reload project & inspect conversation history + reapply support
    hist = client.get(f"/api/v1/projects/{proj_id}/ai/history").json()
    assert len(hist["messages"]) >= 10
    assert len(hist["proposals"]) >= 6

    reloaded_nodes = client.get(f"/api/v1/projects/{proj_id}/scene").json()["nodes"]
    assert any(n["id"] == north_wall["id"] and n["parametricConfig"]["height"] == 3.5 for n in reloaded_nodes)

    reapply_resp = client.post(f"/api/v1/projects/{proj_id}/ai/proposals/{park_id}/reapply", headers=headers)
    assert reapply_resp.status_code == 200
    assert len(reapply_resp.json()["sceneGraph"]["nodes"]) == count_after_park
