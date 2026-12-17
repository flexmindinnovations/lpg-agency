"""Repository ports for the delivery bounded context.

Defines the abstract interface (Protocol) that the infrastructure layer must
implement.  The application layer depends only on these protocols — never on
SQLAlchemy or any other concrete technology.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    import datetime
    import uuid
    from collections.abc import Collection, Sequence

    from lpg.domain.delivery.compliance_document import ComplianceDocument
    from lpg.domain.delivery.driver import Driver
    from lpg.domain.delivery.master_route import MasterRoute
    from lpg.domain.delivery.route import Route
    from lpg.domain.delivery.vehicle import Vehicle


@dataclass(frozen=True, slots=True)
class RouteStopOwner:
    """Narrow projection of a `RouteStop`'s parent `Route` — driver-ownership
    checks (`_require_own_driver_order`) and vehicle-inventory lookups
    (`DeliverOrderUseCase`/`CancelOrderUseCase`/`ApproveOrderCancellationUseCase`)
    need only these three ids, not the whole aggregate. Matches the
    "narrow aggregation methods" pattern already used elsewhere in this
    codebase rather than loading a full `Route` for a single-field read.
    """

    route_id: uuid.UUID
    driver_id: uuid.UUID
    vehicle_id: uuid.UUID


@dataclass(frozen=True, slots=True)
class DriverContact:
    """A driver's name and phone, which live on the linked employee record."""

    name: str
    phone_number: str


class DriverRepository(Protocol):
    def next_id(self) -> uuid.UUID: ...

    async def save(self, driver: Driver) -> None: ...

    async def get_by_id(self, driver_id: uuid.UUID) -> Driver | None: ...

    async def get_by_employee_id(self, employee_id: uuid.UUID) -> Driver | None:
        """Get a driver by their associated employee_id."""
        ...

    async def get_by_identity_user_id(self, identity_user_id: uuid.UUID) -> Driver | None: ...

    async def list_drivers(
        self,
        skip: int = 0,
        limit: int = 100,
        search: str | None = None,
        status: str | None = None,
        branch_id: uuid.UUID | None = None,
    ) -> list[Driver]: ...

    async def count_drivers(
        self,
        search: str | None = None,
        status: str | None = None,
        branch_id: uuid.UUID | None = None,
    ) -> int: ...

    async def contacts_for_employees(
        self, employee_ids: Collection[uuid.UUID]
    ) -> dict[uuid.UUID, DriverContact]:
        """Name and phone for each driver's employee, keyed by employee id, in
        one query — so a driver list never needs the employee directory."""
        ...


class VehicleRepository(Protocol):
    def next_id(self) -> uuid.UUID: ...

    async def save(self, vehicle: Vehicle) -> None: ...

    async def get_by_id(self, vehicle_id: uuid.UUID) -> Vehicle | None: ...

    async def get_by_registration_number(self, registration_number: str) -> Vehicle | None: ...

    async def list_vehicles(
        self,
        skip: int = 0,
        limit: int = 100,
        search: str | None = None,
        status: str | None = None,
        branch_id: uuid.UUID | None = None,
    ) -> list[Vehicle]: ...

    async def count_vehicles(
        self,
        search: str | None = None,
        status: str | None = None,
        branch_id: uuid.UUID | None = None,
    ) -> int: ...

    async def count_by_status(self) -> dict[str, int]:
        """Vehicle counts grouped by status, for dashboard summaries."""
        ...


class RouteRepository(Protocol):
    def next_id(self) -> uuid.UUID: ...

    async def save(self, route: Route) -> None: ...

    async def get_by_id(self, route_id: uuid.UUID) -> Route | None: ...

    async def get_active_route_for_driver(self, driver_id: uuid.UUID) -> Route | None:
        """The driver's open trip — the one on the road first, then a loaded
        one, then a planned one; newest within the same status."""
        ...

    async def lock_crew(self, driver_id: uuid.UUID, vehicle_id: uuid.UUID) -> None:
        """Serialises trip creation for this driver and this vehicle until the
        transaction ends, so two dispatchers can't both open a trip for them."""
        ...

    async def get_active_route_for_vehicle(self, vehicle_id: uuid.UUID) -> Route | None:
        """Same shape as `get_active_route_for_driver` — the auto-assignment
        suggestion engine (`application/delivery/auto_assignment.py`) needs
        both, since a driver and vehicle are independent aggregates with no
        pairing concept; each is checked for idleness separately."""
        ...

    async def find_open_route(
        self,
        *,
        driver_id: uuid.UUID | None = None,
        vehicle_id: uuid.UUID | None = None,
        route_date: datetime.date | None = None,
        started_only: bool = False,
        excluding: uuid.UUID | None = None,
    ) -> Route | None:
        """An open trip (planned, loaded or on the road) of this driver or this
        vehicle, optionally on one day. `started_only` leaves out planned
        trips: the ones loaded or on the road. `excluding` skips one trip (the
        one being started). The crew checks of DO-23 are built on it."""
        ...

    async def get_route_with_open_stop_for(
        self, driver_id: uuid.UUID, vehicle_id: uuid.UUID, route_date: datetime.date
    ) -> Route | None:
        """The single-order "quick assign" path's find-or-create lookup:
        an existing `planned`/`loaded` route for this exact driver+vehicle+
        date, if one already exists, so a second order assigned to the same
        driver/vehicle/day joins the same route rather than spawning a new
        one-stop route per order.
        """
        ...

    async def count_active_routes_for_order(self, order_id: uuid.UUID) -> int:
        """Guards against the same order being assigned to two different
        routes — `Route.assign_order()` only rejects a *duplicate* stop on
        the *same* route, this catches the cross-route case.
        """
        ...

    async def get_stop_owner(self, route_stop_id: uuid.UUID) -> RouteStopOwner | None: ...

    async def list_routes(
        self,
        skip: int = 0,
        limit: int = 100,
        status: str | None = None,
        branch_id: uuid.UUID | None = None,
        date_from: datetime.date | None = None,
        date_to: datetime.date | None = None,
    ) -> list[Route]: ...

    async def count_routes(
        self,
        status: str | None = None,
        branch_id: uuid.UUID | None = None,
        date_from: datetime.date | None = None,
        date_to: datetime.date | None = None,
    ) -> int: ...


