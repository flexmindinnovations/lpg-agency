"""Master routes (feature 82, ADR-084) against a real PostgreSQL: a master route
and its standing customers survive a save and a load, a trip remembers the
master route it is a run of, an address rides at most one master route, and one
agency cannot see another's (row-level security is the backstop)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from lpg.application.common.tenant import RequestTenantContext
from lpg.domain.delivery.master_route import MasterRoute
from lpg.domain.delivery.route import Route
from lpg.domain.delivery.route_plan import GeoPoint, RoutePlan
from lpg.infrastructure.persistence.database import Database
from lpg.infrastructure.persistence.repositories.master_route import (
    SqlAlchemyMasterRouteRepository,
)
from lpg.infrastructure.persistence.repositories.route import SqlAlchemyRouteRepository
from lpg.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from sqlalchemy.ext.asyncio import AsyncEngine

    from lpg.config.settings import Settings

pytestmark = pytest.mark.integration

START = GeoPoint(18.5204, 73.8567, "Pune godown")
END = GeoPoint(18.75, 73.4, "Lonavala")


@pytest.fixture
async def database(
    integration_settings: Settings, postgres_available: bool
) -> AsyncIterator[Database]:
    if not postgres_available:
        pytest.skip("PostgreSQL is not reachable — start it with ./scripts/dev-up.sh")
    db = Database(integration_settings)
    db.connect()
    try:
        yield db
    finally:
        await db.disconnect()


class _Agency:
    def __init__(self, **ids: uuid.UUID) -> None:
        self.tenant_id = ids["tenant_id"]
        self.branch_id = ids["branch_id"]
        self.driver_id = ids["driver_id"]
        self.vehicle_id = ids["vehicle_id"]
        self.customer_id = ids["customer_id"]
        self.address_ids = [ids["address_1"], ids["address_2"]]


async def _seed(admin_engine: AsyncEngine) -> _Agency:
    """A tenant with a branch, a driver, a vehicle and a customer with two addresses."""
    suffix = uuid.uuid4().hex[:10]
    async with admin_engine.begin() as conn:

        async def one(sql: str, **params: object) -> uuid.UUID:
            return uuid.UUID(str((await conn.execute(text(sql), params)).scalar_one()))

        tenant_id = await one(
            "INSERT INTO tenant.tenant (id, name, slug, primary_contact_email) "
            "VALUES (gen_random_uuid(), 'Master Route Co', :slug, 'ops@example.com') RETURNING id",
            slug=f"master-route-{suffix}",
        )
        branch_id = await one(
            "INSERT INTO tenant.branch (id, tenant_id, name) "
            "VALUES (gen_random_uuid(), :t, 'Main') RETURNING id",
            t=tenant_id,
        )
        employee_id = await one(
            "INSERT INTO tenant.employee (id, tenant_id, branch_id, employee_code, "
            "first_name, last_name, phone_number, role, status) "
            "VALUES (gen_random_uuid(), :t, :b, :code, 'Ravi', 'K', '9000000000', "
            "'driver', 'active') RETURNING id",
            t=tenant_id,
            b=branch_id,
            code=f"E{suffix}",
        )
        driver_id = await one(
            "INSERT INTO delivery.driver (id, tenant_id, branch_id, license_number, employee_id) "
            "VALUES (gen_random_uuid(), :t, :b, :lic, :e) RETURNING id",
            t=tenant_id,
            b=branch_id,
            lic=f"L{suffix}",
            e=employee_id,
        )
        vehicle_id = await one(
            "INSERT INTO delivery.vehicle (id, tenant_id, branch_id, registration_number, "
            "make, model, capacity_units) "
            "VALUES (gen_random_uuid(), :t, :b, :reg, 'Tata', 'Ace', 60) RETURNING id",
            t=tenant_id,
            b=branch_id,
            reg=f"MH12{suffix}",
        )
        customer_id = await one(
            "INSERT INTO customer.customer (id, tenant_id, branch_id, full_name, "
            "phone_number, customer_type, status) "
            "VALUES (gen_random_uuid(), :t, :b, 'Asha Gas Stores', :phone, 'domestic', 'active') "
            "RETURNING id",
            t=tenant_id,
            b=branch_id,
            phone=f"9{suffix[:9]}".replace("a", "1").replace("b", "2").replace("c", "3")[:10],
        )
        addresses = [
            await one(
                "INSERT INTO customer.customer_address (id, tenant_id, customer_id, line_1, "
                "city, state, pincode, is_primary) "
                "VALUES (gen_random_uuid(), :t, :c, :line, 'Pune', 'Maharashtra', '410507', :p) "
                "RETURNING id",
                t=tenant_id,
                c=customer_id,
                line=f"{n} Market Road",
                p=n == 1,
            )
            for n in (1, 2)
        ]
    return _Agency(
        tenant_id=tenant_id,
        branch_id=branch_id,
        driver_id=driver_id,
        vehicle_id=vehicle_id,
        customer_id=customer_id,
        address_1=addresses[0],
        address_2=addresses[1],
    )


def _master(agency: _Agency, **kwargs: object) -> MasterRoute:
    defaults: dict[str, object] = {
        "master_route_id": uuid.uuid4(),
        "tenant_id": agency.tenant_id,
        "branch_id": agency.branch_id,
        "name": f"Pune - Lonavala {uuid.uuid4().hex[:6]}",
        "start": START,
        "end": END,
        "via_points": (GeoPoint(18.6, 73.7, "Talegaon"),),
        "path": (GeoPoint(18.5204, 73.8567), GeoPoint(18.6, 73.7), GeoPoint(18.75, 73.4)),
        "corridor_km": 4.5,
        "covered_pincodes": frozenset({"411001", "410405"}),
        "cutoff_time": time(9, 30),
        "default_driver_id": agency.driver_id,
        "default_vehicle_id": agency.vehicle_id,
    }
    defaults.update(kwargs)
    return MasterRoute(**defaults)  # type: ignore[arg-type]


async def _in_tenant(database: Database, tenant_id: uuid.UUID, work: object) -> Any:
    context = RequestTenantContext(tenant_id=tenant_id)
    async for session in database.open_session(tenant_id=tenant_id):
        async with SqlAlchemyUnitOfWork(session, context) as uow:
            result = await work(SqlAlchemyMasterRouteRepository(uow), uow)  # type: ignore[operator]
            await uow.commit()
            return result
    return None


async def _save(database: Database, agency: _Agency, master: MasterRoute) -> None:
    async def work(repo: SqlAlchemyMasterRouteRepository, _uow: object) -> None:
        await repo.save(master)

    await _in_tenant(database, agency.tenant_id, work)


async def _load(
    database: Database, tenant_id: uuid.UUID, master_id: uuid.UUID
) -> MasterRoute | None:
    async def work(repo: SqlAlchemyMasterRouteRepository, _uow: object) -> MasterRoute | None:
        return await repo.get_by_id(master_id)

    loaded: MasterRoute | None = await _in_tenant(database, tenant_id, work)
    return loaded


class TestRoundTrip:
    async def test_a_master_route_comes_back_as_it_went_in(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        agency = await _seed(admin_engine)
        master = _master(agency)
        await _save(database, agency, master)

        loaded = await _load(database, agency.tenant_id, master.id)

        assert loaded is not None
        for field in (
            "name",
            "start",
            "end",
            "via_points",
            "path",
            "corridor_km",
            "covered_pincodes",
            "cutoff_time",
            "default_driver_id",
            "default_vehicle_id",
            "is_active",
            "branch_id",
        ):
            assert getattr(loaded, field) == getattr(master, field), field

    async def test_an_edit_and_switching_off_are_saved(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        agency = await _seed(admin_engine)
        master = _master(agency)
        await _save(database, agency, master)

        loaded = await _load(database, agency.tenant_id, master.id)
        assert loaded is not None
        loaded.update(
            name="Renamed",
            start=START,
            end=END,
            via_points=(),
            path=(),
            corridor_km=7,
            covered_pincodes=(),
            cutoff_time=None,
            default_driver_id=None,
            default_vehicle_id=None,
        )
        loaded.deactivate()
        await _save(database, agency, loaded)

        again = await _load(database, agency.tenant_id, master.id)
        assert again is not None
        assert (again.name, again.corridor_km, again.cutoff_time, again.is_active) == (
            "Renamed",
            7,
            None,
            False,
        )
        assert again.default_driver_id is None
        assert again.via_points == ()

    async def test_the_name_is_unique_within_an_agency_ignoring_case(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        agency = await _seed(admin_engine)
        await _save(database, agency, _master(agency, name="Pune - Satara"))

        async def taken(repo: SqlAlchemyMasterRouteRepository, _uow: object) -> bool:
            return await repo.name_is_taken("PUNE - SATARA")

        assert await _in_tenant(database, agency.tenant_id, taken) is True
        with pytest.raises(IntegrityError):
            await _save(database, agency, _master(agency, name="pune - satara"))


class TestLandmarks:
    """A Start or End typed while place search was down has a name and no pin."""

    async def test_a_master_route_can_start_at_a_landmark(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        agency = await _seed(admin_engine)
        landmark = GeoPoint(None, None, "Kondhwa, Pune")
        master = _master(agency, start=landmark, via_points=(), path=())
        await _save(database, agency, master)

        loaded = await _load(database, agency.tenant_id, master.id)

        assert loaded is not None
        assert loaded.start == landmark
        assert loaded.start.located is False
        assert loaded.end == END

    async def test_a_trip_can_start_at_a_landmark(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        agency = await _seed(admin_engine)
        landmark = GeoPoint(None, None, "Kondhwa, Pune")
        master = _master(agency, start=landmark, via_points=(), path=())
        await _save(database, agency, master)
        route = Route(
            route_id=uuid.uuid4(),
            tenant_id=agency.tenant_id,
            branch_id=agency.branch_id,
            driver_id=agency.driver_id,
            vehicle_id=agency.vehicle_id,
            route_date=datetime(2026, 12, 16, 3, 0, tzinfo=UTC),
            plan=RoutePlan(
                number="RT-20261216-02", start=landmark, end=END, master_route_id=master.id
            ),
        )
        context = RequestTenantContext(tenant_id=agency.tenant_id)
        async for session in database.open_session(tenant_id=agency.tenant_id):
            async with SqlAlchemyUnitOfWork(session, context) as uow:
                await SqlAlchemyRouteRepository(uow).save(route)
                await uow.commit()
        async for session in database.open_session(tenant_id=agency.tenant_id):
            async with SqlAlchemyUnitOfWork(session, context) as uow:
                loaded = await SqlAlchemyRouteRepository(uow).get_by_id(route.id)

        assert loaded is not None
        assert loaded.plan is not None
        assert loaded.plan.start == landmark
        assert loaded.plan.master_route_id == master.id

    async def test_the_database_refuses_a_point_with_neither_a_pin_nor_a_name(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        agency = await _seed(admin_engine)
        master = _master(agency)
        await _save(database, agency, master)

        with pytest.raises(IntegrityError):
            async with admin_engine.begin() as connection:
                await connection.execute(
                    text(
                        "UPDATE delivery.master_route SET start_latitude = NULL, "
                        "start_longitude = NULL, start_label = NULL WHERE id = :id"
                    ),
                    {"id": master.id},
                )

    async def test_the_database_refuses_half_a_pin(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        agency = await _seed(admin_engine)
        master = _master(agency)
        await _save(database, agency, master)

        with pytest.raises(IntegrityError):
            async with admin_engine.begin() as connection:
                await connection.execute(
                    text("UPDATE delivery.master_route SET start_longitude = NULL WHERE id = :id"),
                    {"id": master.id},
                )


class TestStandingCustomers:
    async def test_addresses_are_added_listed_and_removed(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        agency = await _seed(admin_engine)
        master = _master(agency)
        await _save(database, agency, master)

        async def add(repo: SqlAlchemyMasterRouteRepository, _uow: object) -> None:
            await repo.add_members(master.id, agency.tenant_id, agency.address_ids, added_by=None)

        await _in_tenant(database, agency.tenant_id, add)

        async def read(repo: SqlAlchemyMasterRouteRepository, _uow: object) -> tuple[Any, Any, Any]:
            members = await repo.list_members(master.id)
            counts = await repo.member_counts([master.id])
            riding = await repo.master_route_of_address(agency.address_ids[0])
            return members, counts, riding

        members, counts, riding = await _in_tenant(database, agency.tenant_id, read)
        assert {m.address_id for m in members} == set(agency.address_ids)
        assert members[0].customer_name == "Asha Gas Stores"
        assert all(m.latitude is None and m.longitude is None for m in members)
        assert counts == {master.id: 2}
        assert riding == master.id

        async def remove(repo: SqlAlchemyMasterRouteRepository, _uow: object) -> tuple[bool, bool]:
            return (
                await repo.remove_member(master.id, agency.address_ids[0]),
                await repo.remove_member(master.id, agency.address_ids[0]),
            )

        assert await _in_tenant(database, agency.tenant_id, remove) == (True, False)

    async def test_an_address_can_ride_only_one_master_route(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        agency = await _seed(admin_engine)
        first, second = _master(agency), _master(agency)
        await _save(database, agency, first)
        await _save(database, agency, second)

        async def add_to(master_id: uuid.UUID) -> None:
            async def work(repo: SqlAlchemyMasterRouteRepository, _uow: object) -> None:
                await repo.add_members(
                    master_id, agency.tenant_id, [agency.address_ids[0]], added_by=None
                )

            await _in_tenant(database, agency.tenant_id, work)

        await add_to(first.id)
        with pytest.raises(IntegrityError):
            await add_to(second.id)


class TestTripsRememberTheirMasterRoute:
    async def test_a_trip_of_a_master_route_round_trips_and_is_counted(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        agency = await _seed(admin_engine)
        master = _master(agency)
        await _save(database, agency, master)
        route = Route(
            route_id=uuid.uuid4(),
            tenant_id=agency.tenant_id,
            branch_id=agency.branch_id,
            driver_id=agency.driver_id,
            vehicle_id=agency.vehicle_id,
            route_date=datetime(2026, 12, 16, 3, 0, tzinfo=UTC),
            plan=RoutePlan(
                number="RT-20261216-01", start=START, end=END, master_route_id=master.id
            ),
        )
        context = RequestTenantContext(tenant_id=agency.tenant_id)
        async for session in database.open_session(tenant_id=agency.tenant_id):
            async with SqlAlchemyUnitOfWork(session, context) as uow:
                await SqlAlchemyRouteRepository(uow).save(route)
                await uow.commit()
        async for session in database.open_session(tenant_id=agency.tenant_id):
            async with SqlAlchemyUnitOfWork(session, context) as uow:
                loaded = await SqlAlchemyRouteRepository(uow).get_by_id(route.id)
        assert loaded is not None
        assert loaded.plan is not None
        assert loaded.plan.master_route_id == master.id

        async def count(repo: SqlAlchemyMasterRouteRepository, _uow: object) -> object:
            return (
                await repo.trip_counts_on([master.id], date(2026, 12, 16)),
                await repo.trip_counts_on([master.id], date(2026, 12, 17)),
            )

        assert await _in_tenant(database, agency.tenant_id, count) == ({master.id: 1}, {})


class TestDeleting:
    async def test_deleting_a_master_route_removes_it_and_its_customer_links(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        agency = await _seed(admin_engine)
        master = _master(agency)
        await _save(database, agency, master)

        async def add_then_delete(repo: SqlAlchemyMasterRouteRepository, _uow: object) -> None:
            await repo.add_members(master.id, agency.tenant_id, agency.address_ids, added_by=None)
            assert await repo.trip_count(master.id) == 0
            await repo.delete(master.id)

        await _in_tenant(database, agency.tenant_id, add_then_delete)

        assert await _load(database, agency.tenant_id, master.id) is None
        async with admin_engine.begin() as connection:
            left = await connection.scalar(
                text(
                    "SELECT count(*) FROM delivery.master_route_member WHERE master_route_id = :i"
                ),
                {"i": master.id},
            )
        assert left == 0

    async def test_a_trip_started_from_the_route_is_counted(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        agency = await _seed(admin_engine)
        master = _master(agency)
        await _save(database, agency, master)
        route = Route(
            route_id=uuid.uuid4(),
            tenant_id=agency.tenant_id,
            branch_id=agency.branch_id,
            driver_id=agency.driver_id,
            vehicle_id=agency.vehicle_id,
            route_date=datetime(2026, 12, 17, 3, 0, tzinfo=UTC),
            plan=RoutePlan(
                number="RT-20261217-01", start=START, end=END, master_route_id=master.id
            ),
        )
        context = RequestTenantContext(tenant_id=agency.tenant_id)
        async for session in database.open_session(tenant_id=agency.tenant_id):
            async with SqlAlchemyUnitOfWork(session, context) as uow:
                await SqlAlchemyRouteRepository(uow).save(route)
                await uow.commit()

        async def count(repo: SqlAlchemyMasterRouteRepository, _uow: object) -> int:
            return await repo.trip_count(master.id)

        assert await _in_tenant(database, agency.tenant_id, count) == 1


class TestSavingWithCustomers:
    async def test_a_new_master_route_and_its_customers_are_saved_in_one_transaction(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        # The session inserts rows in table order, not foreign-key order: the
        # customer links must not be written before the route they point at.
        agency = await _seed(admin_engine)
        master = _master(agency)

        async def save_both(repo: SqlAlchemyMasterRouteRepository, _uow: object) -> None:
            await repo.save(master)
            await repo.add_members(master.id, agency.tenant_id, agency.address_ids, added_by=None)

        await _in_tenant(database, agency.tenant_id, save_both)

        async def members(repo: SqlAlchemyMasterRouteRepository, _uow: object) -> set[uuid.UUID]:
            return {m.address_id for m in await repo.list_members(master.id)}

        assert await _in_tenant(database, agency.tenant_id, members) == set(agency.address_ids)


class TestAddressPins:
    async def test_an_addresss_map_pin_comes_back_with_the_member(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        agency = await _seed(admin_engine)
        master = _master(agency)
        await _save(database, agency, master)
        async with admin_engine.begin() as connection:
            await connection.execute(
                text(
                    "UPDATE customer.customer_address SET latitude = 18.5, longitude = 73.9 "
                    "WHERE id = :id"
                ),
                {"id": agency.address_ids[0]},
            )

        async def add_and_read(
            repo: SqlAlchemyMasterRouteRepository, _uow: object
        ) -> dict[uuid.UUID, tuple[float | None, float | None]]:
            await repo.add_members(master.id, agency.tenant_id, agency.address_ids, added_by=None)
            return {
                m.address_id: (m.latitude, m.longitude) for m in await repo.list_members(master.id)
            }

        pins = await _in_tenant(database, agency.tenant_id, add_and_read)

        assert pins[agency.address_ids[0]] == (pytest.approx(18.5), pytest.approx(73.9))
        assert pins[agency.address_ids[1]] == (None, None)


class TestTenantIsolation:
    async def test_another_agency_cannot_see_the_master_route_or_its_customers(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        mine = await _seed(admin_engine)
        theirs = await _seed(admin_engine)
        master = _master(mine)
        await _save(database, mine, master)

        async def add(repo: SqlAlchemyMasterRouteRepository, _uow: object) -> None:
            await repo.add_members(master.id, mine.tenant_id, mine.address_ids, added_by=None)

        await _in_tenant(database, mine.tenant_id, add)

        async def look(repo: SqlAlchemyMasterRouteRepository, _uow: object) -> object:
            return (
                await repo.list_master_routes(),
                await repo.list_members(master.id),
                await repo.master_route_of_address(mine.address_ids[0]),
            )

        assert await _in_tenant(database, theirs.tenant_id, look) == ([], [], None)
        assert await _load(database, theirs.tenant_id, master.id) is None
        assert await _load(database, mine.tenant_id, master.id) is not None
