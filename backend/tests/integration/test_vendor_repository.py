"""`SqlAlchemyVendorRepository`, against a real PostgreSQL (feature 84)."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from lpg.application.common.tenant import RequestTenantContext
from lpg.domain.inventory.vendor import Vendor, VendorDetails
from lpg.infrastructure.persistence.database import Database
from lpg.infrastructure.persistence.repositories.vendor import SqlAlchemyVendorRepository
from lpg.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from sqlalchemy.ext.asyncio import AsyncEngine

    from lpg.config.settings import Settings

pytestmark = pytest.mark.integration

GSTIN_MH = "27AAPFU0939F1ZV"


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


async def _seed_tenant(admin_engine: AsyncEngine) -> uuid.UUID:
    async with admin_engine.begin() as conn:
        tenant_id = (
            await conn.execute(
                text(
                    "INSERT INTO tenant.tenant (id, name, slug, primary_contact_email) "
                    "VALUES (gen_random_uuid(), 'Vendor Test Co', :slug, 'ops@example.com') "
                    "RETURNING id"
                ),
                {"slug": f"vendor-test-{uuid.uuid4().hex[:10]}"},
            )
        ).scalar_one()
    return uuid.UUID(str(tenant_id))


def _vendor(tenant_id: uuid.UUID, **overrides: object) -> Vendor:
    fields: dict[str, object] = {
        "name": f"IOCL Plant {uuid.uuid4().hex[:6]}",
        "omc": "iocl",
        "phone": "9876543210",
    }
    fields.update(overrides)
    return Vendor(
        vendor_id=uuid.uuid4(),
        tenant_id=tenant_id,
        details=VendorDetails(**fields),  # type: ignore[arg-type]
    )


async def _commit(database: Database, tenant_id: uuid.UUID, *vendors: Vendor) -> None:
    context = RequestTenantContext(tenant_id=tenant_id)
    async for session in database.open_session(tenant_id=tenant_id):
        async with SqlAlchemyUnitOfWork(session, context) as uow:
            repository = SqlAlchemyVendorRepository(uow)
            for vendor in vendors:
                await repository.save(vendor)
            await uow.commit()


async def _read(database: Database, tenant_id: uuid.UUID, action):  # type: ignore[no-untyped-def]
    context = RequestTenantContext(tenant_id=tenant_id)
    async for session in database.open_session(tenant_id=tenant_id):
        return await action(SqlAlchemyVendorRepository(SqlAlchemyUnitOfWork(session, context)))
    return None


class TestVendorRepository:
    async def test_a_vendor_round_trips_with_every_field(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        tenant_id = await _seed_tenant(admin_engine)
        vendor = _vendor(
            tenant_id,
            plant_code="TLJ-01",
            contact_person="R. Patil",
            email="Dispatch@Plant.Example",
            address_line="MIDC Taloja",
            city="Navi Mumbai",
            pincode="410208",
            gstin=GSTIN_MH,
            pan="AAPFU0939F",
            payment_terms="7 days",
            bank_name="HDFC Bank",
            bank_account_number="123456789012",
            bank_ifsc="HDFC0001234",
            notes="Gate 2",
        )
        await _commit(database, tenant_id, vendor)

        loaded = await _read(database, tenant_id, lambda repo: repo.get_by_id(vendor.id))

        assert loaded is not None
        assert loaded.details == vendor.details
        assert loaded.details.state_code == "27"  # taken from the GSTIN
        assert loaded.is_active is True

    async def test_deactivating_persists(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        tenant_id = await _seed_tenant(admin_engine)
        vendor = _vendor(tenant_id)
        await _commit(database, tenant_id, vendor)

        context = RequestTenantContext(tenant_id=tenant_id)
        async for session in database.open_session(tenant_id=tenant_id):
            async with SqlAlchemyUnitOfWork(session, context) as uow:
                repository = SqlAlchemyVendorRepository(uow)
                loaded = await repository.get_by_id(vendor.id)
                assert loaded is not None
                loaded.deactivate()
                await repository.save(loaded)
                await uow.commit()

        reloaded = await _read(database, tenant_id, lambda repo: repo.get_by_id(vendor.id))
        assert reloaded is not None
        assert reloaded.is_active is False

    async def test_lookup_by_name_ignores_case_and_gstin_is_exact(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        tenant_id = await _seed_tenant(admin_engine)
        vendor = _vendor(tenant_id, name="BPCL Uran Plant", omc="bpcl", gstin=GSTIN_MH)
        await _commit(database, tenant_id, vendor)

        by_name = await _read(database, tenant_id, lambda repo: repo.get_by_name("bpcl URAN plant"))
        by_gstin = await _read(database, tenant_id, lambda repo: repo.get_by_gstin(GSTIN_MH))
        missing = await _read(database, tenant_id, lambda repo: repo.get_by_name("Nobody"))

        assert by_name is not None
        assert by_name.id == vendor.id
        assert by_gstin is not None
        assert by_gstin.id == vendor.id
        assert missing is None

    async def test_list_searches_filters_and_counts(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        tenant_id = await _seed_tenant(admin_engine)
        iocl = _vendor(tenant_id, name="IOCL Taloja", omc="iocl", city="Navi Mumbai")
        bpcl = _vendor(tenant_id, name="BPCL Uran", omc="bpcl", city="Raigad")
        off = _vendor(tenant_id, name="HPCL Depot", omc="hpcl")
        off.deactivate()
        await _commit(database, tenant_id, iocl, bpcl, off)

        async def everything(repo: SqlAlchemyVendorRepository) -> list[str]:
            return [v.name for v in await repo.list_vendors()]

        async def only_active(repo: SqlAlchemyVendorRepository) -> list[str]:
            return [v.name for v in await repo.list_vendors(is_active=True)]

        async def search_city(repo: SqlAlchemyVendorRepository) -> list[str]:
            return [v.name for v in await repo.list_vendors(search="raigad")]

        async def by_omc(repo: SqlAlchemyVendorRepository) -> list[str]:
            return [v.name for v in await repo.list_vendors(omc="iocl")]

        async def page(repo: SqlAlchemyVendorRepository) -> list[str]:
            return [v.name for v in await repo.list_vendors(skip=1, limit=1)]

        assert await _read(database, tenant_id, everything) == [
            "BPCL Uran",
            "HPCL Depot",
            "IOCL Taloja",
        ]
        assert await _read(database, tenant_id, only_active) == ["BPCL Uran", "IOCL Taloja"]
        assert await _read(database, tenant_id, search_city) == ["BPCL Uran"]
        assert await _read(database, tenant_id, by_omc) == ["IOCL Taloja"]
        assert await _read(database, tenant_id, page) == ["HPCL Depot"]
        assert await _read(database, tenant_id, lambda repo: repo.count_vendors()) == 3
        assert (
            await _read(database, tenant_id, lambda repo: repo.count_vendors(is_active=False)) == 1
        )


class TestDatabaseRules:
    async def test_a_name_is_unique_per_tenant_ignoring_case(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        tenant_id = await _seed_tenant(admin_engine)
        await _commit(database, tenant_id, _vendor(tenant_id, name="IOCL Taloja"))

        with pytest.raises(IntegrityError, match="uq_inventory_vendor_tenant_name"):
            await _commit(database, tenant_id, _vendor(tenant_id, name="iocl taloja"))

    async def test_a_gstin_is_unique_per_tenant_but_may_be_blank_on_many(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        tenant_id = await _seed_tenant(admin_engine)
        await _commit(database, tenant_id, _vendor(tenant_id), _vendor(tenant_id))  # no GSTIN: fine
        await _commit(database, tenant_id, _vendor(tenant_id, gstin=GSTIN_MH))

        with pytest.raises(IntegrityError, match="uq_inventory_vendor_tenant_gstin"):
            await _commit(database, tenant_id, _vendor(tenant_id, gstin=GSTIN_MH))

    async def test_two_tenants_may_use_the_same_name_and_gstin(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        first = await _seed_tenant(admin_engine)
        second = await _seed_tenant(admin_engine)

        await _commit(database, first, _vendor(first, name="IOCL Taloja", gstin=GSTIN_MH))
        await _commit(database, second, _vendor(second, name="IOCL Taloja", gstin=GSTIN_MH))

    async def test_a_tenant_never_sees_another_tenants_vendors(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        mine = await _seed_tenant(admin_engine)
        theirs = await _seed_tenant(admin_engine)
        their_vendor = _vendor(theirs, name="Their Plant", gstin=GSTIN_MH)
        await _commit(database, theirs, their_vendor)

        assert await _read(database, mine, lambda repo: repo.get_by_id(their_vendor.id)) is None
        assert await _read(database, mine, lambda repo: repo.get_by_name("Their Plant")) is None
        assert await _read(database, mine, lambda repo: repo.get_by_gstin(GSTIN_MH)) is None
        assert await _read(database, mine, lambda repo: repo.list_vendors()) == []
        assert await _read(database, mine, lambda repo: repo.count_vendors()) == 0

    async def test_the_application_role_cannot_write_a_vendor_into_another_tenant(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        mine = await _seed_tenant(admin_engine)
        theirs = await _seed_tenant(admin_engine)

        with pytest.raises(DBAPIError, match="row-level security"):
            await _commit(database, mine, _vendor(theirs))

    async def test_an_unknown_omc_is_refused_by_the_database_too(
        self, postgres_available: bool, admin_engine: AsyncEngine
    ) -> None:
        if not postgres_available:
            pytest.skip("PostgreSQL is not reachable — start it with ./scripts/dev-up.sh")
        tenant_id = await _seed_tenant(admin_engine)

        with pytest.raises(Exception, match="ck_vendor_omc"):
            async with admin_engine.begin() as conn:
                await conn.execute(
                    text(
                        "INSERT INTO inventory.vendor (id, tenant_id, name, omc, phone) "
                        "VALUES (gen_random_uuid(), :tenant_id, 'Bad', 'shell', '+919876543210')"
                    ),
                    {"tenant_id": str(tenant_id)},
                )
