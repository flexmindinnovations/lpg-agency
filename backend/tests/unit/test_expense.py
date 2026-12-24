"""Unit tests for the Expense and ExpenseCategory aggregates (feature 87)."""

from __future__ import annotations

import importlib.util
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from lpg.domain.accounting.expense import (
    MAX_AMOUNT,
    Expense,
    ExpenseDetails,
    ExpenseRecorded,
    ExpenseUpdated,
    ExpenseVoided,
)
from lpg.domain.accounting.expense_category import (
    NAME_MAX_LENGTH,
    STARTER_CATEGORIES,
    ExpenseCategory,
    ExpenseCategoryActivationChanged,
    ExpenseCategoryCreated,
    ExpenseCategoryRenamed,
)
from lpg.domain.common.base import InvariantViolation
from lpg.domain.inventory.vendor_bill import PaymentMode

TODAY = date(2026, 12, 24)
NOW = datetime(2026, 12, 24, 9, 30, tzinfo=UTC)
USER = uuid.uuid4()


def _details(**overrides: object) -> ExpenseDetails:
    fields: dict[str, object] = {
        "expense_date": TODAY,
        "category_id": uuid.uuid4(),
        "amount": Decimal("1250.00"),
        "mode": PaymentMode.CASH,
    }
    fields.update(overrides)
    return ExpenseDetails(**fields)  # type: ignore[arg-type]


def _expense(**overrides: object) -> Expense:
    return Expense(
        expense_id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        details=_details(**overrides),
        recorded_by=USER,
        today=TODAY,
    )


def _event_types(aggregate: Expense | ExpenseCategory) -> list[type]:
    """Read events through a function so an earlier `== ()` assert does not narrow them to empty."""
    return [type(event) for event in aggregate.events]


def _voided(expense: Expense) -> bool:
    """Read through a function so the type checker does not carry an earlier narrowing."""
    return expense.is_voided


class TestRecording:
    def test_records_and_raises_one_event(self) -> None:
        expense = _expense(paid_to="  Sharma   Petrol Pump ", reference=" Slip 118 ")

        assert expense.details.paid_to == "Sharma Petrol Pump"
        assert expense.details.reference == "Slip 118"
        assert expense.details.amount == Decimal("1250.00")
        assert expense.recorded_by == USER
        assert not _voided(expense)
        assert _event_types(expense) == [ExpenseRecorded]

    def test_blank_optional_text_is_stored_as_nothing(self) -> None:
        details = _expense(paid_to="   ", reference="", notes="\n").details

        assert (details.paid_to, details.reference, details.notes) == (None, None, None)

    def test_vehicle_and_trip_are_optional_and_kept(self) -> None:
        vehicle, route = uuid.uuid4(), uuid.uuid4()
        details = _expense(vehicle_id=vehicle, route_id=route).details

        assert (details.vehicle_id, details.route_id) == (vehicle, route)

    def test_a_mode_given_as_text_is_understood(self) -> None:
        assert _expense(mode="upi").details.mode is PaymentMode.UPI

    def test_an_unknown_mode_is_refused(self) -> None:
        with pytest.raises(ValueError, match="not a valid PaymentMode"):
            _expense(mode="barter")

    @pytest.mark.parametrize("amount", ["0", "-5.00", "0.00"])
    def test_amount_must_be_more_than_zero(self, amount: str) -> None:
        with pytest.raises(InvariantViolation) as caught:
            _expense(amount=Decimal(amount))
        assert caught.value.context["field"] == "amount"

    def test_amount_has_at_most_two_decimal_places(self) -> None:
        with pytest.raises(InvariantViolation, match="two decimal places"):
            _expense(amount=Decimal("10.005"))

    @pytest.mark.parametrize("amount", ["NaN", "Infinity"])
    def test_amount_must_be_a_number(self, amount: str) -> None:
        with pytest.raises(InvariantViolation):
            _expense(amount=Decimal(amount))

    def test_amount_has_a_ceiling(self) -> None:
        assert _expense(amount=MAX_AMOUNT).details.amount == MAX_AMOUNT
        with pytest.raises(InvariantViolation, match="at most"):
            _expense(amount=MAX_AMOUNT + Decimal("0.01"))

    def test_the_date_may_be_today_or_earlier_but_not_later(self) -> None:
        assert _expense(expense_date=TODAY).details.expense_date == TODAY
        assert _expense(expense_date=date(2026, 1, 1)).details.expense_date == date(2026, 1, 1)
        with pytest.raises(InvariantViolation) as caught:
            _expense(expense_date=date(2026, 12, 25))
        assert caught.value.context["field"] == "expense_date"

    def test_long_text_is_refused_naming_the_field(self) -> None:
        with pytest.raises(InvariantViolation) as caught:
            _expense(notes="x" * 1001)
        assert caught.value.context["field"] == "notes"

    def test_loading_a_stored_expense_does_not_judge_its_date(self) -> None:
        stored = Expense(
            expense_id=uuid.uuid4(),
            tenant_id=uuid.uuid4(),
            details=_details(expense_date=date(2027, 1, 1)),
            recorded_by=USER,
            is_new=False,
        )

        assert stored.events == ()


