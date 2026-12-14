"""Place search and road path for creating routes (feature 82).

The map service is never called: answers are recorded in the shape LocationIQ
documents for its Autocomplete and Directions APIs and served by a mock
transport.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from lpg.application.common.errors import ValidationError
from lpg.application.delivery.place_search import (
    MIN_QUERY_LENGTH,
    PlaceSearchLimitReachedError,
    PlaceSearchUnavailableError,
    PlaceSuggestion,
    SearchPlacesUseCase,
)
from lpg.domain.delivery.route_plan import GeoPoint
from lpg.infrastructure.maps.locationiq import (
    CachedPlaceSearch,
    LocationIqPlaceSearch,
    LocationIqRoutePath,
)

KEY = "pk.test-key-never-real"

AUTOCOMPLETE_BODY: list[dict[str, Any]] = [
    {
        "place_id": "281029451",
        "osm_id": "8830294",
        "lat": "18.7557",
        "lon": "73.4091",
        "display_name": "Lonavala, Maval, Pune District, Maharashtra, 410401, India",
        "address": {
            "name": "Lonavala",
            "city": "Lonavala",
            "state": "Maharashtra",
            "postcode": "410401",
            "country_code": "in",
        },
    },
    {
        "place_id": "281029452",
        "lat": "18.75",
        "lon": "73.40",
        "display_name": "Lonavala Station, Lonavala, Maharashtra, India",
        "address": {"name": "Lonavala Station"},
    },
]


def _transport(handler: Any) -> httpx.MockTransport:
    return httpx.MockTransport(handler)


def _search(handler: Any, *, api_key: str | None = KEY) -> LocationIqPlaceSearch:
    return LocationIqPlaceSearch(api_key=api_key, transport=_transport(handler))


async def test_search_returns_places_with_coordinates_and_a_pincode() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=AUTOCOMPLETE_BODY)

    places = await _search(handler).search("lonavala", limit=6)

    assert places == [
        PlaceSuggestion(
            label="Lonavala, Maval, Pune District, Maharashtra, 410401, India",
            latitude=18.7557,
            longitude=73.4091,
            pincode="410401",
            provider_place_id="281029451",
        ),
        PlaceSuggestion(
            label="Lonavala Station, Lonavala, Maharashtra, India",
            latitude=18.75,
            longitude=73.40,
            pincode=None,
            provider_place_id="281029452",
        ),
    ]
    request = seen[0]
    assert request.url.path == "/v1/autocomplete"
    assert request.url.params["q"] == "lonavala"
    assert request.url.params["countrycodes"] == "in"
    assert request.url.params["limit"] == "6"


async def test_a_404_means_nothing_matched() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": "Unable to geocode"})

    assert await _search(handler).search("zzzzzz", limit=6) == []


@pytest.mark.parametrize(
    ("body", "window"),
    [
        ({"error": "Rate Limited Day"}, "day"),
        ({"error": "Rate Limited Minute"}, "minute"),
        ({"error": "Rate Limited Second"}, "second"),
        ({}, "day"),
    ],
)
async def test_a_429_is_a_limit_reached_error_naming_the_window(
    body: dict[str, str], window: str
) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json=body)

    with pytest.raises(PlaceSearchLimitReachedError) as excinfo:
        await _search(handler).search("pune", limit=6)
    assert excinfo.value.window == window
    assert excinfo.value.error_code == "PLACE_SEARCH_LIMIT_REACHED"


@pytest.mark.parametrize("status", [401, 403, 500, 503])
async def test_other_failures_are_unavailable(status: int) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"error": "nope"})

    with pytest.raises(PlaceSearchUnavailableError):
        await _search(handler).search("pune", limit=6)


async def test_a_network_failure_is_unavailable_and_never_leaks_the_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        msg = f"boom {request.url}"
        raise httpx.ConnectError(msg, request=request)

    with pytest.raises(PlaceSearchUnavailableError) as excinfo:
        await _search(handler).search("pune", limit=6)
    assert KEY not in str(excinfo.value)
    assert excinfo.value.__cause__ is None


async def test_without_a_key_the_search_is_unavailable_and_calls_nothing() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        pytest.fail("the map service must not be called without a key")

    with pytest.raises(PlaceSearchUnavailableError):
        await _search(handler, api_key=None).search("pune", limit=6)
    with pytest.raises(PlaceSearchUnavailableError):
        await _search(handler, api_key="").search("pune", limit=6)


async def test_rows_without_coordinates_or_a_name_are_skipped() -> None:
    body = [
        {"lat": "x", "lon": "y", "display_name": "bad"},
        {"lat": "1", "lon": "2"},
        "junk",
        AUTOCOMPLETE_BODY[0],
    ]

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=body)

    places = await _search(handler).search("lonavala", limit=6)
    assert [p.provider_place_id for p in places] == ["281029451"]


async def test_an_answer_that_is_not_a_list_is_empty() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"unexpected": True})

    assert await _search(handler).search("pune", limit=6) == []


class _MemoryCache:
    def __init__(self, *, broken: bool = False) -> None:
        self.values: dict[str, tuple[str, int | None]] = {}
        self.broken = broken

    async def get(self, key: str) -> str | None:
        if self.broken:
            msg = "redis down"
            raise ConnectionError(msg)
        found = self.values.get(key)
        return found[0] if found else None

    async def set(self, key: str, value: str, *, ttl_seconds: int | None = None) -> None:
        if self.broken:
            msg = "redis down"
            raise ConnectionError(msg)
        self.values[key] = (value, ttl_seconds)

    async def delete(self, key: str) -> None:
        self.values.pop(key, None)


class _Counting:
    def __init__(self, results: list[PlaceSuggestion] | Exception) -> None:
        self.results = results
        self.calls = 0

    async def search(self, query: str, *, limit: int) -> list[PlaceSuggestion]:  # noqa: ARG002
        self.calls += 1
        if isinstance(self.results, Exception):
            raise self.results
        return self.results


_PLACE = PlaceSuggestion("Pune", 18.52, 73.85, "411001", "1")


async def test_a_repeated_search_is_served_from_the_cache_for_the_configured_time() -> None:
    inner, cache = _Counting([_PLACE]), _MemoryCache()
    search = CachedPlaceSearch(inner, cache, ttl_seconds=86_400)

    assert await search.search("Pune", limit=6) == [_PLACE]
    assert await search.search("pune", limit=6) == [_PLACE]  # case does not matter
    assert inner.calls == 1
    assert {ttl for _, ttl in cache.values.values()} == {86_400}
    assert all(key.startswith("maps:place-search:v1:") for key in cache.values)


async def test_a_different_limit_or_text_is_a_different_search() -> None:
    inner = _Counting([_PLACE])
    search = CachedPlaceSearch(inner, _MemoryCache(), ttl_seconds=60)
    await search.search("pune", limit=6)
    await search.search("pune", limit=3)
    await search.search("pimpri", limit=6)
    assert inner.calls == 3


async def test_failures_are_not_cached() -> None:
    inner = _Counting(PlaceSearchLimitReachedError("day used up", window="day"))
    cache = _MemoryCache()
    search = CachedPlaceSearch(inner, cache, ttl_seconds=60)
    for _ in range(2):
        with pytest.raises(PlaceSearchLimitReachedError):
            await search.search("pune", limit=6)
    assert inner.calls == 2
    assert not cache.values


async def test_a_cache_outage_does_not_stop_searching() -> None:
    inner = _Counting([_PLACE])
    search = CachedPlaceSearch(inner, _MemoryCache(broken=True), ttl_seconds=60)
    assert await search.search("pune", limit=6) == [_PLACE]


async def test_a_ttl_of_zero_caches_nothing() -> None:
    inner, cache = _Counting([_PLACE]), _MemoryCache()
    search = CachedPlaceSearch(inner, cache, ttl_seconds=0)
    await search.search("pune", limit=6)
    await search.search("pune", limit=6)
    assert inner.calls == 2
    assert not cache.values


async def test_a_corrupt_cache_entry_is_ignored() -> None:
    inner, cache = _Counting([_PLACE]), _MemoryCache()
    search = CachedPlaceSearch(inner, cache, ttl_seconds=60)
    await search.search("pune", limit=6)
    for key in list(cache.values):
        cache.values[key] = ("not json", 60)
    assert await search.search("pune", limit=6) == [_PLACE]
    assert inner.calls == 2


@pytest.mark.parametrize("query", ["", "  ", "ab", " ab "])
async def test_a_short_query_is_refused_before_the_map_service_is_asked(query: str) -> None:
    inner = _Counting([_PLACE])
    with pytest.raises(ValidationError):
        await SearchPlacesUseCase(inner).execute(query)
    assert inner.calls == 0
    assert MIN_QUERY_LENGTH == 3


async def test_a_long_query_is_refused() -> None:
    with pytest.raises(ValidationError):
        await SearchPlacesUseCase(_Counting([])).execute("x" * 121)


async def test_the_use_case_tidies_the_text_and_caps_the_limit() -> None:
    class Recorder:
        got: tuple[str, int] | None = None

        async def search(self, query: str, *, limit: int) -> list[PlaceSuggestion]:
            self.got = (query, limit)
            return [_PLACE]

    recorder = Recorder()
    assert await SearchPlacesUseCase(recorder).execute("  pune   station ", limit=99) == [_PLACE]
    assert recorder.got == ("pune station", 10)


DIRECTIONS_BODY: dict[str, Any] = {
    "code": "Ok",
    "routes": [
        {
            "distance": 64200.1,
            "geometry": {
                "type": "LineString",
                "coordinates": [[73.8567, 18.5204], [73.70, 18.60], [73.4091, 18.7557]],
            },
        }
    ],
}


def _path(handler: Any, *, api_key: str | None = KEY) -> LocationIqRoutePath:
    return LocationIqRoutePath(api_key=api_key, transport=_transport(handler))


_ENDS = [GeoPoint(18.5204, 73.8567), GeoPoint(18.7557, 73.4091)]


async def test_the_road_path_is_returned_as_points_in_travel_order() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=DIRECTIONS_BODY)

    line = await _path(handler).path(_ENDS)

    assert line == [GeoPoint(18.5204, 73.8567), GeoPoint(18.60, 73.70), GeoPoint(18.7557, 73.4091)]
    # longitude first, as the service wants it
    assert seen[0].url.path == "/v1/directions/driving/73.8567,18.5204;73.4091,18.7557"
    assert seen[0].url.params["geometries"] == "geojson"


async def test_a_long_road_path_is_thinned_but_keeps_both_ends() -> None:
    coordinates = [[73.0 + i / 10_000, 18.0 + i / 10_000] for i in range(2_000)]
    body = {"routes": [{"geometry": {"coordinates": coordinates}}]}

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=body)

    line = await _path(handler).path(_ENDS)

    assert line is not None
    assert len(line) == 400
    assert line[0] == GeoPoint(18.0, 73.0)
    assert line[-1] == GeoPoint(18.0 + 1999 / 10_000, 73.0 + 1999 / 10_000)


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(429, json={"error": "Rate Limited Day"}),
        httpx.Response(500),
        httpx.Response(200, json={"code": "NoRoute", "routes": []}),
        httpx.Response(200, json={"routes": [{"geometry": {"coordinates": [[1, 2]]}}]}),
        httpx.Response(200, json=["nope"]),
        httpx.Response(200, content=b"not json"),
    ],
)
async def test_any_problem_gives_no_path_and_never_raises(response: httpx.Response) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return response

    assert await _path(handler).path(_ENDS) is None


async def test_no_path_without_a_key_or_with_fewer_than_two_points() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        pytest.fail("must not call the service")

    assert await _path(handler, api_key=None).path(_ENDS) is None
    assert await _path(handler).path(_ENDS[:1]) is None


async def test_a_network_failure_gives_no_path() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    assert await _path(handler).path(_ENDS) is None


def test_the_recorded_bodies_are_valid_json() -> None:
    json.dumps(AUTOCOMPLETE_BODY)
    json.dumps(DIRECTIONS_BODY)
