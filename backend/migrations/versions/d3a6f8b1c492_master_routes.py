"""master routes: delivery.master_route, delivery.master_route_member, route.master_route_id

Feature 82, "Master routes" (ADR-084). An agency creates a master route once - a
start, an end, the road between, a corridor, pincodes, a default cutoff time -
and starts it each day as a trip (`delivery.route`), which records which master
route it is a run of. A delivery address can be linked to one master route
(`delivery.master_route_member`), so its orders go to that route's trip first.

Both new tables carry `tenant_id` and row-level security. A master route is
never deleted by the application, only deactivated.

Revision ID: d3a6f8b1c492
Revises: c8e4a1f7d230
Create Date: 2026-12-15
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "d3a6f8b1c492"
down_revision: str | None = "c8e4a1f7d230"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SCHEMA = "delivery"


def _grant(*, table: str, privileges: str) -> str:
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


def _enable_rls(table: str) -> None:
    op.execute(f"ALTER TABLE {_SCHEMA}.{table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {_SCHEMA}.{table} FORCE ROW LEVEL SECURITY")
    op.execute(f"""
        CREATE POLICY rls_{_SCHEMA}_{table}_isolation ON {_SCHEMA}.{table}
        USING (
            tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
        )
    """)


def upgrade() -> None:
    op.create_table(
        "master_route",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenant.tenant.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "branch_id",
            sa.Uuid(),
            sa.ForeignKey("tenant.branch.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("start_latitude", sa.Float(), nullable=False),
        sa.Column("start_longitude", sa.Float(), nullable=False),
        sa.Column("start_label", sa.String(200)),
        sa.Column("end_latitude", sa.Float(), nullable=False),
        sa.Column("end_longitude", sa.Float(), nullable=False),
        sa.Column("end_label", sa.String(200)),
        sa.Column("via_points", postgresql.JSONB(astext_type=sa.Text())),
        sa.Column("path", postgresql.JSONB(astext_type=sa.Text())),
        sa.Column("covered_pincodes", postgresql.JSONB(astext_type=sa.Text())),
        sa.Column("corridor_km", sa.Float(), nullable=False),
        sa.Column("cutoff_time", sa.Time()),
        sa.Column(
            "default_driver_id",
            sa.Uuid(),
            sa.ForeignKey(f"{_SCHEMA}.driver.id", ondelete="SET NULL"),
        ),
        sa.Column(
            "default_vehicle_id",
            sa.Uuid(),
            sa.ForeignKey(f"{_SCHEMA}.vehicle.id", ondelete="SET NULL"),
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("created_by", sa.Uuid()),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("updated_by", sa.Uuid()),
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.CheckConstraint("length(btrim(name)) > 0", name="ck_master_route_name"),
        sa.CheckConstraint(
            "corridor_km > 0 AND corridor_km <= 25", name="ck_master_route_corridor_km"
        ),
        schema=_SCHEMA,
    )
    # A name is unique within an agency, ignoring case.
    op.execute(
        f"CREATE UNIQUE INDEX uq_master_route_tenant_name "
        f"ON {_SCHEMA}.master_route (tenant_id, lower(name))"
    )
    op.create_index(
        "ix_master_route_tenant_branch", "master_route", ["tenant_id", "branch_id"], schema=_SCHEMA
    )
    _enable_rls("master_route")
    op.execute(_grant(table="master_route", privileges="SELECT, INSERT, UPDATE"))

    op.create_table(
        "master_route_member",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenant.tenant.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "master_route_id",
            sa.Uuid(),
            sa.ForeignKey(f"{_SCHEMA}.master_route.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "customer_address_id",
            sa.Uuid(),
            sa.ForeignKey("customer.customer_address.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("created_by", sa.Uuid()),
        schema=_SCHEMA,
    )
    # An address rides at most one master route.
    op.create_index(
        "uq_master_route_member_address",
        "master_route_member",
        ["customer_address_id"],
        unique=True,
        schema=_SCHEMA,
    )
    op.create_index(
        "ix_master_route_member_master", "master_route_member", ["master_route_id"], schema=_SCHEMA
    )
    _enable_rls("master_route_member")
    op.execute(_grant(table="master_route_member", privileges="SELECT, INSERT, DELETE"))

    op.add_column(
        "route",
        sa.Column(
            "master_route_id",
            sa.Uuid(),
            sa.ForeignKey(f"{_SCHEMA}.master_route.id", ondelete="SET NULL"),
            nullable=True,
        ),
        schema=_SCHEMA,
    )
    op.create_index("ix_route_master_route", "route", ["master_route_id"], schema=_SCHEMA)


def downgrade() -> None:
    op.drop_index("ix_route_master_route", table_name="route", schema=_SCHEMA)
    op.drop_column("route", "master_route_id", schema=_SCHEMA)
    for table in ("master_route_member", "master_route"):
        op.execute(f"DROP POLICY IF EXISTS rls_{_SCHEMA}_{table}_isolation ON {_SCHEMA}.{table}")
    op.drop_table("master_route_member", schema=_SCHEMA)
    op.drop_table("master_route", schema=_SCHEMA)
