"""Master route repository (ADR-084).

Tenant isolation is Row-Level Security, as for the other repositories: the
`tenant_id` passed in is for building new rows, not a `WHERE` filter.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import delete, func, select

from lpg.application.delivery.ports import MasterRouteMember
from lpg.domain.delivery.master_route import MasterRoute
from lpg.domain.delivery.route_plan import GeoPoint
from lpg.infrastructure.persistence.models.customer import CustomerAddressModel, CustomerModel
from lpg.infrastructure.persistence.models.delivery import (
    MasterRouteMemberModel,
    MasterRouteModel,
    RouteModel,
)
from lpg.infrastructure.persistence.repositories.route import (
    _point_from_json,
    _point_to_json,
)

if TYPE_CHECKING:
    import datetime
    from collections.abc import Sequence

    from sqlalchemy import Result, Select

    from lpg.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork


class SqlAlchemyMasterRouteRepository:
    def __init__(self, unit_of_work: SqlAlchemyUnitOfWork) -> None:
        self._uow = unit_of_work

    def next_id(self) -> uuid.UUID:
        return uuid.uuid4()

    async def save(self, master: MasterRoute) -> None:
        model = await self._uow.session.get(MasterRouteModel, master.id)
        if model is None:
            model = MasterRouteModel(
                id=master.id,
                tenant_id=master.tenant_id,
                branch_id=master.branch_id,
                version=master.version,
            )
            self._write(model, master)
            self._uow.session.add(model)
            # Written now, not at commit: the session inserts rows in table
            # order, not foreign-key order, so a customer link added in the same
            # transaction would otherwise be inserted before its route exists.
            await self._uow.session.flush()
        else:
            self._write(model, master)
            model.version = master.version

    @staticmethod
    def _write(model: MasterRouteModel, master: MasterRoute) -> None:
        model.name = master.name
        model.start_latitude, model.start_longitude = (
            master.start.latitude,
            master.start.longitude,
        )
        model.start_label = master.start.label or None
        model.end_latitude, model.end_longitude = master.end.latitude, master.end.longitude
        model.end_label = master.end.label or None
        model.via_points = [_point_to_json(p) for p in master.via_points] or None
        model.path = [_point_to_json(p) for p in master.path] or None
        model.covered_pincodes = sorted(master.covered_pincodes) or None
        model.corridor_km = master.corridor_km
        model.cutoff_time = master.cutoff_time
        model.default_driver_id = master.default_driver_id
        model.default_vehicle_id = master.default_vehicle_id
        model.is_active = master.is_active

    async def get_by_id(self, master_route_id: uuid.UUID) -> MasterRoute | None:
        model = await self._uow.session.get(MasterRouteModel, master_route_id)
        return self._to_domain(model) if model is not None else None

    async def list_master_routes(
        self, *, branch_id: uuid.UUID | None = None, active: bool | None = None
    ) -> list[MasterRoute]:
        stmt = select(MasterRouteModel).order_by(
            MasterRouteModel.is_active.desc(), func.lower(MasterRouteModel.name)
        )
        if branch_id is not None:
            stmt = stmt.where(MasterRouteModel.branch_id == branch_id)
        if active is not None:
            stmt = stmt.where(MasterRouteModel.is_active.is_(active))
        models = (await self._uow.session.scalars(stmt)).all()
        return [self._to_domain(m) for m in models]

    async def name_is_taken(self, name: str, *, except_id: uuid.UUID | None = None) -> bool:
        stmt = select(func.count(MasterRouteModel.id)).where(
            func.lower(MasterRouteModel.name) == name.strip().lower()
        )
        if except_id is not None:
            stmt = stmt.where(MasterRouteModel.id != except_id)
        return bool(await self._uow.session.scalar(stmt))

    async def member_counts(self, master_route_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, int]:
        if not master_route_ids:
            return {}
        rows = await self._uow.session.execute(
            select(MasterRouteMemberModel.master_route_id, func.count(MasterRouteMemberModel.id))
            .where(MasterRouteMemberModel.master_route_id.in_(master_route_ids))
            .group_by(MasterRouteMemberModel.master_route_id)
        )
        return {row[0]: row[1] for row in rows.all()}

    async def trip_counts_on(
        self, master_route_ids: Sequence[uuid.UUID], day: datetime.date
    ) -> dict[uuid.UUID, int]:
        if not master_route_ids:
            return {}
        business_day = func.date(func.timezone("Asia/Kolkata", RouteModel.route_date))
        rows = await self._uow.session.execute(
            select(RouteModel.master_route_id, func.count(RouteModel.id))
            .where(RouteModel.master_route_id.in_(master_route_ids))
            .where(business_day == day)
            .where(RouteModel.status != "cancelled")
            .group_by(RouteModel.master_route_id)
        )
        return {row[0]: row[1] for row in rows.all()}

    async def trip_count(self, master_route_id: uuid.UUID) -> int:
        found = await self._uow.session.scalar(
            select(func.count(RouteModel.id)).where(RouteModel.master_route_id == master_route_id)
        )
        return int(found or 0)

    async def delete(self, master_route_id: uuid.UUID) -> None:
        # The customer links are removed by the database (ON DELETE CASCADE).
        await self._uow.session.execute(
            delete(MasterRouteModel).where(MasterRouteModel.id == master_route_id)
        )

    async def list_members(self, master_route_id: uuid.UUID) -> list[MasterRouteMember]:
        stmt = (
            _member_select()
            .join(
                MasterRouteMemberModel,
                MasterRouteMemberModel.customer_address_id == CustomerAddressModel.id,
            )
            .where(MasterRouteMemberModel.master_route_id == master_route_id)
            .order_by(func.lower(CustomerModel.full_name), CustomerAddressModel.id)
        )
        return _members(await self._uow.session.execute(stmt))

    async def find_addresses(self, address_ids: Sequence[uuid.UUID]) -> list[MasterRouteMember]:
        if not address_ids:
            return []
        stmt = _member_select().where(CustomerAddressModel.id.in_(address_ids))
        return _members(await self._uow.session.execute(stmt))

    async def customer_addresses(self, customer_id: uuid.UUID) -> list[MasterRouteMember]:
        stmt = (
            _member_select()
            .where(CustomerAddressModel.customer_id == customer_id)
            .order_by(CustomerAddressModel.is_primary.desc(), CustomerAddressModel.id)
        )
        return _members(await self._uow.session.execute(stmt))

    async def masters_of_addresses(
        self, address_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, uuid.UUID]:
        if not address_ids:
            return {}
        rows = await self._uow.session.execute(
            select(
                MasterRouteMemberModel.customer_address_id, MasterRouteMemberModel.master_route_id
            ).where(MasterRouteMemberModel.customer_address_id.in_(address_ids))
        )
        return {row[0]: row[1] for row in rows.all()}

    async def add_members(
        self,
        master_route_id: uuid.UUID,
        tenant_id: uuid.UUID,
        address_ids: Sequence[uuid.UUID],
        *,
        added_by: uuid.UUID | None,
    ) -> None:
        for address_id in address_ids:
            self._uow.session.add(
                MasterRouteMemberModel(
                    id=uuid.uuid4(),
                    tenant_id=tenant_id,
                    master_route_id=master_route_id,
                    customer_address_id=address_id,
                    created_by=added_by,
                )
            )
        await self._uow.session.flush()

    async def remove_member(self, master_route_id: uuid.UUID, address_id: uuid.UUID) -> bool:
        result = await self._uow.session.execute(
            delete(MasterRouteMemberModel).where(
                MasterRouteMemberModel.master_route_id == master_route_id,
                MasterRouteMemberModel.customer_address_id == address_id,
            )
        )
        return bool(result.rowcount)  # type: ignore[attr-defined]

    async def master_route_of_address(self, address_id: uuid.UUID) -> uuid.UUID | None:
        found: uuid.UUID | None = await self._uow.session.scalar(
            select(MasterRouteMemberModel.master_route_id).where(
                MasterRouteMemberModel.customer_address_id == address_id
            )
        )
        return found

    def _to_domain(self, model: MasterRouteModel) -> MasterRoute:
        master = MasterRoute(
            master_route_id=model.id,
            tenant_id=model.tenant_id,
            branch_id=model.branch_id,
            name=model.name,
            start=GeoPoint(model.start_latitude, model.start_longitude, model.start_label or ""),
            end=GeoPoint(model.end_latitude, model.end_longitude, model.end_label or ""),
            via_points=tuple(_point_from_json(p) for p in model.via_points or []),
            path=tuple(_point_from_json(p) for p in model.path or []),
            corridor_km=model.corridor_km,
            covered_pincodes=frozenset(model.covered_pincodes or []),
            cutoff_time=model.cutoff_time,
            default_driver_id=model.default_driver_id,
            default_vehicle_id=model.default_vehicle_id,
            is_active=model.is_active,
            version=model.version,
        )
        self._uow.register_aggregate(master)
        return master


def _member_select() -> Select[Any]:
    return (
        select(
            CustomerAddressModel.id,
            CustomerAddressModel.customer_id,
            CustomerModel.full_name,
            CustomerModel.phone_number,
            CustomerAddressModel.line_1,
            CustomerAddressModel.area,
            CustomerAddressModel.city,
            CustomerAddressModel.pincode,
            CustomerAddressModel.latitude,
            CustomerAddressModel.longitude,
        )
        .join(CustomerModel, CustomerModel.id == CustomerAddressModel.customer_id)
        .where(CustomerModel.is_deleted.is_(False))
    )


def _members(result: Result[Any]) -> list[MasterRouteMember]:
    return [
        MasterRouteMember(
            address_id=row[0],
            customer_id=row[1],
            customer_name=row[2],
            phone_number=row[3],
            line_1=row[4],
            area=row[5],
            city=row[6],
            pincode=row[7],
            latitude=None if row[8] is None else float(row[8]),
            longitude=None if row[9] is None else float(row[9]),
        )
        for row in result.all()
    ]
