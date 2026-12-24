# Plan - 85 Vendor bills (buy cylinders from vendors)

## Why
The agency buys filled cylinders from vendors (OMCs, and private brands such as Supergas) and gets a tax bill each time. Today a goods receipt records only a quantity: nothing says what the stock cost, what tax was paid, or whether the vendor has been paid. The owner's sample bill (details kept out of the repository) shaped this plan: one line of 55 commercial cylinders (21 kg) at a rate with four decimals (about Rs 2,389.25 each), HSN 27111900, sub total about Rs 1.31 lakh, CGST 9% and SGST 9%, paid in full on the bill date (terms: cash), with a vendor GSTIN, an agency GSTIN, a bill number, a bill date and a due date.

## Decisions (owner, 2026-12-23)
- **Record the bill first, then receive stock against it.** A receipt is booked against a bill line, so what arrived is always compared with what was billed.
- **Track payments** to each vendor: every bill shows paid, part paid or unpaid, with its balance due.
- **Record the input GST** on each bill (CGST and SGST, or IGST) so it can be totalled for a period.
- **Type the bill in.** No PDF reading in this feature.
- **A receipt without a bill is still allowed** (stock can arrive before the bill). Today's vendor-only receipt stays as it is, and it is linked to a bill line later.
- **Roles confirmed:** bills are recorded, edited and cancelled by agency admin, manager and accountant (`purchases:manage`); payments by agency admin and accountant (`purchases:pay`); receiving stays with `inventory:load`.
- **Cylinder sizes:** no new sizes. A bill line can name only a cylinder type the agency already has, from the standard list (ADR-079). The sample bill's 21 kg commercial size is not on that list, so a bill like it cannot be recorded until the agency has a matching size; the form says so and points an admin to Cylinders & Prices.

## Rules proposed here (to be confirmed)
1. A bill has: vendor, bill number, bill date, due date, terms (free text, for example CASH), notes, and one or more lines. A line has: cylinder type, quantity, rate (up to 4 decimals), GST rate, HSN. The line amount is quantity x rate, rounded to 2 decimals. The system works out sub total, tax and total. A round-off of up to Re 1 is allowed.
2. Bill number is unique per vendor in an agency. The bill date cannot be in the future.
3. **Tax split:** CGST plus SGST when the vendor's state equals the agency's state, otherwise IGST. The agency's state comes from its business profile (the same state its GSTIN is registered in). If the agency has no business profile, or the vendor has no state, the bill cannot be saved and says what to fill in.
4. **Receiving:** a receipt names a bill line and a godown; it credits Filled stock exactly as goods receipt does today. The quantity cannot exceed what is billed and not yet received. A short delivery leaves the line part received. The vendor and OMC on the receipt come from the bill.
5. **Payments:** append-only entries with amount, date, mode (cash, bank transfer, UPI, cheque), reference and notes. The total paid cannot exceed the bill total. A wrong entry is voided by an admin (`tenant:configure`, so an accountant can record a payment but not void it) with a reason, never deleted.
6. A bill can be edited, and cancelled by anyone with `purchases:manage`, only while it has no receipt and no payment. After that, only due date, terms and notes can change.
7. The bill is the purchase cost record only. It does not change what customers are charged.
8. **Linking later:** a receipt that has no bill can be linked to a bill line afterwards, by someone with `purchases:manage`. The line must be for the same vendor and the same cylinder type, and the receipt's quantity must fit in what is billed and not yet received. A receipt links to one line only. There is no unlink: a wrong link is fixed by an admin in the database, and the plan can add one later. Until linked, the receipt shows as "No bill yet", and the bill shows the line as not received.
9. Supergas is added as a supplier brand next to IOCL, BPCL, HPCL and Other (vendor and receipt codes).

## Backend
- Domain: `VendorBill` aggregate with lines and payments in `domain/inventory/` (money in `Decimal`). Paid and received states are derived, not stored.
- Tables (migration, RLS, audit columns): `inventory.vendor_bill`, `inventory.vendor_bill_line`, `inventory.vendor_bill_payment`; `goods_receipt_note` gains nullable `vendor_bill_line_id`. Totals numeric(14,2), rates numeric(12,4).
- Use cases: record, edit, cancel, get, list (search, vendor, payment and receipt status, date range), record payment, void payment. The receipt use case gains the bill line, with the over-receipt check.
- API: `/api/v1/vendor-bills` (list, get, create, update, cancel), `/vendor-bills/{id}/payments` (add, void); receipts keep `POST /warehouses/{id}/goods-receipt-notes` with an optional `vendor_bill_line_id` (a receipt with only a vendor stays valid), and `POST /goods-receipt-notes/{id}/link-bill-line` attaches one later. Input GST by month.
- Permissions (to confirm): read `inventory:read`; record, edit and cancel bills `purchases:manage` (agency admin, manager, accountant); payments `purchases:pay` (agency admin, accountant); receiving stays `inventory:load`. Two new permission codes and their role grants.
- Audit log for every create, edit, cancel and payment.

## Dashboard
- **Purchases page** (`/purchases`, Logistics group): grid of bills with payment and receipt status chips, balance due, search and filters; the bill number opens a drawer with the lines, the tax split, what has been received per line, the payments, and the actions Receive stock, Record payment, Edit and Cancel (each only for people allowed).
- **Record a bill** drawer: vendor, bill number and dates, a lines table (cylinder type, quantity, rate, GST rate), live totals that match the printed bill.
- **Receipts with no bill yet:** the bill drawer lists the vendor's unlinked receipts for the same cylinder type, with a Link action; a receipt that still has no bill is shown as "No bill yet".
- **Receive stock** from a bill: godown and a quantity per line, prefilled with what is still due.
- **Input GST** summary by month.

## Out of scope
Reading the vendor PDF, purchase orders, debit notes and returns to vendor, vendor statements and ageing, TDS, vendor documents and credit limits, moving cost into selling prices.

## Risks
- The agency GSTIN must be set to split the tax; some agencies may not have set it.
- A receipt linked to the wrong line: only same vendor and cylinder type are offered, and the quantity must fit.
- A size on a vendor's bill that the agency does not have (such as 21 kg) blocks recording that line; the form must say what to do.

## Open for the owner
None. All questions are answered.
