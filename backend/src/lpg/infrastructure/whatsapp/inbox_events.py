"""Tells open WhatsApp inbox screens that a chat changed (ADR-087). The
message carries no content or phone number: the screen refetches through the
REST API, which checks the permission again."""

from __future__ import annotations

from typing import TYPE_CHECKING

from lpg.config.logging import get_logger

if TYPE_CHECKING:
    import uuid

    from lpg.application.common.ports import RealtimePublisher

_logger = get_logger(__name__)


async def publish_inbox_changed(publisher: RealtimePublisher, tenant_id: uuid.UUID) -> None:
    # A screen that misses this catches up on its next fetch; a failure here
    # must never stop a customer being answered.
    try:
        await publisher.publish(f"tenant:{tenant_id}:whatsapp", {"type": "whatsapp.changed"})
    except Exception:
        _logger.warning("whatsapp_inbox_publish_failed", exc_info=True)
