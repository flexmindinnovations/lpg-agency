"""SQLAlchemy implementation of
`lpg.application.whatsapp.ports.WhatsAppConversationRepository` (ADR-055).

Tenant-scoped by RLS on the `messaging.*` tables; `tenant_id` is still
written explicitly on insert, from the Unit of Work's tenant context, because
RLS checks it but does not fill it in.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased

from lpg.application.common.errors import ValidationError
from lpg.application.whatsapp.credentials import StoredWhatsAppCredentials
from lpg.application.whatsapp.inbox import (
    ChatMessage,
    ConversationRecord,
    ConversationSummary,
    LatestUnread,
    UnreadSummary,
)
from lpg.application.whatsapp.ports import (
    ConversationEntry,
    ConversationMenuState,
    PendingOrderQuote,
)
from lpg.infrastructure.persistence.models.customer import CustomerModel
from lpg.infrastructure.persistence.models.identity import IdentityUserModel
from lpg.infrastructure.persistence.models.whatsapp import (
    WhatsAppConversationModel,
    WhatsAppCredentialModel,
    WhatsAppMessageModel,
)

if TYPE_CHECKING:
    from sqlalchemy import Select

    from lpg.application.customer.ports import FieldEncryptor
    from lpg.application.whatsapp.inbox import Sender
    from lpg.application.whatsapp.ports import InboundWhatsAppMessage
    from lpg.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork


class SqlAlchemyWhatsAppConversationRepository:
    def __init__(self, unit_of_work: SqlAlchemyUnitOfWork) -> None:
        self._uow = unit_of_work

    @property
    def _tenant_id(self) -> uuid.UUID:
        return self._uow.tenant_context.tenant_id

    async def record_inbound(self, message: InboundWhatsAppMessage) -> bool:
        stmt = (
            pg_insert(WhatsAppMessageModel)
            .values(
                id=uuid.uuid4(),
                tenant_id=self._tenant_id,
                direction="inbound",
                phone_number=message.from_phone,
                body=message.text,
                wa_message_id=message.wa_message_id,
                status="received",
            )
            .on_conflict_do_nothing(constraint="uq_whatsapp_message_wa_id")
            .returning(WhatsAppMessageModel.id)
        )
        result = await self._uow.session.execute(stmt)
        if result.scalar_one_or_none() is None:
            return False
        await self._uow.session.execute(
            pg_insert(WhatsAppConversationModel)
            .values(tenant_id=self._tenant_id, phone_number=message.from_phone)
            .on_conflict_do_nothing(index_elements=["tenant_id", "phone_number"])
        )
        return True

    async def is_assistant_paused(self, phone: str) -> bool:
        stmt = select(WhatsAppConversationModel.assistant_paused_at).where(
            WhatsAppConversationModel.phone_number == phone
        )
        return (await self._uow.session.execute(stmt)).scalar_one_or_none() is not None

    async def menu_state(self, phone: str) -> ConversationMenuState:
        stmt = select(WhatsAppConversationModel.language, WhatsAppConversationModel.awaiting).where(
            WhatsAppConversationModel.phone_number == phone
        )
        row = (await self._uow.session.execute(stmt)).one_or_none()
        if row is None:
            return ConversationMenuState()
        return ConversationMenuState(language=row.language, awaiting=row.awaiting)

    async def set_language(self, phone: str, language: str) -> None:
        await self._set_conversation(phone, language=language)

    async def set_awaiting(self, phone: str, awaiting: str | None) -> None:
        await self._set_conversation(phone, awaiting=awaiting)

    async def hand_to_staff(self, phone: str) -> None:
        await self._set_conversation(phone, assistant_paused_at=datetime.now(UTC))

    async def _set_conversation(self, phone: str, **values: Any) -> None:
        await self._uow.session.execute(
            update(WhatsAppConversationModel)
            .where(WhatsAppConversationModel.phone_number == phone)
            .values(**values)
        )

    async def record_outbound(
        self, *, to_phone: str, body: str, wa_message_id: str | None, status: str
    ) -> None:
        self._uow.session.add(
            WhatsAppMessageModel(
                id=uuid.uuid4(),
                tenant_id=self._tenant_id,
                direction="outbound",
                phone_number=to_phone,
                body=body,
                wa_message_id=wa_message_id,
                status=status,
            )
        )

    async def list_recent(
        self, phone: str, *, since: datetime, limit: int
    ) -> list[ConversationEntry]:
        stmt = (
            select(WhatsAppMessageModel)
            .where(
                WhatsAppMessageModel.phone_number == phone,
                WhatsAppMessageModel.created_at >= since,
            )
            .order_by(WhatsAppMessageModel.created_at.desc(), WhatsAppMessageModel.id.desc())
            .limit(limit)
        )
        rows = (await self._uow.session.execute(stmt)).scalars().all()
        return [
            ConversationEntry(
                direction="inbound" if row.direction == "inbound" else "outbound",
                body=row.body,
                created_at=row.created_at,
            )
            for row in reversed(rows)
        ]

    async def lock_pending_quote(self, phone: str) -> PendingOrderQuote | None:
        stmt = (
            select(WhatsAppConversationModel.pending_quote)
            .where(WhatsAppConversationModel.phone_number == phone)
            .with_for_update()
        )
        raw = (await self._uow.session.execute(stmt)).scalar_one_or_none()
        return _quote_from_json(raw) if raw else None

    async def set_pending_quote(self, phone: str, quote: PendingOrderQuote | None) -> None:
        payload = _quote_to_json(quote) if quote is not None else None
        now = datetime.now(UTC)
        stmt = (
            pg_insert(WhatsAppConversationModel)
            .values(
                tenant_id=self._tenant_id,
                phone_number=phone,
                pending_quote=payload,
                updated_at=now,
            )
            .on_conflict_do_update(
                index_elements=["tenant_id", "phone_number"],
                set_={"pending_quote": payload, "updated_at": now},
            )
        )
        await self._uow.session.execute(stmt)


def _quote_to_json(quote: PendingOrderQuote) -> dict[str, Any]:
    return {
        "cylinder_type_id": str(quote.cylinder_type_id),
        "cylinder_type_name": quote.cylinder_type_name,
        "quantity": quote.quantity,
        "address_id": str(quote.address_id),
        "address_line": quote.address_line,
        "latitude": quote.latitude,
        "longitude": quote.longitude,
        "requested_date": quote.requested_date.isoformat(),
        "payment_method": quote.payment_method,
        "estimated_unit_price": (
            str(quote.estimated_unit_price) if quote.estimated_unit_price is not None else None
        ),
        "quoted_at": quote.quoted_at.isoformat(),
    }


def _quote_from_json(raw: dict[str, Any]) -> PendingOrderQuote:
    price = raw.get("estimated_unit_price")
    return PendingOrderQuote(
        cylinder_type_id=uuid.UUID(raw["cylinder_type_id"]),
        cylinder_type_name=raw["cylinder_type_name"],
        quantity=int(raw["quantity"]),
        address_id=uuid.UUID(raw["address_id"]),
        address_line=raw["address_line"],
        latitude=raw.get("latitude"),
        longitude=raw.get("longitude"),
        requested_date=date.fromisoformat(raw["requested_date"]),
        payment_method=raw["payment_method"],
        estimated_unit_price=Decimal(price) if price is not None else None,
        quoted_at=datetime.fromisoformat(raw["quoted_at"]),
    )


class SqlAlchemyWhatsAppInboxRepository:
    """`WhatsAppInboxRepository` (ADR-087). Customer and staff names are read
    alongside, matched by phone number and user id; RLS keeps every table to
    the unit of work's tenant."""

    def __init__(self, unit_of_work: SqlAlchemyUnitOfWork) -> None:
        self._uow = unit_of_work

    @property
    def _tenant_id(self) -> uuid.UUID:
        return self._uow.tenant_context.tenant_id

    async def list_conversations(self, *, limit: int) -> list[ConversationSummary]:
        latest = (
            select(WhatsAppMessageModel)
            .distinct(WhatsAppMessageModel.phone_number)
            .order_by(
                WhatsAppMessageModel.phone_number,
                WhatsAppMessageModel.created_at.desc(),
                WhatsAppMessageModel.id.desc(),
            )
            .subquery()
        )
        message = aliased(WhatsAppMessageModel, latest)
        stmt = (
            select(WhatsAppConversationModel, message)
            .join(message, message.phone_number == WhatsAppConversationModel.phone_number)
            .order_by(message.created_at.desc())
            .limit(limit)
        )
        rows = (await self._uow.session.execute(stmt)).all()
        customers = await self._customers_by_phone([c.phone_number for c, _ in rows])
        unread = {
            conversation_id: count
            for conversation_id, _, count, _ in (
                await self._uow.session.execute(self._unread_by_chat())
            ).all()
        }
        summaries = []
        for conversation, last in rows:
            customer = customers.get(conversation.phone_number)
            summaries.append(
                ConversationSummary(
                    id=conversation.id,
                    phone_number=conversation.phone_number,
                    customer_id=customer[0] if customer else None,
                    customer_name=customer[1] if customer else None,
                    last_message=last.body,
                    last_sender=_sender_of(last),
                    last_message_at=last.created_at,
                    assistant_paused=conversation.assistant_paused_at is not None,
                    unread_count=unread.get(conversation.id, 0),
                )
            )
        return summaries

    def _unread_by_chat(self) -> Select[tuple[uuid.UUID, str, int, datetime]]:
        """Per chat with unread customer messages: id, phone, count, newest."""
        conversation = WhatsAppConversationModel
        message = WhatsAppMessageModel
        return (
            select(
                conversation.id,
                conversation.phone_number,
                func.count(message.id),
                func.max(message.created_at),
            )
            .join(message, message.phone_number == conversation.phone_number)
            .where(
                message.direction == "inbound",
                or_(
                    conversation.staff_read_at.is_(None),
                    message.created_at > conversation.staff_read_at,
                ),
            )
            .group_by(conversation.id, conversation.phone_number)
        )

    async def unread_summary(self) -> UnreadSummary:
        rows = (await self._uow.session.execute(self._unread_by_chat())).all()
        if not rows:
            return UnreadSummary(messages=0, latest=None)
        conversation_id, phone, _, at = max(rows, key=lambda row: row[3])
        customer = (await self._customers_by_phone([phone])).get(phone)
        return UnreadSummary(
            messages=sum(row[2] for row in rows),
            latest=LatestUnread(conversation_id, customer[1] if customer else phone, at),
        )

    async def mark_read(self, conversation_id: uuid.UUID, *, up_to: datetime) -> None:
        await self._uow.session.execute(
            update(WhatsAppConversationModel)
            .where(WhatsAppConversationModel.id == conversation_id)
            # GREATEST ignores NULL, so a first read just takes `up_to`.
            .values(staff_read_at=func.greatest(WhatsAppConversationModel.staff_read_at, up_to))
        )

    async def get_conversation(self, conversation_id: uuid.UUID) -> ConversationRecord | None:
        stmt = select(WhatsAppConversationModel).where(
            WhatsAppConversationModel.id == conversation_id
        )
        row = (await self._uow.session.execute(stmt)).scalar_one_or_none()
        if row is None:
            return None
        last_inbound_at = (
            await self._uow.session.execute(
                select(func.max(WhatsAppMessageModel.created_at)).where(
                    WhatsAppMessageModel.phone_number == row.phone_number,
                    WhatsAppMessageModel.direction == "inbound",
                )
            )
        ).scalar_one_or_none()
        customer = (await self._customers_by_phone([row.phone_number])).get(row.phone_number)
        return ConversationRecord(
            id=row.id,
            phone_number=row.phone_number,
            customer_id=customer[0] if customer else None,
            customer_name=customer[1] if customer else None,
            assistant_paused=row.assistant_paused_at is not None,
            last_inbound_at=last_inbound_at,
        )

    async def list_messages(self, phone: str, *, limit: int) -> list[ChatMessage]:
        stmt = (
            select(WhatsAppMessageModel)
            .where(WhatsAppMessageModel.phone_number == phone)
            .order_by(WhatsAppMessageModel.created_at.desc(), WhatsAppMessageModel.id.desc())
            .limit(limit)
        )
        rows = (await self._uow.session.execute(stmt)).scalars().all()
        names = await self._staff_names({row.sent_by for row in rows if row.sent_by})
        return [_chat_message(row, names) for row in reversed(rows)]

    async def record_staff_message(
        self,
        *,
        to_phone: str,
        body: str,
        wa_message_id: str | None,
        status: str,
        sent_by: uuid.UUID,
    ) -> ChatMessage:
        row = WhatsAppMessageModel(
            id=uuid.uuid4(),
            tenant_id=self._tenant_id,
            direction="outbound",
            phone_number=to_phone,
            body=body,
            wa_message_id=wa_message_id,
            status=status,
            sent_by=sent_by,
            created_at=datetime.now(UTC),
        )
        self._uow.session.add(row)
        await self._uow.session.flush()
        return _chat_message(row, await self._staff_names({sent_by}))

    async def set_assistant_paused(self, phone: str, *, paused_by: uuid.UUID | None) -> None:
        await self._uow.session.execute(
            update(WhatsAppConversationModel)
            .where(WhatsAppConversationModel.phone_number == phone)
            .values(
                assistant_paused_at=datetime.now(UTC) if paused_by else None,
                assistant_paused_by=paused_by,
                pending_quote=None,
                updated_at=datetime.now(UTC),
            )
        )

    async def _customers_by_phone(self, phones: list[str]) -> dict[str, tuple[uuid.UUID, str]]:
        if not phones:
            return {}
        stmt = select(CustomerModel.phone_number, CustomerModel.id, CustomerModel.full_name).where(
            CustomerModel.phone_number.in_(phones), CustomerModel.is_deleted.is_(False)
        )
        rows = (await self._uow.session.execute(stmt)).all()
        return {phone: (customer_id, name) for phone, customer_id, name in rows}

    async def _staff_names(self, user_ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
        if not user_ids:
            return {}
        stmt = select(
            IdentityUserModel.id, IdentityUserModel.display_name, IdentityUserModel.email
        ).where(IdentityUserModel.id.in_(user_ids))
        rows = (await self._uow.session.execute(stmt)).all()
        return {user_id: name or email or "Staff" for user_id, name, email in rows}


def _sender_of(row: WhatsAppMessageModel) -> Sender:
    if row.direction == "inbound":
        return "customer"
    return "staff" if row.sent_by else "assistant"


def _chat_message(row: WhatsAppMessageModel, names: dict[uuid.UUID, str]) -> ChatMessage:
    sender = _sender_of(row)
    return ChatMessage(
        id=row.id,
        sender=sender,
        sender_name=names.get(row.sent_by, "Staff") if row.sent_by else None,
        body=row.body,
        status=row.status,
        created_at=row.created_at,
    )


class SqlAlchemyWhatsAppCredentialRepository:
    """`WhatsAppCredentialRepository` over `messaging.whatsapp_credential`
    (ADR-080). Secrets are Fernet-encrypted on the way in and decrypted on
    the way out; RLS confines every call to the unit of work's tenant.
    """

    def __init__(self, uow: SqlAlchemyUnitOfWork, encryptor: FieldEncryptor) -> None:
        self._uow = uow
        self._session = uow.session
        self._encryptor = encryptor

    async def _row(self) -> WhatsAppCredentialModel | None:
        return (await self._session.execute(select(WhatsAppCredentialModel))).scalar_one_or_none()

    async def get(self) -> StoredWhatsAppCredentials | None:
        row = await self._row()
        if row is None:
            return None
        return StoredWhatsAppCredentials(
            tenant_id=row.tenant_id,
            phone_number_id=row.phone_number_id,
            waba_id=row.waba_id,
            access_token=self._encryptor.decrypt(row.access_token_encrypted),
            app_secret=self._encryptor.decrypt(row.app_secret_encrypted),
            verify_token=row.verify_token,
            webhook_token=row.webhook_token,
            enabled=row.enabled,
            updated_at=row.updated_at,
            updated_by=row.updated_by,
        )

    async def save(self, credentials: StoredWhatsAppCredentials) -> None:
        row = await self._row()
        if row is None:
            self._session.add(
                WhatsAppCredentialModel(
                    id=uuid.uuid4(),
                    tenant_id=credentials.tenant_id,
                    phone_number_id=credentials.phone_number_id,
                    waba_id=credentials.waba_id,
                    access_token_encrypted=self._encryptor.encrypt(credentials.access_token),
                    app_secret_encrypted=self._encryptor.encrypt(credentials.app_secret),
                    verify_token=credentials.verify_token,
                    webhook_token=credentials.webhook_token,
                    enabled=credentials.enabled,
                    updated_at=credentials.updated_at,
                    updated_by=credentials.updated_by,
                )
            )
        else:
            # Fernet is non-deterministic: re-encrypting an unchanged secret
            # would make every save look like a secret change in the audit log.
            if self._encryptor.decrypt(row.access_token_encrypted) != credentials.access_token:
                row.access_token_encrypted = self._encryptor.encrypt(credentials.access_token)
            if self._encryptor.decrypt(row.app_secret_encrypted) != credentials.app_secret:
                row.app_secret_encrypted = self._encryptor.encrypt(credentials.app_secret)
            row.phone_number_id = credentials.phone_number_id
            row.waba_id = credentials.waba_id
            row.verify_token = credentials.verify_token
            row.webhook_token = credentials.webhook_token
            row.enabled = credentials.enabled
            row.updated_at = credentials.updated_at
            row.updated_by = credentials.updated_by
            row.version += 1
        try:
            await self._session.flush()
        except IntegrityError as exc:
            # RLS hides other agencies' rows, so the unique index on
            # `phone_number_id` is the only place a clash can be seen.
            msg = "This WhatsApp number is already connected to another agency."
            raise ValidationError(msg) from exc

    async def delete(self) -> bool:
        row = await self._row()
        if row is None:
            return False
        await self._session.delete(row)
        await self._session.flush()
        return True
