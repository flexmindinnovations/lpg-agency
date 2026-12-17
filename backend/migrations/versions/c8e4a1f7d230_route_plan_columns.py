"""route plan: number, start, end, via points, path, corridor, cutoff, repeat_of

Feature 82 (route-based dispatch). `delivery.route` gains the columns that let
an order be mapped to a route by itself. All are nullable: a route planned the
old way (a driver, a vehicle and a day) keeps them empty and nothing changes.

The via points, the road path and the covered pincodes are small lists that are
always read with the route and matched in Python (`RouteMatcher`), so they are
JSONB on the route row rather than child tables. Row-level security on
`delivery.route` therefore covers all of them; there is no new table to forget.

Revision ID: c8e4a1f7d230
Revises: b7d2e9f1a3c5
Create Date: 2026-12-14
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "c8e4a1f7d230"
down_revision: str | None = "b7d2e9f1a3c5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SCHEMA = "delivery"


def _col(name: str, type_: sa.types.TypeEngine[object], **kwargs: object) -> None:
    op.add_column("route", sa.Column(name, type_, nullable=True, **kwargs), schema=_SCHEMA)  # type: ignore[arg-type]


def upgrade() -> None:
    _col("route_number", sa.String(40))
    _col("start_latitude", sa.Float())
    _col("start_longitude", sa.Float())
    _col("start_label", sa.String(200))
    _col("end_latitude", sa.Float())
    _col("end_longitude", sa.Float())
    _col("end_label", sa.String(200))
    _col("via_points", postgresql.JSONB(astext_type=sa.Text()))
    _col("path", postgresql.JSONB(astext_type=sa.Text()))
    _col("covered_pincodes", postgresql.JSONB(astext_type=sa.Text()))
    _col("corridor_km", sa.Float())
    _col("cutoff_at", sa.DateTime(timezone=True))
    op.add_column(
        "route",
        sa.Column(
            "repeat_of",
            sa.Uuid(),
            sa.ForeignKey(f"{_SCHEMA}.route.id", ondelete="SET NULL"),
            nullable=True,
        ),
        schema=_SCHEMA,
    )

    # Either the whole plan is there or none of it is.
    op.create_check_constraint(
        "ck_route_plan_complete",
        "route",
        "(route_number IS NULL AND start_latitude IS NULL AND start_longitude IS NULL"
        " AND end_latitude IS NULL AND end_longitude IS NULL AND corridor_km IS NULL)"
        " OR (route_number IS NOT NULL AND start_latitude IS NOT NULL"
        " AND start_longitude IS NOT NULL AND end_latitude IS NOT NULL"
        " AND end_longitude IS NOT NULL AND corridor_km IS NOT NULL)",
        schema=_SCHEMA,
    )
    op.create_check_constraint(
        "ck_route_corridor_km",
        "route",
        "corridor_km IS NULL OR (corridor_km > 0 AND corridor_km <= 25)",
        schema=_SCHEMA,
    )
    # A route number is unique within an agency.
    op.create_index(
        "uq_route_tenant_number",
        "route",
        ["tenant_id", "route_number"],
        unique=True,
        schema=_SCHEMA,
        postgresql_where=sa.text("route_number IS NOT NULL"),
    )
    # "Routes open on a day" is the matcher's one query.
    op.create_index(
        "ix_route_tenant_date_status",
        "route",
        ["tenant_id", "route_date", "status"],
        schema=_SCHEMA,
    )


def downgrade() -> None:
    op.drop_index("ix_route_tenant_date_status", table_name="route", schema=_SCHEMA)
    op.drop_index("uq_route_tenant_number", table_name="route", schema=_SCHEMA)
    op.drop_constraint("ck_route_corridor_km", "route", schema=_SCHEMA, type_="check")
    op.drop_constraint("ck_route_plan_complete", "route", schema=_SCHEMA, type_="check")
    for name in (
        "repeat_of",
        "cutoff_at",
        "corridor_km",
        "covered_pincodes",
        "path",
        "via_points",
        "end_label",
        "end_longitude",
        "end_latitude",
        "start_label",
        "start_longitude",
        "start_latitude",
        "route_number",
    ):
        op.drop_column("route", name, schema=_SCHEMA)
