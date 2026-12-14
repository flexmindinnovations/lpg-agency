# Tasks - 82 Route-based dispatch

The owner approved the plan and ADR-083 for phase 1 on 2026-12-14. Tasks are done one at a time; a box is ticked only when it is built and verified.

## Before any code

- [x] Owner approves the plan and the open decisions (2026-12-14)
- [x] Map provider chosen: LocationIQ free plan first (Google optional, self-hosted Photon and OSRM later)
- [ ] Owner supplies the platform LocationIQ key as backend configuration (never in the repo or the web bundle)
- [ ] Confirm with a live call that search-as-you-type is included in the free plan; tell the owner if it is not

## Phase 1: routes that customers map to

- [x] Module: add `route_management` to the module catalog (requires orders, drivers, vehicles, dispatch)
- [x] Domain: `Route` gains number, start, end, via points, path, corridor, cutoff, `repeat_of`
- [x] Domain: pure `RouteMatcher` service (fixed route, on the path, pincode, none) with unit tests
- [x] Migration: route columns, via points, covered pincodes, indexes; RLS and tenant-isolation tests (JSONB on the route row, no extra tables)
- [x] Ports: `PlaceSearchPort`, `RoutePathPort`; LocationIQ adapter; recorded-response tests
- [ ] Place search: minimum three characters, delay in the search box, results cached at most 48 hours, "Search by LocationIQ.com" credit, manual start and end when the limit is hit
- [ ] Address: pincode required on new delivery addresses (dashboard, customer app, admin app)
- [ ] Address: geocode on save; "needs a location" list and fix-up flow for old addresses
- [ ] Use cases: create route, copy route, match order to route, sweep unrouted when a route is created or changed, move order to route
- [ ] Event handler: `BookingConfirmed` maps the order (replaces the per-order auto-assign job for agencies with the module)
- [ ] Cutoff: tenant-configuration default, per-route override, after-cutoff roll to the next day with a customer message
- [ ] Load & depart: stock reserved against the route's planned load; one action moves all orders out
- [ ] API and OpenAPI: create and copy route, place search, unrouted list, move to route; regenerate the committed spec
- [ ] Dashboard: Trips board, Unrouted queue, create-route drawer with the search box; order page loses Assign, Send out, Dispatch
- [ ] Customer app: route and day before departure; driver, van and live position after
- [ ] Notifications: "driver assigned" moves to departure
- [ ] E2E: confirm an order, see it mapped, load and depart, deliver
- [ ] Docs: ADR-083 status, `knowledge/12-current-status.md`, `planning/current_phase.md`

## Phase 2: availability and interruptions

- [ ] Dated unavailability for drivers and vehicles; computed availability per date
- [ ] DO-23 becomes one open trip per crew per shift (owner: leave until phase 2 starts)
- [ ] Crew suggestion on route creation (tap to confirm); automatic substitution later
- [ ] `interrupted` route state; "Can't continue" in the driver app (offline) and the dashboard
- [ ] Silent-driver flag (no location for a set time)
- [ ] Relief trip takes remaining stops; van-to-van stock transfer
- [ ] Reschedule remaining orders to the next day with priority; stock back to the godown and reconciled
- [ ] Incident record (who, when, where, notes, photos, stock and cash count)
- [ ] Driver `on_leave` and van `maintenance` set automatically after an incident
- [ ] Customer status messages for delayed, new driver, rescheduled
- [ ] Owner decision, after a compliance advisor: liability and reporting duties after an incident (only the neutral record is built until then)

## Phase 3 (not asked for yet)

- [ ] Standing orders for regular commercial customers
- [ ] Printable trip sheet
- [ ] ETA windows for customers
