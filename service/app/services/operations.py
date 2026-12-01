"""OperationService – stable operation identity (M1, section 6.4).

Every data-changing request carries ``Idempotency-Key: <operationId>``.
``execute`` runs the business action at most once per operationId:

1. A stored operation with this id -> replay its status and body
   (different user -> 404, different request -> 422 IDEMPOTENCY_KEY_REUSED).
2. Otherwise, in ONE database transaction:
   - insert the operations row first (its primary key also serialises
     concurrent duplicates: the second insert waits for the first commit,
     then fails with unique_violation and is answered by replay),
   - run the action inside a SAVEPOINT,
   - an ApiError from the action rolls back only the business changes and is
     recorded as outcome REJECTED (so a retry gets the same answer),
   - update the operations row with outcome, HTTP status and response body.
   The business change and the operation record commit together or not at all.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Callable
from uuid import UUID

from psycopg.types.json import Jsonb

from ..db import UNIQUE_VIOLATION, DbError, sqlstate
from ..errors import ApiError
from ..timeutil import iso

OPERATION_TYPES = {
    "HOLD_SPACE",
    "PAY_RESERVATION",
    "CANCEL_RESERVATION",
    "ADMIN_UPSERT_SPACE",
    "ADMIN_CREATE_FACILITY",
}


@dataclass
class OpResult:
    """What an action returns. outcome=REJECTED with a committed change is used
    when the rejection itself must be stored (e.g. a DECLINED simulated payment)."""

    http_status: int
    body: dict
    resource_type: str | None = None
    resource_id: UUID | None = None
    outcome: str = "SUCCEEDED"


@dataclass
class OpResponse:
    http_status: int
    body: dict
    replayed: bool


def request_hash(method: str, path: str, body: dict | None) -> str:
    """SHA-256 of method + path + canonical JSON body (M1 6.4, point 2)."""
    canonical = json.dumps(body or {}, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(f"{method.upper()} {path}\n{canonical}".encode("utf-8")).hexdigest()


def _load(conn, operation_id: UUID):
    return conn.execute("SELECT * FROM operations WHERE operation_id = %s", (operation_id,)).fetchone()


def _replay(row, user_id, req_hash: str) -> OpResponse:
    if str(row["user_id"]) != str(user_id):
        # never reveal another user's operation
        raise ApiError(404, "OPERATION_NOT_FOUND", "Operation not found.")
    if row["request_hash"] != req_hash:
        raise ApiError(
            422,
            "IDEMPOTENCY_KEY_REUSED",
            "This Idempotency-Key was already used for a different request. Generate a new operationId.",
            {"operationId": str(row["operation_id"]), "type": row["operation_type"]},
        )
    return OpResponse(row["http_status"], row["response_body"], replayed=True)


def execute(
    conn,
    *,
    user_id,
    operation_id: UUID,
    operation_type: str,
    method: str,
    path: str,
    body: dict | None,
    action: Callable[[object], OpResult],
) -> OpResponse:
    assert operation_type in OPERATION_TYPES, operation_type
    req_hash = request_hash(method, path, body)

    existing = _load(conn, operation_id)
    if existing is not None:
        return _replay(existing, user_id, req_hash)

    try:
        with conn.transaction():
            conn.execute(
                """INSERT INTO operations (operation_id, user_id, operation_type, request_hash,
                                           outcome, http_status, response_body)
                   VALUES (%s, %s, %s, %s, 'REJECTED', 0, '{}'::jsonb)""",
                (operation_id, user_id, operation_type, req_hash),
            )
            try:
                with conn.transaction():          # SAVEPOINT for the business change
                    result = action(conn)
            except ApiError as err:
                result = OpResult(err.status, err.body(), outcome="REJECTED")
            conn.execute(
                """UPDATE operations
                      SET outcome = %s, http_status = %s, response_body = %s,
                          resource_type = %s, resource_id = %s
                    WHERE operation_id = %s""",
                (result.outcome, result.http_status, Jsonb(result.body),
                 result.resource_type, result.resource_id, operation_id),
            )
    except DbError as exc:
        if sqlstate(exc) == UNIQUE_VIOLATION:
            # concurrent duplicate: the other copy committed first -> replay it
            existing = _load(conn, operation_id)
            if existing is not None:
                return _replay(existing, user_id, req_hash)
        raise
    return OpResponse(result.http_status, result.body, replayed=False)


def get_operation(conn, user_id, operation_id: UUID) -> dict:
    """F10 / UC9: was this operation executed? 404 = never committed."""
    row = _load(conn, operation_id)
    if row is None or str(row["user_id"]) != str(user_id):
        raise ApiError(
            404,
            "OPERATION_NOT_FOUND",
            "The server never executed this operation. It is safe to resend it with the same operationId.",
            {"executed": False},
        )
    return {
        "operationId": str(row["operation_id"]),
        "type": row["operation_type"],
        "outcome": row["outcome"],
        "httpStatus": row["http_status"],
        "resourceType": row["resource_type"],
        "resourceId": str(row["resource_id"]) if row["resource_id"] else None,
        "createdAt": iso(row["created_at"]),
        "response": row["response_body"],
    }
