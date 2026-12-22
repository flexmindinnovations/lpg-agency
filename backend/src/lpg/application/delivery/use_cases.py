"""Application use cases for the delivery bounded context.

Implements Driver and Vehicle management: registration, status transitions,
license updates, and read queries.

All commands follow the pattern established in Phase 8 (customer use cases):
- Check application-layer uniqueness before delegating to the domain.
- Delegate all business invariant checks to the aggregate.
- Persist via the repository, commit via the Unit of Work.
- Unit of Work dispatches domain events after commit.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from lpg.application.common.cqrs import Command, Query
from lpg.application.common.errors import (
    ConflictError,
    DriverAlreadyOnTripError,
    DuplicateEmployeeCodeError,
    DuplicateRegistrationNumberError,
    DuplicateRouteAssignmentError,
    NotFoundError,
    RouteReconciliationPendingError,
    ValidationError,
    VehicleAlreadyOnTripError,
)
from lpg.application.inventory.use_cases import (
    CreateReconciliationRecordCommand,
    CreateReconciliationRecordUseCase,
    GetOrCreateInventoryLocationUseCase,
)
from lpg.domain.delivery.compliance_document import ComplianceDocument
from lpg.domain.delivery.driver import Driver
from lpg.domain.delivery.route import LoadedLine, Route
from lpg.domain.delivery.vehicle import Vehicle
from lpg.domain.inventory.inventory_location import CYLINDER_STATUSES
from lpg.domain.order.vehicle_capacity_checker import VehicleCapacityChecker

if TYPE_CHECKING:
    import uuid
    from collections.abc import Sequence

    from lpg.application.common.ports import UnitOfWork
    from lpg.application.compliance.ports import WeighmentRecordRepository
    from lpg.application.delivery.ports import (
        ComplianceDocumentRepository,
        DriverRepository,
        RouteRepository,
        VehicleRepository,
    )
    from lpg.application.inventory.ports import (
        InventoryLocationRepository,
        ReconciliationRecordEntry,
        ReconciliationRecordRepository,
    )
    from lpg.application.order.ports import OrderRepository
    from lpg.application.tenant.ports import TenantConfigurationRepository
    from lpg.domain.inventory.inventory_location import InventoryLocation
    from lpg.domain.order.order import Order


# ==========================================================================
# Driver Commands & Queries
# ==========================================================================


@dataclass(frozen=True, slots=True)
class RegisterDriverCommand(Command):
    tenant_id: uuid.UUID
    branch_id: uuid.UUID
    employee_id: uuid.UUID
    license_number: str
    # A scanned driving licence is required at registration — the driver +
    # its `driving_licence` compliance document are created in one transaction.
    license_expiry_date: date
    licence_document_ref: str
    licence_issue_date: date | None = None
    identity_user_id: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class UpdateDriverStatusCommand(Command):
    driver_id: uuid.UUID
    new_status: str


@dataclass(frozen=True, slots=True)
class UpdateDriverLicenseCommand(Command):
    driver_id: uuid.UUID
    license_number: str
    license_expiry_date: date | None


@dataclass(frozen=True, slots=True)
class UpdateDriverAssignmentCommand(Command):
    driver_id: uuid.UUID
    employee_id: uuid.UUID
    branch_id: uuid.UUID


@dataclass(frozen=True, slots=True)
class GetDriverQuery(Query):
    driver_id: uuid.UUID


@dataclass(frozen=True, slots=True)
class ListDriversQuery(Query):
    skip: int = 0
    limit: int = 50
    search: str | None = None
    status: str | None = None
    branch_id: uuid.UUID | None = None


# ==========================================================================
# Driver Use Cases
# ==========================================================================


class RegisterDriverUseCase:
    def __init__(
        self,
        repository: DriverRepository,
        compliance_repository: ComplianceDocumentRepository,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._repository = repository
        self._compliance_repository = compliance_repository
        self._unit_of_work = unit_of_work

    async def execute(self, command: RegisterDriverCommand) -> Driver:
        existing = await self._repository.get_by_employee_id(command.employee_id)
        if existing is not None:
            msg = f"Employee '{command.employee_id}' already has a driver profile."
            raise DuplicateEmployeeCodeError(msg)

        driver = Driver(
            driver_id=self._repository.next_id(),
            tenant_id=command.tenant_id,
            branch_id=command.branch_id,
            employee_id=command.employee_id,
            license_number=command.license_number,
            license_expiry_date=command.license_expiry_date,
            identity_user_id=command.identity_user_id,
        )
        await self._repository.save(driver)

        licence = ComplianceDocument(
            document_id=self._compliance_repository.next_id(),
            tenant_id=command.tenant_id,
            owner_type="driver",
            owner_id=driver.id,
            doc_type="driving_licence",
            document_number=command.license_number,
            file_ref=command.licence_document_ref,
            issue_date=command.licence_issue_date,
            expiry_date=command.license_expiry_date,
        )
        await self._compliance_repository.save(licence)

        await self._unit_of_work.commit()
        return driver


class UpdateDriverStatusUseCase:
    def __init__(
        self,
        repository: DriverRepository,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._repository = repository
        self._unit_of_work = unit_of_work

    async def execute(self, command: UpdateDriverStatusCommand) -> Driver:
        driver = await self._repository.get_by_id(command.driver_id)
        if driver is None:
            msg = f"Driver '{command.driver_id}' not found."
            raise NotFoundError(msg, driver_id=str(command.driver_id))

        driver.change_status(command.new_status)
        await self._repository.save(driver)
        await self._unit_of_work.commit()
        return driver


class UpdateDriverLicenseUseCase:
    def __init__(
        self,
        repository: DriverRepository,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._repository = repository
        self._unit_of_work = unit_of_work

    async def execute(self, command: UpdateDriverLicenseCommand) -> Driver:
        driver = await self._repository.get_by_id(command.driver_id)
        if driver is None:
            msg = f"Driver '{command.driver_id}' not found."
            raise NotFoundError(msg, driver_id=str(command.driver_id))

        driver.update_license(command.license_number, command.license_expiry_date)
        await self._repository.save(driver)
        await self._unit_of_work.commit()
        return driver


class UpdateDriverAssignmentUseCase:
    """Relinks a driver profile to a (possibly different) employee/branch.

    Mirrors `RegisterDriverUseCase`'s duplicate-employee check — except a
    driver reassigned onto its *own current* employee_id (only the branch
    changing) is not a duplicate, so the check is skipped when the employee
    isn't actually changing.
    """

    def __init__(
        self,
        repository: DriverRepository,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._repository = repository
        self._unit_of_work = unit_of_work

    async def execute(self, command: UpdateDriverAssignmentCommand) -> Driver:
        driver = await self._repository.get_by_id(command.driver_id)
        if driver is None:
            msg = f"Driver '{command.driver_id}' not found."
            raise NotFoundError(msg, driver_id=str(command.driver_id))

        if command.employee_id != driver.employee_id:
            existing = await self._repository.get_by_employee_id(command.employee_id)
            if existing is not None:
                msg = f"Employee '{command.employee_id}' already has a driver profile."
                raise DuplicateEmployeeCodeError(msg)

        driver.reassign(command.employee_id, command.branch_id)
        await self._repository.save(driver)
        await self._unit_of_work.commit()
        return driver


class GetDriverUseCase:
    def __init__(self, repository: DriverRepository) -> None:
        self._repository = repository

    async def execute(self, query: GetDriverQuery) -> Driver:
        driver = await self._repository.get_by_id(query.driver_id)
        if driver is None:
            msg = f"Driver '{query.driver_id}' not found."
            raise NotFoundError(msg, driver_id=str(query.driver_id))
        return driver


class ListDriversUseCase:
    def __init__(self, repository: DriverRepository) -> None:
        self._repository = repository

    async def execute(self, query: ListDriversQuery) -> tuple[list[Driver], int]:
        drivers = await self._repository.list_drivers(
            skip=query.skip,
            limit=query.limit,
            search=query.search,
            status=query.status,
            branch_id=query.branch_id,
        )
        total = await self._repository.count_drivers(
            search=query.search,
            status=query.status,
            branch_id=query.branch_id,
        )
        return drivers, total


# ==========================================================================
# Vehicle Commands & Queries
# ==========================================================================


@dataclass(frozen=True, slots=True)
class RegisterVehicleCommand(Command):
    tenant_id: uuid.UUID
    branch_id: uuid.UUID
    registration_number: str
    make: str
    model: str
    # A scanned RC is required at registration — the vehicle + its `vehicle_rc`
    # compliance document are created in one transaction.
    rc_document_ref: str
    rc_expiry_date: date
    rc_issue_date: date | None = None
    ownership_type: str = "owned"
    capacity_units: int = 1


@dataclass(frozen=True, slots=True)
class UpdateVehicleStatusCommand(Command):
    vehicle_id: uuid.UUID
    new_status: str


@dataclass(frozen=True, slots=True)
class UpdateVehicleDetailsCommand(Command):
    vehicle_id: uuid.UUID
    make: str
    model: str
    ownership_type: str
    capacity_units: int


@dataclass(frozen=True, slots=True)
class GetVehicleQuery(Query):
    vehicle_id: uuid.UUID


@dataclass(frozen=True, slots=True)
class ListVehiclesQuery(Query):
    skip: int = 0
    limit: int = 50
    search: str | None = None
    status: str | None = None
    branch_id: uuid.UUID | None = None


# ==========================================================================
# Vehicle Use Cases
# ==========================================================================


class RegisterVehicleUseCase:
    def __init__(
        self,
        repository: VehicleRepository,
        compliance_repository: ComplianceDocumentRepository,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._repository = repository
        self._compliance_repository = compliance_repository
        self._unit_of_work = unit_of_work

    async def execute(self, command: RegisterVehicleCommand) -> Vehicle:
        existing = await self._repository.get_by_registration_number(command.registration_number)
        if existing is not None:
            msg = (
                f"Vehicle with registration number "
                f"'{command.registration_number}' already exists for this tenant."
            )
            raise DuplicateRegistrationNumberError(
                msg, registration_number=command.registration_number
            )

        vehicle = Vehicle(
            vehicle_id=self._repository.next_id(),
            tenant_id=command.tenant_id,
            branch_id=command.branch_id,
            registration_number=command.registration_number,
            make=command.make,
            model=command.model,
            ownership_type=command.ownership_type,
            capacity_units=command.capacity_units,
        )
        await self._repository.save(vehicle)

        rc = ComplianceDocument(
            document_id=self._compliance_repository.next_id(),
            tenant_id=command.tenant_id,
            owner_type="vehicle",
            owner_id=vehicle.id,
            doc_type="vehicle_rc",
            document_number=command.registration_number,
            file_ref=command.rc_document_ref,
            issue_date=command.rc_issue_date,
            expiry_date=command.rc_expiry_date,
        )
        await self._compliance_repository.save(rc)

        await self._unit_of_work.commit()
        return vehicle


class UpdateVehicleStatusUseCase:
    def __init__(
        self,
        repository: VehicleRepository,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._repository = repository
        self._unit_of_work = unit_of_work

    async def execute(self, command: UpdateVehicleStatusCommand) -> Vehicle:
        vehicle = await self._repository.get_by_id(command.vehicle_id)
        if vehicle is None:
            msg = f"Vehicle '{command.vehicle_id}' not found."
            raise NotFoundError(msg, vehicle_id=str(command.vehicle_id))

        vehicle.change_status(command.new_status)
        await self._repository.save(vehicle)
        await self._unit_of_work.commit()
        return vehicle


class UpdateVehicleDetailsUseCase:
    def __init__(
        self,
        repository: VehicleRepository,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._repository = repository
        self._unit_of_work = unit_of_work

    async def execute(self, command: UpdateVehicleDetailsCommand) -> Vehicle:
        vehicle = await self._repository.get_by_id(command.vehicle_id)
        if vehicle is None:
            msg = f"Vehicle '{command.vehicle_id}' not found."
            raise NotFoundError(msg, vehicle_id=str(command.vehicle_id))

        vehicle.update_details(
            command.make, command.model, command.ownership_type, command.capacity_units
        )
        await self._repository.save(vehicle)
        await self._unit_of_work.commit()
        return vehicle


class GetVehicleUseCase:
    def __init__(self, repository: VehicleRepository) -> None:
        self._repository = repository

    async def execute(self, query: GetVehicleQuery) -> Vehicle:
        vehicle = await self._repository.get_by_id(query.vehicle_id)
        if vehicle is None:
            msg = f"Vehicle '{query.vehicle_id}' not found."
            raise NotFoundError(msg, vehicle_id=str(query.vehicle_id))
        return vehicle


class ListVehiclesUseCase:
    def __init__(self, repository: VehicleRepository) -> None:
        self._repository = repository

    async def execute(self, query: ListVehiclesQuery) -> tuple[list[Vehicle], int]:
        vehicles = await self._repository.list_vehicles(
            skip=query.skip,
            limit=query.limit,
            search=query.search,
            status=query.status,
            branch_id=query.branch_id,
        )
        total = await self._repository.count_vehicles(
            search=query.search,
            status=query.status,
            branch_id=query.branch_id,
        )
        return vehicles, total


@dataclass(frozen=True, slots=True)
class PlanRouteCommand:
    tenant_id: uuid.UUID
    branch_id: uuid.UUID
    driver_id: uuid.UUID
    vehicle_id: uuid.UUID
    route_date: datetime.datetime | None = None


@dataclass(frozen=True, slots=True)
class AssignOrderToRouteCommand:
    route_id: uuid.UUID
    order_id: uuid.UUID
    changed_by: uuid.UUID


@dataclass(frozen=True, slots=True)
class AssignOrderToRouteResult:
    route: Route
    order: Order


@dataclass(frozen=True, slots=True)
class LoadVehicleLine:
    cylinder_type_id: uuid.UUID
    quantity: int


@dataclass(frozen=True, slots=True)
class LoadVehicleForRouteCommand:
    route_id: uuid.UUID
    warehouse_id: uuid.UUID
    lines: list[LoadVehicleLine]
    performed_by: uuid.UUID


@dataclass(frozen=True, slots=True)
class LoadAndDispatchRouteCommand:
    route_id: uuid.UUID
    warehouse_id: uuid.UUID
    #: Confirmed orders to add to the trip; orders already on it are
    #: always included.
    order_ids: list[uuid.UUID]
    #: Spare cylinders to carry beyond what the orders need.
    extra_lines: list[LoadVehicleLine]
    performed_by: uuid.UUID


@dataclass(frozen=True, slots=True)
class CompleteRouteReconciliationCommand:
    route_id: uuid.UUID


@dataclass(frozen=True, slots=True)
class ConfirmRouteLoadCommand:
    route_id: uuid.UUID
    confirmed_by: uuid.UUID
    #: When set (a `driver` principal), a route belonging to a different
    #: driver is a 404, not someone else's route to confirm.
    expected_driver_id: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class UpdateRouteStatusCommand:
    route_id: uuid.UUID
    new_status: str


@dataclass(frozen=True, slots=True)
class ListRoutesQuery:
    skip: int = 0
    limit: int = 50
    status: str | None = None
    branch_id: uuid.UUID | None = None
    date_from: datetime.date | None = None
    date_to: datetime.date | None = None


@dataclass(frozen=True, slots=True)
class GetRouteQuery:
    route_id: uuid.UUID


@dataclass(frozen=True, slots=True)
class GetActiveRouteForDriverQuery:
    driver_id: uuid.UUID


# ---------------------------------------------------------------------------
# Use Cases
# ---------------------------------------------------------------------------


_IST = ZoneInfo("Asia/Kolkata")


def _day_of(route_date: date | datetime.datetime) -> date:
    """The India business day of a trip's date (a trip starts at India midnight)."""
    if isinstance(route_date, datetime.datetime):
        return (route_date.astimezone(_IST) if route_date.tzinfo else route_date).date()
    return route_date


