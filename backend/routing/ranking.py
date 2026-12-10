"""Route recommendation.

Order of preference from the brief:
  1. fewest Severe miles   2. fewest High miles
  3. lowest average risk   4. shortest travel time

Two additions the brief leaves open:
  * No Travel miles are compared first. A route the truck must not drive can
    never beat one it can.
  * Average risks within a quarter of a risk level count as equal, so routes
    with practically the same weather are separated by travel time. Without
    this, a difference of a few hundredths could send the driver on a route
    that is hours longer.
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import groupby

AVERAGE_RISK_TOLERANCE = 0.25  # on the 0 (Low) to 4 (No Travel) scale


@dataclass(frozen=True)
class RouteStats:
    route_id: str
    no_travel_mi: float
    severe_mi: float
    high_mi: float
    average_risk: float
    duration_s: float


CRITERIA = (
    ("no_travel_mi", "No Travel miles"),
    ("severe_mi", "Severe miles"),
    ("high_mi", "High miles"),
    ("average_risk", "average risk"),
    ("duration_s", "travel time"),
)


def _miles_key(stats: RouteStats) -> tuple[int, int, int]:
    return (round(stats.no_travel_mi), round(stats.severe_mi), round(stats.high_mi))


def _minutes(stats: RouteStats) -> int:
    return round(stats.duration_s / 60)


def rank(routes: list[RouteStats]) -> list[RouteStats]:
    """Best route first. Ties keep the input order."""
    ranked: list[RouteStats] = []
    for _, group in groupby(sorted(routes, key=_miles_key), key=_miles_key):
        remaining = list(group)
        # Among routes with the same dangerous miles: take those whose average
        # risk is close to the lowest, fastest first, then repeat for the rest.
        while remaining:
            limit = min(r.average_risk for r in remaining) + AVERAGE_RISK_TOLERANCE
            ranked += sorted((r for r in remaining if r.average_risk <= limit), key=_minutes)
            remaining = [r for r in remaining if r.average_risk > limit]
    return ranked


def deciding_criterion(best: RouteStats, other: RouteStats) -> str | None:
    """Name of the first criterion on which `best` beats `other`."""
    for (field, _), a, b in zip(CRITERIA, _miles_key(best), _miles_key(other)):
        if a != b:
            return field
    if other.average_risk - best.average_risk > AVERAGE_RISK_TOLERANCE:
        return "average_risk"
    if _minutes(best) != _minutes(other):
        return "duration_s"
    return None


def _format(field: str, value: float) -> str:
    if field == "duration_s":
        minutes = round(value / 60)
        return f"{minutes // 60} h {minutes % 60:02d} min"
    if field == "average_risk":
        return f"{value:.1f}"
    return f"{round(value)} mi"


def explain(ranked: list[RouteStats], names: dict[str, str]) -> str:
    """One sentence saying why the first route was chosen."""
    best = ranked[0]
    if len(ranked) == 1:
        return "Only one route is available for this trip."
    parts = []
    for other in ranked[1:]:
        field = deciding_criterion(best, other)
        if field is None:
            parts.append(f"ties with {names[other.route_id]} on every criterion")
            continue
        label = dict(CRITERIA)[field]
        better = "shorter" if field == "duration_s" else "lower" if field == "average_risk" else "fewer"
        parts.append(
            f"{better} {label} than {names[other.route_id]} "
            f"({_format(field, getattr(best, field))} vs {_format(field, getattr(other, field))})"
        )
    sentence = "; ".join(parts) + "."
    return sentence[0].upper() + sentence[1:]
