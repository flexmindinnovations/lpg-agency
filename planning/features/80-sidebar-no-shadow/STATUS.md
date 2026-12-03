# 80 — Status

**2026-12-03:** built and checked on branch `feat/solid-surfaces`; not committed.

- The navy sidebar and navy buttons were tried and reverted at the owner's
  request.
- Browser check with every `/api` call faked, Home and Customers, light and
  dark:
  - The page is solid `#f3f4f6` / `#0b1118`.
  - The sidebar is solid `#ffffff` / `#101720`, with the brand-blue selected
    item.
  - Nothing on the sidebar or cards has a shadow; only toasts do, as overlays.
  - Toasts keep PrimeNG's 10px blur.
  - The fake API received no write calls.
- `nx run-many -t test lint`: 34 projects pass. `nx build dashboard` succeeds;
  the initial bundle is 605 kB.
