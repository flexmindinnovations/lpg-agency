# Plan - 86 Stepper pages for the vendor and vendor bill forms

## Why
The Add vendor and Record a vendor bill forms are long forms in a side drawer: many fields stacked in a narrow column, no sense of progress, and a lot of scrolling. The owner asked for both to work like the Add a new customer flow: a page with steps.

## Decisions (owner, 2026-12-24)
- **Add and edit both** use the stepper page. The form drawers are removed, so there is one way to do each job.
- **No drafts.** An unfinished form is not stored; leaving with changes asks first (the same unsaved-changes prompt the customer flow uses, without "save draft").
- **Vendor: 4 steps** - Supplier, Contact and address, Tax and payment, Review. **Bill: 3 steps** - Bill details, Cylinders billed, Review (with the totals). Each ends on a Review step that shows everything before the Save button.

## Pages and addresses
Each module keeps its own top-level path (the sidebar marks an item active by path):
- Vendors: `/vendors/new`, `/vendors/:id/edit`. Permission `tenant:configure` (admin), module Inventory, as today.
- Purchases: `/purchases/new`, `/purchases/:id/edit`. Permission `purchases:manage`, module Purchases, as today.
- The list pages keep their grids and viewing drawers. "Add vendor", "Edit" and "Record bill" navigate to the page instead of opening a drawer; Save returns to the list with a confirmation toast, Cancel returns after the unsaved-changes prompt.
- Opening an edit page for a record that does not exist, or that can no longer be edited (a bill with stock received or a payment), shows the same message the drawer shows today and a way back.

## Shared piece
A new `lpg-step-form` in `libs/shared/ui`: the page heading, a PrimeNG stepper (as the customer flow uses), a bordered card with the step's content projected, and a footer with Back, Next, Cancel and, on the last step, the Save button with a busy state. It takes the step titles, the current step and a per-step validity, and does not move on while the current step is invalid (fields are marked touched so their messages show). The customer onboarding wizard is left as it is (see Out of scope). The unsaved-changes guard is a small shared function that asks the component whether it has unsaved changes.

Convention: a form of more than ten fields (or several groups of fields) is a stepper page, not a drawer. Added to AGENTS.md. Two checks in `ui-conventions.spec.ts`: no `p-drawer` holds more than ten `lpg-form-field`s (nine- and ten-field drawers exist in customers, cylinder units and inventory, so ten is the line; "several groups" cannot be checked by a machine and stays a review rule), and `<p-stepper>` is used only inside `lpg-step-form` (the customer onboarding wizard is allowed until it is moved).

## Content of the steps
- Vendor: Supplier (name, OMC, plant or depot code); Contact and address (contact person, phone, email, address, city, state, PIN); Tax and payment (GSTIN, PAN, payment terms, bank name, account number, IFSC) with Notes; Review (a read-only summary of all, using `lpg-detail-list`, each group with an Edit link back to its step).
- Bill: Bill details (vendor, bill number, bill date, due date, terms, notes); Cylinders billed (the lines, add and remove, each with its figures); Review (every line, the sub total, tax split, round-off with "Round to rupee", and the total, with an Edit link to each step).
- Validation, messages and the figures are unchanged: the same validators, the same bill maths (`bill-math.ts`), the same server errors shown on the step they belong to.
- Phone-sized screens: the stepper shows step numbers only, the footer buttons stack, fields are one column.

## Out of scope
- Moving the customer onboarding wizard onto `lpg-step-form` (it has drafts and OCR; a later cleanup, recorded in TASKS).
- Any backend change. No API, database or permission changes.
- The viewing drawers (vendor details, bill details, payments, receive stock, input GST) stay drawers.

## Risks
- Two large components are replaced (vendor form inside `vendors-page.ts`, `bill-form-drawer.ts`). Their tests move with them; the browser check covers add, edit, validation, back and forward between steps, and leaving with unsaved changes.
- A bookmarked or shared link to an edit page must still work after a reload (the page loads the record by its id).
