"""Meta WhatsApp Cloud API webhook (ADR-055).

`GET /webhooks/whatsapp` answers Meta's one-time subscription handshake;
`POST /webhooks/whatsapp` receives customer messages.

Neither endpoint takes a JWT: Meta is the caller. The POST is authenticated by
the `X-Hub-Signature-256` HMAC over the raw body (Meta app secret), checked
before the body is parsed. The tenant is not known here; the background job
resolves it from the receiving business number.

The POST only records intent and returns 200 quickly: each message is
enqueued as its own `handle_whatsapp_message` job, keyed by Meta's message
id, so Meta's retries of the same delivery collapse into one job.

`/webhooks/whatsapp/{token}` is the per-agency pair (ADR-080): the opaque
token names the agency, whose own verify token and app secret then check the
handshake and the signature. The token-less pair serves agencies that run on
the platform's shared Meta app (`LPG_WHATSAPP_*`).

All routes are left out of the OpenAPI document: they are Meta's contract,
not one the dashboard or mobile clients generate code from (ADR-026).
"""

from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from lpg.api.v1.dependencies.identity import require_rate_limit
from lpg.api.v1.dependencies.order import get_job_queue
from lpg.api.v1.dependencies.whatsapp import (
    WhatsAppCredentialScopeFactory,
    get_whatsapp_credential_scope_factory,
    get_whatsapp_webhook_tenant_resolver,
)
from lpg.application.common.ports import JobQueuePort
from lpg.application.whatsapp.credentials import WhatsAppWebhookTenantResolver
from lpg.config.logging import get_logger
from lpg.config.settings import get_settings
from lpg.infrastructure.whatsapp.webhook import (
    HANDLE_MESSAGE_JOB,
    job_id_for,
    parse_inbound_messages,
    verify_signature,
)

router = APIRouter(tags=["WhatsApp"], include_in_schema=False)

_logger = get_logger(__name__)


_HANDSHAKE_LIMIT = Depends(
    require_rate_limit(key_prefix="whatsapp:handshake", limit=30, window_seconds=60)
)


@router.get("/webhooks/whatsapp", dependencies=[_HANDSHAKE_LIMIT])
async def verify_whatsapp_webhook(
    mode: Annotated[str | None, Query(alias="hub.mode")] = None,
    verify_token: Annotated[str | None, Query(alias="hub.verify_token")] = None,
    challenge: Annotated[str | None, Query(alias="hub.challenge")] = None,
) -> Response:
    """Echo `hub.challenge` when the verify token matches, as Meta requires."""
    import hmac

    secret = get_settings().whatsapp_verify_token
    expected = secret.get_secret_value() if secret is not None else ""
    if (
        mode != "subscribe"
        or not expected
        or not verify_token
        or not hmac.compare_digest(verify_token, expected)
        or challenge is None
    ):
        raise HTTPException(status_code=403, detail="Webhook verification failed.")
    return Response(content=challenge, media_type="text/plain")


# Generous (Meta retries and bursts) but bounded, so a flood of forged posts
# cannot make the API hash bodies without limit.
@router.post(
    "/webhooks/whatsapp",
    dependencies=[
        Depends(require_rate_limit(key_prefix="webhook:whatsapp", limit=600, window_seconds=60))
    ],
)
async def receive_whatsapp_webhook(
    request: Request,
    job_queue: Annotated[JobQueuePort, Depends(get_job_queue)],
) -> dict[str, int]:
    app_secret = get_settings().whatsapp_app_secret
    raw_body = await request.body()
    if app_secret is None or not verify_signature(
        app_secret=app_secret.get_secret_value(),
        raw_body=raw_body,
        signature_header=request.headers.get("X-Hub-Signature-256"),
    ):
        _logger.warning("whatsapp_webhook_signature_rejected")
        raise HTTPException(status_code=403, detail="Invalid signature.")

    try:
        payload = json.loads(raw_body)
    except ValueError:
        raise HTTPException(status_code=400, detail="Body is not valid JSON.") from None
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Body must be a JSON object.")

    return await _enqueue(payload, job_queue, tenant_id=None, phone_number_id=None)


