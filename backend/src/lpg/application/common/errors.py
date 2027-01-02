"""Application layer errors.

Distinct from domain errors (a business rule was violated) and from
infrastructure failures (something broke). Each maps to a specific HTTP status
and a stable ``error_code`` in the RFC 7807 response (ADR-021).

The authoritative catalogue of codes is ``docs/data/18-error-catalog.md``.
"""

from __future__ import annotations

from typing import Any


class ApplicationError(Exception):
    """Base class for expected, handleable application failures."""

    error_code: str = "APPLICATION_ERROR"
    http_status: int = 400
    title: str = "Application error"

    def __init__(self, message: str, **context: Any) -> None:
        super().__init__(message)
        self.message = message
        self.context = context


class NotFoundError(ApplicationError):
    """The requested resource does not exist, or is not visible to this tenant.

    The two cases are deliberately indistinguishable to the client. Returning
    403 for "exists but belongs to another tenant" and 404 for "does not exist"
    would leak the existence of other tenants' records — a cross-tenant
    information disclosure through status codes alone.
    """

    error_code = "RESOURCE_NOT_FOUND"
    http_status = 404
    title = "Resource not found"


class PermissionDeniedError(ApplicationError):
    """The authenticated principal lacks the required permission."""

    error_code = "PERMISSION_DENIED"
    http_status = 403
    title = "Permission denied"


class ModuleDisabledError(ApplicationError):
    """A super admin has switched this module off for the agency."""

    error_code = "MODULE_DISABLED"
    http_status = 403
    title = "This module is not enabled for your agency."


class AuthenticationError(ApplicationError):
    """No valid credentials were supplied."""

    error_code = "AUTHENTICATION_REQUIRED"
    http_status = 401
    title = "Authentication required"


class TenantContextMissingError(AuthenticationError):
    """No tenant context could be resolved for this request.

    Distinct from a generic authentication failure so infrastructure can log
    and test for it specifically. Phase 2's ``TenantResolver`` implementations
    raise this when their (interim, pre-authentication) resolution mechanism
    finds nothing to resolve from — see ``lpg.infrastructure.tenant``.
    """

    error_code = "TENANT_CONTEXT_MISSING"
    title = "Tenant context could not be resolved"


class ConflictError(ApplicationError):
    """The request conflicts with current state."""

    error_code = "CONFLICT"
    http_status = 409
    title = "Conflict"


class ConcurrencyConflictError(ConflictError):
    """The resource was modified by someone else since it was read.

    Surfaced from the optimistic-concurrency version check. Expected in normal
    operation for the offline-first Driver App, where a device may hold a stale
    copy — the client resolves and retries rather than treating it as an error.
    """

    error_code = "CONCURRENCY_CONFLICT"
    title = "Resource was modified concurrently"


class DuplicateRouteAssignmentError(ConflictError):
    """The order is already assigned to a different active route.

    `Route.assign_order()` only rejects a *duplicate* stop on the *same*
    route; this catches the cross-route case, which needs a repository
    query (`RouteRepository.count_active_routes_for_order`) the aggregate
    itself can't perform.
    """

    error_code = "DUPLICATE_ROUTE_ASSIGNMENT"
    title = "Order already assigned to another active route"


class DriverAlreadyOnTripError(ConflictError):
    """The driver already has an open trip (`planned`, `loaded` or
    `in_progress`). One driver drives one trip at a time — further orders go
    onto that trip, or a new trip is planned once it is done."""

    error_code = "DRIVER_ALREADY_ON_TRIP"
    title = "This driver already has an open trip"


class VehicleAlreadyOnTripError(ConflictError):
    """The vehicle is already on another open trip — a van's stock can only
    belong to one trip's manifest at a time."""

    error_code = "VEHICLE_ALREADY_ON_TRIP"
    title = "This vehicle is already on an open trip"


class RouteReconciliationPendingError(ConflictError):
    """A route cannot move `completed -> reconciled` until its vehicle's
    `InventoryLocation` has an *approved* `ReconciliationRecord` (BR-14) —
    Route doesn't reimplement reconciliation, it references Inventory's.
    """

    error_code = "ROUTE_RECONCILIATION_PENDING"
    title = "Vehicle reconciliation has not been approved yet"


class RouteNotLoadedError(ConflictError):
    """A driver can't start, deliver or fail a delivery while the order's
    route is still `planned`: the van hasn't been loaded (BR-12), so the
    route can never reach `in_progress`, which proof of delivery requires.
    """

    error_code = "ROUTE_NOT_LOADED"
    title = "The van has not been loaded for this route yet"


