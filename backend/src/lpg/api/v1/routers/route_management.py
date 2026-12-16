"""Route-based dispatch endpoints (feature 82): place search for a route's
start and end, create and repeat a route, and the addresses that still need a
map location. Orders are mapped to routes by the system (see
`application/delivery/route_management.py`); a person can still move one with
`POST /routes/{id}/assign-order`.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from lpg.api.v1.dependencies.admin import get_tenant_configuration_repository
from lpg.api.v1.dependencies.customer import get_customer_repository
from lpg.api.v1.dependencies.delivery import (
    get_driver_repository,
    get_master_route_repository,
    get_route_mapping_repository,
    get_route_repository,
    get_vehicle_repository,
)
from lpg.api.v1.dependencies.identity import get_current_principal, require_permission
from lpg.api.v1.dependencies.route_management import (
    get_place_search,
    get_route_path,
)
from lpg.api.v1.dependencies.unit_of_work import get_unit_of_work
from lpg.api.v1.schemas.route import RouteResponse
from lpg.api.v1.schemas.route_management import (
    AddMasterRouteMembersRequest,
    AddressNeedingLocationPageResponse,
    AddressNeedingLocationResponse,
    CheckMasterRouteCustomersRequest,
    CheckMasterRouteCustomersResponse,
    CopyRouteRequest,
    CreateRouteRequest,
    GeoPointSchema,
    MasterRouteActiveRequest,
    MasterRouteDetailResponse,
    MasterRouteListResponse,
    MasterRouteMemberResponse,
    MasterRouteRequest,
    MasterRouteResponse,
    PlaceSearchResponse,
    PlaceSuggestionResponse,
    StartMasterRouteRequest,
)
from lpg.application.common.errors import ValidationError
from lpg.application.common.ports import UnitOfWork
from lpg.application.customer.ports import CustomerRepository
from lpg.application.delivery.master_routes import (
    AddMasterRouteMembersCommand,
    AddMasterRouteMembersUseCase,
    CreateMasterRouteCommand,
    CreateMasterRouteUseCase,
    DeleteMasterRouteUseCase,
    FindCustomerAddressesUseCase,
    GetMasterRouteUseCase,
    ListMasterRoutesUseCase,
    MasterRouteDetails,
    MasterRouteSummary,
    RemoveMasterRouteMemberUseCase,
    SetMasterRouteActiveUseCase,
    StartMasterRouteCommand,
    StartMasterRouteUseCase,
    UpdateMasterRouteCommand,
    UpdateMasterRouteUseCase,
)
from lpg.application.delivery.place_search import (
    DEFAULT_RESULT_LIMIT,
    MAX_QUERY_LENGTH,
    PlaceSearchPort,
    RoutePathPort,
    SearchPlacesUseCase,
)
from lpg.application.delivery.ports import (
    DriverRepository,
    MasterRouteMember,
    MasterRouteRepository,
    RouteMappingRepository,
    RouteRepository,
    VehicleRepository,
)
from lpg.application.delivery.route_management import (
    CopyRouteCommand,
    CopyRouteUseCase,
    CreateRouteCommand,
    CreateRouteUseCase,
)
from lpg.application.identity.ports import AuthenticatedPrincipal
from lpg.application.tenant.ports import TenantConfigurationRepository
from lpg.domain.delivery.master_route_range import check_range, road_line
from lpg.domain.delivery.route_plan import GeoPoint

if TYPE_CHECKING:
    from collections.abc import Sequence

    from lpg.domain.delivery.master_route import MasterRoute

router = APIRouter(prefix="/route-management", tags=["Route management"])


def _actor(principal: AuthenticatedPrincipal) -> uuid.UUID:
    if principal.user_id is None:
        raise HTTPException(status_code=401, detail="User ID is required.")
    return principal.user_id


def _point(schema: GeoPointSchema) -> GeoPoint:
    return GeoPoint(latitude=schema.latitude, longitude=schema.longitude, label=schema.label)


def _creator(
    routes: RouteRepository,
    mapping: RouteMappingRepository,
    drivers: DriverRepository,
    vehicles: VehicleRepository,
    uow: UnitOfWork,
    paths: RoutePathPort,
    config: TenantConfigurationRepository,
) -> CreateRouteUseCase:
    return CreateRouteUseCase(
        routes,
        mapping,
        drivers,
        vehicles,
        uow,
        path_port=paths,
        tenant_config_repository=config,
    )


@router.get(
    "/places",
    response_model=PlaceSearchResponse,
    summary="Search places for a route's start or end",
    dependencies=[Depends(require_permission("routes:manage"))],
)
async def search_places(
    places: Annotated[PlaceSearchPort, Depends(get_place_search)],
    q: Annotated[str, Query(max_length=MAX_QUERY_LENGTH)],
    limit: Annotated[int, Query(ge=1, le=10)] = DEFAULT_RESULT_LIMIT,
) -> PlaceSearchResponse:
    found = await SearchPlacesUseCase(places).execute(q, limit=limit)
    return PlaceSearchResponse(
        items=[
            PlaceSuggestionResponse(
                label=p.label, latitude=p.latitude, longitude=p.longitude, pincode=p.pincode
            )
            for p in found
        ]
    )


@router.post(
    "/routes",
    response_model=RouteResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a route with a start, an end and a crew",
    dependencies=[Depends(require_permission("routes:manage"))],
)
async def create_route(
    request: CreateRouteRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    routes: Annotated[RouteRepository, Depends(get_route_repository)],
    mapping: Annotated[RouteMappingRepository, Depends(get_route_mapping_repository)],
    drivers: Annotated[DriverRepository, Depends(get_driver_repository)],
    vehicles: Annotated[VehicleRepository, Depends(get_vehicle_repository)],
    uow: Annotated[UnitOfWork, Depends(get_unit_of_work)],
    paths: Annotated[RoutePathPort, Depends(get_route_path)],
    config: Annotated[TenantConfigurationRepository, Depends(get_tenant_configuration_repository)],
) -> RouteResponse:
    use_case = _creator(routes, mapping, drivers, vehicles, uow, paths, config)
    route = await use_case.execute(
        CreateRouteCommand(
            tenant_id=principal.tenant_id,
            branch_id=request.branch_id,
            driver_id=request.driver_id,
            vehicle_id=request.vehicle_id,
            route_day=request.route_date,
            start=_point(request.start),
            end=_point(request.end),
            via_points=tuple(_point(p) for p in request.via_points),
            corridor_km=request.corridor_km,
            cutoff_at=request.cutoff_at,
            covered_pincodes=frozenset(request.covered_pincodes),
            created_by=_actor(principal),
        ),
        now=datetime.now(UTC),
    )
    return _response(route)


@router.post(
    "/routes/{route_id}/copy",
    response_model=RouteResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Repeat a route on another day",
    dependencies=[Depends(require_permission("routes:manage"))],
)
async def copy_route(
    route_id: uuid.UUID,
    request: CopyRouteRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    routes: Annotated[RouteRepository, Depends(get_route_repository)],
    mapping: Annotated[RouteMappingRepository, Depends(get_route_mapping_repository)],
    drivers: Annotated[DriverRepository, Depends(get_driver_repository)],
    vehicles: Annotated[VehicleRepository, Depends(get_vehicle_repository)],
    uow: Annotated[UnitOfWork, Depends(get_unit_of_work)],
    paths: Annotated[RoutePathPort, Depends(get_route_path)],
    config: Annotated[TenantConfigurationRepository, Depends(get_tenant_configuration_repository)],
) -> RouteResponse:
    create = _creator(routes, mapping, drivers, vehicles, uow, paths, config)
    route = await CopyRouteUseCase(routes, create).execute(
        CopyRouteCommand(
            source_route_id=route_id,
            route_day=request.route_date,
            driver_id=request.driver_id,
            vehicle_id=request.vehicle_id,
            created_by=_actor(principal),
        ),
        now=datetime.now(UTC),
    )
    return _response(route)


@router.get(
    "/addresses-needing-location",
    response_model=AddressNeedingLocationPageResponse,
    summary="Delivery addresses with no map pin or no valid pincode",
    dependencies=[Depends(require_permission("customers:read"))],
)
async def addresses_needing_location(
    customers: Annotated[CustomerRepository, Depends(get_customer_repository)],
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> AddressNeedingLocationPageResponse:
    rows = await customers.list_addresses_needing_location(skip=skip, limit=limit)
    return AddressNeedingLocationPageResponse(
        items=[
            AddressNeedingLocationResponse(
                address_id=r.address_id,
                customer_id=r.customer_id,
                customer_name=r.customer_name,
                phone_number=r.phone_number,
                line_1=r.line_1,
                area=r.area,
                city=r.city,
                pincode=r.pincode,
                missing=list(r.missing),
            )
            for r in rows
        ],
        total=await customers.count_addresses_needing_location(),
    )


def _response(route: object) -> RouteResponse:
    response = RouteResponse.model_validate(route)
    plan = getattr(route, "plan", None)
    if plan is not None and response.plan is not None:
        response.plan.has_path = bool(plan.path)
    return response


# ---------------------------------------------------------------------------
# Master routes (ADR-084)
# ---------------------------------------------------------------------------


def _details(request: MasterRouteRequest) -> MasterRouteDetails:
    return MasterRouteDetails(
        name=request.name,
        start=_point(request.start),
        end=_point(request.end),
        via_points=tuple(_point(p) for p in request.via_points),
        corridor_km=request.corridor_km,
        covered_pincodes=frozenset(request.covered_pincodes),
        cutoff_time=request.cutoff_time,
        default_driver_id=request.default_driver_id,
        default_vehicle_id=request.default_vehicle_id,
    )


def _road_of(master: MasterRoute) -> list[GeoPoint]:
    return road_line(master.start, master.end, master.via_points)


def _point_response(point: GeoPoint) -> GeoPointSchema:
    return GeoPointSchema(latitude=point.latitude, longitude=point.longitude, label=point.label)


def _master_response(summary: MasterRouteSummary) -> MasterRouteResponse:
    master = summary.master
    return MasterRouteResponse(
        id=master.id,
        branch_id=master.branch_id,
        name=master.name,
        start=_point_response(master.start),
        end=_point_response(master.end),
        via_points=[_point_response(p) for p in master.via_points],
        corridor_km=master.corridor_km,
        covered_pincodes=sorted(master.covered_pincodes),
        cutoff_time=master.cutoff_time,
        default_driver_id=master.default_driver_id,
        default_vehicle_id=master.default_vehicle_id,
        is_active=master.is_active,
        has_path=bool(master.path),
        member_count=summary.member_count,
        trips_on_day=summary.trips_on_day,
        version=master.version,
    )


def _member_response(
    member: MasterRouteMember, road: Sequence[GeoPoint] = ()
) -> MasterRouteMemberResponse:
    """The address, and how far it is from `road` (see `road_line`)."""
    check = check_range(road, member.latitude, member.longitude)
    return MasterRouteMemberResponse(
        range_status=check.status.value,
        distance_km=check.distance_km,
        address_id=member.address_id,
        customer_id=member.customer_id,
        customer_name=member.customer_name,
        phone_number=member.phone_number,
        line_1=member.line_1,
        area=member.area,
        city=member.city,
        pincode=member.pincode,
    )


@router.get(
    "/master-routes",
    response_model=MasterRouteListResponse,
    summary="List the agency's master routes",
    dependencies=[Depends(require_permission("routes:manage"))],
)
async def list_master_routes(
    masters: Annotated[MasterRouteRepository, Depends(get_master_route_repository)],
    day: Annotated[date | None, Query(description="Count trips on this day")] = None,
    branch_id: uuid.UUID | None = None,
    is_active: bool | None = None,
) -> MasterRouteListResponse:
    found = await ListMasterRoutesUseCase(masters).execute(
        day=day, branch_id=branch_id, active=is_active
    )
    return MasterRouteListResponse(items=[_master_response(s) for s in found])


@router.post(
    "/master-routes/check-customers",
    response_model=CheckMasterRouteCustomersResponse,
    summary="Which of these customers' addresses are on the road between Start and End?",
    dependencies=[Depends(require_permission("routes:manage"))],
)
async def check_master_route_customers(
    request: CheckMasterRouteCustomersRequest,
    masters: Annotated[MasterRouteRepository, Depends(get_master_route_repository)],
) -> CheckMasterRouteCustomersResponse:
    """For the master route form: the addresses behind the customers picked,
    each marked inside or outside the road. Saves nothing."""
    road = (
        road_line(
            _point(request.start), _point(request.end), [_point(p) for p in request.via_points]
        )
        if request.start is not None and request.end is not None
        else []
    )
    found = await FindCustomerAddressesUseCase(masters).execute(
        address_ids=request.address_ids, customer_ids=request.customer_ids
    )
    return CheckMasterRouteCustomersResponse(items=[_member_response(m, road) for m in found])


@router.post(
    "/master-routes",
    response_model=MasterRouteResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a master route",
    dependencies=[Depends(require_permission("routes:manage"))],
)
async def create_master_route(
    request: MasterRouteRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    masters: Annotated[MasterRouteRepository, Depends(get_master_route_repository)],
    drivers: Annotated[DriverRepository, Depends(get_driver_repository)],
    vehicles: Annotated[VehicleRepository, Depends(get_vehicle_repository)],
    uow: Annotated[UnitOfWork, Depends(get_unit_of_work)],
    paths: Annotated[RoutePathPort, Depends(get_route_path)],
) -> MasterRouteResponse:
    if request.branch_id is None:
        msg = "Choose the branch this master route belongs to."
        raise ValidationError(msg, errors={"branch_id": [msg]})
    summary = await CreateMasterRouteUseCase(
        masters, drivers, vehicles, uow, path_port=paths
    ).execute(
        CreateMasterRouteCommand(
            tenant_id=principal.tenant_id,
            branch_id=request.branch_id,
            details=_details(request),
            created_by=_actor(principal),
            address_ids=None if request.address_ids is None else tuple(request.address_ids),
        )
    )
    return _master_response(summary)


@router.get(
    "/master-routes/{master_route_id}",
    response_model=MasterRouteDetailResponse,
    summary="A master route and the addresses that always ride it",
    dependencies=[Depends(require_permission("routes:manage"))],
)
async def get_master_route(
    master_route_id: uuid.UUID,
    masters: Annotated[MasterRouteRepository, Depends(get_master_route_repository)],
    day: Annotated[date | None, Query(description="Count trips on this day")] = None,
) -> MasterRouteDetailResponse:
    detail = await GetMasterRouteUseCase(masters).execute(master_route_id, day=day)
    return MasterRouteDetailResponse(
        master_route=_master_response(detail.summary),
        members=[_member_response(m, _road_of(detail.summary.master)) for m in detail.members],
    )


@router.put(
    "/master-routes/{master_route_id}",
    response_model=MasterRouteResponse,
    summary="Change a master route (future trips only)",
    dependencies=[Depends(require_permission("routes:manage"))],
)
async def update_master_route(
    master_route_id: uuid.UUID,
    request: MasterRouteRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    masters: Annotated[MasterRouteRepository, Depends(get_master_route_repository)],
    drivers: Annotated[DriverRepository, Depends(get_driver_repository)],
    vehicles: Annotated[VehicleRepository, Depends(get_vehicle_repository)],
    uow: Annotated[UnitOfWork, Depends(get_unit_of_work)],
    paths: Annotated[RoutePathPort, Depends(get_route_path)],
) -> MasterRouteResponse:
    summary = await UpdateMasterRouteUseCase(
        masters, drivers, vehicles, uow, path_port=paths
    ).execute(
        UpdateMasterRouteCommand(
            master_route_id=master_route_id,
            details=_details(request),
            address_ids=None if request.address_ids is None else tuple(request.address_ids),
            changed_by=_actor(principal),
        )
    )
    return _master_response(summary)


@router.put(
    "/master-routes/{master_route_id}/active",
    response_model=MasterRouteResponse,
    summary="Switch a master route on or off",
    dependencies=[Depends(require_permission("routes:manage"))],
)
async def set_master_route_active(
    master_route_id: uuid.UUID,
    request: MasterRouteActiveRequest,
    masters: Annotated[MasterRouteRepository, Depends(get_master_route_repository)],
    uow: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> MasterRouteResponse:
    summary = await SetMasterRouteActiveUseCase(masters, uow).execute(
        master_route_id, active=request.is_active
    )
    return _master_response(summary)


@router.delete(
    "/master-routes/{master_route_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a master route no trip was ever started from",
    dependencies=[Depends(require_permission("routes:manage"))],
    responses={409: {"description": "Trips were started from it: switch it off instead"}},
)
async def delete_master_route(
    master_route_id: uuid.UUID,
    masters: Annotated[MasterRouteRepository, Depends(get_master_route_repository)],
    uow: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> None:
    await DeleteMasterRouteUseCase(masters, uow).execute(master_route_id)


@router.post(
    "/master-routes/{master_route_id}/members",
    response_model=list[MasterRouteMemberResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Add addresses that always ride this master route",
    dependencies=[Depends(require_permission("routes:manage"))],
)
async def add_master_route_members(
    master_route_id: uuid.UUID,
    request: AddMasterRouteMembersRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    masters: Annotated[MasterRouteRepository, Depends(get_master_route_repository)],
    uow: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> list[MasterRouteMemberResponse]:
    if not request.has_target():
        msg = "Choose a customer or at least one address."
        raise ValidationError(msg, errors={"customer_id": [msg]})
    added = await AddMasterRouteMembersUseCase(masters, uow).execute(
        AddMasterRouteMembersCommand(
            master_route_id=master_route_id,
            tenant_id=principal.tenant_id,
            customer_id=request.customer_id,
            address_ids=tuple(request.address_ids),
            added_by=_actor(principal),
        )
    )
    return [_member_response(m) for m in added]


@router.delete(
    "/master-routes/{master_route_id}/members/{address_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Stop an address always riding this master route",
    dependencies=[Depends(require_permission("routes:manage"))],
)
async def remove_master_route_member(
    master_route_id: uuid.UUID,
    address_id: uuid.UUID,
    masters: Annotated[MasterRouteRepository, Depends(get_master_route_repository)],
    uow: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> None:
    await RemoveMasterRouteMemberUseCase(masters, uow).execute(master_route_id, address_id)


@router.post(
    "/master-routes/{master_route_id}/start",
    response_model=RouteResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Start a master route for a day: makes that day's trip",
    dependencies=[Depends(require_permission("routes:manage"))],
)
async def start_master_route(
    master_route_id: uuid.UUID,
    request: StartMasterRouteRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    masters: Annotated[MasterRouteRepository, Depends(get_master_route_repository)],
    routes: Annotated[RouteRepository, Depends(get_route_repository)],
    mapping: Annotated[RouteMappingRepository, Depends(get_route_mapping_repository)],
    drivers: Annotated[DriverRepository, Depends(get_driver_repository)],
    vehicles: Annotated[VehicleRepository, Depends(get_vehicle_repository)],
    uow: Annotated[UnitOfWork, Depends(get_unit_of_work)],
    paths: Annotated[RoutePathPort, Depends(get_route_path)],
    config: Annotated[TenantConfigurationRepository, Depends(get_tenant_configuration_repository)],
) -> RouteResponse:
    create = _creator(routes, mapping, drivers, vehicles, uow, paths, config)
    route = await StartMasterRouteUseCase(masters, create).execute(
        StartMasterRouteCommand(
            master_route_id=master_route_id,
            route_day=request.route_date,
            driver_id=request.driver_id,
            vehicle_id=request.vehicle_id,
            cutoff_at=request.cutoff_at,
            created_by=_actor(principal),
        ),
        now=datetime.now(UTC),
    )
    return _response(route)
