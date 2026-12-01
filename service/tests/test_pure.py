"""Tests without a database: distance model, period rules, request models."""
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.errors import ApiError
from app.geo import bounding_box, haversine_m
from app.schemas import HoldRequest, RegisterRequest, SpaceUpdate
from app.services.operations import request_hash
from app.timeutil import iso, validate_period

NOW = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)


def test_haversine_matches_m1_example():
    # M1 report: position 51.7700, 19.4600 -> Łódź Fabryczna about 622 m
    assert round(haversine_m(51.77, 19.46, 51.769, 19.4689)) == 622
    assert haversine_m(51.77, 19.46, 51.77, 19.46) == 0


def test_bounding_box_contains_circle():
    lat_min, lat_max, lon_min, lon_max = bounding_box(51.77, 19.46, 1000)
    assert haversine_m(51.77, 19.46, lat_max, 19.46) == pytest.approx(1000, rel=0.01)
    assert haversine_m(51.77, 19.46, 51.77, lon_max) == pytest.approx(1000, rel=0.01)


def test_period_rules():
    validate_period(NOW + timedelta(hours=1), NOW + timedelta(hours=3), now=NOW)
    for start, end, field in [
        (NOW + timedelta(hours=3), NOW + timedelta(hours=1), "endTime"),
        (NOW, NOW + timedelta(hours=25), "endTime"),
        (NOW - timedelta(hours=1), NOW + timedelta(hours=1), "startTime"),
        (NOW + timedelta(days=31), NOW + timedelta(days=31, hours=1), "startTime"),
    ]:
        with pytest.raises(ApiError) as e:
            validate_period(start, end, now=NOW)
        assert e.value.status == 422 and field in e.value.details["fields"]


def test_iso_is_utc_z():
    assert iso(datetime(2026, 12, 1, 10, 0, tzinfo=timezone(timedelta(hours=1)))) == "2026-12-01T09:00:00Z"


def test_request_hash_is_canonical():
    a = request_hash("POST", "/reservations", {"b": 1, "a": 2})
    b = request_hash("post", "/reservations", {"a": 2, "b": 1})
    assert a == b and len(a) == 64
    assert a != request_hash("POST", "/reservations", {"a": 2, "b": 2})


def test_hold_request_requires_timezone_and_uuid():
    ok = HoldRequest.model_validate({"spaceId": "5f2a0000-0000-0000-0000-000000000000",
                                     "startTime": "2026-12-01T09:00:00Z", "endTime": "2026-12-01T11:00:00Z"})
    assert ok.start_time.tzinfo is not None
    with pytest.raises(ValidationError):
        HoldRequest.model_validate({"spaceId": "x", "startTime": "2026-12-01T09:00:00", "endTime": "2026-12-01T11:00:00Z"})


def test_register_request_rules():
    with pytest.raises(ValidationError) as e:
        RegisterRequest.model_validate({"email": "bad", "password": "short", "displayName": ""})
    assert {err["loc"][0] for err in e.value.errors()} == {"email", "password", "displayName"}
    with pytest.raises(ValidationError):  # 72-byte bcrypt limit with multi-byte characters
        RegisterRequest.model_validate({"email": "a@b.pl", "password": "ż" * 40, "displayName": "A"})


def test_space_update_needs_version():
    with pytest.raises(ValidationError):
        SpaceUpdate.model_validate({"pricePerHour": 4.5})
    assert SpaceUpdate.model_validate({"isActive": False, "version": 2}).is_active is False
