"""Unit tests for the expense category use cases (feature 87)."""

from __future__ import annotations

import uuid

from lpg.application.accounting.expense_category import SeedStarterExpenseCategoriesUseCase
from lpg.domain.accounting.expense_category import STARTER_CATEGORIES, ExpenseCategory


class _FakeRepository:
    def __init__(self, existing: list[ExpenseCategory] | None = None) -> None:
        self.saved: list[ExpenseCategory] = list(existing or [])

    def next_id(self) -> uuid.UUID:
        return uuid.uuid4()

    async def save(self, category: ExpenseCategory) -> None:
        self.saved.append(category)

    async def list_categories(self, *, active_only: bool = False) -> list[ExpenseCategory]:
        return [c for c in self.saved if c.is_active or not active_only]


class _FakeUnitOfWork:
    def __init__(self) -> None:
        self.commits = 0

    async def commit(self) -> None:
        self.commits += 1


class TestSeedStarterExpenseCategories:
    async def test_gives_a_new_agency_the_starter_list_in_one_transaction(self) -> None:
        tenant_id = uuid.uuid4()
        repository, unit_of_work = _FakeRepository(), _FakeUnitOfWork()

        added = await SeedStarterExpenseCategoriesUseCase(
            repository,  # type: ignore[arg-type]
            unit_of_work,  # type: ignore[arg-type]
        ).execute(tenant_id)

        assert added == len(STARTER_CATEGORIES)
        assert [c.name for c in repository.saved] == list(STARTER_CATEGORIES)
        assert {c.tenant_id for c in repository.saved} == {tenant_id}
        assert all(c.is_active for c in repository.saved)
        assert unit_of_work.commits == 1

    async def test_leaves_an_agency_that_already_has_categories_alone(self) -> None:
        tenant_id = uuid.uuid4()
        mine = ExpenseCategory(category_id=uuid.uuid4(), tenant_id=tenant_id, name="Fuel")
        mine.deactivate()
        repository, unit_of_work = _FakeRepository([mine]), _FakeUnitOfWork()

        added = await SeedStarterExpenseCategoriesUseCase(
            repository,  # type: ignore[arg-type]
            unit_of_work,  # type: ignore[arg-type]
        ).execute(tenant_id)

        assert added == 0
        assert repository.saved == [mine]
        assert unit_of_work.commits == 0
