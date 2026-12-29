"""SQLAlchemy ORM models for the accounting schema."""

from __future__ import annotations

import uuid  # noqa: TC003
from datetime import date, datetime  # noqa: TC003
from decimal import Decimal  # noqa: TC003

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from lpg.infrastructure.persistence.database import Base


class InvoiceModel(Base):
    __tablename__ = "invoice"
    __table_args__ = {"schema": "accounting"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE")
    )
    invoice_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(Uuid(), ForeignKey("customer.customer.id"))
    customer_consumer_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    order_id: Mapped[uuid.UUID] = mapped_column(Uuid(), ForeignKey("orders.order.id"), unique=True)
    order_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    status: Mapped[str] = mapped_column(String(30))
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    supplier_state_code: Mapped[str | None] = mapped_column(String(2), nullable=True)
    place_of_supply_state_code: Mapped[str | None] = mapped_column(String(2), nullable=True)
    customer_gstin: Mapped[str | None] = mapped_column(String(15), nullable=True)
    version: Mapped[int] = mapped_column(Integer(), server_default=text("1"))

    # Relationships
    lines: Mapped[list[InvoiceLineModel]] = relationship(
        "InvoiceLineModel",
        back_populates="invoice",
        cascade="all, delete-orphan",
        order_by="InvoiceLineModel.id",
    )
    payments: Mapped[list[PaymentModel]] = relationship(
        "PaymentModel",
        back_populates="invoice",
        cascade="all, delete-orphan",
        order_by="PaymentModel.collected_at",
    )


class InvoiceLineModel(Base):
    __tablename__ = "invoice_line"
    __table_args__ = {"schema": "accounting"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("accounting.invoice.id", ondelete="CASCADE")
    )
    cylinder_type_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.cylinder_type.id")
    )
    quantity: Mapped[int] = mapped_column(Integer())
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    hsn_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    gst_rate_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    line_kind: Mapped[str] = mapped_column(String(30), server_default="supply")
    description: Mapped[str | None] = mapped_column(String(200), nullable=True)

    invoice: Mapped[InvoiceModel] = relationship("InvoiceModel", back_populates="lines")


class PaymentModel(Base):
    """Append-only — see `11ddf55a78ed`'s migration docstring."""

    __tablename__ = "payment"
    __table_args__ = {"schema": "accounting"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE")
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("accounting.invoice.id", ondelete="CASCADE")
    )
    method: Mapped[str] = mapped_column(String(20))
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    collected_by: Mapped[uuid.UUID] = mapped_column(Uuid())
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )

    invoice: Mapped[InvoiceModel] = relationship("InvoiceModel", back_populates="payments")


class CashHandoverModel(Base):
    """Append-only — see `c039189dfbdc`'s migration docstring."""

    __tablename__ = "cash_handover"
    __table_args__ = {"schema": "accounting"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE")
    )
    handover_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    driver_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("delivery.driver.id", ondelete="CASCADE")
    )
    route_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("delivery.route.id", ondelete="CASCADE")
    )
    expected_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    actual_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    declared_by: Mapped[uuid.UUID] = mapped_column(Uuid())
    declared_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    denominations: Mapped[dict[str, int] | None] = mapped_column(JSONB(), nullable=True)
    variance_reason: Mapped[str | None] = mapped_column(Text(), nullable=True)
    upi_expected: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class CashHandoverReviewModel(Base):
    """Append-only office review of a handover (DA-33) — see the
    `e7b3c9d1f4a6` migration docstring.
    """

    __tablename__ = "cash_handover_review"
    __table_args__ = {"schema": "accounting"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE")
    )
    cash_handover_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("accounting.cash_handover.id", ondelete="CASCADE"), unique=True
    )
    outcome: Mapped[str] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(Text(), nullable=True)
    reviewed_by: Mapped[uuid.UUID] = mapped_column(Uuid())
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class CreditNoteModel(Base):
    """Mutated exactly once, by approval — see `bdd1f778c21a`'s migration
    docstring.
    """

    __tablename__ = "credit_note"
    __table_args__ = {"schema": "accounting"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE")
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("accounting.invoice.id", ondelete="CASCADE")
    )
    credit_note_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    reason: Mapped[str] = mapped_column(Text())
    requested_by: Mapped[uuid.UUID] = mapped_column(Uuid())
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class OnlinePaymentModel(Base):
    """A payment-gateway attempt (ADR-053) — see `a9e4c7b2d1f6`'s migration."""

    __tablename__ = "online_payment"
    __table_args__ = {"schema": "accounting"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE")
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("orders.order.id", ondelete="CASCADE")
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(Uuid())
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(), ForeignKey("accounting.invoice.id", ondelete="SET NULL"), nullable=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3))
    provider: Mapped[str] = mapped_column(String(20))
    provider_link_id: Mapped[str] = mapped_column(String(64))
    short_url: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20))
    provider_payment_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    payment_method: Mapped[str | None] = mapped_column(String(30), nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    applied_payment_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    acquirer_reference: Mapped[str | None] = mapped_column(String(64), nullable=True)
    method_detail: Mapped[str | None] = mapped_column(String(80), nullable=True)
    failure_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    failed_attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    last_failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), onupdate=text("now()")
    )
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"))


