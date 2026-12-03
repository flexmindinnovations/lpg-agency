# 77 — Status

**2026-12-03:** done on branch `perf/smaller-initial-bundle`.

| | Before | After |
|---|---|---|
| Initial bundle | 781 kB (165.5 kB transferred) | 605 kB (150.9 kB transferred) |
| `main.js` | 361 kB | 184 kB |

- `nx run-many -t test lint`: 34 projects pass. `nx build dashboard` succeeds
  under the new 650 kB warning budget. The two component-style warnings were
  there before.
- Browser check against a faked API, with the production build served
  locally: on seven screens in light and dark, 98 of 100 injected PrimeNG
  theme blocks are identical to the full preset's. The other two differ only
  in the mask colour, which the glass-look branch (feature 73) changes.
  There were no console errors and no write calls.
- Not seen in that check: checkbox, toggleswitch, stepper, fieldset and
  password. Their tokens come from the same Aura files, unchanged.
