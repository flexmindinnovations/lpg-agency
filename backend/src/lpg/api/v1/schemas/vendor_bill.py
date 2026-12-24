"""Request and response bodies for `/vendor-bills` (feature 85).

Requests only bound sizes; the `VendorBill` aggregate owns the real rules
(quantities, rates, GST, round-off, payments) so an API call and any other
caller are held to the same ones. Money is `Decimal`, serialised as a string.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from lpg.application.inventory.vendor_bill import (
    BillInput,
    BillLineInput,
    VendorBillDetail,
)
from lpg.domain.inventory.vendor_bill import BillPayment, PaymentMode

PaymentModeCode = Literal["cash", "bank_transfer", "upi", "cheque"]
PaymentStatusCode = Literal["unpaid", "part_paid", "paid"]
ReceiptStatusCode = Literal["none", "partial", "complete"]
_ZERO = Decimal("0.00")


def receipt_status(billed: int, received: int) -> ReceiptStatusCode:
    if received <= 0:
        return "none"
    return "complete" if received >= billed else "partial"


def payment_status(total: Decimal, paid: Decimal) -> PaymentStatusCode:
    if paid <= 0:
        return "unpaid"
    return "paid" if paid >= total else "part_paid"


class BillLineRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cylinder_type_id: uuid.UUID
    quantity: int
    rate: Decimal = Field(description="Rupees per cylinder, up to four decimal places.")
    gst_rate_percent: Decimal | None = Field(
        default=None, description="Left out, it is the cylinder type's GST rate."
    )
    description: str | None = Field(
        default=None, max_length=300, description="Left out, it is the cylinder type's name."
    )
    hsn_code: str | None = Field(default=None, max_length=20)


class VendorBillRequest(BaseModel):
    """A whole bill. Used to record one and to rewrite one that has no receipts
    and no live payments."""

    model_config = ConfigDict(extra="forbid")

    vendor_id: uuid.UUID
    bill_number: str = Field(max_length=100)
    bill_date: date
    due_date: date | None = None
    terms: str | None = Field(default=None, max_length=300)
    notes: str | None = Field(default=None, max_length=1100)
    round_off: Decimal = _ZERO
    lines: list[BillLineRequest] = Field(max_length=60)

    def to_input(self) -> BillInput:
        return BillInput(
            vendor_id=self.vendor_id,
            bill_number=self.bill_number,
            bill_date=self.bill_date,
            due_date=self.due_date,
            terms=self.terms,
            notes=self.notes,
            round_off=self.round_off,
            lines=[BillLineInput(**line.model_dump()) for line in self.lines],
        )


class VendorBillTermsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    due_date: date | None = None
    terms: str | None = Field(default=None, max_length=300)
    notes: str | None = Field(default=None, max_length=1100)


class CancelVendorBillRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=1100)


class BillPaymentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: Decimal
    paid_on: date
    mode: PaymentModeCode
    reference: str | None = Field(default=None, max_length=150)
    notes: str | None = Field(default=None, max_length=1100)

    def mode_value(self) -> PaymentMode:
        return PaymentMode(self.mode)


class VoidBillPaymentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(max_length=1100)


class LinkReceiptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vendor_bill_line_id: uuid.UUID


class BillLineResponse(BaseModel):
    id: uuid.UUID
    line_no: int
    cylinder_type_id: uuid.UUID
    description: str
    hsn_code: str | None
    quantity: int
    rate: Decimal
    gst_rate_percent: Decimal
    amount: Decimal
    tax: Decimal
    received_quantity: int
    due_quantity: int


class BillPaymentResponse(BaseModel):
    id: uuid.UUID
    amount: Decimal
    paid_on: date
    mode: PaymentModeCode
    reference: str | None
    notes: str | None
    recorded_by: uuid.UUID
    is_voided: bool
    voided_at: datetime | None
    void_reason: str | None

    @classmethod
    def from_payment(cls, payment: BillPayment) -> BillPaymentResponse:
        return cls(
            id=payment.id,
            amount=payment.amount,
            paid_on=payment.paid_on,
            mode=payment.mode.value,
            reference=payment.reference,
            notes=payment.notes,
            recorded_by=payment.recorded_by,
            is_voided=payment.is_voided,
            voided_at=payment.voided_at,
            void_reason=payment.void_reason,
        )


class VendorBillResponse(BaseModel):
    id: uuid.UUID
    vendor_id: uuid.UUID
    vendor_name: str
    bill_number: str
    bill_date: date
    due_date: date | None
    terms: str | None
    notes: str | None
    inter_state: bool
    sub_total: Decimal
    cgst: Decimal
    sgst: Decimal
    igst: Decimal
    tax_total: Decimal
    round_off: Decimal
    total: Decimal
    paid_total: Decimal
    balance_due: Decimal
    payment_status: PaymentStatusCode
    receipt_status: ReceiptStatusCode
    is_cancelled: bool
    cancelled_at: datetime | None
    cancel_reason: str | None
    lines: list[BillLineResponse]
    payments: list[BillPaymentResponse]

    @classmethod
    def from_detail(cls, detail: VendorBillDetail) -> VendorBillResponse:
        bill, received = detail.bill, detail.received_by_line
        split = bill.tax_split
        lines = [
            BillLineResponse(
                id=line.id,
                line_no=number,
                cylinder_type_id=line.cylinder_type_id,
                description=line.description,
                hsn_code=line.hsn_code,
                quantity=line.quantity,
                rate=line.rate,
                gst_rate_percent=line.gst_rate_percent,
                amount=line.amount,
                tax=line.tax,
                received_quantity=received.get(line.id, 0),
                due_quantity=max(line.quantity - received.get(line.id, 0), 0),
            )
            for number, line in enumerate(bill.lines, start=1)
        ]
        billed = sum(line.quantity for line in bill.lines)
        return cls(
            id=bill.id,
            vendor_id=bill.header.vendor_id,
            vendor_name=detail.vendor_name,
            bill_number=bill.header.bill_number,
            bill_date=bill.header.bill_date,
            due_date=bill.header.due_date,
            terms=bill.header.terms,
            notes=bill.header.notes,
            inter_state=bill.inter_state,
            sub_total=bill.sub_total,
            cgst=split.cgst,
            sgst=split.sgst,
            igst=split.igst,
            tax_total=bill.tax_total,
            round_off=bill.round_off,
            total=bill.total,
            paid_total=bill.paid_total,
            balance_due=bill.balance_due,
            payment_status=bill.payment_status.value,
            receipt_status=receipt_status(billed, sum(received.values())),
            is_cancelled=bill.is_cancelled,
            cancelled_at=bill.cancelled_at,
            cancel_reason=bill.cancel_reason,
            lines=lines,
            payments=[BillPaymentResponse.from_payment(p) for p in bill.payments],
        )


class VendorBillListItem(BaseModel):
    id: uuid.UUID
    vendor_id: uuid.UUID
    vendor_name: str
    bill_number: str
    bill_date: date
    due_date: date | None
    total: Decimal
    paid_total: Decimal
    balance_due: Decimal
    payment_status: PaymentStatusCode
    receipt_status: ReceiptStatusCode
    billed_quantity: int
    received_quantity: int
    is_cancelled: bool


class VendorBillPageResponse(BaseModel):
    items: list[VendorBillListItem]
    total: int
    skip: int
    limit: int


class InputGstMonthResponse(BaseModel):
    month: date = Field(description="The first day of the month.")
    taxable_value: Decimal
    cgst: Decimal
    sgst: Decimal
    igst: Decimal
    tax_total: Decimal


class InputGstSummaryResponse(BaseModel):
    items: list[InputGstMonthResponse]
    taxable_value: Decimal
    tax_total: Decimal
