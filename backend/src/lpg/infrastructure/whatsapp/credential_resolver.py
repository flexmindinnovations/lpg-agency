"""Webhook token -> tenant for per-agency WhatsApp webhooks (ADR-080), through
the `messaging.whatsapp_credential_resolve_tenant` SECURITY DEFINER function
(migration `b7d2e9f1a3c5`). The webhook has no tenant until this answers."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import text

if TYPE_CHECKING:
    from lpg.infrastructure.persistence.database import Database


class WhatsAppCredentialTenantResolver:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def resolve(self, token: str) -> uuid.UUID | None:
        async for session in self._database.open_session():
            result = await session.execute(
                text("SELECT messaging.whatsapp_credential_resolve_tenant(:token)"),
                {"token": token},
            )
            tenant_id = result.scalar()
            return uuid.UUID(str(tenant_id)) if tenant_id is not None else None
        msg = "Unreachable"
        raise RuntimeError(msg)
