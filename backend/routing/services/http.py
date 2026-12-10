"""Shared HTTP session and the error type surfaced to API clients."""
from __future__ import annotations

import requests
from django.conf import settings


class UpstreamError(Exception):
    """A third-party API failed or returned something unusable."""


_session = requests.Session()
_adapter = requests.adapters.HTTPAdapter(pool_connections=8, pool_maxsize=16, max_retries=1)
_session.mount("https://", _adapter)
_session.mount("http://", _adapter)


def get_json(url: str, params: dict, service: str, timeout: float = 30):
    try:
        response = _session.get(
            url, params=params, timeout=timeout, headers={"User-Agent": settings.HTTP_USER_AGENT}
        )
    except requests.RequestException as exc:
        raise UpstreamError(f"{service} is unreachable. Try again in a moment.") from exc
    if response.status_code == 429:
        raise UpstreamError(f"{service} rate limit reached. Try again in a minute.")
    if response.status_code >= 400:
        raise UpstreamError(f"{service} returned an error ({response.status_code}).")
    try:
        return response.json()
    except ValueError as exc:
        raise UpstreamError(f"{service} returned an unreadable response.") from exc
