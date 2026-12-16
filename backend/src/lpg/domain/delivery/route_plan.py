"""What a route is *for*: where it starts and ends, the road between, how far
either side of that road it serves, and when it stops taking orders.

Feature 82 (route-based dispatch). A route used to be only "this driver in this
vehicle on this day"; orders were put on it one by one. A `RoutePlan` lets the
system map an order to a route by itself (see `RouteMatcher`).

Pure value objects, no I/O. The road path is a polyline of coordinates that an
outside service (or the admin's own start/end) supplied; nothing here calls one.

planning/features/82-route-based-dispatch/PLAN.md
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from lpg.domain.common.base import InvariantViolation

if TYPE_CHECKING:
    import uuid
    from datetime import datetime

#: Default distance either side of the path an order can be and still join the
#: route (owner decision, 2026-12-14). Adjustable per route.
DEFAULT_CORRIDOR_KM = 3.0
#: Upper bound, so a typo cannot make one route swallow a whole district.
MAX_CORRIDOR_KM = 25.0
MAX_VIA_POINTS = 20


@dataclass(frozen=True, slots=True)
class GeoPoint:
    """A named place, usually with its spot on the map.

    A landmark the admin typed while place search was down has a label but no
    coordinates yet (`located` is False); it can be found on the map later. A
    point has both coordinates or neither.
    """

    latitude: float | None
    longitude: float | None
    label: str = ""

    def __post_init__(self) -> None:
        if (self.latitude is None) != (self.longitude is None):
            msg = "A map point needs both latitude and longitude, or neither."
            raise InvariantViolation(msg)
        if self.latitude is None:
            if not self.label.strip():
                msg = "A place with no map position needs a name."
                raise InvariantViolation(msg)
            return
        if not -90.0 <= self.latitude <= 90.0:
            msg = f"Latitude {self.latitude} is outside -90..90."
            raise InvariantViolation(msg)
        if self.longitude is not None and not -180.0 <= self.longitude <= 180.0:
            msg = f"Longitude {self.longitude} is outside -180..180."
            raise InvariantViolation(msg)

    @property
    def located(self) -> bool:
        return self.latitude is not None and self.longitude is not None


@dataclass(frozen=True, slots=True)
class RoutePlan:
    """The route's number, ends, road path, corridor, cutoff and origin.

    `path` is the driving line from start to end through the via points, in
    travel order. When it is empty (the path service was unavailable, or the
    admin typed the ends by hand) the matcher falls back to the straight line
    through start, via points and end.
    """

    number: str
    start: GeoPoint
    end: GeoPoint
    via_points: tuple[GeoPoint, ...] = ()
    path: tuple[GeoPoint, ...] = ()
    corridor_km: float = DEFAULT_CORRIDOR_KM
    cutoff_at: datetime | None = None
    repeat_of: uuid.UUID | None = None
    covered_pincodes: frozenset[str] = field(default_factory=frozenset)
    #: The master route this trip is a day's run of (ADR-084); None for a one-off.
    master_route_id: uuid.UUID | None = None

    def __post_init__(self) -> None:
        if not self.number.strip():
            msg = "A route needs a number."
            raise InvariantViolation(msg)
        if not 0.0 < self.corridor_km <= MAX_CORRIDOR_KM:
            msg = f"Corridor must be more than 0 and at most {MAX_CORRIDOR_KM:g} km."
            raise InvariantViolation(msg)
        if len(self.via_points) > MAX_VIA_POINTS:
            msg = f"A route can have at most {MAX_VIA_POINTS} via points."
            raise InvariantViolation(msg)
        if not all(p.located for p in (*self.via_points, *self.path)):
            msg = "Via points and the road path need map positions."
            raise InvariantViolation(msg)
        if self.path and len(self.path) < 2:
            msg = "A path needs at least two points."
            raise InvariantViolation(msg)
        if self.cutoff_at is not None and self.cutoff_at.tzinfo is None:
            msg = "The cutoff must carry a time zone."
            raise InvariantViolation(msg)
        for pincode in self.covered_pincodes:
            if len(pincode) != 6 or not pincode.isdigit():
                msg = f"'{pincode}' is not a 6-digit pincode."
                raise InvariantViolation(msg)

    @property
    def line(self) -> tuple[GeoPoint, ...]:
        """The line orders are measured against: the road path if there is
        one, otherwise start → via points → end. Only the points that have a
        map position count: a landmark not found on the map yet is left out."""
        points = self.path or (self.start, *self.via_points, self.end)
        return tuple(p for p in points if p.located)
