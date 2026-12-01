"""create messaging.whatsapp_credential

Per-agency WhatsApp Cloud API setup (ADR-080). Each agency has its own
WhatsApp Business number, so the number id, access token and app secret
cannot be platform environment variables. One row per tenant:

- `phone_number_id` (Meta's id for the business number) and `waba_id` are
  not secrets. `phone_number_id` is unique across tenants so an inbound
  message can only ever belong to one agency.
- `access_token_encrypted` and `app_secret_encrypted` are Fernet ciphertext
  (`LPG_KYC_ENCRYPTION_KEY`, as for Razorpay keys in ADR-067).
- `verify_token` is the handshake text Meta echoes back when the webhook is
  subscribed. It proves nothing about message senders (the app secret's HMAC
  does), so it is stored in clear and shown to the admin for copying.
- `webhook_token` is an opaque random value forming the agency's own webhook
  URL, so the unauthenticated webhook can find the tenant, and therefore the
  app secret to verify the signature with, before it trusts anything in the
  body. `messaging.whatsapp_credential_resolve_tenant(text)` is the
  SECURITY DEFINER lookup, the same bootstrap as ADR-067.

Row-level security confines every other access to the caller's own tenant.

Revision ID: b7d2e9f1a3c5
Revises: f5c8d1a4b926
Create Date: 2026-12-01
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from alembic import op

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "b7d2e9f1a3c5"
down_revision: str | None = "f5c8d1a4b926"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SCHEMA = "messaging"
_TABLE = "whatsapp_credential"
_RESOLVER = "whatsapp_credential_resolve_tenant"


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
        CREATE TABLE {_SCHEMA}.{_TABLE} (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL UNIQUE REFERENCES tenant.tenant(id) ON DELETE CASCADE,
            phone_number_id text NOT NULL UNIQUE,
            waba_id text,
            access_token_encrypted text NOT NULL,
            app_secret_encrypted text NOT NULL,
            verify_token text NOT NULL,
            webhook_token text NOT NULL UNIQUE,
            enabled boolean NOT NULL DEFAULT true,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            updated_by uuid,
            version integer NOT NULL DEFAULT 1
        )
    """)
    op.execute(_app_role_block(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {_SCHEMA}.{_TABLE} TO %I"))
    op.execute(f"ALTER TABLE {_SCHEMA}.{_TABLE} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {_SCHEMA}.{_TABLE} FORCE ROW LEVEL SECURITY")
    op.execute(f"""
        CREATE POLICY rls_{_SCHEMA}_{_TABLE}_isolation ON {_SCHEMA}.{_TABLE}
        USING (
            tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
        )
    """)

    op.execute(f"""
        CREATE FUNCTION {_SCHEMA}.{_RESOLVER}(p_token text)
        RETURNS uuid
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = messaging, pg_temp
        AS $$
            SELECT c.tenant_id
            FROM messaging.{_TABLE} c
            JOIN tenant.tenant t ON t.id = c.tenant_id
            WHERE c.webhook_token = p_token
              AND t.is_deleted = false
              AND t.status <> 'closed';
        $$;
    """)
    op.execute(_app_role_block(f"GRANT EXECUTE ON FUNCTION {_SCHEMA}.{_RESOLVER}(text) TO %I"))


def downgrade() -> None:
    op.execute(f"DROP FUNCTION IF EXISTS {_SCHEMA}.{_RESOLVER}(text)")
    op.execute(f"DROP POLICY IF EXISTS rls_{_SCHEMA}_{_TABLE}_isolation ON {_SCHEMA}.{_TABLE}")
    op.execute(f"DROP TABLE IF EXISTS {_SCHEMA}.{_TABLE}")
