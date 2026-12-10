"""Shared HTTP session and the error type surfaced to API clients."""
from __future__ import annotations

import requests
from django.conf import settings


class UpstreamError(Exception):
    """A third-party API failed or returned something unusable."""


class RateLimited(UpstreamError):
    """The provider refused the request because of its rate limit (HTTP 429)."""


_session = requests.Session()
# No automatic retries: a slow provider must fail fast, not double the wait.
_adapter = requests.adapters.HTTPAdapter(pool_connections=8, pool_maxsize=16, max_retries=0)
CONNECT_TIMEOUT = 6.0
_session.mount("https://", _adapter)
_session.mount("http://", _adapter)


def _reason(response: requests.Response) -> str:
    """The provider's own explanation of an error, when it sends one."""
    try:
        return str(response.json().get("reason", ""))[:200]
    except (ValueError, AttributeError):
        return ""


def get_json(url: str, params: dict, service: str, timeout: float = 20):
    """GET a JSON document. `timeout` is the longest wait for the response, in seconds."""
    try:
        response = _session.get(
            url,
            params=params,
            timeout=(CONNECT_TIMEOUT, timeout),
            headers={"User-Agent": settings.HTTP_USER_AGENT},
        )
    except requests.RequestException as exc:
        raise UpstreamError(f"{service} is unreachable. Try again in a moment.") from exc
    if response.status_code == 429:
        raise RateLimited(f"{service} rate limit reached. {_reason(response) or 'Try again in a minute.'}")
    if response.status_code >= 400:
        raise UpstreamError(f"{service} returned an error ({response.status_code}).")
    try:
        return response.json()
    except ValueError as exc:
        raise UpstreamError(f"{service} returned an unreadable response.") from exc
