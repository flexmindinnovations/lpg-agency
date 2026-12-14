"""A route's plan (feature 82) survives a save and a load, and tenants cannot see
each other's routes, against a real PostgreSQL (RLS is the backstop)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import text

from lpg.application.common.tenant import RequestTenantContext
from lpg.domain.delivery.route import Route
from lpg.domain.delivery.route_plan import GeoPoint, RoutePlan
from lpg.infrastructure.persistence.database import Database
from lpg.infrastructure.persistence.repositories.route import SqlAlchemyRouteRepository
from lpg.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from sqlalchemy.ext.asyncio import AsyncEngine

    from lpg.config.settings import Settings

pytestmark = pytest.mark.integration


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


class _Crew:
    def __init__(
        self,
        tenant_id: uuid.UUID,
        branch_id: uuid.UUID,
        driver_id: uuid.UUID,
        vehicle_id: uuid.UUID,
    ) -> None:
        self.tenant_id = tenant_id
        self.branch_id = branch_id
        self.driver_id = driver_id
        self.vehicle_id = vehicle_id


async def _seed(admin_engine: AsyncEngine) -> _Crew:
    """A tenant with one branch, one driver and one vehicle."""
    suffix = uuid.uuid4().hex[:10]
    async with admin_engine.begin() as conn:
        tenant_id = (
            await conn.execute(
                text(
                    "INSERT INTO tenant.tenant (id, name, slug, primary_contact_email) "
                    "VALUES (gen_random_uuid(), 'Route Plan Co', :slug, 'ops@example.com') "
                    "RETURNING id"
                ),
                {"slug": f"route-plan-{suffix}"},
            )
        ).scalar_one()
        branch_id = (
            await conn.execute(
                text(
                    "INSERT INTO tenant.branch (id, tenant_id, name) "
                    "VALUES (gen_random_uuid(), :t, 'Main') RETURNING id"
                ),
                {"t": tenant_id},
            )
        ).scalar_one()
        employee_id = (
            await conn.execute(
                text(
                    "INSERT INTO tenant.employee (id, tenant_id, branch_id, employee_code, "
                    "first_name, last_name, phone_number, role, status) "
                    "VALUES (gen_random_uuid(), :t, :b, :code, 'Ravi', 'K', '9000000000', "
                    "'driver', 'active') RETURNING id"
                ),
                {"t": tenant_id, "b": branch_id, "code": f"E{suffix}"},
            )
        ).scalar_one()
        driver_id = (
            await conn.execute(
                text(
                    "INSERT INTO delivery.driver (id, tenant_id, branch_id, license_number, "
                    "employee_id) VALUES (gen_random_uuid(), :t, :b, :lic, :e) RETURNING id"
                ),
                {"t": tenant_id, "b": branch_id, "lic": f"L{suffix}", "e": employee_id},
            )
        ).scalar_one()
        vehicle_id = (
            await conn.execute(
                text(
                    "INSERT INTO delivery.vehicle (id, tenant_id, branch_id, registration_number, "
                    "make, model, capacity_units) "
                    "VALUES (gen_random_uuid(), :t, :b, :reg, 'Tata', 'Ace', 60) RETURNING id"
                ),
                {"t": tenant_id, "b": branch_id, "reg": f"MH12{suffix}"},
            )
        ).scalar_one()
    return _Crew(*(uuid.UUID(str(v)) for v in (tenant_id, branch_id, driver_id, vehicle_id)))


def _plan(number: str, **kwargs: object) -> RoutePlan:
    defaults: dict[str, object] = {
        "number": number,
        "start": GeoPoint(18.5204, 73.8567, "Pune godown"),
        "end": GeoPoint(18.75, 73.4, "Lonavala"),
        "via_points": (GeoPoint(18.6, 73.7, "Talegaon"),),
        "path": (GeoPoint(18.5204, 73.8567), GeoPoint(18.6, 73.7), GeoPoint(18.75, 73.4)),
        "corridor_km": 4.5,
        "cutoff_at": datetime(2026, 12, 14, 9, 0, tzinfo=UTC),
        "covered_pincodes": frozenset({"411001", "410405"}),
    }
    defaults.update(kwargs)
    return RoutePlan(**defaults)  # type: ignore[arg-type]


async def _save(database: Database, crew: _Crew, route: Route) -> None:
    context = RequestTenantContext(tenant_id=crew.tenant_id)
    async for session in database.open_session(tenant_id=crew.tenant_id):
        async with SqlAlchemyUnitOfWork(session, context) as uow:
            await SqlAlchemyRouteRepository(uow).save(route)
            await uow.commit()


async def _load(database: Database, tenant_id: uuid.UUID, route_id: uuid.UUID) -> Route | None:
    context = RequestTenantContext(tenant_id=tenant_id)
    async for session in database.open_session(tenant_id=tenant_id):
        async with SqlAlchemyUnitOfWork(session, context) as uow:
            return await SqlAlchemyRouteRepository(uow).get_by_id(route_id)
    return None


def _route(crew: _Crew, **kwargs: object) -> Route:
    return Route(
        route_id=uuid.uuid4(),
        tenant_id=crew.tenant_id,
        branch_id=crew.branch_id,
        driver_id=crew.driver_id,
        vehicle_id=crew.vehicle_id,
        **kwargs,  # type: ignore[arg-type]
    )


class TestPlanRoundTrip:
    async def test_a_plan_comes_back_as_it_went_in(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        crew = await _seed(admin_engine)
        plan = _plan("RT-20261214-01")
        route = _route(crew, plan=plan)
        await _save(database, crew, route)

        loaded = await _load(database, crew.tenant_id, route.id)

        assert loaded is not None
        assert loaded.plan == plan

    async def test_a_route_planned_the_old_way_has_no_plan(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        crew = await _seed(admin_engine)
        route = _route(crew)
        await _save(database, crew, route)

        loaded = await _load(database, crew.tenant_id, route.id)

        assert loaded is not None
        assert loaded.plan is None

    async def test_changing_the_plan_is_saved(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        crew = await _seed(admin_engine)
        route = _route(crew, plan=_plan("RT-20261214-02"))
        await _save(database, crew, route)

        changed = _plan(
            "RT-20261214-02",
            corridor_km=8,
            path=(),
            via_points=(),
            covered_pincodes=frozenset(),
            cutoff_at=None,
        )
        route.change_plan(changed)
        await _save(database, crew, route)

        loaded = await _load(database, crew.tenant_id, route.id)
        assert loaded is not None
        assert loaded.plan == changed

    async def test_a_repeated_route_remembers_the_one_it_copies(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        crew = await _seed(admin_engine)
        first = _route(crew, plan=_plan("RT-20261214-03"))
        await _save(database, crew, first)
        second = _route(crew, plan=_plan("RT-20261215-01", repeat_of=first.id))
        await _save(database, crew, second)

        loaded = await _load(database, crew.tenant_id, second.id)
        assert loaded is not None
        assert loaded.plan is not None
        assert loaded.plan.repeat_of == first.id


class TestTenantIsolation:
    async def test_another_agency_cannot_load_the_route(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        mine = await _seed(admin_engine)
        theirs = await _seed(admin_engine)
        route = _route(mine, plan=_plan("RT-20261214-04"))
        await _save(database, mine, route)

        assert await _load(database, theirs.tenant_id, route.id) is None
        assert await _load(database, mine.tenant_id, route.id) is not None


class TestDatabaseRules:
    async def test_a_route_number_is_unique_within_an_agency_but_not_across_agencies(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        crew = await _seed(admin_engine)
        other = await _seed(admin_engine)
        await _save(database, crew, _route(crew, plan=_plan("RT-SAME")))
        await _save(database, other, _route(other, plan=_plan("RT-SAME")))  # another agency: fine

        with pytest.raises(Exception, match="uq_route_tenant_number"):
            await _save(database, crew, _route(crew, plan=_plan("RT-SAME")))

    async def test_half_a_plan_is_refused_by_the_database(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        crew = await _seed(admin_engine)
        route = _route(crew)
        await _save(database, crew, route)

        with pytest.raises(Exception, match="ck_route_ck_route_plan_complete"):
            async with admin_engine.begin() as conn:
                await conn.execute(
                    text("UPDATE delivery.route SET route_number = 'RT-HALF' WHERE id = :id"),
                    {"id": route.id},
                )
