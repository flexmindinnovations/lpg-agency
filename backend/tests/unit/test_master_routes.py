"""Master routes (feature 82, ADR-084): the aggregate's rules and the use cases
that keep them, add standing customers, and start one for a day. The SQL side is
covered by `tests/integration/test_master_route_persistence.py`."""

# ruff: noqa: ARG002 - the fakes take the port's arguments and ignore some of them

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time
from typing import TYPE_CHECKING, Any, cast

import pytest

from lpg.application.common.errors import ConflictError, NotFoundError, ValidationError
from lpg.application.delivery.master_routes import (
    AddMasterRouteMembersCommand,
    AddMasterRouteMembersUseCase,
    CreateMasterRouteCommand,
    CreateMasterRouteUseCase,
    DeleteMasterRouteUseCase,
    FindCustomerAddressesUseCase,
    GetMasterRouteUseCase,
    ListMasterRoutesUseCase,
    MasterRouteDetails,
    RemoveMasterRouteMemberUseCase,
    SetMasterRouteActiveUseCase,
    StartMasterRouteCommand,
    StartMasterRouteUseCase,
    UpdateMasterRouteCommand,
    UpdateMasterRouteUseCase,
)
from lpg.application.delivery.ports import MasterRouteMember
from lpg.domain.common.base import InvariantViolation
from lpg.domain.delivery.master_route import MasterRoute
from lpg.domain.delivery.route_plan import GeoPoint

if TYPE_CHECKING:
    from lpg.application.delivery.route_management import CreateRouteCommand

TENANT = uuid.uuid4()
BRANCH = uuid.uuid4()
START = GeoPoint(18.52, 73.85, "Pune godown")
END = GeoPoint(18.75, 73.40, "Lonavala")
NOW = datetime(2026, 12, 15, 4, 0, tzinfo=UTC)  # 09:30 in India
DAY = date(2026, 12, 16)


def _master(**kwargs: Any) -> MasterRoute:
    defaults: dict[str, Any] = {
        "master_route_id": uuid.uuid4(),
        "tenant_id": TENANT,
        "branch_id": BRANCH,
        "name": "Pune - Lonavala",
        "start": START,
        "end": END,
    }
    defaults.update(kwargs)
    return MasterRoute(**defaults)


def _details(**kwargs: Any) -> MasterRouteDetails:
    defaults: dict[str, Any] = {"name": "Pune - Lonavala", "start": START, "end": END}
    defaults.update(kwargs)
    return MasterRouteDetails(**defaults)


def _member(address_id: uuid.UUID | None = None, customer_id: uuid.UUID | None = None) -> Any:
    return MasterRouteMember(
        address_id=address_id or uuid.uuid4(),
        customer_id=customer_id or uuid.uuid4(),
        customer_name="Asha Gas Stores",
        phone_number="9000000000",
        line_1="12 Market Road",
        area="Talegaon",
        city="Pune",
        pincode="410507",
    )


