from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app


def test_health_endpoint_reports_dependencies(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.api.v1.endpoints.health.check_database_health",
        lambda: (True, 1.2, "PostgreSQL connection verified"),
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.health.check_redis_health",
        lambda: (True, 0.8, "Redis PING succeeded"),
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.health.check_storage_health",
        lambda: (True, 0.3, "[local] Writable local root"),
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.health.check_worker_health",
        lambda: ("healthy", 2.1, "Active worker(s): celery@test"),
    )

    client = TestClient(app)
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "healthy"
    assert set(body["dependencies"].keys()) == {"postgres", "redis", "storage", "worker"}
    assert body["dependencies"]["postgres"]["status"] == "healthy"


def test_health_endpoint_returns_503_when_postgres_unhealthy(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.api.v1.endpoints.health.check_database_health",
        lambda: (False, 5.0, "Connection refused"),
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.health.check_redis_health",
        lambda: (True, 0.8, "Redis PING succeeded"),
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.health.check_storage_health",
        lambda: (True, 0.3, "[local] Writable local root"),
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.health.check_worker_health",
        lambda: ("degraded", 300.0, "No active Celery workers responded"),
    )

    client = TestClient(app)
    resp = client.get("/api/v1/health")
    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "unhealthy"
    assert body["dependencies"]["postgres"]["status"] == "unhealthy"
