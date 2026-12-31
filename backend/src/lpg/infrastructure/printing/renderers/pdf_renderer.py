"""HTML to PDF with WeasyPrint (ADR-086).

WeasyPrint is imported when first used: it needs the Pango system libraries,
and a machine without them should still be able to run everything else.
"""

from __future__ import annotations

import base64
import io
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from jinja2 import Environment, FileSystemLoader
from PIL import Image, ImageOps, UnidentifiedImageError

from lpg.application.common.errors import ValidationError
from lpg.infrastructure.printing.renderers.barcode_generator import generate_qr_png

if TYPE_CHECKING:
    from datetime import datetime

    from lpg.application.printing.models import InvoicePrintPayload
    from lpg.domain.compliance.cylinder_unit import CylinderUnit

_PRINTING_DIR = Path(__file__).resolve().parent.parent
_TEMPLATE_DIR = _PRINTING_DIR / "templates"
_FONT_DIR = _PRINTING_DIR / "fonts"
_IST = ZoneInfo("Asia/Kolkata")
_MAX_IMAGE_PIXELS = 25_000_000
_IMAGE_BOX = (600, 300)


def indian_amount(value: Decimal) -> str:
    """`1234567.5` → `12,34,567.50` (lakh and crore grouping)."""
    text = f"{abs(value).quantize(Decimal('0.01'), ROUND_HALF_UP):.2f}"
    whole, paise = text.split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups: list[str] = []
        while head:
            groups.insert(0, head[-2:])
            head = head[:-2]
        whole = ",".join([*groups, tail])
    sign = "-" if value < 0 else ""
    return f"{sign}{whole}.{paise}"


def _date(value: datetime) -> str:
    return value.astimezone(_IST).strftime("%d %b %Y")


def _data_uri(png: bytes) -> str:
    return f"data:image/png;base64,{base64.b64encode(png).decode('ascii')}" if png else ""


_env = Environment(loader=FileSystemLoader(str(_TEMPLATE_DIR)), autoescape=True)
_env.filters["inr"] = indian_amount
_env.filters["day"] = _date


def _write_pdf(html: str) -> bytes:
    from weasyprint import HTML
    from weasyprint.urls import URLFetcher

    # Only what is embedded in the page or bundled with this package may be
    # loaded: no network and no other files, whatever the page says.
    class _BundledOnly(URLFetcher):  # type: ignore[misc]
        def fetch(self, url: str, headers: dict[str, str] | None = None) -> object:
            if url.startswith("data:") or url.startswith(_FONT_DIR.as_uri() + "/"):
                return super().fetch(url, headers)
            msg = "Refused to load an external resource"
            raise ValueError(msg)

    pdf: bytes = HTML(string=html, url_fetcher=_BundledOnly()).write_pdf()
    return pdf


def render_invoice_pdf(payload: InvoicePrintPayload) -> bytes:
    """Render an invoice to PDF bytes via HTML."""
    template = payload.template
    upi_qr = ""
    if payload.payment_info.upi_uri and template.show_upi_qr:
        upi_qr = _data_uri(generate_qr_png(payload.payment_info.upi_uri, size=240))
    return _write_pdf(
        _env.get_template("invoice.html").render(
            payload=payload,
            options=template,
            fonts=_FONT_DIR.as_uri(),
            logo=_data_uri(template.logo_png),
            signature=_data_uri(template.signature_png),
            upi_qr=upi_qr,
        )
    )


def render_cylinder_label_pdf(
    unit: CylinderUnit,
    cylinder_type_name: str | None = None,
) -> bytes:
    """Render a cylinder QR code thermal label sticker to PDF bytes."""
    formatted_test_due = None
    if unit.test_due_date:
        formatted_test_due = unit.test_due_date.strftime("%d-%b-%Y").upper()
    return _write_pdf(
        _env.get_template("cylinder_label.html").render(
            unit=unit,
            cylinder_type_name=cylinder_type_name,
            formatted_test_due=formatted_test_due,
            qr_code=_data_uri(generate_qr_png(unit.qr_code, size=150)),
            fonts=_FONT_DIR.as_uri(),
        )
    )


def prepare_image(data: bytes) -> bytes:
    """An uploaded logo or signature, turned upright, shrunk and saved as PNG."""
    msg = "That file is not a picture we can read. Upload a PNG, JPEG or WebP."
    try:
        with Image.open(io.BytesIO(data), formats=("PNG", "JPEG", "WEBP")) as opened:
            if opened.width * opened.height > _MAX_IMAGE_PIXELS:
                too_big = "That picture has too many pixels. Use a smaller one."
                raise ValidationError(too_big, field="file")
            image = ImageOps.exif_transpose(opened).convert("RGBA")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValidationError(msg, field="file") from exc
    image.thumbnail(_IMAGE_BOX)
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()
