"""Unit tests for online payments (ADR-053): the `OnlinePayment` aggregate,
the payment-link use cases, prepayment application at invoice generation,
and the Razorpay adapter (against `httpx.MockTransport`, never the network).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from lpg.application.accounting.online_payments import (
    CreateOrderPaymentLinkCommand,
    CreateOrderPaymentLinkUseCase,
    GetPaymentResultUseCase,
    HandlePaymentWebhookUseCase,
    ListOnlinePaymentEventsQuery,
    ListOnlinePaymentEventsUseCase,
    OrderPaymentScope,
    RefreshOnlinePaymentCommand,
    RefreshOnlinePaymentUseCase,
)
from lpg.application.accounting.payment_credentials import StoredPaymentCredentials
from lpg.application.accounting.payment_gateway import (
    GatewayFailure,
    InvalidWebhookSignatureError,
    PaymentGatewayError,
    PaymentLink,
    PaymentLinkRequest,
    PaymentLinkStatus,
    RedirectParams,
)
from lpg.application.accounting.use_cases import (
    GenerateInvoiceForOrderUseCase,
    apply_online_payments_to_invoice,
)
from lpg.application.common.errors import (
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
)
from lpg.config.settings import Settings
from lpg.domain.accounting.invoice import Invoice, InvoiceLine
from lpg.domain.accounting.online_payment import OnlinePayment, OnlinePaymentReceived
from lpg.domain.common.base import InvariantViolation
from lpg.domain.order.order import OrderLine
from lpg.infrastructure.payments.credentials import gateway_from_credentials
from lpg.infrastructure.payments.factory import get_payment_gateway
from lpg.infrastructure.payments.razorpay import RazorpayPaymentGateway, to_paise

TENANT_ID = uuid.uuid4()
NOW = datetime(2026, 10, 17, 12, 0, tzinfo=UTC)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _payment(
    *,
    amount: Decimal = Decimal("500.00"),
    status: str = "created",
    order_id: uuid.UUID | None = None,
    expires_at: datetime | None = None,
) -> OnlinePayment:
    return OnlinePayment(
        online_payment_id=uuid.uuid4(),
        tenant_id=TENANT_ID,
        order_id=order_id or uuid.uuid4(),
        customer_id=uuid.uuid4(),
        amount=amount,
        currency="INR",
        provider="razorpay",
        provider_link_id=f"plink_{uuid.uuid4().hex[:14]}",
        short_url="https://rzp.io/i/abc",
        status=status,
        created_by=uuid.uuid4(),
        created_at=NOW,
        expires_at=expires_at,
        paid_at=NOW if status == "paid" else None,
    )


def _invoice(total: Decimal = Decimal("500.00"), order_id: uuid.UUID | None = None) -> Invoice:
    line = InvoiceLine(
        line_id=uuid.uuid4(),
        cylinder_type_id=uuid.uuid4(),
        quantity=1,
        unit_price=total,
        subtotal=total,
        tax_amount=Decimal("0"),
        total_amount=total,
    )
    return Invoice(
        invoice_id=uuid.uuid4(),
        tenant_id=TENANT_ID,
        invoice_number="INV-2026-000001",
        customer_id=uuid.uuid4(),
        order_id=order_id or uuid.uuid4(),
        status="issued",
        subtotal=total,
        tax_amount=Decimal("0"),
        total_amount=total,
        issued_at=NOW,
        lines=[line],
    )


def _order(
    *,
    status: str = "confirmed",
    lines: list[OrderLine] | None = None,
    customer_id: uuid.UUID | None = None,
    branch_id: uuid.UUID | None = None,
) -> MagicMock:
    order = MagicMock()
    order.id = uuid.uuid4()
    order.order_number = "ORD-000001"
    order.status = status
    order.customer_id = customer_id or uuid.uuid4()
    order.branch_id = branch_id or uuid.uuid4()
    order.lines = lines or [
        OrderLine(
            line_id=uuid.uuid4(),
            cylinder_type_id=uuid.uuid4(),
            quantity_ordered=2,
            unit_price=Decimal("450.00"),
        )
    ]
    return order


class _FakeGateway:
    provider = "razorpay"

    def __init__(self, *, configured: bool = True) -> None:
        self.is_configured = configured
        self.requests: list[PaymentLinkRequest] = []
        self.status = PaymentLinkStatus(link_id="", status="created")
        self.fail = False
        self.redirect_valid = True
        self.unreachable = False

    async def verify_credentials(self) -> None:
        return None

    async def create_payment_link(self, request: PaymentLinkRequest) -> PaymentLink:
        if self.fail:
            msg = "boom"
            raise PaymentGatewayError(msg)
        self.requests.append(request)
        return PaymentLink(link_id=f"plink_{len(self.requests)}", short_url="https://rzp.io/i/x")

    async def fetch_payment_link(self, link_id: str) -> PaymentLinkStatus:  # noqa: ARG002
        if self.unreachable:
            msg = "gateway down"
            raise PaymentGatewayError(msg)
        return self.status

    def verify_redirect(self, params: RedirectParams) -> bool:  # noqa: ARG002
        return self.redirect_valid

    def parse_webhook(
        self, body: bytes, signature: str | None, event_id: str | None = None
    ) -> PaymentLinkStatus | None:
        raise NotImplementedError


def _cylinder_type_repo(rate: Decimal | None = Decimal("0")) -> MagicMock:
    cylinder_type = MagicMock(hsn_code="27111900", gst_rate_percent=rate)
    cylinder_type.name = "Domestic 14.2 kg"
    repo = MagicMock()
    repo.get = AsyncMock(return_value=cylinder_type)
    return repo


def _repos(
    order: MagicMock, *, invoice: Invoice | None = None, existing: list[OnlinePayment] | None = None
) -> dict[str, MagicMock]:
    order_repo = MagicMock()
    order_repo.get_by_id = AsyncMock(return_value=order)
    invoice_repo = MagicMock()
    invoice_repo.get_by_order_id = AsyncMock(return_value=invoice)
    invoice_repo.save = AsyncMock()
    online_repo = MagicMock()
    online_repo.next_id = MagicMock(side_effect=uuid.uuid4)
    online_repo.list_for_order = AsyncMock(return_value=existing or [])
    online_repo.add = AsyncMock()
    online_repo.save = AsyncMock()
    customer_repo = MagicMock()
    customer = MagicMock(full_name="Asha", phone_number="+919800000000", email=None)
    customer_repo.get_by_id = AsyncMock(return_value=customer)
    config_repo = MagicMock()
    config_repo.list_for_tenant_and_key = AsyncMock(return_value=[])
    uow = MagicMock()
    uow.commit = AsyncMock()
    return {
        "order_repository": order_repo,
        "invoice_repository": invoice_repo,
        "online_payment_repository": online_repo,
        "customer_repository": customer_repo,
        "tenant_config_repository": config_repo,
        "cylinder_type_repository": _cylinder_type_repo(),
        "unit_of_work": uow,
    }


def _webhook_use_case(repos: dict[str, MagicMock]) -> HandlePaymentWebhookUseCase:
    events = MagicMock()
    events.exists = AsyncMock(return_value=False)
    events.record = AsyncMock(return_value=True)
    repos.setdefault("event_repository", events)
    return HandlePaymentWebhookUseCase(
        tenant_id=TENANT_ID,
        invoice_repository=repos["invoice_repository"],
        online_payment_repository=repos["online_payment_repository"],
        event_repository=repos["event_repository"],
        unit_of_work=repos["unit_of_work"],
    )


def _create_use_case(
    repos: dict[str, MagicMock], gateway: _FakeGateway
) -> CreateOrderPaymentLinkUseCase:
    return CreateOrderPaymentLinkUseCase(**repos, gateway=gateway, link_ttl=timedelta(hours=24))


def _command(
    order: MagicMock, scope: OrderPaymentScope | None = None
) -> CreateOrderPaymentLinkCommand:
    return CreateOrderPaymentLinkCommand(
        tenant_id=TENANT_ID,
        order_id=order.id,
        requested_by=uuid.uuid4(),
        scope=scope or OrderPaymentScope(),
    )


# ---------------------------------------------------------------------------
# Domain
# ---------------------------------------------------------------------------


class TestOnlinePaymentAggregate:
    def test_rejects_non_positive_and_sub_paise_amounts(self) -> None:
        with pytest.raises(InvariantViolation):
            _payment(amount=Decimal("0"))
        with pytest.raises(InvariantViolation):
            _payment(amount=Decimal("10.005"))

    def test_mark_paid_records_event_once(self) -> None:
        payment = _payment()
        assert payment.mark_paid(provider_payment_id="pay_1", payment_method="upi", paid_at=NOW)
        assert not payment.mark_paid(provider_payment_id="pay_1", payment_method="upi", paid_at=NOW)
        assert payment.status == "paid"
        assert [type(e) for e in payment.events] == [OnlinePaymentReceived]

    def test_paid_wins_over_a_locally_expired_link(self) -> None:
        payment = _payment()
        assert payment.mark_closed("expired")
        assert payment.mark_paid(provider_payment_id="pay_1", payment_method=None, paid_at=NOW)
        assert payment.status == "paid"

    def test_cannot_close_a_paid_payment(self) -> None:
        payment = _payment(status="paid")
        assert not payment.mark_closed("cancelled")
        assert payment.status == "paid"

    def test_apply_requires_paid_and_happens_once(self) -> None:
        with pytest.raises(InvariantViolation):
            _payment().mark_applied(invoice_id=uuid.uuid4(), payment_id=uuid.uuid4())
        payment = _payment(status="paid")
        payment.mark_applied(invoice_id=uuid.uuid4(), payment_id=uuid.uuid4())
        with pytest.raises(InvariantViolation):
            payment.mark_applied(invoice_id=uuid.uuid4(), payment_id=uuid.uuid4())

    def test_reusable_only_when_open_unexpired_and_same_amount(self) -> None:
        payment = _payment(expires_at=NOW + timedelta(hours=1))
        assert payment.is_reusable(amount=Decimal("500.00"), now=NOW)
        assert not payment.is_reusable(amount=Decimal("400.00"), now=NOW)
        assert not payment.is_reusable(amount=Decimal("500.00"), now=NOW + timedelta(hours=2))


# ---------------------------------------------------------------------------
# Applying payments to invoices
# ---------------------------------------------------------------------------


class TestApplyOnlinePaymentsToInvoice:
    def test_applies_paid_payment_as_online_gateway(self) -> None:
        invoice = _invoice()
        payment = _payment(status="paid")
        changed = apply_online_payments_to_invoice(invoice, [payment])
        assert changed == [payment]
        assert invoice.status == "paid"
        assert invoice.payments[0].method == "online_gateway"
        assert payment.applied_payment_id == invoice.payments[0].id
        assert payment.invoice_id == invoice.id

    def test_the_gateway_payment_id_becomes_the_invoice_payments_reference(self) -> None:
        invoice = _invoice()
        payment = _payment()
        payment.mark_paid(provider_payment_id="pay_ABC123", payment_method="upi", paid_at=NOW)
        apply_online_payments_to_invoice(invoice, [payment])
        assert invoice.payments[0].reference == "pay_ABC123"

    def test_a_payment_with_no_gateway_id_has_no_reference(self) -> None:
        invoice = _invoice()
        payment = _payment()
        payment.mark_paid(provider_payment_id="", payment_method=None, paid_at=NOW)
        apply_online_payments_to_invoice(invoice, [payment])
        assert invoice.payments[0].reference is None

    def test_caps_a_prepayment_larger_than_the_invoice(self) -> None:
        invoice = _invoice(total=Decimal("450.00"))
        payment = _payment(amount=Decimal("900.00"), status="paid")
        apply_online_payments_to_invoice(invoice, [payment])
        assert invoice.amount_paid == Decimal("450.00")
        assert invoice.status == "paid"

    def test_skips_unpaid_and_already_applied(self) -> None:
        invoice = _invoice()
        applied = _payment(status="paid")
        applied.mark_applied(invoice_id=uuid.uuid4(), payment_id=uuid.uuid4())
        assert apply_online_payments_to_invoice(invoice, [_payment(), applied]) == []
        assert invoice.status == "issued"

    async def test_invoice_generation_applies_prepayment(self) -> None:
        order = _order(status="out_for_delivery")
        order.lines[0].quantity_delivered = 2
        prepayment = _payment(amount=Decimal("900.00"), status="paid", order_id=order.id)
        invoice_repo = MagicMock()
        invoice_repo.get_by_order_id = AsyncMock(return_value=None)
        invoice_repo.add = AsyncMock()
        order_repo = MagicMock()
        order_repo.get_by_id = AsyncMock(return_value=order)
        config_repo = MagicMock()
        config_repo.list_for_tenant_and_key = AsyncMock(return_value=[])
        customer_repo = MagicMock()
        customer_repo.get_by_id = AsyncMock(return_value=None)
        sequence = MagicMock()
        sequence.next = AsyncMock(return_value="INV-2026-000009")
        online_repo = MagicMock()
        online_repo.list_for_order = AsyncMock(return_value=[prepayment])
        online_repo.save = AsyncMock()

        await GenerateInvoiceForOrderUseCase(
            invoice_repository=invoice_repo,
            order_repository=order_repo,
            customer_repository=customer_repo,
            tenant_config_repository=config_repo,
            invoice_number_sequence=sequence,
            online_payment_repository=online_repo,
            cylinder_type_repository=_cylinder_type_repo(),
            tenant_repository=MagicMock(get=AsyncMock(return_value=None)),
        ).execute(tenant_id=TENANT_ID, order_id=order.id, delivered_at=NOW)

        invoice: Invoice = invoice_repo.add.call_args.args[0]
        assert invoice.status == "paid"
        assert invoice.payments[0].method == "online_gateway"
        online_repo.save.assert_awaited_once_with(prepayment)


# ---------------------------------------------------------------------------
# Create payment link
# ---------------------------------------------------------------------------


class TestCreateOrderPaymentLink:
    async def test_prepayment_amount_is_order_total_plus_gst(self) -> None:
        order = _order()
        repos = _repos(order)
        config = MagicMock(config_value="5")
        config.effective_from = NOW - timedelta(days=1)
        config.config_key = "gst_rate_percent"
        repos["tenant_config_repository"].list_for_tenant_and_key = AsyncMock(return_value=[config])
        repos["cylinder_type_repository"] = _cylinder_type_repo(None)
        gateway = _FakeGateway()

        payment = await _create_use_case(repos, gateway).execute(_command(order))

        # 2 x 450 = 900, + 5% GST on top by default (tenant-wide rate) = 945.00
        assert payment.amount == Decimal("945.00")
        assert payment.invoice_id is None
        request = gateway.requests[0]
        assert request.notes["tenant_id"] == str(TENANT_ID)
        assert request.notes["online_payment_id"] == str(payment.id)
        assert request.reference_id == str(payment.id)
        assert request.customer_phone == "+919800000000"
        repos["online_payment_repository"].add.assert_awaited_once()
        repos["unit_of_work"].commit.assert_awaited_once()

    async def test_prepayment_is_order_total_when_prices_include_gst(self) -> None:
        order = _order()
        repos = _repos(order)
        rate = MagicMock(config_value="5", config_key="gst_rate_percent")
        rate.effective_from = NOW - timedelta(days=1)
        inclusive = MagicMock(config_value=True, config_key="prices_include_gst")
        inclusive.effective_from = NOW - timedelta(days=1)
        by_key = {"gst_rate_percent": [rate], "prices_include_gst": [inclusive]}
        repos["tenant_config_repository"].list_for_tenant_and_key = AsyncMock(
            side_effect=lambda _tenant_id, key: by_key.get(key, [])
        )
        repos["cylinder_type_repository"] = _cylinder_type_repo(None)

        payment = await _create_use_case(repos, _FakeGateway()).execute(_command(order))

        # 2 x 450 = 900 with GST already inside: the customer pays 900.00
        assert payment.amount == Decimal("900.00")

    async def test_invoice_outstanding_is_charged_once_invoiced(self) -> None:
        order = _order(status="delivered")
        invoice = _invoice(total=Decimal("500.00"), order_id=order.id)
        invoice.record_payment(
            payment_id=uuid.uuid4(),
            method="cash",
            amount=Decimal("200.00"),
            collected_by=uuid.uuid4(),
            collected_at=NOW,
        )
        repos = _repos(order, invoice=invoice)

        payment = await _create_use_case(repos, _FakeGateway()).execute(_command(order))

        assert payment.amount == Decimal("300.00")
        assert payment.invoice_id == invoice.id

    async def test_no_link_once_driver_collection_settled_the_invoice(self) -> None:
        order = _order(status="delivered")
        invoice = _invoice(total=Decimal("500.00"), order_id=order.id)
        invoice.record_payment(
            payment_id=uuid.uuid4(),
            method="cash",
            amount=Decimal("500.00"),
            collected_by=uuid.uuid4(),
            collected_at=NOW,
        )
        gateway = _FakeGateway()
        with pytest.raises(ConflictError):
            await _create_use_case(_repos(order, invoice=invoice), gateway).execute(_command(order))
        assert gateway.requests == []

    async def test_reuses_open_link_for_same_amount(self) -> None:
        order = _order()
        existing = _payment(
            amount=Decimal("900.00"),
            order_id=order.id,
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        )
        repos = _repos(order, existing=[existing])
        gateway = _FakeGateway()

        payment = await _create_use_case(repos, gateway).execute(_command(order))

        assert payment is existing
        assert gateway.requests == []

    async def test_nothing_due_when_fully_prepaid(self) -> None:
        order = _order()
        repos = _repos(order, existing=[_payment(amount=Decimal("900.00"), status="paid")])
        with pytest.raises(ConflictError):
            await _create_use_case(repos, _FakeGateway()).execute(_command(order))

    async def test_unconfirmed_order_cannot_be_prepaid(self) -> None:
        order = _order(status="booked")
        with pytest.raises(ConflictError):
            await _create_use_case(_repos(order), _FakeGateway()).execute(_command(order))

    async def test_other_customers_order_is_not_found(self) -> None:
        order = _order()
        scope = OrderPaymentScope(customer_id=uuid.uuid4())
        with pytest.raises(NotFoundError):
            await _create_use_case(_repos(order), _FakeGateway()).execute(_command(order, scope))

    async def test_other_branch_order_is_not_found(self) -> None:
        order = _order()
        scope = OrderPaymentScope(branch_id=uuid.uuid4())
        with pytest.raises(NotFoundError):
            await _create_use_case(_repos(order), _FakeGateway()).execute(_command(order, scope))

    async def test_unconfigured_gateway_is_503(self) -> None:
        order = _order()
        with pytest.raises(ServiceUnavailableError):
            await _create_use_case(_repos(order), _FakeGateway(configured=False)).execute(
                _command(order)
            )

    async def test_gateway_failure_is_503_and_nothing_saved(self) -> None:
        order = _order()
        repos = _repos(order)
        gateway = _FakeGateway()
        gateway.fail = True
        with pytest.raises(ServiceUnavailableError):
            await _create_use_case(repos, gateway).execute(_command(order))
        repos["online_payment_repository"].add.assert_not_awaited()


# ---------------------------------------------------------------------------
# Refresh / webhook
# ---------------------------------------------------------------------------


class TestSettlement:
    async def test_webhook_paid_applies_to_existing_invoice(self) -> None:
        order = _order(status="delivered")
        invoice = _invoice(order_id=order.id)
        payment = _payment(order_id=order.id)
        repos = _repos(order, invoice=invoice)
        repos["online_payment_repository"].get_by_provider_link_id = AsyncMock(return_value=payment)

        await _webhook_use_case(repos).execute(
            PaymentLinkStatus(
                link_id=payment.provider_link_id,
                status="paid",
                provider_payment_id="pay_9",
                payment_method="upi",
                paid_at=NOW,
            )
        )

        assert payment.status == "paid"
        assert payment.payment_method == "upi"
        assert invoice.status == "paid"
        repos["invoice_repository"].save.assert_awaited_once_with(invoice)

    async def test_webhook_for_unknown_link_is_ignored(self) -> None:
        repos = _repos(_order())
        repos["online_payment_repository"].get_by_provider_link_id = AsyncMock(return_value=None)
        result = await _webhook_use_case(repos).execute(
            PaymentLinkStatus(link_id="plink_x", status="paid")
        )
        assert result is None
        repos["unit_of_work"].commit.assert_not_awaited()

    async def test_refresh_pulls_status_from_gateway(self) -> None:
        order = _order()
        payment = _payment(order_id=order.id)
        repos = _repos(order)
        repos["online_payment_repository"].get_by_id = AsyncMock(return_value=payment)
        gateway = _FakeGateway()
        gateway.status = PaymentLinkStatus(link_id=payment.provider_link_id, status="expired")

        result = await RefreshOnlinePaymentUseCase(
            order_repository=repos["order_repository"],
            invoice_repository=repos["invoice_repository"],
            online_payment_repository=repos["online_payment_repository"],
            gateway=gateway,
            unit_of_work=repos["unit_of_work"],
        ).execute(RefreshOnlinePaymentCommand(tenant_id=TENANT_ID, online_payment_id=payment.id))

        assert result.status == "expired"


class TestWebhookRecords:
    """What the webhook keeps (feature 88): extra paid details, failed tries, and the
    event log with its once-only guarantee."""

    @staticmethod
    def _setup(payment: OnlinePayment | None) -> dict[str, MagicMock]:
        repos = _repos(_order())
        repos["online_payment_repository"].get_by_provider_link_id = AsyncMock(return_value=payment)
        repos["online_payment_repository"].get_by_id = AsyncMock(return_value=payment)
        return repos

    @staticmethod
    def _logged(repos: dict[str, MagicMock]) -> list[object]:
        return [call.args[0] for call in repos["event_repository"].record.await_args_list]

    async def test_a_paid_notice_keeps_the_details_and_is_logged_once(self) -> None:
        payment = _payment()
        repos = self._setup(payment)
        use_case = _webhook_use_case(repos)

        await use_case.execute(
            PaymentLinkStatus(
                link_id=payment.provider_link_id,
                status="paid",
                provider_payment_id="pay_9",
                payment_method="card",
                paid_at=NOW,
                provider="razorpay",
                acquirer_reference="RRN123",
                method_detail="Visa credit card ending 4242",
                event_id="evt_1",
                event_type="payment_link.paid",
                event_payload={"event": "payment_link.paid"},
            )
        )

        assert payment.acquirer_reference == "RRN123"
        assert payment.method_detail == "Visa credit card ending 4242"
        [entry] = self._logged(repos)
        assert (entry.provider_event_id, entry.outcome) == ("evt_1", "applied")  # type: ignore[attr-defined]
        assert entry.online_payment_id == payment.id  # type: ignore[attr-defined]
        assert entry.tenant_id == TENANT_ID  # type: ignore[attr-defined]
        assert entry.payload == {"event": "payment_link.paid"}  # type: ignore[attr-defined]
        repos["unit_of_work"].commit.assert_awaited_once()

    async def test_a_repeated_event_changes_and_logs_nothing(self) -> None:
        payment = _payment()
        repos = self._setup(payment)
        use_case = _webhook_use_case(repos)
        repos["event_repository"].exists = AsyncMock(return_value=True)

        result = await use_case.execute(
            PaymentLinkStatus(
                link_id=payment.provider_link_id,
                status="paid",
                provider_payment_id="pay_9",
                paid_at=NOW,
                event_id="evt_1",
            )
        )

        assert result is payment
        assert payment.status == "created"
        repos["event_repository"].record.assert_not_awaited()
        repos["unit_of_work"].commit.assert_not_awaited()

    async def test_a_failed_try_is_counted_and_the_link_stays_open(self) -> None:
        payment = _payment()
        repos = self._setup(payment)

        await _webhook_use_case(repos).execute(
            PaymentLinkStatus(
                link_id=payment.provider_link_id,
                status="created",
                failure=GatewayFailure(code="BAD", reason="Card declined", failed_at=NOW),
                event_id="evt_f",
                event_type="payment.failed",
            )
        )

        assert payment.status == "created"
        assert (payment.failed_attempts, payment.failure_reason) == (1, "Card declined")
        [entry] = self._logged(repos)
        assert entry.outcome == "applied"  # type: ignore[attr-defined]

    async def test_a_failed_try_that_does_not_name_the_link_is_found_by_our_id(self) -> None:
        payment = _payment()
        repos = self._setup(payment)

        await _webhook_use_case(repos).execute(
            PaymentLinkStatus(
                link_id="",
                status="created",
                notes={"online_payment_id": str(payment.id)},
                failure=GatewayFailure(code=None, reason="UPI timed out", failed_at=NOW),
                event_id="evt_f",
            )
        )

        repos["online_payment_repository"].get_by_id.assert_awaited_once_with(payment.id)
        assert payment.failed_attempts == 1

    async def test_a_late_failed_notice_after_payment_is_logged_but_changes_nothing(self) -> None:
        payment = _payment(status="paid")
        repos = self._setup(payment)

        await _webhook_use_case(repos).execute(
            PaymentLinkStatus(
                link_id=payment.provider_link_id,
                status="created",
                failure=GatewayFailure(code="X", reason="late", failed_at=NOW),
                event_id="evt_late",
            )
        )

        assert payment.status == "paid"
        assert payment.failed_attempts == 0
        [entry] = self._logged(repos)
        assert entry.outcome == "ignored"  # type: ignore[attr-defined]

    async def test_one_of_our_links_we_cannot_find_is_logged(self) -> None:
        repos = self._setup(None)

        result = await _webhook_use_case(repos).execute(
            PaymentLinkStatus(
                link_id="plink_lost",
                status="paid",
                notes={"tenant_id": str(TENANT_ID)},
                event_id="evt_lost",
            )
        )

        assert result is None
        [entry] = self._logged(repos)
        assert (entry.outcome, entry.online_payment_id) == ("unknown_link", None)  # type: ignore[attr-defined]
        repos["unit_of_work"].commit.assert_awaited_once()

    async def test_a_link_made_outside_the_platform_is_not_logged(self) -> None:
        repos = self._setup(None)

        await _webhook_use_case(repos).execute(
            PaymentLinkStatus(link_id="plink_theirs", status="paid", event_id="evt_other")
        )

        repos["event_repository"].record.assert_not_awaited()
        repos["unit_of_work"].commit.assert_not_awaited()

    async def test_a_status_with_no_event_behind_it_still_applies_and_logs_nothing(self) -> None:
        payment = _payment()
        repos = self._setup(payment)

        await _webhook_use_case(repos).execute(
            PaymentLinkStatus(
                link_id=payment.provider_link_id,
                status="paid",
                provider_payment_id="pay_9",
                paid_at=NOW,
            )
        )

        assert payment.status == "paid"
        repos["event_repository"].record.assert_not_awaited()
        repos["event_repository"].exists.assert_not_awaited()


class TestListOnlinePaymentEvents:
    """The gateway log of one payment (feature 88), behind `payments:audit`."""

    async def test_returns_the_log_of_a_payment_that_exists(self) -> None:
        payment = _payment()
        online_repo = MagicMock()
        online_repo.get_by_id = AsyncMock(return_value=payment)
        events = MagicMock()
        entries = [MagicMock(), MagicMock()]
        events.list_for_payment = AsyncMock(return_value=entries)
        use_case = ListOnlinePaymentEventsUseCase(
            online_payment_repository=online_repo, event_repository=events
        )

        result = await use_case.execute(ListOnlinePaymentEventsQuery(online_payment_id=payment.id))

        assert result == entries
        events.list_for_payment.assert_awaited_once_with(payment.id)

    async def test_a_payment_not_visible_to_the_agency_is_not_found_and_not_looked_up(
        self,
    ) -> None:
        online_repo = MagicMock()
        online_repo.get_by_id = AsyncMock(return_value=None)
        events = MagicMock()
        events.list_for_payment = AsyncMock()
        use_case = ListOnlinePaymentEventsUseCase(
            online_payment_repository=online_repo, event_repository=events
        )

        with pytest.raises(NotFoundError):
            await use_case.execute(ListOnlinePaymentEventsQuery(online_payment_id=uuid.uuid4()))

        events.list_for_payment.assert_not_awaited()


class TestPaymentResult:
    """The public page after paying (feature 88): detail only behind a valid
    signature, and the state shown is ours."""

    @staticmethod
    def _use_case(
        payment: OnlinePayment | None, gateway: _FakeGateway
    ) -> tuple[GetPaymentResultUseCase, dict[str, MagicMock]]:
        order = _order()
        order.order_number = "ORD-2026-0042"
        repos = _repos(order)
        repos["online_payment_repository"].get_by_id = AsyncMock(return_value=payment)
        use_case = GetPaymentResultUseCase(
            order_repository=repos["order_repository"],
            invoice_repository=repos["invoice_repository"],
            online_payment_repository=repos["online_payment_repository"],
            gateway=gateway,
            unit_of_work=repos["unit_of_work"],
        )
        return use_case, repos

    @staticmethod
    def _params(payment: OnlinePayment, *, status: str = "paid") -> RedirectParams:
        return RedirectParams(
            payment_id="pay_1",
            link_id=payment.provider_link_id,
            reference_id=str(payment.id),
            link_status=status,
            signature="sig",
        )

    async def test_a_paid_payment_shows_its_details(self) -> None:
        payment = _payment()
        payment.mark_paid(
            provider_payment_id="pay_1",
            payment_method="card",
            paid_at=NOW,
            method_detail="Visa credit card ending 4242",
        )
        use_case, repos = self._use_case(payment, _FakeGateway())

        result = await use_case.execute(payment.id, self._params(payment))

        assert result.state == "paid"
        assert result.order_id == payment.order_id
        assert (result.order_number, result.amount, result.currency) == (
            "ORD-2026-0042",
            Decimal("500.00"),
            "INR",
        )
        assert (result.payment_id, result.method) == ("pay_1", "Visa credit card ending 4242")
        assert result.retry_url is None
        repos["unit_of_work"].commit.assert_not_awaited()

    async def test_nothing_is_shown_without_a_valid_signature(self) -> None:
        payment = _payment(status="paid")
        gateway = _FakeGateway()
        gateway.redirect_valid = False
        use_case, _ = self._use_case(payment, gateway)

        result = await use_case.execute(payment.id, self._params(payment))

        assert result.state == "unverified"
        assert (result.order_number, result.order_id, result.amount, result.payment_id) == (
            None,
            None,
            None,
            None,
        )

    async def test_ids_that_do_not_belong_together_show_nothing(self) -> None:
        payment = _payment(status="paid")
        use_case, _ = self._use_case(payment, _FakeGateway())
        other_link = RedirectParams("pay_1", "plink_other", str(payment.id), "paid", "sig")
        other_ref = RedirectParams(
            "pay_1", payment.provider_link_id, str(uuid.uuid4()), "paid", "sig"
        )

        assert (await use_case.execute(payment.id, other_link)).state == "unverified"
        assert (await use_case.execute(payment.id, other_ref)).state == "unverified"

    async def test_an_unknown_payment_shows_nothing(self) -> None:
        use_case, _ = self._use_case(None, _FakeGateway())
        params = RedirectParams("pay_1", "plink_x", str(uuid.uuid4()), "paid", "sig")
        assert (await use_case.execute(uuid.uuid4(), params)).state == "unverified"

    async def test_a_payment_we_have_not_heard_about_is_confirmed_with_the_gateway(self) -> None:
        payment = _payment()
        gateway = _FakeGateway()
        gateway.status = PaymentLinkStatus(
            link_id=payment.provider_link_id,
            status="paid",
            provider_payment_id="pay_1",
            payment_method="upi",
            paid_at=NOW,
        )
        use_case, repos = self._use_case(payment, gateway)

        result = await use_case.execute(payment.id, self._params(payment))

        assert result.state == "paid"
        assert payment.status == "paid"
        repos["unit_of_work"].commit.assert_awaited_once()

    async def test_the_page_says_confirming_when_the_gateway_cannot_be_reached(self) -> None:
        payment = _payment()
        gateway = _FakeGateway()
        gateway.unreachable = True
        use_case, repos = self._use_case(payment, gateway)

        result = await use_case.execute(payment.id, self._params(payment))

        assert result.state == "confirming"
        assert payment.status == "created"
        repos["unit_of_work"].commit.assert_not_awaited()

    async def test_the_address_alone_never_marks_a_payment_paid(self) -> None:
        payment = _payment()
        use_case, _ = self._use_case(payment, _FakeGateway())  # gateway still says "created"

        result = await use_case.execute(payment.id, self._params(payment, status="paid"))

        assert result.state == "confirming"
        assert payment.status == "created"
        assert result.payment_id is None

    async def test_an_unpaid_return_offers_to_try_again_with_the_last_reason(self) -> None:
        payment = _payment(expires_at=datetime.now(UTC) + timedelta(days=1))
        payment.record_failed_attempt(code="X", reason="Card declined", failed_at=NOW)
        use_case, _ = self._use_case(payment, _FakeGateway())

        result = await use_case.execute(payment.id, self._params(payment, status="created"))

        assert result.state == "not_completed"
        assert result.failure_reason == "Card declined"
        assert result.retry_url == "https://rzp.io/i/abc"

    async def test_an_expired_link_offers_no_retry(self) -> None:
        payment = _payment(status="expired")
        use_case, _ = self._use_case(payment, _FakeGateway())

        result = await use_case.execute(payment.id, self._params(payment, status="expired"))

        assert result.state == "not_completed"
        assert result.retry_url is None
        assert result.failure_reason is None


# ---------------------------------------------------------------------------
# Razorpay adapter
# ---------------------------------------------------------------------------

WEBHOOK_SECRET = "whsec_test"


def _gateway(handler: httpx.MockTransport | None = None) -> RazorpayPaymentGateway:
    return RazorpayPaymentGateway(
        key_id="rzp_test_key",
        key_secret="secret",
        webhook_secret=WEBHOOK_SECRET,
        api_base_url="https://api.razorpay.com/v1",
        callback_url="",
        timeout_seconds=5,
        transport=handler,
    )


def _sign(body: bytes) -> str:
    return hmac.new(WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()


class TestRazorpayAdapter:
    def test_to_paise(self) -> None:
        assert to_paise(Decimal("945.00")) == 94500
        assert to_paise(Decimal("0.01")) == 1

    async def test_create_payment_link_payload(self) -> None:
        seen: dict[str, object] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["path"] = request.url.path
            seen["auth"] = request.headers["Authorization"]
            seen["body"] = json.loads(request.content)
            return httpx.Response(
                200, json={"id": "plink_1", "short_url": "https://rzp.io/i/1", "status": "created"}
            )

        link = await _gateway(httpx.MockTransport(handler)).create_payment_link(
            PaymentLinkRequest(
                amount=Decimal("945.00"),
                currency="INR",
                reference_id="ref-1",
                description="LPG order ORD-1",
                notes={"tenant_id": "t"},
                customer_phone="+919800000000",
                expires_at=NOW,
            )
        )

        assert link == PaymentLink(link_id="plink_1", short_url="https://rzp.io/i/1")
        assert seen["path"] == "/v1/payment_links"
        assert str(seen["auth"]).startswith("Basic ")
        body = seen["body"]
        assert isinstance(body, dict)
        assert body["amount"] == 94500
        assert body["accept_partial"] is False
        assert body["notify"] == {"sms": False, "email": False}
        assert body["customer"] == {"contact": "+919800000000"}
        assert body["expire_by"] == int(NOW.timestamp())

    async def test_the_return_address_is_sent_only_when_there_is_one(self) -> None:
        bodies: list[dict[str, object]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            bodies.append(json.loads(request.content))
            return httpx.Response(200, json={"id": "plink_1", "short_url": "https://rzp.io/i/1"})

        request = PaymentLinkRequest(
            amount=Decimal("945.00"),
            currency="INR",
            reference_id="ref-1",
            description="LPG order ORD-1",
            notes={},
        )
        for callback in ("https://agency.example.com/payment-result", ""):
            gateway = RazorpayPaymentGateway(
                key_id="rzp_test_key",
                key_secret="secret",
                webhook_secret=WEBHOOK_SECRET,
                api_base_url="https://api.razorpay.com/v1",
                callback_url=callback,
                timeout_seconds=5,
                transport=httpx.MockTransport(handler),
            )
            await gateway.create_payment_link(request)

        assert bodies[0]["callback_url"] == "https://agency.example.com/payment-result"
        assert bodies[0]["callback_method"] == "get"
        assert "callback_url" not in bodies[1]
        assert "callback_method" not in bodies[1]

    def test_both_ways_of_building_a_gateway_use_the_derived_return_address(self) -> None:
        settings = Settings(
            _env_file=None,
            payments_provider="razorpay",
            dashboard_url="https://agency.example.com",
        )
        platform = get_payment_gateway(settings)
        agency = gateway_from_credentials(
            settings,
            StoredPaymentCredentials(
                tenant_id=TENANT_ID,
                key_id="rzp_test_key",
                key_secret="secret",
                webhook_secret=None,
                webhook_token="tok",
                updated_at=NOW,
                updated_by=uuid.uuid4(),
            ),
        )
        for gateway in (platform, agency):
            assert isinstance(gateway, RazorpayPaymentGateway)
            assert gateway._callback_url == "https://agency.example.com/payment-result"

    async def test_gateway_error_is_raised_as_payment_gateway_error(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(401, json={"error": {"description": "Authentication failed"}})

        with pytest.raises(PaymentGatewayError):
            await _gateway(httpx.MockTransport(handler)).fetch_payment_link("plink_1")

    async def test_fetch_paid_link(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "id": "plink_1",
                    "status": "paid",
                    "notes": {"tenant_id": "t"},
                    "payments": [
                        {"payment_id": "pay_1", "status": "captured", "created_at": 1760000000}
                    ],
                },
            )

        status = await _gateway(httpx.MockTransport(handler)).fetch_payment_link("plink_1")
        assert status.status == "paid"
        assert status.provider_payment_id == "pay_1"
        assert status.notes == {"tenant_id": "t"}

    def test_redirect_is_verified_with_the_key_secret(self) -> None:
        params = RedirectParams("pay_1", "plink_1", "ref-1", "paid", "")
        message = "plink_1|ref-1|paid|pay_1"
        good = hmac.new(b"secret", message.encode(), hashlib.sha256).hexdigest()
        assert _gateway().verify_redirect(replace(params, signature=good))

    def test_redirect_signed_with_the_webhook_secret_is_refused(self) -> None:
        params = RedirectParams("pay_1", "plink_1", "ref-1", "paid", "")
        message = "plink_1|ref-1|paid|pay_1"
        wrong = hmac.new(WEBHOOK_SECRET.encode(), message.encode(), hashlib.sha256).hexdigest()
        assert not _gateway().verify_redirect(replace(params, signature=wrong))

    def test_redirect_with_any_changed_value_or_no_signature_is_refused(self) -> None:
        message = "plink_1|ref-1|paid|pay_1"
        good = hmac.new(b"secret", message.encode(), hashlib.sha256).hexdigest()
        gateway = _gateway()
        for pay, link, ref, status, signature in (
            ("pay_2", "plink_1", "ref-1", "paid", good),
            ("pay_1", "plink_1", "ref-1", "created", good),
            ("pay_1", "plink_1", "ref-1", "paid", ""),
            ("pay_1", "plink_1", "ref-1", "paid", "zz"),
        ):
            assert not gateway.verify_redirect(RedirectParams(pay, link, ref, status, signature))

    def test_webhook_signature_is_required(self) -> None:
        body = b'{"event": "payment_link.paid"}'
        with pytest.raises(InvalidWebhookSignatureError):
            _gateway().parse_webhook(body, None)
        with pytest.raises(InvalidWebhookSignatureError):
            _gateway().parse_webhook(body, "deadbeef")

    def test_webhook_paid_event_is_normalised(self) -> None:
        body = json.dumps(
            {
                "event": "payment_link.paid",
                "payload": {
                    "payment_link": {
                        "entity": {"id": "plink_1", "status": "paid", "notes": {"tenant_id": "t"}}
                    },
                    "payment": {
                        "entity": {"id": "pay_1", "method": "upi", "created_at": 1760000000}
                    },
                },
            }
        ).encode()
        status = _gateway().parse_webhook(body, _sign(body))
        assert status is not None
        assert (status.link_id, status.status, status.payment_method) == ("plink_1", "paid", "upi")
        assert status.provider_payment_id == "pay_1"
        assert status.notes["tenant_id"] == "t"

    def test_paid_event_carries_the_details_and_a_minimised_copy(self) -> None:
        body = json.dumps(
            {
                "event": "payment_link.paid",
                "payload": {
                    "payment_link": {
                        "entity": {"id": "plink_1", "status": "paid", "notes": {"tenant_id": "t"}}
                    },
                    "payment": {
                        "entity": {
                            "id": "pay_1",
                            "method": "card",
                            "created_at": 1760000000,
                            "email": "a@example.com",
                            "contact": "+919800000000",
                            "card": {"network": "Visa", "type": "credit", "last4": "4242"},
                            "acquirer_data": {"rrn": "RRN123"},
                        }
                    },
                },
            }
        ).encode()
        status = _gateway().parse_webhook(body, _sign(body), "evt_header")
        assert status is not None
        assert status.provider == "razorpay"
        assert status.event_id == "evt_header"
        assert status.event_type == "payment_link.paid"
        assert status.acquirer_reference == "RRN123"
        assert status.method_detail == "Visa credit card ending 4242"
        assert "a@example.com" not in repr(status.event_payload)
        assert "+919800000000" not in repr(status.event_payload)

    def test_without_an_event_header_the_body_hash_stands_in(self) -> None:
        body = json.dumps(
            {
                "event": "payment_link.expired",
                "payload": {"payment_link": {"entity": {"id": "plink_1", "status": "expired"}}},
            }
        ).encode()
        first = _gateway().parse_webhook(body, _sign(body))
        again = _gateway().parse_webhook(body, _sign(body))
        assert first is not None
        assert again is not None
        assert first.event_id == hashlib.sha256(body).hexdigest() == again.event_id

    def test_failed_event_names_the_link_when_razorpay_does(self) -> None:
        body = json.dumps(
            {
                "event": "payment.failed",
                "payload": {
                    "payment_link": {
                        "entity": {
                            "id": "plink_1",
                            "status": "created",
                            "notes": {"tenant_id": "t"},
                        }
                    },
                    "payment": {
                        "entity": {
                            "id": "pay_f",
                            "method": "card",
                            "created_at": 1760000000,
                            "error_code": "BAD_REQUEST_ERROR",
                            "error_description": "Card declined by the bank",
                        }
                    },
                },
            }
        ).encode()
        status = _gateway().parse_webhook(body, _sign(body), "evt_f")
        assert status is not None
        assert (status.link_id, status.status) == ("plink_1", "created")
        assert status.failure is not None
        assert (status.failure.code, status.failure.reason) == (
            "BAD_REQUEST_ERROR",
            "Card declined by the bank",
        )

    def test_failed_event_without_the_link_is_found_by_our_notes(self) -> None:
        body = json.dumps(
            {
                "event": "payment.failed",
                "payload": {
                    "payment": {
                        "entity": {
                            "id": "pay_f",
                            "notes": {"tenant_id": "t", "online_payment_id": "op-1"},
                            "error_description": "UPI timed out",
                        }
                    }
                },
            }
        ).encode()
        status = _gateway().parse_webhook(body, _sign(body), "evt_f")
        assert status is not None
        assert status.link_id == ""
        assert status.notes["online_payment_id"] == "op-1"

    def test_failed_event_we_cannot_tie_to_a_payment_is_ignored(self) -> None:
        body = b'{"event": "payment.failed", "payload": {"payment": {"entity": {"id": "pay_f"}}}}'
        assert _gateway().parse_webhook(body, _sign(body)) is None

    def test_a_signed_notice_with_an_odd_shape_never_raises(self) -> None:
        body = b'{"event": "payment_link.paid", "payload": {"payment_link": "nope", "payment": []}}'
        assert _gateway().parse_webhook(body, _sign(body)) is None

    def test_unhandled_event_is_ignored_after_verification(self) -> None:
        body = b'{"event": "payment.authorized", "payload": {}}'
        assert _gateway().parse_webhook(body, _sign(body)) is None
