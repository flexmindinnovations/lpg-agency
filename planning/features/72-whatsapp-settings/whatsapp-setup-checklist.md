# WhatsApp setup: what to get from Meta, and where to put it (2026-12-01)

Applies to feature 72 / ADR-080. Each agency connects its own WhatsApp Business number. Nothing below
goes in chat: paste it into the dashboard page only.

## A. What you must obtain from Meta (once per agency)
1. A Meta developer account and a **Business app** (developers.facebook.com > My Apps > Create App > Business). Add the **WhatsApp** product.
2. A **WhatsApp Business number** attached to the app. Start with the free test number Meta gives you (it can message up to 5 numbers you add as recipients). For real customers add the agency's own number: it must not already be registered on the WhatsApp or WhatsApp Business app, and the Meta business must be verified.
3. **Phone number ID**: WhatsApp > API Setup, under "From". A long number. It is not the phone number.
4. **WhatsApp Business Account ID** (optional): same page. Shown for reference.
5. **Access token**: the one on API Setup lasts 24 hours, so use a permanent one: Business settings > Users > System users > Add > give it the app (full control) > Generate token with the permissions `whatsapp_business_messaging` and `whatsapp_business_management`, never expiring.
6. **App secret**: App settings > Basic > App secret > Show.

## B. What you do in the dashboard (needs the tenant:configure permission)
1. Settings > WhatsApp. Paste Phone number ID, (optional) Business Account ID, Access token and App secret. Leave "Answer customers on WhatsApp" on. Save.
2. Press **Test connection**. Expect "Meta accepted this token and number" with the verified name and number.
3. The page now shows a **Callback URL** and a **Verify token**. Copy both.

## C. What you do back in Meta
1. WhatsApp > Configuration > Webhook > Edit. Paste the Callback URL and the Verify token. Click **Verify and save** (Meta calls our URL once; it must succeed).
2. Under **Webhook fields** subscribe to `messages`.
3. Send a WhatsApp message to the number from a phone that is a registered customer of the agency (the sender's phone number must match a customer). The assistant replies.

## D. Server settings (already in place, no action)
- Per-agency token and secret are stored encrypted with the existing `LPG_KYC_ENCRYPTION_KEY`. Do not rotate or lose it, or agencies must re-enter them.
- The AI assistant runs on the platform's model key (`LPG_AI_PROVIDER` and its API key). WhatsApp replies need it; without it the assistant cannot answer.
- The old `LPG_WHATSAPP_*` variables stay as a fallback for the shared platform number. Leave them unset when every agency uses its own.

## E. Things to know
- Replies are free-form text inside Meta's 24 hour window after the customer's message. Proactive messages (reminders, templates) are not sent yet, so no template approval is needed for this.
- "Issue a new URL and token" retires the old callback at once; update Meta straight afterwards or customers get no answers.
- A number can be connected to only one agency.
- The temporary 24 hour token stops working after a day: if replies stop, run Test connection.