class OnlinePaymentEventModel(Base):
    """One notice the payment gateway sent (append-only) - see `d5b1f8a3c694`.

    `provider_event_id` is unique per provider: it is how a repeated delivery
    is recognised and skipped. `payload` is the minimised copy (an allowlist
    of fields, never contact details).
    """

    __tablename__ = "online_payment_event"
    __table_args__ = {"schema": "accounting"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE")
    )
    online_payment_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(), ForeignKey("accounting.online_payment.id", ondelete="SET NULL"), nullable=True
    )
    provider: Mapped[str] = mapped_column(String(20))
    provider_event_id: Mapped[str] = mapped_column(String(100))
    event_type: Mapped[str] = mapped_column(String(60))
    outcome: Mapped[str] = mapped_column(String(20))
    payload: Mapped[dict[str, object]] = mapped_column(JSONB)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PaymentGatewayCredentialModel(Base):
    """An agency's own Razorpay credentials (ADR-067) — see `e3a7c1d9b5f2`.

    The `*_encrypted` columns hold Fernet ciphertext; the audit hook redacts
    them (`audit.py`), so the audit log records that a secret changed, never
    its value or even its ciphertext.
    """

    __tablename__ = "payment_gateway_credential"
    __table_args__ = {"schema": "accounting"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE"), unique=True
    )
    provider: Mapped[str] = mapped_column(String(), server_default=text("'razorpay'"))
    key_id: Mapped[str] = mapped_column(String())
    key_secret_encrypted: Mapped[str] = mapped_column(String())
    webhook_secret_encrypted: Mapped[str | None] = mapped_column(String(), nullable=True)
    webhook_token: Mapped[str] = mapped_column(String(), unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    version: Mapped[int] = mapped_column(Integer(), server_default=text("1"))


class ExpenseCategoryModel(Base):
    """Maps `accounting.expense_category` (migration `f6c9e2b7a413`)."""

    __tablename__ = "expense_category"
    __table_args__ = {"schema": "accounting"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(100))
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


class ExpenseModel(Base):
    """Maps `accounting.expense` (migration `f6c9e2b7a413`): money the agency spent."""

    __tablename__ = "expense"
    __table_args__ = {"schema": "accounting"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE")
    )
    expense_date: Mapped[date] = mapped_column(Date())
    category_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("accounting.expense_category.id")
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    mode: Mapped[str] = mapped_column(String(20))
    paid_to: Mapped[str | None] = mapped_column(String(200), nullable=True)
    reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(), ForeignKey("delivery.vehicle.id"), nullable=True
    )
    route_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(), ForeignKey("delivery.route.id"), nullable=True
    )
    bill_ref: Mapped[str | None] = mapped_column(String(500), nullable=True)
    recorded_by: Mapped[uuid.UUID] = mapped_column(Uuid())
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    voided_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    void_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)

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