async def ensure_crew_is_free(
    repository: RouteRepository,
    *,
    driver_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    route_date: date | datetime.datetime,
) -> None:
    """One open trip per driver and per vehicle **per day** (DO-23, amended
    2026-12-17): trips may be saved for several days ahead with the same crew,
    but never two on one day. Takes the crew lock first, so the check holds
    until this transaction commits. Every path that opens a new trip calls
    this; the dashboard's own "on a trip" hint is a convenience, not the guard.
    """
    day = _day_of(route_date)
    await repository.lock_crew(driver_id, vehicle_id)
    driver_trip = await repository.find_open_route(driver_id=driver_id, route_date=day)
    if driver_trip is not None:
        msg = (
            f"This driver already has an open trip on {day:%d %b %Y} "
            f"({driver_trip.status.replace('_', ' ')}). "
            "Add the orders to that trip, or choose another driver or day."
        )
        raise DriverAlreadyOnTripError(msg, route_id=str(driver_trip.id))
    vehicle_trip = await repository.find_open_route(vehicle_id=vehicle_id, route_date=day)
    if vehicle_trip is not None:
        msg = (
            f"This vehicle already has an open trip on {day:%d %b %Y} "
            f"({vehicle_trip.status.replace('_', ' ')}). "
            "Choose another vehicle or day."
        )
        raise VehicleAlreadyOnTripError(msg, route_id=str(vehicle_trip.id))


