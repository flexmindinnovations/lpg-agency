"""Per-agency WhatsApp setup (ADR-080) through the real ASGI stack and
PostgreSQL: encrypted at rest, write-only, audited, row-level isolated, and
resolved by the per-agency webhook URL. Meta itself is never called.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from itertools import count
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

_numbers = count(int(uuid.uuid4().int % 10**9) * 1000)


def _number() -> str:
    return str(next(_numbers))


PASSWORD = "correct horse battery staple 42"
ACCESS_TOKEN = "EAAGintegrationtokenvalue1234567890"
APP_SECRET = "0123456789abcdef0123456789abcdef"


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
    async with LifespanManager(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as http_client:
            yield http_client
    get_settings.cache_clear()


@pytest.fixture
async def admin(postgres_available: bool) -> AsyncIterator[AsyncEngine]:
    if not postgres_available:
        pytest.skip("PostgreSQL is not reachable")
    engine = create_async_engine(
        "postgresql+asyncpg://lpg_admin:dev_only_not_a_real_secret@localhost:5433/lpg_test"
    )
    try:
        yield engine
    finally:
        await engine.dispose()


async def _seed_agency_admin(engine: AsyncEngine, settings: Settings) -> tuple[uuid.UUID, str]:
    email = f"{uuid.uuid4().hex}@whatsapp-settings.example"
    role = "agency_admin"
    async with engine.begin() as conn:
        tenant_id = (
            await conn.execute(
                text(
                    "INSERT INTO tenant.tenant (id, name, slug, primary_contact_email) "
                    "VALUES (gen_random_uuid(), 'WhatsApp Tenant', :slug, 'ops@example.com') "
                    "RETURNING id"
                ),
                {"slug": f"wa-set-{uuid.uuid4().hex[:10]}"},
            )
        ).scalar_one()
        user_id = (
            await conn.execute(
                text(
                    "INSERT INTO identity.identity_user "
                    "(id, tenant_id, email, password_hash, role) "
                    "VALUES (gen_random_uuid(), :tenant_id, :email, :hash, :role) RETURNING id"
                ),
                {
                    "tenant_id": str(tenant_id),
                    "email": email,
                    "hash": Argon2PasswordHasher(settings).hash(PASSWORD),
                    "role": role,
                },
            )
        ).scalar_one()
        await conn.execute(
            text(
                "INSERT INTO identity.identity_user_permission "
                "(id, user_id, permission_id, created_at) "
                "SELECT gen_random_uuid(), :user_id, rp.permission_id, now() "
                "FROM identity.role_permission rp JOIN identity.role r ON r.id = rp.role_id "
                "WHERE r.code = :role"
            ),
            {"user_id": user_id, "role": role},
        )
    return uuid.UUID(str(tenant_id)), email


async def _headers(client: AsyncClient, email: str) -> dict[str, str]:
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _payload(phone_number_id: str, wa_id: str = "919876543210") -> bytes:
    return json.dumps(
        {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "changes": [
                        {
                            "field": "messages",
                            "value": {
                                "metadata": {"phone_number_id": phone_number_id},
                                "messages": [
                                    {
                                        "id": f"wamid.{uuid.uuid4().hex}",
                                        "from": wa_id,
                                        "type": "text",
                                        "text": {"body": "hello"},
                                    }
                                ],
                            },
                        }
                    ]
                }
            ],
        }
    ).encode()


def _sign(body: bytes, secret: str = APP_SECRET) -> dict[str, str]:
    return {
        "X-Hub-Signature-256": "sha256="
        + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    }


@pytest.mark.asyncio
class TestWhatsAppSettings:
    async def test_save_is_encrypted_audited_write_only_and_drives_the_webhook(
        self, client: AsyncClient, admin: AsyncEngine, integration_settings: Settings
    ) -> None:
        tenant_id, email = await _seed_agency_admin(admin, integration_settings)
        headers = await _headers(client, email)
        number = _number()

        empty = (await client.get("/api/v1/whatsapp-settings", headers=headers)).json()
        assert empty["configured"] is False
        assert empty["webhook_path"] == ""

        saved = await client.put(
            "/api/v1/whatsapp-settings",
            headers=headers,
            json={
                "phone_number_id": number,
                "access_token": ACCESS_TOKEN,
                "app_secret": APP_SECRET,
            },
        )
        assert saved.status_code == 200, saved.text
        view = saved.json()
        assert view["configured"] is True
        assert view["source"] == "agency"
        assert view["has_access_token"] is True
        assert view["has_app_secret"] is True
        assert ACCESS_TOKEN not in saved.text
        assert APP_SECRET not in saved.text
        assert view["webhook_path"].startswith("/api/v1/webhooks/whatsapp/")
        assert view["verify_token"]

        async with admin.begin() as conn:
            row = (
                await conn.execute(
                    text(
                        "SELECT access_token_encrypted, app_secret_encrypted "
                        "FROM messaging.whatsapp_credential WHERE tenant_id = :t"
                    ),
                    {"t": str(tenant_id)},
                )
            ).one()
            assert ACCESS_TOKEN not in row[0]
            assert APP_SECRET not in row[1]
            audit = (
                (
                    await conn.execute(
                        text(
                            "SELECT after_state::text FROM audit.audit_log "
                            "WHERE tenant_id = :t AND entity_name = 'whatsapp_credential'"
                        ),
                        {"t": str(tenant_id)},
                    )
                )
                .scalars()
                .all()
            )
        assert audit, "saving WhatsApp setup must be audit-logged"
        for state in audit:
            assert ACCESS_TOKEN not in state
            assert row[0] not in state

        # Blank secrets on re-save keep them, and the callback URL.
        resaved = await client.put("/api/v1/whatsapp-settings", headers=headers, json={})
        assert resaved.status_code == 200, resaved.text
        assert resaved.json()["webhook_path"] == view["webhook_path"]
        assert resaved.json()["verify_token"] == view["verify_token"]

        # Meta's handshake: right token echoes the challenge, wrong one is refused.
        path = view["webhook_path"]
        ok = await client.get(
            path,
            params={
                "hub.mode": "subscribe",
                "hub.verify_token": view["verify_token"],
                "hub.challenge": "12345",
            },
        )
        assert ok.status_code == 200
        assert ok.text == "12345"
        wrong = await client.get(
            path,
            params={"hub.mode": "subscribe", "hub.verify_token": "nope", "hub.challenge": "1"},
        )
        assert wrong.status_code == 403
        missing = await client.get(
            "/api/v1/webhooks/whatsapp/not-a-real-token",
            params={"hub.mode": "subscribe", "hub.verify_token": "x", "hub.challenge": "1"},
        )
        assert missing.status_code == 404

        # Messages: signed by this agency's secret and for its number are queued.
        body = _payload(number)
        accepted = await client.post(path, content=body, headers=_sign(body))
        assert accepted.status_code == 200, accepted.text
        assert accepted.json() == {"received": 1}
        # A message for some other number is not this agency's.
        other_number = _payload(_number())
        elsewhere = await client.post(path, content=other_number, headers=_sign(other_number))
        assert elsewhere.json() == {"received": 0}
        # Wrong signature, no signature, unknown URL.
        assert (
            await client.post(path, content=body, headers=_sign(body, "other-secret"))
        ).status_code == 403
        assert (await client.post(path, content=body)).status_code == 403
        assert (
            await client.post(
                "/api/v1/webhooks/whatsapp/not-a-real-token", content=body, headers=_sign(body)
            )
        ).status_code == 404

        # Switched off: acknowledged, nothing queued.
        await client.put("/api/v1/whatsapp-settings", headers=headers, json={"enabled": False})
        off = await client.post(path, content=body, headers=_sign(body))
        assert off.status_code == 200
        assert off.json() == {"received": 0}

        # Rotating retires the old URL and verify token.
        rotated = (
            await client.post("/api/v1/whatsapp-settings/rotate-webhook", headers=headers)
        ).json()
        assert rotated["webhook_path"] != path
        assert rotated["verify_token"] != view["verify_token"]
        assert (await client.post(path, content=body, headers=_sign(body))).status_code == 404

        # Removing clears it.
        assert (
            await client.delete("/api/v1/whatsapp-settings", headers=headers)
        ).status_code == 204
        gone = (await client.get("/api/v1/whatsapp-settings", headers=headers)).json()
        assert gone["configured"] is False

    async def test_invalid_values_are_refused(
        self, client: AsyncClient, admin: AsyncEngine, integration_settings: Settings
    ) -> None:
        _, email = await _seed_agency_admin(admin, integration_settings)
        headers = await _headers(client, email)
        bad = await client.put(
            "/api/v1/whatsapp-settings",
            headers=headers,
            json={
                "phone_number_id": "<script>alert(1)</script>",
                "access_token": ACCESS_TOKEN,
                "app_secret": APP_SECRET,
            },
        )
        assert bad.status_code == 422

    async def test_agencies_are_isolated_and_a_number_belongs_to_one_agency(
        self, client: AsyncClient, admin: AsyncEngine, integration_settings: Settings
    ) -> None:
        _, first_email = await _seed_agency_admin(admin, integration_settings)
        _, second_email = await _seed_agency_admin(admin, integration_settings)
        first = await _headers(client, first_email)
        second = await _headers(client, second_email)
        number = _number()
        creds = {"phone_number_id": number, "access_token": ACCESS_TOKEN, "app_secret": APP_SECRET}
        assert (
            await client.put("/api/v1/whatsapp-settings", headers=first, json=creds)
        ).status_code == 200
        other = (await client.get("/api/v1/whatsapp-settings", headers=second)).json()
        assert other["configured"] is False
        clash = await client.put("/api/v1/whatsapp-settings", headers=second, json=creds)
        assert clash.status_code == 422, clash.text
        assert "another agency" in clash.text
