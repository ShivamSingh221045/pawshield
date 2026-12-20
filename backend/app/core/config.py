"""Application configuration loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Typed runtime settings for the PawShield backend."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
    )

    # App
    APP_NAME: str = "PawShield API"
    APP_ENV: Literal["local", "dev", "prod"] = "local"
    API_PREFIX: str = "/api/v1"
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    # AWS / Local Mock toggle
    AWS_REGION: str | None = "ap-south-1"
    USE_MOCK_AWS: bool = True

    # DynamoDB tables (configuration-driven; never hardcoded in repositories)
    REPORTS_TABLE_NAME: str | None = None
    VOLUNTEERS_TABLE_NAME: str | None = None
    REPORTS_STATUS_INDEX_NAME: str = "gsi_status_created_at"
    VOLUNTEERS_AVAILABILITY_INDEX_NAME: str = "gsi_availability"

    # Private S3 storage
    S3_IMAGES_BUCKET: str | None = None
    PRESIGNED_URL_TTL_SECONDS: int = Field(default=300, ge=60, le=900)
    MAX_IMAGE_SIZE_BYTES: int = Field(default=10_485_760, ge=1)
    ALLOWED_IMAGE_CONTENT_TYPES: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["image/jpeg", "image/png"]
    )

    # CORS (comma-separated string or JSON list via env var)
    CORS_ALLOW_ORIGINS: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"]
    )

    # Auth configuration (decision D1: jwt_hs256 for MVP; local_dev blocked outside local)
    AUTH_MODE: Literal["disabled", "local_dev", "jwt_hs256", "cognito"] = "disabled"
    JWT_SECRET_KEY: str | None = None
    JWT_SECRET_PARAMETER_NAME: str | None = None
    JWT_ALGORITHM: str = "HS256"
    COGNITO_USER_POOL_ID: str | None = None
    COGNITO_APP_CLIENT_ID: str | None = None

    @field_validator("API_PREFIX")
    @classmethod
    def validate_api_prefix(cls, value: str) -> str:
        if not value.startswith("/") or value.endswith("/"):
            raise ValueError("API_PREFIX must start with '/' and must not end with '/'")
        return value

    @field_validator("CORS_ALLOW_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                import json

                return json.loads(stripped)
            return [origin.strip() for origin in stripped.split(",") if origin.strip()]
        return value

    @field_validator("ALLOWED_IMAGE_CONTENT_TYPES", mode="before")
    @classmethod
    def parse_content_types(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                import json

                return json.loads(stripped)
            return [item.strip() for item in stripped.split(",") if item.strip()]
        return value

    @model_validator(mode="after")
    def validate_environment_rules(self) -> "Settings":
        # Never allow wildcard CORS in dev/prod.
        if self.APP_ENV in {"dev", "prod"} and "*" in self.CORS_ALLOW_ORIGINS:
            raise ValueError("CORS_ALLOW_ORIGINS must not contain '*' in dev or prod")

        # Require explicit non-localhost CORS origins in prod.
        if self.APP_ENV == "prod":
            if not self.CORS_ALLOW_ORIGINS:
                raise ValueError("CORS_ALLOW_ORIGINS must be configured in prod")
            if any("localhost" in origin or "127.0.0.1" in origin for origin in self.CORS_ALLOW_ORIGINS):
                raise ValueError("CORS_ALLOW_ORIGINS must not contain localhost origins in prod")

        # Never allow local_dev auth bypass outside local environment.
        if self.AUTH_MODE == "local_dev" and self.APP_ENV != "local":
            raise ValueError("AUTH_MODE='local_dev' is only allowed when APP_ENV='local'")

        # Ensure required non-empty resource identifiers when talking to real AWS.
        if not self.USE_MOCK_AWS:
            for field_name in (
                "AWS_REGION",
                "REPORTS_TABLE_NAME",
                "VOLUNTEERS_TABLE_NAME",
                "S3_IMAGES_BUCKET",
            ):
                if not getattr(self, field_name):
                    raise ValueError(f"{field_name} must be set when USE_MOCK_AWS=false")

        # Ensure required auth secrets when auth mode needs them.
        # In AWS (template.yaml), JWT_SECRET_PARAMETER_NAME (SSM SecureString) is passed
        # instead of plaintext JWT_SECRET_KEY.
        if self.AUTH_MODE == "jwt_hs256":
            if self.JWT_ALGORITHM != "HS256":
                raise ValueError("JWT_ALGORITHM must be 'HS256' when AUTH_MODE='jwt_hs256'")
            if not self.JWT_SECRET_KEY and not self.JWT_SECRET_PARAMETER_NAME:
                raise ValueError(
                    "JWT_SECRET_KEY or JWT_SECRET_PARAMETER_NAME must be set when AUTH_MODE='jwt_hs256'"
                )

        if self.AUTH_MODE == "cognito" and (
            not self.COGNITO_USER_POOL_ID or not self.COGNITO_APP_CLIENT_ID
        ):
            raise ValueError(
                "COGNITO_USER_POOL_ID and COGNITO_APP_CLIENT_ID must be set when AUTH_MODE='cognito'"
            )

        return self

    def resolve_jwt_secret(self, ssm_client: object | None = None) -> str | None:
        """Return JWT signing secret from env or SSM Parameter Store (SecureString).

        Matches aws/lambda/processing_entrypoint.py's WithDecryption=True pattern.
        Never logs the resolved secret value.
        """
        if self.JWT_SECRET_KEY:
            return self.JWT_SECRET_KEY
        param_name = (self.JWT_SECRET_PARAMETER_NAME or "").strip()
        if not param_name:
            return None
        if ssm_client is None:
            import boto3

            ssm_client = boto3.client("ssm", region_name=self.AWS_REGION or None)
        resp = ssm_client.get_parameter(Name=param_name, WithDecryption=True)  # type: ignore[attr-defined]
        value = resp.get("Parameter", {}).get("Value")
        return str(value) if value else None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance (override in tests via FastAPI dependency overrides)."""
    return Settings()
