"""Builds the trip plan: routes, checkpoints, weather risk and recommendation."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from django.conf import settings

from . import geo, ranking, risk
from .services import routes as routing
from .services import weather

LEVEL_KEYS = [level.name.lower() for level in risk.Risk]  # low ... no_travel
UNKNOWN = "unknown"  # no forecast available for the arrival time
TIMELINE_HOURS = 48
TIMELINE_STEP_MIN = 15


@dataclass(frozen=True)
class TripRequest:
    origin: geo.Point
    destination: geo.Point
    departure: datetime  # timezone-aware
    load_lb: float
    interval_mi: int
    relay_id: str = ""  # identifies forecasts relayed by this visitor's browser


def checkpoint_miles(distance_mi: float, interval_mi: float) -> list[float]:
    """Origin, every `interval_mi` along the route, and the destination."""
    miles = [0.0]
    step = 1
    while step * interval_mi < distance_mi - 0.5:
        miles.append(step * interval_mi)
        step += 1
    miles.append(distance_mi)
    return miles


def choose_interval(distances_mi: list[float], requested: int) -> int:
    """Widen the interval if a very long trip would exceed the weather budget."""
    options = [i for i in settings.ALLOWED_INTERVALS_MI if i >= requested] + [100, 200]
    for interval in options:
        total = sum(len(checkpoint_miles(d, interval)) for d in distances_mi)
        if total <= settings.MAX_WEATHER_POINTS:
            return interval
    return options[-1]


def owned_stretches(miles: list[float]) -> list[tuple[float, float]]:
    """The part of the route each checkpoint stands for.

    A checkpoint represents the road from halfway back to the previous
    checkpoint to halfway on to the next one, so the stretches cover the route
    exactly once.
    """
    edges = [miles[0]] + [(a + b) / 2 for a, b in zip(miles, miles[1:])] + [miles[-1]]
    return list(zip(edges, edges[1:]))


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _checkpoint(index, mile, stretch, point, eta, sample, load_lb) -> dict:
    data = {
        "index": index,
        "mile": round(mile, 1),
        "from_mi": round(stretch[0], 2),
        "to_mi": round(stretch[1], 2),
        "lat": round(point[0], 5),
        "lon": round(point[1], 5),
        "eta": _iso(eta),
        "level": UNKNOWN,
        "weather": None,
        "detail": None,
    }
    if sample is None:
        return data
    result = risk.assess(sample.wind_mph, sample.rain_in_hr, sample.snow_in_hr, load_lb)
    data["level"] = result.risk.name.lower()
    data["weather"] = {
        "wind_mph": round(sample.wind_mph, 1),
        "gust_mph": None if sample.gust_mph is None else round(sample.gust_mph, 1),
        "rain_in_hr": round(sample.rain_in_hr, 3),
        "snow_in_hr": round(sample.snow_in_hr, 2),
        "temp_f": None if sample.temp_f is None else round(sample.temp_f),
    }
    data["detail"] = {
        "wind": result.wind.name.lower(),
        "rain": result.rain.name.lower(),
        "snow": result.snow.name.lower(),
        "drivers": result.drivers,
        "load_rule": result.load_rule,
    }
    return data


def summarize(checkpoints: list[dict]) -> dict:
    """Miles at each risk level and the mile-weighted average risk (0 to 4)."""
    miles = {key: 0.0 for key in [*LEVEL_KEYS, UNKNOWN]}
    for cp in checkpoints:
        miles[cp["level"]] += cp["to_mi"] - cp["from_mi"]
    known = sum(miles[key] for key in LEVEL_KEYS)
    weighted = sum(miles[key] * score for score, key in enumerate(LEVEL_KEYS))
    worst = max((LEVEL_KEYS.index(cp["level"]) for cp in checkpoints if cp["level"] != UNKNOWN), default=None)
    return {
        "miles": {key: round(value, 1) for key, value in miles.items()},
        "average_risk": round(weighted / known, 2) if known else None,
        "worst_level": UNKNOWN if worst is None else LEVEL_KEYS[worst],
    }


def _display_geometry(route: routing.Route) -> tuple[list[geo.Point], list[float]]:
    """Simplified line for the map, with the mile position of each kept point."""
    tolerance = min(0.0005, max(0.0001, route.distance_mi * 1e-6))  # about 10-50 m
    keep = geo.simplify_indices(route.coords, tolerance)
    return [route.coords[i] for i in keep], [route.cum_mi[i] for i in keep]


def _lonlat(point: geo.Point) -> list[float]:
    return [round(point[1], 5), round(point[0], 5)]


def risk_segments(route: routing.Route, checkpoints: list[dict]) -> list[dict]:
    """Route line cut into pieces of constant risk level, for colouring on the map."""
    points, miles = _display_geometry(route)
    merged: list[list] = []  # [level, from_mi, to_mi]
    for cp in checkpoints:
        if merged and merged[-1][0] == cp["level"]:
            merged[-1][2] = cp["to_mi"]
        else:
            merged.append([cp["level"], cp["from_mi"], cp["to_mi"]])
    segments, cursor = [], 0
    for level, start, end in merged:
        line = [_lonlat(route.point_at_mile(start))]
        while cursor < len(miles) and miles[cursor] <= start:
            cursor += 1
        while cursor < len(miles) and miles[cursor] < end:
            line.append(_lonlat(points[cursor]))
            cursor += 1
        line.append(_lonlat(route.point_at_mile(end)))
        segments.append({"level": level, "from_mi": start, "to_mi": end, "coords": line})
    return segments


def _timeline(route: routing.Route) -> dict:
    """Truck position every 15 minutes after departure, ending with the arrival."""
    positions = []
    for step in range(TIMELINE_HOURS * 60 // TIMELINE_STEP_MIN + 1):
        seconds = step * TIMELINE_STEP_MIN * 60
        if seconds >= route.duration_s:
            positions.append(_lonlat(route.coords[-1]))
            break
        positions.append(_lonlat(route.point_at_mile(route.mile_at_seconds(seconds))))
    return {"step_min": TIMELINE_STEP_MIN, "positions": positions}


def plan_trip(request: TripRequest) -> dict:
    routes = routing.find_routes(request.origin, request.destination)
    interval = choose_interval([r.distance_mi for r in routes], request.interval_mi)

    # One weather request for the checkpoints of every route.
    per_route_miles = [checkpoint_miles(r.distance_mi, interval) for r in routes]
    points = [r.point_at_mile(m) for r, miles in zip(routes, per_route_miles) for m in miles]
    last_arrival = request.departure + timedelta(seconds=max(r.duration_s for r in routes))
    forecasts = iter(
        weather.fetch(points, request.departure, last_arrival + timedelta(hours=1), request.relay_id)
    )

    results = []
    for number, (route, miles) in enumerate(zip(routes, per_route_miles)):
        checkpoints = []
        for index, (mile, stretch) in enumerate(zip(miles, owned_stretches(miles))):
            eta = request.departure + timedelta(seconds=route.seconds_at_mile(mile))
            hourly = next(forecasts)
            sample = hourly.at(eta.timestamp()) if hourly else None
            checkpoints.append(
                _checkpoint(index, mile, stretch, route.point_at_mile(mile), eta, sample, request.load_lb)
            )
        route_id = "ABC"[number]
        results.append(
            {
                "id": route_id,
                "name": f"Route {route_id}",
                "distance_mi": round(route.distance_mi, 1),
                "duration_s": round(route.duration_s),
                "arrival": _iso(request.departure + timedelta(seconds=route.duration_s)),
                "summary": summarize(checkpoints),
                "checkpoints": checkpoints,
                "segments": risk_segments(route, checkpoints),
                "timeline": _timeline(route),
            }
        )

    stats = [
        ranking.RouteStats(
            route_id=r["id"],
            no_travel_mi=r["summary"]["miles"]["no_travel"],
            severe_mi=r["summary"]["miles"]["severe"],
            high_mi=r["summary"]["miles"]["high"],
            # A route with no forecast at all cannot be called low risk.
            average_risk=r["summary"]["average_risk"] if r["summary"]["average_risk"] is not None else 4.0,
            duration_s=r["duration_s"],
        )
        for r in results
    ]
    ranked = ranking.rank(stats)
    names = {r["id"]: r["name"] for r in results}
    for position, entry in enumerate(ranked, start=1):
        next(r for r in results if r["id"] == entry.route_id)["rank"] = position
    best = next(r for r in results if r["id"] == ranked[0].route_id)

    notices = []
    if interval != request.interval_mi:
        notices.append(
            f"This trip is long, so weather is sampled every {interval} miles instead of "
            f"{request.interval_mi} to stay within the weather provider's limits."
        )
    if len(routes) < routing.WANTED_ROUTES:
        notices.append(
            f"Only {len(routes)} distinct route{'s exist' if len(routes) > 1 else ' exists'} "
            "for this trip without an unreasonable detour."
        )
    if any(r["summary"]["miles"][UNKNOWN] > 0 for r in results):
        notices.append(
            "Part of this trip is beyond the available forecast. Those miles are shown as "
            "unknown and are left out of the risk averages."
        )
    if best["summary"]["miles"]["no_travel"] > 0:
        notices.append(
            "Every route has No Travel conditions at this departure time. Consider leaving later."
        )

    return {
        "departure": _iso(request.departure),
        "load_lb": request.load_lb,
        "interval_mi": interval,
        "recommended_id": best["id"],
        "recommendation_reason": ranking.explain(ranked, names),
        "notices": notices,
        "routes": results,
    }
