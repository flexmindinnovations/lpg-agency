"""FastAPI providers for route-based dispatch (feature 82): the map service and
the address geocoder."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from lpg.api.v1.dependencies.license import get_module_setting_repository
from lpg.application.customer.address_geocoding import (
    AddressGeocoder,
    PlaceSearchAddressGeocoder,
)
from lpg.application.delivery.place_search import PlaceSearchPort, RoutePathPort
from lpg.application.license.ports import TenantModuleSettingRepository
from lpg.infrastructure.maps.locationiq import (
    CachedPlaceSearch,
    LocationIqPlaceSearch,
    LocationIqRoutePath,
)

ROUTE_MANAGEMENT = "route_management"


def _key() -> str | None:
    from lpg.config.settings import get_settings

    secret = get_settings().locationiq_api_key
    return secret.get_secret_value() if secret is not None else None


def get_place_search() -> PlaceSearchPort:
    """LocationIQ, cached in Redis for a day when Redis is up."""
    from lpg.api.app import get_app_state
    from lpg.config.settings import get_settings

    settings = get_settings()
    live = LocationIqPlaceSearch(
        api_key=_key(),
        base_url=settings.locationiq_base_url,
        timeout_seconds=settings.locationiq_timeout_seconds,
    )
    state = get_app_state()
    if state.redis is None or settings.place_search_cache_ttl_seconds == 0:
        return live
    from lpg.infrastructure.redis.cache import RedisCacheClient

    return CachedPlaceSearch(
        live,
        RedisCacheClient(state.redis),
        ttl_seconds=settings.place_search_cache_ttl_seconds,
    )


def get_route_path() -> RoutePathPort:
    from lpg.config.settings import get_settings

    settings = get_settings()
    return LocationIqRoutePath(
        api_key=_key(),
        base_url=settings.locationiq_base_url,
        timeout_seconds=settings.locationiq_timeout_seconds,
    )


async def get_address_geocoder(
    modules: Annotated[TenantModuleSettingRepository, Depends(get_module_setting_repository)],
    places: Annotated[PlaceSearchPort, Depends(get_place_search)],
) -> AddressGeocoder | None:
    """Looks a new address up on the map, only for an agency that has route
    management switched on, so other agencies never use the shared map quota."""
    if ROUTE_MANAGEMENT not in await modules.enabled_keys():
        return None
    return PlaceSearchAddressGeocoder(places)
