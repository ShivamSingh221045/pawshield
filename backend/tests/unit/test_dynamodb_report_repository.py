"""Unit tests for DynamoDBReportRepository using a mocked Boto3 table."""

from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from botocore.exceptions import ClientError

from app.core.errors import BadRequestError, ConflictError, ServiceUnavailableError
from app.repositories.dynamodb.report_repository import (
    DynamoDBReportRepository,
    from_dynamodb_value,
    to_dynamodb_value,
)
from app.repositories.pagination import encode_next_token
from app.schemas.enums import AnimalType, ReportStatus, RiskLevel
from app.schemas.report import Report


def _sample_report(**overrides) -> Report:
    rid = overrides.pop("report_id", uuid4())
    ts = datetime(2026, 12, 19, 18, 0, 0, tzinfo=timezone.utc)
    defaults = {
        "report_id": rid,
        "description": "Stray dog shivering",
        "latitude": 26.7606,
        "longitude": 83.3732,
        "image_key": f"reports/{rid}/image.jpg",
        "animal_type": AnimalType.UNKNOWN,
        "status": ReportStatus.PROCESSING,
        "created_at": ts,
        "updated_at": ts,
    }
    defaults.update(overrides)
    return Report(**defaults)


def _client_error(code: str) -> ClientError:
    return ClientError(
        error_response={"Error": {"Code": code, "Message": "simulated"}},
        operation_name="DynamoDBOp",
    )


def _make_repo(table_mock: MagicMock) -> DynamoDBReportRepository:
    resource = MagicMock()
    resource.Table.return_value = table_mock
    return DynamoDBReportRepository(
        dynamodb_resource=resource,
        table_name="pawshield-reports-test",
        status_index_name="gsi_status_created_at",
    )


def test_decimal_round_trip_conversion() -> None:
    raw = {"lat": 26.7606, "count": 2, "flag": True, "nested": [{"score": 85.5}]}
    ddb = to_dynamodb_value(raw)
    assert isinstance(ddb["lat"], Decimal)
    assert ddb["flag"] is True
    assert from_dynamodb_value(ddb) == raw


def test_create_report_uses_conditional_put_and_converts_floats() -> None:
    table = MagicMock()
    repo = _make_repo(table)
    report = _sample_report()

    created = repo.create_report(report)
    assert created.report_id == report.report_id
    call_kwargs = table.put_item.call_args.kwargs
    assert call_kwargs["ConditionExpression"] == "attribute_not_exists(report_id)"
    assert isinstance(call_kwargs["Item"]["latitude"], Decimal)


def test_create_report_maps_conditional_check_failure_to_conflict() -> None:
    table = MagicMock()
    table.put_item.side_effect = _client_error("ConditionalCheckFailedException")
    repo = _make_repo(table)

    with pytest.raises(ConflictError):
        repo.create_report(_sample_report())


def test_get_report_strips_internal_db_attributes() -> None:
    report = _sample_report()
    stored = to_dynamodb_value(report.model_dump(mode="json"))
    stored["_internal_pk"] = "REPORT#secret"
    stored["gsi1pk"] = "STATUS#processing"

    table = MagicMock()
    table.get_item.return_value = {"Item": stored}
    repo = _make_repo(table)

    fetched = repo.get_report(report.report_id)
    assert fetched is not None
    assert fetched.report_id == report.report_id
    assert not hasattr(fetched, "_internal_pk")


def test_get_report_returns_none_when_missing() -> None:
    table = MagicMock()
    table.get_item.return_value = {}
    repo = _make_repo(table)
    assert repo.get_report(uuid4()) is None


def test_list_reports_queries_gsi_when_status_given() -> None:
    report = _sample_report(status=ReportStatus.OPEN, risk_level=RiskLevel.CRITICAL)
    stored = to_dynamodb_value(report.model_dump(mode="json"))
    table = MagicMock()
    table.query.return_value = {
        "Items": [stored],
        "LastEvaluatedKey": {
            "report_id": str(report.report_id),
            "status": "open",
            "created_at": "2026-12-19T18:00:00Z",
        },
    }
    repo = _make_repo(table)

    items, token = repo.list_reports(
        status=ReportStatus.OPEN,
        risk_level=RiskLevel.CRITICAL,
        limit=10,
    )
    assert len(items) == 1
    assert token is not None
    kwargs = table.query.call_args.kwargs
    assert kwargs["IndexName"] == "gsi_status_created_at"
    assert kwargs["ScanIndexForward"] is False
    assert kwargs["Limit"] == 10
    assert "FilterExpression" in kwargs
    table.scan.assert_not_called()


def test_list_reports_scans_when_no_status_filter_given() -> None:
    table = MagicMock()
    table.scan.return_value = {"Items": []}
    repo = _make_repo(table)

    items, token = repo.list_reports(limit=5)
    assert items == []
    assert token is None
    table.scan.assert_called_once()
    table.query.assert_not_called()


def test_list_reports_rejects_token_missing_report_id() -> None:
    table = MagicMock()
    repo = _make_repo(table)
    bad_token = encode_next_token({"foo": "bar"})
    with pytest.raises(BadRequestError):
        repo.list_reports(next_token=bad_token)


def test_throttling_maps_to_service_unavailable() -> None:
    table = MagicMock()
    table.get_item.side_effect = _client_error("ThrottlingException")
    repo = _make_repo(table)
    with pytest.raises(ServiceUnavailableError):
        repo.get_report(uuid4())
