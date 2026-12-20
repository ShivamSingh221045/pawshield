"""Representative contract fixtures (no real AWS credentials or personal PII)."""

from __future__ import annotations

from typing import Any


def make_s3_event(
    *,
    bucket: str = "pawshield-dev-uploads",
    key: str = "reports/rpt-001/image.jpg",
    event_name: str = "ObjectCreated:Put",
    size: int = 123456,
) -> dict[str, Any]:
    return {
        "Records": [
            {
                "eventName": event_name,
                "eventTime": "2026-12-20T00:10:00.000Z",
                "s3": {
                    "bucket": {"name": bucket},
                    "object": {"key": key, "size": size},
                },
            }
        ]
    }


SAMPLE_OWM_COLD_RAIN_PAYLOAD: dict[str, Any] = {
    "main": {"temp": 3.2, "humidity": 88},
    "weather": [{"main": "Rain", "description": "light rain"}],
    "rain": {"1h": 2.4},
    "wind": {"speed": 6.5},  # m/s -> 23.4 km/h
    "dt": 1766188800,
}

SAMPLE_OWM_CLEAR_WARM_PAYLOAD: dict[str, Any] = {
    "main": {"temp": 24.0, "humidity": 42},
    "weather": [{"main": "Clear", "description": "clear sky"}],
    "wind": {"speed": 2.0},
    "dt": 1766188800,
}