class FakeMasters:
    """In-memory `MasterRouteRepository`."""

    def __init__(self) -> None:
        self.masters: dict[uuid.UUID, MasterRoute] = {}
        self.addresses: dict[uuid.UUID, MasterRouteMember] = {}
        self.members: dict[uuid.UUID, uuid.UUID] = {}  # address -> master
        self.trips: dict[uuid.UUID, int] = {}  # master -> trips ever started

    def next_id(self) -> uuid.UUID:
        return uuid.uuid4()

    async def save(self, master: MasterRoute) -> None:
        self.masters[master.id] = master

    async def get_by_id(self, master_route_id: uuid.UUID) -> MasterRoute | None:
        return self.masters.get(master_route_id)

    async def list_master_routes(
        self, *, branch_id: uuid.UUID | None = None, active: bool | None = None
    ) -> list[MasterRoute]:
        return [
            m
            for m in self.masters.values()
            if (branch_id is None or m.branch_id == branch_id)
            and (active is None or m.is_active == active)
        ]

    async def name_is_taken(self, name: str, *, except_id: uuid.UUID | None = None) -> bool:
        return any(
            m.name.lower() == name.strip().lower() and m.id != except_id
            for m in self.masters.values()
        )

    async def member_counts(self, master_route_ids: Any) -> dict[uuid.UUID, int]:
        return {i: sum(1 for m in self.members.values() if m == i) for i in master_route_ids}

    async def trip_counts_on(self, master_route_ids: Any, day: date) -> dict[uuid.UUID, int]:
        return {}

    async def trip_count(self, master_route_id: uuid.UUID) -> int:
        return self.trips.get(master_route_id, 0)

    async def delete(self, master_route_id: uuid.UUID) -> None:
        self.masters.pop(master_route_id, None)
        self.members = {a: m for a, m in self.members.items() if m != master_route_id}

    async def list_members(self, master_route_id: uuid.UUID) -> list[MasterRouteMember]:
        return [self.addresses[a] for a, m in self.members.items() if m == master_route_id]

    async def find_addresses(self, address_ids: Any) -> list[MasterRouteMember]:
        return [self.addresses[a] for a in address_ids if a in self.addresses]

    async def customer_addresses(self, customer_id: uuid.UUID) -> list[MasterRouteMember]:
        return [a for a in self.addresses.values() if a.customer_id == customer_id]

    async def masters_of_addresses(self, address_ids: Any) -> dict[uuid.UUID, uuid.UUID]:
        return {a: self.members[a] for a in address_ids if a in self.members}

    async def add_members(
        self, master_route_id: uuid.UUID, tenant_id: uuid.UUID, address_ids: Any, *, added_by: Any
    ) -> None:
        for address_id in address_ids:
            self.members[address_id] = master_route_id

    async def remove_member(self, master_route_id: uuid.UUID, address_id: uuid.UUID) -> bool:
        if self.members.get(address_id) != master_route_id:
            return False
        del self.members[address_id]
        return True

    async def master_route_of_address(self, address_id: uuid.UUID) -> uuid.UUID | None:
        return self.members.get(address_id)

    def add_address(self, member: MasterRouteMember) -> MasterRouteMember:
        self.addresses[member.address_id] = member
        return member


class FakeCrew:
    """Stands in for both `DriverRepository` and `VehicleRepository`."""

    def __init__(self, known: set[uuid.UUID] | None = None) -> None:
        self.known = known

    async def get_by_id(self, entity_id: uuid.UUID) -> object | None:
        return object() if self.known is None or entity_id in self.known else None


class FakeUnitOfWork:
    def __init__(self) -> None:
        self.commits = 0

    async def commit(self) -> None:
        self.commits += 1


class FakePaths:
    def __init__(self, line: list[GeoPoint] | None) -> None:
        self.line = line
        self.calls = 0

    async def path(self, points: Any) -> list[GeoPoint] | None:
        self.calls += 1
        return self.line


class FakeCreateRoute:
    def __init__(self) -> None:
        self.command: CreateRouteCommand | None = None

    async def execute(self, command: CreateRouteCommand, *, now: datetime) -> str:
        self.command = command
        return "a trip"


def _create_use_case(
    masters: FakeMasters,
    *,
    crew: FakeCrew | None = None,
    paths: FakePaths | None = None,
    uow: FakeUnitOfWork | None = None,
) -> CreateMasterRouteUseCase:
    crew = crew or FakeCrew()
    return CreateMasterRouteUseCase(
        cast("Any", masters),
        cast("Any", crew),
        cast("Any", crew),
        cast("Any", uow or FakeUnitOfWork()),
        path_port=cast("Any", paths),
    )


# ---------------------------------------------------------------------------
# The aggregate
# ---------------------------------------------------------------------------


