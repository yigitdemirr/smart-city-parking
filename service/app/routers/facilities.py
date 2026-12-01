from datetime import datetime
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from ..deps import current_user, get_conn
from ..errors import validation_error
from ..services import search
from ..timeutil import utcnow, validate_period

router = APIRouter(prefix="/facilities", tags=["search"])


@router.get("/nearby")
def nearby(
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
    observed_at: datetime = Query(..., alias="observedAt"),
    accuracy_m: Optional[float] = Query(None, alias="accuracyM", ge=0, le=10000),
    radius_m: int = Query(1000, alias="radiusM", ge=50, le=5000),
    start: datetime = Query(..., alias="from"),
    end: datetime = Query(..., alias="to"),
    limit: int = Query(10, ge=1, le=50),
    _user=Depends(current_user),
    conn=Depends(get_conn),
):
    """F4 – location-dependent query. The position is used only for this answer
    and is not stored (N7)."""
    if observed_at.tzinfo is None:
        raise validation_error({"observedAt": "Must include a time-zone offset."})
    if (observed_at - utcnow()).total_seconds() > 60:
        raise validation_error({"observedAt": "Position time is in the future - check the device clock."})
    validate_period(start, end)
    return search.nearby(
        conn, lat=lat, lon=lon, observed_at=observed_at, accuracy_m=accuracy_m,
        radius_m=radius_m, start=start, end=end, limit=limit,
    )


@router.get("/{facility_id}/spaces")
def spaces(
    facility_id: UUID,
    start: datetime = Query(..., alias="from"),
    end: datetime = Query(..., alias="to"),
    _user=Depends(current_user),
    conn=Depends(get_conn),
):
    """F5 – spaces with availability for the period (authoritative only at generatedAt)."""
    validate_period(start, end)
    return search.facility_spaces(conn, facility_id, start, end)
