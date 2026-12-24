"""Seed a vendor row for tests that book goods receipts (feature 84): a goods
receipt must name an active vendor of the agency."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import text

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncEngine


async def seed_vendor(
    engine: AsyncEngine,
    tenant_id: uuid.UUID,
    *,
    omc: str = "iocl",
    is_active: bool = True,
) -> uuid.UUID:
    async with engine.begin() as conn:
        vendor_id = (
            await conn.execute(
                text(
                    "INSERT INTO inventory.vendor (id, tenant_id, name, omc, phone, is_active) "
                    "VALUES (gen_random_uuid(), :tenant_id, :name, :omc, '+919876543210', "
                    ":is_active) RETURNING id"
                ),
                {
                    "tenant_id": str(tenant_id),
                    "name": f"{omc.upper()} Plant {uuid.uuid4().hex[:6]}",
                    "omc": omc,
                    "is_active": is_active,
                },
            )
        ).scalar_one()
    return uuid.UUID(str(vendor_id))
