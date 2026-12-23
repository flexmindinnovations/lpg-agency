"""Request and response bodies for `/vendors` (feature 84).

Requests only bound field sizes; the `Vendor` aggregate owns the real rules
(GSTIN, PAN, IFSC, PIN, phone, state) so an API call and any other caller are
held to the same ones.
"""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from lpg.domain.common.gst import state_name_for
from lpg.domain.inventory.vendor import Vendor, VendorDetails

OmcCode = Literal["iocl", "bpcl", "hpcl", "supergas", "other"]


class VendorRequest(BaseModel):
    """Every editable field of a vendor. Used to create one and to replace its
    details: an update sends the whole record, as the edit form does."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=300)
    omc: OmcCode
    phone: str = Field(max_length=40)
    plant_code: str | None = Field(default=None, max_length=100)
    contact_person: str | None = Field(default=None, max_length=300)
    email: str | None = Field(default=None, max_length=300)
    address_line: str | None = Field(default=None, max_length=600)
    city: str | None = Field(default=None, max_length=200)
    state_code: str | None = Field(
        default=None, max_length=60, description="A GST state code (27) or the state's name."
    )
    pincode: str | None = Field(default=None, max_length=20)
    gstin: str | None = Field(default=None, max_length=40)
    pan: str | None = Field(default=None, max_length=40)
    payment_terms: str | None = Field(default=None, max_length=300)
    bank_name: str | None = Field(default=None, max_length=300)
    bank_account_number: str | None = Field(default=None, max_length=40)
    bank_ifsc: str | None = Field(default=None, max_length=40)
    notes: str | None = Field(default=None, max_length=1100)

    def to_details(self) -> VendorDetails:
        return VendorDetails(**self.model_dump())


class SetVendorActiveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_active: bool


class VendorResponse(BaseModel):
    id: uuid.UUID
    name: str
    omc: OmcCode
    phone: str
    plant_code: str | None
    contact_person: str | None
    email: str | None
    address_line: str | None
    city: str | None
    state_code: str | None
    state_name: str | None
    pincode: str | None
    gstin: str | None
    pan: str | None
    payment_terms: str | None
    bank_name: str | None
    bank_account_masked: str | None = Field(description="Last four digits, e.g. ••••9012.")
    bank_account_number: str | None = Field(
        description="The full number. Sent only to people who may edit vendors."
    )
    bank_ifsc: str | None
    notes: str | None
    is_active: bool

    @classmethod
    def from_vendor(cls, vendor: Vendor, *, reveal_bank_account: bool) -> VendorResponse:
        details = vendor.details
        account = details.bank_account_number
        return cls(
            id=vendor.id,
            name=details.name,
            omc=details.omc,
            phone=details.phone,
            plant_code=details.plant_code,
            contact_person=details.contact_person,
            email=details.email,
            address_line=details.address_line,
            city=details.city,
            state_code=details.state_code,
            state_name=state_name_for(details.state_code),
            pincode=details.pincode,
            gstin=details.gstin,
            pan=details.pan,
            payment_terms=details.payment_terms,
            bank_name=details.bank_name,
            bank_account_masked=f"••••{account[-4:]}" if account else None,
            bank_account_number=account if reveal_bank_account else None,
            bank_ifsc=details.bank_ifsc,
            notes=details.notes,
            is_active=vendor.is_active,
        )


class VendorPageResponse(BaseModel):
    items: list[VendorResponse]
    total: int
    skip: int
    limit: int
