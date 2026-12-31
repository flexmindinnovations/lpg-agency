"""WhatsApp inbox: staff read chats and reply (ADR-087)

- `messaging.whatsapp_message.sent_by`: the staff user who wrote an outbound
  message; NULL for the assistant's replies and for inbound messages.
- `messaging.whatsapp_conversation`: an `id` (so a chat can be addressed
  without a phone number in the URL) and the "staff have taken over" marker
  that stops the assistant answering.
- Permissions `whatsapp:read` and `whatsapp:reply` for the agency admin (and
  the platform's super admin).

Revision ID: b4a1c7e9d2f8
Revises: f7d3b0a5c428
Create Date: 2026-12-31 16:00:00.000000
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from alembic import op

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "b4a1c7e9d2f8"
down_revision: str | None = "f7d3b0a5c428"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SCHEMA = "messaging"
_PERMISSIONS = ("whatsapp:read", "whatsapp:reply")
_ROLES_SQL = "('super_admin', 'agency_admin')"


def upgrade() -> None:
    op.add_column(
        "whatsapp_message", sa.Column("sent_by", sa.Uuid(), nullable=True), schema=_SCHEMA
    )
    op.add_column(
        "whatsapp_conversation",
        sa.Column("id", sa.Uuid(), nullable=False, server_default=sa.text("gen_random_uuid()")),
        schema=_SCHEMA,
    )
    op.add_column(
        "whatsapp_conversation",
        sa.Column("assistant_paused_at", sa.DateTime(timezone=True), nullable=True),
        schema=_SCHEMA,
    )
    op.add_column(
        "whatsapp_conversation",
        sa.Column("assistant_paused_by", sa.Uuid(), nullable=True),
        schema=_SCHEMA,
    )
    op.create_unique_constraint(
        "uq_whatsapp_conversation_id", "whatsapp_conversation", ["id"], schema=_SCHEMA
    )
    # Chats that already exist get their row, so they show up in the inbox.
    op.execute(f"""
        INSERT INTO {_SCHEMA}.whatsapp_conversation (tenant_id, phone_number)
        SELECT DISTINCT tenant_id, phone_number FROM {_SCHEMA}.whatsapp_message
        ON CONFLICT (tenant_id, phone_number) DO NOTHING
    """)

    for code in _PERMISSIONS:
        resource, action = code.split(":")
        op.execute(f"""
            INSERT INTO identity.permission (code, resource, action)
            VALUES ('{code}', '{resource}', '{action}')
            ON CONFLICT (code) DO NOTHING
        """)
        op.execute(f"""
            INSERT INTO identity.role_permission (role_id, permission_id)
            SELECT r.id, p.id
            FROM identity.role r
            CROSS JOIN identity.permission p
            WHERE r.code IN {_ROLES_SQL}
              AND p.code = '{code}'
            ON CONFLICT (role_id, permission_id) DO NOTHING
        """)
        # Permissions are resolved per user (see `f3c8a56d29e1`), so existing
        # users of these roles need their own grant.
        op.execute(f"""
            INSERT INTO identity.identity_user_permission (id, user_id, permission_id, created_at)
            SELECT gen_random_uuid(), u.id, p.id, now()
            FROM identity.identity_user u
            JOIN identity.permission p ON p.code = '{code}'
            WHERE u.role IN {_ROLES_SQL}
              AND NOT EXISTS (
                  SELECT 1 FROM identity.identity_user_permission existing
                  WHERE existing.user_id = u.id AND existing.permission_id = p.id
              )
        """)


def downgrade() -> None:
    for code in _PERMISSIONS:
        for table in ("identity_user_permission", "role_permission"):
            op.execute(f"""
                DELETE FROM identity.{table}
                WHERE permission_id IN (
                    SELECT id FROM identity.permission WHERE code = '{code}'
                )
            """)
        op.execute(f"DELETE FROM identity.permission WHERE code = '{code}'")
    op.drop_constraint(
        "uq_whatsapp_conversation_id", "whatsapp_conversation", schema=_SCHEMA, type_="unique"
    )
    for column in ("assistant_paused_by", "assistant_paused_at", "id"):
        op.drop_column("whatsapp_conversation", column, schema=_SCHEMA)
    op.drop_column("whatsapp_message", "sent_by", schema=_SCHEMA)
