from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.models import ProjectModel, UserModel
from app.db.session import check_database_health, get_session_factory
from app.main import app


def _db_available() -> bool:
    ok, _, _ = check_database_health()
    return ok


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL is not reachable")
def test_phase1_full_auth_and_project_isolation_journey() -> None:
    user_a_email = f"alpha-{uuid.uuid4()}@example.com"
    user_b_email = f"beta-{uuid.uuid4()}@example.com"
    password = "StrongPassword!123"

    client_a = TestClient(app)
    client_b = TestClient(app)

    try:
        # 1. Register User A
        reg_a = client_a.post(
            "/api/v1/auth/register",
            json={
                "email": user_a_email,
                "displayName": "Engineer Alpha",
                "password": password,
            },
        )
        assert reg_a.status_code == 201
        csrf_a = reg_a.json()["csrfToken"]
        user_a_id = reg_a.json()["user"]["id"]

        # Verify password is not stored in plaintext in PostgreSQL
        with get_session_factory()() as db:
            stored_user = db.scalar(select(UserModel).where(UserModel.id == uuid.UUID(user_a_id)))
            assert stored_user is not None
            assert stored_user.password_hash != password
            assert stored_user.password_hash.startswith("$argon2")

        # 2. CSRF protection check on mutating endpoint
        no_csrf = client_a.post(
            "/api/v1/projects",
            json={"name": "Blocked Project", "category": "general", "unitSystem": "meter"},
        )
        assert no_csrf.status_code == 403
        assert no_csrf.json()["error"]["code"] == "CSRF_VALIDATION_FAILED"

        # 3. Create "My Home"
        create_home = client_a.post(
            "/api/v1/projects",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "name": "My Home",
                "description": "Residential scan",
                "category": "building",
                "unitSystem": "meter",
            },
        )
        assert create_home.status_code == 201
        home_data = create_home.json()
        home_id = home_data["project"]["id"]
        home_scene_id = home_data["activeScene"]["id"]
        assert home_data["sceneCount"] == 1
        assert home_data["nodeCount"] == 0
        assert home_data["role"] == "owner"

        # 4. Create "Engine Prototype"
        create_engine = client_a.post(
            "/api/v1/projects",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "name": "Engine Prototype",
                "category": "machine",
                "unitSystem": "millimeter",
            },
        )
        assert create_engine.status_code == 201
        engine_data = create_engine.json()
        engine_id = engine_data["project"]["id"]
        engine_scene_id = engine_data["activeScene"]["id"]
        assert engine_id != home_id
        assert engine_scene_id != home_scene_id
        assert engine_data["nodeCount"] == 0

        # 5. Register User B and verify cross-user isolation
        reg_b = client_b.post(
            "/api/v1/auth/register",
            json={
                "email": user_b_email,
                "displayName": "Engineer Beta",
                "password": password,
            },
        )
        assert reg_b.status_code == 201
        csrf_b = reg_b.json()["csrfToken"]

        list_b = client_b.get("/api/v1/projects")
        assert list_b.status_code == 200
        assert list_b.json()["total"] == 0

        cross_get = client_b.get(f"/api/v1/projects/{home_id}")
        assert cross_get.status_code == 404

        cross_del = client_b.delete(
            f"/api/v1/projects/{home_id}",
            headers={"X-CSRF-Token": csrf_b},
        )
        assert cross_del.status_code == 404

        # 6. Logout and log back in as User A -> verify persistence
        logout_a = client_a.post(
            "/api/v1/auth/logout",
            headers={"X-CSRF-Token": csrf_a},
        )
        assert logout_a.status_code == 200

        after_logout = client_a.get("/api/v1/projects")
        assert after_logout.status_code == 401

        login_a = client_a.post(
            "/api/v1/auth/login",
            json={"email": user_a_email, "password": password},
        )
        assert login_a.status_code == 200
        csrf_a_2 = login_a.json()["csrfToken"]

        list_a = client_a.get("/api/v1/projects?sortBy=name&sortOrder=asc")
        assert list_a.status_code == 200
        names = [item["name"] for item in list_a.json()["items"]]
        assert names == ["Engine Prototype", "My Home"]

        # 7. Rename, update category, duplicate, and safely delete
        rename = client_a.patch(
            f"/api/v1/projects/{engine_id}",
            headers={"X-CSRF-Token": csrf_a_2},
            json={"name": "Engine Prototype Rev 2", "category": "general"},
        )
        assert rename.status_code == 200
        assert rename.json()["project"]["name"] == "Engine Prototype Rev 2"
        assert rename.json()["project"]["category"] == "general"

        duplicate_resp = client_a.post(
            f"/api/v1/projects/{home_id}/duplicate",
            headers={"X-CSRF-Token": csrf_a_2},
        )
        assert duplicate_resp.status_code == 201
        dup_id = duplicate_resp.json()["project"]["id"]
        assert dup_id != home_id
        assert duplicate_resp.json()["project"]["name"] == "My Home (Copy)"
        assert duplicate_resp.json()["project"]["category"] == "building"

        delete_dup = client_a.delete(
            f"/api/v1/projects/{dup_id}",
            headers={"X-CSRF-Token": csrf_a_2},
        )
        assert delete_dup.status_code == 200

        delete_resp = client_a.delete(
            f"/api/v1/projects/{engine_id}",
            headers={"X-CSRF-Token": csrf_a_2},
        )
        assert delete_resp.status_code == 200

        with get_session_factory()() as db:
            soft_deleted = db.scalar(
                select(ProjectModel).where(ProjectModel.id == uuid.UUID(engine_id))
            )
            assert soft_deleted is not None
            assert soft_deleted.deleted_at is not None
            assert soft_deleted.status == "deleted"

    finally:
        # Clean up test users (cascades to projects/scenes/sessions)
        with get_session_factory()() as db:
            for email in (user_a_email, user_b_email):
                u = db.scalar(select(UserModel).where(UserModel.email == email))
                if u is not None:
                    db.delete(u)
            db.commit()
