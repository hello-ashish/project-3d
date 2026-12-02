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
def test_phase1_elements_library_browse_search_favorites_and_independent_instances() -> None:
    client = TestClient(app)
    email = f"phase1-lib-{uuid.uuid4()}@example.com"
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "displayName": "Library Tester",
            "password": "StarkPassword123!",
        },
    )
    assert reg.status_code == 201
    csrf = reg.json()["csrfToken"]
    headers = {"X-CSRF-Token": csrf}

    # Create blank project
    proj_res = client.post(
        "/api/v1/projects",
        json={
            "name": "Phase1 Elements Studio",
            "description": "Empty 3D studio scene",
            "category": "interior",
            "unitSystem": "meter",
        },
        headers=headers,
    )
    assert proj_res.status_code == 201
    project_id = proj_res.json()["project"]["id"]

    # 1 & 2. Browse 10 categories & subcategories
    cats_res = client.get("/api/v1/library/categories")
    assert cats_res.status_code == 200
    cats_data = cats_res.json()
    cat_ids = {c["id"] for c in cats_data["categories"]}
    assert {
        "shapes",
        "architecture",
        "furniture",
        "household",
        "machines",
        "vehicles",
        "nature",
        "people",
        "construction",
        "decorative",
    }.issubset(cat_ids)

    shapes_cat = next(c for c in cats_data["categories"] if c["id"] == "shapes")
    assert shapes_cat["assetCount"] >= 10

    # 3. Search for a chair
    chair_res = client.get("/api/v1/library/search", params={"q": "chair"})
    assert chair_res.status_code == 200
    chair_items = chair_res.json()["items"]
    assert any(item["slug"] == "furn.chair" for item in chair_items)

    # Filter by primitive type & sort by name
    prim_res = client.get(
        "/api/v1/library/assets",
        params={"asset_type": "primitive", "sort": "name_asc", "page_size": 50},
    )
    assert prim_res.status_code == 200
    prim_items = prim_res.json()["items"]
    assert len(prim_items) >= 10
    assert prim_items == sorted(prim_items, key=lambda x: x["name"].lower())

    cube = next(item for item in prim_items if item["slug"] == "shape.cube")

    # Fetch sofa asset
    sofa_res = client.get("/api/v1/library/search", params={"q": "sofa", "category": "furniture"})
    assert sofa_res.status_code == 200
    sofa = next(item for item in sofa_res.json()["items"] if item["slug"] == "furn.sofa")

    # 4. Asset preview detail, real GLB binary, and SVG thumbnail
    detail_res = client.get(f"/api/v1/library/assets/{sofa['id']}", params={"project_id": project_id})
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert detail["polygonCount"] > 0
    assert len(detail["variants"]) >= 2

    model_res = client.get(f"/api/v1/library/assets/{sofa['id']}/model")
    assert model_res.status_code == 200
    assert model_res.content[:4] == b"glTF"

    thumb_res = client.get(f"/api/v1/library/assets/{sofa['id']}/thumbnail")
    assert thumb_res.status_code == 200
    assert b"<svg" in thumb_res.content

    # 5. Insert a Cube
    ins_cube = client.post(
        f"/api/v1/projects/{project_id}/scene/instances",
        json={"assetId": cube["id"]},
        headers=headers,
    )
    assert ins_cube.status_code == 201
    cube_node_id = ins_cube.json()["insertedNodeId"]

    # 6 & 7. Insert multiple instances of the same Sofa
    ins_sofa_1 = client.post(
        f"/api/v1/projects/{project_id}/scene/instances",
        json={"assetId": sofa["id"], "variantId": "slate_blue"},
        headers=headers,
    )
    assert ins_sofa_1.status_code == 201
    sofa_node_1_id = ins_sofa_1.json()["insertedNodeId"]

    ins_sofa_2 = client.post(
        f"/api/v1/projects/{project_id}/scene/instances",
        json={"assetId": sofa["id"], "variantId": "warm_sand", "name": "Lounge Sofa B"},
        headers=headers,
    )
    assert ins_sofa_2.status_code == 201
    sofa_node_2_id = ins_sofa_2.json()["insertedNodeId"]

    # 8. Verify each instance has an independent scene node & representation
    assert sofa_node_1_id != sofa_node_2_id
    nodes = ins_sofa_2.json()["sceneGraph"]["nodes"]
    s1 = next(n for n in nodes if n["id"] == sofa_node_1_id)
    s2 = next(n for n in nodes if n["id"] == sofa_node_2_id)
    assert s1["assetDefinitionId"] == sofa["id"]
    assert s2["assetDefinitionId"] == sofa["id"]
    assert s1["representationId"] != s2["representationId"]

    # Modify Sofa 1 transform and verify Sofa 2 remains unchanged
    patch_res = client.patch(
        f"/api/v1/projects/{project_id}/scene/nodes/{sofa_node_1_id}",
        json={
            "name": "Moved Sofa 1",
            "transform": {
                "translation": {"x": 3.5, "y": 0.41, "z": -1.2},
                "rotation": {"x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0},
                "scale": {"x": 1.0, "y": 1.0, "z": 1.0},
            },
        },
        headers=headers,
    )
    assert patch_res.status_code == 200
    after_nodes = patch_res.json()["nodes"]
    s1_after = next(n for n in after_nodes if n["id"] == sofa_node_1_id)
    s2_after = next(n for n in after_nodes if n["id"] == sofa_node_2_id)
    assert s1_after["transform"]["translation"]["x"] == pytest.approx(3.5, abs=1e-4)
    assert s2_after["transform"]["translation"]["x"] != pytest.approx(3.5, abs=1e-4)
    assert s2_after["name"] == "Lounge Sofa B"

    # 9. Add & remove favorites + verify recent history
    fav_add = client.post(
        "/api/v1/users/favorites",
        json={"assetId": sofa["id"]},
        headers=headers,
    )
    assert fav_add.status_code == 201
    assert fav_add.json()["isFavorite"] is True

    fav_list = client.get("/api/v1/library/assets", params={"filter": "favorites"})
    assert fav_list.status_code == 200
    assert any(i["id"] == sofa["id"] for i in fav_list.json()["items"])

    recent_list = client.get(
        "/api/v1/library/assets",
        params={"filter": "recent", "project_id": project_id},
    )
    assert recent_list.status_code == 200
    recent_ids = {i["id"] for i in recent_list.json()["items"]}
    assert cube["id"] in recent_ids
    assert sofa["id"] in recent_ids

    fav_del = client.delete(f"/api/v1/users/favorites/{sofa['id']}", headers=headers)
    assert fav_del.status_code == 200
    assert fav_del.json()["isFavorite"] is False

    # 10 & 11. Reload scene and verify inserted objects remain present
    reloaded = client.get(f"/api/v1/projects/{project_id}/scene")
    assert reloaded.status_code == 200
    reloaded_ids = {n["id"] for n in reloaded.json()["nodes"]}
    assert cube_node_id in reloaded_ids
    assert sofa_node_1_id in reloaded_ids
    assert sofa_node_2_id in reloaded_ids
