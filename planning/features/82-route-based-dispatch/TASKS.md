# Tasks - 82 Route-based dispatch

The owner approved the plan and ADR-083 for phase 1 on 2026-12-14. Tasks are done one at a time; a box is ticked only when it is built and verified.

## Before any code

- [x] Owner approves the plan and the open decisions (2026-12-14)
- [x] Map provider chosen: LocationIQ free plan first (Google optional, self-hosted Photon and OSRM later)
- [x] Owner supplies the platform LocationIQ key as backend configuration (never in the repo or the web bundle) (2026-12-15: in the main checkout's `backend/.env`)
- [x] Confirm with a live call that search-as-you-type is included in the free plan; tell the owner if it is not (2026-12-15: live Autocomplete and Directions calls answered 200 with the shared key)

## Phase 1: routes that customers map to

- [x] Module: add `route_management` to the module catalog (requires orders, drivers, vehicles, dispatch)
- [x] Domain: `Route` gains number, start, end, via points, path, corridor, cutoff, `repeat_of`
- [x] Domain: pure `RouteMatcher` service (fixed route, on the path, pincode, none) with unit tests
- [x] Migration: route columns, via points, covered pincodes, indexes; RLS and tenant-isolation tests (JSONB on the route row, no extra tables)
- [x] Ports: `PlaceSearchPort`, `RoutePathPort`; LocationIQ adapter; recorded-response tests
- [x] Place search (backend and the search box): minimum three characters, delay in the search box, results cached at most 48 hours, "Search by LocationIQ.com" credit, manual start and end when the limit is hit
- [x] Address: pincode required on new delivery addresses (dashboard, customer app, admin app) - already enforced (DO-07)
- [x] Address: geocode on save, the "needs a location" list and the "Addresses to fix" drawer on the Dispatch board
- [x] Use cases: create route, copy route, match order to route, sweep unrouted when a route is created (a job, one transaction per order), move order to route
- [x] Event handler: `BookingConfirmed` maps the order (replaces the per-order auto-assign job for agencies with the module)
- [x] Cutoff: tenant-configuration default (`route_cutoff_time`), per-route override, after-cutoff roll to the next day with a customer message (the setting screen is in the Dashboard task)
- [x] Load & depart: already built (`LoadAndDispatchRouteUseCase`); the dashboard button is in the Dashboard task
- [x] API and OpenAPI: create and copy route, place search, addresses needing a location; regenerate the committed spec (the unrouted list and move to route reuse `GET /orders?status=confirmed` and `POST /routes/{id}/assign-order`)
- [x] Dashboard: the Dispatch board is the Trips board (route cards show number, road and cutoff; the WAITING column is Unrouted), create-route drawer with the search box, route cutoff time in Tenant Configuration, the order page swaps Send out for Open Dispatch
- [x] Dashboard: a "Copy to another day" button for a route
- [x] Customer app: route and day before departure; driver, van and live position after (the tracking read model names the crew only once the van has left, for orders on a planned route)
- [x] Dashboard: add orders to a planned route by hand, without loading the van (a drawer from the trip's details and from an Unrouted card; uses the existing assign-order call)
- [ ] Move an order from one route to another (needs a rule for releasing its stock on the first van; the assign call refuses an order already on a route)
- [ ] Notifications: "driver assigned" moves to departure
- [ ] E2E: confirm an order, see it mapped, load and depart, deliver
- [ ] Docs: ADR-083 status, `knowledge/12-current-status.md`, `planning/current_phase.md`

## Phase 1b: master routes (owner, 2026-12-15; ADR-084)

- [x] Owner decisions: customers are standing members plus daily orders; the master holds the road and rules, the crew is chosen each day
- [x] Domain: `MasterRoute` aggregate; trips carry `master_route_id`; the matcher's fixed rule uses it (31 + 33 unit tests)
- [x] Migration `d3a6f8b1c492`: `delivery.master_route`, `delivery.master_route_member` (one master route per address), `route.master_route_id`; RLS. Integration tests written (`test_master_route_persistence.py`); see STATUS for whether they have run
- [x] Use cases: create, update, activate or deactivate, list and read a master route; add and remove standing customers; start a master route for a date (reuses create route)
- [x] Order mapping: an order whose address belongs to a master route goes to that master route's trip for the day first
- [x] API and OpenAPI: master routes, members, start for a date (`/route-management/master-routes`); generated client updated
- [x] Dashboard: a Routes module at `/routes`, apart from Dispatch, with its own guards (list, create, edit, switch off, standing customers); "Start a route" lives in Dispatch only (pick a master route, date, driver and van); the one-off route stays
- [x] Simpler flow (2026-12-15): a master route has no usual driver or van in the dashboard; the driver and van are picked each time a route is started
- [x] Simplest master route (2026-12-15): the form is a name and a road; no distance, pincodes or cutoff; a trip of a master route no longer gathers orders by road or pincode (matcher), only linked customers and orders added by hand; the Start drawer has no per-day cutoff
- [ ] Backend cleanup: drop the now-unused master route fields (`default_driver_id`, `default_vehicle_id`, `corridor_km`, `covered_pincodes`, `cutoff_time`; domain, API, migration) and the unused "trips today" count (`trips_on_day`, `trip_counts_on`, the `day` query)
- [x] Switch the New route drawer to the shared `place-search.ts` helper (both drawers now share the place type, the search and the typed-place check)
- [x] Master route form: add customers with the route (`address_ids` on create and update), flag customers more than 3 km from the road (fixed), keep them with a warning; "not checked" when an address has no pin or an end is not on the map
- [x] Start and End as a landmark (place + city, standard label, optional pasted position) when place search is down; "Find on map" in the details; migration `e5b9c3d7f104`
- [ ] Run `test_master_route_persistence.py` and migration `e5b9c3d7f104` against a database (CI does the tests; nobody has applied the migration)
- [x] Delete a master route no trip was ever started from (ADR-084 amendment 2026-12-17)
- [x] One "Start a trip" button on Dispatch (was Start a route, New route and New trip); a one-off road is a choice inside it
- [x] Start a trip lists the chosen route's customers that have an order for the day, with those orders (the ones that join the trip when it starts)
- [x] Start a trip: each customer folds away; an order number opens the shared order quick-view dialog (also used by the invoice drawer)
- [x] Start a trip: search and add waiting orders from customers who are not on the route ("Other orders for this trip")
- [ ] One-off road drawer still asks for "Who can join" (distance, pincodes); decide whether trips on a one-off road should drop that, as master routes did in #247
- [ ] Show "Master route" on trip details, and filter Dispatch by master route
- [ ] Customer page: show and change which master route a customer's address rides
- [x] Start a trip: the customers and the other orders are tables (order number opens the order; remove is an icon action)
- [x] DO-23 per day: a saved trip only blocks its crew on its own day; Start trip refuses a crew out on another trip
- [x] Dispatch: "Create a trip" (Save trip, Save and add another) and a "Start trip" button on a saved trip's card and in its details
- [x] The one-off road drawer and Copy to another day grey out a driver or van only for their own day (shared `day-crew.ts`); Copy warns and waits when the kept driver or van is busy that day
- [ ] `test_route_endpoints_smoke.py`: add a plan for the same crew on another day (expects 201); not run here, the shared test database was at another branch's revision
- [ ] Docs: STATUS, `planning/current_phase.md`, `knowledge/12-current-status.md`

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

- [ ] Page-level test for the trip sheet's per-day crew lists (the shared helper is tested through the three drawers)
- [ ] Deploy the backend change (per-day DO-23 and India-day filter) before using Create a trip on the hosted server; until then it still refuses a second trip for the same crew on another day
