"""SQLAlchemy implementations of the inventory bounded context's repository
ports (`lpg.application.inventory.ports`).

All queries are automatically tenant-scoped via Row-Level Security (RLS).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import and_, func, literal, select, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert

from lpg.application.common.errors import NotFoundError
from lpg.application.inventory.ports import (
    GoodsReceiptNoteEntry,
    InventoryTransactionEntry,
    InventoryTransactionPage,
    LedgerMovement,
    OmcReturnNoteEntry,
    ReconciliationRecordEntry,
    ReorderPolicy,
    ReorderSignal,
)
from lpg.domain.inventory.inventory_location import InventoryLocation
from lpg.infrastructure.persistence.models.inventory import (
    GoodsReceiptNoteModel,
    InventoryBalanceModel,
    InventoryLocationModel,
    InventoryTransactionModel,
    OmcReturnNoteModel,
    ReconciliationRecordModel,
    ReorderPolicyModel,
)

if TYPE_CHECKING:
    from datetime import date

    from lpg.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork

_CURSOR_SEPARATOR = "|"

#: Indian distributors close their stock register on the IST calendar day.
BUSINESS_TIMEZONE = "Asia/Kolkata"


def _encode_cursor(performed_at: datetime, entry_id: uuid.UUID) -> str:
    return f"{performed_at.isoformat()}{_CURSOR_SEPARATOR}{entry_id}"


def _decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    performed_at_iso, entry_id = cursor.rsplit(_CURSOR_SEPARATOR, 1)
    return datetime.fromisoformat(performed_at_iso), uuid.UUID(entry_id)


class SqlAlchemyInventoryLocationRepository:
    def __init__(self, unit_of_work: SqlAlchemyUnitOfWork) -> None:
        self._uow = unit_of_work

    def next_id(self) -> uuid.UUID:
        return uuid.uuid4()

    # ------------------------------------------------------------------
    # Reads
    # ------------------------------------------------------------------

    async def get_by_id(self, location_id: uuid.UUID) -> InventoryLocation | None:
        stmt = select(InventoryLocationModel).where(
            InventoryLocationModel.id == location_id,
            InventoryLocationModel.is_deleted.is_(False),
        )
        row = (await self._uow.session.execute(stmt)).scalars().first()
        return await self._to_domain(row) if row is not None else None

    async def get_by_location_ref(
        self, location_type: str, location_ref_id: uuid.UUID
    ) -> InventoryLocation | None:
        stmt = select(InventoryLocationModel).where(
            InventoryLocationModel.location_type == location_type,
            InventoryLocationModel.location_ref_id == location_ref_id,
            InventoryLocationModel.is_deleted.is_(False),
        )
        row = (await self._uow.session.execute(stmt)).scalars().first()
        return await self._to_domain(row) if row is not None else None

    async def _to_domain(self, row: InventoryLocationModel) -> InventoryLocation:
        balance_stmt = select(InventoryBalanceModel).where(
            InventoryBalanceModel.inventory_location_id == row.id,
            InventoryBalanceModel.is_deleted.is_(False),
        )
        balance_rows = (await self._uow.session.execute(balance_stmt)).scalars().all()
        balances = {(b.cylinder_type_id, b.status): b.quantity for b in balance_rows}

        location = InventoryLocation(
            inventory_location_id=row.id,
            tenant_id=row.tenant_id,
            location_type=row.location_type,
            location_ref_id=row.location_ref_id,
            balances=balances,
            version=row.version,
        )
        self._uow.register_aggregate(location)
        return location

    # ------------------------------------------------------------------
    # Writes
    # ------------------------------------------------------------------

    async def save(self, location: InventoryLocation) -> None:
        stmt = select(InventoryLocationModel).where(InventoryLocationModel.id == location.id)
        row = (await self._uow.session.execute(stmt)).scalars().first()

        if row is None:
            row = InventoryLocationModel(
                id=location.id,
                tenant_id=location.tenant_id,
                location_type=location.location_type,
                location_ref_id=location.location_ref_id,
            )
            self._uow.session.add(row)
            # Flush now so the location row is INSERTed before any
            # transaction/balance rows that FK-reference it — cross-table
            # insert ordering within one flush is not reliably inferred
            # from bare column-level ForeignKey()s without an explicit
            # relationship(), so this is not just a performance nicety.
            await self._uow.session.flush()
            # `GetOrCreateInventoryLocationUseCase` builds a brand-new
            # `InventoryLocation` directly (bypassing `_to_domain`, the only
            # other place that registers one) whenever this is the first
            # goods receipt at a location — its already-recorded
            # `GoodsReceived`/`InventoryAdjusted` event would otherwise never
            # reach `collect_events()`. Both have a live subscriber
            # (`realtime_handlers.publish_dashboard_update`), so a brand-new
            # location's first movement silently never pushed a dashboard
            # update (same bug found and fixed in `employee.py`, 2026-09-30).
            self._uow.register_aggregate(location)
        else:
            row.updated_at = datetime.now(UTC)

        # Write each transaction row first, then upsert the balance row(s)
        # it justifies, in the same flush — the "materialized projection
        # only updated within the same transaction as its source" rule.
        # `balance_cache` tracks rows already created/loaded *this call* —
        # the session has `autoflush=False`, so a `session.add()`'d row is
        # not yet visible to a subsequent SELECT, and two pending
        # transactions can legitimately touch the same (cylinder_type,
        # status) key (e.g. receive_goods then unload, both crediting/
        # debiting "filled" before the first save()) — without the cache,
        # the second upsert's SELECT would miss the first's unflushed
        # INSERT and attempt a duplicate row, violating uq_inventory_balance.
        balance_cache: dict[tuple[uuid.UUID, str], InventoryBalanceModel] = {}

        for txn in location.pending_transactions:
            txn_id = uuid.uuid4()
            self._uow.session.add(
                InventoryTransactionModel(
                    id=txn_id,
                    tenant_id=location.tenant_id,
                    inventory_location_id=location.id,
                    cylinder_type_id=txn.cylinder_type_id,
                    transaction_type=txn.transaction_type,
                    from_status=txn.from_status,
                    to_status=txn.to_status,
                    quantity=txn.quantity,
                    reference_order_id=txn.reference_order_id,
                    reason=txn.reason,
                    performed_by=txn.performed_by,
                )
            )
            # Flush so the transaction row is INSERTed before the balance
            # row(s) that FK-reference it via `last_transaction_id` — same
            # cross-table ordering reasoning as the location flush above.
            await self._uow.session.flush()
            await self._upsert_balance(
                location, balance_cache, txn.cylinder_type_id, txn.to_status, txn_id
            )
            # from_status differs from to_status only for change_status/
            # adjust — receive_goods/unload/load/delivery/collection/
            # reconciliation always set from_status == to_status, so the
            # branch above already covers the only balance row touched.
            if txn.from_status is not None and txn.from_status != txn.to_status:
                await self._upsert_balance(
                    location, balance_cache, txn.cylinder_type_id, txn.from_status, txn_id
                )

        location.clear_pending_transactions()

    async def _upsert_balance(
        self,
        location: InventoryLocation,
        balance_cache: dict[tuple[uuid.UUID, str], InventoryBalanceModel],
        cylinder_type_id: uuid.UUID,
        status: str,
        last_transaction_id: uuid.UUID,
    ) -> None:
        key = (cylinder_type_id, status)
        balance_row = balance_cache.get(key)
        if balance_row is None:
            stmt = select(InventoryBalanceModel).where(
                InventoryBalanceModel.inventory_location_id == location.id,
                InventoryBalanceModel.cylinder_type_id == cylinder_type_id,
                InventoryBalanceModel.status == status,
            )
            balance_row = (await self._uow.session.execute(stmt)).scalars().first()

        quantity = location.balance_of(cylinder_type_id, status)

        if balance_row is None:
            balance_row = InventoryBalanceModel(
                id=uuid.uuid4(),
                tenant_id=location.tenant_id,
                inventory_location_id=location.id,
                cylinder_type_id=cylinder_type_id,
                status=status,
                quantity=quantity,
                last_transaction_id=last_transaction_id,
            )
            self._uow.session.add(balance_row)
        else:
            balance_row.quantity = quantity
            balance_row.last_transaction_id = last_transaction_id
            balance_row.updated_at = datetime.now(UTC)
            # `version` is None on a row this same call just created but
            # hasn't flushed yet (server_default only applies at INSERT) —
            # leave it for the default to set rather than incrementing None.
            if balance_row.version is not None:
                balance_row.version += 1

        balance_cache[key] = balance_row

    # ------------------------------------------------------------------
    # Transaction history
    # ------------------------------------------------------------------

    async def list_transactions(
        self,
        location_id: uuid.UUID,
        *,
        cursor: str | None = None,
        limit: int = 50,
    ) -> InventoryTransactionPage:
        stmt = (
            select(InventoryTransactionModel)
            .where(InventoryTransactionModel.inventory_location_id == location_id)
            .order_by(
                InventoryTransactionModel.performed_at.desc(), InventoryTransactionModel.id.desc()
            )
            .limit(limit + 1)
        )
        if cursor is not None:
            cursor_performed_at, cursor_id = _decode_cursor(cursor)
            stmt = stmt.where(
                tuple_(InventoryTransactionModel.performed_at, InventoryTransactionModel.id)
                < tuple_(literal(cursor_performed_at), literal(cursor_id))
            )

        rows = list((await self._uow.session.execute(stmt)).scalars())
        has_next = len(rows) > limit
        page_rows = rows[:limit]
        next_cursor = (
            _encode_cursor(page_rows[-1].performed_at, page_rows[-1].id)
            if has_next and page_rows
            else None
        )
        return InventoryTransactionPage(
            items=[self._transaction_to_entry(row) for row in page_rows],
            next_cursor=next_cursor,
        )

    async def list_movements_since(
        self, location_id: uuid.UUID, since: date
    ) -> list[LedgerMovement]:
        business_date = func.date(
            func.timezone(BUSINESS_TIMEZONE, InventoryTransactionModel.performed_at)
        ).label("business_date")
        stmt = (
            select(
                business_date,
                InventoryTransactionModel.cylinder_type_id,
                InventoryTransactionModel.transaction_type,
                InventoryTransactionModel.from_status,
                InventoryTransactionModel.to_status,
                InventoryTransactionModel.quantity,
            )
            .where(
                InventoryTransactionModel.inventory_location_id == location_id,
                business_date >= since,
            )
            .order_by(InventoryTransactionModel.performed_at, InventoryTransactionModel.id)
        )
        rows = (await self._uow.session.execute(stmt)).all()
        return [
            LedgerMovement(
                business_date=row.business_date,
                cylinder_type_id=row.cylinder_type_id,
                transaction_type=row.transaction_type,
                from_status=row.from_status,
                to_status=row.to_status,
                quantity=row.quantity,
            )
            for row in rows
        ]

    async def get_balance_summary(self) -> dict[str, int]:
        stmt = (
            select(InventoryBalanceModel.status, func.sum(InventoryBalanceModel.quantity))
            .where(InventoryBalanceModel.is_deleted.is_(False))
            .group_by(InventoryBalanceModel.status)
        )
        result = await self._uow.session.execute(stmt)
        return {status: int(total) for status, total in result.all()}

    @staticmethod
    def _transaction_to_entry(row: InventoryTransactionModel) -> InventoryTransactionEntry:
        return InventoryTransactionEntry(
            id=row.id,
            tenant_id=row.tenant_id,
            inventory_location_id=row.inventory_location_id,
            cylinder_type_id=row.cylinder_type_id,
            transaction_type=row.transaction_type,
            from_status=row.from_status,
            to_status=row.to_status,
            quantity=row.quantity,
            reference_order_id=row.reference_order_id,
            reason=row.reason,
            performed_by=row.performed_by,
            performed_at=row.performed_at,
        )


class SqlAlchemyGoodsReceiptNoteRepository:
    def __init__(self, unit_of_work: SqlAlchemyUnitOfWork) -> None:
        self._uow = unit_of_work

    def next_id(self) -> uuid.UUID:
        return uuid.uuid4()

    @staticmethod
    def _entry(row: GoodsReceiptNoteModel) -> GoodsReceiptNoteEntry:
        return GoodsReceiptNoteEntry(
            id=row.id,
            tenant_id=row.tenant_id,
            warehouse_id=row.warehouse_id,
            cylinder_type_id=row.cylinder_type_id,
            quantity_received=row.quantity_received,
            source_omc=row.source_omc,
            received_by=row.received_by,
            received_at=row.received_at,
            grn_number=row.grn_number,
            vendor_id=row.vendor_id,
            vendor_bill_line_id=row.vendor_bill_line_id,
            challan_number=row.challan_number,
            invoice_number=row.invoice_number,
            truck_number=row.truck_number,
        )

    async def create(
        self,
        *,
        grn_id: uuid.UUID,
        tenant_id: uuid.UUID,
        warehouse_id: uuid.UUID,
        cylinder_type_id: uuid.UUID,
        quantity_received: int,
        source_omc: str | None,
        received_by: uuid.UUID,
        grn_number: str,
        vendor_id: uuid.UUID | None = None,
        vendor_bill_line_id: uuid.UUID | None = None,
        challan_number: str | None = None,
        invoice_number: str | None = None,
        truck_number: str | None = None,
    ) -> GoodsReceiptNoteEntry:
        row = GoodsReceiptNoteModel(
            id=grn_id,
            tenant_id=tenant_id,
            grn_number=grn_number,
            warehouse_id=warehouse_id,
            cylinder_type_id=cylinder_type_id,
            quantity_received=quantity_received,
            source_omc=source_omc,
            vendor_id=vendor_id,
            vendor_bill_line_id=vendor_bill_line_id,
            challan_number=challan_number,
            invoice_number=invoice_number,
            truck_number=truck_number,
            received_by=received_by,
        )
        self._uow.session.add(row)
        await self._uow.session.flush()
        return self._entry(row)

    async def get_by_id(self, grn_id: uuid.UUID) -> GoodsReceiptNoteEntry | None:
        row = (
            (
                await self._uow.session.execute(
                    select(GoodsReceiptNoteModel).where(
                        GoodsReceiptNoteModel.id == grn_id,
                        GoodsReceiptNoteModel.is_deleted.is_(False),
                    )
                )
            )
            .scalars()
            .first()
        )
        return self._entry(row) if row is not None else None

    async def set_bill_line(self, grn_id: uuid.UUID, line_id: uuid.UUID) -> None:
        row = await self._uow.session.get(GoodsReceiptNoteModel, grn_id)
        if row is not None:
            row.vendor_bill_line_id = line_id
            row.updated_at = datetime.now(UTC)
            await self._uow.session.flush()

    async def list_unlinked(
        self, *, vendor_id: uuid.UUID, cylinder_type_id: uuid.UUID
    ) -> list[GoodsReceiptNoteEntry]:
        rows = (
            (
                await self._uow.session.execute(
                    select(GoodsReceiptNoteModel)
                    .where(
                        GoodsReceiptNoteModel.vendor_id == vendor_id,
                        GoodsReceiptNoteModel.cylinder_type_id == cylinder_type_id,
                        GoodsReceiptNoteModel.vendor_bill_line_id.is_(None),
                        GoodsReceiptNoteModel.is_deleted.is_(False),
                    )
                    .order_by(GoodsReceiptNoteModel.received_at)
                )
            )
            .scalars()
            .all()
        )
        return [self._entry(row) for row in rows]


class SqlAlchemyOmcReturnNoteRepository:
    def __init__(self, unit_of_work: SqlAlchemyUnitOfWork) -> None:
        self._uow = unit_of_work

    def next_id(self) -> uuid.UUID:
        return uuid.uuid4()

    async def create(
        self,
        *,
        note_id: uuid.UUID,
        tenant_id: uuid.UUID,
        return_number: str,
        warehouse_id: uuid.UUID,
        cylinder_type_id: uuid.UUID,
        status: str,
        quantity: int,
        destination_omc: str,
        challan_number: str | None,
        truck_number: str | None,
        dispatched_by: uuid.UUID,
    ) -> OmcReturnNoteEntry:
        row = OmcReturnNoteModel(
            id=note_id,
            tenant_id=tenant_id,
            return_number=return_number,
            warehouse_id=warehouse_id,
            cylinder_type_id=cylinder_type_id,
            status=status,
            quantity=quantity,
            destination_omc=destination_omc,
            challan_number=challan_number,
            truck_number=truck_number,
            dispatched_by=dispatched_by,
            created_by=dispatched_by,
        )
        self._uow.session.add(row)
        await self._uow.session.flush()
        await self._uow.session.refresh(row)
        return OmcReturnNoteEntry(
            id=row.id,
            tenant_id=row.tenant_id,
            return_number=row.return_number,
            warehouse_id=row.warehouse_id,
            cylinder_type_id=row.cylinder_type_id,
            status=row.status,
            quantity=row.quantity,
            destination_omc=row.destination_omc,
            challan_number=row.challan_number,
            truck_number=row.truck_number,
            dispatched_by=row.dispatched_by,
            dispatched_at=row.dispatched_at,
        )


class SqlAlchemyReconciliationRecordRepository:
    def __init__(self, unit_of_work: SqlAlchemyUnitOfWork) -> None:
        self._uow = unit_of_work

    def next_id(self) -> uuid.UUID:
        return uuid.uuid4()

    async def create(
        self,
        *,
        record_id: uuid.UUID,
        tenant_id: uuid.UUID,
        inventory_location_id: uuid.UUID,
        cylinder_type_id: uuid.UUID,
        status: str,
        expected_quantity: int,
        actual_quantity: int,
        recorded_by: uuid.UUID,
    ) -> ReconciliationRecordEntry:
        row = ReconciliationRecordModel(
            id=record_id,
            tenant_id=tenant_id,
            inventory_location_id=inventory_location_id,
            cylinder_type_id=cylinder_type_id,
            status=status,
            expected_quantity=expected_quantity,
            actual_quantity=actual_quantity,
            recorded_by=recorded_by,
        )
        self._uow.session.add(row)
        await self._uow.session.flush()
        return self._to_entry(row)

    async def get_by_id(self, record_id: uuid.UUID) -> ReconciliationRecordEntry | None:
        stmt = select(ReconciliationRecordModel).where(
            ReconciliationRecordModel.id == record_id,
            ReconciliationRecordModel.is_deleted.is_(False),
        )
        row = (await self._uow.session.execute(stmt)).scalars().first()
        return self._to_entry(row) if row is not None else None

    async def get_latest_for_location(
        self, inventory_location_id: uuid.UUID
    ) -> ReconciliationRecordEntry | None:
        stmt = (
            select(ReconciliationRecordModel)
            .where(
                ReconciliationRecordModel.inventory_location_id == inventory_location_id,
                ReconciliationRecordModel.is_deleted.is_(False),
            )
            .order_by(ReconciliationRecordModel.created_at.desc())
            .limit(1)
        )
        row = (await self._uow.session.execute(stmt)).scalars().first()
        return self._to_entry(row) if row is not None else None

    async def get_for_decision(self, record_id: uuid.UUID) -> ReconciliationRecordEntry | None:
        stmt = (
            select(ReconciliationRecordModel)
            .where(
                ReconciliationRecordModel.id == record_id,
                ReconciliationRecordModel.is_deleted.is_(False),
            )
            .with_for_update()
        )
        row = (await self._uow.session.execute(stmt)).scalars().first()
        return self._to_entry(row) if row is not None else None

    async def list_for_location(
        self, inventory_location_id: uuid.UUID, *, state: str | None = None, limit: int = 50
    ) -> list[ReconciliationRecordEntry]:
        stmt = select(ReconciliationRecordModel).where(
            ReconciliationRecordModel.inventory_location_id == inventory_location_id,
            ReconciliationRecordModel.is_deleted.is_(False),
        )
        if state == "pending":
            stmt = stmt.where(
                ReconciliationRecordModel.approved_at.is_(None),
                ReconciliationRecordModel.rejected_at.is_(None),
            )
        elif state == "approved":
            stmt = stmt.where(ReconciliationRecordModel.approved_at.is_not(None))
        elif state == "rejected":
            stmt = stmt.where(ReconciliationRecordModel.rejected_at.is_not(None))
        stmt = stmt.order_by(ReconciliationRecordModel.created_at.desc()).limit(limit)
        rows = (await self._uow.session.execute(stmt)).scalars().all()
        return [self._to_entry(row) for row in rows]

    async def mark_approved(
        self, record_id: uuid.UUID, *, approved_by: uuid.UUID
    ) -> ReconciliationRecordEntry:
        row = await self._require(record_id)
        now = datetime.now(UTC)
        row.approved_by = approved_by
        row.approved_at = now
        return await self._finish_update(row, approved_by, now)

    async def mark_rejected(
        self, record_id: uuid.UUID, *, rejected_by: uuid.UUID, reason: str
    ) -> ReconciliationRecordEntry:
        row = await self._require(record_id)
        now = datetime.now(UTC)
        row.rejected_by = rejected_by
        row.rejected_at = now
        row.rejection_reason = reason
        return await self._finish_update(row, rejected_by, now)

    async def _require(self, record_id: uuid.UUID) -> ReconciliationRecordModel:
        row = await self._uow.session.get(ReconciliationRecordModel, record_id)
        if row is None or row.is_deleted:
            msg = f"Reconciliation record {record_id} not found."
            raise NotFoundError(msg)
        return row

    async def _finish_update(
        self, row: ReconciliationRecordModel, actor: uuid.UUID, now: datetime
    ) -> ReconciliationRecordEntry:
        row.updated_at = now
        row.updated_by = actor
        row.version += 1
        await self._uow.session.flush()
        # An UPDATE (unlike the INSERT in create()) doesn't get its
        # Computed() `variance` value back via RETURNING, so SQLAlchemy
        # expires it — read it back explicitly, in-context, rather than
        # letting `_to_entry` trigger an implicit lazy-load that fails
        # with MissingGreenlet outside an active async DB call.
        await self._uow.session.refresh(row)
        return self._to_entry(row)

    @staticmethod
    def _to_entry(row: ReconciliationRecordModel) -> ReconciliationRecordEntry:
        return ReconciliationRecordEntry(
            id=row.id,
            tenant_id=row.tenant_id,
            inventory_location_id=row.inventory_location_id,
            cylinder_type_id=row.cylinder_type_id,
            status=row.status,
            expected_quantity=row.expected_quantity,
            actual_quantity=row.actual_quantity,
            variance=row.variance,
            recorded_by=row.recorded_by,
            approved_by=row.approved_by,
            approved_at=row.approved_at,
            recorded_at=row.created_at,
            rejected_by=row.rejected_by,
            rejected_at=row.rejected_at,
            rejection_reason=row.rejection_reason,
        )


class SqlAlchemyReorderPolicyRepository:
    """Implements `ReorderPolicyRepository` (`lpg.application.inventory.ports`)."""

    def __init__(self, unit_of_work: SqlAlchemyUnitOfWork) -> None:
        self._uow = unit_of_work

    def next_id(self) -> uuid.UUID:
        return uuid.uuid4()

    async def upsert(
        self,
        *,
        tenant_id: uuid.UUID,
        inventory_location_id: uuid.UUID,
        cylinder_type_id: uuid.UUID,
        reorder_point: int,
        safety_stock: int,
        updated_by: uuid.UUID | None,
    ) -> ReorderPolicy:
        now = datetime.now(UTC)
        stmt = pg_insert(ReorderPolicyModel).values(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            inventory_location_id=inventory_location_id,
            cylinder_type_id=cylinder_type_id,
            reorder_point=reorder_point,
            safety_stock=safety_stock,
            updated_by=updated_by,
            updated_at=now,
        )
        stmt = stmt.on_conflict_do_update(
            constraint="uq_reorder_policy_dimension",
            set_={
                "reorder_point": stmt.excluded.reorder_point,
                "safety_stock": stmt.excluded.safety_stock,
                "updated_by": stmt.excluded.updated_by,
                "updated_at": stmt.excluded.updated_at,
            },
        )
        await self._uow.session.execute(stmt)

        row = (
            await self._uow.session.execute(
                select(ReorderPolicyModel, InventoryLocationModel.location_ref_id)
                .join(
                    InventoryLocationModel,
                    InventoryLocationModel.id == ReorderPolicyModel.inventory_location_id,
                )
                .where(
                    ReorderPolicyModel.tenant_id == tenant_id,
                    ReorderPolicyModel.inventory_location_id == inventory_location_id,
                    ReorderPolicyModel.cylinder_type_id == cylinder_type_id,
                )
            )
        ).one()
        policy_row, location_ref_id = row
        return self._to_policy(policy_row, location_ref_id)

    async def list_for_tenant(self, tenant_id: uuid.UUID) -> list[ReorderPolicy]:
        stmt = (
            select(ReorderPolicyModel, InventoryLocationModel.location_ref_id)
            .join(
                InventoryLocationModel,
                InventoryLocationModel.id == ReorderPolicyModel.inventory_location_id,
            )
            .where(ReorderPolicyModel.tenant_id == tenant_id)
        )
        result = await self._uow.session.execute(stmt)
        return [
            self._to_policy(policy_row, location_ref_id) for policy_row, location_ref_id in result
        ]

    async def list_breached_for_tenant(self, tenant_id: uuid.UUID) -> list[ReorderSignal]:
        on_hand = func.coalesce(InventoryBalanceModel.quantity, 0)
        stmt = (
            select(
                ReorderPolicyModel.id,
                ReorderPolicyModel.inventory_location_id,
                InventoryLocationModel.location_ref_id,
                ReorderPolicyModel.cylinder_type_id,
                on_hand.label("on_hand"),
                ReorderPolicyModel.reorder_point,
                ReorderPolicyModel.safety_stock,
                ReorderPolicyModel.last_reorder_notified_at,
            )
            .join(
                InventoryLocationModel,
                InventoryLocationModel.id == ReorderPolicyModel.inventory_location_id,
            )
            .outerjoin(
                InventoryBalanceModel,
                and_(
                    InventoryBalanceModel.inventory_location_id
                    == ReorderPolicyModel.inventory_location_id,
                    InventoryBalanceModel.cylinder_type_id == ReorderPolicyModel.cylinder_type_id,
                    InventoryBalanceModel.status == "filled",
                    InventoryBalanceModel.is_deleted.is_(False),
                ),
            )
            .where(
                ReorderPolicyModel.tenant_id == tenant_id,
                on_hand <= ReorderPolicyModel.reorder_point,
            )
        )
        rows = (await self._uow.session.execute(stmt)).all()
        return [
            ReorderSignal(
                policy_id=row.id,
                inventory_location_id=row.inventory_location_id,
                location_ref_id=row.location_ref_id,
                cylinder_type_id=row.cylinder_type_id,
                on_hand=int(row.on_hand),
                reorder_point=row.reorder_point,
                safety_stock=row.safety_stock,
                last_reorder_notified_at=row.last_reorder_notified_at,
            )
            for row in rows
        ]

    async def mark_reorder_notified(self, policy_id: uuid.UUID) -> None:
        row = await self._uow.session.get(ReorderPolicyModel, policy_id)
        if row is not None:
            row.last_reorder_notified_at = datetime.now(UTC)

    @staticmethod
    def _to_policy(row: ReorderPolicyModel, location_ref_id: uuid.UUID) -> ReorderPolicy:
        return ReorderPolicy(
            id=row.id,
            tenant_id=row.tenant_id,
            inventory_location_id=row.inventory_location_id,
            location_ref_id=location_ref_id,
            cylinder_type_id=row.cylinder_type_id,
            reorder_point=row.reorder_point,
            safety_stock=row.safety_stock,
            last_reorder_notified_at=row.last_reorder_notified_at,
            updated_by=row.updated_by,
            updated_at=row.updated_at,
        )
