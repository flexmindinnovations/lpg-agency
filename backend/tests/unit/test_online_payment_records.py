"""Unit tests for what we keep from the payment gateway (feature 88): the
failed-try record on the `OnlinePayment` aggregate, and the Razorpay notice
minimiser, which must never let a customer's contact details through.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from lpg.domain.accounting.online_payment import OnlinePayment
from lpg.infrastructure.payments.razorpay_event import (
    acquirer_reference,
    failure_of,
    method_detail,
    minimise_event,
)

NOW = datetime(2026, 12, 29, 10, 0, tzinfo=UTC)
LATER = datetime(2026, 12, 29, 10, 5, tzinfo=UTC)
TENANT_ID = uuid.uuid4()


def _payment(status: str = "created") -> OnlinePayment:
    return OnlinePayment(
        online_payment_id=uuid.uuid4(),
        tenant_id=TENANT_ID,
        order_id=uuid.uuid4(),
        customer_id=uuid.uuid4(),
        amount=Decimal("500.00"),
        currency="INR",
        provider="razorpay",
        provider_link_id="plink_1",
        short_url="https://rzp.io/i/x",
        status=status,
        created_by=uuid.uuid4(),
        created_at=NOW,
    )


class TestFailedAttempts:
    def test_a_failed_try_is_counted_and_the_link_stays_open(self) -> None:
        payment = _payment()
        assert payment.record_failed_attempt(
            code="BAD_REQUEST_ERROR", reason="Card declined", failed_at=NOW
        )
        assert payment.record_failed_attempt(code=None, reason="UPI timed out", failed_at=LATER)
        assert payment.status == "created"
        assert payment.failed_attempts == 2
        assert payment.failure_code is None
        assert payment.failure_reason == "UPI timed out"
        assert payment.last_failed_at == LATER

    def test_a_late_failed_notice_never_undoes_a_paid_payment(self) -> None:
        payment = _payment()
        payment.mark_paid(provider_payment_id="pay_1", payment_method="upi", paid_at=NOW)
        assert not payment.record_failed_attempt(code="X", reason="late", failed_at=LATER)
        assert payment.status == "paid"
        assert payment.failed_attempts == 0
        assert payment.failure_reason is None

    def test_paid_keeps_the_extra_details(self) -> None:
        payment = _payment()
        payment.mark_paid(
            provider_payment_id="pay_1",
            payment_method="card",
            paid_at=NOW,
            acquirer_reference="RRN123",
            method_detail="Visa credit card ending 4242",
        )
        assert payment.acquirer_reference == "RRN123"
        assert payment.method_detail == "Visa credit card ending 4242"

    def test_a_payment_with_no_history_has_no_failures(self) -> None:
        payment = _payment()
        assert payment.failed_attempts == 0
        assert payment.last_failed_at is None


def _paid_event() -> dict[str, object]:
    return {
        "event": "payment_link.paid",
        "created_at": 1_766_000_000,
        "account_id": "acc_secret",
        "contains": ["payment_link", "payment"],
        "payload": {
            "payment_link": {
                "entity": {
                    "id": "plink_1",
                    "status": "paid",
                    "reference_id": "ref-1",
                    "amount": 50000,
                    "amount_paid": 50000,
                    "currency": "INR",
                    "customer": {"contact": "+919800000000", "email": "a@example.com"},
                    "notes": {"tenant_id": "t-1", "order_id": "o-1", "internal": "x"},
                    "short_url": "https://rzp.io/i/x",
                }
            },
            "payment": {
                "entity": {
                    "id": "pay_1",
                    "status": "captured",
                    "method": "card",
                    "amount": 50000,
                    "currency": "INR",
                    "email": "a@example.com",
                    "contact": "+919800000000",
                    "vpa": "someone@okbank",
                    "card": {
                        "name": "A Customer",
                        "network": "Visa",
                        "type": "credit",
                        "last4": "4242",
                        "issuer": "HDFC",
                        "number": "4111111111114242",
                    },
                    "acquirer_data": {"rrn": "RRN123", "auth_code": "AUTH"},
                    "notes": {"tenant_id": "t-1"},
                }
            },
        },
    }


class TestMinimiseEvent:
    def test_keeps_the_fields_we_need(self) -> None:
        kept = minimise_event(_paid_event())
        assert kept["event"] == "payment_link.paid"
        assert kept["payment_link"] == {
            "id": "plink_1",
            "status": "paid",
            "reference_id": "ref-1",
            "amount": 50000,
            "amount_paid": 50000,
            "currency": "INR",
            "notes": {"tenant_id": "t-1", "order_id": "o-1"},
        }
        payment = kept["payment"]
        assert isinstance(payment, dict)
        assert payment["id"] == "pay_1"
        assert payment["card"] == {
            "network": "Visa",
            "type": "credit",
            "last4": "4242",
            "issuer": "HDFC",
        }
        assert payment["acquirer_data"] == {"rrn": "RRN123"}

    def test_never_keeps_contact_details_or_card_holder(self) -> None:
        text = repr(minimise_event(_paid_event()))
        for secret in (
            "+919800000000",
            "a@example.com",
            "someone@okbank",
            "A Customer",
            "4111111111114242",
            "acc_secret",
            "AUTH",
            "short_url",
        ):
            assert secret not in text

    def test_a_field_razorpay_adds_later_is_dropped(self) -> None:
        event = _paid_event()
        event["payload"]["payment"]["entity"]["new_pii_field"] = "x"  # type: ignore[index]
        assert "new_pii_field" not in repr(minimise_event(event))

    def test_long_text_is_cut(self) -> None:
        event = {
            "event": "payment.failed",
            "payload": {"payment": {"entity": {"id": "pay_1", "error_description": "x" * 900}}},
        }
        payment = minimise_event(event)["payment"]
        assert isinstance(payment, dict)
        assert len(str(payment["error_description"])) == 300

    def test_a_malformed_notice_gives_an_empty_copy(self) -> None:
        assert minimise_event({}) == {}
        assert minimise_event({"payload": {"payment": "nope"}}) == {}


class TestPaymentDetails:
    def test_card_line_is_masked(self) -> None:
        payment = {"method": "card", "card": {"network": "Visa", "type": "credit", "last4": "4242"}}
        assert method_detail(payment) == "Visa credit card ending 4242"

    def test_card_without_last4_has_no_number(self) -> None:
        assert method_detail({"method": "card", "card": {"network": "RuPay"}}) == "RuPay card"

    def test_upi_line_has_no_address(self) -> None:
        line = method_detail({"method": "upi", "vpa": "someone@okbank"})
        assert line == "UPI"

    def test_netbanking_and_wallet(self) -> None:
        assert method_detail({"method": "netbanking", "bank": "HDFC"}) == "Netbanking (HDFC)"
        assert method_detail({"method": "wallet", "wallet": "paytm"}) == "Wallet (paytm)"
        assert method_detail({"method": "emi"}) == "Emi"

    def test_no_method_gives_no_line(self) -> None:
        assert method_detail({}) is None

    def test_acquirer_reference_prefers_rrn_then_upi_then_bank(self) -> None:
        assert (
            acquirer_reference({"acquirer_data": {"upi_transaction_id": "U1", "rrn": "R1"}}) == "R1"
        )
        assert acquirer_reference({"acquirer_data": {"upi_transaction_id": "U1"}}) == "U1"
        assert acquirer_reference({"acquirer_data": {"bank_transaction_id": "B1"}}) == "B1"
        assert acquirer_reference({"acquirer_data": {}}) is None
        assert acquirer_reference({}) is None

    def test_failure_of_reads_code_and_reason(self) -> None:
        assert failure_of({"error_code": "BAD", "error_description": "Declined"}) == (
            "BAD",
            "Declined",
        )
        assert failure_of({"error_reason": "payment_failed"}) == (None, "payment_failed")
        assert failure_of({}) == (None, None)


class TestMockGatewayRedirect:
    def test_the_demo_gateway_signs_with_a_fixed_development_secret(self) -> None:
        import hashlib
        import hmac

        from lpg.application.accounting.payment_gateway import RedirectParams
        from lpg.infrastructure.payments.mock import MOCK_REDIRECT_SECRET, MockPaymentGateway

        gateway = MockPaymentGateway(public_base_url="http://localhost")
        message = "plink_1|ref-1|paid|pay_1"
        good = hmac.new(MOCK_REDIRECT_SECRET.encode(), message.encode(), hashlib.sha256)
        assert gateway.verify_redirect(
            RedirectParams("pay_1", "plink_1", "ref-1", "paid", good.hexdigest())
        )
        assert not gateway.verify_redirect(RedirectParams("pay_1", "plink_1", "ref-1", "paid", "x"))
