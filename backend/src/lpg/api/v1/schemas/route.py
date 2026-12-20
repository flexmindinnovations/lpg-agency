"""Pydantic request/response models for `api/v1/routers/route.py`."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from lpg.api.v1.schemas.route_management import RoutePlanResponse


class ProofOfDeliverySchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    otp_verified: bool
    signature_url: str | None = None
    photo_url: str | None = None
    gps_lat: float | None = None
    gps_lon: float | None = None


class RouteStopResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    route_id: uuid.UUID
    order_id: uuid.UUID
    #: The order's number (ORD000027), as the dashboard shows it.
    order_number: str | None = None
    sequence_number: int
    status: str
    failure_reason: str | None = None
    proof_of_delivery: ProofOfDeliverySchema | None = None


class RouteLoadLineResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    cylinder_type_id: uuid.UUID
    quantity: int


class RouteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    branch_id: uuid.UUID
    driver_id: uuid.UUID
    vehicle_id: uuid.UUID
    date: datetime
    status: str
    version: int
    stops: list[RouteStopResponse] = Field(default_factory=list)
    #: The van-load manifest (empty until the route is loaded) + the driver's
    #: confirmation timestamp. `cylinder_type` names are resolved client-side.
    loaded_lines: list[RouteLoadLineResponse] = Field(default_factory=list)
    load_confirmed_at: datetime | None = None
    #: Start, end, corridor and cutoff of a route made for route-based
    #: dispatch; `null` for a route planned the old way.
    plan: RoutePlanResponse | None = None


class RoutePageResponse(BaseModel):
    items: list[RouteResponse]
    total: int


class OptimizeRouteResponse(BaseModel):
    """AI Operational Intelligence, Horizon 1 Stage 5 — the result of
    `POST /routes/{id}/optimize`. `km_saved` is a heuristic straight-line
    (haversine) estimate, not a routed-road distance; `route` is the
    already-resequenced route (the reorder is applied immediately, not
    proposed for a separate accept step — fully reversible, since only
    sequence numbers moved)."""

    route: RouteResponse
    km_before: float
    km_after: float
    km_saved: float


class PlanRouteRequest(BaseModel):
    branch_id: uuid.UUID
    driver_id: uuid.UUID
    vehicle_id: uuid.UUID
    route_date: datetime | None = None


class AssignOrderRequest(BaseModel):
    order_id: uuid.UUID


class UpdateRouteStatusRequest(BaseModel):
    #: `loaded`/`reconciled` are deliberately excluded — they need
    #: cross-aggregate coordination only `POST .../load` and
    #: `POST .../reconcile` perform; see `UpdateRouteStatusUseCase`'s
    #: docstring.
    status: Literal["in_progress", "cancelled"]


class DriverLocationPingRequest(BaseModel):
    """A single GPS reading from the Driver App while a route is in progress."""

    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    heading: float | None = Field(default=None, ge=0, lt=360)
    speed_kph: float | None = Field(default=None, ge=0)
    accuracy_m: float | None = Field(default=None, ge=0)


class LoadVehicleLineRequest(BaseModel):
    cylinder_type_id: uuid.UUID
    quantity: int = Field(gt=0)


class LoadVehicleRequest(BaseModel):
    warehouse_id: uuid.UUID
    lines: list[LoadVehicleLineRequest] = Field(min_length=1)


class LoadAndDispatchRequest(BaseModel):
    """`POST /routes/{id}/load-and-dispatch` — the trip sheet in one step."""

    warehouse_id: uuid.UUID
    #: Confirmed orders to add; orders already on the trip are included anyway.
    order_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    #: Spare cylinders to carry on top of what the orders need.
    extra_lines: list[LoadVehicleLineRequest] = Field(default_factory=list, max_length=50)


class ReturnCountSlotResponse(BaseModel):
    """One line the driver counts. No expected quantity: a blind count."""

    model_config = ConfigDict(from_attributes=True)

    cylinder_type_id: uuid.UUID
    status: str


class RouteReturnCountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    route_id: uuid.UUID
    state: Literal["none", "pending", "approved"]
    slots: list[ReturnCountSlotResponse]


class ReturnCountLineRequest(BaseModel):
    cylinder_type_id: uuid.UUID
    status: str = Field(min_length=1, max_length=20)
    actual_quantity: int = Field(ge=0, le=100_000)


class RecordReturnCountRequest(BaseModel):
    lines: list[ReturnCountLineRequest] = Field(min_length=1, max_length=50)
