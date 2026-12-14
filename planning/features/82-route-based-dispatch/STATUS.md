# Status - 82 Route-based dispatch

**2026-12-13:** Plan and ADR-083 written after the owner's answers on routes, addresses, route search and cutoff. No code yet. Waiting for the owner to approve the plan and decide the open items in PLAN.md: map provider and key (Google Maps was asked for; its terms on storing coordinates need checking), corridor width, behaviour after the cutoff, and liability after an incident.

**2026-12-14:** Owner approved the plan and ADR-083 for phase 1 and answered every open decision (see PLAN.md, Decisions). Map service is LocationIQ's free plan first. LocationIQ documents an Autocomplete API and does not exclude it from the free plan, but states no separate quota for it, so "search-as-you-type is included" is not confirmed until a live call. Phase 1 starting; nothing built yet.

**2026-12-14 (phase 1, task 1):** Adding the `route_management` module to the module catalogue (off for new agencies, so today's order flow is unchanged until an agency switches it on). Nothing else built yet.

**2026-12-14:** Task 1 done. `route_management` is in the module catalogue (Logistics, needs orders, drivers, vehicles, dispatch; off for new agencies; path `/route-management`). Checked: `test_module_access.py` 48 passed, `ruff check` and `ruff format`, `mypy --strict` on the license domain, `lint-imports` 7 kept. Not run: the PostgreSQL integration test `test_platform_agency_provisioning.py` (its extras assertion now lists the new module); it skipped here because no database is running. Next: Route fields and the pure route matcher.

**2026-12-14:** Owner confirmed the backend reuses the mobile apps' LocationIQ key (shared 5,000-a-day quota; noted in PLAN.md). The key is not in this coding session yet, so the live Autocomplete check is waiting on it. Starting task 2 (Route fields and the pure RouteMatcher), which does not need the key.

**2026-12-14:** The owner declined the secure key form, so the key is still not in this session and the live Autocomplete check stays open (nothing else depends on it). Started task 2: first the `Route` fields (number, start, end, via points, path, corridor, cutoff, `repeat_of`), then the pure `RouteMatcher`. Domain only; nothing is stored yet (migration is a later task).

**2026-12-14:** `Route` fields done. New `domain/delivery/route_plan.py` holds `GeoPoint` and `RoutePlan` (number, start, end, via points, path, corridor 3 km default and 25 km cap, cutoff with a time zone, `repeat_of`, covered pincodes); `Route` takes an optional `plan` and `change_plan()` works only while the route is planned. Routes planned the old way have no plan, so nothing existing changes. Checked: all 1,908 backend unit tests, `ruff`, `mypy --strict`, `lint-imports` (7 kept). Not stored yet: columns come with the migration task. Next: the pure `RouteMatcher`.

**2026-12-14:** `RouteMatcher` done (`domain/delivery/route_matcher.py`, 26 unit tests). Rules in order: fixed route, on the path (within the corridor; nearest wins), same pincode, otherwise none. Distance is straight-line to the path (flat map around the address, fine over a route's length), and past either end the corridor is a circle around that end. Checked: all 1,934 backend unit tests, `ruff`, `mypy --strict`, `lint-imports` (7 kept).

Three readings of the plan for the owner to confirm (none is a stored rule yet, each is one line to change):

1. **Fixed route not open that day:** the order falls through to the path and pincode rules instead of waiting unrouted. The plan says "the order goes there" but not what happens when that day has no such route.
2. **"Nearest, then most room":** routes within 100 m of each other count as equally near, and the van with the most room wins among them. With exact distances the room rule would almost never apply.
3. **Full van:** a route with no room left is still matched (the plan uses room only to choose between routes); stock checks happen at load time.

Also: a route past its cutoff is skipped by the matcher; moving the order to the next day and telling the customer is the cutoff task. Next: the migration (route columns, via points, covered pincodes, RLS).

**2026-12-14:** Migration done (`c8e4a1f7d230`). `delivery.route` gains route number, start, end, via points, path, covered pincodes, corridor, cutoff and `repeat_of`. One change from the plan: via points, path and pincodes are JSONB on the route row instead of two child tables (they are small, always read with the route and matched in Python), so row-level security on `delivery.route` covers them. A route number is unique per agency; a half-filled plan is refused by a CHECK; a (tenant, date, status) index serves the matcher's query. `SqlAlchemyRouteRepository` saves and loads the plan. Checked against a real PostgreSQL 16 set up locally: upgrade, downgrade and upgrade again; 7 new integration tests (round trip, old-style route, change, repeat, tenant isolation, unique number, half-plan refused); 1,955 tests across unit plus the route integration suites; `mypy --strict` on all of `src`; `ruff`; `lint-imports`.
