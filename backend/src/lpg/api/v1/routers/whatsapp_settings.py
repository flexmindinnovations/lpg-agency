"""An agency's own WhatsApp Cloud API setup (ADR-080).

All endpoints need `tenant:configure` (agency admins). Secrets are
write-only: no response ever carries the access token or app secret.

- `GET    /whatsapp-settings`                       — number, flags, verify token, webhook path.
- `PUT    /whatsapp-settings`                       — save the setup.
- `DELETE /whatsapp-settings`                       — remove it; the platform default applies again.
- `POST   /whatsapp-settings/rotate-webhook`        — issue a new callback URL and verify token.
- `POST   /whatsapp-settings/test`                  — one authenticated call to Meta.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from lpg.api.v1.dependencies.identity import require_permission
from lpg.api.v1.dependencies.unit_of_work import get_unit_of_work
from lpg.api.v1.dependencies.whatsapp import (
    WhatsAppProfileChecker,
    get_whatsapp_credential_repository,
    get_whatsapp_fallback,
    get_whatsapp_profile_checker,
)
from lpg.api.v1.schemas.whatsapp_settings import (
    SetWhatsAppSettingsRequest,
    WhatsAppSettingsResponse,
    WhatsAppTestResponse,
)
from lpg.application.common.errors import NotFoundError
from lpg.application.common.ports import UnitOfWork
from lpg.application.identity.ports import AuthenticatedPrincipal
from lpg.application.whatsapp.credentials import (
    GetWhatsAppSettingsUseCase,
    RemoveWhatsAppCredentialsUseCase,
    RotateWhatsAppWebhookUseCase,
    SetWhatsAppCredentialsCommand,
    SetWhatsAppCredentialsUseCase,
    Source,
    WhatsAppApiError,
    WhatsAppCredentialRepository,
    WhatsAppSettings,
)
from lpg.config.settings import get_settings

router = APIRouter(tags=["WhatsApp Settings"])

_PERMISSION = Depends(require_permission("tenant:configure"))


def webhook_path(token: str) -> str:
    return f"{get_settings().api_v1_prefix}/webhooks/whatsapp/{token}"


def _to_response(view: WhatsAppSettings) -> WhatsAppSettingsResponse:
    return WhatsAppSettingsResponse(
        configured=view.configured,
        source=view.source,
        enabled=view.enabled,
        phone_number_id=view.phone_number_id,
        waba_id=view.waba_id,
        has_access_token=view.has_access_token,
        has_app_secret=view.has_app_secret,
        verify_token=view.verify_token,
        webhook_path=webhook_path(view.webhook_token) if view.webhook_token else "",
        updated_at=view.updated_at,
    )


@router.get(
    "/whatsapp-settings",
    response_model=WhatsAppSettingsResponse,
    dependencies=[_PERMISSION],
    summary="The agency's WhatsApp setup (no secrets)",
)
async def get_whatsapp_settings(
    repository: Annotated[
        WhatsAppCredentialRepository, Depends(get_whatsapp_credential_repository)
    ],
    fallback: Annotated[Source, Depends(get_whatsapp_fallback)],
) -> WhatsAppSettingsResponse:
    return _to_response(await GetWhatsAppSettingsUseCase(repository).execute(fallback=fallback))


@router.put(
    "/whatsapp-settings",
    response_model=WhatsAppSettingsResponse,
    summary="Save the agency's WhatsApp setup",
    responses={422: {"description": "Malformed number id, token or secret."}},
)
async def set_whatsapp_settings(
    body: SetWhatsAppSettingsRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("tenant:configure"))],
    repository: Annotated[
        WhatsAppCredentialRepository, Depends(get_whatsapp_credential_repository)
    ],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
    fallback: Annotated[Source, Depends(get_whatsapp_fallback)],
) -> WhatsAppSettingsResponse:
    result = await SetWhatsAppCredentialsUseCase(
        repository, unit_of_work, fallback=fallback
    ).execute(
        SetWhatsAppCredentialsCommand(
            tenant_id=principal.tenant_id,
            updated_by=principal.user_id,
            phone_number_id=body.phone_number_id,
            waba_id=body.waba_id,
            access_token=body.access_token.get_secret_value(),
            app_secret=body.app_secret.get_secret_value(),
            enabled=body.enabled,
        )
    )
    return _to_response(result)


@router.delete(
    "/whatsapp-settings",
    status_code=204,
    dependencies=[_PERMISSION],
    summary="Remove the agency's WhatsApp setup",
)
async def remove_whatsapp_settings(
    repository: Annotated[
        WhatsAppCredentialRepository, Depends(get_whatsapp_credential_repository)
    ],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> None:
    await RemoveWhatsAppCredentialsUseCase(repository, unit_of_work).execute()


@router.post(
    "/whatsapp-settings/rotate-webhook",
    response_model=WhatsAppSettingsResponse,
    summary="Issue a new callback URL and verify token (the old ones stop working at once)",
)
async def rotate_whatsapp_webhook(
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("tenant:configure"))],
    repository: Annotated[
        WhatsAppCredentialRepository, Depends(get_whatsapp_credential_repository)
    ],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
    fallback: Annotated[Source, Depends(get_whatsapp_fallback)],
) -> WhatsAppSettingsResponse:
    result = await RotateWhatsAppWebhookUseCase(
        repository, unit_of_work, fallback=fallback
    ).execute(updated_by=principal.user_id)
    return _to_response(result)


@router.post(
    "/whatsapp-settings/test",
    response_model=WhatsAppTestResponse,
    dependencies=[_PERMISSION],
    summary="Check the saved token and number with Meta",
)
async def test_whatsapp_settings(
    repository: Annotated[
        WhatsAppCredentialRepository, Depends(get_whatsapp_credential_repository)
    ],
    check: Annotated[WhatsAppProfileChecker, Depends(get_whatsapp_profile_checker)],
) -> WhatsAppTestResponse:
    stored = await repository.get()
    if stored is None:
        msg = "Save your WhatsApp setup first."
        raise NotFoundError(msg)
    try:
        profile = await check(stored)
    except WhatsAppApiError as exc:
        return WhatsAppTestResponse(ok=False, message=str(exc))
    return WhatsAppTestResponse(
        ok=True,
        message="Meta accepted this token and number.",
        display_phone_number=profile.display_phone_number,
        verified_name=profile.verified_name,
    )
