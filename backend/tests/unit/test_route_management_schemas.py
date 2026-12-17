"""The request and response shapes of the master route API (feature 82)."""

from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from lpg.api.v1.routers.route_management import _member_response
from lpg.api.v1.schemas.route_management import (
    CheckMasterRouteCustomersRequest,
    GeoPointSchema,
)
from lpg.application.delivery.ports import MasterRouteMember
from lpg.domain.delivery.master_route_range import road_line
from lpg.domain.delivery.route_plan import GeoPoint

START = GeoPoint(18.50, 73.80, "Kondhwa")
END = GeoPoint(18.50, 74.00, "Pimpri Chinchwad")


def _member(latitude: float | None, longitude: float | None) -> MasterRouteMember:
    return MasterRouteMember(
        address_id=uuid.uuid4(),
        customer_id=uuid.uuid4(),
        customer_name="Asha Gas Stores",
        phone_number="9000000000",
        line_1="12 Market Road",
        area=None,
        city="Pune",
        pincode="411048",
        latitude=latitude,
        longitude=longitude,
    )


class TestGeoPointSchema:
    def test_a_searched_place_has_a_position(self) -> None:
        point = GeoPointSchema(latitude=18.5, longitude=73.8, label="Kondhwa")

        assert (point.latitude, point.longitude) == (18.5, 73.8)

    def test_a_landmark_has_a_name_and_no_position(self) -> None:
        point = GeoPointSchema(label="Kondhwa")

        assert point.latitude is None
        assert point.longitude is None

    def test_the_name_is_tidied_so_every_screen_shows_it_the_same_way(self) -> None:
        assert GeoPointSchema(label="  Kondhwa,   Pune ").label == "Kondhwa, Pune"

    def test_a_place_with_no_position_needs_a_name(self) -> None:
        with pytest.raises(ValidationError):
            GeoPointSchema(label="   ")

    def test_half_a_position_is_refused(self) -> None:
        with pytest.raises(ValidationError):
            GeoPointSchema(latitude=18.5, label="Kondhwa")


class TestMemberResponse:
    def test_an_address_on_the_road_is_marked_inside(self) -> None:
        response = _member_response(_member(18.50, 73.90), road_line(START, END))

        assert response.range_status == "inside"
        assert response.distance_km == pytest.approx(0.0, abs=0.01)

    def test_an_address_far_from_the_road_is_marked_outside_with_its_distance(self) -> None:
        response = _member_response(_member(18.60, 73.90), road_line(START, END))

        assert response.range_status == "outside"
        assert response.distance_km is not None
        assert response.distance_km > 3

    def test_an_address_with_no_pin_is_unchecked(self) -> None:
        response = _member_response(_member(None, None), road_line(START, END))

        assert response.range_status == "unchecked"
        assert response.distance_km is None

    def test_a_check_request_may_come_before_the_road_is_chosen(self) -> None:
        request = CheckMasterRouteCustomersRequest(customer_ids=[uuid.uuid4()])

        assert request.start is None
        assert request.end is None

    def test_without_a_road_everything_is_unchecked(self) -> None:
        assert _member_response(_member(18.50, 73.90)).range_status == "unchecked"
