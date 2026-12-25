"""SQLAlchemy implementations of `ExpenseRepository` and `ExpenseCategoryRepository`
(feature 87).

Tenant isolation is row-level security on `accounting.expense` and
`accounting.expense_category`: no query here filters by tenant, and none needs to.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import func, or_, select

from lpg.domain.accounting.expense import Expense, ExpenseDetails
from lpg.domain.accounting.expense_category import ExpenseCategory
from lpg.domain.inventory.vendor_bill import PaymentMode
from lpg.infrastructure.persistence.models.accounting import ExpenseCategoryModel, ExpenseModel

if TYPE_CHECKING:
    from sqlalchemy import ColumnElement

    from lpg.application.accounting.ports import ExpenseFilter
    from lpg.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork

_DETAIL_FIELDS = (
    "expense_date",
    "category_id",
    "amount",
    "paid_to",
    "reference",
    "notes",
    "vehicle_id",
    "route_id",
    "bill_ref",
)


class SqlAlchemyExpenseCategoryRepository:
    def __init__(self, unit_of_work: SqlAlchemyUnitOfWork) -> None:
        self._uow = unit_of_work

    def next_id(self) -> uuid.UUID:
        return uuid.uuid4()

    def _to_domain(self, row: ExpenseCategoryModel) -> ExpenseCategory:
        category = ExpenseCategory(
            category_id=row.id,
            tenant_id=row.tenant_id,
            name=row.name,
            is_active=row.is_active,
            version=row.version,
            is_new=False,
        )
        category.clear_events()
        self._uow.register_aggregate(category)
        return category

    async def save(self, category: ExpenseCategory) -> None:
        row = (
            (
                await self._uow.session.execute(
                    select(ExpenseCategoryModel).where(ExpenseCategoryModel.id == category.id)
                )
            )
            .scalars()
            .first()
        )
        if row is None:
            row = ExpenseCategoryModel(id=category.id, tenant_id=category.tenant_id)
            self._sync_row(row, category)
            self._uow.session.add(row)
            # A new category never passed through `_to_domain`, so register it
            # here or its `ExpenseCategoryCreated` event is never collected.
            self._uow.register_aggregate(category)
        else:
            self._sync_row(row, category)

    @staticmethod
    def _sync_row(row: ExpenseCategoryModel, category: ExpenseCategory) -> None:
        row.name = category.name
        row.is_active = category.is_active
        row.updated_at = datetime.now(UTC)
        row.version = category.version

    async def get_by_id(self, category_id: uuid.UUID) -> ExpenseCategory | None:
        stmt = select(ExpenseCategoryModel).where(
            ExpenseCategoryModel.id == category_id, ExpenseCategoryModel.is_deleted.is_(False)
        )
        row = (await self._uow.session.execute(stmt)).scalars().first()
        return self._to_domain(row) if row is not None else None

    async def get_by_name(self, name: str) -> ExpenseCategory | None:
        stmt = select(ExpenseCategoryModel).where(
            func.lower(ExpenseCategoryModel.name) == " ".join(name.split()).lower(),
            ExpenseCategoryModel.is_deleted.is_(False),
        )
        row = (await self._uow.session.execute(stmt)).scalars().first()
        return self._to_domain(row) if row is not None else None

    async def list_categories(self, *, active_only: bool = False) -> list[ExpenseCategory]:
        conditions: list[ColumnElement[bool]] = [ExpenseCategoryModel.is_deleted.is_(False)]
        if active_only:
            conditions.append(ExpenseCategoryModel.is_active.is_(True))
        stmt = (
            select(ExpenseCategoryModel)
            .where(*conditions)
            .order_by(func.lower(ExpenseCategoryModel.name))
        )
        rows = (await self._uow.session.execute(stmt)).scalars().all()
        return [self._to_domain(row) for row in rows]


class SqlAlchemyExpenseRepository:
    def __init__(self, unit_of_work: SqlAlchemyUnitOfWork) -> None:
        self._uow = unit_of_work

    def next_id(self) -> uuid.UUID:
        return uuid.uuid4()

    def _to_domain(self, row: ExpenseModel) -> Expense:
        expense = Expense(
            expense_id=row.id,
            tenant_id=row.tenant_id,
            details=ExpenseDetails(
                **{field: getattr(row, field) for field in _DETAIL_FIELDS},
                mode=PaymentMode(row.mode),
            ),
            recorded_by=row.recorded_by,
            voided_at=row.voided_at,
            voided_by=row.voided_by,
            void_reason=row.void_reason,
            version=row.version,
            is_new=False,
        )
        expense.clear_events()
        self._uow.register_aggregate(expense)
        return expense

    @staticmethod
    def _sync_row(row: ExpenseModel, expense: Expense) -> None:
        for field in _DETAIL_FIELDS:
            setattr(row, field, getattr(expense.details, field))
        row.mode = expense.details.mode.value
        row.voided_at = expense.voided_at
        row.voided_by = expense.voided_by
        row.void_reason = expense.void_reason
        row.updated_at = datetime.now(UTC)
        row.version = expense.version

    @staticmethod
    def _conditions(expense_filter: ExpenseFilter) -> list[ColumnElement[bool]]:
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
                )
            )
        return conditions

    async def save(self, expense: Expense) -> None:
        row = (
            (
                await self._uow.session.execute(
                    select(ExpenseModel).where(ExpenseModel.id == expense.id)
                )
            )
            .scalars()
            .first()
        )
        if row is None:
            row = ExpenseModel(
                id=expense.id, tenant_id=expense.tenant_id, recorded_by=expense.recorded_by
            )
            self._sync_row(row, expense)
            self._uow.session.add(row)
            # A new expense never passed through `_to_domain`, so register it
            # here or its `ExpenseRecorded` event is never collected.
            self._uow.register_aggregate(expense)
        else:
            self._sync_row(row, expense)

    async def get_by_id(self, expense_id: uuid.UUID) -> Expense | None:
        stmt = select(ExpenseModel).where(
            ExpenseModel.id == expense_id, ExpenseModel.is_deleted.is_(False)
        )
        row = (await self._uow.session.execute(stmt)).scalars().first()
        return self._to_domain(row) if row is not None else None

    async def list_expenses(
        self, expense_filter: ExpenseFilter, *, skip: int = 0, limit: int = 50
    ) -> list[Expense]:
        stmt = (
            select(ExpenseModel)
            .where(*self._conditions(expense_filter))
            .order_by(ExpenseModel.expense_date.desc(), ExpenseModel.created_at.desc())
            .offset(skip)
            .limit(limit)
        )
        rows = (await self._uow.session.execute(stmt)).scalars().all()
        return [self._to_domain(row) for row in rows]

    async def count_expenses(self, expense_filter: ExpenseFilter) -> int:
        stmt = (
            select(func.count()).select_from(ExpenseModel).where(*self._conditions(expense_filter))
        )
        return int((await self._uow.session.execute(stmt)).scalar_one())
