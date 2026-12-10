"""JSON API. The app has no accounts or cookies, so the endpoints are CSRF-exempt."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from . import heatmap, planner
from .services import geocode
from .services.http import UpstreamError

log = logging.getLogger(__name__)

MAX_LOAD_LB = 150_000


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

    return planner.TripRequest(origin, destination, departure, load_lb, interval)


def _respond(build, request):
    try:
        return JsonResponse(build(parse_trip(request.body)))
    except BadRequest as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except UpstreamError as exc:
        log.warning("upstream failure: %s", exc)
        return JsonResponse({"error": str(exc)}, status=502)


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


@require_GET
def health_view(request):
    return JsonResponse({"status": "ok"})
