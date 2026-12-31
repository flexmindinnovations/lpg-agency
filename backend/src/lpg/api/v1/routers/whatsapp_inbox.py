"""The agency's WhatsApp chats (ADR-087). A chat is addressed by id, so no
phone number appears in a URL or an access log.

- `GET  /whatsapp/conversations`                  — chats, newest first (`whatsapp:read`).
- `GET  /whatsapp/conversations/{id}`             — one chat (`whatsapp:read`).
- `GET  /whatsapp/unread`                         — unread count (`whatsapp:read`).
- `POST /whatsapp/conversations/{id}/read`        — mark seen (`whatsapp:read`).
- `POST /whatsapp/conversations/{id}/messages`    — reply (`whatsapp:reply`).
- `PUT  /whatsapp/conversations/{id}/assistant`   — take over / hand back (`whatsapp:reply`).
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from typing import Annotated, cast

from fastapi import APIRouter, Depends

from lpg.api.v1.dependencies.identity import require_permission
from lpg.api.v1.dependencies.unit_of_work import get_unit_of_work
from lpg.api.v1.dependencies.whatsapp import (
    get_whatsapp_agency_line,
    get_whatsapp_inbox_notifier,
    get_whatsapp_inbox_repository,
)
from lpg.api.v1.schemas.whatsapp_inbox import (
    MarkWhatsAppReadRequest,
    SendWhatsAppReplyRequest,
    SetWhatsAppAssistantRequest,
    WhatsAppConversationResponse,
    WhatsAppConversationSummaryResponse,
    WhatsAppMessageResponse,
    WhatsAppUnreadResponse,
)
from lpg.application.common.ports import UnitOfWork
from lpg.application.identity.ports import AuthenticatedPrincipal
from lpg.application.whatsapp.inbox import (
    CONVERSATION_LIMIT,
    AgencyLineProvider,
    GetConversationUseCase,
    MarkConversationReadUseCase,
    SendStaffReplyUseCase,
    SetAssistantPausedUseCase,
    WhatsAppInboxRepository,
)

router = APIRouter(tags=["WhatsApp Inbox"])

_READ = Depends(require_permission("whatsapp:read"))
_REPLY = require_permission("whatsapp:reply")

Repository = Annotated[WhatsAppInboxRepository, Depends(get_whatsapp_inbox_repository)]


@router.get(
    "/whatsapp/conversations",
    response_model=list[WhatsAppConversationSummaryResponse],
    dependencies=[_READ],
    summary="The agency's WhatsApp chats, newest first",
)
async def list_whatsapp_conversations(
    repository: Repository,
) -> list[WhatsAppConversationSummaryResponse]:
    return [
        WhatsAppConversationSummaryResponse(**asdict(summary))
        for summary in await repository.list_conversations(limit=CONVERSATION_LIMIT)
    ]


@router.get(
    "/whatsapp/conversations/{conversation_id}",
    response_model=WhatsAppConversationResponse,
    dependencies=[_READ],
    summary="One WhatsApp chat with its latest messages",
)
async def get_whatsapp_conversation(
    conversation_id: uuid.UUID, repository: Repository
) -> WhatsAppConversationResponse:
    chat = await GetConversationUseCase(repository).execute(conversation_id)
    return WhatsAppConversationResponse(
        id=chat.record.id,
        phone_number=chat.record.phone_number,
        customer_id=chat.record.customer_id,
        customer_name=chat.record.customer_name,
        assistant_paused=chat.record.assistant_paused,
        reply_until=chat.reply_until,
        messages=[WhatsAppMessageResponse(**asdict(m)) for m in chat.messages],
    )


@router.get(
    "/whatsapp/unread",
    response_model=WhatsAppUnreadResponse,
    dependencies=[_READ],
    summary="Customer messages staff have not seen",
)
async def get_whatsapp_unread(repository: Repository) -> WhatsAppUnreadResponse:
    return WhatsAppUnreadResponse(**asdict(await repository.unread_summary()))


@router.post(
    "/whatsapp/conversations/{conversation_id}/read",
    status_code=204,
    dependencies=[_READ],
    summary="Mark a chat as seen",
)
async def mark_whatsapp_read(
    conversation_id: uuid.UUID,
    body: MarkWhatsAppReadRequest,
    repository: Repository,
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
    notify: Annotated[Callable[[], Awaitable[None]], Depends(get_whatsapp_inbox_notifier)],
) -> None:
    await MarkConversationReadUseCase(repository, unit_of_work).execute(
        conversation_id, up_to=body.up_to
    )
    await notify()


@router.post(
    "/whatsapp/conversations/{conversation_id}/messages",
    status_code=201,
    response_model=WhatsAppMessageResponse,
    summary="Reply to a customer (pauses the assistant for this chat)",
    responses={422: {"description": "Window closed, or no WhatsApp number connected."}},
)
async def send_whatsapp_reply(
    conversation_id: uuid.UUID,
    body: SendWhatsAppReplyRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(_REPLY)],
    repository: Repository,
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
    agency_line: Annotated[AgencyLineProvider, Depends(get_whatsapp_agency_line)],
    notify: Annotated[Callable[[], Awaitable[None]], Depends(get_whatsapp_inbox_notifier)],
) -> WhatsAppMessageResponse:
    message = await SendStaffReplyUseCase(repository, unit_of_work, agency_line).execute(
        conversation_id, body=body.body, staff_id=cast("uuid.UUID", principal.user_id)
    )
    await notify()
    return WhatsAppMessageResponse(**asdict(message))


@router.put(
    "/whatsapp/conversations/{conversation_id}/assistant",
    status_code=204,
    summary="Pause the assistant for a chat, or resume it",
)
async def set_whatsapp_assistant(
    conversation_id: uuid.UUID,
    body: SetWhatsAppAssistantRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(_REPLY)],
    repository: Repository,
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
    notify: Annotated[Callable[[], Awaitable[None]], Depends(get_whatsapp_inbox_notifier)],
) -> None:
    await SetAssistantPausedUseCase(repository, unit_of_work).execute(
        conversation_id, paused=body.paused, staff_id=cast("uuid.UUID", principal.user_id)
    )
    await notify()
