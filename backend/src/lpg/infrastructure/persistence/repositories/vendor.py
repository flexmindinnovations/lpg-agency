"""SQLAlchemy implementation of `VendorRepository` (feature 84).

Tenant isolation is row-level security on `inventory.vendor`: no query here
filters by tenant, and none needs to.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import func, or_, select

from lpg.domain.inventory.vendor import Vendor, VendorDetails
from lpg.infrastructure.persistence.models.inventory import VendorModel

if TYPE_CHECKING:
    from sqlalchemy import ColumnElement

    from lpg.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork

_DETAIL_FIELDS = (
    "name",
    "omc",
    "phone",
    "plant_code",
    "contact_person",
    "email",
    "address_line",
    "city",
    "state_code",
    "pincode",
    "gstin",
    "pan",
    "payment_terms",
    "bank_name",
    "bank_account_number",
    "bank_ifsc",
    "notes",
)


class SqlAlchemyVendorRepository:
    def __init__(self, unit_of_work: SqlAlchemyUnitOfWork) -> None:
        self._uow = unit_of_work

    def next_id(self) -> uuid.UUID:
        return uuid.uuid4()

    # ------------------------------------------------------------------
    # Mapping helpers
    # ------------------------------------------------------------------

    def _to_domain(self, row: VendorModel) -> Vendor:
        vendor = Vendor(
            vendor_id=row.id,
            tenant_id=row.tenant_id,
            details=VendorDetails(**{field: getattr(row, field) for field in _DETAIL_FIELDS}),
            is_active=row.is_active,
            version=row.version,
            is_new=False,
        )
        vendor.clear_events()
        self._uow.register_aggregate(vendor)
        return vendor

    @staticmethod
    def _sync_row(row: VendorModel, vendor: Vendor) -> None:
        for field in _DETAIL_FIELDS:
            setattr(row, field, getattr(vendor.details, field))
        row.is_active = vendor.is_active
        row.updated_at = datetime.now(UTC)
        row.version = vendor.version

    @staticmethod
    def _conditions(
        *, search: str | None, omc: str | None, is_active: bool | None
    ) -> list[ColumnElement[bool]]:
        conditions: list[ColumnElement[bool]] = [VendorModel.is_deleted.is_(False)]
        if search and search.strip():
            pattern = f"%{search.strip()}%"
            conditions.append(
                or_(
                    VendorModel.name.ilike(pattern),
                    VendorModel.plant_code.ilike(pattern),
                    VendorModel.city.ilike(pattern),
                    VendorModel.gstin.ilike(pattern),
                    VendorModel.contact_person.ilike(pattern),
                )
            )
        if omc:
            conditions.append(VendorModel.omc == omc)
        if is_active is not None:
            conditions.append(VendorModel.is_active.is_(is_active))
        return conditions

    # ------------------------------------------------------------------
    # Repository methods
    # ------------------------------------------------------------------

    async def save(self, vendor: Vendor) -> None:
        row = (
            (
                await self._uow.session.execute(
                    select(VendorModel).where(VendorModel.id == vendor.id)
                )
            )
            .scalars()
            .first()
        )
        if row is None:
            row = VendorModel(id=vendor.id, tenant_id=vendor.tenant_id)
            self._sync_row(row, vendor)
            self._uow.session.add(row)
            # A new vendor never passed through `_to_domain`, so register it
            # here or its `VendorRegistered` event is never collected.
            self._uow.register_aggregate(vendor)
        else:
            self._sync_row(row, vendor)

    async def get_by_id(self, vendor_id: uuid.UUID) -> Vendor | None:
        stmt = select(VendorModel).where(
            VendorModel.id == vendor_id, VendorModel.is_deleted.is_(False)
        )
        row = (await self._uow.session.execute(stmt)).scalars().first()
        return self._to_domain(row) if row is not None else None

    async def get_by_name(self, name: str) -> Vendor | None:
        stmt = select(VendorModel).where(
            func.lower(VendorModel.name) == name.strip().lower(),
            VendorModel.is_deleted.is_(False),
        )
        row = (await self._uow.session.execute(stmt)).scalars().first()
        return self._to_domain(row) if row is not None else None

    async def get_by_gstin(self, gstin: str) -> Vendor | None:
        stmt = select(VendorModel).where(
            VendorModel.gstin == gstin, VendorModel.is_deleted.is_(False)
        )
        row = (await self._uow.session.execute(stmt)).scalars().first()
        return self._to_domain(row) if row is not None else None

    async def list_vendors(
        self,
        *,
        skip: int = 0,
        limit: int = 50,
        search: str | None = None,
        omc: str | None = None,
        is_active: bool | None = None,
    ) -> list[Vendor]:
        stmt = (
            select(VendorModel)
            .where(*self._conditions(search=search, omc=omc, is_active=is_active))
            .order_by(func.lower(VendorModel.name))
            .offset(skip)
            .limit(limit)
        )
        rows = (await self._uow.session.execute(stmt)).scalars().all()
        return [self._to_domain(row) for row in rows]

    async def count_vendors(
        self,
        *,
        search: str | None = None,
        omc: str | None = None,
        is_active: bool | None = None,
    ) -> int:
        stmt = (
            select(func.count())
            .select_from(VendorModel)
            .where(*self._conditions(search=search, omc=omc, is_active=is_active))
        )
        return int((await self._uow.session.execute(stmt)).scalar_one())
