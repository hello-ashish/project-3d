from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.db.session import check_database_health
from app.main import app
from app.services.mesh_texturing import parse_glb_chunk_data

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _db_available() -> bool:
    ok, _, _ = check_database_health()
    return ok


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL is not reachable")
def test_phase5_material_library_pbr_maps_slots_palettes_glb_export_and_undo() -> None:
    client = TestClient(app)
    email = f"phase5-mats-{uuid.uuid4()}@example.com"
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "displayName": "Material Artist",
            "password": "StarkPassword123!",
        },
    )
    assert reg.status_code == 201
    headers = {"X-CSRF-Token": reg.json()["csrfToken"]}

    proj = client.post(
        "/api/v1/projects",
        json={
            "name": "Phase5 Material Studio",
            "description": "PBR materials, UV mapping, palettes, and GLB export preservation",
            "category": "interior",
            "unitSystem": "meter",
        },
        headers=headers,
    )
    assert proj.status_code == 201
    project_id = proj.json()["project"]["id"]

    # 1. Open Materials library -> verify 7 categories, thumbnails, and PBR maps
    mats_resp = client.get("/api/v1/materials")
    assert mats_resp.status_code == 200
    mats_data = mats_resp.json()
    cat_ids = {c["id"] for c in mats_data["categories"]}
    assert cat_ids == {"construction", "wood", "metal", "glass", "fabrics", "natural", "colors"}
    assert mats_data["total"] >= 30

    wood_search = client.get("/api/v1/materials", params={"q": "oak"}).json()["items"]
    assert any(m["id"] == "mat.light_oak" for m in wood_search)
    concrete_search = client.get("/api/v1/materials", params={"category": "construction", "q": "concrete"}).json()["items"]
    assert any(m["id"] == "mat.concrete" for m in concrete_search)

    # Thumbnail SVG + 4 PBR PNG maps
    thumb_resp = client.get("/api/v1/materials/mat.light_oak/thumbnail")
    assert thumb_resp.status_code == 200
    assert "image/svg+xml" in thumb_resp.headers["content-type"]
    assert b"<svg" in thumb_resp.content

    for map_type in ("albedo", "normal", "roughness", "ao"):
        m_resp = client.get(f"/api/v1/materials/mat.light_oak/maps/{map_type}")
        assert m_resp.status_code == 200
        assert m_resp.headers["content-type"] == "image/png"
        assert m_resp.content.startswith(PNG_SIGNATURE)
        assert len(m_resp.content) > 500

    # 2. Insert table, window, wall, and two primitives for multi-select material testing
    assets = client.get("/api/v1/library/assets", params={"page_size": 100}).json()["items"]
    by_slug = {a["slug"]: a for a in assets}

    def _insert(slug: str, name: str, pos_x: float) -> str:
        res = client.post(
            f"/api/v1/projects/{project_id}/scene/instances",
            json={
                "assetId": by_slug[slug]["id"],
                "name": name,
                "position": {"x": pos_x, "y": 0.5, "z": 0.0},
            },
            headers=headers,
        )
        assert res.status_code == 201
        return res.json()["insertedNodeId"]

    table_id = _insert("furn.table", "Oak Dining Table", 0.0)
    window_id = _insert("arch.window", "Glass Window", 3.0)
    wall_id = _insert("arch.wall", "Accent Wall", 6.0)
    cube_id = _insert("shape.cube", "Metal Cube A", -3.0)
    cyl_id = _insert("shape.cylinder", "Metal Cylinder B", -5.0)

    # 3. Apply Light Oak wood material onto table
    r_oak = client.post(
        f"/api/v1/projects/{project_id}/scene/materials/apply",
        json={"nodeIds": [table_id], "materialId": "mat.light_oak", "slotName": "all"},
        headers=headers,
    )
    assert r_oak.status_code == 200
    table_node = next(n for n in r_oak.json()["nodes"] if n["id"] == table_id)
    assert table_node["materialOverrides"]["materialId"] == "mat.light_oak"
    assert table_node["materialOverrides"]["materialName"] == "Light Oak"

    # 4. Apply Clear Glass onto window (including specific slot override check)
    r_glass = client.post(
        f"/api/v1/projects/{project_id}/scene/materials/apply",
        json={"nodeIds": [window_id], "materialId": "mat.clear_glass", "slotName": "all"},
        headers=headers,
    )
    assert r_glass.status_code == 200
    win_node = next(n for n in r_glass.json()["nodes"] if n["id"] == window_id)
    assert win_node["materialOverrides"]["materialId"] == "mat.clear_glass"
    assert win_node["materialOverrides"]["opacity"] < 0.6

    # 5. Customize wall base color, roughness, metallic, UV scale & rotation
    r_wall = client.post(
        f"/api/v1/projects/{project_id}/scene/materials/apply",
        json={
            "nodeIds": [wall_id],
            "materialId": "mat.brick",
            "slotName": "all",
            "overrides": {
                "baseColorHex": "#224466",
                "roughness": 0.35,
                "metallic": 0.45,
                "uvScale": [2.5, 2.5],
                "uvRotationDeg": 45,
                "wrapMode": "mirrored",
            },
        },
        headers=headers,
    )
    assert r_wall.status_code == 200
    wall_node = next(n for n in r_wall.json()["nodes"] if n["id"] == wall_id)
    assert wall_node["materialOverrides"]["baseColorHex"] == "#224466"
    assert wall_node["materialOverrides"]["roughness"] == 0.35
    assert wall_node["materialOverrides"]["metallic"] == 0.45
    assert wall_node["materialOverrides"]["uvScale"] == [2.5, 2.5]
    assert wall_node["materialOverrides"]["uvRotationDeg"] == 45

    # 6. Apply material to multiple selected objects simultaneously
    r_multi = client.post(
        f"/api/v1/projects/{project_id}/scene/materials/apply",
        json={"nodeIds": [cube_id, cyl_id], "materialId": "mat.stainless_steel", "slotName": "all"},
        headers=headers,
    )
    assert r_multi.status_code == 200
    nodes_by_id = {n["id"]: n for n in r_multi.json()["nodes"]}
    assert nodes_by_id[cube_id]["materialOverrides"]["materialId"] == "mat.stainless_steel"
    assert nodes_by_id[cyl_id]["materialOverrides"]["materialId"] == "mat.stainless_steel"
    assert nodes_by_id[cube_id]["materialOverrides"]["metallic"] >= 0.85

    # 7. Save custom color swatches & named project palette -> verify persistence
    pal_save = client.post(
        f"/api/v1/projects/{project_id}/palettes",
        json={
            "customColors": ["#224466", "#f59e0b"],
            "palettes": [
                {"id": "pal-custom-1", "name": "Architectural Loft", "colors": ["#224466", "#c2945c", "#e2e8f0"]}
            ],
        },
        headers=headers,
    )
    assert pal_save.status_code == 200
    pal_get = client.get(f"/api/v1/projects/{project_id}/palettes")
    assert pal_get.status_code == 200
    assert "#224466" in pal_get.json()["customColors"]
    assert pal_get.json()["palettes"][0]["name"] == "Architectural Loft"

    # 8. Export combined GLB & verify customized PBR materials and extras are baked
    glb_resp = client.get(f"/api/v1/projects/{project_id}/scene/export/glb")
    assert glb_resp.status_code == 200
    assert glb_resp.content[:4] == b"glTF"
    gltf, _ = parse_glb_chunk_data(glb_resp.content)
    exported_mats = gltf.get("materials") or []
    assert any(
        abs((m.get("pbrMetallicRoughness") or {}).get("metallicFactor", 0) - 0.45) < 0.02
        and abs((m.get("pbrMetallicRoughness") or {}).get("roughnessFactor", 0) - 0.35) < 0.02
        and (m.get("extras") or {}).get("starkMaterialOverride", {}).get("uvScale") == [2.5, 2.5]
        for m in exported_mats
    )
    assert any(
        m.get("alphaMode") == "BLEND"
        and ((m.get("pbrMetallicRoughness") or {}).get("baseColorFactor") or [1, 1, 1, 1])[3] < 0.5
        for m in exported_mats
    )

    # 9. Reload scene & verify persistence
    reloaded = client.get(f"/api/v1/projects/{project_id}/scene").json()
    reloaded_by_id = {n["id"]: n for n in reloaded["nodes"]}
    assert reloaded_by_id[wall_id]["materialOverrides"]["baseColorHex"] == "#224466"
    assert reloaded_by_id[table_id]["materialOverrides"]["materialId"] == "mat.light_oak"

    # 10. Undo batch material apply & restore original on wall
    undo_resp = client.post(f"/api/v1/projects/{project_id}/scene/undo", headers=headers)
    assert undo_resp.status_code == 200
    undo_by_id = {n["id"]: n for n in undo_resp.json()["nodes"]}
    assert undo_by_id[cube_id]["materialOverrides"] is None
    assert undo_by_id[cyl_id]["materialOverrides"] is None

    restore_resp = client.post(
        f"/api/v1/projects/{project_id}/scene/materials/apply",
        json={"nodeIds": [wall_id], "restoreOriginal": True},
        headers=headers,
    )
    assert restore_resp.status_code == 200
    wall_restored = next(n for n in restore_resp.json()["nodes"] if n["id"] == wall_id)
    assert wall_restored["materialOverrides"] is None