class TestUpdating:
    def test_changes_every_field_and_raises_an_event(self) -> None:
        expense = _expense()
        expense.clear_events()
        category = uuid.uuid4()

        expense.update(
            _details(category_id=category, amount=Decimal("99.50"), notes="Corrected"), today=TODAY
        )

        assert expense.details.category_id == category
        assert expense.details.amount == Decimal("99.50")
        assert _event_types(expense) == [ExpenseUpdated]

    def test_an_update_is_checked_like_a_new_expense(self) -> None:
        expense = _expense()

        with pytest.raises(InvariantViolation):
            expense.update(_details(amount=Decimal("0")), today=TODAY)
        with pytest.raises(InvariantViolation):
            expense.update(_details(expense_date=date(2026, 12, 31)), today=TODAY)
        assert expense.details.amount == Decimal("1250.00")


class TestVoiding:
    def test_voiding_keeps_the_record_and_says_who_and_why(self) -> None:
        expense = _expense()
        expense.clear_events()
        admin = uuid.uuid4()

        expense.void(voided_by=admin, reason="  Entered twice ", now=NOW)

        assert _voided(expense)
        assert (expense.voided_by, expense.voided_at, expense.void_reason) == (
            admin,
            NOW,
            "Entered twice",
        )
        assert expense.details.amount == Decimal("1250.00")
        assert _event_types(expense) == [ExpenseVoided]

    def test_a_reason_is_required(self) -> None:
        expense = _expense()

        with pytest.raises(InvariantViolation) as caught:
            expense.void(voided_by=USER, reason="   ", now=NOW)
        assert caught.value.context["field"] == "reason"
        assert not _voided(expense)

    def test_a_voided_expense_cannot_be_voided_or_changed_again(self) -> None:
        expense = _expense()
        expense.void(voided_by=USER, reason="Wrong", now=NOW)

        with pytest.raises(InvariantViolation, match="voided"):
            expense.void(voided_by=USER, reason="Again", now=NOW)
        with pytest.raises(InvariantViolation, match="voided"):
            expense.update(_details(), today=TODAY)


class TestCategory:
    def _category(self, name: str = "Fuel", **kwargs: object) -> ExpenseCategory:
        return ExpenseCategory(
            category_id=uuid.uuid4(),
            tenant_id=uuid.uuid4(),
            name=name,
            **kwargs,  # type: ignore[arg-type]
        )

    def test_a_new_category_is_active_and_raises_an_event(self) -> None:
        category = self._category("  Tea   and sundries ")

        assert category.name == "Tea and sundries"
        assert category.is_active
        assert _event_types(category) == [ExpenseCategoryCreated]

    @pytest.mark.parametrize("name", ["", "   ", None])
    def test_a_name_is_required(self, name: str | None) -> None:
        with pytest.raises(InvariantViolation) as caught:
            self._category(name)  # type: ignore[arg-type]
        assert caught.value.context["field"] == "name"

    def test_a_name_has_a_length_limit(self) -> None:
        assert self._category("x" * NAME_MAX_LENGTH).name == "x" * NAME_MAX_LENGTH
        with pytest.raises(InvariantViolation, match="at most"):
            self._category("x" * (NAME_MAX_LENGTH + 1))

    def test_rename_cleans_the_name_and_ignores_no_change(self) -> None:
        category = self._category()
        category.clear_events()

        category.rename("Fuel")
        assert category.events == ()

        category.rename("  Diesel  ")
        assert category.name == "Diesel"
        assert _event_types(category) == [ExpenseCategoryRenamed]

    def test_switching_off_and_on_raises_an_event_only_when_it_changes(self) -> None:
        category = self._category()
        category.clear_events()

        category.activate()
        assert category.events == ()

        category.deactivate()
        category.deactivate()
        assert not category.is_active
        category.activate()

        assert _event_types(category) == [
            ExpenseCategoryActivationChanged,
            ExpenseCategoryActivationChanged,
        ]

    def test_the_starter_list_is_what_the_owner_agreed(self) -> None:
        assert STARTER_CATEGORIES == (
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
        assert len({name.lower() for name in STARTER_CATEGORIES}) == len(STARTER_CATEGORIES)

    def test_the_migration_seeds_the_same_list(self) -> None:
        """A migration must not import application code, so it keeps its own copy."""
        path = (
            Path(__file__).resolve().parents[2]
            / "migrations"
            / "versions"
            / "f6c9e2b7a413_create_expenses.py"
        )
        spec = importlib.util.spec_from_file_location("expense_migration", path)
        assert spec is not None
        assert spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        assert module._STARTER_CATEGORIES == STARTER_CATEGORIES
