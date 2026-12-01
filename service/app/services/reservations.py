"""ReservationService (hold F6, cancel F8, history F9) and PaymentService (F7).

All functions that change data are *actions* for operations.execute(): they
run inside the operation's transaction and either return an OpResult or raise
ApiError (rolled back and recorded as REJECTED).

Server-side rules (M1 6.4):
* hold: overdue HELD reservations of the space are expired first (lazy expiry);
  the exclusion constraint ex_no_double_booking decides competing requests;
  amount = price per hour x duration, computed in the database.
* payment: SELECT ... FOR UPDATE; owner, status HELD and now() < hold_expires_at
  are checked with the SERVER clock; payment row + CONFIRMED in one transaction.
* every state change increments ``version`` under a row lock, so a cancel and
  an expiry can never both succeed (NS-20).
"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from ..db import EXCLUSION_VIOLATION, DbError, sqlstate
from ..errors import ApiError, error_body
from ..timeutil import iso, utcnow, validate_period
from .operations import OpResult
from .search import free_alternatives

PAGE_SIZE = 20

RESERVATION_SELECT = """
    SELECT r.*, s.label AS space_label, s.facility_id, f.name AS facility_name, f.address AS facility_address
      FROM reservations r
      JOIN parking_spaces s ON s.id = r.space_id
      JOIN parking_facilities f ON f.id = s.facility_id
