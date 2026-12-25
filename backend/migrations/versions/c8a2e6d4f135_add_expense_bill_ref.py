"""add the bill photo to an expense

Revision ID: c8a2e6d4f135
Revises: b4d8f1a6c273
Create Date: 2026-12-25 09:00:00.000000
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from alembic import op

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "c8a2e6d4f135"
down_revision: str | None = "b4d8f1a6c273"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "expense",
        sa.Column("bill_ref", sa.String(500), nullable=True),
        schema="accounting",
    )


def downgrade() -> None:
    op.drop_column("expense", "bill_ref", schema="accounting")
