"""Repository ports for the inventory bounded context.

`InventoryLocationRepository` is the sole aggregate repository. GRN and
reconciliation records are entities of that aggregate conceptually but are
append-only/two-step records with no in-memory collection to load-and-mutate
(`docs/data/01-domain-model.md` §4.6/§7), so their repositories are thin
insert/get ports returning plain read-model dataclasses, not domain objects
— the same reasoning `application/audit/ports.py` already documents for why
`AuditLogEntry` isn't a hydrated aggregate.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from lpg.domain.inventory.reconciliation import reconciliation_state

if TYPE_CHECKING:
    import uuid
    from collections.abc import Sequence
    from datetime import date, datetime
    from decimal import Decimal

    from lpg.domain.inventory.inventory_location import InventoryLocation
    from lpg.domain.inventory.vendor import Vendor
    from lpg.domain.inventory.vendor_bill import VendorBill


@dataclass(frozen=True, slots=True)
class InventoryTransactionEntry:
    id: uuid.UUID
    tenant_id: uuid.UUID
    inventory_location_id: uuid.UUID
    cylinder_type_id: uuid.UUID
    transaction_type: str
    from_status: str | None
    to_status: str
    quantity: int
    reference_order_id: uuid.UUID | None
    reason: str | None
    performed_by: uuid.UUID
    performed_at: datetime


@dataclass(frozen=True, slots=True)
class InventoryTransactionPage:
    items: Sequence[InventoryTransactionEntry]
    #: Opaque — pass back verbatim as `cursor` to fetch the next page.
    #: `None` means this is the last page.
    next_cursor: str | None


@dataclass(frozen=True, slots=True)
class GoodsReceiptNoteEntry:
    id: uuid.UUID
    tenant_id: uuid.UUID
    warehouse_id: uuid.UUID
    cylinder_type_id: uuid.UUID
    quantity_received: int
    source_omc: str | None
    received_by: uuid.UUID
    received_at: datetime
    grn_number: str | None = None
    #: The vendor it was received from (feature 84). `None` on receipts booked
    #: before vendors existed, which keep only `source_omc`. `vendor_name` is
    #: filled in by the use case that books the receipt, not stored.
    vendor_id: uuid.UUID | None = None
    vendor_name: str | None = None
    #: The vendor bill line this receipt was booked or linked against (feature 85);
    #: `None` while no bill has been recorded for it.
    vendor_bill_line_id: uuid.UUID | None = None
    #: The OMC's delivery challan / tax invoice and the truck that brought
    #: the load — what the agency checks the receipt against.
    challan_number: str | None = None
    invoice_number: str | None = None
    truck_number: str | None = None


@dataclass(frozen=True, slots=True)
class OmcReturnNoteEntry:
    """Empties (or segregated defective cylinders) sent back to the OMC's
    bottling plant — the outward counterpart of a GRN."""

    id: uuid.UUID
    tenant_id: uuid.UUID
    return_number: str
    warehouse_id: uuid.UUID
    cylinder_type_id: uuid.UUID
    status: str
    quantity: int
    destination_omc: str
    challan_number: str | None
    truck_number: str | None
    dispatched_by: uuid.UUID
    dispatched_at: datetime


@dataclass(frozen=True, slots=True)
class LedgerMovement:
    """One `inventory_transaction` row, reduced to what the stock register
    needs. `business_date` is the agency's own calendar day (IST)."""

    business_date: date
    cylinder_type_id: uuid.UUID
    transaction_type: str
    from_status: str | None
    to_status: str
    quantity: int


