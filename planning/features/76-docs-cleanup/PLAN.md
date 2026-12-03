# 76 — Remove dead documentation

## Why

The owner asked to remove unneeded and unrelated Markdown files from the
repository (2026-12-03) and chose "remove dead docs".

## What goes

| Path | Why it is dead |
|---|---|
| `docs/architecture/superseded/` (7 files) | The .NET-era architecture, never built. ADR-012 … ADR-026 record what replaced it, and git history keeps the files (commit `9a46a307`). |
| `docs/adr/` (2 files) | A pointer to `docs/architecture/15-architecture-decision-records.md`, nothing more. |
| `docs/audits/` (2 files) | One-off audit reports from 2026-10-29 and 2026-11-01. Nothing links to them; their findings are in the feature plans. |
| `docs/reviews/concurrency-capacity-review-2026-11-01.md` | A one-off review that nothing links to. |
| `docs/ui/25-lovable-prompts.md` | Prompts for the Lovable tool, which the project does not use. |
| `.rules/feature-development.md` | An older copy of the workflow that `AGENTS.md` now sets out. |

## What stays, and why

- `docs/research/feature-gap-analysis.md`: the cited source of the compliance
  rules in backend code (`scale.py`, `cylinder_unit.py`, `compliance_jobs.py`,
  two migrations), three ADRs and the AI feature plans.
- `docs/research/dashboard-revamp.md`: the research behind ADR-075.
- `docs/reviews/2026-11-05-device-control-security-review.md`: the security
  record that an ADR cites.
- Every spec, ADR, business-rule, data, UI and planning document.

## Links

Every link and mention of a removed file is updated, so it points at git
history or the document that replaced it. ADR-012 keeps its original text and
gets a dated amendment, as the ADR policy requires.
`scripts/check_architecture_consistency.py` no longer exempts the removed
folder.
