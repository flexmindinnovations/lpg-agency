# Business Rules

These are the invariant rules the system must enforce. Rules marked **[Explicit]** are directly stated or directly derivable from the blueprint. Rules marked **[Inferred]** are hidden requirements identified through domain analysis. Rules marked **[Confirmed]** have since been settled by stakeholder decision in `business/decisions.md` and are now binding; where a Confirmed rule supersedes an earlier Inferred one, this is noted.

> **Note:** Several rules below (BR-04, BR-09, BR-14, BR-25) referenced open questions that are now resolved — see the "Confirmed" cross-references added inline.

## 1. Cylinder Ledger Rules

**BR-01 [Explicit]** — Every customer has a running Cylinder Ledger tracking, at minimum: Filled Cylinders Delivered, Empty Cylinders Collected, and Current Balance (filled with customer, empty with customer).

**BR-02 [Explicit]** — A standard refill transaction is an *exchange*: +1 Filled to customer, −1 Empty from customer (per blueprint example: "Refill Delivery +1 / −1").

**BR-03 [Explicit]** — An "Empty Return" transaction (customer returns an empty cylinder without receiving a filled one) is recorded as 0 Filled / +1 Empty.

**BR-04 [Confirmed — D-03]** — The system must prevent (or explicitly flag/require override+reason for) a delivery that would result in a customer's filled-cylinder holding exceeding the maximum permitted cylinders per connection. The cap, along with pricing, taxes, and payment terms, is now parameterized by **Customer Type** (Domestic, Commercial, Industrial, Government) rather than a single agency-wide value.

**BR-05 [Inferred]** — A refill booking should not normally be approved if the customer's current empty-cylinder balance is 0 and no empty cylinder will be surrendered at delivery, unless the agency's policy allows "cylinder-on-advance" (new connection sales) — this needs explicit business confirmation.

**BR-06 [Inferred]** — Every cylinder ledger transaction must be immutable/append-only (never destructively edited) to preserve audit integrity; corrections should be made via offsetting/reversal entries, not edits.

**BR-35 [Confirmed — D-44]** — At a delivery, the empties collected of each cylinder size may be at most what the customer was holding **before** that delivery, as the Cylinder Ledger records it (delivered less returned). The cylinders being delivered are full and do not count. A size that is not on the order may be collected too. A customer holding cylinders from before this software shows 0 until the office corrects the balance on the ledger.

## 2. Order Management Rules