@dataclass(frozen=True, slots=True)
class ReorderPolicy:
    """An admin-set reorder threshold for one `(inventory_location,
    cylinder_type)` — AI Operational Intelligence, Horizon 1 Stage 4.
    Mutable, not historized; `application/inventory/reorder.py`'s module
    docstring covers why."""

    id: uuid.UUID
    tenant_id: uuid.UUID
    inventory_location_id: uuid.UUID
    #: The warehouse (`tenant.warehouse.id`) this internal location
    #: resolves to — carried through so a client can show a friendly name
    #: without a second round trip; v1 scope is warehouses only, so this
    #: is always a warehouse id, never a vehicle's.
    location_ref_id: uuid.UUID
    cylinder_type_id: uuid.UUID
    reorder_point: int
    safety_stock: int
    last_reorder_notified_at: datetime | None
    updated_by: uuid.UUID | None
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class ReorderSignal:
    """One breached `(location, cylinder_type)` — `on_hand` already
    includes the `COALESCE(..., 0)` for a policy with no `inventory_balance`
    row at all (zero stock is the most urgent breach, not a missing one)."""

    policy_id: uuid.UUID
    inventory_location_id: uuid.UUID
    #: See `ReorderPolicy.location_ref_id` — same warehouse-id passthrough.
    location_ref_id: uuid.UUID
    cylinder_type_id: uuid.UUID
    on_hand: int
    reorder_point: int
    safety_stock: int
    last_reorder_notified_at: datetime | None


@dataclass(frozen=True, slots=True)
class ReconciliationRecordEntry:
    id: uuid.UUID
    tenant_id: uuid.UUID
    inventory_location_id: uuid.UUID
    cylinder_type_id: uuid.UUID
    status: str
    expected_quantity: int
    actual_quantity: int
    variance: int
    recorded_by: uuid.UUID
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    recorded_at: datetime | None = None
    rejected_by: uuid.UUID | None = None
    rejected_at: datetime | None = None
    rejection_reason: str | None = None

    @property
    def state(self) -> str:
        return reconciliation_state(approved_at=self.approved_at, rejected_at=self.rejected_at)


class InventoryLocationRepository(Protocol):
    def next_id(self) -> uuid.UUID: ...

    async def save(self, location: InventoryLocation) -> None: ...

    async def get_by_id(self, location_id: uuid.UUID) -> InventoryLocation | None: ...

    async def get_by_location_ref(
        self, location_type: str, location_ref_id: uuid.UUID
    ) -> InventoryLocation | None:
        """Looked up for lazy create-on-first-use — no row exists until the
        first mutating operation against a given warehouse/vehicle.
        """
        ...

    async def list_transactions(
        self,
        location_id: uuid.UUID,
        *,
        cursor: str | None = None,
        limit: int = 50,
    ) -> InventoryTransactionPage:
        """Most-recent-first, keyset-paginated on `(performed_at, id)` —
        `10-api-design-guidelines.md` §4's cursor-based convention for a
        high-volume append-only history.
        """
        ...

    async def list_movements_since(
        self, location_id: uuid.UUID, since: date
    ) -> Sequence[LedgerMovement]:
        """Every ledger row for this location on or after `since` (an IST
        calendar day), oldest first — the stock register walks back from
        today's balance through these."""
        ...

    async def get_balance_summary(self) -> dict[str, int]:
        """Total quantity grouped by status, across every location the
        tenant has — a platform-wide reporting figure, not a single
        aggregate's state, so this reads the materialized projection
        directly rather than hydrating every `InventoryLocation`.
        """
        ...


class GrnNumberSequence(Protocol):
    """Generates the next tenant-scoped, human-readable GRN number
    (`GRN000001`). Backed by the shared `SqlAlchemyReferenceNumberSequence`
    — never manually overridden, so no collision-check is needed by the
    caller.
    """

    async def next(self) -> str: ...


