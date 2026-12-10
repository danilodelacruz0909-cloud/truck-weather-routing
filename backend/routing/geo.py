"""Small geometry helpers. Coordinates are (lat, lon) tuples in degrees."""
from __future__ import annotations

import math
from bisect import bisect_right

EARTH_RADIUS_MI = 3958.7613
METERS_PER_MILE = 1609.344

Point = tuple[float, float]


def haversine_mi(a: Point, b: Point) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_MI * math.asin(min(1.0, math.sqrt(h)))


def decode_polyline(encoded: str, precision: int = 5) -> list[Point]:
    """Decode a Google/OSRM encoded polyline into (lat, lon) points."""
    factor = 10**precision
    points: list[Point] = []
    index = lat = lon = 0
    length = len(encoded)
    while index < length:
        for is_lon in (False, True):
            shift = result = 0
            while True:
                byte = ord(encoded[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            delta = ~(result >> 1) if result & 1 else result >> 1
            if is_lon:
                lon += delta
            else:
                lat += delta
        points.append((lat / factor, lon / factor))
    return points


def cumulative(values: list[float]) -> list[float]:
    """Running total with a leading zero: [a, b] -> [0, a, a + b]."""
    out = [0.0]
    for v in values:
        out.append(out[-1] + v)
    return out


def lerp_point(a: Point, b: Point, t: float) -> Point:
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def locate(cum: list[float], target: float) -> tuple[int, float]:
    """Find the segment index and fraction where `target` falls in a cumulative array."""
    if target <= 0:
        return 0, 0.0
    if target >= cum[-1]:
        return len(cum) - 2, 1.0
    i = bisect_right(cum, target) - 1
    span = cum[i + 1] - cum[i]
    return i, ((target - cum[i]) / span if span > 0 else 0.0)


def interpolate(cum: list[float], values: list[float], target: float) -> float:
    """Linear interpolation of `values` (aligned with `cum`) at `target`."""
    i, t = locate(cum, target)
    return values[i] + (values[i + 1] - values[i]) * t


def simplify_indices(points: list[Point], tolerance_deg: float) -> list[int]:
    """Douglas-Peucker; returns the indices of the points to keep."""
    n = len(points)
    if n <= 2:
        return list(range(n))
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        first, last = stack.pop()
        if last - first < 2:
            continue
        a_lat, a_lon = points[first]
        b_lat, b_lon = points[last]
        k = math.cos(math.radians((a_lat + b_lat) / 2))
        dx, dy = (b_lon - a_lon) * k, b_lat - a_lat
        norm = math.hypot(dx, dy)
        worst, worst_index = 0.0, -1
        for i in range(first + 1, last):
            px, py = (points[i][1] - a_lon) * k, points[i][0] - a_lat
            dist = abs(px * dy - py * dx) / norm if norm else math.hypot(px, py)
            if dist > worst:
                worst, worst_index = dist, i
        if worst > tolerance_deg:
            keep[worst_index] = True
            stack.append((first, worst_index))
            stack.append((worst_index, last))
    return [i for i, flag in enumerate(keep) if flag]


def offset_point(origin: Point, bearing_deg: float, distance_mi: float) -> Point:
    """Destination point from `origin` along a bearing."""
    lat1, lon1 = math.radians(origin[0]), math.radians(origin[1])
    brg, d = math.radians(bearing_deg), distance_mi / EARTH_RADIUS_MI
    lat2 = math.asin(math.sin(lat1) * math.cos(d) + math.cos(lat1) * math.sin(d) * math.cos(brg))
    lon2 = lon1 + math.atan2(
        math.sin(brg) * math.sin(d) * math.cos(lat1),
        math.cos(d) - math.sin(lat1) * math.sin(lat2),
    )
    return (math.degrees(lat2), (math.degrees(lon2) + 540) % 360 - 180)


def bearing_deg(a: Point, b: Point) -> float:
    lat1, lat2 = math.radians(a[0]), math.radians(b[0])
    dlon = math.radians(b[1] - a[1])
    y = math.sin(dlon) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    return (math.degrees(math.atan2(y, x)) + 360) % 360
