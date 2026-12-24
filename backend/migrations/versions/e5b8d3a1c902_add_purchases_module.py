"""switch Purchases on for every agency that already has Inventory

Revision ID: e5b8d3a1c902
Revises: d2f6b9a3e714
Create Date: 2026-12-24 12:00:00.000000

Vendor bills (feature 85) first shipped as part of Inventory. Purchases is now a
module of its own (`lpg.domain.license.modules`), needing Inventory, so a super
admin can switch it per agency. An agency that has Inventory on keeps its
Purchases page: this writes an `enabled = true` row for `purchases` wherever
`inventory` is on and `purchases` has no row yet, and leaves every row a super
admin has already written alone.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from alembic import op

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "e5b8d3a1c902"
down_revision: str | None = "d2f6b9a3e714"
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
                SELECT gen_random_uuid(), t, 'purchases', true
                WHERE EXISTS (
                    SELECT 1 FROM platform.tenant_module_setting
                    WHERE tenant_id = t AND module_key = 'inventory' AND enabled
                )
                ON CONFLICT (tenant_id, module_key) DO NOTHING;
            END LOOP;
            PERFORM set_config('app.current_tenant_id', '', true);
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute("DELETE FROM platform.tenant_module_setting WHERE module_key = 'purchases'")
