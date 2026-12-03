# 81 — Less main-thread blocking on the dashboard (TBT)

## Why

Measured by the requesting session (2026-12-03), production build, faked API,
cold cache, 4x CPU slowdown: Home TBT 632 ms (1.6 s dark), Customers 1.4–2.1 s,
Inventory 3.5–3.7 s. Layout shift was low and the screens paint solid
surfaces, so the cost is JavaScript. The owner cares about Core Web Vitals.

## How it is measured

A Playwright script serves the production build (`dist/apps/dashboard/browser`)
from a local static server and answers every `/api` call from the committed
OpenAPI spec (`backend/openapi/openapi.json`), 40 rows per list, 40 ms per
call. Nothing reaches a live server; a write call or an unanswered path would
be reported (none were). Each run uses a fresh browser context (cold cache),
CDP `Emulation.setCPUThrottlingRate` 4, a 1440×900 window, and the theme set
in `localStorage` (`lpg.theme`). TBT is the sum of `longtask` entries' time
over 50 ms from navigation until 4 s pass without a new long task. Before and
after builds are measured alternately to cancel machine drift.

Pages: Home `/`, Customers `/customers`, Inventory `/inventory`, and Inventory
with a godown selected (`/inventory?type=warehouse&id=…`), light and dark.

Profiles (CDP CPU profiler on a source-mapped build) and Chrome traces showed
where the long tasks go.

## Causes found and changes

| # | Cause | Change |
|---|---|---|
| 1 | Every `p-drawer` built its body with the page. Angular creates projected content when the parent renders, even though PrimeNG only shows it while open. Inventory has nine drawers of forms (selects, number inputs, a date picker, a grid): about 3 s of the 3.6 s. | Each drawer's body goes in `<ng-template #content>`, which PrimeNG builds only while the drawer is open. Done on all 63 drawers (27 files) so there is one way; a new check in `ui-conventions.spec.ts` and a row in AGENTS.md's conventions table keep it. |
| 2 | The app shell's sliding nav highlight read element sizes in a frame callback up to six times during page load. Each read made the browser lay out the half-built page (≈150 ms per load in profiles), and the page was laid out again afterwards. | The highlight and the scroll-into-view work run once, after the next frame has been laid out and painted; requests made before then share that one run. |
| 3 | Home's charts were all created in one task (`afterNextRender`), and the ResizeObserver's first report made every chart draw a second time at the size it was just drawn at. | `ChartDrawQueue` creates one chart per task; the observer resizes only when the size really changed. |
| 4 | After those, building AG Grid was the largest cost left: about 190 ms per table at 4x, with several forced layouts each. Inventory with a godown built three tables at once, two of them below the fold. | The shared `lpg-data-grid` builds AG Grid when the table comes within a screen's height of view (IntersectionObserver), before printing, or when a CSV download is asked for; until then it shows its loading skeleton. Without IntersectionObserver (tests) it builds at once. |

No API, database or business-rule change. No change to the initial bundle.

## Behaviour

- A drawer's fields are built fresh each time it opens. Every drawer already
  resets its form when opened, so what the user sees is the same; the file
  pickers and the delivery signature pad now start empty without the code
  that used to clear them (removed from `order-detail.ts`).
- The nav highlight moves one frame later than before.
- Charts appear one after another, a few milliseconds apart.
- A table below the fold shows its loading skeleton until it is scrolled
  near; a table on screen shows it for a frame. Layout shift did not change.
