from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from lpg.api.v1.dependencies.access_log import access_logged
from lpg.api.v1.dependencies.accounting import get_invoice_repository
from lpg.api.v1.dependencies.ai import get_prediction_repository
from lpg.api.v1.dependencies.customer import (
    get_consumer_number_sequence,
    get_customer_repository,
    get_document_ocr_port,
)
from lpg.api.v1.dependencies.identity import get_current_principal, require_permission
from lpg.api.v1.dependencies.order import get_file_storage
from lpg.api.v1.dependencies.route_management import get_address_geocoder
from lpg.api.v1.dependencies.unit_of_work import get_unit_of_work
from lpg.api.v1.schemas.customer import (
    AddCustomerAddressRequest,
    ApproveCustomerRequest,
    CustomerPageResponse,
    CustomerResponse,
    KycAttachmentResponse,
    KycDocumentListResponse,
    KycDocumentResponse,
    NextConsumerNumberResponse,
    RecognizeKycDocumentRequest,
    RecognizeKycDocumentResponse,
    RefillDueCustomerListResponse,
    RefillDueCustomerResponse,
    RegisterCustomerRequest,
    SubmitKycDocumentRequest,
    UpdateCustomerAddressRequest,
    UpdateCustomerProfileRequest,
    VerifyKycDocumentRequest,
)
from lpg.api.v1.uploads import read_upload
from lpg.application.accounting.ports import InvoiceRepository
from lpg.application.ai.prediction import PredictionRepository
from lpg.application.audit.security_events import KYC_VIEWED
from lpg.application.common.errors import NotFoundError
from lpg.application.common.ports import FileStorage, UnitOfWork
from lpg.application.customer.address_geocoding import AddressGeocoder
from lpg.application.customer.ports import (
    ConsumerNumberSequence,
    CustomerRepository,
    DocumentOcrPort,
)
from lpg.application.customer.refill_prediction import (
    ListRefillDueCustomersQuery,
    ListRefillDueCustomersUseCase,
)
from lpg.application.customer.use_cases import (
    AddCustomerAddressCommand,
    AddCustomerAddressUseCase,
    ApproveCustomerCommand,
    ApproveCustomerUseCase,
    CloseCustomerConnectionCommand,
    CloseCustomerConnectionUseCase,
    GetCustomerByUserIdQuery,
    GetCustomerByUserIdUseCase,
    GetCustomerQuery,
    GetCustomerUseCase,
    ListCustomersQuery,
    ListCustomersUseCase,
    PeekNextConsumerNumberUseCase,
    RecognizeKycDocumentCommand,
    RecognizeKycDocumentUseCase,
    RegisterCustomerCommand,
    RegisterCustomerUseCase,
    RemoveCustomerAddressCommand,
    RemoveCustomerAddressUseCase,
    SetPrimaryAddressCommand,
    SetPrimaryAddressUseCase,
    SubmitKycDocumentCommand,
    SubmitKycDocumentUseCase,
    UpdateCustomerAddressCommand,
    UpdateCustomerAddressUseCase,
    UpdateCustomerProfileCommand,
    UpdateCustomerProfileUseCase,
    VerifyKycDocumentCommand,
    VerifyKycDocumentUseCase,
)
from lpg.application.identity.ports import AuthenticatedPrincipal

router = APIRouter(prefix="/customers", tags=["Customers"])


