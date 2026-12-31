"""The staff side of WhatsApp (ADR-087): read the agency's chats, reply to a
customer, and take a chat over from the assistant or hand it back.

Meta only accepts a free-form message for 24 hours after the customer's last
one, so a reply outside that window is refused here rather than failing at
Meta. A staff reply pauses the assistant for that chat until someone resumes
it, so the customer never gets two answers to one message.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Literal, Protocol

from lpg.application.common.errors import NotFoundError, ValidationError

if TYPE_CHECKING:
    import uuid
    from contextlib import AbstractAsyncContextManager

    from lpg.application.common.ports import UnitOfWork
    from lpg.application.whatsapp.ports import WhatsAppSenderPort

#: Meta's customer service window.
REPLY_WINDOW = timedelta(hours=24)
#: Meta's limit for one text message.
MAX_REPLY_LENGTH = 4096
CONVERSATION_LIMIT = 200
MESSAGE_LIMIT = 200

Sender = Literal["customer", "assistant", "staff"]


@dataclass(frozen=True, slots=True)
class ConversationSummary:
    id: uuid.UUID
    phone_number: str
    customer_id: uuid.UUID | None
    customer_name: str | None
    last_message: str
    last_sender: Sender
    last_message_at: datetime
    assistant_paused: bool
    #: Customer messages staff have not seen.
    unread_count: int = 0


@dataclass(frozen=True, slots=True)
class LatestUnread:
    conversation_id: uuid.UUID
    #: The customer's name, else their number.
    name: str
    at: datetime


@dataclass(frozen=True, slots=True)
class UnreadSummary:
    messages: int
    #: The newest unread message, so a screen can announce it.
    latest: LatestUnread | None


@dataclass(frozen=True, slots=True)
class ChatMessage:
    id: uuid.UUID
    sender: Sender
    #: The staff member who wrote it; `None` for the customer and the assistant.
    sender_name: str | None
    body: str
    status: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class ConversationRecord:
    id: uuid.UUID
    phone_number: str
    customer_id: uuid.UUID | None
    customer_name: str | None
    assistant_paused: bool
    last_inbound_at: datetime | None


@dataclass(frozen=True, slots=True)
class Conversation:
    record: ConversationRecord
    #: Until when a free-form reply is accepted; `None` once that has passed.
    reply_until: datetime | None
    messages: list[ChatMessage]


class WhatsAppInboxRepository(Protocol):
    """RLS-scoped to the current tenant."""

    async def list_conversations(self, *, limit: int) -> list[ConversationSummary]:
        """Newest activity first."""
        ...

    async def get_conversation(self, conversation_id: uuid.UUID) -> ConversationRecord | None: ...

    async def list_messages(self, phone: str, *, limit: int) -> list[ChatMessage]:
        """The latest `limit` messages, oldest first."""
        ...

    async def unread_summary(self) -> UnreadSummary: ...

    async def mark_read(self, conversation_id: uuid.UUID, *, up_to: datetime) -> None:
        """Never moves the mark backwards."""
        ...

    async def record_staff_message(
        self,
        *,
        to_phone: str,
        body: str,
        wa_message_id: str | None,
        status: str,
        sent_by: uuid.UUID,
    ) -> ChatMessage: ...

    async def set_assistant_paused(self, phone: str, *, paused_by: uuid.UUID | None) -> None:
        """`paused_by` pauses the assistant; `None` hands the chat back. Either
        way a quote waiting for confirmation is dropped: it belonged to the
        conversation before the hand-over."""
        ...


@dataclass(frozen=True, slots=True)
class AgencyLine:
    """The number this agency writes from, and the client that sends on it."""

    phone_number_id: str
    sender: WhatsAppSenderPort


class AgencyLineProvider(Protocol):
    def __call__(self) -> AbstractAsyncContextManager[AgencyLine | None]:
        """`None` when the agency has no working WhatsApp number."""
        ...


def _reply_until(last_inbound_at: datetime | None, now: datetime) -> datetime | None:
    if last_inbound_at is None:
        return None
    until = last_inbound_at + REPLY_WINDOW
    return until if until > now else None


async def _require(
    repository: WhatsAppInboxRepository, conversation_id: uuid.UUID
) -> ConversationRecord:
    record = await repository.get_conversation(conversation_id)
    if record is None:
        msg = "Conversation not found."
        raise NotFoundError(msg)
    return record


class GetConversationUseCase:
    def __init__(self, repository: WhatsAppInboxRepository) -> None:
        self._repository = repository

    async def execute(self, conversation_id: uuid.UUID) -> Conversation:
        record = await _require(self._repository, conversation_id)
        return Conversation(
            record=record,
            reply_until=_reply_until(record.last_inbound_at, datetime.now(UTC)),
            messages=await self._repository.list_messages(record.phone_number, limit=MESSAGE_LIMIT),
        )


class SendStaffReplyUseCase:
    def __init__(
        self,
        repository: WhatsAppInboxRepository,
        unit_of_work: UnitOfWork,
        agency_line: AgencyLineProvider,
    ) -> None:
        self._repository = repository
        self._unit_of_work = unit_of_work
        self._agency_line = agency_line

    async def execute(
        self, conversation_id: uuid.UUID, *, body: str, staff_id: uuid.UUID
    ) -> ChatMessage:
        text = body.strip()
        if not text:
            msg = "Write a message first."
            raise ValidationError(msg)
        if len(text) > MAX_REPLY_LENGTH:
            msg = f"A WhatsApp message can have at most {MAX_REPLY_LENGTH} characters."
            raise ValidationError(msg)
        record = await _require(self._repository, conversation_id)
        if _reply_until(record.last_inbound_at, datetime.now(UTC)) is None:
            msg = (
                "WhatsApp only allows a reply within 24 hours of the customer's last message. "
                "Call the customer instead."
            )
            raise ValidationError(msg)
        async with self._agency_line() as line:
            if line is None:
                msg = "Connect your WhatsApp number under Settings before replying."
                raise ValidationError(msg)
            wa_message_id = await line.sender.send_text(
                phone_number_id=line.phone_number_id, to=record.phone_number, body=text
            )
        # A message Meta refused is still logged, so the chat shows what was tried.
        message = await self._repository.record_staff_message(
            to_phone=record.phone_number,
            body=text,
            wa_message_id=wa_message_id,
            status="sent" if wa_message_id is not None else "failed",
            sent_by=staff_id,
        )
        await self._repository.set_assistant_paused(record.phone_number, paused_by=staff_id)
        # Answering a chat means it has been seen.
        await self._repository.mark_read(record.id, up_to=message.created_at)
        await self._unit_of_work.commit()
        return message


class MarkConversationReadUseCase:
    def __init__(self, repository: WhatsAppInboxRepository, unit_of_work: UnitOfWork) -> None:
        self._repository = repository
        self._unit_of_work = unit_of_work

    async def execute(self, conversation_id: uuid.UUID, *, up_to: datetime) -> None:
        """`up_to` is the time of the newest message the screen showed, so one
        that arrived meanwhile stays unread."""
        record = await _require(self._repository, conversation_id)
        await self._repository.mark_read(record.id, up_to=min(up_to, datetime.now(UTC)))
        await self._unit_of_work.commit()


class SetAssistantPausedUseCase:
    def __init__(self, repository: WhatsAppInboxRepository, unit_of_work: UnitOfWork) -> None:
        self._repository = repository
        self._unit_of_work = unit_of_work

    async def execute(
        self, conversation_id: uuid.UUID, *, paused: bool, staff_id: uuid.UUID
    ) -> None:
        record = await _require(self._repository, conversation_id)
        await self._repository.set_assistant_paused(
            record.phone_number, paused_by=staff_id if paused else None
        )
        await self._unit_of_work.commit()
