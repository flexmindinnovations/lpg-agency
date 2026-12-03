"""Administration endpoints (Phase 7) — tenant self-service/branch/warehouse/
cylinder-type/tenant-configuration/price-list/feature-flag tenant-overrides/
license tenant self-service/staff-users/audit-log.

Mounted under `/admin`. Gated by `require_permission("tenant:configure")`
for master-data CRUD, `require_permission("users:manage")` for staff
management, `require_permission("feature_flags:manage_tenant")` for tenant
flag overrides, `require_permission("license:manage_tenant")` for license
activation/linked-device self-service, and `require_permission("audit:
read")` for the audit log.

**Platform-tier management (super_admin only, live-checked) lives in
`routers/platform.py`, not here** — issuing/revoking/listing licenses
across every tenant, managing plan tiers/device caps/feature overrides,
creating and managing platform feature flags, and agency (tenant)
suspend/reactivate/close. Those routes need a `PlatformPrincipal`
(`application/platform/principal.py`, a verified `super_admin` session with
no `tenant_id`), which every dependency in this file structurally cannot
provide — see `dependencies/platform.py`'s own docstring for why they're a
genuinely separate dependency chain, not just a different permission code
on the same one.

**Every type used inside `Annotated[X, Depends(...)]` below is a real
import, never `TYPE_CHECKING`-guarded** — see `api/v1/routers/auth.py`'s
module docstring for the FastAPI footgun this avoids.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from lpg.api.v1.dependencies.admin import (
    get_audit_log_repository,
    get_audit_trail,
    get_branch_repository,
    get_cylinder_type_repository,
    get_feature_flag_override_repository,
    get_feature_flag_repository,
    get_price_list_proposal_repository,
    get_price_list_repository,
    get_staff_user_repository,
    get_tenant_configuration_repository,
    get_tenant_repository,
    get_warehouse_repository,
)
from lpg.api.v1.dependencies.delivery import get_driver_repository, get_vehicle_repository
from lpg.api.v1.dependencies.device import get_device_control_mode_reader
from lpg.api.v1.dependencies.identity import (
    get_current_principal,
    get_email_sender,
    get_password_reset_token_repository,
    get_permission_repository,
    get_refresh_token_repository,
    get_token_hasher,
    require_permission,
)
from lpg.api.v1.dependencies.license import (
    get_license_repository,
    get_license_status_checker,
    get_module_setting_repository,
)
from lpg.api.v1.dependencies.unit_of_work import get_unit_of_work
from lpg.api.v1.schemas.admin import (
    AgencyBusinessProfileResponse,
    AuditLogEntryResponse,
    AuditLogPageResponse,
    BranchResponse,
    ClassifyCylinderTypeForGstRequest,
    CreateBranchRequest,
    CreateCylinderTypeRequest,
    CreateWarehouseRequest,
    CylinderSizeResponse,
    CylinderTypeResponse,
    CylinderTypeUsageResponse,
    FeatureFlagEnabledResponse,
    FeatureFlagOverrideResponse,
    FeatureFlagSummaryResponse,
    GstStateResponse,
    InviteStaffUserRequest,
    PriceListEntryResponse,
    PriceListProposalListResponse,
    PriceListProposalResponse,
    ReassignRoleRequest,
    RelocateWarehouseRequest,
    RenameBranchRequest,
    RenameTenantRequest,
    RenameWarehouseRequest,
    ReviewPriceListProposalRequest,
    SetBranchActiveRequest,
    SetBranchRegionRequest,
    SetCylinderTypeActiveRequest,
    SetFeatureFlagOverrideRequest,
    SetPriceRequest,
    SetTenantConfigurationRequest,
    SetupProgressResponse,
    SetWarehouseActiveRequest,
    StaffUserResponse,
    TenantConfigurationResponse,
    TenantResponse,
    UpdateAgencyBusinessProfileRequest,
    UpdateCylinderTypeRequest,
    UpdateStaffUserPermissionsRequest,
    WarehouseResponse,
)
from lpg.api.v1.schemas.license import (
    ActivateLicenseRequest,
    LicenseResponse,
    LicenseStatusResponse,
    ModuleResponse,
)
from lpg.application.audit.list_audit_log import ListAuditLogQuery, ListAuditLogUseCase
from lpg.application.audit.ports import AuditLogRepository, AuditTrail
from lpg.application.common.errors import NotFoundError
from lpg.application.common.ports import UnitOfWork
from lpg.application.delivery.ports import DriverRepository, VehicleRepository
from lpg.application.identity.ports import (
    AuthenticatedPrincipal,
    EmailSender,
    PasswordResetTokenRepository,
    PermissionRepository,
    RefreshTokenRepository,
    StaffUserRepository,
    TokenHasher,
)
from lpg.application.identity.staff_user import (
    DeactivateStaffUserCommand,
    DeactivateStaffUserUseCase,
    GetStaffUserPermissionsQuery,
    GetStaffUserPermissionsUseCase,
    InviteStaffUserCommand,
    InviteStaffUserUseCase,
    ListPermissionsQuery,
    ListPermissionsUseCase,
    ListStaffUsersQuery,
    ListStaffUsersUseCase,
    ReactivateStaffUserCommand,
    ReactivateStaffUserUseCase,
    ReassignRoleCommand,
    ReassignRoleUseCase,
    UpdateStaffUserPermissionsCommand,
    UpdateStaffUserPermissionsUseCase,
)
from lpg.application.license.activate_license import (
    ActivateLicenseCommand,
    ActivateLicenseUseCase,
)
from lpg.application.license.license_status import (
    GetLicenseStatusQuery,
    GetLicenseStatusUseCase,
)
from lpg.application.license.module_access import ListModulesUseCase
from lpg.application.license.ports import (
    DeviceControlModeReader,
    LicenseRepository,
    LicenseStatusChecker,
    TenantModuleSettingRepository,
)
from lpg.application.platform.feature_flag import (
    IsFeatureFlagEnabledQuery,
    IsFeatureFlagEnabledUseCase,
    ListFeatureFlagsQuery,
    ListFeatureFlagsUseCase,
    SetTenantFeatureFlagOverrideCommand,
    SetTenantFeatureFlagOverrideUseCase,
)
from lpg.application.platform.ports import FeatureFlagOverrideRepository, FeatureFlagRepository
from lpg.application.tenant.branch import (
    CreateBranchCommand,
    CreateBranchUseCase,
    ListBranchesQuery,
    ListBranchesUseCase,
    RenameBranchCommand,
    RenameBranchUseCase,
    SetBranchActiveCommand,
    SetBranchActiveUseCase,
    SetBranchRegionCommand,
    SetBranchRegionUseCase,
)
from lpg.application.tenant.business_profile import (
    UpdateAgencyBusinessProfileCommand,
    UpdateAgencyBusinessProfileUseCase,
)
from lpg.application.tenant.cylinder_type import (
    ClassifyCylinderTypeForGstCommand,
    ClassifyCylinderTypeForGstUseCase,
    CreateCylinderTypeCommand,
    CreateCylinderTypeUseCase,
    DeleteCylinderTypeCommand,
    DeleteCylinderTypeUseCase,
    GetCylinderTypeUsageQuery,
    GetCylinderTypeUsageUseCase,
    ListCylinderTypesQuery,
    ListCylinderTypesUseCase,
    SetCylinderTypeActiveCommand,
    SetCylinderTypeActiveUseCase,
    UpdateCylinderTypeCommand,
    UpdateCylinderTypeUseCase,
)
from lpg.application.tenant.ports import (
    BranchRepository,
    CylinderTypeRepository,
    PriceListProposalRepository,
    PriceListRepository,
    TenantConfigurationRepository,
    TenantRepository,
    WarehouseRepository,
)
from lpg.application.tenant.price_list import (
    GetEffectivePriceQuery,
    GetEffectivePriceUseCase,
    ListPricesQuery,
    ListPricesUseCase,
    SetPriceCommand,
    SetPriceUseCase,
)
from lpg.application.tenant.price_list_proposal import (
    AcceptPriceListProposalCommand,
    AcceptPriceListProposalUseCase,
    ListPendingPriceListProposalsQuery,
    ListPendingPriceListProposalsUseCase,
    RejectPriceListProposalCommand,
    RejectPriceListProposalUseCase,
)
from lpg.application.tenant.rename_tenant import RenameTenantCommand, RenameTenantUseCase
from lpg.application.tenant.setup_progress import GetSetupProgressQuery, GetSetupProgressUseCase
from lpg.application.tenant.tenant_configuration import (
    GetEffectiveTenantConfigurationQuery,
    GetEffectiveTenantConfigurationUseCase,
    ListTenantConfigurationQuery,
    ListTenantConfigurationUseCase,
    SetTenantConfigurationCommand,
    SetTenantConfigurationUseCase,
)
from lpg.application.tenant.warehouse import (
    CreateWarehouseCommand,
    CreateWarehouseUseCase,
    ListWarehousesQuery,
    ListWarehousesUseCase,
    RelocateWarehouseCommand,
    RelocateWarehouseUseCase,
    RenameWarehouseCommand,
    RenameWarehouseUseCase,
    SetWarehouseActiveCommand,
    SetWarehouseActiveUseCase,
)
from lpg.config.settings import Settings, get_settings
from lpg.domain.common.gst import GST_STATE_CODES
from lpg.domain.license.device_control import DEVICE_CONTROL_CONFIG_KEY
from lpg.domain.license.license import License
from lpg.domain.tenant.cylinder_catalog import CYLINDER_SIZES
from lpg.domain.tenant.cylinder_type import CylinderType
from lpg.domain.tenant.price_list_proposal import PriceListProposal
from lpg.domain.tenant.tenant import Tenant

router = APIRouter(prefix="/admin", tags=["Administration"])


# -- Tenant -------------------------------------------------------------------


def _tenant_to_response(tenant: Tenant) -> TenantResponse:
    profile = tenant.business_profile
    return TenantResponse(
        id=str(tenant.id),
        name=tenant.name,
        slug=tenant.slug,
        status=tenant.status,
        subscription_plan=tenant.subscription_plan,
        primary_contact_email=tenant.primary_contact_email,
        country=tenant.country,
        business_profile=(
            AgencyBusinessProfileResponse(
                legal_name=profile.legal_name,
                gstin=profile.gstin,
                address_line_1=profile.address_line_1,
                address_line_2=profile.address_line_2,
                city=profile.city,
                state_code=profile.state_code,
                state_name=profile.state_name,
                pincode=profile.pincode,
                phone=profile.phone,
            )
            if profile is not None
            else None
        ),
    )


@router.get("/tenant", response_model=TenantResponse, summary="The current tenant")
async def get_tenant(
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("tenant:read"))],
    repository: Annotated[TenantRepository, Depends(get_tenant_repository)],
) -> TenantResponse:
    tenant = await repository.get(principal.tenant_id)
    if tenant is None:
        msg = f"No tenant visible with id {principal.tenant_id}."
        raise NotFoundError(msg, tenant_id=str(principal.tenant_id))
    return _tenant_to_response(tenant)


@router.patch("/tenant/rename", response_model=TenantResponse, summary="Rename the current tenant")
async def rename_tenant(
    body: RenameTenantRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("tenant:configure"))],
    repository: Annotated[TenantRepository, Depends(get_tenant_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> TenantResponse:
    use_case = RenameTenantUseCase(repository, unit_of_work)
    await use_case.execute(RenameTenantCommand(tenant_id=principal.tenant_id, new_name=body.name))
    tenant = await repository.get(principal.tenant_id)
    assert tenant is not None
    return _tenant_to_response(tenant)


@router.put(
    "/tenant/business-profile",
    response_model=TenantResponse,
    summary="Set the agency's GST business profile (legal name, address, GSTIN)",
)
async def update_business_profile(
    body: UpdateAgencyBusinessProfileRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("tenant:configure"))],
    repository: Annotated[TenantRepository, Depends(get_tenant_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> TenantResponse:
    """What every tax invoice prints as the supplier (CGST Rules, rule 46).
    `state_code` also decides CGST+SGST versus IGST. The GSTIN is validated
    (format, state code, check digit) and must belong to the same state.
    """
    use_case = UpdateAgencyBusinessProfileUseCase(repository, unit_of_work)
    tenant = await use_case.execute(
        UpdateAgencyBusinessProfileCommand(
            tenant_id=principal.tenant_id,
            legal_name=body.legal_name,
            gstin=body.gstin,
            address_line_1=body.address_line_1,
            address_line_2=body.address_line_2,
            city=body.city,
            state_code=body.state_code,
            pincode=body.pincode,
            phone=body.phone,
        )
    )
    return _tenant_to_response(tenant)


@router.get(
    "/gst-states",
    response_model=list[GstStateResponse],
    summary="GST state and union-territory codes",
)
async def list_gst_states(
    _principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
) -> list[GstStateResponse]:
    return [GstStateResponse(code=code, name=name) for code, name in GST_STATE_CODES.items()]


# -- Modules ------------------------------------------------------------------------


@router.get(
    "/modules",
    response_model=list[ModuleResponse],
    summary="The agency's switchable modules and whether each is on",
)
async def list_my_modules(
    _principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    repository: Annotated[TenantModuleSettingRepository, Depends(get_module_setting_repository)],
) -> list[ModuleResponse]:
    modules = await ListModulesUseCase(repository).execute()
    return [
        ModuleResponse(
            key=m.key,
            label=m.label,
            description=m.description,
            group=m.group,
            requires=list(m.requires),
            enabled=m.enabled,
            on_for_new_agency=m.on_for_new_agency,
        )
        for m in modules
    ]


# -- Setup checklist ----------------------------------------------------------------


@router.get(
    "/setup-progress",
    response_model=SetupProgressResponse,
    summary="New-agency setup checklist",
    description="Whether the agency has a branch, warehouse, cylinder types, prices, a GST "
    "rate, staff, drivers and vehicles - for the checklist on Home (DA-32).",
)
async def get_setup_progress(
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("tenant:configure"))],
    branches: Annotated[BranchRepository, Depends(get_branch_repository)],
    warehouses: Annotated[WarehouseRepository, Depends(get_warehouse_repository)],
    cylinder_types: Annotated[CylinderTypeRepository, Depends(get_cylinder_type_repository)],
    prices: Annotated[PriceListRepository, Depends(get_price_list_repository)],
    configuration: Annotated[
        TenantConfigurationRepository, Depends(get_tenant_configuration_repository)
    ],
    staff: Annotated[StaffUserRepository, Depends(get_staff_user_repository)],
    drivers: Annotated[DriverRepository, Depends(get_driver_repository)],
    vehicles: Annotated[VehicleRepository, Depends(get_vehicle_repository)],
) -> SetupProgressResponse:
    progress = await GetSetupProgressUseCase(
        branches=branches,
        warehouses=warehouses,
        cylinder_types=cylinder_types,
        prices=prices,
        configuration=configuration,
        staff=staff,
        drivers=drivers,
        vehicles=vehicles,
    ).execute(GetSetupProgressQuery(tenant_id=principal.tenant_id))
    return SetupProgressResponse(steps=progress.done, complete=progress.complete)


# -- Branches -------------------------------------------------------------------


@router.get("/branches", response_model=list[BranchResponse], summary="List branches")
async def list_branches(
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    repository: Annotated[BranchRepository, Depends(get_branch_repository)],
) -> list[BranchResponse]:
    use_case = ListBranchesUseCase(repository)
    branches = await use_case.execute(ListBranchesQuery(tenant_id=principal.tenant_id))
    return [
        BranchResponse(id=str(b.id), name=b.name, region=b.region, is_active=b.is_active)
        for b in branches
    ]


@router.post("/branches", response_model=BranchResponse, status_code=201, summary="Create a branch")
async def create_branch(
    body: CreateBranchRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("tenant:configure"))],
    repository: Annotated[BranchRepository, Depends(get_branch_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> BranchResponse:
    use_case = CreateBranchUseCase(repository, unit_of_work)
    branch = await use_case.execute(
        CreateBranchCommand(tenant_id=principal.tenant_id, name=body.name, region=body.region)
    )
    return BranchResponse(
        id=str(branch.id), name=branch.name, region=branch.region, is_active=branch.is_active
    )


@router.patch("/branches/{branch_id}/rename", status_code=204, summary="Rename a branch")
async def rename_branch(
    branch_id: uuid.UUID,
    body: RenameBranchRequest,
    _principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("tenant:configure"))],
    repository: Annotated[BranchRepository, Depends(get_branch_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> None:
    use_case = RenameBranchUseCase(repository, unit_of_work)
    await use_case.execute(RenameBranchCommand(branch_id=branch_id, new_name=body.name))


@router.patch("/branches/{branch_id}/region", status_code=204, summary="Set a branch's region")
async def set_branch_region(
    branch_id: uuid.UUID,
    body: SetBranchRegionRequest,
    _principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("tenant:configure"))],
    repository: Annotated[BranchRepository, Depends(get_branch_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> None:
    use_case = SetBranchRegionUseCase(repository, unit_of_work)
    await use_case.execute(SetBranchRegionCommand(branch_id=branch_id, region=body.region))


@router.patch(
    "/branches/{branch_id}/active",
    status_code=204,
    summary="Activate or deactivate a branch",
)
async def set_branch_active(
    branch_id: uuid.UUID,
    body: SetBranchActiveRequest,
    _principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("tenant:configure"))],
    repository: Annotated[BranchRepository, Depends(get_branch_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> None:
    use_case = SetBranchActiveUseCase(repository, unit_of_work)
    await use_case.execute(SetBranchActiveCommand(branch_id=branch_id, is_active=body.is_active))


# -- Warehouses -----------------------------------------------------------------


@router.get("/warehouses", response_model=list[WarehouseResponse], summary="List warehouses")
async def list_warehouses(
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    repository: Annotated[WarehouseRepository, Depends(get_warehouse_repository)],
) -> list[WarehouseResponse]:
    use_case = ListWarehousesUseCase(repository)
    warehouses = await use_case.execute(ListWarehousesQuery(tenant_id=principal.tenant_id))
    return [
        WarehouseResponse(
            id=str(w.id),
            branch_id=str(w.branch_id),
            name=w.name,
            address_line=w.address_line,
            is_active=w.is_active,
        )
        for w in warehouses
    ]


@router.post(
    "/warehouses", response_model=WarehouseResponse, status_code=201, summary="Create a warehouse"
)
async def create_warehouse(
    body: CreateWarehouseRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("tenant:configure"))],
    repository: Annotated[WarehouseRepository, Depends(get_warehouse_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> WarehouseResponse:
    use_case = CreateWarehouseUseCase(repository, unit_of_work)
    warehouse = await use_case.execute(
        CreateWarehouseCommand(
            tenant_id=principal.tenant_id,
            branch_id=uuid.UUID(body.branch_id),
            name=body.name,
            address_line=body.address_line,
        )
    )
    return WarehouseResponse(
        id=str(warehouse.id),
        branch_id=str(warehouse.branch_id),
        name=warehouse.name,
        address_line=warehouse.address_line,
        is_active=warehouse.is_active,
    )


@router.patch("/warehouses/{warehouse_id}/rename", status_code=204, summary="Rename a warehouse")
async def rename_warehouse(
    warehouse_id: uuid.UUID,
    body: RenameWarehouseRequest,
    _principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("tenant:configure"))],
    repository: Annotated[WarehouseRepository, Depends(get_warehouse_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> None:
    use_case = RenameWarehouseUseCase(repository, unit_of_work)
    await use_case.execute(RenameWarehouseCommand(warehouse_id=warehouse_id, new_name=body.name))


@router.patch(
    "/warehouses/{warehouse_id}/relocate", status_code=204, summary="Relocate a warehouse"
)
async def relocate_warehouse(
    warehouse_id: uuid.UUID,
    body: RelocateWarehouseRequest,
    _principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("tenant:configure"))],
    repository: Annotated[WarehouseRepository, Depends(get_warehouse_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> None:
    use_case = RelocateWarehouseUseCase(repository, unit_of_work)
    await use_case.execute(
        RelocateWarehouseCommand(warehouse_id=warehouse_id, new_address_line=body.address_line)
    )


@router.patch(
    "/warehouses/{warehouse_id}/active",
    status_code=204,
    summary="Activate or deactivate a warehouse",
)
async def set_warehouse_active(
    warehouse_id: uuid.UUID,
    body: SetWarehouseActiveRequest,
    _principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("tenant:configure"))],
    repository: Annotated[WarehouseRepository, Depends(get_warehouse_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> None:
    use_case = SetWarehouseActiveUseCase(repository, unit_of_work)
    await use_case.execute(
        SetWarehouseActiveCommand(warehouse_id=warehouse_id, is_active=body.is_active)
    )


# -- Cylinder Types -------------------------------------------------------------


def _cylinder_type_to_response(cylinder_type: CylinderType) -> CylinderTypeResponse:
    return CylinderTypeResponse(
        id=str(cylinder_type.id),
        name=cylinder_type.name,
        weight_kg=cylinder_type.weight_kg,
        is_active=cylinder_type.is_active,
        size_code=cylinder_type.size.code if cylinder_type.size else None,
        category=cylinder_type.size.category if cylinder_type.size else None,
        hsn_code=cylinder_type.hsn_code,
        gst_rate_percent=cylinder_type.gst_rate_percent,
    )


@router.get(
    "/cylinder-sizes",
    response_model=list[CylinderSizeResponse],
    dependencies=[Depends(require_permission("tenant:configure"))],
    summary="List the standard cylinder sizes",
)
async def list_cylinder_sizes() -> list[CylinderSizeResponse]:
    return [
        CylinderSizeResponse(
            code=size.code, name=size.name, category=size.category, weight_kg=size.weight_kg
        )
        for size in CYLINDER_SIZES
    ]


@router.get(
    "/cylinder-types", response_model=list[CylinderTypeResponse], summary="List cylinder types"
)
async def list_cylinder_types(
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    repository: Annotated[CylinderTypeRepository, Depends(get_cylinder_type_repository)],
) -> list[CylinderTypeResponse]:
    use_case = ListCylinderTypesUseCase(repository)
    cylinder_types = await use_case.execute(ListCylinderTypesQuery(tenant_id=principal.tenant_id))
    return [_cylinder_type_to_response(c) for c in cylinder_types]


@router.post(
    "/cylinder-types",
    response_model=CylinderTypeResponse,
    status_code=201,
    summary="Create a cylinder type",
)
async def create_cylinder_type(
    body: CreateCylinderTypeRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("tenant:configure"))],
    repository: Annotated[CylinderTypeRepository, Depends(get_cylinder_type_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> CylinderTypeResponse:
    use_case = CreateCylinderTypeUseCase(repository, unit_of_work)
    cylinder_type = await use_case.execute(
        CreateCylinderTypeCommand(
            tenant_id=principal.tenant_id,
            size_code=body.size_code,
            hsn_code=body.hsn_code,
            gst_rate_percent=body.gst_rate_percent,
        )
    )
    return _cylinder_type_to_response(cylinder_type)


@router.patch(
    "/cylinder-types/{cylinder_type_id}",
    response_model=CylinderTypeResponse,
    summary="Change a cylinder type's size and GST details",
)
async def update_cylinder_type(
    cylinder_type_id: uuid.UUID,
    body: UpdateCylinderTypeRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("tenant:configure"))],
    repository: Annotated[CylinderTypeRepository, Depends(get_cylinder_type_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> CylinderTypeResponse:
    """The size can change only while nothing refers to the type, except
    that an older off-list record may take a list size of the same weight.
    """
    use_case = UpdateCylinderTypeUseCase(repository, unit_of_work)
    cylinder_type = await use_case.execute(
        UpdateCylinderTypeCommand(
            tenant_id=principal.tenant_id,
            cylinder_type_id=cylinder_type_id,
            size_code=body.size_code,
            hsn_code=body.hsn_code,
            gst_rate_percent=body.gst_rate_percent,
        )
    )
    return _cylinder_type_to_response(cylinder_type)


@router.get(
    "/cylinder-types/{cylinder_type_id}/usage",
    response_model=CylinderTypeUsageResponse,
    summary="What refers to a cylinder type, and which sizes it can change to",
)
async def get_cylinder_type_usage(
    cylinder_type_id: uuid.UUID,
    _principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("tenant:configure"))],
    repository: Annotated[CylinderTypeRepository, Depends(get_cylinder_type_repository)],
) -> CylinderTypeUsageResponse:
    usage = await GetCylinderTypeUsageUseCase(repository).execute(
        GetCylinderTypeUsageQuery(cylinder_type_id=cylinder_type_id)
    )
    return CylinderTypeUsageResponse(
        used_in=list(usage.used_in),
        delete_blocked_by=list(usage.delete_blocked_by),
        allowed_size_codes=list(usage.allowed_size_codes),
    )


@router.delete(
    "/cylinder-types/{cylinder_type_id}",
    status_code=204,
    summary="Delete a cylinder type that nothing refers to",
)
async def delete_cylinder_type(
    cylinder_type_id: uuid.UUID,
    _principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("tenant:configure"))],
    repository: Annotated[CylinderTypeRepository, Depends(get_cylinder_type_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> None:
    use_case = DeleteCylinderTypeUseCase(repository, unit_of_work)
    await use_case.execute(DeleteCylinderTypeCommand(cylinder_type_id=cylinder_type_id))


@router.patch(
    "/cylinder-types/{cylinder_type_id}/active",
    status_code=204,
    summary="Activate or deactivate a cylinder type",
)
async def set_cylinder_type_active(
    cylinder_type_id: uuid.UUID,
    body: SetCylinderTypeActiveRequest,
    _principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("tenant:configure"))],
    repository: Annotated[CylinderTypeRepository, Depends(get_cylinder_type_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> None:
    use_case = SetCylinderTypeActiveUseCase(repository, unit_of_work)
    await use_case.execute(
        SetCylinderTypeActiveCommand(cylinder_type_id=cylinder_type_id, is_active=body.is_active)
    )


@router.patch(
    "/cylinder-types/{cylinder_type_id}/gst",
    response_model=CylinderTypeResponse,
    summary="Set a cylinder type's HSN code and GST rate",
)
async def classify_cylinder_type_for_gst(
    cylinder_type_id: uuid.UUID,
    body: ClassifyCylinderTypeForGstRequest,
    _principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("tenant:configure"))],
    repository: Annotated[CylinderTypeRepository, Depends(get_cylinder_type_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> CylinderTypeResponse:
    """BR-16/BR-31: the rate is the tenant's own configuration (typically
    5% for domestic LPG, 18% for commercial). Applies to invoices issued
    from now on; issued invoices keep their rate.
    """
    use_case = ClassifyCylinderTypeForGstUseCase(repository, unit_of_work)
    cylinder_type = await use_case.execute(
        ClassifyCylinderTypeForGstCommand(
            cylinder_type_id=cylinder_type_id,
            hsn_code=body.hsn_code,
            gst_rate_percent=body.gst_rate_percent,
        )
    )
    return _cylinder_type_to_response(cylinder_type)


# -- Tenant Configuration ---------------------------------------------------------


@router.get(
    "/tenant-configuration",
    response_model=list[TenantConfigurationResponse],
    summary="List tenant configuration history",
)
async def list_tenant_configuration(
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("tenant:configure"))],
    repository: Annotated[
        TenantConfigurationRepository, Depends(get_tenant_configuration_repository)
    ],
) -> list[TenantConfigurationResponse]:
    use_case = ListTenantConfigurationUseCase(repository)
    entries = await use_case.execute(ListTenantConfigurationQuery(tenant_id=principal.tenant_id))
    return [
        TenantConfigurationResponse(
            id=str(e.id),
            config_key=e.config_key,
            config_value=e.config_value,
            effective_from=e.effective_from,
        )
        for e in entries
    ]


@router.post(
    "/tenant-configuration",
    response_model=TenantConfigurationResponse,
    status_code=201,
    summary="Set a tenant configuration value",
)
async def set_tenant_configuration(
    body: SetTenantConfigurationRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("tenant:configure"))],
    repository: Annotated[
        TenantConfigurationRepository, Depends(get_tenant_configuration_repository)
    ],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
    device_modes: Annotated[DeviceControlModeReader, Depends(get_device_control_mode_reader)],
) -> TenantConfigurationResponse:
    use_case = SetTenantConfigurationUseCase(repository, unit_of_work)
    entry = await use_case.execute(
        SetTenantConfigurationCommand(
            tenant_id=principal.tenant_id,
            config_key=body.config_key,
            config_value=body.config_value,
            effective_from=body.effective_from,
        )
    )
    if entry.config_key == DEVICE_CONTROL_CONFIG_KEY:
        # The new mode applies at once, not when the cached one expires.
        await device_modes.invalidate(principal.tenant_id)
    return TenantConfigurationResponse(
        id=str(entry.id),
        config_key=entry.config_key,
        config_value=entry.config_value,
        effective_from=entry.effective_from,
    )


@router.get(
    "/tenant-configuration/effective",
    response_model=TenantConfigurationResponse | None,
    summary="The effective value for a config key",
)
async def get_effective_tenant_configuration(
    config_key: str,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("tenant:configure"))],
    repository: Annotated[
        TenantConfigurationRepository, Depends(get_tenant_configuration_repository)
    ],
) -> TenantConfigurationResponse | None:
    use_case = GetEffectiveTenantConfigurationUseCase(repository)
    entry = await use_case.execute(
        GetEffectiveTenantConfigurationQuery(tenant_id=principal.tenant_id, config_key=config_key)
    )
    if entry is None:
        return None
    return TenantConfigurationResponse(
        id=str(entry.id),
        config_key=entry.config_key,
        config_value=entry.config_value,
        effective_from=entry.effective_from,
    )


# -- Price List -----------------------------------------------------------------


@router.get("/price-list", response_model=list[PriceListEntryResponse], summary="List prices")
async def list_prices(
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    repository: Annotated[PriceListRepository, Depends(get_price_list_repository)],
) -> list[PriceListEntryResponse]:
    use_case = ListPricesUseCase(repository)
    entries = await use_case.execute(ListPricesQuery(tenant_id=principal.tenant_id))
    return [
        PriceListEntryResponse(
            id=str(e.id),
            cylinder_type_id=str(e.cylinder_type_id),
            customer_type=e.customer_type,
            branch_id=str(e.branch_id) if e.branch_id else None,
            price=e.price,
            effective_from=e.effective_from,
        )
        for e in entries
    ]


@router.post(
    "/price-list", response_model=PriceListEntryResponse, status_code=201, summary="Set a price"
)
async def set_price(
    body: SetPriceRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("tenant:configure"))],
    repository: Annotated[PriceListRepository, Depends(get_price_list_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> PriceListEntryResponse:
    use_case = SetPriceUseCase(repository, unit_of_work)
    entry = await use_case.execute(
        SetPriceCommand(
            tenant_id=principal.tenant_id,
            cylinder_type_id=uuid.UUID(body.cylinder_type_id),
            customer_type=body.customer_type,
            price=body.price,
            branch_id=uuid.UUID(body.branch_id) if body.branch_id else None,
            effective_from=body.effective_from,
        )
    )
    return PriceListEntryResponse(
        id=str(entry.id),
        cylinder_type_id=str(entry.cylinder_type_id),
        customer_type=entry.customer_type,
        branch_id=str(entry.branch_id) if entry.branch_id else None,
        price=entry.price,
        effective_from=entry.effective_from,
    )


@router.get(
    "/price-list/effective",
    response_model=PriceListEntryResponse | None,
    summary="The effective price for a cylinder type x customer type",
)
async def get_effective_price(
    cylinder_type_id: uuid.UUID,
    customer_type: str,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    repository: Annotated[PriceListRepository, Depends(get_price_list_repository)],
    branch_id: uuid.UUID | None = None,
) -> PriceListEntryResponse | None:
    use_case = GetEffectivePriceUseCase(repository)
    entry = await use_case.execute(
        GetEffectivePriceQuery(
            tenant_id=principal.tenant_id,
            cylinder_type_id=cylinder_type_id,
            customer_type=customer_type,
            branch_id=branch_id,
        )
    )
    if entry is None:
        return None
    return PriceListEntryResponse(
        id=str(entry.id),
        cylinder_type_id=str(entry.cylinder_type_id),
        customer_type=entry.customer_type,
        branch_id=str(entry.branch_id) if entry.branch_id else None,
        price=entry.price,
        effective_from=entry.effective_from,
    )


def _proposal_response(proposal: PriceListProposal) -> PriceListProposalResponse:
    return PriceListProposalResponse(
        id=str(proposal.id),
        cylinder_type_id=str(proposal.cylinder_type_id),
        customer_type=proposal.customer_type,
        branch_id=str(proposal.branch_id) if proposal.branch_id else None,
        proposed_price=proposal.proposed_price,
        effective_from=proposal.effective_from,
        source_url=proposal.source_url,
        status=proposal.status,
        fetched_at=proposal.fetched_at,
        reviewed_by=str(proposal.reviewed_by) if proposal.reviewed_by else None,
        reviewed_at=proposal.reviewed_at,
    )


@router.get(
    "/price-list/proposals",
    response_model=PriceListProposalListResponse,
    summary="Pending OMC rate proposals awaiting review",
    dependencies=[Depends(require_permission("tenant:configure"))],
)
async def list_price_list_proposals(
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    repository: Annotated[PriceListProposalRepository, Depends(get_price_list_proposal_repository)],
) -> PriceListProposalListResponse:
    use_case = ListPendingPriceListProposalsUseCase(repository)
    proposals = await use_case.execute(
        ListPendingPriceListProposalsQuery(tenant_id=principal.tenant_id)
    )
    return PriceListProposalListResponse(items=[_proposal_response(p) for p in proposals])


@router.patch(
    "/price-list/proposals/{proposal_id}",
    response_model=PriceListProposalResponse,
    summary="Accept or reject a pending OMC rate proposal",
)
async def review_price_list_proposal(
    proposal_id: uuid.UUID,
    body: ReviewPriceListProposalRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("tenant:configure"))],
    proposal_repository: Annotated[
        PriceListProposalRepository, Depends(get_price_list_proposal_repository)
    ],
    price_list_repository: Annotated[PriceListRepository, Depends(get_price_list_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> PriceListProposalResponse:
    if principal.user_id is None:
        raise HTTPException(status_code=401, detail="User ID is required.")

    if body.action == "accept":
        use_case = AcceptPriceListProposalUseCase(
            proposal_repository, price_list_repository, unit_of_work
        )
        await use_case.execute(
            AcceptPriceListProposalCommand(proposal_id=proposal_id, reviewed_by=principal.user_id)
        )
    else:
        reject_use_case = RejectPriceListProposalUseCase(proposal_repository, unit_of_work)
        await reject_use_case.execute(
            RejectPriceListProposalCommand(proposal_id=proposal_id, reviewed_by=principal.user_id)
        )

    proposal = await proposal_repository.get(proposal_id)
    if proposal is None:
        msg = f"No price list proposal visible with id {proposal_id}."
        raise NotFoundError(msg, proposal_id=str(proposal_id))
    return _proposal_response(proposal)


# -- Feature Flags (tenant read) ---------------------------------------------------
#
# Platform-tier flag management (create/list/toggle-default/rollout/schedule)
# relocated to `/platform/feature-flags/*` (`routers/platform.py`) — a
# super_admin-only, cross-tenant concern with no reason to share a router
# with tenant-scoped endpoints. This one stays: any authenticated tenant
# principal needs to know whether a flag is on for its own tenant, which
# `require_live_platform_permission`'s `PlatformPrincipal` (no `tenant_id`)
# cannot answer — a genuinely tenant-scoped read, unlike managing the flag.


@router.get(
    "/feature-flags/{key}/enabled",
    response_model=FeatureFlagEnabledResponse,
    summary="Whether a flag is enabled for the current tenant",
)
async def is_feature_flag_enabled(
    key: str,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    flag_repository: Annotated[FeatureFlagRepository, Depends(get_feature_flag_repository)],
    override_repository: Annotated[
        FeatureFlagOverrideRepository, Depends(get_feature_flag_override_repository)
    ],
) -> FeatureFlagEnabledResponse:
    """No special permission beyond authentication — any authenticated
    principal's client may need to know whether a flag is on for its own
    tenant, unlike managing the flag itself.
    """
    use_case = IsFeatureFlagEnabledUseCase(flag_repository, override_repository)
    enabled = await use_case.execute(
        IsFeatureFlagEnabledQuery(tenant_id=principal.tenant_id, flag_key=key)
    )
    return FeatureFlagEnabledResponse(key=key, enabled=enabled)


# -- Feature Flags (tenant overrides) ----------------------------------------------


@router.get(
    "/feature-flags/available",
    response_model=list[FeatureFlagSummaryResponse],
    summary="List flags a tenant admin can override, key + description only",
)
async def list_available_feature_flags(
    _principal: Annotated[
        AuthenticatedPrincipal, Depends(require_permission("feature_flags:manage_tenant"))
    ],
    repository: Annotated[FeatureFlagRepository, Depends(get_feature_flag_repository)],
) -> list[FeatureFlagSummaryResponse]:
    """Feeds the override picker on the tenant Feature Flags page. Deliberately
    narrower than `GET /feature-flags` (platform-only, `manage_platform`):
    rollout %/schedule are rollout mechanics a tenant admin has no reason to
    see when picking a flag to override for their own tenant."""
    use_case = ListFeatureFlagsUseCase(repository)
    flags = await use_case.execute(ListFeatureFlagsQuery())
    return [FeatureFlagSummaryResponse(key=f.key, description=f.description) for f in flags]


@router.put(
    "/feature-flags/overrides/{key}",
    response_model=FeatureFlagOverrideResponse,
    summary="Set this tenant's override for a flag",
)
async def set_feature_flag_override(
    key: str,
    body: SetFeatureFlagOverrideRequest,
    principal: Annotated[
        AuthenticatedPrincipal, Depends(require_permission("feature_flags:manage_tenant"))
    ],
    override_repository: Annotated[
        FeatureFlagOverrideRepository, Depends(get_feature_flag_override_repository)
    ],
    flag_repository: Annotated[FeatureFlagRepository, Depends(get_feature_flag_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> FeatureFlagOverrideResponse:
    use_case = SetTenantFeatureFlagOverrideUseCase(
        override_repository, flag_repository, unit_of_work
    )
    await use_case.execute(
        SetTenantFeatureFlagOverrideCommand(
            tenant_id=principal.tenant_id, flag_key=key, enabled=body.enabled
        )
    )
    return FeatureFlagOverrideResponse(flag_key=key, is_enabled=body.enabled)


# -- License (tenant self-service) ---------------------------------------------------
#
# Platform-tier license management (issue/list/revoke/plan-tier/device-caps/
# feature-overrides) relocated to `/platform/license/*` (`routers/
# platform.py`) — same reasoning as the Feature Flags split above. What
# stays here is tenant self-service only: GET /admin/license/status needs no
# permission code (any authenticated principal's client may need to know its
# own tenant's license status), and activation/linked-device management are
# `license:manage_tenant`, `agency_admin`-eligible, inherently tenant-scoped.


def _license_response(license: License) -> LicenseResponse:
    return LicenseResponse(
        tenant_id=str(license.tenant_id),
        status=license.compute_status(at=datetime.now(UTC)).value,
        plan_tier=license.plan_tier,
        key_prefix=license.key_prefix,
        device_caps=license.device_caps,
        issued_at=license.issued_at,
        activated_at=license.activated_at,
        expires_at=license.expires_at,
        grace_ends_at=license.grace_ends_at,
        revoked_at=license.revoked_at,
    )


@router.get(
    "/license/status",
    response_model=LicenseStatusResponse,
    summary="This tenant's own license status",
)
async def get_license_status(
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    status_checker: Annotated[LicenseStatusChecker, Depends(get_license_status_checker)],
    repository: Annotated[LicenseRepository, Depends(get_license_repository)],
) -> LicenseStatusResponse:
    use_case = GetLicenseStatusUseCase(status_checker, repository)
    result = await use_case.execute(GetLicenseStatusQuery(tenant_id=principal.tenant_id))
    return LicenseStatusResponse(
        status=result.status.value,
        plan_tier=result.plan_tier,
        key_prefix=result.key_prefix,
        activated_at=result.activated_at,
        expires_at=result.expires_at,
        grace_ends_at=result.grace_ends_at,
    )


@router.post(
    "/license/activate", response_model=LicenseResponse, summary="Activate this tenant's license"
)
async def activate_license(
    body: ActivateLicenseRequest,
    principal: Annotated[
        AuthenticatedPrincipal, Depends(require_permission("license:manage_tenant"))
    ],
    repository: Annotated[LicenseRepository, Depends(get_license_repository)],
    token_hasher: Annotated[TokenHasher, Depends(get_token_hasher)],
    status_checker: Annotated[LicenseStatusChecker, Depends(get_license_status_checker)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
    tenant_repository: Annotated[TenantRepository, Depends(get_tenant_repository)],
) -> LicenseResponse:
    use_case = ActivateLicenseUseCase(
        repository, token_hasher, status_checker, unit_of_work, tenant_repository
    )
    license_ = await use_case.execute(
        ActivateLicenseCommand(tenant_id=principal.tenant_id, presented_key=body.key)
    )
    return _license_response(license_)


# -- Staff Users ------------------------------------------------------------------


def _actor_id(principal: AuthenticatedPrincipal) -> uuid.UUID:
    """The acting admin's id - every staff-management rule needs it."""
    if principal.user_id is None:
        raise HTTPException(status_code=401, detail="User ID is required.")
    return principal.user_id


