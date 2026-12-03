from __future__ import annotations

import io
import json
import uuid
import zipfile

import pytest
from fastapi.testclient import TestClient
from stark_shared_types import HardwareCapabilities

from app.api.v1.endpoints import package as package_endpoint
from app.core.config import get_settings
from app.db.session import check_database_health
from app.main import app


def _db_available() -> bool:
    ok, _, _ = check_database_health()
    return ok


def _minimal_glb_bytes() -> bytes:
    import struct

    positions = struct.pack("<9f", -0.5, 0.0, -0.5, 0.5, 0.0, -0.5, 0.0, 1.0, 0.5)
    bin_pad = (4 - (len(positions) % 4)) % 4
    bin_data = positions + (b"\x00" * bin_pad)
    gltf = {
        "asset": {"version": "2.0", "generator": "stark-audit-test"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": "TestMesh"}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "mode": 4}]}],
        "buffers": [{"byteLength": len(positions)}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(positions), "target": 34962}],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": 3,
                "type": "VEC3",
                "min": [-0.5, 0.0, -0.5],
                "max": [0.5, 1.0, 0.5],
            }
        ],
    }
    json_raw = json.dumps(gltf).encode("utf-8")
    json_pad = (4 - (len(json_raw) % 4)) % 4
    json_data = json_raw + (b" " * json_pad)
    total = 12 + 8 + len(json_data) + 8 + len(bin_data)
    return (
        b"glTF"
        + struct.pack("<II", 2, total)
        + struct.pack("<I", len(json_data))
        + b"JSON"
        + json_data
        + struct.pack("<I", len(bin_data))
        + b"BIN\x00"
        + bin_data
    )


def _register_and_project(client: TestClient, tag: str) -> tuple[dict[str, str], str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"audit-{tag}-{uuid.uuid4()}@example.com",
            "displayName": "Audit Engineer",
            "password": "StarkPassword123!",
        },
    )
    assert reg.status_code == 201
    headers = {"X-CSRF-Token": reg.json()["csrfToken"]}
    proj = client.post(
        "/api/v1/projects",
        json={"name": f"Audit Project {tag}", "category": "interior", "unitSystem": "meter"},
        headers=headers,
    )
    assert proj.status_code in (200, 201)
    return headers, proj.json()["project"]["id"]


