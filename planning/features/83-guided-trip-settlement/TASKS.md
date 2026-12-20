# Tasks - 83 Guided trip settlement

- [x] 1. `lpg-settle-trip-drawer` (feature-dispatch): the three steps, state read from the van's balance and counts.
- [x] 2. Dispatch: completed-trip banner and "Settle trip" button open the drawer; plain-words text.
- [x] 3. Unit tests (drawer steps, who may approve, the same person cannot approve) and a faked-API browser check.
- [x] 4. Docs: STATUS, planning/current_phase.md note.

## Found, not done
- Settling checks only that the van's *latest* count is approved, not its date, so an old approval lets any later trip settle. BR-14 asks for a daily count. Needs an owner decision (backend rule).
- Reject a count inside the drawer (needs a reason box).
- The Driver and Admin mobile apps have no settle or count screen; trips are settled on the dashboard.
