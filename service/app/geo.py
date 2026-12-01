"""Distance model (M1, section 3.3): "nearest" = straight-line great-circle
distance (haversine) in metres between the reported position and the facility
coordinates. Not the street-network distance (listed as an extension)."""
from __future__ import annotations

import math

EARTH_RADIUS_M = 6_371_008.8      # mean Earth radius (IUGG)
METRES_PER_DEG_LAT = 111_320.0
DISTANCE_MODEL = "STRAIGHT_LINE_HAVERSINE"


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def bounding_box(lat: float, lon: float, radius_m: float) -> tuple[float, float, float, float]:
    """Cheap pre-filter for the SQL query (index on latitude, longitude); the exact
    haversine filter is applied afterwards. Slightly larger than the circle."""
    dlat = radius_m / METRES_PER_DEG_LAT
    cos_lat = max(math.cos(math.radians(lat)), 0.01)
    dlon = radius_m / (METRES_PER_DEG_LAT * cos_lat)
    return (max(-90.0, lat - dlat), min(90.0, lat + dlat), max(-180.0, lon - dlon), min(180.0, lon + dlon))