class PaymentNotSettledError(ConflictError):
    """A delivery was completed without settling the payment: less than the
    amount due was collected and the balance was not put on the customer's
    account (ADR-069). The order stays out for delivery until the driver
    collects the rest or records the balance as credit.
    """

    error_code = "PAYMENT_NOT_SETTLED"
    title = "Collect the payment before completing the delivery"


class EmptiesExceedHeldError(ConflictError):
    """A delivery reported more empties of a size than the customer was
    holding before it. Today's cylinders are full and cannot come back yet.
    """

    error_code = "EMPTIES_EXCEED_HELD"
    title = "More empties than the customer is holding"


class CylinderNotOrderableError(ConflictError):
    """A booking named a cylinder type that cannot be ordered right now: it
    is inactive, has no price for the customer's type and branch, or the
    branch has too few filled cylinders of it. The message names the
    cylinder and the reason so staff and customers can act on it.
    """

    error_code = "CYLINDER_NOT_ORDERABLE"
    title = "This cylinder can't be ordered right now"


class IdempotencyConflictError(ConflictError):
    """The same Idempotency-Key was reused with a different request payload.

    A client retrying its own request must send byte-identical (or at least
    fingerprint-identical) content; reusing a key for a genuinely different
    request is a client bug, not a network retry, and must not silently
    execute against, or replay, unrelated stored state.
    """

    error_code = "IDEMPOTENCY_KEY_CONFLICT"
    title = "Idempotency key reused with a different request"


class RateLimitExceededError(ApplicationError):
    """The caller has exceeded the permitted request rate."""

    error_code = "RATE_LIMIT_EXCEEDED"
    http_status = 429
    title = "Rate limit exceeded"

    def __init__(self, message: str, *, retry_after_seconds: int, **context: Any) -> None:
        super().__init__(message, **context)
        self.retry_after_seconds = retry_after_seconds


class ValidationError(ApplicationError):
    """Input failed validation beyond what request-shape checking catches.

    Shape, type and format are handled by Pydantic before a use case runs.
    This covers cross-entity preconditions that require a lookup.
    """

    error_code = "VALIDATION_FAILED"
    http_status = 422
    title = "Validation failed"

    def __init__(
        self, message: str, *, errors: dict[str, list[str]] | None = None, **context: Any
    ) -> None:
        super().__init__(message, **context)
        self.errors = errors or {}


class ServiceUnavailableError(ApplicationError):
    """A required downstream dependency is unavailable."""

    error_code = "SERVICE_UNAVAILABLE"
    http_status = 503
    title = "Service temporarily unavailable"


class InvalidCredentialsError(ApplicationError):
    """Login failed — wrong password, unknown email, or inactive account.

    Distinct from `AuthenticationError` (no credentials supplied at all) and
    deliberately reported identically for "wrong password" and "no such
    user" — the same no-user-enumeration reasoning `NotFoundError` already
    applies to cross-tenant resource lookups.
    """

    error_code = "INVALID_CREDENTIALS"
    http_status = 401
    title = "Invalid credentials"


class AccountLockedError(ApplicationError):
    """Too many consecutive failed logins — see `IdentityUser.record_failed_login`."""

    error_code = "ACCOUNT_LOCKED"
    http_status = 423
    title = "Account temporarily locked"


class RefreshTokenInvalidError(ApplicationError):
    """The refresh token is missing, expired, already rotated, or revoked.

    Also raised (after revoking the whole session) when reuse of an
    already-rotated token is detected — the client cannot distinguish "this
    token was never valid" from "this token was valid but reused," and
    shouldn't be able to.
    """

    error_code = "REFRESH_TOKEN_INVALID"
    http_status = 401
    title = "Session expired or invalid"


class TokenInvalidError(AuthenticationError):
    """An access token failed signature verification, is expired, or is malformed.

    Raised by `JwtSigner.decode_access_token` and, downstream, by
    `JwtTenantResolver` when it cannot resolve a trustworthy principal.
    """

    error_code = "AUTHENTICATION_REQUIRED"
    title = "Access token is invalid or expired"


class ResetTokenExpiredError(ApplicationError):
    """The password-reset link's token TTL has elapsed, or it was already used."""

    error_code = "RESET_TOKEN_EXPIRED"
    http_status = 410
    title = "Password reset link has expired"


class OtpMismatchError(ApplicationError):
    """The OTP code entered does not match what was issued."""

    error_code = "OTP_MISMATCH"
    http_status = 409
    title = "OTP does not match"


class OtpExpiredError(ApplicationError):
    """The OTP's TTL elapsed before it was verified."""

    error_code = "OTP_EXPIRED"
    http_status = 410
    title = "OTP has expired"


class DuplicatePhoneError(ConflictError):
    """A customer with this phone number already exists for the tenant."""

    error_code = "DUPLICATE_PHONE"
    title = "A customer with this phone number already exists."


