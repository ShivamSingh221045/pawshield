"""Stdlib HMAC-SHA256 JWT verification (zero extra dependencies for Lambda)."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import time
from typing import Any

from app.core.errors import UnauthorizedError


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def verify_hs256_jwt(token: str, secret: str, *, now: int | None = None) -> dict[str, Any]:
    """Verify an HS256-signed JWT and return its decoded payload claims.

    Validates:
    - 3-segment compact JWS format
    - Header alg == 'HS256' (rejects 'none' and algorithm confusion)
    - Constant-time HMAC-SHA256 signature verification
    - 'exp' claim (rejected if missing/expired/invalid)
    - 'nbf' claim when present
    - Non-empty string 'sub' claim
    """
    if not token or not secret:
        raise UnauthorizedError("Invalid authentication token")

    parts = token.split(".")
    if len(parts) != 3:
        raise UnauthorizedError("Malformed authentication token")

    header_b64, payload_b64, sig_b64 = parts
    try:
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        provided_sig = _b64url_decode(sig_b64)
    except (binascii.Error, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise UnauthorizedError("Malformed authentication token") from exc

    if not isinstance(header, dict) or header.get("alg") != "HS256":
        raise UnauthorizedError("Unsupported token signing algorithm")

    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(
        secret.encode("utf-8"),
        signing_input,
        hashlib.sha256,
    ).digest()
    if not hmac.compare_digest(provided_sig, expected_sig):
        raise UnauthorizedError("Invalid token signature")

    if not isinstance(payload, dict):
        raise UnauthorizedError("Invalid token claims")

    current_ts = int(time.time()) if now is None else now

    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or isinstance(exp, bool):
        raise UnauthorizedError("Token missing expiration claim")
    if current_ts >= exp:
        raise UnauthorizedError("Authentication token has expired")

    nbf = payload.get("nbf")
    if nbf is not None:
        if not isinstance(nbf, (int, float)) or isinstance(nbf, bool) or current_ts < nbf:
            raise UnauthorizedError("Authentication token is not yet valid")

    subject = payload.get("sub")
    if not isinstance(subject, str) or not subject.strip():
        raise UnauthorizedError("Token missing subject claim")

    return payload
