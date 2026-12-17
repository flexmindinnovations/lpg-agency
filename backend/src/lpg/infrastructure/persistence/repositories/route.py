"""Route repository implementation.

All queries are automatically tenant-scoped via Row-Level Security (RLS) —
same convention `SqlAlchemyOrderRepository`/inventory repositories already
use; `tenant_id` parameters here are for constructing new rows, not
defense-in-depth `WHERE` filtering (RLS is the single source of truth for
tenant isolation in this codebase).
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import case, func, select

from lpg.application.delivery.ports import RouteStopOwner
from lpg.domain.delivery.route import LoadedLine, ProofOfDelivery, Route, RouteStop
from lpg.domain.delivery.route_plan import GeoPoint, RoutePlan
from lpg.infrastructure.persistence.models.delivery import RouteModel, RouteStopModel
from lpg.infrastructure.persistence.models.order import OrderLineModel, OrderModel

if TYPE_CHECKING:
    import datetime
    from collections.abc import Sequence

    from lpg.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork


def _business_day() -> Any:
    """A route's day in India time (a route starts at midnight there, which is
    18:30 UTC the day before, so the UTC date is the wrong day)."""
    return func.date(func.timezone("Asia/Kolkata", RouteModel.route_date))


class SqlAlchemyRouteRepository:
    """SQLAlchemy implementation of the RouteRepository port."""

    def __init__(self, unit_of_work: SqlAlchemyUnitOfWork) -> None:
        self._uow = unit_of_work

    def next_id(self) -> uuid.UUID:
        return uuid.uuid4()

    async def save(self, route: Route) -> None:
        loaded_lines = [
            {"cylinder_type_id": str(line.cylinder_type_id), "quantity": line.quantity}
            for line in route.loaded_lines
        ] or None

        model = await self._uow.session.get(RouteModel, route.id)
        if model is None:
            model = RouteModel(
                id=route.id,
                tenant_id=route.tenant_id,
                branch_id=route.branch_id,
                driver_id=route.driver_id,
                vehicle_id=route.vehicle_id,
                route_date=route.date,
                status=route.status,
                loaded_lines=loaded_lines,
                load_confirmed_at=route.load_confirmed_at,
                version=route.version,
            )
            _write_plan(model, route.plan)
            self._uow.session.add(model)
        else:
            model.status = route.status
            model.loaded_lines = loaded_lines
            model.load_confirmed_at = route.load_confirmed_at
            _write_plan(model, route.plan)
            model.version = route.version

        # Handle stops
        stmt = select(RouteStopModel).where(RouteStopModel.route_id == route.id)
        result = await self._uow.session.scalars(stmt)
        existing_stops = {s.id: s for s in result}

        for stop in route.stops:
            if stop.id in existing_stops:
                stop_model = existing_stops[stop.id]
                stop_model.status = stop.status
                stop_model.failure_reason = stop.failure_reason
                # `Route.resequence_stops()` (AI Operational Intelligence,
                # Horizon 1 Stage 5) mutates an existing stop's
                # `sequence_number` in place — this branch previously never
                # wrote it back, a real bug found while adding that method:
                # nothing before Stage 5 ever changed an *existing* stop's
                # sequence (`assign_order()` only sets it once, on a
                # brand-new stop, handled by the `else` branch below).
                stop_model.sequence_number = stop.sequence_number
                if stop.proof_of_delivery:
                    stop_model.otp_verified = stop.proof_of_delivery.otp_verified
                    stop_model.signature_url = stop.proof_of_delivery.signature_url
                    stop_model.photo_url = stop.proof_of_delivery.photo_url
                    stop_model.gps_lat = stop.proof_of_delivery.gps_lat
                    stop_model.gps_lon = stop.proof_of_delivery.gps_lon
                # Remove from dict so we know it was processed
                existing_stops.pop(stop.id)
            else:
                stop_model = RouteStopModel(
                    id=stop.id,
                    route_id=route.id,
                    order_id=stop.order_id,
                    sequence_number=stop.sequence_number,
                    status=stop.status,
                    failure_reason=stop.failure_reason,
                )
                if stop.proof_of_delivery:
                    stop_model.otp_verified = stop.proof_of_delivery.otp_verified
                    stop_model.signature_url = stop.proof_of_delivery.signature_url
                    stop_model.photo_url = stop.proof_of_delivery.photo_url
                    stop_model.gps_lat = stop.proof_of_delivery.gps_lat
                    stop_model.gps_lon = stop.proof_of_delivery.gps_lon
                self._uow.session.add(stop_model)

        # `RouteStop`s are never removed once created — a stop can only ever
        # be cancelled (`status="cancelled"`), which is itself a value in
        # `existing_stops`'s update path above. Nothing is left to delete.

        self._uow.session.add(model)
        # `Session.get()` (used both above and by `get_by_id()`/other
        # lookups on this same session) deliberately bypasses autoflush —
        # without an explicit flush here, a route created and saved earlier
        # in the same request (e.g. `AssignOrderUseCase`'s find-or-create
        # path, which saves a freshly-planned `Route` and then immediately
        # calls `AssignOrderToRouteUseCase`, which looks it up again by id)
        # would be invisible until the surrounding transaction committed,
        # surfacing as a spurious 404. Same reasoning `SqlAlchemyOrder
        # Repository.save()` already documents for its own flush.
        await self._uow.session.flush()
        # Registers `route` with the Unit of Work so `commit()` collects and
        # dispatches its domain events after the transaction lands — the
        # same mechanism `SqlAlchemyOrderRepository`/inventory repositories
        # use; writing events onto `session.info` directly (as this method
        # used to) is never read by `SqlAlchemyUnitOfWork.collect_events()`,
        # which only walks `_tracked_aggregates`.
        self._uow.register_aggregate(route)

    async def get_by_id(self, route_id: uuid.UUID) -> Route | None:
        # No relationship mapped between RouteModel and RouteStopModel yet —
        # two queries rather than a single `selectinload()`.
        model = await self._uow.session.get(RouteModel, route_id)
        if model is None:
            return None

        stmt = (
            select(RouteStopModel)
            .where(RouteStopModel.route_id == route_id)
            .order_by(RouteStopModel.sequence_number)
        )
        result = await self._uow.session.scalars(stmt)
        stops_models = result.all()

        order_numbers = await self._order_numbers(stops_models)
        return self._to_domain(model, list(stops_models), order_numbers)

    async def get_active_route_for_driver(self, driver_id: uuid.UUID) -> Route | None:
        # A trip already on the road always wins: a planned trip saved for
        # another day must never hide the stops the driver is in the middle
        # of delivering.
        status_rank = case(
            (RouteModel.status == "in_progress", 0),
            (RouteModel.status == "loaded", 1),
            else_=2,
        )
        stmt = (
            select(RouteModel)
            .where(RouteModel.driver_id == driver_id)
            .where(RouteModel.status.in_(["planned", "loaded", "in_progress"]))
            .order_by(
                status_rank,
                # Trips may be saved for several days ahead: the one nearest
                # today is the driver's current trip.
                func.abs(_business_day() - func.date(func.timezone("Asia/Kolkata", func.now()))),
                RouteModel.created_at.desc(),
            )
            .limit(1)
        )
        model = await self._uow.session.scalar(stmt)
        if model is None:
            return None

        stmt_stops = (
            select(RouteStopModel)
            .where(RouteStopModel.route_id == model.id)
            .order_by(RouteStopModel.sequence_number)
        )
        stops_models = (await self._uow.session.scalars(stmt_stops)).all()

        order_numbers = await self._order_numbers(stops_models)
        return self._to_domain(model, list(stops_models), order_numbers)

    async def lock_crew(self, driver_id: uuid.UUID, vehicle_id: uuid.UUID) -> None:
        # Transaction-scoped advisory locks (released on commit/rollback),
        # taken in a fixed order so two callers can never deadlock.
        for key in sorted((f"route-driver:{driver_id}", f"route-vehicle:{vehicle_id}")):
            await self._uow.session.execute(
                select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0)))
            )

    async def get_active_route_for_vehicle(self, vehicle_id: uuid.UUID) -> Route | None:
        stmt = (
            select(RouteModel)
            .where(RouteModel.vehicle_id == vehicle_id)
            .where(RouteModel.status.in_(["planned", "loaded", "in_progress"]))
            .order_by(RouteModel.created_at.desc())
            .limit(1)
        )
        model = await self._uow.session.scalar(stmt)
        if model is None:
            return None

        stmt_stops = (
            select(RouteStopModel)
            .where(RouteStopModel.route_id == model.id)
            .order_by(RouteStopModel.sequence_number)
        )
        stops_models = (await self._uow.session.scalars(stmt_stops)).all()

        order_numbers = await self._order_numbers(stops_models)
        return self._to_domain(model, list(stops_models), order_numbers)

    async def find_open_route(
        self,
        *,
        driver_id: uuid.UUID | None = None,
        vehicle_id: uuid.UUID | None = None,
        route_date: datetime.date | None = None,
        started_only: bool = False,
        excluding: uuid.UUID | None = None,
    ) -> Route | None:
        statuses = (
            ["loaded", "in_progress"] if started_only else ["planned", "loaded", "in_progress"]
        )
        stmt = select(RouteModel).where(RouteModel.status.in_(statuses))
        if driver_id is not None:
            stmt = stmt.where(RouteModel.driver_id == driver_id)
        if vehicle_id is not None:
            stmt = stmt.where(RouteModel.vehicle_id == vehicle_id)
        if route_date is not None:
            stmt = stmt.where(_business_day() == route_date)
        if excluding is not None:
            stmt = stmt.where(RouteModel.id != excluding)
        model = await self._uow.session.scalar(stmt.order_by(RouteModel.created_at.desc()).limit(1))
        if model is None:
            return None
        stops_models = (
            await self._uow.session.scalars(
                select(RouteStopModel)
                .where(RouteStopModel.route_id == model.id)
                .order_by(RouteStopModel.sequence_number)
            )
        ).all()
        order_numbers = await self._order_numbers(stops_models)
        return self._to_domain(model, list(stops_models), order_numbers)

    async def get_route_with_open_stop_for(
        self, driver_id: uuid.UUID, vehicle_id: uuid.UUID, route_date: datetime.date
    ) -> Route | None:
        stmt = (
            select(RouteModel)
            .where(RouteModel.driver_id == driver_id)
            .where(RouteModel.vehicle_id == vehicle_id)
            .where(func.date(RouteModel.route_date) == route_date)
            .where(RouteModel.status.in_(["planned", "loaded"]))
            .order_by(RouteModel.created_at.desc())
            .limit(1)
        )
        model = await self._uow.session.scalar(stmt)
        if model is None:
            return None

        stmt_stops = (
            select(RouteStopModel)
            .where(RouteStopModel.route_id == model.id)
            .order_by(RouteStopModel.sequence_number)
        )
        stops_models = (await self._uow.session.scalars(stmt_stops)).all()
        order_numbers = await self._order_numbers(stops_models)
        return self._to_domain(model, list(stops_models), order_numbers)

    async def count_active_routes_for_order(self, order_id: uuid.UUID) -> int:
        stmt = (
            select(func.count(RouteStopModel.id))
            .join(RouteModel, RouteModel.id == RouteStopModel.route_id)
            .where(RouteStopModel.order_id == order_id)
            .where(RouteStopModel.status != "cancelled")
            .where(RouteModel.status.notin_(["cancelled"]))
        )
        return int(await self._uow.session.scalar(stmt) or 0)

    async def get_stop_owner(self, route_stop_id: uuid.UUID) -> RouteStopOwner | None:
        stmt = (
            select(RouteModel.id, RouteModel.driver_id, RouteModel.vehicle_id)
            .join(RouteStopModel, RouteStopModel.route_id == RouteModel.id)
            .where(RouteStopModel.id == route_stop_id)
        )
        row = (await self._uow.session.execute(stmt)).first()
        if row is None:
            return None
        return RouteStopOwner(route_id=row[0], driver_id=row[1], vehicle_id=row[2])

    async def list_routes(
        self,
        skip: int = 0,
        limit: int = 100,
        status: str | None = None,
        branch_id: uuid.UUID | None = None,
        date_from: datetime.date | None = None,
        date_to: datetime.date | None = None,
    ) -> list[Route]:
        stmt = select(RouteModel).order_by(RouteModel.created_at.desc())
        stmt = self._apply_filters(stmt, status, branch_id, date_from, date_to)
        stmt = stmt.offset(skip).limit(limit)

        models = (await self._uow.session.scalars(stmt)).all()
        if not models:
            return []

        route_ids = [m.id for m in models]
        stmt_stops = (
            select(RouteStopModel)
            .where(RouteStopModel.route_id.in_(route_ids))
            .order_by(RouteStopModel.route_id, RouteStopModel.sequence_number)
        )
        stops_models = (await self._uow.session.scalars(stmt_stops)).all()

        stops_by_route: dict[uuid.UUID, list[RouteStopModel]] = {}
        for sm in stops_models:
            stops_by_route.setdefault(sm.route_id, []).append(sm)

        order_numbers = await self._order_numbers(stops_models)
        return [self._to_domain(m, stops_by_route.get(m.id, []), order_numbers) for m in models]

    async def count_routes(
        self,
        status: str | None = None,
        branch_id: uuid.UUID | None = None,
        date_from: datetime.date | None = None,
        date_to: datetime.date | None = None,
    ) -> int:
        stmt = select(func.count(RouteModel.id))
        stmt = self._apply_filters(stmt, status, branch_id, date_from, date_to)
        return int(await self._uow.session.scalar(stmt) or 0)

    async def list_open_routes_on(self, day: datetime.date, branch_id: uuid.UUID) -> list[Route]:
        """Routes of a branch for one business day (India time) that have not
        left yet: the routes an order can still be mapped to."""
        business_day = _business_day()
        stmt = (
            select(RouteModel)
            .where(RouteModel.branch_id == branch_id)
            .where(business_day == day)
            .where(RouteModel.status.in_(["planned", "loaded"]))
            .order_by(RouteModel.created_at)
        )
        models = (await self._uow.session.scalars(stmt)).all()
        routes: list[Route] = []
        for model in models:
            stops = (
                await self._uow.session.scalars(
                    select(RouteStopModel)
                    .where(RouteStopModel.route_id == model.id)
                    .order_by(RouteStopModel.sequence_number)
                )
            ).all()
            routes.append(self._to_domain(model, list(stops), await self._order_numbers(stops)))
        return routes

    async def next_route_number(self, day: datetime.date) -> str:
        """`RT-YYYYMMDD-NN`: the next free number for the day in this agency."""
        prefix = f"RT-{day:%Y%m%d}-"
        # One counter per agency and day, held until the transaction ends.
        await self._uow.session.execute(
            select(func.pg_advisory_xact_lock(func.hashtextextended(f"route-number:{prefix}", 0)))
        )
        taken = await self._uow.session.scalar(
            select(func.count(RouteModel.id)).where(RouteModel.route_number.like(f"{prefix}%"))
        )
        return f"{prefix}{(taken or 0) + 1:02d}"

    async def planned_quantity_by_route(
        self, route_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, int]:
        """Cylinders ordered on each route's live stops (cancelled stops
        excluded), for "room left in the van"."""
        if not route_ids:
            return {}
        stmt = (
            select(
                RouteStopModel.route_id, func.coalesce(func.sum(OrderLineModel.quantity_ordered), 0)
            )
            .join(OrderLineModel, OrderLineModel.order_id == RouteStopModel.order_id)
            .where(RouteStopModel.route_id.in_(route_ids))
            .where(RouteStopModel.status != "cancelled")
            .group_by(RouteStopModel.route_id)
        )
        return {row[0]: int(row[1]) for row in (await self._uow.session.execute(stmt)).all()}

    def _apply_filters(
        self,
        stmt: Any,
        status: str | None,
        branch_id: uuid.UUID | None,
        date_from: datetime.date | None,
        date_to: datetime.date | None,
    ) -> Any:
        if status:
            stmt = stmt.where(RouteModel.status == status)
        if branch_id:
            stmt = stmt.where(RouteModel.branch_id == branch_id)
        if date_from:
            stmt = stmt.where(_business_day() >= date_from)
        if date_to:
            stmt = stmt.where(_business_day() <= date_to)
        return stmt

    async def _order_numbers(
        self, stop_models: Sequence[RouteStopModel]
    ) -> dict[uuid.UUID, str | None]:
        """Each stop's order number, so the Driver App can show ORD000027
        like the dashboard does instead of a UUID prefix."""
        order_ids = {sm.order_id for sm in stop_models}
        if not order_ids:
            return {}
        stmt = select(OrderModel.id, OrderModel.order_number).where(OrderModel.id.in_(order_ids))
        rows = (await self._uow.session.execute(stmt)).all()
        return {row[0]: row[1] for row in rows}

    def _to_domain(
        self,
        model: RouteModel,
        stop_models: list[RouteStopModel],
        order_numbers: dict[uuid.UUID, str | None] | None = None,
    ) -> Route:
        stops = []
        for sm in stop_models:
            pod = None
            if sm.status == "delivered":
                pod = ProofOfDelivery(
                    otp_verified=sm.otp_verified,
                    signature_url=sm.signature_url,
                    photo_url=sm.photo_url,
                    gps_lat=sm.gps_lat,
                    gps_lon=sm.gps_lon,
                )
            stops.append(
                RouteStop(
                    stop_id=sm.id,
                    route_id=sm.route_id,
                    order_id=sm.order_id,
                    sequence_number=sm.sequence_number,
                    status=sm.status,
                    proof_of_delivery=pod,
                    failure_reason=sm.failure_reason,
                    order_number=(order_numbers or {}).get(sm.order_id),
                )
            )

        loaded_lines = [
            LoadedLine(
                cylinder_type_id=uuid.UUID(row["cylinder_type_id"]),
                quantity=int(row["quantity"]),
            )
            for row in (model.loaded_lines or [])
        ]

        route = Route(
            route_id=model.id,
            tenant_id=model.tenant_id,
            branch_id=model.branch_id,
            driver_id=model.driver_id,
            vehicle_id=model.vehicle_id,
            route_date=model.route_date,
            status=model.status,
            stops=stops,
            loaded_lines=loaded_lines,
            load_confirmed_at=model.load_confirmed_at,
            plan=_read_plan(model),
            version=model.version,
        )
        self._uow.register_aggregate(route)
        return route


def _point_to_json(point: GeoPoint) -> dict[str, Any]:
    return {"lat": point.latitude, "lon": point.longitude, "label": point.label}


def _point_from_json(row: dict[str, Any]) -> GeoPoint:
    return GeoPoint(float(row["lat"]), float(row["lon"]), str(row.get("label", "")))


def _write_plan(model: RouteModel, plan: RoutePlan | None) -> None:
    """Copy a route's plan onto its row; no plan clears every plan column."""
    if plan is None:
        model.route_number = None
        model.start_latitude = model.start_longitude = model.start_label = None
        model.end_latitude = model.end_longitude = model.end_label = None
        model.via_points = model.path = model.covered_pincodes = None
        model.corridor_km = model.cutoff_at = model.repeat_of = None
        model.master_route_id = None
        return
    model.route_number = plan.number
    model.start_latitude, model.start_longitude = plan.start.latitude, plan.start.longitude
    model.start_label = plan.start.label or None
    model.end_latitude, model.end_longitude = plan.end.latitude, plan.end.longitude
    model.end_label = plan.end.label or None
    model.via_points = [_point_to_json(p) for p in plan.via_points] or None
    model.path = [_point_to_json(p) for p in plan.path] or None
    model.covered_pincodes = sorted(plan.covered_pincodes) or None
    model.corridor_km = plan.corridor_km
    model.cutoff_at = plan.cutoff_at
    model.repeat_of = plan.repeat_of
    model.master_route_id = plan.master_route_id


def _read_plan(model: RouteModel) -> RoutePlan | None:
    if model.route_number is None:
        return None
    if model.corridor_km is None:  # the table's CHECK keeps this from happening
        return None
    return RoutePlan(
        number=model.route_number,
        start=GeoPoint(model.start_latitude, model.start_longitude, model.start_label or ""),
        end=GeoPoint(model.end_latitude, model.end_longitude, model.end_label or ""),
        via_points=tuple(_point_from_json(p) for p in model.via_points or []),
        path=tuple(_point_from_json(p) for p in model.path or []),
        corridor_km=model.corridor_km,
        cutoff_at=model.cutoff_at,
        repeat_of=model.repeat_of,
        covered_pincodes=frozenset(model.covered_pincodes or []),
        master_route_id=model.master_route_id,
    )
