"""Vendor bill aggregate root: what a cylinder supplier billed the agency.

Feature 85. The agency records the vendor's tax bill first, then receives
stock against its lines, and records what it has paid. This aggregate holds
the bill, its lines and its payments, and owns every money rule so the same
figures come out whether a bill arrives from the API, an import or a test.

Money is `Decimal`. A line is `quantity x rate` rounded to paise; the bill's
tax is the sum of each line's tax, split into CGST and SGST for a vendor in
the agency's state and into IGST otherwise. What has been *received* lives on
goods receipts, not here, so the methods that depend on it take a
`has_receipts` flag from the application layer.
"""

from __future__ import annotations

import uuid  # noqa: TC003
from dataclasses import dataclass, replace
from datetime import date, datetime  # noqa: TC003
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING

from lpg.domain.common.base import AggregateRoot, DomainEvent, InvariantViolation
from lpg.domain.common.gst import (
    GstSplit,
    compute_line_tax,
    normalize_hsn_code,
    to_cents,
    validate_gst_rate,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

BILL_NUMBER_MAX_LENGTH = 50
MAX_LINES = 50
MAX_QUANTITY = 100_000
MAX_RATE = Decimal("1000000")
RATE_DECIMAL_PLACES = 4
#: How far a bill's total may differ from the sum of its lines (printed bills
#: round to the rupee).
MAX_ROUND_OFF = Decimal("1.00")

_TEXT_LIMITS = {"terms": 200, "notes": 1000, "description": 200, "reference": 100}
_ZERO = Decimal("0.00")


class PaymentMode(StrEnum):
    CASH = "cash"
    BANK_TRANSFER = "bank_transfer"
    UPI = "upi"
    CHEQUE = "cheque"


class PaymentStatus(StrEnum):
    UNPAID = "unpaid"
    PART_PAID = "part_paid"
    PAID = "paid"


# ---------------------------------------------------------------------------
# Domain events
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class VendorBillRecorded(DomainEvent):
    bill_id: uuid.UUID
    tenant_id: uuid.UUID
    vendor_id: uuid.UUID
    bill_number: str
    total: Decimal


@dataclass(frozen=True, slots=True)
class VendorBillPaymentRecorded(DomainEvent):
    bill_id: uuid.UUID
    tenant_id: uuid.UUID
    payment_id: uuid.UUID
    amount: Decimal


@dataclass(frozen=True, slots=True)
class VendorBillPaymentVoided(DomainEvent):
    bill_id: uuid.UUID
    tenant_id: uuid.UUID
    payment_id: uuid.UUID
    amount: Decimal


@dataclass(frozen=True, slots=True)
class VendorBillCancelled(DomainEvent):
    bill_id: uuid.UUID
    tenant_id: uuid.UUID
    bill_number: str


# ---------------------------------------------------------------------------
# Value objects
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BillLine:
    """One line of a bill: a cylinder type, how many, and at what rate."""

    id: uuid.UUID
    cylinder_type_id: uuid.UUID
    description: str
    quantity: int
    rate: Decimal
    gst_rate_percent: Decimal
    hsn_code: str | None = None

    @property
    def amount(self) -> Decimal:
        return to_cents(self.rate * self.quantity)

    @property
    def tax(self) -> Decimal:
        return compute_line_tax(self.amount, self.gst_rate_percent)


@dataclass(frozen=True, slots=True)
class BillHeader:
    vendor_id: uuid.UUID
    bill_number: str
    bill_date: date
    due_date: date | None = None
    terms: str | None = None
    notes: str | None = None


@dataclass(frozen=True, slots=True)
class BillPayment:
    """One payment made against a bill. Never deleted: a wrong one is voided."""

    id: uuid.UUID
    amount: Decimal
    paid_on: date
    mode: PaymentMode
    recorded_by: uuid.UUID
    reference: str | None = None
    notes: str | None = None
    voided_at: datetime | None = None
    voided_by: uuid.UUID | None = None
    void_reason: str | None = None

    @property
    def is_voided(self) -> bool:
        return self.voided_at is not None


# ---------------------------------------------------------------------------
# Normalisation
# ---------------------------------------------------------------------------


def _text(value: str | None, field: str) -> str | None:
    if value is None or not value.strip():
        return None
    clean = value.strip()
    limit = _TEXT_LIMITS[field]
    if len(clean) > limit:
        msg = f"{field.replace('_', ' ').capitalize()} must be at most {limit} characters."
        raise InvariantViolation(msg, field=field)
    return clean


def _money(value: Decimal, field: str) -> Decimal:
    if not value.is_finite() or value != to_cents(value):
        msg = "Amounts are in rupees and paise: at most two decimal places."
        raise InvariantViolation(msg, field=field)
    return value


def normalise_line(line: BillLine) -> BillLine:
    description = _text(line.description, "description")
    if description is None:
        msg = "Each line needs a description, for example the cylinder name on the bill."
        raise InvariantViolation(msg, field="description")
    if not 1 <= line.quantity <= MAX_QUANTITY:
        msg = f"Quantity must be between 1 and {MAX_QUANTITY:,}."
        raise InvariantViolation(msg, field="quantity")
    rate = line.rate
    exponent = rate.as_tuple().exponent
    if (
        not rate.is_finite()
        or rate <= 0
        or rate > MAX_RATE
        or (isinstance(exponent, int) and exponent < -RATE_DECIMAL_PLACES)
    ):
        msg = (
            f"Rate must be more than 0, at most {MAX_RATE:,}, "
            f"with at most {RATE_DECIMAL_PLACES} decimal places."
        )
        raise InvariantViolation(msg, field="rate")
    gst_rate = validate_gst_rate(line.gst_rate_percent)
    hsn = normalize_hsn_code(line.hsn_code) if line.hsn_code and line.hsn_code.strip() else None
    return replace(line, description=description, gst_rate_percent=gst_rate, hsn_code=hsn)


def normalise_header(header: BillHeader, *, today: date | None = None) -> BillHeader:
    number = (header.bill_number or "").strip()
    if not number:
        msg = "Bill number is required."
        raise InvariantViolation(msg, field="bill_number")
    if len(number) > BILL_NUMBER_MAX_LENGTH:
        msg = f"Bill number must be at most {BILL_NUMBER_MAX_LENGTH} characters."
        raise InvariantViolation(msg, field="bill_number")
    if today is not None and header.bill_date > today:
        msg = "The bill date cannot be in the future."
        raise InvariantViolation(msg, field="bill_date")
    if header.due_date is not None and header.due_date < header.bill_date:
        msg = "The due date cannot be before the bill date."
        raise InvariantViolation(msg, field="due_date")
    return replace(
        header,
        bill_number=number,
        terms=_text(header.terms, "terms"),
        notes=_text(header.notes, "notes"),
    )


def _normalise_lines(lines: Sequence[BillLine]) -> tuple[BillLine, ...]:
    if not lines:
        msg = "A bill needs at least one line."
        raise InvariantViolation(msg, field="lines")
    if len(lines) > MAX_LINES:
        msg = f"A bill can have at most {MAX_LINES} lines."
        raise InvariantViolation(msg, field="lines")
    return tuple(normalise_line(line) for line in lines)


def _round_off(value: Decimal) -> Decimal:
    value = _money(value, "round_off")
    if abs(value) > MAX_ROUND_OFF:
        msg = f"Round-off can be at most {MAX_ROUND_OFF} either way."
        raise InvariantViolation(msg, field="round_off")
    return value


# ---------------------------------------------------------------------------
# Aggregate root
# ---------------------------------------------------------------------------


class VendorBill(AggregateRoot):
    """A vendor's bill with its lines and payments.

    Invariants: at least one valid line; a bill number and a bill date not in
    the future; the total is the lines plus tax plus a round-off of at most
    Re 1; payments never exceed the total; a bill with receipts or live
    payments keeps its vendor, lines and money; a cancelled bill takes no
    changes. Uniqueness of the bill number per vendor is application-layer.
    """

    __slots__ = (
        "_cancel_reason",
        "_cancelled_at",
        "_header",
        "_inter_state",
        "_lines",
        "_payments",
        "_round_off",
        "_tenant_id",
    )

    def __init__(
        self,
        *,
        bill_id: uuid.UUID,
        tenant_id: uuid.UUID,
        header: BillHeader,
        lines: Sequence[BillLine],
        inter_state: bool,
        round_off: Decimal = _ZERO,
        payments: Sequence[BillPayment] = (),
        cancelled_at: datetime | None = None,
        cancel_reason: str | None = None,
        today: date | None = None,
        version: int = 1,
        is_new: bool = True,
    ) -> None:
        super().__init__(bill_id, version=version)
        self._tenant_id = tenant_id
        self._header = normalise_header(header, today=today if is_new else None)
        self._lines = _normalise_lines(lines)
        self._inter_state = inter_state
        self._round_off = _round_off(round_off)
        self._payments = tuple(payments)
        self._cancelled_at = cancelled_at
        self._cancel_reason = cancel_reason
        if is_new:
            self.record_event(
                VendorBillRecorded(
                    bill_id=bill_id,
                    tenant_id=tenant_id,
                    vendor_id=self._header.vendor_id,
                    bill_number=self._header.bill_number,
                    total=self.total,
                )
            )

    # -- read side -----------------------------------------------------------

    @property
    def tenant_id(self) -> uuid.UUID:
        return self._tenant_id

    @property
    def header(self) -> BillHeader:
        return self._header

    @property
    def lines(self) -> tuple[BillLine, ...]:
        return self._lines

    @property
    def payments(self) -> tuple[BillPayment, ...]:
        return self._payments

    @property
    def inter_state(self) -> bool:
        return self._inter_state

    @property
    def round_off(self) -> Decimal:
        return self._round_off

    @property
    def is_cancelled(self) -> bool:
        return self._cancelled_at is not None

    @property
    def cancelled_at(self) -> datetime | None:
        return self._cancelled_at

    @property
    def cancel_reason(self) -> str | None:
        return self._cancel_reason

    @property
    def sub_total(self) -> Decimal:
        return sum((line.amount for line in self._lines), _ZERO)

    @property
    def tax_total(self) -> Decimal:
        return sum((line.tax for line in self._lines), _ZERO)

    @property
    def tax_split(self) -> GstSplit:
        return GstSplit.of(self.tax_total, inter_state=self._inter_state)

    @property
    def total(self) -> Decimal:
        return self.sub_total + self.tax_total + self._round_off

    @property
    def paid_total(self) -> Decimal:
        return sum((p.amount for p in self._payments if not p.is_voided), _ZERO)

    @property
    def balance_due(self) -> Decimal:
        return self.total - self.paid_total

    @property
    def payment_status(self) -> PaymentStatus:
        if self.paid_total <= 0:
            return PaymentStatus.UNPAID
        return PaymentStatus.PAID if self.balance_due <= 0 else PaymentStatus.PART_PAID

    @property
    def has_live_payments(self) -> bool:
        return any(not p.is_voided for p in self._payments)

    # -- changes -------------------------------------------------------------

    def _require_open(self) -> None:
        if self.is_cancelled:
            msg = "This bill is cancelled and cannot be changed."
            raise InvariantViolation(msg)

    def _require_unlocked(self, *, has_receipts: bool, action: str) -> None:
        self._require_open()
        if has_receipts:
            msg = f"This bill already has stock received against it, so it cannot be {action}."
            raise InvariantViolation(msg)
        if self.has_live_payments:
            msg = f"This bill already has payments, so it cannot be {action}. Void them first."
            raise InvariantViolation(msg)

    def update_terms(self, *, due_date: date | None, terms: str | None, notes: str | None) -> None:
        """Always allowed on an open bill: they do not change any figure."""
        self._require_open()
        self._header = normalise_header(
            replace(self._header, due_date=due_date, terms=terms, notes=notes)
        )

    def replace_contents(
        self,
        *,
        header: BillHeader,
        lines: Sequence[BillLine],
        inter_state: bool,
        round_off: Decimal,
        has_receipts: bool,
        today: date,
    ) -> None:
        """Rewrite the vendor, number, dates, lines and round-off."""
        self._require_unlocked(has_receipts=has_receipts, action="changed")
        new_header = normalise_header(header, today=today)
        new_lines = _normalise_lines(lines)
        new_round_off = _round_off(round_off)
        self._header, self._lines = new_header, new_lines
        self._inter_state, self._round_off = inter_state, new_round_off

    def cancel(self, *, reason: str | None, now: datetime, has_receipts: bool) -> None:
        self._require_unlocked(has_receipts=has_receipts, action="cancelled")
        self._cancelled_at = now
        self._cancel_reason = _text(reason, "notes")
        self.record_event(
            VendorBillCancelled(
                bill_id=self.id,
                tenant_id=self._tenant_id,
                bill_number=self._header.bill_number,
            )
        )

    def record_payment(
        self,
        *,
        payment_id: uuid.UUID,
        amount: Decimal,
        paid_on: date,
        mode: PaymentMode,
        recorded_by: uuid.UUID,
        today: date,
        reference: str | None = None,
        notes: str | None = None,
    ) -> BillPayment:
        self._require_open()
        amount = _money(amount, "amount")
        if amount <= 0:
            msg = "A payment must be more than 0."
            raise InvariantViolation(msg, field="amount")
        if amount > self.balance_due:
            msg = f"This is more than the balance due ({self.balance_due})."
            raise InvariantViolation(msg, field="amount")
        if paid_on > today:
            msg = "The payment date cannot be in the future."
            raise InvariantViolation(msg, field="paid_on")
        if paid_on < self._header.bill_date:
            msg = "The payment date cannot be before the bill date."
            raise InvariantViolation(msg, field="paid_on")
        payment = BillPayment(
            id=payment_id,
            amount=amount,
            paid_on=paid_on,
            mode=PaymentMode(mode),
            recorded_by=recorded_by,
            reference=_text(reference, "reference"),
            notes=_text(notes, "notes"),
        )
        self._payments = (*self._payments, payment)
        self.record_event(
            VendorBillPaymentRecorded(
                bill_id=self.id,
                tenant_id=self._tenant_id,
                payment_id=payment_id,
                amount=amount,
            )
        )
        return payment

    def void_payment(
        self, *, payment_id: uuid.UUID, voided_by: uuid.UUID, reason: str, now: datetime
    ) -> BillPayment:
        self._require_open()
        clean_reason = _text(reason, "notes")
        if clean_reason is None:
            msg = "Give a reason for voiding the payment."
            raise InvariantViolation(msg, field="reason")
        for index, payment in enumerate(self._payments):
            if payment.id != payment_id:
                continue
            if payment.is_voided:
                msg = "This payment is already voided."
                raise InvariantViolation(msg)
            voided = replace(payment, voided_at=now, voided_by=voided_by, void_reason=clean_reason)
            self._payments = (*self._payments[:index], voided, *self._payments[index + 1 :])
            self.record_event(
                VendorBillPaymentVoided(
                    bill_id=self.id,
                    tenant_id=self._tenant_id,
                    payment_id=payment_id,
                    amount=payment.amount,
                )
            )
            return voided
        msg = "That payment is not on this bill."
        raise InvariantViolation(msg)
