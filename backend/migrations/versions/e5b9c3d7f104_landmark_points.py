"""Master routes and trips may start or end at a landmark with no map position.

Revision ID: e5b9c3d7f104
Revises: d3a6f8b1c492
Create Date: 2026-12-16

Feature 82, ADR-084. When place search is down or its daily quota is used up,
the admin types a landmark ("Kondhwa, Pune") as a route's Start or End. The
landmark is kept with its name and no coordinates until it is found on the map.

* `delivery.master_route`: the start and end coordinates may be NULL, both or
  neither for each point, and a point with no coordinates must have a name.
* `delivery.route`: the same for a trip's plan (a trip copies its master route's
  points), replacing `ck_route_plan_complete`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from alembic import op

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "e5b9c3d7f104"
down_revision: str | None = "d3a6f8b1c492"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SCHEMA = "delivery"

_MASTER_POINTS = (
    "((start_latitude IS NULL) = (start_longitude IS NULL))"
    " AND ((end_latitude IS NULL) = (end_longitude IS NULL))"
    " AND (start_latitude IS NOT NULL OR length(btrim(coalesce(start_label, ''))) > 0)"
    " AND (end_latitude IS NOT NULL OR length(btrim(coalesce(end_label, ''))) > 0)"
)
_ROUTE_PLAN_OLD = (
    "(route_number IS NULL AND start_latitude IS NULL AND start_longitude IS NULL"
    " AND end_latitude IS NULL AND end_longitude IS NULL AND corridor_km IS NULL)"
    " OR (route_number IS NOT NULL AND start_latitude IS NOT NULL"
    " AND start_longitude IS NOT NULL AND end_latitude IS NOT NULL"
    " AND end_longitude IS NOT NULL AND corridor_km IS NOT NULL)"
)
_ROUTE_PLAN_NEW = (
    "(route_number IS NULL AND start_latitude IS NULL AND start_longitude IS NULL"
    " AND end_latitude IS NULL AND end_longitude IS NULL AND corridor_km IS NULL)"
    " OR (route_number IS NOT NULL AND corridor_km IS NOT NULL"
    " AND ((start_latitude IS NULL) = (start_longitude IS NULL))"
    " AND ((end_latitude IS NULL) = (end_longitude IS NULL))"
    " AND (start_latitude IS NOT NULL OR length(btrim(coalesce(start_label, ''))) > 0)"
    " AND (end_latitude IS NOT NULL OR length(btrim(coalesce(end_label, ''))) > 0))"
)


def upgrade() -> None:
    for column in ("start_latitude", "start_longitude", "end_latitude", "end_longitude"):
        op.alter_column(
            "master_route", column, existing_type=sa.Float(), nullable=True, schema=_SCHEMA
        )
    op.create_check_constraint(
        "ck_master_route_points", "master_route", _MASTER_POINTS, schema=_SCHEMA
    )
    op.drop_constraint("ck_route_plan_complete", "route", schema=_SCHEMA, type_="check")
    op.create_check_constraint("ck_route_plan_complete", "route", _ROUTE_PLAN_NEW, schema=_SCHEMA)


def downgrade() -> None:
    # A landmark with no coordinates cannot be kept by the old rules, and the
    # data is the agency's own, so this refuses instead of deleting it.
    bind = op.get_bind()
    waiting = bind.execute(
        sa.text(
            f"SELECT (SELECT count(*) FROM {_SCHEMA}.master_route"
            " WHERE start_latitude IS NULL OR end_latitude IS NULL)"
            f" + (SELECT count(*) FROM {_SCHEMA}.route WHERE route_number IS NOT NULL"
            " AND (start_latitude IS NULL OR end_latitude IS NULL))"
        )
    ).scalar_one()
    if waiting:
        msg = (
            f"{waiting} master routes or trips start or end at a landmark with no map "
            "position. Find them on the map (or remove them) before downgrading."
        )
        raise RuntimeError(msg)
    op.drop_constraint("ck_route_plan_complete", "route", schema=_SCHEMA, type_="check")
    op.create_check_constraint("ck_route_plan_complete", "route", _ROUTE_PLAN_OLD, schema=_SCHEMA)
    op.drop_constraint("ck_master_route_points", "master_route", schema=_SCHEMA, type_="check")
    for column in ("start_latitude", "start_longitude", "end_latitude", "end_longitude"):
        op.alter_column(
            "master_route", column, existing_type=sa.Float(), nullable=False, schema=_SCHEMA
        )
