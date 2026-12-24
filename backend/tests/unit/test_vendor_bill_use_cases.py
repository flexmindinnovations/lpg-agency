"""Unit tests for the vendor bill use cases (feature 85), with in-memory repositories."""

# ruff: noqa: ARG002  (the in-memory fakes keep the repository ports' full signatures)
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from lpg.application.common.errors import ConflictError, NotFoundError, ValidationError
from lpg.application.inventory.ports import (
    GoodsReceiptNoteEntry,
    InputGstMonth,
    VendorBillListEntry,
)
from lpg.application.inventory.use_cases import (
    RecordGoodsReceiptCommand,
    RecordGoodsReceiptUseCase,
)
from lpg.application.inventory.vendor_bill import (
    BillInput,
    BillLineInput,
    CancelVendorBillCommand,
    CancelVendorBillUseCase,
    GetVendorBillQuery,
    GetVendorBillUseCase,
    InputGstSummaryQuery,
    InputGstSummaryUseCase,
    LinkReceiptToBillLineCommand,
    LinkReceiptToBillLineUseCase,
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
from lpg.domain.common.base import InvariantViolation
from lpg.domain.inventory.vendor import Vendor, VendorDetails
from lpg.domain.inventory.vendor_bill import PaymentMode, VendorBill

TENANT = uuid.uuid4()
USER = uuid.uuid4()
TODAY = datetime.now(UTC).date()
CYLINDER = uuid.uuid4()


class InMemoryBills:
    def __init__(self) -> None:
        self.rows: dict[uuid.UUID, VendorBill] = {}
        self.received: dict[uuid.UUID, int] = {}

    def next_id(self) -> uuid.UUID:
        return uuid.uuid4()

    async def save(self, bill: VendorBill) -> None:
        self.rows[bill.id] = bill

    async def get_by_id(self, bill_id: uuid.UUID) -> VendorBill | None:
        return self.rows.get(bill_id)

    async def get_by_line_id(self, line_id: uuid.UUID) -> VendorBill | None:
        return next((b for b in self.rows.values() if any(x.id == line_id for x in b.lines)), None)

    async def number_in_use(
        self, vendor_id: uuid.UUID, bill_number: str, *, excluding: uuid.UUID | None = None
    ) -> bool:
        return any(
            b.header.vendor_id == vendor_id
            and b.header.bill_number.lower() == bill_number.strip().lower()
            and b.id != excluding
            and not b.is_cancelled
            for b in self.rows.values()
        )

    async def received_by_line(self, bill_id: uuid.UUID) -> dict[uuid.UUID, int]:
        bill = self.rows[bill_id]
        return {line.id: self.received.get(line.id, 0) for line in bill.lines}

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
    ) -> int:
        return len(self.rows)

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
    ) -> list[VendorBillListEntry]:
        return [
            VendorBillListEntry(
                id=b.id,
                vendor_id=b.header.vendor_id,
                vendor_name="Plant",
                bill_number=b.header.bill_number,
                bill_date=b.header.bill_date,
                due_date=b.header.due_date,
                total=b.total,
                paid_total=b.paid_total,
                billed_quantity=sum(line.quantity for line in b.lines),
                received_quantity=0,
                is_cancelled=b.is_cancelled,
            )
            for b in self.rows.values()
        ]

    async def input_gst_by_month(self, *, date_from: date, date_to: date) -> list[InputGstMonth]:
        return []


class InMemoryVendors:
    def __init__(self) -> None:
        self.rows: dict[uuid.UUID, Vendor] = {}

    def add(self, **overrides: Any) -> Vendor:
        fields: dict[str, Any] = {
            "name": f"Plant {uuid.uuid4().hex[:5]}",
            "omc": "supergas",
            "phone": "9876543210",
            "state_code": "27",
        }
        fields.update(overrides)
        vendor = Vendor(vendor_id=uuid.uuid4(), tenant_id=TENANT, details=VendorDetails(**fields))
        self.rows[vendor.id] = vendor
        return vendor

    def next_id(self) -> uuid.UUID:
        return uuid.uuid4()

    async def save(self, vendor: Vendor) -> None:
        self.rows[vendor.id] = vendor

    async def get_by_id(self, vendor_id: uuid.UUID) -> Vendor | None:
        return self.rows.get(vendor_id)

    async def get_by_name(self, name: str) -> Vendor | None:
        return None

    async def get_by_gstin(self, gstin: str) -> Vendor | None:
        return None

    async def list_vendors(
        self,
        *,
        skip: int = 0,
        limit: int = 50,
        search: str | None = None,
        omc: str | None = None,
        is_active: bool | None = None,
    ) -> list[Vendor]:
        return list(self.rows.values())

    async def count_vendors(
        self, *, search: str | None = None, omc: str | None = None, is_active: bool | None = None
    ) -> int:
        return len(self.rows)