class TestMasterRoute:
    def test_a_name_is_trimmed_and_required(self) -> None:
        assert _master(name="  Pune - Lonavala  ").name == "Pune - Lonavala"
        with pytest.raises(InvariantViolation):
            _master(name="   ")

    def test_a_name_has_a_length_limit(self) -> None:
        with pytest.raises(InvariantViolation):
            _master(name="x" * 121)

    @pytest.mark.parametrize("corridor", [0, -1, 25.1])
    def test_the_corridor_must_be_more_than_zero_and_at_most_25_km(self, corridor: float) -> None:
        with pytest.raises(InvariantViolation):
            _master(corridor_km=corridor)

    def test_a_pincode_must_be_six_digits(self) -> None:
        with pytest.raises(InvariantViolation):
            _master(covered_pincodes=["41100"])
        assert _master(covered_pincodes=["411001"]).covered_pincodes == {"411001"}

    def test_a_path_needs_two_points(self) -> None:
        with pytest.raises(InvariantViolation):
            _master(path=[START])

    def test_it_can_be_switched_off_and_on_and_stays_after_an_edit(self) -> None:
        master = _master()
        master.deactivate()
        master.update(
            name="New name",
            start=START,
            end=END,
            via_points=(),
            path=(),
            corridor_km=5,
            covered_pincodes=(),
            cutoff_time=time(9, 0),
            default_driver_id=None,
            default_vehicle_id=None,
        )
        assert (master.name, master.corridor_km, master.is_active) == ("New name", 5, False)
        master.activate()
        assert master.is_active


# ---------------------------------------------------------------------------
# Keep a master route
# ---------------------------------------------------------------------------


class TestCreateAndUpdate:
    async def test_it_is_saved_with_the_drawn_road_and_the_default_corridor(self) -> None:
        masters, uow = FakeMasters(), FakeUnitOfWork()
        line = [START, GeoPoint(18.6, 73.7), END]

        master = (
            await _create_use_case(masters, paths=FakePaths(line), uow=uow).execute(
                CreateMasterRouteCommand(tenant_id=TENANT, branch_id=BRANCH, details=_details())
            )
        ).master

        assert masters.masters[master.id] is master
        assert master.path == tuple(line)
        assert master.corridor_km == 3.0
        assert uow.commits == 1

    async def test_it_is_saved_on_the_straight_line_when_no_road_could_be_drawn(self) -> None:
        masters = FakeMasters()
        master = (
            await _create_use_case(masters, paths=FakePaths(None)).execute(
                CreateMasterRouteCommand(tenant_id=TENANT, branch_id=BRANCH, details=_details())
            )
        ).master
        assert master.path == ()

    async def test_two_master_routes_cannot_share_a_name_even_in_other_case(self) -> None:
        masters = FakeMasters()
        use_case = _create_use_case(masters)
        await use_case.execute(
            CreateMasterRouteCommand(tenant_id=TENANT, branch_id=BRANCH, details=_details())
        )
        with pytest.raises(ValidationError) as caught:
            await use_case.execute(
                CreateMasterRouteCommand(
                    tenant_id=TENANT, branch_id=BRANCH, details=_details(name="PUNE - LONAVALA")
                )
            )
        assert "name" in caught.value.errors

    async def test_a_suggested_driver_that_does_not_exist_is_refused(self) -> None:
        masters = FakeMasters()
        use_case = _create_use_case(masters, crew=FakeCrew(known=set()))
        with pytest.raises(NotFoundError):
            await use_case.execute(
                CreateMasterRouteCommand(
                    tenant_id=TENANT,
                    branch_id=BRANCH,
                    details=_details(default_driver_id=uuid.uuid4()),
                )
            )
        assert masters.masters == {}

    async def test_an_edit_keeps_the_road_when_only_the_rules_change(self) -> None:
        masters, paths = FakeMasters(), FakePaths([START, END])
        master = (
            await _create_use_case(masters, paths=paths).execute(
                CreateMasterRouteCommand(tenant_id=TENANT, branch_id=BRANCH, details=_details())
            )
        ).master
        crew = FakeCrew()
        update = UpdateMasterRouteUseCase(
            cast("Any", masters),
            cast("Any", crew),
            cast("Any", crew),
            cast("Any", FakeUnitOfWork()),
            path_port=cast("Any", paths),
        )

        await update.execute(
            UpdateMasterRouteCommand(
                master_route_id=master.id,
                details=_details(covered_pincodes=frozenset({"410507"}), corridor_km=6),
            )
        )
        assert paths.calls == 1  # drawn on create only
        assert master.covered_pincodes == {"410507"}

        await update.execute(_update_command(master.id, end=GeoPoint(18.9, 73.2, "Khopoli")))
        assert paths.calls == 2  # the end moved, so the road is drawn again

    async def test_editing_does_not_clash_with_its_own_name(self) -> None:
        masters = FakeMasters()
        master = (
            await _create_use_case(masters).execute(
                CreateMasterRouteCommand(tenant_id=TENANT, branch_id=BRANCH, details=_details())
            )
        ).master
        crew = FakeCrew()
        await UpdateMasterRouteUseCase(
            cast("Any", masters),
            cast("Any", crew),
            cast("Any", crew),
            cast("Any", FakeUnitOfWork()),
        ).execute(UpdateMasterRouteCommand(master_route_id=master.id, details=_details()))

    async def test_a_missing_master_route_is_not_found(self) -> None:
        crew = FakeCrew()
        with pytest.raises(NotFoundError):
            await UpdateMasterRouteUseCase(
                cast("Any", FakeMasters()),
                cast("Any", crew),
                cast("Any", crew),
                cast("Any", FakeUnitOfWork()),
            ).execute(UpdateMasterRouteCommand(master_route_id=uuid.uuid4(), details=_details()))

    async def test_it_is_switched_off_and_on(self) -> None:
        masters, uow = FakeMasters(), FakeUnitOfWork()
        master = _master()
        await masters.save(master)
        use_case = SetMasterRouteActiveUseCase(cast("Any", masters), cast("Any", uow))

        assert (await use_case.execute(master.id, active=False)).master.is_active is False
        assert (await use_case.execute(master.id, active=True)).master.is_active is True


