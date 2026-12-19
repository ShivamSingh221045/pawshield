"""Boto3 DynamoDB implementation of VolunteerRepository."""

from __future__ import annotations

import logging
from typing import Any

from boto3.dynamodb.conditions import Key
from botocore.exceptions import BotoCoreError, ClientError

from app.core.errors import ServiceUnavailableError
from app.repositories.dynamodb.report_repository import (
    from_dynamodb_value,
    to_dynamodb_value,
)
from app.schemas.enums import VolunteerAvailability
from app.schemas.volunteer import Volunteer

logger = logging.getLogger(__name__)

_VOLUNTEER_FIELDS = set(Volunteer.model_fields.keys())


class DynamoDBVolunteerRepository:
    """DynamoDB-backed VolunteerRepository using injected Boto3 resource and config."""

    def __init__(
        self,
        *,
        dynamodb_resource: Any,
        table_name: str,
        availability_index_name: str,
    ) -> None:
        self._table = dynamodb_resource.Table(table_name)
        self._availability_index_name = availability_index_name

    def upsert_volunteer(self, volunteer: Volunteer) -> Volunteer:
        item = to_dynamodb_value(volunteer.model_dump(mode="json"))
        try:
            self._table.put_item(Item=item)
        except (ClientError, BotoCoreError) as exc:
            logger.error(
                "DynamoDB error upserting volunteer",
                extra={"error_type": type(exc).__name__},
            )
            raise ServiceUnavailableError("Database temporarily unavailable") from exc
        return self._to_model(item)

    def get_volunteer(self, volunteer_id: str) -> Volunteer | None:
        try:
            resp = self._table.get_item(Key={"volunteer_id": volunteer_id})
        except (ClientError, BotoCoreError) as exc:
            logger.error(
                "DynamoDB error fetching volunteer",
                extra={"error_type": type(exc).__name__},
            )
            raise ServiceUnavailableError("Database temporarily unavailable") from exc

        item = resp.get("Item")
        if not item:
            return None
        return self._to_model(item)

    def list_by_availability(
        self,
        availability: VolunteerAvailability,
    ) -> list[Volunteer]:
        """Query gsi_availability for eligible volunteers (MVP haversine matching).

        Note: At high scale (>~10k active volunteers), replace with geohash/geo-index.
        """
        results: list[dict[str, Any]] = []
        kwargs: dict[str, Any] = {
            "IndexName": self._availability_index_name,
            "KeyConditionExpression": Key("availability").eq(availability.value),
        }
        try:
            while True:
                resp = self._table.query(**kwargs)
                results.extend(resp.get("Items", []))
                last_key = resp.get("LastEvaluatedKey")
                if not last_key:
                    break
                kwargs["ExclusiveStartKey"] = last_key
        except (ClientError, BotoCoreError) as exc:
            logger.error(
                "DynamoDB error querying volunteers by availability",
                extra={"error_type": type(exc).__name__},
            )
            raise ServiceUnavailableError("Database temporarily unavailable") from exc

        return [self._to_model(item) for item in results]

    @staticmethod
    def _to_model(raw_item: dict[str, Any]) -> Volunteer:
        converted = from_dynamodb_value(raw_item)
        filtered = {k: v for k, v in converted.items() if k in _VOLUNTEER_FIELDS}
        return Volunteer.model_validate(filtered)
