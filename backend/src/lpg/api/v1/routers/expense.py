"""Expenses: what the agency spends that is not a vendor bill (feature 87).

- `GET /expenses`, `GET /expenses/{id}`, `GET /expenses/summary` -
  `expenses:read` (agency admin, manager, accountant). The list also shows each
  payment made to a vendor, on the day it was paid, when Purchases is on.
- `POST /expenses`, `PUT /expenses/{id}` - `expenses:manage` (agency admin,
  accountant). Only an agency admin can date an expense more than 90 days back.
- `POST /expenses/{id}/void` - `tenant:configure` (an admin): an expense is never
  deleted, a wrong one is voided with a reason.
- `GET /expense-categories` - `expenses:read`; `POST` and `PUT` - `tenant:configure`.

Domain and application errors are never caught here; they propagate to the
global handlers in `lpg.api.middleware.problem_details`.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status

from lpg.api.v1.dependencies.delivery import get_route_repository, get_vehicle_repository
from lpg.api.v1.dependencies.expense import (
    get_expense_category_repository,
    get_expense_reader,
    get_expense_repository,
)
from lpg.api.v1.dependencies.identity import require_permission
from lpg.api.v1.dependencies.license import get_module_setting_repository
from lpg.api.v1.dependencies.order import get_file_storage
from lpg.api.v1.dependencies.unit_of_work import get_unit_of_work
from lpg.api.v1.schemas.expense import (
    ExpenseBillResponse,
    ExpenseCategoryRequest,
    ExpenseCategoryResponse,
    ExpenseRequest,
    ExpenseResponse,
    ExpenseSummaryResponse,
    LedgerEntryResponse,
    LedgerPageResponse,
    PaymentModeCode,
    UpdateExpenseCategoryRequest,
    VoidExpenseRequest,
)
from lpg.api.v1.uploads import read_upload
from lpg.application.accounting.expense import (
    ExpenseSummaryQuery,
    ExpenseSummaryUseCase,
    ExpenseView,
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
from lpg.application.accounting.ports import (
    ExpenseCategoryRepository,
    ExpenseFilter,
    ExpenseReader,
    ExpenseRepository,
)
from lpg.application.common.ports import FileStorage, UnitOfWork
from lpg.application.delivery.ports import RouteRepository, VehicleRepository
from lpg.application.identity.ports import AuthenticatedPrincipal
from lpg.application.license.ports import TenantModuleSettingRepository
from lpg.domain.accounting.expense import bill_ref_prefix

router = APIRouter(prefix="/expenses", tags=["Expenses"])
category_router = APIRouter(prefix="/expense-categories", tags=["Expenses"])

_READ = "expenses:read"
_MANAGE = "expenses:manage"
_ADMIN = "tenant:configure"

Repository = Annotated[ExpenseRepository, Depends(get_expense_repository)]
Categories = Annotated[ExpenseCategoryRepository, Depends(get_expense_category_repository)]
Reader = Annotated[ExpenseReader, Depends(get_expense_reader)]
Vehicles = Annotated[VehicleRepository, Depends(get_vehicle_repository)]
Routes = Annotated[RouteRepository, Depends(get_route_repository)]
Work = Annotated[UnitOfWork, Depends(get_unit_of_work)]
Modules = Annotated[TenantModuleSettingRepository, Depends(get_module_setting_repository)]
Storage = Annotated[FileStorage, Depends(get_file_storage)]


def _actor(principal: AuthenticatedPrincipal) -> uuid.UUID:
    if principal.user_id is None:
        raise HTTPException(status_code=401, detail="User ID is required.")
    return principal.user_id


async def _respond(view: ExpenseView, storage: FileStorage) -> ExpenseResponse:
    ref = view.expense.details.bill_ref
    return ExpenseResponse.from_view(
        view, bill_url=await storage.url(ref, expires_seconds=600) if ref else None
    )


async def _shows_vendor_payments(modules: TenantModuleSettingRepository) -> bool:
    """Vendor payments are part of spending only while Purchases is on."""
    return "purchases" in await modules.enabled_keys()


@router.get(
    "",
    response_model=LedgerPageResponse,
    summary="List expenses, with payments to vendors",
    dependencies=[Depends(require_permission(_READ))],
)
async def list_expenses(
    reader: Reader,
    modules: Modules,
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    search: Annotated[str | None, Query(max_length=100)] = None,
    category_id: uuid.UUID | None = None,
    vehicle_id: uuid.UUID | None = None,
    mode: PaymentModeCode | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    include_voided: bool = True,
) -> LedgerPageResponse:
    """Newest first. `search` matches who it was paid to, the reference, the
    notes and the category. A category or vehicle filter leaves vendor payments out."""
    entries, total = await ListExpensesUseCase(reader).execute(
        ListExpensesQuery(
            expense_filter=ExpenseFilter(
                date_from=date_from,
                date_to=date_to,
                category_id=category_id,
                vehicle_id=vehicle_id,
                mode=mode,
                search=search,
                include_voided=include_voided,
            ),
            include_vendor_payments=await _shows_vendor_payments(modules),
            skip=skip,
            limit=limit,
        )
    )
    return LedgerPageResponse(
        items=[LedgerEntryResponse.from_entry(entry) for entry in entries],
        total=total,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/summary",
    response_model=ExpenseSummaryResponse,
    summary="What was spent in a period, by category and by vehicle",
    dependencies=[Depends(require_permission(_READ))],
)
async def expense_summary(
    reader: Reader, modules: Modules, date_from: date, date_to: date
) -> ExpenseSummaryResponse:
    """Voided expenses and voided payments count nowhere. The period is at most
    366 days."""
    summary = await ExpenseSummaryUseCase(reader).execute(
        ExpenseSummaryQuery(
            date_from=date_from,
            date_to=date_to,
            include_vendor_payments=await _shows_vendor_payments(modules),
        )
    )
    return ExpenseSummaryResponse.from_summary(summary)


@router.post(
    "/bills",
    response_model=ExpenseBillResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload the photo of a bill",
)
async def upload_bill(
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission(_MANAGE))],
    storage: Storage,
    file: Annotated[UploadFile, File()],
) -> ExpenseBillResponse:
    """Store a JPEG, PNG, WebP or HEIC photo, or a PDF, up to 10 MB. Send the
    returned `bill_ref` with the expense. `422` for any other file."""
    data, filename, content_type = await read_upload(file)
    key = f"{bill_ref_prefix(principal.tenant_id)}{uuid.uuid4()}_{filename}"
    await storage.upload(key, data, content_type=content_type)
    return ExpenseBillResponse(bill_ref=key)


@router.get(
    "/{expense_id}",
    response_model=ExpenseResponse,
    summary="Get an expense",
    dependencies=[Depends(require_permission(_READ))],
)
async def get_expense(
    expense_id: uuid.UUID,
    repository: Repository,
    categories: Categories,
    vehicles: Vehicles,
    routes: Routes,
    storage: Storage,
) -> ExpenseResponse:
    view = await GetExpenseUseCase(repository, categories, vehicles, routes).execute(
        GetExpenseQuery(expense_id=expense_id)
    )
    return await _respond(view, storage)


@router.post(
    "",
    response_model=ExpenseResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record an expense",
)
async def record_expense(
    body: ExpenseRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission(_MANAGE))],
    repository: Repository,
    categories: Categories,
    vehicles: Vehicles,
    routes: Routes,
    unit_of_work: Work,
    storage: Storage,
) -> ExpenseResponse:
    """`422` when the category is switched off, the date is more than 90 days back
    and the caller is not an agency admin, or the vehicle or trip is not the
    agency's; `409` when a field breaks a rule. `detail` says what to fix."""
    view = await RecordExpenseUseCase(
        repository, categories, vehicles, routes, unit_of_work
    ).execute(
        RecordExpenseCommand(
            tenant_id=principal.tenant_id,
            recorded_by=_actor(principal),
            data=body.to_input(),
            may_backdate=_ADMIN in principal.permission_codes,
        )
    )
    return await _respond(view, storage)


