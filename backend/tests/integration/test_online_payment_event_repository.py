"""`SqlAlchemyOnlinePaymentEventRepository` against a real PostgreSQL, as the
app role (feature 88): one row per gateway event id, per-tenant isolation,
and an append-only log the app can neither change nor erase.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from lpg.application.accounting.ports import GatewayEventEntry
from lpg.application.common.tenant import RequestTenantContext
from lpg.infrastructure.persistence.database import Database
from lpg.infrastructure.persistence.repositories.accounting import (
    SqlAlchemyOnlinePaymentEventRepository,
)
from lpg.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from sqlalchemy.ext.asyncio import AsyncEngine

    from lpg.config.settings import Settings

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 29, 10, 0, tzinfo=UTC)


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
                    "VALUES (gen_random_uuid(), 'Event Log Co', :slug, 'ops@example.com') "
                    "RETURNING id"
                ),
                {"slug": f"event-log-{uuid.uuid4().hex[:10]}"},
            )
        ).scalar_one()
    return uuid.UUID(str(tenant_id))


def _entry(tenant_id: uuid.UUID, event_id: str, **overrides: object) -> GatewayEventEntry:
    fields: dict[str, object] = {
        "entry_id": uuid.uuid4(),
        "tenant_id": tenant_id,
        "online_payment_id": None,
        "provider": "razorpay",
        "provider_event_id": event_id,
        "event_type": "payment_link.paid",
        "outcome": "unknown_link",
        "payload": {"event": "payment_link.paid", "payment": {"id": "pay_1", "amount": 50000}},
        "received_at": NOW,
    }
    fields.update(overrides)
    return GatewayEventEntry(**fields)  # type: ignore[arg-type]


async def _record(database: Database, tenant_id: uuid.UUID, entry: GatewayEventEntry) -> bool:
    context = RequestTenantContext(tenant_id=tenant_id)
    async for session in database.open_session(tenant_id=tenant_id):
        async with SqlAlchemyUnitOfWork(session, context) as uow:
            recorded = await SqlAlchemyOnlinePaymentEventRepository(uow).record(entry)
            await uow.commit()
            return recorded
    return False


async def _count(database: Database, tenant_id: uuid.UUID) -> int:
    async for session in database.open_session(tenant_id=tenant_id):
        return int(
            (
                await session.execute(text("SELECT count(*) FROM accounting.online_payment_event"))
            ).scalar_one()
        )
    return -1


class TestEventLog:
    async def test_a_gateway_event_id_is_logged_once(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        tenant_id = await _seed_tenant(admin_engine)
        event_id = f"evt_{uuid.uuid4().hex[:12]}"

        first = await _record(database, tenant_id, _entry(tenant_id, event_id))
        repeat = await _record(database, tenant_id, _entry(tenant_id, event_id))
        other = await _record(database, tenant_id, _entry(tenant_id, event_id + "b"))

        assert (first, repeat, other) == (True, False, True)
        assert await _count(database, tenant_id) == 2

    async def test_the_payload_round_trips_as_json(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        tenant_id = await _seed_tenant(admin_engine)
        await _record(database, tenant_id, _entry(tenant_id, "evt_payload"))

        async for session in database.open_session(tenant_id=tenant_id):
            stored = (
                await session.execute(
                    text("SELECT payload->'payment'->>'id' FROM accounting.online_payment_event")
                )
            ).scalar_one()
        assert stored == "pay_1"

    async def test_one_agency_cannot_see_or_block_anothers_events(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        tenant_a = await _seed_tenant(admin_engine)
        tenant_b = await _seed_tenant(admin_engine)
        event_id = f"evt_{uuid.uuid4().hex[:12]}"

        assert await _record(database, tenant_a, _entry(tenant_a, event_id))
        assert await _record(database, tenant_b, _entry(tenant_b, event_id))

        assert await _count(database, tenant_a) == 1
        assert await _count(database, tenant_b) == 1

    async def test_the_app_can_neither_change_nor_erase_a_logged_event(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        tenant_id = await _seed_tenant(admin_engine)
        await _record(database, tenant_id, _entry(tenant_id, "evt_keep"))

        for statement in (
            "UPDATE accounting.online_payment_event SET outcome = 'applied'",
            "DELETE FROM accounting.online_payment_event",
        ):
            async for session in database.open_session(tenant_id=tenant_id):
                with pytest.raises(DBAPIError, match="permission denied"):
                    await session.execute(text(statement))
        assert await _count(database, tenant_id) == 1

    async def test_an_unknown_outcome_is_refused(
        self, database: Database, admin_engine: AsyncEngine
    ) -> None:
        tenant_id = await _seed_tenant(admin_engine)
        with pytest.raises(DBAPIError):
            await _record(database, tenant_id, _entry(tenant_id, "evt_bad", outcome="mystery"))
