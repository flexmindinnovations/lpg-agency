"""SQLAlchemy implementation of `VendorBillRepository` (feature 85).

Tenant isolation is row-level security on the three `inventory.vendor_bill*`
tables: no query here filters by tenant, and none needs to.

A bill is stored as a header row, its line rows and its payment rows. The
header keeps the totals so lists can sort and filter in SQL; they are written
from the aggregate on every save, never edited anywhere else.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import Select, and_, delete, func, or_, select

from lpg.application.inventory.ports import InputGstMonth, VendorBillListEntry
from lpg.domain.inventory.vendor_bill import (
    BillHeader,
    BillLine,
    BillPayment,
    PaymentMode,
    VendorBill,
)
from lpg.infrastructure.persistence.models.inventory import (
    GoodsReceiptNoteModel,
    VendorBillLineModel,
    VendorBillModel,
    VendorBillPaymentModel,
    VendorModel,
)

if TYPE_CHECKING:
    from sqlalchemy import ColumnElement

    from lpg.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork

_ZERO = Decimal("0.00")


class SqlAlchemyVendorBillRepository:
    def __init__(self, unit_of_work: SqlAlchemyUnitOfWork) -> None:
        self._uow = unit_of_work

    def next_id(self) -> uuid.UUID:
        return uuid.uuid4()

    # ------------------------------------------------------------------
    # Mapping helpers
    # ------------------------------------------------------------------

    async def _to_domain(self, row: VendorBillModel) -> VendorBill:
        session = self._uow.session
        line_rows = (
            (
                await session.execute(
                    select(VendorBillLineModel)
                    .where(VendorBillLineModel.bill_id == row.id)
                    .order_by(VendorBillLineModel.line_no)
                )
            )
            .scalars()
            .all()
        )
        payment_rows = (
            (
                await session.execute(
                    select(VendorBillPaymentModel)
                    .where(VendorBillPaymentModel.bill_id == row.id)
                    .order_by(VendorBillPaymentModel.created_at, VendorBillPaymentModel.id)
                )
            )
            .scalars()
            .all()
        )
        bill = VendorBill(
            bill_id=row.id,
            tenant_id=row.tenant_id,
            header=BillHeader(
                vendor_id=row.vendor_id,
                bill_number=row.bill_number,
                bill_date=row.bill_date,
                due_date=row.due_date,
                terms=row.terms,
                notes=row.notes,
            ),
            lines=[
                BillLine(
                    id=line.id,
                    cylinder_type_id=line.cylinder_type_id,
                    description=line.description,
                    quantity=line.quantity,
                    rate=line.rate,
                    gst_rate_percent=line.gst_rate_percent,
                    hsn_code=line.hsn_code,
                )
                for line in line_rows
            ],
            inter_state=row.inter_state,
            round_off=row.round_off,
            payments=[
                BillPayment(
                    id=payment.id,
                    amount=payment.amount,
                    paid_on=payment.paid_on,
                    mode=PaymentMode(payment.mode),
                    recorded_by=payment.recorded_by,
                    reference=payment.reference,
                    notes=payment.notes,
                    voided_at=payment.voided_at,
                    voided_by=payment.voided_by,
                    void_reason=payment.void_reason,
                )
                for payment in payment_rows
            ],
            cancelled_at=row.cancelled_at,
            cancel_reason=row.cancel_reason,
            version=row.version,
            is_new=False,
        )
        bill.clear_events()
        self._uow.register_aggregate(bill)
        return bill

    @staticmethod
    def _sync_header(row: VendorBillModel, bill: VendorBill) -> None:
        header, split = bill.header, bill.tax_split
        row.vendor_id = header.vendor_id
        row.bill_number = header.bill_number
        row.bill_date = header.bill_date
        row.due_date = header.due_date
        row.terms = header.terms
        row.notes = header.notes
        row.inter_state = bill.inter_state
        row.round_off = bill.round_off
        row.sub_total = bill.sub_total
        row.cgst, row.sgst, row.igst = split.cgst, split.sgst, split.igst
        row.total = bill.total
        row.paid_total = bill.paid_total
        row.cancelled_at = bill.cancelled_at
        row.cancel_reason = bill.cancel_reason
        row.updated_at = datetime.now(UTC)
        row.version = bill.version

    async def _sync_lines(self, bill: VendorBill) -> None:
        session = self._uow.session
        existing = {
            line.id: line
            for line in (
                await session.execute(
                    select(VendorBillLineModel).where(VendorBillLineModel.bill_id == bill.id)
                )
            )
            .scalars()
            .all()
        }
        keep = {line.id for line in bill.lines}
        stale = [line_id for line_id in existing if line_id not in keep]
        if stale:
            await session.execute(
                delete(VendorBillLineModel).where(VendorBillLineModel.id.in_(stale))
            )
        for number, line in enumerate(bill.lines, start=1):
            row = existing.get(line.id)
            if row is None:
                row = VendorBillLineModel(id=line.id, tenant_id=bill.tenant_id, bill_id=bill.id)
                session.add(row)
            row.line_no = number
            row.cylinder_type_id = line.cylinder_type_id
            row.description = line.description
            row.hsn_code = line.hsn_code
            row.quantity = line.quantity
            row.rate = line.rate
            row.gst_rate_percent = line.gst_rate_percent
            row.amount = line.amount
            row.tax = line.tax

    async def _sync_payments(self, bill: VendorBill) -> None:
        session = self._uow.session
        existing = {
            payment.id: payment
            for payment in (
                await session.execute(
                    select(VendorBillPaymentModel).where(VendorBillPaymentModel.bill_id == bill.id)
                )
            )
            .scalars()
            .all()
        }
        for payment in bill.payments:
            row = existing.get(payment.id)
            if row is None:
                row = VendorBillPaymentModel(
                    id=payment.id,
                    tenant_id=bill.tenant_id,
                    bill_id=bill.id,
                    amount=payment.amount,
                    paid_on=payment.paid_on,
                    mode=payment.mode.value,
                    reference=payment.reference,
                    notes=payment.notes,
                    recorded_by=payment.recorded_by,
                )
                session.add(row)
            row.voided_at = payment.voided_at
            row.voided_by = payment.voided_by
            row.void_reason = payment.void_reason

    # ------------------------------------------------------------------
    # Repository methods
    # ------------------------------------------------------------------

    async def save(self, bill: VendorBill) -> None:
        session = self._uow.session
        row = (
            (await session.execute(select(VendorBillModel).where(VendorBillModel.id == bill.id)))
            .scalars()
            .first()
        )
        if row is None:
            row = VendorBillModel(id=bill.id, tenant_id=bill.tenant_id)
            self._sync_header(row, bill)
            session.add(row)
            # The header row must exist before its lines and payments.
            await session.flush()
            # A new bill never passed through `_to_domain`; register it so its
            # `VendorBillRecorded` event is collected.
            self._uow.register_aggregate(bill)
        else:
            self._sync_header(row, bill)
            await session.flush()
        await self._sync_lines(bill)
        await session.flush()
        await self._sync_payments(bill)

    async def get_by_id(self, bill_id: uuid.UUID) -> VendorBill | None:
        row = (
            (
                await self._uow.session.execute(
                    select(VendorBillModel).where(
                        VendorBillModel.id == bill_id, VendorBillModel.is_deleted.is_(False)
                    )
                )
            )
            .scalars()
            .first()
        )
        return await self._to_domain(row) if row is not None else None

    async def get_by_line_id(self, line_id: uuid.UUID) -> VendorBill | None:
        bill_id = (
            await self._uow.session.execute(
                select(VendorBillLineModel.bill_id).where(VendorBillLineModel.id == line_id)
            )
        ).scalar_one_or_none()
        return await self.get_by_id(bill_id) if bill_id is not None else None

    async def number_in_use(
        self, vendor_id: uuid.UUID, bill_number: str, *, excluding: uuid.UUID | None = None
    ) -> bool:
        conditions: list[ColumnElement[bool]] = [
            VendorBillModel.vendor_id == vendor_id,
            func.lower(VendorBillModel.bill_number) == bill_number.strip().lower(),
            VendorBillModel.is_deleted.is_(False),
            VendorBillModel.cancelled_at.is_(None),
        ]
        if excluding is not None:
            conditions.append(VendorBillModel.id != excluding)
        stmt = select(func.count()).select_from(VendorBillModel).where(*conditions)
        return int((await self._uow.session.execute(stmt)).scalar_one()) > 0

    # ------------------------------------------------------------------
    # Lists and summaries
    # ------------------------------------------------------------------

    @staticmethod
    def _totals_subqueries() -> tuple[Select[tuple[uuid.UUID, int]], Select[tuple[uuid.UUID, int]]]:
        billed = select(
            VendorBillLineModel.bill_id.label("bill_id"),
            func.sum(VendorBillLineModel.quantity).label("quantity"),
        ).group_by(VendorBillLineModel.bill_id)
        received = (
            select(
                VendorBillLineModel.bill_id.label("bill_id"),
                func.sum(GoodsReceiptNoteModel.quantity_received).label("quantity"),
            )
            .join(
                GoodsReceiptNoteModel,
                GoodsReceiptNoteModel.vendor_bill_line_id == VendorBillLineModel.id,
            )
            .where(GoodsReceiptNoteModel.is_deleted.is_(False))
            .group_by(VendorBillLineModel.bill_id)
        )
        return billed, received

    def _filtered(
        self,
        stmt: Select[Any],
        *,
        billed_quantity: ColumnElement[int],
        received_quantity: ColumnElement[int],
        search: str | None,
        vendor_id: uuid.UUID | None,
        payment_status: str | None,
        receipt_status: str | None,
        date_from: date | None,
        date_to: date | None,
        include_cancelled: bool,
    ) -> Select[Any]:
        stmt = stmt.where(VendorBillModel.is_deleted.is_(False))
        if not include_cancelled:
            stmt = stmt.where(VendorBillModel.cancelled_at.is_(None))
        if search and search.strip():
            pattern = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(VendorBillModel.bill_number.ilike(pattern), VendorModel.name.ilike(pattern))
            )
        if vendor_id is not None:
            stmt = stmt.where(VendorBillModel.vendor_id == vendor_id)
        if date_from is not None:
            stmt = stmt.where(VendorBillModel.bill_date >= date_from)
        if date_to is not None:
            stmt = stmt.where(VendorBillModel.bill_date <= date_to)
        if payment_status == "unpaid":
            stmt = stmt.where(VendorBillModel.paid_total <= 0)
        elif payment_status == "paid":
            stmt = stmt.where(
                VendorBillModel.paid_total > 0, VendorBillModel.paid_total >= VendorBillModel.total
            )
        elif payment_status == "part_paid":
            stmt = stmt.where(
                VendorBillModel.paid_total > 0, VendorBillModel.paid_total < VendorBillModel.total
            )
        if receipt_status == "none":
            stmt = stmt.where(received_quantity <= 0)
        elif receipt_status == "partial":
            stmt = stmt.where(received_quantity > 0, received_quantity < billed_quantity)
        elif receipt_status == "complete":
            stmt = stmt.where(received_quantity >= billed_quantity)
        return stmt

    def _base(self) -> tuple[Select[Any], ColumnElement[int], ColumnElement[int]]:
        billed_q, received_q = self._totals_subqueries()
        billed, received = billed_q.subquery(), received_q.subquery()
        billed_quantity = func.coalesce(billed.c.quantity, 0)
        received_quantity = func.coalesce(received.c.quantity, 0)
        stmt = (
            select(VendorBillModel, VendorModel.name, billed_quantity, received_quantity)
            .join(VendorModel, VendorModel.id == VendorBillModel.vendor_id)
            .outerjoin(billed, billed.c.bill_id == VendorBillModel.id)
            .outerjoin(received, received.c.bill_id == VendorBillModel.id)
        )
        return stmt, billed_quantity, received_quantity

    async def list_bills(
        self,
        *,
        skip: int = 0,
        limit: int = 50,
        search: str | None = None,
        vendor_id: uuid.UUID | None = None,
        payment_status: str | None = None,
        receipt_status: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        include_cancelled: bool = False,
    ) -> list[VendorBillListEntry]:
        stmt, billed, received = self._base()
        stmt = (
            self._filtered(
                stmt,
                billed_quantity=billed,
                received_quantity=received,
                search=search,
                vendor_id=vendor_id,
                payment_status=payment_status,
                receipt_status=receipt_status,
                date_from=date_from,
                date_to=date_to,
                include_cancelled=include_cancelled,
            )
            .order_by(VendorBillModel.bill_date.desc(), VendorBillModel.created_at.desc())
            .offset(skip)
            .limit(limit)
        )
        rows = (await self._uow.session.execute(stmt)).all()
        return [
            VendorBillListEntry(
                id=bill.id,
                vendor_id=bill.vendor_id,
                vendor_name=vendor_name,
                bill_number=bill.bill_number,
                bill_date=bill.bill_date,
                due_date=bill.due_date,
                total=bill.total,
                paid_total=bill.paid_total,
                billed_quantity=int(billed_quantity),
                received_quantity=int(received_quantity),
                is_cancelled=bill.cancelled_at is not None,
            )
            for bill, vendor_name, billed_quantity, received_quantity in rows
        ]

    async def count_bills(
        self,
        *,
        search: str | None = None,
        vendor_id: uuid.UUID | None = None,
        payment_status: str | None = None,
        receipt_status: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        include_cancelled: bool = False,
    ) -> int:
        stmt, billed, received = self._base()
        stmt = self._filtered(
            stmt,
            billed_quantity=billed,
            received_quantity=received,
            search=search,
            vendor_id=vendor_id,
            payment_status=payment_status,
            receipt_status=receipt_status,
            date_from=date_from,
            date_to=date_to,
            include_cancelled=include_cancelled,
        )
        counted = select(func.count()).select_from(stmt.subquery())
        return int((await self._uow.session.execute(counted)).scalar_one())

    async def received_by_line(self, bill_id: uuid.UUID) -> dict[uuid.UUID, int]:
        stmt = (
            select(
                VendorBillLineModel.id,
                func.coalesce(func.sum(GoodsReceiptNoteModel.quantity_received), 0),
            )
            .outerjoin(
                GoodsReceiptNoteModel,
                and_(
                    GoodsReceiptNoteModel.vendor_bill_line_id == VendorBillLineModel.id,
                    GoodsReceiptNoteModel.is_deleted.is_(False),
                ),
            )
            .where(VendorBillLineModel.bill_id == bill_id)
            .group_by(VendorBillLineModel.id)
        )
        return {line_id: int(total) for line_id, total in (await self._uow.session.execute(stmt))}

    async def input_gst_by_month(self, *, date_from: date, date_to: date) -> list[InputGstMonth]:
        month = func.date_trunc("month", VendorBillModel.bill_date)
        stmt = (
            select(
                month,
                func.sum(VendorBillModel.sub_total),
                func.sum(VendorBillModel.cgst),
                func.sum(VendorBillModel.sgst),
                func.sum(VendorBillModel.igst),
            )
            .where(
                VendorBillModel.is_deleted.is_(False),
                VendorBillModel.cancelled_at.is_(None),
                VendorBillModel.bill_date >= date_from,
                VendorBillModel.bill_date <= date_to,
            )
            .group_by(month)
            .order_by(month)
        )
        return [
            InputGstMonth(
                month=value.date() if isinstance(value, datetime) else value,
                taxable_value=taxable or _ZERO,
                cgst=cgst or _ZERO,
                sgst=sgst or _ZERO,
                igst=igst or _ZERO,
            )
            for value, taxable, cgst, sgst, igst in (await self._uow.session.execute(stmt)).all()
        ]
