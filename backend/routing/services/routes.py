"""Route options from OSRM, with travel times adjusted for a truck.

OSRM's public profile is for cars and often returns fewer than three
alternatives on long trips. Two adjustments are made here:

* Truck time: each road segment is driven at the car speed capped at
  TRUCK_MAX_SPEED_MPH, which gives realistic checkpoint ETAs.
* Three options: when OSRM returns fewer, extra routes are forced through
  via points offset to either side of the fastest route, and kept only if they
  are a different road and not an unreasonable detour.
"""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass

from django.conf import settings
from django.core.cache import cache

from .. import geo
from .http import UpstreamError, get_json

log = logging.getLogger(__name__)

WANTED_ROUTES = 3
MAX_DETOUR_RATIO = 1.6  # an alternative may take at most 60% longer than the fastest
MAX_OVERLAP = 0.8  # share of a forced alternative allowed to follow an accepted route
# OSRM's own alternatives are already meaningfully different, so only drop near-copies.
MAX_OVERLAP_NATIVE = 0.95
# (position along the fastest route, sideways offset as a share of trip length),
# nearest first so the smallest workable detour wins.
VIA_CANDIDATES = (
    (0.5, 0.1), (0.5, -0.1), (0.5, 0.18), (0.5, -0.18),
    (0.33, 0.25), (0.67, -0.25), (0.5, 0.35), (0.5, -0.35),
)
VIA_BATCH = 4  # forced routes requested at once
# Time limits, so a slow routing server gives fewer options instead of a hung request.
ROUTE_TIMEOUT_S = 25.0  # the main request
VIA_TIMEOUT_S = 12.0  # each forced alternative
ALTERNATIVES_BUDGET_S = 18.0  # all forced alternatives together


@dataclass
class Route:
    coords: list[geo.Point]
    cum_mi: list[float]  # distance from the origin at each coordinate
    cum_s: list[float]  # truck travel time from the origin at each coordinate

    @property
    def distance_mi(self) -> float:
        return self.cum_mi[-1]

    @property
    def duration_s(self) -> float:
        return self.cum_s[-1]

    def point_at_mile(self, mile: float) -> geo.Point:
        i, t = geo.locate(self.cum_mi, mile)
        return geo.lerp_point(self.coords[i], self.coords[i + 1], t)

    def seconds_at_mile(self, mile: float) -> float:
        return geo.interpolate(self.cum_mi, self.cum_s, mile)

    def mile_at_seconds(self, seconds: float) -> float:
        return geo.interpolate(self.cum_s, self.cum_mi, seconds)


def spur_bounds(coords: list[geo.Point], turn: int) -> tuple[int, int] | None:
    """Find the detour loop around index `turn`.

    Forcing a route through a via point can make it leave the main road, touch
    the point and come back to where it left. Returns (a, b) with coords[a] and
    coords[b] the same road node, a before the turn and b after it, enclosing
    the largest such loop. Cutting coords[a+1..b] leaves a continuous route.

    Only identical nodes match, so the two carriageways of a divided highway
    (separate roads a few metres apart) are never joined.
    """
    after = {point: index for index, point in enumerate(coords) if index > turn}
    for a in range(turn + 1):
        b = after.get(coords[a])
        if b is not None:
            return a, b
    return None


def _build_route(raw: dict, via: geo.Point | None = None) -> Route:
    coords = geo.decode_polyline(raw["geometry"])
    if len(coords) < 2:
        raise UpstreamError("Routing returned an empty route.")
    seg_m: list[float] = []
    seg_s: list[float] = []
    for leg in raw.get("legs", []):
        annotation = leg.get("annotation") or {}
        seg_m.extend(annotation.get("distance", []))
        seg_s.extend(annotation.get("duration", []))
    if len(seg_m) != len(coords) - 1 or len(seg_s) != len(seg_m):
        # Per-segment data missing: fall back to geometry and the average speed.
        seg_mi = [geo.haversine_mi(a, b) for a, b in zip(coords, coords[1:])]
        total = sum(seg_mi) or 1.0
        seg_s = [raw["duration"] * d / total for d in seg_mi]
    else:
        seg_mi = [m / geo.METERS_PER_MILE for m in seg_m]
    if via is not None:
        turn = min(range(len(coords)), key=lambda i: geo.haversine_mi(coords[i], via))
        spur = spur_bounds(coords, turn)
        if spur:
            a, b = spur
            coords = coords[: a + 1] + coords[b + 1 :]
            seg_mi = seg_mi[:a] + seg_mi[b:]
            seg_s = seg_s[:a] + seg_s[b:]
    min_s_per_mi = 3600.0 / settings.TRUCK_MAX_SPEED_MPH
    truck_s = [max(s, mi * min_s_per_mi) for s, mi in zip(seg_s, seg_mi)]
    return Route(coords, geo.cumulative(seg_mi), geo.cumulative(truck_s))


