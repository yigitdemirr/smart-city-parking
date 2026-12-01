"""SearchService – location-dependent query (F4) and facility spaces (F5).

Availability (M1 3.3): a space is available for [from, to) if it is active and
no CONFIRMED reservation, and no HELD reservation whose hold has not expired,
overlaps the period. It is authoritative only at ``generatedAt``; the hold
request re-checks it in the database (exclusion constraint).
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from ..errors import ApiError
from ..geo import DISTANCE_MODEL, bounding_box, haversine_m
from ..timeutil import iso, utcnow

# A reservation blocks a space if it overlaps the period and is still active.
BLOCKING = """
    EXISTS (SELECT 1 FROM reservations r
             WHERE r.space_id = s.id
               AND r.period && tstzrange(%s::timestamptz, %s::timestamptz, '[)')
               AND (r.status = 'CONFIRMED' OR (r.status = 'HELD' AND r.hold_expires_at > now())))
"""


def _money(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


def nearby(
    conn,
    *,
    lat: float,
    lon: float,
    observed_at: datetime,
    accuracy_m: float | None,
    radius_m: int,
    start: datetime,
    end: datetime,
    limit: int,
) -> dict:
    now = utcnow()
    lat_min, lat_max, lon_min, lon_max = bounding_box(lat, lon, radius_m)
    rows = conn.execute(
        f"""
        WITH available AS (
            SELECT s.facility_id, s.price_per_hour
              FROM parking_spaces s
             WHERE s.is_active AND NOT {BLOCKING}
        )
        SELECT f.id, f.name, f.address, f.latitude, f.longitude, f.updated_at,
               count(*) AS free_spaces, min(a.price_per_hour) AS min_price
          FROM parking_facilities f
          JOIN available a ON a.facility_id = f.id
         WHERE f.is_active
           AND f.latitude  BETWEEN %s AND %s
           AND f.longitude BETWEEN %s AND %s
         GROUP BY f.id
        """,
        (start, end, lat_min, lat_max, lon_min, lon_max),
    ).fetchall()

    results = []
    for r in rows:
        distance = haversine_m(lat, lon, float(r["latitude"]), float(r["longitude"]))
        if distance > radius_m:
            continue
        results.append(
            {
                "facilityId": str(r["id"]),
                "name": r["name"],
                "address": r["address"],
                "lat": float(r["latitude"]),
                "lon": float(r["longitude"]),
                "distanceM": round(distance),
                # slide 8: inside the uncertainty circle the ranking is not meaningful
                "withinAccuracy": accuracy_m is not None and distance <= accuracy_m,
                "freeSpaces": r["free_spaces"],
                "minPricePerHour": _money(r["min_price"]),
            }
        )
    # ties: lower price, then name (M1 3.3)
    results.sort(key=lambda x: (x["distanceM"], x["minPricePerHour"], x["name"]))
    position_age = max(0, round((now - observed_at).total_seconds()))
    return {
        "query": {
            "position": {"lat": lat, "lon": lon, "accuracyM": accuracy_m, "observedAt": iso(observed_at)},
            "positionAgeS": position_age,
            "radiusM": radius_m,
            "period": {"from": iso(start), "to": iso(end)},
            "distanceModel": DISTANCE_MODEL,
        },
        "generatedAt": iso(now),
        "results": results[:limit],
    }


def facility_spaces(conn, facility_id, start: datetime, end: datetime) -> dict:
    facility = conn.execute(
        "SELECT * FROM parking_facilities WHERE id = %s AND is_active", (facility_id,)
    ).fetchone()
    if facility is None:
        raise ApiError(404, "FACILITY_NOT_FOUND", "Parking facility not found.")
    rows = conn.execute(
        f"""SELECT s.id, s.label, s.space_type, s.price_per_hour, NOT {BLOCKING} AS available
              FROM parking_spaces s
             WHERE s.facility_id = %s AND s.is_active
             ORDER BY s.label""",
        (start, end, facility_id),
    ).fetchall()
    return {
        "generatedAt": iso(utcnow()),
        "facility": {
            "facilityId": str(facility["id"]),
            "name": facility["name"],
            "address": facility["address"],
            "lat": float(facility["latitude"]),
            "lon": float(facility["longitude"]),
            "dataSource": facility["data_source"],
            "updatedAt": iso(facility["updated_at"]),
        },
        "period": {"from": iso(start), "to": iso(end)},
        "spaces": [
            {
                "spaceId": str(r["id"]),
                "label": r["label"],
                "type": r["space_type"],
                "pricePerHour": _money(r["price_per_hour"]),
                "available": r["available"],
            }
            for r in rows
        ],
    }


def free_alternatives(conn, facility_id, start: datetime, end: datetime, exclude_space_id, limit: int = 3) -> list:
    rows = conn.execute(
        f"""SELECT s.id, s.label, s.price_per_hour FROM parking_spaces s
             WHERE s.facility_id = %s AND s.is_active AND s.id <> %s AND NOT {BLOCKING}
             ORDER BY s.price_per_hour, s.label LIMIT %s""",
        (facility_id, exclude_space_id, start, end, limit),
    ).fetchall()
    return [{"spaceId": str(r["id"]), "label": r["label"], "pricePerHour": _money(r["price_per_hour"])} for r in rows]
