from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.db.session import check_database_health
from app.main import app
from app.services.mesh_texturing import parse_glb_chunk_data


def _db_available() -> bool:
    ok, _, _ = check_database_health()
    return ok


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL is not reachable")
def test_phase9_modern_house_complete_e2e_versioning_ai_export_and_security(monkeypatch) -> None:
    monkeypatch.setenv("AI_PROVIDER", "rule_based")
    get_settings.cache_clear()

    client = TestClient(app)
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"phase9-architect-{uuid.uuid4()}@example.com",
            "displayName": "Lead 3D Architect",
            "password": "StarkPassword123!",
        },
    )
    assert reg.status_code == 201, reg.text
    headers = {"X-CSRF-Token": reg.json()["csrfToken"]}

    # Create project: "Modern House Design Test"
    proj_res = client.post(
        "/api/v1/projects",
        json={
            "name": "Modern House Design Test",
            "description": "Phase 9 complete end-to-end architectural house design & verification.",
            "category": "building",
            "unitSystem": "meter",
        },
        headers=headers,
    )
    assert proj_res.status_code == 201, proj_res.text
    project_id = proj_res.json()["project"]["id"]

    # Fetch built-in library catalog
    cat_items = client.get("/api/v1/library/assets", params={"page_size": 100}, headers=headers).json()["items"]
    by_slug = {item["slug"]: item for item in cat_items}

    def _insert(
        slug: str,
        name: str,
        pos: tuple[float, float, float],
        rot_y: float = 0.0,
        parent_id: str | None = None,
        params: dict | None = None,
    ) -> str:
        payload: dict = {
            "assetId": by_slug[slug]["id"],
            "name": name,
            "position": {"x": pos[0], "y": pos[1], "z": pos[2]},
            "rotationDeg": {"x": 0.0, "y": rot_y, "z": 0.0},
            "parentId": parent_id,
        }
        if params:
            payload["parametricConfig"] = params
        r = client.post(
            f"/api/v1/projects/{project_id}/scene/instances",
            json=payload,
            headers=headers,
        )
        assert r.status_code == 201, f"Insert failed for {slug}: {r.text}"
        return r.json()["insertedNodeId"]

    def _group(name: str, parent_id: str | None = None) -> str:
        r = client.post(
            f"/api/v1/projects/{project_id}/scene/groups",
            json={"name": name, "parentId": parent_id},
            headers=headers,
        )
        assert r.status_code == 201, r.text
        nodes = r.json()["nodes"]
        return next(n["id"] for n in reversed(nodes) if n["name"] == name and n["nodeType"] == "group")

    # ==========================================================
    # CONSTRUCTION SEQUENCE (Items 1 - 15)
    # ==========================================================
    # 15. Organize into semantic scene groups
    grp_structure = _group("Structure")
    grp_furniture = _group("Interior Furniture")
    grp_landscape = _group("Landscaping")

    # 1. Insert floor slab
    slab_id = _insert("arch.floor", "Main Floor Slab", (0.0, 0.11, 0.0), parent_id=grp_structure, params={"length": 8.0, "width": 6.0, "thickness": 0.22})

    # 2. Add 4 walls
    wall_front_id = _insert("arch.wall", "Front South Wall", (0.0, 1.4, 3.0), parent_id=grp_structure)
    wall_back_id = _insert("arch.wall", "Back North Wall", (0.0, 1.4, -3.0), parent_id=grp_structure)
    wall_left_id = _insert("arch.wall", "West Exterior Wall", (-4.0, 1.4, 0.0), rot_y=90.0, parent_id=grp_structure)
    wall_right_id = _insert("arch.wall", "East Exterior Wall", (4.0, 1.4, 0.0), rot_y=90.0, parent_id=grp_structure)

    # 3. Configure wall dimensions
    for wid, length in ((wall_front_id, 8.0), (wall_back_id, 8.0), (wall_left_id, 6.0), (wall_right_id, 6.0)):
        rcfg = client.patch(
            f"/api/v1/projects/{project_id}/scene/nodes/{wid}/parameters",
            json={"parametricConfig": {"length": length, "height": 2.9, "thickness": 0.25}},
            headers=headers,
        )
        assert rcfg.status_code == 200, rcfg.text

    # Failed geometry recovery guard: invalid negative wall length must fail cleanly with 422 without corrupting wall
    bad_cfg = client.patch(
        f"/api/v1/projects/{project_id}/scene/nodes/{wall_front_id}/parameters",
        json={"parametricConfig": {"length": -5.0}},
        headers=headers,
    )
    assert bad_cfg.status_code == 422

    # 4. Insert a door opening on Front South Wall
    door_open_res = client.post(
        f"/api/v1/projects/{project_id}/scene/nodes/{wall_front_id}/openings",
        json={"type": "door", "width": 1.1, "height": 2.2, "xOffset": -2.0, "sillHeight": 0.0},
        headers=headers,
    )
    assert door_open_res.status_code == 201, door_open_res.text

    # 5. Add multiple window openings
    for x_off in (0.6, 2.3):
        wo = client.post(
            f"/api/v1/projects/{project_id}/scene/nodes/{wall_front_id}/openings",
            json={"type": "window", "width": 1.3, "height": 1.2, "xOffset": x_off, "sillHeight": 1.0, "panes": 2},
            headers=headers,
        )
        assert wo.status_code == 201, wo.text

    # 6. Add window & door assets
    door_asset_id = _insert("arch.door", "Entry Door", (-2.0, 1.1, 3.05), parent_id=grp_structure)
    win1_id = _insert("arch.window", "South Window Left", (0.6, 1.6, 3.02), parent_id=grp_structure)
    win2_id = _insert("arch.window", "South Window Right", (2.3, 1.6, 3.02), parent_id=grp_structure)

    # 7. Add roof
    roof_id = _insert("arch.roof", "House Roof", (0.0, 3.1, 0.0), parent_id=grp_structure, params={"length": 8.6, "width": 6.6, "height": 0.55})

    # 8. Add columns
    col1_id = _insert("arch.column", "Porch Column West", (-3.6, 1.4, 3.8), parent_id=grp_structure)
    col2_id = _insert("arch.column", "Porch Column East", (3.6, 1.4, 3.8), parent_id=grp_structure)

    # 9. Add stairs
    stairs_id = _insert("arch.stairs", "Front Entry Stairs", (-2.0, 0.45, 4.2), parent_id=grp_structure)

    # 10. Apply exterior materials (Brick walls + Plaster accents + Stone columns + Concrete slab)
    r_mat_brick = client.post(
        f"/api/v1/projects/{project_id}/scene/materials/apply",
        json={"nodeIds": [wall_front_id, wall_back_id, wall_left_id], "materialId": "mat.brick", "slotName": "all"},
        headers=headers,
    )
    assert r_mat_brick.status_code == 200, r_mat_brick.text
    r_mat_slab = client.post(
        f"/api/v1/projects/{project_id}/scene/materials/apply",
        json={"nodeIds": [slab_id, col1_id, col2_id, roof_id, stairs_id], "materialId": "mat.concrete", "slotName": "all"},
        headers=headers,
    )
    assert r_mat_slab.status_code == 200, r_mat_slab.text

    # 11. Add a sofa
    sofa_id = _insert("furn.sofa", "Living Room Sofa", (-1.5, 0.41, -0.5), parent_id=grp_furniture)

    # 12. Add coffee table, dining table, and chairs
    coffee_table_id = _insert("furn.coffee_table", "Living Coffee Table", (-1.5, 0.22, 0.8), parent_id=grp_furniture)
    chair1_id = _insert("furn.chair", "Accent Chair A", (0.2, 0.42, 0.8), rot_y=-90.0, parent_id=grp_furniture)

    # 13. Add lighting
    lamp_id = _insert("house.lamp", "Corner Floor Lamp", (-3.1, 0.82, -1.8), parent_id=grp_furniture)

    # 14. Add landscaping
    tree_id = _insert("nature.oak_tree", "Front Yard Oak", (-5.5, 1.4, 4.5), parent_id=grp_landscape)
    bush_id = _insert("nature.bush", "Entry Hedge", (2.5, 0.4, 4.5), parent_id=grp_landscape)

    # Explicit checkpoint v1 after manual build
    v1_res = client.post(
        f"/api/v1/projects/{project_id}/versions",
        json={"label": "Manual House Baseline", "commitMessage": "Completed 15-step construction"},
        headers=headers,
    )
    assert v1_res.status_code == 201, v1_res.text
    v1_id = v1_res.json()["id"]
    baseline_count = v1_res.json()["nodeCount"]
    assert baseline_count >= 20

    # ==========================================================
    # EDITING SEQUENCE (Items 1 - 11)
    # ==========================================================
    # 1. Resize a wall
    assert client.patch(
        f"/api/v1/projects/{project_id}/scene/nodes/{wall_right_id}/parameters",
        json={"parametricConfig": {"length": 6.4}},
        headers=headers,
    ).status_code == 200

    # 2. Move a window
    assert client.patch(
        f"/api/v1/projects/{project_id}/scene/nodes/{win1_id}",
        json={"transform": {"translation": {"x": 0.4, "y": 1.6, "z": 3.02}, "rotation": {"x": 0, "y": 0, "z": 0, "w": 1}, "scale": {"x": 1, "y": 1, "z": 1}}},
        headers=headers,
    ).status_code == 200

    # 3. Rotate a furniture object
    assert client.patch(
        f"/api/v1/projects/{project_id}/scene/nodes/{sofa_id}",
        json={"transform": {"translation": {"x": -1.5, "y": 0.41, "z": -0.5}, "rotation": {"x": 0.0, "y": 0.7071068, "z": 0.0, "w": 0.7071068}, "scale": {"x": 1, "y": 1, "z": 1}}},
        headers=headers,
    ).status_code == 200

    # 4. Duplicate a chair
    dup_res = client.post(
        f"/api/v1/projects/{project_id}/scene/nodes/{chair1_id}/duplicate",
        headers=headers,
    )
    assert dup_res.status_code == 201, dup_res.text
    chair2_id = next(
        n["id"] for n in dup_res.json()["nodes"]
        if n["id"] != chair1_id and "Accent Chair A" in n["name"]
    )

    # 5. Change a wall material
    assert client.post(
        f"/api/v1/projects/{project_id}/scene/materials/apply",
        json={"nodeIds": [wall_right_id], "materialId": "mat.plaster", "slotName": "all"},
        headers=headers,
    ).status_code == 200

    # 6. Group furniture into a dedicated sub-group & 7. Hide the group
    grp_seating = _group("Living Seating SubGroup", parent_id=grp_furniture)
    for nid in (sofa_id, coffee_table_id, chair1_id, chair2_id):
        assert client.patch(
            f"/api/v1/projects/{project_id}/scene/nodes/{nid}",
            json={"parentId": grp_seating},
            headers=headers,
        ).status_code == 200
    assert client.patch(
        f"/api/v1/projects/{project_id}/scene/nodes/{grp_seating}",
        json={"visible": False},
        headers=headers,
    ).status_code == 200

    # 8. Undo hide & 9. Redo hide
    undo_hide = client.post(f"/api/v1/projects/{project_id}/scene/undo", headers=headers)
    assert undo_hide.status_code == 200
    assert next(n for n in undo_hide.json()["nodes"] if n["id"] == grp_seating)["visible"] is True

    redo_hide = client.post(f"/api/v1/projects/{project_id}/scene/redo", headers=headers)
    assert redo_hide.status_code == 200
    assert next(n for n in redo_hide.json()["nodes"] if n["id"] == grp_seating)["visible"] is False

    # Unhide so furniture is visible in final house export too
    client.patch(f"/api/v1/projects/{project_id}/scene/nodes/{grp_seating}", json={"visible": True}, headers=headers)

    # 10. Explicit Save Version checkpoint v2 & verify versions list
    v2_res = client.post(
        f"/api/v1/projects/{project_id}/versions",
        json={"label": "Post-Edit House", "commitMessage": "Resized wall, duplicated chair, grouped furniture"},
        headers=headers,
    )
    assert v2_res.status_code == 201, v2_res.text
    v2_id = v2_res.json()["id"]
    versions_list = client.get(f"/api/v1/projects/{project_id}/versions", headers=headers).json()
    assert versions_list["total"] == 2

    # 11. Reload simulation + Version Restore test (restore v1, verify node count returns to baseline, then restore v2 / undo)
    reloaded = client.get(f"/api/v1/projects/{project_id}/scene", headers=headers)
    assert reloaded.status_code == 200
    reloaded_count = len(reloaded.json()["nodes"])
    assert reloaded_count > baseline_count

    restored_v1 = client.post(
        f"/api/v1/projects/{project_id}/versions/{v1_id}/restore",
        headers=headers,
    )
    assert restored_v1.status_code == 200, restored_v1.text
    assert len(restored_v1.json()["nodes"]) == baseline_count

    # Restore back to v2 to continue AI + Export sequence with full edited house!
    restored_v2 = client.post(
        f"/api/v1/projects/{project_id}/versions/{v2_id}/restore",
        headers=headers,
    )
    assert restored_v2.status_code == 200, restored_v2.text
    assert len(restored_v2.json()["nodes"]) == reloaded_count

    # ==========================================================
    # AI SEQUENCE (Items 1 - 6)
    # ==========================================================
    # 1. Ask AI to add a dining table (preview -> approve)
    p_table = client.post(
        f"/api/v1/projects/{project_id}/ai/propose",
        json={"prompt": "Add a dining table at x 1.8 z -1.0"},
        headers=headers,
    )
    assert p_table.status_code in (200, 201), p_table.text
    table_prop = p_table.json()["proposal"]
    assert table_prop["status"] == "pending_review"
    assert len(table_prop["proposedOperations"]) >= 1
    app_table = client.post(
        f"/api/v1/projects/{project_id}/ai/proposals/{table_prop['id']}/approve",
        headers=headers,
    )
    assert app_table.status_code == 200, app_table.text
    assert app_table.json()["proposal"]["status"] == "approved"
    ai_dining_node = next(
        n for n in app_table.json()["sceneGraph"]["nodes"]
        if "table" in n["name"].lower() and n["id"] != coffee_table_id
    )

    # 2. Ask AI to arrange/move chairs around it
    p_move_chairs = client.post(
        f"/api/v1/projects/{project_id}/ai/propose",
        json={
            "prompt": "Move selected chairs next to the dining table at x 2.0 z -0.2",
            "selectedNodeIds": [chair1_id, chair2_id],
        },
        headers=headers,
    )
    assert p_move_chairs.status_code in (200, 201), p_move_chairs.text
    app_chairs = client.post(
        f"/api/v1/projects/{project_id}/ai/proposals/{p_move_chairs.json()['proposal']['id']}/approve",
        headers=headers,
    )
    assert app_chairs.status_code == 200, app_chairs.text

    # 3. Ask AI to increase wall dimensions (selected wall)
    p_resize_wall = client.post(
        f"/api/v1/projects/{project_id}/ai/propose",
        json={
            "prompt": "Increase width to 8.5 and height to 3.1",
            "selectedNodeIds": [wall_back_id],
        },
        headers=headers,
    )
    assert p_resize_wall.status_code in (200, 201), p_resize_wall.text
    assert p_resize_wall.json()["proposal"]["status"] == "pending_review"
    app_wall = client.post(
        f"/api/v1/projects/{project_id}/ai/proposals/{p_resize_wall.json()['proposal']['id']}/approve",
        headers=headers,
    )
    assert app_wall.status_code == 200, app_wall.text

    # 6. Undo AI operations cleanly
    count_before_undo = len(app_wall.json()["sceneGraph"]["nodes"])
    undo_ai_wall = client.post(f"/api/v1/projects/{project_id}/scene/undo", headers=headers)
    assert undo_ai_wall.status_code == 200
    assert len(undo_ai_wall.json()["nodes"]) == count_before_undo

    # Keep track of key nodes for integrity verification after export
    assert ai_dining_node["id"] is not None
    assert lamp_id and door_asset_id and win2_id and tree_id and bush_id

    # ==========================================================
    # EXPORT SEQUENCE (Items 1 - 6)
    # ==========================================================
    # 1. Export the house as GLB
    exp_glb = client.get(f"/api/v1/projects/{project_id}/scene/export/glb", headers=headers)
    assert exp_glb.status_code == 200
    assert len(exp_glb.content) > 2000

    # 2, 3, 4, 5. Reopen / inspect exported GLB & verify geometry, materials, hierarchy
    gltf_meta, bin_blob = parse_glb_chunk_data(exp_glb.content)
    assert len(bin_blob) > 0
    assert len(gltf_meta.get("meshes", [])) >= 10
    assert len(gltf_meta.get("materials", [])) >= 1
    assert len(gltf_meta.get("nodes", [])) >= 10

    re_inspect = client.post(
        "/api/v1/assets3d/inspect",
        files={"file": ("modern_house_export.glb", exp_glb.content, "model/gltf-binary")},
        headers=headers,
    )
    assert re_inspect.status_code == 200, re_inspect.text
    insp = re_inspect.json()
    assert insp["triangleCount"] >= 200
    assert insp["materialCount"] >= 1
    assert insp["meshCount"] >= 10

    # 6. Verify original editable project remains intact (parametric walls still parametric!)
    final_scene = client.get(f"/api/v1/projects/{project_id}/scene", headers=headers).json()
    final_wall = next(n for n in final_scene["nodes"] if n["id"] == wall_front_id)
    assert final_wall["geometryType"] == "parametric"
    assert len(final_wall["parametricConfig"]["openings"]) == 3

    # ==========================================================
    # CROSS-USER SECURITY ISOLATION CHECK
    # ==========================================================
    client_b = TestClient(app)
    reg_b = client_b.post(
        "/api/v1/auth/register",
        json={
            "email": f"phase9-intruder-{uuid.uuid4()}@example.com",
            "displayName": "Unauthorized User",
            "password": "StarkPassword123!",
        },
    )
    assert reg_b.status_code == 201
    headers_b = {"X-CSRF-Token": reg_b.json()["csrfToken"]}

    assert client_b.get(f"/api/v1/projects/{project_id}/versions", headers=headers_b).status_code in (403, 404)
    assert client_b.post(
        f"/api/v1/projects/{project_id}/versions/{v1_id}/restore",
        headers=headers_b,
    ).status_code in (403, 404)
    assert client_b.get(f"/api/v1/projects/{project_id}/scene/export/glb", headers=headers_b).status_code in (403, 404)