async def _enqueue(
    payload: dict[str, object],
    job_queue: JobQueuePort,
    *,
    tenant_id: str | None,
    phone_number_id: str | None,
) -> dict[str, int]:
    """Queue one job per customer message. For an agency's own URL, only
    messages addressed to that agency's saved number are queued: the
    signature proves Meta sent the body, the number check keeps it in the
    agency whose secret signed it."""
    messages = [
        m
        for m in parse_inbound_messages(payload)
        if phone_number_id is None or m.phone_number_id == phone_number_id
    ]
    for message in messages:
        job: dict[str, object] = {
            "phone_number_id": message.phone_number_id,
            "wa_message_id": message.wa_message_id,
            "from_phone": message.from_phone,
            "profile_name": message.profile_name,
            "text": message.text,
            "reply_id": message.reply_id,
        }
        if tenant_id is not None:
            job["tenant_id"] = tenant_id
        await job_queue.enqueue(HANDLE_MESSAGE_JOB, job, _job_id=job_id_for(message.wa_message_id))
    return {"received": len(messages)}


@router.get("/webhooks/whatsapp/{token}", dependencies=[_HANDSHAKE_LIMIT])
async def verify_agency_whatsapp_webhook(
    token: str,
    tenant_resolver: Annotated[
        WhatsAppWebhookTenantResolver, Depends(get_whatsapp_webhook_tenant_resolver)
    ],
    credential_scope: Annotated[
        WhatsAppCredentialScopeFactory, Depends(get_whatsapp_credential_scope_factory)
    ],
    mode: Annotated[str | None, Query(alias="hub.mode")] = None,
    verify_token: Annotated[str | None, Query(alias="hub.verify_token")] = None,
    challenge: Annotated[str | None, Query(alias="hub.challenge")] = None,
) -> Response:
    """Meta's subscription handshake against one agency's own verify token."""
    import hmac

    tenant_id = await tenant_resolver.resolve(token)
    if tenant_id is None:
        raise HTTPException(status_code=404, detail="Unknown webhook URL.")
    async with credential_scope(tenant_id) as repository:
        credentials = await repository.get()
    if credentials is None:
        raise HTTPException(status_code=404, detail="Unknown webhook URL.")
    if (
        mode != "subscribe"
        or not verify_token
        or not hmac.compare_digest(verify_token, credentials.verify_token)
        or challenge is None
    ):
        raise HTTPException(status_code=403, detail="Webhook verification failed.")
    return Response(content=challenge, media_type="text/plain")


@router.post("/webhooks/whatsapp/{token}")
async def receive_agency_whatsapp_webhook(
    token: str,
    request: Request,
    job_queue: Annotated[JobQueuePort, Depends(get_job_queue)],
    tenant_resolver: Annotated[
        WhatsAppWebhookTenantResolver, Depends(get_whatsapp_webhook_tenant_resolver)
    ],
    credential_scope: Annotated[
        WhatsAppCredentialScopeFactory, Depends(get_whatsapp_credential_scope_factory)
    ],
) -> dict[str, int]:
    tenant_id = await tenant_resolver.resolve(token)
    if tenant_id is None:
        raise HTTPException(status_code=404, detail="Unknown webhook URL.")
    async with credential_scope(tenant_id) as repository:
        credentials = await repository.get()
    if credentials is None:
        raise HTTPException(status_code=404, detail="Unknown webhook URL.")

    raw_body = await request.body()
    if not verify_signature(
        app_secret=credentials.app_secret,
        raw_body=raw_body,
        signature_header=request.headers.get("X-Hub-Signature-256"),
    ):
        _logger.warning("whatsapp_webhook_signature_rejected", tenant_id=str(tenant_id))
        raise HTTPException(status_code=403, detail="Invalid signature.")
    try:
        payload = json.loads(raw_body)
    except ValueError:
        raise HTTPException(status_code=400, detail="Body is not valid JSON.") from None
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Body must be a JSON object.")
    if not credentials.enabled:
        # Acknowledge so Meta does not retry; the assistant is switched off.
        return {"received": 0}
    return await _enqueue(
        payload,
        job_queue,
        tenant_id=str(tenant_id),
        phone_number_id=credentials.phone_number_id,
    )
