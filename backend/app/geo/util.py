"""Geometry helpers that do not need a database round trip.

Anything requiring a spatial index or a PostGIS predicate lives in
app/geo/queries.py; this module is pure maths so it can be unit tested and used
during seeding before any row exists.
"""

from __future__ import annotations

import hashlib
import math
import uuid

from shapely.geometry import LineString, MultiLineString, Point
from shapely.geometry.base import BaseGeometry

#: Metres per degree of latitude. Longitude is scaled by cos(lat) at use.
_M_PER_DEG_LAT = 111_320.0


def deg_per_metre(lat: float) -> tuple[float, float]:
    """Degrees of (latitude, longitude) corresponding to one metre at `lat`."""
    lat_deg = 1.0 / _M_PER_DEG_LAT
    lng_deg = 1.0 / (_M_PER_DEG_LAT * max(math.cos(math.radians(lat)), 1e-6))
    return lat_deg, lng_deg


def longest_line(geom: BaseGeometry) -> LineString:
    """A single LineString from a possibly multi-part road geometry."""
    if isinstance(geom, LineString):
        return geom
    if isinstance(geom, MultiLineString):
        return max(geom.geoms, key=lambda g: g.length)
    raise TypeError(f"Expected a line geometry, got {geom.geom_type}")


def point_along(geom: BaseGeometry, at: float, offset_m: float = 0.0) -> Point:
    """A point `at` (0-1) along a road, pushed `offset_m` off the centreline.

    The offset matters for seeding: reports filed from the pavement should not
    land exactly on the road centreline, or every distance measurement in the
    demo is suspiciously round.
    """
    line = longest_line(geom)
    base = line.interpolate(max(0.0, min(1.0, at)), normalized=True)
    if not offset_m:
        return Point(base.x, base.y)

    # Perpendicular to the local heading, so the offset follows the road.
    delta = 0.001
    ahead = line.interpolate(min(1.0, max(0.0, at) + delta), normalized=True)
    dx, dy = ahead.x - base.x, ahead.y - base.y
    length = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / length, dx / length

    lat_deg, lng_deg = deg_per_metre(base.y)
    return Point(base.x + nx * offset_m * lng_deg, base.y + ny * offset_m * lat_deg)


def jitter(point: Point, metres: float, seed: str) -> Point:
    """Deterministic scatter, so seeded reports do not stack on one pixel."""
    digest = hashlib.sha256(seed.encode()).digest()
    angle = (digest[0] / 255.0) * 2 * math.pi
    radius = (digest[1] / 255.0) * metres
    lat_deg, lng_deg = deg_per_metre(point.y)
    return Point(
        point.x + math.cos(angle) * radius * lng_deg,
        point.y + math.sin(angle) * radius * lat_deg,
    )


def fuzz_for_public(
    lat: float, lng: float, metres: int, key: uuid.UUID | str
) -> tuple[float, float]:
    """Blur a report's location for public display.

    The precise coordinate stays internal for staff, clustering and snap-to-node;
    only this version is ever published. Keyed on the report id so the displayed
    position is stable - a point that wanders between page loads looks broken,
    and re-randomising on every read would let an observer average the samples
    back to the true location.
    """
    digest = hashlib.sha256(str(key).encode()).digest()
    angle = (digest[0] / 255.0) * 2 * math.pi
    radius = (0.4 + 0.6 * (digest[1] / 255.0)) * metres
    lat_deg, lng_deg = deg_per_metre(lat)
    return (
        lat + math.sin(angle) * radius * lat_deg,
        lng + math.cos(angle) * radius * lng_deg,
    )


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in metres. For assertions and display, not queries."""
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))
