"""Expense category use cases (feature 87)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from lpg.application.common.cqrs import Command, Query
from lpg.application.common.errors import ConflictError, NotFoundError
from lpg.domain.accounting.expense_category import (
    STARTER_CATEGORIES,
    ExpenseCategory,
    normalise_category_name,
)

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


async def require_category(
    repository: ExpenseCategoryRepository, category_id: uuid.UUID
) -> ExpenseCategory:
    category = await repository.get_by_id(category_id)
    if category is None:
        msg = f"No expense category visible with id {category_id}."
        raise NotFoundError(msg, category_id=str(category_id))
    return category


async def _require_free_name(
    repository: ExpenseCategoryRepository, name: str, *, ignoring: uuid.UUID | None = None
) -> None:
    clean = normalise_category_name(name)
    existing = await repository.get_by_name(clean)
    if existing is not None and existing.id != ignoring:
        msg = f"You already have a category called '{existing.name}'."
        raise ConflictError(msg, field="name")


@dataclass(frozen=True, slots=True)
class ListExpenseCategoriesQuery(Query):
    active_only: bool = False


class ListExpenseCategoriesUseCase:
    def __init__(self, repository: ExpenseCategoryRepository) -> None:
        self._repository = repository

    async def execute(self, query: ListExpenseCategoriesQuery) -> list[ExpenseCategory]:
        return await self._repository.list_categories(active_only=query.active_only)


@dataclass(frozen=True, slots=True)
class CreateExpenseCategoryCommand(Command):
    tenant_id: uuid.UUID
    name: str


class CreateExpenseCategoryUseCase:
    def __init__(self, repository: ExpenseCategoryRepository, unit_of_work: UnitOfWork) -> None:
        self._repository = repository
        self._unit_of_work = unit_of_work

    async def execute(self, command: CreateExpenseCategoryCommand) -> ExpenseCategory:
        await _require_free_name(self._repository, command.name)
        category = ExpenseCategory(
            category_id=self._repository.next_id(),
            tenant_id=command.tenant_id,
            name=command.name,
        )
        await self._repository.save(category)
        await self._unit_of_work.commit()
        return category


@dataclass(frozen=True, slots=True)
class UpdateExpenseCategoryCommand(Command):
    category_id: uuid.UUID
    name: str
    is_active: bool


class UpdateExpenseCategoryUseCase:
    """Rename a category and switch it on or off. Never a delete: expenses
    already filed under it keep it."""

    def __init__(self, repository: ExpenseCategoryRepository, unit_of_work: UnitOfWork) -> None:
        self._repository = repository
        self._unit_of_work = unit_of_work

    async def execute(self, command: UpdateExpenseCategoryCommand) -> ExpenseCategory:
        category = await require_category(self._repository, command.category_id)
        await _require_free_name(self._repository, command.name, ignoring=category.id)
        category.rename(command.name)
        if command.is_active:
            category.activate()
        else:
            category.deactivate()
        await self._repository.save(category)
        await self._unit_of_work.commit()
        return category
