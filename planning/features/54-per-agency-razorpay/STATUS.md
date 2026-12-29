# Status

Implemented 2026-10-31. Backend unit tests and the payment integration smoke tests pass locally against
PostgreSQL 16; dashboard specs pass. Not yet exercised against Razorpay itself (needs a real key): use
"Test connection" on the Online Payments page after saving a key.

**2026-12-29:** the Online Payments page now warns, at the top and beside the webhook steps, while no webhook secret is saved. It says what happens without one, as the code works: the customer app re-checks a payment only while it is still open and comes back to the front (`pay_online_section.dart`), and neither the dashboard's invoice drawer nor a WhatsApp link re-checks. The warning goes away once a secret is saved. The backend still accepts a save without a webhook secret (`SetPaymentCredentialsUseCase`), and the adapter rejects every webhook for an agency with none (HTTP 400), so the warning is the only guard. Tests: four new specs; browser check against a faked API passes at desktop and phone width.

**2026-12-29 (2):** wording fix after an agency read "Webhook secret" as something Razorpay gives them. The field hint and step 2 of the webhook box now say Razorpay does not give one: the agency makes up any long random text and types the same text into Razorpay's Secret box and into this page. A first-time visitor is also told that Test connection and the webhook address appear after the first save. Dashboard text only; no API change.
