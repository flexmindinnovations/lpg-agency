"""`Order` aggregate root.

Sole aggregate of the order bounded context (`01-domain-model.md` §4.3).
"Booking" is the business term for an Order prior to `confirmed` — there is
no separate Booking entity/table. `OrderLine` is an in-aggregate mutable
collection (mirrors `Customer._addresses`); `OrderStatusHistory` and
`FailedDeliveryRecord` are append-only, no-in-memory-collection entities
following the exact "pending list" pattern `InventoryLocation.
_pending_transactions`/`InventoryTransactionRecord` already established.
`CancellationRecord` is deliberately **not** modeled here — see
`application/order/ports.py`'s `CancellationRecordRepository` docstring for
why it needs a repository of its own instead.

docs/data/01-domain-model.md §4.3, docs/data/08-state-machines.md §2
"""

from __future__ import annotations

import uuid  # noqa: TC003
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from lpg.domain.common.base import AggregateRoot, DomainEvent, InvariantViolation
from lpg.domain.common.gst import compute_line_tax, split_inclusive, to_cents

if TYPE_CHECKING:
    from collections.abc import Sequence

# ---------------------------------------------------------------------------
# Domain Events
#
# Canonical names/payloads match docs/data/09-domain-events.md exactly even
# where this module is a *temporary* publisher standing in for a module that
# didn't exist yet at the time it was written (Delivery — now real, Phase
# 12; Cylinder Ledger/Accounting — Phase 13/14) — so those phases can
# subscribe later without a rename. `route_stop_id` fields are populated for
# real now that `delivery.route`/`route_stop` exist.
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BookingCreated(DomainEvent):
    order_id: uuid.UUID
    tenant_id: uuid.UUID
    customer_id: uuid.UUID
    booking_source: str
    requested_date: datetime


@dataclass(frozen=True, slots=True)
class BookingConfirmed(DomainEvent):
    order_id: uuid.UUID
    tenant_id: uuid.UUID
    customer_id: uuid.UUID
    branch_id: uuid.UUID
    confirmed_by: uuid.UUID
    confirmed_at: datetime


@dataclass(frozen=True, slots=True)
class BookingCancelled(DomainEvent):
    order_id: uuid.UUID
    tenant_id: uuid.UUID
    cancelled_by: uuid.UUID
    approved_by: uuid.UUID | None
    reason: str
    cancellation_charge: Decimal | None


@dataclass(frozen=True, slots=True)
class CancellationRequested(DomainEvent):
    """A cancellation that needs a Manager's approval (D-19) is waiting.

    The order's status is unchanged until someone approves it, so nothing
    else tells the office a decision is pending — this is what puts it in
    their notification bell.
    """

    order_id: uuid.UUID
    tenant_id: uuid.UUID
    order_number: str | None
    requested_by: uuid.UUID | None
    reason: str


@dataclass(frozen=True, slots=True)
class BookingAmended(DomainEvent):
    """Staff changed a booking's quantities, address or date before it was
    put on a trip (DO-13)."""

    order_id: uuid.UUID
    tenant_id: uuid.UUID
    customer_id: uuid.UUID
    amended_by: uuid.UUID


@dataclass(frozen=True, slots=True)
class InventoryReserved(DomainEvent):
    """Published by Order Management at assignment (`confirmed -> assigned`).

    Keyed by `order_id` + `route_stop_id` (`delivery.route`/`route_stop` are
    real as of Phase 12 — this event was keyed by `vehicle_id` in Phase 11 as
    an interim substitute; now it carries the canonical `route_stop_id`).
    Idempotency is structural, not Redis-backed: `assign()` only fires from
    `confirmed`, so a duplicate call on an already-`assigned` order fails
    `INVALID_STATE_TRANSITION` before any reservation math runs.
    """

    order_id: uuid.UUID
    tenant_id: uuid.UUID
    route_stop_id: uuid.UUID


@dataclass(frozen=True, slots=True)
class DeliveryFailed(DomainEvent):
    """Canonical publisher is Delivery Management — Order Management
    publishes it directly since the two bounded contexts share this
    transition's triggering endpoint (`POST /orders/{id}/failed-delivery`).
    `route_stop_id` is `None` only when the order was never assigned a
    route stop (should not happen once `out_for_delivery`, kept nullable
    defensively).
    """

    order_id: uuid.UUID
    tenant_id: uuid.UUID
    route_stop_id: uuid.UUID | None
    reason_code: str
    recorded_by: uuid.UUID


@dataclass(frozen=True, slots=True)
class CylinderDelivered(DomainEvent):
    """Canonical publisher is Delivery Management — Order Management
    publishes it directly since the two bounded contexts share this
    transition's triggering endpoint (`POST /orders/{id}/deliver`).
    Cylinder Ledger (Phase 13) and Accounting (Phase 14) will subscribe
    once they exist; until then this event has no consumers.
    """

    order_id: uuid.UUID
    tenant_id: uuid.UUID
    customer_id: uuid.UUID
    route_stop_id: uuid.UUID | None
    delivered_at: datetime


@dataclass(frozen=True, slots=True)
class OrderClosed(DomainEvent):
    """New in this phase — `delivered -> closed` is normally automated by
    Accounting on full invoice settlement (Phase 13, not built); until then
    it's a manual action, still worth its own event for whichever consumer
    wants to know an order's lifecycle is fully done.
    """

    order_id: uuid.UUID
    tenant_id: uuid.UUID
    closed_by: uuid.UUID


