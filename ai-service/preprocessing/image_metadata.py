"""Safe S3 object key parsing, URL decoding, report_id extraction, and format validation."""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass
from urllib.parse import unquote_plus

from core.errors import InvalidImageKeyError, UnsupportedImageError

# Rekognition DetectLabels natively supports JPEG and PNG.
SUPPORTED_REKOGNITION_EXTENSIONS: frozenset[str] = frozenset({".jpg", ".jpeg", ".png"})
SUPPORTED_REKOGNITION_CONTENT_TYPES: frozenset[str] = frozenset({"image/jpeg", "image/png"})

_REPORT_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


@dataclass(frozen=True)
class ParsedImageKey:
    bucket: str
    object_key: str
    report_id: str
    extension: str


def decode_s3_object_key(raw_key: str) -> str:
    """Decode an S3 event object key exactly once (handles %20 and +)."""
    if not isinstance(raw_key, str) or not raw_key.strip():
        raise InvalidImageKeyError("S3 object key must be a non-empty string.")
    decoded = unquote_plus(raw_key).strip()
    if not decoded or "\x00" in decoded:
        raise InvalidImageKeyError("S3 object key contains invalid characters.")
    if decoded.startswith("/") or "\\" in decoded:
        raise InvalidImageKeyError("S3 object key must be a relative POSIX key.")
    normalized = posixpath.normpath(decoded)
    if normalized.startswith("..") or "/../" in f"/{decoded}/":
        raise InvalidImageKeyError("S3 object key must not contain path traversal segments.")
    return decoded


def validate_image_format(
    object_key: str,
    *,
    content_type: str | None = None,
    size_bytes: int | None = None,
    max_size_bytes: int = 10 * 1024 * 1024,
) -> str:
    """Validate image extension, optional MIME type, and size for Rekognition."""
    _, ext = posixpath.splitext(object_key.lower())
    if ext not in SUPPORTED_REKOGNITION_EXTENSIONS:
        raise UnsupportedImageError(
            f"Unsupported image extension '{ext or 'none'}'. Rekognition DetectLabels supports JPEG and PNG."
        )
    if content_type is not None:
        normalized_ct = content_type.split(";", 1)[0].strip().lower()
        if normalized_ct not in SUPPORTED_REKOGNITION_CONTENT_TYPES:
            raise UnsupportedImageError(
                f"Unsupported content type '{normalized_ct}'. Allowed: image/jpeg, image/png."
            )
    if size_bytes is not None:
        if size_bytes <= 0:
            raise UnsupportedImageError("Image size must be greater than zero bytes.")
        if size_bytes > max_size_bytes:
            raise UnsupportedImageError(
                f"Image size ({size_bytes} bytes) exceeds maximum allowed ({max_size_bytes} bytes)."
            )
    return ext


def parse_image_key(
    bucket: str,
    raw_key: str,
    *,
    upload_prefix: str = "reports/",
    expected_bucket: str | None = None,
    max_size_bytes: int = 10 * 1024 * 1024,
    content_type: str | None = None,
    size_bytes: int | None = None,
) -> ParsedImageKey:
    """Validate bucket, prefix, extension and extract report_id from the S3 key."""
    if not isinstance(bucket, str) or not bucket.strip():
        raise InvalidImageKeyError("S3 bucket name must be a non-empty string.")
    clean_bucket = bucket.strip()
    if expected_bucket is not None and clean_bucket != expected_bucket:
        raise InvalidImageKeyError(
            f"Unexpected S3 bucket '{clean_bucket}' (does not match configured upload bucket)."
        )

    object_key = decode_s3_object_key(raw_key)
    prefix = upload_prefix.lstrip("/")
    if not prefix.endswith("/"):
        prefix += "/"

    if not object_key.startswith(prefix):
        raise InvalidImageKeyError(
            f"S3 object key must start with configured prefix '{prefix}'."
        )

    remainder = object_key[len(prefix):]
    parts = [part for part in remainder.split("/") if part]
    if len(parts) < 2:
        raise InvalidImageKeyError(
            f"S3 object key must follow '{prefix}<report_id>/<filename>' convention."
        )

    report_id = parts[0]
    if not _REPORT_ID_PATTERN.match(report_id):
        raise InvalidImageKeyError(f"Extracted report_id '{report_id}' has an invalid format.")

    extension = validate_image_format(
        object_key,
        content_type=content_type,
        size_bytes=size_bytes,
        max_size_bytes=max_size_bytes,
    )
    return ParsedImageKey(
        bucket=clean_bucket,
        object_key=object_key,
        report_id=report_id,
        extension=extension,
    )
