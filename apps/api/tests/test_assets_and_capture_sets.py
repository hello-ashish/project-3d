from __future__ import annotations

import io
import uuid

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models import UserModel
from app.db.session import check_database_health, get_session_factory
from app.main import app
from app.services.storage import get_storage_adapter


def _db_available() -> bool:
    ok, _, _ = check_database_health()
    return ok


def _make_textured_image_bytes(
    fmt: str = "JPEG",
    size: tuple[int, int] = (240, 180),
    seed_offset: int = 0,
    orientation: int | None = None,
) -> bytes:
    img = Image.new("RGB", size, (30 + seed_offset, 45, 70))
    draw = ImageDraw.Draw(img)
    if size[0] > 30 and size[1] > 40:
        for x in range(10, size[0] - 10, 16):
            draw.rectangle([x, 20, x + 8, size[1] - 20], fill=(220, 180 - (x % 90), 90))
    buf = io.BytesIO()
    if orientation is not None and fmt == "JPEG":
        exif = img.getexif()
        exif[274] = orientation  # EXIF Orientation tag
        exif[271] = "StarkCam"   # Make
        exif[272] = "SC-100"     # Model
        img.save(buf, format=fmt, exif=exif, quality=92)
    else:
        img.save(buf, format=fmt)
    return buf.getvalue()


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL is not reachable")
def test_phase2_asset_ingestion_validation_analysis_capture_sets_and_isolation(monkeypatch) -> None:
    user_a_email = f"asset-a-{uuid.uuid4()}@example.com"
    user_b_email = f"asset-b-{uuid.uuid4()}@example.com"
    password = "StrongPassword!123"

    client_a = TestClient(app)
    client_b = TestClient(app)

    try:
        reg_a = client_a.post(
            "/api/v1/auth/register",
            json={"email": user_a_email, "displayName": "Asset Owner", "password": password},
        )
        assert reg_a.status_code == 201
        csrf_a = reg_a.json()["csrfToken"]

        reg_b = client_b.post(
            "/api/v1/auth/register",
            json={"email": user_b_email, "displayName": "Other User", "password": password},
        )
        assert reg_b.status_code == 201
        csrf_b = reg_b.json()["csrfToken"]

        proj_resp = client_a.post(
            "/api/v1/projects",
            headers={"X-CSRF-Token": csrf_a},
            json={"name": "Facade Capture", "category": "building", "unitSystem": "meter"},
        )
        assert proj_resp.status_code == 201
        project_id = proj_resp.json()["project"]["id"]

        # 1. Future format registry check
        formats_resp = client_a.get(f"/api/v1/projects/{project_id}/assets/formats")
        assert formats_resp.status_code == 200
        formats_by_ext = {f["extension"]: f for f in formats_resp.json()}
        assert formats_by_ext[".jpg"]["supportedForUpload"] is True
        assert formats_by_ext[".ply"]["supportedForUpload"] is False
        assert formats_by_ext[".glb"]["supportedForUpload"] is False

        # 2. Reject malicious / spoofed extension (.jpg containing HTML/script)
        spoofed = client_a.post(
            f"/api/v1/projects/{project_id}/assets",
            headers={"X-CSRF-Token": csrf_a},
            files={"file": ("evil.jpg", b"<html><script>alert(1)</script></html>", "image/jpeg")},
        )
        assert spoofed.status_code == 415
        assert spoofed.json()["error"]["code"] == "INVALID_IMAGE_SIGNATURE"

        # 3. Reject unsupported future format (.ply)
        future_ply = client_a.post(
            f"/api/v1/projects/{project_id}/assets",
            headers={"X-CSRF-Token": csrf_a},
            files={"file": ("scan.ply", b"ply\nformat ascii 1.0\n", "application/octet-stream")},
        )
        assert future_ply.status_code == 415
        assert future_ply.json()["error"]["code"] == "UNSUPPORTED_FUTURE_FORMAT"

        # 4. Reject too-small dimensions (< 64px)
        tiny_bytes = _make_textured_image_bytes(fmt="PNG", size=(32, 32))
        tiny_resp = client_a.post(
            f"/api/v1/projects/{project_id}/assets",
            headers={"X-CSRF-Token": csrf_a},
            files={"file": ("tiny.png", tiny_bytes, "image/png")},
        )
        assert tiny_resp.status_code == 400
        assert tiny_resp.json()["error"]["code"] == "IMAGE_DIMENSIONS_TOO_SMALL"

        # 5. Reject oversized file
        settings = get_settings()
        monkeypatch.setattr(settings, "MAX_UPLOAD_FILE_BYTES", 512)
        large_bytes = _make_textured_image_bytes(fmt="JPEG", size=(300, 200))
        oversized = client_a.post(
            f"/api/v1/projects/{project_id}/assets",
            headers={"X-CSRF-Token": csrf_a},
            files={"file": ("huge.jpg", large_bytes, "image/jpeg")},
        )
        assert oversized.status_code == 413
        assert oversized.json()["error"]["code"] == "FILE_TOO_LARGE"
        monkeypatch.undo()

        # 6. Upload valid JPEG with EXIF Orientation=6 (rotated 90deg -> normalized dimensions flip!)
        jpg_bytes = _make_textured_image_bytes(fmt="JPEG", size=(240, 160), orientation=6)
        up1 = client_a.post(
            f"/api/v1/projects/{project_id}/assets",
            headers={"X-CSRF-Token": csrf_a},
            files={"file": ("shot_01.jpg", jpg_bytes, "image/jpeg")},
        )
        assert up1.status_code == 201, up1.text
        asset1 = up1.json()
        asset1_id = asset1["id"]
        assert asset1["width"] == 160
        assert asset1["height"] == 240
        assert asset1["orientationNormalized"] is True
        assert asset1["cameraMetadata"]["make"] == "StarkCam"
        assert asset1["cameraMetadata"]["poseStatus"] == "unknown_uncalibrated"
        assert asset1["analysisReport"]["sharpnessScore"] > 0

        # 7. Exact checksum duplicate rejection
        dup = client_a.post(
            f"/api/v1/projects/{project_id}/assets",
            headers={"X-CSRF-Token": csrf_a},
            files={"file": ("shot_01_copy.jpg", jpg_bytes, "image/jpeg")},
        )
        assert dup.status_code == 409
        assert dup.json()["error"]["code"] == "DUPLICATE_ASSET"

        # 8. Upload PNG and WebP
        png_bytes = _make_textured_image_bytes(fmt="PNG", size=(220, 180), seed_offset=20)
        up2 = client_a.post(
            f"/api/v1/projects/{project_id}/assets",
            headers={"X-CSRF-Token": csrf_a},
            files={"file": ("shot_02.png", png_bytes, "image/png")},
        )
        assert up2.status_code == 201
        asset2_id = up2.json()["id"]

        webp_bytes = _make_textured_image_bytes(fmt="WEBP", size=(220, 180), seed_offset=40)
        up3 = client_a.post(
            f"/api/v1/projects/{project_id}/assets",
            headers={"X-CSRF-Token": csrf_a},
            files={"file": ("shot_03.webp", webp_bytes, "image/webp")},
        )
        assert up3.status_code == 201
        asset3_id = up3.json()["id"]

        # 9. Verify streaming thumbnail and full image
        thumb_resp = client_a.get(f"/api/v1/projects/{project_id}/assets/{asset1_id}/thumbnail")
        assert thumb_resp.status_code == 200
        assert thumb_resp.headers["content-type"].startswith("image/webp")

        file_resp = client_a.get(f"/api/v1/projects/{project_id}/assets/{asset1_id}/file")
        assert file_resp.status_code == 200
        assert file_resp.headers["content-type"].startswith("image/jpeg")

        # 10. Capture sets: create, rename, add/remove, check coverage status
        cs_resp = client_a.post(
            f"/api/v1/projects/{project_id}/capture-sets",
            headers={"X-CSRF-Token": csrf_a},
            json={"name": "Front Wall", "assetIds": [asset1_id, asset2_id]},
        )
        assert cs_resp.status_code == 201
        cs = cs_resp.json()
        cs_id = cs["id"]
        assert cs["coverageStatus"]["totalImages"] == 2
        assert cs["coverageStatus"]["level"] == "insufficient"

        cs_add = client_a.post(
            f"/api/v1/projects/{project_id}/capture-sets/{cs_id}/assets",
            headers={"X-CSRF-Token": csrf_a},
            json={"assetIds": [asset3_id]},
        )
        assert cs_add.status_code == 200
        assert cs_add.json()["coverageStatus"]["totalImages"] == 3

        cs_ren = client_a.patch(
            f"/api/v1/projects/{project_id}/capture-sets/{cs_id}",
            headers={"X-CSRF-Token": csrf_a},
            json={"name": "Front Wall Orbit"},
        )
        assert cs_ren.status_code == 200
        assert cs_ren.json()["name"] == "Front Wall Orbit"

        # 11. Cross-user access prevention
        assert client_b.get(f"/api/v1/projects/{project_id}/assets").status_code == 404
        assert client_b.get(f"/api/v1/projects/{project_id}/assets/{asset1_id}/file").status_code == 404
        assert client_b.get(f"/api/v1/projects/{project_id}/capture-sets").status_code == 404
        assert (
            client_b.delete(
                f"/api/v1/projects/{project_id}/assets/{asset1_id}",
                headers={"X-CSRF-Token": csrf_b},
            ).status_code
            == 404
        )

        # 12. Delete individual & batch assets and verify storage cleanup
        storage_key_1 = asset1["storageKey"]
        adapter = get_storage_adapter()
        assert adapter.exists(storage_key_1)

        del1 = client_a.delete(
            f"/api/v1/projects/{project_id}/assets/{asset1_id}",
            headers={"X-CSRF-Token": csrf_a},
        )
        assert del1.status_code == 200
        assert not adapter.exists(storage_key_1)

        batch_del = client_a.post(
            f"/api/v1/projects/{project_id}/assets/batch-delete",
            headers={"X-CSRF-Token": csrf_a},
            json={"assetIds": [asset2_id, asset3_id]},
        )
        assert batch_del.status_code == 200
        assert batch_del.json()["deletedCount"] == 2

    finally:
        with get_session_factory()() as db:
            for email in (user_a_email, user_b_email):
                u = db.scalar(select(UserModel).where(UserModel.email == email))
                if u is not None:
                    db.delete(u)
            db.commit()
