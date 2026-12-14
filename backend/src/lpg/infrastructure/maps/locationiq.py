"""LocationIQ adapters for place search and road paths (feature 82, ADR-083).

Free plan: 5,000 requests a day, 2 a second, attribution "Search by
LocationIQ.com", answers may be cached at most 48 hours. The key travels as a
query parameter, which is how the service takes it, so a request URL is never
logged or put in an error message.

`autocomplete` (search as you type) is documented by LocationIQ and not
excluded from the free plan; whether the free key really serves it is checked
by one live call once the platform key is in place (see the feature's STATUS).
"""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING, Any, Final

import httpx

from lpg.application.delivery.place_search import (
    PlaceSearchLimitReachedError,
    PlaceSearchUnavailableError,
    PlaceSuggestion,
)
from lpg.config.logging import get_logger
from lpg.domain.delivery.route_plan import GeoPoint

if TYPE_CHECKING:
    from collections.abc import Sequence

    from lpg.application.common.ports import CacheClient
    from lpg.application.delivery.place_search import PlaceSearchPort

_logger = get_logger(__name__)

_COUNTRY: Final = "in"
_CACHE_PREFIX: Final = "maps:place-search:v1:"
#: A path with more points than this is thinned before it is stored.
_MAX_PATH_POINTS: Final = 400


def _pincode(address: dict[str, Any]) -> str | None:
    value = str(address.get("postcode") or "").replace(" ", "")
    return value if len(value) == 6 and value.isdigit() else None


def _limit_window(body: object) -> str:
    text = json.dumps(body).lower() if body is not None else ""
    if "day" in text:
        return "day"
    if "minute" in text:
        return "minute"
    if "second" in text:
        return "second"
    return "day"


