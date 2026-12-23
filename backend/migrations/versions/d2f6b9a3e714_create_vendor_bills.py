"""create vendor bills, their lines and payments, and the purchases permissions

Revision ID: d2f6b9a3e714
Revises: c4e8a1f7d263
Create Date: 2026-12-23

Feature 85. The agency records a cylinder supplier's tax bill, receives stock
against its lines and records what it has paid.

  - `inventory.vendor_bill`: the header and the stored totals (kept so lists
    sort and filter without recomputing). A bill number is unique per vendor
    while the bill is not cancelled, ignoring case.
  - `inventory.vendor_bill_line`: one row per line; rate has four decimals.
  - `inventory.vendor_bill_payment`: append-only; a wrong payment is voided,
    never deleted, so the application role cannot DELETE it.
  - `inventory.goods_receipt_note.vendor_bill_line_id`: nullable, because a
    receipt can arrive before its bill and be linked later.
  - Permissions `purchases:manage` (agency_admin, manager, accountant) and
    `purchases:pay` (agency_admin, accountant), granted to the role and, as
    earlier permission migrations do, copied to every existing user holding it.

All three tables use the same null-safe row-level-security predicate as the
other inventory tables.
"""

from __future__ import annotations

import uuid

import sqlalchemy as sa
from alembic import op

revision = "d2f6b9a3e714"
down_revision = "c4e8a1f7d263"
branch_labels = None
depends_on = None

_SCHEMA = "inventory"
_IDENTITY_SCHEMA = "identity"
_MODES = ("cash", "bank_transfer", "upi", "cheque")
_PERMISSIONS: list[tuple[str, list[str]]] = [
    ("purchases:manage", ["agency_admin", "manager", "accountant"]),
    ("purchases:pay", ["agency_admin", "accountant"]),
]
_MONEY = sa.Numeric(14, 2)


