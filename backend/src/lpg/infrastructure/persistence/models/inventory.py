"""SQLAlchemy ORM models for the inventory schema.

Maps the `inventory.*` tables to Python objects.

IMPORTANT — runtime type imports:
SQLAlchemy's declarative mapper resolves `Mapped[...]` annotations via
`typing.get_type_hints()` at mapper-configuration time, which needs `uuid`
and `datetime` to be present in this module's runtime namespace. Hiding them
behind `if TYPE_CHECKING:` breaks the mapping (see `models/delivery.py`'s
identical note — this exact mistake has recurred twice in this codebase).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime  # noqa: TC003
from decimal import Decimal  # noqa: TC003

from sqlalchemy import (
    Boolean,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from lpg.infrastructure.persistence.database import Base
from lpg.infrastructure.persistence.models.tenant import (  # noqa: F401
    CylinderTypeModel,
    TenantModel,
    WarehouseModel,
)


class InventoryLocationModel(Base):
    __tablename__ = "inventory_location"
    __table_args__ = {"schema": "inventory"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE")
    )
    location_type: Mapped[str] = mapped_column(String(20))
    location_ref_id: Mapped[uuid.UUID] = mapped_column(Uuid())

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


class InventoryTransactionModel(Base):
    """Append-only ledger — no standard audit columns, matching `audit.audit_log`.

    UPDATE/DELETE are revoked from the app role at the database level; never
    call `.update()`/`.delete()` against this table from repository code.
    """

    __tablename__ = "inventory_transaction"
    __table_args__ = {"schema": "inventory"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE")
    )
    inventory_location_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("inventory.inventory_location.id")
    )
    cylinder_type_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.cylinder_type.id")
    )
    transaction_type: Mapped[str] = mapped_column(String(20))
    from_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    to_status: Mapped[str] = mapped_column(String(20))
    quantity: Mapped[int] = mapped_column(Integer())
    reference_order_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text(), nullable=True)
    performed_by: Mapped[uuid.UUID] = mapped_column(Uuid())
    performed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class InventoryBalanceModel(Base):
    """Materialized `(location, cylinder_type, status) -> quantity` projection.

    Written only in the same flush as the `InventoryTransactionModel` row
    that justifies the change — see
    `SqlAlchemyInventoryLocationRepository.save()`.
    """

    __tablename__ = "inventory_balance"
    __table_args__ = {"schema": "inventory"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE")
    )
    inventory_location_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("inventory.inventory_location.id")
    )
    cylinder_type_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.cylinder_type.id")
    )
    status: Mapped[str] = mapped_column(String(20))
    quantity: Mapped[int] = mapped_column(Integer(), server_default=text("0"))
    last_transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(), ForeignKey("inventory.inventory_transaction.id"), nullable=True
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


class GoodsReceiptNoteModel(Base):
    __tablename__ = "goods_receipt_note"
    __table_args__ = {"schema": "inventory"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE")
    )
    grn_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(Uuid(), ForeignKey("tenant.warehouse.id"))
    cylinder_type_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.cylinder_type.id")
    )
    quantity_received: Mapped[int] = mapped_column(Integer())
    source_omc: Mapped[str | None] = mapped_column(String(20), nullable=True)
    vendor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(), ForeignKey("inventory.vendor.id"), nullable=True
    )
    vendor_bill_line_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(), ForeignKey("inventory.vendor_bill_line.id"), nullable=True
    )
    challan_number: Mapped[str | None] = mapped_column(String(50), nullable=True)
    invoice_number: Mapped[str | None] = mapped_column(String(50), nullable=True)
    truck_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    received_by: Mapped[uuid.UUID] = mapped_column(Uuid())
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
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


class ReconciliationRecordModel(Base):
    __tablename__ = "reconciliation_record"
    __table_args__ = {"schema": "inventory"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE")
    )
    inventory_location_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("inventory.inventory_location.id")
    )
    cylinder_type_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.cylinder_type.id")
    )
    status: Mapped[str] = mapped_column(String(20))
    expected_quantity: Mapped[int] = mapped_column(Integer())
    actual_quantity: Mapped[int] = mapped_column(Integer())
    # DB-generated (`GENERATED ALWAYS AS ... STORED`) — Computed() tells
    # SQLAlchemy to exclude it from INSERT/UPDATE, matching the migration.
    variance: Mapped[int] = mapped_column(
        Integer(), Computed("actual_quantity - expected_quantity")
    )
    recorded_by: Mapped[uuid.UUID] = mapped_column(Uuid())
    approved_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejected_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text(), nullable=True)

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


class OmcReturnNoteModel(Base):
    """Maps `inventory.omc_return_note` — empties (or segregated defective
    cylinders) dispatched back to the OMC's bottling plant."""

    __tablename__ = "omc_return_note"
    __table_args__ = {"schema": "inventory"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE")
    )
    return_number: Mapped[str] = mapped_column(String(20))
    warehouse_id: Mapped[uuid.UUID] = mapped_column(Uuid(), ForeignKey("tenant.warehouse.id"))
    cylinder_type_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.cylinder_type.id")
    )
    status: Mapped[str] = mapped_column(String(20))
    quantity: Mapped[int] = mapped_column(Integer())
    destination_omc: Mapped[str] = mapped_column(String(20))
    challan_number: Mapped[str | None] = mapped_column(String(50), nullable=True)
    truck_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    dispatched_by: Mapped[uuid.UUID] = mapped_column(Uuid())
    dispatched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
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


