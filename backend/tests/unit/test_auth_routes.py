"""Tests for MVP HS256 volunteer signup/login routes and protected endpoint flow."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.auth import hash_password, verify_password
from app.core.config import Settings
from app.main import create_app


def _make_jwt_client() -> TestClient:
    settings = Settings(
        APP_ENV="dev",
        USE_MOCK_AWS=True,
        AUTH_MODE="jwt_hs256",
        JWT_SECRET_KEY="unit-test-secret-do-not-use-in-prod",
        CORS_ALLOW_ORIGINS=["https://app.example.org"],
    )
    return TestClient(create_app(settings))


def test_password_hash_and_verify() -> None:
    hashed = hash_password("StrongPass123!")
    assert hashed.startswith("scrypt$")
    assert "StrongPass123!" not in hashed
    assert verify_password("StrongPass123!", hashed) is True
    assert verify_password("WrongPass!", hashed) is False


def test_signup_login_and_access_protected_volunteer_routes() -> None:
    client = _make_jwt_client()

    # Signup issues a working HS256 JWT
    signup_resp = client.post(
        "/api/v1/auth/signup",
        json={"email": "Asha@Example.com", "password": "Password123!", "name": "Asha"},
    )
    assert signup_resp.status_code == 201
    data = signup_resp.json()
    assert data["token_type"] == "bearer"
    assert data["email"] == "asha@example.com"
    assert data["user_id"].startswith("vol-")
    token = data["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Duplicate signup returns 409 Conflict
    dup_resp = client.post(
        "/api/v1/auth/signup",
        json={"email": "asha@example.com", "password": "Password123!"},
    )
    assert dup_resp.status_code == 409

    # Login with valid password returns a fresh working JWT
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "asha@example.com", "password": "Password123!"},
    )
    assert login_resp.status_code == 200
    assert login_resp.json()["user_id"] == data["user_id"]

    # Wrong password and unknown user return generic 401
    bad_pw = client.post(
        "/api/v1/auth/login",
        json={"email": "asha@example.com", "password": "WrongPassword"},
    )
    assert bad_pw.status_code == 401
    bad_user = client.post(
        "/api/v1/auth/login",
        json={"email": "missing@example.com", "password": "Password123!"},
    )
    assert bad_user.status_code == 401

    # Use issued token to register volunteer profile & claim report
    profile_resp = client.post(
        "/api/v1/volunteers",
        headers=headers,
        json={
            "name": "Asha",
            "contact_info": "+91-9999999999",
            "latitude": 26.7606,
            "longitude": 83.3732,
            "max_radius_km": 10.0,
            "availability": "available",
        },
    )
    assert profile_resp.status_code == 200
    assert profile_resp.json()["volunteer_id"] == data["user_id"]

    me_resp = client.get("/api/v1/volunteers/me", headers=headers)
    assert me_resp.status_code == 200
    assert me_resp.json()["name"] == "Asha"


def test_auth_routes_fail_closed_when_disabled() -> None:
    settings = Settings(APP_ENV="local", USE_MOCK_AWS=True, AUTH_MODE="disabled")
    client = TestClient(create_app(settings))
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "a@example.com", "password": "Password123!"},
    )
    assert resp.status_code == 503


def test_auth_routes_work_in_local_dev_mode() -> None:
    settings = Settings(APP_ENV="local", USE_MOCK_AWS=True, AUTH_MODE="local_dev")
    client = TestClient(create_app(settings))
    resp = client.post(
        "/api/v1/auth/signup",
        json={"email": "dev@example.com", "password": "Password123!", "name": "Dev Vol"},
    )
    assert resp.status_code == 201
    token = resp.json()["access_token"]
    assert token.startswith("dev-vol-")