@router.get("/users", response_model=list[StaffUserResponse], summary="List staff users")
async def list_staff_users(
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("users:manage"))],
    repository: Annotated[StaffUserRepository, Depends(get_staff_user_repository)],
) -> list[StaffUserResponse]:
    use_case = ListStaffUsersUseCase(repository)
    users = await use_case.execute(ListStaffUsersQuery(tenant_id=principal.tenant_id))
    return [
        StaffUserResponse(
            id=str(u.id),
            email=u.email,
            role=u.role,
            branch_id=str(u.branch_id) if u.branch_id else None,
            is_active=u.is_active,
            display_name=u.display_name,
            contact_phone=u.contact_phone,
        )
        for u in users
    ]


@router.post(
    "/users", response_model=StaffUserResponse, status_code=201, summary="Invite a staff user"
)
async def invite_staff_user(
    body: InviteStaffUserRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("users:manage"))],
    repository: Annotated[StaffUserRepository, Depends(get_staff_user_repository)],
    reset_token_repository: Annotated[
        PasswordResetTokenRepository, Depends(get_password_reset_token_repository)
    ],
    token_hasher: Annotated[TokenHasher, Depends(get_token_hasher)],
    email_sender: Annotated[EmailSender, Depends(get_email_sender)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> StaffUserResponse:
    use_case = InviteStaffUserUseCase(
        repository,
        reset_token_repository,
        token_hasher,
        email_sender,
        reset_token_ttl=timedelta(seconds=settings.password_reset_token_ttl_seconds),
        link_base=settings.dashboard_url,
    )
    user = await use_case.execute(
        InviteStaffUserCommand(
            tenant_id=principal.tenant_id,
            email=body.email,
            role=body.role,
            branch_id=uuid.UUID(body.branch_id) if body.branch_id else None,
        )
    )
    return StaffUserResponse(
        id=str(user.id),
        email=user.email,
        role=user.role,
        branch_id=str(user.branch_id) if user.branch_id else None,
        is_active=user.is_active,
        display_name=user.display_name,
        contact_phone=user.contact_phone,
    )


@router.patch(
    "/users/{user_id}/deactivate",
    status_code=204,
    summary="Deactivate a staff user",
    description=(
        "Signs the user out everywhere and blocks sign-in until reactivated. "
        "409 for your own account or the agency's last active agency admin."
    ),
)
async def deactivate_staff_user(
    user_id: uuid.UUID,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("users:manage"))],
    repository: Annotated[StaffUserRepository, Depends(get_staff_user_repository)],
    refresh_token_repository: Annotated[
        RefreshTokenRepository, Depends(get_refresh_token_repository)
    ],
    audit: Annotated[AuditTrail, Depends(get_audit_trail)],
) -> None:
    use_case = DeactivateStaffUserUseCase(repository, refresh_token_repository, audit)
    await use_case.execute(
        DeactivateStaffUserCommand(user_id=user_id, actor_id=_actor_id(principal))
    )