def _grant(table: str, privileges: str) -> str:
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
                EXECUTE format('GRANT {privileges} ON {_SCHEMA}.{table} TO %I', app_role);
            END IF;
        END
        $$;
    """


def _isolate(table: str) -> None:
    op.execute(f"ALTER TABLE {_SCHEMA}.{table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {_SCHEMA}.{table} FORCE ROW LEVEL SECURITY")
    op.execute(f"""
        CREATE POLICY rls_{_SCHEMA}_{table}_isolation ON {_SCHEMA}.{table}
        USING (
            tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
        )
    """)


def _tenant_column() -> sa.Column:
    return sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenant.tenant.id"), nullable=False)


def _created_at() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    )


def upgrade() -> None:
    op.create_table(
        "vendor_bill",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        _tenant_column(),
        sa.Column("vendor_id", sa.Uuid(), sa.ForeignKey(f"{_SCHEMA}.vendor.id"), nullable=False),
        sa.Column("bill_number", sa.String(50), nullable=False),
        sa.Column("bill_date", sa.Date(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("terms", sa.String(200), nullable=True),
        sa.Column("notes", sa.String(1000), nullable=True),
        sa.Column("inter_state", sa.Boolean(), nullable=False),
        sa.Column("round_off", sa.Numeric(5, 2), nullable=False, server_default=sa.text("0")),
        sa.Column("sub_total", _MONEY, nullable=False),
        sa.Column("cgst", _MONEY, nullable=False),
        sa.Column("sgst", _MONEY, nullable=False),
        sa.Column("igst", _MONEY, nullable=False),
        sa.Column("total", _MONEY, nullable=False),
        sa.Column("paid_total", _MONEY, nullable=False, server_default=sa.text("0")),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancel_reason", sa.String(1000), nullable=True),
        _created_at(),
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
        sa.CheckConstraint("total >= 0 AND paid_total >= 0", name="amounts"),
        schema=_SCHEMA,
    )
    op.create_index(
        "uq_inventory_vendor_bill_number",
        "vendor_bill",
        [sa.text("tenant_id"), sa.text("vendor_id"), sa.text("lower(bill_number)")],
        unique=True,
        schema=_SCHEMA,
        postgresql_where=sa.text("NOT is_deleted AND cancelled_at IS NULL"),
    )
    op.create_index(
        "ix_inventory_vendor_bill_tenant_date",
        "vendor_bill",
        ["tenant_id", sa.text("bill_date DESC")],
        schema=_SCHEMA,
    )

    op.create_table(
        "vendor_bill_line",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        _tenant_column(),
        sa.Column("bill_id", sa.Uuid(), sa.ForeignKey(f"{_SCHEMA}.vendor_bill.id"), nullable=False),
        sa.Column("line_no", sa.SmallInteger(), nullable=False),
        sa.Column(
            "cylinder_type_id",
            sa.Uuid(),
            sa.ForeignKey("tenant.cylinder_type.id"),
            nullable=False,
        ),
        sa.Column("description", sa.String(200), nullable=False),
        sa.Column("hsn_code", sa.String(8), nullable=True),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("rate", sa.Numeric(12, 4), nullable=False),
        sa.Column("gst_rate_percent", sa.Numeric(5, 2), nullable=False),
        sa.Column("amount", _MONEY, nullable=False),
        sa.Column("tax", _MONEY, nullable=False),
        _created_at(),
        sa.CheckConstraint("quantity > 0 AND rate > 0", name="positive"),
        sa.UniqueConstraint("bill_id", "line_no", name="uq_vendor_bill_line_no"),
        schema=_SCHEMA,
    )
    op.create_index(
        "ix_inventory_vendor_bill_line_bill", "vendor_bill_line", ["bill_id"], schema=_SCHEMA
    )

    modes = ", ".join(f"'{mode}'" for mode in _MODES)
    op.create_table(
        "vendor_bill_payment",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        _tenant_column(),
        sa.Column("bill_id", sa.Uuid(), sa.ForeignKey(f"{_SCHEMA}.vendor_bill.id"), nullable=False),
        sa.Column("amount", _MONEY, nullable=False),
        sa.Column("paid_on", sa.Date(), nullable=False),
        sa.Column("mode", sa.String(20), nullable=False),
        sa.Column("reference", sa.String(100), nullable=True),
        sa.Column("notes", sa.String(1000), nullable=True),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("voided_by", sa.Uuid(), nullable=True),
        sa.Column("void_reason", sa.String(1000), nullable=True),
        _created_at(),
        sa.CheckConstraint("amount > 0", name="amount"),
        sa.CheckConstraint(f"mode IN ({modes})", name="mode"),
        schema=_SCHEMA,
    )
    op.create_index(
        "ix_inventory_vendor_bill_payment_bill",
        "vendor_bill_payment",
        ["bill_id"],
        schema=_SCHEMA,
    )

    for table in ("vendor_bill", "vendor_bill_line", "vendor_bill_payment"):
        _isolate(table)
    op.execute(_grant("vendor_bill", "SELECT, INSERT, UPDATE"))
    # Lines are replaced as a set while a bill is still editable.
    op.execute(_grant("vendor_bill_line", "SELECT, INSERT, UPDATE, DELETE"))
    op.execute(_grant("vendor_bill_payment", "SELECT, INSERT, UPDATE"))

    op.add_column(
        "goods_receipt_note",
        sa.Column(
            "vendor_bill_line_id",
            sa.Uuid(),
            sa.ForeignKey(f"{_SCHEMA}.vendor_bill_line.id"),
            nullable=True,
        ),
        schema=_SCHEMA,
    )
    op.create_index(
        "ix_inventory_goods_receipt_note_bill_line",
        "goods_receipt_note",
        ["vendor_bill_line_id"],
        schema=_SCHEMA,
    )

    permission_table = sa.table(
        "permission",
        sa.column("id", sa.Uuid()),
        sa.column("code", sa.String()),
        sa.column("resource", sa.String()),
        sa.column("action", sa.String()),
        schema=_IDENTITY_SCHEMA,
    )
    op.bulk_insert(
        permission_table,
        [
            {
                "id": uuid.uuid4(),
                "code": code,
                "resource": code.split(":")[0],
                "action": code.split(":")[1],
            }
            for code, _roles in _PERMISSIONS
        ],
    )
    for code, roles in _PERMISSIONS:
        for role in roles:
            op.execute(
                sa.text(f"""
                    INSERT INTO {_IDENTITY_SCHEMA}.role_permission
                        (id, role_id, permission_id, created_at)
                    SELECT gen_random_uuid(), r.id, p.id, now()
                    FROM {_IDENTITY_SCHEMA}.role r, {_IDENTITY_SCHEMA}.permission p
                    WHERE r.code = :role_code AND p.code = :permission_code
                    ON CONFLICT (role_id, permission_id) DO NOTHING
                """).bindparams(role_code=role, permission_code=code)
            )
        # People keep their own copy of what their role grants, so give it to
        # everyone who already holds the role, not only to future users.
        roles_sql = ", ".join(f"'{role}'" for role in roles)
        op.execute(f"""
            INSERT INTO {_IDENTITY_SCHEMA}.identity_user_permission
                (id, user_id, permission_id, created_at)
            SELECT gen_random_uuid(), u.id, p.id, now()
            FROM {_IDENTITY_SCHEMA}.identity_user u
            JOIN {_IDENTITY_SCHEMA}.permission p ON p.code = '{code}'
            WHERE u.role IN ({roles_sql})
              AND NOT EXISTS (
                  SELECT 1 FROM {_IDENTITY_SCHEMA}.identity_user_permission existing
                  WHERE existing.user_id = u.id AND existing.permission_id = p.id
              )
        """)


def downgrade() -> None:
    codes = ", ".join(f"'{code}'" for code, _roles in _PERMISSIONS)
    op.execute(f"""
        DELETE FROM {_IDENTITY_SCHEMA}.identity_user_permission
        WHERE permission_id IN (
            SELECT id FROM {_IDENTITY_SCHEMA}.permission WHERE code IN ({codes})
        )
    """)
    op.execute(f"""
        DELETE FROM {_IDENTITY_SCHEMA}.role_permission
        WHERE permission_id IN (
            SELECT id FROM {_IDENTITY_SCHEMA}.permission WHERE code IN ({codes})
        )
    """)
    op.execute(f"DELETE FROM {_IDENTITY_SCHEMA}.permission WHERE code IN ({codes})")
    op.drop_index(
        "ix_inventory_goods_receipt_note_bill_line",
        table_name="goods_receipt_note",
        schema=_SCHEMA,
    )
    op.drop_column("goods_receipt_note", "vendor_bill_line_id", schema=_SCHEMA)
    op.drop_table("vendor_bill_payment", schema=_SCHEMA)
    op.drop_table("vendor_bill_line", schema=_SCHEMA)
    op.drop_table("vendor_bill", schema=_SCHEMA)
