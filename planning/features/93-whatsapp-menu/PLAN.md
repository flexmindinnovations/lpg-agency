# 93 — WhatsApp menu and language choice (ADR-088)

## Scope
- Language (English, Hindi, Marathi) asked on first contact, changeable later.
- Menu: book a refill, track, cancel, pay, complaint, gas leak, talk to staff,
  change language. Buttons/lists; no model call.
- Booking: cylinder, quantity, day (today to day after tomorrow), address when
  there is no primary one, summary, confirm / change / cancel. Cash on delivery.
- Typed questions still go to the assistant, told the chosen language.
- Migration `d1f7b3a9c5e2`: `whatsapp_conversation.language`, `awaiting`.

## Out of scope
Unregistered numbers (unchanged fixed reply), message templates, editing the
menu from the dashboard.