def _update_command(master_route_id: uuid.UUID, **changes: Any) -> Any:
    return UpdateMasterRouteCommand(master_route_id=master_route_id, details=_details(**changes))


# ---------------------------------------------------------------------------
# Standing customers
# ---------------------------------------------------------------------------


def _update_use_case(masters: FakeMasters, uow: FakeUnitOfWork | None = None) -> Any:
    crew = FakeCrew()
    return UpdateMasterRouteUseCase(
        cast("Any", masters),
        cast("Any", crew),
        cast("Any", crew),
        cast("Any", uow or FakeUnitOfWork()),
    )


class TestDeleting:
    async def test_a_master_route_with_no_trips_is_deleted_with_its_customers(self) -> None:
        masters, uow = FakeMasters(), FakeUnitOfWork()
        a = masters.add_address(_member())
        master = (
            await _create_use_case(masters).execute(_create(address_ids=(a.address_id,)))
        ).master

        await DeleteMasterRouteUseCase(cast("Any", masters), cast("Any", uow)).execute(master.id)

        assert master.id not in masters.masters
        assert masters.members == {}
        assert uow.commits == 1

    async def test_a_master_route_with_trips_cannot_be_deleted(self) -> None:
        masters, uow = FakeMasters(), FakeUnitOfWork()
        master = (await _create_use_case(masters).execute(_create())).master
        masters.trips[master.id] = 2

        with pytest.raises(ConflictError, match="2 trips started from it") as raised:
            await DeleteMasterRouteUseCase(cast("Any", masters), cast("Any", uow)).execute(
                master.id
            )

        assert master.name in str(raised.value)
        assert master.id in masters.masters
        assert uow.commits == 0

    async def test_a_master_route_that_is_not_there_is_not_found(self) -> None:
        with pytest.raises(NotFoundError):
            await DeleteMasterRouteUseCase(
                cast("Any", FakeMasters()), cast("Any", FakeUnitOfWork())
            ).execute(uuid.uuid4())


class _NoReadsAfterCommit(FakeMasters):
    """After the commit the tenant is no longer set on the connection and
    row-level security hides every row, so nothing may be read from then on."""

    def __init__(self, uow: FakeUnitOfWork) -> None:
        super().__init__()
        self._uow = uow

    def _check(self) -> None:
        assert self._uow.commits == 0, "read after the commit: row-level security would hide it"

    async def get_by_id(self, master_route_id: uuid.UUID) -> MasterRoute | None:
        self._check()
        return await super().get_by_id(master_route_id)

    async def list_members(self, master_route_id: uuid.UUID) -> list[MasterRouteMember]:
        self._check()
        return await super().list_members(master_route_id)

    async def trip_counts_on(self, master_route_ids: Any, day: date) -> dict[uuid.UUID, int]:
        self._check()
        return await super().trip_counts_on(master_route_ids, day)


def _create(**kwargs: Any) -> CreateMasterRouteCommand:
    return CreateMasterRouteCommand(
        tenant_id=TENANT, branch_id=BRANCH, details=_details(), **kwargs
    )


