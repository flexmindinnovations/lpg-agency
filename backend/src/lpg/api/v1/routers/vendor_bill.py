"""Vendor bills: what cylinder suppliers billed the agency (feature 85).

- `GET /vendor-bills`, `GET /vendor-bills/{id}` - `inventory:read`.
- `POST`, `PUT /{id}`, `PATCH /{id}/terms`, `POST /{id}/cancel`, linking a
  receipt to a bill line, and the input-GST summary - `purchases:manage`
  (agency admin, manager, accountant).
- `POST /{id}/payments` - `purchases:pay` (agency admin, accountant).
- `POST /{id}/payments/{payment_id}/void` - `tenant:configure` (an admin): a
  payment is never deleted, a wrong one is voided with a reason.

Receiving stock against a bill line is the existing goods receipt endpoint with
`vendor_bill_line_id`. Domain and application errors are never caught here; they
propagate to the global handlers in `lpg.api.middleware.problem_details`.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from lpg.api.v1.dependencies.admin import get_cylinder_type_repository, get_tenant_repository
from lpg.api.v1.dependencies.identity import get_current_principal, require_permission
from lpg.api.v1.dependencies.inventory import get_goods_receipt_note_repository
from lpg.api.v1.dependencies.unit_of_work import get_unit_of_work
from lpg.api.v1.dependencies.vendor import get_vendor_repository
from lpg.api.v1.dependencies.vendor_bill import get_vendor_bill_repository
from lpg.api.v1.schemas.inventory import GoodsReceiptResponse
from lpg.api.v1.schemas.vendor_bill import (
    BillPaymentRequest,
    CancelVendorBillRequest,
    InputGstMonthResponse,
    InputGstSummaryResponse,
    LinkReceiptRequest,
    PaymentStatusCode,
    ReceiptStatusCode,
    VendorBillListItem,
    VendorBillPageResponse,
    VendorBillRequest,
    VendorBillResponse,
    VendorBillTermsRequest,
    VoidBillPaymentRequest,
    payment_status,
    receipt_status,
)
from lpg.application.common.ports import UnitOfWork
from lpg.application.identity.ports import AuthenticatedPrincipal
from lpg.application.inventory.ports import (
    GoodsReceiptNoteRepository,
    VendorBillRepository,
    VendorRepository,
)
from lpg.application.inventory.vendor_bill import (
    CancelVendorBillCommand,
    CancelVendorBillUseCase,
    GetVendorBillQuery,
    GetVendorBillUseCase,
    InputGstSummaryQuery,
    InputGstSummaryUseCase,
    LinkReceiptToBillLineCommand,
    LinkReceiptToBillLineUseCase,
    ListUnlinkedReceiptsQuery,
    ListUnlinkedReceiptsUseCase,
    ListVendorBillsQuery,
    ListVendorBillsUseCase,
    RecordBillPaymentCommand,
    RecordBillPaymentUseCase,
    RecordVendorBillCommand,
    RecordVendorBillUseCase,
    UpdateVendorBillCommand,
    UpdateVendorBillTermsCommand,
    UpdateVendorBillTermsUseCase,
    UpdateVendorBillUseCase,
    VoidBillPaymentCommand,
    VoidBillPaymentUseCase,
)
from lpg.application.tenant.ports import CylinderTypeRepository, TenantRepository

router = APIRouter(prefix="/vendor-bills", tags=["Vendor bills"])
receipt_router = APIRouter(tags=["Vendor bills"])

_READ = "inventory:read"
_MANAGE = "purchases:manage"
_PAY = "purchases:pay"
_ADMIN = "tenant:configure"

Repository = Annotated[VendorBillRepository, Depends(get_vendor_bill_repository)]
Vendors = Annotated[VendorRepository, Depends(get_vendor_repository)]
Work = Annotated[UnitOfWork, Depends(get_unit_of_work)]
Principal = Annotated[AuthenticatedPrincipal, Depends(get_current_principal)]


def _actor(principal: AuthenticatedPrincipal) -> uuid.UUID:
    if principal.user_id is None:
        raise HTTPException(status_code=401, detail="User ID is required.")
    return principal.user_id


@router.get(
    "",
    response_model=VendorBillPageResponse,
    summary="List vendor bills",
    dependencies=[Depends(require_permission(_READ))],
)
async def list_bills(
    repository: Repository,
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    search: Annotated[str | None, Query(max_length=100)] = None,
    vendor_id: uuid.UUID | None = None,
    payment_status_filter: Annotated[
        PaymentStatusCode | None, Query(alias="payment_status")
    ] = None,
    receipt_status_filter: Annotated[
        ReceiptStatusCode | None, Query(alias="receipt_status")
    ] = None,
    date_from: date | None = None,
    date_to: date | None = None,
    include_cancelled: bool = False,
) -> VendorBillPageResponse:
    """Newest bill first. `search` matches the bill number and the vendor's name."""
    items, total = await ListVendorBillsUseCase(repository).execute(
        ListVendorBillsQuery(
            skip=skip,
            limit=limit,
            search=search,
            vendor_id=vendor_id,
            payment_status=payment_status_filter,
            receipt_status=receipt_status_filter,
            date_from=date_from,
            date_to=date_to,
            include_cancelled=include_cancelled,
        )
    )
    return VendorBillPageResponse(
        items=[
            VendorBillListItem(
                id=entry.id,
                vendor_id=entry.vendor_id,
                vendor_name=entry.vendor_name,
                bill_number=entry.bill_number,
                bill_date=entry.bill_date,
                due_date=entry.due_date,
                total=entry.total,
                paid_total=entry.paid_total,
                balance_due=entry.balance_due,
                payment_status=payment_status(entry.total, entry.paid_total),
                receipt_status=receipt_status(entry.billed_quantity, entry.received_quantity),
                billed_quantity=entry.billed_quantity,
                received_quantity=entry.received_quantity,
                is_cancelled=entry.is_cancelled,
            )
            for entry in items
        ],
        total=total,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/input-gst",
    response_model=InputGstSummaryResponse,
    summary="Input GST paid to vendors, by month",
    dependencies=[Depends(require_permission(_MANAGE))],
)
async def input_gst(
    repository: Repository,
    date_from: date,
    date_to: date,
) -> InputGstSummaryResponse:
    """Taxable value and CGST, SGST and IGST on bills dated in the range,
    cancelled bills left out."""
    months = await InputGstSummaryUseCase(repository).execute(
        InputGstSummaryQuery(date_from=date_from, date_to=date_to)
    )
    items = [
        InputGstMonthResponse(
            month=m.month,
            taxable_value=m.taxable_value,
            cgst=m.cgst,
            sgst=m.sgst,
            igst=m.igst,
            tax_total=m.cgst + m.sgst + m.igst,
        )
        for m in months
    ]
    return InputGstSummaryResponse(
        items=items,
        taxable_value=sum((i.taxable_value for i in items), Decimal("0.00")),
        tax_total=sum((i.tax_total for i in items), Decimal("0.00")),
    )


