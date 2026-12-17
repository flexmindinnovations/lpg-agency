"""Route-based dispatch (feature 82): create a day's routes, copy one, and map
confirmed orders onto them by themselves.

* `CreateRouteUseCase` - the admin's morning job: a start, an end, a crew, a
  cutoff. The road path is drawn by the map service when it can be; waiting
  orders are mapped to the new route straight away.
* `CopyRouteUseCase` - repeat an earlier route on another day in one step.
* `MapOrderToRouteUseCase` - one confirmed order: the matcher picks a route and
  the existing `AssignOrderToRouteUseCase` puts the order on it (stop, stock
  reservation or backorder, `confirmed -> assigned`). If every route that fits
  has closed for the day, the order moves to the next day and the customer is
  told.
* `ListUnroutedOrdersUseCase` - list the confirmed orders of a day that have no
  route yet (run when a route is created or changed).

A route's "day" is the India business day (`Asia/Kolkata`), like the dashboard's.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import TYPE_CHECKING, Literal
from zoneinfo import ZoneInfo

from lpg.application.common.cqrs import Command
from lpg.application.common.errors import (
    NotFoundError,
    ValidationError,
)
from lpg.application.delivery.use_cases import (
    AssignOrderToRouteCommand,
    AssignOrderToRouteUseCase,
    ensure_crew_is_free,
)
from lpg.config.logging import get_logger
from lpg.domain.delivery.route import Route
from lpg.domain.delivery.route_matcher import (
    OrderLocation,
    RouteCandidate,
    RouteMatch,
    RouteMatcher,
    pincode_from_address_line,
)
from lpg.domain.delivery.route_plan import (
    DEFAULT_CORRIDOR_KM,
    GeoPoint,
    RoutePlan,
)

if TYPE_CHECKING:
    import uuid
    from collections.abc import Sequence

    from lpg.application.common.ports import UnitOfWork
    from lpg.application.delivery.place_search import RoutePathPort
    from lpg.application.delivery.ports import (
        DriverRepository,
        MasterRouteRepository,
        RouteMappingRepository,
        RouteRepository,
        VehicleRepository,
    )
    from lpg.application.order.ports import OrderRepository
    from lpg.application.tenant.ports import TenantConfigurationRepository
    from lpg.domain.order.order import Order

_logger = get_logger(__name__)

IST = ZoneInfo("Asia/Kolkata")
#: Tenant Configuration key: the time of day ("HH:MM", India time) after which a
#: route takes no more orders for its day. Unset = no cutoff.
CUTOFF_TIME_CONFIG_KEY = "route_cutoff_time"

#: The system's own actor when it maps an order without a person clicking.
ROUTE_MAPPING_ACTOR_ID_HEX = "00000000-0000-0000-0000-0000000a0820"


def business_day(moment: datetime) -> date:
    """The India calendar day a moment falls in."""
    return moment.astimezone(IST).date()


def day_start(day: date) -> datetime:
    """Midnight at the start of an India business day, as an aware datetime."""
    return datetime.combine(day, time(0, 0), IST)


def parse_cutoff_time(value: str) -> time | None:
    """`"09:30"` -> `time(9, 30)`; anything else -> None."""
    try:
        hours, minutes = value.strip().split(":")
        return time(int(hours), int(minutes))
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Create / copy a route
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CreateRouteCommand(Command):
    tenant_id: uuid.UUID
    branch_id: uuid.UUID
    driver_id: uuid.UUID
    vehicle_id: uuid.UUID
    route_day: date
    start: GeoPoint
    end: GeoPoint
    via_points: tuple[GeoPoint, ...] = ()
    corridor_km: float | None = None
    #: None = the agency's default cutoff time (if it has one) on `route_day`.
    cutoff_at: datetime | None = None
    covered_pincodes: frozenset[str] = field(default_factory=frozenset)
    repeat_of: uuid.UUID | None = None
    #: The master route this trip is a day's run of (ADR-084); None = a one-off.
    master_route_id: uuid.UUID | None = None
    #: A path drawn earlier (a copied route); None = ask the map service.
    path: tuple[GeoPoint, ...] | None = None
    #: Who is creating the route; the system actor maps the orders waiting.
    created_by: uuid.UUID | None = None


class _ConfigReader:
    def __init__(self, repository: TenantConfigurationRepository | None) -> None:
        self._repository = repository

    async def cutoff_time(self, tenant_id: uuid.UUID) -> time | None:
        if self._repository is None:
            return None
        from lpg.application.tenant.tenant_configuration import (
            GetEffectiveTenantConfigurationQuery,
            GetEffectiveTenantConfigurationUseCase,
        )

        entry = await GetEffectiveTenantConfigurationUseCase(self._repository).execute(
            GetEffectiveTenantConfigurationQuery(
                tenant_id=tenant_id, config_key=CUTOFF_TIME_CONFIG_KEY
            )
        )
        if entry is None or not entry.config_value:
            return None
        return parse_cutoff_time(str(entry.config_value))


class CreateRouteUseCase:
    def __init__(
        self,
        route_repository: RouteRepository,
        mapping_repository: RouteMappingRepository,
        driver_repository: DriverRepository,
        vehicle_repository: VehicleRepository,
        unit_of_work: UnitOfWork,
        *,
        path_port: RoutePathPort | None = None,
        tenant_config_repository: TenantConfigurationRepository | None = None,
    ) -> None:
        self._routes = route_repository
        self._mapping = mapping_repository
        self._drivers = driver_repository
        self._vehicles = vehicle_repository
        self._unit_of_work = unit_of_work
        self._path_port = path_port
        self._config = _ConfigReader(tenant_config_repository)

    async def execute(self, command: CreateRouteCommand, *, now: datetime | None = None) -> Route:
        now = now or datetime.now(UTC)
        self._check_places(command)
        await self._check_crew(command)
        cutoff_at = await self._cutoff(command, now)
        path = command.path
        if path is None:
            line = await self._path_for(command)
            path = tuple(line) if line else ()

        await ensure_crew_is_free(
            self._routes,
            driver_id=command.driver_id,
            vehicle_id=command.vehicle_id,
            route_date=command.route_day,
        )
        plan = RoutePlan(
            number=await self._mapping.next_route_number(command.route_day),
            start=command.start,
            end=command.end,
            via_points=command.via_points,
            path=path,
            corridor_km=command.corridor_km or DEFAULT_CORRIDOR_KM,
            cutoff_at=cutoff_at,
            repeat_of=command.repeat_of,
            covered_pincodes=command.covered_pincodes,
            master_route_id=command.master_route_id,
        )
        route = Route(
            route_id=self._routes.next_id(),
            tenant_id=command.tenant_id,
            branch_id=command.branch_id,
            driver_id=command.driver_id,
            vehicle_id=command.vehicle_id,
            route_date=day_start(command.route_day),
            status="planned",
            stops=[],
            plan=plan,
        )
        route.record_planned()
        await self._routes.save(route)
        await self._unit_of_work.commit()
        # Orders already waiting for a route are put on it by the
        # `sweep_unrouted_orders` job, which the `RoutePlanned` event starts
        # once this transaction is committed.
        return route

    async def _check_crew(self, command: CreateRouteCommand) -> None:
        driver = await self._drivers.get_by_id(command.driver_id)
        if driver is None:
            msg = f"No driver visible with id {command.driver_id}."
            raise NotFoundError(msg, driver_id=str(command.driver_id))
        vehicle = await self._vehicles.get_by_id(command.vehicle_id)
        if vehicle is None:
            msg = f"No vehicle visible with id {command.vehicle_id}."
            raise NotFoundError(msg, vehicle_id=str(command.vehicle_id))
        errors: dict[str, list[str]] = {}
        if driver.status != "active":
            errors["driver_id"] = [f"This driver is {driver.status.replace('_', ' ')}."]
        if vehicle.status != "active":
            errors["vehicle_id"] = [f"This vehicle is {vehicle.status.replace('_', ' ')}."]
        if errors:
            msg = "The driver and vehicle must both be active."
            raise ValidationError(msg, errors=errors)

    async def _cutoff(self, command: CreateRouteCommand, now: datetime) -> datetime | None:
        if command.cutoff_at is not None:
            if command.cutoff_at <= now:
                msg = "The cutoff has already passed."
                raise ValidationError(msg, errors={"cutoff_at": [msg]})
            return command.cutoff_at
        default = await self._config.cutoff_time(command.tenant_id)
        if default is None:
            return None
        at = datetime.combine(command.route_day, default, IST)
        if at <= now:
            # An admin who plans a route after the agency's usual cutoff gets a
            # route with no cutoff, not one that is closed before it exists.
            _logger.info("route_default_cutoff_already_passed", day=str(command.route_day))
            return None
        return at

    @staticmethod
    def _check_places(command: CreateRouteCommand) -> None:
        """A one-off route is matched to orders by its road, so its ends must be
        on the map; only a trip of a master route may start from a landmark
        that has not been found on the map yet."""
        if command.master_route_id is None and not (command.start.located and command.end.located):
            msg = "Choose the start and the end from the map search, or give their map positions."
            raise ValidationError(msg, errors={"start": [msg]})

    async def _path_for(self, command: CreateRouteCommand) -> list[GeoPoint] | None:
        points = [command.start, *command.via_points, command.end]
        if self._path_port is None or not all(p.located for p in points):
            return None
        return await self._path_port.path(points)


@dataclass(frozen=True, slots=True)
class CopyRouteCommand(Command):
    source_route_id: uuid.UUID
    route_day: date
    #: None = the source route's crew.
    driver_id: uuid.UUID | None = None
    vehicle_id: uuid.UUID | None = None
    created_by: uuid.UUID | None = None


class CopyRouteUseCase:
    """Repeat a route on another day: same start, end, via points, path,
    corridor and pincodes, a new number, the same cutoff time of day."""

    def __init__(self, route_repository: RouteRepository, create: CreateRouteUseCase) -> None:
        self._routes = route_repository
        self._create = create

    async def execute(self, command: CopyRouteCommand, *, now: datetime | None = None) -> Route:
        source = await self._routes.get_by_id(command.source_route_id)
        if source is None:
            msg = f"No route visible with id {command.source_route_id}."
            raise NotFoundError(msg, route_id=str(command.source_route_id))
        plan = source.plan
        if plan is None:
            msg = "Only a route made with a start and an end can be repeated."
            raise ValidationError(msg, errors={"source_route_id": [msg]})
        cutoff_at = None
        if plan.cutoff_at is not None:
            cutoff_at = datetime.combine(
                command.route_day, plan.cutoff_at.astimezone(IST).timetz(), IST
            )
        return await self._create.execute(
            CreateRouteCommand(
                tenant_id=source.tenant_id,
                branch_id=source.branch_id,
                driver_id=command.driver_id or source.driver_id,
                vehicle_id=command.vehicle_id or source.vehicle_id,
                route_day=command.route_day,
                start=plan.start,
                end=plan.end,
                via_points=plan.via_points,
                corridor_km=plan.corridor_km,
                cutoff_at=cutoff_at,
                covered_pincodes=plan.covered_pincodes,
                repeat_of=source.id,
                path=plan.path,
                created_by=command.created_by,
            ),
            now=now,
        )


# ---------------------------------------------------------------------------
# Map orders to routes
# ---------------------------------------------------------------------------

MapOutcome = Literal["mapped", "moved_to_next_day", "unrouted", "skipped"]


@dataclass(frozen=True, slots=True)
class MapOrderResult:
    order_id: uuid.UUID
    outcome: MapOutcome
    route_id: uuid.UUID | None = None
    rule: str | None = None


class MapOrderToRouteUseCase:
    def __init__(
        self,
        route_repository: RouteRepository,
        mapping_repository: RouteMappingRepository,
        order_repository: OrderRepository,
        vehicle_repository: VehicleRepository,
        assign: AssignOrderToRouteUseCase,
        unit_of_work: UnitOfWork,
        matcher: RouteMatcher | None = None,
        master_routes: MasterRouteRepository | None = None,
    ) -> None:
        self._routes = route_repository
        self._mapping = mapping_repository
        self._orders = order_repository
        self._vehicles = vehicle_repository
        self._assign = assign
        self._unit_of_work = unit_of_work
        self._matcher = matcher or RouteMatcher()
        self._master_routes = master_routes

    async def execute(
        self,
        order_id: uuid.UUID,
        *,
        changed_by: uuid.UUID,
        now: datetime | None = None,
        roll: bool = True,
    ) -> MapOrderResult:
        """Map one confirmed order. `roll=False` never moves the order to
        another day (a sweep after a route is created must not)."""
        now = now or datetime.now(UTC)
        order = await self._orders.get_by_id(order_id)
        if order is None or order.status != "confirmed":
            return MapOrderResult(order_id, "skipped")
        if await self._routes.count_active_routes_for_order(order.id) > 0:
            return MapOrderResult(order_id, "skipped")

        candidates = await self._candidates(order)
        location = _location_of(order, await self._standing_master_route(order))
        match = self._matcher.match(location, candidates, now=now)
        if match is not None:
            return await self._put_on_route(order, match, changed_by)

        if roll and await self._would_fit_if_open(location, candidates, order, now):
            return await self._move_to_next_day(order, changed_by)
        return MapOrderResult(order_id, "unrouted")

    async def _standing_master_route(self, order: Order) -> uuid.UUID | None:
        """The master route the order's address always rides, if any (ADR-084)."""
        if self._master_routes is None:
            return None
        return await self._master_routes.master_route_of_address(order.address_id)

    async def _candidates(self, order: Order) -> list[RouteCandidate]:
        routes = await self._mapping.list_open_routes_on(
            business_day(order.requested_date), order.branch_id
        )
        planned = await self._mapping.planned_quantity_by_route([r.id for r in routes])
        candidates: list[RouteCandidate] = []
        for route in routes:
            vehicle = await self._vehicles.get_by_id(route.vehicle_id)
            capacity = vehicle.capacity_units if vehicle is not None else 0
            candidates.append(
                RouteCandidate(
                    route.id, route.plan, room=max(capacity - planned.get(route.id, 0), 0)
                )
            )
        return candidates

    async def _would_fit_if_open(
        self,
        location: OrderLocation,
        candidates: Sequence[RouteCandidate],
        order: Order,
        now: datetime,
    ) -> bool:
        """True when the order has no route only because the routes that suit it
        have closed for the day (their cutoff passed)."""
        if business_day(order.requested_date) < business_day(now):
            return False
        long_ago = datetime(2000, 1, 1, tzinfo=UTC)
        return self._matcher.match(location, candidates, now=long_ago) is not None

    async def _put_on_route(
        self, order: Order, match: RouteMatch, changed_by: uuid.UUID
    ) -> MapOrderResult:
        await self._assign.execute(
            AssignOrderToRouteCommand(
                route_id=match.route_id, order_id=order.id, changed_by=changed_by
            )
        )
        _logger.info(
            "order_mapped_to_route",
            order_id=str(order.id),
            route_id=str(match.route_id),
            rule=match.rule,
        )
        return MapOrderResult(order.id, "mapped", match.route_id, match.rule)

    async def _move_to_next_day(self, order: Order, changed_by: uuid.UUID) -> MapOrderResult:
        order.move_to_day(
            requested_date=order.requested_date + timedelta(days=1),
            changed_by=changed_by,
            cause="cutoff",
        )
        await self._orders.save(order)
        await self._unit_of_work.commit()
        _logger.info("order_moved_to_next_day", order_id=str(order.id))
        # The `OrderMovedToDay` event starts a fresh mapping job, so a route
        # that already exists for tomorrow is found after this commit.
        return MapOrderResult(order.id, "moved_to_next_day")


def _location_of(order: Order, fixed_master_route_id: uuid.UUID | None = None) -> OrderLocation:
    address = order.delivery_address
    return OrderLocation(
        latitude=address.latitude,
        longitude=address.longitude,
        pincode=pincode_from_address_line(address.address_line),
        fixed_master_route_id=fixed_master_route_id,
    )


class ListUnroutedOrdersUseCase:
    """The confirmed orders of a branch's day that are not on a route yet.

    Mapping each one commits (one transaction per command), so the caller maps
    them one at a time, each in its own transaction - see the
    `sweep_unrouted_orders` job.
    """

    def __init__(self, order_repository: OrderRepository) -> None:
        self._orders = order_repository

    async def execute(self, *, branch_id: uuid.UUID, day: date) -> list[uuid.UUID]:
        start = day_start(day)
        orders = await self._orders.list_orders(
            skip=0,
            limit=500,
            status="confirmed",
            branch_id=branch_id,
            from_date=start,
            to_date=start + timedelta(days=1) - timedelta(microseconds=1),
        )
        return [order.id for order in orders]