class ReorderPolicyModel(Base):
    """Maps `inventory.reorder_policy` (migration `c4a8d6f2e9b3`). Mutable —
    an admin edits a threshold in place, not historized.
    """

    __tablename__ = "reorder_policy"
    __table_args__ = {"schema": "inventory"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid())
    inventory_location_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("inventory.inventory_location.id")
    )
    cylinder_type_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.cylinder_type.id")
    )
    reorder_point: Mapped[int] = mapped_column(Integer())
    safety_stock: Mapped[int] = mapped_column(Integer(), server_default=text("0"))
    last_reorder_notified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)


class VendorModel(Base):
    """Maps `inventory.vendor` (migration `b7c1e4a9d352`): a cylinder supplier."""

    __tablename__ = "vendor"
    __table_args__ = {"schema": "inventory"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(200))
    omc: Mapped[str] = mapped_column(String(20))
    plant_code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    contact_person: Mapped[str | None] = mapped_column(String(200), nullable=True)
    phone: Mapped[str] = mapped_column(String(20))
    email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    address_line: Mapped[str | None] = mapped_column(String(500), nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    state_code: Mapped[str | None] = mapped_column(String(2), nullable=True)
    pincode: Mapped[str | None] = mapped_column(String(6), nullable=True)
    gstin: Mapped[str | None] = mapped_column(String(15), nullable=True)
    pan: Mapped[str | None] = mapped_column(String(10), nullable=True)
    payment_terms: Mapped[str | None] = mapped_column(String(200), nullable=True)
    bank_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    bank_account_number: Mapped[str | None] = mapped_column(String(18), nullable=True)
    bank_ifsc: Mapped[str | None] = mapped_column(String(11), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean(), server_default=text("true"))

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


class VendorBillModel(Base):
    """Maps `inventory.vendor_bill` (migration `d2f6b9a3e714`): a supplier's bill.

    The totals are stored so lists sort and filter without recomputing; the
    repository writes them from the aggregate on every save.
    """

    __tablename__ = "vendor_bill"
    __table_args__ = {"schema": "inventory"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE")
    )
    vendor_id: Mapped[uuid.UUID] = mapped_column(Uuid(), ForeignKey("inventory.vendor.id"))
    bill_number: Mapped[str] = mapped_column(String(50))
    bill_date: Mapped[date] = mapped_column(Date())
    due_date: Mapped[date | None] = mapped_column(Date(), nullable=True)
    terms: Mapped[str | None] = mapped_column(String(200), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    inter_state: Mapped[bool] = mapped_column(Boolean())
    round_off: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    sub_total: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    cgst: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    sgst: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    igst: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    paid_total: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancel_reason: Mapped[str | None] = mapped_column(String(1000), nullable=True)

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


class VendorBillLineModel(Base):
    """Maps `inventory.vendor_bill_line`."""

    __tablename__ = "vendor_bill_line"
    __table_args__ = {"schema": "inventory"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE")
    )
    bill_id: Mapped[uuid.UUID] = mapped_column(Uuid(), ForeignKey("inventory.vendor_bill.id"))
    line_no: Mapped[int] = mapped_column(SmallInteger())
    cylinder_type_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.cylinder_type.id")
    )
    description: Mapped[str] = mapped_column(String(200))
    hsn_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    quantity: Mapped[int] = mapped_column(Integer())
    rate: Mapped[Decimal] = mapped_column(Numeric(12, 4))
    gst_rate_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    tax: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class VendorBillPaymentModel(Base):
    """Maps `inventory.vendor_bill_payment`: append-only; voided, never deleted."""

    __tablename__ = "vendor_bill_payment"
    __table_args__ = {"schema": "inventory"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE")
    )
    bill_id: Mapped[uuid.UUID] = mapped_column(Uuid(), ForeignKey("inventory.vendor_bill.id"))
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    paid_on: Mapped[date] = mapped_column(Date())
    mode: Mapped[str] = mapped_column(String(20))
    reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    recorded_by: Mapped[uuid.UUID] = mapped_column(Uuid())
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    voided_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    void_reason: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
