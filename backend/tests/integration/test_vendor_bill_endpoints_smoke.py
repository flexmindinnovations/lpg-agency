"""`/vendor-bills` through the real ASGI stack (feature 85): who may do what, the
figures of a bill, payments, receiving against a bill line and linking a receipt."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest
from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from lpg.infrastructure.identity.password_hasher import Argon2PasswordHasher

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import AsyncEngine

    from lpg.config.settings import Settings

pytestmark = pytest.mark.integration

PASSWORD = "correct horse battery staple 42"
GSTIN_MH = "27AAPFU0939F1ZV"
VENDOR = {
    "name": "Supergas Pune Plant",
    "omc": "supergas",
    "phone": "98765 43210",
    "gstin": GSTIN_MH,
}
YESTERDAY = (datetime.now(UTC) - timedelta(days=1)).date().isoformat()
LAST_WEEK = (datetime.now(UTC) - timedelta(days=7)).date().isoformat()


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
                    "VALUES (gen_random_uuid(), 'Bill Smoke Tenant', :slug, 'ops@example.com') "
                    "RETURNING id"
                ),
                {"slug": f"bill-smoke-{uuid.uuid4().hex[:10]}"},
            )
        ).scalar_one()
    return uuid.UUID(str(tenant_id))


async def _seed_user(
    engine: AsyncEngine, settings: Settings, *, tenant_id: uuid.UUID, role: str
) -> str:
    email = f"{uuid.uuid4().hex}@bill-smoke.example"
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
    def __init__(self, people: dict[str, dict[str, str]], cylinder_type_id: str, warehouse_id: str):
        self.people = people
        self.cylinder_type_id = cylinder_type_id
        self.warehouse_id = warehouse_id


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
        warehouse_id = (
            await conn.execute(
                text(
                    "INSERT INTO tenant.warehouse (id, tenant_id, branch_id, name, address_line) "
                    "VALUES (gen_random_uuid(), :t, :b, 'Godown', '1 Road') RETURNING id"
                ),
                {"t": str(mine), "b": str(branch_id)},
            )
        ).scalar_one()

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
    return _Agency(people, str(cylinder_type_id), str(warehouse_id))


async def _vendor(client: AsyncClient, agency: _Agency, **overrides: object) -> str:
    created = await client.post(
        "/api/v1/vendors",
        json={
            **VENDOR,
            "name": f"Supergas {uuid.uuid4().hex[:6]}",
            "gstin": None,
            "state_code": "27",
            **overrides,
        },
        headers=agency.people["admin"],
    )
    assert created.status_code == 201, created.text
    return str(created.json()["id"])


def _bill_body(agency: _Agency, vendor_id: str, **overrides: object) -> dict[str, object]:
    return {
        "vendor_id": vendor_id,
        "bill_number": f"SG-{uuid.uuid4().hex[:6]}",
        "bill_date": LAST_WEEK,
        "due_date": YESTERDAY,
        "terms": "CASH",
        "lines": [
            {"cylinder_type_id": agency.cylinder_type_id, "quantity": 55, "rate": "2389.2545"}
        ],
        **overrides,
    }


async def _record(client: AsyncClient, agency: _Agency, vendor_id: str, **kw: object) -> dict:  # type: ignore[type-arg]
    response = await client.post(
        "/api/v1/vendor-bills",
        json=_bill_body(agency, vendor_id, **kw),
        headers=agency.people["accountant"],
    )
    assert response.status_code == 201, response.text
    return response.json()  # type: ignore[no-any-return]


class TestVendorBillsThroughTheRealStack:
    async def test_a_bill_gets_its_figures_and_the_right_tax_split(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        same_state = await _record(client, agency, await _vendor(client, agency))
        other_state = await _record(client, agency, await _vendor(client, agency, state_code="29"))

        assert same_state["sub_total"] == "131409.00"
        assert (same_state["cgst"], same_state["sgst"], same_state["igst"]) == (
            "11826.81",
            "11826.81",
            "0.00",
        )
        assert same_state["total"] == "155062.62"
        assert same_state["lines"][0]["description"] == "21 kg Commercial"
        assert same_state["lines"][0]["hsn_code"] == "27111900"
        assert (same_state["payment_status"], same_state["receipt_status"]) == ("unpaid", "none")
        assert (other_state["igst"], other_state["cgst"]) == ("23653.62", "0.00")

    async def test_who_may_do_what(self, client: AsyncClient, agency: _Agency) -> None:
        people = agency.people
        vendor_id = await _vendor(client, agency)
        bill = await _record(client, agency, vendor_id)
        url = f"/api/v1/vendor-bills/{bill['id']}"
        pay = {"amount": "100.00", "paid_on": YESTERDAY, "mode": "cash"}

        # Reading: anyone who can read inventory.
        assert (await client.get(url, headers=people["clerk"])).status_code == 200
        # Recording and changing bills: not the clerk.
        denied = await client.post(
            "/api/v1/vendor-bills", json=_bill_body(agency, vendor_id), headers=people["clerk"]
        )
        assert denied.status_code == 403
        assert (
            await client.post(f"{url}/cancel", json={}, headers=people["clerk"])
        ).status_code == 403
        # Paying: accountant and admin, not the manager or clerk.
        for who in ("manager", "clerk"):
            assert (
                await client.post(f"{url}/payments", json=pay, headers=people[who])
            ).status_code == 403
        assert (
            await client.post(f"{url}/payments", json=pay, headers=people["accountant"])
        ).status_code == 201
        # Voiding: an admin only.
        payment_id = (await client.get(url, headers=people["admin"])).json()["payments"][0]["id"]
        void = {"reason": "Wrong bill"}
        assert (
            await client.post(
                f"{url}/payments/{payment_id}/void", json=void, headers=people["accountant"]
            )
        ).status_code == 403
        voided = await client.post(
            f"{url}/payments/{payment_id}/void", json=void, headers=people["admin"]
        )
        assert voided.status_code == 200, voided.text
        assert voided.json()["paid_total"] == "0.00"
        assert voided.json()["payments"][0]["is_voided"] is True

    async def test_payments_follow_the_balance(self, client: AsyncClient, agency: _Agency) -> None:
        bill = await _record(client, agency, await _vendor(client, agency))
        url = f"/api/v1/vendor-bills/{bill['id']}/payments"
        headers = agency.people["accountant"]

        part = await client.post(
            url, json={"amount": "55062.62", "paid_on": YESTERDAY, "mode": "upi"}, headers=headers
        )
        assert part.json()["payment_status"] == "part_paid"
        assert part.json()["balance_due"] == "100000.00"
        too_much = await client.post(
            url, json={"amount": "100000.01", "paid_on": YESTERDAY, "mode": "cash"}, headers=headers
        )
        assert too_much.status_code == 409
        assert "balance due" in too_much.json()["detail"]
        rest = await client.post(
            url,
            json={"amount": "100000.00", "paid_on": YESTERDAY, "mode": "bank_transfer"},
            headers=headers,
        )
        assert (rest.json()["payment_status"], rest.json()["balance_due"]) == ("paid", "0.00")

    async def test_receiving_against_a_line_and_what_it_locks(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        people = agency.people
        vendor_id = await _vendor(client, agency)
        bill = await _record(client, agency, vendor_id)
        line_id = bill["lines"][0]["id"]
        receive = f"/api/v1/warehouses/{agency.warehouse_id}/goods-receipt-notes"
        body = {
            "cylinder_type_id": agency.cylinder_type_id,
            "quantity_received": 20,
            "vendor_bill_line_id": line_id,
        }

        received = await client.post(receive, json=body, headers=people["clerk"])
        assert received.status_code == 201, received.text
        assert received.json()["vendor_id"] == vendor_id
        assert received.json()["source_omc"] == "supergas"
        assert received.json()["vendor_bill_line_id"] == line_id
        over = await client.post(
            receive, json={**body, "quantity_received": 36}, headers=people["clerk"]
        )
        assert over.status_code == 422
        assert "Only 35 of the 55" in over.json()["detail"]
        neither = await client.post(
            receive,
            json={"cylinder_type_id": agency.cylinder_type_id, "quantity_received": 1},
            headers=people["clerk"],
        )
        assert neither.status_code == 422

        url = f"/api/v1/vendor-bills/{bill['id']}"
        shown = (await client.get(url, headers=people["clerk"])).json()
        assert shown["receipt_status"] == "partial"
        assert (shown["lines"][0]["received_quantity"], shown["lines"][0]["due_quantity"]) == (
            20,
            35,
        )
        # Receipts lock the contents; the terms stay editable.
        assert (
            await client.put(url, json=_bill_body(agency, vendor_id), headers=people["accountant"])
        ).status_code == 409
        assert (
            await client.post(f"{url}/cancel", json={}, headers=people["accountant"])
        ).status_code == 409
        terms = await client.patch(
            f"{url}/terms", json={"terms": "NET15", "notes": "chase"}, headers=people["accountant"]
        )
        assert terms.status_code == 200
        assert terms.json()["terms"] == "NET15"

    async def test_a_receipt_that_arrived_first_is_linked_later(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        people = agency.people
        vendor_id = await _vendor(client, agency)
        receive = f"/api/v1/warehouses/{agency.warehouse_id}/goods-receipt-notes"
        early = await client.post(
            receive,
            json={
                "cylinder_type_id": agency.cylinder_type_id,
                "quantity_received": 30,
                "vendor_id": vendor_id,
            },
            headers=people["clerk"],
        )
        assert early.status_code == 201, early.text
        assert early.json()["vendor_bill_line_id"] is None
        bill = await _record(client, agency, vendor_id)

        offered = await client.get(
            f"/api/v1/vendor-bills/unlinked-receipts?vendor_id={vendor_id}"
            f"&cylinder_type_id={agency.cylinder_type_id}",
            headers=people["manager"],
        )
        assert [r["id"] for r in offered.json()] == [early.json()["id"]]
        link = f"/api/v1/goods-receipt-notes/{early.json()['id']}/link-bill-line"
        body = {"vendor_bill_line_id": bill["lines"][0]["id"]}
        assert (await client.post(link, json=body, headers=people["clerk"])).status_code == 403
        linked = await client.post(link, json=body, headers=people["manager"])
        assert linked.status_code == 200, linked.text
        assert linked.json()["vendor_bill_line_id"] == bill["lines"][0]["id"]
        assert (await client.post(link, json=body, headers=people["manager"])).status_code == 409
        again = await client.get(
            f"/api/v1/vendor-bills/unlinked-receipts?vendor_id={vendor_id}"
            f"&cylinder_type_id={agency.cylinder_type_id}",
            headers=people["manager"],
        )
        assert again.json() == []
        shown = (
            await client.get(f"/api/v1/vendor-bills/{bill['id']}", headers=people["clerk"])
        ).json()
        assert shown["lines"][0]["received_quantity"] == 30

    async def test_list_filters_cancel_and_input_gst(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        people = agency.people
        vendor_id = await _vendor(client, agency)
        keep = await _record(client, agency, vendor_id, bill_number="KEEP-1")
        gone = await _record(client, agency, vendor_id, bill_number="GONE-1")
        duplicate = await client.post(
            "/api/v1/vendor-bills",
            json=_bill_body(agency, vendor_id, bill_number="keep-1"),
            headers=people["accountant"],
        )
        assert duplicate.status_code == 409
        cancelled = await client.post(
            f"/api/v1/vendor-bills/{gone['id']}/cancel",
            json={"reason": "Entered twice"},
            headers=people["manager"],
        )
        assert cancelled.json()["is_cancelled"] is True

        listed = await client.get("/api/v1/vendor-bills", headers=people["clerk"])
        assert [b["bill_number"] for b in listed.json()["items"]] == ["KEEP-1"]
        assert listed.json()["total"] == 1
        everything = await client.get(
            "/api/v1/vendor-bills?include_cancelled=true", headers=people["clerk"]
        )
        assert everything.json()["total"] == 2
        unpaid = await client.get(
            "/api/v1/vendor-bills?payment_status=unpaid&search=keep", headers=people["clerk"]
        )
        assert [b["id"] for b in unpaid.json()["items"]] == [keep["id"]]

        summary = await client.get(
            f"/api/v1/vendor-bills/input-gst?date_from={LAST_WEEK}&date_to={YESTERDAY}",
            headers=people["accountant"],
        )
        assert summary.status_code == 200, summary.text
        assert summary.json()["tax_total"] == "23653.62"  # the cancelled bill is left out
        assert summary.json()["taxable_value"] == "131409.00"
        assert (
            await client.get(
                f"/api/v1/vendor-bills/input-gst?date_from={LAST_WEEK}&date_to={YESTERDAY}",
                headers=people["clerk"],
            )
        ).status_code == 403

    async def test_setup_that_is_missing_is_explained(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        stateless = await client.post(
            "/api/v1/vendors",
            json={**VENDOR, "name": "No State Co", "gstin": None},
            headers=agency.people["admin"],
        )
        response = await client.post(
            "/api/v1/vendor-bills",
            json=_bill_body(agency, stateless.json()["id"]),
            headers=agency.people["accountant"],
        )
        assert response.status_code == 422
        assert "has no state" in response.json()["detail"]

    async def test_another_agency_sees_nothing(self, client: AsyncClient, agency: _Agency) -> None:
        bill = await _record(client, agency, await _vendor(client, agency))
        theirs = agency.people["other_admin"]

        assert (
            await client.get(f"/api/v1/vendor-bills/{bill['id']}", headers=theirs)
        ).status_code == 404
        listed = await client.get("/api/v1/vendor-bills", headers=theirs)
        assert listed.json()["total"] == 0

    async def test_the_audit_trail_records_a_bill(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        bill = await _record(client, agency, await _vendor(client, agency))

        audit = await client.get(
            "/api/v1/admin/audit-log?entity_name=vendor_bill", headers=agency.people["admin"]
        )
        assert audit.status_code == 200, audit.text
        assert [i for i in audit.json()["items"] if i["entity_id"] == bill["id"]]

    async def test_another_agency_cannot_change_a_bill_or_receive_against_its_line(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        people = agency.people
        vendor_id = await _vendor(client, agency)
        bill = await _record(client, agency, vendor_id)
        url = f"/api/v1/vendor-bills/{bill['id']}"
        theirs = people["other_admin"]

        attempts = [
            await client.put(url, json=_bill_body(agency, vendor_id), headers=theirs),
            await client.patch(f"{url}/terms", json={"terms": "NET99"}, headers=theirs),
            await client.post(f"{url}/cancel", json={}, headers=theirs),
            await client.post(
                f"{url}/payments",
                json={"amount": "1.00", "paid_on": YESTERDAY, "mode": "cash"},
                headers=theirs,
            ),
        ]
        assert [r.status_code for r in attempts] == [404, 404, 404, 404]
        receipt = await client.post(
            f"/api/v1/warehouses/{agency.warehouse_id}/goods-receipt-notes",
            json={
                "cylinder_type_id": agency.cylinder_type_id,
                "quantity_received": 1,
                "vendor_bill_line_id": bill["lines"][0]["id"],
            },
            headers=theirs,
        )
        assert receipt.status_code == 422
        assert "Choose a line from one of your vendor bills" in receipt.json()["detail"]
        # Nothing about the bill changed.
        shown = (await client.get(url, headers=people["admin"])).json()
        assert (shown["terms"], shown["paid_total"], shown["is_cancelled"]) == (
            "CASH",
            "0.00",
            False,
        )
        assert shown["lines"][0]["received_quantity"] == 0

    async def test_a_cylinder_type_used_on_a_bill_cannot_be_deleted(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        await _record(client, agency, await _vendor(client, agency))

        response = await client.delete(
            f"/api/v1/admin/cylinder-types/{agency.cylinder_type_id}",
            headers=agency.people["admin"],
        )

        assert response.status_code == 409, response.text
        assert "vendor bills" in response.json()["detail"]

    async def test_a_bill_can_be_rewritten_again_once_its_payment_is_voided(
        self, client: AsyncClient, agency: _Agency
    ) -> None:
        people = agency.people
        vendor_id = await _vendor(client, agency)
        bill = await _record(client, agency, vendor_id)
        url = f"/api/v1/vendor-bills/{bill['id']}"
        paid = await client.post(
            f"{url}/payments",
            json={"amount": "50.00", "paid_on": YESTERDAY, "mode": "cash"},
            headers=people["accountant"],
        )
        payment_id = paid.json()["payments"][0]["id"]
        one_line = {
            "cylinder_type_id": agency.cylinder_type_id,
            "quantity": 2,
            "rate": "100.00",
        }
        body = _bill_body(agency, vendor_id, bill_number=bill["bill_number"], lines=[one_line])

        locked = await client.put(url, json=body, headers=people["accountant"])
        assert locked.status_code == 409
        assert "Void them first" in locked.json()["detail"]
        await client.post(
            f"{url}/payments/{payment_id}/void", json={"reason": "Typo"}, headers=people["admin"]
        )
        rewritten = await client.put(url, json=body, headers=people["accountant"])

        assert rewritten.status_code == 200, rewritten.text
        assert rewritten.json()["sub_total"] == "200.00"
        assert rewritten.json()["bill_number"] == bill["bill_number"]
