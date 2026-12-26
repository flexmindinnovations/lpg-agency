"""SQL read side of expenses (feature 87): the list, and the figures for a
period. Tenant isolation is row-level security on every table involved: nothing
here filters by tenant.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import func, or_, select

from lpg.application.accounting.ports import (
    CategoryTotal,
    LedgerEntry,
    VehicleTotal,
)
from lpg.infrastructure.persistence.models.accounting import ExpenseCategoryModel, ExpenseModel
from lpg.infrastructure.persistence.models.delivery import VehicleModel

if TYPE_CHECKING:
    from datetime import date

    from sqlalchemy import ColumnElement, Select

    from lpg.application.accounting.ports import ExpenseFilter
    from lpg.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork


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
            ExpenseModel.voided_at.label("voided_at"),
            ExpenseModel.void_reason.label("void_reason"),
        )
        .join(ExpenseCategoryModel, ExpenseCategoryModel.id == ExpenseModel.category_id)
        .outerjoin(VehicleModel, VehicleModel.id == ExpenseModel.vehicle_id)
        .where(*conditions)
    )


class SqlAlchemyExpenseReader:
    def __init__(self, unit_of_work: SqlAlchemyUnitOfWork) -> None:
        self._uow = unit_of_work

    async def list_entries(
        self,
        expense_filter: ExpenseFilter,
        *,
        skip: int = 0,
        limit: int = 50,
    ) -> list[LedgerEntry]:
        ledger = _expense_rows(expense_filter).subquery("ledger")
        stmt = (
            select(ledger)
            .order_by(ledger.c.entry_date.desc(), ledger.c.recorded_at.desc(), ledger.c.id)
            .offset(skip)
            .limit(limit)
        )
        rows = (await self._uow.session.execute(stmt)).mappings().all()
        return [LedgerEntry(**dict(row)) for row in rows]

    async def count_entries(self, expense_filter: ExpenseFilter) -> int:
        ledger = _expense_rows(expense_filter).subquery("ledger")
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


def _in_period(date_from: date, date_to: date) -> list[ColumnElement[bool]]:
    """Live (not voided, not deleted) expenses dated in the period."""
    return [
        ExpenseModel.is_deleted.is_(False),
        ExpenseModel.voided_at.is_(None),
        ExpenseModel.expense_date >= date_from,
        ExpenseModel.expense_date <= date_to,
    ]
