# 78 — Status

**2026-12-03:** built and checked on branch `feat/solid-surfaces`; not committed.

- `nx run-many -t test lint`: 34 projects pass. `nx build dashboard`
  succeeds; the initial bundle is 604 kB. The two background images (about
  195 kB) are gone.
- Browser check with every `/api` call faked, light and dark, on Home,
  Customers and a customer drawer. The page is `#f3f4f6` / `#0b1118`;
  header, sidebar, cards, table and drawer are solid `#ffffff` / `#101720`;
  nothing has a blur. The fake API received no write calls.
- The new convention test fails when the pane is made see-through (tried
  with `rgba(255, 255, 255, 0.7)`).
