"""`SqlAlchemyTenantRepository` — implements `TenantRepository`
(`lpg.application.tenant.ports`).

Constructed from a `SqlAlchemyUnitOfWork`, not a raw session: this is what
lets `get()` register the loaded aggregate with the Unit of Work
(`03-backend-architecture.md` §3.1's "no repository constructor takes a raw
engine", extended here to "no repository loads an aggregate the Unit of Work
doesn't know about" — otherwise `collect_events()` would miss it).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING, cast

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError

from lpg.application.common.errors import ConflictError
from lpg.domain.platform.feature_flag import FeatureFlagOverride
from lpg.domain.tenant.branch import Branch
from lpg.domain.tenant.cylinder_type import CylinderType
from lpg.domain.tenant.price_list import PriceListEntry
from lpg.domain.tenant.price_list_proposal import PriceListProposal
from lpg.domain.tenant.tenant import AgencyBusinessProfile, Tenant
from lpg.domain.tenant.tenant_configuration import TenantConfiguration
from lpg.domain.tenant.warehouse import Warehouse
from lpg.infrastructure.persistence.models.accounting import InvoiceLineModel
from lpg.infrastructure.persistence.models.audit_log import AuditLogModel
from lpg.infrastructure.persistence.models.compliance import (
    CylinderUnitModel,
    WeighmentRecordModel,
)
from lpg.infrastructure.persistence.models.cylinder_ledger import (
    CylinderBalanceModel,
    LedgerTransactionModel,
)
from lpg.infrastructure.persistence.models.inventory import (
    GoodsReceiptNoteModel,
    InventoryBalanceModel,
    InventoryTransactionModel,
    OmcReturnNoteModel,
    ReconciliationRecordModel,
    ReorderPolicyModel,
    VendorBillLineModel,
)
from lpg.infrastructure.persistence.models.order import OrderLineModel
from lpg.infrastructure.persistence.models.tenant import (
    BranchModel,
    CylinderTypeModel,
    FeatureFlagOverrideModel,
    PriceListModel,
    PriceListProposalModel,
    TenantConfigurationModel,
    TenantModel,
    WarehouseModel,
)

if TYPE_CHECKING:
    from collections.abc import Sequence
    from typing import Any

    from sqlalchemy import CursorResult

    from lpg.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork


def _business_profile_from_row(row: Any) -> AgencyBusinessProfile | None:
    """`None` until an admin first saves the profile — `legal_name` and
    `state_code` are both required by `AgencyBusinessProfile`, so a row
    missing either has never been set.
    """
    if not row.legal_name or not row.state_code:
        return None
    return AgencyBusinessProfile(
        legal_name=row.legal_name,
        gstin=row.gstin,
        address_line_1=row.address_line_1 or "",
        address_line_2=row.address_line_2,
        city=row.city or "",
        state_code=row.state_code,
        pincode=row.pincode or "",
        phone=row.phone,
    )


class SqlAlchemyTenantRepository:
    def __init__(self, unit_of_work: SqlAlchemyUnitOfWork) -> None:
        self._uow = unit_of_work

    async def get(self, tenant_id: uuid.UUID) -> Tenant | None:
        row = await self._uow.session.get(TenantModel, tenant_id)
        if row is None:
            return None

        tenant = Tenant(
            row.id,
            row.name,
            row.slug,
            status=row.status,
            subscription_plan=row.subscription_plan,
            primary_contact_email=row.primary_contact_email,
            country=row.country,
            business_profile=_business_profile_from_row(row),
            version=row.version,
        )
        self._uow.register_aggregate(tenant)
        return tenant

    async def get_by_slug(self, slug: str) -> Tenant | None:
        result = await self._uow.session.execute(
            select(TenantModel).where(TenantModel.slug == slug)
        )
        row = result.scalars().first()
        if row is None:
            return None

        tenant = Tenant(
            row.id,
            row.name,
            row.slug,
            status=row.status,
            subscription_plan=row.subscription_plan,
            primary_contact_email=row.primary_contact_email,
            country=row.country,
            business_profile=_business_profile_from_row(row),
            version=row.version,
        )
        self._uow.register_aggregate(tenant)
        return tenant

    async def add(self, tenant: Tenant) -> None:
        """Insert via `tenant.tenant_provision()` (a `SECURITY DEFINER`
        function — see migration `d5b9e3a7f1c4`), then write the audit row by
        hand: the audit hook only sees ORM changes, and a function call is
        invisible to it. The row is attributed to the acting Super Admin under
        the platform sentinel tenant, exactly like every other unscoped
        platform write.
        """
        context = self._uow.tenant_context
        try:
            await self._uow.session.execute(
                text(
                    "SELECT tenant.tenant_provision(:id, :name, :slug, :status, :plan, "
                    ":email, :country, :created_by)"
                ),
                {
                    "id": tenant.id,
                    "name": tenant.name,
                    "slug": tenant.slug,
                    "status": tenant.status,
                    "plan": tenant.subscription_plan,
                    "email": tenant.primary_contact_email,
                    "country": tenant.country,
                    "created_by": context.user_id,
                },
            )
        except IntegrityError as exc:
            if "uq_tenant_slug" in str(exc.orig):
                msg = f"Agency code '{tenant.slug}' is already in use."
                raise ConflictError(msg) from exc
            raise

        self._uow.session.add(
            AuditLogModel(
                tenant_id=context.tenant_id,
                actor_id=context.user_id,
                entity_name="tenant",
                entity_id=str(tenant.id),
                entity_display_name=tenant.name,
                action="create",
                performed_at=datetime.now(UTC),
                before_state=None,
                after_state={
                    "name": tenant.name,
                    "slug": tenant.slug,
                    "status": tenant.status,
                    "subscription_plan": tenant.subscription_plan,
                    "primary_contact_email": tenant.primary_contact_email,
                    "country": tenant.country,
                },
            )
        )
        self._uow.register_aggregate(tenant)

    async def save(self, tenant: Tenant) -> None:
        row = await self._uow.session.get(TenantModel, tenant.id)
        if row is None:
            msg = f"Cannot save tenant {tenant.id} — no matching row was loaded."
            raise LookupError(msg)

        row.name = tenant.name
        row.slug = tenant.slug
        row.status = tenant.status
        row.subscription_plan = tenant.subscription_plan
        row.primary_contact_email = tenant.primary_contact_email
        row.country = tenant.country
        profile = tenant.business_profile
        row.legal_name = profile.legal_name if profile else None
        row.gstin = profile.gstin if profile else None
        row.address_line_1 = profile.address_line_1 if profile else None
        row.address_line_2 = profile.address_line_2 if profile else None
        row.city = profile.city if profile else None
        row.state_code = profile.state_code if profile else None
        row.pincode = profile.pincode if profile else None
        row.phone = profile.phone if profile else None

    async def list_all(self) -> Sequence[Tenant]:
        """Every tenant, platform-wide — see `TenantRepository.list_all`'s
        own docstring for why this can never resolve through the ordinary
        RLS-scoped path. Reads through `tenant.tenant_list_all()`, a
        `SECURITY DEFINER` function that bypasses RLS regardless of
        whatever `app.current_tenant_id` this session happens to have set
        (migration `fdd3afde337c`) — not a raw `SELECT`, which under RLS
        would return at most the caller's own tenant.
        """
        result = await self._uow.session.execute(text("SELECT * FROM tenant.tenant_list_all()"))
        return [
            Tenant(
                row.id,
                row.name,
                row.slug,
                status=row.status,
                subscription_plan=row.subscription_plan,
                primary_contact_email=row.primary_contact_email,
                country=row.country,
                business_profile=_business_profile_from_row(row),
                version=row.version,
            )
            for row in result
        ]


class SqlAlchemyBranchRepository:
    """Implements `BranchRepository` (`lpg.application.tenant.ports`)."""

    def __init__(self, unit_of_work: SqlAlchemyUnitOfWork) -> None:
        self._uow = unit_of_work

    async def get(self, branch_id: uuid.UUID) -> Branch | None:
        row = await self._uow.session.get(BranchModel, branch_id)
        if row is None:
            return None

        branch = Branch(
            row.id,
            row.tenant_id,
            row.name,
            row.region,
            is_active=row.is_active,
            version=row.version,
        )
        self._uow.register_aggregate(branch)
        return branch

    async def list_for_tenant(self, tenant_id: uuid.UUID) -> Sequence[Branch]:
        # RLS already scopes this to the caller's own tenant; the explicit
        # filter is defense in depth, matching every other tenant-scoped
        # query in this codebase.
        result = await self._uow.session.execute(
            select(BranchModel)
            .where(BranchModel.tenant_id == tenant_id, BranchModel.is_deleted.is_(False))
            .order_by(BranchModel.name)
        )
        return [
            Branch(
                row.id,
                row.tenant_id,
                row.name,
                row.region,
                is_active=row.is_active,
                version=row.version,
            )
            for row in result.scalars()
        ]

    async def add(self, branch: Branch) -> None:
        self._uow.session.add(
            BranchModel(
                id=branch.id,
                tenant_id=branch.tenant_id,
                name=branch.name,
                region=branch.region,
                is_active=branch.is_active,
            )
        )
        self._uow.register_aggregate(branch)

    async def save(self, branch: Branch) -> None:
        row = await self._uow.session.get(BranchModel, branch.id)
        if row is None:
            msg = f"Cannot save branch {branch.id} — no matching row was loaded."
            raise LookupError(msg)

        row.name = branch.name
        row.region = branch.region
        row.is_active = branch.is_active


class SqlAlchemyWarehouseRepository:
    """Implements `WarehouseRepository` (`lpg.application.tenant.ports`)."""

    def __init__(self, unit_of_work: SqlAlchemyUnitOfWork) -> None:
        self._uow = unit_of_work

    async def get(self, warehouse_id: uuid.UUID) -> Warehouse | None:
        row = await self._uow.session.get(WarehouseModel, warehouse_id)
        if row is None:
            return None

        warehouse = Warehouse(
            row.id,
            row.tenant_id,
            row.branch_id,
            row.name,
            row.address_line,
            is_active=row.is_active,
            version=row.version,
        )
        self._uow.register_aggregate(warehouse)
        return warehouse

    async def list_for_tenant(self, tenant_id: uuid.UUID) -> Sequence[Warehouse]:
        result = await self._uow.session.execute(
            select(WarehouseModel)
            .where(WarehouseModel.tenant_id == tenant_id, WarehouseModel.is_deleted.is_(False))
            .order_by(WarehouseModel.name)
        )
        return [
            Warehouse(
                row.id,
                row.tenant_id,
                row.branch_id,
                row.name,
                row.address_line,
                is_active=row.is_active,
                version=row.version,
            )
            for row in result.scalars()
        ]

    async def add(self, warehouse: Warehouse) -> None:
        self._uow.session.add(
            WarehouseModel(
                id=warehouse.id,
                tenant_id=warehouse.tenant_id,
                branch_id=warehouse.branch_id,
                name=warehouse.name,
                address_line=warehouse.address_line,
                is_active=warehouse.is_active,
            )
        )
        self._uow.register_aggregate(warehouse)

    async def save(self, warehouse: Warehouse) -> None:
        row = await self._uow.session.get(WarehouseModel, warehouse.id)
        if row is None:
            msg = f"Cannot save warehouse {warehouse.id} — no matching row was loaded."
            raise LookupError(msg)

        row.name = warehouse.name
        row.address_line = warehouse.address_line
        row.is_active = warehouse.is_active


#: Every table that records a cylinder type, grouped as staff would name it.
#: A new table with a `cylinder_type_id` belongs here, or its type could be
#: deleted from under it (`test_every_reference_is_checked` guards this).
_CYLINDER_TYPE_REFERENCES: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("orders", (OrderLineModel,)),
    (
        "stock records",
        (
            InventoryBalanceModel,
            InventoryTransactionModel,
            GoodsReceiptNoteModel,
            ReconciliationRecordModel,
            OmcReturnNoteModel,
            ReorderPolicyModel,
        ),
    ),
    ("prices", (PriceListModel,)),
    ("OMC rate updates", (PriceListProposalModel,)),
    ("invoices", (InvoiceLineModel,)),
    ("the cylinder ledger", (CylinderBalanceModel, LedgerTransactionModel)),
    ("compliance records", (WeighmentRecordModel, CylinderUnitModel)),
    ("vendor bills", (VendorBillLineModel,)),
)


class SqlAlchemyCylinderTypeRepository:
    """Implements `CylinderTypeRepository` (`lpg.application.tenant.ports`)."""

    def __init__(self, unit_of_work: SqlAlchemyUnitOfWork) -> None:
        self._uow = unit_of_work

    async def get(self, cylinder_type_id: uuid.UUID) -> CylinderType | None:
        row = await self._uow.session.get(CylinderTypeModel, cylinder_type_id)
        if row is None or row.is_deleted:
            return None

        cylinder_type = CylinderType(
            row.id,
            row.tenant_id,
            row.name,
            row.weight_kg,
            is_active=row.is_active,
            hsn_code=row.hsn_code,
            gst_rate_percent=row.gst_rate_percent,
            version=row.version,
        )
        self._uow.register_aggregate(cylinder_type)
        return cylinder_type

    async def list_for_tenant(self, tenant_id: uuid.UUID) -> Sequence[CylinderType]:
        result = await self._uow.session.execute(
            select(CylinderTypeModel)
            .where(
                CylinderTypeModel.tenant_id == tenant_id, CylinderTypeModel.is_deleted.is_(False)
            )
            .order_by(CylinderTypeModel.name)
        )
        return [
            CylinderType(
                row.id,
                row.tenant_id,
                row.name,
                row.weight_kg,
                is_active=row.is_active,
                hsn_code=row.hsn_code,
                gst_rate_percent=row.gst_rate_percent,
                version=row.version,
            )
            for row in result.scalars()
        ]

    async def add(self, cylinder_type: CylinderType) -> None:
        self._uow.session.add(
            CylinderTypeModel(
                id=cylinder_type.id,
                tenant_id=cylinder_type.tenant_id,
                name=cylinder_type.name,
                weight_kg=cylinder_type.weight_kg,
                is_active=cylinder_type.is_active,
                hsn_code=cylinder_type.hsn_code,
                gst_rate_percent=cylinder_type.gst_rate_percent,
            )
        )
        self._uow.register_aggregate(cylinder_type)

    async def save(self, cylinder_type: CylinderType) -> None:
        row = await self._uow.session.get(CylinderTypeModel, cylinder_type.id)
        if row is None:
            msg = f"Cannot save cylinder type {cylinder_type.id} — no matching row was loaded."
            raise LookupError(msg)

        row.name = cylinder_type.name
        row.weight_kg = cylinder_type.weight_kg
        row.is_active = cylinder_type.is_active
        row.hsn_code = cylinder_type.hsn_code
        row.gst_rate_percent = cylinder_type.gst_rate_percent

    async def used_in(self, cylinder_type_id: uuid.UUID) -> Sequence[str]:
        found = []
        for label, models in _CYLINDER_TYPE_REFERENCES:
            for model in models:
                query = select(
                    select(model.cylinder_type_id)
                    .where(model.cylinder_type_id == cylinder_type_id)
                    .exists()
                )
                if await self._uow.session.scalar(query):
                    found.append(label)
                    break
        return found

    async def delete(self, cylinder_type: CylinderType) -> None:
        """A soft delete: the app role has no `DELETE` on this table."""
        row = await self._uow.session.get(CylinderTypeModel, cylinder_type.id)
        if row is None:
            msg = f"Cannot delete cylinder type {cylinder_type.id} — no matching row was loaded."
            raise LookupError(msg)

        row.is_deleted = True
        row.deleted_at = datetime.now(UTC)
        row.deleted_by = self._uow.tenant_context.user_id
        self._uow.register_aggregate(cylinder_type)


class SqlAlchemyTenantConfigurationRepository:
    """Implements `TenantConfigurationRepository`
    (`lpg.application.tenant.ports`). Append-only — no `get`/`save`.
    """

    def __init__(self, unit_of_work: SqlAlchemyUnitOfWork) -> None:
        self._uow = unit_of_work

    async def list_for_tenant_and_key(
        self, tenant_id: uuid.UUID, config_key: str
    ) -> Sequence[TenantConfiguration]:
        result = await self._uow.session.execute(
            select(TenantConfigurationModel).where(
                TenantConfigurationModel.tenant_id == tenant_id,
                TenantConfigurationModel.config_key == config_key,
            )
        )
        return [
            TenantConfiguration(
                row.id, row.tenant_id, row.config_key, row.config_value, row.effective_from
            )
            for row in result.scalars()
        ]

    async def list_for_tenant(self, tenant_id: uuid.UUID) -> Sequence[TenantConfiguration]:
        result = await self._uow.session.execute(
            select(TenantConfigurationModel)
            .where(TenantConfigurationModel.tenant_id == tenant_id)
            .order_by(TenantConfigurationModel.config_key, TenantConfigurationModel.effective_from)
        )
        return [
            TenantConfiguration(
                row.id, row.tenant_id, row.config_key, row.config_value, row.effective_from
            )
            for row in result.scalars()
        ]

    async def add(self, config: TenantConfiguration) -> None:
        self._uow.session.add(
            TenantConfigurationModel(
                id=config.id,
                tenant_id=config.tenant_id,
                config_key=config.config_key,
                config_value=config.config_value,
                effective_from=config.effective_from,
            )
        )
        self._uow.register_aggregate(config)


class SqlAlchemyPriceListRepository:
    """Implements `PriceListRepository` (`lpg.application.tenant.ports`).
    Append-only — no `get`/`save`.
    """

    def __init__(self, unit_of_work: SqlAlchemyUnitOfWork) -> None:
        self._uow = unit_of_work

    async def list_for_tenant_and_cylinder_type(
        self, tenant_id: uuid.UUID, cylinder_type_id: uuid.UUID, customer_type: str
    ) -> Sequence[PriceListEntry]:
        result = await self._uow.session.execute(
            select(PriceListModel).where(
                PriceListModel.tenant_id == tenant_id,
                PriceListModel.cylinder_type_id == cylinder_type_id,
                PriceListModel.customer_type == customer_type,
            )
        )
        return [self._to_domain(row) for row in result.scalars()]

    async def list_for_tenant(self, tenant_id: uuid.UUID) -> Sequence[PriceListEntry]:
        result = await self._uow.session.execute(
            select(PriceListModel)
            .where(PriceListModel.tenant_id == tenant_id)
            .order_by(PriceListModel.effective_from)
        )
        return [self._to_domain(row) for row in result.scalars()]

    async def add(self, entry: PriceListEntry) -> None:
        self._uow.session.add(
            PriceListModel(
                id=entry.id,
                tenant_id=entry.tenant_id,
                cylinder_type_id=entry.cylinder_type_id,
                customer_type=entry.customer_type,
                branch_id=entry.branch_id,
                price=entry.price,
                effective_from=entry.effective_from,
            )
        )
        self._uow.register_aggregate(entry)

    @staticmethod
    def _to_domain(row: PriceListModel) -> PriceListEntry:
        return PriceListEntry(
            row.id,
            row.tenant_id,
            row.cylinder_type_id,
            row.customer_type,
            row.price,
            row.effective_from,
            branch_id=row.branch_id,
        )


class SqlAlchemyPriceListProposalRepository:
    """Implements `PriceListProposalRepository`
    (`lpg.application.tenant.ports`). A real review queue, unlike
    `SqlAlchemyPriceListRepository` — `save()` updates a proposal's
    `status`/`reviewed_by`/`reviewed_at` in place.
    """

    def __init__(self, unit_of_work: SqlAlchemyUnitOfWork) -> None:
        self._uow = unit_of_work

    def next_id(self) -> uuid.UUID:
        return uuid.uuid4()

    async def add_ignoring_conflicts(self, proposals: list[PriceListProposal]) -> int:
        if not proposals:
            return 0
        stmt = pg_insert(PriceListProposalModel).values(
            [
                {
                    "id": p.id,
                    "tenant_id": p.tenant_id,
                    "cylinder_type_id": p.cylinder_type_id,
                    "customer_type": p.customer_type,
                    "branch_id": p.branch_id,
                    "proposed_price": p.proposed_price,
                    "effective_from": p.effective_from,
                    "source_url": p.source_url,
                    "status": p.status,
                    "fetched_at": p.fetched_at,
                }
                for p in proposals
            ]
        )
        stmt = stmt.on_conflict_do_nothing(constraint="uq_price_list_proposal_dimension_effective")
        result = cast("CursorResult[Any]", await self._uow.session.execute(stmt))
        return result.rowcount or 0

    async def get(self, proposal_id: uuid.UUID) -> PriceListProposal | None:
        row = await self._uow.session.get(PriceListProposalModel, proposal_id)
        if row is None:
            return None
        proposal = self._to_domain(row)
        self._uow.register_aggregate(proposal)
        return proposal

    async def list_pending_for_tenant(self, tenant_id: uuid.UUID) -> Sequence[PriceListProposal]:
        result = await self._uow.session.execute(
            select(PriceListProposalModel)
            .where(
                PriceListProposalModel.tenant_id == tenant_id,
                PriceListProposalModel.status == "pending",
            )
            .order_by(PriceListProposalModel.effective_from)
        )
        return [self._to_domain(row) for row in result.scalars()]

    async def save(self, proposal: PriceListProposal) -> None:
        row = await self._uow.session.get(PriceListProposalModel, proposal.id)
        if row is None:
            msg = f"Cannot save price list proposal {proposal.id} — no matching row was loaded."
            raise LookupError(msg)

        row.status = proposal.status
        row.reviewed_by = proposal.reviewed_by
        row.reviewed_at = proposal.reviewed_at

    @staticmethod
    def _to_domain(row: PriceListProposalModel) -> PriceListProposal:
        return PriceListProposal(
            row.id,
            row.tenant_id,
            row.cylinder_type_id,
            row.customer_type,
            row.proposed_price,
            row.effective_from,
            row.source_url,
            row.fetched_at,
            branch_id=row.branch_id,
            status=row.status,
            reviewed_by=row.reviewed_by,
            reviewed_at=row.reviewed_at,
        )


class SqlAlchemyFeatureFlagOverrideRepository:
    """Implements `FeatureFlagOverrideRepository`
    (`lpg.application.platform.ports`). Lives here, not
    `repositories/platform.py`, for the same persistence-schema-boundary
    reason `FeatureFlagOverrideModel` does (see that model's docstring).
    """

    def __init__(self, unit_of_work: SqlAlchemyUnitOfWork) -> None:
        self._uow = unit_of_work

    async def get_for_tenant_and_flag(
        self, tenant_id: uuid.UUID, flag_key: str
    ) -> FeatureFlagOverride | None:
        result = await self._uow.session.execute(
            select(FeatureFlagOverrideModel).where(
                FeatureFlagOverrideModel.tenant_id == tenant_id,
                FeatureFlagOverrideModel.flag_key == flag_key,
            )
        )
        row = result.scalars().first()
        if row is None:
            return None

        override = self._to_domain(row)
        self._uow.register_aggregate(override)
        return override

    async def list_for_tenant(self, tenant_id: uuid.UUID) -> Sequence[FeatureFlagOverride]:
        result = await self._uow.session.execute(
            select(FeatureFlagOverrideModel).where(FeatureFlagOverrideModel.tenant_id == tenant_id)
        )
        return [self._to_domain(row) for row in result.scalars()]

    async def add(self, override: FeatureFlagOverride) -> None:
        self._uow.session.add(
            FeatureFlagOverrideModel(
                id=override.id,
                tenant_id=override.tenant_id,
                flag_key=override.flag_key,
                is_enabled=override.is_enabled,
            )
        )
        self._uow.register_aggregate(override)

    async def save(self, override: FeatureFlagOverride) -> None:
        row = await self._uow.session.get(FeatureFlagOverrideModel, override.id)
        if row is None:
            msg = f"Cannot save feature flag override {override.id} — no matching row was loaded."
            raise LookupError(msg)

        row.is_enabled = override.is_enabled

    @staticmethod
    def _to_domain(row: FeatureFlagOverrideModel) -> FeatureFlagOverride:
        return FeatureFlagOverride(
            row.id, row.tenant_id, row.flag_key, is_enabled=row.is_enabled, version=row.version
        )
