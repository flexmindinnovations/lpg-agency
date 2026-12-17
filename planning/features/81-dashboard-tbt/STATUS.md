# 81 — Status

**2026-12-03:** done in worktree `sharp-margulis-9a3ba4` (branch
`flex/sharp-margulis-9a3ba4`). Not committed, merged or deployed.

## Results

Production build, every `/api` call faked from the OpenAPI spec, cold cache,
4x CPU, 1440×900 (method in PLAN.md). Median of 6 runs each; the before build
(`main` at `7e80d5fc`) and the after build were measured alternately.

| Page | Theme | TBT before | TBT after | Change | Longest task | LCP |
|---|---|---|---|---|---|---|
| Home | light | 1260 ms | 881 ms | −30% | 583 → 429 ms | 2082 → 1606 ms |
| Home | dark | 1242 ms | 770 ms | −38% | 590 → 410 ms | 2112 → 1492 ms |
| Customers | light | 1080 ms | 998 ms | −8% | 497 → 407 ms | 1816 → 1734 ms |
| Customers | dark | 1141 ms | 976 ms | −14% | 530 → 384 ms | 1864 → 1760 ms |
| Inventory | light | 1377 ms | 554 ms | −60% | 854 → 408 ms | 1720 → 1188 ms |
| Inventory | dark | 1245 ms | 581 ms | −53% | 813 → 423 ms | 1642 → 1214 ms |
| Inventory, godown selected | light | 2161 ms | 1558 ms | −28% | 1026 → 662 ms | 2814 → 2194 ms |
| Inventory, godown selected | dark | 2201 ms | 1566 ms | −29% | 972 → 668 ms | 2804 → 2218 ms |

- TBT here counts from navigation start, so the absolute numbers differ from
  the requesting session's (Home 632 ms there). Runs vary by ±30% on this
  machine; earlier same-method runs put Inventory's before at 2.9–3.7 s and
  after at 0.6–0.8 s.
- Layout shift did not change on any page. No run made a write call or hit a
  path the fake could not answer.
- Initial bundle: 605.89 kB before and after (150.97 kB transferred).

## Checks

- `npx nx run-many -t test lint`: all 34 projects pass (the first full run
  failed only on a mistake in a new spec, fixed and re-run for `shared-ui`
  and `dashboard`). `npx nx build dashboard` succeeds; the two component-style
  budget warnings (app shell, dispatch) were there before.
- New tests: `chart.component.spec.ts` (one chart per task, no draw after
  leaving the page, no redraw at the same size), the app shell's single
  post-layout measurement, the grid's build-near-view / print / CSV paths, and
  the drawer convention check in `ui-conventions.spec.ts`.
- Browser check against the faked API (production build): Inventory builds 1
  of 3 tables at load and all 3 after scrolling; the Receive Goods drawer has
  no fields before opening, has them when open, moves focus in, returns focus
  to its button on close, and has them again on reopening; a customer record
  opens from its link; Home draws all 6 charts; the nav highlight shows; the
  notification drawer opens. No console errors.

The measurement and check scripts are outside the repository, in the shared
notes folder of the session that asked for this work (`tbt-harness/`).
