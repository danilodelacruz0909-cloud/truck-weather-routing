"""Place search through Photon (OpenStreetMap data, no API key)."""
from __future__ import annotations

from django.conf import settings
from django.core.cache import cache

from .http import get_json


def _label(props: dict) -> str:
    parts = [props.get("name"), props.get("city"), props.get("state"), props.get("country")]
    seen: list[str] = []
    for part in parts:
        if part and part not in seen:
            seen.append(part)
    return ", ".join(seen)


def search(query: str, limit: int = 6) -> list[dict]:
    query = " ".join(query.split())
    key = f"geo:{query.lower()}"
    cached = cache.get(key)
    if cached is not None:
        return cached
    data = get_json(
        settings.PHOTON_URL, {"q": query, "limit": limit, "lang": "en"}, "Geocoding", timeout=10
    )
    results, labels = [], set()
    for feature in data.get("features", []):
        lon, lat = feature["geometry"]["coordinates"][:2]
        label = _label(feature.get("properties", {}))
        if not label or label in labels:
            continue
        labels.add(label)
        results.append({"label": label, "lat": round(lat, 5), "lon": round(lon, 5)})
    cache.set(key, results, 24 * 3600)
    return results
