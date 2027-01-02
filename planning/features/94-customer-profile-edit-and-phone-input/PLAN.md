# Plan - 94 Customer profile edit (full details) and a shared phone input

## Why
1. **Edit profile shows three fields.** In the dashboard, a customer's Edit profile drawer offers only name, alternate mobile and email (plus contact person and GSTIN for business customers). The API already accepts much more (`PUT /api/v1/customers/{id}`: phone, branch, type, date of birth, LPG subsidy id), and the form quietly sends the old values for those. Staff who need to fix a wrong phone number, date of birth or subsidy id cannot.
2. **Phone entry is uneven.** The onboarding wizard turns a typed 10-digit number into `+91...` when the person leaves the field; the Edit profile form only accepts `+919876543210`. There is no shared phone input.

## Decisions (owner, 2026-01-02)
- **Primary phone:** editable **until the customer has signed in to the app**. After that it is shown read-only with a short reason. (A customer's app login, and WhatsApp, are tied to the phone; changing it on the record does not move them, so the customer would be locked out. Moving the login safely needs the customer to prove the new number by OTP: a follow-up, not this feature.)
- **Fields:** staff can change **all details** in Edit profile: name, primary phone, alternate mobile, email, date of birth, contact person, GSTIN, LPG subsidy id, and also **customer type and branch until KYC is verified**. After KYC is verified, type and branch are read-only (KYC documents and open orders depend on them). The consumer number, status and KYC status never change here (status and KYC have their own actions).
- **Phone input:** a fixed **+91** prefix inside the field; the person types the 10 digits. A pasted `+91...`, `0091...`, `91...` or `0...` number is cleaned up. A foreign number can still be pasted with its own `+code`. No country dropdown or flags (the business is India-only today, and Windows browsers cannot show flag emoji, so real flags would need an extra icon package).

## Rules (candidate BR-41, to be written into `docs/business/business-rules.md` with the last task)
1. A customer's **primary phone can be changed only while the customer has no app login**. Once they have signed in, the server refuses a change (whoever asks, staff or the customer), and the forms show the phone read-only.
2. **Customer type and branch can be changed only while KYC is not verified.** After verification the server refuses a change.
3. The consumer number, status and KYC status are not changed by a profile edit (status and KYC have their own actions).
4. Existing checks stay: the phone and the LPG subsidy id are unique; a commercial customer needs a contact person; a GSTIN is allowed only for commercial, industrial and government customers (so changing a business to domestic clears it).
5. A phone is stored as `+<country code><number>` (E.164), as today. The shared input returns exactly that.

## Finding to confirm with the owner
The **customer app's own Edit profile screen lets a signed-in customer edit their primary phone**, and sends it to the same endpoint. That is the lock-out hazard above, live today. With rule 1 enforced on the server, a changed phone would be refused, so the app's phone field is made **read-only** (small mobile change, task 6). A customer wanting another number would ask the agency, who can record it only before first sign-in; after that it needs the follow-up (OTP to the new number).

## Backend
- `UpdateCustomerProfileUseCase`: refuse a phone change when the customer has an app login (`identity_user_id` is set); refuse a type or branch change when `kyc_status` is `verified`. An unchanged value is never a change. New conflict errors with clear messages (no leaking of ids).
- `CustomerResponse`: add `has_app_login: bool` (derived; the identity user id itself is not exposed) so the dashboard can show the phone read-only without guessing.
- The self-edit path keeps type, branch, status and GSTIN from the stored record (unchanged); phone is covered by rule 1.
- OpenAPI regenerated and committed; dashboard client regenerated.

## Dashboard
- New shared **`lpg-phone-input`** in `libs/shared/ui` (a form control): fixed +91 prefix, digits only, paste clean-up, foreign `+code` numbers kept as typed, disabled state, accessible name from `lpg-form-field`. Value is the E.164 string or empty. A shared validator for the same.
- Onboarding wizard: use it for the primary and alternate mobile (replaces the blur handler).
- Edit profile drawer: all the fields above, built like the other drawer forms (`.dialog-form__fields`, `.modal-actions` footer, `lpg-form-field`, `p-select` with filter for type and branch, the wizard's date picker). Ten fields, so it stays a drawer (a step page starts at more than ten). Locked fields are disabled with a one-line reason.
- A convention check in `ui-conventions.spec.ts`: customer forms use the shared phone input, not a raw phone text field.

## Customer app (mobile)
- Edit profile: the primary phone is read-only; the screen sends the stored value. New wording goes through the slang catalogue; the hardcoded-string baseline may only go down.

## Out of scope (recorded)
- Moving a customer's app login to a new number (OTP to the new number) and changing the phone after first sign-in.
- Country code dropdown with flags; a phone input for other modules (vendors, drivers, WhatsApp): the shared component is built so they can adopt it later.
- The admin app (has its own customer screens, not part of this request).

## Risks
- Existing customers may have no date of birth (added later in onboarding), so the edit form leaves it optional rather than blocking a save.
- A customer type change between business and domestic changes which KYC documents are acceptable; this feature only allows it before KYC is verified, so nothing verified becomes inconsistent.
