"""payments:audit: who may read what the payment gateway sent

The gateway log (`accounting.online_payment_event`, feature 88) shows every
notice Razorpay sent for a payment: event ids, outcomes and the minimised
payload. It is for the people who answer "did this payment really go
through, and what did Razorpay say": the agency admin and the accountant
(and the platform's super admin). It is not for dispatchers, managers or
customers.

Permission resolution is per user (see `f3c8a56d29e1`), so besides the role
grant this gives the permission to every existing user of those roles; a role
grant alone would reach nobody who already exists.

Revision ID: f7d3b0a5c428
Revises: e6c2a9f4b317
Create Date: 2026-12-29 14:00:00.000000
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from alembic import op

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "f7d3b0a5c428"
down_revision: str | None = "e6c2a9f4b317"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PERMISSION = "payments:audit"
_ROLES_SQL = "('super_admin', 'agency_admin', 'accountant')"


def upgrade() -> None:
    op.execute(f"""
        INSERT INTO identity.permission (code, resource, action)
        VALUES ('{_PERMISSION}', 'payments', 'audit')
        ON CONFLICT (code) DO NOTHING
    """)
    op.execute(f"""
        INSERT INTO identity.role_permission (role_id, permission_id)
        SELECT r.id, p.id
        FROM identity.role r
        CROSS JOIN identity.permission p
        WHERE r.code IN {_ROLES_SQL}
          AND p.code = '{_PERMISSION}'
        ON CONFLICT (role_id, permission_id) DO NOTHING
    """)
    op.execute(f"""
        INSERT INTO identity.identity_user_permission (id, user_id, permission_id, created_at)
        SELECT gen_random_uuid(), u.id, p.id, now()
        FROM identity.identity_user u
        JOIN identity.permission p ON p.code = '{_PERMISSION}'
        WHERE u.role IN {_ROLES_SQL}
          AND NOT EXISTS (
              SELECT 1 FROM identity.identity_user_permission existing
              WHERE existing.user_id = u.id AND existing.permission_id = p.id
          )
    """)


def downgrade() -> None:
    for table in ("identity_user_permission", "role_permission"):
        op.execute(f"""
            DELETE FROM identity.{table}
            WHERE permission_id IN (
                SELECT id FROM identity.permission WHERE code = '{_PERMISSION}'
            )
        """)
    op.execute(f"DELETE FROM identity.permission WHERE code = '{_PERMISSION}'")
