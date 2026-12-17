"""Unit tests for order use cases.

Uses mocked repositories/ports and UoW — no database required. Phase 12
threaded a `route_repository` through `AssignOrderUseCase`/
`DeliverOrderUseCase`/`CancelOrderUseCase`/`RescheduleOrderUseCase` (and, at
the integration level only, `DepartOrderUseCase`/
`RecordFailedDeliveryUseCase`/`ApproveOrderCancellationUseCase`) — every
helper below that builds an order past `confirmed` now also builds the
paired `Route`/`RouteStop` the way `AssignOrderToRouteUseCase` itself would,
and wires `mock_route_repo.get_stop_owner`/`get_by_id` to resolve it,
mirroring `test_route_use_cases.py`'s own fixtures.
"""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock

import pytest

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable
    from contextlib import AbstractAsyncContextManager

from lpg.application.common.errors import (
    ConflictError,
    CreditLimitExceededError,
    CylinderCapExceededError,
    CylinderNotOrderableError,
    EmptiesExceedHeldError,
    IncompletePodError,
    NotFoundError,
    OtpExpiredError,
    OtpMismatchError,
    PaymentNotSettledError,
    RouteNotLoadedError,
    ServiceUnavailableError,
    ValidationError,
)
from lpg.application.delivery.ports import RouteStopOwner
from lpg.application.order.gst_snapshot import GstSnapshot
from lpg.application.order.ports import CancellationRecordEntry, ProofOfDeliveryEntry
from lpg.application.order.use_cases import (
    ApproveOrderCancellationCommand,
    ApproveOrderCancellationUseCase,
    AssignOrderCommand,
    AssignOrderUseCase,
    BulkCancelOrdersCommand,
    BulkCancelOrdersUseCase,
    CancelOrderCommand,
    CancelOrderUseCase,
    ConfirmOrderCommand,
    ConfirmOrderUseCase,
    CreateOrderCommand,
    CreateOrderLine,
    CreateOrderUseCase,
    DeliverOrderCommand,
    DeliverOrderUseCase,
    DepartOrderCommand,
    DepartOrderUseCase,
    GetCancellationRequestUseCase,
    GetDeliveryCodeQuery,
    GetDeliveryCodeUseCase,
    GetOrderEmptiesUseCase,
    GetOrderQuery,
    RecordFailedDeliveryCommand,
    RecordFailedDeliveryUseCase,
    RejectOrderCancellationCommand,
    RejectOrderCancellationUseCase,
    RescheduleOrderCommand,
    RescheduleOrderUseCase,
    ResendDeliveryOtpCommand,
    ResendDeliveryOtpUseCase,
    order_delivery_otp_key,
)
from lpg.domain.customer.customer import (
    AddressNotFoundError,
    Customer,
    CustomerNotEligibleToOrderError,
)
from lpg.domain.cylinder_ledger.cylinder_ledger import CylinderLedger
from lpg.domain.delivery.route import Route, RoutePlanned
from lpg.domain.inventory.inventory_location import InventoryLocation
from lpg.domain.order.order import (
    CollectedEmpty,
    DeliveredLine,
    DeliveryAddress,
    InsufficientVehicleStockError,
    InvalidOrderStatusTransitionError,
    Order,
    OrderLine,
)
from lpg.domain.tenant.price_list import PriceListEntry


def _make_order(**kwargs: object) -> Order:
    defaults: dict[str, object] = {
        "order_id": uuid.uuid4(),
        "tenant_id": uuid.uuid4(),
        "branch_id": uuid.uuid4(),
        "customer_id": uuid.uuid4(),
        "address_id": uuid.uuid4(),
        "delivery_address": DeliveryAddress(address_line="1 Test Street"),
        "booking_source": "staff",
        "requested_date": datetime.now(UTC),
        "lines": [
            OrderLine(line_id=uuid.uuid4(), cylinder_type_id=uuid.uuid4(), quantity_ordered=4)
        ],
    }
    defaults.update(kwargs)
    return Order(**defaults)  # type: ignore[arg-type]


def _make_customer(**kwargs: object) -> Customer:
    defaults: dict[str, object] = {
        "customer_id": uuid.uuid4(),
        "tenant_id": uuid.uuid4(),
        "branch_id": uuid.uuid4(),
        "consumer_number": "CN-000001",
        "full_name": "Test Customer",
        "phone_number": "+919876543210",
    }
    defaults.update(kwargs)
    return Customer(**defaults)  # type: ignore[arg-type]


def _make_vehicle_location(**kwargs: object) -> InventoryLocation:
    defaults: dict[str, object] = {
        "inventory_location_id": uuid.uuid4(),
        "tenant_id": uuid.uuid4(),
        "location_type": "vehicle",
        "location_ref_id": uuid.uuid4(),
    }
    defaults.update(kwargs)
    return InventoryLocation(**defaults)  # type: ignore[arg-type]


def _make_route(**kwargs: object) -> Route:
    defaults: dict[str, object] = {
        "route_id": uuid.uuid4(),
        "tenant_id": uuid.uuid4(),
        "branch_id": uuid.uuid4(),
        "driver_id": uuid.uuid4(),
        "vehicle_id": uuid.uuid4(),
        "status": "planned",
    }
    defaults.update(kwargs)
    return Route(**defaults)  # type: ignore[arg-type]


def _assigned_order_with_route(
    cylinder_type_id: uuid.UUID, reserved: int = 4
) -> tuple[Order, Route]:
    """A `confirmed -> assigned` order paired with the `Route`/`RouteStop`
    that produced its `route_stop_id` — the shape `AssignOrderToRouteUseCase`
    itself creates, needed by any use case that resolves a route stop's
    owning route via `RouteRepository.get_stop_owner()`.
    """
    order = _make_order(
        lines=[
            OrderLine(
                line_id=uuid.uuid4(), cylinder_type_id=cylinder_type_id, quantity_ordered=reserved
            )
        ]
    )
    order.submit(changed_by=uuid.uuid4())
    order.confirm(unit_prices={cylinder_type_id: Decimal("900")}, changed_by=uuid.uuid4())

    route = _make_route(tenant_id=order.tenant_id, branch_id=order.branch_id, status="planned")
    route.assign_order(order.id)
    stop = route.stops[0]

    order.assign(
        route_stop_id=stop.id,
        reservations={cylinder_type_id: reserved},
        backorders={cylinder_type_id: 0},
        changed_by=uuid.uuid4(),
    )
    return order, route


@pytest.fixture
def mock_uow() -> MagicMock:
    uow = MagicMock()
    uow.commit = AsyncMock()
    return uow


@pytest.fixture
def mock_order_repo() -> MagicMock:
    repo = MagicMock()
    repo.next_id = MagicMock(side_effect=lambda: uuid.uuid4())
    repo.save = AsyncMock()
    repo.get_by_id = AsyncMock(return_value=None)
    return repo


@pytest.fixture
def mock_route_repo() -> MagicMock:
    repo = MagicMock()
    repo.next_id = MagicMock(side_effect=lambda: uuid.uuid4())
    repo.save = AsyncMock()
    repo.get_by_id = AsyncMock(return_value=None)
    repo.get_route_with_open_stop_for = AsyncMock(return_value=None)
    repo.lock_crew = AsyncMock()
    repo.get_active_route_for_driver = AsyncMock(return_value=None)
    repo.get_active_route_for_vehicle = AsyncMock(return_value=None)
    repo.find_open_route = AsyncMock(return_value=None)
    repo.count_active_routes_for_order = AsyncMock(return_value=0)
    repo.get_stop_owner = AsyncMock(return_value=None)
    return repo


@pytest.fixture
def mock_inventory_repo() -> MagicMock:
    repo = MagicMock()
    repo.save = AsyncMock()
    repo.get_by_location_ref = AsyncMock(return_value=None)
    return repo


def _stub_route_lookup(mock_route_repo: MagicMock, route: Route) -> None:
    """Wires `get_stop_owner`/`get_by_id` to resolve a single, already-built
    `route` — the pattern `DeliverOrderUseCase`/`CancelOrderUseCase` use to
    go from an order's `route_stop_id` to its owning `Route`.
    """
    mock_route_repo.get_stop_owner.return_value = RouteStopOwner(
        route_id=route.id, driver_id=route.driver_id, vehicle_id=route.vehicle_id
    )
    mock_route_repo.get_by_id.return_value = route


