"""The application role may delete a master route.

Revision ID: a2d7c4e9b186
Revises: e5b9c3d7f104
Create Date: 2026-12-17

Feature 82, ADR-084 amendment (2026-12-17). A master route no trip was ever
started from can be deleted, so the application role needs DELETE on
`delivery.master_route` (it had SELECT, INSERT and UPDATE only). Row-level
security still limits a delete to the agency's own rows.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from alembic import op

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "a2d7c4e9b186"
down_revision: str | None = "e5b9c3d7f104"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _for_app_role(statement: str) -> str:
    """Run `statement` (with `{role}` for the application role) if that role exists."""
    return f"""
        DO $$
        DECLARE
            app_role text := CASE current_database()
                WHEN 'lpg_uat' THEN 'lpg_app_uat'
                ELSE 'lpg_app'
            END;
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = app_role) THEN
                EXECUTE format('{statement}', app_role);
            END IF;
        END
        $$;
    """


def upgrade() -> None:
    op.execute(_for_app_role("GRANT DELETE ON delivery.master_route TO %I"))


def downgrade() -> None:
    op.execute(_for_app_role("REVOKE DELETE ON delivery.master_route FROM %I"))
