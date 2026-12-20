"""Auth account repository (reuses existing VolunteersTable; no new IAM/tables needed).

Auth records use partition key `AUTH#<lowercase_email>` and intentionally omit the
`availability` attribute so they never appear in `gsi_availability` queries.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Protocol

from botocore.exceptions import BotoCoreError, ClientError

from app.core.errors import ConflictError, ServiceUnavailableError

logger = logging.getLogger(__name__)

_AUTH_PK_PREFIX = "AUTH#"


def auth_pk(email: str) -> str:
    return f"{_AUTH_PK_PREFIX}{email.strip().lower()}"


@dataclass(frozen=True)
class AuthAccount:
    user_id: str
    email: str
    password_hash: str
    name: str | None
    role: str
    created_at: str


class AuthRepository(Protocol):
    def create_account(self, account: AuthAccount) -> AuthAccount: ...

    def get_by_email(self, email: str) -> AuthAccount | None: ...


class InMemoryAuthRepository:
    """Offline mock auth repository for local dev and unit tests."""

    def __init__(self) -> None:
        self._items: dict[str, AuthAccount] = {}

    def create_account(self, account: AuthAccount) -> AuthAccount:
        key = auth_pk(account.email)
        if key in self._items:
            raise ConflictError("An account with this email already exists.")
        self._items[key] = account
        return account

    def get_by_email(self, email: str) -> AuthAccount | None:
        return self._items.get(auth_pk(email))


class DynamoDBAuthRepository:
    """Stores volunteer auth accounts in existing VolunteersTable (no schema change)."""

    def __init__(self, *, dynamodb_resource: Any, table_name: str) -> None:
        self._table = dynamodb_resource.Table(table_name)

    def create_account(self, account: AuthAccount) -> AuthAccount:
        item: dict[str, Any] = {
            "volunteer_id": auth_pk(account.email),
            "record_type": "auth_account",
            "user_id": account.user_id,
            "email": account.email.strip().lower(),
            "password_hash": account.password_hash,
            "role": account.role,
            "created_at": account.created_at,
        }
        if account.name:
            item["name"] = account.name
        try:
            self._table.put_item(
                Item=item,
                ConditionExpression="attribute_not_exists(volunteer_id)",
            )
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            if code == "ConditionalCheckFailedException":
                raise ConflictError("An account with this email already exists.") from exc
            logger.error("DynamoDB error creating auth account", extra={"error_code": code})
            raise ServiceUnavailableError("Database temporarily unavailable") from exc
        except BotoCoreError as exc:
            logger.error("DynamoDB transport error creating auth account", extra={"error_type": type(exc).__name__})
            raise ServiceUnavailableError("Database temporarily unavailable") from exc
        return account

    def get_by_email(self, email: str) -> AuthAccount | None:
        try:
            resp = self._table.get_item(Key={"volunteer_id": auth_pk(email)})
        except (ClientError, BotoCoreError) as exc:
            logger.error("DynamoDB error reading auth account", extra={"error_type": type(exc).__name__})
            raise ServiceUnavailableError("Database temporarily unavailable") from exc

        item = resp.get("Item")
        if not item or item.get("record_type") != "auth_account":
            return None
        return AuthAccount(
            user_id=str(item["user_id"]),
            email=str(item["email"]),
            password_hash=str(item["password_hash"]),
            name=str(item["name"]) if item.get("name") else None,
            role=str(item.get("role", "volunteer")),
            created_at=str(item.get("created_at", "")),
        )
