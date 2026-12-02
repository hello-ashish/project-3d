from __future__ import annotations

import math
import uuid

import pytest
from fastapi.testclient import TestClient

from app.db.session import check_database_health
from app.main import app
from app.services.scene_bounds import compute_transformed_world_bounds


def _db_available() -> bool:
    ok, _, _ = check_database_health()
    return ok


def test_compute_transformed_world_bounds_handles_translation_rotation_scale() -> None:
    local = {
        "min": {"x": -2.0, "y": -0.1, "z": -1.0},
        "max": {"x": 2.0, "y": 0.1, "z": 1.0},
    }
    # Rotate +90 deg around Y (swaps X half-extent 2.0 with Z half-extent 1.0) + scale Y*3 + shift
    half = math.sqrt(0.5)
    xf = {
        "translation": {"x": 5.0, "y": 1.0, "z": -2.0},
        "rotation": {"x": 0.0, "y": half, "z": 0.0, "w": half},
        "scale": {"x": 1.0, "y": 3.0, "z": 1.0},
    }
    world = compute_transformed_world_bounds(local, xf)
    assert world is not None
    assert world["min"]["x"] == pytest.approx(4.0, abs=1e-3)
    assert world["max"]["x"] == pytest.approx(6.0, abs=1e-3)
    assert world["min"]["y"] == pytest.approx(0.7, abs=1e-3)
    assert world["max"]["y"] == pytest.approx(1.3, abs=1e-3)
    assert world["min"]["z"] == pytest.approx(-4.0, abs=1e-3)
    assert world["max"]["z"] == pytest.approx(0.0, abs=1e-3)


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL is not reachable")
def test_transform_parametric_duplicate_floor_and_undo_keep_bounds_synced() -> None:
    client = TestClient(app)
    email = f"bounds-sync-{uuid.uuid4()}@example.com"
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "displayName": "Interaction Verifier",
            "password": "StarkPassword123!",
        },
    )
    assert reg.status_code == 201
    headers = {"X-CSRF-Token": reg.json()["csrfToken"]}

    proj_res = client.post(
        "/api/v1/projects",
        json={
            "name": "Bounds & Transform Sync Test",
            "description": "Tests B-H backend bounds consistency",
            "category": "building",
            "unitSystem": "meter",
        },
        headers=headers,
    )
    assert proj_res.status_code == 201
    project_id = proj_res.json()["project"]["id"]

    lib = client.get("/api/v1/library/assets", params={"page_size": 100})
    assert lib.status_code == 200
    by_slug = {it["slug"]: it for it in lib.json()["items"]}
    floor_asset = by_slug["arch.floor"]

    # Verify GLB thumbnail/model endpoint returns valid GLB binary
    model_res = client.get(f"/api/v1/library/assets/{floor_asset['id']}/model?lod=low")
    assert model_res.status_code == 200
    assert model_res.content[:4] == b"glTF"

    # Insert Floor Slab
    inst = client.post(
        f"/api/v1/projects/{project_id}/scene/instances",
        json={"assetId": floor_asset["id"], "position": {"x": 0.0, "y": 0.11, "z": 0.0}},
        headers=headers,
    )
    assert inst.status_code == 201
    node_id = inst.json()["insertedNodeId"]
    node = next(n for n in inst.json()["sceneGraph"]["nodes"] if n["id"] == node_id)
    assert node["bounds"]["max"]["x"] == pytest.approx(2.2, abs=0.05)

    # Rotate 90 deg and move via PATCH node transform -> bounds MUST recompute cleanly
    half = math.sqrt(0.5)
    patch_res = client.patch(
        f"/api/v1/projects/{project_id}/scene/nodes/{node_id}",
        json={
            "transform": {
                "translation": {"x": 3.0, "y": 0.5, "z": -1.0},
                "rotation": {"x": 0.0, "y": half, "z": 0.0, "w": half},
                "scale": {"x": 1.0, "y": 1.0, "z": 1.0},
            }
        },
        headers=headers,
    )
    assert patch_res.status_code == 200
    moved = next(n for n in patch_res.json()["nodes"] if n["id"] == node_id)
    # Rotating 4.4 x 3.4 slab by 90 deg swaps X and Z extents cleanly around (3, 0.5, -1)
    assert (moved["bounds"]["max"]["x"] - moved["bounds"]["min"]["x"]) == pytest.approx(3.4, abs=0.05)
    assert (moved["bounds"]["max"]["z"] - moved["bounds"]["min"]["z"]) == pytest.approx(4.4, abs=0.05)
    assert moved["bounds"]["min"]["x"] == pytest.approx(3.0 - 1.7, abs=0.05)

    # Atomic parametric resize + transform scale reset in ONE request
    param_res = client.patch(
        f"/api/v1/projects/{project_id}/scene/nodes/{node_id}/parameters",
        json={
            "parametricConfig": {"length": 6.0, "width": 2.0, "thickness": 0.4},
            "transform": {
                "translation": {"x": 3.0, "y": 0.2, "z": -1.0},
                "rotation": {"x": 0.0, "y": half, "z": 0.0, "w": half},
                "scale": {"x": 1.0, "y": 1.0, "z": 1.0},
            },
        },
        headers=headers,
    )
    assert param_res.status_code == 200
    resized = next(n for n in param_res.json()["nodes"] if n["id"] == node_id)
    assert (resized["bounds"]["max"]["x"] - resized["bounds"]["min"]["x"]) == pytest.approx(2.0, abs=0.05)
    assert (resized["bounds"]["max"]["z"] - resized["bounds"]["min"]["z"]) == pytest.approx(6.0, abs=0.05)
    assert resized["bounds"]["min"]["y"] == pytest.approx(0.0, abs=0.05)

    # Duplicate shifts bounds accurately
    dup_res = client.post(
        f"/api/v1/projects/{project_id}/scene/nodes/{node_id}/duplicate",
        json={"offset": {"x": 2.5, "y": 0.0, "z": 0.0}},
        headers=headers,
    )
    assert dup_res.status_code == 201
    assert len(dup_res.json()["nodes"]) >= 2
    dup_node = next(n for n in dup_res.json()["nodes"] if n["id"] != node_id and n["name"].endswith("(Copy)"))
    assert dup_node["transform"]["translation"]["x"] == pytest.approx(5.5, abs=0.02)
    assert dup_node["bounds"]["min"]["x"] == pytest.approx(5.5 - 1.0, abs=0.05)

    # Undo duplicate, undo atomic resize -> reverts both dimensions AND transform in 1 step!
    u1 = client.post(f"/api/v1/projects/{project_id}/scene/undo", headers=headers)
    assert u1.status_code == 200
    u2 = client.post(f"/api/v1/projects/{project_id}/scene/undo", headers=headers)
    assert u2.status_code == 200
    reverted = next(n for n in u2.json()["nodes"] if n["id"] == node_id)
    assert (reverted["bounds"]["max"]["z"] - reverted["bounds"]["min"]["z"]) == pytest.approx(4.4, abs=0.05)

    r1 = client.post(f"/api/v1/projects/{project_id}/scene/redo", headers=headers)
    assert r1.status_code == 200
    redone = next(n for n in r1.json()["nodes"] if n["id"] == node_id)
    assert (redone["bounds"]["max"]["z"] - redone["bounds"]["min"]["z"]) == pytest.approx(6.0, abs=0.05)

    # Measurements endpoint must work cleanly on GLB representations (never fail as invalid PLY)
    rep_id = redone["representationId"]
    meas_res = client.get(f"/api/v1/projects/{project_id}/representations/{rep_id}/measurements")
    assert meas_res.status_code == 200, meas_res.text
    meas_data = meas_res.json()
    assert meas_data["triangleCount"] > 0
    assert meas_data["surfaceArea"] > 0
    assert meas_data["scaleStatus"] == "calibrated"

    # geometry/edit duplicate must preserve assetDefinitionId and parametricConfig
    geo_dup = client.post(
        f"/api/v1/projects/{project_id}/scene/geometry/edit",
        json={"operation": "duplicate", "nodeId": node_id, "newName": "Geo Dup Slab"},
        headers=headers,
    )
    assert geo_dup.status_code == 200, geo_dup.text
    gdup_node = next(n for n in geo_dup.json()["nodes"] if n["name"] == "Geo Dup Slab")
    assert gdup_node["assetDefinitionId"] == floor_asset["id"]
    assert gdup_node["geometryType"] == "parametric"
    assert gdup_node["parametricConfig"] is not None