@router.put(
    "/{expense_id}",
    response_model=ExpenseResponse,
    summary="Change an expense",
)
async def update_expense(
    expense_id: uuid.UUID,
    body: ExpenseRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission(_MANAGE))],
    repository: Repository,
    categories: Categories,
    vehicles: Vehicles,
    routes: Routes,
    unit_of_work: Work,
    storage: Storage,
) -> ExpenseResponse:
    """A voided expense cannot be changed. The 90-day limit applies only when the
    date is being changed."""
    view = await UpdateExpenseUseCase(
        repository, categories, vehicles, routes, unit_of_work
    ).execute(
        UpdateExpenseCommand(
            expense_id=expense_id,
            data=body.to_input(),
            may_backdate=_ADMIN in principal.permission_codes,
        )
    )
    if view.replaced_bill_ref is not None:
        await storage.delete(view.replaced_bill_ref)
    return await _respond(view, storage)


@router.post(
    "/{expense_id}/void",
    response_model=ExpenseResponse,
    summary="Void an expense",
)
async def void_expense(
    expense_id: uuid.UUID,
    body: VoidExpenseRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission(_ADMIN))],
    repository: Repository,
    categories: Categories,
    vehicles: Vehicles,
    routes: Routes,
    unit_of_work: Work,
    storage: Storage,
) -> ExpenseResponse:
    """The expense stays on the list, struck through, and counts in no total."""
    view = await VoidExpenseUseCase(repository, categories, vehicles, routes, unit_of_work).execute(
        VoidExpenseCommand(expense_id=expense_id, voided_by=_actor(principal), reason=body.reason)
    )
    return await _respond(view, storage)