async def ensure_crew_is_not_on_the_road(repository: RouteRepository, route: Route) -> None:
    """A saved trip can only be started when its driver and van are not out on
    another trip (loaded or on the road) — saving trips ahead is allowed, being
    in two places is not."""
    await repository.lock_crew(route.driver_id, route.vehicle_id)
    driver_trip = await repository.find_open_route(
        driver_id=route.driver_id, started_only=True, excluding=route.id
    )
    if driver_trip is not None:
        msg = (
            "This driver is already out on another trip "
            f"({driver_trip.status.replace('_', ' ')}). "
            "Finish that trip first."
        )
        raise DriverAlreadyOnTripError(msg, route_id=str(driver_trip.id))
    vehicle_trip = await repository.find_open_route(
        vehicle_id=route.vehicle_id, started_only=True, excluding=route.id
    )
    if vehicle_trip is not None:
        msg = (
            "This vehicle is already out on another trip "
            f"({vehicle_trip.status.replace('_', ' ')}). "
            "Finish that trip first."
        )
        raise VehicleAlreadyOnTripError(msg, route_id=str(vehicle_trip.id))


def van_manifest(
    vehicle_location: InventoryLocation, orders_on_trip: Sequence[Order]
) -> list[LoadedLine]:
    """Every filled cylinder the van carries for this trip, by type: its free
    filled stock plus what is reserved for the trip's orders (reservations
    debit the free balance, but the cylinders are still physically on the
    van). This is what the driver checks — leftover stock included (DR-04).
    """
    totals: dict[uuid.UUID, int] = {}
    for (cylinder_type_id, status), quantity in vehicle_location.balances.items():
        if status == "filled" and quantity > 0:
            _add(totals, cylinder_type_id, quantity)
    for order in orders_on_trip:
        for line in order.lines:
            reserved = line.quantity_ordered - line.quantity_pending - line.quantity_delivered
            if reserved > 0:
                _add(totals, line.cylinder_type_id, reserved)
    return [
        LoadedLine(cylinder_type_id=cylinder_type_id, quantity=quantity)
        for cylinder_type_id, quantity in sorted(totals.items(), key=lambda item: str(item[0]))
    ]


