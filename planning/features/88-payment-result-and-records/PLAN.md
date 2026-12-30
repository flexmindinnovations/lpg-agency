# Plan - 88 Payment result page and payment records

## Why
Today a customer who pays a Razorpay link is never sent back to us. Razorpay shows its own "payment successful" page and the customer is left there. Nothing in the code receives a redirect (`LPG_PAYMENT_LINK_CALLBACK_URL` is blank everywhere), a failed try is never recorded, and what Razorpay tells us is mostly thrown away: the Razorpay payment id and method are saved on `accounting.online_payment` but the API never returns the id, and when a payment is applied to an invoice the invoice's payment line is created with no reference, so the dashboard's "Ref ..." stays empty for online payments. Staff cannot quote a payment id to Razorpay or a bank, and a customer cannot quote one to us.

Standard practice, and what this plan follows: **the server-to-server notice (webhook), or a server-side check with the gateway, decides whether money moved; the redirect only decides what the customer sees.** A redirect is a browser address anyone can type, so it never marks anything paid. The gateway's notices are logged (once each), and the useful fields are kept on our side.

## Decisions (owner, 2026-12-29)
- **Landing:** both. A public **result page** on our own site first (works for every channel: app, WhatsApp, a link staff sent), and an **Open the customer app** button on it that opens the app on the order (Android App Links; later phase).
- **Failed attempts are recorded** (declined card, UPI timeout) with Razorpay's reason. Staff see them on the order; the customer sees "Your payment did not go through, try again".
- **What we keep from each Razorpay notice:** key fields plus a log of every notice (event id, type, time, minimised payload) **without contact details** (no phone, email, UPI address or card holder name).
- Customers see their payment id, method, date and amount. Staff see the same plus failure reasons and the gateway log. Razorpay's fee and tax are **not** kept in this feature.

## Rules (candidate BR-39, to be confirmed before it is written into `docs/business/business-rules.md`)
1. A payment becomes `paid` only from a verified webhook or from a server-side fetch of the payment link. A redirect, a query string or a page visit never does.
2. Each Razorpay notice is logged once, by its event id; a repeat changes nothing.
3. The result page shows details of a payment only when the redirect's own `razorpay_signature` verifies against that agency's key secret. Otherwise it shows a neutral "We are checking your payment" and no data.
4. The status shown on the page is **ours** (read from our record, after a server-side refresh if it still says pending), never the `razorpay_payment_link_status` in the address.
5. Personal contact details from Razorpay are never stored in the log (an allowlist keeps only the fields we need; everything else is dropped).

## How the redirect works (from Razorpay's documented behaviour; confirmed in the test-mode spike, task 10)
- We already send `callback_url` and `callback_method: get` when creating a link and our `reference_id` is our own `online_payment_id`. Razorpay appends `razorpay_payment_id`, `razorpay_payment_link_id`, `razorpay_payment_link_reference_id` (= our id), `razorpay_payment_link_status` and `razorpay_signature` to the address.
- The signature is an HMAC-SHA256 with the agency's **key secret** (not the webhook secret) over `payment_link_id|reference_id|status|payment_id`. To be checked against Razorpay's current docs when building.
- **Razorpay redirects after a completed payment. A failed attempt stays on Razorpay's own page with a Retry button** (to be confirmed in the spike). So failure is shown to us by a `payment.failed` notice, not by a redirect; the result page handles whatever arrives (paid, still checking, not completed).

