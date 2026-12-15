"""RouteMatcher - the rules that put an order on a route (feature 82)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from lpg.domain.delivery.route_matcher import (
    OrderLocation,
    RouteCandidate,
    RouteMatch,
    RouteMatcher,
    distance_to_line_km,
)
from lpg.domain.delivery.route_plan import GeoPoint, RoutePlan

NOW = datetime(2026, 12, 14, 8, 0, tzinfo=UTC)

# A straight road due east along latitude 18.50: 0.1 degree of longitude is
# about 10.55 km there, and 0.01 degree of latitude about 1.11 km.
START = GeoPoint(18.50, 73.80, "A")
END = GeoPoint(18.50, 74.00, "B")


def _plan(**kwargs: object) -> RoutePlan:
    defaults: dict[str, object] = {"number": "RT-1", "start": START, "end": END}
    defaults.update(kwargs)
    return RoutePlan(**defaults)  # type: ignore[arg-type]


def _route(room: int = 10, **plan: object) -> RouteCandidate:
    return RouteCandidate(uuid.uuid4(), _plan(**plan), room=room)


def _match(order: OrderLocation, *routes: RouteCandidate, now: datetime = NOW) -> RouteMatch | None:
    return RouteMatcher().match(order, list(routes), now=now)


def _at(latitude: float, longitude: float, **kwargs: object) -> OrderLocation:
    return OrderLocation(latitude=latitude, longitude=longitude, **kwargs)  # type: ignore[arg-type]


def test_an_address_on_the_road_joins_the_route() -> None:
    route = _route()
    match = _match(_at(18.50, 73.90), route)
    assert match is not None
    assert (match.route_id, match.rule) == (route.route_id, "path")
    assert match.distance_km == pytest.approx(0.0, abs=0.01)


def test_an_address_inside_the_corridor_joins_and_one_outside_does_not() -> None:
    route = _route(corridor_km=3)
    # 0.02 degree of latitude is about 2.2 km, 0.03 about 3.3 km
    assert _match(_at(18.52, 73.90), route) is not None
    assert _match(_at(18.53, 73.90), route) is None


def test_the_corridor_can_be_set_per_route() -> None:
    assert _match(_at(18.53, 73.90), _route(corridor_km=5)) is not None


def test_an_address_beyond_either_end_is_out_unless_within_the_corridor_of_that_end() -> None:
    route = _route(corridor_km=3)
    assert _match(_at(18.50, 73.70), route) is None  # about 10 km before the start
    assert _match(_at(18.50, 74.10), route) is None  # about 10 km past the end
    assert _match(_at(18.50, 73.78), route) is not None  # about 2 km before the start


def test_a_bend_in_the_road_path_is_followed_not_the_straight_line() -> None:
    bend = (GeoPoint(18.50, 73.80), GeoPoint(18.60, 73.90), GeoPoint(18.50, 74.00))
    route = _route(path=bend)
    assert _match(_at(18.60, 73.90), route) is not None  # at the bend
    assert _match(_at(18.50, 73.90), route) is None  # on the straight line, far from the road


def test_with_no_path_the_line_runs_through_the_via_points() -> None:
    route = _route(via_points=(GeoPoint(18.60, 73.90, "V"),))
    assert _match(_at(18.60, 73.90), route) is not None
    assert _match(_at(18.50, 73.90), route) is None


def test_the_nearest_route_wins() -> None:
    far = _route(room=50, corridor_km=5)
    near = RouteCandidate(
        uuid.uuid4(), _plan(start=GeoPoint(18.51, 73.80), end=GeoPoint(18.51, 74.0)), room=1
    )
    match = _match(_at(18.512, 73.90), far, near)
    assert match is not None
    assert match.route_id == near.route_id


def test_routes_about_as_near_are_told_apart_by_room_in_the_van() -> None:
    little = _route(room=2)
    lots = _route(room=40)
    match = _match(_at(18.50, 73.90), little, lots)
    assert match is not None
    assert match.route_id == lots.route_id


def test_the_customers_master_route_beats_a_nearer_route() -> None:
    master = uuid.uuid4()
    nearer = _route(room=40)
    fixed = RouteCandidate(
        uuid.uuid4(),
        _plan(start=GeoPoint(18.60, 73.80), end=GeoPoint(18.60, 74.0), master_route_id=master),
    )
    match = _match(_at(18.50, 73.90, fixed_master_route_id=master), nearer, fixed)
    assert match is not None
    assert (match.route_id, match.rule) == (fixed.route_id, "fixed")


def test_when_a_master_route_has_two_trips_that_day_the_one_with_most_room_wins() -> None:
    master = uuid.uuid4()
    small = _route(room=3, master_route_id=master)
    large = _route(room=30, master_route_id=master)
    match = _match(_at(18.50, 73.90, fixed_master_route_id=master), small, large)
    assert match is not None
    assert (match.route_id, match.rule) == (large.route_id, "fixed")


def test_a_master_route_with_no_trip_that_day_falls_through_to_the_other_rules() -> None:
    route = _route()
    match = _match(_at(18.50, 73.90, fixed_master_route_id=uuid.uuid4()), route)
    assert match is not None
    assert (match.route_id, match.rule) == (route.route_id, "path")


def test_a_trip_of_a_master_route_does_not_gather_orders_by_the_road() -> None:
    trip = _route(master_route_id=uuid.uuid4())  # an order is right on its road
    assert _match(_at(18.50, 73.90), trip) is None


def test_a_trip_of_a_master_route_does_not_gather_orders_by_pincode() -> None:
    trip = _route(master_route_id=uuid.uuid4(), covered_pincodes=("411001",))
    assert _match(OrderLocation(pincode="411001"), trip) is None


def test_a_trip_of_a_master_route_still_takes_its_linked_customers() -> None:
    master = uuid.uuid4()
    trip = _route(master_route_id=master)
    match = _match(_at(18.50, 73.90, fixed_master_route_id=master), trip)
    assert match is not None
    assert (match.route_id, match.rule) == (trip.route_id, "fixed")


def test_the_road_still_finds_a_one_off_route_when_a_master_trip_is_also_open() -> None:
    master_trip = _route(master_route_id=uuid.uuid4())
    one_off = _route()
    match = _match(_at(18.50, 73.90), master_trip, one_off)
    assert match is not None
    assert (match.route_id, match.rule) == (one_off.route_id, "path")


def test_the_pincode_rule_works_without_coordinates() -> None:
    route = _route(covered_pincodes=frozenset({"411001"}))
    match = _match(OrderLocation(pincode="411001"), route)
    assert match is not None
    assert (match.route_id, match.rule, match.distance_km) == (route.route_id, "pincode", None)


def test_the_pincode_rule_applies_when_the_address_is_off_every_path() -> None:
    route = _route(covered_pincodes=frozenset({"411001"}))
    match = _match(_at(19.50, 73.90, pincode="411001"), route)
    assert match is not None
    assert match.rule == "pincode"


def test_the_path_rule_beats_the_pincode_rule() -> None:
    by_pincode = _route(covered_pincodes=frozenset({"411001"}))
    on_path = RouteCandidate(
        uuid.uuid4(), _plan(start=GeoPoint(18.60, 73.80), end=GeoPoint(18.60, 74.0))
    )
    match = _match(_at(18.60, 73.90, pincode="411001"), by_pincode, on_path)
    assert match is not None
    assert (match.route_id, match.rule) == (on_path.route_id, "path")


def test_two_routes_listing_the_pincode_go_to_the_one_with_more_room() -> None:
    little = _route(room=2, covered_pincodes=frozenset({"411001"}))
    lots = _route(room=9, covered_pincodes=frozenset({"411001"}))
    match = _match(OrderLocation(pincode="411001"), little, lots)
    assert match is not None
    assert match.route_id == lots.route_id


@pytest.mark.parametrize(
    "order",
    [
        OrderLocation(),
        OrderLocation(pincode="560001"),
        OrderLocation(latitude=18.5),  # half a coordinate is no coordinate
        _at(19.5, 73.9),
    ],
)
def test_an_order_nothing_matches_is_unrouted(order: OrderLocation) -> None:
    assert _match(order, _route(covered_pincodes=frozenset({"411001"}))) is None


def test_no_open_routes_means_unrouted() -> None:
    assert _match(_at(18.50, 73.90)) is None


def test_a_route_without_a_plan_is_never_matched() -> None:
    # An old-style trip has no road, no pincodes and no master route.
    old_style = RouteCandidate(uuid.uuid4(), None, room=99)
    assert _match(_at(18.50, 73.90, pincode="411001"), old_style) is None
    assert _match(_at(18.50, 73.90, fixed_master_route_id=uuid.uuid4()), old_style) is None


def test_a_route_past_its_cutoff_is_skipped() -> None:
    cutoff = NOW - timedelta(minutes=1)
    closed = _route(room=99, cutoff_at=cutoff)
    open_ = _route(room=1, cutoff_at=NOW + timedelta(hours=1))
    match = _match(_at(18.50, 73.90), closed, open_)
    assert match is not None
    assert match.route_id == open_.route_id
    assert _match(_at(18.50, 73.90), closed) is None


def test_the_cutoff_moment_itself_is_closed() -> None:
    assert _match(_at(18.50, 73.90), _route(cutoff_at=NOW)) is None


def test_a_closed_trip_of_the_customers_master_route_is_not_chosen() -> None:
    master = uuid.uuid4()
    fixed = _route(cutoff_at=NOW - timedelta(hours=1), master_route_id=master)
    assert _match(_at(18.50, 73.90, fixed_master_route_id=master), fixed) is None


def test_distance_to_a_line_is_the_distance_to_its_nearest_point() -> None:
    line = (START, END)
    assert distance_to_line_km(18.52, 73.90, line) == pytest.approx(2.22, abs=0.05)
    # past the end the nearest point is the end itself
    assert distance_to_line_km(18.50, 74.10, line) == pytest.approx(10.55, abs=0.1)


def test_distance_to_a_single_point_and_to_nothing() -> None:
    assert distance_to_line_km(18.5, 73.9, (GeoPoint(18.5, 73.9),)) == pytest.approx(0.0)
    with pytest.raises(ValueError, match="at least one point"):
        distance_to_line_km(18.5, 73.9, ())


def test_a_route_across_the_antimeridian_is_measured_the_short_way() -> None:
    line = (GeoPoint(0.0, 179.9), GeoPoint(0.0, -179.9))
    assert distance_to_line_km(0.0, 180.0, line) == pytest.approx(0.0, abs=0.01)


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("12 MG Road, Camp, Pune, Pune, Maharashtra, 411001", "411001"),
        ("Flat 400012, Tower B, Pune, 411001", "411001"),
        ("Plot 5, Lonavala", None),
        ("Block 1234567, Pune", None),  # seven digits is not a pincode
        ("PO Box 012345, Pune", None),  # a pincode never starts with 0
        ("", None),
    ],
)
def test_the_pincode_is_read_from_the_end_of_an_address_line(
    line: str, expected: str | None
) -> None:
    from lpg.domain.delivery.route_matcher import pincode_from_address_line

    assert pincode_from_address_line(line) == expected
