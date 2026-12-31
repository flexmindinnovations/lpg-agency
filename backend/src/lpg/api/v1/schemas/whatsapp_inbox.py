"""Pydantic models for `api/v1/routers/whatsapp_inbox.py` (ADR-087)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Sender = Literal["customer", "assistant", "staff"]


class WhatsAppConversationSummaryResponse(BaseModel):
    id: uuid.UUID
    phone_number: str
    customer_id: uuid.UUID | None = None
    customer_name: str | None = None
    last_message: str
    last_sender: Sender
    last_message_at: datetime
    assistant_paused: bool
    unread_count: int = 0


class WhatsAppLatestUnreadResponse(BaseModel):
    conversation_id: uuid.UUID
    name: str
    at: datetime


class WhatsAppUnreadResponse(BaseModel):
    messages: int
    latest: WhatsAppLatestUnreadResponse | None = None


class MarkWhatsAppReadRequest(BaseModel):
    #: Time of the newest message the screen showed.
    up_to: datetime


class WhatsAppMessageResponse(BaseModel):
    id: uuid.UUID
    sender: Sender
    #: The staff member who wrote it.
    sender_name: str | None = None
    body: str
    #: `received`, `sent` or `failed`.
    status: str
    created_at: datetime


class WhatsAppConversationResponse(BaseModel):
    id: uuid.UUID
    phone_number: str
    customer_id: uuid.UUID | None = None
    customer_name: str | None = None
    assistant_paused: bool
    #: Until when a reply is accepted; empty once the 24-hour window closed.
    reply_until: datetime | None = None
    messages: list[WhatsAppMessageResponse]


class SendWhatsAppReplyRequest(BaseModel):
    body: str = Field(min_length=1, max_length=4096)


class SetWhatsAppAssistantRequest(BaseModel):
    paused: bool
