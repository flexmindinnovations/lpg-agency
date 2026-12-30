from __future__ import annotations

from datetime import datetime  # noqa: TC003
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class TenantHeader(BaseModel):
    """The supplier block of a tax invoice (CGST Rules, rule 46)."""

    model_config = ConfigDict(frozen=True)
    agency_name: str
    address_line_1: str = ""
    address_line_2: str = ""
    city: str = ""
    state: str = ""
    pincode: str = ""
    state_code: str = ""
    gstin: str = ""
    phone: str = ""


class CustomerInfo(BaseModel):
    model_config = ConfigDict(frozen=True)
    name: str
    consumer_number: str = ""
    address: str = ""
    phone: str = ""
    #: Set only for a GST-registered (B2B) customer.
    gstin: str = ""


class PrintLineItem(BaseModel):
    model_config = ConfigDict(frozen=True)
    description: str
    hsn_code: str = ""
    gst_rate_percent: Decimal | None = None
    quantity: int
    unit_price: Decimal
    subtotal: Decimal
    cgst_amount: Decimal = Decimal("0.00")
    sgst_amount: Decimal = Decimal("0.00")
    igst_amount: Decimal = Decimal("0.00")
    tax_amount: Decimal
    total_amount: Decimal


class PaymentInfo(BaseModel):
    """How the customer can pay, from the agency's payment profile (ADR-066).
    Every field is optional: an agency prints only what it has set up.
    """

    model_config = ConfigDict(frozen=True)
    account_holder: str = ""
    bank_name: str = ""
    account_number: str = ""
    ifsc: str = ""
    branch: str = ""
    upi_id: str = ""
    #: `upi://pay` link for the balance due; empty when nothing is due or
    #: the agency has no UPI ID. Rendered as the pay QR.
    upi_uri: str = ""
    footer_note: str = ""

    @property
    def has_bank_details(self) -> bool:
        return bool(self.account_number and self.ifsc)


class PrintPayment(BaseModel):
    model_config = ConfigDict(frozen=True)
    method: str
    amount: Decimal
    collected_at: datetime
    reference: str = ""


class HsnSummaryRow(BaseModel):
    """Tax totals for one HSN code at one rate."""

    model_config = ConfigDict(frozen=True)
    hsn_code: str
    gst_rate_percent: Decimal | None
    taxable: Decimal
    cgst_amount: Decimal
    sgst_amount: Decimal
    igst_amount: Decimal
    tax_amount: Decimal


class TemplateOptions(BaseModel):
    """The agency's presentation choices for this document (ADR-086)."""

    model_config = ConfigDict(frozen=True)
    layout: str = "clean"
    accent_color: str = "#1f3a93"
    show_bank_details: bool = True
    show_upi_qr: bool = True
    show_hsn_summary: bool = True
    logo_png: bytes = b""
    signature_png: bytes = b""


class InvoicePrintPayload(BaseModel):
    """Fully-resolved print payload for an invoice.

    Assembled by the application use case, not by the printing engine.
    The engine only renders — it never queries data.
    """

    model_config = ConfigDict(frozen=True)

    invoice_number: str
    #: The document's title, which a viewer offers as the file name.
    document_name: str = ""
    tenant_header: TenantHeader
    customer: CustomerInfo
    line_items: list[PrintLineItem]
    subtotal: Decimal
    cgst_amount: Decimal = Decimal("0.00")
    sgst_amount: Decimal = Decimal("0.00")
    igst_amount: Decimal = Decimal("0.00")
    tax_amount: Decimal
    total_amount: Decimal
    total_in_words: str = ""
    #: "36-Telangana" style, as GST invoices state the place of supply.
    place_of_supply: str = ""
    is_inter_state: bool = False
    amount_paid: Decimal = Decimal("0.00")
    balance_due: Decimal = Decimal("0.00")
    payment_status: str
    issued_at: datetime
    payment_info: PaymentInfo = PaymentInfo()
    order_number: str = ""
    payments: list[PrintPayment] = []
    emergency_helpline: str = ""
    template: TemplateOptions = TemplateOptions()
    #: A settings preview, marked so it cannot be mistaken for a bill.
    is_sample: bool = False

    @property
    def hsn_summary(self) -> list[HsnSummaryRow]:
        groups: dict[tuple[str, Decimal | None], list[PrintLineItem]] = {}
        for item in self.line_items:
            groups.setdefault((item.hsn_code, item.gst_rate_percent), []).append(item)
        return [
            HsnSummaryRow(
                hsn_code=hsn,
                gst_rate_percent=rate,
                taxable=sum((i.subtotal for i in items), Decimal("0.00")),
                cgst_amount=sum((i.cgst_amount for i in items), Decimal("0.00")),
                sgst_amount=sum((i.sgst_amount for i in items), Decimal("0.00")),
                igst_amount=sum((i.igst_amount for i in items), Decimal("0.00")),
                tax_amount=sum((i.tax_amount for i in items), Decimal("0.00")),
            )
            for (hsn, rate), items in groups.items()
        ]

    @property
    def prices_include_gst(self) -> bool:
        """True when the line rates are GST-inclusive (`prices_include_gst`):
        every taxed line's total is exactly rate x quantity. Read from the
        stored amounts, so a reprint states what was actually invoiced.
        """
        taxed = [item for item in self.line_items if item.tax_amount > 0]
        return bool(taxed) and all(
            item.unit_price * item.quantity == item.total_amount for item in taxed
        )
