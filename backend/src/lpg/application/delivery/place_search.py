"""Place search and road path for creating routes (feature 82).

Two ports, so the map service can change (LocationIQ now, Google or a
self-hosted Photon and OSRM later) without touching a use case.

* `PlaceSearchPort` - "type a few letters, get places" for the start and end of
  a route. Free text in, named places with coordinates and a pincode out.
* `RoutePathPort` - the road line through the start, via points and end.

Both fail soft: a route can always be created by typing the ends by hand, and
without a path the matcher uses the straight line, so an outage or an empty
daily quota never blocks the admin's morning.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Protocol

from lpg.application.common.errors import ServiceUnavailableError, ValidationError

if TYPE_CHECKING:
    from collections.abc import Sequence

    from lpg.domain.delivery.route_plan import GeoPoint

#: The search box asks for at least this many characters before calling the
#: backend, to save the shared daily quota; the server holds the same line.
MIN_QUERY_LENGTH: Final = 3
MAX_QUERY_LENGTH: Final = 120
DEFAULT_RESULT_LIMIT: Final = 6
MAX_RESULT_LIMIT: Final = 10


@dataclass(frozen=True, slots=True)
class PlaceSuggestion:
    """One place the search offers."""

    label: str
    latitude: float
    longitude: float
    #: 6-digit Indian pincode when the provider knows it.
    pincode: str | None = None
    #: The provider's own id for the place; opaque to us.
    provider_place_id: str | None = None


class PlaceSearchUnavailableError(ServiceUnavailableError):
    """The map service could not answer (down, slow, or the key was refused)."""

    error_code = "PLACE_SEARCH_UNAVAILABLE"
    title = "Place search is not available right now"


class PlaceSearchLimitReachedError(ServiceUnavailableError):
    """The map service's free quota (per second, minute or day) is used up.

    The dashboard reads the code and lets the admin type the start and end by
    hand; nothing else in route creation depends on the search.
    """

    error_code = "PLACE_SEARCH_LIMIT_REACHED"
    title = "Place search limit reached"

    def __init__(self, message: str, *, window: str = "day", **context: object) -> None:
        super().__init__(message, window=window, **context)
        self.window = window


class PlaceSearchPort(Protocol):
    async def search(self, query: str, *, limit: int) -> list[PlaceSuggestion]:
        """Places matching `query`, best first.

        Raises `PlaceSearchLimitReachedError` or `PlaceSearchUnavailableError`.
        """
        ...


class RoutePathPort(Protocol):
    async def path(self, points: Sequence[GeoPoint]) -> list[GeoPoint] | None:
        """The driving line through `points` in order (start, via points, end).

        `None` when the service has no route or cannot answer; the caller then
        falls back to the straight line. Never raises for an outage.
        """
        ...


class SearchPlacesUseCase:
    """Checks the query, then asks the map service."""

    def __init__(self, places: PlaceSearchPort) -> None:
        self._places = places

    async def execute(
        self, query: str, *, limit: int = DEFAULT_RESULT_LIMIT
    ) -> list[PlaceSuggestion]:
        text = " ".join(query.split())
        if len(text) < MIN_QUERY_LENGTH:
            msg = f"Type at least {MIN_QUERY_LENGTH} characters to search."
            raise ValidationError(msg, errors={"q": [msg]})
        if len(text) > MAX_QUERY_LENGTH:
            msg = f"The search text is too long (at most {MAX_QUERY_LENGTH} characters)."
            raise ValidationError(msg, errors={"q": [msg]})
        return await self._places.search(text, limit=max(1, min(limit, MAX_RESULT_LIMIT)))
