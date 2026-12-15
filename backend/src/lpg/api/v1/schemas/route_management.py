"""Pydantic models for `api/v1/routers/route_management.py` (feature 82)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, time

from pydantic import BaseModel, ConfigDict, Field, field_validator

_PINCODE = r"^[1-9][0-9]{5}$"


class GeoPointSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    label: str = Field(default="", max_length=200)


class PlaceSuggestionResponse(BaseModel):
    label: str
    latitude: float
    longitude: float
    pincode: str | None = None


class PlaceSearchResponse(BaseModel):
    items: list[PlaceSuggestionResponse]
    #: The credit the map provider's free plan requires next to the results.
    attribution: str = "Search by LocationIQ.com"


class RoutePlanResponse(BaseModel):
    """A route's plan. The road path itself is left out (hundreds of points)."""

    model_config = ConfigDict(from_attributes=True)

    number: str
    start: GeoPointSchema
    end: GeoPointSchema
    via_points: list[GeoPointSchema] = Field(default_factory=list)
    corridor_km: float
    cutoff_at: datetime | None = None
    repeat_of: uuid.UUID | None = None
    #: The master route this trip is a day's run of; None for a one-off.
    master_route_id: uuid.UUID | None = None
    covered_pincodes: list[str] = Field(default_factory=list)
    #: Whether a road path was drawn (otherwise the straight line is used).
    has_path: bool = False

    @field_validator("covered_pincodes", mode="before")
    @classmethod
    def _sorted(cls, value: object) -> object:
        return sorted(value) if isinstance(value, (set, frozenset)) else value


class CreateRouteRequest(BaseModel):
    branch_id: uuid.UUID
    driver_id: uuid.UUID
    vehicle_id: uuid.UUID
    #: The business day (India time) the route runs.
    route_date: date
    start: GeoPointSchema
    end: GeoPointSchema
    via_points: list[GeoPointSchema] = Field(default_factory=list, max_length=20)
    corridor_km: float | None = Field(default=None, gt=0, le=25)
    #: Orders after this moment do not join. Omitted = the agency's default
    #: cutoff time, if it has one.
    cutoff_at: datetime | None = None
    covered_pincodes: list[str] = Field(default_factory=list, max_length=200)

    @field_validator("covered_pincodes")
    @classmethod
    def _pincodes(cls, value: list[str]) -> list[str]:
        import re

        for pincode in value:
            if not re.fullmatch(_PINCODE, pincode):
                msg = f"'{pincode}' is not a 6-digit pincode."
                raise ValueError(msg)
        return value


class CopyRouteRequest(BaseModel):
    route_date: date
    #: Omitted = the same driver and vehicle as the route being repeated.
    driver_id: uuid.UUID | None = None
    vehicle_id: uuid.UUID | None = None


class AddressNeedingLocationResponse(BaseModel):
    address_id: uuid.UUID
    customer_id: uuid.UUID
    customer_name: str
    phone_number: str
    line_1: str
    area: str | None = None
    city: str | None = None
    pincode: str | None = None
    #: What is missing: "pin" (no map pin) and/or "pincode".
    missing: list[str]


class AddressNeedingLocationPageResponse(BaseModel):
    items: list[AddressNeedingLocationResponse]
    total: int


# ---------------------------------------------------------------------------
# Master routes (ADR-084)
# ---------------------------------------------------------------------------


def _check_pincodes(value: list[str]) -> list[str]:
    import re

    for pincode in value:
        if not re.fullmatch(_PINCODE, pincode):
            msg = f"'{pincode}' is not a 6-digit pincode."
            raise ValueError(msg)
    return value


class MasterRouteRequest(BaseModel):
    """Create or edit a master route. Editing sends the whole thing again."""

    #: Only used on create; a master route stays in its branch.
    branch_id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=120)
    start: GeoPointSchema
    end: GeoPointSchema
    via_points: list[GeoPointSchema] = Field(default_factory=list, max_length=20)
    corridor_km: float | None = Field(default=None, gt=0, le=25)
    covered_pincodes: list[str] = Field(default_factory=list, max_length=200)
    #: India time of day the route stops taking orders; omitted = the agency's default.
    cutoff_time: time | None = None
    default_driver_id: uuid.UUID | None = None
    default_vehicle_id: uuid.UUID | None = None

    @field_validator("covered_pincodes")
    @classmethod
    def _pincodes(cls, value: list[str]) -> list[str]:
        return _check_pincodes(value)


class MasterRouteActiveRequest(BaseModel):
    is_active: bool


class MasterRouteResponse(BaseModel):
    id: uuid.UUID
    branch_id: uuid.UUID
    name: str
    start: GeoPointSchema
    end: GeoPointSchema
    via_points: list[GeoPointSchema] = Field(default_factory=list)
    corridor_km: float
    covered_pincodes: list[str] = Field(default_factory=list)
    cutoff_time: time | None = None
    default_driver_id: uuid.UUID | None = None
    default_vehicle_id: uuid.UUID | None = None
    is_active: bool
    has_path: bool = False
    #: Delivery addresses that always ride this master route.
    member_count: int = 0
    #: Trips (not cancelled) of this master route on the day asked about.
    trips_on_day: int = 0
    version: int


class MasterRouteListResponse(BaseModel):
    items: list[MasterRouteResponse]


class MasterRouteMemberResponse(BaseModel):
    address_id: uuid.UUID
    customer_id: uuid.UUID
    customer_name: str
    phone_number: str
    line_1: str
    area: str | None = None
    city: str | None = None
    pincode: str | None = None


class MasterRouteDetailResponse(BaseModel):
    master_route: MasterRouteResponse
    members: list[MasterRouteMemberResponse]


class AddMasterRouteMembersRequest(BaseModel):
    """Add a customer's addresses (all of them, or just `address_ids`), or a
    list of address ids."""

    customer_id: uuid.UUID | None = None
    address_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)

    def has_target(self) -> bool:
        return self.customer_id is not None or bool(self.address_ids)


class StartMasterRouteRequest(BaseModel):
    #: The business day (India time) the trip runs.
    route_date: date
    #: Omitted = the master route's suggested driver / van.
    driver_id: uuid.UUID | None = None
    vehicle_id: uuid.UUID | None = None
    #: Omitted = the master route's cutoff time that day, else the agency's.
    cutoff_at: datetime | None = None
