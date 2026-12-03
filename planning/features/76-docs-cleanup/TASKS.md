# 76 — Tasks

- [x] T1 Find every reference to each candidate file (`git grep`).
- [x] T2 Keep the files that code or ADRs cite (see PLAN).
- [x] T3 Update the links and mentions in README, AGENTS, CONTRIBUTING, docs, knowledge, planning and the consistency checker.
- [x] T4 Delete the dead files.
- [x] T5 Check: `scripts/check_architecture_consistency.py` passes; every relative Markdown link in the repository resolves.

## Not in scope (found during the survey)

- `planning/` root files (`MODULE_STATUS.md`, `order-workflows-and-notifications.md`, `notifications-sms-email-whatsapp-plan.md`, `order-to-delivery-e2e-checklist.md`) may belong in feature folders. The owner has not decided.
- `design-tokens/tokens.json` and `generate-tokens.mjs` are out of date with `tokens.css`, but CI and the mobile build still read them.
