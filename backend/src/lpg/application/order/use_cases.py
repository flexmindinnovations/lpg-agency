"""Application use cases for the order bounded context.

One class per endpoint (`api/v1/routers/order.py`), following the
established pattern: delegate all business invariant checks to the
aggregate, persist via the repository, commit via the Unit of Work, which
dispatches domain events after commit.

**The atomic multi-aggregate pattern** (`AssignOrderUseCase`,
`DeliverOrderUseCase`, `ApproveOrderCancellationUseCase`, the free-cancel
path of `CancelOrderUseCase`) is an exact copy of
`application/inventory/use_cases.py::LoadTransferUseCase`'s proven shape:
load every aggregate involved into memory first, mutate every aggregate in
memory, and only once every mutation has succeeded call `.save()` on each
touched repository, then `unit_of_work.commit()` exactly once. If any
mutation raises partway through, nothing has been saved yet and nothing
needs to be undone.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING

from lpg.application.common.cqrs import Command, Query
from lpg.application.common.errors import (
    ConflictError,
    EmptiesExceedHeldError,
    NotFoundError,
    OtpExpiredError,
    OtpMismatchError,
    PaymentNotSettledError,
    RouteNotLoadedError,
    ServiceUnavailableError,
    ValidationError,
)
from lpg.application.delivery.use_cases import (
    AssignOrderToRouteCommand,
    AssignOrderToRouteUseCase,
    ensure_crew_is_free,
)
from lpg.application.inventory.use_cases import GetOrCreateInventoryLocationUseCase
from lpg.application.order.settlement import SETTLEMENT_TOLERANCE, compute_settlement
from lpg.domain.delivery.route import ProofOfDelivery as RouteProofOfDelivery
from lpg.domain.delivery.route import Route
from lpg.domain.order.cancellation_fee import CancellationFeeCalculator
from lpg.domain.order.order import (
    ORDER_STATUSES,
    CollectedEmpty,
    DeliveredLine,
    DeliveryAddress,
    Order,
    OrderLine,
)
from lpg.domain.tenant.price_list import EffectivePriceResolver
from lpg.domain.tenant.tenant_configuration import TenantConfigurationResolver

if TYPE_CHECKING:
    import uuid
    from collections.abc import Callable, Sequence
    from contextlib import AbstractAsyncContextManager

    from lpg.application.accounting.ports import OnlinePaymentRepository
    from lpg.application.common.ports import JobQueuePort, UnitOfWork
    from lpg.application.customer.ports import CustomerRepository
    from lpg.application.cylinder_ledger.ports import CylinderLedgerRepository
    from lpg.application.delivery.ports import RouteRepository
    from lpg.application.identity.ports import OtpDeliveryPort, OtpStore
    from lpg.application.inventory.ports import InventoryLocationRepository
    from lpg.application.order.gst_snapshot import OrderGstSnapshotter
    from lpg.application.order.orderable import OrderableCylinderTypes
    from lpg.application.order.ports import (
        CancellationRecordEntry,
        CancellationRecordRepository,
        CreditLimitEvaluator,
        CylinderCapPolicy,
        DeliveryCodeStore,
        OrderNumberSequence,
        OrderRepository,
        OrderStatusHistoryEntry,
        ProofOfDeliveryEntry,
        ProofOfDeliveryRepository,
    )
    from lpg.application.tenant.ports import (
        CylinderTypeRepository,
        PriceListRepository,
        TenantConfigurationRepository,
    )
    from lpg.domain.customer.customer import Customer


_CANCELLATION_FEE_CONFIG_KEY = "cancellation_fee_amount"


def order_delivery_otp_key(tenant_id: uuid.UUID, order_id: uuid.UUID) -> str:
    """Distinct from the login-OTP key (`otp_request.py::otp_store_key`,
    keyed by phone number) — a customer can have a delivery OTP pending for
    one order and a login OTP pending at the same time without either
    invalidating the other.
    """
    return f"tenant:{tenant_id}:order-delivery-otp:{order_id}"


# ==========================================================================
# Create / Confirm
# ==========================================================================


@dataclass(frozen=True, slots=True)
class CreateOrderLine:
    cylinder_type_id: uuid.UUID
    quantity: int


@dataclass(frozen=True, slots=True)
class CreateOrderCommand(Command):
    tenant_id: uuid.UUID
    branch_id: uuid.UUID
    customer_id: uuid.UUID
    #: One of the customer's own saved addresses; the order keeps a snapshot
    #: of it (`DeliveryAddress`) so later edits to the address don't move a
    #: past delivery.
    address_id: uuid.UUID
    booking_source: str
    requested_date: datetime
    lines: Sequence[CreateOrderLine]
    created_by: uuid.UUID
    payment_method_preference: str | None = None


def _delivery_address_snapshot(customer: Customer, address_id: uuid.UUID) -> DeliveryAddress:
    """The order's delivery address, always taken from the customer's own
    saved address — never free text from the caller (DO-11)."""
    address = customer.address(address_id)
    return DeliveryAddress(
        address_line=address.one_line,
        latitude=address.latitude,
        longitude=address.longitude,
    )


class CreateOrderUseCase:
    """`draft -> booked`. Refuses, before an order number is drawn:

    - a customer who may not book (inactive, blocked, KYC rejected/expired);
    - an address that is not one of the customer's own;
    - a cylinder type that can't be ordered (inactive, unpriced for this
      customer, or out of stock at the branch — `OrderableCylinderTypes`);
    - a booking over the customer's cylinder holding cap (BR-04), when a
      `cylinder_cap_policy` is given.
    """

    def __init__(
        self,
        repository: OrderRepository,
        unit_of_work: UnitOfWork,
        order_number_sequence: OrderNumberSequence,
        customer_repository: CustomerRepository,
        orderable_cylinder_types: OrderableCylinderTypes,
        cylinder_cap_policy: CylinderCapPolicy | None = None,
    ) -> None:
        self._repository = repository
        self._unit_of_work = unit_of_work
        self._order_number_sequence = order_number_sequence
        self._customer_repository = customer_repository
        self._orderable = orderable_cylinder_types
        self._cylinder_cap_policy = cylinder_cap_policy

    async def execute(self, command: CreateOrderCommand) -> Order:
        customer = await self._customer_repository.get_by_id(command.customer_id)
        if customer is None:
            msg = "Customer not found."
            raise NotFoundError(msg, customer_id=str(command.customer_id))
        customer.ensure_can_place_orders()
        delivery_address = _delivery_address_snapshot(customer, command.address_id)
        requested_lines = [(line.cylinder_type_id, line.quantity) for line in command.lines]
        await self._orderable.require(
            tenant_id=command.tenant_id,
            branch_id=command.branch_id,
            customer_type=customer.customer_type,
            lines=requested_lines,
        )
        if self._cylinder_cap_policy is not None:
            await self._cylinder_cap_policy.evaluate(
                tenant_id=command.tenant_id,
                customer_id=customer.id,
                customer_type=customer.customer_type,
                requested_lines=requested_lines,
            )

        order_number = await self._order_number_sequence.next()
        order = Order(
            order_id=self._repository.next_id(),
            tenant_id=command.tenant_id,
            branch_id=command.branch_id,
            customer_id=command.customer_id,
            address_id=command.address_id,
            order_number=order_number,
            delivery_address=delivery_address,
            booking_source=command.booking_source,
            requested_date=command.requested_date,
            payment_method_preference=command.payment_method_preference,
            lines=[
                OrderLine(
                    line_id=self._repository.next_id(),
                    cylinder_type_id=line.cylinder_type_id,
                    quantity_ordered=line.quantity,
                )
                for line in command.lines
            ],
        )
        order.submit(changed_by=command.created_by)
        await self._repository.save(order)
        await self._unit_of_work.commit()
        return order


async def _current_unit_prices(
    price_list_repository: PriceListRepository,
    order: Order,
    customer_type: str,
    lines: Sequence[OrderLine],
) -> dict[uuid.UUID, Decimal]:
    """The price in effect now for each line's cylinder type."""
    now = datetime.now(UTC)
    unit_prices: dict[uuid.UUID, Decimal] = {}
    for line in lines:
        entries = await price_list_repository.list_for_tenant_and_cylinder_type(
            order.tenant_id, line.cylinder_type_id, customer_type
        )
        resolved = EffectivePriceResolver.resolve(
            entries,
            cylinder_type_id=line.cylinder_type_id,
            customer_type=customer_type,
            branch_id=order.branch_id,
            at=now,
        )
        if resolved is None:
            msg = (
                f"No price configured for cylinder type {line.cylinder_type_id} "
                f"for {customer_type} customers. Add one under Pricing."
            )
            raise NotFoundError(
                msg,
                cylinder_type_id=str(line.cylinder_type_id),
                customer_type=customer_type,
            )
        unit_prices[line.cylinder_type_id] = resolved.price
    return unit_prices