class TestAssignOrderUseCase:
    async def test_full_allocation_saves_route_order_and_inventory_and_commits_once(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        cylinder_type_id = uuid.uuid4()
        order = _make_order(
            lines=[
                OrderLine(
                    line_id=uuid.uuid4(), cylinder_type_id=cylinder_type_id, quantity_ordered=3
                )
            ]
        )
        order.submit(changed_by=uuid.uuid4())
        order.confirm(unit_prices={cylinder_type_id: Decimal("900")}, changed_by=uuid.uuid4())
        mock_order_repo.get_by_id.return_value = order

        driver_id = uuid.uuid4()
        vehicle_id = uuid.uuid4()
        route = _make_route(
            tenant_id=order.tenant_id,
            branch_id=order.branch_id,
            driver_id=driver_id,
            vehicle_id=vehicle_id,
        )
        mock_route_repo.get_route_with_open_stop_for.return_value = route
        mock_route_repo.get_by_id.return_value = route

        vehicle_location = _make_vehicle_location(
            location_ref_id=vehicle_id, balances={(cylinder_type_id, "filled"): 10}
        )
        mock_inventory_repo.get_by_location_ref.return_value = vehicle_location

        use_case = AssignOrderUseCase(
            mock_order_repo, mock_route_repo, mock_inventory_repo, mock_uow
        )
        result = await use_case.execute(
            AssignOrderCommand(
                order_id=order.id,
                driver_id=driver_id,
                vehicle_id=vehicle_id,
                changed_by=uuid.uuid4(),
            )
        )

        assert result.status == "assigned"
        assert result.lines[0].is_backordered is False
        assert result.route_stop_id is not None
        assert vehicle_location.balance_of(cylinder_type_id, "filled") == 7
        mock_order_repo.save.assert_called_once()
        mock_inventory_repo.save.assert_called_once()
        mock_route_repo.save.assert_called_once()
        mock_uow.commit.assert_called_once()

    async def test_partial_stock_sets_backorder_without_raising(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        cylinder_type_id = uuid.uuid4()
        order = _make_order(
            lines=[
                OrderLine(
                    line_id=uuid.uuid4(), cylinder_type_id=cylinder_type_id, quantity_ordered=5
                )
            ]
        )
        order.submit(changed_by=uuid.uuid4())
        order.confirm(unit_prices={cylinder_type_id: Decimal("900")}, changed_by=uuid.uuid4())
        mock_order_repo.get_by_id.return_value = order

        route = _make_route(tenant_id=order.tenant_id, branch_id=order.branch_id)
        mock_route_repo.get_route_with_open_stop_for.return_value = route
        mock_route_repo.get_by_id.return_value = route

        vehicle_location = _make_vehicle_location(
            location_ref_id=route.vehicle_id, balances={(cylinder_type_id, "filled"): 2}
        )
        mock_inventory_repo.get_by_location_ref.return_value = vehicle_location

        use_case = AssignOrderUseCase(
            mock_order_repo, mock_route_repo, mock_inventory_repo, mock_uow
        )
        result = await use_case.execute(
            AssignOrderCommand(
                order_id=order.id,
                driver_id=route.driver_id,
                vehicle_id=route.vehicle_id,
                changed_by=uuid.uuid4(),
            )
        )

        assert result.lines[0].is_backordered is True
        assert result.lines[0].quantity_pending == 3
        assert vehicle_location.balance_of(cylinder_type_id, "filled") == 0
        mock_uow.commit.assert_called_once()

    async def test_missing_order_raises_not_found(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        use_case = AssignOrderUseCase(
            mock_order_repo, mock_route_repo, mock_inventory_repo, mock_uow
        )
        with pytest.raises(NotFoundError):
            await use_case.execute(
                AssignOrderCommand(
                    order_id=uuid.uuid4(),
                    driver_id=uuid.uuid4(),
                    vehicle_id=uuid.uuid4(),
                    changed_by=uuid.uuid4(),
                )
            )
        mock_order_repo.save.assert_not_called()
        mock_route_repo.save.assert_not_called()
        mock_uow.commit.assert_not_called()

    async def test_creates_a_new_route_when_none_open_for_driver_vehicle_day(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        """`get_route_with_open_stop_for` finding nothing means a brand new,
        single-stop `Route` is planned and saved as part of this same call
        — exercised here with an in-memory store standing in for the real
        repository so the later `AssignOrderToRouteUseCase.get_by_id()`
        call resolves the just-created route (a mocked `save()` alone
        doesn't make `get_by_id()` see it).
        """
        cylinder_type_id = uuid.uuid4()
        order = _make_order(
            lines=[
                OrderLine(
                    line_id=uuid.uuid4(), cylinder_type_id=cylinder_type_id, quantity_ordered=2
                )
            ]
        )
        order.submit(changed_by=uuid.uuid4())
        order.confirm(unit_prices={cylinder_type_id: Decimal("900")}, changed_by=uuid.uuid4())
        mock_order_repo.get_by_id.return_value = order

        store: dict[uuid.UUID, Route] = {}

        async def _save(route: Route) -> None:
            store[route.id] = route

        async def _get_by_id(route_id: uuid.UUID) -> Route | None:
            return store.get(route_id)

        mock_route_repo.save = AsyncMock(side_effect=_save)
        mock_route_repo.get_by_id = AsyncMock(side_effect=_get_by_id)
        mock_route_repo.get_route_with_open_stop_for.return_value = None

        vehicle_location = _make_vehicle_location(balances={(cylinder_type_id, "filled"): 10})
        mock_inventory_repo.get_by_location_ref.return_value = vehicle_location

        driver_id = uuid.uuid4()
        vehicle_id = uuid.uuid4()
        use_case = AssignOrderUseCase(
            mock_order_repo, mock_route_repo, mock_inventory_repo, mock_uow
        )
        result = await use_case.execute(
            AssignOrderCommand(
                order_id=order.id,
                driver_id=driver_id,
                vehicle_id=vehicle_id,
                changed_by=uuid.uuid4(),
            )
        )

        assert result.status == "assigned"
        assert len(store) == 1
        created_route = next(iter(store.values()))
        assert created_route.driver_id == driver_id
        assert created_route.vehicle_id == vehicle_id
        assert len(created_route.stops) == 1
        assert created_route.stops[0].order_id == order.id
        planned_events = [e for e in created_route.events if isinstance(e, RoutePlanned)]
        assert len(planned_events) == 1


def _permissive_orderable() -> MagicMock:
    orderable = MagicMock()
    orderable.require = AsyncMock()
    return orderable


class TestConfirmOrderUseCase:
    async def test_confirm_snapshots_price_and_calls_stub_policies(
        self, mock_order_repo: MagicMock, mock_uow: MagicMock
    ) -> None:
        cylinder_type_id = uuid.uuid4()
        order = _make_order(
            lines=[
                OrderLine(
                    line_id=uuid.uuid4(), cylinder_type_id=cylinder_type_id, quantity_ordered=2
                )
            ]
        )
        order.submit(changed_by=uuid.uuid4())
        mock_order_repo.get_by_id.return_value = order

        customer = _make_customer(customer_id=order.customer_id)
        customer_repo = MagicMock()
        customer_repo.get_by_id = AsyncMock(return_value=customer)

        price_entry = PriceListEntry(
            entry_id=uuid.uuid4(),
            tenant_id=order.tenant_id,
            cylinder_type_id=cylinder_type_id,
            customer_type="domestic",
            price=Decimal("950.00"),
            effective_from=datetime(2020, 1, 1, tzinfo=UTC),
        )
        price_list_repo = MagicMock()
        price_list_repo.list_for_tenant_and_cylinder_type = AsyncMock(return_value=[price_entry])

        cap_policy = MagicMock()
        cap_policy.evaluate = AsyncMock()
        credit_evaluator = MagicMock()
        credit_evaluator.evaluate = AsyncMock()

        use_case = ConfirmOrderUseCase(
            mock_order_repo,
            customer_repo,
            price_list_repo,
            cap_policy,
            credit_evaluator,
            mock_uow,
            _permissive_orderable(),
        )
        result = await use_case.execute(
            ConfirmOrderCommand(order_id=order.id, changed_by=uuid.uuid4())
        )

        assert result.status == "confirmed"
        assert result.lines[0].unit_price == Decimal("950.00")
        assert result.total_amount == Decimal("1900.00")
        cap_policy.evaluate.assert_called_once()
        credit_evaluator.evaluate.assert_called_once()
        mock_uow.commit.assert_called_once()

    async def test_confirm_snapshots_gst_so_the_customer_pays_price_plus_tax(
        self, mock_order_repo: MagicMock, mock_uow: MagicMock
    ) -> None:
        cylinder_type_id = uuid.uuid4()
        order = _make_order(
            lines=[
                OrderLine(
                    line_id=uuid.uuid4(), cylinder_type_id=cylinder_type_id, quantity_ordered=1
                )
            ]
        )
        order.submit(changed_by=uuid.uuid4())
        mock_order_repo.get_by_id.return_value = order
        customer_repo = MagicMock()
        customer_repo.get_by_id = AsyncMock(
            return_value=_make_customer(customer_id=order.customer_id)
        )
        price_list_repo = MagicMock()
        price_list_repo.list_for_tenant_and_cylinder_type = AsyncMock(
            return_value=[
                PriceListEntry(
                    entry_id=uuid.uuid4(),
                    tenant_id=order.tenant_id,
                    cylinder_type_id=cylinder_type_id,
                    customer_type="domestic",
                    price=Decimal("905.50"),
                    effective_from=datetime(2020, 1, 1, tzinfo=UTC),
                )
            ]
        )
        cap_policy = MagicMock()
        cap_policy.evaluate = AsyncMock()
        credit_evaluator = MagicMock()
        credit_evaluator.evaluate = AsyncMock()
        snapshotter = MagicMock()
        snapshotter.snapshot = AsyncMock(
            return_value=GstSnapshot(
                rates={cylinder_type_id: Decimal("5")}, prices_include_gst=False
            )
        )

        result = await ConfirmOrderUseCase(
            mock_order_repo,
            customer_repo,
            price_list_repo,
            cap_policy,
            credit_evaluator,
            mock_uow,
            _permissive_orderable(),
            snapshotter,
        ).execute(ConfirmOrderCommand(order_id=order.id, changed_by=uuid.uuid4()))

        assert result.total_amount == Decimal("905.50")
        assert result.tax_amount == Decimal("45.28")
        assert result.payable_amount == Decimal("950.78")
        assert result.lines[0].gst_rate_percent == Decimal("5")
        assert result.prices_include_gst is False

    async def test_confirm_without_a_gst_rate_still_confirms_untaxed(
        self, mock_order_repo: MagicMock, mock_uow: MagicMock
    ) -> None:
        cylinder_type_id = uuid.uuid4()
        order = _make_order(
            lines=[
                OrderLine(
                    line_id=uuid.uuid4(), cylinder_type_id=cylinder_type_id, quantity_ordered=1
                )
            ]
        )
        order.submit(changed_by=uuid.uuid4())
        mock_order_repo.get_by_id.return_value = order
        customer_repo = MagicMock()
        customer_repo.get_by_id = AsyncMock(
            return_value=_make_customer(customer_id=order.customer_id)
        )
        price_list_repo = MagicMock()
        price_list_repo.list_for_tenant_and_cylinder_type = AsyncMock(
            return_value=[
                PriceListEntry(
                    entry_id=uuid.uuid4(),
                    tenant_id=order.tenant_id,
                    cylinder_type_id=cylinder_type_id,
                    customer_type="domestic",
                    price=Decimal("905.50"),
                    effective_from=datetime(2020, 1, 1, tzinfo=UTC),
                )
            ]
        )
        cap_policy = MagicMock()
        cap_policy.evaluate = AsyncMock()
        credit_evaluator = MagicMock()
        credit_evaluator.evaluate = AsyncMock()
        snapshotter = MagicMock()
        # What the real snapshotter returns when a cylinder type has no rate.
        snapshotter.snapshot = AsyncMock(return_value=None)

        result = await ConfirmOrderUseCase(
            mock_order_repo,
            customer_repo,
            price_list_repo,
            cap_policy,
            credit_evaluator,
            mock_uow,
            _permissive_orderable(),
            snapshotter,
        ).execute(ConfirmOrderCommand(order_id=order.id, changed_by=uuid.uuid4()))

        assert result.status == "confirmed"
        assert result.tax_amount is None
        assert result.payable_amount == Decimal("905.50")

    async def test_missing_price_raises_and_saves_nothing(
        self, mock_order_repo: MagicMock, mock_uow: MagicMock
    ) -> None:
        order = _make_order()
        order.submit(changed_by=uuid.uuid4())
        mock_order_repo.get_by_id.return_value = order

        customer_repo = MagicMock()
        customer_repo.get_by_id = AsyncMock(
            return_value=_make_customer(customer_id=order.customer_id)
        )
        price_list_repo = MagicMock()
        price_list_repo.list_for_tenant_and_cylinder_type = AsyncMock(return_value=[])
        cap_policy = MagicMock()
        cap_policy.evaluate = AsyncMock()
        credit_evaluator = MagicMock()
        credit_evaluator.evaluate = AsyncMock()

        use_case = ConfirmOrderUseCase(
            mock_order_repo,
            customer_repo,
            price_list_repo,
            cap_policy,
            credit_evaluator,
            mock_uow,
            _permissive_orderable(),
        )
        with pytest.raises(NotFoundError):
            await use_case.execute(ConfirmOrderCommand(order_id=order.id, changed_by=uuid.uuid4()))

        mock_order_repo.save.assert_not_called()
        mock_uow.commit.assert_not_called()

    async def test_not_orderable_any_more_raises_before_pricing(
        self, mock_order_repo: MagicMock, mock_uow: MagicMock
    ) -> None:
        order = _make_order()
        order.submit(changed_by=uuid.uuid4())
        mock_order_repo.get_by_id.return_value = order
        customer_repo = MagicMock()
        customer_repo.get_by_id = AsyncMock(
            return_value=_make_customer(customer_id=order.customer_id)
        )
        price_list_repo = MagicMock()
        price_list_repo.list_for_tenant_and_cylinder_type = AsyncMock(return_value=[])
        orderable = MagicMock()
        orderable.require = AsyncMock(side_effect=CylinderNotOrderableError("out of stock"))

        use_case = ConfirmOrderUseCase(
            mock_order_repo,
            customer_repo,
            price_list_repo,
            MagicMock(),
            MagicMock(),
            mock_uow,
            orderable,
        )
        with pytest.raises(CylinderNotOrderableError):
            await use_case.execute(ConfirmOrderCommand(order_id=order.id, changed_by=uuid.uuid4()))

        # The order's own booking is left out of the branch's open demand.
        assert orderable.require.await_args.kwargs["exclude_order_id"] == order.id
        price_list_repo.list_for_tenant_and_cylinder_type.assert_not_called()
        mock_order_repo.save.assert_not_called()


def _bookable_customer(**kwargs: object) -> tuple[Customer, uuid.UUID]:
    customer = _make_customer(status="active", kyc_status="verified", **kwargs)
    address_id = customer.add_address(
        "12 MG Road",
        area="Begumpet",
        city="Hyderabad",
        pincode="500016",
        latitude=17.44,
        longitude=78.46,
    )
    return customer, address_id


class TestCreateOrderUseCase:
    def _command(
        self,
        customer_id: uuid.UUID,
        address_id: uuid.UUID,
        cylinder_type_id: uuid.UUID,
        other_type_id: uuid.UUID,
    ) -> CreateOrderCommand:
        return CreateOrderCommand(
            tenant_id=uuid.uuid4(),
            branch_id=uuid.uuid4(),
            customer_id=customer_id,
            address_id=address_id,
            booking_source="staff",
            requested_date=datetime(2026, 10, 20, tzinfo=UTC),
            lines=[
                CreateOrderLine(cylinder_type_id=cylinder_type_id, quantity=2),
                CreateOrderLine(cylinder_type_id=other_type_id, quantity=1),
            ],
            created_by=uuid.uuid4(),
        )

    @staticmethod
    def _customer_repo(customer: Customer | None) -> MagicMock:
        repo = MagicMock()
        repo.get_by_id = AsyncMock(return_value=customer)
        return repo

    @staticmethod
    def _numbers() -> MagicMock:
        numbers = MagicMock()
        numbers.next = AsyncMock(return_value="ORD-1")
        return numbers

    async def test_books_after_checking_every_line_is_orderable(
        self, mock_order_repo: MagicMock, mock_uow: MagicMock
    ) -> None:
        customer, address_id = _bookable_customer(customer_type="industrial")
        mock_order_repo.next_id.side_effect = uuid.uuid4
        orderable = _permissive_orderable()
        cap_policy = MagicMock()
        cap_policy.evaluate = AsyncMock()
        cylinder_type_id, other_type_id = uuid.uuid4(), uuid.uuid4()
        command = self._command(customer.id, address_id, cylinder_type_id, other_type_id)

        order = await CreateOrderUseCase(
            mock_order_repo,
            mock_uow,
            self._numbers(),
            self._customer_repo(customer),
            orderable,
            cap_policy,
        ).execute(command)

        assert order.status == "booked"
        lines = [(cylinder_type_id, 2), (other_type_id, 1)]
        orderable.require.assert_awaited_once_with(
            tenant_id=command.tenant_id,
            branch_id=command.branch_id,
            customer_type="industrial",
            lines=lines,
        )
        cap_policy.evaluate.assert_awaited_once_with(
            tenant_id=command.tenant_id,
            customer_id=customer.id,
            customer_type="industrial",
            requested_lines=lines,
        )
        mock_uow.commit.assert_called_once()

    async def test_the_delivery_address_is_the_customers_saved_address(
        self, mock_order_repo: MagicMock, mock_uow: MagicMock
    ) -> None:
        customer, address_id = _bookable_customer()
        mock_order_repo.next_id.side_effect = uuid.uuid4

        order = await CreateOrderUseCase(
            mock_order_repo,
            mock_uow,
            self._numbers(),
            self._customer_repo(customer),
            _permissive_orderable(),
        ).execute(self._command(customer.id, address_id, uuid.uuid4(), uuid.uuid4()))

        assert order.delivery_address == DeliveryAddress(
            address_line="12 MG Road, Begumpet, Hyderabad, 500016",
            latitude=17.44,
            longitude=78.46,
        )

    async def test_another_customers_address_is_refused(
        self, mock_order_repo: MagicMock, mock_uow: MagicMock
    ) -> None:
        customer, _address_id = _bookable_customer()
        numbers = self._numbers()

        with pytest.raises(AddressNotFoundError):
            await CreateOrderUseCase(
                mock_order_repo,
                mock_uow,
                numbers,
                self._customer_repo(customer),
                _permissive_orderable(),
            ).execute(self._command(customer.id, uuid.uuid4(), uuid.uuid4(), uuid.uuid4()))

        numbers.next.assert_not_called()
        mock_order_repo.save.assert_not_called()

    @pytest.mark.parametrize(
        ("status", "kyc_status"), [("inactive", "verified"), ("active", "expired")]
    )
    async def test_an_ineligible_customer_cannot_book(
        self, mock_order_repo: MagicMock, mock_uow: MagicMock, status: str, kyc_status: str
    ) -> None:
        customer = _make_customer(status=status, kyc_status=kyc_status)
        address_id = customer.add_address("12 MG Road", city="Hyderabad", pincode="500016")
        orderable = _permissive_orderable()

        with pytest.raises(CustomerNotEligibleToOrderError):
            await CreateOrderUseCase(
                mock_order_repo,
                mock_uow,
                self._numbers(),
                self._customer_repo(customer),
                orderable,
            ).execute(self._command(customer.id, address_id, uuid.uuid4(), uuid.uuid4()))

        orderable.require.assert_not_called()
        mock_order_repo.save.assert_not_called()

    async def test_over_the_cylinder_cap_books_nothing(
        self, mock_order_repo: MagicMock, mock_uow: MagicMock
    ) -> None:
        customer, address_id = _bookable_customer()
        numbers = self._numbers()
        cap_policy = MagicMock()
        cap_policy.evaluate = AsyncMock(side_effect=CylinderCapExceededError("over cap"))

        with pytest.raises(CylinderCapExceededError):
            await CreateOrderUseCase(
                mock_order_repo,
                mock_uow,
                numbers,
                self._customer_repo(customer),
                _permissive_orderable(),
                cap_policy,
            ).execute(self._command(customer.id, address_id, uuid.uuid4(), uuid.uuid4()))

        numbers.next.assert_not_called()
        mock_uow.commit.assert_not_called()

    async def test_not_orderable_books_nothing_and_draws_no_number(
        self, mock_order_repo: MagicMock, mock_uow: MagicMock
    ) -> None:
        customer, address_id = _bookable_customer()
        numbers = self._numbers()
        orderable = MagicMock()
        orderable.require = AsyncMock(side_effect=CylinderNotOrderableError("no price"))

        with pytest.raises(CylinderNotOrderableError):
            await CreateOrderUseCase(
                mock_order_repo, mock_uow, numbers, self._customer_repo(customer), orderable
            ).execute(self._command(customer.id, address_id, uuid.uuid4(), uuid.uuid4()))

        numbers.next.assert_not_called()
        mock_order_repo.save.assert_not_called()
        mock_uow.commit.assert_not_called()

    async def test_unknown_customer_is_not_found(
        self, mock_order_repo: MagicMock, mock_uow: MagicMock
    ) -> None:
        with pytest.raises(NotFoundError):
            await CreateOrderUseCase(
                mock_order_repo,
                mock_uow,
                MagicMock(),
                self._customer_repo(None),
                _permissive_orderable(),
            ).execute(self._command(uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()))

        mock_order_repo.save.assert_not_called()


def _ledger_holding(held: dict[uuid.UUID, int]) -> CylinderLedger:
    return CylinderLedger(
        cylinder_ledger_id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        customer_id=uuid.uuid4(),
        balances=dict(held),
    )


class TestDeliverOrderUseCase:
    #: What the customer was holding before the delivery under test.
    held: dict[uuid.UUID, int]

    @pytest.fixture(autouse=True)
    def _nothing_held(self) -> None:
        self.held = {}

    async def _deliver_with_empties(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
        *,
        on_line: int = 0,
        other: tuple[uuid.UUID, int] | None = None,
        other_is_ordered_size: bool = False,
    ) -> tuple[Order, InventoryLocation, MagicMock, uuid.UUID]:
        cylinder_type_id = uuid.uuid4()
        order, route = self._departed_order_and_route(cylinder_type_id, reserved=4)
        mock_order_repo.get_by_id.return_value = order
        _stub_route_lookup(mock_route_repo, route)
        vehicle_location = _make_vehicle_location(location_ref_id=route.vehicle_id)
        mock_inventory_repo.get_by_location_ref.return_value = vehicle_location
        use_case, _pod_repo, otp_store = self._deps(
            mock_order_repo, mock_route_repo, mock_inventory_repo, mock_uow
        )
        # The test names the ordered size before it knows its id.
        if None in self.held:
            self.held[cylinder_type_id] = self.held.pop(None)  # type: ignore[call-overload]
        others = []
        if other is not None:
            others.append(CollectedEmpty(cylinder_type_id=other[0], quantity=other[1]))
        if other_is_ordered_size:
            others.append(CollectedEmpty(cylinder_type_id=cylinder_type_id, quantity=1))
        self.otp_store = otp_store
        await use_case.execute(
            DeliverOrderCommand(
                order_id=order.id,
                lines=[
                    DeliveredLine(
                        cylinder_type_id=cylinder_type_id,
                        quantity_delivered=4,
                        quantity_collected_empty=on_line,
                    )
                ],
                other_empties=others,
                otp_code="123456",
                signature_blob_ref=None,
                photo_blob_ref=None,
                gps_lat=Decimal("12.9"),
                gps_lng=Decimal("77.6"),
                payment_method="cash",
                amount_collected=Decimal("3600"),
                changed_by=uuid.uuid4(),
            )
        )
        return order, vehicle_location, otp_store, cylinder_type_id

    async def test_empties_up_to_what_was_held_are_collected_even_beyond_todays_quantity(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        other_size = uuid.uuid4()
        self.held = {None: 10, other_size: 2}  # type: ignore[dict-item]

        order, vehicle, _otp, ordered = await self._deliver_with_empties(
            mock_order_repo,
            mock_route_repo,
            mock_inventory_repo,
            mock_uow,
            on_line=10,
            other=(other_size, 2),
        )

        assert order.lines[0].quantity_collected_empty == 10
        assert order.other_empties == (CollectedEmpty(cylinder_type_id=other_size, quantity=2),)
        assert vehicle.balance_of(ordered, "empty") == 10
        assert vehicle.balance_of(other_size, "empty") == 2
        mock_uow.commit.assert_called_once()

    @pytest.mark.parametrize(
        ("held", "on_line", "other_quantity"),
        [
            (0, 1, 0),  # a first delivery: today's cylinders are full
            (3, 4, 0),
            (4, 4, 1),  # a size the customer never had
        ],
    )
    async def test_more_empties_than_held_are_refused_before_the_code_is_used(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
        held: int,
        on_line: int,
        other_quantity: int,
    ) -> None:
        self.held = {None: held}  # type: ignore[dict-item]

        with pytest.raises(EmptiesExceedHeldError, match=r"14.2KG_Domestic"):
            await self._deliver_with_empties(
                mock_order_repo,
                mock_route_repo,
                mock_inventory_repo,
                mock_uow,
                on_line=on_line,
                other=(uuid.uuid4(), other_quantity) if other_quantity else None,
            )

        self.otp_store.verify.assert_not_called()
        mock_order_repo.save.assert_not_called()
        mock_uow.commit.assert_not_called()

    async def test_an_ordered_size_cannot_also_be_listed_as_another_size(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        self.held = {None: 9}  # type: ignore[dict-item]

        with pytest.raises(ValidationError):
            await self._deliver_with_empties(
                mock_order_repo,
                mock_route_repo,
                mock_inventory_repo,
                mock_uow,
                other_is_ordered_size=True,
            )

        self.otp_store.verify.assert_not_called()
        mock_uow.commit.assert_not_called()

    def _deps(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> tuple[DeliverOrderUseCase, MagicMock, MagicMock]:
        pod_repo = MagicMock()
        pod_repo.next_id = MagicMock(return_value=uuid.uuid4())
        pod_repo.create = AsyncMock(
            return_value=ProofOfDeliveryEntry(
                id=uuid.uuid4(),
                tenant_id=uuid.uuid4(),
                order_id=uuid.uuid4(),
                otp_verified_at=datetime.now(UTC),
                signature_blob_ref="sig",
                photo_blob_ref="photo",
                gps_lat=Decimal("12.9"),
                gps_lng=Decimal("77.6"),
                payment_method="cash",
                amount_collected=Decimal("100"),
                recorded_by=uuid.uuid4(),
                recorded_at=datetime.now(UTC),
            )
        )
        otp_store = MagicMock()
        otp_store.verify = AsyncMock(return_value=True)
        ledger_repo = MagicMock()
        ledger_repo.get_by_customer_id = AsyncMock(
            side_effect=lambda *_: _ledger_holding(self.held)
        )
        cylinder_type = MagicMock()
        cylinder_type.name = "14.2KG_Domestic"
        cylinder_types = MagicMock()
        cylinder_types.get = AsyncMock(return_value=cylinder_type)
        use_case = DeliverOrderUseCase(
            mock_order_repo,
            mock_route_repo,
            mock_inventory_repo,
            pod_repo,
            otp_store,
            mock_uow,
            ledger_repo,
            cylinder_types,
        )
        return use_case, pod_repo, otp_store

    def _departed_order_and_route(
        self, cylinder_type_id: uuid.UUID, reserved: int = 4
    ) -> tuple[Order, Route]:
        order, route = _assigned_order_with_route(cylinder_type_id, reserved=reserved)
        order.dispatch(changed_by=uuid.uuid4())
        order.depart(changed_by=uuid.uuid4())
        route.change_status("loaded")
        route.change_status("in_progress")
        return order, route

    async def test_full_delivery_saves_all_and_commits_once(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        cylinder_type_id = uuid.uuid4()
        order, route = self._departed_order_and_route(cylinder_type_id, reserved=4)
        mock_order_repo.get_by_id.return_value = order
        _stub_route_lookup(mock_route_repo, route)
        vehicle_location = _make_vehicle_location(location_ref_id=route.vehicle_id)
        mock_inventory_repo.get_by_location_ref.return_value = vehicle_location
        use_case, pod_repo, _otp = self._deps(
            mock_order_repo, mock_route_repo, mock_inventory_repo, mock_uow
        )

        result = await use_case.execute(
            DeliverOrderCommand(
                order_id=order.id,
                lines=[DeliveredLine(cylinder_type_id=cylinder_type_id, quantity_delivered=4)],
                otp_code="123456",
                signature_blob_ref="sig-ref",
                photo_blob_ref="photo-ref",
                gps_lat=Decimal("12.9"),
                gps_lng=Decimal("77.6"),
                payment_method="cash",
                amount_collected=Decimal("3600"),
                changed_by=uuid.uuid4(),
            )
        )

        assert result.order.status == "delivered"
        assert route.stops[0].status == "delivered"
        mock_order_repo.save.assert_called_once()
        mock_inventory_repo.save.assert_called_once()
        mock_route_repo.save.assert_called_once()
        pod_repo.create.assert_called_once()
        mock_uow.commit.assert_called_once()

    async def _deliver(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
        *,
        method: str,
        amount: str,
        delivered: int = 4,
        prepaid: str | None = None,
        on_account: bool = False,
        credit_error: Exception | None = None,
    ) -> tuple[Order, MagicMock]:
        cylinder_type_id = uuid.uuid4()
        order, route = self._departed_order_and_route(cylinder_type_id, reserved=4)
        mock_order_repo.get_by_id.return_value = order
        _stub_route_lookup(mock_route_repo, route)
        mock_inventory_repo.get_by_location_ref.return_value = _make_vehicle_location(
            location_ref_id=route.vehicle_id
        )
        use_case, pod_repo, _otp = self._deps(
            mock_order_repo, mock_route_repo, mock_inventory_repo, mock_uow
        )
        payments = MagicMock()
        paid = []
        if prepaid is not None:
            online = MagicMock()
            online.status = "paid"
            online.amount = Decimal(prepaid)
            paid.append(online)
        payments.list_for_order = AsyncMock(return_value=paid)
        use_case._online_payment_repository = payments
        customer = MagicMock()
        customer.id = uuid.uuid4()
        customer.customer_type = "domestic"
        customers = MagicMock()
        customers.get_by_id = AsyncMock(return_value=customer)
        evaluator = MagicMock()
        evaluator.evaluate = AsyncMock(side_effect=credit_error)
        use_case._customer_repository = customers
        use_case._credit_limit_evaluator = evaluator
        self.evaluator = evaluator
        await use_case.execute(
            DeliverOrderCommand(
                order_id=order.id,
                lines=[
                    DeliveredLine(cylinder_type_id=cylinder_type_id, quantity_delivered=delivered)
                ],
                otp_code="123456",
                signature_blob_ref=None,
                photo_blob_ref=None,
                gps_lat=Decimal("12.9"),
                gps_lng=Decimal("77.6"),
                payment_method=method,
                amount_collected=Decimal(amount),
                changed_by=uuid.uuid4(),
                balance_on_account=on_account,
            )
        )
        return order, pod_repo

    async def test_delivery_is_refused_until_the_balance_is_collected(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        with pytest.raises(PaymentNotSettledError) as excinfo:
            await self._deliver(
                mock_order_repo,
                mock_route_repo,
                mock_inventory_repo,
                mock_uow,
                method="cash",
                amount="1000",
            )
        assert excinfo.value.context["balance_due"] == "3600.00"
        mock_order_repo.save.assert_not_called()
        mock_uow.commit.assert_not_called()

    async def test_short_delivery_is_held_to_the_smaller_amount(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        order, _ = await self._deliver(
            mock_order_repo,
            mock_route_repo,
            mock_inventory_repo,
            mock_uow,
            method="cash",
            amount="1800",
            delivered=2,
        )
        assert order.status == "delivered"

    async def test_online_prepayment_covers_the_balance(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        order, _ = await self._deliver(
            mock_order_repo,
            mock_route_repo,
            mock_inventory_repo,
            mock_uow,
            method="cash",
            amount="0",
            prepaid="3600",
        )
        assert order.status == "delivered"

    async def test_cash_is_never_recorded_beyond_the_balance_due(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        """Paid online already, but the form still says 3600 collected."""
        _, pod_repo = await self._deliver(
            mock_order_repo,
            mock_route_repo,
            mock_inventory_repo,
            mock_uow,
            method="cash",
            amount="3600",
            prepaid="3600",
        )
        assert pod_repo.create.call_args.kwargs["amount_collected"] == Decimal("0.00")

    async def test_partial_online_prepayment_leaves_only_the_rest_to_collect(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        order, _ = await self._deliver(
            mock_order_repo,
            mock_route_repo,
            mock_inventory_repo,
            mock_uow,
            method="cash",
            amount="1600",
            prepaid="2000",
        )
        assert order.status == "delivered"

    async def test_credit_puts_the_balance_on_account(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        order, _ = await self._deliver(
            mock_order_repo,
            mock_route_repo,
            mock_inventory_repo,
            mock_uow,
            method="credit",
            amount="0",
        )
        assert order.status == "delivered"

    async def test_partial_payment_puts_the_rest_on_account_within_the_limit(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        order, pod_repo = await self._deliver(
            mock_order_repo,
            mock_route_repo,
            mock_inventory_repo,
            mock_uow,
            method="cash",
            amount="1000",
            on_account=True,
        )
        assert order.status == "delivered"
        assert pod_repo.create.call_args.kwargs["amount_collected"] == Decimal("1000")
        assert self.evaluator.evaluate.call_args.kwargs["order_total"] == Decimal("2600.00")

    async def test_credit_records_no_cash_and_respects_the_credit_limit(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        _, pod_repo = await self._deliver(
            mock_order_repo,
            mock_route_repo,
            mock_inventory_repo,
            mock_uow,
            method="credit",
            amount="500",
        )
        assert pod_repo.create.call_args.kwargs["amount_collected"] == Decimal("0.00")

        with pytest.raises(CreditLimitExceededError):
            await self._deliver(
                mock_order_repo,
                mock_route_repo,
                mock_inventory_repo,
                mock_uow,
                method="credit",
                amount="0",
                credit_error=CreditLimitExceededError("over the limit"),
            )

    async def test_repeating_a_completed_delivery_returns_the_recorded_result(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        cylinder_type_id = uuid.uuid4()
        order, route = self._departed_order_and_route(cylinder_type_id, reserved=4)
        mock_order_repo.get_by_id.return_value = order
        _stub_route_lookup(mock_route_repo, route)
        mock_inventory_repo.get_by_location_ref.return_value = _make_vehicle_location(
            location_ref_id=route.vehicle_id
        )
        use_case, pod_repo, otp_store = self._deps(
            mock_order_repo, mock_route_repo, mock_inventory_repo, mock_uow
        )
        command = DeliverOrderCommand(
            order_id=order.id,
            lines=[DeliveredLine(cylinder_type_id=cylinder_type_id, quantity_delivered=4)],
            otp_code="123456",
            signature_blob_ref=None,
            photo_blob_ref=None,
            gps_lat=Decimal("12.9"),
            gps_lng=Decimal("77.6"),
            payment_method="cash",
            amount_collected=Decimal("3600"),
            changed_by=uuid.uuid4(),
        )
        first = await use_case.execute(command)
        pod_repo.get_by_order_id = AsyncMock(return_value=first.proof_of_delivery)
        otp_store.verify = AsyncMock(return_value=False)  # the code is used up

        again = await use_case.execute(command)

        assert again.proof_of_delivery is first.proof_of_delivery
        pod_repo.create.assert_called_once()
        mock_uow.commit.assert_called_once()

    async def test_dac_code_is_passed_through_to_the_pod_repository(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        """Delivery Authentication Code (Phase 20 subsystem 4) — the OMC's
        own separate code, distinct from `otp_code`. Optional: present when
        supplied, `None` when omitted, in both cases never affecting whether
        the delivery itself succeeds."""
        cylinder_type_id = uuid.uuid4()
        order, route = self._departed_order_and_route(cylinder_type_id, reserved=4)
        mock_order_repo.get_by_id.return_value = order
        _stub_route_lookup(mock_route_repo, route)
        vehicle_location = _make_vehicle_location(location_ref_id=route.vehicle_id)
        mock_inventory_repo.get_by_location_ref.return_value = vehicle_location
        use_case, pod_repo, _otp = self._deps(
            mock_order_repo, mock_route_repo, mock_inventory_repo, mock_uow
        )

        await use_case.execute(
            DeliverOrderCommand(
                order_id=order.id,
                lines=[DeliveredLine(cylinder_type_id=cylinder_type_id, quantity_delivered=4)],
                otp_code="123456",
                signature_blob_ref="sig-ref",
                photo_blob_ref="photo-ref",
                gps_lat=Decimal("12.9"),
                gps_lng=Decimal("77.6"),
                payment_method="cash",
                amount_collected=Decimal("3600"),
                changed_by=uuid.uuid4(),
                dac_code="654321",
            )
        )

        assert pod_repo.create.call_args.kwargs["dac_code"] == "654321"

    async def test_delivery_without_signature_or_photo_is_recorded(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        """Signature and photo are optional; the OTP still gates delivery."""
        cylinder_type_id = uuid.uuid4()
        order, route = self._departed_order_and_route(cylinder_type_id, reserved=4)
        mock_order_repo.get_by_id.return_value = order
        _stub_route_lookup(mock_route_repo, route)
        vehicle_location = _make_vehicle_location(location_ref_id=route.vehicle_id)
        mock_inventory_repo.get_by_location_ref.return_value = vehicle_location
        use_case, pod_repo, _otp = self._deps(
            mock_order_repo, mock_route_repo, mock_inventory_repo, mock_uow
        )

        await use_case.execute(
            DeliverOrderCommand(
                order_id=order.id,
                lines=[DeliveredLine(cylinder_type_id=cylinder_type_id, quantity_delivered=4)],
                otp_code="123456",
                signature_blob_ref=None,
                photo_blob_ref=None,
                gps_lat=Decimal("12.9"),
                gps_lng=Decimal("77.6"),
                payment_method="cash",
                amount_collected=Decimal("3600"),
                changed_by=uuid.uuid4(),
            )
        )

        kwargs = pod_repo.create.call_args.kwargs
        assert kwargs["signature_blob_ref"] is None
        assert kwargs["photo_blob_ref"] is None
        mock_uow.commit.assert_called_once()

    async def test_omitted_dac_code_defaults_to_none(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        cylinder_type_id = uuid.uuid4()
        order, route = self._departed_order_and_route(cylinder_type_id, reserved=4)
        mock_order_repo.get_by_id.return_value = order
        _stub_route_lookup(mock_route_repo, route)
        vehicle_location = _make_vehicle_location(location_ref_id=route.vehicle_id)
        mock_inventory_repo.get_by_location_ref.return_value = vehicle_location
        use_case, pod_repo, _otp = self._deps(
            mock_order_repo, mock_route_repo, mock_inventory_repo, mock_uow
        )

        await use_case.execute(
            DeliverOrderCommand(
                order_id=order.id,
                lines=[DeliveredLine(cylinder_type_id=cylinder_type_id, quantity_delivered=4)],
                otp_code="123456",
                signature_blob_ref="sig-ref",
                photo_blob_ref="photo-ref",
                gps_lat=Decimal("12.9"),
                gps_lng=Decimal("77.6"),
                payment_method="cash",
                amount_collected=Decimal("3600"),
                changed_by=uuid.uuid4(),
            )
        )

        assert pod_repo.create.call_args.kwargs["dac_code"] is None

    async def test_wrong_otp_saves_nothing(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        cylinder_type_id = uuid.uuid4()
        order, route = self._departed_order_and_route(cylinder_type_id)
        mock_order_repo.get_by_id.return_value = order
        _stub_route_lookup(mock_route_repo, route)
        use_case, pod_repo, otp_store = self._deps(
            mock_order_repo, mock_route_repo, mock_inventory_repo, mock_uow
        )
        otp_store.verify = AsyncMock(return_value=False)

        with pytest.raises(OtpMismatchError):
            await use_case.execute(
                DeliverOrderCommand(
                    order_id=order.id,
                    lines=[DeliveredLine(cylinder_type_id=cylinder_type_id, quantity_delivered=4)],
                    otp_code="000000",
                    signature_blob_ref="sig-ref",
                    photo_blob_ref="photo-ref",
                    gps_lat=Decimal("12.9"),
                    gps_lng=Decimal("77.6"),
                    payment_method="cash",
                    amount_collected=Decimal("3600"),
                    changed_by=uuid.uuid4(),
                )
            )
        mock_order_repo.save.assert_not_called()
        mock_inventory_repo.save.assert_not_called()
        mock_route_repo.save.assert_not_called()
        pod_repo.create.assert_not_called()
        mock_uow.commit.assert_not_called()

    @staticmethod
    def _command(order: Order, cylinder_type_id: uuid.UUID) -> DeliverOrderCommand:
        return DeliverOrderCommand(
            order_id=order.id,
            lines=[DeliveredLine(cylinder_type_id=cylinder_type_id, quantity_delivered=4)],
            otp_code="123456",
            signature_blob_ref=None,
            photo_blob_ref=None,
            gps_lat=Decimal("12.9"),
            gps_lng=Decimal("77.6"),
            payment_method="cash",
            amount_collected=Decimal("3600"),
            changed_by=uuid.uuid4(),
        )

    async def test_a_route_still_planned_is_refused_before_the_code_is_used(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        """An order that departed before the van-load gate sits on a
        `planned` route: refuse with the real reason, and leave the delivery
        code unspent so it still works once the van is loaded."""
        cylinder_type_id = uuid.uuid4()
        order, route = _assigned_order_with_route(cylinder_type_id, reserved=4)
        order.dispatch(changed_by=uuid.uuid4())
        order.depart(changed_by=uuid.uuid4())
        mock_order_repo.get_by_id.return_value = order
        _stub_route_lookup(mock_route_repo, route)
        use_case, pod_repo, otp_store = self._deps(
            mock_order_repo, mock_route_repo, mock_inventory_repo, mock_uow
        )

        with pytest.raises(RouteNotLoadedError, match="hasn't been loaded"):
            await use_case.execute(self._command(order, cylinder_type_id))
        otp_store.verify.assert_not_called()
        pod_repo.create.assert_not_called()
        mock_uow.commit.assert_not_called()

    async def test_a_loaded_route_is_started_so_a_stuck_delivery_goes_through(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        """The office loads the van after the order already departed: the
        route is `loaded`, never `in_progress`. Delivery starts it."""
        cylinder_type_id = uuid.uuid4()
        order, route = _assigned_order_with_route(cylinder_type_id, reserved=4)
        order.dispatch(changed_by=uuid.uuid4())
        order.depart(changed_by=uuid.uuid4())
        route.change_status("loaded")
        mock_order_repo.get_by_id.return_value = order
        _stub_route_lookup(mock_route_repo, route)
        mock_inventory_repo.get_by_location_ref.return_value = _make_vehicle_location(
            location_ref_id=route.vehicle_id
        )
        use_case, _pod_repo, _otp_store = self._deps(
            mock_order_repo, mock_route_repo, mock_inventory_repo, mock_uow
        )

        result = await use_case.execute(self._command(order, cylinder_type_id))

        assert result.order.status == "delivered"
        assert route.stops[0].status == "delivered"
        assert route.status == "completed"
        mock_uow.commit.assert_called_once()

    async def test_an_expired_code_tells_the_driver_to_send_a_new_one(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        cylinder_type_id = uuid.uuid4()
        order, route = self._departed_order_and_route(cylinder_type_id)
        mock_order_repo.get_by_id.return_value = order
        _stub_route_lookup(mock_route_repo, route)
        use_case, pod_repo, otp_store = self._deps(
            mock_order_repo, mock_route_repo, mock_inventory_repo, mock_uow
        )
        otp_store.verify = AsyncMock(side_effect=OtpExpiredError("The OTP has expired."))

        with pytest.raises(OtpExpiredError, match="Send a new code"):
            await use_case.execute(
                DeliverOrderCommand(
                    order_id=order.id,
                    lines=[DeliveredLine(cylinder_type_id=cylinder_type_id, quantity_delivered=4)],
                    otp_code="123456",
                    signature_blob_ref=None,
                    photo_blob_ref=None,
                    gps_lat=Decimal("12.9"),
                    gps_lng=Decimal("77.6"),
                    payment_method="cash",
                    amount_collected=Decimal("3600"),
                    changed_by=uuid.uuid4(),
                )
            )
        pod_repo.create.assert_not_called()
        mock_uow.commit.assert_not_called()

    async def test_blank_signature_ref_saves_nothing(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        cylinder_type_id = uuid.uuid4()
        order, route = self._departed_order_and_route(cylinder_type_id)
        mock_order_repo.get_by_id.return_value = order
        _stub_route_lookup(mock_route_repo, route)
        use_case, pod_repo, _otp = self._deps(
            mock_order_repo, mock_route_repo, mock_inventory_repo, mock_uow
        )

        with pytest.raises(IncompletePodError):
            await use_case.execute(
                DeliverOrderCommand(
                    order_id=order.id,
                    lines=[DeliveredLine(cylinder_type_id=cylinder_type_id, quantity_delivered=4)],
                    otp_code="123456",
                    signature_blob_ref="   ",
                    photo_blob_ref="photo-ref",
                    gps_lat=Decimal("12.9"),
                    gps_lng=Decimal("77.6"),
                    payment_method="cash",
                    amount_collected=Decimal("3600"),
                    changed_by=uuid.uuid4(),
                )
            )
        mock_order_repo.save.assert_not_called()
        mock_route_repo.save.assert_not_called()
        pod_repo.create.assert_not_called()
        mock_uow.commit.assert_not_called()

    async def test_over_delivery_saves_nothing(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        cylinder_type_id = uuid.uuid4()
        order, route = self._departed_order_and_route(cylinder_type_id, reserved=4)
        mock_order_repo.get_by_id.return_value = order
        _stub_route_lookup(mock_route_repo, route)
        vehicle_location = _make_vehicle_location(location_ref_id=route.vehicle_id)
        mock_inventory_repo.get_by_location_ref.return_value = vehicle_location
        use_case, pod_repo, _otp = self._deps(
            mock_order_repo, mock_route_repo, mock_inventory_repo, mock_uow
        )

        with pytest.raises(InsufficientVehicleStockError):
            await use_case.execute(
                DeliverOrderCommand(
                    order_id=order.id,
                    lines=[DeliveredLine(cylinder_type_id=cylinder_type_id, quantity_delivered=99)],
                    otp_code="123456",
                    signature_blob_ref="sig-ref",
                    photo_blob_ref="photo-ref",
                    gps_lat=Decimal("12.9"),
                    gps_lng=Decimal("77.6"),
                    payment_method="cash",
                    amount_collected=Decimal("3600"),
                    changed_by=uuid.uuid4(),
                )
            )
        mock_order_repo.save.assert_not_called()
        mock_inventory_repo.save.assert_not_called()
        mock_route_repo.save.assert_not_called()
        pod_repo.create.assert_not_called()
        mock_uow.commit.assert_not_called()
        assert route.stops[0].status == "pending"


class TestGetOrderEmptiesUseCase:
    async def test_lists_every_size_on_the_order_then_the_other_sizes_held(
        self, mock_order_repo: MagicMock
    ) -> None:
        ordered, small, large, returned = (uuid.uuid4() for _ in range(4))
        order = _make_order(lines=[OrderLine(uuid.uuid4(), ordered, 2)])
        mock_order_repo.get_by_id.return_value = order
        ledger_repo = MagicMock()
        ledger_repo.get_by_customer_id = AsyncMock(
            return_value=_ledger_holding({small: 3, large: 1, returned: 0})
        )
        types = []
        for type_id, name in [(ordered, "14.2KG"), (small, "5KG"), (large, "19KG")]:
            cylinder_type = MagicMock()
            cylinder_type.id = type_id
            cylinder_type.name = name
            types.append(cylinder_type)
        type_repo = MagicMock()
        type_repo.list_for_tenant = AsyncMock(return_value=types)

        held = await GetOrderEmptiesUseCase(mock_order_repo, ledger_repo, type_repo).execute(
            order.id
        )

        # The ordered size is listed although none of it is held; a size that
        # has all come back is not.
        assert [(h.cylinder_type_name, h.quantity_held) for h in held] == [
            ("14.2KG", 0),
            ("19KG", 1),
            ("5KG", 3),
        ]
        ledger_repo.get_by_customer_id.assert_awaited_once_with(order.tenant_id, order.customer_id)

    async def test_unknown_order_is_not_found(self, mock_order_repo: MagicMock) -> None:
        mock_order_repo.get_by_id.return_value = None

        with pytest.raises(NotFoundError):
            await GetOrderEmptiesUseCase(mock_order_repo, MagicMock(), MagicMock()).execute(
                uuid.uuid4()
            )


class TestCancelOrderUseCase:
    @pytest.mark.parametrize("status", ["delivered", "closed", "cancelled", "draft"])
    async def test_cancel_is_refused_once_delivered_closed_or_cancelled(
        self,
        status: str,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        """The customer app hides Cancel for these statuses; the server must
        refuse it too, whatever a stale or hand-made client sends."""
        order = _make_order(status=status)
        mock_order_repo.get_by_id.return_value = order
        use_case = CancelOrderUseCase(
            mock_order_repo, mock_route_repo, mock_inventory_repo, MagicMock(), mock_uow
        )

        with pytest.raises(InvalidOrderStatusTransitionError):
            await use_case.execute(
                CancelOrderCommand(order_id=order.id, reason="too late", cancelled_by=uuid.uuid4())
            )

        mock_order_repo.save.assert_not_called()
        mock_uow.commit.assert_not_called()

    async def test_free_cancel_releases_reservation_and_cancels_route_stop(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        cylinder_type_id = uuid.uuid4()
        order, route = _assigned_order_with_route(cylinder_type_id, reserved=3)
        mock_order_repo.get_by_id.return_value = order
        _stub_route_lookup(mock_route_repo, route)

        vehicle_location = _make_vehicle_location(
            location_ref_id=route.vehicle_id, balances={(cylinder_type_id, "filled"): 7}
        )
        mock_inventory_repo.get_by_location_ref.return_value = vehicle_location

        cancellation_repo = MagicMock()
        use_case = CancelOrderUseCase(
            mock_order_repo, mock_route_repo, mock_inventory_repo, cancellation_repo, mock_uow
        )

        result = await use_case.execute(
            CancelOrderCommand(
                order_id=order.id, reason="Customer changed mind", cancelled_by=uuid.uuid4()
            )
        )

        assert result.pending_approval is False
        assert result.order.status == "cancelled"
        assert vehicle_location.balance_of(cylinder_type_id, "filled") == 10
        assert route.stops[0].status == "cancelled"
        mock_order_repo.save.assert_called_once()
        mock_inventory_repo.save.assert_called_once()
        mock_route_repo.save.assert_called_once()
        mock_uow.commit.assert_called_once()

    async def test_post_dispatch_cancel_creates_pending_record_without_status_change(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        cylinder_type_id = uuid.uuid4()
        order, _route = _assigned_order_with_route(cylinder_type_id, reserved=2)
        order.dispatch(changed_by=uuid.uuid4())
        order.depart(changed_by=uuid.uuid4())
        mock_order_repo.get_by_id.return_value = order

        cancellation_repo = MagicMock()
        cancellation_repo.get_pending_by_order_id = AsyncMock(return_value=None)
        cancellation_repo.next_id = MagicMock(return_value=uuid.uuid4())
        cancellation_repo.create = AsyncMock(
            return_value=CancellationRecordEntry(
                id=uuid.uuid4(),
                tenant_id=order.tenant_id,
                order_id=order.id,
                cancelled_by=uuid.uuid4(),
                approved_by=None,
                cancellation_charge=None,
                reason="Post-dispatch",
                requested_at=datetime.now(UTC),
                approved_at=None,
            )
        )
        use_case = CancelOrderUseCase(
            mock_order_repo, mock_route_repo, mock_inventory_repo, cancellation_repo, mock_uow
        )

        result = await use_case.execute(
            CancelOrderCommand(order_id=order.id, reason="Post-dispatch", cancelled_by=uuid.uuid4())
        )

        assert result.pending_approval is True
        assert result.order.status == "out_for_delivery"
        cancellation_repo.create.assert_called_once()
        # Saved unchanged only so the unit of work dispatches the
        # `CancellationRequested` event that alerts the approvers.
        mock_order_repo.save.assert_called_once_with(result.order)
        assert [type(e).__name__ for e in result.order.events][-1] == "CancellationRequested"
        mock_route_repo.save.assert_not_called()
        mock_uow.commit.assert_called_once()

    async def test_second_post_dispatch_request_is_refused(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        order, _route = _assigned_order_with_route(uuid.uuid4(), reserved=1)
        order.dispatch(changed_by=uuid.uuid4())
        order.depart(changed_by=uuid.uuid4())
        mock_order_repo.get_by_id.return_value = order

        cancellation_repo = MagicMock()
        cancellation_repo.get_pending_by_order_id = AsyncMock(
            return_value=_pending_cancellation(order)
        )
        cancellation_repo.create = AsyncMock()
        use_case = CancelOrderUseCase(
            mock_order_repo, mock_route_repo, mock_inventory_repo, cancellation_repo, mock_uow
        )

        with pytest.raises(ConflictError) as exc_info:
            await use_case.execute(
                CancelOrderCommand(order_id=order.id, reason="Again", cancelled_by=uuid.uuid4())
            )
        assert str(order.id) not in str(exc_info.value)
        cancellation_repo.create.assert_not_called()
        mock_uow.commit.assert_not_called()

    async def test_missing_order_raises_not_found(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        cancellation_repo = MagicMock()
        use_case = CancelOrderUseCase(
            mock_order_repo, mock_route_repo, mock_inventory_repo, cancellation_repo, mock_uow
        )
        with pytest.raises(NotFoundError):
            await use_case.execute(
                CancelOrderCommand(order_id=uuid.uuid4(), reason="n/a", cancelled_by=uuid.uuid4())
            )
        mock_order_repo.save.assert_not_called()
        mock_uow.commit.assert_not_called()


def _pending_cancellation(order: Order) -> CancellationRecordEntry:
    return CancellationRecordEntry(
        id=uuid.uuid4(),
        tenant_id=order.tenant_id,
        order_id=order.id,
        cancelled_by=uuid.uuid4(),
        approved_by=None,
        cancellation_charge=None,
        reason="Customer not home",
        requested_at=datetime.now(UTC),
        approved_at=None,
    )


class TestPendingCancellation:
    """The dashboard shows Approve Cancellation only when a request is
    waiting, and messages name the order by number, never by id."""

    async def test_returns_waiting_request(self, mock_order_repo: MagicMock) -> None:
        order, _route = _assigned_order_with_route(uuid.uuid4(), reserved=1)
        mock_order_repo.get_by_id.return_value = order
        pending = _pending_cancellation(order)
        cancellation_repo = MagicMock()
        cancellation_repo.get_pending_by_order_id = AsyncMock(return_value=pending)

        config_repo = MagicMock()
        config_repo.list_for_tenant_and_key = AsyncMock(return_value=[])

        result = await GetCancellationRequestUseCase(
            mock_order_repo, cancellation_repo, config_repo
        ).execute(GetOrderQuery(order_id=order.id))

        assert result is not None
        assert result.record == pending
        assert result.estimated_charge == Decimal("0")

    async def test_none_when_no_request(self, mock_order_repo: MagicMock) -> None:
        order, _route = _assigned_order_with_route(uuid.uuid4(), reserved=1)
        mock_order_repo.get_by_id.return_value = order
        cancellation_repo = MagicMock()
        cancellation_repo.get_pending_by_order_id = AsyncMock(return_value=None)

        result = await GetCancellationRequestUseCase(
            mock_order_repo, cancellation_repo, MagicMock()
        ).execute(GetOrderQuery(order_id=order.id))

        assert result is None

    async def test_include_decided_returns_a_rejected_request_without_estimate(
        self, mock_order_repo: MagicMock
    ) -> None:
        order, _route = _assigned_order_with_route(uuid.uuid4(), reserved=1)
        mock_order_repo.get_by_id.return_value = order
        rejected = replace(
            _pending_cancellation(order),
            rejected_by=uuid.uuid4(),
            rejected_at=datetime.now(UTC),
            rejection_reason="Already on the doorstep",
        )
        cancellation_repo = MagicMock()
        cancellation_repo.get_latest_by_order_id = AsyncMock(return_value=rejected)

        result = await GetCancellationRequestUseCase(
            mock_order_repo, cancellation_repo, MagicMock()
        ).execute(GetOrderQuery(order_id=order.id), include_decided=True)

        assert result is not None
        assert result.record.status == "rejected"
        assert result.estimated_charge is None

    async def test_reject_declines_the_waiting_request(
        self, mock_order_repo: MagicMock, mock_uow: MagicMock
    ) -> None:
        order, _route = _assigned_order_with_route(uuid.uuid4(), reserved=1)
        mock_order_repo.get_by_id.return_value = order
        pending = _pending_cancellation(order)
        cancellation_repo = MagicMock()
        cancellation_repo.get_pending_by_order_id = AsyncMock(return_value=pending)
        cancellation_repo.reject = AsyncMock(return_value=pending)
        manager = uuid.uuid4()

        await RejectOrderCancellationUseCase(mock_order_repo, cancellation_repo, mock_uow).execute(
            RejectOrderCancellationCommand(
                order_id=order.id, rejected_by=manager, reason="  Driver  is at the gate "
            )
        )

        cancellation_repo.reject.assert_awaited_once_with(
            pending.id, rejected_by=manager, reason="Driver is at the gate"
        )
        mock_uow.commit.assert_called_once()
        mock_order_repo.save.assert_not_called()

    async def test_reject_needs_a_reason_and_a_waiting_request(
        self, mock_order_repo: MagicMock, mock_uow: MagicMock
    ) -> None:
        order, _route = _assigned_order_with_route(uuid.uuid4(), reserved=1)
        mock_order_repo.get_by_id.return_value = order
        cancellation_repo = MagicMock()
        cancellation_repo.get_pending_by_order_id = AsyncMock(return_value=None)
        use_case = RejectOrderCancellationUseCase(mock_order_repo, cancellation_repo, mock_uow)

        with pytest.raises(ValidationError):
            await use_case.execute(
                RejectOrderCancellationCommand(
                    order_id=order.id, rejected_by=uuid.uuid4(), reason=" "
                )
            )
        with pytest.raises(NotFoundError, match="no cancellation request"):
            await use_case.execute(
                RejectOrderCancellationCommand(
                    order_id=order.id, rejected_by=uuid.uuid4(), reason="No"
                )
            )
        mock_uow.commit.assert_not_called()

    async def test_approve_without_request_names_order_not_id(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_inventory_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        order, _route = _assigned_order_with_route(uuid.uuid4(), reserved=1)
        mock_order_repo.get_by_id.return_value = order
        cancellation_repo = MagicMock()
        cancellation_repo.get_pending_by_order_id = AsyncMock(return_value=None)
        use_case = ApproveOrderCancellationUseCase(
            mock_order_repo,
            mock_route_repo,
            mock_inventory_repo,
            cancellation_repo,
            MagicMock(),
            mock_uow,
        )

        with pytest.raises(NotFoundError) as exc_info:
            await use_case.execute(
                ApproveOrderCancellationCommand(order_id=order.id, approved_by=uuid.uuid4())
            )
        assert str(order.id) not in str(exc_info.value)
        assert "no cancellation request" in str(exc_info.value)
        mock_uow.commit.assert_not_called()


class TestDepartOrderUseCase:
    """The delivery OTP goes out after commit, so an SMS outage must not turn
    an already-departed order into an error for the driver."""

    async def _depart(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_uow: MagicMock,
        otp_delivery: AsyncMock,
        *,
        load_route: bool = True,
    ) -> Order:
        order, route = _assigned_order_with_route(uuid.uuid4())
        order.dispatch(changed_by=uuid.uuid4())
        if load_route:
            route.change_status("loaded")
        self.route = route
        mock_order_repo.get_by_id.return_value = order
        _stub_route_lookup(mock_route_repo, route)
        customer_repo = MagicMock()
        customer_repo.get_by_id = AsyncMock(return_value=_make_customer())
        otp_store = MagicMock()
        otp_store.issue = AsyncMock(return_value="482913")

        self.otp_store = otp_store
        self.delivery_code_store = MagicMock()
        self.delivery_code_store.remember = AsyncMock()

        use_case = DepartOrderUseCase(
            mock_order_repo,
            mock_route_repo,
            customer_repo,
            otp_store,
            otp_delivery,
            mock_uow,
            self.delivery_code_store,
            delivery_otp_ttl_seconds=86400,
        )
        return await use_case.execute(
            DepartOrderCommand(order_id=order.id, changed_by=uuid.uuid4())
        )

    async def test_sends_the_delivery_otp_to_the_customer(
        self, mock_order_repo: MagicMock, mock_route_repo: MagicMock, mock_uow: MagicMock
    ) -> None:
        otp_delivery = AsyncMock()
        result = await self._depart(mock_order_repo, mock_route_repo, mock_uow, otp_delivery)

        assert result.status == "out_for_delivery"
        otp_delivery.send.assert_awaited_once_with("+919876543210", "482913", purpose="delivery")

    async def test_the_delivery_otp_lasts_for_the_delivery_ttl_not_the_login_ttl(
        self, mock_order_repo: MagicMock, mock_route_repo: MagicMock, mock_uow: MagicMock
    ) -> None:
        """Regression: the code used the 5-minute login TTL, so it had
        expired by the time most drivers reached the customer."""
        await self._depart(mock_order_repo, mock_route_repo, mock_uow, AsyncMock())

        assert self.otp_store.issue.await_args.kwargs == {"ttl_seconds": 86400}

    async def test_keeps_the_code_for_the_customer_to_see_in_their_app(
        self, mock_order_repo: MagicMock, mock_route_repo: MagicMock, mock_uow: MagicMock
    ) -> None:
        """CA-04: a late or lost SMS must not leave the driver stuck at the
        door — the customer's app shows the same code."""
        order = await self._depart(mock_order_repo, mock_route_repo, mock_uow, AsyncMock())

        self.delivery_code_store.remember.assert_awaited_once_with(
            order.tenant_id, order.id, "482913", ttl_seconds=86400
        )

    async def test_departing_moves_the_loaded_route_to_in_progress(
        self, mock_order_repo: MagicMock, mock_route_repo: MagicMock, mock_uow: MagicMock
    ) -> None:
        await self._depart(mock_order_repo, mock_route_repo, mock_uow, AsyncMock())

        assert self.route.status == "in_progress"

    async def test_cannot_depart_until_the_van_is_loaded(
        self, mock_order_repo: MagicMock, mock_route_repo: MagicMock, mock_uow: MagicMock
    ) -> None:
        """Regression: departing on a `planned` route left the order out for
        delivery on a route that could never accept proof of delivery."""
        otp_delivery = AsyncMock()
        with pytest.raises(RouteNotLoadedError):
            await self._depart(
                mock_order_repo, mock_route_repo, mock_uow, otp_delivery, load_route=False
            )

        mock_order_repo.save.assert_not_called()
        mock_uow.commit.assert_not_called()
        self.otp_store.issue.assert_not_called()
        otp_delivery.send.assert_not_called()

    async def test_an_sms_outage_does_not_fail_the_departure(
        self, mock_order_repo: MagicMock, mock_route_repo: MagicMock, mock_uow: MagicMock
    ) -> None:
        otp_delivery = AsyncMock()
        otp_delivery.send.side_effect = ServiceUnavailableError("SMS down")
        result = await self._depart(mock_order_repo, mock_route_repo, mock_uow, otp_delivery)

        assert result.status == "out_for_delivery"
        mock_uow.commit.assert_called_once()


class TestRecordFailedDeliveryUseCase:
    async def test_a_route_still_planned_is_refused(
        self, mock_order_repo: MagicMock, mock_route_repo: MagicMock, mock_uow: MagicMock
    ) -> None:
        order, route = _assigned_order_with_route(uuid.uuid4())
        order.dispatch(changed_by=uuid.uuid4())
        order.depart(changed_by=uuid.uuid4())
        mock_order_repo.get_by_id.return_value = order
        _stub_route_lookup(mock_route_repo, route)
        use_case = RecordFailedDeliveryUseCase(mock_order_repo, mock_route_repo, mock_uow)

        with pytest.raises(RouteNotLoadedError):
            await use_case.execute(
                RecordFailedDeliveryCommand(
                    order_id=order.id,
                    reason_code="customer_unavailable",
                    resolution_action="reschedule",
                    recorded_by=uuid.uuid4(),
                )
            )
        assert order.status == "out_for_delivery"
        mock_uow.commit.assert_not_called()


class TestResendDeliveryOtpUseCase:
    def _use_case(
        self, mock_order_repo: MagicMock, order: Order, otp_delivery: AsyncMock
    ) -> tuple[ResendDeliveryOtpUseCase, MagicMock]:
        mock_order_repo.get_by_id.return_value = order
        customer_repo = MagicMock()
        customer_repo.get_by_id = AsyncMock(return_value=_make_customer())
        otp_store = MagicMock()
        otp_store.issue = AsyncMock(return_value="190274")
        self.delivery_code_store = MagicMock()
        self.delivery_code_store.remember = AsyncMock()
        use_case = ResendDeliveryOtpUseCase(
            mock_order_repo,
            customer_repo,
            otp_store,
            otp_delivery,
            self.delivery_code_store,
            delivery_otp_ttl_seconds=86400,
        )
        return use_case, otp_store

    async def test_issues_and_sends_a_fresh_code_while_out_for_delivery(
        self, mock_order_repo: MagicMock
    ) -> None:
        order, _route = _assigned_order_with_route(uuid.uuid4())
        order.dispatch(changed_by=uuid.uuid4())
        order.depart(changed_by=uuid.uuid4())
        otp_delivery = AsyncMock()
        use_case, otp_store = self._use_case(mock_order_repo, order, otp_delivery)

        await use_case.execute(ResendDeliveryOtpCommand(order_id=order.id))

        otp_store.issue.assert_awaited_once_with(
            order_delivery_otp_key(order.tenant_id, order.id), ttl_seconds=86400
        )
        otp_delivery.send.assert_awaited_once_with("+919876543210", "190274", purpose="delivery")
        self.delivery_code_store.remember.assert_awaited_once_with(
            order.tenant_id, order.id, "190274", ttl_seconds=86400
        )

    async def test_refuses_an_order_that_is_not_out_for_delivery(
        self, mock_order_repo: MagicMock
    ) -> None:
        order, _route = _assigned_order_with_route(uuid.uuid4())
        otp_delivery = AsyncMock()
        use_case, otp_store = self._use_case(mock_order_repo, order, otp_delivery)

        with pytest.raises(ConflictError):
            await use_case.execute(ResendDeliveryOtpCommand(order_id=order.id))
        otp_store.issue.assert_not_called()
        otp_delivery.send.assert_not_called()

    async def test_an_sms_outage_is_reported_to_the_driver(
        self, mock_order_repo: MagicMock
    ) -> None:
        order, _route = _assigned_order_with_route(uuid.uuid4())
        order.dispatch(changed_by=uuid.uuid4())
        order.depart(changed_by=uuid.uuid4())
        otp_delivery = AsyncMock()
        otp_delivery.send.side_effect = ServiceUnavailableError("SMS down")
        use_case, _otp_store = self._use_case(mock_order_repo, order, otp_delivery)

        with pytest.raises(ServiceUnavailableError):
            await use_case.execute(ResendDeliveryOtpCommand(order_id=order.id))


class TestRescheduleOrderUseCase:
    """Regression coverage for the D-12 retry gap: `RescheduleOrderUseCase`
    used to leave the paired `RouteStop` stuck `failed` forever, which made
    the retry's later `deliver()` call 409 out of `Route.
    record_proof_of_delivery()`'s own transition guard.
    """

    def _failed_delivery_order_and_route(
        self, cylinder_type_id: uuid.UUID, reserved: int = 2
    ) -> tuple[Order, Route]:
        order, route = _assigned_order_with_route(cylinder_type_id, reserved=reserved)
        order.dispatch(changed_by=uuid.uuid4())
        order.depart(changed_by=uuid.uuid4())
        route.change_status("loaded")
        route.change_status("in_progress")
        stop_id = route.stops[0].id
        order.fail_delivery(
            reason_code="customer_unavailable",
            resolution_action="reschedule",
            recorded_by=uuid.uuid4(),
        )
        route.record_failed_delivery(stop_id, "customer_unavailable")
        return order, route

    async def test_resets_route_stop_and_saves_both_aggregates(
        self,
        mock_order_repo: MagicMock,
        mock_route_repo: MagicMock,
        mock_uow: MagicMock,
    ) -> None:
        cylinder_type_id = uuid.uuid4()
        order, route = self._failed_delivery_order_and_route(cylinder_type_id)
        mock_order_repo.get_by_id.return_value = order
        _stub_route_lookup(mock_route_repo, route)

        use_case = RescheduleOrderUseCase(mock_order_repo, mock_route_repo, mock_uow)
        result = await use_case.execute(
            RescheduleOrderCommand(order_id=order.id, changed_by=uuid.uuid4())
        )

        assert result.status == "ready_for_dispatch"
        assert route.stops[0].status == "pending"
        mock_order_repo.save.assert_called_once()
        mock_route_repo.save.assert_called_once()
        mock_uow.commit.assert_called_once()

    async def test_missing_order_raises_not_found(
        self, mock_order_repo: MagicMock, mock_route_repo: MagicMock, mock_uow: MagicMock
    ) -> None:
        use_case = RescheduleOrderUseCase(mock_order_repo, mock_route_repo, mock_uow)
        with pytest.raises(NotFoundError):
            await use_case.execute(
                RescheduleOrderCommand(order_id=uuid.uuid4(), changed_by=uuid.uuid4())
            )
        mock_order_repo.save.assert_not_called()
        mock_uow.commit.assert_not_called()


def _single_use_case_factory(
    cancel_use_case: MagicMock,
) -> Callable[[], AbstractAsyncContextManager[MagicMock]]:
    """`BulkCancelOrdersUseCase` requires a *fresh*-`CancelOrderUseCase`
    factory in production (see its own docstring) — for these mocked-repo
    tests, returning the one shared mock via a trivial async context
    manager is enough to exercise the loop/error-isolation logic.
    """

    @asynccontextmanager
    async def _factory() -> AsyncIterator[MagicMock]:
        yield cancel_use_case

    return _factory


class TestBulkCancelOrdersUseCase:
    async def test_over_threshold_enqueues_a_job(self) -> None:
        cancel_use_case = MagicMock()
        job_queue = MagicMock()
        job_queue.enqueue = AsyncMock(return_value="job-123")
        use_case = BulkCancelOrdersUseCase(_single_use_case_factory(cancel_use_case), job_queue)

        order_ids = [uuid.uuid4() for _ in range(51)]
        result = await use_case.execute(
            BulkCancelOrdersCommand(
                tenant_id=uuid.uuid4(),
                order_ids=order_ids,
                reason="Bulk",
                cancelled_by=uuid.uuid4(),
            )
        )

        assert result.job_id == "job-123"
        assert result.results is None
        job_queue.enqueue.assert_called_once()

    async def test_under_threshold_runs_synchronously_and_isolates_failures(self) -> None:
        cancel_use_case = MagicMock()
        good_id, bad_id = uuid.uuid4(), uuid.uuid4()

        async def _execute(command: CancelOrderCommand) -> MagicMock:
            if command.order_id == bad_id:
                raise NotFoundError("no such order", order_id=str(bad_id))
            return MagicMock()

        cancel_use_case.execute = AsyncMock(side_effect=_execute)
        job_queue = MagicMock()
        use_case = BulkCancelOrdersUseCase(_single_use_case_factory(cancel_use_case), job_queue)

        result = await use_case.execute(
            BulkCancelOrdersCommand(
                tenant_id=uuid.uuid4(),
                order_ids=[good_id, bad_id],
                reason="Bulk",
                cancelled_by=uuid.uuid4(),
            )
        )

        assert result.job_id is None
        assert result.results is not None
        by_id = {r.order_id: r for r in result.results}
        assert by_id[good_id].succeeded is True
        assert by_id[bad_id].succeeded is False
        assert by_id[bad_id].error_code == "RESOURCE_NOT_FOUND"
        job_queue.enqueue.assert_not_called()

    async def test_under_threshold_opens_a_fresh_use_case_per_order(self) -> None:
        """Regression test: a single shared `UnitOfWork`/`CancelOrderUseCase`
        reused across the loop silently broke every order after the first
        (RLS's tenant GUC resets on the first commit; `UnitOfWork.commit()`
        is a one-shot no-op after that). The factory must be invoked once
        per order, each call yielding its own use case.
        """
        order_ids = [uuid.uuid4() for _ in range(3)]
        opened: list[MagicMock] = []

        @asynccontextmanager
        async def factory() -> AsyncIterator[MagicMock]:
            use_case = MagicMock()
            use_case.execute = AsyncMock(return_value=MagicMock())
            opened.append(use_case)
            yield use_case

        job_queue = MagicMock()
        use_case = BulkCancelOrdersUseCase(factory, job_queue)

        result = await use_case.execute(
            BulkCancelOrdersCommand(
                tenant_id=uuid.uuid4(),
                order_ids=order_ids,
                reason="Bulk",
                cancelled_by=uuid.uuid4(),
            )
        )

        assert len(opened) == len(order_ids)
        assert result.results is not None
        assert all(r.succeeded for r in result.results)
        for opened_use_case in opened:
            opened_use_case.execute.assert_awaited_once()


class TestGetDeliveryCodeUseCase:
    def _use_case(
        self, mock_order_repo: MagicMock, order: Order, code: str | None = "554210"
    ) -> tuple[GetDeliveryCodeUseCase, MagicMock]:
        mock_order_repo.get_by_id.return_value = order
        store = MagicMock()
        store.recall = AsyncMock(return_value=code)
        return GetDeliveryCodeUseCase(mock_order_repo, store), store

    @staticmethod
    def _out_for_delivery() -> Order:
        order, _route = _assigned_order_with_route(uuid.uuid4())
        order.dispatch(changed_by=uuid.uuid4())
        order.depart(changed_by=uuid.uuid4())
        return order

    async def test_the_orders_own_customer_reads_the_pending_code(
        self, mock_order_repo: MagicMock
    ) -> None:
        order = self._out_for_delivery()
        use_case, store = self._use_case(mock_order_repo, order)

        code = await use_case.execute(
            GetDeliveryCodeQuery(order_id=order.id, customer_id=order.customer_id)
        )

        assert code == "554210"
        store.recall.assert_awaited_once_with(order.tenant_id, order.id)

    async def test_another_customer_gets_not_found(self, mock_order_repo: MagicMock) -> None:
        order = self._out_for_delivery()
        use_case, store = self._use_case(mock_order_repo, order)

        with pytest.raises(NotFoundError):
            await use_case.execute(
                GetDeliveryCodeQuery(order_id=order.id, customer_id=uuid.uuid4())
            )
        store.recall.assert_not_called()

    async def test_no_code_unless_the_order_is_out_for_delivery(
        self, mock_order_repo: MagicMock
    ) -> None:
        order, _route = _assigned_order_with_route(uuid.uuid4())
        use_case, store = self._use_case(mock_order_repo, order)

        code = await use_case.execute(
            GetDeliveryCodeQuery(order_id=order.id, customer_id=order.customer_id)
        )

        assert code is None
        store.recall.assert_not_called()
