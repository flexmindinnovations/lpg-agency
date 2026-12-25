"""`SqlAlchemyExpenseRepository` and `SqlAlchemyExpenseCategoryRepository`,
against a real PostgreSQL (feature 87)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from lpg.application.accounting.ports import ExpenseFilter
from lpg.application.common.tenant import RequestTenantContext
from lpg.domain.accounting.expense import Expense, ExpenseDetails
from lpg.domain.accounting.expense_category import ExpenseCategory
from lpg.domain.inventory.vendor_bill import PaymentMode
from lpg.infrastructure.persistence.database import Database
from lpg.infrastructure.persistence.repositories.expense import (
    SqlAlchemyExpenseCategoryRepository,
    SqlAlchemyExpenseRepository,
)
from lpg.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from sqlalchemy.ext.asyncio import AsyncEngine

    from lpg.config.settings import Settings

pytestmark = pytest.mark.integration

TODAY = date(2026, 12, 24)
USER = uuid.uuid4()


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
                    "VALUES (gen_random_uuid(), 'Expense Test Co', :slug, 'ops@example.com') "
                    "RETURNING id"
                ),
                {"slug": f"expense-test-{uuid.uuid4().hex[:10]}"},
            )
        ).scalar_one()
    return uuid.UUID(str(tenant_id))


async def _seed_vehicle(admin_engine: AsyncEngine, tenant_id: uuid.UUID) -> uuid.UUID:
    async with admin_engine.begin() as conn:
        branch_id = (
            await conn.execute(
                text(
                    "INSERT INTO tenant.branch (id, tenant_id, name) "
                    "VALUES (gen_random_uuid(), :tenant_id, 'Expense Branch') RETURNING id"
                ),
                {"tenant_id": str(tenant_id)},
            )
        ).scalar_one()
        vehicle_id = (
            await conn.execute(
                text(
                    "INSERT INTO delivery.vehicle "
                    "(id, tenant_id, branch_id, registration_number, make, model, capacity_units) "
                    "VALUES (gen_random_uuid(), :tenant_id, :branch_id, :reg, 'Tata', 'Ace', 50) "
                    "RETURNING id"
                ),
                {
                    "tenant_id": str(tenant_id),
                    "branch_id": str(branch_id),
                    "reg": f"MH-{uuid.uuid4().hex[:8]}",
                },
            )
        ).scalar_one()
    return uuid.UUID(str(vehicle_id))


def _category(tenant_id: uuid.UUID, name: str | None = None) -> ExpenseCategory:
    return ExpenseCategory(
        category_id=uuid.uuid4(),
        tenant_id=tenant_id,
        name=name or f"Category {uuid.uuid4().hex[:6]}",
    )


def _expense(tenant_id: uuid.UUID, category_id: uuid.UUID, **overrides: object) -> Expense:
    fields: dict[str, object] = {
        "expense_date": date(2026, 12, 20),
        "category_id": category_id,
        "amount": Decimal("1250.00"),
        "mode": PaymentMode.CASH,
    }
    fields.update(overrides)
    return Expense(
        expense_id=uuid.uuid4(),
        tenant_id=tenant_id,
        details=ExpenseDetails(**fields),  # type: ignore[arg-type]
        recorded_by=USER,
        today=TODAY,
    )


async def _commit(database: Database, tenant_id: uuid.UUID, *aggregates: object) -> None:
    context = RequestTenantContext(tenant_id=tenant_id)
    async for session in database.open_session(tenant_id=tenant_id):
        async with SqlAlchemyUnitOfWork(session, context) as uow:
            categories = SqlAlchemyExpenseCategoryRepository(uow)
            expenses = SqlAlchemyExpenseRepository(uow)
            for aggregate in aggregates:
                if isinstance(aggregate, ExpenseCategory):
                    await categories.save(aggregate)
                else:
                    await expenses.save(aggregate)  # type: ignore[arg-type]
            await uow.commit()


async def _read(database: Database, tenant_id: uuid.UUID, action):  # type: ignore[no-untyped-def]
    """Run `action(categories, expenses)` in a tenant session."""
    context = RequestTenantContext(tenant_id=tenant_id)
    async for session in database.open_session(tenant_id=tenant_id):
        uow = SqlAlchemyUnitOfWork(session, context)
        return await action(
            SqlAlchemyExpenseCategoryRepository(uow), SqlAlchemyExpenseRepository(uow)
        )
    return None


class TestCategoryRepository:
    async def test_a_category_round_trips_and_can_be_switched_off(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        tenant_id = await _seed_tenant(admin_engine)
        category = _category(tenant_id, "Fuel")
        await _commit(database, tenant_id, category)

        loaded = await _read(database, tenant_id, lambda c, _e: c.get_by_id(category.id))
        assert loaded is not None
        assert (loaded.name, loaded.is_active) == ("Fuel", True)

        loaded.deactivate()
        loaded.rename("Diesel")
        await _commit(database, tenant_id, loaded)

        reloaded = await _read(database, tenant_id, lambda c, _e: c.get_by_id(category.id))
        assert reloaded is not None
        assert (reloaded.name, reloaded.is_active) == ("Diesel", False)

    async def test_lookup_by_name_ignores_case_and_spacing(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        tenant_id = await _seed_tenant(admin_engine)
        category = _category(tenant_id, "Tea and sundries")
        await _commit(database, tenant_id, category)

        found = await _read(
            database, tenant_id, lambda c, _e: c.get_by_name("  TEA   and Sundries ")
        )
        missing = await _read(database, tenant_id, lambda c, _e: c.get_by_name("Rent"))

        assert found is not None
        assert found.id == category.id
        assert missing is None

    async def test_listing_is_alphabetical_and_can_leave_out_switched_off_ones(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        tenant_id = await _seed_tenant(admin_engine)
        off = _category(tenant_id, "Rent")
        off.deactivate()
        await _commit(
            database, tenant_id, _category(tenant_id, "Fuel"), off, _category(tenant_id, "bank")
        )

        everything = await _read(database, tenant_id, lambda c, _e: c.list_categories())
        active = await _read(database, tenant_id, lambda c, _e: c.list_categories(active_only=True))

        assert [c.name for c in everything] == ["bank", "Fuel", "Rent"]
        assert [c.name for c in active] == ["bank", "Fuel"]

    async def test_a_name_is_unique_per_tenant_ignoring_case(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        tenant_id = await _seed_tenant(admin_engine)
        await _commit(database, tenant_id, _category(tenant_id, "Fuel"))

        with pytest.raises(IntegrityError, match="uq_accounting_expense_category_tenant_name"):
            await _commit(database, tenant_id, _category(tenant_id, "fuel"))

    async def test_two_tenants_may_use_the_same_name(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        first = await _seed_tenant(admin_engine)
        second = await _seed_tenant(admin_engine)

        await _commit(database, first, _category(first, "Fuel"))
        await _commit(database, second, _category(second, "Fuel"))

    async def test_a_tenant_never_sees_another_tenants_categories(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        mine = await _seed_tenant(admin_engine)
        theirs = await _seed_tenant(admin_engine)
        their_category = _category(theirs, "Their heading")
        await _commit(database, theirs, their_category)

        assert await _read(database, mine, lambda c, _e: c.get_by_id(their_category.id)) is None
        assert await _read(database, mine, lambda c, _e: c.get_by_name("Their heading")) is None
        assert await _read(database, mine, lambda c, _e: c.list_categories()) == []

    async def test_the_application_role_cannot_write_into_another_tenant(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        mine = await _seed_tenant(admin_engine)
        theirs = await _seed_tenant(admin_engine)

        with pytest.raises(DBAPIError, match="row-level security"):
            await _commit(database, mine, _category(theirs))


class TestExpenseRepository:
    async def test_an_expense_round_trips_with_every_field(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        tenant_id = await _seed_tenant(admin_engine)
        vehicle_id = await _seed_vehicle(admin_engine, tenant_id)
        category = _category(tenant_id)
        expense = _expense(
            tenant_id,
            category.id,
            amount=Decimal("1234.50"),
            mode=PaymentMode.UPI,
            paid_to="Sharma Petrol Pump",
            reference="Slip 118",
            notes="Diesel for the Ace",
            vehicle_id=vehicle_id,
        )
        await _commit(database, tenant_id, category, expense)

        loaded = await _read(database, tenant_id, lambda _c, e: e.get_by_id(expense.id))

        assert loaded is not None
        assert loaded.details == expense.details
        assert loaded.recorded_by == USER
        assert loaded.is_voided is False

    async def test_voiding_persists_who_when_and_why(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        tenant_id = await _seed_tenant(admin_engine)
        category = _category(tenant_id)
        expense = _expense(tenant_id, category.id)
        await _commit(database, tenant_id, category, expense)
        admin = uuid.uuid4()
        when = datetime(2026, 12, 24, 10, 0, tzinfo=UTC)

        loaded = await _read(database, tenant_id, lambda _c, e: e.get_by_id(expense.id))
        assert loaded is not None
        loaded.void(voided_by=admin, reason="Entered twice", now=when)
        await _commit(database, tenant_id, loaded)

        reloaded = await _read(database, tenant_id, lambda _c, e: e.get_by_id(expense.id))
        assert reloaded is not None
        assert reloaded.is_voided is True
        assert (reloaded.voided_by, reloaded.voided_at, reloaded.void_reason) == (
            admin,
            when,
            "Entered twice",
        )
        assert reloaded.details.amount == Decimal("1250.00")

    async def test_list_is_newest_first_and_filters_and_counts(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        tenant_id = await _seed_tenant(admin_engine)
        vehicle_id = await _seed_vehicle(admin_engine, tenant_id)
        fuel, rent = _category(tenant_id, "Fuel"), _category(tenant_id, "Rent")
        diesel = _expense(
            tenant_id,
            fuel.id,
            expense_date=date(2026, 12, 22),
            paid_to="Sharma Petrol Pump",
            vehicle_id=vehicle_id,
        )
        office = _expense(
            tenant_id,
            rent.id,
            expense_date=date(2026, 12, 1),
            amount=Decimal("18000.00"),
            mode=PaymentMode.BANK_TRANSFER,
            notes="December rent",
        )
        wrong = _expense(tenant_id, fuel.id, expense_date=date(2026, 12, 23))
        wrong.void(voided_by=USER, reason="Duplicate", now=datetime.now(UTC))
        await _commit(database, tenant_id, fuel, rent, diesel, office, wrong)

        async def ids(expense_filter: ExpenseFilter) -> list[uuid.UUID]:
            async def run(_c, e):
                return [x.id for x in await e.list_expenses(expense_filter)]

            return await _read(database, tenant_id, run)  # type: ignore[no-any-return]

        assert await ids(ExpenseFilter()) == [wrong.id, diesel.id, office.id]
        assert await ids(ExpenseFilter(include_voided=False)) == [diesel.id, office.id]
        assert await ids(ExpenseFilter(category_id=rent.id)) == [office.id]
        assert await ids(ExpenseFilter(vehicle_id=vehicle_id)) == [diesel.id]
        assert await ids(ExpenseFilter(mode="bank_transfer")) == [office.id]
        assert await ids(ExpenseFilter(search="petrol")) == [diesel.id]
        assert await ids(ExpenseFilter(search="december")) == [office.id]
        assert await ids(
            ExpenseFilter(date_from=date(2026, 12, 22), date_to=date(2026, 12, 22))
        ) == [diesel.id]

        async def count(_c, e):
            return await e.count_expenses(ExpenseFilter(include_voided=False))

        async def page(_c, e):
            return [x.id for x in await e.list_expenses(ExpenseFilter(), skip=1, limit=1)]

        assert await _read(database, tenant_id, count) == 2
        assert await _read(database, tenant_id, page) == [diesel.id]

    async def test_the_database_refuses_a_nonpositive_amount_and_an_unknown_mode(
        self, postgres_available: bool, admin_engine: AsyncEngine
    ) -> None:
        if not postgres_available:
            pytest.skip("PostgreSQL is not reachable — start it with ./scripts/dev-up.sh")
        tenant_id = await _seed_tenant(admin_engine)
        category_id = uuid.uuid4()
        async with admin_engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO accounting.expense_category (id, tenant_id, name) "
                    "VALUES (:id, :t, 'Fuel')"
                ),
                {"id": str(category_id), "t": str(tenant_id)},
            )

        async def insert(amount: str, mode: str) -> None:
            async with admin_engine.begin() as conn:
                await conn.execute(
                    text(
                        "INSERT INTO accounting.expense "
                        "(id, tenant_id, expense_date, category_id, amount, mode, recorded_by) "
                        "VALUES (gen_random_uuid(), :t, '2026-12-20', :c, :a, :m, "
                        "gen_random_uuid())"
                    ),
                    {"t": str(tenant_id), "c": str(category_id), "a": amount, "m": mode},
                )

        with pytest.raises(Exception, match="ck_expense_amount"):
            await insert("0", "cash")
        with pytest.raises(Exception, match="ck_expense_mode"):
            await insert("10", "barter")

    async def test_a_voided_expense_needs_all_three_void_columns(
        self, postgres_available: bool, admin_engine: AsyncEngine
    ) -> None:
        if not postgres_available:
            pytest.skip("PostgreSQL is not reachable — start it with ./scripts/dev-up.sh")
        tenant_id = await _seed_tenant(admin_engine)
        category_id = uuid.uuid4()
        async with admin_engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO accounting.expense_category (id, tenant_id, name) "
                    "VALUES (:id, :t, 'Fuel')"
                ),
                {"id": str(category_id), "t": str(tenant_id)},
            )

        with pytest.raises(Exception, match="ck_expense_void_together"):
            async with admin_engine.begin() as conn:
                await conn.execute(
                    text(
                        "INSERT INTO accounting.expense (id, tenant_id, expense_date, category_id,"
                        " amount, mode, recorded_by, voided_at) "
                        "VALUES (gen_random_uuid(), :t, '2026-12-20', :c, 10, 'cash',"
                        " gen_random_uuid(), now())"
                    ),
                    {"t": str(tenant_id), "c": str(category_id)},
                )

    async def test_a_tenant_never_sees_another_tenants_expenses(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        mine = await _seed_tenant(admin_engine)
        theirs = await _seed_tenant(admin_engine)
        category = _category(theirs)
        their_expense = _expense(theirs, category.id)
        await _commit(database, theirs, category, their_expense)

        async def everything(_c, e):
            return await e.list_expenses(ExpenseFilter()), await e.count_expenses(ExpenseFilter())

        assert await _read(database, mine, lambda _c, e: e.get_by_id(their_expense.id)) is None
        assert await _read(database, mine, everything) == ([], 0)

    async def test_the_application_role_cannot_write_an_expense_into_another_tenant(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        mine = await _seed_tenant(admin_engine)
        theirs = await _seed_tenant(admin_engine)
        category = _category(theirs)
        await _commit(database, theirs, category)

        with pytest.raises(DBAPIError, match="row-level security"):
            await _commit(database, mine, _expense(theirs, category.id))