class TestTheAnswerIsReadBeforeTheCommit:
    async def test_create_answers_with_its_customer_count(self) -> None:
        uow = FakeUnitOfWork()
        masters = _NoReadsAfterCommit(uow)
        a = masters.add_address(_member())

        summary = await _create_use_case(masters, uow=uow).execute(
            CreateMasterRouteCommand(
                tenant_id=TENANT, branch_id=BRANCH, details=_details(), address_ids=(a.address_id,)
            )
        )

        assert summary.member_count == 1
        assert uow.commits == 1

    async def test_update_answers_with_its_customer_count(self) -> None:
        uow = FakeUnitOfWork()
        masters = _NoReadsAfterCommit(uow)
        a = masters.add_address(_member())
        master = (
            await _create_use_case(masters).execute(_create(address_ids=(a.address_id,)))
        ).master
        uow.commits = 0

        summary = await _update_use_case(masters, uow=uow).execute(
            UpdateMasterRouteCommand(
                master_route_id=master.id, details=_details(name="Renamed"), address_ids=()
            )
        )

        assert summary.master.name == "Renamed"
        assert summary.member_count == 0

    async def test_switching_off_answers_without_reading_again(self) -> None:
        uow = FakeUnitOfWork()
        masters = _NoReadsAfterCommit(uow)
        master = (await _create_use_case(masters).execute(_create())).master
        uow.commits = 0

        summary = await SetMasterRouteActiveUseCase(cast("Any", masters), cast("Any", uow)).execute(
            master.id, active=False
        )

        assert summary.master.is_active is False


class TestSavingCustomersWithTheRoute:
    async def test_a_new_master_route_takes_its_customers_in_one_save(self) -> None:
        masters, uow = FakeMasters(), FakeUnitOfWork()
        a = masters.add_address(_member())
        b = masters.add_address(_member())

        master = (
            await _create_use_case(masters, uow=uow).execute(
                CreateMasterRouteCommand(
                    tenant_id=TENANT,
                    branch_id=BRANCH,
                    details=_details(),
                    address_ids=(a.address_id, b.address_id),
                )
            )
        ).master

        assert masters.members == {a.address_id: master.id, b.address_id: master.id}
        assert uow.commits == 1

    async def test_a_new_master_route_with_no_customer_list_has_none(self) -> None:
        masters = FakeMasters()

        await _create_use_case(masters).execute(
            CreateMasterRouteCommand(tenant_id=TENANT, branch_id=BRANCH, details=_details())
        )

        assert masters.members == {}

    async def test_an_address_on_another_master_route_stops_the_save_with_its_name(self) -> None:
        masters, uow = FakeMasters(), FakeUnitOfWork()
        other = _master(name="Hadapsar run")
        await masters.save(other)
        taken = masters.add_address(_member())
        masters.members[taken.address_id] = other.id

        with pytest.raises(ConflictError, match="Hadapsar run"):
            await _create_use_case(masters, uow=uow).execute(
                CreateMasterRouteCommand(
                    tenant_id=TENANT,
                    branch_id=BRANCH,
                    details=_details(),
                    address_ids=(taken.address_id,),
                )
            )

        assert uow.commits == 0

    async def test_an_unknown_address_stops_the_save(self) -> None:
        masters, uow = FakeMasters(), FakeUnitOfWork()

        with pytest.raises(NotFoundError):
            await _create_use_case(masters, uow=uow).execute(
                CreateMasterRouteCommand(
                    tenant_id=TENANT,
                    branch_id=BRANCH,
                    details=_details(),
                    address_ids=(uuid.uuid4(),),
                )
            )

        assert uow.commits == 0

    async def test_an_edit_sets_exactly_the_customers_given(self) -> None:
        masters = FakeMasters()
        master = _master()
        await masters.save(master)
        keep = masters.add_address(_member())
        drop = masters.add_address(_member())
        new = masters.add_address(_member())
        masters.members.update({keep.address_id: master.id, drop.address_id: master.id})

        await _update_use_case(masters).execute(
            UpdateMasterRouteCommand(
                master_route_id=master.id,
                details=_details(),
                address_ids=(keep.address_id, new.address_id),
            )
        )

        assert masters.members == {keep.address_id: master.id, new.address_id: master.id}

    async def test_an_edit_with_no_customer_list_leaves_the_customers_alone(self) -> None:
        masters = FakeMasters()
        master = _master()
        await masters.save(master)
        riding = masters.add_address(_member())
        masters.members[riding.address_id] = master.id

        await _update_use_case(masters).execute(
            UpdateMasterRouteCommand(master_route_id=master.id, details=_details())
        )

        assert masters.members == {riding.address_id: master.id}

    async def test_an_edit_with_an_empty_list_takes_every_customer_off(self) -> None:
        masters = FakeMasters()
        master = _master()
        await masters.save(master)
        riding = masters.add_address(_member())
        masters.members[riding.address_id] = master.id

        await _update_use_case(masters).execute(
            UpdateMasterRouteCommand(master_route_id=master.id, details=_details(), address_ids=())
        )

        assert masters.members == {}


