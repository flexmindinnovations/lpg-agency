"""Route-based dispatch end to end, through the real ASGI stack (feature 82):
an admin creates a route, a confirmed order for an address on its road is put
on it by itself, one far away waits unrouted, a route created later picks up a
waiting order, and an order that missed the cutoff moves to the next day."""

# ruff: noqa: F811 - the shared `stack` fixtures are imported from the smoke test
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text

from lpg.application.common.tenant import RequestTenantContext
from lpg.application.delivery.route_management import (
    ROUTE_MAPPING_ACTOR_ID_HEX,
    MapOrderToRouteUseCase,
    day_start,
)
from lpg.application.delivery.use_cases import AssignOrderToRouteUseCase
from lpg.infrastructure.persistence.repositories.inventory import (
    SqlAlchemyInventoryLocationRepository,
)
from lpg.infrastructure.persistence.repositories.order import SqlAlchemyOrderRepository
from lpg.infrastructure.persistence.repositories.route import SqlAlchemyRouteRepository
from lpg.infrastructure.persistence.repositories.vehicle import SqlAlchemyVehicleRepository
from lpg.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork
from tests.integration.test_route_endpoints_smoke import (
    _AppAndClient,
    _Fixtures,
    _seed_customer,
    _seed_driver,
    _seed_full_fixture_set,
    _seed_vehicle,
    admin_engine_lpg_test,  # noqa: F401 - fixture
    stack,  # noqa: F401 - fixture
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncEngine

pytestmark = pytest.mark.integration

# A road due east along latitude 18.50 (Pune side), start at 73.80, end at 74.00.
ON_THE_ROAD = (18.505, 73.90)
FAR_AWAY = (19.50, 73.90)


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


IST = ZoneInfo("Asia/Kolkata")


def _today() -> date:
    return datetime.now(UTC).astimezone(IST).date()


async def _locate_address(
    engine: AsyncEngine, fixtures: _Fixtures, *, latitude: float, longitude: float
) -> None:
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "UPDATE customer.customer_address SET latitude = :la, longitude = :lo, "
                "city = 'Pune', pincode = '411001', address_type = 'delivery' WHERE id = :id"
            ),
            {"la": latitude, "lo": longitude, "id": fixtures.address_id},
        )


async def _confirmed_order(
    stack_: _AppAndClient, fixtures: _Fixtures, *, day_offset: int = 0
) -> dict[str, Any]:
    client = stack_.client
    headers = _headers(fixtures.admin_token)
    created = await client.post(
        "/api/v1/orders",
        json={
            "branch_id": str(fixtures.branch_id),
            "customer_id": str(fixtures.customer_id),
            "address_id": str(fixtures.address_id),
            "booking_source": "staff",
            "requested_date": (datetime.now(UTC) + timedelta(days=day_offset)).isoformat(),
            "lines": [{"cylinder_type_id": str(fixtures.cylinder_type_id), "quantity": 2}],
        },
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
    )
    assert created.status_code == 201, created.text
    confirmed = await client.post(f"/api/v1/orders/{created.json()['id']}/confirm", headers=headers)
    assert confirmed.status_code == 200, confirmed.text
    result: dict[str, Any] = confirmed.json()
    return result


def _route_body(fixtures: _Fixtures, **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "branch_id": str(fixtures.branch_id),
        "driver_id": str(fixtures.driver_id),
        "vehicle_id": str(fixtures.vehicle_id),
        "route_date": _today().isoformat(),
        "start": {"latitude": 18.50, "longitude": 73.80, "label": "Godown"},
        "end": {"latitude": 18.50, "longitude": 74.00, "label": "Lonavala"},
        "corridor_km": 3,
    }
    body.update(overrides)
    return body


async def _get_order(client: Any, fixtures: _Fixtures, order_id: str) -> dict[str, Any]:
    response = await client.get(
        f"/api/v1/orders/{order_id}", headers=_headers(fixtures.admin_token)
    )
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


