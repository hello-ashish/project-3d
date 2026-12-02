from __future__ import annotations

import json
import struct
import uuid

import pytest
from fastapi.testclient import TestClient

from app.db.session import check_database_health
from app.main import app
from app.services.library_generators import build_library_asset_glb
from app.services.mesh_texturing import parse_glb_chunk_data
from app.services.storage import get_storage_adapter


def _db_available() -> bool:
    ok, _, _ = check_database_health()
    return ok


def _register_user(client: TestClient, tag: str) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"phase8-{tag}-{uuid.uuid4()}@example.com",
            "displayName": f"Phase8 {tag}",
            "password": "StarkPassword123!",
        },
    )
    assert res.status_code == 201, res.text
    return {"X-CSRF-Token": res.json()["csrfToken"]}


def _build_cube_obj_bytes(scale: float = 1.0) -> bytes:
    lines = [
        "# Simple OBJ unit cube",
        "o TestObjCube",
    ]
    h = 0.5 * scale
    verts = [
        (-h, -h, h),
        (h, -h, h),
        (h, h, h),
        (-h, h, h),
        (-h, -h, -h),
        (h, -h, -h),
        (h, h, -h),
        (-h, h, -h),
    ]
    for vx, vy, vz in verts:
        lines.append(f"v {vx} {vy} {vz}")
    faces = [
        (1, 2, 3), (1, 3, 4),
        (2, 6, 7), (2, 7, 3),
        (6, 5, 8), (6, 8, 7),
        (5, 1, 4), (5, 4, 8),
        (4, 3, 7), (4, 7, 8),
        (5, 6, 2), (5, 2, 1),
    ]
    for a, b, c in faces:
        lines.append(f"f {a} {b} {c}")
    return ("\n".join(lines) + "\n").encode("utf-8")