async def _require_self_or_permission(
    principal: AuthenticatedPrincipal,
    customer_id: uuid.UUID,
    permission_code: str,
    customer_repository: CustomerRepository,
) -> None:
    """Correctly-scoped replacement for the old `require_permission_or_self`
    dependency on these endpoints. That helper compares the `customer_id`
    path parameter against `principal.user_id` — always false for a real
    customer, since `Customer.id` is its own independently generated
    primary key, never equal to `identity_user_id`
    (`RegisterCustomerUseCase`, confirmed live: every self-access attempt
    403'd with "must be the owner" even for a customer's own record).
    Resolves real ownership via `CustomerRepository.get_by_identity_user_id`
    instead, same pattern this session's ledger/KYC/invoice/complaint fixes
    already established. 403, not 404, here — unlike those read endpoints,
    every caller of this one already knows the specific `customer_id` (it's
    their own account or a staff action on a known record), so there's no
    existence-enumeration concern (OWASP API1) to hide behind a 404.
    """
    if permission_code in principal.permission_codes:
        return
    if principal.user_id is not None:
        own_customer = await customer_repository.get_by_identity_user_id(principal.user_id)
        if own_customer is not None and own_customer.id == customer_id:
            return
    raise HTTPException(
        status_code=403,
        detail=f"Missing required permission: {permission_code!r} or must be the owner.",
    )