class TestRouteManagementFlow:
    async def test_create_a_route_then_an_order_on_its_road_joins_it(
        self,
        stack: _AppAndClient,
        admin_engine_lpg_test: AsyncEngine,
    ) -> None:
        client = stack.client
        fixtures = await _seed_full_fixture_set(client, admin_engine_lpg_test)
        await _locate_address(
            admin_engine_lpg_test, fixtures, latitude=ON_THE_ROAD[0], longitude=ON_THE_ROAD[1]
        )

        created = await client.post(
            "/api/v1/route-management/routes",
            json=_route_body(fixtures),
            headers=_headers(fixtures.admin_token),
        )
        assert created.status_code == 201, created.text
        route = created.json()
        assert route["plan"]["number"] == f"RT-{_today():%Y%m%d}-01"
        assert route["plan"]["corridor_km"] == 3
        assert route["status"] == "planned"

        order = await _confirmed_order(stack, fixtures)
        # The mapping runs as a background job in production; here the same
        # use case runs directly, as the job would.
        await _run_mapping(stack, fixtures, uuid.UUID(order["id"]))

        mapped = await _get_order(client, fixtures, order["id"])
        assert mapped["status"] == "assigned"
        fetched = await client.get(
            f"/api/v1/routes/{route['id']}", headers=_headers(fixtures.admin_token)
        )
        assert [s["order_id"] for s in fetched.json()["stops"]] == [order["id"]]

    async def test_the_customer_sees_the_route_first_and_the_crew_once_the_van_leaves(
        self,
        stack: _AppAndClient,
        admin_engine_lpg_test: AsyncEngine,
    ) -> None:
        client = stack.client
        fixtures = await _seed_full_fixture_set(client, admin_engine_lpg_test)
        await _locate_address(
            admin_engine_lpg_test, fixtures, latitude=ON_THE_ROAD[0], longitude=ON_THE_ROAD[1]
        )
        headers = _headers(fixtures.admin_token)
        created = await client.post(
            "/api/v1/route-management/routes", json=_route_body(fixtures), headers=headers
        )
        assert created.status_code == 201, created.text
        order = await _confirmed_order(stack, fixtures)
        await _run_mapping(stack, fixtures, uuid.UUID(order["id"]))

        before = (
            await client.get(f"/api/v1/orders/{order['id']}/tracking", headers=headers)
        ).json()
        assert before["route"]["number"] == created.json()["plan"]["number"]
        assert before["route"]["start_label"] == "Godown"
        assert before["route"]["end_label"] == "Lonavala"
        assert before["driver"] is None
        assert before["driver_location"] is None

        async with admin_engine_lpg_test.begin() as conn:
            await conn.execute(
                text("UPDATE orders.\"order\" SET status = 'out_for_delivery' WHERE id = :id"),
                {"id": order["id"]},
            )
        after = (await client.get(f"/api/v1/orders/{order['id']}/tracking", headers=headers)).json()
        assert after["driver"] is not None
        assert after["route"]["number"] == before["route"]["number"]

    async def test_an_order_far_from_every_route_waits_unrouted_until_a_route_fits(
        self,
        stack: _AppAndClient,
        admin_engine_lpg_test: AsyncEngine,
    ) -> None:
        client = stack.client
        fixtures = await _seed_full_fixture_set(client, admin_engine_lpg_test)
        await _locate_address(
            admin_engine_lpg_test, fixtures, latitude=FAR_AWAY[0], longitude=FAR_AWAY[1]
        )
        order = await _confirmed_order(stack, fixtures)
        await _run_mapping(stack, fixtures, uuid.UUID(order["id"]))
        assert (await _get_order(client, fixtures, order["id"]))["status"] == "confirmed"

        # A route that covers the pincode is created afterwards: creating it
        # sweeps the waiting order onto it.
        created = await client.post(
            "/api/v1/route-management/routes",
            json=_route_body(fixtures, covered_pincodes=["411001"]),
            headers=_headers(fixtures.admin_token),
        )
        assert created.status_code == 201, created.text
        # The `RoutePlanned` event starts this job once the route is saved.
        await _run_sweep(stack, fixtures, uuid.UUID(created.json()["id"]))
        after = await _get_order(client, fixtures, order["id"])
        assert after["status"] == "assigned"

    async def test_an_order_that_missed_the_cutoff_moves_to_the_next_day(
        self,
        stack: _AppAndClient,
        admin_engine_lpg_test: AsyncEngine,
    ) -> None:
        client = stack.client
        fixtures = await _seed_full_fixture_set(client, admin_engine_lpg_test)
        await _locate_address(
            admin_engine_lpg_test, fixtures, latitude=ON_THE_ROAD[0], longitude=ON_THE_ROAD[1]
        )
        created = await client.post(
            "/api/v1/route-management/routes",
            json=_route_body(
                fixtures, cutoff_at=(datetime.now(UTC) + timedelta(minutes=1)).isoformat()
            ),
            headers=_headers(fixtures.admin_token),
        )
        assert created.status_code == 201, created.text
        order = await _confirmed_order(stack, fixtures)
        # Minutes past the cutoff, the same use case the job runs sees it closed.
        await _run_mapping(stack, fixtures, uuid.UUID(order["id"]), later=timedelta(minutes=3))

        moved = await _get_order(client, fixtures, order["id"])
        assert moved["status"] == "confirmed"
        moved_day = datetime.fromisoformat(moved["requested_date"]).astimezone(IST).date()
        assert moved_day == _today() + timedelta(days=1)

    async def test_copying_a_route_keeps_its_plan_and_links_back(
        self,
        stack: _AppAndClient,
        admin_engine_lpg_test: AsyncEngine,
    ) -> None:
        client = stack.client
        fixtures = await _seed_full_fixture_set(client, admin_engine_lpg_test)
        headers = _headers(fixtures.admin_token)
        first = (
            await client.post(
                "/api/v1/route-management/routes",
                json=_route_body(fixtures, covered_pincodes=["411001"], corridor_km=5),
                headers=headers,
            )
        ).json()
        # DO-23: one open trip per driver and van, so the crew is released first.
        await client.patch(
            f"/api/v1/routes/{first['id']}/status", json={"status": "cancelled"}, headers=headers
        )
        tomorrow = (_today() + timedelta(days=1)).isoformat()
        copied = await client.post(
            f"/api/v1/route-management/routes/{first['id']}/copy",
            json={"route_date": tomorrow},
            headers=headers,
        )
        assert copied.status_code == 201, copied.text
        plan = copied.json()["plan"]
        assert plan["number"] == f"RT-{(_today() + timedelta(days=1)):%Y%m%d}-01"
        assert plan["repeat_of"] == first["id"]
        assert plan["corridor_km"] == 5
        assert plan["covered_pincodes"] == ["411001"]
        assert plan["start"]["label"] == "Godown"

    async def test_route_numbers_count_up_within_a_day(
        self,
        stack: _AppAndClient,
        admin_engine_lpg_test: AsyncEngine,
    ) -> None:
        client = stack.client
        fixtures = await _seed_full_fixture_set(client, admin_engine_lpg_test)
        headers = _headers(fixtures.admin_token)
        hasher_password = "x"  # the second crew needs its own driver and van
        del hasher_password
        second_vehicle = await _seed_vehicle(
            admin_engine_lpg_test, tenant_id=fixtures.tenant_id, branch_id=fixtures.branch_id
        )
        from lpg.config.settings import Settings
        from lpg.infrastructure.identity.password_hasher import Argon2PasswordHasher

        second_driver = await _seed_driver(
            admin_engine_lpg_test,
            tenant_id=fixtures.tenant_id,
            branch_id=fixtures.branch_id,
            email=f"{uuid.uuid4().hex}@route-smoke.example",
            password_hash=Argon2PasswordHasher(Settings(environment="local", log_json=False)).hash(
                "correct horse battery staple 99"
            ),
        )
        one = await client.post(
            "/api/v1/route-management/routes", json=_route_body(fixtures), headers=headers
        )
        two = await client.post(
            "/api/v1/route-management/routes",
            json=_route_body(
                fixtures, driver_id=str(second_driver), vehicle_id=str(second_vehicle)
            ),
            headers=headers,
        )
        assert one.json()["plan"]["number"].endswith("-01")
        assert two.json()["plan"]["number"].endswith("-02")

    async def test_another_agency_cannot_see_or_copy_the_route(
        self,
        stack: _AppAndClient,
        admin_engine_lpg_test: AsyncEngine,
    ) -> None:
        client = stack.client
        mine = await _seed_full_fixture_set(client, admin_engine_lpg_test)
        theirs = await _seed_full_fixture_set(client, admin_engine_lpg_test)
        route = (
            await client.post(
                "/api/v1/route-management/routes",
                json=_route_body(mine),
                headers=_headers(mine.admin_token),
            )
        ).json()

        peek = await client.get(
            f"/api/v1/routes/{route['id']}", headers=_headers(theirs.admin_token)
        )
        assert peek.status_code == 404
        copy = await client.post(
            f"/api/v1/route-management/routes/{route['id']}/copy",
            json={"route_date": _today().isoformat()},
            headers=_headers(theirs.admin_token),
        )
        assert copy.status_code == 404

    async def test_a_cutoff_in_the_past_is_refused(
        self,
        stack: _AppAndClient,
        admin_engine_lpg_test: AsyncEngine,
    ) -> None:
        fixtures = await _seed_full_fixture_set(stack.client, admin_engine_lpg_test)
        response = await stack.client.post(
            "/api/v1/route-management/routes",
            json=_route_body(
                fixtures, cutoff_at=(datetime.now(UTC) - timedelta(hours=1)).isoformat()
            ),
            headers=_headers(fixtures.admin_token),
        )
        assert response.status_code == 422, response.text

    async def test_place_search_is_unavailable_without_a_key_and_says_so(
        self,
        stack: _AppAndClient,
        admin_engine_lpg_test: AsyncEngine,
    ) -> None:
        fixtures = await _seed_full_fixture_set(stack.client, admin_engine_lpg_test)
        response = await stack.client.get(
            "/api/v1/route-management/places",
            params={"q": "lonavala"},
            headers=_headers(fixtures.admin_token),
        )
        assert response.status_code == 503
        assert response.json()["error_code"] == "PLACE_SEARCH_UNAVAILABLE"
        short = await stack.client.get(
            "/api/v1/route-management/places",
            params={"q": "ab"},
            headers=_headers(fixtures.admin_token),
        )
        assert short.status_code == 422

    async def test_addresses_without_a_pin_are_listed_for_the_office(
        self,
        stack: _AppAndClient,
        admin_engine_lpg_test: AsyncEngine,
    ) -> None:
        fixtures = await _seed_full_fixture_set(stack.client, admin_engine_lpg_test)
        response = await stack.client.get(
            "/api/v1/route-management/addresses-needing-location",
            headers=_headers(fixtures.admin_token),
        )
        assert response.status_code == 200, response.text
        body = response.json()
        mine = [i for i in body["items"] if i["address_id"] == str(fixtures.address_id)]
        assert len(mine) == 1
        assert set(mine[0]["missing"]) == {"pin", "pincode"}

        await _locate_address(admin_engine_lpg_test, fixtures, latitude=18.5, longitude=73.9)
        after = await stack.client.get(
            "/api/v1/route-management/addresses-needing-location",
            headers=_headers(fixtures.admin_token),
        )
        assert all(i["address_id"] != str(fixtures.address_id) for i in after.json()["items"])


