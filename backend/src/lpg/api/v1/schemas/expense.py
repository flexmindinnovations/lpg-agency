"""Request and response bodies for `/expenses` and `/expense-categories`
(feature 87).

Requests only bound sizes; the `Expense` aggregate owns the real rules (amount,
date, text lengths) so an API call and any other caller are held to the same
ones. Money is `Decimal`, serialised as a string.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from lpg.application.accounting.expense import ExpenseInput, ExpenseSummary, ExpenseView
from lpg.application.accounting.ports import LedgerEntry, LedgerSource
from lpg.domain.accounting.expense_category import ExpenseCategory

PaymentModeCode = Literal["cash", "bank_transfer", "upi", "cheque"]


class ExpenseRequest(BaseModel):
    """An expense. Used to record one and to change one."""

    model_config = ConfigDict(extra="forbid")

    expense_date: date
    category_id: uuid.UUID
    amount: Decimal = Field(description="Rupees, at most two decimal places.")
    mode: PaymentModeCode
    paid_to: str | None = Field(default=None, max_length=300)
    reference: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=1100)
    vehicle_id: uuid.UUID | None = None
    route_id: uuid.UUID | None = Field(default=None, description="The trip it belongs to.")
    bill_ref: str | None = Field(
        default=None,
        max_length=600,
        description="The bill photo, as `POST /expenses/bills` returned it; null for none.",
    )

    def to_input(self) -> ExpenseInput:
        return ExpenseInput(**self.model_dump())


class ExpenseBillResponse(BaseModel):
    """A bill photo that is stored and waiting to be attached to an expense."""

    bill_ref: str


class VoidExpenseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(max_length=600)


class ExpenseResponse(BaseModel):
    id: uuid.UUID
    expense_date: date
    category_id: uuid.UUID
    category_name: str
    amount: Decimal
    mode: PaymentModeCode
    paid_to: str | None
    reference: str | None
    notes: str | None
    vehicle_id: uuid.UUID | None
    vehicle_registration: str | None
    route_id: uuid.UUID | None
    route_date: date | None
    bill_ref: str | None
    bill_url: str | None = Field(
        description="A short-lived link to the bill photo, or null when there is none."
    )
    recorded_by: uuid.UUID
    is_voided: bool
    voided_at: datetime | None
    voided_by: uuid.UUID | None
    void_reason: str | None

    @classmethod
    def from_view(cls, view: ExpenseView, *, bill_url: str | None = None) -> ExpenseResponse:
        expense = view.expense
        details = expense.details
        return cls(
            id=expense.id,
            expense_date=details.expense_date,
            category_id=details.category_id,
            category_name=view.category_name,
            amount=details.amount,
            mode=details.mode.value,
            paid_to=details.paid_to,
            reference=details.reference,
            notes=details.notes,
            vehicle_id=details.vehicle_id,
            vehicle_registration=view.vehicle_registration,
            route_id=details.route_id,
            route_date=view.route_date,
            bill_ref=details.bill_ref,
            bill_url=bill_url,
            recorded_by=expense.recorded_by,
            is_voided=expense.is_voided,
            voided_at=expense.voided_at,
            voided_by=expense.voided_by,
            void_reason=expense.void_reason,
        )


class LedgerEntryResponse(BaseModel):
    """A row of the expenses list: an expense, or a payment to a vendor."""

    source: LedgerSource
    id: uuid.UUID
    entry_date: date
    amount: Decimal
    mode: PaymentModeCode
    category_id: uuid.UUID | None
    category_name: str | None
    paid_to: str | None
    reference: str | None
    notes: str | None
    vehicle_id: uuid.UUID | None
    vehicle_registration: str | None
    route_id: uuid.UUID | None
    vendor_bill_id: uuid.UUID | None
    bill_number: str | None
    is_voided: bool
    void_reason: str | None

    @classmethod
    def from_entry(cls, entry: LedgerEntry) -> LedgerEntryResponse:
        return cls(
            source=entry.source,
            id=entry.id,
            entry_date=entry.entry_date,
            amount=entry.amount,
            mode=entry.mode,
            category_id=entry.category_id,
            category_name=entry.category_name,
            paid_to=entry.paid_to,
            reference=entry.reference,
            notes=entry.notes,
            vehicle_id=entry.vehicle_id,
            vehicle_registration=entry.vehicle_registration,
            route_id=entry.route_id,
            vendor_bill_id=entry.vendor_bill_id,
            bill_number=entry.bill_number,
            is_voided=entry.is_voided,
            void_reason=entry.void_reason,
        )


class LedgerPageResponse(BaseModel):
    items: list[LedgerEntryResponse]
    total: int
    skip: int
    limit: int


class CategoryTotalResponse(BaseModel):
    category_id: uuid.UUID
    name: str
    total: Decimal
    count: int


class VehicleTotalResponse(BaseModel):
    vehicle_id: uuid.UUID
    registration_number: str
    total: Decimal
    count: int


class ExpenseSummaryResponse(BaseModel):
    date_from: date
    date_to: date
    total: Decimal = Field(description="Expenses plus payments to vendors in the period.")
    expenses_total: Decimal
    vendor_purchases_total: Decimal
    vendor_payment_count: int
    vendor_purchases_included: bool = Field(
        description="False when Purchases is off, so the figure is not part of the total."
    )
    by_category: list[CategoryTotalResponse]
    by_vehicle: list[VehicleTotalResponse]

    @classmethod
    def from_summary(cls, summary: ExpenseSummary) -> ExpenseSummaryResponse:
        return cls(
            date_from=summary.date_from,
            date_to=summary.date_to,
            total=summary.total,
            expenses_total=summary.expenses_total,
            vendor_purchases_total=summary.vendor_purchases_total,
            vendor_payment_count=summary.vendor_payment_count,
            vendor_purchases_included=summary.vendor_purchases_included,
            by_category=[
                CategoryTotalResponse(
                    category_id=c.category_id, name=c.name, total=c.total, count=c.count
                )
                for c in summary.by_category
            ],
            by_vehicle=[
                VehicleTotalResponse(
                    vehicle_id=v.vehicle_id,
                    registration_number=v.registration_number,
                    total=v.total,
                    count=v.count,
                )
                for v in summary.by_vehicle
            ],
        )


class ExpenseCategoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=200)


class UpdateExpenseCategoryRequest(ExpenseCategoryRequest):
    is_active: bool = True


class ExpenseCategoryResponse(BaseModel):
    id: uuid.UUID
    name: str
    is_active: bool

    @classmethod
    def from_category(cls, category: ExpenseCategory) -> ExpenseCategoryResponse:
        return cls(id=category.id, name=category.name, is_active=category.is_active)