class LocationIqPlaceSearch:
    """`PlaceSearchPort` over LocationIQ's Autocomplete API."""

    def __init__(
        self,
        *,
        api_key: str | None,
        base_url: str = "https://api.locationiq.com/v1",
        timeout_seconds: float = 4.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._transport = transport

    async def search(self, query: str, *, limit: int) -> list[PlaceSuggestion]:
        if not self._api_key:
            msg = "Place search is not configured on this server."
            raise PlaceSearchUnavailableError(msg)
        params = {
            "key": self._api_key,
            "q": query,
            "limit": str(limit),
            "countrycodes": _COUNTRY,
            "dedupe": "1",
            "normalizecity": "1",
            "addressdetails": "1",
        }
        try:
            async with httpx.AsyncClient(
                transport=self._transport, timeout=self._timeout
            ) as client:
                response = await client.get(f"{self._base_url}/autocomplete", params=params)
        except httpx.HTTPError as exc:
            # The exception text can carry the request URL, which holds the key.
            _logger.warning("place_search_failed", error=type(exc).__name__)
            msg = "The map service did not answer."
            raise PlaceSearchUnavailableError(msg) from None
        if response.status_code == httpx.codes.NOT_FOUND:
            return []  # LocationIQ answers 404 when nothing matches
        if response.status_code == httpx.codes.TOO_MANY_REQUESTS:
            window = _limit_window(_safe_json(response))
            _logger.warning("place_search_limit_reached", window=window)
            msg = f"The map service's limit for the {window} is used up."
            raise PlaceSearchLimitReachedError(msg, window=window)
        if response.status_code != httpx.codes.OK:
            _logger.warning("place_search_failed", status=response.status_code)
            msg = f"The map service answered {response.status_code}."
            raise PlaceSearchUnavailableError(msg)
        body = _safe_json(response)
        if not isinstance(body, list):
            return []
        return [s for row in body if (s := _suggestion(row)) is not None]


def _safe_json(response: httpx.Response) -> object:
    try:
        return response.json()
    except ValueError:
        return None


def _suggestion(row: object) -> PlaceSuggestion | None:
    if not isinstance(row, dict):
        return None
    try:
        latitude, longitude = float(row["lat"]), float(row["lon"])
    except (KeyError, TypeError, ValueError):
        return None
    raw_address = row.get("address")
    address: dict[str, Any] = raw_address if isinstance(raw_address, dict) else {}
    label = str(row.get("display_name") or "").strip()
    if not label:
        return None
    place_id = row.get("place_id")
    return PlaceSuggestion(
        label=label,
        latitude=latitude,
        longitude=longitude,
        pincode=_pincode(address),
        provider_place_id=str(place_id) if place_id is not None else None,
    )


class CachedPlaceSearch:
    """Keeps answers for a day (the free plan allows at most 48 hours).

    Map answers are public, not agency data, so every agency shares one cache:
    a place one admin searched costs the shared daily quota once. Failures are
    never cached.
    """

    def __init__(self, inner: PlaceSearchPort, cache: CacheClient, *, ttl_seconds: int) -> None:
        self._inner = inner
        self._cache = cache
        self._ttl = ttl_seconds

    async def search(self, query: str, *, limit: int) -> list[PlaceSuggestion]:
        key = _CACHE_PREFIX + hashlib.sha256(f"{query.casefold()}|{limit}".encode()).hexdigest()
        cached = await self._read(key)
        if cached is not None:
            return cached
        results = await self._inner.search(query, limit=limit)
        if self._ttl > 0:
            await self._write(key, results)
        return results

    async def _read(self, key: str) -> list[PlaceSuggestion] | None:
        try:
            raw = await self._cache.get(key)
        except Exception:  # noqa: BLE001 - a cache outage must not block searching
            return None
        if raw is None:
            return None
        try:
            return [PlaceSuggestion(**row) for row in json.loads(raw)]
        except (TypeError, ValueError):
            return None

    async def _write(self, key: str, results: list[PlaceSuggestion]) -> None:
        payload = json.dumps(
            [
                {
                    "label": r.label,
                    "latitude": r.latitude,
                    "longitude": r.longitude,
                    "pincode": r.pincode,
                    "provider_place_id": r.provider_place_id,
                }
                for r in results
            ]
        )
        try:
            await self._cache.set(key, payload, ttl_seconds=self._ttl)
        except Exception:  # noqa: BLE001 - best effort
            return


class LocationIqRoutePath:
    """`RoutePathPort` over LocationIQ's Directions API (OSRM-compatible).

    Returns the road line as points, or `None` for any problem, so route
    creation falls back to the straight line instead of failing.
    """

    def __init__(
        self,
        *,
        api_key: str | None,
        base_url: str = "https://api.locationiq.com/v1",
        timeout_seconds: float = 6.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._transport = transport

    async def path(self, points: Sequence[GeoPoint]) -> list[GeoPoint] | None:
        if not self._api_key or len(points) < 2:
            return None
        coordinates = ";".join(f"{p.longitude},{p.latitude}" for p in points)
        params = {"key": self._api_key, "overview": "full", "geometries": "geojson"}
        try:
            async with httpx.AsyncClient(
                transport=self._transport, timeout=self._timeout
            ) as client:
                response = await client.get(
                    f"{self._base_url}/directions/driving/{coordinates}", params=params
                )
        except httpx.HTTPError as exc:
            _logger.warning("route_path_failed", error=type(exc).__name__)
            return None
        if response.status_code != httpx.codes.OK:
            _logger.warning("route_path_failed", status=response.status_code)
            return None
        body = _safe_json(response)
        return _line_from_directions(body)


def _line_from_directions(body: object) -> list[GeoPoint] | None:
    if not isinstance(body, dict):
        return None
    routes = body.get("routes")
    if not isinstance(routes, list) or not routes or not isinstance(routes[0], dict):
        return None
    geometry = routes[0].get("geometry")
    raw = geometry.get("coordinates") if isinstance(geometry, dict) else None
    if not isinstance(raw, list) or len(raw) < 2:
        return None
    try:
        line = [GeoPoint(float(lat), float(lon)) for lon, lat in raw]
    except (TypeError, ValueError):
        return None
    return _thin(line)


def _thin(line: list[GeoPoint]) -> list[GeoPoint]:
    """Keep at most `_MAX_PATH_POINTS` points, always the first and last."""
    if len(line) <= _MAX_PATH_POINTS:
        return line
    step = (len(line) - 1) / (_MAX_PATH_POINTS - 1)
    picked = [line[round(i * step)] for i in range(_MAX_PATH_POINTS - 1)]
    picked.append(line[-1])
    return picked
