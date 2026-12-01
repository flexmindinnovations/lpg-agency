"""An agency's own WhatsApp Cloud API setup (ADR-080).

Every agency has its own WhatsApp Business number, so the number id, access
token and app secret live per tenant, not in platform environment variables.
This module holds the rules; persistence and encryption are behind
`WhatsAppCredentialRepository`.

Secrets are write-only: nothing here returns a stored secret to an API
caller. `WhatsAppSettings` carries "is a secret set" flags only. The verify
token is the one value shown back: it is a handshake string the admin must
paste into Meta, not a secret that protects anything.
"""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Literal, Protocol

from lpg.application.common.errors import NotFoundError, ValidationError

if TYPE_CHECKING:
    import uuid

    from lpg.application.common.ports import UnitOfWork

#: Meta ids are plain digit strings.
_META_ID = re.compile(r"^\d{5,25}$")
#: Meta's app secret is 32 hex characters; tolerate other lengths.
_APP_SECRET = re.compile(r"^[A-Za-z0-9]{16,128}$")
#: Access tokens are long, URL-safe-ish strings with no whitespace.
_ACCESS_TOKEN = re.compile(r"^[A-Za-z0-9_\-.=]{20,1024}$")

#: Where inbound messages are handled: the agency's own number, the platform's
#: shared Meta credentials (`LPG_WHATSAPP_*`), or nowhere.
Source = Literal["agency", "platform", "none"]


@dataclass(frozen=True, slots=True)
class StoredWhatsAppCredentials:
    """Decrypted, in memory only. Never serialise this into a response."""

    tenant_id: uuid.UUID
    phone_number_id: str
    waba_id: str | None
    access_token: str
    app_secret: str
    verify_token: str
    webhook_token: str
    enabled: bool
    updated_at: datetime
    updated_by: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class WhatsAppSettings:
    configured: bool
    source: Source = "none"
    enabled: bool = False
    phone_number_id: str = ""
    waba_id: str = ""
    has_access_token: bool = False
    has_app_secret: bool = False
    verify_token: str = ""
    webhook_token: str = ""
    updated_at: datetime | None = None


class WhatsAppApiError(Exception):
    """Meta rejected a request or could not be reached. The message is safe to
    show an admin: it never contains the token."""


@dataclass(frozen=True, slots=True)
class WhatsAppNumberProfile:
    """What Meta says about the saved number, from one authenticated call."""

    display_phone_number: str
    verified_name: str


class WhatsAppCredentialRepository(Protocol):
    """One row per tenant; encrypts on the way in and decrypts on the way out."""

    async def get(self) -> StoredWhatsAppCredentials | None: ...

    async def save(self, credentials: StoredWhatsAppCredentials) -> None:
        """Insert or replace the tenant's credentials. Raises `ValidationError`
        when another agency already uses the phone number id."""

    async def delete(self) -> bool:
        """`True` if a row existed."""


class WhatsAppWebhookTenantResolver(Protocol):
    """Opaque webhook URL token -> tenant (the webhook has no JWT)."""

    async def resolve(self, token: str) -> uuid.UUID | None: ...


def new_webhook_token() -> str:
    return secrets.token_urlsafe(24)


def new_verify_token() -> str:
    return secrets.token_urlsafe(24)


def to_settings(stored: StoredWhatsAppCredentials | None, *, fallback: Source) -> WhatsAppSettings:
    if stored is None:
        return WhatsAppSettings(configured=False, source=fallback)
    return WhatsAppSettings(
        configured=True,
        source="agency",
        enabled=stored.enabled,
        phone_number_id=stored.phone_number_id,
        waba_id=stored.waba_id or "",
        has_access_token=bool(stored.access_token),
        has_app_secret=bool(stored.app_secret),
        verify_token=stored.verify_token,
        webhook_token=stored.webhook_token,
        updated_at=stored.updated_at,
    )


class GetWhatsAppSettingsUseCase:
    def __init__(self, repository: WhatsAppCredentialRepository) -> None:
        self._repository = repository

    async def execute(self, *, fallback: Source) -> WhatsAppSettings:
        return to_settings(await self._repository.get(), fallback=fallback)


@dataclass(frozen=True, slots=True)
class SetWhatsAppCredentialsCommand:
    tenant_id: uuid.UUID
    updated_by: uuid.UUID | None
    #: Blank keeps the saved number id.
    phone_number_id: str = ""
    #: `None` keeps the saved value; an empty string clears it.
    waba_id: str | None = None
    #: Blank keeps the saved token.
    access_token: str = ""
    #: Blank keeps the saved secret.
    app_secret: str = ""
    enabled: bool = True


