"""Pydantic models for `api/v1/routers/invoice_template.py` (ADR-086)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

InvoiceLayoutName = Literal["clean", "business", "household"]


class InvoiceTemplateChoices(BaseModel):
    domestic_layout: InvoiceLayoutName = "clean"
    business_layout: InvoiceLayoutName = "clean"
    accent_color: str = Field(default="#1f3a93", max_length=7)
    show_bank_details: bool = True
    show_upi_qr: bool = True
    show_hsn_summary: bool = True


class InvoiceTemplateResponse(InvoiceTemplateChoices):
    #: Short-lived links to the saved images; null when none is set.
    logo_url: str | None = None
    signature_url: str | None = None


class PreviewInvoiceTemplateRequest(InvoiceTemplateChoices):
    customer_type: Literal["domestic", "business"] = "domestic"
