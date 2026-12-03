# 81 — Tasks

- [x] T1 Measurement harness: production build, every `/api` call answered from the OpenAPI spec, cold cache, 4x CPU; TBT, longest task, LCP, CLS.
- [x] T2 Profile Inventory, Customers and Home (CPU profiles on a source-mapped build, Chrome traces).
- [x] T3 Build drawer content only when the drawer opens (`<ng-template #content>`), on every drawer; convention row in AGENTS.md and a check in `ui-conventions.spec.ts`.
- [x] T4 App shell: read nav geometry once, after the frame is laid out.
- [x] T5 Charts: one chart created per task; no redraw for the size it was drawn at.
- [x] T5b Tables: build AG Grid only when it comes near the screen (or to print, or for a CSV download).
- [x] T6 Measure before and after the same way; record the numbers in STATUS.md.
- [x] T7 Unit tests for the changes; `nx run-many -t test lint`, `nx build dashboard`; initial bundle not larger.
- [x] T8 Check the changed screens in a browser against the faked API.

## Found, not done

- Customers is still about 1 s: start-up (main bundle and shell), its one
  table, and PrimeNG's per-component theme work (`@primeuix/styled`) on each
  first use of a component type.
- `lpg-data-grid` registers `AllCommunityModule`. Registering only the modules
  in use (row model, pagination, quick filter, CSV export, tooltips, row
  selection, filters, cell styles) would shrink the 476 kB grid chunk and each
  grid's setup. Needs care: a missing module fails only at run time.
- The grid wrapper forces `refreshCells` after every data change, rebuilding
  every cell component (15–55 ms in profiles). It could refresh only when
  renderers are missing, which is the case it was added for.
- Inventory with a godown selected shows a layout shift of 0.68 in the
  harness, before and after this work (the requesting session saw 0–0.02
  without a godown). The cause was not looked into; check with real data.
- `marked` and DOMPurify are evaluated on every page (about 20 ms at 4x)
  because the markdown pipe sits in a shared chunk; only the AI assistant
  uses it.
- The measurement harness lives outside the repository; committing it as a
  script would let anyone repeat these numbers.