@router.patch(
    "/users/{user_id}/reactivate",
    status_code=204,
    summary="Reactivate a deactivated staff user",
)
async def reactivate_staff_user(
    user_id: uuid.UUID,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("users:manage"))],
    repository: Annotated[StaffUserRepository, Depends(get_staff_user_repository)],
    audit: Annotated[AuditTrail, Depends(get_audit_trail)],
) -> None:
    use_case = ReactivateStaffUserUseCase(repository, audit)
    await use_case.execute(
        ReactivateStaffUserCommand(user_id=user_id, actor_id=_actor_id(principal))
    )


@router.patch(
    "/users/{user_id}/role",
    status_code=204,
    summary="Reassign a staff user's role",
    description="Also resets the user's permissions to the new role's defaults.",
)
async def reassign_role(
    user_id: uuid.UUID,
    body: ReassignRoleRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("users:manage"))],
    repository: Annotated[StaffUserRepository, Depends(get_staff_user_repository)],
    permission_repository: Annotated[PermissionRepository, Depends(get_permission_repository)],
    audit: Annotated[AuditTrail, Depends(get_audit_trail)],
) -> None:
    use_case = ReassignRoleUseCase(repository, permission_repository, audit)
    await use_case.execute(
        ReassignRoleCommand(user_id=user_id, new_role=body.new_role, actor_id=_actor_id(principal))
    )


