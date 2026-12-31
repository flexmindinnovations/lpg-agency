"""How an agency's invoices look: layout, accent colour, what is shown, and its
logo and signature images (ADR-086).

One tenant-configuration value (`invoice_template`). Only presentation is
configurable: the particulars a GST tax invoice must carry are always printed.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from lpg.application.common.errors import ValidationError
from lpg.application.tenant.tenant_configuration import (
    GetEffectiveTenantConfigurationQuery,
    GetEffectiveTenantConfigurationUseCase,
    SetTenantConfigurationCommand,
    SetTenantConfigurationUseCase,
)

if TYPE_CHECKING:
    from lpg.application.common.ports import FileStorage, UnitOfWork
    from lpg.application.printing.ports import PrintingEngine
    from lpg.application.tenant.ports import TenantConfigurationRepository

INVOICE_TEMPLATE_KEY = "invoice_template"
MAX_IMAGE_BYTES = 2 * 1024 * 1024
DEFAULT_ACCENT = "#1f3a93"

_HEX = re.compile(r"^#[0-9a-f]{6}$")
#: WCAG 2.2 AA for normal text: the accent is printed as text on white.
_MIN_CONTRAST = 4.5


class InvoiceLayout(StrEnum):
    CLEAN = "clean"
    BUSINESS = "business"
    HOUSEHOLD = "household"


class TemplateImage(StrEnum):
    LOGO = "logo"
    SIGNATURE = "signature"


def contrast_with_white(colour: str) -> float:
    """WCAG contrast ratio of a `#rrggbb` colour against white."""

    def channel(value: int) -> float:
        c = value / 255
        return c / 12.92 if c <= 0.04045 else float(((c + 0.055) / 1.055) ** 2.4)

    red, green, blue = (channel(int(colour[i : i + 2], 16)) for i in (1, 3, 5))
    luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    return 1.05 / (luminance + 0.05)


def _accent_problem(colour: str) -> str | None:
    if not _HEX.match(colour):
        return "Enter the colour as # followed by six hex digits, like #1f3a93."
    if contrast_with_white(colour) < _MIN_CONTRAST:
        return "That colour is too light to read on paper. Choose a darker one."
    return None


@dataclass(frozen=True, slots=True)
class InvoiceTemplateSettings:
    domestic_layout: InvoiceLayout = InvoiceLayout.CLEAN
    business_layout: InvoiceLayout = InvoiceLayout.CLEAN
    accent_color: str = DEFAULT_ACCENT
    show_bank_details: bool = True
    show_upi_qr: bool = True
    show_hsn_summary: bool = True
    #: Storage keys, set only by the image upload use cases.
    logo_ref: str = ""
    signature_ref: str = ""

    def layout_for(self, *, business: bool) -> InvoiceLayout:
        return self.business_layout if business else self.domestic_layout

    def image_ref(self, image: TemplateImage) -> str:
        return self.logo_ref if image is TemplateImage.LOGO else self.signature_ref

    def with_image(self, image: TemplateImage, ref: str) -> InvoiceTemplateSettings:
        if image is TemplateImage.LOGO:
            return replace(self, logo_ref=ref)
        return replace(self, signature_ref=ref)

    def to_config(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_config(cls, value: Any) -> InvoiceTemplateSettings:
        """Read a stored value. Anything not valid falls back to its default, so
        a bad value can never stop an invoice printing or reach the page's CSS.
        """
        if not isinstance(value, dict):
            return cls()
        base = cls()

        def layout(key: str, default: InvoiceLayout) -> InvoiceLayout:
            raw = value.get(key)
            return InvoiceLayout(raw) if raw in set(InvoiceLayout) else default

        def flag(key: str) -> bool:
            raw = value.get(key)
            return raw if isinstance(raw, bool) else True

        accent = str(value.get("accent_color") or "").lower()
        return cls(
            domestic_layout=layout("domestic_layout", base.domestic_layout),
            business_layout=layout("business_layout", base.business_layout),
            accent_color=base.accent_color if _accent_problem(accent) else accent,
            show_bank_details=flag("show_bank_details"),
            show_upi_qr=flag("show_upi_qr"),
            show_hsn_summary=flag("show_hsn_summary"),
            logo_ref=str(value.get("logo_ref") or ""),
            signature_ref=str(value.get("signature_ref") or ""),
        )

    def validated(self) -> InvoiceTemplateSettings:
        accent = self.accent_color.strip().lower()
        problem = _accent_problem(accent)
        if problem:
            raise ValidationError(problem, field="accent_color")
        return replace(self, accent_color=accent)


def branding_prefix(tenant_id: uuid.UUID) -> str:
    return f"tenant/{tenant_id}/branding/"


async def load_template_image(storage: FileStorage | None, tenant_id: uuid.UUID, ref: str) -> bytes:
    """The image's bytes, or empty. Only the agency's own branding folder is
    read, whatever the stored value says."""
    if storage is None or not ref.startswith(branding_prefix(tenant_id)) or ".." in ref:
        return b""
    return await storage.download(ref) or b""


class GetInvoiceTemplateUseCase:
    def __init__(self, repository: TenantConfigurationRepository) -> None:
        self._get = GetEffectiveTenantConfigurationUseCase(repository)

    async def execute(self, tenant_id: uuid.UUID) -> InvoiceTemplateSettings:
        config = await self._get.execute(
            GetEffectiveTenantConfigurationQuery(tenant_id, INVOICE_TEMPLATE_KEY, datetime.now(UTC))
        )
        return InvoiceTemplateSettings.from_config(config.config_value if config else None)


class _Store:
    def __init__(self, repository: TenantConfigurationRepository, unit_of_work: UnitOfWork) -> None:
        self._read = GetInvoiceTemplateUseCase(repository)
        self._set = SetTenantConfigurationUseCase(repository, unit_of_work)

    async def current(self, tenant_id: uuid.UUID) -> InvoiceTemplateSettings:
        return await self._read.execute(tenant_id)

    async def save(self, tenant_id: uuid.UUID, settings: InvoiceTemplateSettings) -> None:
        await self._set.execute(
            SetTenantConfigurationCommand(tenant_id, INVOICE_TEMPLATE_KEY, settings.to_config())
        )


class SaveInvoiceTemplateUseCase:
    def __init__(self, repository: TenantConfigurationRepository, unit_of_work: UnitOfWork) -> None:
        self._store = _Store(repository, unit_of_work)

    async def execute(
        self, tenant_id: uuid.UUID, settings: InvoiceTemplateSettings
    ) -> InvoiceTemplateSettings:
        """Saves the choices; the stored images are kept as they are."""
        current = await self._store.current(tenant_id)
        saved = replace(
            settings.validated(),
            logo_ref=current.logo_ref,
            signature_ref=current.signature_ref,
        )
        await self._store.save(tenant_id, saved)
        return saved


class TemplateImageUseCase:
    """Upload, replace or remove the logo or signature."""

    def __init__(
        self,
        repository: TenantConfigurationRepository,
        unit_of_work: UnitOfWork,
        storage: FileStorage,
        engine: PrintingEngine,
    ) -> None:
        self._store = _Store(repository, unit_of_work)
        self._storage = storage
        self._engine = engine

    async def set(
        self, tenant_id: uuid.UUID, image: TemplateImage, data: bytes
    ) -> InvoiceTemplateSettings:
        if not data:
            msg = "The picture is empty."
            raise ValidationError(msg, field="file")
        if len(data) > MAX_IMAGE_BYTES:
            msg = "The picture is too large. The limit is 2 MB."
            raise ValidationError(msg, field="file")
        # Re-encoded, so what is stored and printed is only ever a plain PNG.
        png = self._engine.prepare_image(data)
        key = f"{branding_prefix(tenant_id)}{image.value}-{uuid.uuid4().hex}.png"
        await self._storage.upload(key, png, content_type="image/png")
        return await self._replace(tenant_id, image, key)

    async def remove(self, tenant_id: uuid.UUID, image: TemplateImage) -> InvoiceTemplateSettings:
        return await self._replace(tenant_id, image, "")

    async def _replace(
        self, tenant_id: uuid.UUID, image: TemplateImage, key: str
    ) -> InvoiceTemplateSettings:
        current = await self._store.current(tenant_id)
        previous = current.image_ref(image)
        saved = current.with_image(image, key)
        await self._store.save(tenant_id, saved)
        if previous.startswith(branding_prefix(tenant_id)):
            await self._storage.delete(previous)
        return saved
