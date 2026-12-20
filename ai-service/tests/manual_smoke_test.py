"""Manual smoke-test runner for PawShield ai-service (Member 3).

Not picked up by `unittest discover` / `pytest` (does not start with `test_`).
NEVER prints API keys, secrets, or personal contact details.

Usage (from `pawshield/ai-service/`):
    python tests/manual_smoke_test.py
    python tests/manual_smoke_test.py --lat 28.6139 --lon 77.2090
    python tests/manual_smoke_test.py --image "C:\\path\\to\\dog.jpg" --description "Stray dog shivering"
    python tests/manual_smoke_test.py --image "C:\\path\\to\\dog.jpg" --description "Stray dog shivering" --use-rekognition
    python tests/manual_smoke_test.py --offline
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

# Ensure `ai-service/` is on sys.path regardless of working directory.
AI_SERVICE_ROOT = Path(__file__).resolve().parent.parent
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

from care_gap.aggregation import aggregate_care_gaps
from core.config import AIServiceConfig
from core.errors import AIServiceError
from handlers.ports import InMemoryPersistencePort, InMemoryReportLookup
from handlers.processing_handler import create_handler
from inference.label_normalizer import normalize_labels
from inference.rekognition_client import (
    ImageAnalysisOutcome,
    ImageAnalyzer,
    MockImageAnalyzer,
)
from matching.matcher import match_volunteers
from preprocessing.image_metadata import validate_image_format
from schemas.enums import RiskLevel, VolunteerAvailability
from schemas.inputs import CareGapReportInput, ReportContext, VolunteerRecord
from schemas.results import WeatherObservation
from tests.fixtures.sample_events import make_s3_event
from weather.factory import build_weather_provider
from weather.open_meteo import OpenMeteoAdapter
from weather.provider import MockWeatherProvider, WeatherFetchOutcome, WeatherProvider


def _load_dotenv_if_present(env_path: Path) -> bool:
    """Load key=value pairs from .env into os.environ without printing values."""
    if not env_path.is_file():
        return False
    try:
        from dotenv import load_dotenv  # type: ignore[import-not-found]

        load_dotenv(dotenv_path=env_path, override=False)
        return True
    except ImportError:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val
        return True


def _section(title: str) -> None:
    print(f"\n=== {title} ===")


def _pretty(data: Any) -> None:
    print(json.dumps(data, indent=2, sort_keys=False))


def _check_config(config: AIServiceConfig, env_loaded: bool) -> None:
    _section("1. Config Summary (secrets redacted)")
    _pretty(
        {
            "env_file_loaded": env_loaded,
            "app_env": config.app_env,
            "weather_provider": config.weather_provider,
            "weather_fallback_provider": config.weather_fallback_provider,
            "weather_api_key_set": bool(
                config.weather_api_key
                and not config.weather_api_key.startswith("replace-with-")
            ),
            "weather_cache_ttl_seconds": config.weather_cache_ttl_seconds,
            "weather_timeout_seconds": config.weather_timeout_seconds,
            "weather_max_retries": config.weather_max_retries,
            "scoring_missing_data_policy": config.scoring_missing_data_policy,
            "care_gap_radius_km": config.care_gap_radius_km,
            "upload_prefix": config.upload_prefix,
        }
    )


def _test_live_provider(
    config: AIServiceConfig, lat: float, lon: float, *, skip: bool
) -> WeatherObservation | None:
    _section(f"2. Configured Weather Provider ({config.weather_provider})")
    if skip:
        print("Skipped (--offline or --skip-primary).")
        return None
    if config.weather_provider == "openweathermap" and (
        not config.weather_api_key
        or config.weather_api_key.startswith("replace-with-")
    ):
        print("Skipped: WEATHER_API_KEY is missing or still a placeholder.")
        return None
    try:
        provider = build_weather_provider(config)
        outcome: WeatherFetchOutcome = provider.get_current_weather(lat, lon)
        if outcome.available and outcome.observation is not None:
            print("OK — live observation received:")
            _pretty(outcome.observation.model_dump())
            return outcome.observation
        print(f"Unavailable: {outcome.error_code} — {outcome.error_message}")
    except AIServiceError as exc:
        print(f"ERROR ({exc.error_code}, retryable={exc.retryable}): {exc}")
        if exc.error_code == "weather_not_configured":
            print("Hint: brand-new OpenWeatherMap keys can take 1–2 hours to activate.")
    return None


def _test_open_meteo(
    config: AIServiceConfig, lat: float, lon: float, *, skip: bool
) -> WeatherObservation | None:
    _section("3. Keyless Open-Meteo Adapter (live)")
    if skip:
        print("Skipped (--offline or --skip-open-meteo).")
        return None
    try:
        adapter = OpenMeteoAdapter(
            base_url=config.open_meteo_base_url,
            timeout_seconds=config.weather_timeout_seconds,
            max_retries=config.weather_max_retries,
        )
        outcome = adapter.get_current_weather(lat, lon)
        if outcome.available and outcome.observation is not None:
            print("OK — live Open-Meteo observation received:")
            _pretty(outcome.observation.model_dump())
            return outcome.observation
        print(f"Unavailable: {outcome.error_code} — {outcome.error_message}")
    except AIServiceError as exc:
        print(f"ERROR ({exc.error_code}, retryable={exc.retryable}): {exc}")
    return None


class _PrecomputedImageAnalyzer:
    """Smoke-test wrapper holding a live Rekognition-bytes result (no raw bytes logged)."""

    def __init__(self, outcome: ImageAnalysisOutcome) -> None:
        self._outcome = outcome

    def analyze_s3_image(self, bucket: str, object_key: str) -> ImageAnalysisOutcome:
        return self._outcome


def _inspect_local_image(
    config: AIServiceConfig,
    image_path_str: str | None,
    *,
    use_rekognition: bool,
) -> tuple[str, ImageAnalyzer, str]:
    """Validate optional local image and optionally call real Rekognition DetectLabels (Bytes).

    Note: Production RekognitionAdapter remains strictly S3-only.
    """
    if use_rekognition and not image_path_str:
        raise ValueError("--use-rekognition requires --image <path>.")

    if not image_path_str:
        return (
            ".jpg",
            MockImageAnalyzer([{"Name": "Dog", "Confidence": 97.5}]),
            "MOCK labels (no --image provided)",
        )

    image_path = Path(image_path_str).expanduser()
    if not image_path.is_file():
        raise FileNotFoundError(f"Image file not found: {image_path}")

    size_bytes = image_path.stat().st_size
    ext = validate_image_format(
        image_path.name,
        size_bytes=size_bytes,
        max_size_bytes=config.max_image_size_bytes,
    )
    print(f"Validated local image: {image_path.name} ({size_bytes:,} bytes, ext={ext})")

    if not use_rekognition:
        return (
            ext,
            MockImageAnalyzer([{"Name": "Dog", "Confidence": 97.5}]),
            "MOCK labels (pass --use-rekognition with AWS credentials for live detection)",
        )

    try:
        import boto3  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "boto3 is not installed. Run `pip install boto3` and configure AWS credentials "
            "via `aws configure` or AWS SSO (do not put AWS keys in .env)."
        ) from exc

    raw_bytes = image_path.read_bytes()
    kwargs: dict[str, Any] = {}
    if config.aws_region:
        kwargs["region_name"] = config.aws_region
    client = boto3.client("rekognition", **kwargs)
    response = client.detect_labels(
        Image={"Bytes": raw_bytes},
        MaxLabels=config.rekognition_max_labels,
        MinConfidence=config.rekognition_min_confidence,
    )
    raw_labels = response.get("Labels", []) if isinstance(response, dict) else []
    summary = normalize_labels(
        raw_labels,
        confidence_threshold=config.animal_confidence_threshold,
    )
    return (
        ext,
        _PrecomputedImageAnalyzer(ImageAnalysisOutcome(available=True, summary=summary)),
        "LIVE AWS Rekognition (local bytes — smoke test only)",
    )


def _test_pipeline(
    config: AIServiceConfig,
    lat: float,
    lon: float,
    weather_obs: WeatherObservation | None,
    *,
    image_path: str | None,
    description: str,
    use_rekognition: bool,
) -> None:
    _section("4. Full Processing Pipeline (mocked S3/Persistence)")
    try:
        ext, image_analyzer, image_source_label = _inspect_local_image(
            config,
            image_path,
            use_rekognition=use_rekognition,
        )
    except Exception as exc:
        print(f"Image check FAILED ({type(exc).__name__}): {exc}")
        return

    if weather_obs is not None:
        source_label = f"live ({weather_obs.provider})"
        wx_provider: WeatherProvider = MockWeatherProvider(weather_obs)
    else:
        source_label = "offline mock weather"
        wx_provider = MockWeatherProvider(
            WeatherObservation(
                temperature_c=5.0,
                feels_like_c=2.2,
                condition="cold",
                precipitation=0.0,
                wind_speed_kmh=16.0,
                provider="mock_offline",
            )
        )
    print(f"Image analysis source: {image_source_label}")
    print(f"Weather input source:  {source_label}")
    print(f"Description:           {description!r}")

    test_bucket = "pawshield-smoke-test-bucket"
    report_id = "rpt-smoke-001"
    image_key = f"{config.upload_prefix}{report_id}/image{ext}"

    smoke_config = AIServiceConfig(
        app_env="local",
        log_level="INFO",
        upload_bucket=test_bucket,
        upload_prefix=config.upload_prefix,
        scoring_missing_data_policy=config.scoring_missing_data_policy,
    )
    lookup = InMemoryReportLookup(
        reports={
            report_id: ReportContext(
                report_id=report_id,
                latitude=lat,
                longitude=lon,
                image_key=image_key,
                description=description,
            )
        }
    )
    persistence = InMemoryPersistencePort(report_lookup=lookup)
    handler = create_handler(
        config=smoke_config,
        image_analyzer=image_analyzer,
        weather_provider=wx_provider,
        report_lookup=lookup,
        persistence=persistence,
    )
    response = handler(make_s3_event(bucket=test_bucket, key=image_key))
    _pretty(response)
    stored = persistence.records.get(report_id)
    if stored and stored.result and stored.result.scoring_assessment:
        print("\nScoring explanation:")
        print(f"  {stored.result.scoring_assessment.explanation}")
        print(f"  Uncertainty: {stored.result.scoring_assessment.uncertainty_level}")
        print(f"  Disclaimer: {stored.result.scoring_assessment.disclaimer}")


def _test_spatial(lat: float, lon: float) -> None:
    _section("5. Care-Gap Clustering & Volunteer Matching (privacy check)")
    hotspots = aggregate_care_gaps(
        [
            CareGapReportInput(
                report_id="r1",
                latitude=lat,
                longitude=lon,
                risk_level=RiskLevel.CRITICAL,
                created_at="2026-12-19T22:00:00Z",
            ),
            CareGapReportInput(
                report_id="r2",
                latitude=lat + 0.004,
                longitude=lon,
                risk_level=RiskLevel.HIGH,
                created_at="2026-12-19T22:15:00Z",
            ),
            CareGapReportInput(
                report_id="r3",
                latitude=lat + 0.15,
                longitude=lon,
                risk_level=RiskLevel.LOW,
                created_at="2026-12-19T22:20:00Z",
            ),
        ],
        radius_km=2.0,
    )
    matches = match_volunteers(
        lat,
        lon,
        [
            VolunteerRecord(
                volunteer_id="v1",
                availability=VolunteerAvailability.AVAILABLE,
                latitude=lat + 0.008,
                longitude=lon,
                service_radius_km=5.0,
                display_name="Smoke Volunteer A",
                email="hidden@example.com",
                phone="+91-0000000000",
                home_address="Private Street 1",
            ),
            VolunteerRecord(
                volunteer_id="v2",
                availability=VolunteerAvailability.UNAVAILABLE,
                latitude=lat + 0.002,
                longitude=lon,
                service_radius_km=5.0,
            ),
        ],
    )
    _pretty(
        {
            "hotspots": [h.model_dump() for h in hotspots],
            "matches": [m.model_dump() for m in matches],
        }
    )
    leaked = [
        key
        for m in matches
        for key in ("email", "phone", "home_address", "latitude", "longitude")
        if key in m.model_dump()
    ]
    print(f"\nPrivacy check: {'PASS (no PII exposed)' if not leaked else f'FAIL ({leaked})'}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Manual smoke-test runner for ai-service.")
    parser.add_argument("--lat", type=float, default=26.7606, help="Test latitude")
    parser.add_argument("--lon", type=float, default=83.3732, help="Test longitude")
    parser.add_argument("--image", type=str, default=None, help="Path to a local JPEG/PNG image to validate/analyze")
    parser.add_argument(
        "--description",
        type=str,
        default="Stray dog shivering near gate",
        help="Reporter-stated description text for scoring",
    )
    parser.add_argument(
        "--use-rekognition",
        action="store_true",
        help="Call live AWS Rekognition DetectLabels with local image bytes (requires boto3 & AWS credentials)",
    )
    parser.add_argument("--offline", action="store_true", help="Skip live HTTP weather calls")
    parser.add_argument("--skip-primary", action="store_true", help="Skip configured weather provider")
    parser.add_argument("--skip-open-meteo", action="store_true", help="Skip Open-Meteo check")
    args = parser.parse_args()

    env_loaded = _load_dotenv_if_present(AI_SERVICE_ROOT / ".env")
    config = AIServiceConfig.from_env()

    _check_config(config, env_loaded)
    primary_obs = _test_live_provider(
        config, args.lat, args.lon, skip=args.offline or args.skip_primary
    )
    meteo_obs = _test_open_meteo(
        config, args.lat, args.lon, skip=args.offline or args.skip_open_meteo
    )
    _test_pipeline(
        config,
        args.lat,
        args.lon,
        primary_obs or meteo_obs,
        image_path=args.image,
        description=args.description,
        use_rekognition=args.use_rekognition,
    )
    _test_spatial(args.lat, args.lon)
    print("\nSmoke test finished.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
