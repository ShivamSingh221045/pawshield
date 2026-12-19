"""Unit tests for opaque pagination token encoding and decoding."""

import pytest

from app.core.errors import BadRequestError
from app.repositories.pagination import decode_next_token, encode_next_token


def test_round_trip_encoding() -> None:
    cursor = {"report_id": "abc-123", "status": "open", "created_at": "2026-12-19T18:00:00Z"}
    token = encode_next_token(cursor)
    assert token is not None
    assert "=" not in token
    assert decode_next_token(token) == cursor


def test_none_and_empty_cursor_return_none() -> None:
    assert encode_next_token(None) is None
    assert encode_next_token({}) is None
    assert decode_next_token(None) is None


@pytest.mark.parametrize(
    "bad_token",
    [
        "",
        "not-valid-base64!!!",
        "W10",  # JSON list []
        "e30",  # empty JSON object {}
        "a" * 1025,
    ],
)
def test_malformed_tokens_raise_bad_request(bad_token: str) -> None:
    with pytest.raises(BadRequestError):
        decode_next_token(bad_token)
