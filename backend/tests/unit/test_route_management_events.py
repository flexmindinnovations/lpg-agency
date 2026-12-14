"""Route-based dispatch (feature 82): an order moving to another day, the jobs
that the route and order events start, the customer's notification, and the
cutoff-time helpers. The use cases themselves are covered end to end by
`tests/integration/test_route_management_flow.py`."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Any, cast

import pytest

from lpg.application.delivery.route_management import (
    business_day,
    day_start,
    parse_cutoff_time,
)
from lpg.domain.common.base import InvariantViolation
from lpg.domain.delivery.route import RoutePlanned
from lpg.domain.order.order import DeliveryAddress, Order, OrderLine, OrderMovedToDay
from lpg.domain.tenant.tenant_configuration import RECOGNIZED_CONFIG_KEYS
from lpg.infrastructure.events.auto_assignment_handlers import register_auto_assignment_handlers
from lpg.infrastructure.events.dispatcher import DomainEventDispatcher
from lpg.infrastructure.events.notification_handlers import register_notification_handlers

if TYPE_CHECKING:
    from lpg.infrastructure.jobs.pool import JobQueue


def _confirmed_order() -> Order:
    order = Order(
        order_id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        branch_id=uuid.uuid4(),
        customer_id=uuid.uuid4(),
        address_id=uuid.uuid4(),
        delivery_address=DeliveryAddress(address_line="1 Test Street, Pune, 411001"),
        booking_source="staff",
        requested_date=datetime.now(UTC),
        lines=[
            OrderLine(
                line_id=uuid.uuid4(),
                cylinder_type_id=uuid.uuid4(),
                quantity_ordered=2,
                unit_price=Decimal("0"),
            )
        ],
    )
    order.submit(changed_by=uuid.uuid4())
    order.confirm(
        unit_prices={line.cylinder_type_id: Decimal("900") for line in order.lines},
        changed_by=uuid.uuid4(),
    )
    order.clear_events()
    return order


class TestOrderMovedToDay:
    def test_a_confirmed_order_moves_to_the_next_day_and_says_so(self) -> None:
        order = _confirmed_order()
        tomorrow = order.requested_date + timedelta(days=1)

        order.move_to_day(requested_date=tomorrow, changed_by=uuid.uuid4(), cause="cutoff")

        assert order.requested_date == tomorrow
        assert order.status == "confirmed"
        (event,) = order.events
        assert isinstance(event, OrderMovedToDay)
        assert event.to_date == tomorrow
        assert event.cause == "cutoff"

    def test_the_move_is_written_to_the_status_history(self) -> None:
        order = _confirmed_order()
        tomorrow = order.requested_date + timedelta(days=1)

        order.move_to_day(requested_date=tomorrow, changed_by=uuid.uuid4(), cause="staff")

        last = order.pending_status_history[-1]
        assert (last.from_status, last.to_status) == ("confirmed", "confirmed")
        assert tomorrow.date().isoformat() in (last.reason or "")

    def test_the_same_day_changes_nothing(self) -> None:
        order = _confirmed_order()

        order.move_to_day(
            requested_date=order.requested_date, changed_by=uuid.uuid4(), cause="cutoff"
        )

        assert order.events == ()

    def test_only_a_confirmed_order_can_move(self) -> None:
        order = _confirmed_order()
        order.assign(
            route_stop_id=uuid.uuid4(),
            reservations={order.lines[0].cylinder_type_id: 2},
            backorders={order.lines[0].cylinder_type_id: 0},
            changed_by=uuid.uuid4(),
        )

        with pytest.raises(InvariantViolation):
            order.move_to_day(
                requested_date=order.requested_date + timedelta(days=1),
                changed_by=uuid.uuid4(),
                cause="staff",
            )

    def test_an_unknown_reason_is_refused(self) -> None:
        order = _confirmed_order()

        with pytest.raises(InvariantViolation):
            order.move_to_day(
                requested_date=order.requested_date + timedelta(days=1),
                changed_by=uuid.uuid4(),
                cause="because",
            )

    def test_a_day_in_the_past_is_refused(self) -> None:
        order = _confirmed_order()

        with pytest.raises(InvariantViolation):
            order.move_to_day(
                requested_date=order.requested_date - timedelta(days=3),
                changed_by=uuid.uuid4(),
                cause="staff",
            )


class _Queue:
    def __init__(self) -> None:
        self.enqueued: list[tuple[str, dict[str, Any]]] = []

    async def enqueue(self, function_name: str, *args: Any, **kwargs: Any) -> None:
        self.enqueued.append((function_name, {**(args[0] if args else {}), **kwargs}))

    async def notify(self, payload: dict[str, Any]) -> None:
        self.enqueued.append(("send_notification", payload))


def _moved_event() -> OrderMovedToDay:
    now = datetime.now(UTC)
    return OrderMovedToDay(
        order_id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        customer_id=uuid.uuid4(),
        order_number="ORD000031",
        from_date=now,
        to_date=now + timedelta(days=1),
        changed_by=uuid.uuid4(),
        cause="cutoff",
    )


class TestRouteMappingJobsAreStartedByEvents:
    @pytest.mark.asyncio
    async def test_a_planned_route_starts_the_sweep_for_waiting_orders(self) -> None:
        queue = _Queue()
        dispatcher = DomainEventDispatcher()
        register_auto_assignment_handlers(dispatcher, cast("JobQueue", queue))
        event = RoutePlanned(
            route_id=uuid.uuid4(),
            tenant_id=uuid.uuid4(),
            branch_id=uuid.uuid4(),
            driver_id=uuid.uuid4(),
            vehicle_id=uuid.uuid4(),
        )

        await dispatcher.dispatch([event])

        sweeps = [e for e in queue.enqueued if e[0] == "sweep_unrouted_orders"]
        assert len(sweeps) == 1
        assert sweeps[0][1]["route_id"] == str(event.route_id)
        assert sweeps[0][1]["tenant_id"] == str(event.tenant_id)

    @pytest.mark.asyncio
    async def test_a_moved_order_is_mapped_again_for_its_new_day_without_rolling(self) -> None:
        queue = _Queue()
        dispatcher = DomainEventDispatcher()
        register_auto_assignment_handlers(dispatcher, cast("JobQueue", queue))
        event = _moved_event()

        await dispatcher.dispatch([event])

        (mapped,) = [e for e in queue.enqueued if e[0] == "map_order_to_route"]
        assert mapped[1]["order_id"] == str(event.order_id)
        assert mapped[1]["roll"] is False
        # One job per order and day, so moving again later still maps again.
        assert mapped[1]["_job_id"].endswith(f"{event.to_date:%Y%m%d}")

    @pytest.mark.asyncio
    async def test_the_customer_is_told_the_new_day(self) -> None:
        queue = _Queue()
        dispatcher = DomainEventDispatcher()
        register_notification_handlers(dispatcher, queue)
        event = _moved_event()

        await dispatcher.dispatch([event])

        (notice,) = [p for name, p in queue.enqueued if name == "send_notification"]
        assert notice["type"] == "order_moved_to_day"
        assert notice["order_id"] == str(event.order_id)
        assert notice["tenant_id"] == str(event.tenant_id)


class TestBusinessDay:
    def test_a_moment_late_in_the_evening_utc_is_the_next_india_day(self) -> None:
        moment = datetime(2026, 12, 14, 19, 0, tzinfo=UTC)  # 00:30 on the 15th in India

        assert business_day(moment).isoformat() == "2026-12-15"

    def test_the_day_starts_at_midnight_india_time(self) -> None:
        start = day_start(business_day(datetime(2026, 12, 14, 12, 0, tzinfo=UTC)))

        assert start.astimezone(UTC) == datetime(2026, 12, 13, 18, 30, tzinfo=UTC)


class TestCutoffTime:
    @pytest.mark.parametrize(
        ("text", "hour", "minute"),
        [("09:30", 9, 30), (" 18:05 ", 18, 5), ("0:00", 0, 0), ("23:59", 23, 59)],
    )
    def test_a_time_of_day_is_read(self, text: str, hour: int, minute: int) -> None:
        parsed = parse_cutoff_time(text)

        assert parsed is not None
        assert (parsed.hour, parsed.minute) == (hour, minute)

    @pytest.mark.parametrize("text", ["", "9", "25:00", "09:60", "nine", "09:30:15", "-1:00"])
    def test_anything_else_is_not_a_time(self, text: str) -> None:
        assert parse_cutoff_time(text) is None

    def test_the_agency_can_set_it(self) -> None:
        assert "route_cutoff_time" in RECOGNIZED_CONFIG_KEYS
