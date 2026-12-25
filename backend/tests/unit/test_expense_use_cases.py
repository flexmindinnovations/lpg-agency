"""Unit tests for the expense use cases (feature 87)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Any, cast
from zoneinfo import ZoneInfo

import pytest

from lpg.application.accounting.expense import (
    BACKDATE_LIMIT_DAYS,
    MAX_PAGE_SIZE,
    MAX_SUMMARY_DAYS,
    ExpenseInput,
    ExpenseSummaryQuery,
    ExpenseSummaryUseCase,
    GetExpenseQuery,
    GetExpenseUseCase,
    ListExpensesQuery,
    ListExpensesUseCase,
    RecordExpenseCommand,
    RecordExpenseUseCase,
    UpdateExpenseCommand,
    UpdateExpenseUseCase,
    VoidExpenseCommand,
    VoidExpenseUseCase,
)
from lpg.application.accounting.expense_category import (
    CreateExpenseCategoryCommand,
    CreateExpenseCategoryUseCase,
    ListExpenseCategoriesQuery,
    ListExpenseCategoriesUseCase,
    UpdateExpenseCategoryCommand,
    UpdateExpenseCategoryUseCase,
)
from lpg.application.accounting.ports import CategoryTotal, ExpenseFilter, VehicleTotal
from lpg.application.common.errors import ConflictError, NotFoundError, ValidationError
from lpg.domain.accounting.expense_category import ExpenseCategory
from lpg.domain.common.base import InvariantViolation

if TYPE_CHECKING:
    from lpg.domain.accounting.expense import Expense

TENANT = uuid.uuid4()
USER = uuid.uuid4()
TODAY = datetime.now(UTC).astimezone(ZoneInfo("Asia/Kolkata")).date()


class _Expenses:
    def __init__(self) -> None:
        self.rows: dict[uuid.UUID, Expense] = {}

    def next_id(self) -> uuid.UUID:
        return uuid.uuid4()

    async def save(self, expense: Expense) -> None:
        self.rows[expense.id] = expense

    async def get_by_id(self, expense_id: uuid.UUID) -> Expense | None:
        return self.rows.get(expense_id)


class _Categories:
    def __init__(self) -> None:
        self.rows: dict[uuid.UUID, ExpenseCategory] = {}

    def next_id(self) -> uuid.UUID:
        return uuid.uuid4()

    def add(self, name: str, *, active: bool = True) -> ExpenseCategory:
        category = ExpenseCategory(category_id=uuid.uuid4(), tenant_id=TENANT, name=name)
        if not active:
            category.deactivate()
        self.rows[category.id] = category
        return category

    async def save(self, category: ExpenseCategory) -> None:
        self.rows[category.id] = category

    async def get_by_id(self, category_id: uuid.UUID) -> ExpenseCategory | None:
        return self.rows.get(category_id)

    async def get_by_name(self, name: str) -> ExpenseCategory | None:
        wanted = " ".join(name.split()).lower()
        return next((c for c in self.rows.values() if c.name.lower() == wanted), None)

    async def list_categories(self, *, active_only: bool = False) -> list[ExpenseCategory]:
        return sorted(
            (c for c in self.rows.values() if c.is_active or not active_only),
            key=lambda c: c.name.lower(),
        )


@dataclass
class _Vehicle:
    registration_number: str


@dataclass
class _Route:
    vehicle_id: uuid.UUID
    date: datetime


class _Vehicles:
    def __init__(self) -> None:
        self.rows: dict[uuid.UUID, _Vehicle] = {}

    async def get_by_id(self, vehicle_id: uuid.UUID) -> _Vehicle | None:
        return self.rows.get(vehicle_id)


class _Routes:
    def __init__(self) -> None:
        self.rows: dict[uuid.UUID, _Route] = {}

    async def get_by_id(self, route_id: uuid.UUID) -> _Route | None:
        return self.rows.get(route_id)


class _Work:
    def __init__(self) -> None:
        self.commits = 0

    async def commit(self) -> None:
        self.commits += 1


class _Reader:
    def __init__(self) -> None:
        self.listed: list[tuple[ExpenseFilter, bool, int, int]] = []
        self.vendor_asked = False
        self.category_totals: list[CategoryTotal] = []
        self.vehicle_totals: list[VehicleTotal] = []

    async def list_entries(self, expense_filter, *, include_vendor_payments, skip=0, limit=50):
        self.listed.append((expense_filter, include_vendor_payments, skip, limit))
        return []

    async def count_entries(self, expense_filter, *, include_vendor_payments):  # noqa: ARG002
        return 0

    async def totals_by_category(self, date_from, date_to):  # noqa: ARG002
        return self.category_totals

    async def totals_by_vehicle(self, date_from, date_to):  # noqa: ARG002
        return self.vehicle_totals

    async def vendor_payments_total(self, date_from, date_to):  # noqa: ARG002
        self.vendor_asked = True
        return Decimal("400.00"), 2


class _World:
    def __init__(self) -> None:
        # Typed `Any`: the fakes implement only what the use cases call.
        self.expenses: Any = _Expenses()
        self.categories: Any = _Categories()
        self.vehicles: Any = _Vehicles()
        self.routes: Any = _Routes()
        self.work: Any = _Work()
        self.fuel = self.categories.add("Fuel")
        self.van = uuid.uuid4()
        self.vehicles.rows[self.van] = _Vehicle("MH12AB1234")

    def record(self) -> RecordExpenseUseCase:
        return RecordExpenseUseCase(
            self.expenses,
            self.categories,
            self.vehicles,
            self.routes,
            self.work,
        )

    def update(self) -> UpdateExpenseUseCase:
        return UpdateExpenseUseCase(
            self.expenses,
            self.categories,
            self.vehicles,
            self.routes,
            self.work,
        )

    def void(self) -> VoidExpenseUseCase:
        return VoidExpenseUseCase(
            self.expenses,
            self.categories,
            self.vehicles,
            self.routes,
            self.work,
        )

    def get(self) -> GetExpenseUseCase:
        return GetExpenseUseCase(self.expenses, self.categories, self.vehicles, self.routes)

    def data(self, **overrides: object) -> ExpenseInput:
        fields: dict[str, object] = {
            "expense_date": TODAY,
            "category_id": self.fuel.id,
            "amount": Decimal("1250.00"),
            "mode": "cash",
        }
        fields.update(overrides)
        return ExpenseInput(**fields)  # type: ignore[arg-type]

    async def recorded(self, **overrides: object) -> Expense:
        view = await self.record().execute(
            RecordExpenseCommand(
                tenant_id=TENANT,
                recorded_by=USER,
                data=self.data(**overrides),
                may_backdate=True,
            )
        )
        return view.expense


MINE = f"tenant/{TENANT}/expense-bills/"


class TestBillPhoto:
    async def test_records_with_the_agencys_own_bill(self) -> None:
        world = _World()

        expense = await world.recorded(bill_ref=f"{MINE}a1_bill.jpg")

        assert expense.details.bill_ref == f"{MINE}a1_bill.jpg"

    async def test_a_blank_bill_reads_as_none(self) -> None:
        world = _World()

        expense = await world.recorded(bill_ref="   ")

        assert expense.details.bill_ref is None

    async def test_another_agencys_file_or_any_other_path_is_refused(self) -> None:
        world = _World()
        other = f"tenant/{uuid.uuid4()}/expense-bills/x_bill.jpg"

        for ref in (other, "tenant/../etc/passwd", f"tenant/{TENANT}/kyc/x.jpg"):
            with pytest.raises(InvariantViolation) as caught:
                await world.recorded(bill_ref=ref)
            assert "uploading it with the expense" in str(caught.value)
        assert world.expenses.rows == {}

    async def test_replacing_the_bill_reports_the_old_file_for_deletion(self) -> None:
        world = _World()
        expense = await world.recorded(bill_ref=f"{MINE}old.jpg")

        view = await world.update().execute(
            UpdateExpenseCommand(
                expense_id=expense.id,
                data=world.data(bill_ref=f"{MINE}new.jpg"),
                may_backdate=True,
            )
        )

        assert view.expense.details.bill_ref == f"{MINE}new.jpg"
        assert view.replaced_bill_ref == f"{MINE}old.jpg"

    async def test_removing_the_bill_reports_the_old_file_for_deletion(self) -> None:
        world = _World()
        expense = await world.recorded(bill_ref=f"{MINE}old.jpg")

        view = await world.update().execute(
            UpdateExpenseCommand(
                expense_id=expense.id, data=world.data(bill_ref=None), may_backdate=True
            )
        )

        assert view.expense.details.bill_ref is None
        assert view.replaced_bill_ref == f"{MINE}old.jpg"

    async def test_keeping_the_same_bill_deletes_nothing(self) -> None:
        world = _World()
        expense = await world.recorded(bill_ref=f"{MINE}old.jpg")

        view = await world.update().execute(
            UpdateExpenseCommand(
                expense_id=expense.id,
                data=world.data(bill_ref=f"{MINE}old.jpg", notes="edited"),
                may_backdate=True,
            )
        )

        assert view.replaced_bill_ref is None


class TestRecording:
    async def test_records_with_the_names_a_screen_shows_and_commits_once(self) -> None:
        world = _World()
        route_id = uuid.uuid4()
        world.routes.rows[route_id] = _Route(
            world.van,
            datetime(2026, 12, 17, 20, 0, tzinfo=UTC),  # 18 Dec, 01:30 India time
        )

        view = await world.record().execute(
            RecordExpenseCommand(
                tenant_id=TENANT,
                recorded_by=USER,
                data=world.data(vehicle_id=world.van, route_id=route_id, paid_to="Sharma Pump"),
            )
        )

        assert view.category_name == "Fuel"
        assert view.vehicle_registration == "MH12AB1234"
        assert view.route_date == date(2026, 12, 18)
        assert view.expense.recorded_by == USER
        assert world.expenses.rows[view.expense.id] is view.expense
        assert world.work.commits == 1

    async def test_an_unknown_category_is_refused_and_nothing_is_saved(self) -> None:
        world = _World()

        with pytest.raises(ValidationError) as caught:
            await world.record().execute(
                RecordExpenseCommand(
                    tenant_id=TENANT, recorded_by=USER, data=world.data(category_id=uuid.uuid4())
                )
            )

        assert caught.value.context["field"] == "category_id"
        assert world.expenses.rows == {}
        assert world.work.commits == 0

    async def test_a_switched_off_category_is_refused_for_a_new_expense(self) -> None:
        world = _World()
        tea = world.categories.add("Tea", active=False)

        with pytest.raises(ValidationError, match="switched off"):
            await world.record().execute(
                RecordExpenseCommand(
                    tenant_id=TENANT, recorded_by=USER, data=world.data(category_id=tea.id)
                )
            )

    async def test_an_unknown_mode_names_the_choices(self) -> None:
        world = _World()

        with pytest.raises(ValidationError, match="cash, bank_transfer, upi, cheque"):
            await world.record().execute(
                RecordExpenseCommand(
                    tenant_id=TENANT, recorded_by=USER, data=world.data(mode="barter")
                )
            )

    async def test_an_unknown_vehicle_or_trip_is_refused(self) -> None:
        world = _World()

        with pytest.raises(ValidationError) as vehicle:
            await world.record().execute(
                RecordExpenseCommand(
                    tenant_id=TENANT,
                    recorded_by=USER,
                    data=world.data(vehicle_id=uuid.uuid4()),
                )
            )
        with pytest.raises(ValidationError) as route:
            await world.record().execute(
                RecordExpenseCommand(
                    tenant_id=TENANT, recorded_by=USER, data=world.data(route_id=uuid.uuid4())
                )
            )

        assert vehicle.value.context["field"] == "vehicle_id"
        assert route.value.context["field"] == "route_id"

    async def test_a_trip_run_by_another_vehicle_is_refused_but_with_no_vehicle_it_is_fine(
        self,
    ) -> None:
        world = _World()
        other_van = uuid.uuid4()
        world.vehicles.rows[other_van] = _Vehicle("MH12ZZ9999")
        route_id = uuid.uuid4()
        world.routes.rows[route_id] = _Route(other_van, datetime.now(UTC))

        with pytest.raises(ValidationError, match="different vehicle"):
            await world.record().execute(
                RecordExpenseCommand(
                    tenant_id=TENANT,
                    recorded_by=USER,
                    data=world.data(vehicle_id=world.van, route_id=route_id),
                )
            )
        trip_only = await world.record().execute(
            RecordExpenseCommand(
                tenant_id=TENANT, recorded_by=USER, data=world.data(route_id=route_id)
            )
        )
        same_vehicle = await world.record().execute(
            RecordExpenseCommand(
                tenant_id=TENANT,
                recorded_by=USER,
                data=world.data(vehicle_id=other_van, route_id=route_id),
            )
        )

        assert trip_only.expense.details.vehicle_id is None
        assert same_vehicle.vehicle_registration == "MH12ZZ9999"

    async def test_the_back_dating_limit_is_90_days_for_everyone_but_an_admin(self) -> None:
        world = _World()
        on_the_limit = TODAY - timedelta(days=BACKDATE_LIMIT_DAYS)
        too_old = TODAY - timedelta(days=BACKDATE_LIMIT_DAYS + 1)

        await world.record().execute(
            RecordExpenseCommand(
                tenant_id=TENANT, recorded_by=USER, data=world.data(expense_date=on_the_limit)
            )
        )
        with pytest.raises(ValidationError, match="90 days") as caught:
            await world.record().execute(
                RecordExpenseCommand(
                    tenant_id=TENANT, recorded_by=USER, data=world.data(expense_date=too_old)
                )
            )
        admin = await world.record().execute(
            RecordExpenseCommand(
                tenant_id=TENANT,
                recorded_by=USER,
                data=world.data(expense_date=too_old),
                may_backdate=True,
            )
        )

        assert caught.value.context["field"] == "expense_date"
        assert admin.expense.details.expense_date == too_old

    async def test_the_domain_rules_still_apply(self) -> None:
        world = _World()

        with pytest.raises(InvariantViolation):
            await world.record().execute(
                RecordExpenseCommand(
                    tenant_id=TENANT, recorded_by=USER, data=world.data(amount=Decimal("0"))
                )
            )
        with pytest.raises(InvariantViolation, match="future"):
            await world.record().execute(
                RecordExpenseCommand(
                    tenant_id=TENANT,
                    recorded_by=USER,
                    data=world.data(expense_date=TODAY + timedelta(days=1)),
                )
            )
        assert world.work.commits == 0


class TestUpdating:
    async def test_changes_the_expense_and_commits(self) -> None:
        world = _World()
        expense = await world.recorded()
        world.work.commits = 0
        rent = world.categories.add("Rent")

        view = await world.update().execute(
            UpdateExpenseCommand(
                expense_id=expense.id,
                data=world.data(category_id=rent.id, amount=Decimal("18000.00")),
            )
        )

        assert view.category_name == "Rent"
        assert view.expense.details.amount == Decimal("18000.00")
        assert world.work.commits == 1

    async def test_an_expense_may_keep_its_category_after_it_is_switched_off(self) -> None:
        world = _World()
        expense = await world.recorded()
        world.fuel.deactivate()

        view = await world.update().execute(
            UpdateExpenseCommand(expense_id=expense.id, data=world.data(notes="Still fine"))
        )

        assert view.expense.details.notes == "Still fine"

    async def test_but_it_cannot_move_to_a_category_that_is_switched_off(self) -> None:
        world = _World()
        expense = await world.recorded()
        tea = world.categories.add("Tea", active=False)

        with pytest.raises(ValidationError, match="switched off"):
            await world.update().execute(
                UpdateExpenseCommand(expense_id=expense.id, data=world.data(category_id=tea.id))
            )

    async def test_the_limit_applies_to_a_new_date_not_to_an_old_one_left_alone(self) -> None:
        world = _World()
        old = TODAY - timedelta(days=200)
        expense = await world.recorded(expense_date=old)

        kept = await world.update().execute(
            UpdateExpenseCommand(
                expense_id=expense.id, data=world.data(expense_date=old, notes="x")
            )
        )
        with pytest.raises(ValidationError, match="90 days"):
            await world.update().execute(
                UpdateExpenseCommand(
                    expense_id=expense.id,
                    data=world.data(expense_date=old - timedelta(days=1)),
                )
            )

        assert kept.expense.details.expense_date == old

    async def test_an_unknown_expense_is_not_found(self) -> None:
        world = _World()

        with pytest.raises(NotFoundError):
            await world.update().execute(
                UpdateExpenseCommand(expense_id=uuid.uuid4(), data=world.data())
            )


class TestVoidingAndReading:
    async def test_voiding_keeps_the_expense_and_names_who_and_why(self) -> None:
        world = _World()
        expense = await world.recorded()
        admin = uuid.uuid4()

        view = await world.void().execute(
            VoidExpenseCommand(expense_id=expense.id, voided_by=admin, reason="Entered twice")
        )

        assert view.expense.is_voided
        assert (view.expense.voided_by, view.expense.void_reason) == (admin, "Entered twice")
        assert expense.id in world.expenses.rows

    async def test_a_voided_expense_can_still_be_read(self) -> None:
        world = _World()
        expense = await world.recorded()
        await world.void().execute(
            VoidExpenseCommand(expense_id=expense.id, voided_by=USER, reason="Wrong")
        )

        view = await world.get().execute(GetExpenseQuery(expense_id=expense.id))

        assert view.expense.is_voided
        assert view.category_name == "Fuel"

    async def test_reading_an_unknown_expense_is_not_found(self) -> None:
        with pytest.raises(NotFoundError):
            await _World().get().execute(GetExpenseQuery(expense_id=uuid.uuid4()))


class TestListing:
    async def test_passes_the_filter_through_and_keeps_the_page_within_bounds(self) -> None:
        reader: Any = _Reader()
        use_case = ListExpensesUseCase(reader)
        expense_filter = ExpenseFilter(search="diesel")

        await use_case.execute(
            ListExpensesQuery(
                expense_filter=expense_filter, include_vendor_payments=True, skip=-5, limit=10_000
            )
        )

        assert reader.listed == [(expense_filter, True, 0, MAX_PAGE_SIZE)]

    async def test_a_backwards_period_is_refused(self) -> None:
        use_case = ListExpensesUseCase(cast("Any", _Reader()))

        with pytest.raises(ValidationError):
            await use_case.execute(
                ListExpensesQuery(
                    expense_filter=ExpenseFilter(
                        date_from=TODAY, date_to=TODAY - timedelta(days=1)
                    ),
                    include_vendor_payments=False,
                )
            )


class TestSummary:
    def _use_case(self, reader: _Reader) -> ExpenseSummaryUseCase:
        return ExpenseSummaryUseCase(reader)

    async def test_adds_vendor_payments_when_purchases_is_on(self) -> None:
        reader: Any = _Reader()
        reader.category_totals = [
            CategoryTotal(uuid.uuid4(), "Rent", Decimal("18000.00"), 1),
            CategoryTotal(uuid.uuid4(), "Fuel", Decimal("1500.00"), 2),
        ]

        summary = await self._use_case(reader).execute(
            ExpenseSummaryQuery(
                date_from=TODAY - timedelta(days=30), date_to=TODAY, include_vendor_payments=True
            )
        )

        assert summary.expenses_total == Decimal("19500.00")
        assert summary.vendor_purchases_total == Decimal("400.00")
        assert summary.vendor_payment_count == 2
        assert summary.total == Decimal("19900.00")
        assert summary.vendor_purchases_included is True

    async def test_leaves_vendor_payments_out_without_asking_when_purchases_is_off(self) -> None:
        reader: Any = _Reader()

        summary = await self._use_case(reader).execute(
            ExpenseSummaryQuery(
                date_from=TODAY - timedelta(days=30), date_to=TODAY, include_vendor_payments=False
            )
        )

        assert reader.vendor_asked is False
        assert summary.vendor_purchases_total == Decimal("0.00")
        assert summary.total == Decimal("0.00")
        assert summary.vendor_purchases_included is False

    async def test_a_period_must_be_in_order_and_under_a_year(self) -> None:
        use_case = self._use_case(cast("Any", _Reader()))

        with pytest.raises(ValidationError):
            await use_case.execute(
                ExpenseSummaryQuery(
                    date_from=TODAY, date_to=TODAY - timedelta(days=1), include_vendor_payments=True
                )
            )
        with pytest.raises(ValidationError, match=str(MAX_SUMMARY_DAYS)):
            await use_case.execute(
                ExpenseSummaryQuery(
                    date_from=TODAY - timedelta(days=MAX_SUMMARY_DAYS),
                    date_to=TODAY,
                    include_vendor_payments=True,
                )
            )
        await use_case.execute(
            ExpenseSummaryQuery(
                date_from=TODAY - timedelta(days=MAX_SUMMARY_DAYS - 1),
                date_to=TODAY,
                include_vendor_payments=True,
            )
        )


class TestCategories:
    async def test_create_trims_the_name_and_refuses_a_duplicate_ignoring_case(self) -> None:
        categories: Any = _Categories()
        work: Any = _Work()
        create = CreateExpenseCategoryUseCase(categories, work)

        made = await create.execute(CreateExpenseCategoryCommand(tenant_id=TENANT, name="  Fuel "))
        with pytest.raises(ConflictError, match="Fuel"):
            await create.execute(CreateExpenseCategoryCommand(tenant_id=TENANT, name="FUEL"))

        assert made.name == "Fuel"
        assert work.commits == 1

    async def test_update_renames_and_switches_without_clashing_with_itself(self) -> None:
        categories: Any = _Categories()
        work: Any = _Work()
        fuel, rent = categories.add("Fuel"), categories.add("Rent")
        update = UpdateExpenseCategoryUseCase(categories, work)

        renamed = await update.execute(
            UpdateExpenseCategoryCommand(category_id=fuel.id, name="fuel", is_active=True)
        )
        off = await update.execute(
            UpdateExpenseCategoryCommand(category_id=rent.id, name="Rent", is_active=False)
        )
        with pytest.raises(ConflictError):
            await update.execute(
                UpdateExpenseCategoryCommand(category_id=rent.id, name="FUEL", is_active=True)
            )
        with pytest.raises(NotFoundError):
            await update.execute(
                UpdateExpenseCategoryCommand(category_id=uuid.uuid4(), name="X", is_active=True)
            )

        assert renamed.name == "fuel"
        assert off.is_active is False

    async def test_list_can_leave_out_the_switched_off(self) -> None:
        categories: Any = _Categories()
        categories.add("Rent", active=False)
        categories.add("Fuel")
        use_case = ListExpenseCategoriesUseCase(categories)

        everything = await use_case.execute(ListExpenseCategoriesQuery())
        active = await use_case.execute(ListExpenseCategoriesQuery(active_only=True))

        assert [c.name for c in everything] == ["Fuel", "Rent"]
        assert [c.name for c in active] == ["Fuel"]
