"""Put a new delivery address on the map (feature 82).

Route-based dispatch maps an order to a route by where the address is, so an
address saved without a pin is looked up once, when it is saved. The lookup is
best effort: if the map service is down, over its quota or finds nothing the
address still saves, with no pin, and appears in the "needs a location" list
for the office to fix.

A result is accepted only when its pincode equals the address's pincode. A
street-level guess in the wrong town would route an order to the wrong van
silently; an unlocated address is visible and fixable.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from lpg.application.common.errors import ServiceUnavailableError
from lpg.config.logging import get_logger

if TYPE_CHECKING:
    from lpg.application.delivery.place_search import PlaceSearchPort

_logger = get_logger(__name__)

Coordinate = tuple[float, float]


class AddressGeocoder(Protocol):
    async def locate(
        self, *, line_1: str, area: str | None, city: str | None, pincode: str
    ) -> Coordinate | None:
        """(latitude, longitude) of the address, or None. Never raises."""
        ...


class PlaceSearchAddressGeocoder:
    """`AddressGeocoder` over the same `PlaceSearchPort` the route search uses."""

    def __init__(self, places: PlaceSearchPort) -> None:
        self._places = places

    async def locate(
        self, *, line_1: str, area: str | None, city: str | None, pincode: str
    ) -> Coordinate | None:
        # The street first, then the neighbourhood: a house number is often
        # unknown to the map while the area is.
        for parts in ((line_1, area, city, pincode), (area, city, pincode)):
            query = ", ".join(p.strip() for p in parts if p and p.strip())
            if not query or query == pincode:
                continue
            try:
                places = await self._places.search(query, limit=5)
            except ServiceUnavailableError as exc:
                _logger.info("address_geocoding_skipped", reason=exc.error_code)
                return None  # no point asking again while the service is out
            for place in places:
                if place.pincode == pincode:
                    return place.latitude, place.longitude
        return None
