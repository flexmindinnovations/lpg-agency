from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from lpg.application.printing.models import InvoicePrintPayload
    from lpg.domain.compliance.cylinder_unit import CylinderUnit


class PrintingEngine(ABC):
    """Port for the printing engine — infrastructure provides the concrete implementation."""

    @abstractmethod
    def render_invoice_pdf(self, payload: InvoicePrintPayload) -> bytes:
        """Render an invoice to PDF bytes."""

    @abstractmethod
    def render_invoice_thermal(self, payload: InvoicePrintPayload) -> bytes:
        """Render an invoice to thermal receipt bytes (plain text for now)."""

    @abstractmethod
    def render_invoice_thermal_html(self, payload: InvoicePrintPayload) -> bytes:
        """Render the thermal receipt as a print-ready HTML page (Print/Close controls)."""

    @abstractmethod
    def render_cylinder_label_pdf(
        self, unit: CylinderUnit, cylinder_type_name: str | None = None
    ) -> bytes:
        """Render a cylinder QR code thermal label sticker to PDF bytes."""

    @abstractmethod
    def prepare_image(self, data: bytes) -> bytes:
        """An uploaded logo or signature as a small PNG; `ValidationError` when
        it is not a picture."""

    @abstractmethod
    def generate_qr_code(self, data: str, *, size: int = 200) -> bytes:
        """Generate a QR code PNG image."""

    @abstractmethod
    def generate_barcode(self, data: str) -> bytes:
        """Generate a Code 128 barcode PNG image."""
