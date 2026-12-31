# 90 — Live refresh of invoices and online payments

## Requirement
An open invoice or order screen shows a payment (or a failed or closed link)
without being reopened.

## Design
- Backend: `billing.changed` (ids only: `order_id`, `invoice_id`) on
  `tenant:{t}:billing`, published after commit for `InvoiceGenerated`,
  `PaymentCollected`, `RefundApproved`, `OnlinePaymentReceived` and the new
  `OnlinePaymentUpdated` (failed try, expired, cancelled).
- WebSocket intent `billing`: staff with `invoices:read` or `orders:read`.
- Dashboard: invoice drawer, online payments section, invoice list and order
  page refetch through the REST API on a matching message or a reconnect.

No database or REST API change. Mobile apps are out of scope.
