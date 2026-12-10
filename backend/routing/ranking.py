"""Route recommendation.

Order of preference from the brief:
  1. fewest Severe miles   2. fewest High miles
  3. lowest average risk   4. shortest travel time

Two additions the brief leaves open:
  * No Travel miles are compared first. A route the truck must not drive can
    never beat one it can.
  * Average risk is compared to one decimal place, so routes with practically
    the same weather are separated by travel time, not by noise.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RouteStats:
    route_id: str
    no_travel_mi: float
    severe_mi: float
    high_mi: float
    average_risk: float
    duration_s: float


CRITERIA = (
    ("no_travel_mi", "No Travel miles", "mi"),
    ("severe_mi", "Severe miles", "mi"),
    ("high_mi", "High miles", "mi"),
    ("average_risk", "average risk", ""),
    ("duration_s", "travel time", "time"),
)


def sort_key(stats: RouteStats) -> tuple:
    return (
        round(stats.no_travel_mi),
        round(stats.severe_mi),
        round(stats.high_mi),
        round(stats.average_risk, 1),
        round(stats.duration_s / 60),
    )


def rank(routes: list[RouteStats]) -> list[RouteStats]:
    """Best route first. Ties keep the input order."""
    return sorted(routes, key=sort_key)


def deciding_criterion(best: RouteStats, other: RouteStats) -> str | None:
    """Name of the first criterion on which `best` beats `other`."""
    for (field, _, _), a, b in zip(CRITERIA, sort_key(best), sort_key(other)):
        if a != b:
            return field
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
        label = next(lbl for f, lbl, _ in CRITERIA if f == field)
        better = "shorter" if field == "duration_s" else "lower" if field == "average_risk" else "fewer"
        parts.append(
            f"{better} {label} than {names[other.route_id]} "
            f"({_format(field, getattr(best, field))} vs {_format(field, getattr(other, field))})"
        )
    sentence = "; ".join(parts) + "."
    return sentence[0].upper() + sentence[1:]
