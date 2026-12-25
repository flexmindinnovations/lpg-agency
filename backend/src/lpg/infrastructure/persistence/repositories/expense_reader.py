"""SQL read side of expenses (feature 87): the list that merges expenses with
vendor payments, and the figures for a period.

A vendor payment counts as spend on the day it was paid, for the amount paid, so
the list reads both tables through one `UNION ALL`. Tenant isolation is
row-level security on every table involved: nothing here filters by tenant.
"""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import String, Uuid, cast, func, literal, null, or_, select, union_all

from lpg.application.accounting.ports import (
    CategoryTotal,
    LedgerEntry,
    VehicleTotal,
)
from lpg.infrastructure.persistence.models.accounting import ExpenseCategoryModel, ExpenseModel
from lpg.infrastructure.persistence.models.delivery import VehicleModel
from lpg.infrastructure.persistence.models.inventory import (
    VendorBillModel,
    VendorBillPaymentModel,
    VendorModel,
)

if TYPE_CHECKING:
    from datetime import date

    from sqlalchemy import ColumnElement, Select, Subquery

    from lpg.application.accounting.ports import ExpenseFilter
    from lpg.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork

_ZERO = Decimal("0.00")


def _expense_rows(expense_filter: ExpenseFilter) -> Select[tuple[object, ...]]:
    conditions: list[ColumnElement[bool]] = [ExpenseModel.is_deleted.is_(False)]
    if expense_filter.date_from is not None:
        conditions.append(ExpenseModel.expense_date >= expense_filter.date_from)
    if expense_filter.date_to is not None:
        conditions.append(ExpenseModel.expense_date <= expense_filter.date_to)
    if expense_filter.category_id is not None:
        conditions.append(ExpenseModel.category_id == expense_filter.category_id)
    if expense_filter.vehicle_id is not None:
        conditions.append(ExpenseModel.vehicle_id == expense_filter.vehicle_id)
    if expense_filter.mode is not None:
        conditions.append(ExpenseModel.mode == expense_filter.mode)
    if not expense_filter.include_voided:
        conditions.append(ExpenseModel.voided_at.is_(None))
    if expense_filter.search and expense_filter.search.strip():
        pattern = f"%{expense_filter.search.strip()}%"
        conditions.append(
            or_(
                ExpenseModel.paid_to.ilike(pattern),
                ExpenseModel.reference.ilike(pattern),
                ExpenseModel.notes.ilike(pattern),
                ExpenseCategoryModel.name.ilike(pattern),
            )
        )
    return (
        select(
            literal("expense").label("source"),
            ExpenseModel.id.label("id"),
            ExpenseModel.expense_date.label("entry_date"),
            ExpenseModel.amount.label("amount"),
            ExpenseModel.mode.label("mode"),
            ExpenseModel.created_at.label("recorded_at"),
            ExpenseModel.category_id.label("category_id"),
            ExpenseCategoryModel.name.label("category_name"),
            ExpenseModel.paid_to.label("paid_to"),
            ExpenseModel.reference.label("reference"),
            ExpenseModel.notes.label("notes"),
            ExpenseModel.vehicle_id.label("vehicle_id"),
            VehicleModel.registration_number.label("vehicle_registration"),
            ExpenseModel.route_id.label("route_id"),
            cast(null(), Uuid()).label("vendor_bill_id"),
            cast(null(), String()).label("bill_number"),
            ExpenseModel.voided_at.label("voided_at"),
            ExpenseModel.void_reason.label("void_reason"),
        )
        .join(ExpenseCategoryModel, ExpenseCategoryModel.id == ExpenseModel.category_id)
        .outerjoin(VehicleModel, VehicleModel.id == ExpenseModel.vehicle_id)
        .where(*conditions)
    )


def _vendor_payment_rows(expense_filter: ExpenseFilter) -> Select[tuple[object, ...]]:
    conditions: list[ColumnElement[bool]] = []
    if expense_filter.date_from is not None:
        conditions.append(VendorBillPaymentModel.paid_on >= expense_filter.date_from)
    if expense_filter.date_to is not None:
        conditions.append(VendorBillPaymentModel.paid_on <= expense_filter.date_to)
    if expense_filter.mode is not None:
        conditions.append(VendorBillPaymentModel.mode == expense_filter.mode)
    if not expense_filter.include_voided:
        conditions.append(VendorBillPaymentModel.voided_at.is_(None))
    if expense_filter.search and expense_filter.search.strip():
        pattern = f"%{expense_filter.search.strip()}%"
        conditions.append(
            or_(
                VendorModel.name.ilike(pattern),
                VendorBillModel.bill_number.ilike(pattern),
                VendorBillPaymentModel.reference.ilike(pattern),
                VendorBillPaymentModel.notes.ilike(pattern),
            )
        )
    return (
        select(
            literal("vendor_payment").label("source"),
            VendorBillPaymentModel.id.label("id"),
            VendorBillPaymentModel.paid_on.label("entry_date"),
            VendorBillPaymentModel.amount.label("amount"),
            VendorBillPaymentModel.mode.label("mode"),
            VendorBillPaymentModel.created_at.label("recorded_at"),
            cast(null(), Uuid()).label("category_id"),
            cast(null(), String()).label("category_name"),
            VendorModel.name.label("paid_to"),
            VendorBillPaymentModel.reference.label("reference"),
            VendorBillPaymentModel.notes.label("notes"),
            cast(null(), Uuid()).label("vehicle_id"),
            cast(null(), String()).label("vehicle_registration"),
            cast(null(), Uuid()).label("route_id"),
            VendorBillPaymentModel.bill_id.label("vendor_bill_id"),
            VendorBillModel.bill_number.label("bill_number"),
            VendorBillPaymentModel.voided_at.label("voided_at"),
            VendorBillPaymentModel.void_reason.label("void_reason"),
        )
        .join(VendorBillModel, VendorBillModel.id == VendorBillPaymentModel.bill_id)
        .join(VendorModel, VendorModel.id == VendorBillModel.vendor_id)
        .where(*conditions)
    )