class SetWhatsAppCredentialsUseCase:
    def __init__(
        self,
        repository: WhatsAppCredentialRepository,
        unit_of_work: UnitOfWork,
        *,
        fallback: Source,
    ) -> None:
        self._repository = repository
        self._unit_of_work = unit_of_work
        self._fallback = fallback

    async def execute(self, command: SetWhatsAppCredentialsCommand) -> WhatsAppSettings:
        existing = await self._repository.get()

        phone_number_id = command.phone_number_id.strip() or (
            existing.phone_number_id if existing else ""
        )
        if not _META_ID.match(phone_number_id):
            msg = (
                "The phone number ID is a number of 5 to 25 digits "
                "(Meta > WhatsApp > API Setup > Phone number ID), not the phone number itself."
            )
            raise ValidationError(msg)

        waba_id = (
            (existing.waba_id if existing else None)
            if command.waba_id is None
            else command.waba_id.strip() or None
        )
        if waba_id is not None and not _META_ID.match(waba_id):
            msg = "The WhatsApp Business Account ID is a number of 5 to 25 digits."
            raise ValidationError(msg)

        access_token = command.access_token.strip()
        if access_token:
            if not _ACCESS_TOKEN.match(access_token):
                msg = "That does not look like a Meta access token. Paste the whole token."
                raise ValidationError(msg)
        elif existing is None:
            msg = "Enter the access token from Meta."
            raise ValidationError(msg)
        else:
            access_token = existing.access_token

        app_secret = command.app_secret.strip()
        if app_secret:
            if not _APP_SECRET.match(app_secret):
                msg = "The app secret is letters and digits only (Meta > App settings > Basic)."
                raise ValidationError(msg)
        elif existing is None:
            msg = (
                "Enter the app secret from Meta; it is how we check messages really come from Meta."
            )
            raise ValidationError(msg)
        else:
            app_secret = existing.app_secret

        stored = StoredWhatsAppCredentials(
            tenant_id=command.tenant_id,
            phone_number_id=phone_number_id,
            waba_id=waba_id,
            access_token=access_token,
            app_secret=app_secret,
            verify_token=existing.verify_token if existing else new_verify_token(),
            webhook_token=existing.webhook_token if existing else new_webhook_token(),
            enabled=command.enabled,
            updated_at=datetime.now(UTC),
            updated_by=command.updated_by,
        )
        await self._repository.save(stored)
        await self._unit_of_work.commit()
        return to_settings(stored, fallback=self._fallback)


class RemoveWhatsAppCredentialsUseCase:
    def __init__(self, repository: WhatsAppCredentialRepository, unit_of_work: UnitOfWork) -> None:
        self._repository = repository
        self._unit_of_work = unit_of_work

    async def execute(self) -> None:
        if not await self._repository.delete():
            msg = "This agency has no WhatsApp setup saved."
            raise NotFoundError(msg)
        await self._unit_of_work.commit()


class RotateWhatsAppWebhookUseCase:
    """New webhook URL and verify token, e.g. after they leaked. The old URL
    stops working at once; the agency must register the new pair in Meta.
    """

    def __init__(
        self,
        repository: WhatsAppCredentialRepository,
        unit_of_work: UnitOfWork,
        *,
        fallback: Source,
    ) -> None:
        self._repository = repository
        self._unit_of_work = unit_of_work
        self._fallback = fallback

    async def execute(self, *, updated_by: uuid.UUID | None) -> WhatsAppSettings:
        existing = await self._repository.get()
        if existing is None:
            msg = "Save your WhatsApp setup first."
            raise NotFoundError(msg)
        rotated = StoredWhatsAppCredentials(
            tenant_id=existing.tenant_id,
            phone_number_id=existing.phone_number_id,
            waba_id=existing.waba_id,
            access_token=existing.access_token,
            app_secret=existing.app_secret,
            verify_token=new_verify_token(),
            webhook_token=new_webhook_token(),
            enabled=existing.enabled,
            updated_at=datetime.now(UTC),
            updated_by=updated_by,
        )
        await self._repository.save(rotated)
        await self._unit_of_work.commit()
        return to_settings(rotated, fallback=self._fallback)
