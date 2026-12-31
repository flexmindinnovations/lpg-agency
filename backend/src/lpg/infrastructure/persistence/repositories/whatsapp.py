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

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError

from lpg.application.common.errors import ValidationError
from lpg.application.whatsapp.credentials import StoredWhatsAppCredentials
from lpg.application.whatsapp.ports import ConversationEntry, PendingOrderQuote
from lpg.infrastructure.persistence.models.whatsapp import (
    WhatsAppConversationModel,
    WhatsAppCredentialModel,
    WhatsAppMessageModel,
)

if TYPE_CHECKING:
    from lpg.application.customer.ports import FieldEncryptor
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
        return result.scalar_one_or_none() is not None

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
