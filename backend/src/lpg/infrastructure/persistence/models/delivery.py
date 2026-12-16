"""SQLAlchemy ORM models for the delivery schema.

Maps delivery.driver and delivery.vehicle PostgreSQL tables to Python objects.

IMPORTANT — runtime type imports:
SQLAlchemy's declarative mapper resolves `Mapped[...]` annotations via
`typing.get_type_hints()` at mapper-configuration time, which needs `uuid`,
`datetime`, `date` to be present in this module's runtime namespace.
Hiding them behind `if TYPE_CHECKING:` breaks the mapping (see
`models/customer.py`'s identical note).
"""

from __future__ import annotations

import uuid  # noqa: TC003
from datetime import (
    date,  # noqa: TC003
    datetime,  # noqa: TC003
    time,  # noqa: TC003
)
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Time, Uuid, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from lpg.infrastructure.persistence.database import Base
from lpg.infrastructure.persistence.models.tenant import BranchModel, TenantModel  # noqa: F401


class DriverModel(Base):
    __tablename__ = "driver"
    __table_args__ = {"schema": "delivery"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE")
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.branch.id", ondelete="CASCADE")
    )
    identity_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.employee.id", ondelete="CASCADE")
    )
    license_number: Mapped[str] = mapped_column(String())
    license_expiry_date: Mapped[date | None] = mapped_column(Date(), nullable=True)
    status: Mapped[str] = mapped_column(String(20), server_default="active")

    # Audit columns
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    is_deleted: Mapped[bool] = mapped_column(Boolean(), server_default=text("false"))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    version: Mapped[int] = mapped_column(Integer(), server_default=text("1"))


class VehicleModel(Base):
    __tablename__ = "vehicle"
    __table_args__ = {"schema": "delivery"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE")
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.branch.id", ondelete="CASCADE")
    )
    registration_number: Mapped[str] = mapped_column(String())
    make: Mapped[str] = mapped_column(String(100))
    model: Mapped[str] = mapped_column(String(100))
    ownership_type: Mapped[str] = mapped_column(String(30), server_default="owned")
    capacity_units: Mapped[int] = mapped_column(Integer())
    status: Mapped[str] = mapped_column(String(20), server_default="active")

    # Audit columns
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    is_deleted: Mapped[bool] = mapped_column(Boolean(), server_default=text("false"))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    version: Mapped[int] = mapped_column(Integer(), server_default=text("1"))


class ComplianceDocumentModel(Base):
    """A statutory document held against a driver or vehicle. Polymorphic
    owner (`owner_type` + `owner_id`) — no DB FK on `owner_id` since it points
    at either `delivery.driver` or `delivery.vehicle`; the app layer keeps it
    consistent (same trade-off `notification`/`audit` rows make)."""

    __tablename__ = "compliance_document"
    __table_args__ = {"schema": "delivery"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE")
    )
    owner_type: Mapped[str] = mapped_column(String(20))
    owner_id: Mapped[uuid.UUID] = mapped_column(Uuid())
    doc_type: Mapped[str] = mapped_column(String(50))
    document_number: Mapped[str] = mapped_column(String())
    file_ref: Mapped[str] = mapped_column(String())
    issue_date: Mapped[date | None] = mapped_column(Date(), nullable=True)
    expiry_date: Mapped[date | None] = mapped_column(Date(), nullable=True)
    verification_status: Mapped[str] = mapped_column(String(20), server_default="pending")
    rejection_reason: Mapped[str | None] = mapped_column(String(), nullable=True)
    verified_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(), ForeignKey("identity.identity_user.id", ondelete="SET NULL"), nullable=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Cron dedupe — set when an "expiring soon" notification was last enqueued.
    last_expiry_notified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Audit columns
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    is_deleted: Mapped[bool] = mapped_column(Boolean(), server_default=text("false"))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    version: Mapped[int] = mapped_column(Integer(), server_default=text("1"))


