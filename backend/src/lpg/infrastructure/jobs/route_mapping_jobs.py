"""Map a just-confirmed order to a route - the `map_order_to_route` ARQ job.

Feature 82 (route-based dispatch). Triggered by `BookingConfirmed`
(`infrastructure/events/auto_assignment_handlers.py`). Tenant-scoped,
idempotent and retry-safe like every job here: it does nothing unless the
agency has the `route_management` module on, and nothing unless the order is
still `confirmed` and not yet on a trip (a person may have moved it first).
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

import structlog

from lpg.application.common.tenant import RequestTenantContext
from lpg.application.delivery.route_management import (
    ROUTE_MAPPING_ACTOR_ID_HEX,
    ListUnroutedOrdersUseCase,
    MapOrderToRouteUseCase,
    business_day,
)
from lpg.application.delivery.use_cases import AssignOrderToRouteUseCase
from lpg.config.logging import get_logger
from lpg.infrastructure.persistence.repositories.inventory import (
    SqlAlchemyInventoryLocationRepository,
)
from lpg.infrastructure.persistence.repositories.master_route import (
    SqlAlchemyMasterRouteRepository,
)
from lpg.infrastructure.persistence.repositories.module_setting import (
    SqlAlchemyTenantModuleSettingRepository,
)
from lpg.infrastructure.persistence.repositories.order import SqlAlchemyOrderRepository
from lpg.infrastructure.persistence.repositories.route import SqlAlchemyRouteRepository
from lpg.infrastructure.persistence.repositories.vehicle import SqlAlchemyVehicleRepository
from lpg.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork

if TYPE_CHECKING:
    from lpg.infrastructure.persistence.database import Database

_logger = get_logger(__name__)

ROUTE_MAPPING_ACTOR_ID = uuid.UUID(ROUTE_MAPPING_ACTOR_ID_HEX)
ROUTE_MAPPING_ACTOR_DISPLAY_NAME = "System (Route mapping)"
ROUTE_MANAGEMENT_MODULE = "route_management"


async def map_order_to_route(
    ctx: dict[str, Any], *, tenant_id: str, order_id: str, roll: bool = True
) -> None:
    structlog.contextvars.bind_contextvars(
        correlation_id=str(uuid.uuid4()), job_name="map_order_to_route", tenant_id=tenant_id
    )
    await _map_one(ctx["database"], uuid.UUID(tenant_id), uuid.UUID(order_id), roll=roll)


async def sweep_unrouted_orders(ctx: dict[str, Any], *, tenant_id: str, route_id: str) -> None:
    """A route was planned: put the orders already waiting for a route onto it.

    Each order is mapped in its own transaction (one transaction per command),
    and one that fails does not stop the rest.
    """
    structlog.contextvars.bind_contextvars(
        correlation_id=str(uuid.uuid4()), job_name="sweep_unrouted_orders", tenant_id=tenant_id
    )
    database: Database = ctx["database"]
    tenant_uuid = uuid.UUID(tenant_id)
    order_ids: list[uuid.UUID] = []
    async for session in database.open_session(tenant_id=tenant_uuid):
        tenant_context = RequestTenantContext(
            tenant_id=tenant_uuid,
            user_id=ROUTE_MAPPING_ACTOR_ID,
            user_display_name=ROUTE_MAPPING_ACTOR_DISPLAY_NAME,
        )
        async with SqlAlchemyUnitOfWork(session, tenant_context) as uow:
            modules = await SqlAlchemyTenantModuleSettingRepository(uow).enabled_keys()
            if ROUTE_MANAGEMENT_MODULE not in modules:
                return
            route = await SqlAlchemyRouteRepository(uow).get_by_id(uuid.UUID(route_id))
            if route is None:
                return
            order_ids = await ListUnroutedOrdersUseCase(SqlAlchemyOrderRepository(uow)).execute(
                branch_id=route.branch_id, day=business_day(route.date)
            )
    for order_id in order_ids:
        try:
            await _map_one(database, tenant_uuid, order_id, roll=False)
        except Exception:
            _logger.exception("sweep_order_failed", order_id=str(order_id), route_id=route_id)


async def _map_one(
    database: Database, tenant_uuid: uuid.UUID, order_uuid: uuid.UUID, *, roll: bool
) -> None:
    order_id = str(order_uuid)
    async for session in database.open_session(tenant_id=tenant_uuid):
        tenant_context = RequestTenantContext(
            tenant_id=tenant_uuid,
            user_id=ROUTE_MAPPING_ACTOR_ID,
            user_display_name=ROUTE_MAPPING_ACTOR_DISPLAY_NAME,
        )
        async with SqlAlchemyUnitOfWork(session, tenant_context) as uow:
            modules = await SqlAlchemyTenantModuleSettingRepository(uow).enabled_keys()
            if ROUTE_MANAGEMENT_MODULE not in modules:
                return
            routes = SqlAlchemyRouteRepository(uow)
            orders = SqlAlchemyOrderRepository(uow)
            vehicles = SqlAlchemyVehicleRepository(uow)
            assign = AssignOrderToRouteUseCase(
                routes, orders, SqlAlchemyInventoryLocationRepository(uow), uow
            )
            result = await MapOrderToRouteUseCase(
                routes,
                routes,
                orders,
                vehicles,
                assign,
                uow,
                master_routes=SqlAlchemyMasterRouteRepository(uow),
            ).execute(order_uuid, changed_by=ROUTE_MAPPING_ACTOR_ID, roll=roll)
            _logger.info(
                "order_route_mapping_done",
                order_id=order_id,
                outcome=result.outcome,
                route_id=str(result.route_id) if result.route_id else None,
                rule=result.rule,
            )