@dataclass(frozen=True, slots=True)
class AmendOrderCommand(Command):
    """Fields left `None` keep their current value."""

    order_id: uuid.UUID
    changed_by: uuid.UUID
    lines: Sequence[CreateOrderLine] | None = None
    requested_date: datetime | None = None
    address_id: uuid.UUID | None = None
    payment_method_preference: str | None = None


class AmendOrderUseCase:
    """Edit a booked or confirmed order before it is put on a trip (DO-13):
    quantities, cylinder types, delivery address or date. Runs the same
    checks as booking (orderable, cylinder cap) and, for a confirmed order,
    re-prices it and re-checks the credit limit.
    """

    def __init__(
        self,
        order_repository: OrderRepository,
        customer_repository: CustomerRepository,
        price_list_repository: PriceListRepository,
        orderable_cylinder_types: OrderableCylinderTypes,
        cylinder_cap_policy: CylinderCapPolicy,
        credit_limit_evaluator: CreditLimitEvaluator,
        unit_of_work: UnitOfWork,
        gst_snapshotter: OrderGstSnapshotter | None = None,
    ) -> None:
        self._order_repository = order_repository
        self._customer_repository = customer_repository
        self._price_list_repository = price_list_repository
        self._orderable = orderable_cylinder_types
        self._cylinder_cap_policy = cylinder_cap_policy
        self._credit_limit_evaluator = credit_limit_evaluator
        self._unit_of_work = unit_of_work
        self._gst_snapshotter = gst_snapshotter

    async def execute(self, command: AmendOrderCommand) -> Order:
        order = await self._order_repository.get_by_id(command.order_id)
        if order is None:
            msg = "Order not found."
            raise NotFoundError(msg, order_id=str(command.order_id))
        if not order.can_amend:
            msg = (
                f"{_order_label(order)} can no longer be edited: it is already on a trip. "
                "Cancel it and book again instead."
            )
            raise ConflictError(msg, order_id=str(order.id), status=order.status)
        customer = await self._customer_repository.get_by_id(order.customer_id)
        if customer is None:
            msg = "Customer not found."
            raise NotFoundError(msg, customer_id=str(order.customer_id))
        customer.ensure_can_place_orders()

        address_id = command.address_id or order.address_id
        delivery_address = (
            _delivery_address_snapshot(customer, address_id)
            if command.address_id is not None
            else order.delivery_address
        )
        lines = self._amended_lines(order, command.lines)
        requested = [(line.cylinder_type_id, line.quantity_ordered) for line in lines]
        await self._orderable.require(
            tenant_id=order.tenant_id,
            branch_id=order.branch_id,
            customer_type=customer.customer_type,
            lines=requested,
            exclude_order_id=order.id,
        )
        await self._cylinder_cap_policy.evaluate(
            tenant_id=order.tenant_id,
            customer_id=customer.id,
            customer_type=customer.customer_type,
            requested_lines=requested,
            exclude_order_id=order.id,
        )
        unit_prices = None
        gst = None
        if order.status == "confirmed":
            unit_prices = await _current_unit_prices(
                self._price_list_repository, order, customer.customer_type, lines
            )
            if self._gst_snapshotter is not None:
                gst = await self._gst_snapshotter.snapshot(
                    tenant_id=order.tenant_id,
                    cylinder_type_ids=[line.cylinder_type_id for line in lines],
                )
            await self._credit_limit_evaluator.evaluate(
                tenant_id=order.tenant_id,
                customer_id=customer.id,
                customer_type=customer.customer_type,
                order_total=sum(
                    (unit_prices[line.cylinder_type_id] * line.quantity_ordered for line in lines),
                    start=Decimal("0"),
                ),
            )

        order.amend(
            lines=lines,
            requested_date=command.requested_date or order.requested_date,
            address_id=address_id,
            delivery_address=delivery_address,
            payment_method_preference=(
                command.payment_method_preference or order.payment_method_preference
            ),
            changed_by=command.changed_by,
            unit_prices=unit_prices,
            gst_rates=gst.rates if gst else None,
            prices_include_gst=gst.prices_include_gst if gst else None,
        )
        await self._order_repository.save(order)
        await self._unit_of_work.commit()
        return order

    def _amended_lines(
        self, order: Order, requested: Sequence[CreateOrderLine] | None
    ) -> list[OrderLine]:
        """Keeps each existing line's id when its cylinder type stays."""
        if requested is None:
            return list(order.lines)
        existing = {line.cylinder_type_id: line for line in order.lines}
        lines: list[OrderLine] = []
        for wanted in requested:
            current = existing.get(wanted.cylinder_type_id)
            lines.append(
                OrderLine(
                    line_id=current.id if current else self._order_repository.next_id(),
                    cylinder_type_id=wanted.cylinder_type_id,
                    quantity_ordered=wanted.quantity,
                )
            )
        return lines


@dataclass(frozen=True, slots=True)
class ConfirmOrderCommand(Command):
    order_id: uuid.UUID
    changed_by: uuid.UUID


class ConfirmOrderUseCase:
    def __init__(
        self,
        order_repository: OrderRepository,
        customer_repository: CustomerRepository,
        price_list_repository: PriceListRepository,
        cylinder_cap_policy: CylinderCapPolicy,
        credit_limit_evaluator: CreditLimitEvaluator,
        unit_of_work: UnitOfWork,
        orderable_cylinder_types: OrderableCylinderTypes,
        gst_snapshotter: OrderGstSnapshotter | None = None,
    ) -> None:
        self._order_repository = order_repository
        self._customer_repository = customer_repository
        self._price_list_repository = price_list_repository
        self._cylinder_cap_policy = cylinder_cap_policy
        self._credit_limit_evaluator = credit_limit_evaluator
        self._unit_of_work = unit_of_work
        self._orderable = orderable_cylinder_types
        self._gst_snapshotter = gst_snapshotter

    async def execute(self, command: ConfirmOrderCommand) -> Order:
        order = await self._order_repository.get_by_id(command.order_id)
        if order is None:
            msg = "Order not found."
            raise NotFoundError(msg, order_id=str(command.order_id))
        customer = await self._customer_repository.get_by_id(order.customer_id)
        if customer is None:
            msg = f"No customer visible with id {order.customer_id}."
            raise NotFoundError(msg, customer_id=str(order.customer_id))

        requested_lines = [(line.cylinder_type_id, line.quantity_ordered) for line in order.lines]
        # Stock or pricing may have changed since booking; the order's own
        # booked quantity is left out of the branch's outstanding demand.
        await self._orderable.require(
            tenant_id=order.tenant_id,
            branch_id=order.branch_id,
            customer_type=customer.customer_type,
            lines=requested_lines,
            exclude_order_id=order.id,
        )
        await self._cylinder_cap_policy.evaluate(
            tenant_id=order.tenant_id,
            customer_id=order.customer_id,
            customer_type=customer.customer_type,
            requested_lines=requested_lines,
            exclude_order_id=order.id,
        )

        unit_prices = await _current_unit_prices(
            self._price_list_repository, order, customer.customer_type, order.lines
        )

        order_total_preview = sum(
            (unit_prices[line.cylinder_type_id] * line.quantity_ordered for line in order.lines),
            start=Decimal("0"),
        )
        await self._credit_limit_evaluator.evaluate(
            tenant_id=order.tenant_id,
            customer_id=order.customer_id,
            customer_type=customer.customer_type,
            order_total=order_total_preview,
        )

        gst = (
            await self._gst_snapshotter.snapshot(
                tenant_id=order.tenant_id,
                cylinder_type_ids=[line.cylinder_type_id for line in order.lines],
            )
            if self._gst_snapshotter is not None
            else None
        )
        order.confirm(
            unit_prices=unit_prices,
            changed_by=command.changed_by,
            gst_rates=gst.rates if gst else None,
            prices_include_gst=gst.prices_include_gst if gst else None,
        )
        await self._order_repository.save(order)
        await self._unit_of_work.commit()
        return order


