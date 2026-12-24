"""Vendor bill aggregate: totals, tax split, payments, edit lock and cancel (feature 85)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from lpg.domain.common.base import InvariantViolation
from lpg.domain.inventory.vendor_bill import (
    BillHeader,
    BillLine,
    PaymentMode,
    PaymentStatus,
    VendorBill,
    VendorBillCancelled,
    VendorBillPaymentRecorded,
    VendorBillRecorded,
)

TODAY = date(2026, 10, 31)
NOW = datetime(2026, 10, 31, 12, 0, tzinfo=UTC)
USER = uuid.uuid4()


def _line(**overrides: object) -> BillLine:
    values: dict[str, object] = {
        "id": uuid.uuid4(),
        "cylinder_type_id": uuid.uuid4(),
        "description": "Commercial cylinder, 21 kg",
        "quantity": 55,
        "rate": Decimal("2389.2545"),
        "gst_rate_percent": Decimal("18"),
        "hsn_code": "27111900",
    }
    values.update(overrides)
    return BillLine(**values)  # type: ignore[arg-type]


def _header(**overrides: object) -> BillHeader:
    values: dict[str, object] = {
        "vendor_id": uuid.uuid4(),
        "bill_number": " B-100 ",
        "bill_date": TODAY,
        "due_date": TODAY,
        "terms": "CASH",
    }
    values.update(overrides)
    return BillHeader(**values)  # type: ignore[arg-type]


def _bill(
    *,
    lines: list[BillLine] | None = None,
    inter_state: bool = False,
    round_off: Decimal = Decimal("0.00"),
    header: BillHeader | None = None,
) -> VendorBill:
    return VendorBill(
        bill_id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        header=header or _header(),
        lines=lines or [_line()],
        inter_state=inter_state,
        round_off=round_off,
        today=TODAY,
    )


def _pay(bill: VendorBill, amount: str, **overrides: object) -> None:
    values: dict[str, object] = {
        "payment_id": uuid.uuid4(),
        "amount": Decimal(amount),
        "paid_on": TODAY,
        "mode": PaymentMode.CASH,
        "recorded_by": USER,
        "today": TODAY,
    }
    values.update(overrides)
    bill.record_payment(**values)  # type: ignore[arg-type]


def _status(bill: VendorBill) -> PaymentStatus:
    # A call, so a type checker does not carry an earlier answer across a payment.
    return bill.payment_status


class TestTotals:
    def test_matches_a_printed_bill(self) -> None:
        # 55 pcs at a four-decimal rate, 18% GST: how a real supplier bill reads.
        bill = _bill()
        assert bill.sub_total == Decimal("131409.00")
        assert bill.tax_split.cgst == Decimal("11826.81")
        assert bill.tax_split.sgst == Decimal("11826.81")
        assert bill.tax_split.igst == Decimal("0.00")
        assert bill.total == Decimal("155062.62")

    def test_another_state_is_all_igst(self) -> None:
        bill = _bill(inter_state=True)
        assert bill.tax_split.igst == Decimal("23653.62")
        assert bill.tax_split.cgst == bill.tax_split.sgst == Decimal("0.00")
        assert bill.total == Decimal("155062.62")

    def test_several_lines_add_up(self) -> None:
        bill = _bill(
            lines=[
                _line(quantity=2, rate=Decimal("100"), gst_rate_percent=Decimal("5")),
                _line(quantity=3, rate=Decimal("10.5"), gst_rate_percent=Decimal("18")),
            ]
        )
        assert bill.sub_total == Decimal("231.50")
        assert bill.tax_total == Decimal("10.00") + Decimal("5.67")
        assert bill.total == Decimal("247.17")

    def test_round_off_moves_the_total(self) -> None:
        assert _bill(round_off=Decimal("-0.62")).total == Decimal("155062.00")

    def test_round_off_is_limited_to_a_rupee(self) -> None:
        with pytest.raises(InvariantViolation, match="Round-off"):
            _bill(round_off=Decimal("1.01"))

    def test_records_an_event_with_the_total(self) -> None:
        bill = _bill()
        events = [e for e in bill.events if isinstance(e, VendorBillRecorded)]
        assert len(events) == 1
        assert events[0].total == Decimal("155062.62")


class TestValidation:
    def test_needs_a_line(self) -> None:
        with pytest.raises(InvariantViolation, match="at least one line"):
            VendorBill(
                bill_id=uuid.uuid4(),
                tenant_id=uuid.uuid4(),
                header=_header(),
                lines=[],
                inter_state=False,
                today=TODAY,
            )

    def test_bill_number_is_trimmed_and_required(self) -> None:
        assert _bill().header.bill_number == "B-100"
        with pytest.raises(InvariantViolation, match="Bill number is required"):
            _bill(header=_header(bill_number="  "))

    def test_bill_date_cannot_be_in_the_future(self) -> None:
        with pytest.raises(InvariantViolation, match="future"):
            _bill(header=_header(bill_date=date(2026, 11, 1), due_date=None))

    def test_due_date_cannot_precede_the_bill(self) -> None:
        with pytest.raises(InvariantViolation, match="due date"):
            _bill(header=_header(due_date=date(2026, 10, 30)))

    @pytest.mark.parametrize("quantity", [0, -1, 100_001])
    def test_quantity_must_be_sensible(self, quantity: int) -> None:
        with pytest.raises(InvariantViolation, match="Quantity"):
            _bill(lines=[_line(quantity=quantity)])

    @pytest.mark.parametrize("rate", ["0", "-5", "10.12345", "1000001"])
    def test_rate_must_be_positive_with_four_places(self, rate: str) -> None:
        with pytest.raises(InvariantViolation, match="Rate"):
            _bill(lines=[_line(rate=Decimal(rate))])

    def test_gst_rate_and_hsn_are_checked(self) -> None:
        with pytest.raises(InvariantViolation, match="GST rate"):
            _bill(lines=[_line(gst_rate_percent=Decimal("29"))])
        with pytest.raises(InvariantViolation, match="HSN"):
            _bill(lines=[_line(hsn_code="12")])

    def test_description_is_required(self) -> None:
        with pytest.raises(InvariantViolation, match="description"):
            _bill(lines=[_line(description=" ")])


class TestPayments:
    def test_status_moves_from_unpaid_to_paid(self) -> None:
        bill = _bill()
        assert _status(bill) is PaymentStatus.UNPAID
        _pay(bill, "55062.62")
        assert _status(bill) is PaymentStatus.PART_PAID
        assert bill.balance_due == Decimal("100000.00")
        _pay(bill, "100000.00")
        assert _status(bill) is PaymentStatus.PAID
        assert bill.balance_due == Decimal("0.00")
        assert any(isinstance(e, VendorBillPaymentRecorded) for e in bill.events)

    def test_cannot_pay_more_than_the_balance(self) -> None:
        bill = _bill()
        with pytest.raises(InvariantViolation, match="balance due"):
            _pay(bill, "155062.63")

    @pytest.mark.parametrize("amount", ["0", "-1", "10.001"])
    def test_amount_must_be_positive_paise(self, amount: str) -> None:
        with pytest.raises(InvariantViolation):
            _pay(_bill(), amount)

    def test_payment_dates_are_bounded(self) -> None:
        bill = _bill()
        with pytest.raises(InvariantViolation, match="future"):
            _pay(bill, "10", paid_on=date(2026, 11, 1))
        with pytest.raises(InvariantViolation, match="before the bill date"):
            _pay(bill, "10", paid_on=date(2026, 10, 30))

    def test_voiding_frees_the_balance_and_keeps_the_record(self) -> None:
        bill = _bill()
        _pay(bill, "500.00")
        payment_id = bill.payments[0].id
        bill.void_payment(payment_id=payment_id, voided_by=USER, reason="Wrong bill", now=NOW)
        assert bill.paid_total == Decimal("0.00")
        assert _status(bill) is PaymentStatus.UNPAID
        assert len(bill.payments) == 1
        assert bill.payments[0].void_reason == "Wrong bill"

    def test_void_needs_a_reason_and_a_live_payment(self) -> None:
        bill = _bill()
        _pay(bill, "500.00")
        payment_id = bill.payments[0].id
        with pytest.raises(InvariantViolation, match="reason"):
            bill.void_payment(payment_id=payment_id, voided_by=USER, reason=" ", now=NOW)
        bill.void_payment(payment_id=payment_id, voided_by=USER, reason="x", now=NOW)
        with pytest.raises(InvariantViolation, match="already voided"):
            bill.void_payment(payment_id=payment_id, voided_by=USER, reason="x", now=NOW)
        with pytest.raises(InvariantViolation, match="not on this bill"):
            bill.void_payment(payment_id=uuid.uuid4(), voided_by=USER, reason="x", now=NOW)


class TestEditLockAndCancel:
    def _replace(self, bill: VendorBill, *, has_receipts: bool = False) -> None:
        bill.replace_contents(
            header=_header(bill_number="B-200"),
            lines=[_line(quantity=1)],
            inter_state=True,
            round_off=Decimal("0.00"),
            has_receipts=has_receipts,
            today=TODAY,
        )

    def test_an_untouched_bill_can_be_rewritten(self) -> None:
        bill = _bill()
        self._replace(bill)
        assert bill.header.bill_number == "B-200"
        assert bill.inter_state is True
        assert len(bill.lines) == 1

    def test_receipts_lock_the_contents(self) -> None:
        with pytest.raises(InvariantViolation, match="received"):
            self._replace(_bill(), has_receipts=True)

    def test_a_live_payment_locks_the_contents_until_voided(self) -> None:
        bill = _bill()
        _pay(bill, "10")
        with pytest.raises(InvariantViolation, match="Void them first"):
            self._replace(bill)
        bill.void_payment(payment_id=bill.payments[0].id, voided_by=USER, reason="x", now=NOW)
        self._replace(bill)

    def test_terms_can_always_change_on_an_open_bill(self) -> None:
        bill = _bill()
        _pay(bill, "10")
        bill.update_terms(due_date=date(2026, 11, 15), terms="NET15", notes="  hello ")
        assert bill.header.due_date == date(2026, 11, 15)
        assert bill.header.terms == "NET15"
        assert bill.header.notes == "hello"
        with pytest.raises(InvariantViolation, match="due date"):
            bill.update_terms(due_date=date(2026, 10, 1), terms=None, notes=None)

    def test_cancel_marks_the_bill_and_closes_it(self) -> None:
        bill = _bill()
        bill.cancel(reason="Entered twice", now=NOW, has_receipts=False)
        assert bill.is_cancelled
        assert bill.cancel_reason == "Entered twice"
        assert any(isinstance(e, VendorBillCancelled) for e in bill.events)
        with pytest.raises(InvariantViolation, match="cancelled"):
            _pay(bill, "10")
        with pytest.raises(InvariantViolation, match="cancelled"):
            bill.update_terms(due_date=None, terms=None, notes=None)

    def test_cancel_is_refused_after_receipts_or_payments(self) -> None:
        with pytest.raises(InvariantViolation, match="received"):
            _bill().cancel(reason=None, now=NOW, has_receipts=True)
        paid = _bill()
        _pay(paid, "10")
        with pytest.raises(InvariantViolation, match="payments"):
            paid.cancel(reason=None, now=NOW, has_receipts=False)
