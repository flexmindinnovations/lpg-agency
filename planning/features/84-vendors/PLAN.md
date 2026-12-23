# Plan - 84 Vendors (cylinder suppliers)

## Problem
Goods receipt records where stock came from as a free-text-ish OMC code (`source_omc`: iocl, bpcl, hpcl, other) plus challan, invoice and truck numbers. There is no record of *which plant or depot* a delivery came from, its GSTIN, contact or payment terms. Staff cannot look up a supplier, and the same plant is typed differently each time (owner request, 2026-12-23).

## Scope (agreed with the owner, 2026-12-23)
- **Vendors are cylinder suppliers only**: OMCs, their bottling plants and distributor depots. No transporters, fuel or garages.
- A **Vendors** master: list, search, add, edit, deactivate.
- **Goods receipt picks a vendor** from a searchable dropdown instead of the OMC code.
- **Existing receipts stay unlinked.** No one-time matching of old OMC text to vendors.
- Its own **Vendors page** in the dashboard (list, search, add and edit in a side drawer), like the other masters.

## Fields
| Field | Required | Rule |
|---|---|---|
| Name | Yes | e.g. "IOCL Taloja Bottling Plant"; unique per tenant among live vendors, ignoring case. |
| OMC | Yes | `iocl`, `bpcl`, `hpcl` or `other` (the same set goods receipt uses today, `OMC_CODES`). |
| Plant or depot code | No | The supplier's own code. |
| Contact person | No | |
| Phone | Yes | |
| Email | No | Format checked. |
| Address, city, state, PIN | No | State is a GST state; PIN is 6 digits. |
| GSTIN | No | 15-character format check; unique per tenant when given. The state code must match the chosen state when both are given. |
| PAN | No | 10-character format check. |
| Payment terms | No | Short text, e.g. "7 days". |
| Bank name, account number, IFSC | No | IFSC format check. The account number is shown masked in lists. |
| Status | Yes | Active or inactive. Inactive vendors cannot be picked on a new receipt but stay on old ones. |
| Notes | No | |
Audit fields, tenant and soft delete as on other records.

## Design
**Backend** (Clean Architecture, one repository per aggregate, one transaction per command)
- New aggregate `Vendor` in `domain/inventory/` (it exists only to serve goods receipt), `VendorRepository` port, SQLAlchemy model in the `inventory` schema, repository, use cases (create, update, set active, get, list with search and pagination), schemas and a `vendors` router under `/api/v1`.
- **Migration:** create `inventory.vendor` with tenant row-level security (same predicate as the other inventory tables), a unique index on `(tenant_id, lower(name))` where not deleted, and one on `(tenant_id, gstin)` where gstin is not null and not deleted. Add nullable `vendor_id` (FK to `inventory.vendor`) to `inventory.goods_receipt_note`. Nothing else changes: `source_omc` stays.
- **Goods receipt:** `RecordGoodsReceiptCommand` gains an optional `vendor_id`. When given, the vendor must belong to the tenant and be active, and `source_omc` is **set from the vendor's OMC** so existing reports that read `source_omc` keep working. Without a vendor, behaviour is exactly as today. The GRN response gains `vendor_id` and `vendor_name`.
- **Permissions (to confirm):** read with `inventory:read`; add, edit and deactivate with `inventory:load` (the people who receive goods). No new permission or seed migration. A vendor never leaks across tenants (tenant-isolation test).
- Log create, update and deactivate as security-relevant actions (bank details are sensitive).
- `openapi.json` regenerated.

**Dashboard**
- New `Vendors` page at its own top-level path `/vendors` with its own guards (`inventory:read`, inventory module), sidebar item, `lpg-section-card`, AG Grid via the shared wrapper (name link opens the drawer, `StatusChipCell` for status, one `rowActionsColumn`), search box with `aria-label`, add and edit in a `p-drawer` (`#content` template, one `.modal-actions` footer), `lpg-form-field` on every control, searchable `p-select` for OMC and state.
- Goods receipt modal: the **Source OMC** dropdown becomes a searchable **Vendor** `p-select` (active vendors, each shown as name and OMC). The vendor is optional so receiving is never blocked by an empty master; with none chosen the receipt has no OMC. A short "No vendors yet. Add one on the Vendors page" hint appears when the list is empty and the person may add vendors.
- Receipt lists and the GRN detail show the vendor name.

**Mobile:** not affected (goods receipt is dashboard-only).

## Out of scope (recorded in TASKS.md)
- Linking "Return to OMC" to a vendor (it also takes an OMC code).
- Vendor documents, credit limits, MSME registration, purchase orders or payables.
- Bulk import of vendors.
- Matching old receipts to vendors.

## Risks and decisions to confirm
- **Vendor optional on a receipt** keeps receiving unblocked, but means some receipts have no OMC. Making it required later is a one-line rule once vendors are set up.
- **Permissions:** `inventory:load` for writes is a suggestion; say if only admins should manage vendors (then `tenant:configure`, as warehouses do).
- Bank account numbers are stored as text and masked in lists, not encrypted at rest; say if the platform has an encryption convention to follow.
