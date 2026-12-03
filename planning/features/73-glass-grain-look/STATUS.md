# Feature 73: Status

**2026-12-03:** started on branch `feat/glass-grain-look`. The owner picked the
Subtle strength from the preview and asked for dark mode to be quieter still.

**2026-12-03, built and checked (not committed):**
- `nx run-many -t test lint` passes for all 34 projects; `nx build dashboard`
  succeeds. The build's three size-budget warnings (initial bundle, app shell
  styles, dispatch styles) are in files this change does not touch, apart from
  about 1 KB added to the global styles.
- Browser check with every `/api` call faked, light and dark, on Home,
  Customers (with the customer drawer open) and Drivers: computed values match
  the plan (pane 72%/84%, cards 92%/95%, drawer 86%/90% with an 18px blur,
  scrim 32%/60%, primary `#2864cc`), and the fake API received no write calls.
  The "Something went wrong" toast on Home also appears on `main` with the same
  fakes; it comes from the fake data.
- Contrast: white on `#2864cc` 5.5:1; `#2864cc` as text 5.0:1 or better on
  light surfaces; secondary text in a drawer 9.0:1 light, 8.4:1 dark.
- Not measured: scroll timing, and whether a drawer flickers as it slides in
  on a slow machine (T8).