class RouteModel(Base):
    __tablename__ = "route"
    __table_args__ = {"schema": "delivery"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE")
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.branch.id", ondelete="CASCADE")
    )
    driver_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("delivery.driver.id", ondelete="CASCADE")
    )
    vehicle_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("delivery.vehicle.id", ondelete="CASCADE")
    )
    route_date: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(30), server_default="planned")

    # Van-load manifest snapshotted at `-> loaded` (`[{cylinder_type_id,
    # quantity}]`) + the driver's confirmation timestamp (D-24 §2 / phase 27).
    loaded_lines: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB(), nullable=True)
    load_confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Route plan (feature 82): all empty for a route planned the old way. The
    # lists are small, read with the route and matched in Python, so they are
    # JSONB here and RLS on this table covers them.
    route_number: Mapped[str | None] = mapped_column(String(40), nullable=True)
    start_latitude: Mapped[float | None] = mapped_column(nullable=True)
    start_longitude: Mapped[float | None] = mapped_column(nullable=True)
    start_label: Mapped[str | None] = mapped_column(String(200), nullable=True)
    end_latitude: Mapped[float | None] = mapped_column(nullable=True)
    end_longitude: Mapped[float | None] = mapped_column(nullable=True)
    end_label: Mapped[str | None] = mapped_column(String(200), nullable=True)
    via_points: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB(), nullable=True)
    path: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB(), nullable=True)
    covered_pincodes: Mapped[list[str] | None] = mapped_column(JSONB(), nullable=True)
    corridor_km: Mapped[float | None] = mapped_column(nullable=True)
    cutoff_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    repeat_of: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(), ForeignKey("delivery.route.id", ondelete="SET NULL"), nullable=True
    )
    # The master route this trip is a day's run of (ADR-084); NULL for a one-off.
    master_route_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(), ForeignKey("delivery.master_route.id", ondelete="SET NULL"), nullable=True
    )

    # Audit columns
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    version: Mapped[int] = mapped_column(Integer(), server_default=text("1"))


class RouteStopModel(Base):
    __tablename__ = "route_stop"
    __table_args__ = {"schema": "delivery"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    route_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("delivery.route.id", ondelete="CASCADE")
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("orders.order.id", ondelete="CASCADE")
    )
    sequence_number: Mapped[int] = mapped_column(Integer())
    status: Mapped[str] = mapped_column(String(30), server_default="pending")

    # Proof of Delivery fields
    otp_verified: Mapped[bool] = mapped_column(Boolean(), server_default=text("false"))
    signature_url: Mapped[str | None] = mapped_column(String(), nullable=True)
    photo_url: Mapped[str | None] = mapped_column(String(), nullable=True)
    gps_lat: Mapped[float | None] = mapped_column(nullable=True)
    gps_lon: Mapped[float | None] = mapped_column(nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(String(), nullable=True)

    # Audit columns
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)


class MasterRouteModel(Base):
    """A road an agency drives again and again (ADR-084)."""

    __tablename__ = "master_route"
    __table_args__ = {"schema": "delivery"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE")
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.branch.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(120))
    start_latitude: Mapped[float | None] = mapped_column(nullable=True)
    start_longitude: Mapped[float | None] = mapped_column(nullable=True)
    start_label: Mapped[str | None] = mapped_column(String(200), nullable=True)
    end_latitude: Mapped[float | None] = mapped_column(nullable=True)
    end_longitude: Mapped[float | None] = mapped_column(nullable=True)
    end_label: Mapped[str | None] = mapped_column(String(200), nullable=True)
    via_points: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB(), nullable=True)
    path: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB(), nullable=True)
    covered_pincodes: Mapped[list[str] | None] = mapped_column(JSONB(), nullable=True)
    corridor_km: Mapped[float] = mapped_column()
    #: India time of day the route stops taking orders; NULL = no cutoff.
    cutoff_time: Mapped[time | None] = mapped_column(Time(), nullable=True)
    default_driver_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(), ForeignKey("delivery.driver.id", ondelete="SET NULL"), nullable=True
    )
    default_vehicle_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(), ForeignKey("delivery.vehicle.id", ondelete="SET NULL"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean(), server_default=text("true"))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    version: Mapped[int] = mapped_column(Integer(), server_default=text("1"))


class MasterRouteMemberModel(Base):
    """A delivery address that always rides one master route (ADR-084).

    An address belongs to at most one master route (a unique index)."""

    __tablename__ = "master_route_member"
    __table_args__ = {"schema": "delivery"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE")
    )
    master_route_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("delivery.master_route.id", ondelete="CASCADE")
    )
    customer_address_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("customer.customer_address.id", ondelete="CASCADE")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