class TestFindCustomerAddresses:
    async def test_it_lists_the_addresses_of_the_customers_and_the_ones_asked_for_once_each(
        self,
    ) -> None:
        masters = FakeMasters()
        customer = uuid.uuid4()
        a = masters.add_address(_member(customer_id=customer))
        b = masters.add_address(_member(customer_id=customer))
        c = masters.add_address(_member())
        masters.add_address(_member())  # not asked for

        found = await FindCustomerAddressesUseCase(cast("Any", masters)).execute(
            address_ids=[c.address_id, a.address_id], customer_ids=[customer]
        )

        assert [m.address_id for m in found] == [c.address_id, a.address_id, b.address_id]

    async def test_asking_for_nothing_finds_nothing(self) -> None:
        found = await FindCustomerAddressesUseCase(cast("Any", FakeMasters())).execute()

        assert found == []


class TestLandmarks:
    LANDMARK = GeoPoint(None, None, "Kondhwa, Pune")

    async def test_a_route_can_start_at_a_landmark_and_no_road_is_drawn(self) -> None:
        masters = FakeMasters()
        paths = FakePaths([START, END])

        master = (
            await _create_use_case(masters, paths=paths).execute(
                CreateMasterRouteCommand(
                    tenant_id=TENANT, branch_id=BRANCH, details=_details(start=self.LANDMARK)
                )
            )
        ).master

        assert master.start == self.LANDMARK
        assert master.path == ()
        assert paths.calls == 0

    async def test_its_trip_starts_from_the_landmark_too(self) -> None:
        masters = FakeMasters()
        master = _master(start=self.LANDMARK)
        await masters.save(master)
        create = FakeCreateRoute()

        await StartMasterRouteUseCase(cast("Any", masters), cast("Any", create)).execute(
            StartMasterRouteCommand(
                master_route_id=master.id,
                route_day=DAY,
                driver_id=uuid.uuid4(),
                vehicle_id=uuid.uuid4(),
            ),
            now=NOW,
        )

        assert create.command is not None
        assert create.command.start == self.LANDMARK


