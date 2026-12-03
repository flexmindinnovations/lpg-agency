# 78 — Solid surfaces

## Why

After the glass look (feature 73, ADR-081) went live, the owner could not see
any glass. A trial with see-through cards and frosted drawers and dialogs
followed. Then the owner asked to remove all transparency and keep solid
surfaces "like modern enterprise applications" (2026-12-03).

## Change (ADR-082, supersedes ADR-078 and ADR-081)

| Surface | Before | After |
|---|---|---|
| Page | baked image with glows and grain | plain `--app-canvas`: light `#f3f4f6`, dark `#0b1118` |
| Header, sidebar, tables, page panels | 72% / 84% pane | solid `--surface-pane`: light `#ffffff`, dark `#101720` |
| Cards | 92% / 95% | solid, same colours, no shadow |
| Drawers, phone sidebar | tint with an 18px blur | solid pane |
| Dialogs, menus, dropdowns, toasts, command palette | pane over the page colour | solid pane |
| Breadcrumb pill, tab text | translucent backing, text halo | solid backing, no halo |

Removed: `--app-bg-image`, `--surface-glass`, `--glass-blur`, the
reduced-transparency override, the two background images and
`scripts/make-app-backgrounds.py`. A new row in the AGENTS.md conventions
table, checked by `ui-conventions.spec.ts`: no `backdrop-filter`, and no
see-through page, pane or card colour.

No API, database or business-rule change.
