# Plan - 87 Expenses (record what the agency spends, and report it)

## Why
An agency spends money every day on things that are not cylinders: fuel, repairs, rent, electricity, tea. Today the platform records what comes in (orders, payments, cash handover) and what is paid to vendors for cylinders (feature 85), but nothing else that goes out. The owner cannot see where the money went in a month, or what a van costs to run. This is gap D15 in `docs/research/feature-gap-analysis.md` (expense tracking), cut to its first slice.

## Decisions (owner, 2026-12-24)
- **Scope: record and report.** Each expense is recorded with date, category, amount, how it was paid and an optional bill photo. A report shows spend by category for a period. **Not in this feature:** petty cash float, salaries, profit and loss.
- **Who:** agency admin and accountant record and edit expenses. **No approval step.** (Drivers claiming from the Driver app is not built.)
- **Links:** an expense can name a vehicle and a trip, both optional, so fuel and repairs can be totalled per van. An expense with neither is just a category.
- **Vendor bills count as spend automatically, by payment:** each vendor payment (feature 85) appears in the expense report on the day it was paid, for the amount paid. A part-paid bill counts only what was paid; a voided payment drops out. No double entry.
- **Categories:** a starter list each agency can edit (add, rename, switch off).
- **Module:** Expenses is its own switch in the super admin's modules dialog, on for every agency that exists today (like Purchases in #263).
- **GST:** amount only. No tax amount or supplier GSTIN yet.

## Rules (confirmed by the owner 2026-12-24; now BR-38 in `docs/business/business-rules.md`)
1. An expense has: date, category, amount (more than 0, two decimals), payment mode (cash, bank transfer, UPI, cheque; the same four as vendor payments), paid to (free text, optional), reference (optional), notes (optional), vehicle (optional), trip (optional), photo (optional).
2. The date cannot be in the future, judged on the agency's day (India time), and not earlier than 90 days back unless the person is an agency admin. (Proposed: stops a typo year, still lets an accountant catch up on last month.)
3. A vehicle may be any vehicle of the agency, active or not. A trip may be any trip of the agency; when both are given the trip's vehicle must be the same vehicle.
4. **Edit:** admin and accountant can change any field of an expense; every change is written to the audit log with who and what. **Void:** only an agency admin (`tenant:configure`), with a reason, never a delete. A voided expense stays visible (struck through, with who and why) and is left out of every total.
5. **Categories:** a name unique within the agency, ignoring case. A category that has expenses cannot be deleted, only switched off; a switched-off category is not offered for new expenses but stays on old ones. Starter list, which an agency can rename or switch off: Fuel; Vehicle repair and service; Insurance, permits and tax; Driver and staff allowance; Rent; Electricity; Phone and internet; Office and stationery; Tea and sundries; Other.
6. **Vendor purchases** is not a category. It is a fixed line in the report, built from non-voided vendor bill payments, shown read-only with a link to the bill. It appears only when the agency has the Purchases module on.
7. **Report:** for a date range (default the current month): total, a row per category with total and share, the Vendor purchases line, and per-vehicle totals. The list below it shows each expense and each vendor payment, newest first, filterable by category, vehicle, payment mode and text.
8. Expenses are the agency's own cost record. They do not touch stock, customer balances, cash handover or invoices.

## Backend
- Domain: `Expense` and `ExpenseCategory` aggregates (money in `Decimal`), in the accounting area next to cash handover. `PaymentMode` is reused from the vendor bill code, not copied.
- Tables (migration, RLS, audit columns): `expense_category`, `expense`. The migration also writes the starter categories for every agency that exists; new agencies get them when they are created.
- Use cases: create, update, void, get, list; list, create, rename and switch off a category; summary for a period (reads the expense table and the vendor payments).
- API: `/api/v1/expenses` (list, get, create, update), `/expenses/{id}/void`, `/expenses/summary`, `/expense-categories` (list, create, update). Code-first OpenAPI; the generated spec is committed (ADR-026).
- Permissions (to confirm): `expenses:read` and `expenses:manage` for agency admin and accountant; read-only for manager. Void needs `tenant:configure`. Permissions are copied per user, so the migration backfills existing admins and accountants (as feature 85 did).
- Module: `expenses` in `TOGGLEABLE_MODULES`, path regex `^/expenses(/|$)` and `^/expense-categories(/|$)`, group Logistics... (group to confirm: Operations is also reasonable). A migration switches it on for every agency.
- Audit log for create, edit, void and category changes.

## Dashboard
- **Expenses page** at its own top-level path `/expenses`: a summary strip (total, by category, Vendor purchases) above a grid, a date-range and filter bar, `rowActionsColumn` for edit and void. Vendor payments show as read-only rows with a link to their bill. Status shown with `StatusChipCell` (Active, Voided).
- **Add and edit** in a side drawer: about nine fields (date, category, amount, mode, paid to, reference, vehicle, trip, notes), under the ten-field line of the stepper convention (feature 86). Category and vehicle are searchable `p-select`s; trip uses `lpg-search-select`.
- **Void** as a confirm dialog with a required reason.
- **Expense categories** page under Settings: list, add, rename, switch off.
- A `ui-conventions` pass: tokens, shared components, labels tied to controls.

## Out of scope
Petty cash and the day-end cash check, salaries and payroll, profit and loss, GST on expenses and input credit, recurring expenses, budgets and limits, approval workflow, driver claims from the mobile app, export to Tally or CSV, splitting one expense across categories.

## Risks
- Reading vendor payments into the report couples Expenses to Purchases; the report must work, with the line left out, when Purchases is off.
- A category list per agency means seeding at agency creation as well as in the migration; a missed path leaves a new agency with an empty list. The category page also lets an admin add the first one.
- "Spend" mixes cash basis (vendor payments) with what the owner types in; the report names the basis on screen so the totals are not read as accounts.

## Open for the owner (all four settled: the defaults stood)
1. May a manager see expenses (read only)? Default: yes.
2. Should an admin-only 90-day back-date limit apply? Default: yes, as in rule 2.
3. Should Expenses sit under Logistics or Operations in the modules dialog? Default: Logistics, beside Purchases.
4. Bill photo: kept as a separate last task, because it needs the shared document upload checked first. Default: include it.

## Built differently from this plan
- The trip on the expense form is a plain searchable dropdown of the trips on the chosen date, not `lpg-search-select`, because the trips list has no text search.
- The expense bill photo is stored under the agency's own `expense-bills` folder and the server refuses a reference outside it; this was not spelled out above.
- The expenses list does not mark rows that have a bill; the bill is on the details drawer.
