"""Online payment use cases (ADR-053).

`CreateOrderPaymentLinkUseCase` is the one entry point every channel shares
— the Customer App, staff on the dashboard, and the WhatsApp assistant —
so the amount rule lives in exactly one place:

- the order already has an invoice -> the invoice's outstanding balance;
- otherwise (a prepayment, `payment-flow.md` Path A) -> the confirmed
  order's total — price x quantity plus GST at each cylinder type's current
  rate (the default), or just price x quantity when the tenant's prices
  include GST — computed exactly the
  way `GenerateInvoiceForOrderUseCase` will compute the invoice, minus
  anything already paid online for the order.

The gateway's confirmation reaches us by webhook (`HandlePaymentWebhookUseCase`)
or, when no webhook URL is reachable (local dev) or one was missed, by an
explicit `RefreshOnlinePaymentUseCase` that asks the gateway directly. Both
funnel through `_apply_gateway_status`, so they cannot disagree.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING

from lpg.application.accounting.gst import (
    GstClass,
    resolve_gst_classes,
    resolve_prices_include_gst,
)
from lpg.application.accounting.payment_gateway import (
    PaymentGatewayError,
    PaymentLinkRequest,
    PaymentLinkStatus,
    RedirectParams,
)
from lpg.application.accounting.ports import GatewayEventEntry
from lpg.application.accounting.use_cases import apply_online_payments_to_invoice
from lpg.application.common.cqrs import Command, Query
from lpg.application.common.errors import (
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
)
from lpg.config.logging import get_logger
from lpg.domain.accounting.online_payment import OnlinePayment
from lpg.domain.common.gst import compute_line_tax, to_cents

if TYPE_CHECKING:
    from lpg.application.accounting.payment_gateway import PaymentGateway
    from lpg.application.accounting.ports import (
        InvoiceRepository,
        OnlinePaymentEventRepository,
        OnlinePaymentRepository,
    )
    from lpg.application.common.ports import UnitOfWork
    from lpg.application.customer.ports import CustomerRepository
    from lpg.application.order.ports import OrderRepository
    from lpg.application.tenant.ports import (
        CylinderTypeRepository,
        TenantConfigurationRepository,
    )
    from lpg.domain.order.order import Order

_logger = get_logger(__name__)

_CENT = Decimal("0.01")

#: Before delivery, an order can be prepaid once its price is fixed
#: (`confirm()` snapshots unit prices) and while it is still on its way.
_PREPAYABLE_STATUSES: frozenset[str] = frozenset(
    {"confirmed", "assigned", "ready_for_dispatch", "out_for_delivery", "failed_delivery"}
)


@dataclass(frozen=True, slots=True)
class OrderPaymentScope:
    """Row scoping for the caller, same rule as the order endpoints: a
    scoped caller asking about an order outside its scope gets 404, never
    403 (OWASP API1).
    """

    customer_id: uuid.UUID | None = None
    branch_id: uuid.UUID | None = None

    def allows(self, order: Order) -> bool:
        if self.customer_id is not None and order.customer_id != self.customer_id:
            return False
        return not (self.branch_id is not None and order.branch_id != self.branch_id)


@dataclass(frozen=True, slots=True)
class CreateOrderPaymentLinkCommand(Command):
    tenant_id: uuid.UUID
    order_id: uuid.UUID
    requested_by: uuid.UUID
    scope: OrderPaymentScope = OrderPaymentScope()


@dataclass(frozen=True, slots=True)
class ListOrderOnlinePaymentsQuery(Query):
    order_id: uuid.UUID
    scope: OrderPaymentScope = OrderPaymentScope()


@dataclass(frozen=True, slots=True)
class ListOnlinePaymentEventsQuery(Query):
    online_payment_id: uuid.UUID


@dataclass(frozen=True, slots=True)
class RefreshOnlinePaymentCommand(Command):
    tenant_id: uuid.UUID
    online_payment_id: uuid.UUID
    scope: OrderPaymentScope = OrderPaymentScope()


async def _get_scoped_order(
    order_repository: OrderRepository, order_id: uuid.UUID, scope: OrderPaymentScope
) -> Order:
    order = await order_repository.get_by_id(order_id)
    if order is None or not scope.allows(order):
        msg = "Order not found."
        raise NotFoundError(msg, order_id=str(order_id))
    return order


def _prepayment_total(
    order: Order, gst_classes: dict[uuid.UUID, GstClass], *, prices_include_gst: bool
) -> Decimal:
    """Mirror of `GenerateInvoiceForOrderUseCase`'s line arithmetic (each
    line at its own cylinder type's rate), on the ordered (not yet
    delivered) quantities. GST-inclusive prices are already the total.
    """
    total = Decimal("0")
    for line in order.lines:
        subtotal = to_cents((line.unit_price or Decimal("0")) * line.quantity_ordered)
        if prices_include_gst:
            total += subtotal
            continue
        total += subtotal + compute_line_tax(
            subtotal, gst_classes[line.cylinder_type_id].rate_percent
        )
    return total.quantize(_CENT, rounding=ROUND_HALF_UP)


async def _apply_gateway_status(
    *,
    online_payment: OnlinePayment,
    status: PaymentLinkStatus,
    invoice_repository: InvoiceRepository,
    online_payment_repository: OnlinePaymentRepository,
) -> None:
    """Bring `online_payment` in line with the gateway, then — if it is paid
    and the order already has an invoice — apply it there. Idempotent:
    re-delivering the same status changes nothing.
    """
    if status.status == "paid":
        online_payment.mark_paid(
            provider_payment_id=status.provider_payment_id or "",
            payment_method=status.payment_method,
            paid_at=status.paid_at or datetime.now(UTC),
            acquirer_reference=status.acquirer_reference,
            method_detail=status.method_detail,
        )
    elif status.status in ("expired", "cancelled"):
        online_payment.mark_closed(status.status)
    if status.failure is not None:
        online_payment.record_failed_attempt(
            code=status.failure.code,
            reason=status.failure.reason,
            failed_at=status.failure.failed_at,
        )

    if online_payment.status == "paid" and not online_payment.is_applied:
        invoice = await invoice_repository.get_by_order_id(
            online_payment.tenant_id, online_payment.order_id, for_update=True
        )
        if invoice is not None and apply_online_payments_to_invoice(invoice, [online_payment]):
            await invoice_repository.save(invoice)

    await online_payment_repository.save(online_payment)


class CreateOrderPaymentLinkUseCase:
    """Create (or reuse) a hosted payment link for whatever is still owed
    on an order.
    """

    def __init__(
        self,
        *,
        order_repository: OrderRepository,
        invoice_repository: InvoiceRepository,
        online_payment_repository: OnlinePaymentRepository,
        customer_repository: CustomerRepository,
        tenant_config_repository: TenantConfigurationRepository,
        cylinder_type_repository: CylinderTypeRepository,
        gateway: PaymentGateway,
        unit_of_work: UnitOfWork,
        link_ttl: timedelta,
        currency: str = "INR",
    ) -> None:
        self._order_repository = order_repository
        self._invoice_repository = invoice_repository
        self._online_payment_repository = online_payment_repository
        self._customer_repository = customer_repository
        self._tenant_config_repository = tenant_config_repository
        self._cylinder_type_repository = cylinder_type_repository
        self._gateway = gateway
        self._unit_of_work = unit_of_work
        self._link_ttl = link_ttl
        self._currency = currency

    async def quote(self, command: CreateOrderPaymentLinkCommand) -> tuple[Order, Decimal]:
        """What is still owed on the order, by the same rule a payment link
        uses. Creates nothing; also serves the UPI QR (ADR-066).
        """
        order = await _get_scoped_order(self._order_repository, command.order_id, command.scope)
        existing = await self._online_payment_repository.list_for_order(order.id)
        _, amount = await self._amount_due(command.tenant_id, order, existing, datetime.now(UTC))
        return order, amount

    async def execute(self, command: CreateOrderPaymentLinkCommand) -> OnlinePayment:
        if not self._gateway.is_configured:
            msg = "Online payments are not configured for this environment."
            raise ServiceUnavailableError(msg)

        order = await _get_scoped_order(self._order_repository, command.order_id, command.scope)
        now = datetime.now(UTC)
        existing = await self._online_payment_repository.list_for_order(order.id)
        invoice_id, amount = await self._amount_due(command.tenant_id, order, existing, now)

        for candidate in existing:
            if candidate.is_reusable(amount=amount, now=now):
                return candidate

        customer = await self._customer_repository.get_by_id(order.customer_id)
        online_payment_id = self._online_payment_repository.next_id()
        expires_at = now + self._link_ttl
        label = order.order_number or str(order.id)
        try:
            link = await self._gateway.create_payment_link(
                PaymentLinkRequest(
                    amount=amount,
                    currency=self._currency,
                    reference_id=str(online_payment_id),
                    description=f"LPG order {label}",
                    notes={
                        "tenant_id": str(command.tenant_id),
                        "online_payment_id": str(online_payment_id),
                        "order_id": str(order.id),
                    },
                    customer_name=customer.full_name if customer else None,
                    customer_phone=customer.phone_number if customer else None,
                    customer_email=customer.email if customer else None,
                    expires_at=expires_at,
                )
            )
        except PaymentGatewayError as exc:
            _logger.warning("payment_link_create_failed", order_id=str(order.id), error=str(exc))
            msg = "The payment gateway could not create a payment link. Please try again."
            raise ServiceUnavailableError(msg) from exc

        online_payment = OnlinePayment.create(
            online_payment_id=online_payment_id,
            tenant_id=command.tenant_id,
            order_id=order.id,
            customer_id=order.customer_id,
            invoice_id=invoice_id,
            amount=amount,
            currency=self._currency,
            provider=self._gateway.provider,
            provider_link_id=link.link_id,
            short_url=link.short_url,
            created_by=command.requested_by,
            created_at=now,
            expires_at=expires_at,
        )
        await self._online_payment_repository.add(online_payment)
        await self._unit_of_work.commit()
        _logger.info(
            "payment_link_created",
            online_payment_id=str(online_payment.id),
            order_id=str(order.id),
            amount=str(amount),
        )
        return online_payment

    async def _amount_due(
        self,
        tenant_id: uuid.UUID,
        order: Order,
        existing: list[OnlinePayment],
        now: datetime,
    ) -> tuple[uuid.UUID | None, Decimal]:
        invoice = await self._invoice_repository.get_by_order_id(tenant_id, order.id)
        if invoice is not None:
            if invoice.status not in ("issued", "partially_paid"):
                # Paid, cancelled or refunded: nothing is owed on it.
                msg = f"Nothing is due on this order; its invoice is {invoice.status}."
                raise ConflictError(msg, order_id=str(order.id), invoice_status=invoice.status)
            # Paid-but-unapplied gateway money counts too: it is about to
            # land on this invoice and must not be asked for twice.
            pending = sum(
                (p.amount for p in existing if p.status == "paid" and not p.is_applied),
                Decimal("0"),
            )
            due = (invoice.total_amount - invoice.amount_paid - pending).quantize(
                _CENT, rounding=ROUND_HALF_UP
            )
            invoice_id: uuid.UUID | None = invoice.id
        else:
            if order.status not in _PREPAYABLE_STATUSES:
                msg = f"An order in status '{order.status}' cannot be paid online yet."
                raise ConflictError(msg, order_id=str(order.id), status=order.status)
            # Raises `GstNotConfiguredError` rather than asking for a
            # GST-less amount the invoice will later disagree with.
            gst_classes = await resolve_gst_classes(
                cylinder_type_repository=self._cylinder_type_repository,
                tenant_config_repository=self._tenant_config_repository,
                tenant_id=tenant_id,
                cylinder_type_ids=[line.cylinder_type_id for line in order.lines],
                at=now,
            )
            paid = sum((p.amount for p in existing if p.status == "paid"), Decimal("0"))
            inclusive = await resolve_prices_include_gst(
                self._tenant_config_repository, tenant_id, now
            )
            due = _prepayment_total(order, gst_classes, prices_include_gst=inclusive) - paid
            invoice_id = None

        if due <= Decimal("0"):
            msg = "Nothing is due on this order."
            raise ConflictError(msg, order_id=str(order.id))
        return invoice_id, due


class ListOrderOnlinePaymentsUseCase:
    def __init__(
        self,
        *,
        order_repository: OrderRepository,
        online_payment_repository: OnlinePaymentRepository,
    ) -> None:
        self._order_repository = order_repository
        self._online_payment_repository = online_payment_repository

    async def execute(self, query: ListOrderOnlinePaymentsQuery) -> list[OnlinePayment]:
        order = await _get_scoped_order(self._order_repository, query.order_id, query.scope)
        return await self._online_payment_repository.list_for_order(order.id)


class ListOnlinePaymentEventsUseCase:
    """What the gateway sent about one payment, oldest first: the audit view
    behind `payments:audit` (feature 88).
    """

    def __init__(
        self,
        *,
        online_payment_repository: OnlinePaymentRepository,
        event_repository: OnlinePaymentEventRepository,
    ) -> None:
        self._online_payment_repository = online_payment_repository
        self._event_repository = event_repository

    async def execute(self, query: ListOnlinePaymentEventsQuery) -> list[GatewayEventEntry]:
        online_payment = await self._online_payment_repository.get_by_id(query.online_payment_id)
        if online_payment is None:
            msg = f"No online payment visible with id {query.online_payment_id}."
            raise NotFoundError(msg, online_payment_id=str(query.online_payment_id))
        return await self._event_repository.list_for_payment(online_payment.id)


class RefreshOnlinePaymentUseCase:
    """Ask the gateway for a link's current status and apply it."""

    def __init__(
        self,
        *,
        order_repository: OrderRepository,
        invoice_repository: InvoiceRepository,
        online_payment_repository: OnlinePaymentRepository,
        gateway: PaymentGateway,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._order_repository = order_repository
        self._invoice_repository = invoice_repository
        self._online_payment_repository = online_payment_repository
        self._gateway = gateway
        self._unit_of_work = unit_of_work

    async def execute(self, command: RefreshOnlinePaymentCommand) -> OnlinePayment:
        online_payment = await self._online_payment_repository.get_by_id(command.online_payment_id)
        if online_payment is None:
            msg = f"No online payment visible with id {command.online_payment_id}."
            raise NotFoundError(msg, online_payment_id=str(command.online_payment_id))
        # Visibility follows the order, so scope is checked against it.
        await _get_scoped_order(self._order_repository, online_payment.order_id, command.scope)

        needs_gateway = online_payment.status == "created"
        if needs_gateway:
            if not self._gateway.is_configured:
                msg = "Online payments are not configured for this environment."
                raise ServiceUnavailableError(msg)
            try:
                status = await self._gateway.fetch_payment_link(online_payment.provider_link_id)
            except PaymentGatewayError as exc:
                msg = "The payment gateway could not be reached. Please try again."
                raise ServiceUnavailableError(msg) from exc
        else:
            # Already settled locally — still retry the invoice application,
            # which a webhook racing invoice generation can leave undone.
            status = PaymentLinkStatus(
                link_id=online_payment.provider_link_id, status=online_payment.status
            )

        await _apply_gateway_status(
            online_payment=online_payment,
            status=status,
            invoice_repository=self._invoice_repository,
            online_payment_repository=self._online_payment_repository,
        )
        await self._unit_of_work.commit()
        return online_payment


@dataclass(frozen=True, slots=True)
class PaymentResult:
    """What the public page shown after paying may say (feature 88).

    `state` is one of `paid`, `confirming` (the customer paid and we are
    still waiting to hear), `not_completed`, or `unverified` (the return
    address did not check out: every other field is then empty, so the
    answer gives away nothing about which payments exist).
    """

    state: str
    order_number: str | None = None
    order_id: uuid.UUID | None = None
    amount: Decimal | None = None
    currency: str | None = None
    payment_id: str | None = None
    method: str | None = None
    paid_at: datetime | None = None
    failure_reason: str | None = None
    retry_url: str | None = None


UNVERIFIED_RESULT = PaymentResult(state="unverified")


class GetPaymentResultUseCase:
    """Answer the public page a customer lands on after the hosted payment.

    The address carries the gateway's own signature over the payment; it is
    the only thing that lets this answer show any detail. The state shown is
    **ours**: while our record still says the link is open we ask the gateway
    directly (the webhook may not have arrived yet), so the redirect decides
    what the customer sees, never whether money moved.
    """

    def __init__(
        self,
        *,
        order_repository: OrderRepository,
        invoice_repository: InvoiceRepository,
        online_payment_repository: OnlinePaymentRepository,
        gateway: PaymentGateway,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._order_repository = order_repository
        self._invoice_repository = invoice_repository
        self._online_payment_repository = online_payment_repository
        self._gateway = gateway
        self._unit_of_work = unit_of_work

    async def execute(self, online_payment_id: uuid.UUID, params: RedirectParams) -> PaymentResult:
        online_payment = await self._online_payment_repository.get_by_id(online_payment_id)
        if (
            online_payment is None
            or params.reference_id != str(online_payment.id)
            or params.link_id != online_payment.provider_link_id
            or not self._gateway.verify_redirect(params)
        ):
            return UNVERIFIED_RESULT

        # Read the order before any commit: the tenant is set per transaction,
        # so once `_catch_up` commits, a further query is outside the agency
        # and row-level security (rightly) hides the order.
        order = await self._order_repository.get_by_id(online_payment.order_id)
        if online_payment.status == "created" and self._gateway.is_configured:
            await self._catch_up(online_payment)

        return self._result(
            online_payment,
            order_number=None if order is None else order.order_number,
            redirect_status=params.link_status,
        )

    async def _catch_up(self, online_payment: OnlinePayment) -> None:
        """Ask the gateway where the link stands; a failed ask just leaves
        the page saying we are still confirming.
        """
        try:
            status = await self._gateway.fetch_payment_link(online_payment.provider_link_id)
        except PaymentGatewayError:
            _logger.warning(
                "payment_result_gateway_unreachable", online_payment_id=str(online_payment.id)
            )
            return
        await _apply_gateway_status(
            online_payment=online_payment,
            status=status,
            invoice_repository=self._invoice_repository,
            online_payment_repository=self._online_payment_repository,
        )
        await self._unit_of_work.commit()

    @staticmethod
    def _result(
        online_payment: OnlinePayment, *, order_number: str | None, redirect_status: str
    ) -> PaymentResult:
        base = PaymentResult(
            state="not_completed",
            order_number=order_number,
            order_id=online_payment.order_id,
            amount=online_payment.amount,
            currency=online_payment.currency,
        )
        if online_payment.status == "paid":
            return replace(
                base,
                state="paid",
                payment_id=online_payment.provider_payment_id,
                method=online_payment.method_detail or online_payment.payment_method,
                paid_at=online_payment.paid_at,
            )
        link_open = online_payment.status == "created" and (
            online_payment.expires_at is None or online_payment.expires_at > datetime.now(UTC)
        )
        if link_open and redirect_status == "paid":
            return replace(base, state="confirming")
        return replace(
            base,
            failure_reason=online_payment.failure_reason
            if online_payment.failed_attempts
            else None,
            retry_url=online_payment.short_url if link_open else None,
        )


class SimulateOnlinePaymentPaidUseCase:
    """Demo and test only: mark a payment link of the mock gateway paid, by
    the same path a verified gateway webhook takes.
    """

    def __init__(
        self,
        *,
        order_repository: OrderRepository,
        invoice_repository: InvoiceRepository,
        online_payment_repository: OnlinePaymentRepository,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._order_repository = order_repository
        self._invoice_repository = invoice_repository
        self._online_payment_repository = online_payment_repository
        self._unit_of_work = unit_of_work

    async def execute(self, command: RefreshOnlinePaymentCommand) -> OnlinePayment:
        online_payment = await self._online_payment_repository.get_by_id(command.online_payment_id)
        if online_payment is None:
            msg = f"No online payment visible with id {command.online_payment_id}."
            raise NotFoundError(msg, online_payment_id=str(command.online_payment_id))
        await _get_scoped_order(self._order_repository, online_payment.order_id, command.scope)
        if online_payment.provider != "mock":
            msg = "Only payments made through the demo gateway can be simulated."
            raise ConflictError(msg)
        await _apply_gateway_status(
            online_payment=online_payment,
            status=PaymentLinkStatus(
                link_id=online_payment.provider_link_id,
                status="paid",
                provider_payment_id=f"mockpay_{online_payment.id.hex[:12]}",
                payment_method="upi",
                paid_at=datetime.now(UTC),
            ),
            invoice_repository=self._invoice_repository,
            online_payment_repository=self._online_payment_repository,
        )
        await self._unit_of_work.commit()
        return online_payment


class HandlePaymentWebhookUseCase:
    """Apply a verified, tenant-resolved gateway event. The router has
    already checked the signature and opened a session scoped to the tenant
    named in the event's notes; RLS then guarantees the lookup below only
    ever sees that tenant's rows.
    """

    def __init__(
        self,
        *,
        tenant_id: uuid.UUID,
        invoice_repository: InvoiceRepository,
        online_payment_repository: OnlinePaymentRepository,
        event_repository: OnlinePaymentEventRepository,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._tenant_id = tenant_id
        self._invoice_repository = invoice_repository
        self._online_payment_repository = online_payment_repository
        self._event_repository = event_repository
        self._unit_of_work = unit_of_work

    async def _find(self, status: PaymentLinkStatus) -> OnlinePayment | None:
        """The payment a notice is about: by the gateway's link id, or, for a
        failed try that does not name the link, by the id we put in its notes.
        """
        if status.link_id:
            return await self._online_payment_repository.get_by_provider_link_id(status.link_id)
        try:
            payment_id = uuid.UUID(status.notes.get("online_payment_id", ""))
        except ValueError:
            return None
        return await self._online_payment_repository.get_by_id(payment_id)

    async def _log(
        self,
        status: PaymentLinkStatus,
        *,
        online_payment: OnlinePayment | None,
        outcome: str,
    ) -> None:
        if status.event_id is None:
            return
        await self._event_repository.record(
            GatewayEventEntry(
                entry_id=uuid.uuid4(),
                tenant_id=self._tenant_id,
                online_payment_id=None if online_payment is None else online_payment.id,
                provider=status.provider or "razorpay",
                provider_event_id=status.event_id,
                event_type=status.event_type or "unknown",
                outcome=outcome,
                payload=status.event_payload,
                received_at=datetime.now(UTC),
            )
        )

    async def execute(self, status: PaymentLinkStatus) -> OnlinePayment | None:
        online_payment = await self._find(status)
        if online_payment is None:
            _logger.warning("payment_webhook_unknown_link", link_id=status.link_id)
            # Log it only when the notice says it is one of this agency's own
            # links (a payment we lost track of); a link made outside the
            # platform, on the agency's own Razorpay account, is not ours to keep.
            if status.notes.get("tenant_id") == str(self._tenant_id):
                await self._log(status, online_payment=None, outcome="unknown_link")
                await self._unit_of_work.commit()
            return None
        # The payment row is locked by now, so two deliveries of one event
        # reach this check one after the other, never together.
        if status.event_id is not None and await self._event_repository.exists(
            status.provider or online_payment.provider, status.event_id
        ):
            _logger.info("payment_webhook_repeat", online_payment_id=str(online_payment.id))
            return online_payment
        before = (
            online_payment.status,
            online_payment.failed_attempts,
            online_payment.is_applied,
        )
        await _apply_gateway_status(
            online_payment=online_payment,
            status=status,
            invoice_repository=self._invoice_repository,
            online_payment_repository=self._online_payment_repository,
        )
        after = (
            online_payment.status,
            online_payment.failed_attempts,
            online_payment.is_applied,
        )
        await self._log(
            status,
            online_payment=online_payment,
            outcome="applied" if after != before else "ignored",
        )
        await self._unit_of_work.commit()
        _logger.info(
            "payment_webhook_applied",
            online_payment_id=str(online_payment.id),
            status=online_payment.status,
        )
        return online_payment
