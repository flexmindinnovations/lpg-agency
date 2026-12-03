# 79 — Status

**2026-12-03:** built and checked on branch `feat/solid-surfaces`; not committed.

- `nx run-many -t test lint`: 34 projects pass. `nx build dashboard` succeeds.
- Browser check with every `/api` call faked on Inventory, Dispatch and
  Customers: selects, inputs, date fields and filter-bar buttons are 43px;
  breadcrumb-row page actions, drawer and dialog buttons are the compact
  32px (the owner asked to keep them compact; the first version made them
  43px too). The dropdown
  search box is 245 of the 247px panel width, with an underline that turns
  brand blue and doubles in thickness on focus.
- Owner follow-up (2026-12-03): an 8px gap under the search box, so the
  highlighted first option no longer touches the underline. Measured: 12px
  from the underline to the first option (list padding included), light and
  dark.
