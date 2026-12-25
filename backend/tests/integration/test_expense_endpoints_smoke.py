"""`/expenses` and `/expense-categories` through the real ASGI stack (feature 87):
who may do what, the rules on an expense, voiding, the list that merges vendor
payments, and the summary."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

import pytest
from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from lpg.infrastructure.identity.password_hasher import Argon2PasswordHasher

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

    from lpg.config.settings import Settings

pytestmark = pytest.mark.integration

PASSWORD = "correct horse battery staple 42"
# The agency's day is India time, which can be a day ahead of UTC.
TODAY = datetime.now(UTC).astimezone(ZoneInfo("Asia/Kolkata")).date()
YESTERDAY = (TODAY - timedelta(days=1)).isoformat()
LAST_WEEK = (TODAY - timedelta(days=7)).isoformat()
LONG_AGO = (TODAY - timedelta(days=100)).isoformat()
EVEN_LONGER_AGO = (TODAY - timedelta(days=101)).isoformat()
TOMORROW = (TODAY + timedelta(days=1)).isoformat()
THIS_MONTH_START = TODAY.replace(day=1).isoformat()


@pytest.fixture
async def client(
    integration_settings: Settings,
    postgres_available: bool,
    redis_available: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[AsyncClient]:
    if not postgres_available:
        pytest.skip("PostgreSQL is not reachable")
    if not redis_available:
        pytest.skip("Redis is not reachable")
    monkeypatch.setenv("LPG_ENVIRONMENT", "local")
    monkeypatch.setenv("LPG_DATABASE_URL", str(integration_settings.database_url))
    monkeypatch.setenv("LPG_REDIS_URL", str(integration_settings.redis_url))

    from lpg.api.app import create_app
    from lpg.config.settings import get_settings

    get_settings.cache_clear()
    app: FastAPI = create_app(integration_settings)
    async with (
        LifespanManager(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as http_client,
    ):
        yield http_client
    get_settings.cache_clear()


@pytest.fixture
async def admin_engine_lpg_test(postgres_available: bool) -> AsyncIterator[AsyncEngine]:
    if not postgres_available:
        pytest.skip("PostgreSQL is not reachable")
    engine = create_async_engine(
        "postgresql+asyncpg://lpg_admin:dev_only_not_a_real_secret@localhost:5433/lpg_test"
    )
    try:
        yield engine
    finally:
        await engine.dispose()


async def _seed_tenant(engine: AsyncEngine) -> uuid.UUID:
    async with engine.begin() as conn:
        tenant_id = (
            await conn.execute(
                text(
                    "INSERT INTO tenant.tenant (id, name, slug, primary_contact_email) "
                    "VALUES (gen_random_uuid(), 'Expense Smoke Tenant', :slug, 'ops@example.com') "
                    "RETURNING id"
                ),
                {"slug": f"expense-smoke-{uuid.uuid4().hex[:10]}"},
            )
        ).scalar_one()
    return uuid.UUID(str(tenant_id))


async def _seed_user(
    engine: AsyncEngine, settings: Settings, *, tenant_id: uuid.UUID, role: str
) -> str:
    email = f"{uuid.uuid4().hex}@expense-smoke.example"
    password_hash = Argon2PasswordHasher(settings).hash(PASSWORD)
    async with engine.begin() as conn:
        user_id = (
            await conn.execute(
                text(
                    "INSERT INTO identity.identity_user "
                    "(id, tenant_id, email, password_hash, role) "
                    "VALUES (gen_random_uuid(), :tenant_id, :email, :password_hash, :role) "
                    "RETURNING id"
                ),
                {
                    "tenant_id": str(tenant_id),
                    "email": email,
                    "password_hash": password_hash,
                    "role": role,
                },
            )
        ).scalar_one()
        await conn.execute(
            text(
                "INSERT INTO identity.identity_user_permission "
                "(id, user_id, permission_id, created_at) "
                "SELECT gen_random_uuid(), :user_id, rp.permission_id, now() "
                "FROM identity.role_permission rp "
                "JOIN identity.role r ON r.id = rp.role_id "
                "WHERE r.code = :role"
            ),
            {"user_id": user_id, "role": role},
        )
    return email


async def _headers(client: AsyncClient, email: str) -> dict[str, str]:
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


class _Agency:
    def __init__(
        self,
        people: dict[str, dict[str, str]],
        cylinder_type_id: str,
        vehicle_id: str,
        other_vehicle_id: str,
        tenant_id: uuid.UUID,
    ):
        self.people = people
        self.cylinder_type_id = cylinder_type_id
        self.vehicle_id = vehicle_id
        self.other_vehicle_id = other_vehicle_id
        self.tenant_id = tenant_id


async def _vehicle(conn: AsyncConnection, tenant_id: uuid.UUID, branch_id: object) -> uuid.UUID:
    vehicle_id = (
        await conn.execute(
            text(
                "INSERT INTO delivery.vehicle "
                "(id, tenant_id, branch_id, registration_number, make, model, capacity_units) "
                "VALUES (gen_random_uuid(), :t, :b, :reg, 'Tata', 'Ace', 50) RETURNING id"
            ),
            {"t": str(tenant_id), "b": str(branch_id), "reg": f"MH-{uuid.uuid4().hex[:8]}"},
        )
    ).scalar_one()
    return uuid.UUID(str(vehicle_id))


@pytest.fixture
async def agency(
    client: AsyncClient, admin_engine_lpg_test: AsyncEngine, integration_settings: Settings
) -> _Agency:
    mine = await _seed_tenant(admin_engine_lpg_test)
    theirs = await _seed_tenant(admin_engine_lpg_test)
    async with admin_engine_lpg_test.begin() as conn:
        await conn.execute(
            text(
                "UPDATE tenant.tenant SET legal_name = 'MK Star Energy', "
                "address_line_1 = '1 Road', city = 'Pune', state_code = '27', "
                "pincode = '412308' WHERE id = :t"
            ),
            {"t": str(mine)},
        )
        cylinder_type_id = (
            await conn.execute(
                text(
                    "INSERT INTO tenant.cylinder_type (id, tenant_id, name, weight_kg, "
                    "hsn_code, gst_rate_percent) VALUES (gen_random_uuid(), :t, "
                    "'21 kg Commercial', 21, '27111900', 18) RETURNING id"
                ),
                {"t": str(mine)},
            )
        ).scalar_one()
        branch_id = (
            await conn.execute(
                text(
                    "INSERT INTO tenant.branch (id, tenant_id, name) "
                    "VALUES (gen_random_uuid(), :t, 'Main') RETURNING id"
                ),
                {"t": str(mine)},
            )
        ).scalar_one()
        vehicle_id = await _vehicle(conn, mine, branch_id)
        other_branch = (
            await conn.execute(
                text(
                    "INSERT INTO tenant.branch (id, tenant_id, name) "
                    "VALUES (gen_random_uuid(), :t, 'Other') RETURNING id"
                ),
                {"t": str(theirs)},
            )
        ).scalar_one()
        other_vehicle_id = await _vehicle(conn, theirs, other_branch)

    async def sign_in(tenant: uuid.UUID, role: str) -> dict[str, str]:
        email = await _seed_user(
            admin_engine_lpg_test, integration_settings, tenant_id=tenant, role=role
        )
        return await _headers(client, email)

    people = {
        "admin": await sign_in(mine, "agency_admin"),
        "manager": await sign_in(mine, "manager"),
        "accountant": await sign_in(mine, "accountant"),
        "clerk": await sign_in(mine, "warehouse_staff"),
        "other_admin": await sign_in(theirs, "agency_admin"),
    }
    return _Agency(people, str(cylinder_type_id), str(vehicle_id), str(other_vehicle_id), mine)


async def _category(client: AsyncClient, agency: _Agency, name: str | None = None) -> str:
    created = await client.post(
        "/api/v1/expense-categories",
        json={"name": name or f"Fuel {uuid.uuid4().hex[:6]}"},
        headers=agency.people["admin"],
    )
    assert created.status_code == 201, created.text
    return str(created.json()["id"])


def _body(category_id: str, **overrides: object) -> dict[str, object]:
    return {
        "expense_date": YESTERDAY,
        "category_id": category_id,
        "amount": "1250.00",
        "mode": "cash",
        "paid_to": "Sharma Petrol Pump",
        **overrides,
    }


async def _record(
    client: AsyncClient, agency: _Agency, category_id: str, who: str = "accountant", **kw: object
) -> dict:  # type: ignore[type-arg]
    response = await client.post(
        "/api/v1/expenses", json=_body(category_id, **kw), headers=agency.people[who]
    )
    assert response.status_code == 201, response.text
    return response.json()  # type: ignore[no-any-return]


class TestWhoMayDoWhat:
    async def test_an_accountant_records_and_everyone_who_reads_sees_it(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        category_id = await _category(client, agency, "Fuel")
        expense = await _record(client, agency, category_id, vehicle_id=agency.vehicle_id)

        assert expense["category_name"] == "Fuel"
        assert expense["amount"] == "1250.00"
        assert expense["vehicle_id"] == agency.vehicle_id
        assert expense["vehicle_registration"].startswith("MH-")
        assert expense["is_voided"] is False
        for who in ("admin", "manager", "accountant"):
            fetched = await client.get(
                f"/api/v1/expenses/{expense['id']}", headers=agency.people[who]
            )
            assert fetched.status_code == 200, (who, fetched.text)

    async def test_a_manager_reads_but_cannot_record_change_or_void(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        category_id = await _category(client, agency)
        expense = await _record(client, agency, category_id)
        manager = agency.people["manager"]

        assert (await client.get("/api/v1/expenses", headers=manager)).status_code == 200
        assert (
            await client.get("/api/v1/expenses/summary", params=_period(), headers=manager)
        ).status_code == 200
        assert (await client.get("/api/v1/expense-categories", headers=manager)).status_code == 200
        assert (
            await client.post("/api/v1/expenses", json=_body(category_id), headers=manager)
        ).status_code == 403
        assert (
            await client.put(
                f"/api/v1/expenses/{expense['id']}", json=_body(category_id), headers=manager
            )
        ).status_code == 403
        assert (
            await client.post(
                f"/api/v1/expenses/{expense['id']}/void", json={"reason": "x"}, headers=manager
            )
        ).status_code == 403

    async def test_warehouse_staff_cannot_see_expenses_at_all(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        clerk = agency.people["clerk"]

        for url in ("/api/v1/expenses", "/api/v1/expense-categories"):
            assert (await client.get(url, headers=clerk)).status_code == 403
        assert (
            await client.get("/api/v1/expenses/summary", params=_period(), headers=clerk)
        ).status_code == 403

    async def test_only_an_admin_voids_an_expense_or_manages_categories(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        category_id = await _category(client, agency)
        expense = await _record(client, agency, category_id)
        accountant = agency.people["accountant"]

        assert (
            await client.post(
                f"/api/v1/expenses/{expense['id']}/void", json={"reason": "x"}, headers=accountant
            )
        ).status_code == 403
        assert (
            await client.post(
                "/api/v1/expense-categories", json={"name": "Rent"}, headers=accountant
            )
        ).status_code == 403
        assert (
            await client.put(
                f"/api/v1/expense-categories/{category_id}",
                json={"name": "Rent", "is_active": True},
                headers=accountant,
            )
        ).status_code == 403

    async def test_an_agency_never_sees_another_agencys_expenses(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        category_id = await _category(client, agency)
        expense = await _record(client, agency, category_id)
        other = agency.people["other_admin"]

        assert (
            await client.get(f"/api/v1/expenses/{expense['id']}", headers=other)
        ).status_code == 404
        assert (await client.get("/api/v1/expenses", headers=other)).json()["total"] == 0
        assert (await client.get("/api/v1/expense-categories", headers=other)).json() == []
        assert (
            await client.put(
                f"/api/v1/expenses/{expense['id']}", json=_body(category_id), headers=other
            )
        ).status_code == 404


def _period() -> dict[str, str]:
    return {"date_from": THIS_MONTH_START, "date_to": TODAY.isoformat()}


class TestBillPhoto:
    async def _upload(self, client: AsyncClient, agency: _Agency, who: str = "accountant") -> str:
        response = await client.post(
            "/api/v1/expenses/bills",
            files={"file": ("pump bill.jpg", b"\xff\xd8\xff\xe0fakejpeg", "image/jpeg")},
            headers=agency.people[who],
        )
        assert response.status_code == 201, response.text
        ref: str = response.json()["bill_ref"]
        if who != "other_admin":
            assert ref.startswith(f"tenant/{agency.tenant_id}/expense-bills/")
        assert ref.endswith("_pump_bill.jpg")
        return ref

    async def test_upload_attach_read_back_replace_and_remove(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        category_id = await _category(client, agency)
        accountant = agency.people["accountant"]
        first = await self._upload(client, agency)

        recorded = await _record(client, agency, category_id, bill_ref=first)
        assert recorded["bill_ref"] == first
        assert recorded["bill_url"]
        read = await client.get(f"/api/v1/expenses/{recorded['id']}", headers=accountant)
        assert read.json()["bill_url"]

        second = await self._upload(client, agency)
        changed = await client.put(
            f"/api/v1/expenses/{recorded['id']}",
            json=_body(category_id, bill_ref=second),
            headers=accountant,
        )
        assert changed.status_code == 200, changed.text
        assert changed.json()["bill_ref"] == second

        removed = await client.put(
            f"/api/v1/expenses/{recorded['id']}",
            json=_body(category_id, bill_ref=None),
            headers=accountant,
        )
        assert removed.json()["bill_ref"] is None
        assert removed.json()["bill_url"] is None

    async def test_an_expense_without_a_bill_has_no_link(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        recorded = await _record(client, agency, await _category(client, agency))

        assert recorded["bill_ref"] is None
        assert recorded["bill_url"] is None

    async def test_a_reference_to_another_agencys_file_is_refused(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        category_id = await _category(client, agency)
        theirs = await self._upload(client, agency, who="other_admin")

        response = await client.post(
            "/api/v1/expenses",
            json=_body(category_id, bill_ref=theirs),
            headers=agency.people["accountant"],
        )

        assert response.status_code == 409, response.text
        assert "uploading it with the expense" in response.json()["detail"]

    async def test_only_images_and_pdfs_are_accepted_and_only_by_those_who_manage(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        bad = await client.post(
            "/api/v1/expenses/bills",
            files={"file": ("x.exe", b"MZ", "application/octet-stream")},
            headers=agency.people["accountant"],
        )
        manager = await client.post(
            "/api/v1/expenses/bills",
            files={"file": ("a.jpg", b"\xff\xd8\xff\xe0x", "image/jpeg")},
            headers=agency.people["manager"],
        )

        assert bad.status_code == 422
        assert manager.status_code == 403


class TestTheRules:
    async def test_bad_amounts_and_dates_are_refused_with_a_reason(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        category_id = await _category(client, agency)
        accountant = agency.people["accountant"]

        for overrides, reason in (
            ({"amount": "0"}, "more than 0"),
            ({"amount": "10.005"}, "two decimal places"),
            ({"expense_date": TOMORROW}, "cannot be in the future"),
        ):
            response = await client.post(
                "/api/v1/expenses", json=_body(category_id, **overrides), headers=accountant
            )
            assert response.status_code == 409, (overrides, response.text)
            assert reason in response.json()["detail"]

    async def test_an_unknown_payment_mode_is_refused(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        category_id = await _category(client, agency)

        response = await client.post(
            "/api/v1/expenses",
            json=_body(category_id, mode="barter"),
            headers=agency.people["accountant"],
        )

        assert response.status_code == 422

    async def test_only_an_admin_may_date_an_expense_more_than_90_days_back(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        category_id = await _category(client, agency)

        refused = await client.post(
            "/api/v1/expenses",
            json=_body(category_id, expense_date=LONG_AGO),
            headers=agency.people["accountant"],
        )
        by_admin = await _record(client, agency, category_id, "admin", expense_date=LONG_AGO)

        assert refused.status_code == 422
        assert "90 days" in refused.text
        assert by_admin["expense_date"] == LONG_AGO

    async def test_the_90_day_limit_applies_only_when_the_date_is_changed(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        category_id = await _category(client, agency)
        old = await _record(client, agency, category_id, "admin", expense_date=LONG_AGO)
        url = f"/api/v1/expenses/{old['id']}"
        accountant = agency.people["accountant"]

        same_date = await client.put(
            url, json=_body(category_id, expense_date=LONG_AGO, notes="Checked"), headers=accountant
        )
        moved = await client.put(
            url, json=_body(category_id, expense_date=EVEN_LONGER_AGO), headers=accountant
        )

        assert same_date.status_code == 200, same_date.text
        assert same_date.json()["notes"] == "Checked"
        assert moved.status_code == 422
        assert "90 days" in moved.text

    async def test_a_switched_off_category_is_not_offered_but_stays_on_old_expenses(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        category_id = await _category(client, agency, "Tea")
        old = await _record(client, agency, category_id)
        admin = agency.people["admin"]

        off = await client.put(
            f"/api/v1/expense-categories/{category_id}",
            json={"name": "Tea", "is_active": False},
            headers=admin,
        )
        refused = await client.post(
            "/api/v1/expenses", json=_body(category_id), headers=agency.people["accountant"]
        )
        edited = await client.put(
            f"/api/v1/expenses/{old['id']}",
            json=_body(category_id, notes="Still fine"),
            headers=agency.people["accountant"],
        )
        active = await client.get(
            "/api/v1/expense-categories", params={"active_only": "true"}, headers=admin
        )
        everything = await client.get("/api/v1/expense-categories", headers=admin)

        assert off.status_code == 200
        assert refused.status_code == 422
        assert "switched off" in refused.text
        assert edited.status_code == 200
        assert category_id not in [c["id"] for c in active.json()]
        assert category_id in [c["id"] for c in everything.json()]

    async def test_a_category_of_another_agency_or_none_at_all_is_refused(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        theirs = await client.post(
            "/api/v1/expense-categories",
            json={"name": "Theirs"},
            headers=agency.people["other_admin"],
        )
        accountant = agency.people["accountant"]

        for category_id in (theirs.json()["id"], str(uuid.uuid4())):
            response = await client.post(
                "/api/v1/expenses", json=_body(category_id), headers=accountant
            )
            assert response.status_code == 422, response.text

    async def test_a_vehicle_of_another_agency_is_refused(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        category_id = await _category(client, agency)

        response = await client.post(
            "/api/v1/expenses",
            json=_body(category_id, vehicle_id=agency.other_vehicle_id),
            headers=agency.people["accountant"],
        )

        assert response.status_code == 422
        assert "vehicles" in response.text

    async def test_a_trip_that_does_not_exist_is_refused(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        category_id = await _category(client, agency)

        response = await client.post(
            "/api/v1/expenses",
            json=_body(category_id, route_id=str(uuid.uuid4())),
            headers=agency.people["accountant"],
        )

        assert response.status_code == 422
        assert "trips" in response.text


class TestVoiding:
    async def test_a_voided_expense_stays_listed_but_counts_nowhere(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        category_id = await _category(client, agency, "Rent")
        kept = await _record(client, agency, category_id, amount="100.00")
        wrong = await _record(client, agency, category_id, amount="900.00")
        admin = agency.people["admin"]

        voided = await client.post(
            f"/api/v1/expenses/{wrong['id']}/void", json={"reason": "Entered twice"}, headers=admin
        )
        listed = await client.get("/api/v1/expenses", headers=admin)
        hidden = await client.get(
            "/api/v1/expenses", params={"include_voided": "false"}, headers=admin
        )
        summary = await client.get("/api/v1/expenses/summary", params=_period(), headers=admin)

        assert voided.status_code == 200, voided.text
        assert voided.json()["is_voided"] is True
        assert voided.json()["void_reason"] == "Entered twice"
        rows = {row["id"]: row for row in listed.json()["items"]}
        assert rows[wrong["id"]]["is_voided"] is True
        assert [row["id"] for row in hidden.json()["items"]] == [kept["id"]]
        assert summary.json()["expenses_total"] == "100.00"

    async def test_a_reason_is_required_and_a_voided_expense_is_closed(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        category_id = await _category(client, agency)
        expense = await _record(client, agency, category_id)
        admin = agency.people["admin"]
        url = f"/api/v1/expenses/{expense['id']}"

        blank = await client.post(f"{url}/void", json={"reason": "  "}, headers=admin)
        ok = await client.post(f"{url}/void", json={"reason": "Wrong"}, headers=admin)
        again = await client.post(f"{url}/void", json={"reason": "Again"}, headers=admin)
        changed = await client.put(
            url, json=_body(category_id), headers=agency.people["accountant"]
        )

        assert blank.status_code == 409
        assert ok.status_code == 200
        assert again.status_code == 409
        assert changed.status_code == 409


class TestListAndSummary:
    async def test_list_filters_and_pages(self, client: AsyncClient, agency: _Agency) -> None:
        fuel = await _category(client, agency, "Fuel")
        rent = await _category(client, agency, "Rent")
        await _record(client, agency, fuel, vehicle_id=agency.vehicle_id, notes="Diesel")
        await _record(client, agency, rent, amount="18000.00", mode="bank_transfer")
        admin = agency.people["admin"]

        async def total(**params: str) -> int:
            response = await client.get("/api/v1/expenses", params=params, headers=admin)
            assert response.status_code == 200, response.text
            return int(response.json()["total"])

        assert await total() == 2
        assert await total(category_id=rent) == 1
        assert await total(vehicle_id=agency.vehicle_id) == 1
        assert await total(mode="bank_transfer") == 1
        assert await total(search="diesel") == 1
        assert await total(date_from=TODAY.isoformat()) == 0
        page = await client.get("/api/v1/expenses", params={"limit": "1"}, headers=admin)
        assert len(page.json()["items"]) == 1
        assert page.json()["total"] == 2

    async def test_the_summary_totals_by_category_and_by_vehicle(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        fuel = await _category(client, agency, "Fuel")
        rent = await _category(client, agency, "Rent")
        await _record(client, agency, fuel, amount="1000.50", vehicle_id=agency.vehicle_id)
        await _record(client, agency, fuel, amount="499.50", vehicle_id=agency.vehicle_id)
        await _record(client, agency, rent, amount="18000.00")

        summary = (
            await client.get(
                "/api/v1/expenses/summary", params=_period(), headers=agency.people["admin"]
            )
        ).json()

        assert summary["expenses_total"] == "19500.00"
        assert summary["total"] == "19500.00"
        assert [(c["name"], c["total"], c["count"]) for c in summary["by_category"]] == [
            ("Rent", "18000.00", 1),
            ("Fuel", "1500.00", 2),
        ]
        assert [(v["total"], v["count"]) for v in summary["by_vehicle"]] == [("1500.00", 2)]

    async def test_a_period_must_be_in_order_and_at_most_a_year(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        admin = agency.people["admin"]

        backwards = await client.get(
            "/api/v1/expenses/summary",
            params={"date_from": TODAY.isoformat(), "date_to": LAST_WEEK},
            headers=admin,
        )
        too_long = await client.get(
            "/api/v1/expenses/summary",
            params={"date_from": "2024-01-01", "date_to": TODAY.isoformat()},
            headers=admin,
        )

        assert backwards.status_code == 422
        assert too_long.status_code == 422


class TestVendorPayments:
    async def _pay_a_bill(self, client: AsyncClient, agency: _Agency, amount: str) -> dict:  # type: ignore[type-arg]
        vendor = await client.post(
            "/api/v1/vendors",
            json={
                "name": f"Supergas {uuid.uuid4().hex[:6]}",
                "omc": "supergas",
                "phone": "98765 43210",
                "state_code": "27",
            },
            headers=agency.people["admin"],
        )
        assert vendor.status_code == 201, vendor.text
        bill = await client.post(
            "/api/v1/vendor-bills",
            json={
                "vendor_id": vendor.json()["id"],
                "bill_number": f"SG-{uuid.uuid4().hex[:6]}",
                "bill_date": LAST_WEEK,
                "lines": [
                    {"cylinder_type_id": agency.cylinder_type_id, "quantity": 10, "rate": "100"}
                ],
            },
            headers=agency.people["accountant"],
        )
        assert bill.status_code == 201, bill.text
        paid = await client.post(
            f"/api/v1/vendor-bills/{bill.json()['id']}/payments",
            json={"amount": amount, "paid_on": YESTERDAY, "mode": "bank_transfer"},
            headers=agency.people["accountant"],
        )
        assert paid.status_code in (200, 201), paid.text
        return bill.json()  # type: ignore[no-any-return]

    async def test_a_payment_to_a_vendor_is_spend_on_the_day_it_was_paid(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        fuel = await _category(client, agency, "Fuel")
        await _record(client, agency, fuel, amount="500.00")
        bill = await self._pay_a_bill(client, agency, "400.00")
        admin = agency.people["admin"]

        listed = (await client.get("/api/v1/expenses", headers=admin)).json()
        summary = (
            await client.get("/api/v1/expenses/summary", params=_period(), headers=admin)
        ).json()

        payment = next(row for row in listed["items"] if row["source"] == "vendor_payment")
        assert payment["amount"] == "400.00"
        assert payment["entry_date"] == YESTERDAY
        assert payment["vendor_bill_id"] == bill["id"]
        assert payment["bill_number"] == bill["bill_number"]
        assert payment["category_id"] is None
        assert listed["total"] == 2
        assert summary["vendor_purchases_total"] == "400.00"
        assert summary["vendor_payment_count"] == 1
        assert summary["vendor_purchases_included"] is True
        assert summary["expenses_total"] == "500.00"
        assert summary["total"] == "900.00"

    async def test_a_category_or_vehicle_filter_leaves_vendor_payments_out(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        fuel = await _category(client, agency, "Fuel")
        await _record(client, agency, fuel)
        await self._pay_a_bill(client, agency, "400.00")
        admin = agency.people["admin"]

        by_category = await client.get(
            "/api/v1/expenses", params={"category_id": fuel}, headers=admin
        )

        assert [row["source"] for row in by_category.json()["items"]] == ["expense"]

    async def test_a_voided_payment_drops_out_of_the_total(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        bill = await self._pay_a_bill(client, agency, "400.00")
        admin = agency.people["admin"]
        payment_id = (await client.get(f"/api/v1/vendor-bills/{bill['id']}", headers=admin)).json()[
            "payments"
        ][0]["id"]
        voided = await client.post(
            f"/api/v1/vendor-bills/{bill['id']}/payments/{payment_id}/void",
            json={"reason": "Bounced"},
            headers=admin,
        )
        assert voided.status_code == 200, voided.text

        summary = (
            await client.get("/api/v1/expenses/summary", params=_period(), headers=admin)
        ).json()

        assert summary["vendor_purchases_total"] == "0.00"
        assert summary["vendor_payment_count"] == 0

    async def test_with_purchases_off_vendor_payments_are_not_spend(
        self, client: AsyncClient, agency: _Agency, admin_engine_lpg_test: AsyncEngine
    ) -> None:
        await self._pay_a_bill(client, agency, "400.00")
        async with admin_engine_lpg_test.begin() as conn:
            await conn.execute(
                text(
                    "UPDATE platform.tenant_module_setting SET enabled = false "
                    "WHERE tenant_id = :t AND module_key = 'purchases'"
                ),
                {"t": str(agency.tenant_id)},
            )
        admin = agency.people["admin"]

        listed = (await client.get("/api/v1/expenses", headers=admin)).json()
        summary = (
            await client.get("/api/v1/expenses/summary", params=_period(), headers=admin)
        ).json()

        assert listed["total"] == 0
        assert summary["vendor_purchases_included"] is False
        assert summary["vendor_purchases_total"] == "0.00"
        assert summary["total"] == "0.00"


class TestCategories:
    async def test_names_are_unique_ignoring_case_and_can_be_changed(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        admin = agency.people["admin"]
        fuel = await _category(client, agency, "Fuel")
        rent = await _category(client, agency, "Rent")

        duplicate = await client.post(
            "/api/v1/expense-categories", json={"name": "  fuel "}, headers=admin
        )
        renamed = await client.put(
            f"/api/v1/expense-categories/{fuel}",
            json={"name": "Diesel and petrol", "is_active": True},
            headers=admin,
        )
        clash = await client.put(
            f"/api/v1/expense-categories/{rent}",
            json={"name": "diesel AND petrol", "is_active": True},
            headers=admin,
        )
        same_name = await client.put(
            f"/api/v1/expense-categories/{rent}",
            json={"name": "Rent", "is_active": False},
            headers=admin,
        )
        missing = await client.put(
            f"/api/v1/expense-categories/{uuid.uuid4()}",
            json={"name": "Nothing", "is_active": True},
            headers=admin,
        )

        assert duplicate.status_code == 409
        assert renamed.status_code == 200
        assert renamed.json()["name"] == "Diesel and petrol"
        assert clash.status_code == 409
        assert same_name.status_code == 200
        assert same_name.json()["is_active"] is False
        assert missing.status_code == 404

    async def test_the_list_is_alphabetical(self, client: AsyncClient, agency: _Agency) -> None:
        for name in ("Rent", "Fuel", "bank charges"):
            await _category(client, agency, name)

        names = [
            c["name"]
            for c in (
                await client.get("/api/v1/expense-categories", headers=agency.people["admin"])
            ).json()
        ]

        assert names == ["bank charges", "Fuel", "Rent"]


class TestAuditTrail:
    async def test_recording_changing_and_voiding_write_audit_rows(
        self, client: AsyncClient, agency: _Agency, admin_engine_lpg_test: AsyncEngine
    ) -> None:
        category_id = await _category(client, agency)
        expense = await _record(client, agency, category_id)
        await client.put(
            f"/api/v1/expenses/{expense['id']}",
            json=_body(category_id, amount="1300.00"),
            headers=agency.people["accountant"],
        )
        await client.post(
            f"/api/v1/expenses/{expense['id']}/void",
            json={"reason": "Wrong"},
            headers=agency.people["admin"],
        )

        async with admin_engine_lpg_test.connect() as conn:
            actions = (
                (
                    await conn.execute(
                        text(
                            "SELECT action FROM audit.audit_log "
                            "WHERE entity_name = 'expense' AND entity_id = :id "
                            "ORDER BY performed_at"
                        ),
                        {"id": expense["id"]},
                    )
                )
                .scalars()
                .all()
            )

        assert [a.upper() for a in actions] == ["CREATE", "UPDATE", "UPDATE"]


class TestModuleSwitch:
    async def test_with_expenses_switched_off_every_expense_route_is_refused(
        self, client: AsyncClient, agency: _Agency, admin_engine_lpg_test: AsyncEngine
    ) -> None:
        async with admin_engine_lpg_test.begin() as conn:
            await conn.execute(
                text(
                    "UPDATE platform.tenant_module_setting SET enabled = false "
                    "WHERE tenant_id = :t AND module_key = 'expenses'"
                ),
                {"t": str(agency.tenant_id)},
            )
        admin = agency.people["admin"]

        for url in ("/api/v1/expenses", "/api/v1/expense-categories"):
            response = await client.get(url, headers=admin)
            assert response.status_code == 403, (url, response.text)
            assert "expenses" in response.text.lower()
        summary = await client.get("/api/v1/expenses/summary", params=_period(), headers=admin)
        assert summary.status_code == 403
        # Another module is untouched.
        assert (await client.get("/api/v1/vendors", headers=admin)).status_code == 200
