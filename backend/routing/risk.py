"""Weather risk rules from the assessment brief.

Pure functions only, so every threshold is unit-testable.

Boundary convention: lower bounds are inclusive (25 mph is Moderate, 35 is High).
The brief writes the top rain and snow bands as ">1.00" and ">3.0", so exactly
1.00 in/hr of rain and 3.0 in/hr of snow stay Severe.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum


class Risk(IntEnum):
    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4

    @property
    def label(self) -> str:
        return self.name.replace("_", " ").title()


# Lower bounds of the Moderate, High and Severe bands, then the No Travel limit.
WIND_MPH = (25.0, 35.0, 45.0, 55.0)
RAIN_IN_HR = (0.10, 0.25, 0.50, 1.00)
SNOW_IN_HR = (0.5, 1.0, 2.0, 3.0)

HEAVY_LOAD_LB = 40_000  # 35-44 mph wind above this load -> Severe
MEDIUM_LOAD_LB = 30_000  # 45-54 mph wind above this load -> No Travel


def _band(value: float, bounds: tuple[float, float, float, float], top_inclusive: bool) -> Risk:
    moderate, high, severe, no_travel = bounds
    if value >= no_travel if top_inclusive else value > no_travel:
        return Risk.NO_TRAVEL
    if value >= severe:
        return Risk.SEVERE
    if value >= high:
        return Risk.HIGH
    if value >= moderate:
        return Risk.MODERATE
    return Risk.LOW


def wind_risk(mph: float) -> Risk:
    """Wind band from the table alone, ignoring load."""
    return _band(mph, WIND_MPH, top_inclusive=True)


def wind_risk_for_load(mph: float, load_lb: float) -> tuple[Risk, str | None]:
    """Wind band after the load rules. Returns the risk and the rule applied, if any."""
    base = wind_risk(mph)
    if base == Risk.SEVERE and load_lb > MEDIUM_LOAD_LB:
        return Risk.NO_TRAVEL, "45-54 mph wind with a load over 30,000 lb"
    if base == Risk.HIGH and load_lb > HEAVY_LOAD_LB:
        return Risk.SEVERE, "35-44 mph wind with a load over 40,000 lb"
    return base, None


def rain_risk(in_per_hr: float) -> Risk:
    return _band(in_per_hr, RAIN_IN_HR, top_inclusive=False)


def snow_risk(in_per_hr: float) -> Risk:
    return _band(in_per_hr, SNOW_IN_HR, top_inclusive=False)


@dataclass(frozen=True)
class Assessment:
    risk: Risk
    wind: Risk
    rain: Risk
    snow: Risk
    load_rule: str | None

    @property
    def drivers(self) -> list[str]:
        """Conditions responsible for the overall level (empty when Low)."""
        if self.risk == Risk.LOW:
            return []
        parts = (("wind", self.wind), ("rain", self.rain), ("snow", self.snow))
        return [name for name, level in parts if level == self.risk]


def assess(wind_mph: float, rain_in_hr: float, snow_in_hr: float, load_lb: float) -> Assessment:
    """Overall checkpoint risk: the worst of wind (after load rules), rain and snow."""
    wind, load_rule = wind_risk_for_load(wind_mph, load_lb)
    rain, snow = rain_risk(rain_in_hr), snow_risk(snow_in_hr)
    return Assessment(max(wind, rain, snow), wind, rain, snow, load_rule)


# --- Continuous scores for the heatmap -------------------------------------
# The heatmap needs a smooth field, so each value maps onto the same 0-4 scale
# with linear interpolation inside a band (2.5 = halfway through High).


def _score(value: float, bounds: tuple[float, float, float, float]) -> float:
    edges = (0.0, *bounds)
    if value >= edges[-1]:
        return 4.0
    for level in range(3, -1, -1):
        if value >= edges[level]:
            return level + (value - edges[level]) / (edges[level + 1] - edges[level])
    return 0.0


def wind_score(mph: float, load_lb: float) -> float:
    score = _score(mph, WIND_MPH)
    risk, rule = wind_risk_for_load(mph, load_lb)
    if rule:  # keep the position inside the band, shifted up one level
        score = min(4.0, score + 1.0) if risk != Risk.NO_TRAVEL else 4.0
    return score


def rain_score(in_per_hr: float) -> float:
    return _score(in_per_hr, RAIN_IN_HR)


def snow_score(in_per_hr: float) -> float:
    return _score(in_per_hr, SNOW_IN_HR)
