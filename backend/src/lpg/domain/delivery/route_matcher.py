"""Which route does an order belong on? Pure rules, no I/O.

Feature 82 (route-based dispatch). First rule that applies wins:

1. **Fixed route** - the admin linked the customer's address to this route.
2. **On the path** - the address is within the route's corridor of its path.
   The nearest route wins; routes about as near (within 100 m) are told apart by
   the most room left in the van.
3. **Same pincode** - the route lists the order's pincode (also the only rule
   that can work for an address with no coordinates).
4. **No match** - `None`: the order waits in the Unrouted queue.

The caller passes only the routes that are open for the order's date. A route
whose cutoff has passed is skipped here; rolling the order to the next day and
telling the customer is the cutoff use case's job, not this one's.

Distance is the straight-line distance on the earth's surface, measured to the
route's path (or, with no path, the line through its start, via points and end).
Near either end the corridor is a circle around that end, so an address beyond
the start or end is out of the route once it is further than the corridor.

planning/features/82-route-based-dispatch/PLAN.md, "Mapping an order to a route"
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from itertools import pairwise
from typing import TYPE_CHECKING, Final, Literal

if TYPE_CHECKING:
    import uuid
    from collections.abc import Sequence
    from datetime import datetime

    from lpg.domain.delivery.route_plan import GeoPoint, RoutePlan

MatchRule = Literal["fixed", "path", "pincode"]

_EARTH_RADIUS_KM: Final = 6371.0088
#: Routes this close to the address (km) count as equally near.
_NEAR_TIE_KM: Final = 0.1


@dataclass(frozen=True, slots=True)
class OrderLocation:
    """Where an order is going, as far as it is known."""

    latitude: float | None = None
    longitude: float | None = None
    pincode: str | None = None
    #: The master route the admin linked the customer's address to, if any
    #: (ADR-084): the order goes to that master route's trip for the day.
    fixed_master_route_id: uuid.UUID | None = None

    @property
    def has_coordinates(self) -> bool:
        return self.latitude is not None and self.longitude is not None


@dataclass(frozen=True, slots=True)
class RouteCandidate:
    """A route open for the order's date."""

    route_id: uuid.UUID
    plan: RoutePlan | None
    #: Cylinders (or load units) still free in the van.
    room: int = 0


@dataclass(frozen=True, slots=True)
class RouteMatch:
    route_id: uuid.UUID
    rule: MatchRule
    #: Straight-line distance to the path, only for the `path` rule.
    distance_km: float | None = None


_PINCODE_IN_TEXT = re.compile(r"(?<!\d)[1-9]\d{5}(?!\d)")


def pincode_from_address_line(address_line: str) -> str | None:
    """The pincode in an order's one-line delivery address (it is the last
    part of `CustomerAddress.one_line`); the last 6-digit run wins, since a
    house number or phone digits come earlier in the line."""
    found = _PINCODE_IN_TEXT.findall(address_line)
    return found[-1] if found else None


def distance_to_line_km(latitude: float, longitude: float, line: Sequence[GeoPoint]) -> float:
    """Shortest distance (km) from a point to a polyline of points. Points that
    have no map position are left out."""
    line = [point for point in line if point.located]
    if not line:
        msg = "A line needs at least one point."
        raise ValueError(msg)
    if len(line) == 1:
        return _segment_distance_km(latitude, longitude, line[0], line[0])
    return min(_segment_distance_km(latitude, longitude, a, b) for a, b in pairwise(line))


def _segment_distance_km(latitude: float, longitude: float, a: GeoPoint, b: GeoPoint) -> float:
    # Flat map centred on the address: fine over the tens of km a route spans.
    cos_lat = math.cos(math.radians(latitude))

    def to_xy(point: GeoPoint) -> tuple[float, float]:
        if point.latitude is None or point.longitude is None:
            msg = "Distances are measured to points that have a map position."
            raise ValueError(msg)
        x = math.radians(_wrap_degrees(point.longitude - longitude)) * cos_lat * _EARTH_RADIUS_KM
        y = math.radians(point.latitude - latitude) * _EARTH_RADIUS_KM
        return x, y

    ax, ay = to_xy(a)
    bx, by = to_xy(b)
    dx, dy = bx - ax, by - ay
    length_sq = dx * dx + dy * dy
    # The address is the origin, so the nearest point on the segment is where
    # t = -(A.d) / |d|^2, held to the segment's ends.
    t = 0.0 if length_sq == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / length_sq))
    return math.hypot(ax + t * dx, ay + t * dy)


def _wrap_degrees(delta: float) -> float:
    return (delta + 180.0) % 360.0 - 180.0


class RouteMatcher:
    """Chooses a route for an order from the routes open that day."""

    def match(
        self,
        order: OrderLocation,
        candidates: Sequence[RouteCandidate],
        *,
        now: datetime,
    ) -> RouteMatch | None:
        open_routes = [c for c in candidates if not _past_cutoff(c, now)]
        # A trip of a master route takes the customers linked to the route and
        # the orders staff add by hand; it does not also gather orders by the
        # road or by pincode. Those two rules are for one-off routes.
        one_off = [c for c in open_routes if not _is_master_trip(c)]
        return (
            self._fixed(order, open_routes)
            or self._on_path(order, one_off)
            or self._by_pincode(order, one_off)
        )

    @staticmethod
    def _fixed(order: OrderLocation, routes: Sequence[RouteCandidate]) -> RouteMatch | None:
        if order.fixed_master_route_id is None:
            return None
        trips = [
            r
            for r in routes
            if r.plan is not None and r.plan.master_route_id == order.fixed_master_route_id
        ]
        if not trips:
            return None
        best = min(trips, key=lambda r: (-r.room, str(r.route_id)))
        return RouteMatch(best.route_id, "fixed")

    @staticmethod
    def _on_path(order: OrderLocation, routes: Sequence[RouteCandidate]) -> RouteMatch | None:
        if order.latitude is None or order.longitude is None:
            return None
        within: list[tuple[float, RouteCandidate]] = []
        for route in routes:
            if route.plan is None:
                continue
            distance = distance_to_line_km(order.latitude, order.longitude, route.plan.line)
            if distance <= route.plan.corridor_km:
                within.append((distance, route))
        if not within:
            return None
        nearest = min(distance for distance, _ in within)
        best = min(
            (item for item in within if item[0] - nearest <= _NEAR_TIE_KM),
            key=lambda item: (-item[1].room, item[0], str(item[1].route_id)),
        )
        return RouteMatch(best[1].route_id, "path", round(best[0], 3))

    @staticmethod
    def _by_pincode(order: OrderLocation, routes: Sequence[RouteCandidate]) -> RouteMatch | None:
        if not order.pincode:
            return None
        listing = [
            r for r in routes if r.plan is not None and order.pincode in r.plan.covered_pincodes
        ]
        if not listing:
            return None
        best = min(listing, key=lambda r: (-r.room, str(r.route_id)))
        return RouteMatch(best.route_id, "pincode")


def _is_master_trip(candidate: RouteCandidate) -> bool:
    return candidate.plan is not None and candidate.plan.master_route_id is not None


def _past_cutoff(candidate: RouteCandidate, now: datetime) -> bool:
    plan = candidate.plan
    return plan is not None and plan.cutoff_at is not None and now >= plan.cutoff_at