class GoodsReceiptNoteRepository(Protocol):
    def next_id(self) -> uuid.UUID: ...

    async def create(
        self,
        *,
        grn_id: uuid.UUID,
        tenant_id: uuid.UUID,
        warehouse_id: uuid.UUID,
        cylinder_type_id: uuid.UUID,
        quantity_received: int,
        source_omc: str | None,
        received_by: uuid.UUID,
        grn_number: str,
        vendor_id: uuid.UUID | None = None,
        vendor_bill_line_id: uuid.UUID | None = None,
        challan_number: str | None = None,
        invoice_number: str | None = None,
        truck_number: str | None = None,
    ) -> GoodsReceiptNoteEntry: ...

    async def get_by_id(self, grn_id: uuid.UUID) -> GoodsReceiptNoteEntry | None: ...

    async def set_bill_line(self, grn_id: uuid.UUID, line_id: uuid.UUID) -> None:
        """Link a receipt to a bill line (feature 85)."""
        ...

    async def list_unlinked(
        self, *, vendor_id: uuid.UUID, cylinder_type_id: uuid.UUID
    ) -> list[GoodsReceiptNoteEntry]:
        """Receipts from this vendor of this cylinder type with no bill yet,
        oldest first."""
        ...


class OmcReturnNumberSequence(Protocol):
    """Tenant-scoped number for an empties return note (`ERN000001`)."""

    async def next(self) -> str: ...


class OmcReturnNoteRepository(Protocol):
    def next_id(self) -> uuid.UUID: ...

    async def create(
        self,
        *,
        note_id: uuid.UUID,
        tenant_id: uuid.UUID,
        return_number: str,
        warehouse_id: uuid.UUID,
        cylinder_type_id: uuid.UUID,
        status: str,
        quantity: int,
        destination_omc: str,
        challan_number: str | None,
        truck_number: str | None,
        dispatched_by: uuid.UUID,
    ) -> OmcReturnNoteEntry: ...


class ReconciliationRecordRepository(Protocol):
    def next_id(self) -> uuid.UUID: ...

    async def create(
        self,
        *,
        record_id: uuid.UUID,
        tenant_id: uuid.UUID,
        inventory_location_id: uuid.UUID,
        cylinder_type_id: uuid.UUID,
        status: str,
        expected_quantity: int,
        actual_quantity: int,
        recorded_by: uuid.UUID,
    ) -> ReconciliationRecordEntry: ...

    async def get_by_id(self, record_id: uuid.UUID) -> ReconciliationRecordEntry | None: ...

    async def get_latest_for_location(
        self, inventory_location_id: uuid.UUID
    ) -> ReconciliationRecordEntry | None:
        """Most recently created record for this location, regardless of
        `cylinder_type_id`/`status`. Used by `CompleteRouteReconciliationUseCase`
        as a simplified "has this vehicle been reconciled at all" gate —
        a real per-cylinder-type-and-status completeness check is future
        scope, not built here.
        """
        ...

    async def get_for_decision(self, record_id: uuid.UUID) -> ReconciliationRecordEntry | None:
        """Read *and row-lock* the record for the rest of the transaction,
        so two concurrent approvals of the same count can't both apply it."""
        ...

    async def list_for_location(
        self, inventory_location_id: uuid.UUID, *, state: str | None = None, limit: int = 50
    ) -> Sequence[ReconciliationRecordEntry]:
        """Newest first; `state` is `pending`/`approved`/`rejected` or all."""
        ...

    async def mark_approved(
        self, record_id: uuid.UUID, *, approved_by: uuid.UUID
    ) -> ReconciliationRecordEntry: ...

    async def mark_rejected(
        self, record_id: uuid.UUID, *, rejected_by: uuid.UUID, reason: str
    ) -> ReconciliationRecordEntry: ...


