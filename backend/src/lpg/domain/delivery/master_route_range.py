"""Is a customer's address on the road between a master route's Start and End?

Feature 82, ADR-084. When an admin puts customers on a master route the system
says, for each address, whether it lies within `MASTER_ROUTE_RANGE_KM` of the
road from Start (through any via points) to End, so a customer who is far from
the route is noticed. The check is advisory: an address outside the range can
still ride the route.

Pure functions, no I/O. The straight line through the road's points is used,
not a drawn driving path, so the answer is the same before a route is saved
(the admin's form) and after (its details).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from lpg.domain.delivery.route_matcher import distance_to_line_km

if TYPE_CHECKING:
    from collections.abc import Sequence

    from lpg.domain.delivery.route_plan import GeoPoint

#: How far from the road an address may be and still count as on the route
#: (owner decision, 2026-12-16): fixed, not set per route.
MASTER_ROUTE_RANGE_KM = 3.0


class RangeStatus(StrEnum):
    INSIDE = "inside"
    OUTSIDE = "outside"
    #: The address has no map pin, or the road's ends are not on the map yet.
    UNCHECKED = "unchecked"


@dataclass(frozen=True, slots=True)
class RangeCheck:
    status: RangeStatus
    #: Distance from the road in km; None when the status is `UNCHECKED`.
    distance_km: float | None = None


def road_line(
    start: GeoPoint, end: GeoPoint, via_points: Sequence[GeoPoint] = ()
) -> list[GeoPoint]:
    """The road's points in travel order, or [] when it cannot be drawn: it
    needs the Start and the End both on the map."""
    if not (start.located and end.located):
        return []
    return [start, *(p for p in via_points if p.located), end]


def check_range(
    line: Sequence[GeoPoint], latitude: float | None, longitude: float | None
) -> RangeCheck:
    """Where an address with this pin sits against `line` (see `road_line`)."""
    if latitude is None or longitude is None or len(line) < 2:
        return RangeCheck(RangeStatus.UNCHECKED)
    distance = distance_to_line_km(latitude, longitude, line)
    status = RangeStatus.INSIDE if distance <= MASTER_ROUTE_RANGE_KM else RangeStatus.OUTSIDE
    return RangeCheck(status, round(distance, 3))
