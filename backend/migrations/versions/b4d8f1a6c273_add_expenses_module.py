"""switch Expenses on for every agency

Revision ID: b4d8f1a6c273
Revises: a7e3c5b1d924
Create Date: 2026-12-24 17:00:00.000000

Expenses (feature 87) is a module of its own (`lpg.domain.license.modules`) with
no module it depends on. This writes an `enabled = true` row for
`expenses` for every agency that has no row yet, and leaves every row a super
admin has already written alone. A new agency gets its modules at creation.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from alembic import op

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "b4d8f1a6c273"
down_revision: str | None = "a7e3c5b1d924"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        DECLARE
            t uuid;
        BEGIN
            FOR t IN SELECT id FROM tenant.tenant LOOP
                PERFORM set_config('app.current_tenant_id', t::text, true);

                INSERT INTO platform.tenant_module_setting (id, tenant_id, module_key, enabled)
                VALUES (gen_random_uuid(), t, 'expenses', true)
                ON CONFLICT (tenant_id, module_key) DO NOTHING;
            END LOOP;
            PERFORM set_config('app.current_tenant_id', '', true);
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute("DELETE FROM platform.tenant_module_setting WHERE module_key = 'expenses'")
