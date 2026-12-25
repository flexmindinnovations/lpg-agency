"""Use cases for expenses (feature 87): record, change, void, read and total
what the agency spends that is not a vendor bill.

One transaction per command. The `Expense` aggregate owns the money and date
rules; this layer adds what needs a query: the category, vehicle and trip exist,
a new expense is filed under a category that is still on offer, the trip belongs
to the vehicle, and the back-dating limit for people who are not agency admins.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from lpg.application.common.cqrs import Command, Query
from lpg.application.common.errors import NotFoundError, ValidationError
from lpg.domain.accounting.expense import Expense, ExpenseDetails
from lpg.domain.inventory.vendor_bill import PaymentMode

if TYPE_CHECKING:
    import uuid

    from lpg.application.accounting.ports import (
        CategoryTotal,
        ExpenseCategoryRepository,
        ExpenseFilter,
        ExpenseReader,
        ExpenseRepository,
        LedgerEntry,
        VehicleTotal,
    )
    from lpg.application.common.ports import UnitOfWork
    from lpg.application.delivery.ports import RouteRepository, VehicleRepository

MAX_PAGE_SIZE = 200
#: How far back an expense may be dated by someone who is not an agency admin.
BACKDATE_LIMIT_DAYS = 90
#: The longest period the summary will total, so one call stays cheap.
MAX_SUMMARY_DAYS = 366
_IST = ZoneInfo("Asia/Kolkata")
_ZERO = Decimal("0.00")


def _today() -> date:
    return datetime.now(UTC).astimezone(_IST).date()


def _now() -> datetime:
    return datetime.now(UTC)


async def require_expense(repository: ExpenseRepository, expense_id: uuid.UUID) -> Expense:
    expense = await repository.get_by_id(expense_id)
    if expense is None:
        msg = f"No expense visible with id {expense_id}."
        raise NotFoundError(msg, expense_id=str(expense_id))
    return expense


@dataclass(frozen=True, slots=True)
class ExpenseInput:
    """An expense as the person typed it."""

    expense_date: date
    category_id: uuid.UUID
    amount: Decimal
    mode: str
    paid_to: str | None = None
    reference: str | None = None
    notes: str | None = None
    vehicle_id: uuid.UUID | None = None
    route_id: uuid.UUID | None = None
    bill_ref: str | None = None


@dataclass(frozen=True, slots=True)
class ExpenseView:
    """An expense with the names a screen shows. Built before the commit: once
    the transaction ends, the tenant scope that row-level security needs is gone."""

    expense: Expense
    category_name: str
    vehicle_registration: str | None
    route_date: date | None
    #: The bill file an update just replaced or removed; the caller deletes it
    #: from storage once the change is committed.
    replaced_bill_ref: str | None = None


class _ExpenseChecks:
    """What needs a query: the category, the vehicle and the trip."""

    def __init__(
        self,
        categories: ExpenseCategoryRepository,
        vehicles: VehicleRepository,
        routes: RouteRepository,
    ) -> None:
        self._categories = categories
        self._vehicles = vehicles
        self._routes = routes

    async def details(
        self,
        data: ExpenseInput,
        *,
        keep_category: uuid.UUID | None = None,
        keep_date: date | None = None,
        may_backdate: bool,
    ) -> ExpenseDetails:
        """Check `data` and return it as `ExpenseDetails`.

        `keep_category` is the category an existing expense already has: it may
        stay even if switched off since. `keep_date` is the date it already has:
        the back-dating limit applies only when the date is being changed.
        """
        category = await self._categories.get_by_id(data.category_id)
        if category is None:
            msg = "Choose one of your expense categories."
            raise ValidationError(msg, field="category_id")
        if not category.is_active and category.id != keep_category:
            msg = f"The category '{category.name}' is switched off. Choose another."
            raise ValidationError(msg, field="category_id")
        if not may_backdate and data.expense_date != keep_date:
            earliest = _today() - timedelta(days=BACKDATE_LIMIT_DAYS)
            if data.expense_date < earliest:
                msg = (
                    f"Only an agency admin can date an expense more than "
                    f"{BACKDATE_LIMIT_DAYS} days back."
                )
                raise ValidationError(msg, field="expense_date")
        await self._vehicle_and_trip(data)
        return ExpenseDetails(
            expense_date=data.expense_date,
            category_id=category.id,
            amount=data.amount,
            mode=_mode(data.mode),
            paid_to=data.paid_to,
            reference=data.reference,
            notes=data.notes,
            vehicle_id=data.vehicle_id,
            route_id=data.route_id,
            bill_ref=data.bill_ref,
        )

    async def _vehicle_and_trip(self, data: ExpenseInput) -> None:
        if data.vehicle_id is not None and await self._vehicles.get_by_id(data.vehicle_id) is None:
            msg = "Choose one of your vehicles."
            raise ValidationError(msg, field="vehicle_id")
        if data.route_id is None:
            return
        route = await self._routes.get_by_id(data.route_id)
        if route is None:
            msg = "Choose one of your trips."
            raise ValidationError(msg, field="route_id")
        if data.vehicle_id is not None and route.vehicle_id != data.vehicle_id:
            msg = "That trip was run by a different vehicle. Pick the trip's vehicle, or none."
            raise ValidationError(msg, field="route_id")

    async def view(self, expense: Expense) -> ExpenseView:
        category = await self._categories.get_by_id(expense.details.category_id)
        vehicle = (
            await self._vehicles.get_by_id(expense.details.vehicle_id)
            if expense.details.vehicle_id is not None
            else None
        )
        route = (
            await self._routes.get_by_id(expense.details.route_id)
            if expense.details.route_id is not None
            else None
        )
        return ExpenseView(
            expense=expense,
            category_name=category.name if category is not None else "",
            vehicle_registration=vehicle.registration_number if vehicle is not None else None,
            route_date=route.date.astimezone(_IST).date() if route is not None else None,
        )


def _mode(value: str) -> PaymentMode:
    try:
        return PaymentMode(value)
    except ValueError:
        modes = ", ".join(mode.value for mode in PaymentMode)
        msg = f"Choose how it was paid: {modes}."
        raise ValidationError(msg, field="mode") from None


# ---------------------------------------------------------------------------
# Record, change and void
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RecordExpenseCommand(Command):
    tenant_id: uuid.UUID
    recorded_by: uuid.UUID
    data: ExpenseInput
    may_backdate: bool = False


class RecordExpenseUseCase:
    def __init__(
        self,
        repository: ExpenseRepository,
        category_repository: ExpenseCategoryRepository,
        vehicle_repository: VehicleRepository,
        route_repository: RouteRepository,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._repository = repository
        self._checks = _ExpenseChecks(category_repository, vehicle_repository, route_repository)
        self._unit_of_work = unit_of_work

    async def execute(self, command: RecordExpenseCommand) -> ExpenseView:
        details = await self._checks.details(command.data, may_backdate=command.may_backdate)
        expense = Expense(
            expense_id=self._repository.next_id(),
            tenant_id=command.tenant_id,
            details=details,
            recorded_by=command.recorded_by,
            today=_today(),
        )
        await self._repository.save(expense)
        view = await self._checks.view(expense)
        await self._unit_of_work.commit()
        return view


@dataclass(frozen=True, slots=True)
class UpdateExpenseCommand(Command):
    expense_id: uuid.UUID
    data: ExpenseInput
    may_backdate: bool = False


class UpdateExpenseUseCase:
    def __init__(
        self,
        repository: ExpenseRepository,
        category_repository: ExpenseCategoryRepository,
        vehicle_repository: VehicleRepository,
        route_repository: RouteRepository,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._repository = repository
        self._checks = _ExpenseChecks(category_repository, vehicle_repository, route_repository)
        self._unit_of_work = unit_of_work

    async def execute(self, command: UpdateExpenseCommand) -> ExpenseView:
        expense = await require_expense(self._repository, command.expense_id)
        details = await self._checks.details(
            command.data,
            keep_category=expense.details.category_id,
            keep_date=expense.details.expense_date,
            may_backdate=command.may_backdate,
        )
        previous_bill = expense.details.bill_ref
        expense.update(details, today=_today())
        await self._repository.save(expense)
        view = await self._checks.view(expense)
        if previous_bill is not None and previous_bill != expense.details.bill_ref:
            view = replace(view, replaced_bill_ref=previous_bill)
        await self._unit_of_work.commit()
        return view


@dataclass(frozen=True, slots=True)
class VoidExpenseCommand(Command):
    expense_id: uuid.UUID
    voided_by: uuid.UUID
    reason: str


class VoidExpenseUseCase:
    def __init__(
        self,
        repository: ExpenseRepository,
        category_repository: ExpenseCategoryRepository,
        vehicle_repository: VehicleRepository,
        route_repository: RouteRepository,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._repository = repository
        self._checks = _ExpenseChecks(category_repository, vehicle_repository, route_repository)
        self._unit_of_work = unit_of_work

    async def execute(self, command: VoidExpenseCommand) -> ExpenseView:
        expense = await require_expense(self._repository, command.expense_id)
        expense.void(voided_by=command.voided_by, reason=command.reason, now=_now())
        await self._repository.save(expense)
        view = await self._checks.view(expense)
        await self._unit_of_work.commit()
        return view


# ---------------------------------------------------------------------------
# Read
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GetExpenseQuery(Query):
    expense_id: uuid.UUID


class GetExpenseUseCase:
    def __init__(
        self,
        repository: ExpenseRepository,
        category_repository: ExpenseCategoryRepository,
        vehicle_repository: VehicleRepository,
        route_repository: RouteRepository,
    ) -> None:
        self._repository = repository
        self._checks = _ExpenseChecks(category_repository, vehicle_repository, route_repository)

    async def execute(self, query: GetExpenseQuery) -> ExpenseView:
        return await self._checks.view(await require_expense(self._repository, query.expense_id))


@dataclass(frozen=True, slots=True)
class ListExpensesQuery(Query):
    expense_filter: ExpenseFilter
    include_vendor_payments: bool
    skip: int = 0
    limit: int = 50


class ListExpensesUseCase:
    """The list people see: expenses, and vendor payments when Purchases is on."""

    def __init__(self, reader: ExpenseReader) -> None:
        self._reader = reader

    async def execute(self, query: ListExpensesQuery) -> tuple[list[LedgerEntry], int]:
        entry_filter = query.expense_filter
        if (
            entry_filter.date_from is not None
            and entry_filter.date_to is not None
            and entry_filter.date_from > entry_filter.date_to
        ):
            msg = "The start date is after the end date."
            raise ValidationError(msg, field="date_from")
        limit = min(max(query.limit, 1), MAX_PAGE_SIZE)
        entries = await self._reader.list_entries(
            entry_filter,
            include_vendor_payments=query.include_vendor_payments,
            skip=max(query.skip, 0),
            limit=limit,
        )
        total = await self._reader.count_entries(
            entry_filter, include_vendor_payments=query.include_vendor_payments
        )
        return entries, total


@dataclass(frozen=True, slots=True)
class ExpenseSummaryQuery(Query):
    date_from: date
    date_to: date
    include_vendor_payments: bool


@dataclass(frozen=True, slots=True)
class ExpenseSummary:
    date_from: date
    date_to: date
    expenses_total: Decimal
    vendor_purchases_total: Decimal
    vendor_payment_count: int
    vendor_purchases_included: bool
    by_category: list[CategoryTotal]
    by_vehicle: list[VehicleTotal]

    @property
    def total(self) -> Decimal:
        return self.expenses_total + self.vendor_purchases_total


class ExpenseSummaryUseCase:
    """What was spent in a period. Voided rows count nowhere. Vendor payments
    are counted on the day they were paid, and only when Purchases is on."""

    def __init__(self, reader: ExpenseReader) -> None:
        self._reader = reader

    async def execute(self, query: ExpenseSummaryQuery) -> ExpenseSummary:
        if query.date_from > query.date_to:
            msg = "The start date is after the end date."
            raise ValidationError(msg, field="date_from")
        if (query.date_to - query.date_from).days >= MAX_SUMMARY_DAYS:
            msg = f"Choose a period of at most {MAX_SUMMARY_DAYS} days."
            raise ValidationError(msg, field="date_to")
        by_category = await self._reader.totals_by_category(query.date_from, query.date_to)
        by_vehicle = await self._reader.totals_by_vehicle(query.date_from, query.date_to)
        vendor_total, vendor_count = (
            await self._reader.vendor_payments_total(query.date_from, query.date_to)
            if query.include_vendor_payments
            else (_ZERO, 0)
        )
        return ExpenseSummary(
            date_from=query.date_from,
            date_to=query.date_to,
            expenses_total=sum((c.total for c in by_category), _ZERO),
            vendor_purchases_total=vendor_total,
            vendor_payment_count=vendor_count,
            vendor_purchases_included=query.include_vendor_payments,
            by_category=by_category,
            by_vehicle=by_vehicle,
        )
