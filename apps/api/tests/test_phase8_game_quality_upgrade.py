from __future__ import annotations

import uuid

import numpy as np
import open3d as o3d
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.db.models import AssetModel, RepresentationModel, SceneModel, UserModel
from app.db.session import check_database_health, get_session_factory
from app.main import app
from app.services.architectural_components import (
    apply_material_to_glb,
    build_parametric_component_glb,
    extract_architectural_components_from_mesh,
    glb_bytes_to_o3d_mesh,
)
from app.services.mesh_texturing import (
    bake_open3d_mesh_to_textured_glb,
    export_scene_hierarchy_to_glb,
    parse_glb_chunk_data,
)
from app.services.storage import get_storage_adapter


def _db_available() -> bool:
    ok, _, _ = check_database_health()
    return ok


def _build_multi_part_building_o3d_mesh() -> o3d.geometry.TriangleMesh:
    """Create a multi-part building mesh (terrain slab + walls + pitched roof) with realistic vertex colors."""
    terrain = o3d.geometry.TriangleMesh.create_box(width=8.0, height=0.25, depth=7.0)
    terrain.translate([-4.0, 0.0, -3.5])
    terrain.paint_uniform_color([0.28, 0.56, 0.25])

    front_wall = o3d.geometry.TriangleMesh.create_box(width=5.0, height=3.0, depth=0.25)
    front_wall.translate([-2.5, 0.25, 1.8])
    front_wall.paint_uniform_color([0.92, 0.90, 0.86])

    back_wall = o3d.geometry.TriangleMesh.create_box(width=5.0, height=3.0, depth=0.25)
    back_wall.translate([-2.5, 0.25, -2.05])
    back_wall.paint_uniform_color([0.90, 0.88, 0.84])

    roof = o3d.geometry.TriangleMesh.create_box(width=5.6, height=0.45, depth=4.6)
    roof.translate([-2.8, 3.25, -2.3])
    roof.paint_uniform_color([0.24, 0.26, 0.30])

    # Subdivide so each element has ample triangles for Poisson/cluster classification
    combined = terrain + front_wall + back_wall + roof
    combined = combined.subdivide_midpoint(number_of_iterations=2)
    combined.compute_vertex_normals()
    return combined


def test_mesh_texturing_pbr_uv_bake_and_hierarchy_glb_export() -> None:
    mesh = _build_multi_part_building_o3d_mesh()
    glb_bytes, stats = bake_open3d_mesh_to_textured_glb(
        mesh,
        texture_resolution=512,
        node_name="TestHouse",
    )
    assert stats["textureResolution"] == 512
    assert stats["bakedTexels"] > 1000
    assert stats["inferredPbrMaps"] is True

    gltf, bin_blob = parse_glb_chunk_data(glb_bytes)
    prim = gltf["meshes"][0]["primitives"][0]
    attrs = prim["attributes"]
    assert "POSITION" in attrs
    assert "NORMAL" in attrs
    assert "TEXCOORD_0" in attrs

    mat = gltf["materials"][0]
    assert "baseColorTexture" in mat["pbrMetallicRoughness"]
    assert "metallicRoughnessTexture" in mat["pbrMetallicRoughness"]
    assert "normalTexture" in mat
    assert len(gltf["images"]) == 3

    # Verify all 3 embedded textures start with valid PNG magic bytes
    for img in gltf["images"]:
        bv = gltf["bufferViews"][img["bufferView"]]
        off = bv.get("byteOffset", 0)
        assert bin_blob[off : off + 4] == b"\x89PNG"

    # Extract semantic architectural components honestly from real geometry
    components = extract_architectural_components_from_mesh(mesh, texture_resolution=512)
    comp_types = {c["componentType"] for c in components}
    assert len(components) >= 3
    assert "terrain" in comp_types
    assert "roof" in comp_types
    assert "exterior_wall" in comp_types

    # Verify tiny insufficient geometry returns empty rather than inventing fake components
    tiny = o3d.geometry.TriangleMesh.create_tetrahedron()
    assert extract_architectural_components_from_mesh(tiny) == []

    # Hierarchical GLB export combines multiple components with transforms cleanly
    items = [
        {
            "id": f"node-{idx}",
            "parentId": None,
            "name": c["label"],
            "transform": c["transform"],
            "glbBytes": c["glbBytes"],
        }
        for idx, c in enumerate(components[:3])
    ]
    merged_glb = export_scene_hierarchy_to_glb(items)
    merged_gltf, _ = parse_glb_chunk_data(merged_glb)
    assert len(merged_gltf["nodes"]) == 3
    assert len(merged_gltf["meshes"]) == 3
    assert len(merged_gltf["materials"]) == 3