class ReorderPolicyRepository(Protocol):
    def next_id(self) -> uuid.UUID: ...

    async def upsert(
        self,
        *,
        tenant_id: uuid.UUID,
        inventory_location_id: uuid.UUID,
        cylinder_type_id: uuid.UUID,
        reorder_point: int,
        safety_stock: int,
        updated_by: uuid.UUID | None,
    ) -> ReorderPolicy:
        """Insert or edit-in-place the threshold for this dimension —
        `ON CONFLICT (tenant_id, inventory_location_id, cylinder_type_id)
        DO UPDATE`. Never creates a second row for the same dimension."""
        ...

    async def list_for_tenant(self, tenant_id: uuid.UUID) -> Sequence[ReorderPolicy]: ...

    async def list_breached_for_tenant(self, tenant_id: uuid.UUID) -> Sequence[ReorderSignal]:
        """Every policy whose `filled` on-hand quantity (0 when there is no
        `inventory_balance` row at all) is `<= reorder_point` — the whole
        comparison happens in one query, not fetch-then-filter-in-Python."""
        ...

    async def mark_reorder_notified(self, policy_id: uuid.UUID) -> None: ...


class VendorRepository(Protocol):
    """Cylinder suppliers (feature 84). Tenant isolation is row-level security."""

    def next_id(self) -> uuid.UUID: ...

    async def save(self, vendor: Vendor) -> None: ...

    async def get_by_id(self, vendor_id: uuid.UUID) -> Vendor | None: ...

    async def get_by_name(self, name: str) -> Vendor | None:
        """A live vendor with this name, ignoring case."""
        ...

    async def get_by_gstin(self, gstin: str) -> Vendor | None: ...

    async def list_vendors(
        self,
        *,
        skip: int = 0,
        limit: int = 50,
        search: str | None = None,
        omc: str | None = None,
        is_active: bool | None = None,
    ) -> list[Vendor]: ...

    async def count_vendors(
        self,
        *,
        search: str | None = None,
        omc: str | None = None,
        is_active: bool | None = None,
    ) -> int: ...


@dataclass(frozen=True, slots=True)
class VendorBillListEntry:
    """One row of the purchases list: the bill's figures without its lines."""

    id: uuid.UUID
    vendor_id: uuid.UUID
    vendor_name: str
    bill_number: str
    bill_date: date
    due_date: date | None
    total: Decimal
    paid_total: Decimal
    billed_quantity: int
    received_quantity: int
    is_cancelled: bool

    @property
    def balance_due(self) -> Decimal:
        return self.total - self.paid_total


@dataclass(frozen=True, slots=True)
class InputGstMonth:
    """Tax paid to vendors in one month, by head, for the input-GST summary."""

    month: date
    taxable_value: Decimal
    cgst: Decimal
    sgst: Decimal
    igst: Decimal


class VendorBillRepository(Protocol):
    """Vendor bills (feature 85). Tenant isolation is row-level security."""

    def next_id(self) -> uuid.UUID: ...

    async def save(self, bill: VendorBill) -> None: ...

    async def get_by_id(self, bill_id: uuid.UUID) -> VendorBill | None: ...

    async def get_by_line_id(self, line_id: uuid.UUID) -> VendorBill | None:
        """The bill a line belongs to."""
        ...

    async def number_in_use(
        self, vendor_id: uuid.UUID, bill_number: str, *, excluding: uuid.UUID | None = None
    ) -> bool:
        """A live (not cancelled) bill of this vendor already has the number,
        ignoring case."""
        ...

    async def list_bills(
        self,
        *,
        skip: int = 0,
        limit: int = 50,
        search: str | None = None,
        vendor_id: uuid.UUID | None = None,
        payment_status: str | None = None,
        receipt_status: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        include_cancelled: bool = False,
    ) -> list[VendorBillListEntry]: ...

    async def count_bills(
        self,
        *,
        search: str | None = None,
        vendor_id: uuid.UUID | None = None,
        payment_status: str | None = None,
        receipt_status: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        include_cancelled: bool = False,
    ) -> int: ...

    async def received_by_line(self, bill_id: uuid.UUID) -> dict[uuid.UUID, int]:
        """Cylinders received so far against each line of the bill."""
        ...

    async def input_gst_by_month(
        self, *, date_from: date, date_to: date
    ) -> list[InputGstMonth]: ...