@dataclass
class _Receipts:
    rows: dict[uuid.UUID, GoodsReceiptNoteEntry]

    async def get_by_id(self, grn_id: uuid.UUID) -> GoodsReceiptNoteEntry | None:
        return self.rows.get(grn_id)

    async def set_bill_line(self, grn_id: uuid.UUID, line_id: uuid.UUID) -> None:
        self.linked = (grn_id, line_id)


def _cylinder_types(*, gst: str | None = "18", known: bool = True) -> MagicMock:
    cylinder_type = SimpleNamespace(
        id=CYLINDER,
        name="21 kg Commercial",
        hsn_code="27111900",
        gst_rate_percent=Decimal(gst) if gst is not None else None,
    )
    repository = MagicMock()
    repository.get = AsyncMock(return_value=cylinder_type if known else None)
    return repository


def _tenants(*, state: str | None = "27") -> MagicMock:
    profile = SimpleNamespace(state_code=state) if state is not None else None
    repository = MagicMock()
    repository.get = AsyncMock(return_value=SimpleNamespace(business_profile=profile))
    return repository


@pytest.fixture
def bills() -> InMemoryBills:
    return InMemoryBills()


@pytest.fixture
def vendors() -> InMemoryVendors:
    return InMemoryVendors()


@pytest.fixture
def uow() -> MagicMock:
    unit = MagicMock()
    unit.commit = AsyncMock()
    return unit


def _data(vendor: Vendor, **overrides: Any) -> BillInput:
    fields: dict[str, Any] = {
        "vendor_id": vendor.id,
        "bill_number": "SG-100",
        "bill_date": TODAY,
        "lines": [BillLineInput(cylinder_type_id=CYLINDER, quantity=55, rate=Decimal("2389.2545"))],
        "terms": "CASH",
    }
    fields.update(overrides)
    return BillInput(**fields)


async def _record(
    bills: InMemoryBills,
    vendors: InMemoryVendors,
    uow: MagicMock,
    vendor: Vendor,
    *,
    cylinder_types: MagicMock | None = None,
    tenants: MagicMock | None = None,
    **overrides: Any,
) -> VendorBill:
    detail = await RecordVendorBillUseCase(
        bills, vendors, cylinder_types or _cylinder_types(), tenants or _tenants(), uow
    ).execute(RecordVendorBillCommand(tenant_id=TENANT, data=_data(vendor, **overrides)))
    return detail.bill


