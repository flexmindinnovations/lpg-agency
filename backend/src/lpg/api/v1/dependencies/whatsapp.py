"""Dependencies for the per-agency WhatsApp setup (ADR-080)."""

from __future__ import annotations

import typing
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Annotated

from fastapi import Depends

from lpg.api.v1.dependencies.identity import get_current_principal
from lpg.api.v1.dependencies.payments import get_field_encryptor
from lpg.api.v1.dependencies.unit_of_work import get_unit_of_work
from lpg.application.common.ports import UnitOfWork
from lpg.application.customer.ports import FieldEncryptor
from lpg.application.identity.ports import AuthenticatedPrincipal
from lpg.application.whatsapp.credentials import (
    Source,
    StoredWhatsAppCredentials,
    WhatsAppCredentialRepository,
    WhatsAppNumberProfile,
    WhatsAppWebhookTenantResolver,
)
from lpg.application.whatsapp.inbox import (
    AgencyLine,
    AgencyLineProvider,
    WhatsAppInboxRepository,
)

if typing.TYPE_CHECKING:
    import uuid


def get_whatsapp_credential_repository(
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
    encryptor: Annotated[FieldEncryptor, Depends(get_field_encryptor)],
) -> WhatsAppCredentialRepository:
    from lpg.infrastructure.persistence.repositories.whatsapp import (
        SqlAlchemyWhatsAppCredentialRepository,
    )
    from lpg.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork

    return SqlAlchemyWhatsAppCredentialRepository(
        typing.cast("SqlAlchemyUnitOfWork", unit_of_work), encryptor
    )


def get_whatsapp_fallback() -> Source:
    """What an agency without its own setup gets, for the Settings page."""
    from lpg.config.settings import get_settings

    s = get_settings()
    shared = (
        s.whatsapp_access_token is not None
        and s.whatsapp_app_secret is not None
        and s.whatsapp_verify_token is not None
    )
    return "platform" if shared else "none"


WhatsAppProfileChecker = Callable[[StoredWhatsAppCredentials], Awaitable[WhatsAppNumberProfile]]


def get_whatsapp_profile_checker() -> WhatsAppProfileChecker:
    from lpg.config.settings import get_settings
    from lpg.infrastructure.whatsapp.cloud_api import fetch_number_profile

    version = get_settings().whatsapp_graph_api_version

    async def _check(credentials: StoredWhatsAppCredentials) -> WhatsAppNumberProfile:
        return await fetch_number_profile(
            access_token=credentials.access_token,
            api_version=version,
            phone_number_id=credentials.phone_number_id,
        )

    return _check


def get_whatsapp_webhook_tenant_resolver() -> WhatsAppWebhookTenantResolver:
    from lpg.api.app import get_app_state
    from lpg.infrastructure.whatsapp.credential_resolver import WhatsAppCredentialTenantResolver

    database = get_app_state().database
    if database is None:
        msg = "Database is not connected — the application lifespan has not run."
        raise RuntimeError(msg)
    return WhatsAppCredentialTenantResolver(database)


WhatsAppCredentialScopeFactory = Callable[
    ["uuid.UUID"], AbstractAsyncContextManager[WhatsAppCredentialRepository]
]


def get_whatsapp_credential_scope_factory() -> WhatsAppCredentialScopeFactory:
    """A credential repository bound to a fresh read session for the tenant a
    webhook URL named — RLS confines it to that tenant's row."""
    from lpg.api.app import get_app_state
    from lpg.application.common.tenant import RequestTenantContext
    from lpg.infrastructure.persistence.repositories.whatsapp import (
        SqlAlchemyWhatsAppCredentialRepository,
    )
    from lpg.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork

    state = get_app_state()
    database = state.database
    if database is None:
        msg = "Database is not connected — the application lifespan has not run."
        raise RuntimeError(msg)

    @asynccontextmanager
    async def _factory(tenant_id: uuid.UUID) -> AsyncGenerator[WhatsAppCredentialRepository]:
        tenant_context = RequestTenantContext(tenant_id=tenant_id)
        async for session in database.open_session(tenant_id=tenant_id):
            uow = SqlAlchemyUnitOfWork(
                session, tenant_context, event_dispatcher=state.event_dispatcher
            )
            async with uow:
                yield SqlAlchemyWhatsAppCredentialRepository(uow, get_field_encryptor())

    return _factory


def get_whatsapp_inbox_repository(
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> WhatsAppInboxRepository:
    from lpg.infrastructure.persistence.repositories.whatsapp import (
        SqlAlchemyWhatsAppInboxRepository,
    )
    from lpg.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork

    return SqlAlchemyWhatsAppInboxRepository(typing.cast("SqlAlchemyUnitOfWork", unit_of_work))


def get_whatsapp_agency_line(
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    repository: Annotated[
        WhatsAppCredentialRepository, Depends(get_whatsapp_credential_repository)
    ],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> AgencyLineProvider:
    """The agency's own number when it saved one, else the platform's shared
    number if that number is linked to this agency."""
    from lpg.api.app import get_app_state
    from lpg.application.tenant.tenant_configuration import (
        GetEffectiveTenantConfigurationQuery,
        GetEffectiveTenantConfigurationUseCase,
    )
    from lpg.config.settings import get_settings
    from lpg.infrastructure.persistence.repositories.tenant import (
        SqlAlchemyTenantConfigurationRepository,
    )
    from lpg.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork
    from lpg.infrastructure.whatsapp.cloud_api import build_tenant_sender
    from lpg.infrastructure.whatsapp.tenant_resolver import SqlAlchemyWhatsAppTenantResolver

    settings = get_settings()

    async def _platform_number_id() -> str | None:
        configured = await GetEffectiveTenantConfigurationUseCase(
            SqlAlchemyTenantConfigurationRepository(
                typing.cast("SqlAlchemyUnitOfWork", unit_of_work)
            )
        ).execute(
            GetEffectiveTenantConfigurationQuery(
                tenant_id=principal.tenant_id, config_key="whatsapp_phone_number_id"
            )
        )
        database = get_app_state().database
        if configured is None or database is None:
            return None
        number_id = str(configured.config_value)
        # Only the agency the number is routed to may send from it: the key is
        # agency-editable, and naming another agency's number must not work.
        owner = await SqlAlchemyWhatsAppTenantResolver(database).resolve(number_id)
        return number_id if owner == principal.tenant_id else None

    @asynccontextmanager
    async def _line() -> AsyncGenerator[AgencyLine | None]:
        credentials = await repository.get()
        if credentials is not None:
            if not credentials.enabled:
                yield None
                return
            token = credentials.access_token
            number_id: str | None = credentials.phone_number_id
        else:
            shared = settings.whatsapp_access_token
            token = shared.get_secret_value() if shared is not None else ""
            number_id = await _platform_number_id() if token else None
        if not number_id:
            yield None
            return
        sender = build_tenant_sender(
            access_token=token, api_version=settings.whatsapp_graph_api_version
        )
        try:
            yield AgencyLine(phone_number_id=number_id, sender=sender)
        finally:
            await sender.aclose()

    return _line


def get_whatsapp_inbox_notifier(
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
) -> Callable[[], Awaitable[None]]:
    from lpg.api.app import get_app_state
    from lpg.infrastructure.whatsapp.inbox_events import publish_inbox_changed

    publisher = get_app_state().realtime_publisher

    async def _notify() -> None:
        if publisher is not None:
            await publish_inbox_changed(publisher, principal.tenant_id)

    return _notify
