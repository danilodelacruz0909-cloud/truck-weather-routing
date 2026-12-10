"""JSON API. The app has no accounts or cookies, so the endpoints are CSRF-exempt."""
from __future__ import annotations

import json
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from . import heatmap, planner
from .services import geocode, weather
from .services.http import UpstreamError, get_json

log = logging.getLogger(__name__)

MAX_LOAD_LB = 150_000
RELAY_ID = re.compile(r"^[0-9a-f-]{36}$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class BadRequest(Exception):
    pass


def _place(body: dict, field: str) -> tuple[float, float]:
    place = body.get(field)
    try:
        lat, lon = float(place["lat"]), float(place["lon"])
    except (TypeError, KeyError, ValueError):
        raise BadRequest(f"Choose the {field} from the suggestions.") from None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise BadRequest(f"The {field} coordinates are out of range.")
    return lat, lon


def parse_trip(raw: bytes, now: datetime | None = None) -> planner.TripRequest:
    now = now or datetime.now(timezone.utc)
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        raise BadRequest("The request body is not valid JSON.") from None
    if not isinstance(body, dict):
        raise BadRequest("The request body must be a JSON object.")

    origin, destination = _place(body, "origin"), _place(body, "destination")
    if origin == destination:
        raise BadRequest("Origin and destination are the same place.")

    try:
        departure = datetime.fromisoformat(str(body.get("departure", "")).replace("Z", "+00:00"))
    except ValueError:
        raise BadRequest("Enter a departure date and time.") from None
    if departure.tzinfo is None:
        raise BadRequest("The departure time must include a time zone.")
    if departure < now - timedelta(hours=1):
        raise BadRequest("The departure time is in the past.")
    if departure > now + timedelta(days=settings.FORECAST_HORIZON_DAYS - 1):
        raise BadRequest(
            f"Forecasts reach {settings.FORECAST_HORIZON_DAYS - 1} days ahead. Choose an earlier departure."
        )

    try:
        load_lb = float(body.get("load_lb"))
    except (TypeError, ValueError):
        raise BadRequest("Enter the load weight in pounds.") from None
    if not 0 <= load_lb <= MAX_LOAD_LB:
        raise BadRequest(f"Load weight must be between 0 and {MAX_LOAD_LB:,} lb.")

    interval = body.get("interval_mi", 25)
    if interval not in settings.ALLOWED_INTERVALS_MI:
        raise BadRequest("The sampling interval must be 10, 25 or 50 miles.")

    relay_id = body.get("relay_id") or ""
    if relay_id and not (isinstance(relay_id, str) and RELAY_ID.match(relay_id)):
        raise BadRequest("The relay id is not valid.")

    return planner.TripRequest(origin, destination, departure, load_lb, interval, relay_id)


def _respond(build, request):
    try:
        return JsonResponse(build(parse_trip(request.body)))
    except BadRequest as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except weather.WeatherNeeded as exc:
        # Not an error for the client: it fetches these forecasts itself and retries.
        log.info("weather rate limited, asking the client to relay %d points", len(exc.points))
        return JsonResponse({"weather_needed": exc.as_request(), "error": str(exc)})
    except UpstreamError as exc:
        log.warning("upstream failure: %s", exc)
        return JsonResponse({"error": str(exc)}, status=502)


@csrf_exempt
@require_POST
def weather_relay_view(request):
    """Accept forecasts the browser fetched because this server was rate limited."""
    try:
        body = json.loads(request.body or b"{}")
        relay_id, start_date, end_date = body["relay_id"], body["start_date"], body["end_date"]
        if not (isinstance(relay_id, str) and RELAY_ID.match(relay_id)):
            raise ValueError("relay id is not valid")
        if not all(isinstance(d, str) and DATE.match(d) for d in (start_date, end_date)):
            raise ValueError("dates must be YYYY-MM-DD")
        points = [(float(lat), float(lon)) for lat, lon in body["points"]]
        if not 1 <= len(points) <= weather.BATCH_SIZE:
            raise ValueError(f"send 1 to {weather.BATCH_SIZE} points per request")
        stored = weather.store_relayed(relay_id, start_date, end_date, points, body["results"])
    except (KeyError, TypeError, ValueError) as exc:
        return JsonResponse({"error": f"The relayed forecast is not valid: {exc}."}, status=400)
    return JsonResponse({"stored": stored})


@csrf_exempt
@require_POST
def plan_view(request):
    return _respond(planner.plan_trip, request)


@csrf_exempt
@require_POST
def heatmap_view(request):
    return _respond(heatmap.build_heatmap, request)


@require_GET
def geocode_view(request):
    query = request.GET.get("q", "").strip()
    if len(query) < 3:
        return JsonResponse({"results": []})
    try:
        return JsonResponse({"results": geocode.search(query[:120])})
    except UpstreamError as exc:
        return JsonResponse({"error": str(exc)}, status=502)


def _probe(url: str, params: dict) -> dict:
    """Time one small request to a provider, as seen from this server."""
    started = time.monotonic()
    try:
        get_json(url, params, "Provider", timeout=8)
        result = {"ok": True}
    except UpstreamError as exc:
        result = {"ok": False, "error": str(exc)}
    return {**result, "seconds": round(time.monotonic() - started, 2)}


@require_GET
def health_view(request):
    """Liveness check. With ?providers=1 it also reports each third-party API."""
    if request.GET.get("providers") != "1":
        return JsonResponse({"status": "ok"})
    probes = {
        "routing": (f"{settings.OSRM_BASE_URL}/route/v1/driving/-87.62,41.88;-87.9,41.95", {"overview": "false"}),
        "weather": (settings.OPEN_METEO_URL, {"latitude": 41.88, "longitude": -87.62, "hourly": "wind_speed_10m", "forecast_days": 1}),
        "places": (settings.PHOTON_URL, {"q": "Chicago", "limit": 1}),
    }
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = dict(zip(probes, pool.map(lambda probe: _probe(*probe), probes.values())))
    return JsonResponse({"status": "ok", "providers": results})