def test_health_reads_worker_capabilities_from_redis(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.api.v1.endpoints.health.check_database_health",
        lambda: (True, 1.0, "ok"),
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.health.check_redis_health",
        lambda: (True, 0.5, "ok"),
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.health.check_storage_health",
        lambda: (True, 0.5, "ok"),
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.health.check_worker_health",
        lambda: ("healthy", 1.2, "Active worker(s): celery@worker"),
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.health._read_cached_worker_capabilities",
        lambda _redis_ok: HardwareCapabilities(
            cpuCores=8,
            cudaAvailable=False,
            gpuName=None,
            colmapAvailable=True,
            colmapVersion="3.9.1",
            open3dAvailable=True,
            open3dVersion="0.18.0",
            supportsDenseStereo=False,
            recommendedProfile="balanced_cpu",
            hardwareNotes=[],
        ),
    )

    client = TestClient(app)
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "healthy"
    assert body["services"]["reconstructionEngine"]["status"] == "healthy"
    assert "COLMAP 3.9.1" in body["services"]["reconstructionEngine"]["detail"]
    assert body["services"]["gpuWorker"]["status"] == "unconfigured"


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL is not reachable")
def test_starkproj_rejects_format_injection_symlink_and_streaming_zip_limit(monkeypatch) -> None:
    client = TestClient(app)
    headers, project_id = _register_and_project(client, "pkgsec")

    # 1. Extension/path injection in rep_spec["format"]
    bad_ext_zip = io.BytesIO()
    with zipfile.ZipFile(bad_ext_zip, "w") as zf:
        zf.writestr("manifest.json", json.dumps({"packageFormat": "starkproj"}))
        zf.writestr(
            "scene.json",
            json.dumps(
                {
                    "nodes": [],
                    "representations": [
                        {
                            "id": str(uuid.uuid4()),
                            "archivePath": "assets/evil.bin",
                            "format": "../../pwn",
                        }
                    ],
                }
            ),
        )
        zf.writestr("assets/evil.bin", b"payload")
    resp_ext = client.post(
        f"/api/v1/projects/{project_id}/import/starkproj",
        files={"file": ("bad_ext.starkproj", bad_ext_zip.getvalue(), "application/zip")},
        headers=headers,
    )
    assert resp_ext.status_code == 422
    assert resp_ext.json()["error"]["code"] == "INVALID_REPRESENTATION_FORMAT"

    # 2. UNIX symlink entry inside ZIP
    sym_zip = io.BytesIO()
    with zipfile.ZipFile(sym_zip, "w") as zf:
        zf.writestr("manifest.json", json.dumps({"packageFormat": "starkproj"}))
        zf.writestr("scene.json", json.dumps({"nodes": [], "representations": []}))
        info = zipfile.ZipInfo("assets/symlink_member")
        info.create_system = 3
        info.external_attr = 0o120777 << 16
        zf.writestr(info, "/etc/passwd")
    resp_sym = client.post(
        f"/api/v1/projects/{project_id}/import/starkproj",
        files={"file": ("symlink.starkproj", sym_zip.getvalue(), "application/zip")},
        headers=headers,
    )
    assert resp_sym.status_code == 422
    assert resp_sym.json()["error"]["code"] == "UNSAFE_ARCHIVE_SYMLINK"

    # 3. Streaming decompression budget enforcement regardless of entry header tampering
    monkeypatch.setattr(package_endpoint, "MAX_STARKPROJ_UNCOMPRESSED_BYTES", 512)
    bomb_zip = io.BytesIO()
    with zipfile.ZipFile(bomb_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps({"packageFormat": "starkproj"}))
        zf.writestr(
            "scene.json",
            json.dumps({"nodes": [{"id": str(uuid.uuid4()), "name": "A" * 1024}], "representations": []}),
        )
    resp_bomb = client.post(
        f"/api/v1/projects/{project_id}/import/starkproj",
        files={"file": ("bomb.starkproj", bomb_zip.getvalue(), "application/zip")},
        headers=headers,
    )
    assert resp_bomb.status_code == 422
    assert resp_bomb.json()["error"]["code"] == "ARCHIVE_SIZE_LIMIT"


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL is not reachable")
def test_ai_room_5x4x3_two_windows_door_sofa_coffee_table_bounds_and_undo(monkeypatch) -> None:
    monkeypatch.setenv("AI_PROVIDER", "rule_based")
    get_settings.cache_clear()
    client = TestClient(app)
    headers, project_id = _register_and_project(client, "airoom")

    # Add an existing wall first to ensure Rule 7 never steals room creation prompts
    add_wall = client.post(
        f"/api/v1/projects/{project_id}/ai/propose",
        json={"prompt": "Add a wall", "autoApprove": True},
        headers=headers,
    )
    assert add_wall.status_code in (200, 201)

    prompt = (
        "Create a room measuring 5 metres by 4 metres with 3-metre-high walls, "
        "two windows, one door, a sofa and a coffee table"
    )
    propose = client.post(
        f"/api/v1/projects/{project_id}/ai/propose",
        json={"prompt": prompt, "autoApprove": False},
        headers=headers,
    )
    assert propose.status_code == 201
    prop_data = propose.json()["proposal"]
    assert prop_data["status"] == "pending_review"
    op_types = [op["operationType"] for op in prop_data["proposedOperations"]]
    assert op_types[0] == "create_room"
    assert op_types.count("instantiate_asset") == 2

    room_params = prop_data["proposedOperations"][0]["parameters"]
    assert room_params["width"] == 5.0
    assert room_params["length"] == 4.0
    assert room_params["height"] == 3.0
    assert room_params["windowCount"] == 2
    assert room_params["doorCount"] == 1

    approve = client.post(
        f"/api/v1/projects/{project_id}/ai/proposals/{prop_data['id']}/approve",
        json={},
        headers=headers,
    )
    assert approve.status_code == 200
    approve_body = approve.json()
    assert len(approve_body["proposal"]["resultingOperationIds"]) == 1

    nodes = approve_body["sceneGraph"]["nodes"]
    names = [n["name"] for n in nodes]
    for expected in (
        "Room Floor Slab",
        "North Wall",
        "South Wall",
        "West Wall",
        "East Wall",
        "Room Window 1",
        "Room Window 2",
        "Room Door",
        "Modern Sofa",
        "Coffee Table",
    ):
        assert expected in names, f"Missing {expected} in {names}"

    # Verify translated world bounds on North Wall (z near -1.91, NOT centered at 0)
    north_wall = next(n for n in nodes if n["name"] == "North Wall")
    assert north_wall["bounds"]["max"]["z"] < -1.5

    # Verify atomic Undo removes the whole AI room batch and Redo restores it
    undo_resp = client.post(f"/api/v1/projects/{project_id}/scene/undo", headers=headers)
    assert undo_resp.status_code == 200
    after_undo_names = [n["name"] for n in undo_resp.json()["nodes"]]
    assert "Room Floor Slab" not in after_undo_names
    assert "Coffee Table" not in after_undo_names

    redo_resp = client.post(f"/api/v1/projects/{project_id}/scene/redo", headers=headers)
    assert redo_resp.status_code == 200
    after_redo_names = [n["name"] for n in redo_resp.json()["nodes"]]
    assert "Room Window 2" in after_redo_names
    assert "Modern Sofa" in after_redo_names


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL is not reachable")
def test_private_personal_asset_cache_control_and_representation_filename_sanitization() -> None:
    client = TestClient(app)
    headers, project_id = _register_and_project(client, "privcache")
    glb_bytes = _minimal_glb_bytes()

    inspect_resp = client.post(
        "/api/v1/assets3d/inspect",
        files={"file": ("private_wedge.glb", glb_bytes, "model/gltf-binary")},
        headers=headers,
    )
    assert inspect_resp.status_code == 200
    staging_key = inspect_resp.json()["stagingKey"]

    import_resp = client.post(
        f"/api/v1/projects/{project_id}/assets3d/import",
        json={
            "stagingKey": staging_key,
            "filename": "private_wedge.glb",
            "format": "glb",
            "name": "Private Audit Wedge",
            "category": "shapes",
            "saveToPersonalLibrary": True,
        },
        headers=headers,
    )
    assert import_resp.status_code == 201
    personal_asset_id = import_resp.json()["assetDefinitionId"]
    assert personal_asset_id is not None

    thumb_resp = client.get(f"/api/v1/library/assets/{personal_asset_id}/thumbnail")
    assert thumb_resp.status_code == 200
    assert thumb_resp.headers.get("cache-control", "").startswith("private")

    model_resp = client.get(f"/api/v1/library/assets/{personal_asset_id}/model")
    assert model_resp.status_code == 200
    assert model_resp.headers.get("cache-control", "").startswith("private")

    # Verify traversal filename sanitization on representation import
    rep_resp = client.post(
        f"/api/v1/projects/{project_id}/representations/import",
        data={"kind": "triangle_mesh", "name": "Sanitized Mesh"},
        files={"file": ("../../../../escape.glb", glb_bytes, "model/gltf-binary")},
        headers=headers,
    )
    assert rep_resp.status_code == 201
    assert any(n["name"] == "Sanitized Mesh" for n in rep_resp.json()["nodes"])
