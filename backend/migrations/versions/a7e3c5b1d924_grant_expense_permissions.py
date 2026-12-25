"""grant the expense permissions

Revision ID: a7e3c5b1d924
Revises: f6c9e2b7a413
Create Date: 2026-12-24 16:00:00.000000

Feature 87. `expenses:read` (agency admin, manager, accountant) lets someone see
expenses and the spending report; `expenses:manage` (agency admin, accountant)
lets them record and change expenses. Voiding an expense and managing the
categories need `tenant:configure`, which an agency admin already has.

Permissions are copied per person, so besides the role grants this gives each
code to everyone who already holds one of its roles; people added later get
theirs from the role.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

import sqlalchemy as sa
from alembic import op

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "a7e3c5b1d924"
down_revision: str | None = "f6c9e2b7a413"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SCHEMA = "identity"
_PERMISSIONS: list[tuple[str, list[str]]] = [
    ("expenses:read", ["agency_admin", "manager", "accountant"]),
    ("expenses:manage", ["agency_admin", "accountant"]),
]


def upgrade() -> None:
    permission_table = sa.table(
        "permission",
        sa.column("id", sa.Uuid()),
        sa.column("code", sa.String()),
        sa.column("resource", sa.String()),
        sa.column("action", sa.String()),
        schema=_SCHEMA,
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
                    INSERT INTO {_SCHEMA}.role_permission
                        (id, role_id, permission_id, created_at)
                    SELECT gen_random_uuid(), r.id, p.id, now()
                    FROM {_SCHEMA}.role r, {_SCHEMA}.permission p
                    WHERE r.code = :role_code AND p.code = :permission_code
                    ON CONFLICT (role_id, permission_id) DO NOTHING
                """).bindparams(role_code=role, permission_code=code)
            )
        roles_sql = ", ".join(f"'{role}'" for role in roles)
        op.execute(f"""
            INSERT INTO {_SCHEMA}.identity_user_permission
                (id, user_id, permission_id, created_at)
            SELECT gen_random_uuid(), u.id, p.id, now()
            FROM {_SCHEMA}.identity_user u
            JOIN {_SCHEMA}.permission p ON p.code = '{code}'
            WHERE u.role IN ({roles_sql})
              AND NOT EXISTS (
                  SELECT 1 FROM {_SCHEMA}.identity_user_permission existing
                  WHERE existing.user_id = u.id AND existing.permission_id = p.id
              )
        """)


def downgrade() -> None:
    codes = ", ".join(f"'{code}'" for code, _roles in _PERMISSIONS)
    op.execute(f"""
        DELETE FROM {_SCHEMA}.identity_user_permission
        WHERE permission_id IN (
            SELECT id FROM {_SCHEMA}.permission WHERE code IN ({codes})
        )
    """)
    op.execute(f"""
        DELETE FROM {_SCHEMA}.role_permission
        WHERE permission_id IN (
            SELECT id FROM {_SCHEMA}.permission WHERE code IN ({codes})
        )
    """)
    op.execute(f"DELETE FROM {_SCHEMA}.permission WHERE code IN ({codes})")
