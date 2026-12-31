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

## Out of scope
Message templates (writing after 24 hours), media, delivery receipts, unread
counts, assigning chats to staff, a sidebar badge.