class PlanRouteUseCase:
    """Creates a new route assignment for a driver and vehicle."""

    def __init__(self, repository: RouteRepository, unit_of_work: UnitOfWork) -> None:
        self._repository = repository
        self._unit_of_work = unit_of_work

    async def execute(self, command: PlanRouteCommand) -> Route:
        await ensure_crew_is_free(
            self._repository,
            driver_id=command.driver_id,
            vehicle_id=command.vehicle_id,
            route_date=command.route_date or datetime.datetime.now(datetime.UTC),
        )
        route = Route(
            route_id=self._repository.next_id(),
            tenant_id=command.tenant_id,
            branch_id=command.branch_id,
            driver_id=command.driver_id,
            vehicle_id=command.vehicle_id,
            route_date=command.route_date,
            status="planned",
            stops=[],
        )
        route.record_planned()
        await self._repository.save(route)
        await self._unit_of_work.commit()
        return route


class AssignOrderToRouteUseCase:
    """Assigns an order to an existing `planned`/`loaded` route — atomic:
    `Route` (new `RouteStop`) + `Order` (line reservations, `route_stop_id`,
    `confirmed -> assigned`) + the vehicle's `InventoryLocation`. Exact copy
    of `LoadTransferUseCase`'s shape: mutate every aggregate in memory
    first, save all, commit once. The single-order "assign" entry point on
    `Order` (`application/order/use_cases.py::AssignOrderUseCase`) resolves
    a `route_id` (finding or planning one) and then delegates here — this
    class is also the direct handler for the Dispatch Board's own
    "assign this unassigned order onto that already-planned route" action.
    """

    def __init__(
        self,
        route_repository: RouteRepository,
        order_repository: OrderRepository,
        inventory_location_repository: InventoryLocationRepository,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._route_repository = route_repository
        self._order_repository = order_repository
        self._inventory_repository = inventory_location_repository
        self._unit_of_work = unit_of_work
        self._get_or_create_location = GetOrCreateInventoryLocationUseCase(
            inventory_location_repository
        )

    async def execute(self, command: AssignOrderToRouteCommand) -> AssignOrderToRouteResult:
        route = await self._route_repository.get_by_id(command.route_id)
        if route is None:
            msg = f"No route visible with id {command.route_id}."
            raise NotFoundError(msg, route_id=str(command.route_id))
        order = await self._order_repository.get_by_id(command.order_id)
        if order is None:
            msg = "Order not found."
            raise NotFoundError(msg, order_id=str(command.order_id))

        active_routes = await self._route_repository.count_active_routes_for_order(order.id)
        if active_routes > 0:
            msg = f"Order {order.order_number or order.id} is already assigned to an active route."
            raise DuplicateRouteAssignmentError(msg, order_id=str(order.id))

        vehicle_location = await self._get_or_create_location.execute(
            tenant_id=order.tenant_id, location_type="vehicle", location_ref_id=route.vehicle_id
        )
        vehicle_balances = {
            line.cylinder_type_id: vehicle_location.balance_of(line.cylinder_type_id, "filled")
            for line in order.lines
        }
        lines_for_allocation = [
            (line.cylinder_type_id, line.quantity_ordered) for line in order.lines
        ]
        allocation = VehicleCapacityChecker.allocate(
            vehicle_balances=vehicle_balances, lines=lines_for_allocation
        )
        reservations = {ct: reserved for ct, (reserved, _pending) in allocation.items()}
        backorders = {ct: pending for ct, (_reserved, pending) in allocation.items()}

        # All mutation happens in memory before any save — if reserve()
        # raises partway through, nothing below has run and nothing is
        # saved (same reasoning `AssignOrderUseCase`'s own docstring gives).
        for cylinder_type_id, (reserved, _pending) in allocation.items():
            if reserved > 0:
                vehicle_location.reserve(
                    cylinder_type_id,
                    reserved,
                    performed_by=command.changed_by,
                    reference_order_id=order.id,
                )

        route.assign_order(order.id, order_number=order.order_number)
        new_stop = next(s for s in route.stops if s.order_id == order.id)
        order.assign(
            route_stop_id=new_stop.id,
            reservations=reservations,
            backorders=backorders,
            changed_by=command.changed_by,
        )

        await self._route_repository.save(route)
        await self._order_repository.save(order)
        await self._inventory_repository.save(vehicle_location)
        await self._unit_of_work.commit()
        return AssignOrderToRouteResult(route=route, order=order)


class LoadOutWeighmentGate:
    """Weighment Part 3 (MDG 2022 cl. 1.4(c)(d)), tenant opt-in only: a
    tenant with `weighment_gate_enabled` set needs a passing 100% load-out
    weighment recorded for this route for every cylinder type about to be
    loaded. Skipped entirely when either repository is absent (see
    `LoadVehicleForRouteUseCase`'s docstring).
    """

    def __init__(
        self,
        weighment_record_repository: WeighmentRecordRepository | None,
        tenant_config_repository: TenantConfigurationRepository | None,
    ) -> None:
        self._weighment_repository = weighment_record_repository
        self._tenant_config_repository = tenant_config_repository

    async def _weighment_gate_enabled(self, tenant_id: uuid.UUID) -> bool:
        from lpg.application.tenant.tenant_configuration import (
            GetEffectiveTenantConfigurationQuery,
            GetEffectiveTenantConfigurationUseCase,
        )

        if self._tenant_config_repository is None:
            return False
        config = await GetEffectiveTenantConfigurationUseCase(
            self._tenant_config_repository
        ).execute(
            GetEffectiveTenantConfigurationQuery(
                tenant_id=tenant_id, config_key="weighment_gate_enabled"
            )
        )
        return bool(config.config_value) if config is not None else False

    async def check(
        self, tenant_id: uuid.UUID, route_id: uuid.UUID, cylinder_type_ids: set[uuid.UUID]
    ) -> None:
        from lpg.application.common.errors import WeighmentCheckRequiredError

        if self._weighment_repository is None or self._tenant_config_repository is None:
            return
        if not await self._weighment_gate_enabled(tenant_id):
            return

        records = await self._weighment_repository.list_for_reference("route", route_id)
        passing_cylinder_types = {
            record.cylinder_type_id
            for record in records
            if record.context == "load_out_full_check" and record.result == "pass"
        }
        missing = cylinder_type_ids - passing_cylinder_types
        if missing:
            msg = (
                f"{len(missing)} cylinder type(s) on this load manifest have no passing "
                "100% weighment check recorded for this route yet — record one via "
                "POST /routes/{route_id}/weighment before loading (MDG 2022 cl. 1.4(c)(d))."
            )
            raise WeighmentCheckRequiredError(msg, route_id=str(route_id))


class LoadVehicleForRouteUseCase:
    """`planned -> loaded` (BR-12): moves stock warehouse -> vehicle and
    marks the route loaded, atomically. Reuses `InventoryLocation.unload()`/
    `.load()` (the same domain methods `LoadTransferUseCase` calls) rather
    than duplicating BR-12's transfer logic — doesn't call
    `LoadTransferUseCase.execute()` itself since that use case owns its own
    commit, which would break this operation's atomicity with the route's
    own status change.

    Weighment Part 3 (MDG 2022 cl. 1.4(c)(d)): **tenant opt-in only** — a
    tenant that has set `TenantConfiguration` key `weighment_gate_enabled`
    to a truthy value gets a hard gate here: every cylinder type on the
    manifest must have a passing 100% load-out weighment check
    (`WeighmentRecord.context == 'load_out_full_check'`) already recorded
    for this route, or this raises `WeighmentCheckRequiredError` (409)
    before any stock moves. Defaults to **off** — every tenant that hasn't
    set up scales/weighment yet sees no change in behavior; a live
    integration test (`test_order_endpoints_smoke.py`, `test_route_
    endpoints_smoke.py`) exercises the un-flagged full order/dispatch/
    delivery lifecycle and would fail loudly if this default ever flipped.
    `weighment_record_repository`/`tenant_config_repository` are optional
    (`None`) purely so callers that predate this gate — and any composition
    root not yet wired for it — don't have to change; the gate is skipped
    (not just defaulted off) when either is absent, never as a per-call
    opt-out once both are wired.
    """

    def __init__(
        self,
        route_repository: RouteRepository,
        inventory_location_repository: InventoryLocationRepository,
        unit_of_work: UnitOfWork,
        weighment_record_repository: WeighmentRecordRepository | None = None,
        tenant_config_repository: TenantConfigurationRepository | None = None,
        order_repository: OrderRepository | None = None,
    ) -> None:
        self._route_repository = route_repository
        self._inventory_repository = inventory_location_repository
        self._unit_of_work = unit_of_work
        self._order_repository = order_repository
        self._weighment_gate = LoadOutWeighmentGate(
            weighment_record_repository, tenant_config_repository
        )
        self._get_or_create_location = GetOrCreateInventoryLocationUseCase(
            inventory_location_repository
        )

    async def _orders_on(self, route: Route) -> list[Order]:
        if self._order_repository is None:
            return []
        orders = []
        for stop in route.stops:
            if stop.status != "pending":
                continue
            order = await self._order_repository.get_by_id(stop.order_id)
            if order is not None:
                orders.append(order)
        return orders

    async def execute(self, command: LoadVehicleForRouteCommand) -> Route:
        route = await self._route_repository.get_by_id(command.route_id)
        if route is None:
            msg = f"No route visible with id {command.route_id}."
            raise NotFoundError(msg, route_id=str(command.route_id))

        await self._weighment_gate.check(
            route.tenant_id, route.id, {line.cylinder_type_id for line in command.lines}
        )

        warehouse_location = await self._get_or_create_location.execute(
            tenant_id=route.tenant_id,
            location_type="warehouse",
            location_ref_id=command.warehouse_id,
        )
        vehicle_location = await self._get_or_create_location.execute(
            tenant_id=route.tenant_id, location_type="vehicle", location_ref_id=route.vehicle_id
        )

        for line in command.lines:
            warehouse_location.unload(
                line.cylinder_type_id, "filled", line.quantity, performed_by=command.performed_by
            )
            vehicle_location.load(
                line.cylinder_type_id, "filled", line.quantity, performed_by=command.performed_by
            )

        route.change_status("loaded")
        route.record_load_manifest(van_manifest(vehicle_location, await self._orders_on(route)))

        await self._inventory_repository.save(warehouse_location)
        await self._inventory_repository.save(vehicle_location)
        await self._route_repository.save(route)
        await self._unit_of_work.commit()
        return route


class LoadAndDispatchRouteUseCase:
    """The trip sheet in one step, on a `planned` or `loaded` route: adds the
    given confirmed orders, loads the van from the warehouse with whatever
    the orders need beyond the van's free filled stock (plus any spares),
    reserves every order's cylinders, and marks them `ready_for_dispatch`
    so the driver can start. One transaction — nothing moves if any part
    fails (stock short, an order already on another route, a weighment
    check missing).

    On a `planned` route this is the `-> loaded` transition (the driver's
    `route_ready` push) and the manifest is what was loaded. On a `loaded`
    route it is a top-up: the extra stock is added to the manifest and the
    driver's earlier load confirmation is cleared. Orders that were put on
    the route before its van was loaded reserved nothing (D-08); their
    backorder is reserved here, so the driver can deliver them.
    """

    def __init__(
        self,
        route_repository: RouteRepository,
        order_repository: OrderRepository,
        inventory_location_repository: InventoryLocationRepository,
        unit_of_work: UnitOfWork,
        weighment_record_repository: WeighmentRecordRepository | None = None,
        tenant_config_repository: TenantConfigurationRepository | None = None,
    ) -> None:
        self._route_repository = route_repository
        self._order_repository = order_repository
        self._inventory_repository = inventory_location_repository
        self._unit_of_work = unit_of_work
        self._weighment_gate = LoadOutWeighmentGate(
            weighment_record_repository, tenant_config_repository
        )
        self._get_or_create_location = GetOrCreateInventoryLocationUseCase(
            inventory_location_repository
        )

    async def execute(self, command: LoadAndDispatchRouteCommand) -> Route:
        route = await self._route_repository.get_by_id(command.route_id)
        if route is None:
            msg = f"No route visible with id {command.route_id}."
            raise NotFoundError(msg, route_id=str(command.route_id))
        if route.status not in ("planned", "loaded"):
            msg = "Only a trip that hasn't left yet can be loaded and dispatched."
            raise ConflictError(msg, route_id=str(route.id), status=route.status)
        if route.status == "planned":
            await ensure_crew_is_not_on_the_road(self._route_repository, route)

        waiting = await self._orders_waiting_on_route(route)
        new_orders = await self._new_orders(route, command.order_ids)
        if not waiting and not new_orders:
            msg = "Add at least one order to the trip."
            raise ValidationError(msg, route_id=str(route.id))

        needed: dict[uuid.UUID, int] = {}
        for order in waiting:
            for line in order.lines:
                _add(needed, line.cylinder_type_id, line.quantity_pending)
        for order in new_orders:
            for line in order.lines:
                _add(needed, line.cylinder_type_id, line.quantity_ordered)

        vehicle_location = await self._get_or_create_location.execute(
            tenant_id=route.tenant_id, location_type="vehicle", location_ref_id=route.vehicle_id
        )
        to_load: dict[uuid.UUID, int] = {}
        for cylinder_type_id, quantity in needed.items():
            shortfall = quantity - vehicle_location.balance_of(cylinder_type_id, "filled")
            if shortfall > 0:
                _add(to_load, cylinder_type_id, shortfall)
        for extra in command.extra_lines:
            _add(to_load, extra.cylinder_type_id, extra.quantity)
        to_load = {ct: quantity for ct, quantity in to_load.items() if quantity > 0}

        warehouse_location = None
        if to_load:
            await self._weighment_gate.check(route.tenant_id, route.id, set(to_load))
            warehouse_location = await self._get_or_create_location.execute(
                tenant_id=route.tenant_id,
                location_type="warehouse",
                location_ref_id=command.warehouse_id,
            )
            for cylinder_type_id, quantity in to_load.items():
                warehouse_location.unload(
                    cylinder_type_id, "filled", quantity, performed_by=command.performed_by
                )
                vehicle_location.load(
                    cylinder_type_id, "filled", quantity, performed_by=command.performed_by
                )

        was_planned = route.status == "planned"
        if was_planned:
            route.change_status("loaded")

        for order in waiting:
            reservations = {
                line.cylinder_type_id: line.quantity_pending
                for line in order.lines
                if line.quantity_pending > 0
            }
            for cylinder_type_id, quantity in reservations.items():
                vehicle_location.reserve(
                    cylinder_type_id,
                    quantity,
                    performed_by=command.performed_by,
                    reference_order_id=order.id,
                )
            if reservations:
                order.reserve_backorder(reservations)
            if order.status == "assigned":
                order.dispatch(changed_by=command.performed_by)

        for order in new_orders:
            for line in order.lines:
                vehicle_location.reserve(
                    line.cylinder_type_id,
                    line.quantity_ordered,
                    performed_by=command.performed_by,
                    reference_order_id=order.id,
                )
            route.assign_order(order.id, order_number=order.order_number)
            stop = next(s for s in route.stops if s.order_id == order.id)
            order.assign(
                route_stop_id=stop.id,
                reservations={line.cylinder_type_id: line.quantity_ordered for line in order.lines},
                backorders={},
                changed_by=command.performed_by,
            )
            order.dispatch(changed_by=command.performed_by)

        manifest = van_manifest(vehicle_location, [*waiting, *new_orders])
        if was_planned:
            route.record_load_manifest(manifest)
        else:
            route.update_load_manifest(manifest)

        if warehouse_location is not None:
            await self._inventory_repository.save(warehouse_location)
        await self._inventory_repository.save(vehicle_location)
        await self._route_repository.save(route)
        for order in [*waiting, *new_orders]:
            await self._order_repository.save(order)
        await self._unit_of_work.commit()
        return route

    async def _orders_waiting_on_route(self, route: Route) -> list[Order]:
        """Orders already on the route that haven't left yet. Released ones
        (`ready_for_dispatch`) are included too: under the old board flow
        they could be released before the van was loaded, with nothing
        reserved.
        """
        orders = []
        for stop in route.stops:
            if stop.status != "pending":
                continue
            order = await self._order_repository.get_by_id(stop.order_id)
            if order is not None and order.status in ("assigned", "ready_for_dispatch"):
                orders.append(order)
        return orders

    async def _new_orders(self, route: Route, order_ids: list[uuid.UUID]) -> list[Order]:
        on_route = {stop.order_id for stop in route.stops}
        orders = []
        for order_id in dict.fromkeys(order_ids):
            if order_id in on_route:
                continue
            order = await self._order_repository.get_by_id(order_id)
            if order is None:
                msg = "Order not found."
                raise NotFoundError(msg, order_id=str(order_id))
            if await self._route_repository.count_active_routes_for_order(order.id) > 0:
                msg = f"Order {order.order_number or order.id} is already on another active trip."
                raise DuplicateRouteAssignmentError(msg, order_id=str(order.id))
            orders.append(order)
        return orders


def _add(totals: dict[uuid.UUID, int], cylinder_type_id: uuid.UUID, quantity: int) -> None:
    totals[cylinder_type_id] = totals.get(cylinder_type_id, 0) + quantity


class ConfirmRouteLoadUseCase:
    """The driver confirms they've checked the van against the load manifest
    (`route.confirm_load`). Soft — it does not gate departing.
    """

    def __init__(self, route_repository: RouteRepository, unit_of_work: UnitOfWork) -> None:
        self._route_repository = route_repository
        self._unit_of_work = unit_of_work

    async def execute(self, command: ConfirmRouteLoadCommand) -> Route:
        route = await self._route_repository.get_by_id(command.route_id)
        if route is None or (
            command.expected_driver_id is not None and route.driver_id != command.expected_driver_id
        ):
            msg = f"No route visible with id {command.route_id}."
            raise NotFoundError(msg, route_id=str(command.route_id))

        route.confirm_load(command.confirmed_by)

        await self._route_repository.save(route)
        await self._unit_of_work.commit()
        return route


class CompleteRouteReconciliationUseCase:
    """`completed -> reconciled` (BR-14): only once the vehicle's
    `InventoryLocation` has an *approved* `ReconciliationRecord` — Route
    references Inventory's own reconciliation outcome rather than
    reimplementing D-16/D-31's approval-restricted reconciliation flow.
    """

    def __init__(
        self,
        route_repository: RouteRepository,
        inventory_location_repository: InventoryLocationRepository,
        reconciliation_repository: ReconciliationRecordRepository,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._route_repository = route_repository
        self._inventory_repository = inventory_location_repository
        self._reconciliation_repository = reconciliation_repository
        self._unit_of_work = unit_of_work

    async def execute(self, command: CompleteRouteReconciliationCommand) -> Route:
        route = await self._route_repository.get_by_id(command.route_id)
        if route is None:
            msg = f"No route visible with id {command.route_id}."
            raise NotFoundError(msg, route_id=str(command.route_id))

        vehicle_location = await self._inventory_repository.get_by_location_ref(
            "vehicle", route.vehicle_id
        )
        record = (
            await self._reconciliation_repository.get_latest_for_location(vehicle_location.id)
            if vehicle_location is not None
            else None
        )
        if record is None or record.approved_by is None:
            msg = "This route's vehicle has no approved reconciliation yet."
            raise RouteReconciliationPendingError(msg, route_id=str(route.id))
        if not _count_covers_trip(record, route):
            msg = (
                "This van's last approved count is from before this trip. "
                "Count the van again and get the new count approved."
            )
            raise RouteReconciliationPendingError(msg, route_id=str(route.id))

        route.change_status("reconciled")
        await self._route_repository.save(route)
        await self._unit_of_work.commit()
        return route


def _count_covers_trip(record: ReconciliationRecordEntry, route: Route) -> bool:
    """BR-14 asks for a daily count: an approval recorded before the trip's
    own (India) day says nothing about this trip, so it cannot settle it. A
    count recorded that evening and approved or settled the next morning is
    fine, which is why this compares with the trip's day and not today."""
    if record.recorded_at is None:
        return False
    return record.recorded_at.astimezone(_IST).date() >= route.date.astimezone(_IST).date()


# ==========================================================================
# Driver's return count (end of trip)
# ==========================================================================


@dataclass(frozen=True, slots=True)
class ReturnCountSlot:
    """One thing the driver counts: a cylinder type in a status. Deliberately
    carries no expected quantity — the driver counts what is on the van, not
    what the books say (a blind count), so the variance is honest."""

    cylinder_type_id: uuid.UUID
    status: str


@dataclass(frozen=True, slots=True)
class RouteReturnCount:
    route_id: uuid.UUID
    #: `none` (nothing counted yet), `pending` (counted, waiting for a manager)
    #: or `approved` (the van's latest count is approved).
    state: str
    slots: list[ReturnCountSlot]


@dataclass(frozen=True, slots=True)
class ReturnCountLine:
    cylinder_type_id: uuid.UUID
    status: str
    actual_quantity: int


@dataclass(frozen=True, slots=True)
class GetRouteReturnCountQuery(Query):
    route_id: uuid.UUID
    #: Set for a `driver` principal: another driver's route is a 404.
    expected_driver_id: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class RecordRouteReturnCountCommand(Command):
    route_id: uuid.UUID
    recorded_by: uuid.UUID
    lines: list[ReturnCountLine]
    expected_driver_id: uuid.UUID | None = None


async def _visible_route(
    repository: RouteRepository, route_id: uuid.UUID, expected_driver_id: uuid.UUID | None
) -> Route:
    route = await repository.get_by_id(route_id)
    if route is None or (expected_driver_id is not None and route.driver_id != expected_driver_id):
        msg = f"No route visible with id {route_id}."
        raise NotFoundError(msg, route_id=str(route_id))
    return route


class GetRouteReturnCountUseCase:
    """What the driver should count on the van at the end of a trip, and
    whether a count is already waiting for approval."""

    def __init__(
        self,
        route_repository: RouteRepository,
        inventory_location_repository: InventoryLocationRepository,
        reconciliation_repository: ReconciliationRecordRepository,
    ) -> None:
        self._route_repository = route_repository
        self._inventory_repository = inventory_location_repository
        self._reconciliation_repository = reconciliation_repository

    async def execute(self, query: GetRouteReturnCountQuery) -> RouteReturnCount:
        route = await _visible_route(
            self._route_repository, query.route_id, query.expected_driver_id
        )
        location = await self._inventory_repository.get_by_location_ref("vehicle", route.vehicle_id)
        slots = _return_count_slots(route, location)
        if location is None:
            return RouteReturnCount(route.id, "none", slots)
        records = await self._reconciliation_repository.list_for_location(location.id, limit=50)
        if any(record.state == "pending" for record in records):
            state = "pending"
        elif records and records[0].state == "approved" and _count_covers_trip(records[0], route):
            state = "approved"
        else:
            state = "none"
        return RouteReturnCount(route.id, state, slots)


def _return_count_slots(route: Route, location: InventoryLocation | None) -> list[ReturnCountSlot]:
    """Everything the books say is on the van, plus a `filled` line for each
    type the trip loaded that the books show none of — so a driver can say
    "I have none left" rather than the line being missing."""
    seen: set[tuple[uuid.UUID, str]] = set()
    slots: list[ReturnCountSlot] = []
    if location is not None:
        for (type_id, status), quantity in location.balances.items():
            if status in CYLINDER_STATUSES and quantity > 0:
                seen.add((type_id, status))
                slots.append(ReturnCountSlot(type_id, status))
    for line in route.loaded_lines:
        if (line.cylinder_type_id, "filled") not in seen:
            seen.add((line.cylinder_type_id, "filled"))
            slots.append(ReturnCountSlot(line.cylinder_type_id, "filled"))
    return sorted(slots, key=lambda slot: (str(slot.cylinder_type_id), slot.status))


class RecordRouteReturnCountUseCase:
    """The driver counts the van at the end of the trip. Records one *pending*
    count per line, all in one transaction. Stock does not change: a manager
    (never the driver who counted) approves it, then the trip can be settled.
    """

    def __init__(
        self,
        route_repository: RouteRepository,
        inventory_location_repository: InventoryLocationRepository,
        reconciliation_repository: ReconciliationRecordRepository,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._route_repository = route_repository
        self._inventory_repository = inventory_location_repository
        self._reconciliation_repository = reconciliation_repository
        self._unit_of_work = unit_of_work
        self._create_record = CreateReconciliationRecordUseCase(
            inventory_location_repository, reconciliation_repository, unit_of_work
        )

    async def execute(self, command: RecordRouteReturnCountCommand) -> RouteReturnCount:
        route = await _visible_route(
            self._route_repository, command.route_id, command.expected_driver_id
        )
        if route.status != "completed":
            msg = "The van can be counted once the trip is finished."
            raise ConflictError(msg, route_id=str(route.id), status=route.status)
        self._validate(command.lines)

        location = await self._inventory_repository.get_by_location_ref("vehicle", route.vehicle_id)
        if location is not None:
            records = await self._reconciliation_repository.list_for_location(
                location.id, state="pending", limit=1
            )
            if records:
                msg = "This van's count is already waiting for approval."
                raise ConflictError(msg, route_id=str(route.id))

        for line in command.lines:
            await self._create_record.stage(
                CreateReconciliationRecordCommand(
                    tenant_id=route.tenant_id,
                    location_type="vehicle",
                    location_ref_id=route.vehicle_id,
                    cylinder_type_id=line.cylinder_type_id,
                    status=line.status,
                    actual_quantity=line.actual_quantity,
                    recorded_by=command.recorded_by,
                )
            )
        await self._unit_of_work.commit()
        return RouteReturnCount(route.id, "pending", [])

    @staticmethod
    def _validate(lines: list[ReturnCountLine]) -> None:
        if not lines:
            msg = "Count at least one cylinder type."
            raise ValidationError(msg)
        keys = [(line.cylinder_type_id, line.status) for line in lines]
        if len(set(keys)) != len(keys):
            msg = "Each cylinder type and status can be counted only once."
            raise ValidationError(msg)
        for line in lines:
            if line.status not in CYLINDER_STATUSES:
                msg = f"'{line.status}' is not a status a count can use."
                raise ValidationError(msg, status=line.status)
            if line.actual_quantity < 0:
                msg = "A count cannot be negative."
                raise ValidationError(msg)


class UpdateRouteStatusUseCase:
    """Transitions a route to a new status. Only `in_progress`/`cancelled`
    are reachable via this use case — the API schema's `new_status` field
    is typed `Literal["in_progress", "cancelled"]` precisely so `loaded`/
    `reconciled` (which need cross-aggregate coordination the domain method
    alone can't perform) can never reach here; only
    `LoadVehicleForRouteUseCase`/`CompleteRouteReconciliationUseCase` set
    those, after doing that coordination themselves.
    """

    def __init__(self, repository: RouteRepository, unit_of_work: UnitOfWork) -> None:
        self._repository = repository
        self._unit_of_work = unit_of_work

    async def execute(self, command: UpdateRouteStatusCommand) -> Route:
        route = await self._repository.get_by_id(command.route_id)
        if route is None:
            msg = f"No route visible with id {command.route_id}."
            raise NotFoundError(msg, route_id=str(command.route_id))

        route.change_status(command.new_status)
        await self._repository.save(route)
        await self._unit_of_work.commit()
        return route


class ListRoutesUseCase:
    """Lists routes matching optional filters."""

    def __init__(self, repository: RouteRepository) -> None:
        self._repository = repository

    async def execute(self, query: ListRoutesQuery) -> tuple[list[Route], int]:
        total = await self._repository.count_routes(
            status=query.status,
            branch_id=query.branch_id,
            date_from=query.date_from,
            date_to=query.date_to,
        )
        if total == 0:
            return [], 0

        items = await self._repository.list_routes(
            skip=query.skip,
            limit=query.limit,
            status=query.status,
            branch_id=query.branch_id,
            date_from=query.date_from,
            date_to=query.date_to,
        )
        return items, total


class GetRouteUseCase:
    """Retrieves a single route by ID."""

    def __init__(self, repository: RouteRepository) -> None:
        self._repository = repository

    async def execute(self, query: GetRouteQuery) -> Route:
        route = await self._repository.get_by_id(query.route_id)
        if route is None:
            msg = f"No route visible with id {query.route_id}."
            raise NotFoundError(msg, route_id=str(query.route_id))
        return route


class GetActiveRouteForDriverUseCase:
    """Retrieves the active route for a driver, if any."""

    def __init__(self, repository: RouteRepository) -> None:
        self._repository = repository

    async def execute(self, query: GetActiveRouteForDriverQuery) -> Route:
        route = await self._repository.get_active_route_for_driver(query.driver_id)
        if route is None:
            msg = f"No active route for driver {query.driver_id}."
            raise NotFoundError(msg, driver_id=str(query.driver_id))
        return route
