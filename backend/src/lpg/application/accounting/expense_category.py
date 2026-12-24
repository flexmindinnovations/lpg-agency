"""Expense category use cases (feature 87)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from lpg.domain.accounting.expense_category import STARTER_CATEGORIES, ExpenseCategory

if TYPE_CHECKING:
    import uuid

    from lpg.application.accounting.ports import ExpenseCategoryRepository
    from lpg.application.common.ports import UnitOfWork


class SeedStarterExpenseCategoriesUseCase:
    """Gives an agency the starter categories (`STARTER_CATEGORIES`) in one
    transaction, so it can record an expense on its first day.

    An agency that already has any category, including one it has switched off,
    is left alone: the list is theirs to edit once it exists.
    """

    def __init__(self, repository: ExpenseCategoryRepository, unit_of_work: UnitOfWork) -> None:
        self._repository = repository
        self._unit_of_work = unit_of_work

    async def execute(self, tenant_id: uuid.UUID) -> int:
        """Returns how many categories it added."""
        if await self._repository.list_categories():
            return 0
        for name in STARTER_CATEGORIES:
            await self._repository.save(
                ExpenseCategory(
                    category_id=self._repository.next_id(), tenant_id=tenant_id, name=name
                )
            )
        await self._unit_of_work.commit()
        return len(STARTER_CATEGORIES)