@router.get(
    "/users/{user_id}/permissions",
    response_model=list[str],
    summary="Get a staff user's permissions",
)
async def get_user_permissions(
    user_id: uuid.UUID,
    _principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("users:manage"))],
    staff_repository: Annotated[StaffUserRepository, Depends(get_staff_user_repository)],
    permission_repository: Annotated[PermissionRepository, Depends(get_permission_repository)],
) -> list[str]:
    use_case = GetStaffUserPermissionsUseCase(staff_repository, permission_repository)
    codes = await use_case.execute(GetStaffUserPermissionsQuery(user_id=user_id))
    return sorted(codes)


@router.put(
    "/users/{user_id}/permissions",
    status_code=204,
    summary="Update a staff user's permissions",
)
async def update_user_permissions(
    user_id: uuid.UUID,
    body: UpdateStaffUserPermissionsRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("users:manage"))],
    staff_repository: Annotated[StaffUserRepository, Depends(get_staff_user_repository)],
    permission_repository: Annotated[PermissionRepository, Depends(get_permission_repository)],
    audit: Annotated[AuditTrail, Depends(get_audit_trail)],
) -> None:
    use_case = UpdateStaffUserPermissionsUseCase(staff_repository, permission_repository, audit)
    await use_case.execute(
        UpdateStaffUserPermissionsCommand(
            user_id=user_id,
            permission_codes=set(body.permission_codes),
            actor_id=_actor_id(principal),
        )
    )


