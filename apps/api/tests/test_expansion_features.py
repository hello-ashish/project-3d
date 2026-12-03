from __future__ import annotations

import base64
import uuid

import pytest
from fastapi.testclient import TestClient

from app.db.session import check_database_health
from app.main import app


def _db_available() -> bool:
    ok, _, _ = check_database_health()
    return ok


def _register_and_project(client: TestClient, tag: str) -> tuple[dict[str, str], str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"exp-{tag}-{uuid.uuid4()}@example.com",
            "displayName": f"Exp User {tag}",
            "password": "StarkPassword123!",
        },
    )
    assert reg.status_code == 201, reg.text
    headers = {"X-CSRF-Token": reg.json()["csrfToken"]}
    proj = client.post(
        "/api/v1/projects",
        json={"name": f"Expansion {tag}", "category": "interior", "unitSystem": "meter"},
        headers=headers,
    )
    assert proj.status_code in (200, 201), proj.text
    return headers, proj.json()["project"]["id"]


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL database not available")
def test_canva_paste_replace_and_component_sync_with_undo() -> None:
    with TestClient(app) as client:
        headers, pid = _register_and_project(client, "components")

        # Resolve two catalog assets
        assets_resp = client.get("/api/v1/library/assets?page=1&page_size=100")
        assert assets_resp.status_code == 200
        catalog = assets_resp.json()["items"]
        cube = next(a for a in catalog if a["slug"] == "shape.cube")
        sofa = next(a for a in catalog if a["slug"] == "furn.sofa")

        # Instantiate two instances of cube
        i1 = client.post(
            f"/api/v1/projects/{pid}/scene/instances",
            json={"assetId": cube["id"], "position": {"x": 0.0, "y": 0.5, "z": 0.0}},
            headers=headers,
        )
        i2 = client.post(
            f"/api/v1/projects/{pid}/scene/instances",
            json={"assetId": cube["id"], "position": {"x": 2.0, "y": 0.5, "z": 0.0}},
            headers=headers,
        )
        assert i1.status_code == 201 and i2.status_code == 201
        n1_id = i1.json()["insertedNodeId"]
        n2_id = i2.json()["insertedNodeId"]

        # Paste snapshot (simulates Cut -> Paste after source deleted)
        scene = client.get(f"/api/v1/projects/{pid}/scene").json()
        n1_snap = next(n for n in scene["nodes"] if n["id"] == n1_id)
        del_resp = client.delete(f"/api/v1/projects/{pid}/scene/nodes/{n1_id}", headers=headers)
        assert del_resp.status_code == 200
        paste_resp = client.post(
            f"/api/v1/projects/{pid}/scene/nodes/paste",
            json={
                "items": [
                    {
                        "sourceId": n1_snap["id"],
                        "name": n1_snap["name"],
                        "nodeType": n1_snap["nodeType"],
                        "transform": n1_snap["transform"],
                        "representationId": n1_snap["representationId"],
                        "assetDefinitionId": n1_snap["assetDefinitionId"],
                        "geometryType": n1_snap["geometryType"],
                        "parametricConfig": n1_snap["parametricConfig"],
                        "metadata": n1_snap["metadata"],
                    }
                ],
                "offset": {"x": 1.0, "y": 0.0, "z": 0.0},
            },
            headers=headers,
        )
        assert paste_resp.status_code == 201, paste_resp.text
        pasted_nodes = [n for n in paste_resp.json()["nodes"] if n["id"] != n2_id]
        assert len(pasted_nodes) == 1
        pasted_id = pasted_nodes[0]["id"]

        # Sync material override across component instances sharing assetDefinitionId
        mat_resp = client.post(
            f"/api/v1/projects/{pid}/scene/materials/apply",
            json={
                "nodeIds": [n2_id],
                "slotName": "all",
                "overrides": {
                    "baseColorHex": "#22c55e",
                    "roughness": 0.25,
                    "layers": [
                        {
                            "id": "l1",
                            "name": "Clearcoat",
                            "enabled": True,
                            "blendWeight": 0.4,
                            "colorHex": "#ffffff",
                            "roughness": 0.1,
                        }
                    ],
                },
            },
            headers=headers,
        )
        assert mat_resp.status_code == 200
        sync_resp = client.post(
            f"/api/v1/projects/{pid}/scene/nodes/{n2_id}/sync-instances",
            headers=headers,
        )
        assert sync_resp.status_code == 200, sync_resp.text
        synced_pasted = next(n for n in sync_resp.json()["nodes"] if n["id"] == pasted_id)
        assert synced_pasted["materialOverrides"]["baseColorHex"] == "#22c55e"
        assert len(synced_pasted["materialOverrides"]["layers"]) == 1

        # Make pasted_id unique
        uniq_resp = client.post(
            f"/api/v1/projects/{pid}/scene/nodes/{pasted_id}/make-unique",
            headers=headers,
        )
        assert uniq_resp.status_code == 200
        uniq_node = next(n for n in uniq_resp.json()["nodes"] if n["id"] == pasted_id)
        assert uniq_node["assetDefinitionId"] != cube["id"]

        # Replace remaining cube instance with sofa + undo check
        rep_resp = client.post(
            f"/api/v1/projects/{pid}/scene/nodes/{n2_id}/replace-asset",
            json={"libraryAssetId": sofa["id"], "preserveName": False, "preserveMaterials": False},
            headers=headers,
        )
        assert rep_resp.status_code == 200
        replaced = next(n for n in rep_resp.json()["nodes"] if n["id"] == n2_id)
        assert replaced["assetDefinitionId"] == sofa["id"]

        undo_resp = client.post(f"/api/v1/projects/{pid}/scene/undo", headers=headers)
        assert undo_resp.status_code == 200
        reverted = next(n for n in undo_resp.json()["nodes"] if n["id"] == n2_id)
        assert reverted["assetDefinitionId"] == cube["id"]


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL database not available")
def test_floorplan_room_wall_custom_materials_and_boolean_csg() -> None:
    with TestClient(app) as client:
        headers, pid = _register_and_project(client, "floorplan_csg")

        # 2D Room creation (atomic floor + 4 walls) and 2D Wall creation
        room_resp = client.post(
            f"/api/v1/projects/{pid}/scene/floorplan/room",
            json={"centerX": 0.0, "centerZ": 0.0, "width": 5.0, "depth": 4.0, "name": "Studio"},
            headers=headers,
        )
        assert room_resp.status_code == 201, room_resp.text
        assert len(room_resp.json()["nodes"]) == 5

        wall_resp = client.post(
            f"/api/v1/projects/{pid}/scene/floorplan/wall",
            json={"ax": -2.5, "az": 0.0, "bx": 2.5, "bz": 0.0, "interior": True},
            headers=headers,
        )
        assert wall_resp.status_code == 201
        assert len(wall_resp.json()["nodes"]) == 6

        # Undo wall -> back to 5 nodes cleanly
        assert client.post(f"/api/v1/projects/{pid}/scene/undo", headers=headers).status_code == 200
        assert len(client.get(f"/api/v1/projects/{pid}/scene").json()["nodes"]) == 5

        # Custom layered PBR material preset persistence
        pal_save = client.post(
            f"/api/v1/projects/{pid}/palettes",
            json={
                "customMaterials": [
                    {
                        "id": "cmat-test-1",
                        "name": "Brushed Teal Metal",
                        "baseColorHex": "#0d9488",
                        "roughness": 0.25,
                        "metallic": 0.85,
                        "opacity": 1.0,
                        "emissiveHex": "#000000",
                        "emissiveIntensity": 0.0,
                        "useTextures": True,
                        "uvScale": [1.0, 1.0],
                        "uvRotationDeg": 0.0,
                        "layers": [
                            {"id": "ly-1", "name": "Clearcoat", "enabled": True, "blendWeight": 0.3}
                        ],
                    }
                ]
            },
            headers=headers,
        )
        assert pal_save.status_code == 200
        assert len(pal_save.json()["customMaterials"]) == 1

        # Open3D Boolean CSG between two overlapping parametric cubes
        assets_resp = client.get("/api/v1/library/assets?page=1&page_size=100")
        cube = next(a for a in assets_resp.json()["items"] if a["slug"] == "shape.cube")
        c1 = client.post(
            f"/api/v1/projects/{pid}/scene/instances",
            json={"assetId": cube["id"], "position": {"x": 0.0, "y": 0.5, "z": 0.0}},
            headers=headers,
        ).json()["insertedNodeId"]
        c2 = client.post(
            f"/api/v1/projects/{pid}/scene/instances",
            json={"assetId": cube["id"], "position": {"x": 0.4, "y": 0.7, "z": 0.4}},
            headers=headers,
        ).json()["insertedNodeId"]

        csg_resp = client.post(
            f"/api/v1/projects/{pid}/scene/boolean",
            json={
                "primaryNodeId": c1,
                "secondaryNodeId": c2,
                "operation": "subtract",
                "deleteInputs": True,
                "name": "Carved Block",
            },
            headers=headers,
        )
        assert csg_resp.status_code == 201, csg_resp.text
        csg_nodes = csg_resp.json()["nodes"]
        carved = next((n for n in csg_nodes if n["name"] == "Carved Block"), None)
        assert carved is not None
        assert carved["geometryType"] == "csg_boolean"


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL database not available")
def test_collaboration_views_comments_renders_shares_and_presence() -> None:
    with TestClient(app) as client:
        headers_owner, pid = _register_and_project(client, "collab_owner")

        # Register a second user on an isolated client so owner cookies stay intact
        other_email = f"collab-guest-{uuid.uuid4()}@example.com"
        with TestClient(app) as guest_client:
            reg_guest = guest_client.post(
                "/api/v1/auth/register",
                json={"email": other_email, "displayName": "Guest Designer", "password": "StarkPassword123!"},
            )
            assert reg_guest.status_code == 201

        inv = client.post(
            f"/api/v1/projects/{pid}/members",
            json={"email": other_email, "role": "viewer"},
            headers=headers_owner,
        )
        assert inv.status_code == 201, inv.text
        member_id = inv.json()["id"]
        assert client.patch(
            f"/api/v1/projects/{pid}/members/{member_id}",
            json={"role": "editor"},
            headers=headers_owner,
        ).json()["role"] == "editor"

        # Named camera view + comment + studio render + share link
        view = client.post(
            f"/api/v1/projects/{pid}/views",
            json={
                "name": "Iso Corner",
                "position": {"x": 5.0, "y": 4.0, "z": 6.0},
                "target": {"x": 0.0, "y": 0.5, "z": 0.0},
                "fov": 45.0,
            },
            headers=headers_owner,
        )
        assert view.status_code == 201
        assert len(client.get(f"/api/v1/projects/{pid}/views").json()) == 1

        comment = client.post(
            f"/api/v1/projects/{pid}/comments",
            json={"body": "Check clearance around sofa"},
            headers=headers_owner,
        )
        assert comment.status_code == 201
        cid = comment.json()["id"]
        assert client.patch(
            f"/api/v1/projects/{pid}/comments/{cid}",
            json={"resolved": True},
            headers=headers_owner,
        ).json()["resolved"] is True

        tiny_png = base64.b64encode(
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\xc9\xfe\x92\xef\x00\x00\x00\x00IEND\xaeB`\x82"
        ).decode("ascii")
        rnd = client.post(
            f"/api/v1/projects/{pid}/renders",
            json={"title": "Hero Shot", "width": 1280, "height": 720, "imageDataUrl": f"data:image/png;base64,{tiny_png}"},
            headers=headers_owner,
        )
        assert rnd.status_code == 201
        assert client.get(rnd.json()["imageUrl"]).status_code == 200

        share = client.post(
            f"/api/v1/projects/{pid}/shares",
            json={"label": "Public Client View", "allowEmbed": True, "allowDownload": False},
            headers=headers_owner,
        )
        assert share.status_code == 201
        token = share.json()["token"]

        # Public share works WITHOUT auth cookies
        with TestClient(app) as anon_client:
            pub = anon_client.get(f"/api/v1/public/shares/{token}")
            assert pub.status_code == 200
            assert len(pub.json()["views"]) == 1
            assert len(pub.json()["comments"]) == 1

        # Presence heartbeat
        pres = client.post(
            f"/api/v1/projects/{pid}/presence",
            json={"cursorPosition": {"x": 1.0, "y": 0.0, "z": 2.0}, "selectedNodeIds": []},
            headers=headers_owner,
        )
        assert pres.status_code == 200
        assert len(pres.json()) >= 1


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL database not available")
def test_group_duplicate_and_delete_preserve_children_with_undo() -> None:
    with TestClient(app) as client:
        headers, pid = _register_and_project(client, "grp_dup")
        assets_resp = client.get("/api/v1/library/assets?page=1&page_size=100")
        cube = next(a for a in assets_resp.json()["items"] if a["slug"] == "shape.cube")

        n1 = client.post(
            f"/api/v1/projects/{pid}/scene/instances",
            json={"assetId": cube["id"], "position": {"x": 0.0, "y": 0.5, "z": 0.0}},
            headers=headers,
        ).json()["insertedNodeId"]
        n2 = client.post(
            f"/api/v1/projects/{pid}/scene/instances",
            json={"assetId": cube["id"], "position": {"x": 2.0, "y": 0.5, "z": 0.0}},
            headers=headers,
        ).json()["insertedNodeId"]

        grp_resp = client.post(
            f"/api/v1/projects/{pid}/scene/group",
            json={"nodeIds": [n1, n2], "name": "Test Pair"},
            headers=headers,
        )
        assert grp_resp.status_code == 201, grp_resp.text
        grp_node = next(n for n in grp_resp.json()["nodes"] if n["name"] == "Test Pair")
        grp_id = grp_node["id"]

        # Duplicate group -> should clone BOTH group node AND its 2 children
        dup_resp = client.post(
            f"/api/v1/projects/{pid}/scene/nodes/{grp_id}/duplicate",
            json={"offset": {"x": 0.0, "y": 0.0, "z": 3.0}},
            headers=headers,
        )
        assert dup_resp.status_code == 201, dup_resp.text
        dup_nodes = dup_resp.json()["nodes"]
        copied_grp = next((n for n in dup_nodes if n["name"] == "Test Pair (Copy)"), None)
        assert copied_grp is not None
        copied_children = [n for n in dup_nodes if n["parentId"] == copied_grp["id"]]
        assert len(copied_children) == 2

        # Delete copied group -> removes group + children cleanly
        del_resp = client.delete(
            f"/api/v1/projects/{pid}/scene/nodes/{copied_grp['id']}",
            headers=headers,
        )
        assert del_resp.status_code == 200, del_resp.text
        after_del = del_resp.json()["nodes"]
        assert all(n["id"] != copied_grp["id"] for n in after_del)
        assert all(n["parentId"] != copied_grp["id"] for n in after_del)

        # Undo delete -> restores group AND both children intact
        undo_del = client.post(f"/api/v1/projects/{pid}/scene/undo", headers=headers)
        assert undo_del.status_code == 200, undo_del.text
        restored_nodes = undo_del.json()["nodes"]
        restored_grp = next((n for n in restored_nodes if n["id"] == copied_grp["id"]), None)
        assert restored_grp is not None
        assert len([n for n in restored_nodes if n["parentId"] == copied_grp["id"]]) == 2

        # Undo duplicate -> cleanly deletes cloned group + cloned children
        undo_dup = client.post(f"/api/v1/projects/{pid}/scene/undo", headers=headers)
        assert undo_dup.status_code == 200, undo_dup.text
        final_nodes = undo_dup.json()["nodes"]
        assert all(n["id"] != copied_grp["id"] for n in final_nodes)
        assert len([n for n in final_nodes if n["parentId"] == grp_id]) == 2


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL database not available")
def test_library_search_filters_sorting_and_user_upload_privacy() -> None:
    from app.services.library_generators import build_library_asset_glb

    with TestClient(app) as client:
        headers_owner, pid = _register_and_project(client, "lib_owner")

        # 1. Inspect & import private personal model for owner
        sample_glb, _ = build_library_asset_glb(
            "primitive.cube",
            {"width": 1.2, "height": 0.9, "depth": 0.8, "color": "#2563eb"},
        )
        insp = client.post(
            "/api/v1/assets3d/inspect",
            files={"file": ("oak_custom_desk.glb", sample_glb, "model/gltf-binary")},
            headers=headers_owner,
        )
        assert insp.status_code == 200, insp.text
        staging_key = insp.json()["stagingKey"]

        imp = client.post(
            f"/api/v1/projects/{pid}/assets3d/import",
            json={
                "stagingKey": staging_key,
                "filename": "oak_custom_desk.glb",
                "format": "glb",
                "name": "Private Oak Desk",
                "category": "furniture",
                "saveToPersonalLibrary": True,
            },
            headers=headers_owner,
        )
        assert imp.status_code == 201, imp.text

        # Owner sees uploaded asset in filter=user_uploads & format=glb & license=user_owned
        uploads = client.get(
            "/api/v1/library/assets?filter=user_uploads&format=glb&license=user_owned",
            headers=headers_owner,
        )
        assert uploads.status_code == 200, uploads.text
        upload_names = [a["name"] for a in uploads.json()["items"]]
        assert "Private Oak Desk" in upload_names

        # Different user MUST NOT see owner's private upload
        with TestClient(app) as guest:
            headers_guest, _ = _register_and_project(guest, "lib_guest")
            guest_uploads = guest.get(
                "/api/v1/library/assets?filter=user_uploads",
                headers=headers_guest,
            )
            assert guest_uploads.status_code == 200
            assert guest_uploads.json()["total"] == 0

            # Catalog sorting & material search work cleanly
            sort_recent = guest.get(
                "/api/v1/library/assets?sort=recently_used&license=free&format=glb&page_size=24",
                headers=headers_guest,
            )
            assert sort_recent.status_code == 200
            assert sort_recent.json()["total"] > 0

            sort_most = guest.get(
                "/api/v1/library/assets?sort=most_used&page_size=12",
                headers=headers_guest,
            )
            assert sort_most.status_code == 200
            assert sort_most.json()["total"] > 0

            sort_fav = guest.get(
                "/api/v1/library/assets?sort=favorites&page_size=12",
                headers=headers_guest,
            )
            assert sort_fav.status_code == 200
            assert sort_fav.json()["total"] > 0


def test_phase3_polygonal_multistorey_wall_split_and_ai_floorplan():
    with TestClient(app) as client:
        headers, pid = _register_and_project(client, "phase3_plan")

        # 1. Self-intersecting bowtie polygon MUST fail validation cleanly with 422
        bad_poly = client.post(
            f"/api/v1/projects/{pid}/scene/floorplan/room",
            json={
                "polygonPoints": [
                    {"x": 0.0, "z": 0.0},
                    {"x": 4.0, "z": 4.0},
                    {"x": 4.0, "z": 0.0},
                    {"x": 0.0, "z": 4.0},
                ],
                "name": "Invalid Bowtie",
            },
            headers=headers,
        )
        assert bad_poly.status_code == 422, bad_poly.text
        assert bad_poly.json()["error"]["code"] == "INVALID_ROOM_BOUNDARY"

        # 2. Valid L-shaped polygonal room with ceiling + multi-storey metadata
        l_room = client.post(
            f"/api/v1/projects/{pid}/scene/floorplan/room",
            json={
                "polygonPoints": [
                    {"x": 0.0, "z": 0.0},
                    {"x": 5.0, "z": 0.0},
                    {"x": 5.0, "z": 2.5},
                    {"x": 2.5, "z": 2.5},
                    {"x": 2.5, "z": 5.0},
                    {"x": 0.0, "z": 5.0},
                ],
                "wallHeight": 3.0,
                "wallThickness": 0.18,
                "elevation": 0.0,
                "floorLevel": 0,
                "roomType": "living_room",
                "floorMaterial": "oak_floor",
                "wallMaterial": "painted_wall",
                "includeCeiling": True,
                "name": "L-Shape Living",
            },
            headers=headers,
        )
        assert l_room.status_code == 201, l_room.text
        nodes_l = l_room.json()["nodes"]
        floor_slabs = [n for n in nodes_l if n["metadata"].get("librarySlug") == "arch.floor"]
        ceiling_slabs = [n for n in nodes_l if n["metadata"].get("librarySlug") == "arch.ceiling"]
        walls_l = [n for n in nodes_l if n["metadata"].get("librarySlug") == "arch.wall"]
        assert len(floor_slabs) == 1
        assert len(ceiling_slabs) == 1
        assert len(walls_l) == 6
        assert floor_slabs[0]["metadata"]["areaSqm"] == pytest.approx(18.75, abs=0.05)

        # 3. Adjacent rectangular room shares edge cleanly without duplicating overlapping wall
        adj_count_before = len(nodes_l)
        adj_room = client.post(
            f"/api/v1/projects/{pid}/scene/floorplan/room",
            json={
                "centerX": 7.5,
                "centerZ": 1.25,
                "width": 5.0,
                "depth": 2.5,
                "wallHeight": 3.0,
                "wallThickness": 0.18,
                "floorLevel": 0,
                "elevation": 0.0,
                "name": "Study Annex",
            },
            headers=headers,
        )
        assert adj_room.status_code == 201, adj_room.text
        adj_walls = [n for n in adj_room.json()["nodes"] if n["metadata"].get("librarySlug") == "arch.wall"]
        assert len(adj_walls) >= 9 and len(adj_walls) <= 10
        assert len(adj_room.json()["nodes"]) > adj_count_before

        # 4. Upper-storey wall + pass-through opening + wall split preserving opening + undo/redo
        upper_wall = client.post(
            f"/api/v1/projects/{pid}/scene/floorplan/wall",
            json={
                "ax": 0.0,
                "az": 0.0,
                "bx": 6.0,
                "bz": 0.0,
                "height": 2.8,
                "thickness": 0.18,
                "material": "brick",
                "elevation": 3.0,
                "floorLevel": 1,
                "name": "Upper Divider Wall",
            },
            headers=headers,
        )
        assert upper_wall.status_code == 201, upper_wall.text
        upper_node = next(n for n in upper_wall.json()["nodes"] if n["name"] == "Upper Divider Wall")
        assert upper_node["metadata"]["floorLevel"] == 1
        assert abs(upper_node["transform"]["translation"]["y"] - 4.4) < 0.05

        add_opening = client.post(
            f"/api/v1/projects/{pid}/scene/nodes/{upper_node['id']}/openings",
            json={"type": "opening", "xOffset": -1.5, "sillHeight": 0.0, "width": 1.1, "height": 2.1},
            headers=headers,
        )
        assert add_opening.status_code in (200, 201), add_opening.text

        split_res = client.post(
            f"/api/v1/projects/{pid}/scene/floorplan/wall/{upper_node['id']}/split",
            json={"splitT": 0.5},
            headers=headers,
        )
        assert split_res.status_code == 200, split_res.text
        split_nodes = split_res.json()["nodes"]
        assert not any(n["id"] == upper_node["id"] for n in split_nodes)
        part_a = next(n for n in split_nodes if n["name"] == "Upper Divider Wall A")
        part_b = next(n for n in split_nodes if n["name"] == "Upper Divider Wall B")
        assert len(part_a["parametricConfig"]["openings"]) == 1
        assert len(part_b["parametricConfig"]["openings"]) == 0

        # Undo split -> restores original wall; Redo split -> re-applies split
        undo_res = client.post(f"/api/v1/projects/{pid}/scene/undo", json={}, headers=headers)
        assert undo_res.status_code == 200
        assert any(n["id"] == upper_node["id"] for n in undo_res.json()["nodes"])

        redo_res = client.post(f"/api/v1/projects/{pid}/scene/redo", json={}, headers=headers)
        assert redo_res.status_code == 200
        assert any(n["name"] == "Upper Divider Wall A" for n in redo_res.json()["nodes"])

        # 5. AI Floor-Plan Prompts on fresh project (dimensioned bedroom, eastern door, north windows, width resize, open-plan)
        headers_ai, pid_ai = _register_and_project(client, "phase3_ai")
        for prompt_text in [
            "Create a 5 by 4 metre bedroom",
            "Add a 1 metre door on the eastern wall",
            "Add two windows to the north wall",
            "Increase the room width to 6 metres",
        ]:
            prop = client.post(
                f"/api/v1/projects/{pid_ai}/ai/propose",
                json={"prompt": prompt_text, "autoApprove": False},
                headers=headers_ai,
            )
            assert prop.status_code in (200, 201), f"{prompt_text}: {prop.text}"
            p_obj = prop.json()["proposal"]
            assert p_obj["status"] == "pending_review", f"{prompt_text}: {p_obj}"
            ap = client.post(
                f"/api/v1/projects/{pid_ai}/ai/proposals/{p_obj['id']}/approve",
                headers=headers_ai,
            )
            assert ap.status_code == 200, f"{prompt_text}: {ap.text}"

        final_scene = client.get(f"/api/v1/projects/{pid_ai}/scene", headers=headers_ai).json()
        east_wall = next(n for n in final_scene["nodes"] if n["name"] == "East Wall")
        north_wall = next(n for n in final_scene["nodes"] if n["name"] == "North Wall")
        floor_slab = next(n for n in final_scene["nodes"] if "floor" in n["name"].lower())
        assert any(o["type"] == "door" and abs(o["width"] - 1.0) < 0.05 for o in east_wall["parametricConfig"]["openings"])
        assert sum(1 for o in north_wall["parametricConfig"]["openings"] if o["type"] == "window") >= 2
        assert floor_slab["parametricConfig"]["length"] == pytest.approx(6.0, abs=0.05)

        # Open-plan kitchen and living room on new project
        headers_open, pid_open = _register_and_project(client, "phase3_openplan")
        open_prop = client.post(
            f"/api/v1/projects/{pid_open}/ai/propose",
            json={"prompt": "Create an open-plan kitchen and living room", "autoApprove": False},
            headers=headers_open,
        )
        assert open_prop.status_code in (200, 201)
        open_obj = open_prop.json()["proposal"]
        assert open_obj["status"] == "pending_review"
        op_types = [op["operationType"] for op in open_obj["proposedOperations"]]
        assert "create_room" in op_types
        assert "instantiate_asset" in op_types
        open_ap = client.post(
            f"/api/v1/projects/{pid_open}/ai/proposals/{open_obj['id']}/approve",
            headers=headers_open,
        )
        assert open_ap.status_code == 200, open_ap.text
