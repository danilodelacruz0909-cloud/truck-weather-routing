"""Hourly forecasts from Open-Meteo (no API key).

Units are requested as mph and inches, matching the risk table. Open-Meteo
reports precipitation as the total for the preceding hour, which is the in/hr
rate the thresholds use.
"""
from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from django.conf import settings
from django.core.cache import cache

from .. import geo
from .http import UpstreamError, get_json

BATCH_SIZE = 100  # locations per request
CACHE_SECONDS = 15 * 60
VARIABLES = "wind_speed_10m,wind_gusts_10m,rain,showers,snowfall,temperature_2m"


@dataclass(frozen=True)
class Sample:
    wind_mph: float
    gust_mph: float | None
    rain_in_hr: float
    snow_in_hr: float
    temp_f: float | None


@dataclass
class Hourly:
    """Hourly series for one location, starting at `start_ts` (unix seconds, UTC)."""

    start_ts: int
    wind: list[float | None]
    gust: list[float | None]
    rain: list[float | None]
    snow: list[float | None]
    temp: list[float | None]

    def at(self, ts: float) -> Sample | None:
        """Conditions at a moment in time, or None outside the forecast.

        Wind and temperature are instantaneous values, interpolated between the
        two surrounding hours. Rain and snow are hourly totals, so the hour that
        contains the moment is used as is.
        """
        position = (ts - self.start_ts) / 3600
        before, after = math.floor(position), math.ceil(position)
        if before < 0 or after >= len(self.wind):
            return None
        fraction = position - before

        def blend(series: list[float | None]) -> float | None:
            a, b = series[before], series[after]
            return None if a is None or b is None else a + (b - a) * fraction

        wind, rain, snow = blend(self.wind), self.rain[after], self.snow[after]
        if wind is None or rain is None or snow is None:
            return None
        return Sample(wind, blend(self.gust), rain, snow, blend(self.temp))


def _to_hourly(entry: dict) -> Hourly:
    hourly = entry["hourly"]
    rain = [
        None if r is None and s is None else (r or 0.0) + (s or 0.0)
        for r, s in zip(hourly["rain"], hourly["showers"])
    ]
    return Hourly(
        start_ts=hourly["time"][0],
        wind=hourly["wind_speed_10m"],
        gust=hourly["wind_gusts_10m"],
        rain=rain,
        snow=hourly["snowfall"],
        temp=hourly["temperature_2m"],
    )


def _fetch_batch(points: list[geo.Point], start_date: str, end_date: str) -> list[Hourly]:
    params = {"apikey": settings.OPEN_METEO_API_KEY} if settings.OPEN_METEO_API_KEY else {}
    data = get_json(
        settings.OPEN_METEO_URL,
        {
            **params,
            "latitude": ",".join(f"{lat:.2f}" for lat, _ in points),
            "longitude": ",".join(f"{lon:.2f}" for _, lon in points),
            "hourly": VARIABLES,
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "temperature_unit": "fahrenheit",
            "timeformat": "unixtime",
            "timezone": "GMT",
            "start_date": start_date,
            "end_date": end_date,
        },
        "Weather",
        timeout=45,
    )
    entries = data if isinstance(data, list) else [data]
    if len(entries) != len(points):
        raise UpstreamError("Weather returned an incomplete response.")
    return [_to_hourly(entry) for entry in entries]


def forecast_limit() -> datetime:
    """Last moment Open-Meteo can forecast."""
    return datetime.now(timezone.utc) + timedelta(days=settings.FORECAST_HORIZON_DAYS)


def fetch(points: list[geo.Point], start: datetime, end: datetime) -> list[Hourly | None]:
    """Hourly forecasts covering start..end for each point, in the same order.

    Points are rounded to 0.01 degrees (about half a mile, far below forecast
    model resolution) so nearby checkpoints on overlapping routes share one
    lookup, and results are cached for 15 minutes.
    """
    end = min(end, forecast_limit())
    if end < start:
        return [None] * len(points)
    start_date, end_date = start.date().isoformat(), end.date().isoformat()

    def key(point: geo.Point) -> str:
        return f"wx:{point[0]:.2f}:{point[1]:.2f}:{start_date}:{end_date}"

    keys = [key(p) for p in points]
    found: dict[str, Hourly] = cache.get_many(set(keys))
    missing: dict[str, geo.Point] = {k: p for k, p in zip(keys, points) if k not in found}

    if missing:
        todo = list(missing.items())
        batches = [todo[i : i + BATCH_SIZE] for i in range(0, len(todo), BATCH_SIZE)]
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = pool.map(
                lambda batch: _fetch_batch([p for _, p in batch], start_date, end_date), batches
            )
            fresh: dict[str, Hourly] = {}
            for batch, hourlies in zip(batches, results):
                fresh.update({k: h for (k, _), h in zip(batch, hourlies)})
        cache.set_many(fresh, CACHE_SECONDS)
        found.update(fresh)

    return [found.get(k) for k in keys]