def _request(points: list[geo.Point], alternatives: bool, timeout: float = ROUTE_TIMEOUT_S) -> list[Route]:
    path = ";".join(f"{lon:.5f},{lat:.5f}" for lat, lon in points)
    data = get_json(
        f"{settings.OSRM_BASE_URL}/route/v1/driving/{path}",
        {
            "alternatives": WANTED_ROUTES if alternatives else "false",
            "overview": "full",
            "geometries": "polyline",
            "annotations": "distance,duration",
            "continue_straight": "true",
        },
        "Routing",
        timeout=timeout,
    )
    if data.get("code") != "Ok" or not data.get("routes"):
        raise UpstreamError("No drivable route was found between these places.")
    via = None
    if len(points) == 3:  # origin, via point, destination
        lon, lat = data["waypoints"][1]["location"]
        via = (lat, lon)
    return [_build_route(raw, via) for raw in data["routes"]]


def _cells(route: Route, spacing_mi: float) -> list[tuple[int, int]]:
    """Coarse grid cells (about 2 miles) the route passes through."""
    steps = max(2, int(route.distance_mi / spacing_mi))
    cells = []
    for k in range(steps + 1):
        lat, lon = route.point_at_mile(route.distance_mi * k / steps)
        cells.append((round(lat / 0.03), round(lon / 0.03)))
    return cells


def overlap(candidate: Route, accepted: Route) -> float:
    """Share of `candidate` that runs along `accepted` (0 to 1)."""
    spacing = max(1.0, min(candidate.distance_mi, accepted.distance_mi) / 300)
    near = set()
    for r, c in _cells(accepted, spacing):
        near.update((r + dr, c + dc) for dr in (-1, 0, 1) for dc in (-1, 0, 1))
    sample = _cells(candidate, spacing)
    return sum(cell in near for cell in sample) / len(sample)


def _is_distinct(candidate: Route, accepted: list[Route], limit: float = MAX_OVERLAP) -> bool:
    return all(overlap(candidate, route) < limit for route in accepted)


def _via_points(best: Route) -> list[geo.Point]:
    start, end = best.coords[0], best.coords[-1]
    span = geo.haversine_mi(start, end)
    heading = geo.bearing_deg(start, end)
    points = []
    for position, offset in VIA_CANDIDATES:
        anchor = best.point_at_mile(best.distance_mi * position)
        side = heading + (90 if offset > 0 else -90)
        points.append(geo.offset_point(anchor, side, span * abs(offset)))
    return points


def _try_via(start: geo.Point, via: geo.Point, end: geo.Point) -> Route | None:
    try:
        return _request([start, via, end], alternatives=False, timeout=VIA_TIMEOUT_S)[0]
    except UpstreamError as exc:
        log.info("via-point route skipped: %s", exc)
        return None


def _forced_alternatives(origin: geo.Point, destination: geo.Point, routes: list[Route]) -> None:
    """Add forced routes to `routes` until there are three or the time budget is spent."""
    best = routes[0]
    vias = _via_points(best)
    deadline = time.monotonic() + ALTERNATIVES_BUDGET_S
    pool = ThreadPoolExecutor(max_workers=VIA_BATCH)
    try:
        for i in range(0, len(vias), VIA_BATCH):
            remaining = deadline - time.monotonic()
            if remaining <= 0 or len(routes) >= WANTED_ROUTES:
                break
            futures = [pool.submit(_try_via, origin, via, destination) for via in vias[i : i + VIA_BATCH]]
            wait(futures, timeout=remaining)
            for future in futures:  # candidate order: smallest detours first
                route = future.result() if future.done() else None
                if (
                    route is not None
                    and len(routes) < WANTED_ROUTES
                    and route.duration_s <= best.duration_s * MAX_DETOUR_RATIO
                    and _is_distinct(route, routes)
                ):
                    routes.append(route)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)  # never wait for stragglers


def find_routes(origin: geo.Point, destination: geo.Point) -> list[Route]:
    """Up to three distinct routes, fastest first."""
    key = "routes:" + ":".join(f"{v:.4f}" for v in (*origin, *destination))
    cached = cache.get(key)
    if cached is not None:
        return cached

    routes: list[Route] = []
    for route in sorted(_request([origin, destination], alternatives=True), key=lambda r: r.duration_s):
        if not routes or _is_distinct(route, routes, MAX_OVERLAP_NATIVE):
            routes.append(route)

    if len(routes) < WANTED_ROUTES:
        _forced_alternatives(origin, destination, routes)

    routes.sort(key=lambda r: r.duration_s)
    # A full set is kept for an hour. A short set is retried soon, in case the
    # routing server was only slow.
    cache.set(key, routes, 3600 if len(routes) >= WANTED_ROUTES else 120)
    return routes
