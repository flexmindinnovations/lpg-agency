"""Invoice layouts, the agency's template settings, and who may print (ADR-086)."""

from __future__ import annotations

import io
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path  # noqa: TC003
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pypdfium2
import pytest
from fastapi import HTTPException
from PIL import Image

from lpg.api.v1.routers.printing import PrintJobRequest, _command
from lpg.application.common.errors import ValidationError
from lpg.application.printing.models import TemplateOptions
from lpg.application.printing.template_settings import (
    DEFAULT_ACCENT,
    InvoiceLayout,
    InvoiceTemplateSettings,
    SaveInvoiceTemplateUseCase,
    TemplateImage,
    TemplateImageUseCase,
    branding_prefix,
    load_template_image,
)
from lpg.application.printing.use_cases import (
    DocumentNotFoundError,
    PrintFormat,
    PrintJobCommand,
)
from lpg.infrastructure.printing.engine import WeasyPrintPrintingEngine
from lpg.infrastructure.printing.renderers.pdf_renderer import _write_pdf, indian_amount
from tests.unit.test_print_use_case import _invoice, _use_case
from tests.unit.test_printing_engine import _make_payload

TENANT = uuid.uuid4()


def _text(pdf: bytes) -> str:
    document = pypdfium2.PdfDocument(pdf)
    return "\n".join(page.get_textpage().get_text_range() for page in document)


def _png(width: int = 1200, height: int = 300) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), "navy").save(out, format="PNG")
    return out.getvalue()


def _config_repository(value: object | None) -> AsyncMock:
    repository = AsyncMock()

    async def list_for_tenant_and_key(tenant_id: uuid.UUID, key: str) -> list[object]:
        if value is None or key != "invoice_template":
            return []
        return [
            SimpleNamespace(
                config_key=key, config_value=value, effective_from=datetime(2026, 1, 1, tzinfo=UTC)
            )
        ]

    repository.list_for_tenant_and_key.side_effect = list_for_tenant_and_key
    return repository


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        ("0", "0.00"),
        ("999.5", "999.50"),
        ("12626", "12,626.00"),
        ("12345678.905", "1,23,45,678.91"),
        ("-100000", "-1,00,000.00"),
    ],
)
def test_amounts_use_indian_grouping(amount: str, expected: str) -> None:
    assert indian_amount(Decimal(amount)) == expected


@pytest.mark.parametrize("layout", list(InvoiceLayout))
def test_every_layout_prints_the_statutory_particulars(layout: InvoiceLayout) -> None:
    payload = _make_payload().model_copy(update={"template": TemplateOptions(layout=layout.value)})

    text = _text(WeasyPrintPrintingEngine().render_invoice_pdf(payload))

    for particular in (
        "Tax Invoice",
        "Sharma Gas Agency",
        "27AAPCS1234D1ZN",
        "INV-00001234",
        "14 Aug 2026",
        "Rajesh Kumar",
        "27111900",
        "27-Maharashtra",
        "Reverse charge: No",
        "CGST",
        "SGST",
        "₹3,540.00",
        "Rupees Three Thousand Five Hundred Forty Only",
        "Authorised signatory",
    ):
        assert particular in text, particular


def test_hsn_summary_adds_up_lines_of_one_rate() -> None:
    [row] = _make_payload().hsn_summary

    assert (row.taxable, row.cgst_amount, row.tax_amount) == (
        Decimal("3000.00"),
        Decimal("270.00"),
        Decimal("540.00"),
    )


def test_stored_values_that_are_not_valid_fall_back_to_defaults() -> None:
    settings = InvoiceTemplateSettings.from_config(
        {
            "domestic_layout": "fancy",
            "business_layout": "business",
            "accent_color": "red;}</style>",
            "show_upi_qr": "no",
            "show_bank_details": False,
        }
    )

    assert settings.domestic_layout is InvoiceLayout.CLEAN
    assert settings.business_layout is InvoiceLayout.BUSINESS
    assert settings.accent_color == DEFAULT_ACCENT
    assert settings.show_upi_qr is True
    assert settings.show_bank_details is False


@pytest.mark.parametrize("colour", ["#ffee88", "blue", "#12345"])
async def test_a_pale_or_malformed_accent_is_refused(colour: str) -> None:
    use_case = SaveInvoiceTemplateUseCase(_config_repository(None), AsyncMock())

    with pytest.raises(ValidationError):
        await use_case.execute(TENANT, InvoiceTemplateSettings(accent_color=colour))


async def test_saving_choices_keeps_the_stored_images() -> None:
    logo = f"{branding_prefix(TENANT)}logo-a.png"
    repository = _config_repository({"logo_ref": logo})

    saved = await SaveInvoiceTemplateUseCase(repository, AsyncMock()).execute(
        TENANT, InvoiceTemplateSettings(logo_ref="tenant/other/branding/x.png")
    )

    assert saved.logo_ref == logo


