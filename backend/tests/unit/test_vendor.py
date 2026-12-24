"""Unit tests for the Vendor aggregate (feature 84)."""

from __future__ import annotations

import uuid

import pytest

from lpg.domain.common.base import InvariantViolation
from lpg.domain.inventory.vendor import (
    Vendor,
    VendorActivationChanged,
    VendorDetails,
    VendorDetailsUpdated,
    VendorRegistered,
)

# A real-format GSTIN (Maharashtra) with a valid check character.
GSTIN_MH = "27AAPFU0939F1ZV"


def _details(**overrides: object) -> VendorDetails:
    fields: dict[str, object] = {
        "name": "IOCL Taloja Bottling Plant",
        "omc": "iocl",
        "phone": "98765 43210",
    }
    fields.update(overrides)
    return VendorDetails(**fields)  # type: ignore[arg-type]


def _vendor(**overrides: object) -> Vendor:
    return Vendor(vendor_id=uuid.uuid4(), tenant_id=uuid.uuid4(), details=_details(**overrides))


def _is_active(vendor: Vendor) -> bool:
    """Read through a function so the type checker does not carry an earlier assert's narrowing."""
    return vendor.is_active


class TestRegistration:
    def test_a_minimal_vendor_is_valid_and_active(self) -> None:
        vendor = _vendor()

        assert vendor.name == "IOCL Taloja Bottling Plant"
        assert vendor.omc == "iocl"
        assert vendor.is_active is True
        assert vendor.details.phone == "+919876543210"

    def test_registration_records_an_event(self) -> None:
        vendor = _vendor()

        assert [type(e) for e in vendor.events] == [VendorRegistered]

    def test_a_vendor_loaded_from_storage_records_no_event(self) -> None:
        vendor = Vendor(
            vendor_id=uuid.uuid4(),
            tenant_id=uuid.uuid4(),
            details=_details(),
            is_new=False,
        )

        assert not vendor.events

    def test_text_is_trimmed_and_blank_becomes_none(self) -> None:
        vendor = _vendor(name="  BPCL   Uran  Plant ", contact_person="   ", notes=" call first ")

        assert vendor.name == "BPCL Uran Plant"
        assert vendor.details.contact_person is None
        assert vendor.details.notes == "call first"

    def test_omc_is_stored_lower_case(self) -> None:
        assert _vendor(omc=" HPCL ").omc == "hpcl"

    def test_a_private_supplier_brand_is_accepted(self) -> None:
        assert _vendor(omc="Supergas").omc == "supergas"


class TestRequiredFields:
    @pytest.mark.parametrize("name", ["", "   "])
    def test_name_is_required(self, name: str) -> None:
        with pytest.raises(InvariantViolation, match="name"):
            _vendor(name=name)

    def test_name_has_a_length_limit(self) -> None:
        with pytest.raises(InvariantViolation, match="at most 200"):
            _vendor(name="x" * 201)

    def test_omc_must_be_known(self) -> None:
        with pytest.raises(InvariantViolation, match="Unknown OMC"):
            _vendor(omc="shell")

    @pytest.mark.parametrize("phone", ["", "12345", "abcdefghij"])
    def test_phone_must_be_valid(self, phone: str) -> None:
        with pytest.raises(InvariantViolation, match="phone"):
            _vendor(phone=phone)

    @pytest.mark.parametrize(
        ("raw", "stored"),
        [
            ("9876543210", "+919876543210"),
            ("09876543210", "+919876543210"),
            ("+91 98765-43210", "+919876543210"),
            ("+14155550123", "+14155550123"),
        ],
    )
    def test_phone_is_stored_in_e164(self, raw: str, stored: str) -> None:
        assert _vendor(phone=raw).details.phone == stored


class TestOptionalIdentifiers:
    def test_gstin_pan_ifsc_pin_are_normalised(self) -> None:
        vendor = _vendor(
            gstin=f" {GSTIN_MH.lower()} ",
            pan="aapfu 0939f",
            bank_ifsc="hdfc0001234",
            bank_account_number="1234 5678 9012",
            pincode="410 208",
        )

        assert vendor.details.gstin == GSTIN_MH
        assert vendor.details.pan == "AAPFU0939F"
        assert vendor.details.bank_ifsc == "HDFC0001234"
        assert vendor.details.bank_account_number == "123456789012"
        assert vendor.details.pincode == "410208"

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("gstin", "27AAPFU0939F1ZX"),  # wrong check character
            ("gstin", "not-a-gstin"),
            ("pan", "12345ABCDE"),
            ("bank_ifsc", "HDFC1001234"),  # the fifth character must be 0
            ("bank_account_number", "12ab"),
            ("pincode", "012345"),
            ("pincode", "4102"),
            ("email", "not-an-email"),
        ],
    )
    def test_a_malformed_identifier_is_refused(self, field: str, value: str) -> None:
        with pytest.raises(InvariantViolation):
            _vendor(**{field: value})

    def test_email_is_stored_lower_case(self) -> None:
        assert _vendor(email="Sales@Plant.Example").details.email == "sales@plant.example"


class TestState:
    def test_state_may_be_given_by_name_or_code(self) -> None:
        assert _vendor(state_code="Maharashtra").details.state_code == "27"
        assert _vendor(state_code="27").details.state_code == "27"

    def test_an_unknown_state_is_refused(self) -> None:
        with pytest.raises(InvariantViolation, match="not a GST state"):
            _vendor(state_code="Atlantis")

    def test_state_is_taken_from_the_gstin_when_not_given(self) -> None:
        assert _vendor(gstin=GSTIN_MH).details.state_code == "27"

    def test_a_gstin_and_state_that_disagree_are_refused(self) -> None:
        with pytest.raises(InvariantViolation, match="registered in Maharashtra"):
            _vendor(gstin=GSTIN_MH, state_code="Gujarat")

    def test_a_gstin_and_state_that_agree_are_accepted(self) -> None:
        assert _vendor(gstin=GSTIN_MH, state_code="27").details.gstin == GSTIN_MH


class TestUpdateAndActivation:
    def test_update_replaces_the_details_with_the_same_checks(self) -> None:
        vendor = _vendor()

        vendor.update_details(_details(name="BPCL Uran Plant", omc="bpcl"))

        assert vendor.name == "BPCL Uran Plant"
        assert vendor.omc == "bpcl"
        with pytest.raises(InvariantViolation):
            vendor.update_details(_details(omc="shell"))
        assert vendor.omc == "bpcl"  # a refused update changes nothing

    def test_update_records_an_event(self) -> None:
        vendor = _vendor()
        vendor.clear_events()

        vendor.update_details(_details(name="Renamed"))

        assert [type(e) for e in vendor.events] == [VendorDetailsUpdated]

    def test_deactivate_and_activate_are_idempotent(self) -> None:
        vendor = _vendor()
        vendor.clear_events()

        vendor.deactivate()
        vendor.deactivate()
        assert vendor.is_active is False
        assert [type(e) for e in vendor.events] == [VendorActivationChanged]

        vendor.activate()
        vendor.activate()
        assert _is_active(vendor) is True
        assert len(vendor.events) == 2
