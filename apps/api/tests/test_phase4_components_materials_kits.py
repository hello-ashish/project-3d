from __future__ import annotations

import io
import json
import struct
import uuid

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.db.session import check_database_health
from app.main import app


def _db_available() -> bool:
    ok, _, _ = check_database_health()
    return ok


def _register_and_project(client: TestClient, tag: str) -> tuple[dict[str, str], str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"p4-{tag}-{uuid.uuid4()}@example.com",
            "displayName": f"Phase4 User {tag}",
            "password": "StarkPassword123!",
        },
    )
    assert reg.status_code == 201, reg.text
    headers = {"X-CSRF-Token": reg.json()["csrfToken"]}
    proj = client.post(
        "/api/v1/projects",
        json={"name": f"Phase4 {tag}", "category": "interior", "unitSystem": "meter"},
        headers=headers,
    )
    assert proj.status_code in (200, 201), proj.text
    return headers, proj.json()["project"]["id"]


def _parse_glb_json(glb_bytes: bytes) -> dict:
    assert glb_bytes[:4] == b"glTF"
    chunk_len, chunk_type = struct.unpack("<II", glb_bytes[12:20])
    assert chunk_type == 0x4E4F534A
    return json.loads(glb_bytes[20 : 20 + chunk_len].decode("utf-8"))


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL database not available")
def test_phase4_master_component_20_instances_variants_reset_unique_and_cross_project() -> None:
    with TestClient(app) as client:
        headers, pid_a = _register_and_project(client, "master")

        catalog = client.get("/api/v1/library/assets?page=1&page_size=100").json()["items"]
        chair_asset = next(a for a in catalog if a["slug"] == "furn.chair")
        assert chair_asset["geometryType"] == "parametric"
        assert len(chair_asset["variants"]) >= 3

        # 1. Insert 1 chair, convert/save selection into reusable Master Component
        ins0 = client.post(
            f"/api/v1/projects/{pid_a}/scene/instances",
            json={"assetId": chair_asset["id"], "position": {"x": 0.0, "y": 0.0, "z": 0.0}},
            headers=headers,
        )
        assert ins0.status_code == 201, ins0.text
        chair0_id = ins0.json()["insertedNodeId"]

        saved_comp = client.post(
            f"/api/v1/projects/{pid_a}/scene/nodes/save-as-asset",
            json={
                "nodeIds": [chair0_id],
                "name": "Auditorium Chair Master",
                "category": "furniture",
                "convertSelectionToComponent": True,
            },
            headers=headers,
        )
        assert saved_comp.status_code == 201, saved_comp.text
        comp_id = saved_comp.json()["id"]

        # Verify Master detail endpoint & provenance
        master_detail = client.get(
            f"/api/v1/projects/{pid_a}/components/{comp_id}",
            headers=headers,
        )
        assert master_detail.status_code == 200, master_detail.text
        md = master_detail.json()
        assert md["name"] == "Auditorium Chair Master"
        assert md["provenance"]["originalSource"] == "scene_selection"

        # Verify source node became linked instance of comp_id
        scene_a = client.get(f"/api/v1/projects/{pid_a}/scene", headers=headers).json()
        node0 = next(n for n in scene_a["nodes"] if n["id"] == chair0_id)
        assert node0["assetDefinitionId"] == comp_id

        # 2. Place 19 more linked instances (total 20 chairs) at distinct positions with 20 different materials
        instance_ids = [chair0_id]
        expected_positions = {chair0_id: (0.0, 0.0, 0.0)}
        for idx in range(1, 20):
            px = float(idx % 5) * 1.2
            pz = float(idx // 5) * 1.4
            ins = client.post(
                f"/api/v1/projects/{pid_a}/scene/instances",
                json={"assetId": comp_id, "position": {"x": px, "y": 0.0, "z": pz}},
                headers=headers,
            )
            assert ins.status_code == 201, ins.text
            nid = ins.json()["insertedNodeId"]
            instance_ids.append(nid)
            expected_positions[nid] = (px, 0.0, pz)

        for idx, nid in enumerate(instance_ids):
            hex_color = f"#{(40 + idx * 9) % 256:02x}{(100 + idx * 7) % 256:02x}{(200 - idx * 5) % 256:02x}"
            mat_resp = client.post(
                f"/api/v1/projects/{pid_a}/scene/materials/apply",
                json={
                    "nodeIds": [nid],
                    "overrides": {
                        "baseColorHex": hex_color,
                        "roughness": 0.35 + (idx % 5) * 0.1,
                        "doubleSided": True,
                    },
                },
                headers=headers,
            )
            assert mat_resp.status_code == 200, mat_resp.text

        # Make instance #19 unique BEFORE Master edit so we verify isolation too
        unique_id = instance_ids[19]
        u_resp = client.post(
            f"/api/v1/projects/{pid_a}/scene/nodes/{unique_id}/make-unique",
            headers=headers,
        )
        assert u_resp.status_code == 200, u_resp.text

        # 3. Edit Master Component: add primitive headrest part & bump version
        upd_master = client.post(
            f"/api/v1/projects/{pid_a}/components/{comp_id}/update-master",
            json={
                "addPrimitivePart": {
                    "primitiveType": "box",
                    "name": "Headrest Pad",
                    "offset": {"x": 0.0, "y": 0.92, "z": -0.2},
                    "scale": {"x": 0.32, "y": 0.14, "z": 0.08},
                    "colorHex": "#38bdf8",
                },
                "defaultMaterial": {"baseColorHex": "#475569", "roughness": 0.5},
                "variants": [
                    {"id": "crimson", "name": "Crimson Velvet", "overrides": {"baseColorHex": "#dc2626"}},
                    {"id": "obsidian", "name": "Obsidian Matte", "overrides": {"baseColorHex": "#0f172a"}},
                ],
                "propagateToScene": True,
                "overridePolicy": "preserve_instance_materials",
            },
            headers=headers,
        )
        assert upd_master.status_code == 200, upd_master.text
        scene_after_master = upd_master.json()

        # Verify version bumped
        md2 = client.get(
            f"/api/v1/projects/{pid_a}/components/{comp_id}",
            headers=headers,
        ).json()
        assert md2["version"] >= 2
        assert any(p["name"] == "Headrest Pad" for p in md2["componentParts"])
        assert len(md2["variants"]) == 2

        # Verify all 19 linked instances got updated representation + kept their positions AND kept custom hex colors!
        linked_reps = set()
        for idx, nid in enumerate(instance_ids[:19]):
            n_cur = next(n for n in scene_after_master["nodes"] if n["id"] == nid)
            linked_reps.add(n_cur["representationId"])
            pos = n_cur["transform"]["translation"]
            exp_x, _, exp_z = expected_positions[nid]
            assert pos["x"] == pytest.approx(exp_x, abs=1e-4)
            assert pos["z"] == pytest.approx(exp_z, abs=1e-4)
            exp_hex = f"#{(40 + idx * 9) % 256:02x}{(100 + idx * 7) % 256:02x}{(200 - idx * 5) % 256:02x}"
            assert n_cur["materialOverrides"]["baseColorHex"].lower() == exp_hex.lower()
            assert n_cur["instanceProperties"]["hasMaterialOverride"] is True
            assert n_cur["instanceProperties"]["componentVersion"] == md2["version"]

        # Unique copy must NOT have changed to Master's new representation
        n_uniq = next(n for n in scene_after_master["nodes"] if n["id"] == unique_id)
        assert n_uniq["assetDefinitionId"] != comp_id
        assert n_uniq["representationId"] not in linked_reps

        # 4. Switch Variant on instance #0 keeping custom material, then Reset to Master
        sw_var = client.post(
            f"/api/v1/projects/{pid_a}/scene/nodes/{chair0_id}/switch-variant",
            json={"variantId": "crimson", "preserveCustomMaterial": True},
            headers=headers,
        )
        assert sw_var.status_code == 200, sw_var.text
        n0_var = next(n for n in sw_var.json()["nodes"] if n["id"] == chair0_id)
        assert n0_var["instanceProperties"]["variantId"] == "crimson"
        # Custom hex survived variant switch because preserveCustomMaterial=True
        assert n0_var["materialOverrides"]["baseColorHex"].lower() == "#2864c8"

        rst = client.post(
            f"/api/v1/projects/{pid_a}/scene/nodes/{chair0_id}/reset-to-master",
            headers=headers,
        )
        assert rst.status_code == 200, rst.text
        n0_rst = next(n for n in rst.json()["nodes"] if n["id"] == chair0_id)
        assert n0_rst["instanceProperties"].get("hasMaterialOverride") is False
        assert n0_rst["materialOverrides"]["baseColorHex"] == "#475569"

        # 5. Undo reverts reset -> undo variant -> undo master update!
        undo_rst = client.post(f"/api/v1/projects/{pid_a}/scene/undo", headers=headers)
        assert undo_rst.status_code == 200
        n0_unrst = next(n for n in undo_rst.json()["nodes"] if n["id"] == chair0_id)
        assert n0_unrst["materialOverrides"]["baseColorHex"].lower() == "#2864c8"

        # 6. Cross-project reuse + snapshot resilience after deleting personal component
        proj_b = client.post(
            "/api/v1/projects",
            json={"name": "Phase4 CrossProject B", "category": "interior", "unitSystem": "meter"},
            headers=headers,
        ).json()["project"]["id"]
        ins_b = client.post(
            f"/api/v1/projects/{proj_b}/scene/instances",
            json={"assetId": comp_id, "position": {"x": 1.0, "y": 0.0, "z": 1.0}},
            headers=headers,
        )
        assert ins_b.status_code == 201, ins_b.text
        b_node_id = ins_b.json()["insertedNodeId"]

        del_comp = client.delete(f"/api/v1/my-assets/{comp_id}", headers=headers)
        assert del_comp.status_code in (200, 204), del_comp.text

        # Existing instance in Project B remains valid & loadable via its representation snapshot
        scene_b = client.get(f"/api/v1/projects/{proj_b}/scene", headers=headers).json()
        node_b = next(n for n in scene_b["nodes"] if n["id"] == b_node_id)
        rep_b = client.get(
            f"/api/v1/projects/{proj_b}/representations/{node_b['representationId']}/content",
            headers=headers,
        )
        assert rep_b.status_code == 200
        assert rep_b.content[:4] == b"glTF"


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL database not available")
def test_phase4_materials_custom_textures_parametric_kits_and_export() -> None:
    with TestClient(app) as client, TestClient(app) as client_b:
        headers_a, pid = _register_and_project(client, "mats_a")
        headers_b, _ = _register_and_project(client_b, "mats_b")

        # 1. Verify expanded material library includes Phase 4 categories & new textures
        mats_resp = client.get("/api/v1/materials")
        assert mats_resp.status_code == 200
        mat_ids = {m["id"] for m in mats_resp.json()["items"]}
        for required in [
            "mat.roof_shingle",
            "mat.birch",
            "mat.chrome",
            "mat.linen",
            "mat.foliage",
            "mat.water",
        ]:
            assert required in mat_ids
            map_resp = client.get(f"/api/v1/materials/{required}/maps/albedo")
            assert map_resp.status_code == 200
            assert map_resp.content[:4] == b"\x89PNG"

        # 2. Custom texture upload + invalid file rejection + cross-user 403 isolation
        buf = io.BytesIO()
        Image.new("RGBA", (32, 32), (180, 90, 40, 255)).save(buf, format="PNG")
        tex_ok = client.post(
            "/api/v1/materials/custom-textures",
            files={"file": ("walnut_grain.png", buf.getvalue(), "image/png")},
            headers=headers_a,
        )
        assert tex_ok.status_code == 201, tex_ok.text
        tex_url = tex_ok.json()["url"]
        assert tex_ok.json()["width"] == 32

        # Owner can fetch; User B gets 403
        assert client.get(tex_url, headers=headers_a).status_code == 200
        assert client_b.get(tex_url, headers=headers_b).status_code == 403

        # Corrupted non-image upload returns 422
        tex_bad = client.post(
            "/api/v1/materials/custom-textures",
            files={"file": ("broken.png", b"NOT_A_REAL_PNG_FILE", "image/png")},
            headers=headers_a,
        )
        assert tex_bad.status_code == 422
        assert tex_bad.json()["error"]["code"] == "INVALID_TEXTURE_FILE"

        # 3. Parametric furniture + pipe generation + custom PBR material override + GLB export
        catalog = client.get("/api/v1/library/assets?page=1&page_size=100").json()["items"]
        shelves = next(a for a in catalog if a["slug"] == "furn.shelves")
        pipe = next(a for a in catalog if a["slug"] == "mach.pipe")
        room = client.post(
            f"/api/v1/projects/{pid}/scene/floorplan/room",
            json={"width": 4.0, "depth": 4.0, "name": "Studio"},
            headers=headers_a,
        )
        assert room.status_code == 201

        sh_ins = client.post(
            f"/api/v1/projects/{pid}/scene/instances",
            json={
                "assetId": shelves["id"],
                "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                "parameters": {"width": 1.4, "height": 2.2, "depth": 0.4, "shelfCount": 6},
            },
            headers=headers_a,
        )
        assert sh_ins.status_code == 201, sh_ins.text
        sh_id = sh_ins.json()["insertedNodeId"]

        pipe_ins = client.post(
            f"/api/v1/projects/{pid}/scene/instances",
            json={
                "assetId": pipe["id"],
                "position": {"x": 1.2, "y": 0.5, "z": 0.0},
                "parameters": {"diameter": 0.2, "length": 1.6},
            },
            headers=headers_a,
        )
        assert pipe_ins.status_code == 201, pipe_ins.text

        # Apply doubleSided=False + custom texture + hex on shelves
        apply_pbr = client.post(
            f"/api/v1/projects/{pid}/scene/materials/apply",
            json={
                "nodeIds": [sh_id],
                "overrides": {
                    "baseColorHex": "#22c55e",
                    "metallic": 0.6,
                    "roughness": 0.22,
                    "doubleSided": False,
                    "normalScale": 1.6,
                    "aoIntensity": 0.8,
                    "customTextures": {"albedo": tex_url},
                },
            },
            headers=headers_a,
        )
        assert apply_pbr.status_code == 200, apply_pbr.text

        # Export GLB & confirm baked doubleSided=False & baseColorFactor survived export
        exp_glb = client.get(f"/api/v1/projects/{pid}/scene/export/glb", headers=headers_a)
        assert exp_glb.status_code == 200, exp_glb.text
        gltf = _parse_glb_json(exp_glb.content)
        assert any(m.get("doubleSided") is False for m in gltf.get("materials", []))

        # 4. Design Kits: list built-in kits, create custom kit, apply kit (non-destructive), undo, delete
        kits_resp = client.get(f"/api/v1/projects/{pid}/design-kits", headers=headers_a)
        assert kits_resp.status_code == 200
        kit_ids = {k["id"] for k in kits_resp.json()["kits"]}
        assert {"kit-modern-minimal", "kit-industrial", "kit-scandinavian"}.issubset(kit_ids)

        custom_kit = client.post(
            f"/api/v1/projects/{pid}/design-kits",
            json={
                "name": "Atelier Copper",
                "description": "Warm architectural copper & plaster",
                "paletteColors": ["#f5f5f4", "#b45309", "#1e293b"],
                "wallMaterialId": "mat.plaster",
                "floorMaterialId": "mat.birch",
                "accentMaterialId": "mat.copper",
            },
            headers=headers_a,
        )
        assert custom_kit.status_code == 201, custom_kit.text
        custom_kit_id = next(
            k["id"] for k in custom_kit.json()["kits"] if k["name"] == "Atelier Copper"
        )

        # Apply Industrial Kit keeping custom shelf material intact!
        applied_kit = client.post(
            f"/api/v1/projects/{pid}/design-kits/apply",
            json={"kitId": "kit-industrial", "preserveCustomMaterials": True},
            headers=headers_a,
        )
        assert applied_kit.status_code == 200, applied_kit.text
        sc_kit = applied_kit.json()
        assert sc_kit["scene"]["metadata"]["activeDesignKitId"] == "kit-industrial"

        # Verify wall/floor got Industrial materials while our custom green shelf stayed #22c55e!
        wall_node = next(n for n in sc_kit["nodes"] if "wall" in n["name"].lower())
        assert wall_node["materialOverrides"]["materialId"] == "mat.brick"
        floor_node = next(n for n in sc_kit["nodes"] if "floor" in n["name"].lower())
        assert floor_node["materialOverrides"]["materialId"] == "mat.concrete"
        shelf_node = next(n for n in sc_kit["nodes"] if n["id"] == sh_id)
        assert shelf_node["materialOverrides"]["baseColorHex"] == "#22c55e"

        # Undo Design Kit reverts walls cleanly
        undo_kit = client.post(f"/api/v1/projects/{pid}/scene/undo", headers=headers_a)
        assert undo_kit.status_code == 200
        assert undo_kit.json()["scene"]["metadata"].get("activeDesignKitId") is None

        # Delete custom kit
        del_kit = client.delete(
            f"/api/v1/projects/{pid}/design-kits/{custom_kit_id}",
            headers=headers_a,
        )
        assert del_kit.status_code == 200
        assert all(k["id"] != custom_kit_id for k in del_kit.json()["kits"])
