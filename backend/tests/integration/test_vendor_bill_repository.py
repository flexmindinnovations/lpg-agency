"""`SqlAlchemyVendorBillRepository`, against a real PostgreSQL (feature 85)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from lpg.application.common.tenant import RequestTenantContext
from lpg.domain.inventory.vendor_bill import BillHeader, BillLine, PaymentMode, VendorBill
from lpg.infrastructure.persistence.database import Database
from lpg.infrastructure.persistence.repositories.vendor_bill import SqlAlchemyVendorBillRepository
from lpg.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork
from tests.integration.vendor_seed import seed_vendor

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from sqlalchemy.ext.asyncio import AsyncEngine

    from lpg.config.settings import Settings

pytestmark = pytest.mark.integration

TODAY = date(2026, 10, 31)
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


class _Agency:
    def __init__(self, tenant_id: uuid.UUID, vendor_id: uuid.UUID, cylinder_type_id: uuid.UUID):
        self.tenant_id, self.vendor_id, self.cylinder_type_id = (
            tenant_id,
            vendor_id,
            cylinder_type_id,
        )


async def _seed_agency(admin_engine: AsyncEngine) -> _Agency:
    async with admin_engine.begin() as conn:
        tenant_id = uuid.UUID(
            str(
                (
                    await conn.execute(
                        text(
                            "INSERT INTO tenant.tenant (id, name, slug, primary_contact_email) "
                            "VALUES (gen_random_uuid(), 'Bill Test Co', :slug, 'ops@example.com') "
                            "RETURNING id"
                        ),
                        {"slug": f"bill-test-{uuid.uuid4().hex[:10]}"},
                    )
                ).scalar_one()
            )
        )
        cylinder_type_id = uuid.UUID(
            str(
                (
                    await conn.execute(
                        text(
                            "INSERT INTO tenant.cylinder_type (id, tenant_id, name, weight_kg) "
                            "VALUES (gen_random_uuid(), :t, '19kg Commercial', 19) RETURNING id"
                        ),
                        {"t": str(tenant_id)},
                    )
                ).scalar_one()
            )
        )
    vendor_id = await seed_vendor(admin_engine, tenant_id)
    return _Agency(tenant_id, vendor_id, cylinder_type_id)


def _line(agency: _Agency, **overrides: Any) -> BillLine:
    values: dict[str, Any] = {
        "id": uuid.uuid4(),
        "cylinder_type_id": agency.cylinder_type_id,
        "description": "19 kg commercial cylinder",
        "quantity": 10,
        "rate": Decimal("2389.2545"),
        "gst_rate_percent": Decimal("18"),
        "hsn_code": "27111900",
    }
    values.update(overrides)
    return BillLine(**values)


def _bill(
    agency: _Agency, number: str = "B-1", *, lines: list[BillLine] | None = None, **kw: Any
) -> VendorBill:
    return VendorBill(
        bill_id=uuid.uuid4(),
        tenant_id=agency.tenant_id,
        header=BillHeader(
            vendor_id=agency.vendor_id,
            bill_number=number,
            bill_date=kw.pop("bill_date", TODAY),
            terms="CASH",
        ),
        lines=lines or [_line(agency)],
        inter_state=kw.pop("inter_state", False),
        today=TODAY,
        **kw,
    )


async def _commit(database: Database, tenant_id: uuid.UUID, *bills: VendorBill) -> None:
    context = RequestTenantContext(tenant_id=tenant_id)
    async for session in database.open_session(tenant_id=tenant_id):
        async with SqlAlchemyUnitOfWork(session, context) as uow:
            repository = SqlAlchemyVendorBillRepository(uow)
            for bill in bills:
                await repository.save(bill)
            await uow.commit()


async def _read(database: Database, tenant_id: uuid.UUID, action):  # type: ignore[no-untyped-def]
    context = RequestTenantContext(tenant_id=tenant_id)
    async for session in database.open_session(tenant_id=tenant_id):
        return await action(SqlAlchemyVendorBillRepository(SqlAlchemyUnitOfWork(session, context)))
    return None


async def _update(database: Database, tenant_id: uuid.UUID, bill_id: uuid.UUID, change) -> None:  # type: ignore[no-untyped-def]
    context = RequestTenantContext(tenant_id=tenant_id)
    async for session in database.open_session(tenant_id=tenant_id):
        async with SqlAlchemyUnitOfWork(session, context) as uow:
            repository = SqlAlchemyVendorBillRepository(uow)
            bill = await repository.get_by_id(bill_id)
            assert bill is not None
            change(bill)
            await repository.save(bill)
            await uow.commit()


async def _seed_receipt(
    admin_engine: AsyncEngine, agency: _Agency, line_id: uuid.UUID, quantity: int
) -> None:
    async with admin_engine.begin() as conn:
        warehouse_id = (
            await conn.execute(
                text("SELECT id FROM tenant.warehouse WHERE tenant_id = :t LIMIT 1"),
                {"t": str(agency.tenant_id)},
            )
        ).scalar_one_or_none()
        if warehouse_id is None:
            branch_id = (
                await conn.execute(
                    text(
                        "INSERT INTO tenant.branch (id, tenant_id, name) "
                        "VALUES (gen_random_uuid(), :t, 'B') RETURNING id"
                    ),
                    {"t": str(agency.tenant_id)},
                )
            ).scalar_one()
            warehouse_id = (
                await conn.execute(
                    text(
                        "INSERT INTO tenant.warehouse (id, tenant_id, branch_id, name, "
                        "address_line) VALUES (gen_random_uuid(), :t, :b, 'G', '1 Road') "
                        "RETURNING id"
                    ),
                    {"t": str(agency.tenant_id), "b": str(branch_id)},
                )
            ).scalar_one()
        await conn.execute(
            text(
                "INSERT INTO inventory.goods_receipt_note (id, tenant_id, warehouse_id, "
                "cylinder_type_id, quantity_received, source_omc, vendor_id, "
                "vendor_bill_line_id, received_by) VALUES (gen_random_uuid(), :t, :w, :c, :q, "
                "'iocl', :v, :l, :u)"
            ),
            {
                "t": str(agency.tenant_id),
                "w": str(warehouse_id),
                "c": str(agency.cylinder_type_id),
                "q": quantity,
                "v": str(agency.vendor_id),
                "l": str(line_id),
                "u": str(USER),
            },
        )


class TestRoundTrip:
    async def test_a_bill_round_trips_with_lines_and_payments(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        agency = await _seed_agency(admin_engine)
        bill = _bill(agency, lines=[_line(agency), _line(agency, quantity=3, hsn_code=None)])
        bill.record_payment(
            payment_id=uuid.uuid4(),
            amount=Decimal("500.00"),
            paid_on=TODAY,
            mode=PaymentMode.UPI,
            recorded_by=USER,
            today=TODAY,
            reference="UTR1",
        )
        await _commit(database, agency.tenant_id, bill)

        loaded = await _read(database, agency.tenant_id, lambda repo: repo.get_by_id(bill.id))

        assert loaded is not None
        assert loaded.header == bill.header
        assert loaded.lines == bill.lines
        assert loaded.total == bill.total
        assert loaded.tax_split == bill.tax_split
        assert loaded.paid_total == Decimal("500.00")
        assert loaded.payments[0].reference == "UTR1"

    async def test_changes_persist_and_replaced_lines_are_removed(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        agency = await _seed_agency(admin_engine)
        bill = _bill(agency)
        await _commit(database, agency.tenant_id, bill)
        replacement = _line(agency, quantity=2, rate=Decimal("100"))

        def change(b: VendorBill) -> None:
            b.replace_contents(
                header=BillHeader(vendor_id=agency.vendor_id, bill_number="B-9", bill_date=TODAY),
                lines=[replacement],
                inter_state=True,
                round_off=Decimal("0.00"),
                has_receipts=False,
                today=TODAY,
            )

        await _update(database, agency.tenant_id, bill.id, change)
        loaded = await _read(database, agency.tenant_id, lambda repo: repo.get_by_id(bill.id))

        assert loaded is not None
        assert [line.id for line in loaded.lines] == [replacement.id]
        assert loaded.header.bill_number == "B-9"
        assert loaded.inter_state is True

    async def test_a_voided_payment_stays_on_the_record(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        agency = await _seed_agency(admin_engine)
        bill = _bill(agency)
        await _commit(database, agency.tenant_id, bill)
        payment_id = uuid.uuid4()

        def pay(b: VendorBill) -> None:
            b.record_payment(
                payment_id=payment_id,
                amount=Decimal("10.00"),
                paid_on=TODAY,
                mode=PaymentMode.CASH,
                recorded_by=USER,
                today=TODAY,
            )

        def void(b: VendorBill) -> None:
            b.void_payment(
                payment_id=payment_id,
                voided_by=USER,
                reason="Wrong bill",
                now=datetime(2026, 10, 31, tzinfo=UTC),
            )

        await _update(database, agency.tenant_id, bill.id, pay)
        await _update(database, agency.tenant_id, bill.id, void)
        loaded = await _read(database, agency.tenant_id, lambda repo: repo.get_by_id(bill.id))

        assert loaded is not None
        assert loaded.paid_total == Decimal("0.00")
        assert loaded.payments[0].void_reason == "Wrong bill"


class TestNumbers:
    async def test_a_number_is_taken_per_vendor_ignoring_case_until_cancelled(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        agency = await _seed_agency(admin_engine)
        bill = _bill(agency, "INV-77")
        await _commit(database, agency.tenant_id, bill)

        async def in_use(repo: SqlAlchemyVendorBillRepository) -> bool:
            return await repo.number_in_use(agency.vendor_id, "inv-77")

        assert await _read(database, agency.tenant_id, in_use) is True
        assert (
            await _read(
                database,
                agency.tenant_id,
                lambda repo: repo.number_in_use(agency.vendor_id, "inv-77", excluding=bill.id),
            )
            is False
        )
        await _update(
            database,
            agency.tenant_id,
            bill.id,
            lambda b: b.cancel(
                reason="dup", now=datetime(2026, 10, 31, tzinfo=UTC), has_receipts=False
            ),
        )
        assert await _read(database, agency.tenant_id, in_use) is False

    async def test_the_database_refuses_a_duplicate_number(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        agency = await _seed_agency(admin_engine)
        await _commit(database, agency.tenant_id, _bill(agency, "DUP-1"))

        with pytest.raises(IntegrityError):
            await _commit(database, agency.tenant_id, _bill(agency, "dup-1"))


class TestLists:
    async def test_filters_and_counts(self, database: Database, admin_engine: AsyncEngine) -> None:
        agency = await _seed_agency(admin_engine)
        unpaid = _bill(agency, "A-1", bill_date=date(2026, 10, 1))
        part = _bill(agency, "A-2", bill_date=date(2026, 10, 2))
        paid = _bill(agency, "A-3", bill_date=date(2026, 10, 3))
        for bill, amount in ((part, "10.00"), (paid, str(paid.total))):
            bill.record_payment(
                payment_id=uuid.uuid4(),
                amount=Decimal(amount),
                paid_on=TODAY,
                mode=PaymentMode.CASH,
                recorded_by=USER,
                today=TODAY,
            )
        await _commit(database, agency.tenant_id, unpaid, part, paid)
        await _seed_receipt(admin_engine, agency, part.lines[0].id, 4)
        await _seed_receipt(admin_engine, agency, paid.lines[0].id, 10)

        async def numbers(repo: SqlAlchemyVendorBillRepository, **kw: Any) -> list[str]:
            return [entry.bill_number for entry in await repo.list_bills(**kw)]

        everything = await _read(database, agency.tenant_id, lambda r: numbers(r))
        assert everything == ["A-3", "A-2", "A-1"]  # newest bill date first
        for status, expected in (("unpaid", ["A-1"]), ("part_paid", ["A-2"]), ("paid", ["A-3"])):
            got = await _read(
                database, agency.tenant_id, lambda r, s=status: numbers(r, payment_status=s)
            )
            assert got == expected
        for status, expected in (("none", ["A-1"]), ("partial", ["A-2"]), ("complete", ["A-3"])):
            got = await _read(
                database, agency.tenant_id, lambda r, s=status: numbers(r, receipt_status=s)
            )
            assert got == expected
        assert await _read(database, agency.tenant_id, lambda r: r.count_bills()) == 3
        assert await _read(database, agency.tenant_id, lambda r: r.count_bills(search="a-2")) == 1
        assert (
            await _read(
                database, agency.tenant_id, lambda r: r.count_bills(date_from=date(2026, 10, 2))
            )
            == 2
        )
        entries = await _read(database, agency.tenant_id, lambda r: r.list_bills(search="A-2"))
        assert entries[0].billed_quantity == 10
        assert entries[0].received_quantity == 4
        assert entries[0].balance_due == part.total - Decimal("10.00")
        received = await _read(database, agency.tenant_id, lambda r: r.received_by_line(part.id))
        assert received == {part.lines[0].id: 4}

    async def test_cancelled_bills_are_hidden_unless_asked_for(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        agency = await _seed_agency(admin_engine)
        bill = _bill(agency)
        await _commit(database, agency.tenant_id, bill)
        await _update(
            database,
            agency.tenant_id,
            bill.id,
            lambda b: b.cancel(
                reason=None, now=datetime(2026, 10, 31, tzinfo=UTC), has_receipts=False
            ),
        )

        assert await _read(database, agency.tenant_id, lambda r: r.count_bills()) == 0
        assert (
            await _read(database, agency.tenant_id, lambda r: r.count_bills(include_cancelled=True))
            == 1
        )

    async def test_input_gst_adds_up_by_month_and_skips_cancelled(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        agency = await _seed_agency(admin_engine)
        october = _bill(agency, "O-1", bill_date=date(2026, 10, 5))
        october_other_state = _bill(agency, "O-2", bill_date=date(2026, 10, 20), inter_state=True)
        cancelled = _bill(agency, "O-3", bill_date=date(2026, 10, 21))
        await _commit(database, agency.tenant_id, october, october_other_state, cancelled)
        await _update(
            database,
            agency.tenant_id,
            cancelled.id,
            lambda b: b.cancel(
                reason=None, now=datetime(2026, 10, 31, tzinfo=UTC), has_receipts=False
            ),
        )

        months = await _read(
            database,
            agency.tenant_id,
            lambda r: r.input_gst_by_month(date_from=date(2026, 10, 1), date_to=date(2026, 10, 31)),
        )

        assert len(months) == 1
        assert months[0].month == date(2026, 10, 1)
        assert months[0].taxable_value == october.sub_total + october_other_state.sub_total
        assert months[0].cgst == october.tax_split.cgst
        assert months[0].sgst == october.tax_split.sgst
        assert months[0].igst == october_other_state.tax_split.igst


class TestIsolationAndGrants:
    async def test_a_tenant_never_sees_another_tenants_bills(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        mine = await _seed_agency(admin_engine)
        theirs = await _seed_agency(admin_engine)
        their_bill = _bill(theirs)
        await _commit(database, theirs.tenant_id, their_bill)

        assert await _read(database, mine.tenant_id, lambda r: r.get_by_id(their_bill.id)) is None
        assert await _read(database, mine.tenant_id, lambda r: r.list_bills()) == []
        assert await _read(database, mine.tenant_id, lambda r: r.count_bills()) == 0

    async def test_the_application_role_cannot_write_a_bill_into_another_tenant(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        mine = await _seed_agency(admin_engine)
        theirs = await _seed_agency(admin_engine)

        with pytest.raises(DBAPIError, match="row-level security"):
            await _commit(database, mine.tenant_id, _bill(theirs))

    async def test_the_application_role_cannot_delete_a_payment(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        agency = await _seed_agency(admin_engine)
        bill = _bill(agency)
        bill.record_payment(
            payment_id=uuid.uuid4(),
            amount=Decimal("10.00"),
            paid_on=TODAY,
            mode=PaymentMode.CASH,
            recorded_by=USER,
            today=TODAY,
        )
        await _commit(database, agency.tenant_id, bill)

        with pytest.raises(DBAPIError, match="permission denied"):
            async for session in database.open_session(tenant_id=agency.tenant_id):
                await session.execute(text("DELETE FROM inventory.vendor_bill_payment"))
