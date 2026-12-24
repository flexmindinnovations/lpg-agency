"""`/vendors` through the real ASGI stack (feature 84): who may do what, what
is validated, and that a bank account number is shown only to an admin."""

from __future__ import annotations

import uuid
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
BODY = {
    "name": "IOCL Taloja Bottling Plant",
    "omc": "iocl",
    "phone": "98765 43210",
    "gstin": GSTIN_MH,
    "bank_name": "HDFC Bank",
    "bank_account_number": "123456789012",
    "bank_ifsc": "hdfc0001234",
}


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
                    "VALUES (gen_random_uuid(), 'Vendor Smoke Tenant', :slug, 'ops@example.com') "
                    "RETURNING id"
                ),
                {"slug": f"vendor-smoke-{uuid.uuid4().hex[:10]}"},
            )
        ).scalar_one()
    return uuid.UUID(str(tenant_id))


async def _seed_user(
    engine: AsyncEngine, settings: Settings, *, tenant_id: uuid.UUID, role: str
) -> str:
    email = f"{uuid.uuid4().hex}@vendor-smoke.example"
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


@pytest.fixture
async def people(
    client: AsyncClient, admin_engine_lpg_test: AsyncEngine, integration_settings: Settings
) -> dict[str, dict[str, str]]:
    """An admin and a warehouse clerk of one agency, and an admin of another."""
    mine = await _seed_tenant(admin_engine_lpg_test)
    theirs = await _seed_tenant(admin_engine_lpg_test)

    async def sign_in(tenant: uuid.UUID, role: str) -> dict[str, str]:
        email = await _seed_user(
            admin_engine_lpg_test, integration_settings, tenant_id=tenant, role=role
        )
        return await _headers(client, email)

    return {
        "admin": await sign_in(mine, "agency_admin"),
        "clerk": await sign_in(mine, "warehouse_staff"),
        "other_admin": await sign_in(theirs, "agency_admin"),
    }


