# 80 — Sidebar: no shadow (navy sidebar tried and dropped)

## Why

With solid surfaces (feature 78) the owner first found the look too plain and
tried a brand-coloured sidebar (2026-12-03). After seeing it, the owner chose
to keep the colours already deployed: only the grain background becomes solid
(feature 78) and the sidebar and cards lose their shadows.

## Change (ADR-082 amendment)

- The round collapse button on the sidebar edge has no shadow; its border
  marks it. The sidebar panel and cards already have none (feature 78).
- Toasts keep PrimeNG's own blur (owner request).

Tried and dropped, nothing of it kept: `--sidebar-*` tokens for a navy
sidebar (selected item tried in brand blue, white and flame orange) and
navy primary buttons. The deployed colours stay: a white sidebar, and the
brand-blue selected item and buttons.

No API, database or business-rule change.

## Files

- `libs/shared/ui/src/lib/app-shell/app-shell.component.ts`
- ADR-082 amendment, AGENTS.md surfaces row, knowledge 1.30, `current_phase.md`
