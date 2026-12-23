# Tasks - 85 Vendor bills

## Blocked on the owner
- [ ] Sizes list from the owner; add them to the standard cylinder size list (ADR-079).
- [ ] Answers to the two open questions in PLAN.md (roles, sizes). Receipt without a bill: decided, kept and linked later.

## Backend
- [ ] 1. Supergas as a supplier brand (vendor, receipt and return codes; migration for the check constraints).
- [ ] 2. `VendorBill`, lines and payments domain with unit tests (totals, tax split, rounding, rules 1 to 6).
- [ ] 3. Migration, models, repository; permissions and role grants.
- [ ] 4. Use cases with unit tests; receipt against a bill line with the over-receipt check; linking an existing receipt to a bill line (same vendor and cylinder type, quantity fits).
- [ ] 5. Router `/vendor-bills`, payments, input GST by month; audit; regenerate `openapi.json`.
- [ ] 6. Integration and tenant-isolation tests; ruff, `mypy --strict`, `lint-imports`, `pytest`.

## Dashboard
- [ ] 7. Data-access service and generated client.
- [ ] 8. Purchases page and bill drawer (record, edit, cancel, payments).
- [ ] 9. Receive stock from a bill; link a receipt with no bill yet; input GST summary.
- [ ] 10. Unit tests, `nx test lint`, `nx build dashboard`, browser check against a faked API.

## Docs
- [ ] 11. STATUS, `planning/current_phase.md`, `knowledge/12-current-status.md`, business rules.
