# Feature 74: Status

**2026-12-03:** built on branch `fix/new-agency-default-modules` (from `main`).
Checks are recorded below as they finish.

**2026-12-03, built and checked (not committed):**
- Backend: 1,896 tests pass without the integration tests (`pytest -m "not
  integration"`); local PostgreSQL was not running, so the integration tests,
  including the new one, run in CI only. `ruff`, `ruff format`, `mypy --strict`
  (449 files) and `lint-imports` (7 contracts) pass; `export_openapi.py --check`
  matches.
- Dashboard: `nx run-many -t test lint` passes for all 34 projects;
  `nx build dashboard` succeeds.
- Browser check with every `/api` call faked: in the Platform Console module
  dialog, "All modules" switched on 11 of 14 and left Scales, Cylinder Units and
  AI Command Center off, each marked as an extra; nothing was saved.
- Not done: the agency created on 2026-12-03 already has the extras on. That is
  live data, so the owner switches them off in the Platform Console (T7).