"""


def reservation_body(row) -> dict:
    return {
        "reservationId": str(row["id"]),
        "operationId": str(row["operation_id"]),
        "status": row["status"],
        "spaceId": str(row["space_id"]),
        "spaceLabel": row["space_label"],
        "facilityId": str(row["facility_id"]),
        "facilityName": row["facility_name"],
        "facilityAddress": row["facility_address"],
        "startTime": iso(row["start_time"]),
        "endTime": iso(row["end_time"]),
        "holdExpiresAt": iso(row["hold_expires_at"]),
        "pricePerHour": float(row["price_per_hour_snapshot"]),
        "totalAmount": float(row["total_amount"]),
        "currency": "PLN",
        "version": row["version"],
        "createdAt": iso(row["created_at"]),
        "updatedAt": iso(row["updated_at"]),
    }


def _load_full(conn, reservation_id) -> dict:
    return conn.execute(RESERVATION_SELECT + " WHERE r.id = %s", (reservation_id,)).fetchone()


def expire_overdue_holds(conn, *, space_id=None, user_id=None, reservation_id=None) -> int:
    """Lazy expiry used before reads and holds (the background job does the same for all rows)."""
    conditions, params = ["status = 'HELD'", "hold_expires_at <= now()"], []
    for column, value in (("space_id", space_id), ("user_id", user_id), ("id", reservation_id)):
        if value is not None:
            conditions.append(f"{column} = %s")
            params.append(value)
    cur = conn.execute(
        f"UPDATE reservations SET status = 'EXPIRED', version = version + 1, updated_at = now() "
        f"WHERE {' AND '.join(conditions)}",
        params,
    )
    return cur.rowcount


# --------------------------------------------------------------------- hold --

def hold_action(*, user_id, operation_id: UUID, space_id: UUID, start: datetime, end: datetime, hold_minutes: int):
    def action(conn) -> OpResult:
        validate_period(start, end)
        space = conn.execute(
            """SELECT s.id, s.label, s.price_per_hour, s.is_active, s.facility_id,
                      f.is_active AS facility_active
                 FROM parking_spaces s JOIN parking_facilities f ON f.id = s.facility_id
                WHERE s.id = %s""",
            (space_id,),
        ).fetchone()
        if space is None:
            raise ApiError(404, "SPACE_NOT_FOUND", "Parking space not found.")
        if not (space["is_active"] and space["facility_active"]):
            raise ApiError(409, "SPACE_INACTIVE", "This space is currently not available for booking.")

        expire_overdue_holds(conn, space_id=space_id)
        try:
            with conn.transaction():
                row = conn.execute(
                    """INSERT INTO reservations (user_id, space_id, operation_id, start_time, end_time,
                                                 hold_expires_at, price_per_hour_snapshot, total_amount)
                       VALUES (%s, %s, %s, %s, %s, now() + make_interval(mins => %s::int), %s,
                               round(%s * (extract(epoch FROM (%s::timestamptz - %s::timestamptz)) / 3600), 2))
                       RETURNING id""",
                    (user_id, space_id, operation_id, start, end, hold_minutes,
                     space["price_per_hour"], space["price_per_hour"], end, start),
                ).fetchone()
        except DbError as exc:
            if sqlstate(exc) == EXCLUSION_VIOLATION:
                raise ApiError(
                    409,
                    "SPACE_UNAVAILABLE",
                    f"Space {space['label']} was just taken for this period. Choose another space.",
                    {"alternatives": free_alternatives(conn, space["facility_id"], start, end, space_id)},
                )
            raise
        full = _load_full(conn, row["id"])
        return OpResult(201, reservation_body(full), "RESERVATION", row["id"])

    return action


# ------------------------------------------------------------------ payment --

def pay_action(*, user_id, operation_id: UUID, reservation_id: UUID, simulate_outcome: str, method: str):
    def action(conn) -> OpResult:
        r = conn.execute(
            """SELECT *, hold_expires_at <= now() AS hold_over
                 FROM reservations WHERE id = %s FOR UPDATE""",
            (reservation_id,),
        ).fetchone()
        if r is None or str(r["user_id"]) != str(user_id):
            raise ApiError(404, "RESERVATION_NOT_FOUND", "Reservation not found.")
        if r["status"] == "HELD" and r["hold_over"]:
            # the expiry itself is a real state change -> commit it, report 409
            conn.execute(
                "UPDATE reservations SET status = 'EXPIRED', version = version + 1, updated_at = now() WHERE id = %s",
                (reservation_id,),
            )
            return OpResult(
                409,
                error_body("HOLD_EXPIRED", f"The hold expired at {iso(r['hold_expires_at'])}. Search again.",
                           {"reservationId": str(reservation_id), "status": "EXPIRED"}),
                "RESERVATION", reservation_id, outcome="REJECTED",
            )
        if r["status"] == "EXPIRED":
            raise ApiError(409, "HOLD_EXPIRED", f"The hold expired at {iso(r['hold_expires_at'])}. Search again.",
                           {"reservationId": str(reservation_id), "status": "EXPIRED"})
        if r["status"] == "CONFIRMED":
            raise ApiError(409, "ALREADY_PAID", "This reservation is already paid.",
                           {"reservationId": str(reservation_id), "status": "CONFIRMED"})
        if r["status"] != "HELD":
            raise ApiError(409, "INVALID_STATE", f"A {r['status']} reservation cannot be paid.",
                           {"reservationId": str(reservation_id), "status": r["status"]})

        if simulate_outcome == "DECLINE":
            pay = conn.execute(
                """INSERT INTO payments (reservation_id, operation_id, amount, method, status)
                   VALUES (%s, %s, %s, %s, 'DECLINED') RETURNING id""",
                (reservation_id, operation_id, r["total_amount"], method),
            ).fetchone()
            return OpResult(
                402,
                error_body("PAYMENT_DECLINED", "Payment declined (SIMULATED). The space is still held - try again.",
                           {"paymentId": str(pay["id"]), "simulated": True,
                            "reservationId": str(reservation_id), "status": "HELD",
                            "holdExpiresAt": iso(r["hold_expires_at"])}),
                "PAYMENT", pay["id"], outcome="REJECTED",
            )

        pay = conn.execute(
            """INSERT INTO payments (reservation_id, operation_id, amount, method, status)
               VALUES (%s, %s, %s, %s, 'SUCCEEDED') RETURNING id, amount, currency""",
            (reservation_id, operation_id, r["total_amount"], method),
        ).fetchone()
        conn.execute(
            "UPDATE reservations SET status = 'CONFIRMED', version = version + 1, updated_at = now() WHERE id = %s",
            (reservation_id,),
        )
        full = _load_full(conn, reservation_id)
        return OpResult(
            200,
            {
                "paymentId": str(pay["id"]),
                "status": "SUCCEEDED",
                "simulated": True,
                "method": method,
                "amount": float(pay["amount"]),
                "currency": pay["currency"],
                "reservation": reservation_body(full),
            },
            "PAYMENT", pay["id"],
        )

    return action


# ------------------------------------------------------------------- cancel --

def cancel_action(*, user_id, reservation_id: UUID):
    def action(conn) -> OpResult:
        r = conn.execute(
            """SELECT *, hold_expires_at <= now() AS hold_over, start_time <= now() AS started
                 FROM reservations WHERE id = %s FOR UPDATE""",
            (reservation_id,),
        ).fetchone()
        if r is None or str(r["user_id"]) != str(user_id):
            raise ApiError(404, "RESERVATION_NOT_FOUND", "Reservation not found.")
        status = r["status"]
        if status == "HELD" and r["hold_over"]:
            conn.execute(
                "UPDATE reservations SET status = 'EXPIRED', version = version + 1, updated_at = now() WHERE id = %s",
                (reservation_id,),
            )
            return OpResult(
                409,
                error_body("INVALID_STATE", "The reservation already expired.",
                           {"reservationId": str(reservation_id), "status": "EXPIRED"}),
                "RESERVATION", reservation_id, outcome="REJECTED",
            )
        if status == "CANCELLED":
            raise ApiError(409, "ALREADY_CANCELLED", "The reservation is already cancelled.",
                           {"reservationId": str(reservation_id), "status": status})
        if status == "CONFIRMED" and r["started"]:
            raise ApiError(409, "INVALID_STATE", "A reservation cannot be cancelled after its start time.",
                           {"reservationId": str(reservation_id), "status": status})
        if status not in ("HELD", "CONFIRMED"):
            raise ApiError(409, "INVALID_STATE", f"A {status} reservation cannot be cancelled.",
                           {"reservationId": str(reservation_id), "status": status})
        conn.execute(
            "UPDATE reservations SET status = 'CANCELLED', version = version + 1, updated_at = now() WHERE id = %s",
            (reservation_id,),
        )
        return OpResult(200, reservation_body(_load_full(conn, reservation_id)), "RESERVATION", reservation_id)

    return action


# -------------------------------------------------------------------- reads --

def get_reservation(conn, user_id, reservation_id) -> dict:
    expire_overdue_holds(conn, reservation_id=reservation_id)
    row = _load_full(conn, reservation_id)
    if row is None or str(row["user_id"]) != str(user_id):
        raise ApiError(404, "RESERVATION_NOT_FOUND", "Reservation not found.")
    body = reservation_body(row)
    body["generatedAt"] = iso(utcnow())
    return body


def list_reservations(conn, user_id, status: str | None, page: int) -> dict:
    expire_overdue_holds(conn, user_id=user_id)
    where, params = ["r.user_id = %s"], [user_id]
    if status:
        where.append("r.status = %s")
        params.append(status)
    clause = " WHERE " + " AND ".join(where)
    total = conn.execute("SELECT count(*) AS n FROM reservations r" + clause, params).fetchone()["n"]
    rows = conn.execute(
        RESERVATION_SELECT + clause + " ORDER BY r.created_at DESC, r.id LIMIT %s OFFSET %s",
        params + [PAGE_SIZE, (page - 1) * PAGE_SIZE],
    ).fetchall()
    return {
        "generatedAt": iso(utcnow()),
        "items": [reservation_body(r) for r in rows],
        "page": page,
        "pageSize": PAGE_SIZE,
        "total": total,
    }
