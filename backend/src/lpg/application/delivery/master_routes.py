"""Master routes (feature 82, ADR-084): a road an agency drives again and again.

* `CreateMasterRouteUseCase` / `UpdateMasterRouteUseCase` - keep a master route:
  its road, corridor, pincodes, default cutoff time and suggested crew. The road
  path is drawn by the map service when it can be.
* `SetMasterRouteActiveUseCase` - retire a master route or bring it back.
* `DeleteMasterRouteUseCase` - remove a master route no trip was ever started from.
* `AddMasterRouteMembersUseCase` / `RemoveMasterRouteMemberUseCase` - the delivery
  addresses that always ride it; their orders go to its trip for the day first.
  Create and update can also set the whole list of addresses in one save.
* `FindCustomerAddressesUseCase` - the addresses behind the customers the admin
  picked on the form, before it is saved.
* `StartMasterRouteUseCase` - the admin's daily step: make the day's trip from a
  master route, with the day's driver, van and cutoff.
* `ListMasterRoutesUseCase` / `GetMasterRouteUseCase` - read them.

A master route is never deleted. Editing one changes future trips only.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time
from typing import TYPE_CHECKING

from lpg.application.common.cqrs import Command
from lpg.application.common.errors import ConflictError, NotFoundError, ValidationError
from lpg.application.delivery.route_management import (
    IST,
    CreateRouteCommand,
    CreateRouteUseCase,
    business_day,
)
from lpg.domain.delivery.master_route import MasterRoute
from lpg.domain.delivery.route_plan import DEFAULT_CORRIDOR_KM, GeoPoint

if TYPE_CHECKING:
    import uuid
    from collections.abc import Sequence

    from lpg.application.common.ports import UnitOfWork
    from lpg.application.delivery.place_search import RoutePathPort
    from lpg.application.delivery.ports import (
        DriverRepository,
        MasterRouteMember,
        MasterRouteRepository,
        VehicleRepository,
    )
    from lpg.domain.delivery.route import Route


# ---------------------------------------------------------------------------
# Keep a master route
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MasterRouteDetails:
    """What the admin fills in for a master route (create and edit)."""

    name: str
    start: GeoPoint
    end: GeoPoint
    via_points: tuple[GeoPoint, ...] = ()
    corridor_km: float | None = None
    covered_pincodes: frozenset[str] = field(default_factory=frozenset)
    #: India time of day the route stops taking orders; None = the agency's default.
    cutoff_time: time | None = None
    default_driver_id: uuid.UUID | None = None
    default_vehicle_id: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class CreateMasterRouteCommand(Command):
    tenant_id: uuid.UUID
    branch_id: uuid.UUID
    details: MasterRouteDetails
    created_by: uuid.UUID | None = None
    #: The addresses that ride the route from the start; None = none yet.
    address_ids: tuple[uuid.UUID, ...] | None = None


@dataclass(frozen=True, slots=True)
class UpdateMasterRouteCommand(Command):
    master_route_id: uuid.UUID
    details: MasterRouteDetails
    #: The whole set of addresses that ride the route; None = leave them as they are.
    address_ids: tuple[uuid.UUID, ...] | None = None
    changed_by: uuid.UUID | None = None


class _MasterRouteWriter:
    def __init__(
        self,
        masters: MasterRouteRepository,
        drivers: DriverRepository,
        vehicles: VehicleRepository,
        unit_of_work: UnitOfWork,
        path_port: RoutePathPort | None,
    ) -> None:
        self._masters = masters
        self._drivers = drivers
        self._vehicles = vehicles
        self._unit_of_work = unit_of_work
        self._path_port = path_port

    async def check(self, details: MasterRouteDetails, *, except_id: uuid.UUID | None) -> None:
        errors: dict[str, list[str]] = {}
        if await self._masters.name_is_taken(details.name, except_id=except_id):
            errors["name"] = ["Another master route already has this name."]
        if details.default_driver_id is not None:
            driver = await self._drivers.get_by_id(details.default_driver_id)
            if driver is None:
                raise NotFoundError(
                    f"No driver visible with id {details.default_driver_id}.",
                    driver_id=str(details.default_driver_id),
                )
        if details.default_vehicle_id is not None:
            vehicle = await self._vehicles.get_by_id(details.default_vehicle_id)
            if vehicle is None:
                raise NotFoundError(
                    f"No vehicle visible with id {details.default_vehicle_id}.",
                    vehicle_id=str(details.default_vehicle_id),
                )
        if errors:
            msg = "This master route cannot be saved."
            raise ValidationError(msg, errors=errors)

    async def path_for(self, details: MasterRouteDetails) -> tuple[GeoPoint, ...]:
        points = [details.start, *details.via_points, details.end]
        if self._path_port is None or not all(p.located for p in points):
            return ()
        line = await self._path_port.path(points)
        return tuple(line) if line else ()

    async def commit_with_members(
        self,
        master: MasterRoute,
        address_ids: Sequence[uuid.UUID] | None,
        *,
        tenant_id: uuid.UUID,
        by: uuid.UUID | None,
    ) -> MasterRouteSummary:
        """Save the route and, in the same transaction, make the addresses that
        ride it exactly `address_ids` (None leaves them alone). Returns the route
        as the list shows it, read before the commit: after it the tenant is no
        longer set on the connection and row-level security hides the row."""
        await self._masters.save(master)
        if address_ids is not None:
            await _set_members(self._masters, master, tenant_id, address_ids, by=by)
        return await _commit_summary(self._masters, self._unit_of_work, master)


class CreateMasterRouteUseCase:
    def __init__(
        self,
        masters: MasterRouteRepository,
        drivers: DriverRepository,
        vehicles: VehicleRepository,
        unit_of_work: UnitOfWork,
        *,
        path_port: RoutePathPort | None = None,
    ) -> None:
        self._masters = masters
        self._writer = _MasterRouteWriter(masters, drivers, vehicles, unit_of_work, path_port)

    async def execute(self, command: CreateMasterRouteCommand) -> MasterRouteSummary:
        details = command.details
        await self._writer.check(details, except_id=None)
        master = MasterRoute(
            master_route_id=self._masters.next_id(),
            tenant_id=command.tenant_id,
            branch_id=command.branch_id,
            name=details.name,
            start=details.start,
            end=details.end,
            via_points=details.via_points,
            path=await self._writer.path_for(details),
            corridor_km=details.corridor_km or DEFAULT_CORRIDOR_KM,
            covered_pincodes=details.covered_pincodes,
            cutoff_time=details.cutoff_time,
            default_driver_id=details.default_driver_id,
            default_vehicle_id=details.default_vehicle_id,
        )
        return await self._writer.commit_with_members(
            master, command.address_ids, tenant_id=command.tenant_id, by=command.created_by
        )


class UpdateMasterRouteUseCase:
    def __init__(
        self,
        masters: MasterRouteRepository,
        drivers: DriverRepository,
        vehicles: VehicleRepository,
        unit_of_work: UnitOfWork,
        *,
        path_port: RoutePathPort | None = None,
    ) -> None:
        self._masters = masters
        self._writer = _MasterRouteWriter(masters, drivers, vehicles, unit_of_work, path_port)

    async def execute(self, command: UpdateMasterRouteCommand) -> MasterRouteSummary:
        master = await _get(self._masters, command.master_route_id)
        details = command.details
        await self._writer.check(details, except_id=master.id)
        road_changed = (
            details.start != master.start
            or details.end != master.end
            or details.via_points != master.via_points
        )
        # The road is drawn again only when its points changed; otherwise the
        # path already drawn is kept (and one that failed to draw is not retried
        # on every save of a pincode).
        path = await self._writer.path_for(details) if road_changed else master.path
        master.update(
            name=details.name,
            start=details.start,
            end=details.end,
            via_points=details.via_points,
            path=path,
            corridor_km=details.corridor_km or DEFAULT_CORRIDOR_KM,
            covered_pincodes=details.covered_pincodes,
            cutoff_time=details.cutoff_time,
            default_driver_id=details.default_driver_id,
            default_vehicle_id=details.default_vehicle_id,
        )
        return await self._writer.commit_with_members(
            master, command.address_ids, tenant_id=master.tenant_id, by=command.changed_by
        )


class SetMasterRouteActiveUseCase:
    def __init__(self, masters: MasterRouteRepository, unit_of_work: UnitOfWork) -> None:
        self._masters = masters
        self._unit_of_work = unit_of_work

    async def execute(self, master_route_id: uuid.UUID, *, active: bool) -> MasterRouteSummary:
        master = await _get(self._masters, master_route_id)
        master.activate() if active else master.deactivate()
        await self._masters.save(master)
        return await _commit_summary(self._masters, self._unit_of_work, master)


class DeleteMasterRouteUseCase:
    """Remove a master route, but only one no trip was ever started from: a trip
    remembers its master route, so one with trips can only be switched off."""

    def __init__(self, masters: MasterRouteRepository, unit_of_work: UnitOfWork) -> None:
        self._masters = masters
        self._unit_of_work = unit_of_work

    async def execute(self, master_route_id: uuid.UUID) -> None:
        master = await _get(self._masters, master_route_id)
        trips = await self._masters.trip_count(master.id)
        if trips:
            msg = (
                f'"{master.name}" has had {trips} trip{"s" if trips != 1 else ""} started '
                "from it, so it cannot be deleted. Switch it off instead."
            )
            raise ConflictError(msg, master_route_id=str(master.id), trips=trips)
        await self._masters.delete(master.id)
        await self._unit_of_work.commit()


# ---------------------------------------------------------------------------
# Standing customers
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AddMasterRouteMembersCommand(Command):
    master_route_id: uuid.UUID
    tenant_id: uuid.UUID
    #: Every address of this customer (or just `address_ids` when those are given).
    customer_id: uuid.UUID | None = None
    address_ids: tuple[uuid.UUID, ...] = ()
    added_by: uuid.UUID | None = None


class AddMasterRouteMembersUseCase:
    def __init__(self, masters: MasterRouteRepository, unit_of_work: UnitOfWork) -> None:
        self._masters = masters
        self._unit_of_work = unit_of_work

    async def execute(self, command: AddMasterRouteMembersCommand) -> list[MasterRouteMember]:
        master = await _get(self._masters, command.master_route_id)
        addresses = await self._addresses(command)
        riding = await _ensure_free(self._masters, master.id, addresses)
        new = [a for a in addresses if a.address_id not in riding]
        await self._masters.add_members(
            master.id, command.tenant_id, [a.address_id for a in new], added_by=command.added_by
        )
        await self._unit_of_work.commit()
        return new

    async def _addresses(self, command: AddMasterRouteMembersCommand) -> list[MasterRouteMember]:
        if command.customer_id is not None:
            found = await self._masters.customer_addresses(command.customer_id)
            if command.address_ids:
                wanted = set(command.address_ids)
                found = [a for a in found if a.address_id in wanted]
        else:
            found = await self._masters.find_addresses(command.address_ids)
        if not found or (
            command.customer_id is None and len(found) != len(set(command.address_ids))
        ):
            msg = "No delivery address found to add."
            raise NotFoundError(msg)
        return found


async def _ensure_free(
    masters: MasterRouteRepository,
    master_id: uuid.UUID,
    addresses: Sequence[MasterRouteMember],
) -> dict[uuid.UUID, uuid.UUID]:
    """Refuse addresses that already ride another master route; returns which
    master route each of the addresses rides now."""
    riding = await masters.masters_of_addresses([a.address_id for a in addresses])
    elsewhere = [a for a in addresses if riding.get(a.address_id, master_id) != master_id]
    if elsewhere:
        names: dict[uuid.UUID, str] = {}
        for other_id in {riding[a.address_id] for a in elsewhere}:
            other = await masters.get_by_id(other_id)
            names[other_id] = other.name if other is not None else "another master route"
        lines = [
            f"{a.customer_name}, {a.line_1}: already on {names[riding[a.address_id]]}"
            for a in elsewhere
        ]
        msg = "An address can ride only one master route. " + "; ".join(lines)
        raise ConflictError(msg, address_ids=[str(a.address_id) for a in elsewhere])
    return riding


async def _set_members(
    masters: MasterRouteRepository,
    master: MasterRoute,
    tenant_id: uuid.UUID,
    address_ids: Sequence[uuid.UUID],
    *,
    by: uuid.UUID | None,
) -> None:
    """Make the addresses that ride `master` exactly `address_ids`."""
    wanted = set(address_ids)
    current = {m.address_id for m in await masters.list_members(master.id)}
    to_add = wanted - current
    if to_add:
        found = await masters.find_addresses(list(to_add))
        if len(found) != len(to_add):
            msg = "A delivery address to add was not found."
            raise NotFoundError(msg)
        await _ensure_free(masters, master.id, found)
        await masters.add_members(master.id, tenant_id, list(to_add), added_by=by)
    for address_id in current - wanted:
        await masters.remove_member(master.id, address_id)


class FindCustomerAddressesUseCase:
    """The delivery addresses the admin picked on the master route form, before
    it is saved: the given addresses plus every address of the given customers,
    each once, in the order asked."""

    def __init__(self, masters: MasterRouteRepository) -> None:
        self._masters = masters

    async def execute(
        self,
        *,
        address_ids: Sequence[uuid.UUID] = (),
        customer_ids: Sequence[uuid.UUID] = (),
    ) -> list[MasterRouteMember]:
        found: dict[uuid.UUID, MasterRouteMember] = {}
        for member in await self._masters.find_addresses(list(address_ids)):
            found[member.address_id] = member
        for customer_id in customer_ids:
            for member in await self._masters.customer_addresses(customer_id):
                found.setdefault(member.address_id, member)
        return list(found.values())


class RemoveMasterRouteMemberUseCase:
    def __init__(self, masters: MasterRouteRepository, unit_of_work: UnitOfWork) -> None:
        self._masters = masters
        self._unit_of_work = unit_of_work

    async def execute(self, master_route_id: uuid.UUID, address_id: uuid.UUID) -> None:
        await _get(self._masters, master_route_id)
        if not await self._masters.remove_member(master_route_id, address_id):
            msg = "This address does not ride this master route."
            raise NotFoundError(msg, address_id=str(address_id))
        await self._unit_of_work.commit()


# ---------------------------------------------------------------------------
# Start a master route for a day
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StartMasterRouteCommand(Command):
    master_route_id: uuid.UUID
    route_day: date
    #: None = the master route's suggested driver / van.
    driver_id: uuid.UUID | None = None
    vehicle_id: uuid.UUID | None = None
    #: None = the master route's cutoff time on `route_day`, else the agency's.
    cutoff_at: datetime | None = None
    created_by: uuid.UUID | None = None


class StartMasterRouteUseCase:
    """Make the day's trip from a master route. The trip copies the master
    route's road and rules; the crew and cutoff are the day's."""

    def __init__(self, masters: MasterRouteRepository, create: CreateRouteUseCase) -> None:
        self._masters = masters
        self._create = create

    async def execute(
        self, command: StartMasterRouteCommand, *, now: datetime | None = None
    ) -> Route:
        now = now or datetime.now(UTC)
        master = await _get(self._masters, command.master_route_id)
        if not master.is_active:
            msg = "This master route is switched off. Switch it on to start it."
            raise ValidationError(msg, errors={"master_route_id": [msg]})
        driver_id = command.driver_id or master.default_driver_id
        vehicle_id = command.vehicle_id or master.default_vehicle_id
        errors: dict[str, list[str]] = {}
        if driver_id is None:
            errors["driver_id"] = ["Choose a driver for this trip."]
        if vehicle_id is None:
            errors["vehicle_id"] = ["Choose a van for this trip."]
        if errors or driver_id is None or vehicle_id is None:
            msg = "A trip needs a driver and a van."
            raise ValidationError(msg, errors=errors)
        return await self._create.execute(
            CreateRouteCommand(
                tenant_id=master.tenant_id,
                branch_id=master.branch_id,
                driver_id=driver_id,
                vehicle_id=vehicle_id,
                route_day=command.route_day,
                start=master.start,
                end=master.end,
                via_points=master.via_points,
                corridor_km=master.corridor_km,
                cutoff_at=command.cutoff_at or _cutoff_on(master, command.route_day, now),
                covered_pincodes=master.covered_pincodes,
                master_route_id=master.id,
                path=master.path or None,
                created_by=command.created_by,
            ),
            now=now,
        )


def _cutoff_on(master: MasterRoute, day: date, now: datetime) -> datetime | None:
    """The master route's cutoff time on `day`; None when it has none or it has
    already passed (the trip then takes the agency's default, or none)."""
    if master.cutoff_time is None:
        return None
    at = datetime.combine(day, master.cutoff_time, IST)
    return at if at > now else None


# ---------------------------------------------------------------------------
# Read
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MasterRouteSummary:
    master: MasterRoute
    member_count: int
    #: Trips of this master route (not cancelled) on the day asked about.
    trips_on_day: int


@dataclass(frozen=True, slots=True)
class MasterRouteDetail:
    summary: MasterRouteSummary
    members: Sequence[MasterRouteMember]


class ListMasterRoutesUseCase:
    def __init__(self, masters: MasterRouteRepository) -> None:
        self._masters = masters

    async def execute(
        self,
        *,
        day: date | None = None,
        branch_id: uuid.UUID | None = None,
        active: bool | None = None,
        now: datetime | None = None,
    ) -> list[MasterRouteSummary]:
        day = day or business_day(now or datetime.now(UTC))
        masters = await self._masters.list_master_routes(branch_id=branch_id, active=active)
        ids = [m.id for m in masters]
        members = await self._masters.member_counts(ids)
        trips = await self._masters.trip_counts_on(ids, day)
        return [MasterRouteSummary(m, members.get(m.id, 0), trips.get(m.id, 0)) for m in masters]


class GetMasterRouteUseCase:
    def __init__(self, masters: MasterRouteRepository) -> None:
        self._masters = masters

    async def execute(
        self, master_route_id: uuid.UUID, *, day: date | None = None, now: datetime | None = None
    ) -> MasterRouteDetail:
        master = await _get(self._masters, master_route_id)
        day = day or business_day(now or datetime.now(UTC))
        members = await self._masters.list_members(master.id)
        trips = await self._masters.trip_counts_on([master.id], day)
        return MasterRouteDetail(
            MasterRouteSummary(master, len(members), trips.get(master.id, 0)), members
        )


async def _commit_summary(
    masters: MasterRouteRepository, unit_of_work: UnitOfWork, master: MasterRoute
) -> MasterRouteSummary:
    """Read how the route looks in the list, then commit (see `commit_with_members`)."""
    members = await masters.list_members(master.id)
    trips = await masters.trip_counts_on([master.id], business_day(datetime.now(UTC)))
    summary = MasterRouteSummary(master, len(members), trips.get(master.id, 0))
    await unit_of_work.commit()
    return summary


async def _get(masters: MasterRouteRepository, master_route_id: uuid.UUID) -> MasterRoute:
    master = await masters.get_by_id(master_route_id)
    if master is None:
        msg = f"No master route visible with id {master_route_id}."
        raise NotFoundError(msg, master_route_id=str(master_route_id))
    return master