class TestVendorsThroughTheRealStack:
    async def test_an_admin_adds_edits_deactivates_and_lists_a_vendor(
        self, client: AsyncClient, people: dict[str, dict[str, str]]
    ) -> None:
        admin = people["admin"]

        created = await client.post("/api/v1/vendors", json=BODY, headers=admin)
        assert created.status_code == 201, created.text
        vendor = created.json()
        assert vendor["phone"] == "+919876543210"
        assert vendor["bank_ifsc"] == "HDFC0001234"
        assert vendor["state_code"] == "27"
        assert vendor["state_name"] == "Maharashtra"
        assert vendor["bank_account_number"] == "123456789012"
        assert vendor["bank_account_masked"] == "••••9012"
        assert vendor["is_active"] is True

        edited = await client.put(
            f"/api/v1/vendors/{vendor['id']}",
            json={**BODY, "city": "Navi Mumbai", "payment_terms": "7 days"},
            headers=admin,
        )
        assert edited.status_code == 200, edited.text
        assert edited.json()["city"] == "Navi Mumbai"

        off = await client.post(
            f"/api/v1/vendors/{vendor['id']}/active", json={"is_active": False}, headers=admin
        )
        assert off.status_code == 200, off.text
        assert off.json()["is_active"] is False

        everyone = await client.get("/api/v1/vendors", headers=admin)
        active_only = await client.get("/api/v1/vendors?is_active=true", headers=admin)
        found = await client.get("/api/v1/vendors?search=navi", headers=admin)
        assert [v["id"] for v in everyone.json()["items"]] == [vendor["id"]]
        assert everyone.json()["total"] == 1
        assert active_only.json()["items"] == []
        assert [v["id"] for v in found.json()["items"]] == [vendor["id"]]

        audit = await client.get("/api/v1/admin/audit-log?entity_name=vendor", headers=admin)
        assert audit.status_code == 200, audit.text
        entries = [i for i in audit.json()["items"] if i["entity_id"] == vendor["id"]]
        assert entries, "vendor changes are audited"
        assert "123456789012" not in audit.text, "the account number never reaches the trail"

    async def test_a_warehouse_clerk_can_read_vendors_but_not_change_them(
        self, client: AsyncClient, people: dict[str, dict[str, str]]
    ) -> None:
        created = await client.post("/api/v1/vendors", json=BODY, headers=people["admin"])
        vendor_id = created.json()["id"]
        clerk = people["clerk"]

        listed = await client.get("/api/v1/vendors", headers=clerk)
        one = await client.get(f"/api/v1/vendors/{vendor_id}", headers=clerk)
        assert listed.status_code == one.status_code == 200
        assert one.json()["bank_account_number"] is None
        assert one.json()["bank_account_masked"] == "••••9012"
        assert listed.json()["items"][0]["bank_account_number"] is None

        assert (await client.post("/api/v1/vendors", json=BODY, headers=clerk)).status_code == 403
        assert (
            await client.put(f"/api/v1/vendors/{vendor_id}", json=BODY, headers=clerk)
        ).status_code == 403
        assert (
            await client.post(
                f"/api/v1/vendors/{vendor_id}/active", json={"is_active": False}, headers=clerk
            )
        ).status_code == 403

    async def test_bad_input_is_refused_with_a_reason(
        self, client: AsyncClient, people: dict[str, dict[str, str]]
    ) -> None:
        admin = people["admin"]

        bad_gstin = await client.post(
            "/api/v1/vendors", json={**BODY, "gstin": "NOT-A-GSTIN"}, headers=admin
        )
        unknown_omc = await client.post(
            "/api/v1/vendors", json={**BODY, "omc": "shell"}, headers=admin
        )
        wrong_state = await client.post(
            "/api/v1/vendors", json={**BODY, "state_code": "29"}, headers=admin
        )
        no_phone = await client.post("/api/v1/vendors", json={**BODY, "phone": "  "}, headers=admin)

        # An unknown OMC is a schema error (422). A rule the aggregate enforces
        # is a business-rule violation (409) whose `detail` says what to fix.
        assert unknown_omc.status_code == 422, unknown_omc.text
        for response in (bad_gstin, wrong_state, no_phone):
            assert response.status_code == 409, response.text
            assert response.json()["error_code"] == "INVARIANT_VIOLATION"
        assert "GSTIN must be 15 characters" in bad_gstin.json()["detail"]
        assert "registered in Maharashtra" in wrong_state.json()["detail"]
        assert "valid phone number" in no_phone.json()["detail"]

    async def test_a_name_or_gstin_used_twice_is_a_conflict(
        self, client: AsyncClient, people: dict[str, dict[str, str]]
    ) -> None:
        admin = people["admin"]
        assert (await client.post("/api/v1/vendors", json=BODY, headers=admin)).status_code == 201

        same_name = await client.post(
            "/api/v1/vendors",
            json={**BODY, "name": "iocl  taloja bottling plant", "gstin": None},
            headers=admin,
        )
        same_gstin = await client.post(
            "/api/v1/vendors", json={**BODY, "name": "Another plant"}, headers=admin
        )

        assert same_name.status_code == 409, same_name.text
        assert same_gstin.status_code == 409, same_gstin.text

    async def test_another_agencys_vendor_is_invisible(
        self, client: AsyncClient, people: dict[str, dict[str, str]]
    ) -> None:
        created = await client.post("/api/v1/vendors", json=BODY, headers=people["admin"])
        vendor_id = created.json()["id"]
        other = people["other_admin"]

        assert (await client.get(f"/api/v1/vendors/{vendor_id}", headers=other)).status_code == 404
        assert (await client.get("/api/v1/vendors", headers=other)).json()["items"] == []
        assert (
            await client.put(f"/api/v1/vendors/{vendor_id}", json=BODY, headers=other)
        ).status_code == 404
        # The other agency can use the same name and GSTIN for its own vendor.
        assert (await client.post("/api/v1/vendors", json=BODY, headers=other)).status_code == 201
