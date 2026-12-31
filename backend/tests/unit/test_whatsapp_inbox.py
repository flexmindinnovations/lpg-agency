"""Staff replies and hand-over in the WhatsApp inbox (ADR-087)."""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest

from lpg.application.common.errors import NotFoundError, ValidationError
from lpg.application.whatsapp.inbox import (
    AgencyLine,
    ChatMessage,
    ConversationRecord,
    GetConversationUseCase,
    MarkConversationReadUseCase,
    SendStaffReplyUseCase,
    SetAssistantPausedUseCase,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from lpg.application.whatsapp.ports import Choice

PHONE = "+919876543210"
STAFF = uuid.uuid4()


class FakeInbox:
    def __init__(self, *, last_inbound_at: datetime | None) -> None:
        self.record = ConversationRecord(
            id=uuid.uuid4(),
            phone_number=PHONE,
            customer_id=None,
            customer_name=None,
            assistant_paused=False,
            last_inbound_at=last_inbound_at,
        )
        self.sent: list[ChatMessage] = []
        self.paused_by: list[uuid.UUID | None] = []
        self.read_up_to: list[datetime] = []

    async def mark_read(self, conversation_id: uuid.UUID, *, up_to: datetime) -> None:  # noqa: ARG002
        self.read_up_to.append(up_to)

    async def get_conversation(self, conversation_id: uuid.UUID) -> ConversationRecord | None:
        return self.record if conversation_id == self.record.id else None

    async def list_messages(self, phone: str, *, limit: int) -> list[ChatMessage]:  # noqa: ARG002
        return self.sent

    async def record_staff_message(
        self,
        *,
        to_phone: str,  # noqa: ARG002
        body: str,
        wa_message_id: str | None,  # noqa: ARG002
        status: str,
        sent_by: uuid.UUID,  # noqa: ARG002
    ) -> ChatMessage:
        message = ChatMessage(uuid.uuid4(), "staff", "Asha", body, status, datetime.now(UTC))
        self.sent.append(message)
        return message

    async def set_assistant_paused(self, phone: str, *, paused_by: uuid.UUID | None) -> None:  # noqa: ARG002
        self.paused_by.append(paused_by)


class FakeUnitOfWork:
    def __init__(self) -> None:
        self.commits = 0

    async def commit(self) -> None:
        self.commits += 1


class FakeSender:
    def __init__(self, message_id: str | None = "wamid.out") -> None:
        self.message_id = message_id
        self.sent: list[tuple[str, str, str]] = []

    async def send_choices(
        self,
        *,
        phone_number_id: str,
        to: str,
        body: str,
        choices: tuple[Choice, ...],  # noqa: ARG002
        button_label: str,  # noqa: ARG002
    ) -> str | None:
        return await self.send_text(phone_number_id=phone_number_id, to=to, body=body)

    async def send_text(self, *, phone_number_id: str, to: str, body: str) -> str | None:
        self.sent.append((phone_number_id, to, body))
        return self.message_id


def _line(sender: FakeSender | None):  # type: ignore[no-untyped-def]
    @asynccontextmanager
    async def open_line() -> AsyncIterator[AgencyLine | None]:
        yield AgencyLine("12345", sender) if sender else None

    return open_line


def _recent() -> datetime:
    return datetime.now(UTC) - timedelta(hours=1)


async def test_a_reply_is_sent_logged_and_pauses_the_assistant() -> None:
    inbox, uow, sender = FakeInbox(last_inbound_at=_recent()), FakeUnitOfWork(), FakeSender()

    message = await SendStaffReplyUseCase(inbox, uow, _line(sender)).execute(  # type: ignore[arg-type]
        inbox.record.id, body="  On its way  ", staff_id=STAFF
    )

    assert sender.sent == [("12345", PHONE, "On its way")]
    assert message.status == "sent"
    assert inbox.paused_by == [STAFF]
    assert inbox.read_up_to == [message.created_at]
    assert uow.commits == 1


async def test_a_reply_meta_refuses_is_logged_as_failed() -> None:
    inbox = FakeInbox(last_inbound_at=_recent())

    message = await SendStaffReplyUseCase(inbox, FakeUnitOfWork(), _line(FakeSender(None))).execute(  # type: ignore[arg-type]
        inbox.record.id, body="Hello", staff_id=STAFF
    )

    assert message.status == "failed"


@pytest.mark.parametrize("last_inbound_at", [None, datetime.now(UTC) - timedelta(hours=25)])
async def test_no_reply_outside_the_24_hour_window(last_inbound_at: datetime | None) -> None:
    inbox, sender = FakeInbox(last_inbound_at=last_inbound_at), FakeSender()

    with pytest.raises(ValidationError, match="24 hours"):
        await SendStaffReplyUseCase(inbox, FakeUnitOfWork(), _line(sender)).execute(  # type: ignore[arg-type]
            inbox.record.id, body="Hello", staff_id=STAFF
        )

    assert sender.sent == []
    assert inbox.paused_by == []


async def test_no_reply_without_a_number_or_an_empty_message() -> None:
    inbox = FakeInbox(last_inbound_at=_recent())
    use_case = SendStaffReplyUseCase(inbox, FakeUnitOfWork(), _line(None))  # type: ignore[arg-type]

    with pytest.raises(ValidationError, match="Connect your WhatsApp number"):
        await use_case.execute(inbox.record.id, body="Hello", staff_id=STAFF)
    with pytest.raises(ValidationError, match="Write a message"):
        await use_case.execute(inbox.record.id, body="   ", staff_id=STAFF)

    assert inbox.sent == []


async def test_the_chat_says_until_when_it_can_be_answered() -> None:
    last = _recent()
    inbox = FakeInbox(last_inbound_at=last)

    chat = await GetConversationUseCase(inbox).execute(inbox.record.id)  # type: ignore[arg-type]

    assert chat.reply_until == last + timedelta(hours=24)
    with pytest.raises(NotFoundError):
        await GetConversationUseCase(inbox).execute(uuid.uuid4())  # type: ignore[arg-type]


async def test_marking_read_never_reaches_into_the_future() -> None:
    inbox = FakeInbox(last_inbound_at=_recent())

    await MarkConversationReadUseCase(inbox, FakeUnitOfWork()).execute(  # type: ignore[arg-type]
        inbox.record.id, up_to=datetime.now(UTC) + timedelta(days=1)
    )

    assert inbox.read_up_to[0] <= datetime.now(UTC)


async def test_hand_over_and_back() -> None:
    inbox, uow = FakeInbox(last_inbound_at=None), FakeUnitOfWork()
    use_case = SetAssistantPausedUseCase(inbox, uow)  # type: ignore[arg-type]

    await use_case.execute(inbox.record.id, paused=True, staff_id=STAFF)
    await use_case.execute(inbox.record.id, paused=False, staff_id=STAFF)

    assert inbox.paused_by == [STAFF, None]
    assert uow.commits == 2
