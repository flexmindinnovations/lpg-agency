# Tasks - 84 Vendors

Work one task at a time; tick only when implemented and verified.

## Backend
- [x] 1. `Vendor` domain entity (validation: GSTIN, PAN, IFSC, PIN, phone, email, OMC; GSTIN state matches state) with unit tests.
- [x] 2. Migration: `inventory.vendor` + RLS + unique indexes; `goods_receipt_note.vendor_id`. Model and repository (`VendorRepository` port).
- [x] 3. Use cases: create, update, set active, get, list (search, pagination) with unit tests.
- [x] 4. Router `/api/v1/vendors`, schemas, audit logging; read needs `inventory:read`, add, edit and deactivate need `tenant:configure`; regenerate `openapi.json`.
- [x] 5. Goods receipt: required `vendor_id` (same-tenant, active), `source_omc` no longer in the request and derived from the vendor; GRN response gains `vendor_id` and `vendor_name`. Update the existing goods receipt tests. Unit tests, incl. missing, inactive and other-tenant vendor.
- [x] 6. Tenant-isolation test for vendors; ruff, `mypy --strict`, `lint-imports`, `pytest`.

## Dashboard
- [ ] 7. Data-access: vendor service and generated client types.
- [ ] 8. Vendors page (grid, search, add and edit drawer, deactivate), route, guards, sidebar item; Add, Edit and Deactivate only for `tenant:configure`, read-only for others.
- [ ] 9. Goods receipt modal: required, searchable Vendor dropdown replaces Source OMC; the no-vendors message differs for admins and others; vendor shown in receipt views.
- [ ] 10. Unit tests; add the new conventions to `ui-conventions.spec.ts` only if a new rule is introduced; `nx test lint`, `nx build dashboard`; browser check against a faked API.

## Docs
- [ ] 11. STATUS.md, `planning/current_phase.md`, `knowledge/12-current-status.md`, business rule note for vendors (docs), ADR only if an architectural decision changes.

## Found, not done
- "Return to OMC" also takes an OMC code; link it to a vendor in a follow-up.
- Vendor documents, credit limit, MSME, purchase orders, payables, bulk import.
