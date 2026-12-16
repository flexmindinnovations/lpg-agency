"""Is an address on the road between a master route's Start and End (ADR-084),
and the places a route may start or end at when search was down."""

from __future__ import annotations

from typing import Any, cast

import pytest

from lpg.application.common.errors import ValidationError
from lpg.application.delivery.route_management import CreateRouteCommand, CreateRouteUseCase
from lpg.domain.common.base import InvariantViolation
from lpg.domain.delivery.master_route_range import (
    MASTER_ROUTE_RANGE_KM,
    RangeStatus,
    check_range,
    road_line,
)
from lpg.domain.delivery.route_plan import GeoPoint, RoutePlan

# A straight road due east along latitude 18.50: 0.1 degree of longitude is
# about 10.55 km there, and 0.01 degree of latitude about 1.11 km.
START = GeoPoint(18.50, 73.80, "Kondhwa")
END = GeoPoint(18.50, 74.00, "Pimpri Chinchwad")
LANDMARK = GeoPoint(None, None, "Kondhwa, Pune")


class TestRange:
    def test_an_address_on_the_road_is_inside(self) -> None:
        check = check_range(road_line(START, END), 18.50, 73.90)

        assert check.status is RangeStatus.INSIDE
        assert check.distance_km == pytest.approx(0.0, abs=0.01)

    def test_an_address_within_three_km_of_the_road_is_inside(self) -> None:
        # 0.02 degree of latitude is about 2.2 km
        assert check_range(road_line(START, END), 18.52, 73.90).status is RangeStatus.INSIDE

    def test_an_address_more_than_three_km_from_the_road_is_outside_with_its_distance(self) -> None:
        check = check_range(road_line(START, END), 18.53, 73.90)  # about 3.3 km

        assert check.status is RangeStatus.OUTSIDE
        assert check.distance_km is not None
        assert check.distance_km > MASTER_ROUTE_RANGE_KM

    def test_an_address_far_beyond_either_end_is_outside(self) -> None:
        road = road_line(START, END)
        assert check_range(road, 18.50, 73.70).status is RangeStatus.OUTSIDE
        assert check_range(road, 18.50, 74.10).status is RangeStatus.OUTSIDE

    def test_the_via_points_bend_the_road(self) -> None:
        bend = GeoPoint(18.60, 73.90, "Talegaon")
        road = road_line(START, END, [bend])

        assert check_range(road, 18.60, 73.90).status is RangeStatus.INSIDE
        assert check_range(road, 18.50, 73.90).status is RangeStatus.OUTSIDE

    def test_an_address_with_no_map_pin_cannot_be_checked(self) -> None:
        check = check_range(road_line(START, END), None, None)

        assert check.status is RangeStatus.UNCHECKED
        assert check.distance_km is None

    def test_a_road_with_an_end_not_on_the_map_cannot_be_checked(self) -> None:
        assert road_line(LANDMARK, END) == []
        assert road_line(START, LANDMARK) == []
        assert check_range([], 18.50, 73.90).status is RangeStatus.UNCHECKED

    def test_via_points_not_on_the_map_are_left_out(self) -> None:
        assert road_line(START, END, [LANDMARK]) == [START, END]


class TestPlaces:
    def test_a_landmark_has_a_name_and_no_position(self) -> None:
        assert LANDMARK.located is False
        assert START.located is True

    def test_a_point_has_both_coordinates_or_neither(self) -> None:
        with pytest.raises(InvariantViolation):
            GeoPoint(18.5, None, "Half a point")
        with pytest.raises(InvariantViolation):
            GeoPoint(None, 73.8, "Half a point")

    def test_a_place_with_no_position_needs_a_name(self) -> None:
        with pytest.raises(InvariantViolation):
            GeoPoint(None, None, "  ")

    def test_a_plan_measures_only_the_points_that_are_on_the_map(self) -> None:
        plan = RoutePlan(number="RT-1", start=LANDMARK, end=END)

        assert plan.line == (END,)

    def test_a_plan_cannot_have_a_via_point_with_no_position(self) -> None:
        with pytest.raises(InvariantViolation):
            RoutePlan(number="RT-1", start=START, end=END, via_points=(LANDMARK,))


class TestOneOffRoutesNeedTheMap:
    """Only a trip of a master route may start or end at an unlocated landmark."""

    @staticmethod
    def _command(**kwargs: Any) -> CreateRouteCommand:
        import uuid
        from datetime import date

        defaults: dict[str, Any] = {
            "tenant_id": uuid.uuid4(),
            "branch_id": uuid.uuid4(),
            "driver_id": uuid.uuid4(),
            "vehicle_id": uuid.uuid4(),
            "route_day": date(2026, 12, 16),
            "start": LANDMARK,
            "end": END,
        }
        defaults.update(kwargs)
        return CreateRouteCommand(**defaults)

    async def test_a_one_off_route_from_a_landmark_is_refused(self) -> None:
        use_case = CreateRouteUseCase(*([cast("Any", None)] * 5))

        with pytest.raises(ValidationError):
            await use_case.execute(self._command())
