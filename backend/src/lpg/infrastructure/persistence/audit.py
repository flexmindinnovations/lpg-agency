"""Audit-row writing via a SQLAlchemy ``before_flush`` session event
(``03-backend-architecture.md`` §3: "AuditLoggingBehavior → SQLAlchemy
session event hooks capturing before/after state; audit rows written in the
Unit of Work commit path").

Generic by construction: it inspects whatever ORM models are new, dirty, or
deleted in the session at flush time — not per-model custom code — so a
future aggregate's repository needs to do nothing extra to be audited. It
operates on the *persistence* model (SQLAlchemy classes), which is what
"before/after state" means here; the domain aggregate is a separate concern
already covered by domain events (``lpg.infrastructure.events.dispatcher``).

Registered once per ``SqlAlchemyUnitOfWork`` (one per transaction), on that
transaction's session. Fires automatically inside ``session.flush()`` — no
call site anywhere else in application or domain code needs to know this
exists, which is the entire point of a session-level hook over "remember to
call the audit function."
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import TYPE_CHECKING, Any

import structlog
from sqlalchemy import event, inspect

from lpg.config.logging import get_logger
from lpg.infrastructure.persistence.audit_labels import audit_label
from lpg.infrastructure.persistence.models.audit_log import AuditLogModel

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session

    from lpg.application.common.ports import TenantContext
    from lpg.infrastructure.persistence.database import Base

_logger = get_logger(__name__)


def _jsonable(value: object) -> object:
    """Coerce a mapped-column value into something JSONB can store.

    ``Decimal`` (any ``numeric`` column — cylinder weights, prices, tax
    rates) is stringified rather than converted to ``float``: an audit trail
    exists precisely to be an exact historical record, and `float` would
    silently introduce rounding a financial/measurement value should never
    have. Found via a real `TypeError` the first time an aggregate with a
    `Decimal` field (`CylinderType.weight_kg`, Phase 7) went through this
    hook — no prior aggregate had one.
    """
    if isinstance(value, uuid.UUID):
        return str(value)
    # `datetime` must be checked before plain `date` — it's a subclass of
    # `date`, so `isinstance(value, date)` alone would also match `datetime`
    # values and lose their time component.
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    # A time of day (a master route's usual cutoff) is not a `date` either.
    if isinstance(value, time):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return value


#: A column whose name ends like this holds a secret (ciphertext). The audit
#: trail records that it changed, never what it held.
_REDACTED_SUFFIX = "_encrypted"
#: Other credential-bearing columns: password hashes, token hashes, the
#: unguessable per-agency webhook URL token, and a vendor's bank account
#: number (the trail shows that it changed, not the number).
_REDACTED_KEYS = frozenset({"password_hash", "token_hash", "webhook_token", "bank_account_number"})
_REDACTED = "[redacted]"

#: Columns whose changes alone are not worth an audit row, per table. A phone's
#: `last_seen_at` moves on every sign-in and token refresh; recording each one
#: would bury the approvals and blocks the trail exists to show.
_NOISE_COLUMNS: dict[str, frozenset[str]] = {"linked_device": frozenset({"last_seen_at"})}


def _audit_value(key: str, value: object) -> object:
    if (key.endswith(_REDACTED_SUFFIX) or key in _REDACTED_KEYS) and value is not None:
        return _REDACTED
    return _jsonable(value)


def _snapshot(obj: Base) -> dict[str, Any]:
    """Current values of every mapped column, as a JSON-able dict."""
    mapper = inspect(obj).mapper
    return {
        column.key: _audit_value(column.key, getattr(obj, column.key)) for column in mapper.columns
    }


def _snapshot_before(obj: Base) -> dict[str, Any]:
    """Pre-change values of every mapped column that actually changed.

    Reads SQLAlchemy's attribute history rather than the current value —
    ``getattr`` after a mutation would just return the *new* value twice.
    Unmodified columns are omitted rather than filled from the current value,
    so ``before_state`` reflects only what genuinely changed.
    """
    state = inspect(obj)
    result: dict[str, Any] = {}
    for attr in state.mapper.column_attrs:
        history = state.attrs[attr.key].history
        if history.deleted:
            result[attr.key] = _audit_value(attr.key, history.deleted[0])
    return result


def _loaded_lookup(session: Session) -> Callable[[str, str], Mapping[str, Any] | None]:
    """Find a parent record among the objects this session already holds —
    persistent ones in the identity map and ones being inserted in this same
    flush (an order and its lines). Never queries."""
    loaded: dict[tuple[str, str], Base] | None = None

    def lookup(table: str, entity_id: str) -> Mapping[str, Any] | None:
        nonlocal loaded
        if loaded is None:
            loaded = {}
            for candidate in [*session.identity_map.values(), *session.new]:
                key_id = _jsonable_id(inspect(candidate).dict.get("id"))
                table_name = getattr(type(candidate), "__tablename__", None)
                if key_id is not None and table_name:
                    loaded[(table_name, key_id)] = candidate
        found = loaded.get((table, entity_id))
        if found is None:
            return None
        # Already-loaded values only (`state.dict`): reading an expired
        # attribute would lazy-load inside the flush.
        return {key: _jsonable(value) for key, value in inspect(found).dict.items()}

    return lookup


def _jsonable_id(value: object) -> str | None:
    return None if value is None else str(value)


def _entity_id(obj: Base) -> str | None:
    value = getattr(obj, "id", None)
    return None if value is None else str(value)


class AuditRecorder:
    """Owns the ``before_flush`` listener for one Unit of Work's session."""

    def __init__(
        self,
        session: AsyncSession,
        tenant_context: TenantContext,
        *,
        correlation_id: str | None = None,
    ) -> None:
        self._tenant_context = tenant_context
        self._correlation_id = correlation_id
        self._lookup: Callable[[str, str], Mapping[str, Any] | None] = lambda _t, _i: None
        # AsyncSession wraps a sync Session, reachable via .sync_session —
        # ORM events are always registered on (and fire on) the sync side,
        # even for async usage; this is the documented SQLAlchemy 2.0 pattern.
        event.listen(session.sync_session, "before_flush", self._before_flush)

    def _before_flush(self, session: Session, _flush_context: object, _instances: object) -> None:
        self._lookup = _loaded_lookup(session)
        for obj in list(session.new):
            if isinstance(obj, AuditLogModel):
                continue
            self._record(session, obj, action="create", before=None, after=_snapshot(obj))

        for obj in list(session.dirty):
            if isinstance(obj, AuditLogModel):
                continue
            if not session.is_modified(obj, include_collections=False):
                continue
            before = _snapshot_before(obj)
            noise = _NOISE_COLUMNS.get(type(obj).__tablename__, frozenset())
            if not before.keys() - noise:
                continue
            self._record(session, obj, action="update", before=before, after=_snapshot(obj))

        for obj in list(session.deleted):
            if isinstance(obj, AuditLogModel):
                continue
            self._record(session, obj, action="delete", before=_snapshot(obj), after=None)

    def _record(
        self,
        session: Session,
        obj: Base,
        *,
        action: str,
        before: dict[str, Any] | None,
        after: dict[str, Any] | None,
    ) -> None:
        # "ORD000027", "Meena Iyer (CN-000001)", a status-history row's order
        # number — see audit_labels (QA UR-04).
        entity_display_name = audit_label(
            type(obj).__tablename__, after if after is not None else before, self._lookup
        )

        actor_id = self._tenant_context.user_id
        actor_display_name = getattr(self._tenant_context, "user_display_name", None)
        job_name = structlog.contextvars.get_contextvars().get("job_name")
        if actor_id is None and actor_display_name is None and job_name:
            # A background job has no signed-in user; name the job instead of
            # showing a bare "System" (e.g. "System: check_stale_unassigned_orders").
            actor_display_name = f"System: {job_name}"

        row = AuditLogModel(
            tenant_id=self._tenant_context.tenant_id,
            actor_id=actor_id,
            actor_display_name=actor_display_name,
            entity_name=type(obj).__tablename__,
            entity_id=_entity_id(obj),
            entity_display_name=entity_display_name,
            action=action,
            performed_at=datetime.now(UTC),
            correlation_id=self._correlation_id,
            before_state=before,
            after_state=after,
        )
        session.add(row)
        # One searchable line per recorded change, so every module's writes show
        # up in the logs whether or not the aggregate raised a domain event.
        _logger.info(
            "data_change",
            entity_name=row.entity_name,
            entity_id=row.entity_id,
            action=action,
            actor_id=str(actor_id) if actor_id else None,
            audit_tenant_id=str(row.tenant_id),
            job_name=job_name,
        )
