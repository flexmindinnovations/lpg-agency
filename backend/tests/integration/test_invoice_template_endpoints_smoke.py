"""Invoice template settings and print ownership through the real app (ADR-086)."""

from __future__ import annotations

import io
import uuid
from typing import TYPE_CHECKING

import pytest
from PIL import Image
from sqlalchemy import text

from lpg.infrastructure.identity.password_hasher import Argon2PasswordHasher
from tests.integration.test_invoice_endpoints_smoke import (
    _seed_invoice,
    _seed_staff_user,
    admin_engine_lpg_test,
    real_lifespan_client,
)

if TYPE_CHECKING:
    from httpx import AsyncClient
    from sqlalchemy.ext.asyncio import AsyncEngine

    from lpg.config.settings import Settings

pytestmark = pytest.mark.integration

__all__ = ["admin_engine_lpg_test", "real_lifespan_client"]

_PASSWORD = "Template-Smoke-Passw0rd!"


async def _sign_in(client: AsyncClient, email: str) -> dict[str, str]:
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": _PASSWORD})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def test_an_admin_configures_the_template_and_a_customer_prints_only_their_own(
    real_lifespan_client: AsyncClient,
    admin_engine_lpg_test: AsyncEngine,
    integration_settings: Settings,
) -> None:
    client, engine = real_lifespan_client, admin_engine_lpg_test
    password_hash = Argon2PasswordHasher(integration_settings).hash(_PASSWORD)
    admin_email = f"admin-{uuid.uuid4().hex[:8]}@example.com"
    tenant_id = await _seed_staff_user(
        engine,
        email=admin_email,
        password_hash=password_hash,
        role="agency_admin",
        tenant_name="Template Smoke",
    )
    invoice = await _seed_invoice(engine, tenant_id=tenant_id)

    async with engine.begin() as conn:
        # The shared seed stores a bare number, which the domain cannot load.
        await conn.execute(
            text(
                "UPDATE customer.customer SET phone_number = '+91' || phone_number "
                "WHERE tenant_id = :tenant"
            ),
            {"tenant": str(tenant_id)},
        )

    customer_email = f"customer-{uuid.uuid4().hex[:8]}@example.com"
    async with engine.begin() as conn:
        user_id = (
            await conn.execute(
                text(
                    "INSERT INTO identity.identity_user "
                    "(id, tenant_id, email, password_hash, role) "
                    "VALUES (gen_random_uuid(), :tenant, :email, :hash, 'customer') RETURNING id"
                ),
                {"tenant": str(tenant_id), "email": customer_email, "hash": password_hash},
            )
        ).scalar_one()
        await conn.execute(
            text(
                "INSERT INTO identity.identity_user_permission "
                "(id, user_id, permission_id, created_at) "
                "SELECT gen_random_uuid(), :user, rp.permission_id, now() "
                "FROM identity.role_permission rp JOIN identity.role r ON r.id = rp.role_id "
                "WHERE r.code = 'customer'"
            ),
            {"user": user_id},
        )
        # Their own record, which is not the one the invoice bills.
        await conn.execute(
            text(
                "INSERT INTO customer.customer (id, tenant_id, branch_id, customer_type, "
                "full_name, phone_number, identity_user_id) "
                "SELECT gen_random_uuid(), tenant_id, branch_id, 'domestic', 'Someone Else', "
                ":phone, :user FROM customer.customer WHERE tenant_id = :tenant LIMIT 1"
            ),
            {
                "tenant": str(tenant_id),
                "user": user_id,
                "phone": f"+919{uuid.uuid4().int % 10**9:09d}",
            },
        )

    admin = await _sign_in(client, admin_email)
    customer = await _sign_in(client, customer_email)

    saved = await client.put(
        "/api/v1/invoice-template",
        headers=admin,
        json={"domestic_layout": "household", "accent_color": "#0F6B4F"},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["accent_color"] == "#0f6b4f"

    picture = io.BytesIO()
    Image.new("RGB", (300, 80), "navy").save(picture, format="PNG")
    uploaded = await client.post(
        "/api/v1/invoice-template/logo",
        headers=admin,
        files={"file": ("logo.png", picture.getvalue(), "image/png")},
    )
    assert uploaded.status_code == 200, uploaded.text
    assert uploaded.json()["logo_url"]

    again = await client.get("/api/v1/invoice-template", headers=admin)
    assert again.json()["domestic_layout"] == "household"
    assert again.json()["logo_url"]

    preview = await client.post(
        "/api/v1/invoice-template/preview", headers=admin, json={"customer_type": "business"}
    )
    assert preview.status_code == 200, preview.text
    assert preview.content.startswith(b"%PDF")

    removed = await client.delete("/api/v1/invoice-template/logo", headers=admin)
    assert removed.json()["logo_url"] is None

    for path in ("/api/v1/invoice-template",):
        assert (await client.get(path, headers=customer)).status_code == 403

    job = {"document_type": "invoice", "document_id": str(invoice), "format": "pdf"}

    theirs = await client.post("/api/v1/print-jobs/document", headers=customer, json=job)
    assert theirs.status_code == 404, theirs.text
    stored = await client.post("/api/v1/print-jobs", headers=customer, json=job)
    assert stored.status_code == 404
    staff = await client.post("/api/v1/print-jobs/document", headers=admin, json=job)
    assert staff.status_code == 200, staff.text

    async with engine.begin() as conn:
        await conn.execute(
            text(
                "UPDATE customer.customer SET identity_user_id = NULL WHERE identity_user_id = :u"
            ),
            {"u": user_id},
        )
        await conn.execute(
            text(
                "UPDATE customer.customer SET identity_user_id = :u WHERE id = "
                "(SELECT customer_id FROM accounting.invoice WHERE id = :invoice)"
            ),
            {"u": user_id, "invoice": str(invoice)},
        )
    mine = await client.post("/api/v1/print-jobs/document", headers=customer, json=job)
    assert mine.status_code == 200, mine.text