async def _run_mapping(
    stack_: _AppAndClient,
    fixtures: _Fixtures,
    order_id: uuid.UUID,
    *,
    later: timedelta = timedelta(0),
) -> None:
    """What the `map_order_to_route` job does, with a settable clock."""
    from lpg.api.app import get_app_state

    database = get_app_state().database
    assert database is not None
    actor = uuid.UUID(ROUTE_MAPPING_ACTOR_ID_HEX)
    context = RequestTenantContext(tenant_id=fixtures.tenant_id, user_id=actor)
    async for session in database.open_session(tenant_id=fixtures.tenant_id):
        async with SqlAlchemyUnitOfWork(session, context) as uow:
            routes = SqlAlchemyRouteRepository(uow)
            orders = SqlAlchemyOrderRepository(uow)
            assign = AssignOrderToRouteUseCase(
                routes, orders, SqlAlchemyInventoryLocationRepository(uow), uow
            )
            await MapOrderToRouteUseCase(
                routes, routes, orders, SqlAlchemyVehicleRepository(uow), assign, uow
            ).execute(order_id, changed_by=actor, now=datetime.now(UTC) + later)
    assert day_start(_today()).tzinfo is not None
    _ = _seed_customer


async def _run_sweep(stack_: _AppAndClient, fixtures: _Fixtures, route_id: uuid.UUID) -> None:
    """What the `sweep_unrouted_orders` job does after a route is planned."""
    from lpg.api.app import get_app_state
    from lpg.infrastructure.jobs.route_mapping_jobs import sweep_unrouted_orders

    database = get_app_state().database
    assert database is not None
    await sweep_unrouted_orders(
        {"database": database}, tenant_id=str(fixtures.tenant_id), route_id=str(route_id)
    )
