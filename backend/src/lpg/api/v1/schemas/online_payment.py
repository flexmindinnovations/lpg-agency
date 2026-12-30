"""Pydantic models for `api/v1/routers/online_payment.py` (ADR-053).

Like all schemas, `uuid`/`datetime` are real imports.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

OnlinePaymentStatus = Literal["created", "paid", "expired", "cancelled"]


class OnlinePaymentResponse(BaseModel):
    online_payment_id: uuid.UUID
    order_id: uuid.UUID
    invoice_id: uuid.UUID | None
    amount: Decimal
    currency: str
    status: OnlinePaymentStatus
    provider: str
    payment_url: str = Field(description="Hosted checkout page to send the customer to.")
    expires_at: datetime | None
    paid_at: datetime | None
    payment_method: str | None
    applied_to_invoice: bool
    created_at: datetime
    provider_payment_id: str | None = Field(
        default=None,
        description="The gateway's payment id: what to quote to the gateway or a bank.",
    )
    method_detail: str | None = Field(
        default=None, description='How it was paid, masked: "Visa credit card ending 4242".'
    )
    failure_reason: str | None = Field(
        default=None, description="Why the last try failed, in the gateway's words."
    )
    failed_attempts: int = Field(default=0, description="How many tries on this link failed.")
    last_failed_at: datetime | None = None


class OnlinePaymentListResponse(BaseModel):
    items: list[OnlinePaymentResponse]


class OnlinePaymentEventResponse(BaseModel):
    """One notice the gateway sent about a payment, as logged (minimised: no
    customer contact details)."""

    event_id: str = Field(description="The gateway's own id for this notice.")
    event_type: str
    outcome: Literal["applied", "ignored", "duplicate", "unknown_link"]
    received_at: datetime
    payload: dict[str, object]


class OnlinePaymentEventListResponse(BaseModel):
    items: list[OnlinePaymentEventResponse]


PaymentResultState = Literal["paid", "confirming", "not_completed", "unverified"]


class PaymentResultResponse(BaseModel):
    """What the public page shown after paying may say.

    Every field but `state` is empty unless the gateway's signature on the
    return address checked out, so a made-up address learns nothing.
    """

    state: PaymentResultState = Field(
        description=(
            "`paid`; `confirming` (paid on the gateway, not yet confirmed to us); "
            "`not_completed`; or `unverified` (the address did not check out)."
        )
    )
    order_number: str | None = None
    order_id: uuid.UUID | None = Field(
        default=None,
        description=(
            "The order's id, so the page can offer to open it in the customer app "
            "(`/app/orders/<id>`). Like every other detail, empty unless the "
            "gateway's signature checked out."
        ),
    )
    amount: Decimal | None = None
    currency: str | None = None
    payment_id: str | None = Field(default=None, description="The gateway's payment id.")
    method: str | None = Field(
        default=None, description='For example "Visa credit card ending 4242".'
    )
    paid_at: datetime | None = None
    failure_reason: str | None = Field(
        default=None, description="Why the last try failed, in the gateway's words."
    )
    retry_url: str | None = Field(
        default=None, description="The hosted page to try again; only while the link is open."
    )


class WebhookAck(BaseModel):
    received: bool


class OnlinePaymentAvailabilityResponse(BaseModel):
    """Whether "Pay Online" can be offered (a gateway is configured)."""

    available: bool
