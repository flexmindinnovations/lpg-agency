# Tasks - 94 Customer profile edit and phone input

One task at a time; tick only after it is implemented and verified.

- [x] 1. Backend rules: refuse a phone change once the customer has an app login; refuse a type or branch change once KYC is verified; `has_app_login` on `CustomerResponse`. Unit tests (each rule, the unchanged case, the self-edit path) and an integration test through `PUT /api/v1/customers/{id}`.
- [ ] 2. Dashboard client regenerated from the new OpenAPI (`has_app_login`); dashboard gate. (The OpenAPI file itself and the backend gate were done in task 1 so the pushed commit stays green.)
- [ ] 3. Shared `lpg-phone-input` and validator in `libs/shared/ui` with unit tests (typing, paste variants, foreign numbers, disabled, value round trip, accessibility) and a story.
- [ ] 4. Onboarding wizard uses `lpg-phone-input` for primary and alternate mobile; wizard tests updated.
- [ ] 5. Edit profile drawer with all details, locks and reasons; component tests; `ui-conventions.spec.ts` check for the shared phone input.
- [ ] 6. Customer app: primary phone read-only on Edit profile (slang strings; test; hardcoded-string baseline only down).
- [ ] 7. Browser check of the drawer and the wizard against a faked API (dark theme, narrow width, locked and unlocked customers); full gate (`nx run-many -t test lint`, `nx build dashboard`, backend `pytest`, customer app `flutter analyze` and `test`, catalogue check and lint).
- [ ] 8. Docs: BR-41, `planning/current_phase.md`, `knowledge/12-current-status.md`, STATUS.

## Notes
- Not in this feature: moving the app login to a new number (OTP to the new number). See PLAN.
