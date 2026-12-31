"""The staff WhatsApp inbox end to end (ADR-087)."""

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


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """Messages that would have gone to Meta."""
    from lpg.infrastructure.whatsapp.cloud_api import MetaWhatsAppCloudSender

    calls: list[tuple[str, str]] = []

    async def _send(self: object, *, phone_number_id: str, to: str, body: str) -> str:
        calls.append((to, body))
        return f"wamid.{uuid.uuid4().hex}"

    monkeypatch.setattr(MetaWhatsAppCloudSender, "send_text", _send)
    return calls


async def _connect(client: AsyncClient, headers: dict[str, str]) -> None:
    saved = await client.put(
        "/api/v1/whatsapp-settings",
        headers=headers,
        json={
            "phone_number_id": _number(),
            "access_token": ACCESS_TOKEN,
            "app_secret": APP_SECRET,
        },
    )
    assert saved.status_code == 200, saved.text


async def _inbound(tenant_id: uuid.UUID, settings: Settings, phone: str, body: str) -> bool:
    """Records a customer message the way the worker does."""
    from lpg.application.whatsapp.ports import InboundWhatsAppMessage
    from lpg.infrastructure.persistence.database import Database
    from lpg.infrastructure.security.field_encryption import FernetFieldEncryptor
    from lpg.infrastructure.whatsapp.scope import build_scope_factory

    database = Database(settings)
    database.connect()
    try:
        factory = build_scope_factory(
            database=database,
            tenant_id=tenant_id,
            field_encryptor=FernetFieldEncryptor(settings),
            event_dispatcher=None,
        )
        async with factory() as scope:
            await scope.conversations.record_inbound(
                InboundWhatsAppMessage("1", f"wamid.{uuid.uuid4().hex}", phone, None, body)
            )
            paused = await scope.conversations.is_assistant_paused(phone)
            await scope.unit_of_work.commit()
        return paused
    finally:
        await database.disconnect()


@pytest.mark.asyncio
class TestWhatsAppInbox:
    async def test_read_reply_take_over_and_hand_back(
        self,
        client: AsyncClient,
        admin: AsyncEngine,
        integration_settings: Settings,
        sent: list[tuple[str, str]],
    ) -> None:
        tenant_id, email = await _seed_agency_admin(admin, integration_settings)
        headers = await _headers(client, email)
        await _connect(client, headers)
        await _inbound(tenant_id, integration_settings, "+919812345678", "Where is my order?")

        chats = (await client.get("/api/v1/whatsapp/conversations", headers=headers)).json()
        assert [c["last_message"] for c in chats] == ["Where is my order?"]
        assert chats[0]["last_sender"] == "customer"
        assert chats[0]["assistant_paused"] is False
        path = f"/api/v1/whatsapp/conversations/{chats[0]['id']}"

        reply = await client.post(
            f"{path}/messages", headers=headers, json={"body": "It is on the way."}
        )
        assert reply.status_code == 201, reply.text
        assert reply.json()["sender"] == "staff"
        assert reply.json()["status"] == "sent"
        assert sent == [("+919812345678", "It is on the way.")]

        chat = (await client.get(path, headers=headers)).json()
        assert [m["sender"] for m in chat["messages"]] == ["customer", "staff"]
        assert chat["messages"][1]["sender_name"] == email
        assert chat["assistant_paused"] is True
        assert chat["reply_until"]
        assert await _inbound(tenant_id, integration_settings, "+919812345678", "Thanks") is True

        resumed = await client.put(f"{path}/assistant", headers=headers, json={"paused": False})
        assert resumed.status_code == 204, resumed.text
        assert (await client.get(path, headers=headers)).json()["assistant_paused"] is False

    async def test_another_agency_sees_nothing_and_no_reply_without_a_number(
        self, client: AsyncClient, admin: AsyncEngine, integration_settings: Settings
    ) -> None:
        tenant_id, email = await _seed_agency_admin(admin, integration_settings)
        _, other_email = await _seed_agency_admin(admin, integration_settings)
        headers = await _headers(client, email)
        other = await _headers(client, other_email)
        await _inbound(tenant_id, integration_settings, "+919800000001", "hi")

        chats = (await client.get("/api/v1/whatsapp/conversations", headers=headers)).json()
        path = f"/api/v1/whatsapp/conversations/{chats[0]['id']}"

        assert (await client.get("/api/v1/whatsapp/conversations", headers=other)).json() == []
        assert (await client.get(path, headers=other)).status_code == 404
        refused = await client.post(f"{path}/messages", headers=headers, json={"body": "Hello"})
        assert refused.status_code == 422, refused.text
        assert "Connect your WhatsApp number" in refused.json()["detail"]

    async def test_unread_is_counted_until_the_chat_is_seen(
        self, client: AsyncClient, admin: AsyncEngine, integration_settings: Settings
    ) -> None:
        tenant_id, email = await _seed_agency_admin(admin, integration_settings)
        headers = await _headers(client, email)
        phone = "+919800000002"
        empty = (await client.get("/api/v1/whatsapp/unread", headers=headers)).json()
        assert empty == {"messages": 0, "latest": None}

        await _inbound(tenant_id, integration_settings, phone, "one")
        await _inbound(tenant_id, integration_settings, phone, "two")
        unread = (await client.get("/api/v1/whatsapp/unread", headers=headers)).json()
        assert unread["messages"] == 2
        assert unread["latest"]["name"] == phone
        chats = (await client.get("/api/v1/whatsapp/conversations", headers=headers)).json()
        assert chats[0]["unread_count"] == 2

        path = f"/api/v1/whatsapp/conversations/{chats[0]['id']}"
        messages = (await client.get(path, headers=headers)).json()["messages"]
        seen = await client.post(
            f"{path}/read", headers=headers, json={"up_to": messages[0]["created_at"]}
        )
        assert seen.status_code == 204, seen.text
        # Only what the screen showed is read; an older mark never wins.
        assert (await client.get("/api/v1/whatsapp/unread", headers=headers)).json()[
            "messages"
        ] == 1
        for message in (messages[1], messages[0]):
            await client.post(
                f"{path}/read", headers=headers, json={"up_to": message["created_at"]}
            )
        assert (await client.get("/api/v1/whatsapp/unread", headers=headers)).json()[
            "messages"
        ] == 0
