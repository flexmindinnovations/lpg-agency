"""allow Supergas as a supplier brand

Revision ID: c4e8a1f7d263
Revises: b7c1e4a9d352
Create Date: 2026-12-23

Feature 85. Private cylinder suppliers such as Supergas are vendors too, so
`supergas` joins the codes a vendor, a goods receipt and an OMC return note may
carry. Only the three check constraints that list the codes change; no data
moves.
"""

from __future__ import annotations

from alembic import op

revision = "c4e8a1f7d263"
down_revision = "b7c1e4a9d352"
branch_labels = None
depends_on = None

_SCHEMA = "inventory"
_OLD = ("iocl", "bpcl", "hpcl", "other")
_NEW = ("iocl", "bpcl", "hpcl", "supergas", "other")

#: (table, column, constraint name after the naming convention, column may be
#: null). Plain SQL keeps the names exact; the convention would otherwise prefix
#: them again.
_CONSTRAINTS = (
    ("vendor", "omc", "ck_vendor_omc", False),
    ("omc_return_note", "destination_omc", "ck_omc_return_note_destination_omc", False),
    (
        "goods_receipt_note",
        "source_omc",
        "ck_goods_receipt_note_ck_goods_receipt_note_source_omc",
        True,
    ),
)


def _swap(codes: tuple[str, ...]) -> None:
    listed = ", ".join(f"'{code}'" for code in codes)
    for table, column, name, nullable in _CONSTRAINTS:
        rule = f"{column} IN ({listed})"
        if nullable:
            rule = f"{column} IS NULL OR {rule}"
        op.execute(f"ALTER TABLE {_SCHEMA}.{table} DROP CONSTRAINT {name}")
        op.execute(f"ALTER TABLE {_SCHEMA}.{table} ADD CONSTRAINT {name} CHECK ({rule})")


def upgrade() -> None:
    _swap(_NEW)


def downgrade() -> None:
    _swap(_OLD)
