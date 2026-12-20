"""Typed configuration loaded from environment variables (no hardcoded secrets)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping

from core.errors import ConfigurationError

VALID_MISSING_DATA_POLICIES = frozenset(
    {"require_weather_for_score", "renormalize_available"}
)
VALID_WEATHER_PROVIDERS = frozenset({"openweathermap", "open_meteo"})
VALID_FALLBACK_WEATHER_PROVIDERS = frozenset({"none", "openweathermap", "open_meteo"})


def _parse_int(env: Mapping[str, str], key: str, default: int, *, minimum: int, maximum: int) -> int:
    raw = env.get(key)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ConfigurationError(f"Environment variable {key} must be an integer.") from exc
    if not (minimum <= value <= maximum):
        raise ConfigurationError(f"Environment variable {key} must be between {minimum} and {maximum}.")
    return value


def _parse_float(
    env: Mapping[str, str], key: str, default: float, *, minimum: float, maximum: float
) -> float:
    raw = env.get(key)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = float(raw.strip())
    except ValueError as exc:
        raise ConfigurationError(f"Environment variable {key} must be a number.") from exc
    if not (minimum <= value <= maximum):
        raise ConfigurationError(f"Environment variable {key} must be between {minimum} and {maximum}.")
    return value


@dataclass(frozen=True)
class AIServiceConfig:
    """Validated runtime configuration for Member 3 AI & Intelligence modules."""

    app_env: str = "local"
    log_level: str = "INFO"

    # AWS / S3 settings (empty by default so local tests work without AWS config)
    aws_region: str | None = None
    upload_bucket: str | None = None
    upload_prefix: str = "reports/"

    # Image / Rekognition settings
    rekognition_max_labels: int = 15
    rekognition_min_confidence: float = 50.0
    animal_confidence_threshold: float = 70.0
    max_image_size_bytes: int = 10 * 1024 * 1024

    # Weather provider settings
    weather_provider: str = "openweathermap"
    weather_fallback_provider: str = "open_meteo"
    weather_api_key: str | None = None
    weather_base_url: str = "https://api.openweathermap.org/data/2.5/weather"
    open_meteo_base_url: str = "https://api.open-meteo.com/v1/forecast"
    weather_timeout_seconds: float = 5.0
    weather_max_retries: int = 2
    weather_cache_ttl_seconds: float = 600.0

    # Vulnerability scoring
    scoring_missing_data_policy: str = "require_weather_for_score"

    # Care-gap clustering
    care_gap_radius_km: float = 2.0
    care_gap_min_cluster_size: int = 1

    def __post_init__(self) -> None:
        if self.scoring_missing_data_policy not in VALID_MISSING_DATA_POLICIES:
            raise ConfigurationError(
                f"scoring_missing_data_policy must be one of {sorted(VALID_MISSING_DATA_POLICIES)}."
            )
        if self.weather_provider not in VALID_WEATHER_PROVIDERS:
            raise ConfigurationError(
                f"weather_provider must be one of {sorted(VALID_WEATHER_PROVIDERS)}."
            )
        if self.weather_fallback_provider not in VALID_FALLBACK_WEATHER_PROVIDERS:
            raise ConfigurationError(
                f"weather_fallback_provider must be one of {sorted(VALID_FALLBACK_WEATHER_PROVIDERS)}."
            )
        if not self.upload_prefix or ".." in self.upload_prefix:
            raise ConfigurationError("upload_prefix must be non-empty and must not contain '..'.")
        normalized_prefix = self.upload_prefix.lstrip("/")
        if not normalized_prefix.endswith("/"):
            normalized_prefix += "/"
        object.__setattr__(self, "upload_prefix", normalized_prefix)

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "AIServiceConfig":
        """Load and validate configuration from the supplied mapping or os.environ."""
        env = environ if environ is not None else os.environ

        def _opt(key: str) -> str | None:
            val = env.get(key)
            if val is None or val.strip() == "":
                return None
            return val.strip()

        return cls(
            app_env=_opt("APP_ENV") or "local",
            log_level=(_opt("LOG_LEVEL") or "INFO").upper(),
            aws_region=_opt("AWS_REGION"),
            upload_bucket=_opt("UPLOAD_BUCKET") or _opt("S3_IMAGES_BUCKET"),
            upload_prefix=_opt("UPLOAD_PREFIX") or "reports/",
            rekognition_max_labels=_parse_int(
                env, "REKOGNITION_MAX_LABELS", 15, minimum=1, maximum=100
            ),
            rekognition_min_confidence=_parse_float(
                env, "REKOGNITION_MIN_CONFIDENCE", 50.0, minimum=0.0, maximum=100.0
            ),
            animal_confidence_threshold=_parse_float(
                env, "ANIMAL_CONFIDENCE_THRESHOLD", 70.0, minimum=0.0, maximum=100.0
            ),
            max_image_size_bytes=_parse_int(
                env, "MAX_IMAGE_SIZE_BYTES", 10 * 1024 * 1024, minimum=1, maximum=15 * 1024 * 1024
            ),
            weather_provider=(_opt("WEATHER_PROVIDER") or "openweathermap").lower(),
            weather_fallback_provider=(_opt("WEATHER_FALLBACK_PROVIDER") or "open_meteo").lower(),
            weather_api_key=_opt("WEATHER_API_KEY"),
            weather_base_url=_opt("WEATHER_BASE_URL")
            or "https://api.openweathermap.org/data/2.5/weather",
            open_meteo_base_url=_opt("OPEN_METEO_BASE_URL")
            or "https://api.open-meteo.com/v1/forecast",
            weather_timeout_seconds=_parse_float(
                env, "WEATHER_TIMEOUT_SECONDS", 5.0, minimum=0.5, maximum=30.0
            ),
            weather_max_retries=_parse_int(
                env, "WEATHER_MAX_RETRIES", 2, minimum=0, maximum=5
            ),
            weather_cache_ttl_seconds=_parse_float(
                env, "WEATHER_CACHE_TTL_SECONDS", 600.0, minimum=0.0, maximum=3600.0
            ),
            scoring_missing_data_policy=_opt("SCORING_MISSING_DATA_POLICY")
            or "require_weather_for_score",
            care_gap_radius_km=_parse_float(
                env, "CARE_GAP_RADIUS_KM", 2.0, minimum=0.1, maximum=50.0
            ),
            care_gap_min_cluster_size=_parse_int(
                env, "CARE_GAP_MIN_CLUSTER_SIZE", 1, minimum=1, maximum=100
            ),
        )
