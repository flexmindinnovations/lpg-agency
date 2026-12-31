# 91 — WhatsApp readiness fixes

## Why
A readiness check of the WhatsApp assistant (features 37 and 72) found faults that block real customers.

## Scope
1. **Double booking:** two confirmations handled at once booked two orders. The pending quote row is now
   locked until the booking commits.
2. **Two switches:** an agency with its own number had to set `whatsapp_ai_enabled` as well as the switch on
   Settings > WhatsApp. The page's switch is now enough; the key applies to the shared platform number only
   (ADR-080 amendment).
3. **Date:** the model was not told today's date, and "today" was the UTC day. Both now use India time.
4. **Cylinder holding cap (BR-04):** not applied to WhatsApp bookings. Now applied at quote and booking.

No API or database change.

## Not in scope
Per-customer message limit, staff conversation view, delivery receipts, consent and retention, proactive
notifications, self-registration, media messages.