@dataclass(frozen=True, slots=True)
class OrderStatusChanged(DomainEvent):
    """Fired by *every* status transition, alongside any transition-specific
    event above. The specific events (`BookingConfirmed`, `CylinderDelivered`,
    ...) carry what their business consumers need; several transitions
    (`dispatch`, `depart`, `reschedule`) have no specific event at all. This
    one exists so a consumer that only cares "the order moved" — real-time
    clients and status-change notifications — sees every move, including
    `out_for_delivery`, with the actual from/to status.
    """

    order_id: uuid.UUID
    tenant_id: uuid.UUID
    customer_id: uuid.UUID
    order_number: str | None
    from_status: str | None
    to_status: str
    changed_by: uuid.UUID


@dataclass(frozen=True, slots=True)
class OrderMovedToDay(DomainEvent):
    """A confirmed order's delivery day changed without a status change - the
    route-based dispatch cutoff passed (feature 82), or staff moved it. The
    customer is told the new day."""

    order_id: uuid.UUID
    tenant_id: uuid.UUID
    customer_id: uuid.UUID
    order_number: str | None
    from_date: datetime
    to_date: datetime
    changed_by: uuid.UUID
    #: "cutoff" when the system moved it, "staff" when a person did.
    cause: str


# ---------------------------------------------------------------------------
# Domain errors
# ---------------------------------------------------------------------------


class InvalidOrderStatusTransitionError(InvariantViolation):
    """The requested order status transition is not permitted (BR-07)."""

    error_code = "INVALID_STATE_TRANSITION"


class InsufficientVehicleStockError(InvariantViolation):
    """A delivery was attempted for more than was reserved for this line (BR-09)."""

    error_code = "INSUFFICIENT_VEHICLE_STOCK"


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

ORDER_STATUSES: frozenset[str] = frozenset(
    {
        "draft",
        "booked",
        "confirmed",
        "assigned",
        "ready_for_dispatch",
        "out_for_delivery",
        "delivered",
        "failed_delivery",
        "cancelled",
        "closed",
    }
)

BOOKING_SOURCES: frozenset[str] = frozenset(
    {"mobile_app", "staff", "phone", "walk_in", "whatsapp", "api"}
)

PAYMENT_METHODS: frozenset[str] = frozenset({"cash", "upi", "card", "online_gateway", "credit"})

# D-12's exact 5 failed-delivery reason codes / 3 resolution actions.
FAILED_DELIVERY_REASON_CODES: frozenset[str] = frozenset(
    {"customer_unavailable", "wrong_address", "payment_refused", "vehicle_issue", "safety_issue"}
)
# How each reason reads in the order's status history — the line the
# customer and the office see for a failed delivery.
FAILED_DELIVERY_REASON_LABELS: dict[str, str] = {
    "customer_unavailable": "Customer unavailable",
    "wrong_address": "Wrong address",
    "payment_refused": "Payment refused",
    "vehicle_issue": "Vehicle issue",
    "safety_issue": "Safety issue",
}
FAILED_DELIVERY_NOTE_MAX_LENGTH = 500
FAILED_DELIVERY_RESOLUTION_ACTIONS: frozenset[str] = frozenset(
    {"reschedule", "cancel", "return_stock"}
)

# D-07's 10-state machine, docs/data/08-state-machines.md §2 exactly. Every
# edge that reaches "cancelled" is present here (both free and
# approval-required paths use the same target status) — the free/approval
# split is enforced separately, by `_FREE_CANCEL_STATES`/
# `_APPROVAL_CANCEL_STATES`, since the transition graph alone can't express
# "this edge needs Manager approval first."
_TRANSITIONS: dict[str, frozenset[str]] = {
    "draft": frozenset({"booked"}),
    "booked": frozenset({"confirmed", "cancelled"}),
    "confirmed": frozenset({"assigned", "cancelled"}),
    "assigned": frozenset({"ready_for_dispatch", "cancelled"}),
    "ready_for_dispatch": frozenset({"out_for_delivery", "cancelled"}),
    "out_for_delivery": frozenset({"delivered", "failed_delivery", "cancelled"}),
    # `-> confirmed`: rescheduled to another day (DO-13) — the order leaves
    # its trip and waits to be planned onto a new one.
    "failed_delivery": frozenset({"ready_for_dispatch", "confirmed", "cancelled"}),
    "delivered": frozenset({"closed"}),
    "cancelled": frozenset(),
    "closed": frozenset(),
}

# D-19: free cancellation before dispatch; Manager approval (+ possible fee)
# required once a vehicle has actually left with the order.
_FREE_CANCEL_STATES: frozenset[str] = frozenset(
    {"booked", "confirmed", "assigned", "ready_for_dispatch"}
)
_APPROVAL_CANCEL_STATES: frozenset[str] = frozenset({"out_for_delivery", "failed_delivery"})
#: A booking can be edited until it is put on a trip (DO-13).
_AMENDABLE_STATES: frozenset[str] = frozenset({"booked", "confirmed"})


# ---------------------------------------------------------------------------
# Value objects
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DeliveryAddress:
    """A frozen snapshot of the customer address at booking time — the
    customer's own address record may change or be deleted later without
    silently altering a past order's delivery destination.
    """

    address_line: str
    latitude: float | None = None
    longitude: float | None = None


@dataclass(frozen=True, slots=True)
class DeliveredLine:
    """One line of the `deliver()` command's input — not persisted directly;
    `Order.deliver()` applies each entry to the matching `OrderLine`.
    """

    cylinder_type_id: uuid.UUID
    quantity_delivered: int
    quantity_collected_empty: int = 0


