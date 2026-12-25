"""Expense aggregate root: money the agency spent that is not a vendor bill.

Feature 87. One record per spend: fuel, a repair, the month's rent, tea for the
godown. It has a date, a category, an amount, how it was paid and, if wanted,
the vehicle and trip it belongs to. Every money and date rule lives here so the
same figures are accepted from the API, an import or a test.

A wrong expense is never deleted: an agency admin voids it with a reason, and
it stays visible but is left out of every total. Rules that need a query (the
category exists and is active, the trip belongs to the vehicle, the back-dating
limit for non-admins) are application-layer.
"""

from __future__ import annotations

import uuid  # noqa: TC003
from dataclasses import dataclass, replace
from datetime import date, datetime  # noqa: TC003
from decimal import Decimal

from lpg.domain.common.base import AggregateRoot, DomainEvent, InvariantViolation
from lpg.domain.common.gst import to_cents
from lpg.domain.inventory.vendor_bill import PaymentMode

MAX_AMOUNT = Decimal("10000000.00")

_TEXT_LIMITS = {"paid_to": 200, "reference": 100, "notes": 1000, "reason": 500}
BILL_REF_MAX = 500


def bill_ref_prefix(tenant_id: uuid.UUID) -> str:
    """Where an agency's expense bill photos live. A bill reference must start with
    this, so an expense can never point at another agency's file."""
    return f"tenant/{tenant_id}/expense-bills/"


@dataclass(frozen=True, slots=True)
class ExpenseRecorded(DomainEvent):
    expense_id: uuid.UUID
    tenant_id: uuid.UUID
    amount: Decimal
    category_id: uuid.UUID


@dataclass(frozen=True, slots=True)
class ExpenseUpdated(DomainEvent):
    expense_id: uuid.UUID
    tenant_id: uuid.UUID
    amount: Decimal


@dataclass(frozen=True, slots=True)
class ExpenseVoided(DomainEvent):
    expense_id: uuid.UUID
    tenant_id: uuid.UUID
    amount: Decimal


@dataclass(frozen=True, slots=True)
class ExpenseDetails:
    """Everything a person types on an expense. Hand it to `Expense(...)` or
    `Expense.update(...)`: it is validated and normalised there."""

    expense_date: date
    category_id: uuid.UUID
    amount: Decimal
    mode: PaymentMode
    paid_to: str | None = None
    reference: str | None = None
    notes: str | None = None
    vehicle_id: uuid.UUID | None = None
    route_id: uuid.UUID | None = None
    #: Where the photo or scan of the bill is stored; see `bill_ref_prefix`.
    bill_ref: str | None = None


def _text(value: str | None, field: str) -> str | None:
    if value is None:
        return None
    cleaned = " ".join(value.split())
    if not cleaned:
        return None
    if len(cleaned) > _TEXT_LIMITS[field]:
        label = field.replace("_", " ").capitalize()
        msg = f"{label} must be at most {_TEXT_LIMITS[field]} characters."
        raise InvariantViolation(msg, field=field)
    return cleaned


def normalise_details(details: ExpenseDetails, *, today: date | None = None) -> ExpenseDetails:
    """Validate `details` and return them in stored form.

    `today` is the agency's day (India time). Pass it whenever a person is
    entering or changing an expense, so a date in the future is refused;
    leave it out when loading what is already stored.
    """
    amount = details.amount
    if not amount.is_finite() or amount != to_cents(amount):
        msg = "Amounts are in rupees and paise: at most two decimal places."
        raise InvariantViolation(msg, field="amount")
    if amount <= 0 or amount > MAX_AMOUNT:
        msg = f"Amount must be more than 0 and at most {MAX_AMOUNT:,.2f}."
        raise InvariantViolation(msg, field="amount")
    if today is not None and details.expense_date > today:
        msg = "The expense date cannot be in the future."
        raise InvariantViolation(msg, field="expense_date")
    return replace(
        details,
        amount=to_cents(amount),
        mode=PaymentMode(details.mode),
        paid_to=_text(details.paid_to, "paid_to"),
        reference=_text(details.reference, "reference"),
        notes=_text(details.notes, "notes"),
        bill_ref=_bill_ref(details.bill_ref),
    )


