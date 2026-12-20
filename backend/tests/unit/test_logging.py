"""Unit tests for structured JSON logging and secret/presigned URL redaction."""

import json
import logging

from app.core.logging import JsonLogFormatter, redact_mapping, redact_text, request_id_ctx


def test_redact_text_strips_presigned_query_and_bearer_token() -> None:
    raw = (
        "Uploading to https://bucket.s3.amazonaws.com/reports/1/a.jpg"
        "?X-Amz-Signature=deadbeef&X-Amz-Credential=AKIASECRET "
        "with Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig"
    )
    cleaned = redact_text(raw)
    assert "deadbeef" not in cleaned
    assert "AKIASECRET" not in cleaned
    assert "eyJhbGciOiJIUzI1NiJ9" not in cleaned
    assert "[REDACTED]" in cleaned


def test_redact_mapping_strips_sensitive_keys() -> None:
    cleaned = redact_mapping(
        {
            "report_id": "r-1",
            "authorization": "Bearer secret",
            "upload_url": "https://s3.example.com/key?X-Amz-Signature=abc",
            "nested": {"api_key": "12345", "ok": "visible"},
        }
    )
    assert cleaned["report_id"] == "r-1"
    assert cleaned["authorization"] == "[REDACTED]"
    assert cleaned["upload_url"] == "[REDACTED]"
    assert cleaned["nested"]["api_key"] == "[REDACTED]"
    assert cleaned["nested"]["ok"] == "visible"


def test_json_formatter_includes_request_id_and_redacts() -> None:
    formatter = JsonLogFormatter()
    token = request_id_ctx.set("req-42")
    try:
        record = logging.LogRecord(
            name="pawshield.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="Header Bearer supersecret",
            args=(),
            exc_info=None,
        )
        record.upload_url = "https://s3.example.com/x?X-Amz-Signature=xyz"
        parsed = json.loads(formatter.format(record))
        assert parsed["request_id"] == "req-42"
        assert "supersecret" not in parsed["message"]
        assert parsed["upload_url"] == "[REDACTED]"
    finally:
        request_id_ctx.reset(token)