@router.get(
    "/permissions",
    response_model=list[str],
    summary="List all available system permissions",
)
async def list_permissions(
    _principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("users:manage"))],
    permission_repository: Annotated[PermissionRepository, Depends(get_permission_repository)],
) -> list[str]:
    use_case = ListPermissionsUseCase(permission_repository)
    codes = await use_case.execute(ListPermissionsQuery())
    return sorted(codes)


# -- Audit Log ----------------------------------------------------------------------


@router.get(
    "/audit-log/entity-types",
    response_model=list[str],
    summary="Record types that appear in the audit log",
)
async def list_audit_log_entity_types(
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("audit:read"))],
    repository: Annotated[AuditLogRepository, Depends(get_audit_log_repository)],
) -> list[str]:
    """Distinct `entity_name` values for this tenant — feeds the Audit Log's
    "Record type" filter."""
    return await repository.list_entity_names(principal.tenant_id)


@router.get("/audit-log", response_model=AuditLogPageResponse, summary="View the audit log")
async def list_audit_log(
    principal: Annotated[AuthenticatedPrincipal, Depends(require_permission("audit:read"))],
    repository: Annotated[AuditLogRepository, Depends(get_audit_log_repository)],
    entity_name: Annotated[str | None, Query(max_length=100)] = None,
    actor_id: uuid.UUID | None = None,
    action: Annotated[
        str | None,
        Query(
            pattern=r"^[a-z_]+(\.[a-z_]+)?$",
            max_length=64,
            description="An action as recorded, e.g. update or auth.login",
        ),
    ] = None,
    date_from: Annotated[
        datetime | None, Query(description="Only entries at or after this instant")
    ] = None,
    date_to: Annotated[
        datetime | None, Query(description="Only entries before this instant")
    ] = None,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> AuditLogPageResponse:
    use_case = ListAuditLogUseCase(repository)
    page = await use_case.execute(
        ListAuditLogQuery(
            tenant_id=principal.tenant_id,
            entity_name=entity_name,
            actor_id=actor_id,
            action=action,
            date_from=date_from,
            date_to=date_to,
            cursor=cursor,
            limit=limit,
        )
    )
    return AuditLogPageResponse(
        items=[
            AuditLogEntryResponse(
                id=str(entry.id),
                actor_id=str(entry.actor_id) if entry.actor_id else None,
                actor_display_name=entry.actor_display_name,
                entity_name=entry.entity_name,
                entity_id=entry.entity_id,
                entity_display_name=entry.entity_display_name,
                action=entry.action,
                performed_at=entry.performed_at,
                correlation_id=entry.correlation_id,
                before_state=entry.before_state,
                after_state=entry.after_state,
            )
            for entry in page.items
        ],
        next_cursor=page.next_cursor,
    )
