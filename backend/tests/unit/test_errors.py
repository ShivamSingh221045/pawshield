"""Unit tests for centralized ErrorEnvelope exception handlers and auth DI."""

from fastapi import Depends
from fastapi.testclient import TestClient

from app.api.dependencies import AuthUser, get_current_user
from app.core.config import Settings
from app.core.errors import ConflictError, NotFoundError
from app.main import create_app


def _build_test_app(**settings_overrides) -> TestClient:
    settings = Settings(APP_ENV="local", USE_MOCK_AWS=True, **settings_overrides)
    app = create_app(settings)

    @app.get("/_test/not-found")
    def raise_not_found() -> None:
        raise NotFoundError("Report not found")

    @app.get("/_test/conflict")
    def raise_conflict() -> None:
        raise ConflictError("Report already claimed")

    @app.get("/_test/boom")
    def raise_unexpected() -> None:
        raise RuntimeError("secret-db-password-stacktrace")

    @app.get("/_test/protected")
    def protected(user: AuthUser = Depends(get_current_user)) -> dict[str, str]:
        return {"user_id": user.user_id, "role": user.role}

    return TestClient(app, raise_server_exceptions=False)


def test_unknown_route_returns_error_envelope() -> None:
    client = _build_test_app()
    resp = client.get("/api/v1/does-not-exist")
    assert resp.status_code == 404
    body = resp.json()
    assert body["error"]["code"] == "not_found"
    assert "message" in body["error"]


def test_domain_errors_map_predictably() -> None:
    client = _build_test_app()
    nf = client.get("/_test/not-found")
    assert nf.status_code == 404
    assert nf.json()["error"]["code"] == "not_found"

    cf = client.get("/_test/conflict")
    assert cf.status_code == 409
    assert cf.json()["error"]["code"] == "conflict"


def test_unexpected_error_does_not_leak_internals() -> None:
    client = _build_test_app()
    resp = client.get("/_test/boom")
    assert resp.status_code == 500
    body = resp.json()
    assert body["error"]["code"] == "internal_error"
    assert "secret-db-password" not in resp.text
    assert "Traceback" not in resp.text


def test_auth_fails_closed_when_disabled() -> None:
    client = _build_test_app(AUTH_MODE="disabled")
    resp = client.get("/_test/protected")
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "unauthorized"


def test_local_dev_auth_works_only_in_local_mode() -> None:
    client = _build_test_app(AUTH_MODE="local_dev")
    denied = client.get("/_test/protected")
    assert denied.status_code == 401

    allowed = client.get(
        "/_test/protected", headers={"Authorization": "Bearer dev-vol-1"}
    )
    assert allowed.status_code == 200
    assert allowed.json() == {"user_id": "vol-1", "role": "volunteer"}