def _wants_vendor_payments(expense_filter: ExpenseFilter, *, include: bool) -> bool:
    """A vendor payment has no category and no vehicle, so asking for one leaves them out."""
    return include and expense_filter.category_id is None and expense_filter.vehicle_id is None


class SqlAlchemyExpenseReader:
    def __init__(self, unit_of_work: SqlAlchemyUnitOfWork) -> None:
        self._uow = unit_of_work

    @staticmethod
    def _ledger(expense_filter: ExpenseFilter, *, include_vendor_payments: bool) -> Subquery:
        parts = [_expense_rows(expense_filter)]
        if _wants_vendor_payments(expense_filter, include=include_vendor_payments):
            parts.append(_vendor_payment_rows(expense_filter))
        return (
            union_all(*parts).subquery("ledger") if len(parts) > 1 else parts[0].subquery("ledger")
        )

    async def list_entries(
        self,
        expense_filter: ExpenseFilter,
        *,
        include_vendor_payments: bool,
        skip: int = 0,
        limit: int = 50,
    ) -> list[LedgerEntry]:
        ledger = self._ledger(expense_filter, include_vendor_payments=include_vendor_payments)
        stmt = (
            select(ledger)
            .order_by(ledger.c.entry_date.desc(), ledger.c.recorded_at.desc(), ledger.c.id)
            .offset(skip)
            .limit(limit)
        )
        rows = (await self._uow.session.execute(stmt)).mappings().all()
        return [LedgerEntry(**dict(row)) for row in rows]

    async def count_entries(
        self, expense_filter: ExpenseFilter, *, include_vendor_payments: bool
    ) -> int:
        ledger = self._ledger(expense_filter, include_vendor_payments=include_vendor_payments)
        stmt = select(func.count()).select_from(ledger)
        return int((await self._uow.session.execute(stmt)).scalar_one())

    async def totals_by_category(self, date_from: date, date_to: date) -> list[CategoryTotal]:
        total = func.sum(ExpenseModel.amount)
        stmt = (
            select(
                ExpenseModel.category_id,
                ExpenseCategoryModel.name,
                total.label("total"),
                func.count().label("count"),
            )
            .join(ExpenseCategoryModel, ExpenseCategoryModel.id == ExpenseModel.category_id)
            .where(*_in_period(date_from, date_to))
            .group_by(ExpenseModel.category_id, ExpenseCategoryModel.name)
            .order_by(total.desc(), ExpenseCategoryModel.name)
        )
        rows = (await self._uow.session.execute(stmt)).all()
        return [
            CategoryTotal(category_id=row[0], name=row[1], total=row[2], count=row[3])
            for row in rows
        ]

    async def totals_by_vehicle(self, date_from: date, date_to: date) -> list[VehicleTotal]:
        total = func.sum(ExpenseModel.amount)
        stmt = (
            select(
                ExpenseModel.vehicle_id,
                VehicleModel.registration_number,
                total.label("total"),
                func.count().label("count"),
            )
            .join(VehicleModel, VehicleModel.id == ExpenseModel.vehicle_id)
            .where(*_in_period(date_from, date_to))
            .group_by(ExpenseModel.vehicle_id, VehicleModel.registration_number)
            .order_by(total.desc(), VehicleModel.registration_number)
        )
        rows = (await self._uow.session.execute(stmt)).all()
        return [
            VehicleTotal(vehicle_id=row[0], registration_number=row[1], total=row[2], count=row[3])
            for row in rows
        ]

    async def vendor_payments_total(self, date_from: date, date_to: date) -> tuple[Decimal, int]:
        stmt = select(
            func.coalesce(func.sum(VendorBillPaymentModel.amount), _ZERO),
            func.count(),
        ).where(
            VendorBillPaymentModel.paid_on >= date_from,
            VendorBillPaymentModel.paid_on <= date_to,
            VendorBillPaymentModel.voided_at.is_(None),
        )
        total, count = (await self._uow.session.execute(stmt)).one()
        return Decimal(total), int(count)


def _in_period(date_from: date, date_to: date) -> list[ColumnElement[bool]]:
    """Live (not voided, not deleted) expenses dated in the period."""
    return [
        ExpenseModel.is_deleted.is_(False),
        ExpenseModel.voided_at.is_(None),
        ExpenseModel.expense_date >= date_from,
        ExpenseModel.expense_date <= date_to,
    ]