class CustomerPhoneLockedError(ConflictError):
    """The customer has signed in to the app, so their phone number is fixed.

    The app login (and WhatsApp) belong to the number the customer signed in
    with; changing it on the record would not move them and would lock the
    customer out (BR-41).
    """

    error_code = "CUSTOMER_PHONE_LOCKED"
    title = "The phone number can no longer be changed."


class CustomerProfileLockedError(ConflictError):
    """Customer type and branch are fixed once KYC is verified (BR-41)."""

    error_code = "CUSTOMER_PROFILE_LOCKED"
    title = "Customer type and branch can no longer be changed."


class DuplicateDeviceNameError(ConflictError):
    """Another phone in this agency already has this name."""

    error_code = "DUPLICATE_DEVICE_NAME"
    title = "Another phone in this agency already has this name."


class DuplicateConsumerNumberError(ConflictError):
    """This Consumer Number is already assigned to another customer (BR-22)."""

    error_code = "DUPLICATE_CONSUMER_NUMBER"
    title = "This Consumer Number is already assigned."


class DuplicateLpgSubsidyIdError(ConflictError):
    """This 17-digit LPG ID is already linked to another customer.

    Distinct from `DuplicateConsumerNumberError` — the LPG ID is the
    nationally-standardized OMC/subsidy identifier, not the agency's own
    locally-assigned Consumer Number.
    """

    error_code = "DUPLICATE_LPG_SUBSIDY_ID"
    title = "This LPG ID is already linked to another customer."


class WeakPasswordError(ApplicationError):
    """A new password fails the complexity policy (`Settings`-configured).

    The Pydantic request schema's `min_length` catches the common case
    before a use case ever runs; this exists for checks that need a
    lookup a request-shape validator can't perform (e.g. rejecting reuse of
    the current password).
    """

    error_code = "WEAK_PASSWORD"
    http_status = 400
    title = "Password does not meet complexity requirements"


class DuplicateEmployeeCodeError(ConflictError):
    """The employee already has a driver profile. An employee added with the
    Driver role is given one automatically. The class and code keep their
    older names because clients match on the code."""

    error_code = "DUPLICATE_EMPLOYEE_CODE"
    title = "This employee already has a driver profile."


class DuplicateRegistrationNumberError(ConflictError):
    """A vehicle with this registration number already exists for the tenant."""

    error_code = "DUPLICATE_REGISTRATION_NUMBER"
    title = "A vehicle with this registration number already exists."


class CylinderCapExceededError(ConflictError):
    """BR-04: this booking would exceed the customer's cylinder holding cap."""

    error_code = "CYLINDER_CAP_EXCEEDED"
    title = "This booking would exceed the customer's cylinder holding cap."


class CreditLimitExceededError(ConflictError):
    """BR-19: outstanding balance plus this order would exceed the customer's credit limit."""

    error_code = "CREDIT_LIMIT_EXCEEDED"
    title = "This order would exceed the customer's credit limit."


class IncompletePodError(ApplicationError):
    """A delivery's Proof of Delivery is present but semantically invalid
    (a blank blob reference, out-of-range GPS) — distinct from a missing
    field entirely, which Pydantic already rejects with 422 before a use
    case ever runs (BR-08).
    """

    error_code = "INCOMPLETE_PROOF_OF_DELIVERY"
    http_status = 400
    title = "Proof of delivery is incomplete."


class LicenseNotActivatedError(ConflictError):
    """No license exists for this tenant yet, or one exists but has never
    been activated — raised at login/refresh, distinct from `LicenseExpiredError`
    so the client can render "activate your license" rather than "renew it".
    """

    error_code = "LICENSE_NOT_ACTIVATED"
    title = "This tenant's license has not been activated."


class LicenseExpiredError(ConflictError):
    """The tenant's license is past its grace period (`BLOCKED`) or has been
    revoked — raised at login/refresh and on every authenticated request via
    `JwtTenantResolver`, since a license can expire mid-session.
    """

    error_code = "LICENSE_EXPIRED"
    title = "This tenant's license has expired."


class LicenseActivationFailedError(ConflictError):
    """The presented activation key does not match this tenant's license, or
    the license is already activated/revoked."""

    error_code = "LICENSE_ACTIVATION_FAILED"
    title = "License activation failed."


class LicenseAlreadyIssuedError(ConflictError):
    """This tenant already holds a non-revoked license — `IssueLicenseUseCase`
    raises this instead of letting the attempt fall through to `platform.
    license`'s partial unique index (`uq_license_tenant_id_active`,
    migration `f5746de5730e`) and surface as a raw `IntegrityError`. Revoke
    the existing license first; reissuing after a revoke is the case that
    index exists to allow."""

    error_code = "LICENSE_ALREADY_ISSUED"
    title = "This tenant already has an active license."


