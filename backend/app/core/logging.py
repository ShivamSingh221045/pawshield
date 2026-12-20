"""Structured JSON logging with correlation IDs and secret/presigned URL redaction."""

from __future__ import annotations

import json
import logging
import re
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any

# Per-request correlation ID context variable
request_id_ctx: ContextVar[str | None] = ContextVar("request_id", default=None)

# Patterns to redact in log messages and structured field values
_PRESIGNED_QUERY_RE = re.compile(
    r"(https?://[^\s\"']+\?)(?:[^\"'\s]*?(?:X-Amz-Signature|X-Amz-Credential|X-Amz-Security-Token|AWSAccessKeyId|Signature)=[^\"'\s]*)",
    re.IGNORECASE,
)
_BEARER_TOKEN_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)
_SENSITIVE_KEY_SUBSTRINGS = (
    "authorization",
    "secret",
    "password",
    "token",
    "api_key",
    "apikey",
    "access_key",
    "upload_url",
    "presigned",
    "credential",
    "cookie",
)


def redact_text(value: str) -> str:
    """Redact presigned URL query strings and bearer tokens from text."""
    redacted = _PRESIGNED_QUERY_RE.sub(r"\1[REDACTED]", value)
    redacted = _BEARER_TOKEN_RE.sub(r"\1[REDACTED]", redacted)
    return redacted


def redact_mapping(data: dict[str, Any]) -> dict[str, Any]:
    """Recursively redact sensitive keys and string values inside a dict."""
    cleaned: dict[str, Any] = {}
    for key, val in data.items():
        lowered = key.lower()
        if any(marker in lowered for marker in _SENSITIVE_KEY_SUBSTRINGS):
            cleaned[key] = "[REDACTED]"
        elif isinstance(val, dict):
            cleaned[key] = redact_mapping(val)
        elif isinstance(val, list):
            cleaned[key] = [
                redact_mapping(item)
                if isinstance(item, dict)
                else (redact_text(item) if isinstance(item, str) else item)
                for item in val
            ]
        elif isinstance(val, str):
            cleaned[key] = redact_text(val)
        else:
            cleaned[key] = val
    return cleaned


class JsonLogFormatter(logging.Formatter):
    """Formats Python LogRecord objects as single-line JSON with redaction."""

    _RESERVED = {
        "name",
        "msg",
        "args",
        "levelname",
        "levelno",
        "pathname",
        "filename",
        "module",
        "exc_info",
        "exc_text",
        "stack_info",
        "lineno",
        "funcName",
        "created",
        "msecs",
        "relativeCreated",
        "thread",
        "threadName",
        "processName",
        "process",
        "message",
        "asctime",
    }

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_text(record.getMessage()),
        }

        req_id = request_id_ctx.get()
        if req_id is not None:
            payload["request_id"] = req_id

        extra_fields: dict[str, Any] = {}
        for key, value in record.__dict__.items():
            if key not in self._RESERVED and not key.startswith("_"):
                extra_fields[key] = value
        if extra_fields:
            payload.update(redact_mapping(extra_fields))

        if record.exc_info:
            payload["exception"] = redact_text(self.formatException(record.exc_info))

        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    """Configure root application logging to emit structured JSON."""
    root = logging.getLogger()
    root.setLevel(level.upper())

    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter())

    # Replace existing handlers cleanly so duplicate logs are avoided.
    root.handlers = [handler]
