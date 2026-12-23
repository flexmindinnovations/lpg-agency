"""The audit trail records that a secret changed, never what it held."""

from __future__ import annotations

import pytest

from lpg.infrastructure.persistence.audit import _audit_value


@pytest.mark.parametrize(
    "column",
    ["password_hash", "token_hash", "webhook_token", "key_secret_encrypted", "bank_account_number"],
)
def test_secret_columns_are_redacted(column: str) -> None:
    assert _audit_value(column, "123456789012") == "[redacted]"


def test_an_empty_secret_is_left_empty() -> None:
    assert _audit_value("bank_account_number", None) is None


def test_ordinary_columns_are_kept() -> None:
    assert _audit_value("bank_ifsc", "HDFC0001234") == "HDFC0001234"
