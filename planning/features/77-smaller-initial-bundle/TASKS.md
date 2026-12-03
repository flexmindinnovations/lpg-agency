# 77 — Tasks

- [x] T1 Measure the initial chunks from the build's stats file.
- [x] T2 Add `@lpg/shared/data-access/app-setup` and use it in start-up code.
- [x] T3 Trim the Aura preset to the components in use; add the convention check.
- [x] T4 Compare the injected PrimeNG theme CSS with the full preset (faked API).
- [x] T5 Tests, lint and build.

## Found, not done

- Two component styles are over their 10 kB budget: the app shell (12.7 kB)
  and dispatch (16.4 kB).
- The global stylesheet is 75 kB (12 kB transferred).
- The `togglebutton` override in the preset styles a component no screen
  uses any more.