class TestRecordBill:
    async def test_a_bill_in_the_agencys_own_state_splits_into_cgst_and_sgst(
        self, bills: InMemoryBills, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        vendor = vendors.add()
        bill = await _record(bills, vendors, uow, vendor)

        assert bill.inter_state is False
        assert bill.tax_split.cgst == Decimal("11826.81")
        assert bill.total == Decimal("155062.62")
        assert bills.rows[bill.id] is bill
        uow.commit.assert_awaited_once()

    async def test_a_vendor_in_another_state_is_all_igst(
        self, bills: InMemoryBills, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        bill = await _record(bills, vendors, uow, vendors.add(state_code="29"))

        assert bill.inter_state is True
        assert bill.tax_split.igst == Decimal("23653.62")

    async def test_what_is_left_out_comes_from_the_cylinder_type(
        self, bills: InMemoryBills, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        bill = await _record(bills, vendors, uow, vendors.add())

        line = bill.lines[0]
        assert (line.description, line.hsn_code) == ("21 kg Commercial", "27111900")
        assert line.gst_rate_percent == Decimal("18.00")

    async def test_a_number_is_used_once_per_vendor(
        self, bills: InMemoryBills, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        vendor = vendors.add()
        await _record(bills, vendors, uow, vendor)

        with pytest.raises(ConflictError, match="already has a bill numbered sg-100"):
            await _record(bills, vendors, uow, vendor, bill_number=" sg-100 ")
        await _record(bills, vendors, uow, vendors.add(), bill_number="SG-100")  # another vendor

    @pytest.mark.parametrize(
        ("problem", "match"),
        [
            ({"cylinder_types": _cylinder_types(known=False)}, "cylinder type your agency has"),
            ({"cylinder_types": _cylinder_types(gst=None)}, "Enter the GST rate"),
            ({"tenants": _tenants(state=None)}, "Set your agency's state"),
        ],
    )
    async def test_missing_setup_is_explained(
        self,
        bills: InMemoryBills,
        vendors: InMemoryVendors,
        uow: MagicMock,
        problem: dict[str, Any],
        match: str,
    ) -> None:
        with pytest.raises(ValidationError, match=match):
            await _record(bills, vendors, uow, vendors.add(), **problem)

    async def test_a_vendor_with_no_state_is_explained(
        self, bills: InMemoryBills, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        with pytest.raises(ValidationError, match="has no state"):
            await _record(bills, vendors, uow, vendors.add(state_code=None))

    async def test_an_inactive_or_unknown_vendor_is_refused(
        self, bills: InMemoryBills, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        inactive = vendors.add()
        inactive.deactivate()
        with pytest.raises(ValidationError, match="inactive"):
            await _record(bills, vendors, uow, inactive)
        with pytest.raises(ValidationError, match="vendor list"):
            await _record(bills, vendors, uow, inactive, vendor_id=uuid.uuid4())

    async def test_a_future_bill_date_is_refused(
        self, bills: InMemoryBills, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        with pytest.raises(InvariantViolation, match="future"):
            await _record(bills, vendors, uow, vendors.add(), bill_date=date(2099, 1, 1))


class TestChangeAndCancel:
    def _update(
        self, bills: InMemoryBills, vendors: InMemoryVendors, uow: MagicMock
    ) -> UpdateVendorBillUseCase:
        return UpdateVendorBillUseCase(bills, vendors, _cylinder_types(), _tenants(), uow)

    async def test_an_untouched_bill_can_be_rewritten_keeping_its_own_number(
        self, bills: InMemoryBills, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        vendor = vendors.add()
        bill = await _record(bills, vendors, uow, vendor)
        lines = [BillLineInput(cylinder_type_id=CYLINDER, quantity=1, rate=Decimal("100"))]

        updated = await self._update(bills, vendors, uow).execute(
            UpdateVendorBillCommand(
                tenant_id=TENANT, bill_id=bill.id, data=_data(vendor, lines=lines)
            )
        )

        assert updated.bill.sub_total == Decimal("100.00")

    async def test_a_deactivated_vendor_keeps_its_bills_editable(
        self, bills: InMemoryBills, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        vendor = vendors.add()
        bill = await _record(bills, vendors, uow, vendor)
        vendor.deactivate()

        await self._update(bills, vendors, uow).execute(
            UpdateVendorBillCommand(tenant_id=TENANT, bill_id=bill.id, data=_data(vendor))
        )

    async def test_receipts_lock_the_contents_but_not_the_terms(
        self, bills: InMemoryBills, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        vendor = vendors.add()
        bill = await _record(bills, vendors, uow, vendor)
        bills.received[bill.lines[0].id] = 5

        with pytest.raises(InvariantViolation, match="received"):
            await self._update(bills, vendors, uow).execute(
                UpdateVendorBillCommand(tenant_id=TENANT, bill_id=bill.id, data=_data(vendor))
            )
        changed = await UpdateVendorBillTermsUseCase(bills, vendors, uow).execute(
            UpdateVendorBillTermsCommand(
                bill_id=bill.id, due_date=None, terms="NET15", notes="chase"
            )
        )
        assert changed.bill.header.terms == "NET15"

    async def test_cancel_needs_no_receipts(
        self, bills: InMemoryBills, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        vendor = vendors.add()
        first = await _record(bills, vendors, uow, vendor)
        second = await _record(bills, vendors, uow, vendor, bill_number="SG-101")
        bills.received[second.lines[0].id] = 1
        use_case = CancelVendorBillUseCase(bills, vendors, uow)

        assert (await use_case.execute(CancelVendorBillCommand(bill_id=first.id))).bill.is_cancelled
        with pytest.raises(InvariantViolation, match="received"):
            await use_case.execute(CancelVendorBillCommand(bill_id=second.id))

    async def test_an_unknown_bill_is_not_found(
        self, bills: InMemoryBills, vendors: InMemoryVendors
    ) -> None:
        with pytest.raises(NotFoundError):
            await GetVendorBillUseCase(bills, vendors).execute(
                GetVendorBillQuery(bill_id=uuid.uuid4())
            )


class TestPayments:
    async def test_pay_and_void(
        self, bills: InMemoryBills, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        bill = await _record(bills, vendors, uow, vendors.add())

        paid = await RecordBillPaymentUseCase(bills, vendors, uow).execute(
            RecordBillPaymentCommand(
                bill_id=bill.id,
                amount=bill.total,
                paid_on=TODAY,
                mode=PaymentMode.CASH,
                recorded_by=USER,
            )
        )
        assert bill.balance_due == Decimal("0.00")
        await VoidBillPaymentUseCase(bills, vendors, uow).execute(
            VoidBillPaymentCommand(
                bill_id=bill.id,
                payment_id=paid.bill.payments[0].id,
                voided_by=USER,
                reason="Wrong vendor",
            )
        )
        assert bill.balance_due == bill.total

    async def test_overpaying_is_refused(
        self, bills: InMemoryBills, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        bill = await _record(bills, vendors, uow, vendors.add())
        with pytest.raises(InvariantViolation, match="balance due"):
            await RecordBillPaymentUseCase(bills, vendors, uow).execute(
                RecordBillPaymentCommand(
                    bill_id=bill.id,
                    amount=bill.total + 1,
                    paid_on=TODAY,
                    mode=PaymentMode.UPI,
                    recorded_by=USER,
                )
            )


class TestReads:
    async def test_detail_shows_what_was_received(
        self, bills: InMemoryBills, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        vendor = vendors.add(name="SHV Pune")
        bill = await _record(bills, vendors, uow, vendor)
        bills.received[bill.lines[0].id] = 20

        detail = await GetVendorBillUseCase(bills, vendors).execute(
            GetVendorBillQuery(bill_id=bill.id)
        )

        assert detail.vendor_name == "SHV Pune"
        assert detail.received_by_line == {bill.lines[0].id: 20}

    async def test_list_returns_the_page_and_the_total(
        self, bills: InMemoryBills, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        assert await ListVendorBillsUseCase(bills).execute(ListVendorBillsQuery()) == ([], 0)
        await _record(bills, vendors, uow, vendors.add())
        items, total = await ListVendorBillsUseCase(bills).execute(ListVendorBillsQuery())
        assert (len(items), total) == (1, 1)

    async def test_input_gst_needs_a_sensible_range(self, bills: InMemoryBills) -> None:
        with pytest.raises(ValidationError, match="end date"):
            await InputGstSummaryUseCase(bills).execute(
                InputGstSummaryQuery(date_from=date(2026, 10, 2), date_to=date(2026, 10, 1))
            )


def _receipt(**overrides: Any) -> GoodsReceiptNoteEntry:
    fields: dict[str, Any] = {
        "id": uuid.uuid4(),
        "tenant_id": TENANT,
        "warehouse_id": uuid.uuid4(),
        "cylinder_type_id": CYLINDER,
        "quantity_received": 20,
        "source_omc": "supergas",
        "received_by": USER,
        "received_at": datetime.now(UTC),
        "vendor_id": None,
    }
    fields.update(overrides)
    return GoodsReceiptNoteEntry(**fields)


class TestLinkReceipt:
    async def _setup(
        self,
        bills: InMemoryBills,
        vendors: InMemoryVendors,
        uow: MagicMock,
        receipt_changes: dict[str, Any] | None = None,
    ) -> tuple[LinkReceiptToBillLineUseCase, VendorBill, GoodsReceiptNoteEntry, _Receipts]:
        vendor = vendors.add()
        bill = await _record(bills, vendors, uow, vendor)
        receipt = _receipt(**{"vendor_id": vendor.id, **(receipt_changes or {})})
        receipts = _Receipts({receipt.id: receipt})
        return (
            LinkReceiptToBillLineUseCase(receipts, bills, uow),  # type: ignore[arg-type]
            bill,
            receipt,
            receipts,
        )

    async def test_an_older_receipt_can_be_linked_when_it_fits(
        self, bills: InMemoryBills, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        use_case, bill, receipt, receipts = await self._setup(bills, vendors, uow)

        linked = await use_case.execute(
            LinkReceiptToBillLineCommand(
                receipt_id=receipt.id, vendor_bill_line_id=bill.lines[0].id
            )
        )

        assert linked.vendor_bill_line_id == bill.lines[0].id
        assert receipts.linked == (receipt.id, bill.lines[0].id)

    @pytest.mark.parametrize(
        ("changes", "match"),
        [
            ({"vendor_bill_line_id": uuid.uuid4()}, "already linked"),
            ({"vendor_id": None}, "no vendor"),
            ({"cylinder_type_id": uuid.uuid4()}, "not the cylinder type"),
            ({"quantity_received": 56}, "Only 55 of the 55"),
            ({"vendor_id": uuid.uuid4()}, "different vendor"),
        ],
    )
    async def test_a_receipt_that_does_not_fit_is_refused(
        self,
        bills: InMemoryBills,
        vendors: InMemoryVendors,
        uow: MagicMock,
        changes: dict[str, Any],
        match: str,
    ) -> None:
        use_case, bill, receipt, _ = await self._setup(bills, vendors, uow, changes)

        with pytest.raises((ConflictError, ValidationError), match=match):
            await use_case.execute(
                LinkReceiptToBillLineCommand(
                    receipt_id=receipt.id, vendor_bill_line_id=bill.lines[0].id
                )
            )

    async def test_what_is_already_received_counts(
        self, bills: InMemoryBills, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        use_case, bill, receipt, _ = await self._setup(bills, vendors, uow)
        bills.received[bill.lines[0].id] = 40

        with pytest.raises(ValidationError, match="Only 15 of the 55"):
            await use_case.execute(
                LinkReceiptToBillLineCommand(
                    receipt_id=receipt.id, vendor_bill_line_id=bill.lines[0].id
                )
            )

    async def test_a_cancelled_bill_takes_no_receipts(
        self, bills: InMemoryBills, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        use_case, bill, receipt, _ = await self._setup(bills, vendors, uow)
        await CancelVendorBillUseCase(bills, vendors, uow).execute(
            CancelVendorBillCommand(bill_id=bill.id)
        )

        with pytest.raises(ValidationError, match="cancelled"):
            await use_case.execute(
                LinkReceiptToBillLineCommand(
                    receipt_id=receipt.id, vendor_bill_line_id=bill.lines[0].id
                )
            )


class TestReceiveAgainstALine:
    def _use_case(
        self, bills: InMemoryBills, vendors: InMemoryVendors, uow: MagicMock
    ) -> tuple[RecordGoodsReceiptUseCase, MagicMock]:
        location = MagicMock()
        location.receive_goods = MagicMock()
        locations = MagicMock()
        locations.get_by_location_ref = AsyncMock(return_value=location)
        locations.save = AsyncMock()
        grns = MagicMock()
        grns.next_id.return_value = uuid.uuid4()
        grns.create = AsyncMock(return_value=_receipt())
        sequence = MagicMock()
        sequence.next = AsyncMock(return_value="GRN000001")
        return (
            RecordGoodsReceiptUseCase(locations, grns, uow, sequence, vendors, bills),
            grns,
        )

    def _command(self, bill: VendorBill, **overrides: Any) -> RecordGoodsReceiptCommand:
        fields: dict[str, Any] = {
            "tenant_id": TENANT,
            "warehouse_id": uuid.uuid4(),
            "cylinder_type_id": CYLINDER,
            "quantity_received": 20,
            "received_by": USER,
            "vendor_bill_line_id": bill.lines[0].id,
        }
        fields.update(overrides)
        return RecordGoodsReceiptCommand(**fields)

    async def test_the_vendor_comes_from_the_bill(
        self, bills: InMemoryBills, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        vendor = vendors.add()
        bill = await _record(bills, vendors, uow, vendor)
        use_case, grns = self._use_case(bills, vendors, uow)

        await use_case.execute(self._command(bill))

        created = grns.create.await_args.kwargs
        assert created["vendor_id"] == vendor.id
        assert created["source_omc"] == "supergas"
        assert created["vendor_bill_line_id"] == bill.lines[0].id

    async def test_more_than_is_due_is_refused_and_books_nothing(
        self, bills: InMemoryBills, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        bill = await _record(bills, vendors, uow, vendors.add())
        use_case, grns = self._use_case(bills, vendors, uow)

        with pytest.raises(ValidationError, match="still due"):
            await use_case.execute(self._command(bill, quantity_received=56))
        grns.create.assert_not_awaited()

    async def test_a_different_vendor_than_the_bills_is_refused(
        self, bills: InMemoryBills, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        bill = await _record(bills, vendors, uow, vendors.add())
        use_case, _ = self._use_case(bills, vendors, uow)

        with pytest.raises(ValidationError, match="not the vendor on that bill"):
            await use_case.execute(self._command(bill, vendor_id=vendors.add().id))

    async def test_without_a_bill_a_vendor_is_still_required(
        self, bills: InMemoryBills, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        bill = await _record(bills, vendors, uow, vendors.add())
        use_case, _ = self._use_case(bills, vendors, uow)

        with pytest.raises(ValidationError, match="vendor list"):
            await use_case.execute(self._command(bill, vendor_bill_line_id=None))
