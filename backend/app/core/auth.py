"""Stdlib HMAC-SHA256 JWT signing/verification & scrypt password hashing (zero extra deps)."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import secrets
import time
from typing import Any

from app.core.errors import UnauthorizedError

_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def hash_password(password: str) -> str:
    """Hash a plaintext password using stdlib scrypt with a random 16-byte salt."""
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${_b64url_encode(salt)}${_b64url_encode(derived)}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored scrypt hash in constant time."""
    if not password or not stored_hash:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    try:
        n_val = int(parts[1])
        r_val = int(parts[2])
        p_val = int(parts[3])
        salt = _b64url_decode(parts[4])
        expected = _b64url_decode(parts[5])
    except (ValueError, binascii.Error):
        return False
    actual = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n_val,
        r=r_val,
        p=p_val,
        dklen=len(expected),
    )
    return hmac.compare_digest(actual, expected)


def sign_hs256_jwt(
    *,
    subject: str,
    secret: str,
    role: str = "volunteer",
    ttl_seconds: int = 86400,
    now: int | None = None,
) -> str:
    """Issue a compact HS256 JWT containing sub, role, iat, and exp claims."""
    if not subject or not subject.strip():
        raise ValueError("JWT subject must be non-empty.")
    if not secret:
        raise ValueError("JWT signing secret must be non-empty.")
    issued_at = int(time.time()) if now is None else now
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": subject.strip(),
        "role": role,
        "iat": issued_at,
        "exp": issued_at + max(60, ttl_seconds),
    }
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    signature = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(signature)}"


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