## Backend
- `accounting.online_payment`: add `acquirer_reference` (UPI transaction id / bank reference / RRN, for disputes), `method_detail` (for example "Visa ending 4242", "UPI", "HDFC netbanking"), `failure_code`, `failure_reason`, `failed_attempts`, `last_failed_at`. Migration + RLS unchanged.
- New append-only table `accounting.online_payment_event`: tenant, online payment (nullable when the link is unknown), provider, **provider event id** (unique per provider: the dedupe), event type, received at, outcome (`applied`, `ignored`, `duplicate`, `unknown_link`), minimised payload JSON. RLS per tenant. No update or delete.
- Webhook: read the event id header, log every verified event, skip a repeat, store the extra fields from the paid event, and handle `payment.failed` when it names our link.
- Invoice: when a payment is applied, set the invoice payment's `reference` to the Razorpay payment id. One-off backfill for payments already applied.
- Result endpoint (public, rate limited): `GET /payments/result` with the Razorpay parameters. A new `SECURITY DEFINER` function finds the tenant from the online payment id (same pattern as the webhook token function). Verifies the signature, refreshes from Razorpay if still pending, answers with a small public result: state, order number, amount, payment id, method, and a retry link only while the link is open. Wrong or missing signature: neutral answer, same shape, no data.
- Callback address: when `LPG_PAYMENT_LINK_CALLBACK_URL` is blank, default to `<dashboard_url>/payment-result`.
- API: `OnlinePaymentResponse` gains `provider_payment_id`, `method_detail`, `failure_reason`, `failed_attempts`. A staff-only read of an order's gateway log.
- The gateway protocol gains `verify_redirect(params)`, implemented by the Razorpay and mock adapters.

## Dashboard
- Public page `/payment-result` (outside the sign-in guard, like reset-password; `noindex`). States: **Payment received** (order number, amount, payment id with copy, method), **Confirming your payment** (checks again every few seconds for about a minute, then says it will update by itself), **Payment not completed** (with the retry link while it is open), **We could not verify this page** (ask the agency). Button "Open the app" appears in phase B.
- Order detail and the invoice drawer: an **Online payments** section card listing each attempt (date, amount, method, payment id, status chip, failure reason) and, for agency admin and accountant, the gateway log.
- Online Payments settings: the webhook steps list a fourth event, `payment.failed`, and a note for agencies already set up to tick it.

## Customer app
- Remember a payment that was started, across the app being closed, and re-check it when the app opens or returns; an order detail card shows the payment (paid details, or the failure reason with a Try again button).
  - **Design (task 11, 2026-12-30):** nothing is stored on the phone. The server already keeps every try (status, failure reason, the still-open link) and `POST /orders/{id}/payment-links` reuses the open link, so the app reads the open payment from `GET /orders/{id}/online-payments`. That survives the app being closed, and shows on another device. Re-check: once, quietly, when the section first knows of an open payment; again when the app returns; and on the "Check Payment Status" button. The card shows paid (how, when, payment id with copy), a failed try (reason and "Try again"), or waiting.
- **Phase B, app links:** an Android App Link `https://<site>/app/orders/<id>` (verified by `/.well-known/assetlinks.json` on the dashboard site) opens the order; the router maps it to the order screen and returns there after sign-in. Where the app is not installed the same address shows a small "Open or install the app" page.

## Out of scope
- iOS Universal Links (needs the Apple team id and a Mac build); recorded in TASKS.
- Razorpay refunds through the API, settlements and fee reconciliation, Razorpay Route.
- A push or WhatsApp "payment received" message (a domain event exists; separate task).
- The admin and driver apps (they do not take online payments).

## Risks
- Razorpay's real behaviour for failed attempts is unverified (does a failure redirect, does `payment.failed` name our link). Task 10 checks both in test mode before the failed-attempt code is finished; the rest does not depend on it.
- Agencies that already set up the webhook must tick `payment.failed` themselves; until then failures are not recorded (nothing breaks).
- A public endpoint: rate limited, neutral on any mismatch, and no data without a valid signature, so it cannot be used to look up payments.
- The result address carries the payment id in its query string. Caddy writes no access log, and the API must not log the query (checked in task 4).
- Android App Links need the app's signing fingerprint(s) in `assetlinks.json`; the internal test key and Google Play's app-signing key differ.

## Open for the owner (defaults stand unless changed)
- Who sees the gateway log: agency admin and accountant (default).
- Keep the log forever, like the audit log (default), or purge after a period.
- The signing fingerprints for `assetlinks.json` (internal test key now; Play app-signing key when the app is on Play).
