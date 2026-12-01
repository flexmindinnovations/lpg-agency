"""Rules for an agency's own WhatsApp setup (ADR-080): validation, blank-keeps,
write-only secrets and rotation. In-memory repository, no database."""

from __future__ import annotations

import uuid

import pytest

from lpg.application.common.errors import NotFoundError, ValidationError
from lpg.application.whatsapp.credentials import (
    RemoveWhatsAppCredentialsUseCase,
    RotateWhatsAppWebhookUseCase,
    SetWhatsAppCredentialsCommand,
    SetWhatsAppCredentialsUseCase,
    StoredWhatsAppCredentials,
    to_settings,
)

TENANT = uuid.uuid4()
TOKEN = "EAAG" + "x" * 40
SECRET = "0123456789abcdef0123456789abcdef"


class _Repo:
    def __init__(self) -> None:
        self.row: StoredWhatsAppCredentials | None = None

    async def get(self) -> StoredWhatsAppCredentials | None:
        return self.row

    async def save(self, credentials: StoredWhatsAppCredentials) -> None:
        self.row = credentials

    async def delete(self) -> bool:
        had = self.row is not None
        self.row = None
        return had


class _Uow:
    committed = 0

    async def commit(self) -> None:
        self.committed += 1


def _cmd(**overrides: object) -> SetWhatsAppCredentialsCommand:
    values: dict[str, object] = {
        "tenant_id": TENANT,
        "updated_by": None,
        "phone_number_id": "104857392011",
        "access_token": TOKEN,
        "app_secret": SECRET,
    }
    values.update(overrides)
    return SetWhatsAppCredentialsCommand(**values)  # type: ignore[arg-type]


def _use_case(repo: _Repo) -> tuple[SetWhatsAppCredentialsUseCase, _Uow]:
    uow = _Uow()
    return SetWhatsAppCredentialsUseCase(repo, uow, fallback="none"), uow  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_save_generates_tokens_and_never_exposes_secrets() -> None:
    repo = _Repo()
    use_case, uow = _use_case(repo)
    result = await use_case.execute(_cmd(waba_id="2233445566"))
    assert result.configured
    assert result.source == "agency"
    assert result.has_access_token
    assert result.has_app_secret
    assert result.verify_token
    assert result.webhook_token
    assert result.waba_id == "2233445566"
    assert uow.committed == 1
    # The response view has no field that could hold a secret.
    assert TOKEN not in repr(result)
    assert SECRET not in repr(result)


@pytest.mark.asyncio
async def test_blank_secrets_keep_saved_values_and_tokens() -> None:
    repo = _Repo()
    use_case, _ = _use_case(repo)
    first = await use_case.execute(_cmd())
    await use_case.execute(_cmd(access_token="", app_secret="", phone_number_id="", enabled=False))
    assert repo.row is not None
    assert repo.row.access_token == TOKEN
    assert repo.row.app_secret == SECRET
    assert repo.row.phone_number_id == "104857392011"
    assert repo.row.enabled is False
    assert repo.row.verify_token == first.verify_token
    assert repo.row.webhook_token == first.webhook_token


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "overrides",
    [
        {"phone_number_id": "+91 98765 43210"},
        {"phone_number_id": "12"},
        {"waba_id": "abc"},
        {"access_token": "short token with spaces"},
        {"app_secret": "<script>alert(1)</script>"},
        {"access_token": ""},
        {"app_secret": ""},
    ],
)
async def test_invalid_input_is_refused_on_first_save(overrides: dict[str, object]) -> None:
    use_case, _ = _use_case(_Repo())
    with pytest.raises(ValidationError):
        await use_case.execute(_cmd(**overrides))


@pytest.mark.asyncio
async def test_waba_id_can_be_cleared_and_is_kept_when_omitted() -> None:
    repo = _Repo()
    use_case, _ = _use_case(repo)
    await use_case.execute(_cmd(waba_id="2233445566"))
    await use_case.execute(_cmd(waba_id=None))
    assert repo.row is not None
    assert repo.row.waba_id == "2233445566"
    await use_case.execute(_cmd(waba_id=""))
    assert repo.row.waba_id is None


@pytest.mark.asyncio
async def test_rotate_issues_new_urls_but_keeps_secrets() -> None:
    repo = _Repo()
    use_case, _ = _use_case(repo)
    first = await use_case.execute(_cmd())
    rotated = await RotateWhatsAppWebhookUseCase(repo, _Uow(), fallback="none").execute(  # type: ignore[arg-type]
        updated_by=None
    )
    assert rotated.webhook_token != first.webhook_token
    assert rotated.verify_token != first.verify_token
    assert repo.row is not None
    assert repo.row.access_token == TOKEN


@pytest.mark.asyncio
async def test_rotate_and_remove_need_a_saved_setup() -> None:
    repo = _Repo()
    with pytest.raises(NotFoundError):
        await RotateWhatsAppWebhookUseCase(repo, _Uow(), fallback="none").execute(  # type: ignore[arg-type]
            updated_by=None
        )
    with pytest.raises(NotFoundError):
        await RemoveWhatsAppCredentialsUseCase(repo, _Uow()).execute()  # type: ignore[arg-type]


def test_unconfigured_settings_report_the_fallback() -> None:
    view = to_settings(None, fallback="platform")
    assert not view.configured
    assert view.source == "platform"
    assert view.webhook_token == ""
