"""Auto-assignment domain event handlers.

Kept separate from `notification_handlers.py` — same trigger event
(`BookingConfirmed`), different concern. Handlers stay "thin, no DB
access" (the same rule `notification_handlers.py` documents): this one
only enqueues an ARQ job; the actual kill-switch check, driver/vehicle
selection, and assignment mutation all happen inside
`infrastructure/jobs/auto_assignment_jobs.py`, where a database session
already exists.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import structlog

from lpg.domain.delivery.route import RoutePlanned
from lpg.domain.order.order import BookingConfirmed, OrderMovedToDay

if TYPE_CHECKING:
    from lpg.domain.common.base import DomainEvent
    from lpg.infrastructure.events.dispatcher import DomainEventDispatcher
    from lpg.infrastructure.jobs.pool import JobQueue

_logger = structlog.get_logger(__name__)


def register_auto_assignment_handlers(
    dispatcher: DomainEventDispatcher,
    job_queue: JobQueue,
) -> None:
    """Registers the `BookingConfirmed` -> `auto_assign_driver` trigger."""

    async def _on_booking_confirmed(event: DomainEvent) -> None:
        assert isinstance(event, BookingConfirmed)
        await job_queue.enqueue(
            "auto_assign_driver",
            tenant_id=str(event.tenant_id),
            order_id=str(event.order_id),
            # Deterministic id — ARQ's own dedupe primitive (same pattern
            # `check_compliance_expiry` uses) — a retried or overlapping
            # dispatch of the same event enqueues this job at most once per
            # order. The job itself adds a second idempotency layer on top
            # (re-checking the order is still `confirmed` before acting),
            # since a human could still race ahead of even a deduped job.
            _job_id=f"auto_assign_{event.order_id}",
        )

    async def _on_booking_confirmed_map_to_route(event: DomainEvent) -> None:
        assert isinstance(event, BookingConfirmed)
        # Feature 82: for an agency with route management on, the order goes
        # to the route that fits it. The job checks the module; it does
        # nothing for an agency without it.
        await job_queue.enqueue(
            "map_order_to_route",
            tenant_id=str(event.tenant_id),
            order_id=str(event.order_id),
            _job_id=f"map_order_to_route_{event.order_id}",
        )

    async def _on_route_planned(event: DomainEvent) -> None:
        assert isinstance(event, RoutePlanned)
        # A new route: orders already waiting for a route may fit it. The job
        # does nothing for an agency without route management.
        await job_queue.enqueue(
            "sweep_unrouted_orders",
            tenant_id=str(event.tenant_id),
            route_id=str(event.route_id),
            _job_id=f"sweep_unrouted_{event.route_id}",
        )

    async def _on_order_moved_to_day(event: DomainEvent) -> None:
        assert isinstance(event, OrderMovedToDay)
        # The order has a new day; a route for that day may already exist.
        await job_queue.enqueue(
            "map_order_to_route",
            tenant_id=str(event.tenant_id),
            order_id=str(event.order_id),
            roll=False,
            _job_id=f"map_order_to_route_{event.order_id}_{event.to_date:%Y%m%d}",
        )

    dispatcher.register(BookingConfirmed, _on_booking_confirmed)
    dispatcher.register(RoutePlanned, _on_route_planned)
    dispatcher.register(OrderMovedToDay, _on_order_moved_to_day)
    dispatcher.register(BookingConfirmed, _on_booking_confirmed_map_to_route)
