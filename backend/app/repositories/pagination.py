"""Opaque URL-safe pagination token helpers for list endpoints."""

from __future__ import annotations

import base64
import binascii
import json
from typing import Any

from app.core.errors import BadRequestError


def encode_next_token(cursor: dict[str, Any] | None) -> str | None:
    """Encode an internal cursor dict into an opaque URL-safe base64 token."""
    if not cursor:
        return None
    raw = json.dumps(cursor, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_next_token(token: str | None) -> dict[str, Any] | None:
    """Decode an opaque pagination token back into an internal cursor dict.

    Raises BadRequestError if the token is malformed or not a JSON object.
    """
    if token is None:
        return None
    if not token or len(token) > 1024:
        raise BadRequestError("Invalid pagination token")
    try:
        padding = "=" * (-len(token) % 4)
        decoded = base64.urlsafe_b64decode(token + padding).decode("utf-8")
        parsed = json.loads(decoded)
    except (binascii.Error, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise BadRequestError("Invalid pagination token") from exc

    if not isinstance(parsed, dict) or not parsed:
        raise BadRequestError("Invalid pagination token")
    return parsed
