"""Use cases for vendors, the cylinder suppliers goods are received from
(feature 84).

One transaction per command. The aggregate validates and normalises every
field; this layer adds what needs a query: a name and a GSTIN are each used
by one live vendor per tenant.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from lpg.application.common.cqrs import Command, Query
from lpg.application.common.errors import ConflictError, NotFoundError, ValidationError
from lpg.domain.inventory.vendor import Vendor, VendorDetails, normalise_details

if TYPE_CHECKING:
    import uuid

    from lpg.application.common.ports import UnitOfWork
    from lpg.application.inventory.ports import VendorRepository

MAX_PAGE_SIZE = 200


async def require_vendor(repository: VendorRepository, vendor_id: uuid.UUID) -> Vendor:
    vendor = await repository.get_by_id(vendor_id)
    if vendor is None:
        msg = f"No vendor visible with id {vendor_id}."
        raise NotFoundError(msg, vendor_id=str(vendor_id))
    return vendor


async def require_active_vendor(repository: VendorRepository, vendor_id: uuid.UUID) -> Vendor:
    """The vendor a new goods receipt is booked against: it must exist for the
    tenant (another tenant's vendor reads as missing) and still be active."""
    vendor = await repository.get_by_id(vendor_id)
    if vendor is None:
        msg = "Choose a vendor from your vendor list."
        raise ValidationError(msg, field="vendor_id")
    if not vendor.is_active:
        msg = (
            f"{vendor.name} is inactive. Choose an active vendor, or ask an admin to reactivate it."
        )
        raise ValidationError(msg, field="vendor_id")
    return vendor


async def _require_unique(
    repository: VendorRepository, details: VendorDetails, *, ignoring: uuid.UUID | None = None
) -> None:
    same_name = await repository.get_by_name(details.name)
    if same_name is not None and same_name.id != ignoring:
        msg = f"A vendor named {same_name.name} already exists."
        raise ConflictError(msg, field="name")
    if details.gstin is not None:
        same_gstin = await repository.get_by_gstin(details.gstin)
        if same_gstin is not None and same_gstin.id != ignoring:
            msg = f"{same_gstin.name} already uses GSTIN {details.gstin}."
            raise ConflictError(msg, field="gstin")


@dataclass(frozen=True, slots=True)
class CreateVendorCommand(Command):
    tenant_id: uuid.UUID
    details: VendorDetails


class CreateVendorUseCase:
    def __init__(self, repository: VendorRepository, unit_of_work: UnitOfWork) -> None:
        self._repository = repository
        self._unit_of_work = unit_of_work

    async def execute(self, command: CreateVendorCommand) -> Vendor:
        vendor = Vendor(
            vendor_id=self._repository.next_id(),
            tenant_id=command.tenant_id,
            details=command.details,
        )
        await _require_unique(self._repository, vendor.details)
        await self._repository.save(vendor)
        await self._unit_of_work.commit()
        return vendor


@dataclass(frozen=True, slots=True)
class UpdateVendorCommand(Command):
    vendor_id: uuid.UUID
    details: VendorDetails


class UpdateVendorUseCase:
    def __init__(self, repository: VendorRepository, unit_of_work: UnitOfWork) -> None:
        self._repository = repository
        self._unit_of_work = unit_of_work

    async def execute(self, command: UpdateVendorCommand) -> Vendor:
        vendor = await require_vendor(self._repository, command.vendor_id)
        await _require_unique(
            self._repository, normalise_details(command.details), ignoring=vendor.id
        )
        vendor.update_details(command.details)
        await self._repository.save(vendor)
        await self._unit_of_work.commit()
        return vendor


@dataclass(frozen=True, slots=True)
class SetVendorActiveCommand(Command):
    vendor_id: uuid.UUID
    is_active: bool


class SetVendorActiveUseCase:
    """Deactivate a vendor (it stops being offered on new receipts but stays on
    old ones) or bring it back."""

    def __init__(self, repository: VendorRepository, unit_of_work: UnitOfWork) -> None:
        self._repository = repository
        self._unit_of_work = unit_of_work

    async def execute(self, command: SetVendorActiveCommand) -> Vendor:
        vendor = await require_vendor(self._repository, command.vendor_id)
        if command.is_active:
            vendor.activate()
        else:
            vendor.deactivate()
        await self._repository.save(vendor)
        await self._unit_of_work.commit()
        return vendor


@dataclass(frozen=True, slots=True)
class GetVendorQuery(Query):
    vendor_id: uuid.UUID


class GetVendorUseCase:
    def __init__(self, repository: VendorRepository) -> None:
        self._repository = repository

    async def execute(self, query: GetVendorQuery) -> Vendor:
        return await require_vendor(self._repository, query.vendor_id)


@dataclass(frozen=True, slots=True)
class ListVendorsQuery(Query):
    skip: int = 0
    limit: int = 50
    search: str | None = None
    omc: str | None = None
    is_active: bool | None = None


class ListVendorsUseCase:
    def __init__(self, repository: VendorRepository) -> None:
        self._repository = repository

    async def execute(self, query: ListVendorsQuery) -> tuple[list[Vendor], int]:
        limit = max(1, min(query.limit, MAX_PAGE_SIZE))
        skip = max(0, query.skip)
        total = await self._repository.count_vendors(
            search=query.search, omc=query.omc, is_active=query.is_active
        )
        if total == 0:
            return [], 0
        items = await self._repository.list_vendors(
            skip=skip,
            limit=limit,
            search=query.search,
            omc=query.omc,
            is_active=query.is_active,
        )
        return items, total