def test_parametric_component_and_non_destructive_material_swap() -> None:
    door_glb, door_meta = build_parametric_component_glb(
        {
            "componentType": "door",
            "label": "Oak Front Door",
            "width": 1.0,
            "height": 2.1,
            "thickness": 0.14,
            "material": "wood",
        }
    )
    assert door_meta["triangleCount"] > 12
    # Swap material to metal without altering vertices/triangles
    metal_door_glb = apply_material_to_glb(door_glb, "metal")
    orig_mesh = glb_bytes_to_o3d_mesh(door_glb)
    new_mesh = glb_bytes_to_o3d_mesh(metal_door_glb)
    assert len(orig_mesh.vertices) == len(new_mesh.vertices)
    assert len(orig_mesh.triangles) == len(new_mesh.triangles)


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL is not reachable")
def test_phase8_component_crud_material_swap_undo_redo_and_export() -> None:
    email = f"phase8-{uuid.uuid4()}@example.com"
    password = "StrongPassword!123"
    client = TestClient(app)
    created_keys: list[str] = []
    project_uuid: uuid.UUID | None = None

    try:
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": email, "displayName": "Phase8 Architect", "password": password},
        )
        assert reg.status_code == 201
        csrf = client.cookies.get("stark_csrf") or ""

        proj_res = client.post(
            "/api/v1/projects",
            headers={"X-CSRF-Token": csrf},
            json={"name": "Phase 8 Building", "category": "building", "unitSystem": "meter"},
        )
        assert proj_res.status_code == 201
        project_id = proj_res.json()["project"]["id"]
        scene_id = proj_res.json()["activeScene"]["id"]
        project_uuid = uuid.UUID(project_id)

        # Create 2 parametric components independently
        c1_res = client.post(
            f"/api/v1/projects/{project_id}/scene/components",
            headers={"X-CSRF-Token": csrf},
            json={
                "componentType": "exterior_wall",
                "name": "South Wall",
                "width": 4.2,
                "height": 2.8,
                "thickness": 0.25,
                "position": {"x": 0.0, "y": 1.4, "z": 2.0},
                "material": "painted_wall",
            },
        )
        assert c1_res.status_code == 201, c1_res.text

        c2_res = client.post(
            f"/api/v1/projects/{project_id}/scene/components",
            headers={"X-CSRF-Token": csrf},
            json={
                "componentType": "door",
                "name": "Main Door",
                "width": 1.0,
                "height": 2.1,
                "thickness": 0.16,
                "position": {"x": 0.0, "y": 1.05, "z": 2.1},
                "material": "wood",
            },
        )
        assert c2_res.status_code == 201, c2_res.text
        nodes = c2_res.json()["nodes"]
        wall_node = next(n for n in nodes if n["name"] == "South Wall")
        door_node = next(n for n in nodes if n["name"] == "Main Door")
        orig_door_rep_id = door_node["representationId"]
        orig_wall_pos = wall_node["transform"]["translation"]

        # Move door + swap material to stone on wall; ensure wall move doesn't alter door
        upd_door = client.patch(
            f"/api/v1/projects/{project_id}/scene/components/{door_node['id']}",
            headers={"X-CSRF-Token": csrf},
            json={"material": "metal", "width": 1.25, "position": {"x": 1.1, "y": 1.05, "z": 2.1}},
        )
        assert upd_door.status_code == 200, upd_door.text
        updated_door = next(n for n in upd_door.json()["nodes"] if n["id"] == door_node["id"])
        updated_wall = next(n for n in upd_door.json()["nodes"] if n["id"] == wall_node["id"])
        assert updated_door["metadata"]["material"] == "metal"
        assert updated_door["transform"]["translation"]["x"] == pytest.approx(1.1)
        assert updated_door["representationId"] != orig_door_rep_id
        # Wall remained untouched
        assert updated_wall["transform"]["translation"] == orig_wall_pos

        # Undo restores previous door material, geometry & position
        undo_res = client.post(
            f"/api/v1/projects/{project_id}/scene/undo",
            headers={"X-CSRF-Token": csrf},
        )
        assert undo_res.status_code == 200
        reverted_door = next(n for n in undo_res.json()["nodes"] if n["id"] == door_node["id"])
        assert reverted_door["representationId"] == orig_door_rep_id
        assert reverted_door["transform"]["translation"]["x"] == pytest.approx(0.0)

        # Redo reapplies change cleanly
        redo_res = client.post(
            f"/api/v1/projects/{project_id}/scene/redo",
            headers={"X-CSRF-Token": csrf},
        )
        assert redo_res.status_code == 200
        redone_door = next(n for n in redo_res.json()["nodes"] if n["id"] == door_node["id"])
        assert redone_door["metadata"]["material"] == "metal"

        # Hierarchical scene GLB export preserves both components and embedded textures
        exp_res = client.get(f"/api/v1/projects/{project_id}/scene/export/glb")
        assert exp_res.status_code == 200
        gltf, _ = parse_glb_chunk_data(exp_res.content)
        assert len(gltf["meshes"]) >= 2
        assert len(gltf["images"]) >= 6

        # Persistence across fresh scene reload
        reload_res = client.get(f"/api/v1/projects/{project_id}/scene")
        assert reload_res.status_code == 200
        reloaded_door = next(n for n in reload_res.json()["nodes"] if n["id"] == door_node["id"])
        assert reloaded_door["metadata"]["material"] == "metal"
        assert reloaded_door["transform"]["translation"]["x"] == pytest.approx(1.1)

        with get_session_factory()() as db:
            reps = db.scalars(
                select(RepresentationModel).where(RepresentationModel.scene_id == uuid.UUID(scene_id))
            ).all()
            asset_ids = [r.asset_id for r in reps]
            assets = db.scalars(select(AssetModel).where(AssetModel.id.in_(asset_ids))).all()
            created_keys.extend(a.storage_key for a in assets)
    finally:
        if project_uuid is not None:
            with get_session_factory()() as db:
                db.execute(delete(SceneModel).where(SceneModel.project_id == project_uuid))
                db.execute(delete(UserModel).where(UserModel.email == email))
                db.commit()
        storage = get_storage_adapter()
        for k in created_keys:
            try:
                storage.delete_bytes(k)
            except Exception:
                pass


