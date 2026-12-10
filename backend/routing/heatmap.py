"""Weather grid along the trip corridor for the 0-48 hour heatmap.

A regular lat/lon grid is laid over the bounding box of all routes. Only the
nodes close to a route are fetched and sent; the frontend interpolates between
them. Each node carries a 0-4 risk score per hour for wind, rain, snow and the
overall risk, using the same thresholds as the checkpoints.
"""
from __future__ import annotations

import math
from datetime import timedelta, timezone

from django.conf import settings

from . import geo, risk
from .planner import TIMELINE_HOURS, TripRequest
from .services import routes as routing
from .services import weather

MIN_STEP_DEG = 0.1
CORRIDOR_MI = 35.0
MILES_PER_DEG_LAT = 69.0
NO_DATA = -1


def _corridor_nodes(routes, south, west, step_lat, step_lon, rows, cols, radius_mi) -> set[int]:
    """Indices (row * cols + col) of grid nodes within `radius_mi` of any route."""
    nodes: set[int] = set()
    reach_lat = radius_mi / MILES_PER_DEG_LAT
    for route in routes:
        samples = max(2, int(route.distance_mi / max(2.0, radius_mi / 4)))
        for k in range(samples + 1):
            lat, lon = route.point_at_mile(route.distance_mi * k / samples)
            reach_lon = reach_lat / max(0.2, math.cos(math.radians(lat)))
            r0 = max(0, math.ceil((lat - reach_lat - south) / step_lat))
            r1 = min(rows - 1, math.floor((lat + reach_lat - south) / step_lat))
            c0 = max(0, math.ceil((lon - reach_lon - west) / step_lon))
            c1 = min(cols - 1, math.floor((lon + reach_lon - west) / step_lon))
            for r in range(r0, r1 + 1):
                for c in range(c0, c1 + 1):
                    node = (south + r * step_lat, west + c * step_lon)
                    if geo.haversine_mi((lat, lon), node) <= radius_mi:
                        nodes.add(r * cols + c)
    return nodes


def _fill_gaps(nodes: set[int], rows: int, cols: int) -> set[int]:
    """Add nodes that sit between two corridor nodes, so close routes share one field."""
    filled = set(nodes)
    for r in range(rows):
        for c in range(cols):
            n = r * cols + c
            if n in nodes:
                continue
            across = 0 < c < cols - 1 and n - 1 in nodes and n + 1 in nodes
            along = 0 < r < rows - 1 and n - cols in nodes and n + cols in nodes
            if across or along:
                filled.add(n)
    return filled


def build_grid(routes: list[routing.Route]) -> dict:
    """Pick the finest grid that keeps the corridor under MAX_HEATMAP_NODES nodes."""
    lats = [p[0] for r in routes for p in r.coords]
    lons = [p[1] for r in routes for p in r.coords]
    mid_lat = (min(lats) + max(lats)) / 2
    lon_stretch = 1 / max(0.2, math.cos(math.radians(mid_lat)))
    step = MIN_STEP_DEG
    while True:
        radius = max(CORRIDOR_MI, step * MILES_PER_DEG_LAT * 1.5)
        # Two spare rings of nodes, so the field fades out before the grid edge.
        pad = radius / MILES_PER_DEG_LAT + 2 * step
        step_lat, step_lon = step, step * lon_stretch
        south, west = min(lats) - pad, min(lons) - pad * lon_stretch
        rows = math.ceil((max(lats) + pad - south) / step_lat) + 1
        cols = math.ceil((max(lons) + pad * lon_stretch - west) / step_lon) + 1
        nodes = _corridor_nodes(routes, south, west, step_lat, step_lon, rows, cols, radius)
        nodes = _fill_gaps(nodes, rows, cols)
        if len(nodes) <= settings.MAX_HEATMAP_NODES:
            break
        step *= 1.25
    return {
        "south": south,
        "west": west,
        "step_lat": step_lat,
        "step_lon": step_lon,
        "rows": rows,
        "cols": cols,
        "nodes": sorted(nodes),
    }


def _quantize(score: float) -> int:
    return round(score * 10)  # 0-40, one decimal of the 0-4 scale


def build_heatmap(request: TripRequest) -> dict:
    routes = routing.find_routes(request.origin, request.destination)
    grid = build_grid(routes)
    points = [
        (grid["south"] + (n // grid["cols"]) * grid["step_lat"], grid["west"] + (n % grid["cols"]) * grid["step_lon"])
        for n in grid["nodes"]
    ]
    start = request.departure.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
    end = start + timedelta(hours=TIMELINE_HOURS)
    forecasts = weather.fetch(points, start, end, request.relay_id)

    layers = {name: [] for name in ("risk", "wind", "rain", "snow")}
    for hour in range(TIMELINE_HOURS + 1):
        ts = (start + timedelta(hours=hour)).timestamp()
        frame = {name: [] for name in layers}
        for hourly in forecasts:
            sample = hourly.at(ts) if hourly else None
            if sample is None:
                for name in frame:
                    frame[name].append(NO_DATA)
                continue
            wind = risk.wind_score(sample.wind_mph, request.load_lb)
            rain = risk.rain_score(sample.rain_in_hr)
            snow = risk.snow_score(sample.snow_in_hr)
            frame["wind"].append(_quantize(wind))
            frame["rain"].append(_quantize(rain))
            frame["snow"].append(_quantize(snow))
            frame["risk"].append(_quantize(max(wind, rain, snow)))
        for name in layers:
            layers[name].append(frame[name])

    return {
        "grid": {
            **{k: round(grid[k], 5) for k in ("south", "west", "step_lat", "step_lon")},
            "rows": grid["rows"],
            "cols": grid["cols"],
            "nodes": grid["nodes"],
        },
        "start": start.isoformat().replace("+00:00", "Z"),
        "hours": TIMELINE_HOURS,
        "scale": 10,
        "layers": layers,
    }
