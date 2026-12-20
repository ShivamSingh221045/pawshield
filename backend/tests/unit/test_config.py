"""Unit tests for Settings validation and safety guardrails."""

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_default_local_settings_require_no_aws_credentials() -> None:
    settings = Settings()
    assert settings.APP_ENV == "local"
    assert settings.USE_MOCK_AWS is True
    assert settings.API_PREFIX == "/api/v1"


def test_cors_and_content_types_parse_comma_separated_strings() -> None:
    settings = Settings(
        CORS_ALLOW_ORIGINS="http://localhost:5173, https://app.pawshield.example",
        ALLOWED_IMAGE_CONTENT_TYPES="image/jpeg, image/png",
    )
    assert settings.CORS_ALLOW_ORIGINS == [
        "http://localhost:5173",
        "https://app.pawshield.example",
    ]
    assert settings.ALLOWED_IMAGE_CONTENT_TYPES == ["image/jpeg", "image/png"]


def test_wildcard_cors_rejected_in_prod_and_dev() -> None:
    for env in ("dev", "prod"):
        with pytest.raises(ValidationError):
            Settings(APP_ENV=env, CORS_ALLOW_ORIGINS=["*"])


def test_local_dev_auth_rejected_outside_local() -> None:
    with pytest.raises(ValidationError):
        Settings(APP_ENV="prod", AUTH_MODE="local_dev")


def test_jwt_hs256_requires_secret_key() -> None:
    with pytest.raises(ValidationError):
        Settings(AUTH_MODE="jwt_hs256", JWT_SECRET_KEY=None)


def test_cognito_requires_pool_and_client_id() -> None:
    with pytest.raises(ValidationError):
        Settings(AUTH_MODE="cognito", COGNITO_USER_POOL_ID="pool-1")


def test_real_aws_mode_requires_resource_names() -> None:
    # Missing all resource names must fail fast (no silent -dev defaults).
    with pytest.raises(ValidationError):
        Settings(USE_MOCK_AWS=False)

    with pytest.raises(ValidationError):
        Settings(
            USE_MOCK_AWS=False,
            REPORTS_TABLE_NAME="reports-prod",
            VOLUNTEERS_TABLE_NAME="volunteers-prod",
            S3_IMAGES_BUCKET="",
        )

    valid = Settings(
        USE_MOCK_AWS=False,
        AWS_REGION="ap-south-1",
        REPORTS_TABLE_NAME="reports-prod",
        VOLUNTEERS_TABLE_NAME="volunteers-prod",
        S3_IMAGES_BUCKET="images-prod",
    )
    assert valid.REPORTS_TABLE_NAME == "reports-prod"


def test_prod_cors_rejects_empty_and_localhost() -> None:
    with pytest.raises(ValidationError):
        Settings(APP_ENV="prod", CORS_ALLOW_ORIGINS=[])
    with pytest.raises(ValidationError):
        Settings(APP_ENV="prod", CORS_ALLOW_ORIGINS=["http://localhost:5173"])
    valid = Settings(APP_ENV="prod", CORS_ALLOW_ORIGINS=["https://pawshield.example.org"])
    assert valid.CORS_ALLOW_ORIGINS == ["https://pawshield.example.org"]


def test_api_prefix_format_enforced() -> None:
    with pytest.raises(ValidationError):
        Settings(API_PREFIX="api/v1")
    with pytest.raises(ValidationError):
        Settings(API_PREFIX="/api/v1/")
