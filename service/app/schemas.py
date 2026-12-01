"""Request bodies (camelCase JSON, as in api/openapi.yaml). Validation errors
become 422 VALIDATION_ERROR with a message per field."""
from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


class Body(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid", str_strip_whitespace=True)


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("must include a time-zone offset, e.g. 2026-12-01T09:00:00Z")
    return value


class RegisterRequest(Body):
    email: str = Field(max_length=254)
    password: str = Field(min_length=8, max_length=72)
    display_name: str = Field(alias="displayName", min_length=1, max_length=100)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        if not EMAIL_RE.match(v):
            raise ValueError("enter a valid e-mail address")
        return v

    @field_validator("password")
    @classmethod
    def _bcrypt_limit(cls, v: str) -> str:
        if len(v.encode("utf-8")) > 72:
            raise ValueError("at most 72 bytes")
        return v


class LoginRequest(Body):
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=200)


class HoldRequest(Body):
    space_id: UUID = Field(alias="spaceId")
    start_time: datetime = Field(alias="startTime")
    end_time: datetime = Field(alias="endTime")

    @field_validator("start_time", "end_time")
    @classmethod
    def _tz(cls, v: datetime) -> datetime:
        return _aware(v)


class PaymentRequest(Body):
    method: Literal["SIMULATED_CARD"] = "SIMULATED_CARD"
    simulate_outcome: Literal["SUCCESS", "DECLINE"] = Field("SUCCESS", alias="simulateOutcome")


class FacilityCreate(Body):
    name: str = Field(min_length=1, max_length=120)
    address: str = Field(min_length=1, max_length=255)
    latitude: Decimal = Field(ge=-90, le=90, max_digits=9, decimal_places=6)
    longitude: Decimal = Field(ge=-180, le=180, max_digits=9, decimal_places=6)


class SpaceCreate(Body):
    label: str = Field(min_length=1, max_length=20)
    space_type: Literal["STANDARD", "DISABLED", "EV"] = Field("STANDARD", alias="spaceType")
    price_per_hour: Decimal = Field(alias="pricePerHour", ge=0, max_digits=8, decimal_places=2)


class SpaceUpdate(Body):
    price_per_hour: Optional[Decimal] = Field(None, alias="pricePerHour", ge=0, max_digits=8, decimal_places=2)
    is_active: Optional[bool] = Field(None, alias="isActive")
    version: int = Field(ge=1)
