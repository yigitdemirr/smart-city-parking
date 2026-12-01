from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .errors import validation_error

MAX_PERIOD = timedelta(hours=24)          # M1 schema: at most 24 h
MAX_ADVANCE = timedelta(days=30)          # how far ahead a period may start
START_GRACE = timedelta(minutes=15)       # a period may start slightly in the past


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime | None) -> str | None:
    """UTC ISO-8601 with 'Z' (M1: times are UTC on output)."""
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def validate_period(start: datetime, end: datetime, now: datetime | None = None) -> None:
    """Rules for a reservation / search period; raises 422 VALIDATION_ERROR."""
    now = now or utcnow()
    fields: dict[str, str] = {}
    if start.tzinfo is None:
        fields["startTime"] = "Must include a time-zone offset, e.g. 2026-12-01T09:00:00Z."
    if end.tzinfo is None:
        fields["endTime"] = "Must include a time-zone offset, e.g. 2026-12-01T11:00:00Z."
    if fields:
        raise validation_error(fields)
    if end <= start:
        fields["endTime"] = "Must be later than startTime."
    elif end - start > MAX_PERIOD:
        fields["endTime"] = "A reservation can last at most 24 hours."
    if start < now - START_GRACE:
        fields["startTime"] = "Must not be in the past."
    elif start > now + MAX_ADVANCE:
        fields["startTime"] = "Can be at most 30 days ahead."
    if fields:
        raise validation_error(fields)
