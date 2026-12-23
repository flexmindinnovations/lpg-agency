"""Use cases for vendor bills, the tax bills cylinder suppliers send the agency
(feature 85).

One transaction per command. The `VendorBill` aggregate owns every money rule;
this layer adds what needs a query: the vendor and cylinder types exist, a bill
number is used once per vendor, the tax split follows the vendor's and the
agency's state, and what has been received decides whether a bill can still be
edited, cancelled or linked to a receipt.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from lpg.application.common.cqrs import Command, Query
from lpg.application.common.errors import ConflictError, NotFoundError, ValidationError
from lpg.application.inventory.vendor import require_active_vendor, require_vendor
from lpg.domain.inventory.vendor_bill import (
    BillHeader,
    BillLine,
    PaymentMode,
    VendorBill,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from lpg.application.common.ports import UnitOfWork
    from lpg.application.inventory.ports import (
        GoodsReceiptNoteEntry,
        GoodsReceiptNoteRepository,
        InputGstMonth,
        VendorBillListEntry,
        VendorBillRepository,
        VendorRepository,
    )
    from lpg.application.tenant.ports import CylinderTypeRepository, TenantRepository
    from lpg.domain.inventory.vendor import Vendor

MAX_PAGE_SIZE = 200
_IST = ZoneInfo("Asia/Kolkata")
_ZERO = Decimal("0.00")


def _today() -> date:
    return datetime.now(UTC).astimezone(_IST).date()


async def require_bill(repository: VendorBillRepository, bill_id: uuid.UUID) -> VendorBill:
    bill = await repository.get_by_id(bill_id)
    if bill is None:
        msg = f"No vendor bill visible with id {bill_id}."
        raise NotFoundError(msg, bill_id=str(bill_id))
    return bill


def has_receipts(received: dict[uuid.UUID, int]) -> bool:
    return any(quantity > 0 for quantity in received.values())


@dataclass(frozen=True, slots=True)
class VendorBillDetail:
    bill: VendorBill
    vendor_name: str
    received_by_line: dict[uuid.UUID, int]


async def load_detail(
    bill_repository: VendorBillRepository, vendor_repository: VendorRepository, bill: VendorBill
) -> VendorBillDetail:
    """The bill with its vendor's name and what has been received. Every command
    builds this *before* it commits: once the transaction ends, the tenant scope
    that row-level security needs is gone and the bill would no longer be visible."""
    vendor = await require_vendor(vendor_repository, bill.header.vendor_id)
    received = await bill_repository.received_by_line(bill.id)
    return VendorBillDetail(bill=bill, vendor_name=vendor.name, received_by_line=received)


# ---------------------------------------------------------------------------
# Shared pieces
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BillLineInput:
    """A line as the person typed it. What they leave out is filled in from the
    cylinder type: its name, HSN code and GST rate."""

    cylinder_type_id: uuid.UUID
    quantity: int
    rate: Decimal
    gst_rate_percent: Decimal | None = None
    description: str | None = None
    hsn_code: str | None = None


@dataclass(frozen=True, slots=True)
class BillInput:
    vendor_id: uuid.UUID
    bill_number: str
    bill_date: date
    lines: Sequence[BillLineInput]
    due_date: date | None = None
    terms: str | None = None
    notes: str | None = None
    round_off: Decimal = _ZERO


class _BillBuilder:
    """Turns what was typed into a header, lines and the tax split."""

    def __init__(
        self,
        bill_repository: VendorBillRepository,
        vendor_repository: VendorRepository,
        cylinder_type_repository: CylinderTypeRepository,
        tenant_repository: TenantRepository,
    ) -> None:
        self._bills = bill_repository
        self._vendors = vendor_repository
        self._cylinder_types = cylinder_type_repository
        self._tenants = tenant_repository

    async def build(
        self,
        tenant_id: uuid.UUID,
        data: BillInput,
        *,
        ignoring: uuid.UUID | None = None,
        require_active: bool = True,
    ) -> tuple[BillHeader, list[BillLine], bool]:
        vendor = await (require_active_vendor if require_active else require_vendor)(
            self._vendors, data.vendor_id
        )
        if await self._bills.number_in_use(vendor.id, data.bill_number, excluding=ignoring):
            msg = f"{vendor.name} already has a bill numbered {data.bill_number.strip()}."
            raise ConflictError(msg, field="bill_number")
        inter_state = await self._inter_state(tenant_id, vendor)
        lines = [await self._line(item) for item in data.lines]
        header = BillHeader(
            vendor_id=vendor.id,
            bill_number=data.bill_number,
            bill_date=data.bill_date,
            due_date=data.due_date,
            terms=data.terms,
            notes=data.notes,
        )
        return header, lines, inter_state

    async def _inter_state(self, tenant_id: uuid.UUID, vendor: Vendor) -> bool:
        tenant = await self._tenants.get(tenant_id)
        if tenant is None:  # pragma: no cover - the request's own tenant always exists
            msg = "Your agency could not be found."
            raise NotFoundError(msg)
        profile = tenant.business_profile
        if profile is None:
            msg = (
                "Set your agency's state in Settings first (business profile), "
                "so the bill's tax can be split into CGST and SGST or IGST."
            )
            raise ValidationError(msg, field="vendor_id")
        if vendor.details.state_code is None:
            msg = (
                f"{vendor.name} has no state. Add its GSTIN or state on the Vendors page, "
                "so the bill's tax can be split into CGST and SGST or IGST."
            )
            raise ValidationError(msg, field="vendor_id")
        return vendor.details.state_code != profile.state_code

    async def _line(self, item: BillLineInput) -> BillLine:
        cylinder_type = await self._cylinder_types.get(item.cylinder_type_id)
        if cylinder_type is None:
            msg = "Choose a cylinder type your agency has. Add it first on Cylinders & Prices."
            raise ValidationError(msg, field="cylinder_type_id")
        gst_rate = (
            item.gst_rate_percent
            if item.gst_rate_percent is not None
            else cylinder_type.gst_rate_percent
        )
        if gst_rate is None:
            msg = f"Enter the GST rate for {cylinder_type.name}, or set it on Cylinders & Prices."
            raise ValidationError(msg, field="gst_rate_percent")
        return BillLine(
            id=uuid.uuid4(),
            cylinder_type_id=cylinder_type.id,
            description=item.description or cylinder_type.name,
            quantity=item.quantity,
            rate=item.rate,
            gst_rate_percent=gst_rate,
            hsn_code=item.hsn_code or cylinder_type.hsn_code,
        )


# ---------------------------------------------------------------------------
# Record, change and cancel a bill
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RecordVendorBillCommand(Command):
    tenant_id: uuid.UUID
    data: BillInput


class RecordVendorBillUseCase:
    def __init__(
        self,
        bill_repository: VendorBillRepository,
        vendor_repository: VendorRepository,
        cylinder_type_repository: CylinderTypeRepository,
        tenant_repository: TenantRepository,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._repository = bill_repository
        self._vendors = vendor_repository
        self._builder = _BillBuilder(
            bill_repository, vendor_repository, cylinder_type_repository, tenant_repository
        )
        self._unit_of_work = unit_of_work

    async def execute(self, command: RecordVendorBillCommand) -> VendorBillDetail:
        header, lines, inter_state = await self._builder.build(command.tenant_id, command.data)
        bill = VendorBill(
            bill_id=self._repository.next_id(),
            tenant_id=command.tenant_id,
            header=header,
            lines=lines,
            inter_state=inter_state,
            round_off=command.data.round_off,
            today=_today(),
        )
        await self._repository.save(bill)
        detail = await load_detail(self._repository, self._vendors, bill)
        await self._unit_of_work.commit()
        return detail


@dataclass(frozen=True, slots=True)
class UpdateVendorBillCommand(Command):
    tenant_id: uuid.UUID
    bill_id: uuid.UUID
    data: BillInput


class UpdateVendorBillUseCase:
    """Rewrite a bill that has no receipts and no live payments."""

    def __init__(
        self,
        bill_repository: VendorBillRepository,
        vendor_repository: VendorRepository,
        cylinder_type_repository: CylinderTypeRepository,
        tenant_repository: TenantRepository,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._repository = bill_repository
        self._vendors = vendor_repository
        self._builder = _BillBuilder(
            bill_repository, vendor_repository, cylinder_type_repository, tenant_repository
        )
        self._unit_of_work = unit_of_work

    async def execute(self, command: UpdateVendorBillCommand) -> VendorBillDetail:
        bill = await require_bill(self._repository, command.bill_id)
        received = await self._repository.received_by_line(bill.id)
        header, lines, inter_state = await self._builder.build(
            command.tenant_id,
            command.data,
            ignoring=bill.id,
            # A bill keeps its vendor even if the vendor was deactivated since.
            require_active=command.data.vendor_id != bill.header.vendor_id,
        )
        bill.replace_contents(
            header=header,
            lines=lines,
            inter_state=inter_state,
            round_off=command.data.round_off,
            has_receipts=has_receipts(received),
            today=_today(),
        )
        await self._repository.save(bill)
        detail = await load_detail(self._repository, self._vendors, bill)
        await self._unit_of_work.commit()
        return detail


@dataclass(frozen=True, slots=True)
class UpdateVendorBillTermsCommand(Command):
    bill_id: uuid.UUID
    due_date: date | None
    terms: str | None
    notes: str | None


class UpdateVendorBillTermsUseCase:
    """Due date, terms and notes stay editable after receipts and payments."""

    def __init__(
        self,
        repository: VendorBillRepository,
        vendor_repository: VendorRepository,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._repository = repository
        self._vendors = vendor_repository
        self._unit_of_work = unit_of_work

    async def execute(self, command: UpdateVendorBillTermsCommand) -> VendorBillDetail:
        bill = await require_bill(self._repository, command.bill_id)
        bill.update_terms(due_date=command.due_date, terms=command.terms, notes=command.notes)
        await self._repository.save(bill)
        detail = await load_detail(self._repository, self._vendors, bill)
        await self._unit_of_work.commit()
        return detail


@dataclass(frozen=True, slots=True)
class CancelVendorBillCommand(Command):
    bill_id: uuid.UUID
    reason: str | None = None


class CancelVendorBillUseCase:
    def __init__(
        self,
        repository: VendorBillRepository,
        vendor_repository: VendorRepository,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._repository = repository
        self._vendors = vendor_repository
        self._unit_of_work = unit_of_work

    async def execute(self, command: CancelVendorBillCommand) -> VendorBillDetail:
        bill = await require_bill(self._repository, command.bill_id)
        received = await self._repository.received_by_line(bill.id)
        bill.cancel(
            reason=command.reason, now=datetime.now(UTC), has_receipts=has_receipts(received)
        )
        await self._repository.save(bill)
        detail = await load_detail(self._repository, self._vendors, bill)
        await self._unit_of_work.commit()
        return detail


# ---------------------------------------------------------------------------
# Payments
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RecordBillPaymentCommand(Command):
    bill_id: uuid.UUID
    amount: Decimal
    paid_on: date
    mode: PaymentMode
    recorded_by: uuid.UUID
    reference: str | None = None
    notes: str | None = None


class RecordBillPaymentUseCase:
    def __init__(
        self,
        repository: VendorBillRepository,
        vendor_repository: VendorRepository,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._repository = repository
        self._vendors = vendor_repository
        self._unit_of_work = unit_of_work

    async def execute(self, command: RecordBillPaymentCommand) -> VendorBillDetail:
        bill = await require_bill(self._repository, command.bill_id)
        bill.record_payment(
            payment_id=uuid.uuid4(),
            amount=command.amount,
            paid_on=command.paid_on,
            mode=command.mode,
            recorded_by=command.recorded_by,
            today=_today(),
            reference=command.reference,
            notes=command.notes,
        )
        await self._repository.save(bill)
        detail = await load_detail(self._repository, self._vendors, bill)
        await self._unit_of_work.commit()
        return detail


@dataclass(frozen=True, slots=True)
class VoidBillPaymentCommand(Command):
    bill_id: uuid.UUID
    payment_id: uuid.UUID
    voided_by: uuid.UUID
    reason: str


class VoidBillPaymentUseCase:
    def __init__(
        self,
        repository: VendorBillRepository,
        vendor_repository: VendorRepository,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._repository = repository
        self._vendors = vendor_repository
        self._unit_of_work = unit_of_work

    async def execute(self, command: VoidBillPaymentCommand) -> VendorBillDetail:
        bill = await require_bill(self._repository, command.bill_id)
        bill.void_payment(
            payment_id=command.payment_id,
            voided_by=command.voided_by,
            reason=command.reason,
            now=datetime.now(UTC),
        )
        await self._repository.save(bill)
        detail = await load_detail(self._repository, self._vendors, bill)
        await self._unit_of_work.commit()
        return detail


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GetVendorBillQuery(Query):
    bill_id: uuid.UUID


class GetVendorBillUseCase:
    def __init__(self, repository: VendorBillRepository, vendor_repository: VendorRepository):
        self._repository = repository
        self._vendors = vendor_repository

    async def execute(self, query: GetVendorBillQuery) -> VendorBillDetail:
        bill = await require_bill(self._repository, query.bill_id)
        return await load_detail(self._repository, self._vendors, bill)


@dataclass(frozen=True, slots=True)
class ListVendorBillsQuery(Query):
    skip: int = 0
    limit: int = 50
    search: str | None = None
    vendor_id: uuid.UUID | None = None
    payment_status: str | None = None
    receipt_status: str | None = None
    date_from: date | None = None
    date_to: date | None = None
    include_cancelled: bool = False


class ListVendorBillsUseCase:
    def __init__(self, repository: VendorBillRepository) -> None:
        self._repository = repository

    async def execute(self, query: ListVendorBillsQuery) -> tuple[list[VendorBillListEntry], int]:
        filters = {
            "search": query.search,
            "vendor_id": query.vendor_id,
            "payment_status": query.payment_status,
            "receipt_status": query.receipt_status,
            "date_from": query.date_from,
            "date_to": query.date_to,
            "include_cancelled": query.include_cancelled,
        }
        total = await self._repository.count_bills(**filters)  # type: ignore[arg-type]
        if total == 0:
            return [], 0
        items = await self._repository.list_bills(
            skip=max(0, query.skip),
            limit=max(1, min(query.limit, MAX_PAGE_SIZE)),
            **filters,  # type: ignore[arg-type]
        )
        return items, total


@dataclass(frozen=True, slots=True)
class InputGstSummaryQuery(Query):
    date_from: date
    date_to: date


class InputGstSummaryUseCase:
    def __init__(self, repository: VendorBillRepository) -> None:
        self._repository = repository

    async def execute(self, query: InputGstSummaryQuery) -> list[InputGstMonth]:
        if query.date_to < query.date_from:
            msg = "The end date cannot be before the start date."
            raise ValidationError(msg, field="date_to")
        return await self._repository.input_gst_by_month(
            date_from=query.date_from, date_to=query.date_to
        )


# ---------------------------------------------------------------------------
# Linking a receipt to a bill line
# ---------------------------------------------------------------------------


async def check_receivable(
    bill_repository: VendorBillRepository,
    line_id: uuid.UUID,
    *,
    cylinder_type_id: uuid.UUID,
    quantity: int,
) -> tuple[VendorBill, BillLine]:
    """The bill and line a receipt of `quantity` cylinders may be booked or
    linked against: the bill is open, the line is for this cylinder type, and
    the quantity fits in what is billed and not yet received."""
    bill = await bill_repository.get_by_line_id(line_id)
    if bill is None:
        msg = "Choose a line from one of your vendor bills."
        raise ValidationError(msg, field="vendor_bill_line_id")
    if bill.is_cancelled:
        msg = f"Bill {bill.header.bill_number} is cancelled."
        raise ValidationError(msg, field="vendor_bill_line_id")
    line = next(item for item in bill.lines if item.id == line_id)
    if line.cylinder_type_id != cylinder_type_id:
        msg = f"That bill line is for {line.description}, not the cylinder type you chose."
        raise ValidationError(msg, field="vendor_bill_line_id")
    received = (await bill_repository.received_by_line(bill.id)).get(line_id, 0)
    due = line.quantity - received
    if quantity > due:
        msg = (
            f"Only {max(due, 0)} of the {line.quantity} on this bill line are still due "
            f"({received} already received)."
        )
        raise ValidationError(msg, field="quantity_received")
    return bill, line


@dataclass(frozen=True, slots=True)
class LinkReceiptToBillLineCommand(Command):
    receipt_id: uuid.UUID
    vendor_bill_line_id: uuid.UUID


class LinkReceiptToBillLineUseCase:
    """Attach a receipt that arrived before its bill to a line of that bill."""

    def __init__(
        self,
        grn_repository: GoodsReceiptNoteRepository,
        bill_repository: VendorBillRepository,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._grns = grn_repository
        self._bills = bill_repository
        self._unit_of_work = unit_of_work

    async def execute(self, command: LinkReceiptToBillLineCommand) -> GoodsReceiptNoteEntry:
        receipt = await self._grns.get_by_id(command.receipt_id)
        if receipt is None:
            msg = f"No goods receipt visible with id {command.receipt_id}."
            raise NotFoundError(msg, receipt_id=str(command.receipt_id))
        if receipt.vendor_bill_line_id is not None:
            msg = "This receipt is already linked to a bill."
            raise ConflictError(msg, field="vendor_bill_line_id")
        if receipt.vendor_id is None:
            msg = "This is an older receipt with no vendor, so it cannot be linked to a bill."
            raise ValidationError(msg, field="vendor_bill_line_id")
        bill, _line = await check_receivable(
            self._bills,
            command.vendor_bill_line_id,
            cylinder_type_id=receipt.cylinder_type_id,
            quantity=receipt.quantity_received,
        )
        if bill.header.vendor_id != receipt.vendor_id:
            msg = "This receipt came from a different vendor than the bill."
            raise ValidationError(msg, field="vendor_bill_line_id")
        await self._grns.set_bill_line(receipt.id, command.vendor_bill_line_id)
        await self._unit_of_work.commit()
        return replace(receipt, vendor_bill_line_id=command.vendor_bill_line_id)


@dataclass(frozen=True, slots=True)
class ListUnlinkedReceiptsQuery(Query):
    vendor_id: uuid.UUID
    cylinder_type_id: uuid.UUID


class ListUnlinkedReceiptsUseCase:
    """Receipts from a vendor that have no bill yet: what a bill's drawer offers
    to link."""

    def __init__(self, grn_repository: GoodsReceiptNoteRepository) -> None:
        self._grns = grn_repository

    async def execute(self, query: ListUnlinkedReceiptsQuery) -> list[GoodsReceiptNoteEntry]:
        return await self._grns.list_unlinked(
            vendor_id=query.vendor_id, cylinder_type_id=query.cylinder_type_id
        )