@router.get(
    "/unlinked-receipts",
    response_model=list[GoodsReceiptResponse],
    summary="Receipts from a vendor that have no bill yet",
    dependencies=[Depends(require_permission(_MANAGE))],
)
async def unlinked_receipts(
    vendor_id: uuid.UUID,
    cylinder_type_id: uuid.UUID,
    grn_repository: Annotated[
        GoodsReceiptNoteRepository, Depends(get_goods_receipt_note_repository)
    ],
) -> list[GoodsReceiptResponse]:
    from lpg.api.v1.routers.inventory import _grn_to_response

    entries = await ListUnlinkedReceiptsUseCase(grn_repository).execute(
        ListUnlinkedReceiptsQuery(vendor_id=vendor_id, cylinder_type_id=cylinder_type_id)
    )
    return [_grn_to_response(entry) for entry in entries]


@router.get(
    "/{bill_id}",
    response_model=VendorBillResponse,
    summary="Get a vendor bill",
    dependencies=[Depends(require_permission(_READ))],
)
async def get_bill(
    bill_id: uuid.UUID, repository: Repository, vendors: Vendors
) -> VendorBillResponse:
    return VendorBillResponse.from_detail(
        await GetVendorBillUseCase(repository, vendors).execute(GetVendorBillQuery(bill_id=bill_id))
    )


@router.post(
    "",
    response_model=VendorBillResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record a vendor bill",
)
async def record_bill(
    body: VendorBillRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission(_MANAGE))],
    repository: Repository,
    vendors: Vendors,
    cylinder_types: Annotated[CylinderTypeRepository, Depends(get_cylinder_type_repository)],
    tenants: Annotated[TenantRepository, Depends(get_tenant_repository)],
    unit_of_work: Work,
) -> VendorBillResponse:
    """`409` when the vendor already has a bill with that number, or a field
    breaks a rule; `422` when a vendor, cylinder type, GST rate or state is
    missing. `detail` says what to fix."""
    detail = await RecordVendorBillUseCase(
        repository, vendors, cylinder_types, tenants, unit_of_work
    ).execute(RecordVendorBillCommand(tenant_id=principal.tenant_id, data=body.to_input()))
    return VendorBillResponse.from_detail(detail)


