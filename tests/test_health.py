from unittest.mock import patch

import pytest


@pytest.mark.asyncio
async def test_liveness_returns_200_ok(client):
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_readiness_returns_200_when_healthy(client):
    """Hits the real test Postgres + Redis (CI runs both as service containers),
    same as the rest of the suite — no mocking on the happy path."""
    resp = await client.get("/health/ready")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ready"}


@pytest.mark.asyncio
async def test_readiness_returns_503_when_postgres_down(client):
    with patch(
        "app.api.routes.health._check_postgres",
        side_effect=Exception("connection refused"),
    ):
        resp = await client.get("/health/ready")
    assert resp.status_code == 503
    assert resp.json()["status"] == "not_ready"


@pytest.mark.asyncio
async def test_readiness_returns_503_when_redis_down(client):
    with patch(
        "app.api.routes.health._check_redis",
        side_effect=Exception("connection refused"),
    ):
        resp = await client.get("/health/ready")
    assert resp.status_code == 503
    assert resp.json()["status"] == "not_ready"


@pytest.mark.asyncio
async def test_readiness_body_names_failed_dependency(client):
    with patch(
        "app.api.routes.health._check_postgres",
        side_effect=Exception("timeout"),
    ):
        resp = await client.get("/health/ready")
    assert "postgres" in resp.json()["error"]

    with patch(
        "app.api.routes.health._check_postgres",
        return_value=None,
    ), patch(
        "app.api.routes.health._check_redis",
        side_effect=Exception("timeout"),
    ):
        resp = await client.get("/health/ready")
    assert "redis" in resp.json()["error"]
