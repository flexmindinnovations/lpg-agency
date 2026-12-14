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
