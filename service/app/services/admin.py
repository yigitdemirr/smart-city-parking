"""Space administration (F11). Every route using these is ADMIN-only."""
from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from ..db import UNIQUE_VIOLATION, DbError, sqlstate
from ..errors import ApiError
from ..timeutil import iso
from .operations import OpResult


def facility_body(row, spaces: list | None = None) -> dict:
    body = {
        "facilityId": str(row["id"]),
        "name": row["name"],
        "address": row["address"],
        "latitude": float(row["latitude"]),
        "longitude": float(row["longitude"]),
        "dataSource": row["data_source"],
        "isActive": row["is_active"],
        "updatedAt": iso(row["updated_at"]),
    }
    if spaces is not None:
        body["spaces"] = spaces
    return body


def space_body(row) -> dict:
    return {
        "spaceId": str(row["id"]),
        "facilityId": str(row["facility_id"]),
        "label": row["label"],
        "spaceType": row["space_type"],
        "pricePerHour": float(row["price_per_hour"]),
        "isActive": row["is_active"],
        "version": row["version"],
        "updatedAt": iso(row["updated_at"]),
    }


def list_facilities(conn) -> list:
    facilities = conn.execute("SELECT * FROM parking_facilities ORDER BY name").fetchall()
    spaces = conn.execute("SELECT * FROM parking_spaces ORDER BY label").fetchall()
    by_facility: dict = {}
    for s in spaces:
        by_facility.setdefault(str(s["facility_id"]), []).append(space_body(s))
    return [facility_body(f, by_facility.get(str(f["id"]), [])) for f in facilities]


def create_facility_action(*, name: str, address: str, latitude: Decimal, longitude: Decimal):
    def action(conn) -> OpResult:
        row = conn.execute(
            """INSERT INTO parking_facilities (name, address, latitude, longitude, data_source)
               VALUES (%s, %s, %s, %s, 'ADMIN_ENTRY') RETURNING *""",
            (name, address, latitude, longitude),
        ).fetchone()
        return OpResult(201, facility_body(row, []), "FACILITY", row["id"])

    return action


def create_space_action(*, facility_id: UUID, label: str, space_type: str, price_per_hour: Decimal):
    def action(conn) -> OpResult:
        if conn.execute("SELECT 1 FROM parking_facilities WHERE id = %s", (facility_id,)).fetchone() is None:
            raise ApiError(404, "FACILITY_NOT_FOUND", "Parking facility not found.")
        try:
            with conn.transaction():
                row = conn.execute(
                    """INSERT INTO parking_spaces (facility_id, label, space_type, price_per_hour)
                       VALUES (%s, %s, %s, %s) RETURNING *""",
                    (facility_id, label, space_type, price_per_hour),
                ).fetchone()
        except DbError as exc:
            if sqlstate(exc) == UNIQUE_VIOLATION:
                raise ApiError(409, "LABEL_TAKEN", f"Label {label} already exists in this facility.",
                               {"fields": {"label": "Already used in this facility."}})
            raise
        return OpResult(201, space_body(row), "SPACE", row["id"])

    return action


def update_space_action(*, space_id: UUID, version: int, price_per_hour: Decimal | None, is_active: bool | None):
    """Optimistic locking: the client sends the version it saw (NS-24)."""

    def action(conn) -> OpResult:
        row = conn.execute(
            """UPDATE parking_spaces
                  SET price_per_hour = COALESCE(%s, price_per_hour),
                      is_active      = COALESCE(%s, is_active),
                      version        = version + 1,
                      updated_at     = now()
                WHERE id = %s AND version = %s
            RETURNING *""",
            (price_per_hour, is_active, space_id, version),
        ).fetchone()
        if row is None:
            current = conn.execute("SELECT * FROM parking_spaces WHERE id = %s", (space_id,)).fetchone()
            if current is None:
                raise ApiError(404, "SPACE_NOT_FOUND", "Parking space not found.")
            raise ApiError(409, "VERSION_CONFLICT", "The space was changed by someone else. Reload and try again.",
                           {"currentVersion": current["version"], "space": space_body(current)})
        return OpResult(200, space_body(row), "SPACE", row["id"])

    return action
