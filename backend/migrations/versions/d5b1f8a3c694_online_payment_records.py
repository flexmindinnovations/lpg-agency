"""keep what the payment gateway tells us about each online payment

Until now an online payment kept only the gateway's payment id and method.
This adds what staff and customers need to quote a payment or understand a
failure: the bank or UPI reference, a masked line for the instrument (for
example "Visa card ending 4242"), and why the last try failed with a count of
failed tries.

`accounting.online_payment_event` is a log of every notice the gateway sent,
written once per gateway event id (a repeated delivery is recognised by its
unique key and skipped). It is append-only: the app role gets `SELECT` and
`INSERT`, never `UPDATE` or `DELETE`. Its payload is the minimised copy (an
allowlist of fields; no phone, email, UPI address or card holder name).

The invoice payment created when an online payment was applied carried no
reference, so the Razorpay payment id never showed on the invoice. This
fills it in for payments already applied. Every accounting table is under
FORCE ROW LEVEL SECURITY, so the backfill runs once per tenant. There is no
data downgrade for it.

Revision ID: d5b1f8a3c694
Revises: c8a2e6d4f135
Create Date: 2026-12-29 10:00:00.000000
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from alembic import op

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "d5b1f8a3c694"
down_revision: str | None = "c8a2e6d4f135"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SCHEMA = "accounting"
_TABLE = "online_payment_event"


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
        ALTER TABLE {_SCHEMA}.online_payment
            ADD COLUMN acquirer_reference text,
            ADD COLUMN method_detail text,
            ADD COLUMN failure_code text,
            ADD COLUMN failure_reason text,
            ADD COLUMN failed_attempts integer NOT NULL DEFAULT 0
                CHECK (failed_attempts >= 0),
            ADD COLUMN last_failed_at timestamptz
    """)

    op.execute(f"""
        CREATE TABLE {_SCHEMA}.{_TABLE} (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenant.tenant(id) ON DELETE CASCADE,
            online_payment_id uuid
                REFERENCES {_SCHEMA}.online_payment(id) ON DELETE SET NULL,
            provider text NOT NULL,
            provider_event_id text NOT NULL,
            event_type text NOT NULL,
            outcome text NOT NULL
                CHECK (outcome IN ('applied', 'ignored', 'duplicate', 'unknown_link')),
            payload jsonb NOT NULL,
            received_at timestamptz NOT NULL,
            CONSTRAINT uq_{_TABLE}_event UNIQUE (tenant_id, provider, provider_event_id)
        )
    """)
    op.execute(
        f"CREATE INDEX idx_{_SCHEMA}_{_TABLE}_payment "
        f"ON {_SCHEMA}.{_TABLE} (online_payment_id, received_at)"
    )

    op.execute(_app_role_block(f"GRANT SELECT, INSERT ON {_SCHEMA}.{_TABLE} TO %I"))
    op.execute(_app_role_block(f"REVOKE UPDATE, DELETE ON {_SCHEMA}.{_TABLE} FROM %I"))

    op.execute(f"ALTER TABLE {_SCHEMA}.{_TABLE} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {_SCHEMA}.{_TABLE} FORCE ROW LEVEL SECURITY")
    op.execute(f"""
        CREATE POLICY rls_{_SCHEMA}_{_TABLE}_isolation ON {_SCHEMA}.{_TABLE}
        USING (
            tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
        )
    """)

    op.execute(f"""
        DO $$
        DECLARE
            t uuid;
        BEGIN
            FOR t IN SELECT id FROM tenant.tenant LOOP
                PERFORM set_config('app.current_tenant_id', t::text, true);

                UPDATE {_SCHEMA}.payment p
                SET reference = op.provider_payment_id
                FROM {_SCHEMA}.online_payment op
                WHERE op.applied_payment_id = p.id
                  AND p.reference IS NULL
                  AND op.provider_payment_id IS NOT NULL;
            END LOOP;
            PERFORM set_config('app.current_tenant_id', '', true);
        END
        $$;
    """)


def downgrade() -> None:
    op.execute(f"DROP TABLE IF EXISTS {_SCHEMA}.{_TABLE}")
    op.execute(f"""
        ALTER TABLE {_SCHEMA}.online_payment
            DROP COLUMN IF EXISTS last_failed_at,
            DROP COLUMN IF EXISTS failed_attempts,
            DROP COLUMN IF EXISTS failure_reason,
            DROP COLUMN IF EXISTS failure_code,
            DROP COLUMN IF EXISTS method_detail,
            DROP COLUMN IF EXISTS acquirer_reference
    """)
