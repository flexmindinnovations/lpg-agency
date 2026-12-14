"""Route-based dispatch endpoints (feature 82): place search for a route's
start and end, create and repeat a route, and the addresses that still need a
map location. Orders are mapped to routes by the system (see
`application/delivery/route_management.py`); a person can still move one with
`POST /routes/{id}/assign-order`.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from lpg.api.v1.dependencies.admin import get_tenant_configuration_repository
from lpg.api.v1.dependencies.customer import get_customer_repository
from lpg.api.v1.dependencies.delivery import (
    get_driver_repository,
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
    AddressNeedingLocationPageResponse,
    AddressNeedingLocationResponse,
    CopyRouteRequest,
    CreateRouteRequest,
    PlaceSearchResponse,
    PlaceSuggestionResponse,
)
from lpg.application.common.ports import UnitOfWork
from lpg.application.customer.ports import CustomerRepository
from lpg.application.delivery.place_search import (
    DEFAULT_RESULT_LIMIT,
    MAX_QUERY_LENGTH,
    PlaceSearchPort,
    RoutePathPort,
    SearchPlacesUseCase,
)
from lpg.application.delivery.ports import (
    DriverRepository,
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
from lpg.domain.delivery.route_plan import GeoPoint

router = APIRouter(prefix="/route-management", tags=["Route management"])


def _actor(principal: AuthenticatedPrincipal) -> uuid.UUID:
    if principal.user_id is None:
        raise HTTPException(status_code=401, detail="User ID is required.")
    return principal.user_id


def _point(schema: object) -> GeoPoint:
    return GeoPoint(
        latitude=schema.latitude,  # type: ignore[attr-defined]
        longitude=schema.longitude,  # type: ignore[attr-defined]
        label=schema.label,  # type: ignore[attr-defined]
    )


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