def test_ai_multi_turn_context_window_and_grounding() -> None:
    from app.services.ai_providers import (
        _build_llm_chat_messages,
        normalize_ai_operations,
        try_resolve_contextual_continuation,
    )

    scene_ctx = {
        "projectName": "Blank Room",
        "projectCategory": "building",
        "unitSystem": "meter",
        "selectedNodeIds": ["w1"],
        "recentConversation": [
            {"role": "user", "content": "reduce y axis to half on Front Wall"},
            {"role": "assistant", "content": "Applied: Transform Front Wall"},
        ],
        "nodes": [
            {
                "id": "w1",
                "name": "Front Wall",
                "nodeType": "mesh",
                "visible": True,
                "selected": True,
                "center": [0.0, 2.0, 1.5],
                "worldBounds": {"min": {"x": -1.5, "y": 0.0, "z": 1.4}, "max": {"x": 1.5, "y": 4.0, "z": 1.6}},
                "transform": {"translation": {"x": 0.0, "y": 2.0, "z": 1.5}, "rotation": {"x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0}, "scale": {"x": 1.0, "y": 1.0, "z": 1.0}},
            },
            {
                "id": "w2",
                "name": "Back Wall",
                "nodeType": "mesh",
                "visible": True,
                "selected": False,
                "center": [0.0, 2.0, -1.5],
                "worldBounds": {"min": {"x": -1.5, "y": 0.0, "z": -1.6}, "max": {"x": 1.5, "y": 4.0, "z": -1.4}},
                "transform": {"translation": {"x": 0.0, "y": 2.0, "z": -1.5}, "rotation": {"x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0}, "scale": {"x": 1.0, "y": 1.0, "z": 1.0}},
            },
        ],
        "lastAction": {
            "prompt": "reduce y axis to half on Front Wall",
            "status": "approved",
            "operations": [
                {
                    "operationType": "transform_node",
                    "targetNodeIds": ["w1"],
                    "targetNames": ["Front Wall"],
                    "parameters": {"delta": {"dx": 0.0, "dy": 0.0, "dz": 0.0, "scaleX": 1.0, "scaleY": 0.5, "scaleZ": 1.0, "rotateDegY": 0.0}},
                }
            ],
        },
        "recentExecutedActions": [
            {
                "prompt": "reduce y axis to half on Front Wall",
                "status": "approved",
                "operations": [
                    {
                        "operationType": "transform_node",
                        "targetNodeIds": ["w1"],
                        "targetNames": ["Front Wall"],
                        "parameters": {"delta": {"dx": 0.0, "dy": 0.0, "dz": 0.0, "scaleX": 1.0, "scaleY": 0.5, "scaleZ": 1.0, "rotateDegY": 0.0}},
                    }
                ],
            }
        ],
    }

    # Verify multi-turn messages preserve prior turns before latest context message
    chat_msgs = _build_llm_chat_messages("do the same for remaining", scene_ctx, None)
    assert len(chat_msgs) >= 3
    assert chat_msgs[0]["role"] == "user"
    assert chat_msgs[-1]["role"] == "user"

    # Verify context continuation picks Back Wall (excluding already-transformed w1) & grounds Y cleanly
    cont = try_resolve_contextual_continuation(prompt="do the same for remaining", scene_context=scene_ctx)
    assert cont is not None
    assert cont.status == "proposed"
    assert len(cont.operations) == 1
    assert cont.operations[0]["targetNodeIds"] == ["w2"]

    norm = normalize_ai_operations(cont.operations, scene_ctx)
    xf = norm[0]["parameters"]["transform"]
    assert xf["scale"]["y"] == pytest.approx(0.5)
    assert xf["translation"]["y"] == pytest.approx(1.0)  # Ground-pinned at min.y = 0.0

