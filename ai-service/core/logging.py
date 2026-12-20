"""Structured JSON logging with redaction of secrets, signed URLs, and PII."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

_REDACTED = "[REDACTED]"

_SENSITIVE_KEY_TOKENS = (
    "api_key",
    "apikey",
    "appid",
    "secret",
    "token",
    "password",
    "authorization",
    "upload_url",
    "presigned_url",
    "image_bytes",
    "phone",
    "email",
    "home_address",
    "credential",
)

_URL_SECRET_PATTERN = re.compile(
    r"(appid|X-Amz-Signature|X-Amz-Security-Token|X-Amz-Credential|api_key)=[^&\s]+",
    re.IGNORECASE,
)


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def redact_value(key: str, value: Any) -> Any:
    """Redact sensitive fields by key name and scrub secret query params from strings."""
    lowered = key.lower()
    if any(token in lowered for token in _SENSITIVE_KEY_TOKENS):
        return _REDACTED
    if isinstance(value, str):
        return _URL_SECRET_PATTERN.sub(r"\1=[REDACTED]", value)
    if isinstance(value, dict):
        return {k: redact_value(k, v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_value(key, item) for item in value]
    return value


class StructuredLogger:
    """Emits single-line JSON logs safe for AWS CloudWatch Logs."""

    def __init__(self, name: str = "pawshield.ai_service", level: str = "INFO") -> None:
        self._logger = logging.getLogger(name)
        if not self._logger.handlers:
            handler = logging.StreamHandler()
            handler.setFormatter(logging.Formatter("%(message)s"))
            self._logger.addHandler(handler)
            self._logger.propagate = False
        self._logger.setLevel(getattr(logging, level.upper(), logging.INFO))

    def log(self, level: str, event: str, **fields: Any) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "timestamp": utc_now_iso(),
            "level": level.upper(),
            "event": event,
        }
        for key, value in fields.items():
            if value is not None:
                payload[key] = redact_value(key, value)
        line = json.dumps(payload, default=str, sort_keys=True)
        log_method = getattr(self._logger, level.lower(), self._logger.info)
        log_method(line)
        return payload

    def info(self, event: str, **fields: Any) -> dict[str, Any]:
        return self.log("INFO", event, **fields)

    def warning(self, event: str, **fields: Any) -> dict[str, Any]:
        return self.log("WARNING", event, **fields)

    def error(self, event: str, **fields: Any) -> dict[str, Any]:
        return self.log("ERROR", event, **fields)