def _bill_ref(value: str | None) -> str | None:
    cleaned = (value or "").strip()
    if not cleaned:
        return None
    if len(cleaned) > BILL_REF_MAX:
        msg = "The bill reference is too long."
        raise InvariantViolation(msg, field="bill_ref")
    return cleaned


def _require_own_bill(tenant_id: uuid.UUID, ref: str | None, *, current: str | None) -> None:
    """A new or changed bill must be one this agency uploaded for expenses."""
    if ref is not None and ref != current and not ref.startswith(bill_ref_prefix(tenant_id)):
        msg = "Attach the bill by uploading it with the expense."
        raise InvariantViolation(msg, field="bill_ref")


class Expense(AggregateRoot):
    __slots__ = (
        "_details",
        "_recorded_by",
        "_tenant_id",
        "_void_reason",
        "_voided_at",
        "_voided_by",
    )

    def __init__(
        self,
        *,
        expense_id: uuid.UUID,
        tenant_id: uuid.UUID,
        details: ExpenseDetails,
        recorded_by: uuid.UUID,
        today: date | None = None,
        voided_at: datetime | None = None,
        voided_by: uuid.UUID | None = None,
        void_reason: str | None = None,
        version: int = 1,
        is_new: bool = True,
    ) -> None:
        super().__init__(expense_id, version=version)
        self._tenant_id = tenant_id
        self._recorded_by = recorded_by
        self._details = normalise_details(details, today=today if is_new else None)
        if is_new:
            _require_own_bill(tenant_id, self._details.bill_ref, current=None)
        self._voided_at = voided_at
        self._voided_by = voided_by
        self._void_reason = void_reason
        if is_new:
            self.record_event(
                ExpenseRecorded(
                    expense_id=expense_id,
                    tenant_id=tenant_id,
                    amount=self._details.amount,
                    category_id=self._details.category_id,
                )
            )

    @property
    def tenant_id(self) -> uuid.UUID:
        return self._tenant_id

    @property
    def details(self) -> ExpenseDetails:
        return self._details

    @property
    def recorded_by(self) -> uuid.UUID:
        return self._recorded_by

    @property
    def is_voided(self) -> bool:
        return self._voided_at is not None

    @property
    def voided_at(self) -> datetime | None:
        return self._voided_at

    @property
    def voided_by(self) -> uuid.UUID | None:
        return self._voided_by

    @property
    def void_reason(self) -> str | None:
        return self._void_reason

    def update(self, details: ExpenseDetails, *, today: date) -> None:
        """Change what was typed. A voided expense is closed."""
        self._require_live()
        changed = normalise_details(details, today=today)
        _require_own_bill(self._tenant_id, changed.bill_ref, current=self._details.bill_ref)
        self._details = changed
        self.record_event(
            ExpenseUpdated(
                expense_id=self.id, tenant_id=self._tenant_id, amount=self._details.amount
            )
        )

    def void(self, *, voided_by: uuid.UUID, reason: str, now: datetime) -> None:
        """Take the expense out of every total, keeping the record."""
        self._require_live()
        clean_reason = _text(reason, "reason")
        if clean_reason is None:
            msg = "Give a reason for voiding the expense."
            raise InvariantViolation(msg, field="reason")
        self._voided_at = now
        self._voided_by = voided_by
        self._void_reason = clean_reason
        self.record_event(
            ExpenseVoided(
                expense_id=self.id, tenant_id=self._tenant_id, amount=self._details.amount
            )
        )

    def _require_live(self) -> None:
        if self.is_voided:
            msg = "This expense is voided and can no longer be changed."
            raise InvariantViolation(msg)
