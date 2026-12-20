"""Parser for AWS S3 ObjectCreated event notifications."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from core.errors import InvalidEventError
from preprocessing.image_metadata import ParsedImageKey, parse_image_key


@dataclass(frozen=True)
class S3ObjectEvent:
    event_name: str
    bucket: str
    object_key: str
    report_id: str
    extension: str
    size_bytes: int | None = None
    event_time: str | None = None


def parse_s3_event_records(
    event: Mapping[str, Any],
    *,
    upload_prefix: str = "reports/",
    expected_bucket: str | None = None,
    max_size_bytes: int = 10 * 1024 * 1024,
) -> list[S3ObjectEvent]:
    """Validate and parse S3 ObjectCreated records from a Lambda event dict.

    Supports multi-record events, decodes object keys once, validates bucket/prefix,
    and ignores non-ObjectCreated events safely.
    """
    if not isinstance(event, Mapping):
        raise InvalidEventError("Event payload must be a JSON object.")
    records = event.get("Records")
    if not isinstance(records, list) or not records:
        raise InvalidEventError("S3 event must contain a non-empty 'Records' list.")

    parsed_events: list[S3ObjectEvent] = []
    for idx, record in enumerate(records):
        if not isinstance(record, Mapping):
            raise InvalidEventError(f"Record at index {idx} must be an object.")
        event_name = record.get("eventName")
        if not isinstance(event_name, str) or not event_name.strip():
            raise InvalidEventError(f"Record at index {idx} missing 'eventName'.")
        if not event_name.startswith("ObjectCreated:"):
            # Skip non-creation events safely without failing the whole batch.
            continue

        s3_block = record.get("s3")
        if not isinstance(s3_block, Mapping):
            raise InvalidEventError(f"Record at index {idx} missing 's3' block.")
        bucket_block = s3_block.get("bucket")
        object_block = s3_block.get("object")
        if not isinstance(bucket_block, Mapping) or not isinstance(object_block, Mapping):
            raise InvalidEventError(f"Record at index {idx} missing 's3.bucket' or 's3.object'.")

        bucket_name = bucket_block.get("name")
        raw_key = object_block.get("key")
        raw_size = object_block.get("size")
        size_bytes: int | None = None
        if isinstance(raw_size, int) and not isinstance(raw_size, bool):
            size_bytes = raw_size

        parsed: ParsedImageKey = parse_image_key(
            bucket=bucket_name if isinstance(bucket_name, str) else "",
            raw_key=raw_key if isinstance(raw_key, str) else "",
            upload_prefix=upload_prefix,
            expected_bucket=expected_bucket,
            max_size_bytes=max_size_bytes,
            size_bytes=size_bytes,
        )
        parsed_events.append(
            S3ObjectEvent(
                event_name=event_name,
                bucket=parsed.bucket,
                object_key=parsed.object_key,
                report_id=parsed.report_id,
                extension=parsed.extension,
                size_bytes=size_bytes,
                event_time=record.get("eventTime") if isinstance(record.get("eventTime"), str) else None,
            )
        )

    return parsed_events
