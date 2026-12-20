"""Boto3 DynamoDB implementation of ReportRepository."""

from __future__ import annotations

import logging
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import BotoCoreError, ClientError

from app.core.errors import BadRequestError, ConflictError, ServiceUnavailableError
from app.repositories.pagination import decode_next_token, encode_next_token
from app.schemas.common import format_utc_iso
from app.schemas.enums import AnimalType, ReportStatus, RiskLevel
from app.schemas.report import RekognitionLabel, Report, WeatherSnapshot

logger = logging.getLogger(__name__)

# Allowed public report attributes stripped of any internal DB metadata.
_REPORT_FIELDS = set(Report.model_fields.keys())


def to_dynamodb_value(value: Any) -> Any:
    """Recursively convert floats to Decimal for DynamoDB serialization."""
    if isinstance(value, bool):
        return value
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: to_dynamodb_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [to_dynamodb_value(item) for item in value]
    return value


def from_dynamodb_value(value: Any) -> Any:
    """Recursively convert Decimal values from DynamoDB back to int/float."""
    if isinstance(value, Decimal):
        if value % 1 == 0:
            return int(value)
        return float(value)
    if isinstance(value, dict):
        return {k: from_dynamodb_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [from_dynamodb_value(item) for item in value]
    return value


def _map_client_error(exc: ClientError, operation: str) -> Exception:
    code = exc.response.get("Error", {}).get("Code", "Unknown")
    if code == "ConditionalCheckFailedException":
        return ConflictError("Report state conflict during persistence")
    if code in {
        "ProvisionedThroughputExceededException",
        "ThrottlingException",
        "RequestLimitExceeded",
        "InternalServerError",
        "ServiceUnavailable",
    }:
        logger.warning(
            "DynamoDB transient error",
            extra={"operation": operation, "aws_error_code": code},
        )
        return ServiceUnavailableError("Database temporarily unavailable; please retry")
    logger.error(
        "DynamoDB client error",
        extra={"operation": operation, "aws_error_code": code},
    )
    return ServiceUnavailableError("Database operation failed")


class DynamoDBReportRepository:
    """DynamoDB-backed ReportRepository using injected Boto3 resource and config."""

    def __init__(
        self,
        *,
        dynamodb_resource: Any,
        table_name: str,
        status_index_name: str,
    ) -> None:
        self._table = dynamodb_resource.Table(table_name)
        self._table_name = table_name
        self._status_index_name = status_index_name

    def create_report(self, report: Report) -> Report:
        item = to_dynamodb_value(report.model_dump(mode="json"))
        try:
            self._table.put_item(
                Item=item,
                ConditionExpression="attribute_not_exists(report_id)",
            )
        except ClientError as exc:
            raise _map_client_error(exc, "create_report") from exc
        except BotoCoreError as exc:
            logger.error("DynamoDB transport error", extra={"operation": "create_report"})
            raise ServiceUnavailableError("Database temporarily unavailable") from exc
        return self._to_public_report(item)

    def get_report(self, report_id: UUID) -> Report | None:
        try:
            resp = self._table.get_item(Key={"report_id": str(report_id)})
        except ClientError as exc:
            raise _map_client_error(exc, "get_report") from exc
        except BotoCoreError as exc:
            logger.error("DynamoDB transport error", extra={"operation": "get_report"})
            raise ServiceUnavailableError("Database temporarily unavailable") from exc

        item = resp.get("Item")
        if not item:
            return None
        return self._to_public_report(item)

    def list_reports(
        self,
        *,
        status: ReportStatus | None = None,
        risk_level: RiskLevel | None = None,
        limit: int = 25,
        next_token: str | None = None,
    ) -> tuple[list[Report], str | None]:
        exclusive_start_key = decode_next_token(next_token)
        if exclusive_start_key is not None and "report_id" not in exclusive_start_key:
            raise BadRequestError("Invalid pagination token")

        kwargs: dict[str, Any] = {"Limit": limit}
        if exclusive_start_key is not None:
            kwargs["ExclusiveStartKey"] = to_dynamodb_value(exclusive_start_key)

        if risk_level is not None:
            kwargs["FilterExpression"] = Attr("risk_level").eq(risk_level.value)

        try:
            if status is not None:
                kwargs["IndexName"] = self._status_index_name
                kwargs["KeyConditionExpression"] = Key("status").eq(status.value)
                kwargs["ScanIndexForward"] = False
                resp = self._table.query(**kwargs)
            else:
                # MVP fallback when no status filter is supplied.
                # For high scale, introduce a dedicated partition/GSI ordered by created_at.
                logger.info(
                    "Executing unfiltered DynamoDB report scan (MVP fallback)",
                    extra={"table": self._table_name, "limit": limit},
                )
                resp = self._table.scan(**kwargs)
        except ClientError as exc:
            raise _map_client_error(exc, "list_reports") from exc
        except BotoCoreError as exc:
            logger.error("DynamoDB transport error", extra={"operation": "list_reports"})
            raise ServiceUnavailableError("Database temporarily unavailable") from exc

        items = [self._to_public_report(raw) for raw in resp.get("Items", [])]
        last_key = resp.get("LastEvaluatedKey")
        new_token = encode_next_token(from_dynamodb_value(last_key)) if last_key else None
        return items, new_token

    def claim_report(
        self,
        *,
        report_id: UUID,
        volunteer_id: str,
        updated_at: datetime,
    ) -> Report:
        """Atomically claim an open unassigned report via conditional DynamoDB UpdateItem."""
        try:
            resp = self._table.update_item(
                Key={"report_id": str(report_id)},
                UpdateExpression=(
                    "SET #status = :claimed, "
                    "assigned_volunteer_id = :volunteer_id, "
                    "updated_at = :updated_at"
                ),
                ConditionExpression=(
                    "#status = :open AND "
                    "(attribute_not_exists(assigned_volunteer_id) OR assigned_volunteer_id = :null)"
                ),
                ExpressionAttributeNames={"#status": "status"},
                ExpressionAttributeValues={
                    ":claimed": ReportStatus.CLAIMED.value,
                    ":open": ReportStatus.OPEN.value,
                    ":volunteer_id": volunteer_id,
                    ":null": None,
                    ":updated_at": format_utc_iso(updated_at),
                },
                ReturnValues="ALL_NEW",
            )
        except ClientError as exc:
            raise _map_client_error(exc, "claim_report") from exc
        except BotoCoreError as exc:
            logger.error("DynamoDB transport error", extra={"operation": "claim_report"})
            raise ServiceUnavailableError("Database temporarily unavailable") from exc
        return self._to_public_report(resp["Attributes"])

    def transition_status(
        self,
        *,
        report_id: UUID,
        expected_status: ReportStatus,
        new_status: ReportStatus,
        updated_at: datetime,
        clear_volunteer: bool = False,
        required_volunteer_id: str | None = None,
    ) -> Report:
        """Conditionally update report status asserting current state (and owner if required)."""
        update_expr = "SET #status = :new_status, updated_at = :updated_at"
        condition_expr = "#status = :expected_status"
        values: dict[str, Any] = {
            ":new_status": new_status.value,
            ":expected_status": expected_status.value,
            ":updated_at": format_utc_iso(updated_at),
        }
        if clear_volunteer:
            update_expr += ", assigned_volunteer_id = :null"
            values[":null"] = None
        if required_volunteer_id is not None:
            condition_expr += " AND assigned_volunteer_id = :owner_id"
            values[":owner_id"] = required_volunteer_id

        try:
            resp = self._table.update_item(
                Key={"report_id": str(report_id)},
                UpdateExpression=update_expr,
                ConditionExpression=condition_expr,
                ExpressionAttributeNames={"#status": "status"},
                ExpressionAttributeValues=values,
                ReturnValues="ALL_NEW",
            )
        except ClientError as exc:
            raise _map_client_error(exc, "transition_status") from exc
        except BotoCoreError as exc:
            logger.error(
                "DynamoDB transport error", extra={"operation": "transition_status"}
            )
            raise ServiceUnavailableError("Database temporarily unavailable") from exc
        return self._to_public_report(resp["Attributes"])

    def apply_ai_result(
        self,
        *,
        report_id: UUID,
        animal_type: AnimalType,
        rekognition_labels: list[RekognitionLabel],
        weather: WeatherSnapshot | None,
        vulnerability_score: int | None,
        risk_level: RiskLevel | None,
        new_status: ReportStatus,
        processing_error: str | None,
        updated_at: datetime,
    ) -> Report:
        """Idempotently persist AI processing results only when status is 'processing'."""
        values: dict[str, Any] = {
            ":processing": ReportStatus.PROCESSING.value,
            ":animal_type": animal_type.value,
            ":labels": to_dynamodb_value(
                [lbl.model_dump(mode="json") for lbl in rekognition_labels]
            ),
            ":weather": (
                to_dynamodb_value(weather.model_dump(mode="json"))
                if weather is not None
                else None
            ),
            ":score": vulnerability_score,
            ":risk_level": risk_level.value if risk_level is not None else None,
            ":new_status": new_status.value,
            ":processing_error": processing_error,
            ":updated_at": format_utc_iso(updated_at),
        }
        try:
            resp = self._table.update_item(
                Key={"report_id": str(report_id)},
                UpdateExpression=(
                    "SET animal_type = :animal_type, "
                    "rekognition_labels = :labels, "
                    "weather = :weather, "
                    "vulnerability_score = :score, "
                    "risk_level = :risk_level, "
                    "#status = :new_status, "
                    "processing_error = :processing_error, "
                    "updated_at = :updated_at"
                ),
                ConditionExpression="#status = :processing",
                ExpressionAttributeNames={"#status": "status"},
                ExpressionAttributeValues=values,
                ReturnValues="ALL_NEW",
            )
        except ClientError as exc:
            raise _map_client_error(exc, "apply_ai_result") from exc
        except BotoCoreError as exc:
            logger.error("DynamoDB transport error", extra={"operation": "apply_ai_result"})
            raise ServiceUnavailableError("Database temporarily unavailable") from exc
        return self._to_public_report(resp["Attributes"])

    @staticmethod
    def _to_public_report(raw_item: dict[str, Any]) -> Report:
        converted = from_dynamodb_value(raw_item)
        filtered = {k: v for k, v in converted.items() if k in _REPORT_FIELDS}
        return Report.model_validate(filtered)
