# 72 — Per-agency WhatsApp setup (ADR-080)

## Why
The WhatsApp assistant (ADR-055) read one Meta access token, app secret and verify token from server
environment variables, and found the tenant from a `whatsapp_phone_number_id` Tenant Configuration key.
Agencies could not connect their own WhatsApp Business number without a deploy and a database edit.

## What the platform needs from Meta (per agency)
| Item | Where in Meta | Used for |
|---|---|---|
| Phone number ID | App > WhatsApp > API Setup | Routes an inbound message to the agency; sender of every reply |
| Access token (permanent, System User) | Business settings > System users > Generate token (`whatsapp_business_messaging`, `whatsapp_business_management`) | Sending replies through the Cloud API |
| App secret | App settings > Basic | Checking `X-Hub-Signature-256` on every inbound webhook |
| Callback URL + verify token | Shown by us, entered in WhatsApp > Configuration > Webhook | Meta's one-time handshake and message delivery |
| WhatsApp Business Account ID (optional) | API Setup | Shown for reference; needed later for templates |
| Webhook field `messages` subscribed | WhatsApp > Configuration > Webhook fields | Delivery of customer messages |

## Scope
1. **Storage** — `messaging.whatsapp_credential`, one row per tenant: number id and business account id
   (clear), access token and app secret (Fernet, `LPG_KYC_ENCRYPTION_KEY`), verify token (clear: a
   handshake string, not a secret), opaque `webhook_token`, `enabled`. Number id is unique across tenants.
   RLS plus a SECURITY DEFINER token to tenant lookup (migration `b7d2e9f1a3c5`).
2. **API** (`tenant:configure`) — `GET/PUT/DELETE /whatsapp-settings`, `POST /whatsapp-settings/rotate-webhook`,
   `POST /whatsapp-settings/test` (reads the number from Meta's Graph API with the saved token).
3. **Webhook** — `GET/POST /api/v1/webhooks/whatsapp/{token}`: the token names the agency, whose own verify
   token and app secret check the handshake and signature. Only messages for that agency's saved number are
   queued. A switched-off agency is acknowledged and ignored. The token-less shared routes stay for the
   platform's `LPG_WHATSAPP_*` setup.
4. **Job** — `handle_whatsapp_message` takes the tenant from the queued job (per-agency URL) or the number
   mapping (shared URL), and replies with that agency's own access token.
5. **Dashboard** — Settings > WhatsApp: details form, enabled switch, test connection, remove, callback URL
   and verify token with copy buttons, issue a new URL and token.
6. **Audit** — saves, removals and rotations are audited by the generic hook; `*_encrypted` columns redacted.

## Not in scope
- Message templates and proactive (outside the 24 hour window) messages.
- Meta Embedded Signup (agency connects its number with a button instead of pasting a token).
- Delivery status callbacks (sent, delivered, read).