class DeviceLimitReachedError(ConflictError):
    """Registering this device would exceed the license's per-app-type device
    cap (BR: never auto-evicts an existing device — the caller must revoke
    one first)."""

    error_code = "DEVICE_LIMIT_REACHED"
    title = "The device limit for this app has been reached."


class TooManyWaitingDevicesError(ConflictError):
    """One login already has the most phones it may have waiting for approval.
    Stops a leaked or careless login from flooding the agency's approval queue
    and its alerts."""

    error_code = "DEVICE_QUEUE_FULL"
    title = "Too many phones from this login are waiting for approval."


class DeviceRequiredError(ApplicationError):
    """The session is not tied to a registered phone: the app sent no install
    ID (or a different one than the session was opened on). A 401 on purpose —
    the app's silent refresh re-binds it to this phone, and only signs out if
    that fails too."""

    error_code = "DEVICE_REQUIRED"
    http_status = 401
    title = "This phone is not registered with the agency."


class DevicePendingError(ApplicationError):
    """The phone is waiting for an admin to approve it."""

    error_code = "DEVICE_PENDING"
    http_status = 403
    title = "This phone is waiting for the agency's approval."


class DeviceBlockedError(ApplicationError):
    """The agency has blocked this phone."""

    error_code = "DEVICE_BLOCKED"
    http_status = 403
    title = "This phone has been blocked by the agency."


class DeviceRemovedError(ApplicationError):
    """The agency removed this phone from its list; signing in again asks for
    approval afresh."""

    error_code = "DEVICE_REMOVED"
    http_status = 403
    title = "This phone was removed from the agency's list."


class TenantSuspendedError(ConflictError):
    """The tenant's agency has been suspended by a `super_admin` —
    deliberately a **second, independent** check from `LicenseExpiredError`,
    checked at the same three call sites (login, refresh,
    `get_tenant_context`) but never merged with it: a suspended agency and
    a revoked/expired license are different facts about a tenant, decided
    by different actors, and the client should render different guidance
    for each ("this agency has been suspended, contact support" vs.
    "activate/renew your license")."""

    error_code = "TENANT_SUSPENDED"
    title = "This tenant's agency has been suspended."


class DuplicateScaleAssetTagError(ConflictError):
    """A scale with this asset tag is already registered at this warehouse
    (Weighment Part 1)."""

    error_code = "DUPLICATE_SCALE_ASSET_TAG"
    title = "A scale with this asset tag is already registered at this warehouse."


class WeighmentCheckRequiredError(ConflictError):
    """MDG 2022 cl. 1.4(c)(d) — 100% of cylinders must be weight-checked
    before load-out. `LoadVehicleForRouteUseCase` raises this when the load
    manifest has a cylinder type with no passing `load_out_full_check`
    `WeighmentRecord` for the route yet (Weighment Part 3)."""

    error_code = "WEIGHMENT_CHECK_REQUIRED"
    title = "A passing 100% weighment check is required before this route can be loaded."


class DuplicateCylinderSerialNumberError(ConflictError):
    """A cylinder unit with this serial number is already registered for
    this tenant (Cylinder Identity, Phase 20 subsystem 3)."""

    error_code = "DUPLICATE_CYLINDER_SERIAL_NUMBER"
    title = "A cylinder unit with this serial number is already registered."


class CylinderDueForStatutoryTestError(ConflictError):
    """Rule 26, Gas Cylinders Rules 2016 — a cylinder cannot be received
    into fillable stock while its periodical retest is due.
    `ReceiveCylinderUnitUseCase` raises this before the domain `receive()`
    command runs."""

    error_code = "CYLINDER_DUE_FOR_STATUTORY_TEST"
    title = "This cylinder's statutory retest is due and cannot be received into stock."


class DuplicateCylinderQRCodeError(ConflictError):
    """A cylinder unit with this QR code is already registered for this tenant."""

    error_code = "DUPLICATE_CYLINDER_QR_CODE"
    title = "A cylinder unit with this QR code is already registered."


class CylinderUnitNotFoundError(NotFoundError):
    """The requested cylinder unit could not be found."""

    error_code = "CYLINDER_UNIT_NOT_FOUND"
    title = "Cylinder unit not found"


class RouteOptimizationDisabledError(ConflictError):
    """`OptimizeRouteSequenceUseCase` raises this when the tenant has not
    opted into `route_optimization_enabled` (AI Operational Intelligence,
    Horizon 1 Stage 5) — the frontend already hides the "Optimise stop
    order" button when this is off, so reaching this means a stale UI
    state or a direct API call; a clear 409 either way, not a silent no-op."""

    error_code = "ROUTE_OPTIMIZATION_DISABLED"
    title = "Route optimization is not enabled for this tenant."
