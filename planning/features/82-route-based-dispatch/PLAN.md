# 82 — Route-based dispatch

**Status: the owner approved the plan and ADR-083 for phase 1 on 2026-12-14; phase 1 is under way. Phases 2 and 3 are planned.**

## Problem

Order handling was built for households: a customer books, then the office
assigns a driver and a van to that one order. For a commercial agency that is
slow and repeats itself.

What the code does today (read 2026-12-13, `main` at `e69ff55`):

- A `Route` is a driver, a van, a branch and a date. It has no start point, end
  point or area, so nothing can match a customer to it.
- Every order is put on a trip by hand. There are four ways to do it: Assign
  and Send out on the order page, "assign to route" on the Dispatch board, and
  a separate Dispatch step. The order then walks `assigned` and
  `ready_for_dispatch` before `out_for_delivery`, and the office pushes each
  step.
- `auto_assign_driver` (a job that runs when a booking is confirmed, behind a
  kill-switch) picks an idle driver for one order. That cannot work when one
  driver serves a whole route.
- Stock is reserved against the van's current stock when the order is assigned,
  and short stock is backordered (D-08). In a morning-route flow the van is
  loaded after the orders arrive, so the order of steps is backwards.
- A trip that is `in_progress` can only move to `completed`. A stop cannot move
  to another open trip (an order may be on one open trip only). There is no
  van-to-van stock transfer.
- Availability is a status switch (`active`, `on_leave`, `inactive`; vehicle
  `active`, `maintenance`, `inactive`) and one open trip per driver and per van
  (DO-23). "Off next Tuesday" cannot be recorded.
- An address already holds line 1 and 2, landmark, area, city, district, state,
  pincode, latitude and longitude, but the pincode is optional. LocationIQ is
  used in the mobile app only; the backend and dashboard have no place search.

## What the owner wants

Answers from the owner, 2026-12-13:

1. The admin creates routes each morning, from point A to point B, and gives
   each a driver and a vehicle. A customer's order that falls between A and B
   is mapped to that route automatically.
2. A customer's full address, with pincode, must be recorded so the order can be
   mapped to a route.
3. Routes are not repeated in general: each has its own id. Some repeat. While
   creating a route the admin searches (Google Maps search was asked for) and
   picks from suggested matches.
4. The cutoff time is set, not fixed in code.
5. A driver or a vehicle can fail during an order or a delivery. Both the admin
   and the driver can report it. Recovery is either a relief driver or van, or
   rescheduling the orders for the next day with the stock back in the godown.
   A standby crew is optional. Customers must always know the order's status.
