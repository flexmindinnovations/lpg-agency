"""Reading a Razorpay notice: what we keep, and what we drop.

A Razorpay payment entity carries the customer's phone, email, UPI address
and card holder name. None of that is needed to run the agency's books, and
the DPDP Act asks us to hold no more personal data than we need, so the copy
we log is built from an **allowlist**: a field Razorpay adds later is dropped
by default, never stored by accident.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping

_LINK_FIELDS = ("id", "status", "reference_id", "amount", "amount_paid", "currency")
_PAYMENT_FIELDS = (
    "id",
    "status",
    "method",
    "amount",
    "currency",
    "created_at",
    "bank",
    "wallet",
    "error_code",
    "error_description",
    "error_reason",
    "error_source",
    "error_step",
)
_NOTE_FIELDS = ("tenant_id", "online_payment_id", "order_id")
_ACQUIRER_FIELDS = ("rrn", "upi_transaction_id", "bank_transaction_id")
_CARD_FIELDS = ("network", "last4", "type", "issuer")

# Free-text values are cut so one odd notice cannot bloat the log.
_MAX_TEXT = 300


def _pick(source: object, fields: tuple[str, ...]) -> dict[str, object]:
    if not isinstance(source, dict):
        return {}
    kept: dict[str, object] = {}
    for field in fields:
        value = source.get(field)
        if isinstance(value, str):
            kept[field] = value[:_MAX_TEXT]
        elif isinstance(value, int | float) and not isinstance(value, bool):
            kept[field] = value
    return kept


def entity_of(event: Mapping[str, Any], name: str) -> dict[str, Any]:
    """`event.payload.<name>.entity`, or `{}` when any step is missing or odd:
    a verified notice with an unexpected shape must never raise.
    """
    payload = event.get("payload")
    section = payload.get(name) if isinstance(payload, dict) else None
    entity = section.get("entity") if isinstance(section, dict) else None
    return entity if isinstance(entity, dict) else {}


def minimise_event(event: Mapping[str, Any]) -> dict[str, object]:
    """The copy of a notice that is safe to keep: allowlisted fields only."""
    link = entity_of(event, "payment_link")
    payment = entity_of(event, "payment")

    kept: dict[str, object] = {}
    if isinstance(event.get("event"), str):
        kept["event"] = event["event"]
    created_at = event.get("created_at")
    if isinstance(created_at, int) and not isinstance(created_at, bool):
        kept["created_at"] = created_at

    if link:
        link_kept: dict[str, object] = _pick(link, _LINK_FIELDS)
        notes = _pick(link.get("notes"), _NOTE_FIELDS)
        if notes:
            link_kept["notes"] = notes
        kept["payment_link"] = link_kept
    if payment:
        payment_kept: dict[str, object] = _pick(payment, _PAYMENT_FIELDS)
        acquirer = _pick(payment.get("acquirer_data"), _ACQUIRER_FIELDS)
        if acquirer:
            payment_kept["acquirer_data"] = acquirer
        card = _pick(payment.get("card"), _CARD_FIELDS)
        if card:
            payment_kept["card"] = card
        notes = _pick(payment.get("notes"), _NOTE_FIELDS)
        if notes:
            payment_kept["notes"] = notes
        kept["payment"] = payment_kept
    return kept


def acquirer_reference(payment: Mapping[str, Any]) -> str | None:
    """The bank or UPI reference quoted in a dispute, when Razorpay gives one."""
    acquirer = payment.get("acquirer_data")
    if not isinstance(acquirer, dict):
        return None
    for field in _ACQUIRER_FIELDS:
        value = acquirer.get(field)
        if isinstance(value, str) and value:
            return value[:64]
    return None


def method_detail(payment: Mapping[str, Any]) -> str | None:
    """A masked, human line for how the customer paid, such as
    "Visa credit card ending 4242". It never includes a UPI address.
    """
    method = payment.get("method")
    if not isinstance(method, str) or not method:
        return None
    if method == "card":
        card = payment.get("card")
        card = card if isinstance(card, dict) else {}
        network = str(card.get("network") or "").strip()
        kind = str(card.get("type") or "").strip().lower()
        last4 = str(card.get("last4") or "").strip()
        name = " ".join(part for part in (network, kind, "card") if part)
        return f"{name} ending {last4}"[:80] if last4 else name[:80]
    if method == "netbanking":
        bank = payment.get("bank")
        return f"Netbanking ({bank})" if isinstance(bank, str) and bank else "Netbanking"
    if method == "wallet":
        wallet = payment.get("wallet")
        return f"Wallet ({wallet})" if isinstance(wallet, str) and wallet else "Wallet"
    return "UPI" if method == "upi" else method.replace("_", " ").capitalize()[:80]


def failure_of(payment: Mapping[str, Any]) -> tuple[str | None, str | None]:
    """The gateway's code and reason for a failed try, as `(code, reason)`."""
    code = payment.get("error_code")
    reason = payment.get("error_description") or payment.get("error_reason")
    return (
        code[:64] if isinstance(code, str) and code else None,
        reason[:_MAX_TEXT] if isinstance(reason, str) and reason else None,
    )
