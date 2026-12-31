"""WhatsApp inbox: unread messages (ADR-087)

`messaging.whatsapp_conversation.staff_read_at`: how far staff have read a
chat. Shared by the agency's staff, as one inbox is. Chats that already exist
start as read, so the sidebar does not open on a backlog.

Revision ID: c8e2a5f1b7d4
Revises: b4a1c7e9d2f8
Create Date: 2026-12-31 17:00:00.000000
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from alembic import op

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "c8e2a5f1b7d4"
down_revision: str | None = "b4a1c7e9d2f8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "whatsapp_conversation",
        sa.Column("staff_read_at", sa.DateTime(timezone=True), nullable=True),
        schema="messaging",
    )
    op.execute("UPDATE messaging.whatsapp_conversation SET staff_read_at = now()")


def downgrade() -> None:
    op.drop_column("whatsapp_conversation", "staff_read_at", schema="messaging")