6. Who bears a loss after an incident: not decided ("follow standard industry
   rules"). This is not guessed here; see Open decisions.

## Design

### A route is the unit (no separate template) — amended 2026-12-15, see "Master routes" below

The existing `Route` aggregate is extended; there is no second route concept.

- A human route number, unique per agency (for example `RT-20261214-01`), beside
  the existing id.
- Start point and end point (name, address, coordinates), optional via points,
  and the driving path between them, kept as a simplified line.
- `corridor_km`: how far either side of the path counts as "on the route".
- `cutoff_at`: when this route stops taking new orders. Defaults from the
  agency's tenant configuration, and the admin can change it per route.
- `repeat_of`: the earlier route it was copied from, if any.

### Creating a route (admin, a few clicks)

One search box. As the admin types it shows two kinds of suggestion:

- **Your earlier routes** that match the text ("Hubli"). Choosing one copies it
  into a new route with a new number: start, end, path, corridor, and the last
  driver and van. Repeating a route is therefore one click.
- **Places** from the map provider, to pick a start and an end for a new route.

The admin then confirms the driver, the van and the cutoff. The system draws the
path. Nothing else is required.

### Recording the customer's address

- A delivery address needs a six-digit pincode (the existing
  `normalize_pincode` check), plus area and city, in every form that creates or
  edits one: the dashboard, the customer app and the admin app.
- The address is geocoded when it is saved, through the same provider port as
  the place search. If the lookup fails the address still saves, with no
  coordinates, and shows in a "needs a location" list for the office.
- Addresses saved before this change that lack a pincode or coordinates appear
  in the same list, so they can be fixed in bulk. Nothing is blocked
  retroactively.

### Mapping an order to a route (automatic)

When an order is confirmed, and again whenever a route is created or changed, an
order that is not yet on a route is matched like this, first rule that applies:

1. **Fixed route.** The customer's address is linked to one route by the admin
   (useful for regular commercial customers): the order goes there.
2. **On the path.** The address point is within `corridor_km` of an open route's
   path for the order's date, and lies between its start and end. If several
   routes match, the nearest to the path wins, then the one with the most room
   left in the van.
3. **Same pincode.** The route lists the pincode (the admin can add pincodes to
   a route by hand; they are also used when an address has no coordinates).
4. **No match.** The order goes to the **Unrouted** queue. This is the only
   queue the admin works from.

The match is done by a pure domain service using the haversine distance already
used in `route_optimization.py`. No spatial database extension is added.

Because the admin creates a day's routes in the morning, an order for tomorrow
usually has no route yet. It waits unrouted, and is picked up automatically when
that day's route is created.

### After the cutoff

An order that arrives after a route's cutoff does not join it. It moves to the
next day, the customer is told, and it is mapped when that day's routes exist.
The admin can still move any order to any open route by hand ("Move to trip").
Confirmed by the owner (2026-12-14).

### Load and depart

- One action, **Load & depart**, per route. It builds the load sheet from the
  orders mapped to the route (the use case `LoadAndDispatchRouteUseCase` already
  does this), loads the van and starts the trip. Every order on it moves to
  `out_for_delivery` together.
- Stock is reserved against the route's planned load, not the van's stock when
  the order arrived. This removes the empty-van backorder trap for morning
  routes.
- The 10 order statuses (D-07) are kept. `assigned` and `ready_for_dispatch`
  now change on their own; nobody clicks them.

### Retired

Assign, Send out and the separate Dispatch step on the order page (kept only as
"Move to trip"); the idle-driver suggester; the per-order `auto_assign_driver`
job (its trigger, `BookingConfirmed`, is reused for mapping). Agencies without
the new module keep today's flow unchanged.

### Availability (phase 2)

- Dated unavailability for drivers (leave) and vehicles (workshop): a date range
  and a reason, not a status switch.
- A crew is available on a date if the driver is active and not away, the van is
  active with valid documents and enough capacity, and neither is on another
  route in the same shift.
- When a route is created the admin is shown who is free. A suggested crew is
  ranked by who drove that route last and who has the lightest day; the admin
  confirms with a tap. Auto-substitution is a later per-agency setting.
- DO-23 (one open trip per crew) becomes one open trip per crew per shift, to
  match D-22 (several shifts a day). The owner has asked to leave this until
  phase 2 starts; phase 1 does not touch it.
  **Update 2026-12-17 (owner):** DO-23 is now one open trip per crew **per day**,
  so trips can be saved ahead (ADR-084 amendment). The per-shift version stays
  in phase 2.

### Interruptions: accident, illness, breakdown, puncture (phase 2)

- "Can't continue" in the driver app (works offline) and in the dashboard for the
  admin, with a reason and whether the driver is safe. The route moves to a new
  `interrupted` state, the admin is alerted, and delivered stops stay delivered.
  A route whose driver stops sending a location for a set time is flagged.
- The admin chooses one of: carry on after a delay; send a relief driver and/or
  van that takes the remaining stops, with stock moved van to van or via the
  godown; or reschedule the remaining orders for the next day, with the stock
  returned to the godown and reconciled. Rescheduled orders go first.
- Side effects: the driver goes `on_leave` or the van `maintenance` for the next
  days; an incident record keeps who, when, where, notes, photos, and a stock
  and cash count at that moment; cash goes through the existing cash handover.
- Customers get a status message at every change (delayed, new driver,
  rescheduled). Wording is neutral; accident and illness details stay internal.
- Who bears a loss and any reporting duty after a cylinder accident are not
  decided here. Only the neutral, auditable record is built until they are
  confirmed.

### Place search and the path (provider port)

A `PlaceSearchPort` and a `RoutePathPort` in the application layer, with adapters
in infrastructure, chosen by configuration, as `FileStorage` and
`ModelGatewayPort` already are. The dashboard calls the backend; no provider key
is put in the web bundle.

- **First adapter: LocationIQ, free plan,** with one platform key in the backend
  configuration for now. The same service already geocodes in the mobile app.
- **Optional adapter: Google Maps Platform,** not built in phase 1.
- **Later move:** self-hosted Photon (search) and OSRM (paths); the ports make it
  a configuration change.
- **Credit:** the search box shows "Search by LocationIQ.com", as the free plan
  requires.
- **Search box:** waits briefly after the last keystroke and asks for at least
  three characters before it calls the backend, to save the daily quota.
- **Caching:** search results are cached for at most 48 hours (the free plan's
  limit). Coordinates saved on an address or a route are kept, as the owner
  allows.
- **Daily limit:** when the provider refuses (daily, per-minute or per-second
  limit), the search box says so and lets the admin type the start and end by
  hand. Nothing else in the feature depends on the search.
- **Free-plan quota:** 5,000 requests a day, 2 a second, shared by every agency
  on the one platform key. LocationIQ documents an Autocomplete API and its docs
  do not exclude it from the free plan, but they give no autocomplete-specific
  quota. Not confirmed until a live call with the platform key. If it turns out
  not to be included, the owner is told and the search falls back to typing and
  pressing search.
- **The key is shared with the mobile apps (owner, 2026-12-14).** The backend
  reuses the key the driver and customer apps already use, `LOCATIONIQ_API_KEY`,
  read from backend configuration only; it is never committed and never pasted
  in chat. The apps and the backend therefore draw on the same 5,000 requests a
  day. How LocationIQ counts a map-tile load against that quota is not
  confirmed, so a busy day of driver maps may leave less room for route
  searches. Watch the daily count once the search is live; if it runs short, a
  separate key for the backend is the first fix.

## Master routes (owner, 2026-12-15; ADR-084)

The owner reversed one decision above: an agency's routes are mostly the same
every day, so the admin creates them **once** and starts them each day.

- **Master route** (new): name, branch, start, end, via points, path, corridor,
  covered pincodes, default cutoff time of day, optional default driver and van
  (suggestions). Created, edited and deactivated on a **Routes** page under
  Logistics. Deleted only if no trip was ever started from it (2026-12-17);
  otherwise only switched off.
- **Trip** (the existing `Route`): one day's run of a master route. **Start for
  a date** copies the master's road and rules and takes the day's driver, van and
  cutoff (the master's defaults, each changeable that day). A one-off trip with no
  master route is still possible.
- **Standing customers:** the admin links a customer's delivery address to one
  master route. That is the "fixed route" matching rule, stored. The order goes
  to the day's trip of that master route first; with none open, the road and
  pincode rules apply. The admin can still add or remove orders on a day's trip.
- **Each day:** start the master routes needed, confirm each crew, and the
  standing customers' orders (and any others the rules map) fill the trips.
- **Existing trips** stay; they have no master route.
- Editing a master route changes future trips only.

**Simpler (owner, 2026-12-15, ADR-084 amendment):** a master route is a name and
a road plus its standing customers. No usual driver and van, no distance from
the road, no pincodes, no cutoff on the form; the driver and van are picked each
time a route is started, and orders close at the agency's usual time. A trip of a
master route takes its linked customers and the orders added by hand, and does
**not** gather orders by road or pincode (those rules are for one-off routes).
Routes is a module of its own at `/routes`; starting a route is in Dispatch only.

Owner's answers (2026-12-15): customers are standing members plus that day's
orders; the master holds the road and rules, the crew is chosen each day.


### Customers and landmark ends (owner, 2026-12-16; ADR-084 amendment)

- The form adds customers to the route (any number; every address of a picked
  customer joins) and saves them with it. An address more than **3 km** (fixed)
  from the straight line start, via points, end is "off the road": warned, kept.
  An address with no map pin, or a road with an end not on the map, is "not
  checked": kept, marked.
- When place search is down, an end is typed as a **landmark** (place + city,
  one standard label, optional pasted position). It may have no coordinates;
  "Find on map" in the details fills them in once search works. Unlocated ends
  are allowed on master routes and their trips only.

## What changes

- **Domain:** `Route` gains number, start, end, via points, path, corridor,
  cutoff, `repeat_of`; a pure `RouteMatcher` domain service; `Route.interrupted`
  (phase 2); `Driver` and `Vehicle` unavailability (phase 2); incident record
  (phase 2).
- **Application:** create-route (with copy), match-order-to-route, sweep-unrouted
  for a route, move-order-to-route, load-and-depart (reuse), place-search and
  path ports, the unrouted and needs-a-location queries. Phase 2: availability,
  interruption and relief use cases.
- **Database (Alembic):** route columns above; via points, the road path and
  covered pincodes are JSONB on the route row (small, read with the route,
  matched in Python), so row-level security on `delivery.route` covers them and
  there is no extra table to isolate; `customer_address` pincode made required
  for new rows; a unique route number per agency and an index on route date and
  status; unavailability and incident tables in
  phase 2. Row-level security on all new tables.
- **API:** route create and copy, place search (proxy), unrouted list, move to
  route, needs-a-location list; the OpenAPI spec is regenerated.
- **Module:** a new catalog entry `route_management` in `domain/license/modules.py`
  (group Logistics, requires `orders`, `drivers`, `vehicles`, `dispatch`).
- **Dashboard:** Dispatch becomes the Trips board (today's routes, load against
  capacity, the Unrouted queue); a create-route drawer with the search box; the
  order page loses Assign, Send out and Dispatch.
- **Apps:** address forms (customer, admin) require a pincode; the customer app
  shows the route and day before departure and the driver, van and live position
  after (phase 1); the driver app shows the day's route and live late-added
  stops; the report-a-problem button (phase 2).
- **Notifications:** "driver assigned" moves to departure; new templates for
  delayed, new driver and rescheduled.

## Business rules touched

- **D-22** (one driver, one van, one route per shift, several shifts a day):
  kept; DO-23 is narrowed to per shift (phase 2).
- **BR-09 / D-08** (stock check and backorder at assignment): moves to the
  route's planned load.
- **D-07** (10 order statuses): unchanged; two transitions become automatic.
- **BR-27** (notification triggers): "driver assigned" moves to departure.

## Tests

- Unit: `RouteMatcher` (on the path, off it, beyond either end, two routes,
  pincode fallback, no coordinates); cutoff; copy-a-route; move-to-route.
- Integration (real PostgreSQL): tenant isolation on every new table; confirm an
  order and see it mapped; create a route and see waiting orders mapped; load
  and depart end to end.
- Provider adapters against recorded responses, never the live service.
- Dashboard: component tests, the repo's `ui-conventions.spec.ts`, and a browser
  check against a faked API only.
- Accessibility: the search box as a combobox, keyboard operable, WCAG 2.2 AA.

## Phases

1. **Phase 1:** pincode and geocoding on addresses; place search; create and
   copy a route; automatic mapping and the Unrouted queue; cutoff; Load &
   depart; the module switch.
2. **Phase 2:** availability; interruption and relief; incident record;
   customer status messages for them.
3. **Phase 3 (not asked for yet):** standing orders for regular commercial
   customers; a printable trip sheet; ETA windows.

## Decisions (owner, 2026-12-14)

1. **Map service:** LocationIQ free plan first, one platform key in the backend
   configuration; Google optional; self-hosted Photon and OSRM recorded as the
   later move. Credit shown, short delay on the search box, cached search results
   kept at most 48 hours, manual start and end when the daily limit is hit.
   Saving coordinates on an address or a route is fine.
2. **Corridor:** 3 km either side of the path by default, adjustable per route.
3. **After the cutoff:** the order moves to the next day and the customer is
   told. The admin can still move it by hand.
4. **Liability and reporting after an incident:** not decided. Only the neutral
   incident record is built. The owner will confirm the rest with a compliance
   advisor before the legal part of phase 2.
5. **Old addresses without a pincode:** the fix-up list; nothing is blocked.
6. **Crew substitution:** the admin taps to confirm first; automatic later.
7. **DO-23:** left until phase 2 starts.

## Still to confirm

- Whether search-as-you-type is included in the free plan (needs a live call
  with the platform key).
- LocationIQ's terms can change; the free plan "may be charged for in the
  future" (its Terms of Use). The ports keep the move to self-hosting cheap.
