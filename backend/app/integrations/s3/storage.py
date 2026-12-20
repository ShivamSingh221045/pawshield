"""Private S3 presigned upload and HeadObject verification adapters."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Protocol

from botocore.exceptions import BotoCoreError, ClientError

from app.core.errors import ServiceUnavailableError
from app.schemas.enums import ImageContentType

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class S3ObjectMetadata:
    """Verified metadata returned by S3 HeadObject (never includes URLs or bytes)."""

    content_type: str | None
    content_length: int


class ObjectStorageService(Protocol):
    """Port for private object storage operations owned by the backend."""

    def generate_upload_url(
        self,
        *,
        image_key: str,
        content_type: ImageContentType,
        file_size_bytes: int,
    ) -> tuple[str, int]:
        """Return (presigned_put_url, expires_in_seconds)."""
        ...

    def generate_download_url(self, *, image_key: str) -> str | None:
        """Return a short-lived presigned GET URL for private image viewing, or None."""
        ...

    def head_object(self, *, image_key: str) -> S3ObjectMetadata | None:
        """Return object metadata if present in the private bucket, else None."""
        ...


class S3ObjectStorageService:
    """Boto3 implementation for private S3 buckets with Block Public Access enabled.

    Note: A presigned PUT URL binds ContentType and expiry, but does NOT by itself
    guarantee byte-size enforcement on S3. Size is validated both at report creation
    (API metadata) and again via HeadObject in confirm-upload (and should also be
    checked by Member 3's processing Lambda).
    """

    def __init__(
        self,
        *,
        s3_client: Any,
        bucket_name: str,
        presigned_url_ttl_seconds: int = 300,
    ) -> None:
        self._s3 = s3_client
        self._bucket = bucket_name
        self._ttl = presigned_url_ttl_seconds

    def generate_upload_url(
        self,
        *,
        image_key: str,
        content_type: ImageContentType,
        file_size_bytes: int,
    ) -> tuple[str, int]:
        try:
            url: str = self._s3.generate_presigned_url(
                ClientMethod="put_object",
                Params={
                    "Bucket": self._bucket,
                    "Key": image_key,
                    "ContentType": content_type.value,
                },
                ExpiresIn=self._ttl,
                HttpMethod="PUT",
            )
        except (ClientError, BotoCoreError) as exc:
            logger.error(
                "Failed to generate S3 presigned upload URL",
                extra={"image_key": image_key, "error_type": type(exc).__name__},
            )
            raise ServiceUnavailableError("Unable to prepare image upload URL") from exc

        # Never log or persist the generated presigned URL or query string.
        return url, self._ttl

    def generate_download_url(self, *, image_key: str) -> str | None:
        """Sign a short-lived private presigned GET URL (never logged or stored)."""
        try:
            url: str = self._s3.generate_presigned_url(
                ClientMethod="get_object",
                Params={
                    "Bucket": self._bucket,
                    "Key": image_key,
                },
                ExpiresIn=self._ttl,
                HttpMethod="GET",
            )
            return url
        except (ClientError, BotoCoreError) as exc:
            logger.warning(
                "Failed to generate S3 presigned download URL",
                extra={"image_key": image_key, "error_type": type(exc).__name__},
            )
            return None

    def head_object(self, *, image_key: str) -> S3ObjectMetadata | None:
        try:
            resp = self._s3.head_object(Bucket=self._bucket, Key=image_key)
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            status_code = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if code in {"404", "NoSuchKey", "NotFound"} or status_code == 404:
                return None
            logger.error(
                "S3 HeadObject failed",
                extra={"image_key": image_key, "aws_error_code": code},
            )
            raise ServiceUnavailableError("Unable to verify uploaded image") from exc
        except BotoCoreError as exc:
            logger.error(
                "S3 transport error during HeadObject",
                extra={"image_key": image_key, "error_type": type(exc).__name__},
            )
            raise ServiceUnavailableError("Unable to verify uploaded image") from exc

        content_length = int(resp.get("ContentLength", 0))
        content_type = resp.get("ContentType")
        return S3ObjectMetadata(
            content_type=str(content_type) if content_type is not None else None,
            content_length=content_length,
        )


class InMemoryObjectStorageService:
    """Offline mock object storage for local development and unit tests (USE_MOCK_AWS=true)."""

    def __init__(self, *, presigned_url_ttl_seconds: int = 300) -> None:
        self._ttl = presigned_url_ttl_seconds
        self._objects: dict[str, S3ObjectMetadata] = {}

    def generate_upload_url(
        self,
        *,
        image_key: str,
        content_type: ImageContentType,
        file_size_bytes: int,
    ) -> tuple[str, int]:
        # Clearly marked mock URL; never pretend this is a live AWS S3 presigned URL.
        return f"https://mock-s3.local/{image_key}", self._ttl

    def generate_download_url(self, *, image_key: str) -> str | None:
        if image_key not in self._objects:
            return None
        return f"https://mock-s3.local/{image_key}"

    def head_object(self, *, image_key: str) -> S3ObjectMetadata | None:
        return self._objects.get(image_key)

    def put_mock_object(
        self,
        *,
        image_key: str,
        content_type: str | None,
        content_length: int,
    ) -> None:
        """Helper for unit tests/local scripts to simulate a completed direct browser PUT."""
        self._objects[image_key] = S3ObjectMetadata(
            content_type=content_type,
            content_length=content_length,
        )
