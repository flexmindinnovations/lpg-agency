"""Pydantic models for `api/v1/routers/whatsapp_settings.py` (ADR-080)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, SecretStr


class WhatsAppSettingsResponse(BaseModel):
    """Never carries a secret: "is it set" flags only. The verify token is a
    handshake string for Meta, shown so it can be copied."""

    configured: bool
    #: `agency` (own number), `platform` (shared platform credentials) or
    #: `none` (the WhatsApp assistant is off for this agency).
    source: Literal["agency", "platform", "none"]
    enabled: bool = False
    phone_number_id: str = ""
    waba_id: str = ""
    has_access_token: bool = False
    has_app_secret: bool = False
    verify_token: str = ""
    #: Callback URL path to register in Meta, relative to the site origin.
    #: Empty until the setup is saved.
    webhook_path: str = ""
    updated_at: datetime | None = None


class SetWhatsAppSettingsRequest(BaseModel):
    #: Leave blank to keep the saved number id.
    phone_number_id: str = Field(default="", max_length=40)
    #: Omit to keep the saved value; send an empty string to clear it.
    waba_id: str | None = Field(default=None, max_length=40)
    #: Leave blank to keep the saved token.
    access_token: SecretStr = SecretStr("")
    #: Leave blank to keep the saved secret.
    app_secret: SecretStr = SecretStr("")
    enabled: bool = True


class WhatsAppTestResponse(BaseModel):
    ok: bool
    message: str
    display_phone_number: str = ""
    verified_name: str = ""