async def test_uploading_a_logo_shrinks_it_and_removes_the_old_one() -> None:
    old = f"{branding_prefix(TENANT)}logo-old.png"
    storage = AsyncMock()
    use_case = TemplateImageUseCase(
        _config_repository({"logo_ref": old}), AsyncMock(), storage, WeasyPrintPrintingEngine()
    )

    saved = await use_case.set(TENANT, TemplateImage.LOGO, _png())

    key, data = storage.upload.await_args.args
    assert saved.logo_ref == key
    assert key.startswith(f"{branding_prefix(TENANT)}logo-")
    assert Image.open(io.BytesIO(data)).size == (600, 150)
    storage.delete.assert_awaited_once_with(old)


async def test_a_file_that_is_not_a_picture_is_refused() -> None:
    storage = AsyncMock()
    use_case = TemplateImageUseCase(
        _config_repository(None), AsyncMock(), storage, WeasyPrintPrintingEngine()
    )

    with pytest.raises(ValidationError):
        await use_case.set(TENANT, TemplateImage.SIGNATURE, b"<svg onload=alert(1)>")
    storage.upload.assert_not_awaited()


@pytest.mark.parametrize(
    "ref",
    [
        f"tenant/{uuid.uuid4()}/branding/logo.png",
        f"tenant/{TENANT}/kyc/aadhaar.png",
        f"tenant/{TENANT}/branding/../kyc/aadhaar.png",
    ],
)
async def test_only_the_agencys_own_branding_folder_is_read(ref: str) -> None:
    storage = AsyncMock()

    assert await load_template_image(storage, TENANT, ref) == b""
    storage.download.assert_not_awaited()


def test_the_renderer_loads_nothing_from_outside(tmp_path: Path) -> None:
    secret = tmp_path / "secret.png"
    secret.write_bytes(_png(10, 10))

    pdf = _write_pdf(f'<img src="{secret.as_uri()}"><img src="http://127.0.0.1:9/x.png">ok')

    document = pypdfium2.PdfDocument(pdf)
    assert not [o for o in document[0].get_objects() if o.type == pypdfium2.raw.FPDF_PAGEOBJ_IMAGE]


@pytest.mark.parametrize(
    ("customer_type", "expected"), [("domestic", "household"), ("commercial", "business")]
)
async def test_the_layout_follows_the_customer_type(customer_type: str, expected: str) -> None:
    engine = MagicMock()
    engine.render_invoice_pdf.return_value = b"%PDF"
    use_case = _use_case(_invoice(), None)
    use_case._engine = engine
    use_case._tenant_config_repo = _config_repository(
        {"domestic_layout": "household", "business_layout": "business"}
    )
    customers = AsyncMock()
    use_case._customer_repo = customers
    customers.get_by_id.return_value = SimpleNamespace(
        customer_type=customer_type,
        full_name="A Customer",
        consumer_number=None,
        phone_number="+919999999999",
        addresses=[],
    )

    await use_case.render(PrintJobCommand("invoice", uuid.uuid4(), PrintFormat.PDF))

    assert engine.render_invoice_pdf.call_args.args[0].template.layout == expected


async def test_preview_is_marked_as_a_sample_and_pays_nobody() -> None:
    use_case = _use_case(None, None)
    use_case._tenant_config_repo = _config_repository(None)

    pdf = await use_case.preview(TENANT, InvoiceTemplateSettings(), business=True)

    assert "SAMPLE — NOT A BILL" in _text(pdf)


@pytest.mark.parametrize("fmt", list(PrintFormat))
async def test_another_customers_invoice_is_not_found(fmt: PrintFormat) -> None:
    command = PrintJobCommand("invoice", uuid.uuid4(), fmt, only_customer_id=uuid.uuid4())

    with pytest.raises(DocumentNotFoundError):
        await _use_case(_invoice(), None).render(command)


async def test_a_customers_print_job_is_limited_to_themselves() -> None:
    own = SimpleNamespace(id=uuid.uuid4())
    customers = AsyncMock()
    customers.get_by_identity_user_id.return_value = own
    principal = SimpleNamespace(role="customer", user_id=uuid.uuid4())
    request = PrintJobRequest(document_type="invoice", document_id=uuid.uuid4())

    command = await _command(request, principal, customers)
    assert command.only_customer_id == own.id

    customers.get_by_identity_user_id.return_value = None
    with pytest.raises(HTTPException) as refused:
        await _command(request, principal, customers)
    assert refused.value.status_code == 404
