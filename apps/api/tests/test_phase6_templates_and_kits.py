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
def test_phase6_templates_creation_editing_preflight_personal_library_and_isolation() -> None:
    client = TestClient(app)
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"phase6-tpl-{uuid.uuid4()}@example.com",
            "displayName": "Template Architect",
            "password": "StarkPassword123!",
        },
    )
    assert reg.status_code == 201
    headers = {"X-CSRF-Token": reg.json()["csrfToken"]}

    # 1. Open Templates -> verify all 5 categories and 26 built-in templates
    tpl_list = client.get("/api/v1/templates")
    assert tpl_list.status_code == 200
    data = tpl_list.json()
    cat_ids = {c["id"] for c in data["categories"]}
    assert cat_ids == {"architecture", "interior", "construction", "outdoor", "mechanical"}
    assert data["total"] >= 26

    by_slug = {t["slug"]: t for t in data["items"] if t.get("slug")}
    living_room = by_slug["tpl.interior.living_room"]

    # 2. Preview Living Room -> detailed metadata, 5x4x3 dimensions, and SVG blueprint thumbnail
    preview_detail = client.get(f"/api/v1/templates/{living_room['id']}")
    assert preview_detail.status_code == 200
    detail = preview_detail.json()
    assert detail["dimensions"] == {"width": 5.0, "length": 4.0, "height": 3.0}
    labels = {o["label"] for o in detail["includedObjects"]}
    assert {"Floor Slab", "North Wall", "Main Sofa", "Coffee Table", "Lounge Armchair"}.issubset(labels)

    svg_resp = client.get(f"/api/v1/templates/{living_room['id']}/thumbnail")
    assert svg_resp.status_code == 200
    assert "image/svg+xml" in svg_resp.headers["content-type"]
    assert b"<svg" in svg_resp.content

    # 3. Create a project using Living Room template
    created = client.post(
        "/api/v1/projects",
        json={
            "name": "Phase6 Living Room Project",
            "category": "interior",
            "unitSystem": "meter",
            "templateId": living_room["id"],
        },
        headers=headers,
    )
    assert created.status_code == 201
    project_id = created.json()["project"]["id"]
    assert created.json()["nodeCount"] >= 14

    # 4. Inspect scene hierarchy -> independent editable nodes
    scene_resp = client.get(f"/api/v1/projects/{project_id}/scene")
    assert scene_resp.status_code == 200
    nodes = scene_resp.json()["nodes"]
    by_name = {n["name"]: n for n in nodes}
    sofa = by_name["Main Sofa"]
    north_wall = by_name["North Wall"]
    armchair = by_name["Lounge Armchair"]
    assert sofa["representationId"] is not None
    assert north_wall["parametricConfig"]["length"] == 5.0

    # 5 & 6. Select & move the sofa independently
    orig_z = sofa["transform"]["translation"]["z"]
    move_resp = client.patch(
        f"/api/v1/projects/{project_id}/scene/nodes/{sofa['id']}",
        json={
            "transform": {
                "translation": {
                    "x": sofa["transform"]["translation"]["x"] + 0.6,
                    "y": sofa["transform"]["translation"]["y"],
                    "z": orig_z + 0.4,
                },
                "rotation": sofa["transform"]["rotation"],
                "scale": sofa["transform"]["scale"],
            }
        },
        headers=headers,
    )
    assert move_resp.status_code == 200

    # 7. Change wall material + parametric dimensions
    mat_resp = client.post(
        f"/api/v1/projects/{project_id}/scene/materials/apply",
        json={"nodeIds": [north_wall["id"]], "materialId": "mat.brick", "slotName": "all"},
        headers=headers,
    )
    assert mat_resp.status_code == 200

    resize_wall = client.patch(
        f"/api/v1/projects/{project_id}/scene/nodes/{north_wall['id']}/parameters",
        json={"parametricConfig": {"length": 5.5, "height": 3.1}},
        headers=headers,
    )
    assert resize_wall.status_code == 200

    # 8. Delete one furniture item (armchair)
    del_resp = client.delete(
        f"/api/v1/projects/{project_id}/scene/nodes/{armchair['id']}",
        headers=headers,
    )
    assert del_resp.status_code == 200
    after_del_ids = {n["id"] for n in del_resp.json()["nodes"]}
    assert armchair["id"] not in after_del_ids

    # 9. Insert a second template into another existing non-empty project with preflight safety check
    home_office = by_slug["tpl.interior.home_office"]
    proj2 = client.post(
        f"/api/v1/templates/{by_slug['tpl.const.empty_room']['id']}/create-project",
        json={"name": "Multi-Template Project", "unitSystem": "meter"},
        headers=headers,
    )
    assert proj2.status_code == 201
    proj2_id = proj2.json()["project"]["id"]
    initial_p2_count = len(client.get(f"/api/v1/projects/{proj2_id}/scene").json()["nodes"])

    preflight = client.get(
        f"/api/v1/templates/{home_office['id']}/preflight",
        params={"project_id": proj2_id, "origin_x": 0.0, "origin_y": 0.0, "origin_z": 0.0},
    ).json()
    assert preflight["coordinateCompatible"] is True
    assert preflight["assetsAvailable"] is True
    assert preflight["overlapDetected"] is True
    safe_origin = preflight["suggestedOrigin"]
    assert safe_origin["x"] > 3.0

    ins2 = client.post(
        f"/api/v1/projects/{proj2_id}/scene/templates/insert",
        json={"templateId": home_office["id"], "placementOrigin": safe_origin, "wrapInGroup": True},
        headers=headers,
    )
    assert ins2.status_code == 201
    assert ins2.json()["insertedGroupId"] is not None
    p2_nodes_after = ins2.json()["sceneGraph"]["nodes"]
    # Existing objects preserved + new template objects added
    assert len(p2_nodes_after) > initial_p2_count + 10

    # 10. Save edited Living Room as a personal template, rename, duplicate & test privacy
    saved_tpl = client.post(
        f"/api/v1/projects/{project_id}/templates/save",
        json={
            "name": "My Edited Living Loft",
            "description": "Living room with brick north wall and shifted sofa",
            "category": "interior",
            "scope": "scene",
        },
        headers=headers,
    )
    assert saved_tpl.status_code == 201
    my_tpl_id = saved_tpl.json()["id"]
    assert saved_tpl.json()["sourceKind"] == "user"
    assert saved_tpl.json()["isOwner"] is True

    # Rename & recategorize personal template
    renamed = client.patch(
        f"/api/v1/templates/{my_tpl_id}",
        json={"name": "Brick Loft Kit v2", "category": "architecture"},
        headers=headers,
    )
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Brick Loft Kit v2"
    assert renamed.json()["category"] == "architecture"

    # Duplicate personal template
    dup_resp = client.post(f"/api/v1/templates/{my_tpl_id}/duplicate", headers=headers)
    assert dup_resp.status_code == 201
    dup_id = dup_resp.json()["id"]

    # Another user must NOT see private personal templates
    other_client = TestClient(app)
    other_reg = other_client.post(
        "/api/v1/auth/register",
        json={
            "email": f"other-user-{uuid.uuid4()}@example.com",
            "displayName": "Other User",
            "password": "StarkPassword123!",
        },
    )
    assert other_reg.status_code == 201
    other_list = other_client.get("/api/v1/templates", params={"scope": "mine"}).json()
    assert not any(item["id"] == my_tpl_id for item in other_list["items"])
    assert other_client.get(f"/api/v1/templates/{my_tpl_id}").status_code == 404

    # Reuse saved template into a brand new project (Step 11)
    reused_proj = client.post(
        f"/api/v1/templates/{my_tpl_id}/create-project",
        json={"name": "Reused Custom Kit Project"},
        headers=headers,
    )
    assert reused_proj.status_code == 201
    reused_id = reused_proj.json()["project"]["id"]

    # 12. Reload reused project & original project and verify edits + delete personal copy
    reloaded = client.get(f"/api/v1/projects/{reused_id}/scene").json()["nodes"]
    reloaded_by_name = {n["name"]: n for n in reloaded}
    assert "Main Sofa" in reloaded_by_name
    assert "Lounge Armchair" not in reloaded_by_name
    assert reloaded_by_name["North Wall"]["materialOverrides"]["materialId"] == "mat.brick"
    assert reloaded_by_name["North Wall"]["parametricConfig"]["length"] == 5.5

    assert client.delete(f"/api/v1/templates/{dup_id}", headers=headers).status_code == 204