@dataclass(frozen=True, slots=True)
class CollectedEmpty:
    """Empties taken back of a size that is not on the order. Empties of an
    ordered size are recorded on its line.
    """

    cylinder_type_id: uuid.UUID
    quantity: int


@dataclass(frozen=True, slots=True)
class OrderStatusHistoryEntry:
    """One append-only `order_status_history` row produced by a transition.

    Returned via `Order.pending_status_history` rather than derived from
    domain events, matching `InventoryLocation.pending_transactions`'
    reasoning exactly: events dispatch *after* commit, but this row must be
    written in the *same* database transaction as the status change it
    records.
    """

    from_status: str | None
    to_status: str
    changed_by: uuid.UUID
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class FailedDeliveryEntry:
    """One append-only `failed_delivery_record` row, produced by `fail_delivery()`."""

    reason_code: str
    resolution_action: str | None
    recorded_by: uuid.UUID


class OrderLine:
    """A single cylinder-type line within an Order.

    Mutated in place across three transitions: `confirm()` sets
    `unit_price`; `assign()` sets `is_backordered`/`quantity_pending`;
    `deliver()` sets `quantity_delivered`/`quantity_collected_empty`. Owned
    exclusively by `Order` — never loaded or persisted independently.
    """

    def __init__(
        self,
        line_id: uuid.UUID,
        cylinder_type_id: uuid.UUID,
        quantity_ordered: int,
        unit_price: Decimal | None = None,
        quantity_delivered: int = 0,
        quantity_pending: int = 0,
        quantity_collected_empty: int = 0,
        is_backordered: bool = False,
        gst_rate_percent: Decimal | None = None,
    ) -> None:
        if quantity_ordered < 1:
            msg = f"Quantity ordered must be at least 1, got {quantity_ordered}."
            raise InvariantViolation(msg)
        if quantity_delivered + quantity_pending > quantity_ordered:
            msg = "Delivered quantity plus pending quantity cannot exceed quantity ordered."
            raise InvariantViolation(msg)

        self.id = line_id
        self.cylinder_type_id = cylinder_type_id
        self.quantity_ordered = quantity_ordered
        self.unit_price = unit_price
        self.quantity_delivered = quantity_delivered
        self.quantity_pending = quantity_pending
        self.quantity_collected_empty = quantity_collected_empty
        self.is_backordered = is_backordered
        #: The GST rate quoted with the price, snapshotted with it so a later
        #: rate change does not move an order already quoted. `None` on an
        #: order priced before GST was snapshotted.
        self.gst_rate_percent = gst_rate_percent

    def set_gst_rate(self, rate_percent: Decimal) -> None:
        if rate_percent < 0:
            msg = f"GST rate cannot be negative, got {rate_percent}."
            raise InvariantViolation(msg)
        self.gst_rate_percent = rate_percent

    def taxed_amounts(
        self, *, prices_include_gst: bool, quantity: int | None = None
    ) -> tuple[Decimal, Decimal] | None:
        """`(tax, payable)` for the quantity ordered, worked out exactly as the
        invoice works out a line (per line, half-up to the paisa), so the
        amount quoted and the amount invoiced agree. `None` until the line is
        priced. A line with no GST rate snapshot carries no tax. `quantity`
        prices a different quantity (what was actually delivered).
        """
        if self.unit_price is None:
            return None
        gross = self.unit_price * (self.quantity_ordered if quantity is None else quantity)
        if self.gst_rate_percent is None:
            return Decimal("0.00"), to_cents(gross)
        if prices_include_gst:
            _, tax = split_inclusive(gross, self.gst_rate_percent)
            return tax, to_cents(gross)
        subtotal = to_cents(gross)
        tax = compute_line_tax(subtotal, self.gst_rate_percent)
        return tax, subtotal + tax

    def set_unit_price(self, price: Decimal) -> None:
        if price <= 0:
            msg = f"Unit price must be greater than zero, got {price}."
            raise InvariantViolation(msg)
        self.unit_price = price

    def allocate(self, reserved: int, pending: int) -> None:
        """Set at `assign()` — `reserved` is fulfillable now, `pending` is
        backordered (D-08). The two must always account for the full
        quantity ordered.
        """
        if reserved < 0 or pending < 0:
            msg = "Reserved/pending quantities cannot be negative."
            raise InvariantViolation(msg)
        if reserved + pending != self.quantity_ordered:
            msg = (
                f"Reserved ({reserved}) + pending ({pending}) must equal "
                f"quantity ordered ({self.quantity_ordered})."
            )
            raise InvariantViolation(msg)
        self.quantity_pending = pending
        self.is_backordered = pending > 0

    def record_delivery(self, quantity_delivered: int, quantity_collected_empty: int) -> None:
        if quantity_delivered < 0 or quantity_collected_empty < 0:
            msg = "Delivered/collected quantities cannot be negative."
            raise InvariantViolation(msg)
        reserved = self.quantity_ordered - self.quantity_pending
        if quantity_delivered > reserved:
            msg = (
                f"Cannot deliver {quantity_delivered} for cylinder type "
                f"{self.cylinder_type_id} — only {reserved} was reserved."
            )
            raise InsufficientVehicleStockError(
                msg,
                cylinder_type_id=str(self.cylinder_type_id),
                requested=quantity_delivered,
                available=reserved,
            )
        self.quantity_delivered = quantity_delivered
        self.quantity_collected_empty = quantity_collected_empty


# ---------------------------------------------------------------------------
# Aggregate root
# ---------------------------------------------------------------------------


