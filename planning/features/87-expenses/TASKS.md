# Tasks - 87 Expenses

Rules and open questions are in `PLAN.md`. One task at a time; tick only when built and checked.

- [x] 1. Backend model: `Expense` and `ExpenseCategory` in the domain, repository ports, tables and RLS in a migration, starter categories for existing agencies and at agency creation, with domain and repository tests (including tenant isolation).
- [x] 2. Backend use cases and API: expenses (create, update, void, get, list), categories, and the summary for a period (including vendor payments); permissions `expenses:read` and `expenses:manage` with the migration backfill; audit log; OpenAPI spec regenerated.
- [x] 3. Module switch: `expenses` in the modules list (path regex, migration turning it on for every agency), shown in the super admin's modules dialog.
- [x] 4. Dashboard data access: `ExpenseService` and `ExpenseCategoryService`, models from the generated spec.
- [x] 5. Dashboard Expenses page: summary strip, filters, grid, add and edit drawer, void dialog, link to a vendor bill.
- [x] 6. Dashboard Expense categories page under Settings.
- [x] 7. Bill photo on an expense (checks the shared document upload first; can be dropped).
- [x] 8. Full run: backend `pytest`, `ruff`, `mypy`, `lint-imports`; dashboard `nx run-many -t test lint`, `nx build dashboard`; browser check against a faked API at desktop and phone width.
- [x] 9. Docs: STATUS, `planning/current_phase.md`, `knowledge/12-current-status.md`, business rule in `docs/business/business-rules.md`, an ADR note only if a decision there changed.

## Found while planning, not in this feature
- Manager read access, back-dating limit and module group are open questions in `PLAN.md`.
- [x] 10. Owner change 2026-12-26: Expenses shows only what is added by hand; vendor bill payments are removed from its list, totals and API (they stay on the Purchases page). Backend list and summary, API shapes, dashboard page, tests, BR-38.
