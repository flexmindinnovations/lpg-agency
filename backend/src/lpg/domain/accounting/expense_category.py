"""Expense category aggregate root: a heading an agency files its spending under.

Feature 87. Every agency starts with `STARTER_CATEGORIES` and can add, rename
or switch off its own. A category is never deleted: a switched-off one is not
offered for new expenses but stays on the old ones. Uniqueness of the name per
agency (ignoring case) needs a query, so it is checked in the application layer
and backed by a unique index.
"""

from __future__ import annotations

import uuid  # noqa: TC003
from dataclasses import dataclass

from lpg.domain.common.base import AggregateRoot, DomainEvent, InvariantViolation

NAME_MAX_LENGTH = 100

#: What a new agency starts with. Each can be renamed or switched off.
STARTER_CATEGORIES: tuple[str, ...] = (
    "Fuel",
    "Vehicle repair and service",
    "Insurance, permits and tax",
    "Driver and staff allowance",
    "Rent",
    "Electricity",
    "Phone and internet",
    "Office and stationery",
    "Tea and sundries",
    "Other",
)


@dataclass(frozen=True, slots=True)
class ExpenseCategoryCreated(DomainEvent):
    category_id: uuid.UUID
    tenant_id: uuid.UUID
    name: str


@dataclass(frozen=True, slots=True)
class ExpenseCategoryRenamed(DomainEvent):
    category_id: uuid.UUID
    name: str


@dataclass(frozen=True, slots=True)
class ExpenseCategoryActivationChanged(DomainEvent):
    category_id: uuid.UUID
    is_active: bool


def normalise_category_name(value: str | None) -> str:
    cleaned = " ".join((value or "").split())
    if not cleaned:
        msg = "Category name must not be empty."
        raise InvariantViolation(msg, field="name")
    if len(cleaned) > NAME_MAX_LENGTH:
        msg = f"Category name must be at most {NAME_MAX_LENGTH} characters."
        raise InvariantViolation(msg, field="name")
    return cleaned


class ExpenseCategory(AggregateRoot):
    __slots__ = ("_is_active", "_name", "_tenant_id")

    def __init__(
        self,
        *,
        category_id: uuid.UUID,
        tenant_id: uuid.UUID,
        name: str,
        is_active: bool = True,
        version: int = 1,
        is_new: bool = True,
    ) -> None:
        super().__init__(category_id, version=version)
        self._tenant_id = tenant_id
        self._name = normalise_category_name(name)
        self._is_active = is_active
        if is_new:
            self.record_event(
                ExpenseCategoryCreated(
                    category_id=category_id, tenant_id=tenant_id, name=self._name
                )
            )

    @property
    def tenant_id(self) -> uuid.UUID:
        return self._tenant_id

    @property
    def name(self) -> str:
        return self._name

    @property
    def is_active(self) -> bool:
        return self._is_active

    def rename(self, name: str) -> None:
        cleaned = normalise_category_name(name)
        if cleaned == self._name:
            return
        self._name = cleaned
        self.record_event(ExpenseCategoryRenamed(category_id=self.id, name=cleaned))

    def deactivate(self) -> None:
        """Stop offering the category on new expenses; old expenses keep it."""
        if not self._is_active:
            return
        self._is_active = False
        self.record_event(ExpenseCategoryActivationChanged(category_id=self.id, is_active=False))

    def activate(self) -> None:
        if self._is_active:
            return
        self._is_active = True
        self.record_event(ExpenseCategoryActivationChanged(category_id=self.id, is_active=True))