@router.post(
    "/next-consumer-number",
    response_model=NextConsumerNumberResponse,
    dependencies=[Depends(require_permission("customers:create"))],
)
async def peek_next_consumer_number(
    sequence: Annotated[ConsumerNumberSequence, Depends(get_consumer_number_sequence)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> NextConsumerNumberResponse:
    use_case = PeekNextConsumerNumberUseCase(sequence, unit_of_work)
    return NextConsumerNumberResponse(consumer_number=await use_case.execute())


@router.post(
    "",
    response_model=CustomerResponse,
    dependencies=[Depends(require_permission("customers:create"))],
)
async def register_customer(
    request: RegisterCustomerRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    repository: Annotated[CustomerRepository, Depends(get_customer_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
    geocoder: Annotated[AddressGeocoder | None, Depends(get_address_geocoder)],
) -> CustomerResponse:
    use_case = RegisterCustomerUseCase(repository, unit_of_work, geocoder)
    customer = await use_case.execute(
        RegisterCustomerCommand(
            tenant_id=principal.tenant_id,
            branch_id=request.branch_id,
            consumer_number=request.consumer_number,
            full_name=request.full_name,
            phone_number=request.phone_number,
            contact_person=request.contact_person,
            alternate_mobile=request.alternate_mobile,
            email=request.email,
            date_of_birth=request.date_of_birth,
            customer_type=request.customer_type,
            lpg_subsidy_id=request.lpg_subsidy_id,
            gstin=request.gstin,
            line_1=request.line_1,
            line_2=request.line_2,
            landmark=request.landmark,
            area=request.area,
            city=request.city,
            district=request.district,
            state=request.state,
            pincode=request.pincode,
            address_type=request.address_type,
            latitude=float(request.latitude) if request.latitude is not None else None,
            longitude=(float(request.longitude) if request.longitude is not None else None),
        )
    )
    return CustomerResponse.model_validate(customer)


@router.get(
    "",
    response_model=CustomerPageResponse,
    dependencies=[Depends(require_permission("customers:read"))],
)
async def list_customers(
    repository: Annotated[CustomerRepository, Depends(get_customer_repository)],
    skip: int = 0,
    limit: int = 100,
    search: str | None = None,
) -> CustomerPageResponse:
    use_case = ListCustomersUseCase(repository)
    result = await use_case.execute(ListCustomersQuery(skip=skip, limit=limit, search=search))
    return CustomerPageResponse(
        items=[CustomerResponse.model_validate(c) for c in result.items],
        total=result.total,
    )


@router.get(
    "/me",
    response_model=CustomerResponse,
    summary="Get current customer profile",
)
async def get_my_profile(
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    repository: Annotated[CustomerRepository, Depends(get_customer_repository)],
) -> CustomerResponse:
    if not principal.user_id:
        raise HTTPException(status_code=401, detail="User ID missing")
    use_case = GetCustomerByUserIdUseCase(repository)
    customer = await use_case.execute(GetCustomerByUserIdQuery(identity_user_id=principal.user_id))
    if customer is None:
        raise NotFoundError("No customer profile found for the current user.")
    return CustomerResponse.model_validate(customer)


@router.get(
    "/refill-due",
    response_model=RefillDueCustomerListResponse,
    dependencies=[Depends(require_permission("customers:read"))],
)
async def list_refill_due_customers(
    prediction_repository: Annotated[PredictionRepository, Depends(get_prediction_repository)],
    customer_repository: Annotated[CustomerRepository, Depends(get_customer_repository)],
    within_days: int = 7,
) -> RefillDueCustomerListResponse:
    """Customers whose predicted refill date falls within `within_days`
    (overdue included) — AI Operational Intelligence, Horizon 1 Stage 2's
    'Refills due this week' dashboard tile. Reads `ai.prediction`
    (`prediction_type="refill_due"`), refreshed nightly by
    `predict_refill_due`; does not compute anything itself."""
    use_case = ListRefillDueCustomersUseCase(prediction_repository, customer_repository)
    items = await use_case.execute(
        ListRefillDueCustomersQuery(as_of=datetime.now(UTC).date(), within_days=within_days)
    )
    return RefillDueCustomerListResponse(
        items=[
            RefillDueCustomerResponse(
                customer_id=r.customer_id,
                full_name=r.full_name,
                phone_number=r.phone_number,
                branch_id=r.branch_id,
                refill_due_date=r.refill_due_date,
                interval_days=r.interval_days,
                last_delivered_at=r.last_delivered_at,
            )
            for r in items
        ],
        total=len(items),
    )


@router.get(
    "/{customer_id}",
    response_model=CustomerResponse,
)
async def get_customer(
    customer_id: uuid.UUID,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    repository: Annotated[CustomerRepository, Depends(get_customer_repository)],
) -> CustomerResponse:
    await _require_self_or_permission(principal, customer_id, "customers:read", repository)
    use_case = GetCustomerUseCase(repository)
    customer = await use_case.execute(GetCustomerQuery(customer_id=customer_id))
    if customer is None:
        msg = f"No customer visible with id {customer_id}."
        raise NotFoundError(msg, customer_id=str(customer_id))
    return CustomerResponse.model_validate(customer)


@router.put(
    "/{customer_id}",
    response_model=CustomerResponse,
)
async def update_customer_profile(
    customer_id: uuid.UUID,
    request: UpdateCustomerProfileRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    repository: Annotated[CustomerRepository, Depends(get_customer_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> CustomerResponse:
    await _require_self_or_permission(principal, customer_id, "customers:update", repository)
    branch_id = request.branch_id
    customer_type: str = request.customer_type
    status: str = request.status
    gstin = request.gstin
    if "customers:update" not in principal.permission_codes:
        # A customer editing their own profile may change their contact
        # details only. Branch, connection type, account status and GSTIN
        # are agency decisions (pricing, caps and invoicing depend on them),
        # so the stored values are kept whatever the request says.
        current = await GetCustomerUseCase(repository).execute(
            GetCustomerQuery(customer_id=customer_id)
        )
        if current is None:
            msg = f"No customer visible with id {customer_id}."
            raise NotFoundError(msg, customer_id=str(customer_id))
        branch_id = current.branch_id
        customer_type = current.customer_type
        status = current.status
        gstin = current.gstin
    use_case = UpdateCustomerProfileUseCase(repository, unit_of_work)
    customer = await use_case.execute(
        UpdateCustomerProfileCommand(
            customer_id=customer_id,
            branch_id=branch_id,
            full_name=request.full_name,
            phone_number=request.phone_number,
            contact_person=request.contact_person,
            alternate_mobile=request.alternate_mobile,
            email=request.email,
            date_of_birth=request.date_of_birth,
            customer_type=customer_type,
            status=status,
            lpg_subsidy_id=request.lpg_subsidy_id,
            gstin=gstin,
        )
    )
    return CustomerResponse.model_validate(customer)


@router.post(
    "/{customer_id}/addresses",
    response_model=uuid.UUID,
)
async def add_address(
    customer_id: uuid.UUID,
    request: AddCustomerAddressRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    repository: Annotated[CustomerRepository, Depends(get_customer_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
    geocoder: Annotated[AddressGeocoder | None, Depends(get_address_geocoder)],
) -> uuid.UUID:
    await _require_self_or_permission(principal, customer_id, "customers:update", repository)
    use_case = AddCustomerAddressUseCase(repository, unit_of_work, geocoder)
    return await use_case.execute(
        AddCustomerAddressCommand(
            customer_id=customer_id,
            line_1=request.line_1,
            line_2=request.line_2,
            landmark=request.landmark,
            area=request.area,
            city=request.city,
            district=request.district,
            state=request.state,
            pincode=request.pincode,
            address_type=request.address_type,
            latitude=float(request.latitude) if request.latitude is not None else None,
            longitude=(float(request.longitude) if request.longitude is not None else None),
        )
    )


@router.put("/{customer_id}/addresses/{address_id}")
async def update_address(
    customer_id: uuid.UUID,
    address_id: uuid.UUID,
    request: UpdateCustomerAddressRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    repository: Annotated[CustomerRepository, Depends(get_customer_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
    geocoder: Annotated[AddressGeocoder | None, Depends(get_address_geocoder)],
) -> None:
    await _require_self_or_permission(principal, customer_id, "customers:update", repository)
    use_case = UpdateCustomerAddressUseCase(repository, unit_of_work, geocoder)
    await use_case.execute(
        UpdateCustomerAddressCommand(
            customer_id=customer_id,
            address_id=address_id,
            line_1=request.line_1,
            line_2=request.line_2,
            landmark=request.landmark,
            area=request.area,
            city=request.city,
            district=request.district,
            state=request.state,
            pincode=request.pincode,
            address_type=request.address_type,
            latitude=float(request.latitude) if request.latitude is not None else None,
            longitude=(float(request.longitude) if request.longitude is not None else None),
        )
    )


@router.delete("/{customer_id}/addresses/{address_id}", status_code=204)
async def remove_address(
    customer_id: uuid.UUID,
    address_id: uuid.UUID,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    repository: Annotated[CustomerRepository, Depends(get_customer_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> None:
    """Remove one of the customer's addresses. Past orders keep the address
    they were booked with (a snapshot); the last address cannot be removed.
    """
    await _require_self_or_permission(principal, customer_id, "customers:update", repository)
    use_case = RemoveCustomerAddressUseCase(repository, unit_of_work)
    await use_case.execute(
        RemoveCustomerAddressCommand(customer_id=customer_id, address_id=address_id)
    )


@router.put("/{customer_id}/addresses/{address_id}/primary")
async def set_primary_address(
    customer_id: uuid.UUID,
    address_id: uuid.UUID,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    repository: Annotated[CustomerRepository, Depends(get_customer_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> None:
    await _require_self_or_permission(principal, customer_id, "customers:update", repository)
    use_case = SetPrimaryAddressUseCase(repository, unit_of_work)
    await use_case.execute(SetPrimaryAddressCommand(customer_id=customer_id, address_id=address_id))


@router.post(
    "/kyc-attachments",
    response_model=KycAttachmentResponse,
    status_code=201,
    dependencies=[Depends(require_permission("kyc:manage"))],
)
async def upload_kyc_attachment(
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    file_storage: Annotated[FileStorage, Depends(get_file_storage)],
    file: Annotated[UploadFile, File()],
) -> KycAttachmentResponse:
    """Pre-upload a KYC document image before `POST /{customer_id}/kyc`.

    Deliberately customer-agnostic (staged under a tenant-scoped key, not a
    customer one): during onboarding the wizard runs OCR and lets staff
    review/upload the document image *before* `register_customer` has
    created the `Customer` row that would give this a `customer_id` to key
    off — same reasoning `upload_pod_attachment`
    (`api/v1/routers/order.py`) uses for pre-dispatch blob uploads.
    """
    data, filename, content_type = await read_upload(file)
    key = f"tenant/{principal.tenant_id}/kyc-staging/{uuid.uuid4()}_{filename}"
    await file_storage.upload(key, data, content_type=content_type)
    return KycAttachmentResponse(blob_ref=key)


@router.post(
    "/kyc-attachments/recognize",
    response_model=RecognizeKycDocumentResponse,
    dependencies=[Depends(require_permission("kyc:manage"))],
)
async def recognize_kyc_document(
    request: RecognizeKycDocumentRequest,
    file_storage: Annotated[FileStorage, Depends(get_file_storage)],
    ocr: Annotated[DocumentOcrPort, Depends(get_document_ocr_port)],
) -> RecognizeKycDocumentResponse:
    """The backend OCR "second pass" — re-reads an already-uploaded document
    (`POST /kyc-attachments`) with a heavier, more accurate model than is
    practical to ship to a browser. See `RecognizeKycDocumentUseCase`'s
    docstring for why this exists alongside the client's own OCR pass.
    """
    use_case = RecognizeKycDocumentUseCase(file_storage, ocr)
    result = await use_case.execute(RecognizeKycDocumentCommand(blob_ref=request.blob_ref))
    return RecognizeKycDocumentResponse(
        doc_type=result.doc_type,
        document_number=result.document_number,
        full_name=result.full_name,
        date_of_birth=result.date_of_birth,
        confidence=result.confidence,
        address_line_1=result.address_line_1,
        address_line_2=result.address_line_2,
        address_landmark=result.address_landmark,
        address_area=result.address_area,
        address_city=result.address_city,
        address_district=result.address_district,
        address_state=result.address_state,
        address_pincode=result.address_pincode,
    )


async def _resolve_own_customer_id(
    principal: AuthenticatedPrincipal,
    customer_id: uuid.UUID,
    repository: CustomerRepository,
) -> uuid.UUID:
    """`kyc:read`/`kyc:manage` are held broadly (staff *and* `customer`, for
    self-service) -- a `customer` principal must additionally be scoped to
    their own record, the same way `cylinder_ledger.py`'s `get_ledger`
    forces `customer_id` for a customer's own ledger reads rather than
    trusting whatever the caller passed. 404, not 403, on a mismatch —
    matches `_require_own_driver_order`'s documented convention (OWASP
    API1: never let a caller distinguish "not yours" from "doesn't exist").
    """
    if principal.role != "customer":
        return customer_id
    if principal.user_id is None:
        raise HTTPException(status_code=404, detail="Customer not found.")
    own_customer = await repository.get_by_identity_user_id(principal.user_id)
    if own_customer is None or own_customer.id != customer_id:
        raise HTTPException(status_code=404, detail="Customer not found.")
    return own_customer.id


@router.get(
    "/{customer_id}/kyc",
    response_model=KycDocumentListResponse,
    dependencies=[
        Depends(
            access_logged(
                permission="kyc:read",
                action=KYC_VIEWED,
                entity_name="customer",
                path_param="customer_id",
                label="KYC documents",
            )
        ),
    ],
)
async def list_kyc_documents(
    customer_id: uuid.UUID,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    repository: Annotated[CustomerRepository, Depends(get_customer_repository)],
    file_storage: Annotated[FileStorage, Depends(get_file_storage)],
) -> KycDocumentListResponse:
    customer_id = await _resolve_own_customer_id(principal, customer_id, repository)
    use_case = GetCustomerUseCase(repository)
    customer = await use_case.execute(GetCustomerQuery(customer_id=customer_id))
    if customer is None:
        msg = f"No customer visible with id {customer_id}."
        raise NotFoundError(msg, customer_id=str(customer_id))

    items = []
    for doc in customer.kyc_documents:
        response = KycDocumentResponse.model_validate(doc)
        if doc.file_url:
            # `file_url` on the domain object is a raw storage key
            # (`tenant/{tenant_id}/kyc-staging/...`), not a browser-loadable
            # link — resolve it to a short-lived presigned URL at read
            # time, same pattern PrintInvoiceUseCase uses for invoices
            # (`application/printing/use_cases.py`).
            response = response.model_copy(
                update={"file_url": await file_storage.url(doc.file_url)}
            )
        items.append(response)
    return KycDocumentListResponse(items=items)


@router.post(
    "/{customer_id}/kyc",
    response_model=uuid.UUID,
    dependencies=[Depends(require_permission("kyc:manage"))],
)
async def submit_kyc(
    customer_id: uuid.UUID,
    request: SubmitKycDocumentRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    repository: Annotated[CustomerRepository, Depends(get_customer_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> uuid.UUID:
    customer_id = await _resolve_own_customer_id(principal, customer_id, repository)
    use_case = SubmitKycDocumentUseCase(repository, unit_of_work)
    return await use_case.execute(
        SubmitKycDocumentCommand(
            customer_id=customer_id,
            doc_type=request.doc_type,
            document_number=request.document_number,
            file_url=request.file_url,
            issue_date=request.issue_date,
            expiry_date=request.expiry_date,
        )
    )


@router.post(
    "/{customer_id}/kyc/{doc_id}/verify",
    dependencies=[Depends(require_permission("kyc:manage"))],
)
async def verify_kyc(
    customer_id: uuid.UUID,
    doc_id: uuid.UUID,
    request: VerifyKycDocumentRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    repository: Annotated[CustomerRepository, Depends(get_customer_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
    sequence: Annotated[ConsumerNumberSequence, Depends(get_consumer_number_sequence)],
) -> None:
    if principal.user_id is None:
        raise HTTPException(status_code=401, detail="User ID is required.")
    # `kyc:manage` is held by `customer` too (self-service upload/submit),
    # but verifying a document is a staff decision by definition — a
    # customer approving/rejecting their own document defeats the point of
    # verification. Block by role, not by withholding the permission code
    # `submit_kyc`/`list_kyc_documents` legitimately share with this.
    if principal.role == "customer":
        raise HTTPException(status_code=403, detail="Customers cannot verify KYC documents.")
    use_case = VerifyKycDocumentUseCase(repository, unit_of_work, sequence)
    await use_case.execute(
        VerifyKycDocumentCommand(
            customer_id=customer_id,
            doc_id=doc_id,
            verified_by=principal.user_id,
            status=request.status,
            rejection_reason=request.rejection_reason,
        )
    )


@router.post(
    "/{customer_id}/approve",
    dependencies=[Depends(require_permission("customers:manage"))],
)
async def approve_customer(
    customer_id: uuid.UUID,
    request: ApproveCustomerRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    sequence: Annotated[ConsumerNumberSequence, Depends(get_consumer_number_sequence)],
    repository: Annotated[CustomerRepository, Depends(get_customer_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> None:
    if principal.user_id is None:
        raise HTTPException(status_code=401, detail="User ID is required.")
    use_case = ApproveCustomerUseCase(repository, sequence, unit_of_work)
    await use_case.execute(
        ApproveCustomerCommand(
            customer_id=customer_id,
            approved_by=principal.user_id,
            consumer_number=request.consumer_number,
        )
    )


@router.post(
    "/{customer_id}/close",
    dependencies=[Depends(require_permission("customers:manage"))],
)
async def close_customer_connection(
    customer_id: uuid.UUID,
    repository: Annotated[CustomerRepository, Depends(get_customer_repository)],
    invoice_repository: Annotated[InvoiceRepository, Depends(get_invoice_repository)],
    unit_of_work: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> None:
    """Close a customer's connection for good (BR-34, D-21) — terminal;
    `Customer.change_status` already rejects any transition away from
    `closed`. Same `customers:manage` permission as `/approve`, the other
    significant, staff-only customer lifecycle action.
    """
    use_case = CloseCustomerConnectionUseCase(repository, invoice_repository, unit_of_work)
    await use_case.execute(CloseCustomerConnectionCommand(customer_id=customer_id))
