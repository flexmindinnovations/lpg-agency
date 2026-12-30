"""find the agency of an online payment from its id, before any tenant is known

The page a customer lands on after paying (feature 88) is public: there is no
sign-in, so no tenant is set when the request arrives, and every accounting
table is under FORCE ROW LEVEL SECURITY. Razorpay hands back our online
payment id (the link's `reference_id`); this function answers which agency it
belongs to, the same way `payment_credential_resolve_tenant` does for a
webhook token. It returns only the tenant id, nothing about the payment, and
nothing for a closed or deleted agency. The request is then handled in a
session scoped to that tenant, and Razorpay's signature is checked there.

Revision ID: e6c2a9f4b317
Revises: d5b1f8a3c694
Create Date: 2026-12-29 12:00:00.000000
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from alembic import op

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "e6c2a9f4b317"
down_revision: str | None = "d5b1f8a3c694"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SCHEMA = "accounting"
_FUNCTION = "online_payment_resolve_tenant"


def _app_role_block(statement: str) -> str:
    return f"""
        DO $$
        DECLARE
            app_role text := CASE current_database()
                WHEN 'lpg_uat' THEN 'lpg_app_uat'
                ELSE 'lpg_app'
            END;
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = app_role) THEN
                EXECUTE format('GRANT USAGE ON SCHEMA {_SCHEMA} TO %I', app_role);
                EXECUTE format('{statement}', app_role);
            END IF;
        END
        $$;
    """


def upgrade() -> None:
    op.execute(f"""
        CREATE FUNCTION {_SCHEMA}.{_FUNCTION}(p_online_payment_id uuid)
        RETURNS uuid
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = accounting, pg_temp
        AS $$
            SELECT op.tenant_id
            FROM accounting.online_payment op
            JOIN tenant.tenant t ON t.id = op.tenant_id
            WHERE op.id = p_online_payment_id
              AND t.is_deleted = false
              AND t.status <> 'closed';
        $$;
    """)
    op.execute(_app_role_block(f"GRANT EXECUTE ON FUNCTION {_SCHEMA}.{_FUNCTION}(uuid) TO %I"))


def downgrade() -> None:
    op.execute(f"DROP FUNCTION IF EXISTS {_SCHEMA}.{_FUNCTION}(uuid)")
