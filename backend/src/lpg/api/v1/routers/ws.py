"""FastAPI router for real-time WebSocket connections (``16-realtime-architecture.md``).

**Authentication is the first message, not the URL.** A client opens
``/api/v1/ws`` with no credentials and sends ``{"type": "auth", "token":
"<access token>"}`` as its first frame; the server answers
``{"type": "ready"}`` and only then honours subscriptions. A token in the
query string ends up in every access log, proxy log and browser history on
the way (DO-38 / CA-18); a frame inside the TLS stream does not.

``?token=`` is still accepted for app builds installed before this change
— a transition period only; remove it once those builds are retired. The
access-log filter (``lpg.config.logging``) redacts it either way.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from lpg.api.v1.dependencies.device import DEVICE_ID_HEADER, get_device_access_gate
from lpg.api.v1.dependencies.realtime import build_subscription_ownership
from lpg.application.common.errors import ApplicationError, TokenInvalidError
from lpg.config.logging import get_logger

if TYPE_CHECKING:
    from lpg.api.v1.dependencies.realtime import SubscriptionOwnership
    from lpg.application.identity.ports import JwtSigner

_logger = get_logger(__name__)
router = APIRouter(tags=["Realtime"])

# Ping interval to detect dead connections
_PING_INTERVAL_S = 30.0
# How often a connected phone is re-checked against the agency's device
# control (ADR-071), however busy the connection is. The status is cached, so
# this is cheap. A client that never goes quiet must not escape the check.
_DEVICE_RECHECK_S = 30.0
# How long an unauthenticated socket may stay open waiting for its auth frame.
_AUTH_TIMEOUT_S = 10.0

#: Close code for a missing, invalid or expired token. Clients answer it by
#: refreshing their token, not by retrying with the same one.
_CLOSE_POLICY_VIOLATION = 1008

#: Roles that use the mobile apps — never given the tenant-wide feeds,
#: even though they hold `orders:read` for their own orders.
_APP_ROLES = frozenset({"customer", "driver"})


async def _verify_token(token: str, signer: JwtSigner) -> dict[str, Any]:
    """Verify JWT and return claims."""
    return signer.decode_access_token(token)


async def _resolve_subscription_intent(
    intent: str,
    claims: dict[str, Any],
    ownership: SubscriptionOwnership | None = None,
) -> str | None:
    """Map a client's subscription intent to a server-constructed Redis channel.

    Enforces RBAC on the subscription intent exactly as REST endpoints do (D-38).
    Returns the channel string if authorized, or None if denied/invalid.
    """
    tenant_id = claims.get("tenant_id")
    user_id = claims.get("sub")
    permissions: list[str] = str(claims.get("scope", "")).split()
    role = claims.get("role")
    is_staff = role not in _APP_ROLES

    if not tenant_id or not user_id:
        return None

    if intent == "dashboard":
        if is_staff and "reports:read" in permissions:
            return f"tenant:{tenant_id}:dashboard"
        return None

    if intent == "notifications":
        return f"tenant:{tenant_id}:user:{user_id}"

    if intent == "orders":
        # Tenant-wide order-status feed for the office's list screens. A
        # customer holds `orders:read` for their own orders only, so they
        # subscribe per order instead.
        if is_staff and "orders:read" in permissions:
            return f"tenant:{tenant_id}:orders"
        return None

    if intent == "billing":
        # "An invoice or payment changed" (ids only), for the office's
        # invoice and order screens.
        if is_staff and ("invoices:read" in permissions or "orders:read" in permissions):
            return f"tenant:{tenant_id}:billing"
        return None

    if intent == "whatsapp":
        # "A chat changed" (no content), for the WhatsApp inbox.
        if is_staff and "whatsapp:read" in permissions:
            return f"tenant:{tenant_id}:whatsapp"
        return None

    if intent == "dispatch":
        if is_staff and ("orders:read" in permissions or "routes:read" in permissions):
            return f"tenant:{tenant_id}:dispatch"
        return None

    if intent == "driver":
        # Route events are published per `Driver` record
        # (`tenant:{t}:driver:{driver.id}`), not per login.
        if role != "driver" or ownership is None:
            return None
        driver_id = await ownership.driver_id_for(uuid.UUID(tenant_id), uuid.UUID(user_id))
        return f"tenant:{tenant_id}:driver:{driver_id}" if driver_id else None

    if intent.startswith("order:"):
        _, order_id_str = intent.split(":", 1)
        try:
            order_id = uuid.UUID(order_id_str)
        except ValueError:
            return None
        channel = f"tenant:{tenant_id}:order:{order_id}"
        if is_staff and "orders:read" in permissions:
            return channel
        if role == "customer" and ownership is not None:
            owns = await ownership.customer_owns_order(
                uuid.UUID(tenant_id), uuid.UUID(user_id), order_id
            )
            return channel if owns else None
        return None

    return None


async def _device_allowed(claims: dict[str, Any], install_id: str | None) -> str | None:
    """`None` when this connection's phone may use the app, else the error
    code to close with (ADR-071). Driver and Admin app sessions are checked
    against the phone they were opened on, here and again while connected."""
    tenant_id = claims.get("tenant_id")
    if not tenant_id:
        return None
    did = claims.get("did")
    try:
        await get_device_access_gate().check(
            tenant_id=uuid.UUID(tenant_id),
            role=str(claims.get("role", "")),
            device_id=uuid.UUID(did) if did else None,
            install_id=install_id,
        )
    except ApplicationError as exc:
        return exc.error_code
    return None


async def _authenticate(
    websocket: WebSocket, signer: JwtSigner
) -> tuple[dict[str, Any], str | None] | None:
    """Claims (and the phone's install ID, if it sent one) from the first frame
    or the legacy query token, or None."""
    header_install_id = websocket.headers.get(DEVICE_ID_HEADER)
    legacy_token = websocket.query_params.get("token")
    if legacy_token:
        _logger.info("ws_legacy_query_token_used")
        try:
            return await _verify_token(legacy_token, signer), header_install_id
        except TokenInvalidError:
            return None

    try:
        raw = await asyncio.wait_for(websocket.receive_text(), timeout=_AUTH_TIMEOUT_S)
        data = json.loads(raw)
    except (TimeoutError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("type") != "auth":
        return None
    token = data.get("token")
    if not isinstance(token, str) or not token:
        return None
    frame_install_id = data.get("device_id")
    install_id = frame_install_id if isinstance(frame_install_id, str) else header_install_id
    try:
        return await _verify_token(token, signer), install_id
    except TokenInvalidError:
        return None


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    """Accept a WebSocket connection and handle real-time subscriptions."""
    from lpg.api.app import get_app_state

    state = get_app_state()
    signer = state.jwt_signer
    manager = state.connection_manager

    if signer is None or manager is None:
        await websocket.close(code=1011)
        return

    # Accept first: a close code is part of the WebSocket framing, which
    # only exists once the handshake has completed — closing before
    # `accept()` makes the browser report a generic 1006 instead of 1008.
    await websocket.accept()
    authenticated = await _authenticate(websocket, signer)
    if authenticated is None:
        await websocket.close(code=_CLOSE_POLICY_VIOLATION)
        return
    claims, install_id = authenticated
    denied = await _device_allowed(claims, install_id)
    if denied is not None:
        await websocket.close(code=_CLOSE_POLICY_VIOLATION, reason=denied)
        return
    await websocket.send_json({"type": "ready"})

    ownership = build_subscription_ownership(state.database)
    active_channels: list[str] = []

    last_device_check = time.monotonic()
    try:
        while True:
            try:
                message = await asyncio.wait_for(websocket.receive_text(), timeout=_PING_INTERVAL_S)
            except TimeoutError:
                # Quiet connection: notice the phone was blocked since the
                # last check.
                denied = await _device_allowed(claims, install_id)
                last_device_check = time.monotonic()
                if denied is not None:
                    await websocket.close(code=_CLOSE_POLICY_VIOLATION, reason=denied)
                    return
                try:
                    await websocket.send_json({"type": "ping"})
                    continue
                except Exception:  # noqa: BLE001 - send failure means the socket is gone, break
                    break

            # A busy connection is re-checked on a timer too, so a client that
            # keeps talking cannot outlive a block.
            if time.monotonic() - last_device_check >= _DEVICE_RECHECK_S:
                denied = await _device_allowed(claims, install_id)
                last_device_check = time.monotonic()
                if denied is not None:
                    await websocket.close(code=_CLOSE_POLICY_VIOLATION, reason=denied)
                    return

            try:
                data = json.loads(message)
            except ValueError:
                continue
            if not isinstance(data, dict) or data.get("type") == "pong":
                continue

            # A fresh access token for this socket — must be the same user
            # in the same tenant, or the socket would silently change hands.
            new_token = data.get("refresh_token") or (
                data.get("token") if data.get("type") == "auth" else None
            )
            if new_token:
                try:
                    new_claims = await _verify_token(str(new_token), signer)
                except TokenInvalidError:
                    await websocket.close(code=_CLOSE_POLICY_VIOLATION)
                    return
                if new_claims.get("sub") != claims.get("sub") or new_claims.get(
                    "tenant_id"
                ) != claims.get("tenant_id"):
                    await websocket.close(code=_CLOSE_POLICY_VIOLATION)
                    return
                denied = await _device_allowed(new_claims, install_id)
                if denied is not None:
                    await websocket.close(code=_CLOSE_POLICY_VIOLATION, reason=denied)
                    return
                claims = new_claims
                continue

            if "subscribe" in data and isinstance(data["subscribe"], list):
                new_channels = []
                for intent in data["subscribe"]:
                    if not isinstance(intent, str):
                        continue
                    channel = await _resolve_subscription_intent(intent, claims, ownership)
                    if channel and channel not in active_channels:
                        new_channels.append(channel)

                if new_channels:
                    active_channels.extend(new_channels)
                    await manager.connect(websocket, new_channels)

    except WebSocketDisconnect:
        pass
    finally:
        await manager.disconnect(websocket)