@router.put(
    "/{bill_id}",
    response_model=VendorBillResponse,
    summary="Rewrite a bill that has no receipts and no live payments",
)
async def update_bill(
    bill_id: uuid.UUID,
    body: VendorBillRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission(_MANAGE))],
    repository: Repository,
    vendors: Vendors,
    cylinder_types: Annotated[CylinderTypeRepository, Depends(get_cylinder_type_repository)],
    tenants: Annotated[TenantRepository, Depends(get_tenant_repository)],
    unit_of_work: Work,
) -> VendorBillResponse:
    detail = await UpdateVendorBillUseCase(
        repository, vendors, cylinder_types, tenants, unit_of_work
    ).execute(
        UpdateVendorBillCommand(
            tenant_id=principal.tenant_id, bill_id=bill_id, data=body.to_input()
        )
    )
    return VendorBillResponse.from_detail(detail)


@router.patch(
    "/{bill_id}/terms",
    response_model=VendorBillResponse,
    summary="Change a bill's due date, terms and notes",
    dependencies=[Depends(require_permission(_MANAGE))],
)
async def update_terms(
    bill_id: uuid.UUID,
    body: VendorBillTermsRequest,
    repository: Repository,
    vendors: Vendors,
    unit_of_work: Work,
) -> VendorBillResponse:
    """Allowed after receipts and payments: these change no figure."""
    detail = await UpdateVendorBillTermsUseCase(repository, vendors, unit_of_work).execute(
        UpdateVendorBillTermsCommand(
            bill_id=bill_id, due_date=body.due_date, terms=body.terms, notes=body.notes
        )
    )
    return VendorBillResponse.from_detail(detail)


@router.post(
    "/{bill_id}/cancel",
    response_model=VendorBillResponse,
    summary="Cancel a bill that has no receipts and no live payments",
    dependencies=[Depends(require_permission(_MANAGE))],
)
async def cancel_bill(
    bill_id: uuid.UUID,
    body: CancelVendorBillRequest,
    repository: Repository,
    vendors: Vendors,
    unit_of_work: Work,
) -> VendorBillResponse:
    detail = await CancelVendorBillUseCase(repository, vendors, unit_of_work).execute(
        CancelVendorBillCommand(bill_id=bill_id, reason=body.reason)
    )
    return VendorBillResponse.from_detail(detail)


@router.post(
    "/{bill_id}/payments",
    response_model=VendorBillResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record a payment to the vendor",
)
async def record_payment(
    bill_id: uuid.UUID,
    body: BillPaymentRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission(_PAY))],
    repository: Repository,
    vendors: Vendors,
    unit_of_work: Work,
) -> VendorBillResponse:
    """`409` when the amount is more than the balance due or a date is out of range."""
    detail = await RecordBillPaymentUseCase(repository, vendors, unit_of_work).execute(
        RecordBillPaymentCommand(
            bill_id=bill_id,
            amount=body.amount,
            paid_on=body.paid_on,
            mode=body.mode_value(),
            recorded_by=_actor(principal),
            reference=body.reference,
            notes=body.notes,
        )
    )
    return VendorBillResponse.from_detail(detail)


@router.post(
    "/{bill_id}/payments/{payment_id}/void",
    response_model=VendorBillResponse,
    summary="Void a wrong payment",
)
async def void_payment(
    bill_id: uuid.UUID,
    payment_id: uuid.UUID,
    body: VoidBillPaymentRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission(_ADMIN))],
    repository: Repository,
    vendors: Vendors,
    unit_of_work: Work,
) -> VendorBillResponse:
    """An admin only. The payment stays on the bill, marked void with the reason."""
    detail = await VoidBillPaymentUseCase(repository, vendors, unit_of_work).execute(
        VoidBillPaymentCommand(
            bill_id=bill_id,
            payment_id=payment_id,
            voided_by=_actor(principal),
            reason=body.reason,
        )
    )
    return VendorBillResponse.from_detail(detail)


@receipt_router.post(
    "/goods-receipt-notes/{receipt_id}/link-bill-line",
    response_model=GoodsReceiptResponse,
    summary="Link a receipt that arrived before its bill to a bill line",
    dependencies=[Depends(require_permission(_MANAGE))],
)
async def link_receipt(
    receipt_id: uuid.UUID,
    body: LinkReceiptRequest,
    repository: Repository,
    grn_repository: Annotated[
        GoodsReceiptNoteRepository, Depends(get_goods_receipt_note_repository)
    ],
    unit_of_work: Work,
) -> GoodsReceiptResponse:
    """The line must be for the same vendor and cylinder type, and the receipt's
    quantity must fit in what is billed and not yet received."""
    from lpg.api.v1.routers.inventory import _grn_to_response

    entry = await LinkReceiptToBillLineUseCase(grn_repository, repository, unit_of_work).execute(
        LinkReceiptToBillLineCommand(
            receipt_id=receipt_id, vendor_bill_line_id=body.vendor_bill_line_id
        )
    )
    return _grn_to_response(entry)