class Order(AggregateRoot):
    """A customer's cylinder booking, tracked through the D-07 10-state
    lifecycle.

    Business invariants:
    - Status only moves along `_TRANSITIONS` edges — every other request is
      rejected with `InvalidOrderStatusTransitionError` (BR-07).
    - Cancellation from `_APPROVAL_CANCEL_STATES` (post-dispatch) must go
      through `request_cancellation_approval()`/`approve_cancellation()`,
      never `cancel_free()` (D-19).
    - `deliver()` never lets a line's delivered quantity exceed what was
      actually reserved for it at assignment (BR-09).
    """

    __slots__ = (
        "_address_id",
        "_booking_source",
        "_branch_id",
        "_customer_id",
        "_delivery_address",
        "_lines",
        "_metadata",
        "_order_number",
        "_other_empties",
        "_payment_method_preference",
        "_pending_failed_delivery_entries",
        "_pending_status_history",
        "_prices_include_gst",
        "_requested_date",
        "_route_stop_id",
        "_status",
        "_tenant_id",
        "_total_amount",
    )

    def __init__(
        self,
        *,
        order_id: uuid.UUID,
        tenant_id: uuid.UUID,
        branch_id: uuid.UUID,
        customer_id: uuid.UUID,
        address_id: uuid.UUID,
        delivery_address: DeliveryAddress,
        booking_source: str,
        requested_date: datetime,
        lines: Sequence[OrderLine],
        order_number: str | None = None,
        payment_method_preference: str | None = None,
        metadata: dict[str, Any] | None = None,
        status: str = "draft",
        route_stop_id: uuid.UUID | None = None,
        total_amount: Decimal | None = None,
        prices_include_gst: bool | None = None,
        other_empties: Sequence[CollectedEmpty] = (),
        version: int = 1,
    ) -> None:
        super().__init__(order_id, version=version)

        self._validate_booking_source(booking_source)
        if status not in ORDER_STATUSES:
            msg = f"Invalid order status: {status}"
            raise InvariantViolation(msg, order_id=str(order_id))
        _valid_payment_method = (
            payment_method_preference is None or payment_method_preference in PAYMENT_METHODS
        )
        if not _valid_payment_method:
            msg = f"Invalid payment method: {payment_method_preference}"
            raise InvariantViolation(msg, order_id=str(order_id))
        if not lines:
            msg = "An order must have at least one line."
            raise InvariantViolation(msg, order_id=str(order_id))
        cylinder_type_ids = [line.cylinder_type_id for line in lines]
        if len(cylinder_type_ids) != len(set(cylinder_type_ids)):
            # `assign()`/`VehicleCapacityChecker.allocate()` key reservations
            # by cylinder_type_id — a second line for the same type would
            # silently collide with the first rather than getting its own
            # share. A real duplicate need should increase the one line's
            # quantity instead.
            msg = "An order cannot have two lines for the same cylinder type."
            raise InvariantViolation(msg, order_id=str(order_id))

        self._tenant_id = tenant_id
        self._branch_id = branch_id
        self._customer_id = customer_id
        self._address_id = address_id
        self._order_number = order_number
        self._delivery_address = delivery_address
        self._booking_source = booking_source
        self._payment_method_preference = payment_method_preference
        self._requested_date = requested_date
        self._metadata = dict(metadata or {})
        self._status = status
        self._route_stop_id = route_stop_id
        self._total_amount = total_amount
        self._prices_include_gst = prices_include_gst
        self._lines = list(lines)
        self._other_empties = tuple(other_empties)
        self._pending_status_history: list[OrderStatusHistoryEntry] = []
        self._pending_failed_delivery_entries: list[FailedDeliveryEntry] = []

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def tenant_id(self) -> uuid.UUID:
        return self._tenant_id

    @property
    def branch_id(self) -> uuid.UUID:
        return self._branch_id

    @property
    def customer_id(self) -> uuid.UUID:
        return self._customer_id

    @property
    def address_id(self) -> uuid.UUID:
        return self._address_id

    @property
    def order_number(self) -> str | None:
        return self._order_number

    @property
    def delivery_address(self) -> DeliveryAddress:
        return self._delivery_address

    @property
    def status(self) -> str:
        return self._status

    @property
    def booking_source(self) -> str:
        return self._booking_source

    @property
    def payment_method_preference(self) -> str | None:
        return self._payment_method_preference

    @property
    def requested_date(self) -> datetime:
        return self._requested_date

    @property
    def metadata(self) -> dict[str, Any]:
        return dict(self._metadata)

    @property
    def route_stop_id(self) -> uuid.UUID | None:
        return self._route_stop_id

    @property
    def total_amount(self) -> Decimal | None:
        return self._total_amount

    @property
    def prices_include_gst(self) -> bool | None:
        """Whether the unit prices on this order already included GST when it
        was priced; `None` for an order priced before this was recorded."""
        return self._prices_include_gst

    def _taxed_lines(self) -> list[tuple[Decimal, Decimal]] | None:
        if self._total_amount is None or self._prices_include_gst is None:
            return None
        amounts = [
            line.taxed_amounts(prices_include_gst=self._prices_include_gst) for line in self._lines
        ]
        if any(a is None for a in amounts):
            return None
        return [a for a in amounts if a is not None]

    @property
    def tax_amount(self) -> Decimal | None:
        """GST on the order as quoted; `None` if it was priced before GST was
        snapshotted (the invoice still taxes it when it is issued)."""
        taxed = self._taxed_lines()
        return None if taxed is None else sum((t for t, _ in taxed), Decimal("0.00"))

    @property
    def payable_amount(self) -> Decimal | None:
        """What the customer pays for the quantities ordered: the price plus
        GST (or the price itself when prices include GST). For an order priced
        before GST was snapshotted it is the total as it always was."""
        if self._total_amount is None:
            return None
        taxed = self._taxed_lines()
        if taxed is None:
            return self._total_amount
        return sum((p for _, p in taxed), Decimal("0.00"))

    def payable_for_quantities(self, quantities: dict[uuid.UUID, int]) -> Decimal | None:
        """What the customer pays for `quantities` (cylinder type -> units
        delivered), worked out line by line exactly as the invoice does. A
        type missing from `quantities` counts as nothing delivered. `None`
        when the order was never priced (the caller then has no amount to
        hold the driver to). An order priced before GST was recorded carries
        no tax, as `payable_amount` has always treated it.
        """
        if self._total_amount is None:
            return None
        total = Decimal("0.00")
        for line in self._lines:
            amounts = line.taxed_amounts(
                prices_include_gst=bool(self._prices_include_gst),
                quantity=quantities.get(line.cylinder_type_id, 0),
            )
            if amounts is None:
                return None
            total += amounts[1]
        return total

    @property
    def lines(self) -> list[OrderLine]:
        return list(self._lines)

    @property
    def pending_status_history(self) -> tuple[OrderStatusHistoryEntry, ...]:
        """Rows produced since the last `clear_pending_status_history()`."""
        return tuple(self._pending_status_history)

    @property
    def pending_failed_delivery_entries(self) -> tuple[FailedDeliveryEntry, ...]:
        """Rows produced since the last `clear_pending_failed_delivery_entries()`."""
        return tuple(self._pending_failed_delivery_entries)

    def clear_pending_status_history(self) -> None:
        """Called by the repository once history rows have been persisted."""
        self._pending_status_history.clear()

    def clear_pending_failed_delivery_entries(self) -> None:
        """Called by the repository once failed-delivery rows have been persisted."""
        self._pending_failed_delivery_entries.clear()

    @property
    def can_cancel_free(self) -> bool:
        """Whether `cancel_free()` would succeed from the current status —
        lets a use case pick the free-vs-approval cancellation path without
        reaching into `_TRANSITIONS`/`_FREE_CANCEL_STATES` directly.
        """
        return self._status in _FREE_CANCEL_STATES

    @property
    def requires_cancellation_approval(self) -> bool:
        """Whether cancelling now must go through `request_cancellation_approval()`/
        `approve_cancellation()` instead of `cancel_free()` (D-19).
        """
        return self._status in _APPROVAL_CANCEL_STATES

    @property
    def other_empties(self) -> tuple[CollectedEmpty, ...]:
        return self._other_empties

    def line_for(self, cylinder_type_id: uuid.UUID) -> OrderLine:
        for line in self._lines:
            if line.cylinder_type_id == cylinder_type_id:
                return line
        label = f"Order {self._order_number}" if self._order_number else "This order"
        msg = f"{label} has no line for this cylinder type."
        raise InvariantViolation(msg, order_id=str(self.id), cylinder_type_id=str(cylinder_type_id))

    # ------------------------------------------------------------------
    # Commands
    # ------------------------------------------------------------------

    def submit(self, *, changed_by: uuid.UUID) -> None:
        """`draft -> booked`."""
        self._transition("booked", changed_by=changed_by)
        self.record_event(
            BookingCreated(
                order_id=self.id,
                tenant_id=self._tenant_id,
                customer_id=self._customer_id,
                booking_source=self._booking_source,
                requested_date=self._requested_date,
            )
        )

    def confirm(
        self,
        *,
        unit_prices: dict[uuid.UUID, Decimal],
        changed_by: uuid.UUID,
        gst_rates: dict[uuid.UUID, Decimal] | None = None,
        prices_include_gst: bool | None = None,
    ) -> None:
        """`booked -> confirmed`. Snapshots each line's price — never
        re-resolved retroactively — and computes `total_amount`. BR-04
        (cylinder cap) / BR-19 (credit limit) are checked by the use case
        before this is called; they depend on modules that don't exist yet
        (see `application/order/ports.py`'s `CylinderCapPolicy`/
        `CreditLimitEvaluator`).
        """
        self._ensure_transition_allowed("confirmed")

        total = Decimal("0")
        for line in self._lines:
            price = unit_prices.get(line.cylinder_type_id)
            if price is None:
                msg = f"No price configured for cylinder type {line.cylinder_type_id}."
                raise InvariantViolation(
                    msg, order_id=str(self.id), cylinder_type_id=str(line.cylinder_type_id)
                )
            line.set_unit_price(price)
            rate = (gst_rates or {}).get(line.cylinder_type_id)
            if rate is not None:
                line.set_gst_rate(rate)
            total += price * line.quantity_ordered
        self._total_amount = total
        self._prices_include_gst = prices_include_gst if gst_rates else None

        self._apply_transition("confirmed", changed_by=changed_by)
        self.record_event(
            BookingConfirmed(
                order_id=self.id,
                tenant_id=self._tenant_id,
                customer_id=self._customer_id,
                branch_id=self._branch_id,
                confirmed_by=changed_by,
                confirmed_at=datetime.now(UTC),
            )
        )

    def assign(
        self,
        *,
        route_stop_id: uuid.UUID,
        reservations: dict[uuid.UUID, int],
        backorders: dict[uuid.UUID, int],
        changed_by: uuid.UUID,
    ) -> None:
        """`confirmed -> assigned`. `reservations`/`backorders` come from
        `VehicleCapacityChecker.allocate()` — the use case is responsible
        for actually debiting the vehicle's `InventoryLocation` in the same
        atomic operation (this method only updates the Order's own state).
        `route_stop_id` identifies the `delivery.route_stop` the use case
        created/attached for this order — Order stores the FK, RouteStop
        (owned by the `Route` aggregate) is the source of truth for which
        driver/vehicle/route this order rides on.
        """
        self._ensure_transition_allowed("assigned")

        for line in self._lines:
            reserved = reservations.get(line.cylinder_type_id, 0)
            pending = backorders.get(line.cylinder_type_id, 0)
            line.allocate(reserved, pending)

        self._route_stop_id = route_stop_id
        self._apply_transition("assigned", changed_by=changed_by)
        self.record_event(
            InventoryReserved(
                order_id=self.id, tenant_id=self._tenant_id, route_stop_id=route_stop_id
            )
        )

    def reserve_backorder(self, reservations: dict[uuid.UUID, int]) -> None:
        """Moves backordered quantity to reserved once the van has the stock
        — an order put on a route before its van was loaded reserved nothing
        (D-08). Only before the driver departs; the use case debits the
        vehicle's `InventoryLocation` for the same quantities.
        """
        if self._status not in ("assigned", "ready_for_dispatch"):
            msg = f"Backorders can only be reserved before departure, not at {self._status}."
            raise InvariantViolation(msg)
        for line in self._lines:
            extra = reservations.get(line.cylinder_type_id, 0)
            if extra == 0:
                continue
            reserved = line.quantity_ordered - line.quantity_pending
            line.allocate(reserved + extra, line.quantity_pending - extra)

    def dispatch(self, *, changed_by: uuid.UUID) -> None:
        """`assigned -> ready_for_dispatch` ("vehicle loaded")."""
        self._transition("ready_for_dispatch", changed_by=changed_by)

    def depart(self, *, changed_by: uuid.UUID) -> None:
        """`ready_for_dispatch -> out_for_delivery` ("driver departs")."""
        self._transition("out_for_delivery", changed_by=changed_by)

    def deliver(
        self,
        *,
        lines: Sequence[DeliveredLine],
        changed_by: uuid.UUID,
        other_empties: Sequence[CollectedEmpty] = (),
    ) -> None:
        """`out_for_delivery -> delivered`. POD completeness (OTP,
        signature, photo, GPS) is validated by the use case, not here — see
        `domain/order/order.py`'s module docstring / the plan's layering
        note on why that split exists (`problem_details` maps every
        `DomainError` to 409, but BR-08 documents a 400 for incomplete POD).
        """
        self._ensure_transition_allowed("delivered")
        self._validate_other_empties(other_empties)

        for delivered in lines:
            line = self.line_for(delivered.cylinder_type_id)
            line.record_delivery(delivered.quantity_delivered, delivered.quantity_collected_empty)
        self._other_empties = tuple(other_empties)

        self._apply_transition("delivered", changed_by=changed_by)
        self.record_event(
            CylinderDelivered(
                order_id=self.id,
                tenant_id=self._tenant_id,
                customer_id=self._customer_id,
                route_stop_id=self._route_stop_id,
                delivered_at=datetime.now(UTC),
            )
        )

    def _validate_other_empties(self, other_empties: Sequence[CollectedEmpty]) -> None:
        on_order = {line.cylinder_type_id for line in self._lines}
        listed: set[uuid.UUID] = set()
        for empty in other_empties:
            if empty.quantity <= 0:
                msg = "The number of empties collected must be more than zero."
                raise InvariantViolation(msg, order_id=str(self.id))
            if empty.cylinder_type_id in on_order or empty.cylinder_type_id in listed:
                msg = "Each cylinder size reports its empties once."
                raise InvariantViolation(
                    msg, order_id=str(self.id), cylinder_type_id=str(empty.cylinder_type_id)
                )
            listed.add(empty.cylinder_type_id)

    def fail_delivery(
        self,
        *,
        reason_code: str,
        resolution_action: str | None,
        recorded_by: uuid.UUID,
        note: str | None = None,
    ) -> None:
        """`out_for_delivery -> failed_delivery` (D-12). The status-history
        entry reads as the reason, plus the driver's optional `note` (what
        the reason codes can't say: "gate locked, neighbour says back at 6",
        "customer asked for Thursday").
        """
        self._ensure_transition_allowed("failed_delivery")
        self._validate_failed_delivery_reason_code(reason_code)
        if resolution_action is not None:
            self._validate_resolution_action(resolution_action)
        note = (note or "").strip() or None
        if note is not None and len(note) > FAILED_DELIVERY_NOTE_MAX_LENGTH:
            msg = f"The note must be at most {FAILED_DELIVERY_NOTE_MAX_LENGTH} characters."
            raise InvariantViolation(msg)
        label = FAILED_DELIVERY_REASON_LABELS[reason_code]
        history_reason = f"{label} — {note}" if note else label

        self._pending_failed_delivery_entries.append(
            FailedDeliveryEntry(
                reason_code=reason_code,
                resolution_action=resolution_action,
                recorded_by=recorded_by,
            )
        )
        self._apply_transition("failed_delivery", changed_by=recorded_by, reason=history_reason)
        self.record_event(
            DeliveryFailed(
                order_id=self.id,
                tenant_id=self._tenant_id,
                route_stop_id=self._route_stop_id,
                reason_code=reason_code,
                recorded_by=recorded_by,
            )
        )

    def move_to_day(self, *, requested_date: datetime, changed_by: uuid.UUID, cause: str) -> None:
        """A `confirmed` order, not yet on a trip, is to be delivered on another
        day (route cutoff passed, or staff chose). The status stays
        `confirmed`; the order waits to be mapped to a route for the new day."""
        if self._status != "confirmed":
            msg = f"Only a confirmed order can move to another day, not '{self._status}'."
            raise InvariantViolation(msg, order_id=str(self.id))
        if cause not in ("cutoff", "staff"):
            msg = f"Unknown reason '{cause}' for moving an order to another day."
            raise InvariantViolation(msg, order_id=str(self.id))
        self._ensure_not_in_the_past(requested_date)
        previous = self._requested_date
        if requested_date.date() == previous.date():
            return
        self._requested_date = requested_date
        self._pending_status_history.append(
            OrderStatusHistoryEntry(
                from_status="confirmed",
                to_status="confirmed",
                changed_by=changed_by,
                reason=f"Moved to {requested_date.date().isoformat()} ({cause})",
            )
        )
        self.record_event(
            OrderMovedToDay(
                order_id=self.id,
                tenant_id=self._tenant_id,
                customer_id=self._customer_id,
                order_number=self._order_number,
                from_date=previous,
                to_date=requested_date,
                changed_by=changed_by,
                cause=cause,
            )
        )

    def reschedule(self, *, changed_by: uuid.UUID) -> None:
        """`failed_delivery -> ready_for_dispatch`: retry on the same trip."""
        self._transition("ready_for_dispatch", changed_by=changed_by)

    def reschedule_to(self, *, requested_date: datetime, changed_by: uuid.UUID) -> None:
        """`failed_delivery -> confirmed`: deliver on another day (DO-13).
        The order leaves its trip — the use case releases the van's
        reservation for it — and waits to be planned onto a new trip.
        """
        self._ensure_transition_allowed("confirmed")
        self._ensure_not_in_the_past(requested_date)
        for line in self._lines:
            line.quantity_pending = 0
            line.is_backordered = False
        self._route_stop_id = None
        self._requested_date = requested_date
        self._apply_transition(
            "confirmed",
            changed_by=changed_by,
            reason=f"Rescheduled to {requested_date.date().isoformat()}",
        )

    @property
    def can_amend(self) -> bool:
        return self._status in _AMENDABLE_STATES

    def amend(
        self,
        *,
        lines: Sequence[OrderLine],
        requested_date: datetime,
        address_id: uuid.UUID,
        delivery_address: DeliveryAddress,
        payment_method_preference: str | None,
        changed_by: uuid.UUID,
        unit_prices: dict[uuid.UUID, Decimal] | None = None,
        gst_rates: dict[uuid.UUID, Decimal] | None = None,
        prices_include_gst: bool | None = None,
    ) -> None:
        """Change a booking before it is put on a trip (DO-13). A confirmed
        order is re-priced with `unit_prices` (the prices in effect now),
        exactly as `confirm()` prices it.
        """
        if not self.can_amend:
            msg = (
                "This order can no longer be edited: it is already on a trip. "
                "Cancel it and book again instead."
            )
            raise InvalidOrderStatusTransitionError(
                msg, order_id=str(self.id), from_status=self._status, to_status=self._status
            )
        if not lines:
            msg = "An order must have at least one line."
            raise InvariantViolation(msg, order_id=str(self.id))
        cylinder_type_ids = [line.cylinder_type_id for line in lines]
        if len(cylinder_type_ids) != len(set(cylinder_type_ids)):
            msg = "An order cannot have two lines for the same cylinder type."
            raise InvariantViolation(msg, order_id=str(self.id))
        if (
            payment_method_preference is not None
            and payment_method_preference not in PAYMENT_METHODS
        ):
            msg = f"Invalid payment method: {payment_method_preference}"
            raise InvariantViolation(msg, order_id=str(self.id))
        if requested_date != self._requested_date:
            self._ensure_not_in_the_past(requested_date)

        total: Decimal | None = None
        if self._status == "confirmed":
            total = Decimal("0")
            for line in lines:
                price = (unit_prices or {}).get(line.cylinder_type_id)
                if price is None:
                    msg = f"No price configured for cylinder type {line.cylinder_type_id}."
                    raise InvariantViolation(
                        msg, order_id=str(self.id), cylinder_type_id=str(line.cylinder_type_id)
                    )
                line.set_unit_price(price)
                rate = (gst_rates or {}).get(line.cylinder_type_id)
                if rate is not None:
                    line.set_gst_rate(rate)
                total += price * line.quantity_ordered
            self._prices_include_gst = prices_include_gst if gst_rates else None

        self._lines = list(lines)
        self._total_amount = total
        self._requested_date = requested_date
        self._address_id = address_id
        self._delivery_address = delivery_address
        self._payment_method_preference = payment_method_preference
        self.record_event(
            BookingAmended(
                order_id=self.id,
                tenant_id=self._tenant_id,
                customer_id=self._customer_id,
                amended_by=changed_by,
            )
        )

    def _ensure_not_in_the_past(self, requested_date: datetime) -> None:
        if requested_date.date() < datetime.now(UTC).date():
            msg = "The delivery date cannot be in the past."
            raise InvariantViolation(msg, order_id=str(self.id))

    def cancel_free(self, *, cancelled_by: uuid.UUID, reason: str) -> None:
        """Free cancellation — only from `_FREE_CANCEL_STATES` (D-19)."""
        if self._status not in _FREE_CANCEL_STATES:
            msg = f"Order cannot be freely cancelled from status '{self._status}'."
            raise InvalidOrderStatusTransitionError(
                msg, order_id=str(self.id), from_status=self._status, to_status="cancelled"
            )
        self._transition("cancelled", changed_by=cancelled_by, reason=reason)
        self.record_event(
            BookingCancelled(
                order_id=self.id,
                tenant_id=self._tenant_id,
                cancelled_by=cancelled_by,
                approved_by=None,
                reason=reason,
                cancellation_charge=None,
            )
        )

    def request_cancellation_approval(
        self, *, reason: str, requested_by: uuid.UUID | None = None
    ) -> None:
        """Guard — only from `_APPROVAL_CANCEL_STATES` (D-19). Status is
        unchanged; the use case creates the pending `CancellationRecord`.
        Records `CancellationRequested` so the approvers hear about it.
        """
        if self._status not in _APPROVAL_CANCEL_STATES:
            msg = (
                f"Order cancellation from status '{self._status}' does not "
                "require Manager approval — use cancel_free() instead."
            )
            raise InvariantViolation(msg, order_id=str(self.id), status=self._status)
        if not reason.strip():
            msg = "Cancellation reason cannot be empty."
            raise InvariantViolation(msg, order_id=str(self.id))
        self.record_event(
            CancellationRequested(
                order_id=self.id,
                tenant_id=self._tenant_id,
                order_number=self._order_number,
                requested_by=requested_by,
                reason=reason.strip(),
            )
        )

    def approve_cancellation(
        self, *, approved_by: uuid.UUID, cancellation_charge: Decimal, reason: str
    ) -> None:
        """Resolves a pending approval-required cancellation (D-19)."""
        if self._status not in _APPROVAL_CANCEL_STATES:
            msg = f"Order cannot be cancelled-with-approval from status '{self._status}'."
            raise InvalidOrderStatusTransitionError(
                msg, order_id=str(self.id), from_status=self._status, to_status="cancelled"
            )
        if cancellation_charge < 0:
            msg = f"Cancellation charge cannot be negative, got {cancellation_charge}."
            raise InvariantViolation(msg, order_id=str(self.id))

        self._transition("cancelled", changed_by=approved_by, reason=reason)
        self.record_event(
            BookingCancelled(
                order_id=self.id,
                tenant_id=self._tenant_id,
                cancelled_by=approved_by,
                approved_by=approved_by,
                reason=reason,
                cancellation_charge=cancellation_charge,
            )
        )

    def close(self, *, closed_by: uuid.UUID) -> None:
        """`delivered -> closed` — manual interim action pending Phase 13's
        automatic invoice-settlement trigger.
        """
        self._transition("closed", changed_by=closed_by)
        self.record_event(
            OrderClosed(order_id=self.id, tenant_id=self._tenant_id, closed_by=closed_by)
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _transition(
        self, to_status: str, *, changed_by: uuid.UUID, reason: str | None = None
    ) -> None:
        """Validates *and* performs — for the transition methods that don't
        mutate any other aggregate state first (`submit`/`dispatch`/
        `depart`/`reschedule`/`cancel_free`/`approve_cancellation`/`close`).
        Methods that also mutate line data (`confirm`/`assign`/
        `fail_delivery`/`deliver`) call `_ensure_transition_allowed()` up
        front instead, so an illegal transition is rejected with
        `INVALID_STATE_TRANSITION` before any line is touched, then
        `_apply_transition()` once their own mutation has succeeded.
        """
        self._ensure_transition_allowed(to_status)
        self._apply_transition(to_status, changed_by=changed_by, reason=reason)

    def _ensure_transition_allowed(self, to_status: str) -> None:
        allowed = _TRANSITIONS.get(self._status, frozenset())
        if to_status not in allowed:
            msg = f"Cannot transition order from '{self._status}' to '{to_status}'."
            raise InvalidOrderStatusTransitionError(
                msg, order_id=str(self.id), from_status=self._status, to_status=to_status
            )

    def _apply_transition(
        self, to_status: str, *, changed_by: uuid.UUID, reason: str | None = None
    ) -> None:
        from_status = self._status
        self._status = to_status
        self._pending_status_history.append(
            OrderStatusHistoryEntry(
                from_status=from_status, to_status=to_status, changed_by=changed_by, reason=reason
            )
        )
        self.record_event(
            OrderStatusChanged(
                order_id=self.id,
                tenant_id=self._tenant_id,
                customer_id=self._customer_id,
                order_number=self._order_number,
                from_status=from_status,
                to_status=to_status,
                changed_by=changed_by,
            )
        )

    @staticmethod
    def _validate_booking_source(value: str) -> None:
        if value not in BOOKING_SOURCES:
            msg = (
                f"Invalid booking source '{value}'. "
                f"Must be one of: {', '.join(sorted(BOOKING_SOURCES))}."
            )
            raise InvariantViolation(msg)

    @staticmethod
    def _validate_failed_delivery_reason_code(value: str) -> None:
        if value not in FAILED_DELIVERY_REASON_CODES:
            msg = (
                f"Invalid failed-delivery reason code '{value}'. "
                f"Must be one of: {', '.join(sorted(FAILED_DELIVERY_REASON_CODES))}."
            )
            raise InvariantViolation(msg)

    @staticmethod
    def _validate_resolution_action(value: str) -> None:
        if value not in FAILED_DELIVERY_RESOLUTION_ACTIONS:
            msg = (
                f"Invalid failed-delivery resolution action '{value}'. "
                f"Must be one of: {', '.join(sorted(FAILED_DELIVERY_RESOLUTION_ACTIONS))}."
            )
            raise InvariantViolation(msg)
