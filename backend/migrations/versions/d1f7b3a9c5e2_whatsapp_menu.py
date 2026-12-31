"""WhatsApp menu: the customer's language and awaited answer (ADR-088)

Two columns on `messaging.whatsapp_conversation`: `language`, picked once by
the customer, and `awaiting`, a typed answer the menu is waiting for.

Revision ID: d1f7b3a9c5e2
Revises: c8e2a5f1b7d4
Create Date: 2026-12-31 18:00:00.000000
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from alembic import op

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "d1f7b3a9c5e2"
down_revision: str | None = "c8e2a5f1b7d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "whatsapp_conversation",
        sa.Column("language", sa.String(5), nullable=True),
        schema="messaging",
    )
    op.add_column(
        "whatsapp_conversation",
        sa.Column("awaiting", sa.String(64), nullable=True),
        schema="messaging",
    )


def downgrade() -> None:
    op.drop_column("whatsapp_conversation", "awaiting", schema="messaging")
    op.drop_column("whatsapp_conversation", "language", schema="messaging")