# ==========================================================================
# Assign (atomic: Order + Route/RouteStop + vehicle InventoryLocation)
# ==========================================================================


@dataclass(frozen=True, slots=True)
class AssignOrderCommand(Command):
    order_id: uuid.UUID
    driver_id: uuid.UUID
    vehicle_id: uuid.UUID
    changed_by: uuid.UUID


class AssignOrderUseCase:
    """`confirmed -> assigned` — the single-order "quick assign" entry
    point (`POST /orders/{id}/assign`, driven from the Order Queue/Detail
    UI). Finds an already-open route for this exact driver+vehicle+day
    (`RouteRepository.get_route_with_open_stop_for`) or plans a new
    single-stop one, then delegates the actual atomic Order+Route+
    `InventoryLocation` mutation to `AssignOrderToRouteUseCase` — the same
    use case the Dispatch Board calls directly when a dispatcher assigns an
    unassigned order onto an already-planned route. Both paths converge on
    one place that does the reservation math and state transitions, so
    there is exactly one "assign an order" behavior, not two.
    """

    def __init__(
        self,
        order_repository: OrderRepository,
        route_repository: RouteRepository,
        inventory_location_repository: InventoryLocationRepository,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._order_repository = order_repository
        self._route_repository = route_repository
        self._assign_to_route = AssignOrderToRouteUseCase(
            route_repository, order_repository, inventory_location_repository, unit_of_work
        )

    async def execute(self, command: AssignOrderCommand) -> Order:
        order = await self._order_repository.get_by_id(command.order_id)
        if order is None:
            msg = "Order not found."
            raise NotFoundError(msg, order_id=str(command.order_id))

        route_date = order.requested_date.date()
        route = await self._route_repository.get_route_with_open_stop_for(
            command.driver_id, command.vehicle_id, route_date
        )
        if route is None:
            await ensure_crew_is_free(
                self._route_repository,
                driver_id=command.driver_id,
                vehicle_id=command.vehicle_id,
                route_date=route_date,
            )
            route = Route(
                route_id=self._route_repository.next_id(),
                tenant_id=order.tenant_id,
                branch_id=order.branch_id,
                driver_id=command.driver_id,
                vehicle_id=command.vehicle_id,
                route_date=order.requested_date,
                status="planned",
                stops=[],
            )
            route.record_planned()
            await self._route_repository.save(route)

        result = await self._assign_to_route.execute(
            AssignOrderToRouteCommand(
                route_id=route.id, order_id=order.id, changed_by=command.changed_by
            )
        )
        return result.order


# ==========================================================================
# Dispatch / depart / reschedule (single-aggregate)
# ==========================================================================


def _require_loaded_route(route: Route | None, order_id: uuid.UUID) -> None:
    """Departing, delivering and failing a delivery all need the order's
    route to be past `planned`: until the office loads the van (BR-12) the
    route can never reach `in_progress`, which proof of delivery requires.
    Checked before anything is mutated or an OTP is consumed, so the driver
    gets one clear reason instead of a delivery that bounces back to Start.
    """
    if route is not None and route.status == "planned":
        msg = (
            "The van for this route hasn't been loaded yet. Ask the office to "
            "finish loading the vehicle, then try again."
        )
        raise RouteNotLoadedError(msg, order_id=str(order_id), route_id=str(route.id))


def _start_route_if_loaded(route: Route | None) -> None:
    """`loaded -> in_progress` the first time an order on the route is worked."""
    if route is not None and route.status == "loaded":
        route.change_status("in_progress")


@dataclass(frozen=True, slots=True)
class DispatchOrderCommand(Command):
    order_id: uuid.UUID
    changed_by: uuid.UUID


class DispatchOrderUseCase:
    def __init__(self, repository: OrderRepository, unit_of_work: UnitOfWork) -> None:
        self._repository = repository
        self._unit_of_work = unit_of_work

    async def execute(self, command: DispatchOrderCommand) -> Order:
        order = await self._repository.get_by_id(command.order_id)
        if order is None:
            msg = "Order not found."
            raise NotFoundError(msg, order_id=str(command.order_id))
        order.dispatch(changed_by=command.changed_by)
        await self._repository.save(order)
        await self._unit_of_work.commit()
        return order


@dataclass(frozen=True, slots=True)
class DepartOrderCommand(Command):
    order_id: uuid.UUID
    changed_by: uuid.UUID


class DepartOrderUseCase:
    """`ready_for_dispatch -> out_for_delivery`. Also advances the paired
    `delivery.route` to `in_progress` if this is the first order on that
    route to depart — `Route.record_proof_of_delivery()`/`.record_failed_
    delivery()` (called later, from `DeliverOrderUseCase`/`RecordFailedDelivery
    UseCase`) both require the route to already be `in_progress`, and
    nothing else in the system triggers that transition. Idempotent: a
    second order on the same multi-stop route departing finds the route
    already `in_progress` and skips the transition.
    """

    def __init__(
        self,
        order_repository: OrderRepository,
        route_repository: RouteRepository,
        customer_repository: CustomerRepository,
        otp_store: OtpStore,
        otp_delivery: OtpDeliveryPort,
        unit_of_work: UnitOfWork,
        delivery_code_store: DeliveryCodeStore,
        *,
        delivery_otp_ttl_seconds: int,
    ) -> None:
        self._order_repository = order_repository
        self._route_repository = route_repository
        self._customer_repository = customer_repository
        self._otp_store = otp_store
        self._otp_delivery = otp_delivery
        self._unit_of_work = unit_of_work
        self._delivery_code_store = delivery_code_store
        self._delivery_otp_ttl_seconds = delivery_otp_ttl_seconds

    async def execute(self, command: DepartOrderCommand) -> Order:
        order = await self._order_repository.get_by_id(command.order_id)
        if order is None:
            msg = "Order not found."
            raise NotFoundError(msg, order_id=str(command.order_id))

        # Read the customer *before* committing, not after: `Database.
        # _apply_tenant_context()` sets `app.current_tenant_id` via
        # `set_config(..., is_local => true)`, which is transaction-scoped —
        # `unit_of_work.commit()` ends that transaction, so a query issued
        # afterward on this same session runs with no tenant context set,
        # and RLS's null-safe predicate then silently matches zero rows.
        # This is a genuine bug class, not just this call site — any
        # post-commit read on a `UnitOfWork`'s own session hits it.
        customer = await self._customer_repository.get_by_id(order.customer_id)

        route = None
        if order.route_stop_id is not None:
            owner = await self._route_repository.get_stop_owner(order.route_stop_id)
            if owner is not None:
                route = await self._route_repository.get_by_id(owner.route_id)

        _require_loaded_route(route, order.id)
        order.depart(changed_by=command.changed_by)
        _start_route_if_loaded(route)

        await self._order_repository.save(order)
        if route is not None:
            await self._route_repository.save(route)
        await self._unit_of_work.commit()

        # Best-effort, post-commit: a real status change already landed —
        # a delivery-OTP delivery hiccup shouldn't roll it back. Only the
        # external I/O (Redis OTP store, delivery send) happens here now.
        if customer is not None:
            key = order_delivery_otp_key(order.tenant_id, order.id)
            code = await self._otp_store.issue(key, ttl_seconds=self._delivery_otp_ttl_seconds)
            # Also shown in the customer's app, so a late or lost SMS never
            # leaves the driver waiting at the door.
            await self._delivery_code_store.remember(
                order.tenant_id, order.id, code, ttl_seconds=self._delivery_otp_ttl_seconds
            )
            # The SMS adapter has already logged the failure; the order is
            # out for delivery either way, so the driver must not see an error.
            with contextlib.suppress(ServiceUnavailableError):
                await self._otp_delivery.send(customer.phone_number, code, purpose="delivery")
        return order


@dataclass(frozen=True, slots=True)
class ResendDeliveryOtpCommand(Command):
    order_id: uuid.UUID


class ResendDeliveryOtpUseCase:
    """Issues a fresh delivery OTP for an `out_for_delivery` order and sends
    it to the customer, replacing any earlier code. The driver's way out when
    the customer lost the SMS, it never arrived, or the code expired.

    Unlike `DepartOrderUseCase`, a send failure is surfaced (503): nothing
    else happened here, so the driver needs to know the code did not go out.
    """

    def __init__(
        self,
        order_repository: OrderRepository,
        customer_repository: CustomerRepository,
        otp_store: OtpStore,
        otp_delivery: OtpDeliveryPort,
        delivery_code_store: DeliveryCodeStore,
        *,
        delivery_otp_ttl_seconds: int,
    ) -> None:
        self._order_repository = order_repository
        self._customer_repository = customer_repository
        self._otp_store = otp_store
        self._otp_delivery = otp_delivery
        self._delivery_code_store = delivery_code_store
        self._delivery_otp_ttl_seconds = delivery_otp_ttl_seconds

    async def execute(self, command: ResendDeliveryOtpCommand) -> None:
        order = await self._order_repository.get_by_id(command.order_id)
        if order is None:
            msg = "Order not found."
            raise NotFoundError(msg, order_id=str(command.order_id))
        if order.status != "out_for_delivery":
            msg = "A delivery code can only be sent while the order is out for delivery."
            raise ConflictError(msg, order_id=str(order.id), status=order.status)

        customer = await self._customer_repository.get_by_id(order.customer_id)
        if customer is None:
            msg = f"No customer visible with id {order.customer_id}."
            raise NotFoundError(msg, customer_id=str(order.customer_id))

        key = order_delivery_otp_key(order.tenant_id, order.id)
        code = await self._otp_store.issue(key, ttl_seconds=self._delivery_otp_ttl_seconds)
        await self._delivery_code_store.remember(
            order.tenant_id, order.id, code, ttl_seconds=self._delivery_otp_ttl_seconds
        )
        await self._otp_delivery.send(customer.phone_number, code, purpose="delivery")


@dataclass(frozen=True, slots=True)
class GetDeliveryCodeQuery(Query):
    order_id: uuid.UUID
    #: The signed-in customer. Only the order's own customer may read its
    #: code — anyone else gets the same 404 as for an order that does not
    #: exist (OWASP API1).
    customer_id: uuid.UUID


class GetDeliveryCodeUseCase:
    """The delivery code the customer reads out to the driver, shown in the
    customer's app while their order is out for delivery. `None` when the
    order is not out for delivery or no code is pending (expired, or the
    order was delivered with it).
    """

    def __init__(
        self, order_repository: OrderRepository, delivery_code_store: DeliveryCodeStore
    ) -> None:
        self._get_order = GetOrderUseCase(order_repository)
        self._delivery_code_store = delivery_code_store

    async def execute(self, query: GetDeliveryCodeQuery) -> str | None:
        order = await self._get_order.execute(
            GetOrderQuery(order_id=query.order_id, scoped_customer_id=query.customer_id)
        )
        if order.status != "out_for_delivery":
            return None
        return await self._delivery_code_store.recall(order.tenant_id, order.id)


@dataclass(frozen=True, slots=True)
class RescheduleOrderCommand(Command):
    order_id: uuid.UUID
    changed_by: uuid.UUID
    #: Deliver on another day instead of retrying on the same trip (DO-13).
    requested_date: datetime | None = None


class RescheduleOrderUseCase:
    """`failed_delivery -> ready_for_dispatch` (D-12). Also resets the paired
    `RouteStop` from `failed` back to `pending` (`Route.reschedule_stop()`)
    — without this, the stop stays terminal and the retry's later `POST
    .../deliver` would fail `Route.record_proof_of_delivery()`'s own
    transition guard even though the Order itself is legitimately back in
    the dispatch pipeline.
    """

    def __init__(
        self,
        repository: OrderRepository,
        route_repository: RouteRepository,
        unit_of_work: UnitOfWork,
        inventory_location_repository: InventoryLocationRepository | None = None,
    ) -> None:
        self._repository = repository
        self._route_repository = route_repository
        self._unit_of_work = unit_of_work
        self._inventory_repository = inventory_location_repository

    async def execute(self, command: RescheduleOrderCommand) -> Order:
        order = await self._repository.get_by_id(command.order_id)
        if order is None:
            msg = "Order not found."
            raise NotFoundError(msg, order_id=str(command.order_id))
        if command.requested_date is not None:
            return await self._reschedule_to_another_day(order, command)

        route = None
        if order.route_stop_id is not None:
            owner = await self._route_repository.get_stop_owner(order.route_stop_id)
            if owner is not None:
                route = await self._route_repository.get_by_id(owner.route_id)

        order.reschedule(changed_by=command.changed_by)
        if route is not None and order.route_stop_id is not None:
            route.reschedule_stop(order.route_stop_id)

        await self._repository.save(order)
        if route is not None:
            await self._route_repository.save(route)
        await self._unit_of_work.commit()
        return order

    async def _reschedule_to_another_day(
        self, order: Order, command: RescheduleOrderCommand
    ) -> Order:
        """`failed_delivery -> confirmed` with a new date: the failed stop
        stays failed on its trip, the van's reservation for this order is
        released, and the order waits to be planned onto a new trip."""
        assert command.requested_date is not None
        if self._inventory_repository is None:
            msg = "Rescheduling to another day needs the inventory repository."
            raise RuntimeError(msg)
        vehicle_location = None
        if order.route_stop_id is not None:
            owner = await self._route_repository.get_stop_owner(order.route_stop_id)
            if owner is not None:
                vehicle_location = await GetOrCreateInventoryLocationUseCase(
                    self._inventory_repository
                ).execute(
                    tenant_id=order.tenant_id,
                    location_type="vehicle",
                    location_ref_id=owner.vehicle_id,
                )
                for line in order.lines:
                    reserved = line.quantity_ordered - line.quantity_pending
                    if reserved > 0:
                        vehicle_location.release_reservation(
                            line.cylinder_type_id,
                            reserved,
                            performed_by=command.changed_by,
                            reference_order_id=order.id,
                        )
        order.reschedule_to(requested_date=command.requested_date, changed_by=command.changed_by)
        await self._repository.save(order)
        if vehicle_location is not None:
            await self._inventory_repository.save(vehicle_location)
        await self._unit_of_work.commit()
        return order


# ==========================================================================
# Deliver (atomic: Order + vehicle InventoryLocation + ProofOfDelivery)
# ==========================================================================


@dataclass(frozen=True, slots=True)
class DeliverOrderCommand(Command):
    order_id: uuid.UUID
    lines: Sequence[DeliveredLine]
    otp_code: str
    signature_blob_ref: str | None
    photo_blob_ref: str | None
    gps_lat: Decimal
    gps_lng: Decimal
    payment_method: str
    amount_collected: Decimal
    changed_by: uuid.UUID
    # Delivery Authentication Code (Phase 20 subsystem 4) — the OMC's own
    # separate 6-digit code, distinct from `otp_code`. Optional (coverage is
    # ~90%, not 100%) and never gates delivery — format-validated at the API
    # schema layer, same as `otp_code`'s own `min_length=1`.
    dac_code: str | None = None
    #: The balance not collected now stays on the customer's account.
    balance_on_account: bool = False
    #: Empties from earlier deliveries of sizes that are not on this order.
    other_empties: Sequence[CollectedEmpty] = ()


@dataclass(frozen=True, slots=True)
class DeliverOrderResult:
    order: Order
    proof_of_delivery: ProofOfDeliveryEntry


class DeliverOrderUseCase:
    """`out_for_delivery -> delivered`. Also the single point where a
    `delivery.route_stop`'s own status/proof-of-delivery gets set (Phase
    12) — the driver-facing capture happens here, once; the Dispatch
    Board's route-stop view only ever *reads* what this method wrote.
    """

    def __init__(
        self,
        order_repository: OrderRepository,
        route_repository: RouteRepository,
        inventory_location_repository: InventoryLocationRepository,
        pod_repository: ProofOfDeliveryRepository,
        otp_store: OtpStore,
        unit_of_work: UnitOfWork,
        ledger_repository: CylinderLedgerRepository,
        cylinder_type_repository: CylinderTypeRepository,
        online_payment_repository: OnlinePaymentRepository | None = None,
        customer_repository: CustomerRepository | None = None,
        credit_limit_evaluator: CreditLimitEvaluator | None = None,
    ) -> None:
        self._ledger_repository = ledger_repository
        self._cylinder_type_repository = cylinder_type_repository
        self._customer_repository = customer_repository
        self._credit_limit_evaluator = credit_limit_evaluator
        self._order_repository = order_repository
        self._route_repository = route_repository
        self._inventory_repository = inventory_location_repository
        self._pod_repository = pod_repository
        self._otp_store = otp_store
        self._unit_of_work = unit_of_work
        self._online_payment_repository = online_payment_repository

    async def execute(self, command: DeliverOrderCommand) -> DeliverOrderResult:
        order = await self._order_repository.get_by_id(command.order_id)
        if order is None:
            msg = "Order not found."
            raise NotFoundError(msg, order_id=str(command.order_id))

        # A repeat of a delivery that already went through (a lost response,
        # a second tap, a retry under a fresh idempotency key): answer with
        # what was recorded instead of failing on a delivery code that was
        # used up the first time.
        if order.status == "delivered":
            existing = await self._pod_repository.get_by_order_id(order.id)
            if existing is not None:
                return DeliverOrderResult(order=order, proof_of_delivery=existing)

        vehicle_location = None
        route = None
        if order.route_stop_id is not None:
            owner = await self._route_repository.get_stop_owner(order.route_stop_id)
            if owner is not None:
                vehicle_location = await self._inventory_repository.get_by_location_ref(
                    "vehicle", owner.vehicle_id
                )
                route = await self._route_repository.get_by_id(owner.route_id)
        _require_loaded_route(route, order.id)

        # Before the code is checked: verifying uses the code up, and a driver
        # sent back to correct the empties or collect the money must still be
        # able to use it.
        await self._require_empties_within_held(order, command)
        amount_collected = await self._require_payment_settled(order, command)

        key = order_delivery_otp_key(order.tenant_id, order.id)
        try:
            otp_ok = await self._otp_store.verify(key, command.otp_code)
        except OtpExpiredError as exc:
            msg = (
                "The delivery code has expired or was never sent. "
                "Tap 'Send a new code' to send the customer a fresh one."
            )
            raise OtpExpiredError(msg, order_id=str(order.id)) from exc
        if not otp_ok:
            msg = "Incorrect delivery OTP."
            raise OtpMismatchError(msg, order_id=str(order.id))

        self._validate_pod_fields(command)

        # All mutation happens in memory before any save. An order that
        # departed before the van-load gate existed sits on a route that
        # never left `loaded`; starting it here lets that delivery through.
        _start_route_if_loaded(route)
        if vehicle_location is not None:
            for delivered in command.lines:
                line = order.line_for(delivered.cylinder_type_id)
                reserved = line.quantity_ordered - line.quantity_pending
                shortfall = reserved - delivered.quantity_delivered
                if shortfall > 0:
                    vehicle_location.release_reservation(
                        delivered.cylinder_type_id,
                        shortfall,
                        performed_by=command.changed_by,
                        reference_order_id=order.id,
                    )
                if delivered.quantity_collected_empty > 0:
                    vehicle_location.record_collection(
                        delivered.cylinder_type_id,
                        delivered.quantity_collected_empty,
                        performed_by=command.changed_by,
                    )
            for empty in command.other_empties:
                vehicle_location.record_collection(
                    empty.cylinder_type_id,
                    empty.quantity,
                    performed_by=command.changed_by,
                )

        order.deliver(
            lines=command.lines,
            changed_by=command.changed_by,
            other_empties=command.other_empties,
        )
        if route is not None and order.route_stop_id is not None:
            route.record_proof_of_delivery(
                order.route_stop_id,
                RouteProofOfDelivery(
                    otp_verified=True,
                    signature_url=command.signature_blob_ref,
                    photo_url=command.photo_blob_ref,
                    gps_lat=float(command.gps_lat),
                    gps_lon=float(command.gps_lng),
                ),
            )

        await self._order_repository.save(order)
        if vehicle_location is not None:
            await self._inventory_repository.save(vehicle_location)
        if route is not None:
            await self._route_repository.save(route)
        pod = await self._pod_repository.create(
            pod_id=self._pod_repository.next_id(),
            tenant_id=order.tenant_id,
            order_id=order.id,
            otp_verified_at=datetime.now(UTC),
            signature_blob_ref=command.signature_blob_ref,
            photo_blob_ref=command.photo_blob_ref,
            gps_lat=command.gps_lat,
            gps_lng=command.gps_lng,
            payment_method=command.payment_method,
            amount_collected=amount_collected,
            recorded_by=command.changed_by,
            dac_code=command.dac_code,
        )
        await self._unit_of_work.commit()
        return DeliverOrderResult(order=order, proof_of_delivery=pod)

    async def _require_empties_within_held(
        self, order: Order, command: DeliverOrderCommand
    ) -> None:
        """A driver takes back at most what the customer was holding before
        this delivery, as the cylinder ledger records it. Today's cylinders are
        full, so they do not count.
        """
        on_order = {line.cylinder_type_id for line in order.lines}
        other_ids = [empty.cylinder_type_id for empty in command.other_empties]
        if on_order.intersection(other_ids) or len(other_ids) != len(set(other_ids)):
            msg = "Each cylinder size reports its empties once."
            raise ValidationError(msg, order_id=str(order.id))

        collected: dict[uuid.UUID, int] = {}
        for cylinder_type_id, quantity in [
            *((line.cylinder_type_id, line.quantity_collected_empty) for line in command.lines),
            *((empty.cylinder_type_id, empty.quantity) for empty in command.other_empties),
        ]:
            if quantity > 0:
                collected[cylinder_type_id] = collected.get(cylinder_type_id, 0) + quantity
        if not collected:
            return

        ledger = await self._ledger_repository.get_by_customer_id(
            order.tenant_id, order.customer_id
        )
        for cylinder_type_id, quantity in collected.items():
            held = max(ledger.balance_of(cylinder_type_id), 0)
            if quantity <= held:
                continue
            cylinder_type = await self._cylinder_type_repository.get(cylinder_type_id)
            size = cylinder_type.name if cylinder_type is not None else "this size of"
            msg = (
                f"This customer had {held} empty {size} cylinder(s) to give back before "
                f"this delivery, so {quantity} can't be collected."
            )
            raise EmptiesExceedHeldError(
                msg,
                order_id=str(order.id),
                cylinder_type_id=str(cylinder_type_id),
                quantity_held=str(held),
                quantity_requested=str(quantity),
            )

    async def _require_payment_settled(self, order: Order, command: DeliverOrderCommand) -> Decimal:
        """The order is only completed once the money is dealt with (ADR-069):
        the balance collected, covered by an online payment, or taken on
        credit. Runs before the code is checked and before anything is
        mutated. Returns the amount to record as collected: never more than
        the balance that was due, so money already received online is not
        counted again as cash in the driver's hand.
        """
        prepayments = (
            await self._online_payment_repository.list_for_order(order.id)
            if self._online_payment_repository is not None
            else []
        )
        settlement = compute_settlement(
            order,
            {
                d.cylinder_type_id: min(
                    d.quantity_delivered, order.line_for(d.cylinder_type_id).quantity_ordered
                )
                for d in command.lines
            },
            prepayments,
        )
        if not settlement.is_settled_by(
            method=command.payment_method,
            amount_collected=command.amount_collected,
            balance_on_account=command.balance_on_account,
        ):
            msg = (
                f"₹{settlement.balance_due} is still due for this delivery. Collect it, "
                "or record the balance as credit, before completing the delivery."
            )
            raise PaymentNotSettledError(
                msg,
                order_id=str(order.id),
                balance_due=str(settlement.balance_due),
                paid_online=str(settlement.paid_online),
            )
        if settlement.balance_due is None:
            return command.amount_collected
        if command.payment_method == "credit":
            # Nothing was handed over: the whole balance goes on account, and
            # cash expected at the handover stays exact.
            await self._require_within_credit_limit(order, settlement.balance_due)
            return Decimal("0.00")
        collected = min(command.amount_collected, settlement.balance_due)
        on_account = settlement.on_account(
            method=command.payment_method, amount_collected=collected
        )
        if on_account > SETTLEMENT_TOLERANCE:
            await self._require_within_credit_limit(order, on_account)
        return collected

    async def _require_within_credit_limit(self, order: Order, on_account: Decimal) -> None:
        """Putting a balance on account is only allowed up to the agency's
        credit limit for this kind of customer (BR-19)."""
        if self._customer_repository is None or self._credit_limit_evaluator is None:
            return
        customer = await self._customer_repository.get_by_id(order.customer_id)
        if customer is None:
            return
        await self._credit_limit_evaluator.evaluate(
            tenant_id=order.tenant_id,
            customer_id=customer.id,
            customer_type=customer.customer_type,
            order_total=on_account,
        )

    @staticmethod
    def _validate_pod_fields(command: DeliverOrderCommand) -> None:
        from lpg.application.common.errors import IncompletePodError

        # Signature and photo are optional (the OTP gates delivery), but a
        # reference that is sent must not be blank.
        refs = (command.signature_blob_ref, command.photo_blob_ref)
        if any(ref is not None and not ref.strip() for ref in refs):
            msg = "Signature/photo reference cannot be blank."
            raise IncompletePodError(msg, order_id=str(command.order_id))
        if not (Decimal("-90") <= command.gps_lat <= Decimal("90")):
            msg = f"GPS latitude out of range: {command.gps_lat}."
            raise IncompletePodError(msg, order_id=str(command.order_id))
        if not (Decimal("-180") <= command.gps_lng <= Decimal("180")):
            msg = f"GPS longitude out of range: {command.gps_lng}."
            raise IncompletePodError(msg, order_id=str(command.order_id))


# ==========================================================================
# Empties the customer can give back
# ==========================================================================


@dataclass(frozen=True, slots=True)
class HeldEmpties:
    cylinder_type_id: uuid.UUID
    cylinder_type_name: str
    quantity_held: int


class GetOrderEmptiesUseCase:
    """What a driver may take back at this order's delivery: every size the
    customer holds, and every size on the order (which may be none).
    """

    def __init__(
        self,
        order_repository: OrderRepository,
        ledger_repository: CylinderLedgerRepository,
        cylinder_type_repository: CylinderTypeRepository,
    ) -> None:
        self._order_repository = order_repository
        self._ledger_repository = ledger_repository
        self._cylinder_type_repository = cylinder_type_repository

    async def execute(self, order_id: uuid.UUID) -> list[HeldEmpties]:
        order = await self._order_repository.get_by_id(order_id)
        if order is None:
            msg = "Order not found."
            raise NotFoundError(msg, order_id=str(order_id))

        ledger = await self._ledger_repository.get_by_customer_id(
            order.tenant_id, order.customer_id
        )
        held = {key: quantity for key, quantity in ledger.balances.items() if quantity > 0}
        on_order = [line.cylinder_type_id for line in order.lines]
        names = {
            cylinder_type.id: cylinder_type.name
            for cylinder_type in await self._cylinder_type_repository.list_for_tenant(
                order.tenant_id
            )
        }
        others = sorted(set(held) - set(on_order), key=lambda key: names.get(key, ""))
        return [
            HeldEmpties(
                cylinder_type_id=key,
                cylinder_type_name=names.get(key, "Cylinder"),
                quantity_held=held.get(key, 0),
            )
            for key in [*on_order, *others]
        ]


# ==========================================================================
# Failed delivery
# ==========================================================================


@dataclass(frozen=True, slots=True)
class RecordFailedDeliveryCommand(Command):
    order_id: uuid.UUID
    reason_code: str
    resolution_action: str | None
    recorded_by: uuid.UUID
    note: str | None = None


class RecordFailedDeliveryUseCase:
    """`out_for_delivery -> failed_delivery` (D-12). Keeps the paired
    `RouteStop` in sync the same way `DeliverOrderUseCase` does for a
    successful delivery.
    """

    def __init__(
        self,
        repository: OrderRepository,
        route_repository: RouteRepository,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._repository = repository
        self._route_repository = route_repository
        self._unit_of_work = unit_of_work

    async def execute(self, command: RecordFailedDeliveryCommand) -> Order:
        order = await self._repository.get_by_id(command.order_id)
        if order is None:
            msg = "Order not found."
            raise NotFoundError(msg, order_id=str(command.order_id))

        route = None
        if order.route_stop_id is not None:
            owner = await self._route_repository.get_stop_owner(order.route_stop_id)
            if owner is not None:
                route = await self._route_repository.get_by_id(owner.route_id)
        _require_loaded_route(route, order.id)

        order.fail_delivery(
            reason_code=command.reason_code,
            resolution_action=command.resolution_action,
            recorded_by=command.recorded_by,
            note=command.note,
        )
        _start_route_if_loaded(route)
        if route is not None and order.route_stop_id is not None:
            route.record_failed_delivery(order.route_stop_id, command.reason_code)

        await self._repository.save(order)
        if route is not None:
            await self._route_repository.save(route)
        await self._unit_of_work.commit()
        return order


# ==========================================================================
# Cancellation (free path atomic when a vehicle is assigned; approval path
# is two requests — request now, approve later)
# ==========================================================================


@dataclass(frozen=True, slots=True)
class CancelOrderCommand(Command):
    order_id: uuid.UUID
    reason: str
    cancelled_by: uuid.UUID


@dataclass(frozen=True, slots=True)
class CancelOrderResult:
    order: Order
    pending_approval: bool


class CancelOrderUseCase:
    def __init__(
        self,
        order_repository: OrderRepository,
        route_repository: RouteRepository,
        inventory_location_repository: InventoryLocationRepository,
        cancellation_repository: CancellationRecordRepository,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._order_repository = order_repository
        self._route_repository = route_repository
        self._inventory_repository = inventory_location_repository
        self._cancellation_repository = cancellation_repository
        self._unit_of_work = unit_of_work
        self._get_or_create_location = GetOrCreateInventoryLocationUseCase(
            inventory_location_repository
        )

    async def execute(self, command: CancelOrderCommand) -> CancelOrderResult:
        order = await self._order_repository.get_by_id(command.order_id)
        if order is None:
            msg = "Order not found."
            raise NotFoundError(msg, order_id=str(command.order_id))

        if order.requires_cancellation_approval:
            order.request_cancellation_approval(
                reason=command.reason, requested_by=command.cancelled_by
            )
            if await self._cancellation_repository.get_pending_by_order_id(order.id) is not None:
                msg = (
                    f"{_order_label(order)} already has a cancellation request "
                    "waiting for approval."
                )
                raise ConflictError(msg, order_id=str(order.id))
            # Saved (no state change) so the unit of work tracks the order
            # and dispatches its `CancellationRequested` after commit.
            await self._order_repository.save(order)
            await self._cancellation_repository.create(
                record_id=self._cancellation_repository.next_id(),
                tenant_id=order.tenant_id,
                order_id=order.id,
                cancelled_by=command.cancelled_by,
                reason=command.reason,
            )
            await self._unit_of_work.commit()
            return CancelOrderResult(order=order, pending_approval=True)

        vehicle_location = None
        route = None
        if order.route_stop_id is not None:
            # A confirmed order's `route_stop_id` is only ever set by
            # `assign()`, which always creates/reserves against the
            # vehicle's `InventoryLocation` in the same transaction — so
            # this location is guaranteed to already exist. Resolved the
            # same lazy-create-on-first-use way regardless, matching every
            # other inventory call site instead of assuming a raw lookup
            # can't be `None`.
            owner = await self._route_repository.get_stop_owner(order.route_stop_id)
            if owner is not None:
                vehicle_location = await self._get_or_create_location.execute(
                    tenant_id=order.tenant_id,
                    location_type="vehicle",
                    location_ref_id=owner.vehicle_id,
                )
                route = await self._route_repository.get_by_id(owner.route_id)
                for line in order.lines:
                    reserved = line.quantity_ordered - line.quantity_pending
                    if reserved > 0:
                        vehicle_location.release_reservation(
                            line.cylinder_type_id,
                            reserved,
                            performed_by=command.cancelled_by,
                            reference_order_id=order.id,
                        )

        # cancel_free() itself raises INVALID_STATE_TRANSITION for any
        # status neither free-cancellable nor approval-required (draft,
        # cancelled, closed) — no separate guard needed here.
        order.cancel_free(cancelled_by=command.cancelled_by, reason=command.reason)
        if route is not None and order.route_stop_id is not None:
            route.cancel_stop(order.route_stop_id)

        await self._order_repository.save(order)
        if vehicle_location is not None:
            await self._inventory_repository.save(vehicle_location)
        if route is not None:
            await self._route_repository.save(route)
        await self._unit_of_work.commit()
        return CancelOrderResult(order=order, pending_approval=False)


def _order_label(order: Order) -> str:
    """How messages name an order: its number, never its id."""
    return f"Order {order.order_number}" if order.order_number else "This order"


async def _cancellation_fee(configuration: TenantConfigurationRepository, order: Order) -> Decimal:
    """The tenant's post-dispatch cancellation charge for this order."""
    entries = await configuration.list_for_tenant_and_key(
        order.tenant_id, _CANCELLATION_FEE_CONFIG_KEY
    )
    resolved_config = TenantConfigurationResolver.resolve(
        entries, _CANCELLATION_FEE_CONFIG_KEY, datetime.now(UTC)
    )
    config_value = resolved_config.config_value if resolved_config is not None else None
    return CancellationFeeCalculator.calculate(
        config_value=config_value, order_total=order.total_amount or Decimal("0")
    )


@dataclass(frozen=True, slots=True)
class CancellationRequestView:
    record: CancellationRecordEntry
    #: What approving a waiting request would charge (`None` once decided;
    #: the charged amount is then `record.cancellation_charge`).
    estimated_charge: Decimal | None


class GetCancellationRequestUseCase:
    """The cancellation request waiting for Manager approval on an order
    (D-19), or — with `include_decided` — the latest request whatever its
    outcome, so the apps can say it was declined (CA-07). `None` when there
    is none. The dashboard shows Approve/Reject only for a waiting request.
    """

    def __init__(
        self,
        order_repository: OrderRepository,
        cancellation_repository: CancellationRecordRepository,
        tenant_configuration_repository: TenantConfigurationRepository,
    ) -> None:
        self._get_order = GetOrderUseCase(order_repository)
        self._cancellation_repository = cancellation_repository
        self._configuration = tenant_configuration_repository

    async def execute(
        self, query: GetOrderQuery, *, include_decided: bool = False
    ) -> CancellationRequestView | None:
        order = await self._get_order.execute(query)
        record = (
            await self._cancellation_repository.get_latest_by_order_id(order.id)
            if include_decided
            else await self._cancellation_repository.get_pending_by_order_id(order.id)
        )
        if record is None:
            return None
        estimated = (
            await _cancellation_fee(self._configuration, order)
            if record.status == "pending"
            else None
        )
        return CancellationRequestView(record=record, estimated_charge=estimated)


@dataclass(frozen=True, slots=True)
class RejectOrderCancellationCommand(Command):
    order_id: uuid.UUID
    rejected_by: uuid.UUID
    reason: str


class RejectOrderCancellationUseCase:
    """A Manager declines a post-dispatch cancellation request (DO-14). The
    order carries on with its delivery; the customer may ask again."""

    def __init__(
        self,
        order_repository: OrderRepository,
        cancellation_repository: CancellationRecordRepository,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._order_repository = order_repository
        self._cancellation_repository = cancellation_repository
        self._unit_of_work = unit_of_work

    async def execute(self, command: RejectOrderCancellationCommand) -> CancellationRecordEntry:
        reason = " ".join(command.reason.split())
        if not reason:
            msg = "Give a reason for rejecting the cancellation request."
            raise ValidationError(msg, field="reason")
        order = await self._order_repository.get_by_id(command.order_id)
        if order is None:
            msg = "Order not found."
            raise NotFoundError(msg, order_id=str(command.order_id))
        pending = await self._cancellation_repository.get_pending_by_order_id(order.id)
        if pending is None:
            msg = f"{_order_label(order)} has no cancellation request waiting for approval."
            raise NotFoundError(msg, order_id=str(command.order_id))
        record = await self._cancellation_repository.reject(
            pending.id, rejected_by=command.rejected_by, reason=reason
        )
        await self._unit_of_work.commit()
        return record


@dataclass(frozen=True, slots=True)
class ApproveOrderCancellationCommand(Command):
    order_id: uuid.UUID
    approved_by: uuid.UUID


class ApproveOrderCancellationUseCase:
    def __init__(
        self,
        order_repository: OrderRepository,
        route_repository: RouteRepository,
        inventory_location_repository: InventoryLocationRepository,
        cancellation_repository: CancellationRecordRepository,
        tenant_configuration_repository: TenantConfigurationRepository,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._order_repository = order_repository
        self._route_repository = route_repository
        self._inventory_repository = inventory_location_repository
        self._cancellation_repository = cancellation_repository
        self._tenant_configuration_repository = tenant_configuration_repository
        self._unit_of_work = unit_of_work
        self._get_or_create_location = GetOrCreateInventoryLocationUseCase(
            inventory_location_repository
        )

    async def execute(self, command: ApproveOrderCancellationCommand) -> Order:
        order = await self._order_repository.get_by_id(command.order_id)
        if order is None:
            msg = "Order not found."
            raise NotFoundError(msg, order_id=str(command.order_id))
        pending = await self._cancellation_repository.get_pending_by_order_id(order.id)
        if pending is None:
            msg = f"{_order_label(order)} has no cancellation request waiting for approval."
            raise NotFoundError(msg, order_id=str(command.order_id))

        fee = await _cancellation_fee(self._tenant_configuration_repository, order)

        vehicle_location = None
        route = None
        if order.route_stop_id is not None:
            owner = await self._route_repository.get_stop_owner(order.route_stop_id)
            if owner is not None:
                vehicle_location = await self._get_or_create_location.execute(
                    tenant_id=order.tenant_id,
                    location_type="vehicle",
                    location_ref_id=owner.vehicle_id,
                )
                route = await self._route_repository.get_by_id(owner.route_id)
                for line in order.lines:
                    reserved = line.quantity_ordered - line.quantity_pending
                    if reserved > 0:
                        vehicle_location.release_reservation(
                            line.cylinder_type_id,
                            reserved,
                            performed_by=command.approved_by,
                            reference_order_id=order.id,
                        )

        order.approve_cancellation(
            approved_by=command.approved_by, cancellation_charge=fee, reason=pending.reason
        )
        if route is not None and order.route_stop_id is not None:
            route.cancel_stop(order.route_stop_id)

        await self._order_repository.save(order)
        if vehicle_location is not None:
            await self._inventory_repository.save(vehicle_location)
        if route is not None:
            await self._route_repository.save(route)
        await self._cancellation_repository.approve(
            pending.id, approved_by=command.approved_by, cancellation_charge=fee
        )
        await self._unit_of_work.commit()
        return order


# ==========================================================================
# Bulk cancel
# ==========================================================================

#: Above this many order ids, `CancelOrdersUseCase` enqueues a background
#: job instead of cancelling synchronously in the request (10-api-design-
#: guidelines.md §8).
BULK_CANCEL_SYNC_THRESHOLD = 50


@dataclass(frozen=True, slots=True)
class BulkCancelOrdersCommand(Command):
    tenant_id: uuid.UUID
    order_ids: Sequence[uuid.UUID]
    reason: str
    cancelled_by: uuid.UUID


@dataclass(frozen=True, slots=True)
class BulkCancelOrderResult:
    order_id: uuid.UUID
    succeeded: bool
    error_code: str | None = None


@dataclass(frozen=True, slots=True)
class BulkCancelOrdersResult:
    job_id: str | None
    results: Sequence[BulkCancelOrderResult] | None


class BulkCancelOrdersUseCase:
    """`cancel_use_case_factory` must mint a **fresh** `CancelOrderUseCase`
    (bound to its own, fresh `UnitOfWork`/session) on every call — never a
    single shared instance. `CancelOrderUseCase.execute()` calls `unit_of_
    work.commit()` internally, and a `UnitOfWork` is a one-transaction,
    one-commit object (see `dependencies/unit_of_work.py::get_unit_of_work_
    factory`'s docstring for the two independent ways reusing one across
    this loop breaks silently). This mirrors `infrastructure/jobs/worker.
    py::bulk_cancel_orders`'s async-job sibling, which already opens a new
    session per order for the identical reason.
    """

    def __init__(
        self,
        cancel_use_case_factory: Callable[[], AbstractAsyncContextManager[CancelOrderUseCase]],
        job_queue: JobQueuePort,
    ) -> None:
        self._cancel_use_case_factory = cancel_use_case_factory
        self._job_queue = job_queue

    async def execute(self, command: BulkCancelOrdersCommand) -> BulkCancelOrdersResult:
        if len(command.order_ids) > BULK_CANCEL_SYNC_THRESHOLD:
            job_id = await self._job_queue.enqueue(
                "bulk_cancel_orders",
                tenant_id=str(command.tenant_id),
                order_ids=[str(oid) for oid in command.order_ids],
                reason=command.reason,
                cancelled_by=str(command.cancelled_by),
            )
            return BulkCancelOrdersResult(job_id=job_id, results=None)

        results: list[BulkCancelOrderResult] = []
        for order_id in command.order_ids:
            try:
                async with self._cancel_use_case_factory() as cancel_use_case:
                    await cancel_use_case.execute(
                        CancelOrderCommand(
                            order_id=order_id,
                            reason=command.reason,
                            cancelled_by=command.cancelled_by,
                        )
                    )
            except NotFoundError:
                results.append(
                    BulkCancelOrderResult(
                        order_id, succeeded=False, error_code="RESOURCE_NOT_FOUND"
                    )
                )
            except Exception as exc:  # noqa: BLE001 - one order's failure must not abort the batch
                error_code = getattr(exc, "error_code", "UNKNOWN_ERROR")
                results.append(
                    BulkCancelOrderResult(order_id, succeeded=False, error_code=error_code)
                )
            else:
                results.append(BulkCancelOrderResult(order_id, succeeded=True))
        return BulkCancelOrdersResult(job_id=None, results=results)


# ==========================================================================
# Close
# ==========================================================================


@dataclass(frozen=True, slots=True)
class CloseOrderCommand(Command):
    order_id: uuid.UUID
    closed_by: uuid.UUID


class CloseOrderUseCase:
    def __init__(self, repository: OrderRepository, unit_of_work: UnitOfWork) -> None:
        self._repository = repository
        self._unit_of_work = unit_of_work

    async def execute(self, command: CloseOrderCommand) -> Order:
        order = await self._repository.get_by_id(command.order_id)
        if order is None:
            msg = "Order not found."
            raise NotFoundError(msg, order_id=str(command.order_id))
        order.close(closed_by=command.closed_by)
        await self._repository.save(order)
        await self._unit_of_work.commit()
        return order


# ==========================================================================
# Reads
# ==========================================================================


@dataclass(frozen=True, slots=True)
class GetOrderQuery(Query):
    order_id: uuid.UUID
    #: Non-None means the caller is scoped — the fetched order must match,
    #: or a 404 is raised (never 403, so scoped callers can't distinguish
    #: "doesn't exist" from "not yours" — OWASP API1).
    scoped_customer_id: uuid.UUID | None = None
    #: A driver's own `Order.route_stop_id` must be one of the stops on
    #: *their* active route — the router resolves this set once via
    #: `RouteRepository.get_active_route_for_driver()` before building the
    #: query (Order itself no longer stores a driver id to compare against
    #: directly, Phase 12).
    scoped_route_stop_ids: frozenset[uuid.UUID] | None = None
    scoped_branch_id: uuid.UUID | None = None


def _order_in_scope(
    order: Order,
    *,
    scoped_customer_id: uuid.UUID | None,
    scoped_route_stop_ids: frozenset[uuid.UUID] | None,
    scoped_branch_id: uuid.UUID | None,
) -> bool:
    """Shared by `GetOrderUseCase` and `ListOrderStatusHistoryUseCase` — both
    apply the identical OWASP-API1 scoping rule (404, never 403) before
    returning anything about an order a caller doesn't own/isn't assigned/
    isn't in the branch of.
    """
    if scoped_customer_id is not None and order.customer_id != scoped_customer_id:
        return False
    if scoped_route_stop_ids is not None and order.route_stop_id not in scoped_route_stop_ids:
        return False
    return not (scoped_branch_id is not None and order.branch_id != scoped_branch_id)


class GetOrderUseCase:
    def __init__(self, repository: OrderRepository) -> None:
        self._repository = repository

    async def execute(self, query: GetOrderQuery) -> Order:
        order = await self._repository.get_by_id(query.order_id)
        in_scope = order is not None and _order_in_scope(
            order,
            scoped_customer_id=query.scoped_customer_id,
            scoped_route_stop_ids=query.scoped_route_stop_ids,
            scoped_branch_id=query.scoped_branch_id,
        )
        if not in_scope:
            msg = "Order not found."
            raise NotFoundError(msg, order_id=str(query.order_id))
        return order  # type: ignore[return-value]


@dataclass(frozen=True, slots=True)
class ListOrdersQuery(Query):
    skip: int = 0
    limit: int = 50
    status: str | None = None
    branch_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    driver_id: uuid.UUID | None = None
    from_date: datetime | None = None
    to_date: datetime | None = None
    #: Order number, or the customer's name, phone or consumer number.
    search: str | None = None


@dataclass(frozen=True, slots=True)
class OrderPage:
    items: Sequence[Order]
    total: int


class ListOrdersUseCase:
    def __init__(self, repository: OrderRepository) -> None:
        self._repository = repository

    async def execute(self, query: ListOrdersQuery) -> OrderPage:
        items = await self._repository.list_orders(
            skip=query.skip,
            limit=query.limit,
            status=query.status,
            branch_id=query.branch_id,
            customer_id=query.customer_id,
            driver_id=query.driver_id,
            from_date=query.from_date,
            to_date=query.to_date,
            search=query.search,
        )
        total = await self._repository.count_orders(
            status=query.status,
            branch_id=query.branch_id,
            customer_id=query.customer_id,
            driver_id=query.driver_id,
            from_date=query.from_date,
            to_date=query.to_date,
            search=query.search,
        )
        return OrderPage(items=items, total=total)


@dataclass(frozen=True, slots=True)
class GetTodayDeliveryStatusQuery(Query):
    """Zero-argument — 'today' is always relative to `datetime.now(UTC)` at
    call time, not a caller-supplied date. Built for the AI Command Center's
    delivery-status tool (ADR-045), not as a general-purpose orders report."""


@dataclass(frozen=True, slots=True)
class DeliveryStatusSummary:
    status_counts: dict[str, int]
    #: Orders still `out_for_delivery` from *before* today — the clearest
    #: "should have finished, didn't" signal. Deliberately narrow: a fuller
    #: staleness sweep across every non-terminal status (booked/confirmed/
    #: assigned/ready_for_dispatch too) is a natural follow-up, not built
    #: here — see ADR-045.
    stale_out_for_delivery_count: int


class GetTodayDeliveryStatusUseCase:
    """Tenant-wide snapshot of today's order pipeline, composed entirely
    from `OrderRepository.count_orders` — no new domain logic, no
    migration. One query per status (`ORDER_STATUSES` has 10 members) plus
    one for the staleness count; acceptable for an occasional AI-tool call,
    not a hot path."""

    def __init__(self, repository: OrderRepository) -> None:
        self._repository = repository

    async def execute(self, query: GetTodayDeliveryStatusQuery) -> DeliveryStatusSummary:
        _ = query
        now = datetime.now(UTC)
        start_of_today = datetime(now.year, now.month, now.day, tzinfo=UTC)
        end_of_today = start_of_today + timedelta(days=1)

        status_counts: dict[str, int] = {}
        for status in sorted(ORDER_STATUSES):
            status_counts[status] = await self._repository.count_orders(
                status=status, from_date=start_of_today, to_date=end_of_today
            )

        stale_out_for_delivery_count = await self._repository.count_orders(
            status="out_for_delivery", to_date=start_of_today
        )

        return DeliveryStatusSummary(
            status_counts=status_counts,
            stale_out_for_delivery_count=stale_out_for_delivery_count,
        )


@dataclass(frozen=True, slots=True)
class ListOrderStatusHistoryQuery(Query):
    order_id: uuid.UUID
    #: Same OWASP-API1 reasoning as `GetOrderQuery` — a scoped caller who
    #: can't see the order gets a 404, never a 403.
    scoped_customer_id: uuid.UUID | None = None
    scoped_route_stop_ids: frozenset[uuid.UUID] | None = None
    scoped_branch_id: uuid.UUID | None = None


class ListOrderStatusHistoryUseCase:
    def __init__(self, repository: OrderRepository) -> None:
        self._repository = repository

    async def execute(
        self, query: ListOrderStatusHistoryQuery
    ) -> Sequence[OrderStatusHistoryEntry]:
        order = await self._repository.get_by_id(query.order_id)
        in_scope = order is not None and _order_in_scope(
            order,
            scoped_customer_id=query.scoped_customer_id,
            scoped_route_stop_ids=query.scoped_route_stop_ids,
            scoped_branch_id=query.scoped_branch_id,
        )
        if not in_scope:
            msg = "Order not found."
            raise NotFoundError(msg, order_id=str(query.order_id))
        return await self._repository.list_status_history(query.order_id)
