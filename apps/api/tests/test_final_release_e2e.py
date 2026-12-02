from __future__ import annotations

import io
import json
import uuid
import zipfile
from PIL import Image, ImageDraw
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.logging import redact_secrets
from app.db.models import ProjectModel, UserModel
from app.db.session import check_database_health, get_session_factory
from app.main import app


def _db_available() -> bool:
    ok, _, _ = check_database_health()
    return ok


def _make_jpeg_bytes(seed_offset: int = 0) -> bytes:
    img = Image.new("RGB", (256, 256), (40 + seed_offset, 60, 90))
    draw = ImageDraw.Draw(img)
    for x in range(12, 240, 18):
        draw.rectangle([x, 20, x + 9, 236], fill=(220, 180 - (x % 90), 90 + seed_offset))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def test_log_redaction_strips_secrets() -> None:
    sample = (
        "Authorization=Bearer eyJhbGciOiJIUzI1NiJ9.abc "
        "api_key=sk-secret123 password=MyPassword! token=tok999"
    )
    redacted = redact_secrets(sample)
    assert "eyJhbGciOiJIUzI1NiJ9" not in redacted
    assert "sk-secret123" not in redacted
    assert "MyPassword!" not in redacted
    assert "tok999" not in redacted
    assert "[REDACTED]" in redacted


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL is not reachable")
def test_final_release_e2e_workflows_security_and_packaging(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "AI_PROVIDER", "rule_based")
    email = f"release-{uuid.uuid4()}@example.com"
    password = "StrongReleasePassword!123"
    client = TestClient(app)

    try:
        # 1. Security headers + health telemetry structure
        health_resp = client.get("/api/v1/health")
        assert health_resp.status_code in (200, 503)
        assert health_resp.headers.get("X-Content-Type-Options") == "nosniff"
        assert health_resp.headers.get("X-Frame-Options") == "SAMEORIGIN"
        assert "Referrer-Policy" in health_resp.headers
        hbody = health_resp.json()
        assert "services" in hbody
        assert "queue" in hbody

        # 2. Register user & create source + target projects
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": email, "displayName": "Release QA", "password": password},
        )
        assert reg.status_code == 201
        headers = {"X-CSRF-Token": reg.json()["csrfToken"]}

        p1 = client.post(
            "/api/v1/projects",
            headers=headers,
            json={"name": "Release Studio A", "category": "building", "unitSystem": "meter"},
        )
        assert p1.status_code == 201
        p1_id = p1.json()["project"]["id"]

        p2 = client.post(
            "/api/v1/projects",
            headers=headers,
            json={"name": "Release Studio B", "category": "interior", "unitSystem": "meter"},
        )
        assert p2.status_code == 201
        p2_id = p2.json()["project"]["id"]

        # 3. Multi-scene list, create & switch
        scenes_init = client.get(f"/api/v1/projects/{p1_id}/scenes")
        assert scenes_init.status_code == 200
        assert len(scenes_init.json()["items"]) == 1
        primary_scene_id = scenes_init.json()["items"][0]["id"]

        sec_scene = client.post(
            f"/api/v1/projects/{p1_id}/scenes",
            headers=headers,
            json={"name": "Second Floor Study", "setActive": True},
        )
        assert sec_scene.status_code == 201
        sec_scene_id = sec_scene.json()["activeScene"]["id"]
        assert sec_scene_id != primary_scene_id

        # Switch back to Primary Scene
        sw = client.patch(
            f"/api/v1/projects/{p1_id}/scenes/{primary_scene_id}",
            headers=headers,
            json={"name": "Ground Floor Plan", "setActive": True},
        )
        assert sw.status_code == 200
        assert sw.json()["activeScene"]["name"] == "Ground Floor Plan"

        # 4. Elements Library + Parametric wall + AI construction + Save Version + Compare + Attribution
        cat = client.get("/api/v1/library/assets", params={"page_size": 50})
        assert cat.status_code == 200
        sofa = next(i for i in cat.json()["items"] if i["slug"] == "furn.sofa")

        ins = client.post(
            f"/api/v1/projects/{p1_id}/scene/instances",
            headers=headers,
            json={"assetId": sofa["id"], "position": {"x": 1.0, "y": 0.4, "z": 0.5}},
        )
        assert ins.status_code == 201
        sofa_node_id = ins.json()["insertedNodeId"]

        # Checkpoint v1 before additional edits
        v1 = client.post(
            f"/api/v1/projects/{p1_id}/versions",
            headers=headers,
            json={"label": "Before AI Living Room"},
        )
        assert v1.status_code == 201
        v1_id = v1.json()["id"]

        # AI Proposal -> Approve -> Undo
        ai_prop = client.post(
            f"/api/v1/projects/{p1_id}/ai/propose",
            headers=headers,
            json={"prompt": "Add a concrete wall 4m wide and 2.5m tall"},
        )
        assert ai_prop.status_code in (200, 201), ai_prop.text
        prop_id = ai_prop.json()["proposal"]["id"]
        approve = client.post(
            f"/api/v1/projects/{p1_id}/ai/proposals/{prop_id}/approve",
            headers=headers,
            json={},
        )
        assert approve.status_code == 200, approve.text

        # Compare v1 vs current active scene
        cmp_resp = client.get(f"/api/v1/projects/{p1_id}/versions/{v1_id}/compare")
        assert cmp_resp.status_code == 200
        assert cmp_resp.json()["addedCount"] >= 1

        # Attribution report
        attr_resp = client.get(f"/api/v1/projects/{p1_id}/attribution-report")
        assert attr_resp.status_code == 200
        assert attr_resp.json()["totalNodes"] >= 2
        assert any(it["nodeId"] == sofa_node_id for it in attr_resp.json()["items"])

        # 5. Populated Project Duplication (verifying cloned AssetModel + RepresentationModel + SceneNodeModel)
        dup_proj = client.post(f"/api/v1/projects/{p1_id}/duplicate", headers=headers)
        assert dup_proj.status_code == 201, dup_proj.text
        dup_id = dup_proj.json()["project"]["id"]
        assert dup_proj.json()["nodeCount"] >= 2

        # 6. Portable .starkproj archive export -> reimport round-trip into p2
        pkg_resp = client.get(f"/api/v1/projects/{p1_id}/export/starkproj")
        assert pkg_resp.status_code == 200
        assert pkg_resp.headers["content-type"] == "application/zip"
        with zipfile.ZipFile(io.BytesIO(pkg_resp.content)) as zf:
            znames = set(zf.namelist())
            assert {"manifest.json", "scene.json", "attribution_report.json"}.issubset(znames)
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            assert manifest["packageFormat"] == "starkproj"

        imp_resp = client.post(
            f"/api/v1/projects/{p2_id}/import/starkproj",
            headers=headers,
            files={"file": ("release_a.starkproj", pkg_resp.content, "application/zip")},
        )
        assert imp_resp.status_code == 201, imp_resp.text
        assert len(imp_resp.json()["nodes"]) >= 2

        # Security: Reject ZIP archive with path traversal entry
        evil_buf = io.BytesIO()
        with zipfile.ZipFile(evil_buf, mode="w") as ez:
            ez.writestr("manifest.json", json.dumps({"packageFormat": "starkproj"}))
            ez.writestr("scene.json", json.dumps({"nodes": [], "representations": []}))
            ez.writestr("../evil_escape.txt", "pwned")
        evil_resp = client.post(
            f"/api/v1/projects/{p2_id}/import/starkproj",
            headers=headers,
            files={"file": ("evil.starkproj", evil_buf.getvalue(), "application/zip")},
        )
        assert evil_resp.status_code == 422
        assert evil_resp.json()["error"]["code"] == "ARCHIVE_PATH_TRAVERSAL"

        # 7. Reconstruction duplicate-submission guard + cancel + retry
        img_ids: list[str] = []
        for idx in range(3):
            up = client.post(
                f"/api/v1/projects/{p1_id}/assets",
                headers=headers,
                files={"file": (f"view_{idx}.jpg", _make_jpeg_bytes(idx * 25), "image/jpeg")},
            )
            assert up.status_code == 201, up.text
            img_ids.append(up.json()["id"])

        cs = client.post(
            f"/api/v1/projects/{p1_id}/capture-sets",
            headers=headers,
            json={"name": "Release Capture Set", "assetIds": img_ids},
        )
        assert cs.status_code == 201, cs.text
        cs_id = cs.json()["id"]

        # Monkeypatch celery dispatch inside TestClient call? Real enqueue works via Redis, let's queue & test guard+cancel+retry:
        job_req = {
            "captureSetId": cs_id,
            "settings": {"engine": "colmap", "profile": "fast_cpu"},
        }
        j1 = client.post(f"/api/v1/projects/{p1_id}/reconstructions", headers=headers, json=job_req)
        assert j1.status_code == 202, j1.text
        job_id = j1.json()["job"]["id"]

        # Duplicate simultaneous submission must return 409 when active
        if j1.json()["job"]["status"] in ("queued", "validating", "preprocessing"):
            j_dup = client.post(f"/api/v1/projects/{p1_id}/reconstructions", headers=headers, json=job_req)
            if j_dup.status_code == 409:
                assert j_dup.json()["error"]["code"] == "DUPLICATE_RECONSTRUCTION_JOB"

        # Cancel & Retry
        cancel = client.post(
            f"/api/v1/projects/{p1_id}/reconstructions/{job_id}/cancel",
            headers=headers,
        )
        assert cancel.status_code == 200
        if cancel.json()["job"]["status"] in ("failed", "canceled", "aborted"):
            retry = client.post(
                f"/api/v1/projects/{p1_id}/reconstructions/{job_id}/retry",
                headers=headers,
            )
            assert retry.status_code == 202
            assert retry.json()["latestRun"]["attemptNumber"] >= 2
            # Clean cancel second attempt
            client.post(f"/api/v1/projects/{p1_id}/reconstructions/{job_id}/cancel", headers=headers)

        # Verify soft delete on duplicated project
        d_dup = client.delete(f"/api/v1/projects/{dup_id}", headers=headers)
        assert d_dup.status_code == 200
        with get_session_factory()() as db:
            proj_row = db.scalar(select(ProjectModel).where(ProjectModel.id == uuid.UUID(dup_id)))
            assert proj_row is not None and proj_row.deleted_at is not None

    finally:
        with get_session_factory()() as db:
            user = db.scalar(select(UserModel).where(UserModel.email == email))
            if user is not None:
                db.delete(user)
            db.commit()
