# Security re-audit - 2026-12-01

Follow-up to `security-audit-2026-10-31.md`, on main at #219. Code review only; nothing could be checked on the production droplet.

## Checked and sound
- **XSS (dashboard):** the only `[innerHTML]` binding is the AI answer, rendered through `marked` then DOMPurify with a prose-only tag/attribute allowlist. The `bypassSecurityTrustResourceUrl` uses are for PDF preview URLs built from blobs, not user text. `npm audit --omit=dev` reports 0 vulnerabilities (the DOMPurify critical from October is gone).
- **PDFs/print:** Jinja environment has `autoescape=True`.
- **SQL injection:** the `sa.text(f"...")` sites interpolate constants only (reporting views, materialized view names).
- **WhatsApp webhook:** HMAC-SHA256 over raw bytes checked before parsing, constant-time compare, verify token compared in constant time, text capped at 2000 chars, jobs keyed by Meta message id.
- **Mobile:** cleartext traffic is enabled only in the debug manifests; release builds use HTTPS only.

## Fixed in this change
| Severity | Finding | Fix |
|---|---|---|
| Low | Android apps allowed OS backup of app data (default `allowBackup=true`) | `android:allowBackup="false"` in all three apps |
| Low | Unauthenticated WhatsApp and Razorpay webhooks had no rate limit, so forged posts could force unlimited HMAC work | Per-IP limit of 600/min (well above real Meta/Razorpay traffic) |

## Still open
- `npm audit` (dev tooling only: nx, jest, storybook, cross-spawn): 2 critical, 11 high, all build-time, none ship in the bundle. Fixing needs major Nx/Storybook bumps; plan as its own PR.
- `script-src` CSP: needs `inlineCritical: false` in the production build and a browser test pass.
- Account lockout message reveals that an email exists (after 5 failures). Left as is because the apps show it to real users; revisit with a product decision.
- Droplet-side items from the October report remain the owner's: `LPG_ENVIRONMENT=production`, backups, SSH hardening, FCM key rotation, Firebase key restrictions.
