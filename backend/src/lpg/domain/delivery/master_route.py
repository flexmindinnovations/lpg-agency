"""A master route: a road an agency drives again and again.

Feature 82, "Master routes" (ADR-084). The admin creates a master route once -
a start, an end, the road between, how far either side of it counts, the
pincodes it also covers, and when it stops taking orders - and each day *starts*
it: that creates a trip (`Route`) for the date with the day's driver and van.

A master route is never deleted, only deactivated, so the trips already run on
it keep their link. Editing it changes future trips; a trip keeps what it copied.

Pure domain, no I/O. planning/features/82-route-based-dispatch/PLAN.md
"""

from __future__ import annotations

import uuid  # noqa: TC003
from datetime import time  # noqa: TC003
from typing import TYPE_CHECKING

from lpg.domain.common.base import AggregateRoot, InvariantViolation
from lpg.domain.delivery.route_plan import (
    DEFAULT_CORRIDOR_KM,
    MAX_CORRIDOR_KM,
    MAX_VIA_POINTS,
    GeoPoint,
)

if TYPE_CHECKING:
    from collections.abc import Iterable

MAX_NAME_LENGTH = 120


class MasterRoute(AggregateRoot):
    """Invariants:

    - the name is not blank and at most `MAX_NAME_LENGTH` characters
      (uniqueness per agency is checked by the use case);
    - the corridor is more than 0 and at most `MAX_CORRIDOR_KM`;
    - at most `MAX_VIA_POINTS` via points; a path has at least two points;
    - every covered pincode is six digits.
    """

    __slots__ = (
        "_branch_id",
        "_corridor_km",
        "_covered_pincodes",
        "_cutoff_time",
        "_default_driver_id",
        "_default_vehicle_id",
        "_end",
        "_is_active",
        "_name",
        "_path",
        "_start",
        "_tenant_id",
        "_via_points",
    )

    def __init__(
        self,
        *,
        master_route_id: uuid.UUID,
        tenant_id: uuid.UUID,
        branch_id: uuid.UUID,
        name: str,
        start: GeoPoint,
        end: GeoPoint,
        via_points: Iterable[GeoPoint] = (),
        path: Iterable[GeoPoint] = (),
        corridor_km: float = DEFAULT_CORRIDOR_KM,
        covered_pincodes: Iterable[str] = (),
        cutoff_time: time | None = None,
        default_driver_id: uuid.UUID | None = None,
        default_vehicle_id: uuid.UUID | None = None,
        is_active: bool = True,
        version: int = 1,
    ) -> None:
        super().__init__(master_route_id, version=version)
        self._tenant_id = tenant_id
        self._branch_id = branch_id
        self._is_active = is_active
        self._apply(
            name=name,
            start=start,
            end=end,
            via_points=via_points,
            path=path,
            corridor_km=corridor_km,
            covered_pincodes=covered_pincodes,
            cutoff_time=cutoff_time,
            default_driver_id=default_driver_id,
            default_vehicle_id=default_vehicle_id,
        )

    def _apply(
        self,
        *,
        name: str,
        start: GeoPoint,
        end: GeoPoint,
        via_points: Iterable[GeoPoint],
        path: Iterable[GeoPoint],
        corridor_km: float,
        covered_pincodes: Iterable[str],
        cutoff_time: time | None,
        default_driver_id: uuid.UUID | None,
        default_vehicle_id: uuid.UUID | None,
    ) -> None:
        name = name.strip()
        if not name:
            msg = "A master route needs a name."
            raise InvariantViolation(msg)
        if len(name) > MAX_NAME_LENGTH:
            msg = f"A master route's name can be at most {MAX_NAME_LENGTH} characters."
            raise InvariantViolation(msg)
        if not 0.0 < corridor_km <= MAX_CORRIDOR_KM:
            msg = f"Corridor must be more than 0 and at most {MAX_CORRIDOR_KM:g} km."
            raise InvariantViolation(msg)
        via = tuple(via_points)
        if len(via) > MAX_VIA_POINTS:
            msg = f"A route can have at most {MAX_VIA_POINTS} via points."
            raise InvariantViolation(msg)
        line = tuple(path)
        if line and len(line) < 2:
            msg = "A path needs at least two points."
            raise InvariantViolation(msg)
        if not all(p.located for p in (*via, *line)):
            msg = "Via points and the road path need map positions."
            raise InvariantViolation(msg)
        pincodes = frozenset(covered_pincodes)
        for pincode in pincodes:
            if len(pincode) != 6 or not pincode.isdigit():
                msg = f"'{pincode}' is not a 6-digit pincode."
                raise InvariantViolation(msg)
        self._name = name
        self._start = start
        self._end = end
        self._via_points = via
        self._path = line
        self._corridor_km = corridor_km
        self._covered_pincodes = pincodes
        self._cutoff_time = cutoff_time
        self._default_driver_id = default_driver_id
        self._default_vehicle_id = default_vehicle_id

    def update(
        self,
        *,
        name: str,
        start: GeoPoint,
        end: GeoPoint,
        via_points: Iterable[GeoPoint],
        path: Iterable[GeoPoint],
        corridor_km: float,
        covered_pincodes: Iterable[str],
        cutoff_time: time | None,
        default_driver_id: uuid.UUID | None,
        default_vehicle_id: uuid.UUID | None,
    ) -> None:
        """Replace the road and rules. A deactivated master route stays so."""
        self._apply(
            name=name,
            start=start,
            end=end,
            via_points=via_points,
            path=path,
            corridor_km=corridor_km,
            covered_pincodes=covered_pincodes,
            cutoff_time=cutoff_time,
            default_driver_id=default_driver_id,
            default_vehicle_id=default_vehicle_id,
        )

    def deactivate(self) -> None:
        self._is_active = False

    def activate(self) -> None:
        self._is_active = True

    @property
    def tenant_id(self) -> uuid.UUID:
        return self._tenant_id

    @property
    def branch_id(self) -> uuid.UUID:
        return self._branch_id

    @property
    def name(self) -> str:
        return self._name

    @property
    def start(self) -> GeoPoint:
        return self._start

    @property
    def end(self) -> GeoPoint:
        return self._end

    @property
    def via_points(self) -> tuple[GeoPoint, ...]:
        return self._via_points

    @property
    def path(self) -> tuple[GeoPoint, ...]:
        return self._path

    @property
    def corridor_km(self) -> float:
        return self._corridor_km

    @property
    def covered_pincodes(self) -> frozenset[str]:
        return self._covered_pincodes

    @property
    def cutoff_time(self) -> time | None:
        """Time of day (India time) the route stops taking orders; None = no cutoff."""
        return self._cutoff_time

    @property
    def default_driver_id(self) -> uuid.UUID | None:
        return self._default_driver_id

    @property
    def default_vehicle_id(self) -> uuid.UUID | None:
        return self._default_vehicle_id

    @property
    def is_active(self) -> bool:
        return self._is_active
