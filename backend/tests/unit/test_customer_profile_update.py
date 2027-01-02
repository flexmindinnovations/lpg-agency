"""Editing a customer's profile (feature 94, BR-41).

The phone is fixed once the customer has an app login; the customer type and
the branch are fixed once KYC is verified. An unchanged value is never a
change, so saving a profile with the stored values always goes through.
"""

from __future__ import annotations

import uuid
from datetime import date
from unittest.mock import AsyncMock, MagicMock

import pytest

from lpg.application.common.errors import (
    CustomerPhoneLockedError,
    CustomerProfileLockedError,
    DuplicateLpgSubsidyIdError,
    DuplicatePhoneError,
    NotFoundError,
)
from lpg.application.customer.use_cases import (
    UpdateCustomerProfileCommand,
    UpdateCustomerProfileUseCase,
)
from lpg.domain.common.base import InvariantViolation
from lpg.domain.customer.customer import Customer

PHONE = "+919876543210"
NEW_PHONE = "+919876500001"
BRANCH = uuid.uuid4()
OTHER_BRANCH = uuid.uuid4()


def _customer(
    *,
    has_login: bool = False,
    kyc_status: str = "pending",
    customer_type: str = "domestic",
    status: str = "active",
) -> Customer:
    return Customer(
        customer_id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        branch_id=BRANCH,
        consumer_number="CN-000007",
        full_name="Mohammad Imran",
        phone_number=PHONE,
        customer_type=customer_type,
        contact_person="Manager" if customer_type == "commercial" else None,
        kyc_status=kyc_status,
        status=status,
        identity_user_id=uuid.uuid4() if has_login else None,
    )


def _command(customer: Customer, **changes: object) -> UpdateCustomerProfileCommand:
    values: dict[str, object] = {
        "customer_id": customer.id,
        "branch_id": customer.branch_id,
        "full_name": customer.full_name,
        "phone_number": customer.phone_number,
        "customer_type": customer.customer_type,
        "status": customer.status,
        "contact_person": customer.contact_person,
    }
    values.update(changes)
    return UpdateCustomerProfileCommand(**values)  # type: ignore[arg-type]


@pytest.fixture
def repo() -> MagicMock:
    repository = MagicMock()
    repository.get_by_id = AsyncMock(return_value=None)
    repository.get_by_phone = AsyncMock(return_value=None)
    repository.get_by_lpg_subsidy_id = AsyncMock(return_value=None)
    repository.save = AsyncMock()
    return repository


@pytest.fixture
def uow() -> MagicMock:
    unit_of_work = MagicMock()
    unit_of_work.commit = AsyncMock()
    return unit_of_work


async def _run(repo: MagicMock, uow: MagicMock, customer: Customer, **changes: object) -> Customer:
    repo.get_by_id.return_value = customer
    return await UpdateCustomerProfileUseCase(repo, uow).execute(_command(customer, **changes))


class TestHasAppLogin:
    def test_false_until_the_customer_has_a_login(self) -> None:
        assert _customer().has_app_login is False

    def test_true_once_the_customer_has_a_login(self) -> None:
        assert _customer(has_login=True).has_app_login is True


class TestEverythingElseIsEditable:
    async def test_saves_the_details_and_keeps_number_status_and_kyc(self, repo, uow) -> None:
        customer = _customer(kyc_status="verified")

        updated = await _run(
            repo,
            uow,
            customer,
            full_name="Mohammad Imran Shaikh",
            alternate_mobile="+919876500002",
            email="imran@example.com",
            date_of_birth=date(1990, 4, 2),
            lpg_subsidy_id="12345678901234567",
        )

        assert updated.full_name == "Mohammad Imran Shaikh"
        assert updated.alternate_mobile == "+919876500002"
        assert updated.email == "imran@example.com"
        assert updated.date_of_birth == date(1990, 4, 2)
        assert updated.lpg_subsidy_id == "12345678901234567"
        # Not changed by a profile edit: they have their own actions.
        assert updated.consumer_number == "CN-000007"
        assert updated.kyc_status == "verified"
        assert updated.status == "active"
        repo.save.assert_awaited_once_with(updated)
        uow.commit.assert_awaited_once()

    async def test_an_unknown_customer_is_not_found(self, repo, uow) -> None:
        customer = _customer()
        repo.get_by_id.return_value = None

        with pytest.raises(NotFoundError):
            await UpdateCustomerProfileUseCase(repo, uow).execute(_command(customer))

    async def test_the_business_rules_of_a_customer_still_hold(self, repo, uow) -> None:
        domestic = _customer()
        with pytest.raises(InvariantViolation, match="GSTIN"):
            await _run(repo, uow, domestic, gstin="27AAPFU0939F1ZV")

        business = _customer(customer_type="commercial")
        with pytest.raises(InvariantViolation, match="Contact person"):
            await _run(repo, uow, business, contact_person=None)

        repo.save.assert_not_awaited()

    async def test_the_lpg_subsidy_id_must_stay_unique(self, repo, uow) -> None:
        customer = _customer()
        repo.get_by_lpg_subsidy_id.return_value = _customer()

        with pytest.raises(DuplicateLpgSubsidyIdError):
            await _run(repo, uow, customer, lpg_subsidy_id="12345678901234567")


