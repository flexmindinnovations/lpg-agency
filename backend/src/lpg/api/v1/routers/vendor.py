"""Vendors: the cylinder suppliers goods are received from (feature 84).

- `GET /vendors`, `GET /vendors/{id}` - `inventory:read`. Receiving staff need
  the list to pick a vendor on a goods receipt.
- `POST /vendors`, `PUT /vendors/{id}`, `POST /vendors/{id}/active` -
  `tenant:configure` (an admin), like warehouses. A vendor is deactivated,
  never deleted: old receipts keep pointing at it.

A bank account number is returned in full only to someone who may edit
vendors; everyone else sees its last four digits. Changes are audited by the
generic audit hook, which redacts the number.

Domain and application errors are never caught here; they propagate to the
global handlers in `lpg.api.middleware.problem_details`.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from lpg.api.v1.dependencies.identity import get_current_principal, require_permission
from lpg.api.v1.dependencies.unit_of_work import get_unit_of_work
from lpg.api.v1.dependencies.vendor import get_vendor_repository
from lpg.api.v1.schemas.vendor import (
    OmcCode,
    SetVendorActiveRequest,
    VendorPageResponse,
    VendorRequest,
    VendorResponse,
)
from lpg.application.common.ports import UnitOfWork
from lpg.application.identity.ports import AuthenticatedPrincipal
from lpg.application.inventory.ports import VendorRepository
from lpg.application.inventory.vendor import (
    CreateVendorCommand,
    CreateVendorUseCase,
    GetVendorQuery,
    GetVendorUseCase,
    ListVendorsQuery,
    ListVendorsUseCase,
    SetVendorActiveCommand,
    SetVendorActiveUseCase,
    UpdateVendorCommand,
    UpdateVendorUseCase,
)

router = APIRouter(prefix="/vendors", tags=["Vendors"])

_MANAGE = "tenant:configure"


def _reveals_bank_account(principal: AuthenticatedPrincipal) -> bool:
    return _MANAGE in principal.permission_codes


@router.get(
    "",
    response_model=VendorPageResponse,
    summary="List vendors",
    dependencies=[Depends(require_permission("inventory:read"))],
)
async def list_vendors(
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    repository: Annotated[VendorRepository, Depends(get_vendor_repository)],
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    search: Annotated[str | None, Query(max_length=100)] = None,
    omc: OmcCode | None = None,
    is_active: bool | None = None,
) -> VendorPageResponse:
    """Vendors list A to Z. `search` matches name, plant code, city, GSTIN and
    contact person."""
    reveal = _reveals_bank_account(principal)
    items, total = await ListVendorsUseCase(repository).execute(
        ListVendorsQuery(skip=skip, limit=limit, search=search, omc=omc, is_active=is_active)
    )
    return VendorPageResponse(
        items=[VendorResponse.from_vendor(v, reveal_bank_account=reveal) for v in items],
        total=total,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/{vendor_id}",
    response_model=VendorResponse,
    summary="Get a vendor",
    dependencies=[Depends(require_permission("inventory:read"))],
)
async def get_vendor(
    vendor_id: uuid.UUID,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    repository: Annotated[VendorRepository, Depends(get_vendor_repository)],
) -> VendorResponse:
    vendor = await GetVendorUseCase(repository).execute(GetVendorQuery(vendor_id=vendor_id))
    return VendorResponse.from_vendor(vendor, reveal_bank_account=_reveals_bank_account(principal))


@router.post(
    "",
    response_model=VendorResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add a vendor",
)
async def create_vendor(
    body: VendorRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission(_MANAGE))],
    repository: Annotated[VendorRepository, Depends(get_vendor_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> VendorResponse:
    """`409` when the name or GSTIN is already used by another vendor, or when a
    field breaks a rule (a bad GSTIN, a state that does not match it); `422`
    when the body is malformed or the OMC is not one of the four. `detail`
    says what to fix."""
    vendor = await CreateVendorUseCase(repository, unit_of_work).execute(
        CreateVendorCommand(tenant_id=principal.tenant_id, details=body.to_details())
    )
    return VendorResponse.from_vendor(vendor, reveal_bank_account=True)


@router.put(
    "/{vendor_id}",
    response_model=VendorResponse,
    summary="Change a vendor's details",
    dependencies=[Depends(require_permission(_MANAGE))],
)
async def update_vendor(
    vendor_id: uuid.UUID,
    body: VendorRequest,
    repository: Annotated[VendorRepository, Depends(get_vendor_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> VendorResponse:
    vendor = await UpdateVendorUseCase(repository, unit_of_work).execute(
        UpdateVendorCommand(vendor_id=vendor_id, details=body.to_details())
    )
    return VendorResponse.from_vendor(vendor, reveal_bank_account=True)


@router.post(
    "/{vendor_id}/active",
    response_model=VendorResponse,
    summary="Deactivate or reactivate a vendor",
    dependencies=[Depends(require_permission(_MANAGE))],
)
async def set_vendor_active(
    vendor_id: uuid.UUID,
    body: SetVendorActiveRequest,
    repository: Annotated[VendorRepository, Depends(get_vendor_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> VendorResponse:
    """An inactive vendor is not offered on new goods receipts; receipts already
    booked against it keep it."""
    vendor = await SetVendorActiveUseCase(repository, unit_of_work).execute(
        SetVendorActiveCommand(vendor_id=vendor_id, is_active=body.is_active)
    )
    return VendorResponse.from_vendor(vendor, reveal_bank_account=True)