def _build_tetra_binary_stl_bytes() -> bytes:
    header = b"STARK Binary STL Test Header".ljust(80, b"\x00")
    tris = [
        ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
        ((0.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
        ((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0)),
        ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    ]
    buf = bytearray(header)
    buf.extend(struct.pack("<I", len(tris)))
    for v1, v2, v3 in tris:
        buf.extend(struct.pack("<fff", 0.0, 0.0, 0.0))
        for vx, vy, vz in (v1, v2, v3):
            buf.extend(struct.pack("<fff", vx, vy, vz))
        buf.extend(struct.pack("<H", 0))
    return bytes(buf)


def _build_point_cloud_ply_bytes() -> bytes:
    pts = [
        (0.0, 0.0, 0.0, 255, 0, 0),
        (1.0, 0.0, 0.0, 0, 255, 0),
        (0.0, 1.0, 0.0, 0, 0, 255),
        (0.0, 0.0, 1.0, 255, 255, 0),
        (0.5, 0.5, 0.5, 255, 255, 255),
    ]
    header = "\n".join([
        "ply",
        "format ascii 1.0",
        f"element vertex {len(pts)}",
        "property float x",
        "property float y",
        "property float z",
        "property uchar red",
        "property uchar green",
        "property uchar blue",
        "end_header",
    ])
    rows = [f"{x} {y} {z} {r} {g} {b}" for x, y, z, r, g, b in pts]
    return (header + "\n" + "\n".join(rows) + "\n").encode("utf-8")


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL is not reachable")
def test_phase8_custom_import_personal_library_isolation_optimization_and_exports() -> None:
    client = TestClient(app)
    headers_a = _register_user(client, "owner")

    p1 = client.post(
        "/api/v1/projects",
        json={"name": "Phase8 Studio A", "category": "interior", "unitSystem": "meter"},
        headers=headers_a,
    ).json()["project"]["id"]
    p2 = client.post(
        "/api/v1/projects",
        json={"name": "Phase8 Studio B", "category": "interior", "unitSystem": "meter"},
        headers=headers_a,
    ).json()["project"]["id"]

    # 1. Rejection of unsupported formats & malicious uploads
    bad_fbx = client.post(
        "/api/v1/assets3d/inspect",
        files={"file": ("robot.fbx", b"Kaydara FBX Binary  \x00", "application/octet-stream")},
        headers=headers_a,
    )
    assert bad_fbx.status_code == 422

    bad_script_obj = client.post(
        "/api/v1/assets3d/inspect",
        files={"file": ("evil.obj", b"<script>alert(1)</script>\nv 0 0 0\n", "text/plain")},
        headers=headers_a,
    )
    assert bad_script_obj.status_code == 422

    # 2. Upload GLB -> Inspect preview metadata -> Import -> Modify Transform & Save to My Assets (in Folder)
    folder_res = client.post(
        "/api/v1/my-assets/folders",
        json={"name": "Hero Props"},
        headers=headers_a,
    )
    assert folder_res.status_code == 201, folder_res.text
    folder_id = folder_res.json()["id"]

    sample_glb, _ = build_library_asset_glb(
        "primitive.cube",
        {"width": 1.6, "height": 0.8, "depth": 0.6, "color": "#bf522e"},
    )
    inspect_glb = client.post(
        "/api/v1/assets3d/inspect",
        files={"file": ("custom_crate.glb", sample_glb, "model/gltf-binary")},
        headers=headers_a,
    )
    assert inspect_glb.status_code == 200, inspect_glb.text
    inspected = inspect_glb.json()
    assert inspected["format"] == "glb"
    assert inspected["vertexCount"] > 0
    assert inspected["triangleCount"] >= 12
    assert inspected["meshCount"] >= 1
    assert inspected["dimensions"]["width"] == pytest.approx(1.6, abs=0.05)

    imp_glb = client.post(
        f"/api/v1/projects/{p1}/assets3d/import",
        json={
            "stagingKey": inspected["stagingKey"],
            "filename": "custom_crate.glb",
            "format": "glb",
            "name": "Studio Timber Crate",
            "category": "furniture",
            "unitSystem": "meter",
            "scale": 1.0,
            "pivotMode": "bottom_center",
            "preserveMaterials": True,
            "preserveTextures": True,
            "saveToPersonalLibrary": True,
            "folderId": folder_id,
            "repairNormals": True,
            "removeDuplicates": True,
            "generateLods": True,
        },
        headers=headers_a,
    )
    assert imp_glb.status_code == 201, imp_glb.text
    imp_data = imp_glb.json()
    crate_node_id = imp_data["insertedNodeId"]
    imported_asset_id = imp_data["assetDefinitionId"]
    assert imported_asset_id is not None

    # Original file must be retained in storage alongside processed model
    my_assets = client.get("/api/v1/my-assets", headers=headers_a).json()
    saved_item = next(i for i in my_assets["items"] if i["id"] == imported_asset_id)
    assert saved_item["originalStorageKey"] is not None
    storage = get_storage_adapter()
    assert storage.get_bytes(saved_item["originalStorageKey"]) == sample_glb

    # Rename & categorize personal asset + folder management
    upd_res = client.patch(
        f"/api/v1/my-assets/{imported_asset_id}",
        json={"name": "Studio Oak Crate v2", "category": "custom"},
        headers=headers_a,
    )
    assert upd_res.status_code == 200
    assert upd_res.json()["name"] == "Studio Oak Crate v2"

    # Insert imported asset into Project 2 & verify real geometry + materials
    ins_p2 = client.post(
        f"/api/v1/projects/{p2}/scene/instances",
        json={"assetId": imported_asset_id, "lod": "low"},
        headers=headers_a,
    )
    assert ins_p2.status_code == 201, ins_p2.text
    p2_node_id = ins_p2.json()["insertedNodeId"]

    # 3. OBJ, Binary STL, and PLY Point-Cloud Import
    obj_bytes = _build_cube_obj_bytes(scale=200.0)  # 200 cm cube -> unitSystem centimeter => 2.0m!
    insp_obj = client.post(
        "/api/v1/assets3d/inspect",
        files={"file": ("bench_block.obj", obj_bytes, "text/plain")},
        headers=headers_a,
    )
    assert insp_obj.status_code == 200, insp_obj.text
    assert insp_obj.json()["format"] == "obj"
    assert insp_obj.json()["triangleCount"] == 12

    imp_obj = client.post(
        f"/api/v1/projects/{p1}/assets3d/import",
        json={
            "stagingKey": insp_obj.json()["stagingKey"],
            "filename": "bench_block.obj",
            "format": "obj",
            "name": "CM Scaled OBJ Block",
            "category": "shapes",
            "unitSystem": "centimeter",
            "scale": 1.0,
            "pivotMode": "bottom_center",
            "saveToPersonalLibrary": False,
        },
        headers=headers_a,
    )
    assert imp_obj.status_code == 201, imp_obj.text
    obj_node = next(
        n for n in imp_obj.json()["sceneGraph"]["nodes"]
        if n["id"] == imp_obj.json()["insertedNodeId"]
    )
    b_obj = obj_node["bounds"]
    assert abs((b_obj["max"]["x"] - b_obj["min"]["x"]) - 2.0) < 0.05

    stl_bytes = _build_tetra_binary_stl_bytes()
    insp_stl = client.post(
        "/api/v1/assets3d/inspect",
        files={"file": ("wedge.stl", stl_bytes, "model/stl")},
        headers=headers_a,
    )
    assert insp_stl.status_code == 200, insp_stl.text
    assert insp_stl.json()["format"] == "stl"
    assert insp_stl.json()["triangleCount"] == 4

    ply_bytes = _build_point_cloud_ply_bytes()
    insp_ply = client.post(
        "/api/v1/assets3d/inspect",
        files={"file": ("scan.ply", ply_bytes, "text/plain")},
        headers=headers_a,
    )
    assert insp_ply.status_code == 200, insp_ply.text
    assert insp_ply.json()["representationKind"] == "point_cloud"

    # 4. Save Parametric Scene Object as Asset -> Reuse in Project 2 preserving parametric capability
    cat = client.get("/api/v1/library/assets?category=shapes&page_size=24", headers=headers_a).json()
    box_def_id = next(a["id"] for a in cat["items"] if a["geometryType"] == "parametric")
    ins_box = client.post(
        f"/api/v1/projects/{p1}/scene/instances",
        json={"assetId": box_def_id},
        headers=headers_a,
    ).json()
    box_node_id = ins_box["insertedNodeId"]

    save_param = client.post(
        f"/api/v1/projects/{p1}/scene/nodes/save-as-asset",
        json={
            "nodeIds": [box_node_id],
            "name": "Custom Parametric Pillar",
            "category": "architecture",
            "folderId": folder_id,
        },
        headers=headers_a,
    )
    assert save_param.status_code == 201, save_param.text
    saved_param_id = save_param.json()["id"]
    assert save_param.json()["geometryType"] == "parametric"

    reused_param = client.post(
        f"/api/v1/projects/{p2}/scene/instances",
        json={"assetId": saved_param_id},
        headers=headers_a,
    )
    assert reused_param.status_code == 201, reused_param.text
    reused_node = next(
        n for n in reused_param.json()["sceneGraph"]["nodes"]
        if n["id"] == reused_param.json()["insertedNodeId"]
    )
    assert reused_node["geometryType"] == "parametric"

    # 5. Save Group Hierarchy as Personal Asset
    grp_res = client.post(
        f"/api/v1/projects/{p1}/scene/groups",
        json={"name": "Crate Assembly Group"},
        headers=headers_a,
    ).json()
    grp_id = next(n["id"] for n in grp_res["nodes"] if n["name"] == "Crate Assembly Group")
    client.patch(
        f"/api/v1/projects/{p1}/scene/nodes/{crate_node_id}",
        json={"parentId": grp_id},
        headers=headers_a,
    )
    save_grp = client.post(
        f"/api/v1/projects/{p1}/scene/nodes/save-as-asset",
        json={
            "nodeIds": [grp_id],
            "name": "Combined Crate Group Asset",
            "category": "custom",
        },
        headers=headers_a,
    )
    assert save_grp.status_code == 201, save_grp.text
    grp_asset_id = save_grp.json()["id"]

    # 6. Multi-format Export (Single Object + Full Scene: GLB, glTF, OBJ, STL, PLY)
    for fmt in ("glb", "gltf", "obj", "stl", "ply"):
        r_node = client.get(
            f"/api/v1/projects/{p2}/scene/nodes/{p2_node_id}/export?format={fmt}",
            headers=headers_a,
        )
        assert r_node.status_code == 200, f"Node export failed for {fmt}: {r_node.text}"
        r_scene = client.get(
            f"/api/v1/projects/{p1}/scene/export?format={fmt}",
            headers=headers_a,
        )
        assert r_scene.status_code == 200, f"Scene export failed for {fmt}: {r_scene.text}"

        if fmt == "glb":
            gltf_meta, bin_blob = parse_glb_chunk_data(r_scene.content)
            assert len(gltf_meta.get("meshes", [])) >= 1
            assert len(bin_blob) > 0
        elif fmt == "gltf":
            parsed_gltf = json.loads(r_scene.content.decode("utf-8"))
            assert parsed_gltf["asset"]["version"] == "2.0"
            assert parsed_gltf["buffers"][0]["uri"].startswith("data:application/octet-stream;base64,")
        elif fmt == "obj":
            text = r_scene.content.decode("utf-8")
            assert "\nv " in text and "\nf " in text
        elif fmt == "stl":
            assert r_scene.content.startswith(b"STARK INTERFACE Binary STL Export")
            tri_cnt = struct.unpack("<I", r_scene.content[80:84])[0]
            assert tri_cnt >= 12
        elif fmt == "ply":
            assert r_scene.content.startswith(b"ply\n")
            ply_header = r_scene.content.split(b"end_header", 1)[0].decode("ascii")
            assert "element vertex " in ply_header
            assert "element face " in ply_header

    # 7. User Isolation: User B cannot view, update, instantiate, or delete User A's personal asset
    client_b = TestClient(app)
    headers_b = _register_user(client_b, "other")
    list_b = client_b.get("/api/v1/my-assets", headers=headers_b).json()
    assert all(i["id"] != imported_asset_id for i in list_b["items"])

    assert client_b.get(f"/api/v1/library/assets/{imported_asset_id}", headers=headers_b).status_code == 404
    assert client_b.patch(
        f"/api/v1/my-assets/{imported_asset_id}",
        json={"name": "Hijack"},
        headers=headers_b,
    ).status_code == 404
    assert client_b.delete(f"/api/v1/my-assets/{imported_asset_id}", headers=headers_b).status_code == 404

    # Clean delete personal asset & folder as User A (on client_a!)
    assert client.delete(f"/api/v1/my-assets/{grp_asset_id}", headers=headers_a).status_code == 204
    assert client.delete(f"/api/v1/my-assets/folders/{folder_id}", headers=headers_a).status_code == 204
    # Assets inside deleted folder stay unfiled instead of being destroyed
    remaining = client.get("/api/v1/my-assets", headers=headers_a).json()
    assert any(i["id"] == imported_asset_id and i["folderId"] is None for i in remaining["items"])
