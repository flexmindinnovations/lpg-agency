"""create inventory.vendor and link goods receipts to a vendor

Revision ID: b7c1e4a9d352
Revises: a2d7c4e9b186
Create Date: 2026-12-23

Feature 84. A vendor is a cylinder supplier (an OMC, one of its bottling
plants or a distributor depot) that goods are received from.

  - `inventory.vendor`: the master record, tenant-scoped with the same
    null-safe row-level-security predicate as the other inventory tables.
    A name is unique per tenant among live vendors (ignoring case), and so is
    a GSTIN when one is given.
  - `inventory.goods_receipt_note.vendor_id`: nullable, because receipts made
    before this feature have no vendor and stay unlinked. The application
    requires one on every *new* receipt; the database does not, so old rows
    stay valid.

The application role gets SELECT, INSERT and UPDATE on the vendor table (a
vendor is deactivated, never deleted).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from alembic import op

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "b7c1e4a9d352"
down_revision: str | None = "a2d7c4e9b186"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SCHEMA = "inventory"
_TABLE = "vendor"
_OMCS = ("iocl", "bpcl", "hpcl", "other")


def _grant(privileges: str) -> str:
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
                EXECUTE format(
                    'GRANT {privileges} ON {_SCHEMA}.{_TABLE} TO %I', app_role
                );
            END IF;
        END
        $$;
    """


def upgrade() -> None:
    omcs = ", ".join(f"'{omc}'" for omc in _OMCS)
    op.create_table(
        _TABLE,
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenant.tenant.id"), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("omc", sa.String(20), nullable=False),
        sa.Column("plant_code", sa.String(50), nullable=True),
        sa.Column("contact_person", sa.String(200), nullable=True),
        sa.Column("phone", sa.String(20), nullable=False),
        sa.Column("email", sa.String(254), nullable=True),
        sa.Column("address_line", sa.String(500), nullable=True),
        sa.Column("city", sa.String(100), nullable=True),
        sa.Column("state_code", sa.String(2), nullable=True),
        sa.Column("pincode", sa.String(6), nullable=True),
        sa.Column("gstin", sa.String(15), nullable=True),
        sa.Column("pan", sa.String(10), nullable=True),
        sa.Column("payment_terms", sa.String(200), nullable=True),
        sa.Column("bank_name", sa.String(200), nullable=True),
        sa.Column("bank_account_number", sa.String(18), nullable=True),
        sa.Column("bank_ifsc", sa.String(11), nullable=True),
        sa.Column("notes", sa.String(1000), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by", sa.Uuid(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.CheckConstraint(f"omc IN ({omcs})", name="omc"),
        schema=_SCHEMA,
    )
    op.create_index(
        "uq_inventory_vendor_tenant_name",
        _TABLE,
        [sa.text("tenant_id"), sa.text("lower(name)")],
        unique=True,
        schema=_SCHEMA,
        postgresql_where=sa.text("NOT is_deleted"),
    )
    op.create_index(
        "uq_inventory_vendor_tenant_gstin",
        _TABLE,
        ["tenant_id", "gstin"],
        unique=True,
        schema=_SCHEMA,
        postgresql_where=sa.text("NOT is_deleted AND gstin IS NOT NULL"),
    )

    op.execute(f"ALTER TABLE {_SCHEMA}.{_TABLE} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {_SCHEMA}.{_TABLE} FORCE ROW LEVEL SECURITY")
    op.execute(f"""
        CREATE POLICY rls_{_SCHEMA}_{_TABLE}_isolation ON {_SCHEMA}.{_TABLE}
        USING (
            tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
        )
    """)
    op.execute(_grant("SELECT, INSERT, UPDATE"))

    op.add_column(
        "goods_receipt_note",
        sa.Column("vendor_id", sa.Uuid(), sa.ForeignKey(f"{_SCHEMA}.{_TABLE}.id"), nullable=True),
        schema=_SCHEMA,
    )
    op.create_index(
        "idx_inventory_grn_vendor",
        "goods_receipt_note",
        ["vendor_id"],
        schema=_SCHEMA,
    )


def downgrade() -> None:
    op.drop_index("idx_inventory_grn_vendor", table_name="goods_receipt_note", schema=_SCHEMA)
    op.drop_column("goods_receipt_note", "vendor_id", schema=_SCHEMA)
    op.execute(f"DROP POLICY IF EXISTS rls_{_SCHEMA}_{_TABLE}_isolation ON {_SCHEMA}.{_TABLE}")
    op.drop_table(_TABLE, schema=_SCHEMA)
