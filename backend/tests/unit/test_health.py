"""Unit tests for health, readiness, and correlation ID middleware."""

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def _make_client(**overrides) -> TestClient:
    settings = Settings(APP_ENV="local", USE_MOCK_AWS=True, **overrides)
    return TestClient(create_app(settings))


def test_health_endpoints_return_ok() -> None:
    client = _make_client()
    for path in ("/health", "/api/v1/health"):
        resp = client.get(path)
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["environment"] == "local"
        assert body["timestamp"].endswith("Z")
        assert "X-Request-ID" in resp.headers


def test_request_id_is_propagated() -> None:
    client = _make_client()
    resp = client.get("/health", headers={"X-Request-ID": "trace-123"})
    assert resp.status_code == 200
    assert resp.headers["X-Request-ID"] == "trace-123"


def test_readiness_reports_mock_mode() -> None:
    client = _make_client()
    resp = client.get("/api/v1/ready")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ready"
    assert body["mode"] == "mock"
    assert body["checks"]["aws_mode"] == "mock"
    assert body["checks"]["auth_mode"] == "disabled"


def test_cors_allows_configured_origin_only() -> None:
    client = _make_client(CORS_ALLOW_ORIGINS=["http://localhost:5173"])
    allowed = client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"

    blocked = client.options(
        "/api/v1/health",
        headers={
            "Origin": "https://untrusted.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert "access-control-allow-origin" not in blocked.headers
