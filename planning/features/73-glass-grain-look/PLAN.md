# Feature 73: Glass and grain look (Subtle)

Owner request, 2026-12-03: give the dashboard a modern glass look with a grainy
background without losing a professional feel. A preview with two strengths
(Subtle, Rich) was shown; the owner chose **Subtle, made quieter still in dark
mode**.

## What changes

1. **Background** (`apps/dashboard/public/textures/app-bg-{light,dark}.webp`):
   a neutral page colour with three or four faint brand glows at the edges and a
   fine monochrome grain, baked into one image per theme as before (ADR-078).
   Replaces the loud blue/coral/violet mesh, which tinted the sidebar pink and
   changed card colours down the page.
   - Light: glows about 11%, grain about 3 levels (of 255).
   - Dark: glows about 4% and grain about 2 levels (quieter than Subtle, per the owner).
2. **Cards and tables nearly solid**: card fill 92% light, 95% dark. No blur.
3. **Header, sidebar and page panels**: the shared pane goes to 72% light and
   84% dark. No live blur: in this shell nothing scrolls under the header or
   sidebar (the page scrolls in `.shell__main` beside and below them), so a blur
   there would only cost paint time and show nothing.
4. **Glass on drawers and the phone sidebar**: these slide in over page content.
   They get a live `backdrop-filter` blur (18px; saturation 140% light, 115% dark)
   over a tint (86% light, 90% dark). Dialogs, menus, dropdowns and toasts stay
   opaque (ADR-078: text showed sharp through a dropdown while it faded in, and a
   dialog's pinned footer would need its own blur to hide what scrolls under it).
   Without blur support, with reduced transparency, in high contrast and in print
   they stay opaque as today. The scrim behind drawers and dialogs becomes a token,
   lighter in light mode (32%) so a glass drawer over it stays white.
5. **One brand blue**: the light theme's action colour moves from navy
   `#162b66` to `#2864cc`, the filled-button blue the dark theme already uses,
   so buttons, links, the active menu item and focus rings are one blue in both
   themes. White text on it is 5.5:1; as text it is 5.0:1 or better on every light surface.

## Files

- `frontend/apps/dashboard/public/textures/app-bg-light.webp`, `app-bg-dark.webp` (new images)
- `scripts/make-app-backgrounds.py` (new: rebuilds the two images, so they can be tuned)
- `frontend/libs/shared/design-tokens/src/lib/tokens.css` (pane, card, brand blue)
- `frontend/apps/dashboard/src/styles.css` (drawer glass)
- `frontend/libs/shared/design-tokens/src/lib/primeng-preset.ts`, `command-palette.component.ts` (scrim token)
- `frontend/apps/dashboard/src/app/ui-conventions.spec.ts` (checks: blur only
  through the glass token; background images stay small)
- `docs/architecture/15-architecture-decision-records.md` (ADR-081, amends ADR-078)

No API, database or backend changes.

## Checks

- Unit tests, lint and build for the dashboard.
- Browser check against a faked API, light and dark: home, a list page, a drawer;
  computed styles and text contrast on cards and in a drawer.
