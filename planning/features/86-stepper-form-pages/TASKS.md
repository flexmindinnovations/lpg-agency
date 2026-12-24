# Tasks - 86 Stepper pages for the vendor and vendor bill forms

- [x] 1. `lpg-step-form` in `libs/shared/ui` (stepper, footer, per-step validity, busy Save) with unit tests and a story; shared unsaved-changes guard.
- [x] 2. Vendor stepper page: routes `/vendors/new` and `/vendors/:id/edit`, four steps and Review; remove the form drawer; list page navigates; tests.
- [ ] 3. Bill stepper page: routes `/purchases/new` and `/purchases/:id/edit`, three steps and Review with totals; remove the form drawer; list and bill drawer navigate; tests.
- [ ] 4. Convention in AGENTS.md and a check in `ui-conventions.spec.ts`.
- [ ] 5. `nx run-many -t test lint`, `nx build dashboard`, browser check against a faked API (desktop and phone width).
- [ ] 6. Docs: STATUS, `planning/current_phase.md`, `knowledge/12-current-status.md`.

## Found, not done here
- Move the customer onboarding wizard onto `lpg-step-form`.
