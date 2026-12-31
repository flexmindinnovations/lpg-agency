"""SQLAlchemy ORM models for the `messaging` schema (ADR-055).

`uuid`/`datetime` are runtime imports for the declarative mapper, as in
`models/ai.py`.
"""

from __future__ import annotations

import uuid  # noqa: TC003
from datetime import datetime  # noqa: TC003
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, Uuid, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from lpg.infrastructure.persistence.database import Base


class WhatsAppMessageModel(Base):
    """Append-only message log: `SELECT, INSERT` only at the DB level."""

    __tablename__ = "whatsapp_message"
    __table_args__ = {"schema": "messaging"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE")
    )
    direction: Mapped[str] = mapped_column(String(10))
    phone_number: Mapped[str] = mapped_column(String(20))
    body: Mapped[str] = mapped_column(Text())
    wa_message_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(20))
    #: The staff member who wrote an outbound message (ADR-087).
    sent_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class WhatsAppConversationModel(Base):
    __tablename__ = "whatsapp_conversation"
    __table_args__ = {"schema": "messaging"}  # noqa: RUF012

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE"), primary_key=True
    )
    phone_number: Mapped[str] = mapped_column(String(20), primary_key=True)
    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), unique=True, server_default=text("gen_random_uuid()")
    )
    #: Set while staff have taken the chat over (ADR-087).
    assistant_paused_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    assistant_paused_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    #: How far staff have read the chat; later inbound messages are unread.
    staff_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    #: The menu language the customer picked (ADR-088).
    language: Mapped[str | None] = mapped_column(String(5), nullable=True)
    awaiting: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pending_quote: Mapped[dict[str, Any] | None] = mapped_column(JSONB(), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class WhatsAppCredentialModel(Base):
    """An agency's own WhatsApp Cloud API setup (ADR-080) — see `b7d2e9f1a3c5`.

    The `*_encrypted` columns hold Fernet ciphertext; the audit hook redacts
    them, so the audit log records that a secret changed, never its value.
    """

    __tablename__ = "whatsapp_credential"
    __table_args__ = {"schema": "messaging"}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("tenant.tenant.id", ondelete="CASCADE"), unique=True
    )
    phone_number_id: Mapped[str] = mapped_column(String(), unique=True)
    waba_id: Mapped[str | None] = mapped_column(String(), nullable=True)
    access_token_encrypted: Mapped[str] = mapped_column(String())
    app_secret_encrypted: Mapped[str] = mapped_column(String())
    verify_token: Mapped[str] = mapped_column(String())
    webhook_token: Mapped[str] = mapped_column(String(), unique=True)
    enabled: Mapped[bool] = mapped_column(Boolean(), server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    version: Mapped[int] = mapped_column(Integer(), server_default=text("1"))