class ComplianceDocumentRepository(Protocol):
    """Persistence for `ComplianceDocument` — the driver/vehicle compliance
    pack. Tenant-scoped by RLS on `delivery.compliance_document`."""

    def next_id(self) -> uuid.UUID: ...

    async def save(self, doc: ComplianceDocument) -> None: ...

    async def get_by_id(self, document_id: uuid.UUID) -> ComplianceDocument | None: ...

    async def get_for_owner_and_type(
        self, owner_type: str, owner_id: uuid.UUID, doc_type: str
    ) -> ComplianceDocument | None:
        """The one live document of a given type for an owner (`replace`
        supersedes in place, so there is at most one)."""
        ...

    async def list_by_owner(
        self, owner_type: str, owner_id: uuid.UUID
    ) -> list[ComplianceDocument]: ...

    async def list_for_tenant(
        self,
        *,
        owner_type: str | None = None,
        status: str | None = None,
        expiry: str | None = None,
        skip: int = 0,
        limit: int = 50,
    ) -> list[ComplianceDocument]: ...

    async def count_for_tenant(
        self,
        *,
        owner_type: str | None = None,
        status: str | None = None,
        expiry: str | None = None,
    ) -> int: ...

    async def list_expiring(self, within_days: int = 30) -> list[ComplianceDocument]:
        """Documents expiring within the window that have not had an
        "expiring" notification enqueued in that window — the nightly cron's
        work list."""
        ...

    async def mark_expiry_notified(self, document_id: uuid.UUID) -> None: ...

    async def soft_delete(self, document_id: uuid.UUID) -> None: ...


class RouteMappingRepository(Protocol):
    """What mapping orders to routes needs beyond `RouteRepository` (feature 82).

    A separate port so the day-to-day route code and its test fakes stay as
    they were; the SQL repository implements both.
    """

    async def list_open_routes_on(self, day: datetime.date, branch_id: uuid.UUID) -> list[Route]:
        """Routes of a branch for one business day (India time) that have not
        left yet (`planned` or `loaded`)."""
        ...

    async def next_route_number(self, day: datetime.date) -> str:
        """The next free `RT-YYYYMMDD-NN` for the day in this agency; holds a
        lock until the transaction ends so two admins cannot draw the same."""
        ...

    async def planned_quantity_by_route(
        self, route_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, int]:
        """Cylinders ordered on each route's live stops."""
        ...


@dataclass(frozen=True, slots=True)
class MasterRouteMember:
    """A delivery address that always rides a master route, with who it is."""

    address_id: uuid.UUID
    customer_id: uuid.UUID
    customer_name: str
    phone_number: str
    line_1: str
    area: str | None
    city: str | None
    pincode: str | None
    #: The address's map pin, when it has one.
    latitude: float | None = None
    longitude: float | None = None


class MasterRouteRepository(Protocol):
    """Master routes and the addresses that always ride them (ADR-084).

    Tenant isolation is the database's row-level security, as for the other
    repositories.
    """

    def next_id(self) -> uuid.UUID: ...

    async def save(self, master: MasterRoute) -> None: ...

    async def get_by_id(self, master_route_id: uuid.UUID) -> MasterRoute | None: ...

    async def list_master_routes(
        self, *, branch_id: uuid.UUID | None = None, active: bool | None = None
    ) -> list[MasterRoute]: ...

    async def name_is_taken(self, name: str, *, except_id: uuid.UUID | None = None) -> bool:
        """True when another master route of this agency has the name (case-blind)."""
        ...

    async def member_counts(
        self, master_route_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, int]: ...

    async def trip_counts_on(
        self, master_route_ids: Sequence[uuid.UUID], day: datetime.date
    ) -> dict[uuid.UUID, int]:
        """Trips (not cancelled) of each master route on one India business day."""
        ...

    async def trip_count(self, master_route_id: uuid.UUID) -> int:
        """Every trip ever started from this master route, whatever its day or state."""
        ...

    async def delete(self, master_route_id: uuid.UUID) -> None:
        """Remove the master route; its customer links go with it."""
        ...

    async def list_members(self, master_route_id: uuid.UUID) -> list[MasterRouteMember]: ...

    async def find_addresses(self, address_ids: Sequence[uuid.UUID]) -> list[MasterRouteMember]:
        """The delivery addresses among `address_ids` that exist (and are visible)."""
        ...

    async def customer_addresses(self, customer_id: uuid.UUID) -> list[MasterRouteMember]:
        """Every delivery address of one customer."""
        ...

    async def masters_of_addresses(
        self, address_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, uuid.UUID]:
        """Address id -> the master route it already rides, for those that ride one."""
        ...

    async def add_members(
        self,
        master_route_id: uuid.UUID,
        tenant_id: uuid.UUID,
        address_ids: Sequence[uuid.UUID],
        *,
        added_by: uuid.UUID | None,
    ) -> None: ...

    async def remove_member(self, master_route_id: uuid.UUID, address_id: uuid.UUID) -> bool: ...

    async def master_route_of_address(self, address_id: uuid.UUID) -> uuid.UUID | None: ...
