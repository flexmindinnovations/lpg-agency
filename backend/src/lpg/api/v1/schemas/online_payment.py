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


class OnlinePaymentListResponse(BaseModel):
    items: list[OnlinePaymentResponse]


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
