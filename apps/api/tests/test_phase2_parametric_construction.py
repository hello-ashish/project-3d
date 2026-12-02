from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.db.session import check_database_health
from app.main import app
from app.services.mesh_texturing import parse_glb_chunk_data


def _db_available() -> bool:
    ok, _, _ = check_database_health()
    return ok


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL is not reachable")
def test_phase2_primitives_parametric_construction_wall_openings_and_validation() -> None:
    client = TestClient(app)
    email = f"phase2-param-{uuid.uuid4()}@example.com"
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "displayName": "Parametric Builder",
            "password": "StarkPassword123!",
        },
    )
    assert reg.status_code == 201
    headers = {"X-CSRF-Token": reg.json()["csrfToken"]}

    proj_res = client.post(
        "/api/v1/projects",
        json={
            "name": "Phase2 Parametric Construction",
            "description": "Manual parametric build test",
            "category": "building",
            "unitSystem": "meter",
        },
        headers=headers,
    )
    assert proj_res.status_code == 201
    project_id = proj_res.json()["project"]["id"]

    # Fetch all library items to locate primitives and architectural assets
    lib_res = client.get("/api/v1/library/assets", params={"page_size": 100})
    assert lib_res.status_code == 200
    by_slug = {item["slug"]: item for item in lib_res.json()["items"]}

    # Verify all 13 basic primitives & 9 parametric architectural components exist cleanly
    required_slugs = {
        "shape.cube",
        "shape.cuboid",
        "shape.sphere",
        "shape.cylinder",
        "shape.cone",
        "shape.torus",
        "shape.plane",
        "shape.pyramid",
        "shape.prism",
        "shape.rect_prism",
        "shape.capsule",
        "shape.wedge",
        "shape.polygon_extrusion",
        "arch.wall",
        "arch.floor",
        "arch.roof",
        "arch.door",
        "arch.window",
        "arch.column",
        "arch.beam",
        "arch.stairs",
        "arch.railing",
    }
    assert required_slugs.issubset(by_slug.keys())
    assert by_slug["shape.cube"]["assetType"] == "primitive"
    assert by_slug["arch.wall"]["assetType"] == "parametric"

    # 1 & 2. Insert a Cube and change its dimensions
    cube_ins = client.post(
        f"/api/v1/projects/{project_id}/scene/instances",
        json={"assetId": by_slug["shape.cube"]["id"]},
        headers=headers,
    )
    assert cube_ins.status_code == 201
    cube_id = cube_ins.json()["insertedNodeId"]

    cube_upd = client.patch(
        f"/api/v1/projects/{project_id}/scene/nodes/{cube_id}/parameters",
        json={"parametricConfig": {"width": 2.4, "height": 1.6, "depth": 1.2, "segments": 2}},
        headers=headers,
    )
    assert cube_upd.status_code == 200
    cube_node = next(n for n in cube_upd.json()["nodes"] if n["id"] == cube_id)
    assert cube_node["parametricConfig"]["width"] == pytest.approx(2.4, abs=1e-3)
    assert abs(cube_node["bounds"]["max"]["x"] - cube_node["bounds"]["min"]["x"]) == pytest.approx(2.4, abs=1e-3)

    # 3 & 4. Insert a Cylinder and change its height and radius
    cyl_ins = client.post(
        f"/api/v1/projects/{project_id}/scene/instances",
        json={"assetId": by_slug["shape.cylinder"]["id"]},
        headers=headers,
    )
    assert cyl_ins.status_code == 201
    cyl_id = cyl_ins.json()["insertedNodeId"]

    cyl_upd = client.patch(
        f"/api/v1/projects/{project_id}/scene/nodes/{cyl_id}/parameters",
        json={"parametricConfig": {"radiusTop": 0.9, "radiusBottom": 0.9, "height": 3.0, "radialSegments": 32}},
        headers=headers,
    )
    assert cyl_upd.status_code == 200
    cyl_node = next(n for n in cyl_upd.json()["nodes"] if n["id"] == cyl_id)
    assert cyl_node["parametricConfig"]["height"] == pytest.approx(3.0, abs=1e-3)
    assert abs(cyl_node["bounds"]["max"]["x"] - cyl_node["bounds"]["min"]["x"]) == pytest.approx(1.8, abs=0.05)

    # 5 & 6. Insert a Wall and modify height & thickness
    wall_ins = client.post(
        f"/api/v1/projects/{project_id}/scene/instances",
        json={"assetId": by_slug["arch.wall"]["id"]},
        headers=headers,
    )
    assert wall_ins.status_code == 201
    wall_id = wall_ins.json()["insertedNodeId"]

    wall_upd = client.patch(
        f"/api/v1/projects/{project_id}/scene/nodes/{wall_id}/parameters",
        json={"parametricConfig": {"length": 5.0, "height": 3.2, "thickness": 0.30}},
        headers=headers,
    )
    assert wall_upd.status_code == 200
    wall_node = next(n for n in wall_upd.json()["nodes"] if n["id"] == wall_id)
    assert wall_node["parametricConfig"]["length"] == pytest.approx(5.0, abs=1e-3)
    assert wall_node["parametricConfig"]["thickness"] == pytest.approx(0.30, abs=1e-3)

    # 5b. Validation failures reject cleanly with 422
    bad_wall = client.patch(
        f"/api/v1/projects/{project_id}/scene/nodes/{wall_id}/parameters",
        json={"parametricConfig": {"length": -3.0}},
        headers=headers,
    )
    assert bad_wall.status_code == 422

    bad_window = client.post(
        f"/api/v1/projects/{project_id}/scene/nodes/{wall_id}/openings",
        json={"type": "window", "width": 6.5, "height": 1.2, "xOffset": 0.0, "sillHeight": 0.9},
        headers=headers,
    )
    assert bad_window.status_code == 422

    # 7 & 8. Insert real Window + Door openings into the wall & inspect GLB geometry
    win_op = client.post(
        f"/api/v1/projects/{project_id}/scene/nodes/{wall_id}/openings",
        json={"type": "window", "width": 1.4, "height": 1.2, "xOffset": -1.1, "sillHeight": 1.0, "panes": 2},
        headers=headers,
    )
    assert win_op.status_code == 201

    door_op = client.post(
        f"/api/v1/projects/{project_id}/scene/nodes/{wall_id}/openings",
        json={"type": "door", "width": 1.0, "height": 2.2, "xOffset": 1.2, "sillHeight": 0.0},
        headers=headers,
    )
    assert door_op.status_code == 201
    wall_with_openings = next(n for n in door_op.json()["nodes"] if n["id"] == wall_id)
    assert len(wall_with_openings["parametricConfig"]["openings"]) == 2

    # Verify wall GLB genuinely contains WallStructure + OpeningFrames + WindowGlazing + DoorLeaf
    wall_rep_id = wall_with_openings["representationId"]
    glb_dl = client.get(f"/api/v1/projects/{project_id}/representations/{wall_rep_id}/content")
    assert glb_dl.status_code == 200
    gltf, _ = parse_glb_chunk_data(glb_dl.content)
    mat_names = {m.get("name") for m in gltf.get("materials") or []}
    assert "glass" in mat_names
    assert "wood" in mat_names
    assert len(gltf["meshes"][0]["primitives"]) >= 4  # Carved wall cells + frames + glazing + door leaf

    # 9. Insert standalone Door
    door_ins = client.post(
        f"/api/v1/projects/{project_id}/scene/instances",
        json={"assetId": by_slug["arch.door"]["id"], "parametricConfig": {"width": 1.1, "height": 2.2, "openingDirection": "outward_left"}},
        headers=headers,
    )
    assert door_ins.status_code == 201

    # 10. Generate a Gable Roof
    roof_ins = client.post(
        f"/api/v1/projects/{project_id}/scene/instances",
        json={"assetId": by_slug["arch.roof"]["id"]},
        headers=headers,
    )
    assert roof_ins.status_code == 201
    roof_id = roof_ins.json()["insertedNodeId"]
    roof_upd = client.patch(
        f"/api/v1/projects/{project_id}/scene/nodes/{roof_id}/parameters",
        json={"parametricConfig": {"roofType": "gable", "width": 6.0, "length": 4.0, "slope": 30.0, "overhang": 0.4}},
        headers=headers,
    )
    assert roof_upd.status_code == 200
    roof_node = next(n for n in roof_upd.json()["nodes"] if n["id"] == roof_id)
    assert roof_node["parametricConfig"]["roofType"] == "gable"
    assert abs(roof_node["bounds"]["max"]["y"] - roof_node["bounds"]["min"]["y"]) > 1.5

    # 11. Create Stairs with specified number of steps
    stairs_ins = client.post(
        f"/api/v1/projects/{project_id}/scene/instances",
        json={"assetId": by_slug["arch.stairs"]["id"]},
        headers=headers,
    )
    assert stairs_ins.status_code == 201
    stairs_id = stairs_ins.json()["insertedNodeId"]
    stairs_upd = client.patch(
        f"/api/v1/projects/{project_id}/scene/nodes/{stairs_id}/parameters",
        json={"parametricConfig": {"totalHeight": 2.4, "width": 1.3, "steps": 12, "treadDepth": 0.30}},
        headers=headers,
    )
    assert stairs_upd.status_code == 200
    stairs_node = next(n for n in stairs_upd.json()["nodes"] if n["id"] == stairs_id)
    assert stairs_node["parametricConfig"]["steps"] == 12
    assert stairs_node["parametricConfig"]["riserHeight"] == pytest.approx(0.2, abs=1e-4)
    assert abs(stairs_node["bounds"]["max"]["z"] - stairs_node["bounds"]["min"]["z"]) == pytest.approx(3.6, abs=1e-3)

    # 12 & 13. Reload scene & verify all parameters and representations persist + Undo/Redo works
    reloaded = client.get(f"/api/v1/projects/{project_id}/scene")
    assert reloaded.status_code == 200
    rel_nodes = {n["id"]: n for n in reloaded.json()["nodes"]}
    assert rel_nodes[cube_id]["parametricConfig"]["width"] == pytest.approx(2.4, abs=1e-3)
    assert len(rel_nodes[wall_id]["parametricConfig"]["openings"]) == 2
    assert rel_nodes[roof_id]["parametricConfig"]["slope"] == pytest.approx(30.0, abs=1e-3)
    assert rel_nodes[stairs_id]["parametricConfig"]["steps"] == 12

    # Undo last stairs edit -> returns steps to default (10)
    undo_res = client.post(f"/api/v1/projects/{project_id}/scene/undo", headers=headers)
    assert undo_res.status_code == 200
    undone_stairs = next(n for n in undo_res.json()["nodes"] if n["id"] == stairs_id)
    assert undone_stairs["parametricConfig"]["steps"] == 10
