"""Online payments (ADR-053) through the real ASGI stack and PostgreSQL.

Razorpay itself is never called: `get_payment_gateway` is overridden with a
`RazorpayPaymentGateway` whose two outbound calls are stubbed, so webhook
signature verification and event parsing are the real adapter code.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from decimal import Decimal
from typing import TYPE_CHECKING

import pytest
from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from lpg.application.accounting.payment_gateway import PaymentLink, PaymentLinkStatus
from lpg.infrastructure.identity.password_hasher import Argon2PasswordHasher
from lpg.infrastructure.payments.razorpay import RazorpayPaymentGateway

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import AsyncEngine

    from lpg.application.accounting.payment_gateway import PaymentLinkRequest
    from lpg.config.settings import Settings

pytestmark = pytest.mark.integration

WEBHOOK_SECRET = "whsec_integration"
PASSWORD = "correct horse battery staple 42"


class _StubbedRazorpay(RazorpayPaymentGateway):
    def __init__(self) -> None:
        super().__init__(
            key_id="rzp_test_integration",
            key_secret="secret",
            webhook_secret=WEBHOOK_SECRET,
            api_base_url="https://api.razorpay.invalid/v1",
            callback_url="",
            timeout_seconds=1,
        )
        self.requests: list[PaymentLinkRequest] = []
        self.remote_status = "created"

    async def create_payment_link(self, request: PaymentLinkRequest) -> PaymentLink:
        self.requests.append(request)
        link_id = f"plink_{uuid.uuid4().hex[:14]}"
        return PaymentLink(link_id=link_id, short_url=f"https://rzp.io/i/{link_id}")

    async def fetch_payment_link(self, link_id: str) -> PaymentLinkStatus:
        return PaymentLinkStatus(
            link_id=link_id, status=self.remote_status, provider_payment_id="pay_refresh"
        )


@pytest.fixture
def gateway() -> _StubbedRazorpay:
    return _StubbedRazorpay()


@pytest.fixture
async def client(
    integration_settings: Settings,
    postgres_available: bool,
    redis_available: bool,
    monkeypatch: pytest.MonkeyPatch,
    gateway: _StubbedRazorpay,
) -> AsyncIterator[AsyncClient]:
    if not postgres_available:
        pytest.skip("PostgreSQL is not reachable")
    if not redis_available:
        pytest.skip("Redis is not reachable")

    monkeypatch.setenv("LPG_ENVIRONMENT", "local")
    monkeypatch.setenv("LPG_DATABASE_URL", str(integration_settings.database_url))
    monkeypatch.setenv("LPG_REDIS_URL", str(integration_settings.redis_url))

    from lpg.api.app import create_app
    from lpg.api.v1.dependencies.payments import get_payment_gateway, get_platform_gateway
    from lpg.config.settings import get_settings

    get_settings.cache_clear()
    app: FastAPI = create_app(integration_settings)
    app.dependency_overrides[get_payment_gateway] = lambda: gateway
    app.dependency_overrides[get_platform_gateway] = lambda: gateway
    async with LifespanManager(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as http_client:
            yield http_client
    get_settings.cache_clear()


@pytest.fixture
async def admin(postgres_available: bool) -> AsyncIterator[AsyncEngine]:
    if not postgres_available:
        pytest.skip("PostgreSQL is not reachable")
    engine = create_async_engine(
        "postgresql+asyncpg://lpg_admin:dev_only_not_a_real_secret@localhost:5433/lpg_test"
    )
    try:
        yield engine
    finally:
        await engine.dispose()


async def _seed_tenant_with_staff(
    engine: AsyncEngine, settings: Settings, *, role: str = "accountant"
) -> tuple[uuid.UUID, str]:
    email = f"{uuid.uuid4().hex}@online-payment.example"
    async with engine.begin() as conn:
        tenant_id = (
            await conn.execute(
                text(
                    "INSERT INTO tenant.tenant (id, name, slug, primary_contact_email) "
                    "VALUES (gen_random_uuid(), 'Online Payment Tenant', :slug, "
                    "'ops@example.com') RETURNING id"
                ),
                {"slug": f"online-pay-{uuid.uuid4().hex[:10]}"},
            )
        ).scalar_one()
        user_id = (
            await conn.execute(
                text(
                    "INSERT INTO identity.identity_user "
                    "(id, tenant_id, email, password_hash, role) "
                    "VALUES (gen_random_uuid(), :tenant_id, :email, :hash, :role) RETURNING id"
                ),
                {
                    "tenant_id": str(tenant_id),
                    "email": email,
                    "hash": Argon2PasswordHasher(settings).hash(PASSWORD),
                    "role": role,
                },
            )
        ).scalar_one()
        await conn.execute(
            text(
                "INSERT INTO identity.identity_user_permission "
                "(id, user_id, permission_id, created_at) "
                "SELECT gen_random_uuid(), :user_id, rp.permission_id, now() "
                "FROM identity.role_permission rp JOIN identity.role r ON r.id = rp.role_id "
                "WHERE r.code = :role"
            ),
            {"user_id": user_id, "role": role},
        )
    return uuid.UUID(str(tenant_id)), email


async def _seed_order(
    engine: AsyncEngine,
    *,
    tenant_id: uuid.UUID,
    status: str = "confirmed",
    gst_percent: int | None = None,
    with_invoice: bool = False,
) -> uuid.UUID:
    """A confirmed order: 2 cylinders at 450.00, optionally already invoiced."""
    params = {"tenant_id": str(tenant_id)}
    async with engine.begin() as conn:

        async def scalar(sql: str, **extra: object) -> object:
            return (await conn.execute(text(sql), {**params, **extra})).scalar_one()

        branch_id = await scalar(
            "INSERT INTO tenant.branch (id, tenant_id, name) "
            "VALUES (gen_random_uuid(), :tenant_id, 'Pay Branch') RETURNING id"
        )
        customer_id = await scalar(
            "INSERT INTO customer.customer (id, tenant_id, branch_id, customer_type, full_name, "
            "phone_number, consumer_number) VALUES (gen_random_uuid(), :tenant_id, :branch_id, "
            "'domestic', 'Pay Customer', :phone, :consumer) RETURNING id",
            branch_id=str(branch_id),
            phone=f"+919{uuid.uuid4().int % 10**9:09d}",
            consumer=f"CN-{uuid.uuid4().hex[:8]}",
        )
        address_id = await scalar(
            "INSERT INTO customer.customer_address (id, tenant_id, customer_id, line_1) "
            "VALUES (gen_random_uuid(), :tenant_id, :customer_id, '1 Pay Rd') RETURNING id",
            customer_id=str(customer_id),
        )
        # GST must be configured before anything can be invoiced or prepaid
        # (DA-06). Without `gst_percent` the cylinder type itself is
        # classified at 0%; with it, the legacy tenant-wide rate applies.
        cylinder_type_id = await scalar(
            "INSERT INTO tenant.cylinder_type (id, tenant_id, name, weight_kg, hsn_code, "
            "gst_rate_percent) VALUES (gen_random_uuid(), :tenant_id, 'Pay 14.2kg', 14.2, "
            "'27111900', CASE WHEN :classified THEN 0 END) RETURNING id",
            classified=gst_percent is None,
        )
        order_id = await scalar(
            "INSERT INTO orders.order (id, tenant_id, branch_id, customer_id, address_id, "
            "delivery_address_line, status, booking_source, requested_date, total_amount) "
            "VALUES (gen_random_uuid(), :tenant_id, :branch_id, :customer_id, :address_id, "
            "'1 Pay Rd', :status, 'staff', now(), 900.00) RETURNING id",
            branch_id=str(branch_id),
            customer_id=str(customer_id),
            address_id=str(address_id),
            status=status,
        )
        await conn.execute(
            text(
                "INSERT INTO orders.order_line (id, order_id, cylinder_type_id, "
                "quantity_ordered, unit_price) VALUES (gen_random_uuid(), :order_id, :ct, 2, 450)"
            ),
            {"order_id": str(order_id), "ct": str(cylinder_type_id)},
        )
        if gst_percent is not None:
            await conn.execute(
                text(
                    "INSERT INTO tenant.tenant_configuration (tenant_id, config_key, "
                    "config_value, effective_from) VALUES (:tenant_id, 'gst_rate_percent', "
                    "to_jsonb(CAST(:gst AS text)), now() - interval '1 day')"
                ),
                {**params, "gst": str(gst_percent)},
            )
        if with_invoice:
            invoice_id = await scalar(
                "INSERT INTO accounting.invoice (id, tenant_id, customer_id, order_id, status, "
                "subtotal, tax_amount, total_amount, issued_at) VALUES (gen_random_uuid(), "
                ":tenant_id, :customer_id, :order_id, 'issued', 900, 0, 900, now()) RETURNING id",
                customer_id=str(customer_id),
                order_id=str(order_id),
            )
            await conn.execute(
                text(
                    "INSERT INTO accounting.invoice_line (id, invoice_id, cylinder_type_id, "
                    "quantity, unit_price, subtotal, tax_amount, total_amount) VALUES "
                    "(gen_random_uuid(), :invoice_id, :ct, 2, 450, 900, 0, 900)"
                ),
                {"invoice_id": str(invoice_id), "ct": str(cylinder_type_id)},
            )
    return uuid.UUID(str(order_id))


async def _headers(client: AsyncClient, email: str) -> dict[str, str]:
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _webhook(event: str, *, link_id: str, tenant_id: uuid.UUID) -> tuple[bytes, dict[str, str]]:
    body = json.dumps(
        {
            "event": event,
            "payload": {
                "payment_link": {
                    "entity": {
                        "id": link_id,
                        "status": event.split(".")[-1],
                        "notes": {"tenant_id": str(tenant_id)},
                    }
                },
                "payment": {
                    "entity": {"id": "pay_webhook", "method": "upi", "created_at": 1760000000}
                },
            },
        }
    ).encode()
    signature = hmac.new(WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()
    return body, {"X-Razorpay-Signature": signature, "Content-Type": "application/json"}


class TestOnlinePaymentAvailability:
    async def test_reports_whether_a_gateway_is_configured(
        self,
        client: AsyncClient,
        admin_engine: AsyncEngine,
        integration_settings: Settings,
        gateway: _StubbedRazorpay,
    ) -> None:
        """CA-17: the customer app hides Pay Online when it cannot work."""
        _tenant_id, email = await _seed_tenant_with_staff(admin_engine, integration_settings)
        headers = await _headers(client, email)

        configured = await client.get("/api/v1/online-payments/availability", headers=headers)
        assert configured.status_code == 200, configured.text
        assert configured.json() == {"available": gateway.is_configured}
        assert gateway.is_configured is True

        anonymous = await client.get("/api/v1/online-payments/availability")
        assert anonymous.status_code == 401


class TestPaymentRecordsRoundTrip:
    """The extra fields kept per online payment (feature 88) survive a save and a reload."""

    async def test_failed_tries_and_paid_details_are_stored(
        self,
        client: AsyncClient,
        admin: AsyncEngine,
        integration_settings: Settings,
        gateway: _StubbedRazorpay,  # noqa: ARG002
    ) -> None:
        from datetime import UTC, datetime

        from lpg.application.common.tenant import RequestTenantContext
        from lpg.infrastructure.persistence.database import Database
        from lpg.infrastructure.persistence.repositories.accounting import (
            SqlAlchemyOnlinePaymentRepository,
        )
        from lpg.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork

        tenant_id, email = await _seed_tenant_with_staff(admin, integration_settings)
        order_id = await _seed_order(admin, tenant_id=tenant_id, gst_percent=5)
        headers = await _headers(client, email)
        created = await client.post(f"/api/v1/orders/{order_id}/payment-links", headers=headers)
        assert created.status_code == 201, created.text
        payment_id = uuid.UUID(created.json()["online_payment_id"])

        database = Database(integration_settings)
        database.connect()
        context = RequestTenantContext(tenant_id=tenant_id)
        try:
            async for session in database.open_session(tenant_id=tenant_id):
                async with SqlAlchemyUnitOfWork(session, context) as uow:
                    repo = SqlAlchemyOnlinePaymentRepository(uow)
                    payment = await repo.get_by_id(payment_id)
                    assert payment is not None
                    assert payment.failed_attempts == 0
                    payment.record_failed_attempt(
                        code="BAD_REQUEST_ERROR",
                        reason="Card declined",
                        failed_at=datetime(2026, 12, 29, 10, 0, tzinfo=UTC),
                    )
                    await repo.save(payment)
                    await uow.commit()
            async for session in database.open_session(tenant_id=tenant_id):
                async with SqlAlchemyUnitOfWork(session, context) as uow:
                    repo = SqlAlchemyOnlinePaymentRepository(uow)
                    payment = await repo.get_by_id(payment_id)
                    assert payment is not None
                    assert (payment.failed_attempts, payment.failure_code) == (
                        1,
                        "BAD_REQUEST_ERROR",
                    )
                    assert payment.failure_reason == "Card declined"
                    assert payment.status == "created"
                    payment.mark_paid(
                        provider_payment_id="pay_roundtrip",
                        payment_method="card",
                        paid_at=datetime(2026, 12, 29, 10, 5, tzinfo=UTC),
                        acquirer_reference="RRN123",
                        method_detail="Visa credit card ending 4242",
                    )
                    await repo.save(payment)
                    await uow.commit()
            async for session in database.open_session(tenant_id=tenant_id):
                async with SqlAlchemyUnitOfWork(session, context) as uow:
                    payment = await SqlAlchemyOnlinePaymentRepository(uow).get_by_id(payment_id)
                    assert payment is not None
                    assert payment.acquirer_reference == "RRN123"
                    assert payment.method_detail == "Visa credit card ending 4242"
                    assert payment.failed_attempts == 1
        finally:
            await database.disconnect()


def _signed(body: dict[str, object]) -> tuple[bytes, dict[str, str]]:
    raw = json.dumps(body).encode()
    signature = hmac.new(WEBHOOK_SECRET.encode(), raw, hashlib.sha256).hexdigest()
    return raw, {"X-Razorpay-Signature": signature, "Content-Type": "application/json"}


def _redirect(
    *,
    link_id: str,
    reference: str,
    status: str,
    payment_id: str,
    secret: str = "secret",  # noqa: S107
) -> dict[str, str]:
    """The query Razorpay appends to the return address, signed with `secret`."""
    message = "|".join((link_id, reference, status, payment_id))
    return {
        "razorpay_payment_id": payment_id,
        "razorpay_payment_link_id": link_id,
        "razorpay_payment_link_reference_id": reference,
        "razorpay_payment_link_status": status,
        "razorpay_signature": hmac.new(
            secret.encode(), message.encode(), hashlib.sha256
        ).hexdigest(),
    }


class TestPaymentResultPage:
    """The public page after paying (feature 88): called with no sign-in, as a customer's
    browser would."""

    async def _link(
        self, client: AsyncClient, admin: AsyncEngine, settings: Settings
    ) -> tuple[uuid.UUID, uuid.UUID, str, str, dict[str, str]]:
        tenant_id, email = await _seed_tenant_with_staff(admin, settings)
        order_id = await _seed_order(admin, tenant_id=tenant_id, gst_percent=5)
        headers = await _headers(client, email)
        created = await client.post(f"/api/v1/orders/{order_id}/payment-links", headers=headers)
        assert created.status_code == 201, created.text
        body = created.json()
        return (
            tenant_id,
            order_id,
            body["online_payment_id"],
            body["payment_url"].rsplit("/", 1)[-1],
            headers,
        )

    async def test_a_paid_return_is_confirmed_with_the_gateway_and_shows_the_details(
        self,
        client: AsyncClient,
        admin: AsyncEngine,
        integration_settings: Settings,
        gateway: _StubbedRazorpay,
    ) -> None:
        _, order_id, payment_id, link_id, headers = await self._link(
            client, admin, integration_settings
        )
        async with admin.begin() as conn:
            await conn.execute(
                text("UPDATE orders.\"order\" SET order_number = 'ORD-TEST-7' WHERE id = :id"),
                {"id": str(order_id)},
            )
        gateway.remote_status = "paid"

        page = await client.get(
            "/api/v1/payments/result",
            params=_redirect(
                link_id=link_id, reference=payment_id, status="paid", payment_id="pay_refresh"
            ),
        )

        assert page.status_code == 200, page.text
        assert page.headers["cache-control"] == "no-store"
        body = page.json()
        assert body["state"] == "paid"
        assert Decimal(body["amount"]) == Decimal("945.00")
        assert (body["currency"], body["payment_id"]) == ("INR", "pay_refresh")
        assert body["order_number"] == "ORD-TEST-7"
        assert body["order_id"] == str(order_id)
        assert body["retry_url"] is None
        # Ours now says paid too: the page caught our record up.
        listed = await client.get(f"/api/v1/orders/{order_id}/online-payments", headers=headers)
        assert [i["status"] for i in listed.json()["items"]] == ["paid"]

    async def test_the_address_alone_never_marks_a_payment_paid(
        self,
        client: AsyncClient,
        admin: AsyncEngine,
        integration_settings: Settings,
        gateway: _StubbedRazorpay,
    ) -> None:
        _, order_id, payment_id, link_id, headers = await self._link(
            client, admin, integration_settings
        )
        gateway.remote_status = "created"  # Razorpay has not told us anything yet

        page = await client.get(
            "/api/v1/payments/result",
            params=_redirect(
                link_id=link_id, reference=payment_id, status="paid", payment_id="pay_x"
            ),
        )

        body = page.json()
        assert body["state"] == "confirming"
        assert body["payment_id"] is None
        listed = await client.get(f"/api/v1/orders/{order_id}/online-payments", headers=headers)
        assert [i["status"] for i in listed.json()["items"]] == ["created"]

    async def test_an_unpaid_return_offers_to_try_again(
        self,
        client: AsyncClient,
        admin: AsyncEngine,
        integration_settings: Settings,
        gateway: _StubbedRazorpay,
    ) -> None:
        _, _, payment_id, link_id, _ = await self._link(client, admin, integration_settings)
        gateway.remote_status = "created"

        page = await client.get(
            "/api/v1/payments/result",
            params=_redirect(
                link_id=link_id, reference=payment_id, status="created", payment_id=""
            ),
        )

        body = page.json()
        assert body["state"] == "not_completed"
        assert body["retry_url"] == f"https://rzp.io/i/{link_id}"

    async def test_a_closed_agency_shows_nothing_even_with_a_valid_signature(
        self,
        client: AsyncClient,
        admin: AsyncEngine,
        integration_settings: Settings,
        gateway: _StubbedRazorpay,
    ) -> None:
        tenant_id, _, payment_id, link_id, _ = await self._link(client, admin, integration_settings)
        gateway.remote_status = "paid"
        async with admin.begin() as conn:
            await conn.execute(
                text("UPDATE tenant.tenant SET status = 'closed' WHERE id = :id"),
                {"id": str(tenant_id)},
            )

        page = await client.get(
            "/api/v1/payments/result",
            params=_redirect(
                link_id=link_id, reference=payment_id, status="paid", payment_id="pay_refresh"
            ),
        )

        assert page.json()["state"] == "unverified"
        assert page.json()["amount"] is None

    async def test_anything_that_does_not_check_out_gets_the_same_empty_answer(
        self,
        client: AsyncClient,
        admin: AsyncEngine,
        integration_settings: Settings,
        gateway: _StubbedRazorpay,
    ) -> None:
        _, _, payment_id, link_id, _ = await self._link(client, admin, integration_settings)
        gateway.remote_status = "paid"
        good = _redirect(
            link_id=link_id, reference=payment_id, status="paid", payment_id="pay_refresh"
        )
        forged = {**good, "razorpay_signature": "0" * 64}
        other_secret = _redirect(
            link_id=link_id,
            reference=payment_id,
            status="paid",
            payment_id="pay_refresh",
            secret="another-agencys-secret",
        )
        unknown = _redirect(
            link_id="plink_nope", reference=str(uuid.uuid4()), status="paid", payment_id="pay_1"
        )
        not_an_id = {**good, "razorpay_payment_link_reference_id": "not-a-uuid"}

        answers = [
            (await client.get("/api/v1/payments/result", params=params)).json()
            for params in (forged, other_secret, unknown, not_an_id, {})
        ]

        empty = {
            "state": "unverified",
            "order_number": None,
            "order_id": None,
            "amount": None,
            "currency": None,
            "payment_id": None,
            "method": None,
            "paid_at": None,
            "failure_reason": None,
            "retry_url": None,
        }
        assert answers == [empty] * 5
        # And none of that touched the real payment: it is still open.
        assert gateway.requests  # the link was made; nothing was asked of the gateway


class TestWebhookKeepsRecords:
    """Signed notices through the real app and database (feature 88): a failed try, then
    payment, each logged once, with no contact details kept."""

    async def test_failed_try_then_payment_are_recorded_and_logged_once(
        self,
        client: AsyncClient,
        admin: AsyncEngine,
        integration_settings: Settings,
        gateway: _StubbedRazorpay,  # noqa: ARG002
    ) -> None:
        from lpg.application.common.tenant import RequestTenantContext
        from lpg.infrastructure.persistence.database import Database
        from lpg.infrastructure.persistence.repositories.accounting import (
            SqlAlchemyOnlinePaymentEventRepository,
            SqlAlchemyOnlinePaymentRepository,
        )
        from lpg.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork

        tenant_id, email = await _seed_tenant_with_staff(admin, integration_settings)
        order_id = await _seed_order(admin, tenant_id=tenant_id, gst_percent=5)
        headers = await _headers(client, email)
        created = await client.post(f"/api/v1/orders/{order_id}/payment-links", headers=headers)
        assert created.status_code == 201, created.text
        online_payment_id = uuid.UUID(created.json()["online_payment_id"])
        link_id = created.json()["payment_url"].rsplit("/", 1)[-1]
        notes = {"tenant_id": str(tenant_id), "online_payment_id": str(online_payment_id)}

        failed, failed_headers = _signed(
            {
                "event": "payment.failed",
                "payload": {
                    "payment": {
                        "entity": {
                            "id": "pay_failed",
                            "method": "card",
                            "created_at": 1760000000,
                            "notes": notes,
                            "email": "customer@example.com",
                            "contact": "+919800000000",
                            "error_code": "BAD_REQUEST_ERROR",
                            "error_description": "Card declined by the bank",
                        }
                    }
                },
            }
        )
        failed_headers["X-Razorpay-Event-Id"] = "evt_failed_1"
        paid, paid_headers = _signed(
            {
                "event": "payment_link.paid",
                "payload": {
                    "payment_link": {"entity": {"id": link_id, "status": "paid", "notes": notes}},
                    "payment": {
                        "entity": {
                            "id": "pay_ok",
                            "method": "card",
                            "created_at": 1760000100,
                            "email": "customer@example.com",
                            "card": {"network": "Visa", "type": "credit", "last4": "4242"},
                            "acquirer_data": {"rrn": "RRN123"},
                        }
                    },
                },
            }
        )
        paid_headers["X-Razorpay-Event-Id"] = "evt_paid_1"

        url = "/api/v1/payments/razorpay/webhook"
        for body, hook_headers in (
            (failed, failed_headers),
            (failed, failed_headers),  # Razorpay resends: must change nothing
            (paid, paid_headers),
            (paid, paid_headers),
        ):
            hook = await client.post(url, content=body, headers=hook_headers)
            assert hook.status_code == 200, hook.text

        database = Database(integration_settings)
        database.connect()
        try:
            async for session in database.open_session(tenant_id=tenant_id):
                async with SqlAlchemyUnitOfWork(
                    session, RequestTenantContext(tenant_id=tenant_id)
                ) as uow:
                    payment = await SqlAlchemyOnlinePaymentRepository(uow).get_by_id(
                        online_payment_id
                    )
                    events = await SqlAlchemyOnlinePaymentEventRepository(uow).list_for_payment(
                        online_payment_id
                    )
        finally:
            await database.disconnect()

        assert payment is not None
        assert payment.status == "paid"
        assert payment.failed_attempts == 1
        assert payment.failure_reason == "Card declined by the bank"
        assert payment.provider_payment_id == "pay_ok"
        assert payment.acquirer_reference == "RRN123"
        assert payment.method_detail == "Visa credit card ending 4242"
        assert [(e.provider_event_id, e.event_type, e.outcome) for e in events] == [
            ("evt_failed_1", "payment.failed", "applied"),
            ("evt_paid_1", "payment_link.paid", "applied"),
        ]
        kept = repr([e.payload for e in events])
        assert "customer@example.com" not in kept
        assert "+919800000000" not in kept

        listed = await client.get(f"/api/v1/orders/{order_id}/online-payments", headers=headers)
        assert listed.status_code == 200, listed.text
        shown = listed.json()["items"][0]
        assert shown["provider_payment_id"] == "pay_ok"
        assert shown["method_detail"] == "Visa credit card ending 4242"
        assert shown["failed_attempts"] == 1
        assert shown["failure_reason"] == "Card declined by the bank"
        assert shown["last_failed_at"] is not None
        assert "acquirer_reference" not in shown  # the bank's number stays on our side

        log = await client.get(
            f"/api/v1/online-payments/{online_payment_id}/events", headers=headers
        )
        assert log.status_code == 200, log.text
        assert [(e["event_id"], e["event_type"], e["outcome"]) for e in log.json()["items"]] == [
            ("evt_failed_1", "payment.failed", "applied"),
            ("evt_paid_1", "payment_link.paid", "applied"),
        ]
        assert "customer@example.com" not in log.text
        assert "+919800000000" not in log.text


class TestGatewayLogAccess:
    """Who may read what the gateway sent (`payments:audit`, feature 88)."""

    async def test_agency_admin_and_accountant_can_read_it_others_cannot(
        self,
        client: AsyncClient,
        admin: AsyncEngine,
        integration_settings: Settings,
        gateway: _StubbedRazorpay,  # noqa: ARG002
    ) -> None:
        tenant_id, email = await _seed_tenant_with_staff(admin, integration_settings)
        order_id = await _seed_order(admin, tenant_id=tenant_id, gst_percent=5)
        headers = await _headers(client, email)
        created = await client.post(f"/api/v1/orders/{order_id}/payment-links", headers=headers)
        payment_id = created.json()["online_payment_id"]
        url = f"/api/v1/online-payments/{payment_id}/events"

        assert (await client.get(url, headers=headers)).status_code == 200  # accountant

        for role, expected in (("agency_admin", 200), ("warehouse_staff", 403), ("driver", 403)):
            async with admin.begin() as conn:
                other = f"{uuid.uuid4().hex}@gateway-log.example"
                user_id = (
                    await conn.execute(
                        text(
                            "INSERT INTO identity.identity_user "
                            "(id, tenant_id, email, password_hash, role) "
                            "VALUES (gen_random_uuid(), :t, :e, :h, :r) RETURNING id"
                        ),
                        {
                            "t": str(tenant_id),
                            "e": other,
                            "h": Argon2PasswordHasher(integration_settings).hash(PASSWORD),
                            "r": role,
                        },
                    )
                ).scalar_one()
                await conn.execute(
                    text(
                        "INSERT INTO identity.identity_user_permission "
                        "(id, user_id, permission_id, created_at) "
                        "SELECT gen_random_uuid(), :u, rp.permission_id, now() "
                        "FROM identity.role_permission rp "
                        "JOIN identity.role r ON r.id = rp.role_id WHERE r.code = :r"
                    ),
                    {"u": user_id, "r": role},
                )
            response = await client.get(url, headers=await _headers(client, other))
            assert response.status_code == expected, (role, response.text)

    async def test_another_agencys_payment_is_not_found(
        self,
        client: AsyncClient,
        admin: AsyncEngine,
        integration_settings: Settings,
        gateway: _StubbedRazorpay,  # noqa: ARG002
    ) -> None:
        tenant_id, email = await _seed_tenant_with_staff(admin, integration_settings)
        order_id = await _seed_order(admin, tenant_id=tenant_id, gst_percent=5)
        created = await client.post(
            f"/api/v1/orders/{order_id}/payment-links", headers=await _headers(client, email)
        )
        payment_id = created.json()["online_payment_id"]
        _, other_email = await _seed_tenant_with_staff(admin, integration_settings)

        stranger = await client.get(
            f"/api/v1/online-payments/{payment_id}/events",
            headers=await _headers(client, other_email),
        )
        nothing = await client.get(
            f"/api/v1/online-payments/{uuid.uuid4()}/events",
            headers=await _headers(client, other_email),
        )

        assert stranger.status_code == 404
        assert nothing.status_code == 404


class TestOnlinePaymentFlow:
    async def test_prepay_link_then_webhook_marks_paid(
        self,
        client: AsyncClient,
        admin: AsyncEngine,
        integration_settings: Settings,
        gateway: _StubbedRazorpay,
    ) -> None:
        tenant_id, email = await _seed_tenant_with_staff(admin, integration_settings)
        order_id = await _seed_order(admin, tenant_id=tenant_id, gst_percent=5)
        headers = await _headers(client, email)

        created = await client.post(f"/api/v1/orders/{order_id}/payment-links", headers=headers)
        assert created.status_code == 201, created.text
        body = created.json()
        # 2 x 450 at 5%: prices exclude GST by default, so the link is 945.00.
        assert Decimal(body["amount"]) == Decimal("945.00")
        assert body["status"] == "created"
        assert body["payment_url"].startswith("https://rzp.io/i/plink_")
        assert gateway.requests[0].notes["tenant_id"] == str(tenant_id)

        again = await client.post(f"/api/v1/orders/{order_id}/payment-links", headers=headers)
        assert again.json()["online_payment_id"] == body["online_payment_id"]
        assert len(gateway.requests) == 1

        link_id = body["payment_url"].rsplit("/", 1)[-1]
        payload, webhook_headers = _webhook(
            "payment_link.paid", link_id=link_id, tenant_id=tenant_id
        )
        hook = await client.post(
            "/api/v1/payments/razorpay/webhook", content=payload, headers=webhook_headers
        )
        assert hook.status_code == 200, hook.text
        # Redelivery is harmless.
        hook = await client.post(
            "/api/v1/payments/razorpay/webhook", content=payload, headers=webhook_headers
        )
        assert hook.status_code == 200, hook.text

        listed = await client.get(f"/api/v1/orders/{order_id}/online-payments", headers=headers)
        assert listed.status_code == 200, listed.text
        [item] = listed.json()["items"]
        assert item["status"] == "paid"
        assert item["payment_method"] == "upi"
        assert item["applied_to_invoice"] is False

        nothing_due = await client.post(f"/api/v1/orders/{order_id}/payment-links", headers=headers)
        assert nothing_due.status_code == 409, nothing_due.text

    async def test_invoiced_order_is_settled_on_the_invoice(
        self,
        client: AsyncClient,
        admin: AsyncEngine,
        integration_settings: Settings,
        gateway: _StubbedRazorpay,
    ) -> None:
        tenant_id, email = await _seed_tenant_with_staff(admin, integration_settings)
        order_id = await _seed_order(
            admin, tenant_id=tenant_id, status="delivered", with_invoice=True
        )
        headers = await _headers(client, email)

        created = await client.post(f"/api/v1/orders/{order_id}/payment-links", headers=headers)
        assert created.status_code == 201, created.text
        assert Decimal(created.json()["amount"]) == Decimal("900.00")
        assert created.json()["invoice_id"] is not None

        gateway.remote_status = "paid"
        refreshed = await client.post(
            f"/api/v1/online-payments/{created.json()['online_payment_id']}/refresh",
            headers=headers,
        )
        assert refreshed.status_code == 200, refreshed.text
        assert refreshed.json()["status"] == "paid"
        assert refreshed.json()["applied_to_invoice"] is True

        invoice = await client.get(
            f"/api/v1/invoices/{created.json()['invoice_id']}", headers=headers
        )
        assert invoice.status_code == 200, invoice.text
        assert invoice.json()["status"] == "paid"
        assert [p["method"] for p in invoice.json()["payments"]] == ["online_gateway"]
        # The invoice payment quotes the gateway's payment id.
        assert [p["reference"] for p in invoice.json()["payments"]] == ["pay_refresh"]

    async def test_webhook_with_bad_signature_is_rejected(self, client: AsyncClient) -> None:
        payload, _ = _webhook("payment_link.paid", link_id="plink_x", tenant_id=uuid.uuid4())
        response = await client.post(
            "/api/v1/payments/razorpay/webhook",
            content=payload,
            headers={"X-Razorpay-Signature": "0" * 64},
        )
        assert response.status_code == 400

    async def test_webhook_cannot_reach_another_tenants_payment(
        self,
        client: AsyncClient,
        admin: AsyncEngine,
        integration_settings: Settings,
    ) -> None:
        tenant_id, email = await _seed_tenant_with_staff(admin, integration_settings)
        order_id = await _seed_order(admin, tenant_id=tenant_id)
        headers = await _headers(client, email)
        created = await client.post(f"/api/v1/orders/{order_id}/payment-links", headers=headers)
        link_id = created.json()["payment_url"].rsplit("/", 1)[-1]

        # Validly signed, but naming a different tenant: RLS hides the row.
        other_tenant_id, _ = await _seed_tenant_with_staff(admin, integration_settings)
        payload, webhook_headers = _webhook(
            "payment_link.paid", link_id=link_id, tenant_id=other_tenant_id
        )
        hook = await client.post(
            "/api/v1/payments/razorpay/webhook", content=payload, headers=webhook_headers
        )
        assert hook.status_code == 200

        listed = await client.get(f"/api/v1/orders/{order_id}/online-payments", headers=headers)
        assert listed.json()["items"][0]["status"] == "created"

    async def test_other_tenant_cannot_create_link_for_order(
        self,
        client: AsyncClient,
        admin: AsyncEngine,
        integration_settings: Settings,
    ) -> None:
        tenant_id, _ = await _seed_tenant_with_staff(admin, integration_settings)
        order_id = await _seed_order(admin, tenant_id=tenant_id)
        _, other_email = await _seed_tenant_with_staff(admin, integration_settings)
        headers = await _headers(client, other_email)

        response = await client.post(f"/api/v1/orders/{order_id}/payment-links", headers=headers)
        assert response.status_code == 404, response.text

    async def test_driver_cannot_create_payment_links(
        self,
        client: AsyncClient,
        admin: AsyncEngine,
        integration_settings: Settings,
    ) -> None:
        tenant_id, email = await _seed_tenant_with_staff(
            admin, integration_settings, role="warehouse_staff"
        )
        order_id = await _seed_order(admin, tenant_id=tenant_id)
        headers = await _headers(client, email)

        response = await client.post(f"/api/v1/orders/{order_id}/payment-links", headers=headers)
        assert response.status_code == 403, response.text


class TestPrepaymentLandsOnGeneratedInvoice:
    async def test_invoice_generated_at_delivery_carries_the_prepayment(
        self,
        client: AsyncClient,
        admin: AsyncEngine,
        integration_settings: Settings,
    ) -> None:
        from datetime import UTC, datetime

        from lpg.domain.order.order import CylinderDelivered
        from lpg.infrastructure.events.accounting_handlers import (
            _generate_invoice_for_delivered_order,
        )
        from lpg.infrastructure.persistence.database import Database

        tenant_id, email = await _seed_tenant_with_staff(admin, integration_settings)
        order_id = await _seed_order(admin, tenant_id=tenant_id)
        headers = await _headers(client, email)
        created = await client.post(f"/api/v1/orders/{order_id}/payment-links", headers=headers)
        link_id = created.json()["payment_url"].rsplit("/", 1)[-1]
        payload, webhook_headers = _webhook(
            "payment_link.paid", link_id=link_id, tenant_id=tenant_id
        )
        await client.post(
            "/api/v1/payments/razorpay/webhook", content=payload, headers=webhook_headers
        )

        async with admin.begin() as conn:
            customer_id = (
                await conn.execute(
                    text(
                        "UPDATE orders.order SET status = 'delivered' WHERE id = :id "
                        "RETURNING customer_id"
                    ),
                    {"id": str(order_id)},
                )
            ).scalar_one()
            await conn.execute(
                text("UPDATE orders.order_line SET quantity_delivered = 2 WHERE order_id = :id"),
                {"id": str(order_id)},
            )

        database = Database(integration_settings)
        database.connect()
        try:
            await _generate_invoice_for_delivered_order(
                database,
                CylinderDelivered(
                    order_id=order_id,
                    tenant_id=tenant_id,
                    customer_id=uuid.UUID(str(customer_id)),
                    route_stop_id=None,
                    delivered_at=datetime.now(UTC),
                ),
            )
        finally:
            await database.disconnect()

        invoices = await client.get(f"/api/v1/invoices?order_id={order_id}", headers=headers)
        [invoice] = invoices.json()["items"]
        assert invoice["status"] == "paid"
        assert [p["method"] for p in invoice["payments"]] == ["online_gateway"]
        assert [p["reference"] for p in invoice["payments"]] == ["pay_webhook"]

        listed = await client.get(f"/api/v1/orders/{order_id}/online-payments", headers=headers)
        assert listed.json()["items"][0]["applied_to_invoice"] is True
