# Tasks - 88 Payment result page and payment records

Rules, decisions and risks are in `PLAN.md`. One task at a time; tick only when built and checked.

**Phase A: server, result page, records**
- [x] 1. Backend model: new columns on `online_payment`, the `online_payment_event` table (append-only, RLS), the allowlist minimiser, migration, and the backfill of invoice payment references.
- [x] 2. Webhook: log each verified event once by event id, store the extra fields from the paid event, handle `payment.failed` when it names our link, skip repeats.
- [x] 3. Invoice: the invoice payment line carries the Razorpay payment id as its reference.
- [x] 4. Redirect check and result endpoint: gateway `verify_redirect` (Razorpay HMAC, mock), tenant lookup function, public rate-limited `GET /payments/result`, server-side refresh while pending, neutral answers, no query logging.
- [x] 5. Callback address default (`<dashboard_url>/payment-result`), env examples and `DEPLOY.md`.
- [x] 6. API: the new fields on `OnlinePaymentResponse`, staff gateway-log read, OpenAPI and the generated dashboard and mobile clients.
- [x] 7. Dashboard: public `/payment-result` page, its states, polling, spec and browser check against a faked API.
- [x] 8. Dashboard: Online payments section on order detail and the invoice drawer, gateway log for admin and accountant, `payment.failed` added to the webhook steps on Online Payments.
- [x] 9. Phase A full run (`pytest`, `ruff`, `mypy`, `lint-imports`, `nx run-many -t test lint`, `nx build dashboard`) and docs (BR-39, ADR-085, `payment-flow.md`, `current_phase.md`, `knowledge/12-current-status.md`).
- [ ] 10. **Test-mode spike with the owner (after Phase A is deployed):** a successful test payment, a failed test card, and a closed tab. Record the real redirect parameters, whether a failure redirects, and what `payment.failed` carries. Adjust tasks 2 and 4 if it differs.

**Phase B: customer app**
- [x] 11. Customer app: remember a started payment across a restart (from the server's record, nothing stored on the phone), re-check on open and return, order detail payment card (paid details, failure reason, Try again).
- [x] 12. App Links: Android intent filter with auto verify, router mapping `/app/orders/:id` and the return after sign-in, `/.well-known/assetlinks.json` in the dashboard site (check it ships in the build), the "Open or install the app" fallback page.
- [x] 13. Enable "Open the app" on the result page (Android; the public result names the order id only when the gateway's signature verified).
- [ ] 13b. **Check on a phone with the owner:** deploy, install a customer APK on an Android phone, and confirm `adb shell pm get-app-links com.lpgagency.customer_app` shows `lpg.vitessetec.com: verified`, that a plain order link opens the app, and that "Open the app" on the result page opens the order. iOS Universal Links are a recorded follow-up (they need the Apple team id and a Mac build).
- [x] 14. Phase B full run (Flutter analyze and test for the customer app and the API package, i18n checks, dashboard checks) and docs.

## Found while planning, not in this feature
- The `payment.failed` and `payment_link.paid` payloads carry customer contact details; the minimiser (task 1) is an allowlist, so a new field Razorpay adds later is dropped by default.
- `Sign-in` for a deep link: the customer app's router sends an unauthenticated user to `/login` and then to `/`, so the target is lost. Task 12 fixes it for app links only.
- The event log's `outcome` value `duplicate` is never written: a repeat is recognised before logging and the unique key blocks a second row. It stays in the table's check as a spare value; drop it if it is still unused when the feature closes.
- The redirect signature formula (`link id | reference id | link status | payment id`, HMAC-SHA256 with the key secret) is from Razorpay's documented behaviour and is not yet proven against a real test payment. If it does not match, the page shows "We are checking your payment" and no detail, never a wrong one; task 10 confirms it.
- **Tasks 5 and 7 are now both in; deploy them together.** (Task 5 alone would send customers to a page that did not exist.) Original note: **Do not deploy task 5 without task 7.** From the first deploy of task 5, every new payment link sends the customer to `<PUBLIC_ORIGIN>/payment-result`; until task 7 builds that page, the dashboard has no such route. Merge tasks 5 and 7 together (or set `LPG_PAYMENT_LINK_CALLBACK_URL` to an address that exists until then).
- Task 6 added a permission, `payments:audit` (migration `f7d3b0a5c428`): the gateway log is for agency admin and accountant only. Customer-app screens for the new fields are tasks 11 to 13; the dashboard sections are task 8.
- Task 7 leaves out the "Open the app" button on purpose: it comes with Android App Links in tasks 12 and 13.
- Task 13 added `order_id` to the public `GET /payments/result` answer (empty unless the signature verified, like the order number). The app-link button is Chrome-on-Android only; an in-app browser (a UPI app's or WhatsApp's) may ignore the `intent:` address.
