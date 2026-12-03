# 79 — One control height, Material dropdown search

## Why

The owner pointed at the Inventory page (2026-12-03): a 43px godown select
next to a 32px "Add" button in the breadcrumb row. Measured on four screens
with a faked API: inputs, selects, date fields and in-page buttons were 43px;
page-action, drawer and dialog buttons 32px (`--component-action-height`,
ADR-064); small filter-bar buttons (Dispatch's Kanban / Table) 29px. The
owner also asked for the dropdown search box to run edge to edge with an
underline only, like a Material input.

## Change (ADR-064 amendment)

- Buttons in a `.data-toolbar`, small ones too, are control height.
- Page actions in the breadcrumb row and drawer and dialog buttons stay
  compact (`--component-action-height`, 2rem, 12px labels; ADR-064). Making
  them control height was tried and reverted the same day: the owner wants
  the breadcrumb actions compact.
- Dropdown search (`.p-select-overlay .p-select-filter`): no header
  padding, full width, underline only, text and icon lined up with the
  options; focused, the underline turns the action colour and doubles in
  thickness (its focus indicator).
- New AGENTS.md convention row; its check in `ui-conventions.spec.ts`.

No API, database or business-rule change.
