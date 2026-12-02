from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.db.session import check_database_health
from app.main import app
from app.services.mesh_texturing import parse_glb_chunk_data
from app.services.model_lod_builder import inspect_glb_quality


def _db_available() -> bool:
    ok, _, _ = check_database_health()
    return ok


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL is not reachable")
def test_phase4_real_world_model_library_variants_lod_export_and_licenses() -> None:
    client = TestClient(app)
    email = f"phase4-models-{uuid.uuid4()}@example.com"
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "displayName": "Model Curator",
            "password": "StarkPassword123!",
        },
    )
    assert reg.status_code == 201
    headers = {"X-CSRF-Token": reg.json()["csrfToken"]}

    proj = client.post(
        "/api/v1/projects",
        json={
            "name": "Phase4 Real-World Models Showcase",
            "description": "Mixed interior + outdoor + vehicle + appliance scene",
            "category": "building",
            "unitSystem": "meter",
        },
        headers=headers,
    )
    assert proj.status_code == 201
    project_id = proj.json()["project"]["id"]

    # 1. Browse categories & verify complete curated model collection
    cats = client.get("/api/v1/library/categories").json()["categories"]
    furn_cat = next(c for c in cats if c["id"] == "furniture")
    furn_subs = {s["id"] for s in furn_cat["subcategories"]}
    assert {"living_room", "bedroom", "kitchen", "bathroom", "office"}.issubset(furn_subs)

    all_assets = client.get("/api/v1/library/assets", params={"page_size": 100}).json()["items"]
    by_slug = {a["slug"]: a for a in all_assets}

    expected_models = {
        # Living room
        "furn.sofa", "furn.armchair", "furn.coffee_table", "house.television",
        "furn.tv_cabinet", "furn.shelves", "house.lamp", "furn.rug", "nature.plant",
        # Bedroom
        "furn.single_bed", "furn.bed", "furn.pillow", "furn.mattress",
        "furn.wardrobe", "furn.bedside_table", "furn.dressing_table", "furn.mirror",
        # Kitchen
        "house.refrigerator", "house.oven", "furn.kitchen_cabinet",
        "furn.kitchen_sink", "house.stove", "furn.table", "furn.dining_chair",
        # Bathroom
        "house.toilet", "house.bathtub", "house.shower", "house.washbasin", "furn.bathroom_cabinet",
        # Office
        "furn.desk", "furn.office_chair", "house.monitor", "furn.filing_cabinet",
        # Architecture extras
        "arch.sliding_door", "arch.arched_window", "arch.decorative_panel", "arch.fence",
        # Outdoor
        "nature.tree", "nature.oak_tree", "nature.bush", "furn.outdoor_bench",
        "outdoor.street_light", "nature.rock",
        # Vehicles
        "veh.car", "veh.suv", "veh.pickup_truck", "veh.motorcycle", "veh.bicycle",
        # Machines
        "mach.motor", "mach.gear", "mach.industrial_fan", "mach.industrial_frame",
        "mach.pipe", "mach.industrial_unit",
    }
    assert expected_models.issubset(by_slug.keys())

    # 12. Verify license metadata & GLB quality across diverse models
    for check_slug in ("furn.sofa", "furn.office_chair", "house.refrigerator", "nature.oak_tree", "veh.pickup_truck", "house.lamp"):
        asset = by_slug[check_slug]
        assert asset["licenseId"]
        assert asset["licenseInfo"]["commercialAllowed"] is True
        high_glb = client.get(f"/api/v1/library/assets/{asset['id']}/model", params={"lod": "high"})
        assert high_glb.status_code == 200
        qual = inspect_glb_quality(high_glb.content)
        assert qual["validGlb"] is True
        assert qual["hasNormals"] is True
        assert qual["hasUvs"] is True
        assert qual["materialCount"] >= 1

    # Verify LOD reduction on curved high-poly model (oak_tree / car)
    oak = by_slug["nature.oak_tree"]
    oak_high = inspect_glb_quality(client.get(f"/api/v1/library/assets/{oak['id']}/model?lod=high").content)
    oak_low = inspect_glb_quality(client.get(f"/api/v1/library/assets/{oak['id']}/model?lod=low").content)
    assert oak_low["validGlb"] is True
    assert oak_low["triangleCount"] <= oak_high["triangleCount"]

    # 2, 3, 4, 5, 6, 9. Insert Sofa (variant), distinct Chairs, Refrigerator, Tree (variant + LOD), Vehicle
    inserted_ids: list[str] = []
    insert_specs = [
        {"assetId": by_slug["furn.sofa"]["id"], "variantId": "warm_sand", "position": {"x": 0.0, "y": 0.41, "z": 0.0}},
        {"assetId": by_slug["furn.chair"]["id"], "variantId": "navy", "position": {"x": -2.2, "y": 0.42, "z": 0.0}},
        {"assetId": by_slug["furn.dining_chair"]["id"], "position": {"x": -3.2, "y": 0.45, "z": 0.0}},
        {"assetId": by_slug["furn.office_chair"]["id"], "position": {"x": -4.2, "y": 0.52, "z": 0.0}},
        {"assetId": by_slug["house.refrigerator"]["id"], "position": {"x": 2.5, "y": 0.925, "z": -1.5}},
        {"assetId": by_slug["nature.oak_tree"]["id"], "variantId": "autumn", "lod": "medium", "position": {"x": 6.0, "y": 2.4, "z": 3.0}},
        {"assetId": by_slug["veh.pickup_truck"]["id"], "position": {"x": -5.5, "y": 0.91, "z": 5.5}},
        {"assetId": by_slug["house.lamp"]["id"], "variantId": "arc", "position": {"x": 1.6, "y": 0.825, "z": 0.4}},
    ]
    for spec in insert_specs:
        r = client.post(f"/api/v1/projects/{project_id}/scene/instances", json=spec, headers=headers)
        assert r.status_code == 201
        inserted_ids.append(r.json()["insertedNodeId"])

    sofa_node_id = inserted_ids[0]
    truck_node_id = inserted_ids[6]

    # 7 & 8. Change scale on Sofa & Rotate Pickup Truck
    up_res = client.patch(
        f"/api/v1/projects/{project_id}/scene/nodes/{sofa_node_id}",
        json={
            "transform": {
                "translation": {"x": 0.0, "y": 0.41, "z": 0.0},
                "rotation": {"x": 0.0, "y": 0.707107, "z": 0.0, "w": 0.707107},
                "scale": {"x": 1.15, "y": 1.0, "z": 1.05},
            }
        },
        headers=headers,
    )
    assert up_res.status_code == 200

    # 10. Reload and verify all objects & transforms persist
    rel = client.get(f"/api/v1/projects/{project_id}/scene")
    assert rel.status_code == 200
    rel_nodes = {n["id"]: n for n in rel.json()["nodes"]}
    for nid in inserted_ids:
        assert nid in rel_nodes
    assert rel_nodes[sofa_node_id]["transform"]["scale"]["x"] == pytest.approx(1.15, abs=1e-4)
    assert rel_nodes[truck_node_id]["transform"]["translation"]["z"] == pytest.approx(5.5, abs=1e-4)

    # 11. Export mixed-model scene to combined .glb and validate output
    exp = client.get(f"/api/v1/projects/{project_id}/scene/export/glb")
    assert exp.status_code == 200
    assert exp.content[:4] == b"glTF"
    gltf_out, _ = parse_glb_chunk_data(exp.content)
    assert len(gltf_out.get("nodes") or []) >= len(insert_specs)
    assert len(gltf_out.get("materials") or []) >= 6
