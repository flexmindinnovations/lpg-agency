"""How the agency's invoices look (ADR-086). Every route needs
`tenant:configure`.
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Response, UploadFile

from lpg.api.v1.dependencies.admin import get_tenant_configuration_repository
from lpg.api.v1.dependencies.identity import require_permission
from lpg.api.v1.dependencies.order import get_file_storage
from lpg.api.v1.dependencies.printing import get_printing_engine, get_printing_use_case
from lpg.api.v1.dependencies.unit_of_work import get_unit_of_work
from lpg.api.v1.schemas.invoice_template import (
    InvoiceTemplateChoices,
    InvoiceTemplateResponse,
    PreviewInvoiceTemplateRequest,
)
from lpg.application.common.ports import FileStorage, UnitOfWork
from lpg.application.identity.ports import AuthenticatedPrincipal
from lpg.application.printing.ports import PrintingEngine
from lpg.application.printing.template_settings import (
    MAX_IMAGE_BYTES,
    GetInvoiceTemplateUseCase,
    InvoiceLayout,
    InvoiceTemplateSettings,
    SaveInvoiceTemplateUseCase,
    TemplateImage,
    TemplateImageUseCase,
)
from lpg.application.printing.use_cases import GeneratePrintJobUseCase
from lpg.application.tenant.ports import TenantConfigurationRepository

router = APIRouter(prefix="/invoice-template", tags=["Invoice Template"])

_Admin = Annotated[AuthenticatedPrincipal, Depends(require_permission("tenant:configure"))]
_Repository = Annotated[TenantConfigurationRepository, Depends(get_tenant_configuration_repository)]
_Storage = Annotated[FileStorage, Depends(get_file_storage)]
_UnitOfWork = Annotated[UnitOfWork, Depends(get_unit_of_work)]
_Engine = Annotated[PrintingEngine, Depends(get_printing_engine)]
ImageName = Literal["logo", "signature"]


async def _response(
    settings: InvoiceTemplateSettings, storage: FileStorage
) -> InvoiceTemplateResponse:
    async def link(ref: str) -> str | None:
        return await storage.url(ref, expires_seconds=600) if ref else None

    return InvoiceTemplateResponse.model_validate(
        {
            **settings.to_config(),
            "logo_url": await link(settings.logo_ref),
            "signature_url": await link(settings.signature_ref),
        }
    )


def _settings(choices: InvoiceTemplateChoices) -> InvoiceTemplateSettings:
    return InvoiceTemplateSettings(
        domestic_layout=InvoiceLayout(choices.domestic_layout),
        business_layout=InvoiceLayout(choices.business_layout),
        accent_color=choices.accent_color,
        show_bank_details=choices.show_bank_details,
        show_upi_qr=choices.show_upi_qr,
        show_hsn_summary=choices.show_hsn_summary,
    )


@router.get("", response_model=InvoiceTemplateResponse)
async def get_invoice_template(
    principal: _Admin, repository: _Repository, storage: _Storage
) -> InvoiceTemplateResponse:
    settings = await GetInvoiceTemplateUseCase(repository).execute(principal.tenant_id)
    return await _response(settings, storage)


@router.put("", response_model=InvoiceTemplateResponse)
async def save_invoice_template(
    body: InvoiceTemplateChoices,
    principal: _Admin,
    repository: _Repository,
    storage: _Storage,
    unit_of_work: _UnitOfWork,
) -> InvoiceTemplateResponse:
    saved = await SaveInvoiceTemplateUseCase(repository, unit_of_work).execute(
        principal.tenant_id, _settings(body)
    )
    return await _response(saved, storage)


@router.post(
    "/preview",
    response_class=Response,
    responses={200: {"description": "A sample invoice.", "content": {"application/pdf": {}}}},
)
async def preview_invoice_template(
    body: PreviewInvoiceTemplateRequest,
    principal: _Admin,
    use_case: Annotated[GeneratePrintJobUseCase, Depends(get_printing_use_case)],
) -> Response:
    """A sample invoice with these choices and the saved images; saves nothing."""
    pdf = await use_case.preview(
        principal.tenant_id,
        _settings(body).validated(),
        business=body.customer_type == "business",
    )
    return Response(pdf, media_type="application/pdf", headers={"Cache-Control": "no-store"})


@router.post("/{image}", response_model=InvoiceTemplateResponse)
async def upload_invoice_image(
    image: ImageName,
    principal: _Admin,
    repository: _Repository,
    storage: _Storage,
    unit_of_work: _UnitOfWork,
    engine: _Engine,
    file: Annotated[UploadFile, File()],
) -> InvoiceTemplateResponse:
    """Set the logo or signature: a PNG, JPEG or WebP picture of at most 2 MB."""
    # One byte over the limit is enough for the use case to refuse it.
    data = await file.read(MAX_IMAGE_BYTES + 1)
    saved = await TemplateImageUseCase(repository, unit_of_work, storage, engine).set(
        principal.tenant_id, TemplateImage(image), data
    )
    return await _response(saved, storage)


@router.delete("/{image}", response_model=InvoiceTemplateResponse)
async def remove_invoice_image(
    image: ImageName,
    principal: _Admin,
    repository: _Repository,
    storage: _Storage,
    unit_of_work: _UnitOfWork,
    engine: _Engine,
) -> InvoiceTemplateResponse:
    saved = await TemplateImageUseCase(repository, unit_of_work, storage, engine).remove(
        principal.tenant_id, TemplateImage(image)
    )
    return await _response(saved, storage)
