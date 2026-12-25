"""FastAPI dependency providers for expenses (feature 87)."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from lpg.api.v1.dependencies.unit_of_work import get_unit_of_work
from lpg.application.accounting.ports import (
    ExpenseCategoryRepository,
    ExpenseReader,
    ExpenseRepository,
)
from lpg.application.common.ports import UnitOfWork


def get_expense_repository(
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> ExpenseRepository:
    from lpg.infrastructure.persistence.repositories.expense import SqlAlchemyExpenseRepository

    return SqlAlchemyExpenseRepository(unit_of_work)  # type: ignore[arg-type]


def get_expense_category_repository(
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> ExpenseCategoryRepository:
    from lpg.infrastructure.persistence.repositories.expense import (
        SqlAlchemyExpenseCategoryRepository,
    )

    return SqlAlchemyExpenseCategoryRepository(unit_of_work)  # type: ignore[arg-type]


def get_expense_reader(
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> ExpenseReader:
    from lpg.infrastructure.persistence.repositories.expense_reader import (
        SqlAlchemyExpenseReader,
    )

    return SqlAlchemyExpenseReader(unit_of_work)  # type: ignore[arg-type]
