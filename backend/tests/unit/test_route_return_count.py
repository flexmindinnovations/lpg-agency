"""Unit tests for the driver's end-of-trip van count.

Mocked repositories and unit of work — no database. The count is recorded as
*pending* reconciliation counts; stock only moves when a manager approves.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from lpg.application.common.errors import ConflictError, NotFoundError, ValidationError
from lpg.application.delivery.use_cases import (
    GetRouteReturnCountQuery,
    GetRouteReturnCountUseCase,
    RecordRouteReturnCountCommand,
    RecordRouteReturnCountUseCase,
    ReturnCountLine,
)
from lpg.application.inventory.ports import ReconciliationRecordEntry
from lpg.domain.delivery.route import LoadedLine, Route
from lpg.domain.inventory.inventory_location import InventoryLocation

TYPE_14 = uuid.uuid4()
TYPE_19 = uuid.uuid4()


def _route(**kwargs: object) -> Route:
    defaults: dict[str, object] = {
        "route_id": uuid.uuid4(),
        "tenant_id": uuid.uuid4(),
        "branch_id": uuid.uuid4(),
        "driver_id": uuid.uuid4(),
        "vehicle_id": uuid.uuid4(),
        "status": "completed",
    }
    defaults.update(kwargs)
    return Route(**defaults)  # type: ignore[arg-type]


def _van(route: Route, balances: dict[tuple[uuid.UUID, str], int]) -> InventoryLocation:
    return InventoryLocation(
        inventory_location_id=uuid.uuid4(),
        tenant_id=route.tenant_id,
        location_type="vehicle",
        location_ref_id=route.vehicle_id,
        balances=balances,
    )


def _record(
    location: InventoryLocation, *, approved: bool, recorded_at: datetime | None = None
) -> ReconciliationRecordEntry:
    return ReconciliationRecordEntry(
        id=uuid.uuid4(),
        tenant_id=location.tenant_id,
        inventory_location_id=location.id,
        cylinder_type_id=TYPE_14,
        status="filled",
        expected_quantity=3,
        actual_quantity=3,
        variance=0,
        recorded_by=uuid.uuid4(),
        approved_by=uuid.uuid4() if approved else None,
        approved_at=datetime.now(UTC) if approved else None,
        recorded_at=recorded_at or datetime.now(UTC),
    )


@pytest.fixture
def route_repo() -> MagicMock:
    repo = MagicMock()
    repo.get_by_id = AsyncMock(return_value=None)
    return repo


@pytest.fixture
def inventory_repo() -> MagicMock:
    repo = MagicMock()
    repo.next_id = MagicMock(side_effect=uuid.uuid4)
    repo.save = AsyncMock()
    repo.get_by_location_ref = AsyncMock(return_value=None)
    return repo


@pytest.fixture
def reconciliation_repo() -> MagicMock:
    repo = MagicMock()
    repo.next_id = MagicMock(side_effect=uuid.uuid4)
    repo.create = AsyncMock()
    repo.list_for_location = AsyncMock(return_value=[])
    return repo


@pytest.fixture
def uow() -> MagicMock:
    uow = MagicMock()
    uow.commit = AsyncMock()
    return uow


class TestGetRouteReturnCount:
    def _use_case(
        self, route_repo: MagicMock, inventory_repo: MagicMock, reconciliation_repo: MagicMock
    ) -> GetRouteReturnCountUseCase:
        return GetRouteReturnCountUseCase(route_repo, inventory_repo, reconciliation_repo)

    async def test_lists_what_the_van_holds_without_expected_quantities(
        self, route_repo: MagicMock, inventory_repo: MagicMock, reconciliation_repo: MagicMock
    ) -> None:
        route = _route(loaded_lines=[LoadedLine(TYPE_14, 5)])
        route_repo.get_by_id.return_value = route
        inventory_repo.get_by_location_ref.return_value = _van(
            route, {(TYPE_14, "filled"): 2, (TYPE_14, "empty"): 3, (TYPE_19, "filled"): 0}
        )

        result = await self._use_case(route_repo, inventory_repo, reconciliation_repo).execute(
            GetRouteReturnCountQuery(route_id=route.id)
        )

        assert {(s.cylinder_type_id, s.status) for s in result.slots} == {
            (TYPE_14, "filled"),
            (TYPE_14, "empty"),
        }
        assert result.state == "none"
        assert not hasattr(result.slots[0], "expected_quantity")

    async def test_adds_a_filled_line_for_a_loaded_type_the_books_show_none_of(
        self, route_repo: MagicMock, inventory_repo: MagicMock, reconciliation_repo: MagicMock
    ) -> None:
        route = _route(loaded_lines=[LoadedLine(TYPE_19, 4)])
        route_repo.get_by_id.return_value = route
        inventory_repo.get_by_location_ref.return_value = _van(route, {})

        result = await self._use_case(route_repo, inventory_repo, reconciliation_repo).execute(
            GetRouteReturnCountQuery(route_id=route.id)
        )

        assert [(s.cylinder_type_id, s.status) for s in result.slots] == [(TYPE_19, "filled")]

    async def test_pending_count_is_reported(
        self, route_repo: MagicMock, inventory_repo: MagicMock, reconciliation_repo: MagicMock
    ) -> None:
        route = _route()
        route_repo.get_by_id.return_value = route
        van = _van(route, {(TYPE_14, "filled"): 1})
        inventory_repo.get_by_location_ref.return_value = van
        reconciliation_repo.list_for_location.return_value = [_record(van, approved=False)]

        result = await self._use_case(route_repo, inventory_repo, reconciliation_repo).execute(
            GetRouteReturnCountQuery(route_id=route.id)
        )

        assert result.state == "pending"

    async def test_latest_approved_count_is_reported(
        self, route_repo: MagicMock, inventory_repo: MagicMock, reconciliation_repo: MagicMock
    ) -> None:
        route = _route()
        route_repo.get_by_id.return_value = route
        van = _van(route, {(TYPE_14, "filled"): 1})
        inventory_repo.get_by_location_ref.return_value = van
        reconciliation_repo.list_for_location.return_value = [_record(van, approved=True)]

        result = await self._use_case(route_repo, inventory_repo, reconciliation_repo).execute(
            GetRouteReturnCountQuery(route_id=route.id)
        )

        assert result.state == "approved"

    async def test_an_approval_from_before_the_trip_does_not_count(
        self, route_repo: MagicMock, inventory_repo: MagicMock, reconciliation_repo: MagicMock
    ) -> None:
        route = _route()
        route_repo.get_by_id.return_value = route
        van = _van(route, {(TYPE_14, "filled"): 1})
        inventory_repo.get_by_location_ref.return_value = van
        reconciliation_repo.list_for_location.return_value = [
            _record(van, approved=True, recorded_at=route.date - timedelta(days=3))
        ]

        result = await self._use_case(route_repo, inventory_repo, reconciliation_repo).execute(
            GetRouteReturnCountQuery(route_id=route.id)
        )

        assert result.state == "none"

    async def test_another_drivers_route_is_not_found(
        self, route_repo: MagicMock, inventory_repo: MagicMock, reconciliation_repo: MagicMock
    ) -> None:
        route_repo.get_by_id.return_value = _route()

        with pytest.raises(NotFoundError):
            await self._use_case(route_repo, inventory_repo, reconciliation_repo).execute(
                GetRouteReturnCountQuery(route_id=uuid.uuid4(), expected_driver_id=uuid.uuid4())
            )


class TestRecordRouteReturnCount:
    def _use_case(
        self,
        route_repo: MagicMock,
        inventory_repo: MagicMock,
        reconciliation_repo: MagicMock,
        uow: MagicMock,
    ) -> RecordRouteReturnCountUseCase:
        return RecordRouteReturnCountUseCase(route_repo, inventory_repo, reconciliation_repo, uow)

    def _command(self, route: Route, *lines: ReturnCountLine) -> RecordRouteReturnCountCommand:
        return RecordRouteReturnCountCommand(
            route_id=route.id,
            recorded_by=uuid.uuid4(),
            lines=list(lines),
            expected_driver_id=route.driver_id,
        )

    async def test_records_one_pending_count_per_line_in_one_commit(
        self,
        route_repo: MagicMock,
        inventory_repo: MagicMock,
        reconciliation_repo: MagicMock,
        uow: MagicMock,
    ) -> None:
        route = _route()
        route_repo.get_by_id.return_value = route
        inventory_repo.get_by_location_ref.return_value = _van(route, {(TYPE_14, "filled"): 3})
        command = self._command(
            route,
            ReturnCountLine(TYPE_14, "filled", 2),
            ReturnCountLine(TYPE_14, "empty", 4),
        )

        result = await self._use_case(route_repo, inventory_repo, reconciliation_repo, uow).execute(
            command
        )

        assert result.state == "pending"
        assert reconciliation_repo.create.await_count == 2
        created = reconciliation_repo.create.await_args_list[0].kwargs
        assert created["recorded_by"] == command.recorded_by
        assert created["expected_quantity"] == 3
        assert created["actual_quantity"] == 2
        uow.commit.assert_awaited_once()

    @pytest.mark.parametrize("status", ["planned", "loaded", "in_progress", "reconciled"])
    async def test_only_a_finished_trip_can_be_counted(
        self,
        route_repo: MagicMock,
        inventory_repo: MagicMock,
        reconciliation_repo: MagicMock,
        uow: MagicMock,
        status: str,
    ) -> None:
        route = _route(status=status)
        route_repo.get_by_id.return_value = route

        with pytest.raises(ConflictError):
            await self._use_case(route_repo, inventory_repo, reconciliation_repo, uow).execute(
                self._command(route, ReturnCountLine(TYPE_14, "filled", 1))
            )

        reconciliation_repo.create.assert_not_called()
        uow.commit.assert_not_called()

    async def test_a_count_already_waiting_for_approval_is_refused(
        self,
        route_repo: MagicMock,
        inventory_repo: MagicMock,
        reconciliation_repo: MagicMock,
        uow: MagicMock,
    ) -> None:
        route = _route()
        route_repo.get_by_id.return_value = route
        van = _van(route, {})
        inventory_repo.get_by_location_ref.return_value = van
        reconciliation_repo.list_for_location.return_value = [_record(van, approved=False)]

        with pytest.raises(ConflictError):
            await self._use_case(route_repo, inventory_repo, reconciliation_repo, uow).execute(
                self._command(route, ReturnCountLine(TYPE_14, "filled", 1))
            )

        reconciliation_repo.create.assert_not_called()
        uow.commit.assert_not_called()

    @pytest.mark.parametrize(
        "lines",
        [
            [],
            [ReturnCountLine(TYPE_14, "filled", 1), ReturnCountLine(TYPE_14, "filled", 2)],
            [ReturnCountLine(TYPE_14, "lost", 1)],
            [ReturnCountLine(TYPE_14, "filled", -1)],
        ],
        ids=["empty", "duplicate", "unknown-status", "negative"],
    )
    async def test_bad_lines_are_rejected_before_anything_is_written(
        self,
        route_repo: MagicMock,
        inventory_repo: MagicMock,
        reconciliation_repo: MagicMock,
        uow: MagicMock,
        lines: list[ReturnCountLine],
    ) -> None:
        route = _route()
        route_repo.get_by_id.return_value = route

        with pytest.raises(ValidationError):
            await self._use_case(route_repo, inventory_repo, reconciliation_repo, uow).execute(
                self._command(route, *lines)
            )

        reconciliation_repo.create.assert_not_called()
        uow.commit.assert_not_called()

    async def test_another_drivers_route_is_not_found(
        self,
        route_repo: MagicMock,
        inventory_repo: MagicMock,
        reconciliation_repo: MagicMock,
        uow: MagicMock,
    ) -> None:
        route = _route()
        route_repo.get_by_id.return_value = route
        command = RecordRouteReturnCountCommand(
            route_id=route.id,
            recorded_by=uuid.uuid4(),
            lines=[ReturnCountLine(TYPE_14, "filled", 1)],
            expected_driver_id=uuid.uuid4(),
        )

        with pytest.raises(NotFoundError):
            await self._use_case(route_repo, inventory_repo, reconciliation_repo, uow).execute(
                command
            )

        uow.commit.assert_not_called()