class TestPhoneIsFixedAfterFirstSignIn:
    async def test_can_be_corrected_before_the_customer_has_signed_in(self, repo, uow) -> None:
        customer = _customer(has_login=False)

        updated = await _run(repo, uow, customer, phone_number=NEW_PHONE)

        assert updated.phone_number == NEW_PHONE
        repo.save.assert_awaited_once()

    async def test_a_new_number_must_not_belong_to_another_customer(self, repo, uow) -> None:
        customer = _customer(has_login=False)
        repo.get_by_phone.return_value = _customer()

        with pytest.raises(DuplicatePhoneError):
            await _run(repo, uow, customer, phone_number=NEW_PHONE)

        repo.save.assert_not_awaited()

    async def test_is_refused_after_the_customer_has_signed_in(self, repo, uow) -> None:
        customer = _customer(has_login=True)

        with pytest.raises(CustomerPhoneLockedError) as refused:
            await _run(repo, uow, customer, phone_number=NEW_PHONE)

        assert "signed in" in refused.value.message
        repo.save.assert_not_awaited()
        uow.commit.assert_not_awaited()

    async def test_a_refused_change_does_not_reveal_whether_the_number_is_taken(
        self, repo, uow
    ) -> None:
        customer = _customer(has_login=True)
        repo.get_by_phone.return_value = _customer()  # another customer has it

        with pytest.raises(CustomerPhoneLockedError):
            await _run(repo, uow, customer, phone_number=NEW_PHONE)

        repo.get_by_phone.assert_not_awaited()

    async def test_the_message_names_neither_number(self, repo, uow) -> None:
        customer = _customer(has_login=True)

        with pytest.raises(CustomerPhoneLockedError) as refused:
            await _run(repo, uow, customer, phone_number=NEW_PHONE)

        assert PHONE not in refused.value.message
        assert NEW_PHONE not in refused.value.message

    async def test_saving_the_same_number_after_sign_in_is_not_a_change(self, repo, uow) -> None:
        customer = _customer(has_login=True)

        updated = await _run(repo, uow, customer, email="imran@example.com")

        assert updated.phone_number == PHONE
        assert updated.email == "imran@example.com"
        repo.save.assert_awaited_once()

    async def test_other_details_can_change_after_sign_in(self, repo, uow) -> None:
        customer = _customer(has_login=True)

        updated = await _run(
            repo, uow, customer, alternate_mobile="+919876500002", full_name="Imran Shaikh"
        )

        assert updated.alternate_mobile == "+919876500002"
        assert updated.full_name == "Imran Shaikh"


class TestTypeAndBranchAreFixedAfterKycIsVerified:
    @pytest.mark.parametrize("kyc_status", ["pending", "rejected", "expired"])
    async def test_can_change_before_kyc_is_verified(self, repo, uow, kyc_status: str) -> None:
        customer = _customer(kyc_status=kyc_status)

        updated = await _run(
            repo,
            uow,
            customer,
            customer_type="commercial",
            contact_person="Manager",
            branch_id=OTHER_BRANCH,
        )

        assert updated.customer_type == "commercial"
        assert updated.branch_id == OTHER_BRANCH

    async def test_a_type_change_is_refused_once_verified(self, repo, uow) -> None:
        customer = _customer(kyc_status="verified")

        with pytest.raises(CustomerProfileLockedError) as refused:
            await _run(repo, uow, customer, customer_type="commercial", contact_person="Manager")

        assert "after KYC is verified" in refused.value.message
        repo.save.assert_not_awaited()

    async def test_a_branch_change_is_refused_once_verified(self, repo, uow) -> None:
        customer = _customer(kyc_status="verified")

        with pytest.raises(CustomerProfileLockedError):
            await _run(repo, uow, customer, branch_id=OTHER_BRANCH)

        repo.save.assert_not_awaited()
        uow.commit.assert_not_awaited()

    async def test_unchanged_type_and_branch_are_fine_once_verified(self, repo, uow) -> None:
        customer = _customer(kyc_status="verified", customer_type="commercial")

        updated = await _run(repo, uow, customer, full_name="Imran Traders")

        assert updated.full_name == "Imran Traders"
        assert updated.customer_type == "commercial"
        assert updated.branch_id == BRANCH

    async def test_both_locks_can_apply_at_once_and_the_phone_is_reported_first(
        self, repo, uow
    ) -> None:
        customer = _customer(has_login=True, kyc_status="verified")

        with pytest.raises(CustomerPhoneLockedError):
            await _run(repo, uow, customer, phone_number=NEW_PHONE, branch_id=OTHER_BRANCH)