# ---------------------------------------------------------------------------
# Categories
# ---------------------------------------------------------------------------


@category_router.get(
    "",
    response_model=list[ExpenseCategoryResponse],
    summary="List expense categories",
    dependencies=[Depends(require_permission(_READ))],
)
async def list_categories(
    categories: Categories, active_only: bool = False
) -> list[ExpenseCategoryResponse]:
    """Alphabetical. `active_only` leaves out the ones that are switched off."""
    result = await ListExpenseCategoriesUseCase(categories).execute(
        ListExpenseCategoriesQuery(active_only=active_only)
    )
    return [ExpenseCategoryResponse.from_category(category) for category in result]


@category_router.post(
    "",
    response_model=ExpenseCategoryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add an expense category",
)
async def create_category(
    body: ExpenseCategoryRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission(_ADMIN))],
    categories: Categories,
    unit_of_work: Work,
) -> ExpenseCategoryResponse:
    """`409` when the agency already has a category with that name."""
    category = await CreateExpenseCategoryUseCase(categories, unit_of_work).execute(
        CreateExpenseCategoryCommand(tenant_id=principal.tenant_id, name=body.name)
    )
    return ExpenseCategoryResponse.from_category(category)


@category_router.put(
    "/{category_id}",
    response_model=ExpenseCategoryResponse,
    summary="Rename an expense category, or switch it on or off",
    dependencies=[Depends(require_permission(_ADMIN))],
)
async def update_category(
    category_id: uuid.UUID,
    body: UpdateExpenseCategoryRequest,
    categories: Categories,
    unit_of_work: Work,
) -> ExpenseCategoryResponse:
    """A category is never deleted. Switched off, it is not offered for new
    expenses but stays on the old ones."""
    category = await UpdateExpenseCategoryUseCase(categories, unit_of_work).execute(
        UpdateExpenseCategoryCommand(
            category_id=category_id, name=body.name, is_active=body.is_active
        )
    )
    return ExpenseCategoryResponse.from_category(category)
