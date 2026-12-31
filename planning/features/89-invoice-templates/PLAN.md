# 89 — Invoice templates

## Why
The invoice PDF (xhtml2pdf) wraps amounts onto two lines, prints "Rs.", and
looks dated. The customer app draws a second, different PDF that has no agency
name, GSTIN, HSN or tax split. `POST /print-jobs/document` did not limit a
customer to their own invoices.

## What
- Server PDF rendered by WeasyPrint with the bundled Inter font.
- Three layouts: `clean` (default), `business` (CGST and SGST columns),
  `household` (amount due and UPI QR first).
- Per agency (tenant config `invoice_template`): layout for domestic and for
  business customers, accent colour, show/hide bank details, UPI QR and HSN
  summary; logo and signature images. Statutory fields cannot be hidden.
- Dashboard: Settings → Invoice template, with a preview.
- Customer app downloads the server PDF.
- A customer can print only their own invoices.

## API
`GET/PUT /invoice-template`, `POST|DELETE /invoice-template/{logo|signature}`,
`POST /invoice-template/preview` (all `tenant:configure`). No migration.

## Not in scope
Round-off, discounts, cylinder deposits (no business rules exist for them),
a free-form template editor.
