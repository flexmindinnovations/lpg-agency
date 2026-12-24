"""Unit tests for the vendor use cases (feature 84), with an in-memory repository."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest

from lpg.application.common.errors import ConflictError, NotFoundError, ValidationError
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
    require_active_vendor,
)
from lpg.domain.common.base import InvariantViolation
from lpg.domain.inventory.vendor import Vendor, VendorDetails

GSTIN_MH = "27AAPFU0939F1ZV"
TENANT = uuid.uuid4()


class InMemoryVendors:
    def __init__(self) -> None:
        self.rows: dict[uuid.UUID, Vendor] = {}

    def next_id(self) -> uuid.UUID:
        return uuid.uuid4()

    async def save(self, vendor: Vendor) -> None:
        self.rows[vendor.id] = vendor

    async def get_by_id(self, vendor_id: uuid.UUID) -> Vendor | None:
        return self.rows.get(vendor_id)

    async def get_by_name(self, name: str) -> Vendor | None:
        return next((v for v in self.rows.values() if v.name.lower() == name.strip().lower()), None)

    async def get_by_gstin(self, gstin: str) -> Vendor | None:
        return next((v for v in self.rows.values() if v.gstin == gstin), None)

    async def count_vendors(self, **_: object) -> int:
        return len(self.rows)

    async def list_vendors(self, *, skip: int = 0, limit: int = 50, **_: object) -> list[Vendor]:
        return list(self.rows.values())[skip : skip + limit]


def _details(**overrides: object) -> VendorDetails:
    fields: dict[str, object] = {"name": "IOCL Taloja", "omc": "iocl", "phone": "9876543210"}
    fields.update(overrides)
    return VendorDetails(**fields)  # type: ignore[arg-type]


@pytest.fixture
def vendors() -> InMemoryVendors:
    return InMemoryVendors()


@pytest.fixture
def uow() -> MagicMock:
    uow = MagicMock()
    uow.commit = AsyncMock()
    return uow


async def _create(vendors: InMemoryVendors, uow: MagicMock, **overrides: object) -> Vendor:
    return await CreateVendorUseCase(vendors, uow).execute(
        CreateVendorCommand(tenant_id=TENANT, details=_details(**overrides))
    )


class TestCreate:
    async def test_creates_and_commits_once(self, vendors: InMemoryVendors, uow: MagicMock) -> None:
        vendor = await _create(vendors, uow)

        assert vendors.rows[vendor.id] is vendor
        assert vendor.tenant_id == TENANT
        uow.commit.assert_awaited_once()

    async def test_a_name_already_used_is_refused_ignoring_case(
        self, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        await _create(vendors, uow)
        uow.commit.reset_mock()

        with pytest.raises(ConflictError, match="already exists"):
            await _create(vendors, uow, name="  iocl   TALOJA ")

        uow.commit.assert_not_awaited()
        assert len(vendors.rows) == 1

    async def test_a_gstin_already_used_is_refused(
        self, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        await _create(vendors, uow, gstin=GSTIN_MH)

        with pytest.raises(ConflictError, match="already uses GSTIN"):
            await _create(vendors, uow, name="BPCL Uran", gstin=GSTIN_MH.lower())

    async def test_invalid_details_are_refused_before_anything_is_saved(
        self, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        with pytest.raises(InvariantViolation):
            await _create(vendors, uow, omc="shell")

        assert vendors.rows == {}
        uow.commit.assert_not_awaited()


class TestUpdate:
    async def test_updates_the_details(self, vendors: InMemoryVendors, uow: MagicMock) -> None:
        vendor = await _create(vendors, uow)

        updated = await UpdateVendorUseCase(vendors, uow).execute(
            UpdateVendorCommand(vendor_id=vendor.id, details=_details(name="IOCL Taloja Depot"))
        )

        assert updated.name == "IOCL Taloja Depot"

    async def test_keeping_its_own_name_and_gstin_is_not_a_clash(
        self, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        vendor = await _create(vendors, uow, gstin=GSTIN_MH)

        await UpdateVendorUseCase(vendors, uow).execute(
            UpdateVendorCommand(vendor_id=vendor.id, details=_details(gstin=GSTIN_MH, city="Pune"))
        )

    async def test_taking_another_vendors_name_is_refused(
        self, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        await _create(vendors, uow, name="IOCL Taloja")
        other = await _create(vendors, uow, name="BPCL Uran", omc="bpcl")

        with pytest.raises(ConflictError):
            await UpdateVendorUseCase(vendors, uow).execute(
                UpdateVendorCommand(vendor_id=other.id, details=_details(name="iocl taloja"))
            )
        assert other.name == "BPCL Uran"

    async def test_a_missing_vendor_is_not_found(
        self, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        with pytest.raises(NotFoundError):
            await UpdateVendorUseCase(vendors, uow).execute(
                UpdateVendorCommand(vendor_id=uuid.uuid4(), details=_details())
            )


class TestActivation:
    async def test_deactivates_and_reactivates(
        self, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        vendor = await _create(vendors, uow)
        use_case = SetVendorActiveUseCase(vendors, uow)

        off = await use_case.execute(SetVendorActiveCommand(vendor_id=vendor.id, is_active=False))
        assert off.is_active is False
        on = await use_case.execute(SetVendorActiveCommand(vendor_id=vendor.id, is_active=True))
        assert on.is_active is True

    async def test_a_missing_vendor_is_not_found(
        self, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        with pytest.raises(NotFoundError):
            await SetVendorActiveUseCase(vendors, uow).execute(
                SetVendorActiveCommand(vendor_id=uuid.uuid4(), is_active=False)
            )


class TestReads:
    async def test_get_and_list(self, vendors: InMemoryVendors, uow: MagicMock) -> None:
        vendor = await _create(vendors, uow)

        assert (await GetVendorUseCase(vendors).execute(GetVendorQuery(vendor.id))).id == vendor.id
        items, total = await ListVendorsUseCase(vendors).execute(ListVendorsQuery())
        assert (len(items), total) == (1, 1)
        with pytest.raises(NotFoundError):
            await GetVendorUseCase(vendors).execute(GetVendorQuery(uuid.uuid4()))

    async def test_an_empty_list_skips_the_page_query(self) -> None:
        repository = MagicMock()
        repository.count_vendors = AsyncMock(return_value=0)
        repository.list_vendors = AsyncMock()

        assert await ListVendorsUseCase(repository).execute(ListVendorsQuery()) == ([], 0)
        repository.list_vendors.assert_not_called()

    async def test_the_page_size_is_capped(self) -> None:
        repository = MagicMock()
        repository.count_vendors = AsyncMock(return_value=500)
        repository.list_vendors = AsyncMock(return_value=[])

        await ListVendorsUseCase(repository).execute(ListVendorsQuery(skip=-5, limit=10_000))

        kwargs = repository.list_vendors.await_args.kwargs
        assert (kwargs["skip"], kwargs["limit"]) == (0, 200)


class TestRequireActiveVendor:
    async def test_an_active_vendor_is_returned(
        self, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        vendor = await _create(vendors, uow)

        assert (await require_active_vendor(vendors, vendor.id)).id == vendor.id

    async def test_a_missing_vendor_is_a_validation_error_not_a_404(
        self, vendors: InMemoryVendors
    ) -> None:
        with pytest.raises(ValidationError, match="Choose a vendor"):
            await require_active_vendor(vendors, uuid.uuid4())

    async def test_an_inactive_vendor_is_refused_with_its_name(
        self, vendors: InMemoryVendors, uow: MagicMock
    ) -> None:
        vendor = await _create(vendors, uow)
        vendor.deactivate()

        with pytest.raises(ValidationError, match="IOCL Taloja is inactive"):
            await require_active_vendor(vendors, vendor.id)
