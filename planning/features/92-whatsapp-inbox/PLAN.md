# 92 — WhatsApp inbox: staff see chats and reply

## Requirement
An agency admin sees what customers wrote on WhatsApp and what the AI
assistant answered, and can reply.

## Design (ADR-087)
- Dashboard `/whatsapp`: chat list with search, message thread, reply box.
- A staff reply (or "Take over") pauses the assistant for that chat until
  "Resume assistant". A quote waiting for confirmation is dropped.
- Replies only within 24 hours of the customer's last message (Meta's rule).
- Permissions `whatsapp:read`, `whatsapp:reply`: agency admin and super admin.
- Live refresh: `whatsapp.changed` (no content) on `tenant:{t}:whatsapp`.
- API: `/whatsapp/conversations` (list, one, reply, pause). Chats are addressed
  by id, so no phone number appears in a URL.
- Migration `b4a1c7e9d2f8`: `whatsapp_message.sent_by`; conversation `id`,
  `assistant_paused_at`, `assistant_paused_by`; the two permissions.

## Unread (added 2026-12-31)
- Sidebar badge and per-chat count of customer messages staff have not seen,
  shared by the agency's staff; a pop-up names the sender of a new one.
- Opening a chat marks it read up to the newest message shown; replying does too.
- `GET /whatsapp/unread`, `POST /whatsapp/conversations/{id}/read`; migration
  `c8e2a5f1b7d4` adds `staff_read_at`.

## Out of scope
Message templates (writing after 24 hours), media, delivery receipts, unread
counts per staff member, assigning chats to staff, sounds and browser
notifications when the dashboard is not open.
