"""Putting a new delivery address on the map (feature 82)."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest

from lpg.application.customer.address_geocoding import PlaceSearchAddressGeocoder
from lpg.application.customer.use_cases import (
    AddCustomerAddressCommand,
    AddCustomerAddressUseCase,
    RegisterCustomerCommand,
    RegisterCustomerUseCase,
    UpdateCustomerAddressCommand,
    UpdateCustomerAddressUseCase,
)
from lpg.application.delivery.place_search import (
    PlaceSearchLimitReachedError,
    PlaceSearchUnavailableError,
    PlaceSuggestion,
)
from lpg.domain.customer.customer import Customer


class _Places:
    def __init__(self, *answers: list[PlaceSuggestion] | Exception) -> None:
        self._answers = list(answers)
        self.queries: list[str] = []

    async def search(self, query: str, *, limit: int) -> list[PlaceSuggestion]:  # noqa: ARG002
        self.queries.append(query)
        answer = self._answers.pop(0) if self._answers else []
        if isinstance(answer, Exception):
            raise answer
        return answer


def _place(pincode: str | None, latitude: float = 18.5, longitude: float = 73.8) -> PlaceSuggestion:
    return PlaceSuggestion("somewhere", latitude, longitude, pincode)


async def _locate(places: _Places) -> tuple[float, float] | None:
    return await PlaceSearchAddressGeocoder(places).locate(
        line_1="12 MG Road", area="Camp", city="Pune", pincode="411001"
    )


async def test_the_first_result_with_the_same_pincode_is_the_pin() -> None:
    places = _Places([_place("411002", 1, 1), _place("411001", 18.51, 73.87)])
    assert await _locate(places) == (18.51, 73.87)
    assert places.queries == ["12 MG Road, Camp, Pune, 411001"]


async def test_a_result_in_another_pincode_is_never_taken() -> None:
    places = _Places([_place("411002")], [_place(None)])
    assert await _locate(places) is None


async def test_when_the_street_is_unknown_the_neighbourhood_is_tried() -> None:
    places = _Places([], [_place("411001", 18.52, 73.86)])
    assert await _locate(places) == (18.52, 73.86)
    assert places.queries == ["12 MG Road, Camp, Pune, 411001", "Camp, Pune, 411001"]


@pytest.mark.parametrize(
    "error", [PlaceSearchLimitReachedError("used up"), PlaceSearchUnavailableError("down")]
)
async def test_an_outage_gives_no_pin_and_asks_only_once(error: Exception) -> None:
    places = _Places(error, [_place("411001")])
    assert await _locate(places) is None
    assert len(places.queries) == 1


async def test_with_no_area_only_one_query_is_made() -> None:
    places = _Places([])
    found = await PlaceSearchAddressGeocoder(places).locate(
        line_1="12 MG Road", area=None, city="Pune", pincode="411001"
    )
    assert found is None
    assert len(places.queries) == 2  # street query, then city + pincode


@pytest.fixture
def uow() -> MagicMock:
    unit = MagicMock()
    unit.commit = AsyncMock()
    return unit


@pytest.fixture
def repo() -> MagicMock:
    repository = MagicMock()
    repository.next_id = MagicMock(return_value=uuid.uuid4())
    repository.save = AsyncMock()
    repository.get_by_phone = AsyncMock(return_value=None)
    repository.get_by_consumer_number = AsyncMock(return_value=None)
    repository.get_by_id = AsyncMock(return_value=None)
    return repository


def _customer() -> Customer:
    return Customer(
        customer_id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        branch_id=uuid.uuid4(),
        consumer_number="CN-1",
        full_name="Jane Doe",
        phone_number="+919000000000",
    )


class _Geocoder:
    def __init__(self, found: tuple[float, float] | None) -> None:
        self.found = found
        self.calls = 0

    async def locate(
        self,
        **_: str | None,
    ) -> tuple[float, float] | None:
        self.calls += 1
        return self.found


def _add(
    customer: Customer, latitude: float | None = None, longitude: float | None = None
) -> AddCustomerAddressCommand:
    return AddCustomerAddressCommand(
        customer_id=customer.id,
        line_1="12 MG Road",
        city="Pune",
        pincode="411001",
        latitude=latitude,
        longitude=longitude,
    )


async def test_a_new_address_gets_the_pin_the_geocoder_finds(
    repo: MagicMock, uow: MagicMock
) -> None:
    customer = _customer()
    repo.get_by_id.return_value = customer
    await AddCustomerAddressUseCase(repo, uow, _Geocoder((18.5, 73.8))).execute(_add(customer))
    address = customer.addresses[0]
    assert (address.latitude, address.longitude) == (18.5, 73.8)


async def test_a_pin_the_user_dropped_is_kept_and_nothing_is_looked_up(
    repo: MagicMock, uow: MagicMock
) -> None:
    customer = _customer()
    repo.get_by_id.return_value = customer
    geocoder = _Geocoder((1.0, 1.0))
    await AddCustomerAddressUseCase(repo, uow, geocoder).execute(
        _add(customer, latitude=19.0, longitude=74.0)
    )
    assert (customer.addresses[0].latitude, customer.addresses[0].longitude) == (19.0, 74.0)
    assert geocoder.calls == 0


async def test_an_address_still_saves_without_a_pin_when_nothing_is_found(
    repo: MagicMock, uow: MagicMock
) -> None:
    customer = _customer()
    repo.get_by_id.return_value = customer
    await AddCustomerAddressUseCase(repo, uow, _Geocoder(None)).execute(_add(customer))
    assert customer.addresses[0].latitude is None
    uow.commit.assert_awaited_once()


async def test_without_a_geocoder_nothing_changes(repo: MagicMock, uow: MagicMock) -> None:
    customer = _customer()
    repo.get_by_id.return_value = customer
    await AddCustomerAddressUseCase(repo, uow).execute(_add(customer))
    assert customer.addresses[0].latitude is None


async def test_editing_an_address_looks_it_up_again(repo: MagicMock, uow: MagicMock) -> None:
    customer = _customer()
    address_id = customer.add_address(line_1="Old", city="Pune", pincode="411001")
    repo.get_by_id.return_value = customer
    await UpdateCustomerAddressUseCase(repo, uow, _Geocoder((18.6, 73.9))).execute(
        UpdateCustomerAddressCommand(
            customer_id=customer.id,
            address_id=address_id,
            line_1="New",
            city="Pune",
            pincode="411001",
        )
    )
    assert (customer.addresses[0].latitude, customer.addresses[0].longitude) == (18.6, 73.9)


async def test_registering_a_customer_with_an_address_looks_it_up(
    repo: MagicMock, uow: MagicMock
) -> None:
    customer = await RegisterCustomerUseCase(repo, uow, _Geocoder((18.7, 73.7))).execute(
        RegisterCustomerCommand(
            tenant_id=uuid.uuid4(),
            branch_id=uuid.uuid4(),
            consumer_number="CN-2",
            full_name="Jane",
            phone_number="+919000000001",
            line_1="1 Road",
            city="Pune",
            pincode="411001",
        )
    )
    assert (customer.addresses[0].latitude, customer.addresses[0].longitude) == (18.7, 73.7)
