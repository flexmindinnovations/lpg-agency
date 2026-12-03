# 77 — Smaller initial bundle

## Why

The owner asked to minimise the bundle (2026-12-03). The dashboard's initial
bundle was 781 kB (165 kB transferred), over its 700 kB budget. Two causes
made up most of `main.js` (361 kB):

| Cause | Size in `main.js` |
|---|---|
| `app.config.ts` and `app.routes.ts` imported the `@lpg/shared/data-access` barrel, so every generated API function used by a lazy page (303 files) was bundled into `main.js` | 97 kB of generated functions, 163 kB of data-access in all |
| The PrimeNG preset extended the whole Aura preset: tokens for about 100 components, of which the dashboard renders 28 | 129 kB |

## Change

1. A secondary entry point `@lpg/shared/data-access/app-setup` exports only
   what start-up code needs (interceptors, error handler, toast service, API
   configuration, `AuthService`, route guards). `app.config.ts` and
   `app.routes.ts` import from it. This follows `@lpg/shared/ui/app-shell`.
2. `primeng-preset.ts` builds Aura from `aura/base` and the token sets of the
   components in use. A new check in `ui-conventions.spec.ts` fails when a
   `primeng/*` import has no tokens in the preset. ADR-028 addendum.
3. The initial-bundle warning budget is lowered from 700 kB to 650 kB to keep
   the gain. The error budget stays at 1 MB.

No API, database or business-rule change.
