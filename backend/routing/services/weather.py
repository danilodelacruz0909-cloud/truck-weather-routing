"""Hourly forecasts from Open-Meteo (no API key).

Units are requested as mph and inches, matching the risk table. Open-Meteo
reports precipitation as the total for the preceding hour, which is the in/hr
rate the thresholds use.

Rate-limit fallback: the free tier allows 10,000 locations a day per IP
address, and hosting platforms share outgoing addresses between customers, so
a hosted server can be refused through no fault of its own. When that happens
`fetch` raises WeatherNeeded with the exact request to make. The browser makes
it from the visitor's own address and relays the result (`store_relayed`), and
the retried request then finds the forecasts here. All risk logic stays on the
server either way.
"""
from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from django.conf import settings
from django.core.cache import cache

from .. import geo
from .http import RateLimited, UpstreamError, get_json

BATCH_SIZE = 100  # locations per request
CACHE_SECONDS = 15 * 60
VARIABLES = "wind_speed_10m,wind_gusts_10m,rain,showers,snowfall,temperature_2m"
MAX_HOURS = 24 * 17  # longest series accepted from a relay
# Query parameters shared by the server's requests and the browser's relayed ones.
QUERY = {
    "hourly": VARIABLES,
    "wind_speed_unit": "mph",
    "precipitation_unit": "inch",
    "temperature_unit": "fahrenheit",
    "timeformat": "unixtime",
    "timezone": "GMT",
}


class WeatherNeeded(UpstreamError):
    """The provider is rate limiting this server; the client should fetch these points."""

    def __init__(self, message: str, points: list[geo.Point], start_date: str, end_date: str):
        super().__init__(message)
        self.points, self.start_date, self.end_date = points, start_date, end_date

    def as_request(self) -> dict:
        return {
            "url": settings.OPEN_METEO_URL,
            "params": {**QUERY, "start_date": self.start_date, "end_date": self.end_date},
            "points": [[lat, lon] for lat, lon in self.points],
            "batch_size": BATCH_SIZE,
        }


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
            **QUERY,
            "latitude": ",".join(f"{lat:.2f}" for lat, _ in points),
            "longitude": ",".join(f"{lon:.2f}" for _, lon in points),
            "start_date": start_date,
            "end_date": end_date,
        },
        "Weather",
        timeout=25,
    )
    entries = data if isinstance(data, list) else [data]
    if len(entries) != len(points):
        raise UpstreamError("Weather returned an incomplete response.")
    return [_to_hourly(entry) for entry in entries]


def _key(point: geo.Point, start_date: str, end_date: str, relay_id: str = "") -> str:
    scope = f"wxr:{relay_id}" if relay_id else "wx"
    return f"{scope}:{point[0]:.2f}:{point[1]:.2f}:{start_date}:{end_date}"


def _checked_series(hourly: dict, name: str, length: int) -> list[float | None]:
    series = hourly.get(name)
    if not isinstance(series, list) or len(series) != length:
        raise ValueError(f"{name} is missing or has the wrong length")
    for value in series:
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))):
            raise ValueError(f"{name} contains a value that is not a number")
        if value is not None and not -150 <= value <= 400:
            raise ValueError(f"{name} contains an impossible value")
    return series


def store_relayed(relay_id: str, start_date: str, end_date: str, points: list[geo.Point], hourlies: list[dict]) -> int:
    """Keep forecasts the browser fetched, for this visitor's own retried request only.

    They are stored under the visitor's relay id, never in the shared cache, so
    one visitor cannot change the weather another visitor sees.
    """
    if len(points) != len(hourlies):
        raise ValueError("points and results differ in length")
    entries = {}
    for point, hourly in zip(points, hourlies):
        if not isinstance(hourly, dict):
            raise ValueError("a result is not an object")
        times = hourly.get("time")
        if not isinstance(times, list) or not 1 <= len(times) <= MAX_HOURS or not isinstance(times[0], int):
            raise ValueError("time is missing or too long")
        checked = {"time": times}
        for name in VARIABLES.split(","):
            checked[name] = _checked_series(hourly, name, len(times))
        entries[_key(point, start_date, end_date, relay_id)] = _to_hourly({"hourly": checked})
    cache.set_many(entries, CACHE_SECONDS)
    return len(entries)


def forecast_limit() -> datetime:
    """Last moment Open-Meteo can forecast."""
    return datetime.now(timezone.utc) + timedelta(days=settings.FORECAST_HORIZON_DAYS)


def fetch(points: list[geo.Point], start: datetime, end: datetime, relay_id: str = "") -> list[Hourly | None]:
    """Hourly forecasts covering start..end for each point, in the same order.

    Points are rounded to 0.01 degrees (about half a mile, far below forecast
    model resolution) so nearby checkpoints on overlapping routes share one
    lookup, and results are cached for 15 minutes. Raises WeatherNeeded when
    the provider is rate limiting this server.
    """
    end = min(end, forecast_limit())
    if end < start:
        return [None] * len(points)
    start_date, end_date = start.date().isoformat(), end.date().isoformat()

    keys = [_key(p, start_date, end_date) for p in points]
    found: dict[str, Hourly] = cache.get_many(set(keys))
    missing: dict[str, geo.Point] = {k: p for k, p in zip(keys, points) if k not in found}

    if missing and relay_id:  # forecasts this visitor's browser has relayed
        relay_keys = {_key(p, start_date, end_date, relay_id): k for k, p in missing.items()}
        for relay_key, hourly in cache.get_many(relay_keys.keys()).items():
            found[relay_keys[relay_key]] = hourly
            del missing[relay_keys[relay_key]]

    if missing:
        todo = list(missing.items())
        batches = [todo[i : i + BATCH_SIZE] for i in range(0, len(todo), BATCH_SIZE)]
        fresh: dict[str, Hourly] = {}
        try:
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = pool.map(
                    lambda batch: _fetch_batch([p for _, p in batch], start_date, end_date), batches
                )
                for batch, hourlies in zip(batches, results):
                    fresh.update({k: h for (k, _), h in zip(batch, hourlies)})
        except RateLimited as exc:
            cache.set_many(fresh, CACHE_SECONDS)  # keep the batches that did succeed
            still = [(round(p[0], 2), round(p[1], 2)) for k, p in todo if k not in fresh]
            raise WeatherNeeded(str(exc), still, start_date, end_date) from exc
        cache.set_many(fresh, CACHE_SECONDS)
        found.update(fresh)

    return [found.get(k) for k in keys]
