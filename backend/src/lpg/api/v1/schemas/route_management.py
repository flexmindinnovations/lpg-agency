"""Pydantic models for `api/v1/routers/route_management.py` (feature 82)."""

from __future__ import annotations

import uuid
from datetime import date, datetime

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
