"""create expenses and expense categories, with the starter categories

Revision ID: f6c9e2b7a413
Revises: e5b8d3a1c902
Create Date: 2026-12-24 15:00:00.000000

Feature 87. An agency records the money it spends that is not a vendor bill
(fuel, repairs, rent, tea) and files it under a category.

- `accounting.expense_category`: a heading, unique per agency ignoring case.
  Never deleted; switched off instead.
- `accounting.expense`: one spend. Optional vehicle and trip. A wrong one is
  voided with a reason (`voided_*`), never deleted.

Both tables get row-level security on `tenant_id`, like every tenant table.
Every agency that exists today is given the starter categories; agencies
created afterwards get them when they are provisioned. A starter list the
agency has already started to edit is not touched, because the rows are only
written where the agency has no category yet.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from alembic import op

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "f6c9e2b7a413"
down_revision: str | None = "e5b8d3a1c902"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SCHEMA = "accounting"
_MODES = ("cash", "bank_transfer", "upi", "cheque")

#: Kept in step with `lpg.domain.accounting.expense_category.STARTER_CATEGORIES`
#: by a unit test; a migration must not import application code.
_STARTER_CATEGORIES = (
    "Fuel",
    "Vehicle repair and service",
    "Insurance, permits and tax",
    "Driver and staff allowance",
    "Rent",
    "Electricity",
    "Phone and internet",
    "Office and stationery",
    "Tea and sundries",
    "Other",
)


def _audit_columns() -> list[sa.Column]:  # type: ignore[type-arg]
    return [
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
    ]


def _grant(table: str) -> str:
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
                    'GRANT SELECT, INSERT, UPDATE ON {_SCHEMA}.{table} TO %I', app_role
                );
            END IF;
        END
        $$;
    """


def _row_level_security(table: str) -> None:
    op.execute(f"ALTER TABLE {_SCHEMA}.{table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {_SCHEMA}.{table} FORCE ROW LEVEL SECURITY")
    op.execute(f"""
        CREATE POLICY rls_{_SCHEMA}_{table}_isolation ON {_SCHEMA}.{table}
        USING (
            tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
        )
    """)
    op.execute(_grant(table))


def upgrade() -> None:
    op.create_table(
        "expense_category",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenant.tenant.id"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        *_audit_columns(),
        schema=_SCHEMA,
    )
    op.create_index(
        "uq_accounting_expense_category_tenant_name",
        "expense_category",
        [sa.text("tenant_id"), sa.text("lower(name)")],
        unique=True,
        schema=_SCHEMA,
        postgresql_where=sa.text("NOT is_deleted"),
    )
    _row_level_security("expense_category")

    modes = ", ".join(f"'{mode}'" for mode in _MODES)
    op.create_table(
        "expense",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenant.tenant.id"), nullable=False),
        sa.Column("expense_date", sa.Date(), nullable=False),
        sa.Column(
            "category_id",
            sa.Uuid(),
            sa.ForeignKey(f"{_SCHEMA}.expense_category.id"),
            nullable=False,
        ),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("mode", sa.String(20), nullable=False),
        sa.Column("paid_to", sa.String(200), nullable=True),
        sa.Column("reference", sa.String(100), nullable=True),
        sa.Column("notes", sa.String(1000), nullable=True),
        sa.Column("vehicle_id", sa.Uuid(), sa.ForeignKey("delivery.vehicle.id"), nullable=True),
        sa.Column("route_id", sa.Uuid(), sa.ForeignKey("delivery.route.id"), nullable=True),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("voided_by", sa.Uuid(), nullable=True),
        sa.Column("void_reason", sa.String(500), nullable=True),
        *_audit_columns(),
        sa.CheckConstraint("amount > 0", name="amount"),
        sa.CheckConstraint(f"mode IN ({modes})", name="mode"),
        sa.CheckConstraint(
            "(voided_at IS NULL) = (voided_by IS NULL) "
            "AND (voided_at IS NULL) = (void_reason IS NULL)",
            name="void_together",
        ),
        schema=_SCHEMA,
    )
    op.create_index(
        "ix_accounting_expense_tenant_date",
        "expense",
        ["tenant_id", sa.text("expense_date DESC")],
        schema=_SCHEMA,
        postgresql_where=sa.text("NOT is_deleted"),
    )
    op.create_index("ix_accounting_expense_category", "expense", ["category_id"], schema=_SCHEMA)
    op.create_index(
        "ix_accounting_expense_vehicle",
        "expense",
        ["vehicle_id"],
        schema=_SCHEMA,
        postgresql_where=sa.text("vehicle_id IS NOT NULL"),
    )
    _row_level_security("expense")

    names = ", ".join(f"('{name}')" for name in _STARTER_CATEGORIES)
    op.execute(
        f"""
        DO $$
        DECLARE
            t uuid;
        BEGIN
            FOR t IN SELECT id FROM tenant.tenant LOOP
                PERFORM set_config('app.current_tenant_id', t::text, true);

                INSERT INTO {_SCHEMA}.expense_category (id, tenant_id, name)
                SELECT gen_random_uuid(), t, starter.name
                FROM (VALUES {names}) AS starter(name)
                WHERE NOT EXISTS (
                    SELECT 1 FROM {_SCHEMA}.expense_category WHERE tenant_id = t
                );
            END LOOP;
            PERFORM set_config('app.current_tenant_id', '', true);
        END
        $$;
        """
    )


def downgrade() -> None:
    op.drop_table("expense", schema=_SCHEMA)
    op.drop_table("expense_category", schema=_SCHEMA)
