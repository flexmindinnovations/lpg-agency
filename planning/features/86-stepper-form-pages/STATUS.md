# Status - 86 Stepper pages for the vendor and vendor bill forms

**2026-12-24:** plan written and decisions recorded (add and edit both, no drafts, 4 and 3 steps). Nothing built yet.

**2026-12-24 (task 1):** `lpg-step-form` and the shared `unsavedChangesGuard` are built in `libs/shared/ui` (`lib/step-form/`), with a story. The step form keeps Next enabled and asks the host (`beforeNext`) whether the step may be left, so the host marks fields touched as the submit rule says; Save sits on the last step with a busy state; focus moves to the step heading on every change; on a phone only the current step keeps its title. 15 unit tests; `shared-ui` and dashboard tests, lint and build pass. **Not yet seen in a browser** (the stepper is used here without step panels): that check happens with task 2, on the vendor page.
