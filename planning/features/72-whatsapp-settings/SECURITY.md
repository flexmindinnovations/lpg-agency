# 72b — Security hardening, 2026-12-01

Follows `planning/security/security-audit-2026-10-31.md`. What changed:

| Area | Change |
|---|---|
| XSS, dashboard | `Content-Security-Policy` now blocks script that is not loaded from this site (`script-src 'self'`; no inline scripts, `eval` or `javascript:` URLs). The theme bootstrap moved from an inline script to `/theme-init.js` and critical-CSS inlining (which adds an inline loader script) is off in the production build. Styles stay `'unsafe-inline'` (PrimeNG and Angular inject `<style>` at run time). Verified by loading the production build under the policy in headless Chromium: no violations on the sign-in page. |
| XSS, dashboard | `safeFrameUrl()` checks the scheme before a URL is trusted for an `<iframe>` (KYC document, thermal receipt, driver map): only same-origin, `https:` and `blob:`. `javascript:`, `data:`, `file:` and `http:` are refused. |
| XSS, files | Caddy no longer overwrites a stricter `Content-Security-Policy` an API response sets, so file downloads keep `sandbox` (the previous `header` rule replaced it). |
| API | Every JSON API response carries `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'` (Swagger and ReDoc pages, non-production only, are left out). |
| Webhooks | WhatsApp handshake endpoints are rate limited per IP. Messages are only queued for the number saved by the agency whose secret signed them. Secrets are encrypted, write-only and redacted in the audit log. |
| Dependencies | Python: dnspython, opentelemetry-api, svglib upgraded (pip-audit clean). npm: production dependencies have 0 advisories; the remaining dev-only findings (Storybook, Nx tooling) do not ship. |

Still open from the earlier audit: locked-account login message (#13), Actions pinned by SHA (#15), the
backup and SSH items under "Deploy and operations".
