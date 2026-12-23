# Status - 84 Vendors

**2026-12-23:** Planned, not started. The owner confirmed: vendors are cylinder suppliers only; goods receipt picks a vendor from a dropdown; existing receipts stay unlinked; the master has its own Vendors page. Field list and design are in PLAN.md. The owner then decided (2026-12-23): **only admins** (`tenant:configure`) add and edit vendors, and the **vendor is required** on a goods receipt. The plan is updated; nothing is open for the owner except the release order (vendors must exist before receiving works, see PLAN.md, Risks).

- Nothing is implemented. No code, migration or test has been written.

**2026-12-23 (backend, task 1):** the `Vendor` aggregate (`domain/inventory/vendor.py`) is done: name, OMC and phone required; GSTIN, PAN, IFSC, bank account, PIN, email and state validated and stored normalised (phone as E.164, state as a GST state code); a GSTIN and state that disagree are refused, and the state is taken from the GSTIN when not given. Reuses the existing GSTIN, GST-state and phone helpers. 34 unit tests (`tests/unit/test_vendor.py`); ruff, `mypy --strict` and import-linter pass. Next: task 2 (migration, model, repository).

**2026-12-23 (backend, tasks 2 to 4):** done and verified.
- **Database:** migration `b7c1e4a9d352` adds `inventory.vendor` (row-level security, name and GSTIN each unique per agency among live vendors, the app role cannot delete) and a nullable `goods_receipt_note.vendor_id`. Applied, rolled back and re-applied on a local database.
- **Code:** `VendorModel`, the `VendorRepository` port and its SQLAlchemy repository; use cases to create, update, deactivate or reactivate, get and list (search, OMC and active filters, page size capped at 200); `require_active_vendor` for goods receipt to use in task 5.
- **API:** `/api/v1/vendors` (list and get need `inventory:read`; add, edit and active need `tenant:configure`). The path is part of the Inventory module, so it is gated with it. A field that breaks a rule (bad GSTIN, state not matching it) answers 409 with the reason in `detail`, the app-wide convention; an unknown OMC answers 422. The full bank account number goes only to someone with `tenant:configure`; others get the last four digits. `openapi.json` is regenerated.
- **Audit:** the generic audit hook records vendor changes and now redacts `bank_account_number` (the trail shows that it changed, never the number).
- **Checks:** 50 vendor unit tests, 7 audit-redaction tests, 10 repository integration tests (round trip, per-agency uniqueness, another agency sees nothing, row-level security refuses a write into another agency) and 5 HTTP tests against the real stack all pass; ruff, `mypy --strict` and import-linter pass.

Next: task 5 (goods receipt takes a required vendor).