**BR-07 [Explicit]** — Orders progress through defined states: New/Pending → Assigned → Delivered, with a Cancelled branch (per blueprint's dashboard order categories).

**BR-08 [Inferred]** — An order cannot be marked "Delivered" without a completed Proof of Delivery (OTP + GPS). *Amended 2026-10-19 (product owner, `planning/features/39-optional-delivery-proof/`): the customer signature and delivery photo are captured when available but are optional.*

**BR-09 [Inferred, partially Confirmed — D-08]** — An order should not be assignable to a driver/vehicle whose current vehicle inventory has insufficient filled cylinder stock to fulfill it. Where stock is insufficient, **partial fulfillment is now permitted** (D-08): the order may be assigned with a partial line-item allocation, generating a Backorder for the remainder rather than blocking assignment entirely.

**BR-10 [Inferred]** — Cancellation of an order after driver assignment (but before delivery) must trigger reversal/return of any provisional inventory allocation.

## 3. Inventory Rules

**BR-11 [Explicit]** — Inventory is tracked at three levels: Warehouse, Vehicle, and Customer.

**BR-12 [Explicit]** — When a driver loads a vehicle, filled and empty cylinder counts increase on the vehicle and must be relieved from warehouse stock correspondingly (implied by the driver example: "Driver loads: 50 Filled, 10 Empty").

**BR-13 [Explicit]** — After each delivery, vehicle stock automatically updates: Filled decreases by cylinders delivered, Empty increases by cylinders collected (per blueprint's worked example: Filled 50→35 after delivering 15; Empty 10→24 after collecting 14).

**BR-14 [Confirmed — D-16, D-31]** — Vehicle inventory may legitimately carry over across multiple days without a full unload (D-31), but **daily reconciliation is mandatory regardless of carry-over**. Any variance must be reportable and can only be approved/adjusted by a Warehouse Manager or Agency Admin, with mandatory audit logging (D-16).

**BR-15 [Confirmed — D-14, D-15]** — Cylinder status now spans seven states, not two: **Filled, Empty, Damaged, Leakage, Quarantine, Scrap, Repair.** Empty cylinders returned to the warehouse are received via a **manual GRN (Goods Receipt Note)** process in Phase 1 before being sent for OMC refill (Phase 2: automated IOCL/BPCL/HPCL integration).

**BR-36 [Confirmed — owner decision 2026-12-23]** — Every goods receipt names the **vendor** it came from: a cylinder supplier (an OMC, one of its bottling plants, or a distributor depot) that an admin has added to the agency's vendor list. The vendor must be active; the receipt's OMC is taken from it, so it is never typed separately. Only an admin (`tenant:configure`) adds, edits, deactivates or reactivates vendors; people who can read inventory can see them (the bank account number is masked for everyone but an admin). A vendor is never deleted, because receipts keep pointing at it: deactivating one only stops it being offered on new receipts. A vendor's name and GSTIN are each used by one vendor per agency. Receipts booked before vendors existed keep their OMC and have no vendor. See `planning/features/84-vendors/`.

**BR-37 [Confirmed — owner decisions 2026-12-23]** — Cylinders bought from a vendor are recorded on a **vendor bill**, entered by hand from the vendor's tax bill. A bill has a vendor, a bill number (unique per vendor), a bill date that is not in the future, an optional due date, terms and notes, and lines; each line names a cylinder size the agency already has, a quantity (1 to 100,000) and a rate of up to four decimals. A line's amount is quantity x rate to the paisa, its GST is that amount x the line's rate to the paisa (half-up), and the bill's tax is the sum of its lines' taxes; a round-off of up to Re 1 either way is allowed. The tax is shown as **CGST and SGST** when the vendor's state is the agency's state (the state in its business profile), otherwise as **IGST**; a bill cannot be saved while either state is missing. Stock is received **against a bill line** (the vendor and OMC come from the bill) and cannot exceed what is billed and not yet received; a receipt booked before its bill arrived stays valid and is linked to a line of the same vendor and cylinder size later, once, with no unlink. **Payments** are added to a bill (cash, bank transfer, UPI or cheque), never more than the balance due, and a wrong one is voided by an admin with a reason, never deleted; paid, part paid and unpaid, and not received, part received and received, are worked out, not typed. A bill can be rewritten or cancelled only while no stock and no counted payment is on it; its due date, terms and notes can always change. A cancelled bill stays on record and is left out of what is owed and of the input GST. The input GST (taxable value and CGST, SGST and IGST by month) is read from non-cancelled bills. Roles: agency admin, manager and accountant record, change and cancel bills, link receipts and read the input GST (`purchases:manage`); agency admin and accountant record payments (`purchases:pay`); receiving stays with `inventory:load`; anyone who can read inventory can see bills. Bills, payments, the input GST and linking a receipt are the **Purchases** module, which a super admin switches on per agency and which needs Inventory; vendors and goods receipts stay with Inventory, because receiving stock needs a vendor. A bill is the purchase cost record only: it does not change what customers are charged.

## 4. Accounting & Payment Rules

**BR-16 [Explicit]** — The system must generate GST-compliant sales invoices (blueprint names "GST reports" and "Sales invoices" but does not define tax calculation rules).

**BR-17 [Inferred]** — Every delivered order must generate exactly one invoice (or be explicitly linked to a consolidated periodic invoice, if the agency supports that model) — the 1:1 vs. consolidated model is not specified in the blueprint.

**BR-18 [Explicit]** — Payment can be collected via Cash, UPI, or Card at time of delivery (driver app), or online in advance (customer app "online payment integration").

**BR-19 [Confirmed — D-11]** — Outstanding balance for a customer must be visible before a new booking is confirmed. The system supports Full Payment, Partial Payment, and Credit, governed by a **per-customer, tenant-configurable credit limit**.

**BR-20 [Confirmed — D-17]** — Payment reversals/refunds follow a defined workflow: Customer Request → Manager Approval → Credit Note → Refund → Ledger Update.

**BR-38 [Confirmed — owner decisions 2026-12-24, amended 2026-12-26]** — An **expense** is money the agency spends that is not a vendor bill. It has a date, a category, an amount, how it was paid, and optionally who was paid, a reference, notes, a vehicle, a trip and the photo or scan of its bill. The amount is more than 0 and at most the system limit, in rupees and paise (two decimal places at most). The date is not in the future (the agency's day, India time) and not more than **90 days back**, unless the person is an agency admin; the limit applies only when the date is being changed. The vehicle and the trip may be any of the agency's; when both are given the trip must be that vehicle's. A **category** has a name that is unique within the agency, ignoring case; every agency starts with a standard list (Fuel; Vehicle repair and service; Insurance, permits and tax; Driver and staff allowance; Rent; Electricity; Phone and internet; Office and stationery; Tea and sundries; Other) and an agency admin can add, rename and switch categories off. A category is **never deleted**: a switched-off one is not offered for a new expense but stays on the old ones. An expense is **never deleted**: an agency admin voids a wrong one with a reason, it stays on the list marked voided with who and why, and it is left out of every total; a voided expense cannot be changed. Every record, change and void is written to the audit log. The **bill photo** must have been uploaded for expenses by the same agency (a JPEG, PNG, WebP or HEIC image or a PDF, up to 10 MB); replacing or removing it deletes the old file. Expenses are **only what the agency records by hand**: a payment made on a vendor bill is not an expense and is never listed or totalled here (owner decision 2026-12-26, replacing the earlier rule that counted vendor payments as spend); it stays on the bill, on the Purchases page. The report is for a date range (at most 366 days) and gives the total, how many expenses make it up, spend by category and spend by vehicle; it is a record of what was spent, not accounts. Roles: agency admin and accountant record and change expenses (`expenses:manage`); agency admin, manager and accountant read them and the report (`expenses:read`); voiding and managing categories need an agency admin (`tenant:configure`). Expenses are their own **Expenses** module, which a super admin switches on per agency (on for every agency that existed when it was added). Expenses do not touch stock, customer balances, cash handover or invoices. Not covered: petty cash, salaries, profit and loss, GST on expenses, approval, and driver claims from the mobile app.

**BR-39 [Confirmed — owner decisions 2026-12-29]** — An **online payment** (a Razorpay payment link for an order) is decided by Razorpay's notice to our server, never by the customer's browser. (1) It becomes **paid** only from a **verified webhook** (HMAC of the raw body with the agency's webhook secret) or from a **server-side fetch** of the payment link with the agency's key. A redirect, a query string or a page visit never marks anything paid, and the status in a redirect address is never shown. (2) Each Razorpay notice is **logged once, by its event id**; a repeat changes nothing and is logged as `duplicate`. The log is append-only (`accounting.online_payment_event`: applied, ignored, duplicate or unknown link). (3) We keep the Razorpay payment id, how it was paid ("Visa credit card ending 4242", "UPI"), the bank or UPI reference, and, for a failed try, Razorpay's reason, the number of failed tries and the time of the last; the invoice's payment line carries the Razorpay payment id as its reference. We keep **no contact details** (no phone, email, UPI address or card holder name): the stored copy of each notice is built from an allowlist of fields, so a field Razorpay adds later is dropped. Razorpay's fee and tax are not kept. (4) After paying, the customer's browser is sent to `<dashboard>/payment-result` (or `LPG_PAYMENT_LINK_CALLBACK_URL`, only on https). That public page shows **our own record**, and shows a payment's details only when the redirect's `razorpay_signature` verifies against that agency's key secret; with a wrong or missing signature it gives the same neutral "we could not confirm this payment" with no data, so it cannot be used to look payments up. It refreshes from Razorpay while the record is still pending and offers a retry link only while the link is open. On Android it also offers **Open the app**, which opens that order in the customer app through an Android App Link (`/app/orders/<id>`); the order id is returned only with a verified signature, like every other detail. (5) A failed try (a `payment.failed` notice naming our link) is recorded and shown to staff and the customer; it never cancels the link, which stays open for another try, and a late `payment.failed` notice never undoes a payment that is already paid. (6) Staff who can see the order see its online payments and their payment ids; the **gateway log** (every notice, what we did with it, and the kept copy) is for `payments:audit`: super admin, agency admin and accountant. The log is kept like the audit log, with no purge.

**BR-40 [Confirmed — owner decision 2026-12-30]** — An **invoice PDF** always prints the supplier's name, address and GSTIN (or "Not registered"), the invoice number and date, the customer, the place of supply, reverse charge (No), HSN, taxable value, the tax split, the total in figures and words, and a signatory block. An agency (`tenant:configure`) chooses only its look: one of three layouts for household and one for business customers (commercial, industrial, government), an accent colour dark enough to read, whether bank details, the UPI QR and the HSN summary show, and a logo and signature (PNG, JPEG or WebP, up to 2 MB). A **customer can print only their own invoices**; any other is answered as not found. See `planning/features/89-invoice-templates/`.

## 5. Customer & KYC Rules

**BR-21 [Explicit]** — Customers must be KYC-verified (blueprint lists "KYC management" as a Customer Management feature) — specific KYC document requirements are not defined and must be sourced from regional regulation.

**BR-22 [Inferred]** — A customer record must be uniquely linked to one Consumer Number; the system should prevent duplicate consumer number mapping to more than one active customer profile.

## 6. Delivery & Driver Rules

**BR-23 [Explicit]** — Delivery confirmation requires OTP verification plus GPS capture. *Amended 2026-10-19 (product owner): customer signature and photo proof, originally also required by the blueprint, are now optional.*

**BR-24 [Inferred]** — A driver should not be assigned deliveries exceeding the physical/loaded capacity of their vehicle — not explicit, but implied by the vehicle-loading example.

**BR-25 [Confirmed — D-29]** — Driver/agency performance KPIs are now defined: On-time Delivery %, Average Delivery Time, Driver Productivity, Revenue, Inventory Accuracy, Customer Satisfaction, Outstanding Collections.

## 7. Notification Rules

**BR-26 [Explicit]** — Customers receive "notifications and reminders" (blueprint names this feature but does not define triggers/cadence).

**BR-27 [Inferred]** — At minimum the following notification triggers should exist (subject to confirmation): booking confirmed, driver assigned/en route, delivery completed (with invoice), payment received, complaint status change, low balance/refill reminder based on average consumption interval.

## 8. Cross-Cutting / Data Integrity Rules

**BR-28 [Inferred]** — All monetary and inventory-affecting actions must be recorded in an audit log capturing who/when/what/before-after values (ties to "Audit Logs" under Security in the extended instructions, and to RBAC).

**BR-29 [Inferred]** — All ledger and inventory mutations must be transactional (all-or-nothing) to prevent partial updates (e.g., a delivery that updates vehicle stock but fails to update the customer ledger).

## 9. New Rules from Confirmed Decisions (see `business/decisions.md`)

**BR-30 [Confirmed — D-01]** — Every business entity (Customer, Order, Inventory, Invoice, etc.) must carry a `tenantId`, and no query or mutation may cross tenant boundaries under any circumstance. This is the foundational data-isolation rule for the multi-tenant architecture.

**BR-31 [Confirmed — D-42]** — Business-configuration values (GST rates, cylinder holding limits, cancellation policies, reminder intervals, credit limits) must be stored as tenant-scoped configuration, never hardcoded, since D-01 establishes multiple tenants with potentially different regional/regulatory needs.

**BR-32 [Confirmed — D-18]** — A driver-declared cash shortfall must follow: Declaration → Investigation → Approval → Adjustment Entry → Audit Log. No shortfall may be silently written off outside this workflow.

**BR-33 [Confirmed — D-20]** — Every customer complaint must be categorized, prioritized, and assigned an SLA at creation; SLA breach must be detectable/reportable (supports the new Complaint Management module — see `modules/complaint-management.md`).

**BR-34 [Confirmed — D-21, D-09]** — Connection closure requires, in order: cylinder return verification → cylinder ledger zero-balance confirmation → deposit refund (via the "Deposit Return" transaction type) → account closure → customer archival (soft, not hard delete, per FR-CM-07).