class TestMembers:
    async def test_every_address_of_a_customer_is_added(self) -> None:
        masters, uow = FakeMasters(), FakeUnitOfWork()
        master = _master()
        await masters.save(master)
        customer = uuid.uuid4()
        a = masters.add_address(_member(customer_id=customer))
        b = masters.add_address(_member(customer_id=customer))
        masters.add_address(_member())  # someone else's

        added = await AddMasterRouteMembersUseCase(cast("Any", masters), cast("Any", uow)).execute(
            AddMasterRouteMembersCommand(
                master_route_id=master.id, tenant_id=TENANT, customer_id=customer
            )
        )

        assert {m.address_id for m in added} == {a.address_id, b.address_id}
        assert masters.members == {a.address_id: master.id, b.address_id: master.id}
        assert uow.commits == 1

    async def test_only_the_chosen_addresses_of_a_customer_are_added(self) -> None:
        masters = FakeMasters()
        master = _master()
        await masters.save(master)
        customer = uuid.uuid4()
        a = masters.add_address(_member(customer_id=customer))
        masters.add_address(_member(customer_id=customer))

        await AddMasterRouteMembersUseCase(
            cast("Any", masters), cast("Any", FakeUnitOfWork())
        ).execute(
            AddMasterRouteMembersCommand(
                master_route_id=master.id,
                tenant_id=TENANT,
                customer_id=customer,
                address_ids=(a.address_id,),
            )
        )

        assert list(masters.members) == [a.address_id]

    async def test_an_address_on_another_master_route_is_refused_and_nothing_is_added(self) -> None:
        masters = FakeMasters()
        mine, other = _master(), _master(name="Pune - Satara")
        await masters.save(mine)
        await masters.save(other)
        taken = masters.add_address(_member())
        free = masters.add_address(_member())
        masters.members[taken.address_id] = other.id

        with pytest.raises(ConflictError) as caught:
            await AddMasterRouteMembersUseCase(
                cast("Any", masters), cast("Any", FakeUnitOfWork())
            ).execute(
                AddMasterRouteMembersCommand(
                    master_route_id=mine.id,
                    tenant_id=TENANT,
                    address_ids=(taken.address_id, free.address_id),
                )
            )

        assert "Pune - Satara" in str(caught.value)
        assert masters.members == {taken.address_id: other.id}

    async def test_adding_an_address_already_on_this_master_route_changes_nothing(self) -> None:
        masters = FakeMasters()
        master = _master()
        await masters.save(master)
        address = masters.add_address(_member())
        masters.members[address.address_id] = master.id

        added = await AddMasterRouteMembersUseCase(
            cast("Any", masters), cast("Any", FakeUnitOfWork())
        ).execute(
            AddMasterRouteMembersCommand(
                master_route_id=master.id, tenant_id=TENANT, address_ids=(address.address_id,)
            )
        )

        assert added == []

    async def test_an_unknown_address_is_not_found(self) -> None:
        masters = FakeMasters()
        master = _master()
        await masters.save(master)
        with pytest.raises(NotFoundError):
            await AddMasterRouteMembersUseCase(
                cast("Any", masters), cast("Any", FakeUnitOfWork())
            ).execute(
                AddMasterRouteMembersCommand(
                    master_route_id=master.id, tenant_id=TENANT, address_ids=(uuid.uuid4(),)
                )
            )

    async def test_a_member_can_be_removed_once(self) -> None:
        masters, uow = FakeMasters(), FakeUnitOfWork()
        master = _master()
        await masters.save(master)
        address = masters.add_address(_member())
        masters.members[address.address_id] = master.id
        use_case = RemoveMasterRouteMemberUseCase(cast("Any", masters), cast("Any", uow))

        await use_case.execute(master.id, address.address_id)
        assert masters.members == {}
        with pytest.raises(NotFoundError):
            await use_case.execute(master.id, address.address_id)


# ---------------------------------------------------------------------------
# Start a master route for a day
# ---------------------------------------------------------------------------


