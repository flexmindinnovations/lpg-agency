"""Vendor aggregate root: a cylinder supplier (an OMC, one of its bottling
plants or a distributor depot) that goods are received from.

Feature 84. A vendor is a master record; `GoodsReceiptNote` points at one.
Everything is validated and normalised here so the same rules apply whether a
vendor arrives from the API, an import or a test: a GSTIN, PAN, IFSC, PIN or
phone that reaches storage is already in its stored form.
"""

from __future__ import annotations

import re
import uuid  # noqa: TC003
from dataclasses import dataclass, replace

from lpg.domain.common.base import AggregateRoot, DomainEvent, InvariantViolation
from lpg.domain.common.gst import GST_STATE_CODES, normalize_gstin, state_code_for
from lpg.domain.common.phone import normalize_phone_number
from lpg.domain.inventory.inventory_location import OMC_CODES

NAME_MAX_LENGTH = 200

_PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
_IFSC_RE = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")
_PINCODE_RE = re.compile(r"^[1-9][0-9]{5}$")
_BANK_ACCOUNT_RE = re.compile(r"^[0-9]{6,18}$")
_E164_RE = re.compile(r"^\+[1-9][0-9]{7,14}$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_SEPARATORS_RE = re.compile(r"[\s-]")

_TEXT_LIMITS: dict[str, int] = {
    "plant_code": 50,
    "contact_person": 200,
    "email": 254,
    "address_line": 500,
    "city": 100,
    "payment_terms": 200,
    "bank_name": 200,
    "notes": 1000,
}


# ---------------------------------------------------------------------------
# Domain events
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class VendorRegistered(DomainEvent):
    vendor_id: uuid.UUID
    tenant_id: uuid.UUID
    name: str
    omc: str


@dataclass(frozen=True, slots=True)
class VendorDetailsUpdated(DomainEvent):
    vendor_id: uuid.UUID
    name: str
    omc: str


@dataclass(frozen=True, slots=True)
class VendorActivationChanged(DomainEvent):
    vendor_id: uuid.UUID
    is_active: bool


# ---------------------------------------------------------------------------
# Details
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class VendorDetails:
    """Everything an admin can edit on a vendor. Build one with raw input and
    hand it to `Vendor(...)` or `Vendor.update_details(...)`: it is validated
    and normalised there, never trusted as given."""

    name: str
    omc: str
    phone: str
    plant_code: str | None = None
    contact_person: str | None = None
    email: str | None = None
    address_line: str | None = None
    city: str | None = None
    state_code: str | None = None
    pincode: str | None = None
    gstin: str | None = None
    pan: str | None = None
    payment_terms: str | None = None
    bank_name: str | None = None
    bank_account_number: str | None = None
    bank_ifsc: str | None = None
    notes: str | None = None


def _blank_to_none(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = " ".join(value.split())
    return cleaned or None


def _text(field: str, value: str | None) -> str | None:
    cleaned = _blank_to_none(value)
    if cleaned is not None and len(cleaned) > _TEXT_LIMITS[field]:
        label = field.replace("_", " ").capitalize()
        msg = f"{label} must be at most {_TEXT_LIMITS[field]} characters."
        raise InvariantViolation(msg, field=field)
    return cleaned


def _pattern(field: str, value: str | None, pattern: re.Pattern[str], hint: str) -> str | None:
    cleaned = _blank_to_none(value)
    if cleaned is None:
        return None
    compact = _SEPARATORS_RE.sub("", cleaned).upper()
    if not pattern.match(compact):
        raise InvariantViolation(hint, field=field)
    return compact


def _name(value: str) -> str:
    cleaned = " ".join((value or "").split())
    if not cleaned:
        msg = "Vendor name must not be empty."
        raise InvariantViolation(msg, field="name")
    if len(cleaned) > NAME_MAX_LENGTH:
        msg = f"Vendor name must be at most {NAME_MAX_LENGTH} characters."
        raise InvariantViolation(msg, field="name")
    return cleaned


def _omc(value: str) -> str:
    code = (value or "").strip().lower()
    if code not in OMC_CODES:
        msg = f"Unknown OMC '{value}'. Choose one of: {', '.join(sorted(OMC_CODES)).upper()}."
        raise InvariantViolation(msg, field="omc")
    return code


def _phone(value: str) -> str:
    normalized = normalize_phone_number(value or "")
    if not _E164_RE.match(normalized):
        msg = "Enter a valid phone number, for example 98765 43210."
        raise InvariantViolation(msg, field="phone")
    return normalized


def _email(value: str | None) -> str | None:
    cleaned = _text("email", value)
    if cleaned is not None and not _EMAIL_RE.match(cleaned):
        msg = "Enter a valid email address."
        raise InvariantViolation(msg, field="email")
    return cleaned.lower() if cleaned else None


def _state_code(value: str | None) -> str | None:
    cleaned = _blank_to_none(value)
    if cleaned is None:
        return None
    code = state_code_for(cleaned)
    if code is None or code not in GST_STATE_CODES:
        msg = f"'{cleaned}' is not a GST state or union territory."
        raise InvariantViolation(msg, field="state_code")
    return code


def normalise_details(details: VendorDetails) -> VendorDetails:
    """Validate `details` and return them in stored form.

    A GSTIN carries its state in its first two digits: when only the GSTIN is
    given the state is taken from it, and when both are given they must agree.
    """
    state_code = _state_code(details.state_code)
    gstin = _blank_to_none(details.gstin)
    if gstin is not None:
        gstin = normalize_gstin(_SEPARATORS_RE.sub("", gstin))
        if state_code is None:
            state_code = gstin[:2]
        elif state_code != gstin[:2]:
            msg = (
                f"The GSTIN is registered in {GST_STATE_CODES[gstin[:2]]}, "
                f"but the state is {GST_STATE_CODES[state_code]}."
            )
            raise InvariantViolation(msg, field="gstin")
    return replace(
        details,
        name=_name(details.name),
        omc=_omc(details.omc),
        phone=_phone(details.phone),
        plant_code=_text("plant_code", details.plant_code),
        contact_person=_text("contact_person", details.contact_person),
        email=_email(details.email),
        address_line=_text("address_line", details.address_line),
        city=_text("city", details.city),
        state_code=state_code,
        pincode=_pattern(
            "pincode",
            details.pincode,
            _PINCODE_RE,
            "PIN code must be 6 digits and cannot start with 0.",
        ),
        gstin=gstin,
        pan=_pattern(
            "pan", details.pan, _PAN_RE, "PAN must be 10 characters, for example ABCDE1234F."
        ),
        payment_terms=_text("payment_terms", details.payment_terms),
        bank_name=_text("bank_name", details.bank_name),
        bank_account_number=_pattern(
            "bank_account_number",
            details.bank_account_number,
            _BANK_ACCOUNT_RE,
            "Bank account number must be 6 to 18 digits.",
        ),
        bank_ifsc=_pattern(
            "bank_ifsc",
            details.bank_ifsc,
            _IFSC_RE,
            "IFSC must be 11 characters, for example HDFC0001234.",
        ),
        notes=_text("notes", details.notes),
    )


# ---------------------------------------------------------------------------
# Aggregate root
# ---------------------------------------------------------------------------


class Vendor(AggregateRoot):
    """A cylinder supplier.

    Invariants: a non-empty name, a known OMC and a valid phone; any optional
    identifier that is present is in its valid, normalised form; a GSTIN and
    a state never disagree. Uniqueness of the name and GSTIN per tenant is
    application-layer (it needs a query).
    """

    __slots__ = ("_details", "_is_active", "_tenant_id")

    def __init__(
        self,
        *,
        vendor_id: uuid.UUID,
        tenant_id: uuid.UUID,
        details: VendorDetails,
        is_active: bool = True,
        version: int = 1,
        is_new: bool = True,
    ) -> None:
        super().__init__(vendor_id, version=version)
        self._tenant_id = tenant_id
        self._details = normalise_details(details)
        self._is_active = is_active
        if is_new:
            self.record_event(
                VendorRegistered(
                    vendor_id=vendor_id,
                    tenant_id=tenant_id,
                    name=self._details.name,
                    omc=self._details.omc,
                )
            )

    @property
    def tenant_id(self) -> uuid.UUID:
        return self._tenant_id

    @property
    def details(self) -> VendorDetails:
        return self._details

    @property
    def name(self) -> str:
        return self._details.name

    @property
    def omc(self) -> str:
        return self._details.omc

    @property
    def gstin(self) -> str | None:
        return self._details.gstin

    @property
    def is_active(self) -> bool:
        return self._is_active

    def update_details(self, details: VendorDetails) -> None:
        """Replace the vendor's details. The same validation as registration."""
        self._details = normalise_details(details)
        self.record_event(
            VendorDetailsUpdated(vendor_id=self.id, name=self._details.name, omc=self._details.omc)
        )

    def deactivate(self) -> None:
        """Stop offering the vendor on new receipts; old receipts keep it."""
        if not self._is_active:
            return
        self._is_active = False
        self.record_event(VendorActivationChanged(vendor_id=self.id, is_active=False))

    def activate(self) -> None:
        if self._is_active:
            return
        self._is_active = True
        self.record_event(VendorActivationChanged(vendor_id=self.id, is_active=True))
