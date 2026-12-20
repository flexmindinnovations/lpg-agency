# Plan - 83 Guided trip settlement

## Problem
A trip that is back ("completed") cannot be settled until its van has an approved stock count (BR-14, D-16). Today Dispatch only says "Settling needs an approved reconciliation for this vehicle" with a "Go to Inventory" button. Staff do not know what a reconciliation is, what to enter, or who approves it (owner feedback, 2026-12-20).

## Rules that stay as they are (not changed here)
- BR-14: a van's stock is counted and the count approved before a trip is settled. The server refuses `POST /routes/{id}/reconcile` until the van's latest count is approved (`ROUTE_RECONCILIATION_PENDING`).
- The person who counts cannot approve the same count (server-enforced); approving needs `reconciliation:approve` (Warehouse Manager, Agency Admin); counting needs `inventory:load`.
- One count is one cylinder type and one status (filled, empty ...) with the quantity found.

## Change (dashboard only, no backend change)
A guided **Settle this trip** side drawer on Dispatch, opened from the completed trip's banner and its "Settle trip" button:
1. **Count the van.** A table of what the books say is on the van (type, status, "On record"), each with a box for what is really there, pre-filled with the recorded number so a van that matches is one click. Submits one count per row.
2. **Get the count approved.** The counts waiting, with the difference for each. Someone with approval rights who did not count them sees Approve; the counter is told plainly that someone else must approve, and who can. A wrong count is rejected in Inventory (link).
3. **Settle the trip.** Enabled when the van's latest count is approved; calls the existing settle.
The step the user is on is highlighted, finished steps show Done, and the drawer reopens at the right step. With Inventory switched off the banner keeps its current message.

## Out of scope
- Rejecting a count inside the drawer (link to Inventory instead).
- The server only checks that the van's latest count is approved, not that it is from today (BR-14 says daily); see TASKS.md.