class TestStart:
    def _start(self, masters: FakeMasters) -> tuple[StartMasterRouteUseCase, FakeCreateRoute]:
        create = FakeCreateRoute()
        return StartMasterRouteUseCase(cast("Any", masters), cast("Any", create)), create

    async def test_the_trip_copies_the_road_and_rules_and_takes_the_suggested_crew(self) -> None:
        masters = FakeMasters()
        driver, van = uuid.uuid4(), uuid.uuid4()
        master = _master(
            path=[START, END],
            via_points=[GeoPoint(18.6, 73.7)],
            corridor_km=4,
            covered_pincodes=["410507"],
            cutoff_time=time(10, 0),
            default_driver_id=driver,
            default_vehicle_id=van,
        )
        await masters.save(master)
        use_case, create = self._start(masters)

        await use_case.execute(
            StartMasterRouteCommand(master_route_id=master.id, route_day=DAY), now=NOW
        )

        command = create.command
        assert command is not None
        assert (command.master_route_id, command.branch_id) == (master.id, BRANCH)
        assert (command.driver_id, command.vehicle_id) == (driver, van)
        assert (command.start, command.end) == (START, END)
        assert command.via_points == master.via_points
        assert command.corridor_km == 4
        assert command.covered_pincodes == {"410507"}
        assert command.path == (START, END)
        # 10:00 India time on the day
        assert command.cutoff_at == datetime(2026, 12, 16, 4, 30, tzinfo=UTC)

    async def test_the_days_crew_and_cutoff_replace_the_suggestions(self) -> None:
        masters = FakeMasters()
        master = _master(
            default_driver_id=uuid.uuid4(),
            default_vehicle_id=uuid.uuid4(),
            cutoff_time=time(10, 0),
        )
        await masters.save(master)
        use_case, create = self._start(masters)
        driver, van = uuid.uuid4(), uuid.uuid4()
        cutoff = datetime(2026, 12, 16, 3, 0, tzinfo=UTC)

        await use_case.execute(
            StartMasterRouteCommand(
                master_route_id=master.id,
                route_day=DAY,
                driver_id=driver,
                vehicle_id=van,
                cutoff_at=cutoff,
            ),
            now=NOW,
        )

        assert create.command is not None
        assert (create.command.driver_id, create.command.vehicle_id) == (driver, van)
        assert create.command.cutoff_at == cutoff

    async def test_without_a_driver_or_a_van_it_says_which_is_missing(self) -> None:
        masters = FakeMasters()
        master = _master(default_driver_id=uuid.uuid4())
        await masters.save(master)
        use_case, create = self._start(masters)

        with pytest.raises(ValidationError) as caught:
            await use_case.execute(
                StartMasterRouteCommand(master_route_id=master.id, route_day=DAY), now=NOW
            )

        assert set(caught.value.errors) == {"vehicle_id"}
        assert create.command is None

    async def test_a_switched_off_master_route_cannot_be_started(self) -> None:
        masters = FakeMasters()
        master = _master(
            default_driver_id=uuid.uuid4(), default_vehicle_id=uuid.uuid4(), is_active=False
        )
        await masters.save(master)
        use_case, create = self._start(masters)

        with pytest.raises(ValidationError):
            await use_case.execute(
                StartMasterRouteCommand(master_route_id=master.id, route_day=DAY), now=NOW
            )
        assert create.command is None

    async def test_a_cutoff_time_already_past_today_leaves_the_cutoff_to_the_default(self) -> None:
        masters = FakeMasters()
        master = _master(
            default_driver_id=uuid.uuid4(),
            default_vehicle_id=uuid.uuid4(),
            cutoff_time=time(9, 0),  # 09:00 India time; NOW is 09:30 on 15 December
        )
        await masters.save(master)
        use_case, create = self._start(masters)

        await use_case.execute(
            StartMasterRouteCommand(master_route_id=master.id, route_day=date(2026, 12, 15)),
            now=NOW,
        )

        assert create.command is not None
        assert create.command.cutoff_at is None

    async def test_a_master_route_that_does_not_exist_is_not_found(self) -> None:
        use_case, _ = self._start(FakeMasters())
        with pytest.raises(NotFoundError):
            await use_case.execute(
                StartMasterRouteCommand(master_route_id=uuid.uuid4(), route_day=DAY), now=NOW
            )


# ---------------------------------------------------------------------------
# Read
# ---------------------------------------------------------------------------


class TestRead:
    async def test_the_list_carries_member_and_trip_counts(self) -> None:
        masters = FakeMasters()
        master = _master()
        await masters.save(master)
        address = masters.add_address(_member())
        masters.members[address.address_id] = master.id

        (summary,) = await ListMasterRoutesUseCase(cast("Any", masters)).execute(now=NOW)

        assert summary.master is master
        assert (summary.member_count, summary.trips_on_day) == (1, 0)

    async def test_the_list_can_be_limited_to_the_active_ones(self) -> None:
        masters = FakeMasters()
        on, off = _master(), _master(name="Old route", is_active=False)
        await masters.save(on)
        await masters.save(off)

        found = await ListMasterRoutesUseCase(cast("Any", masters)).execute(active=True, now=NOW)

        assert [s.master for s in found] == [on]

    async def test_the_detail_lists_the_standing_customers(self) -> None:
        masters = FakeMasters()
        master = _master()
        await masters.save(master)
        address = masters.add_address(_member())
        masters.members[address.address_id] = master.id

        detail = await GetMasterRouteUseCase(cast("Any", masters)).execute(master.id, now=NOW)

        assert detail.summary.member_count == 1
        assert [m.address_id for m in detail.members] == [address.address_id]
