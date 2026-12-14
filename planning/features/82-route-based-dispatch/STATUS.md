# Status - 82 Route-based dispatch

**2026-12-13:** Plan and ADR-083 written after the owner's answers on routes, addresses, route search and cutoff. No code yet. Waiting for the owner to approve the plan and decide the open items in PLAN.md: map provider and key (Google Maps was asked for; its terms on storing coordinates need checking), corridor width, behaviour after the cutoff, and liability after an incident.

**2026-12-14:** Owner approved the plan and ADR-083 for phase 1 and answered every open decision (see PLAN.md, Decisions). Map service is LocationIQ's free plan first. LocationIQ documents an Autocomplete API and does not exclude it from the free plan, but states no separate quota for it, so "search-as-you-type is included" is not confirmed until a live call. Phase 1 starting; nothing built yet.

**2026-12-14 (phase 1, task 1):** Adding the `route_management` module to the module catalogue (off for new agencies, so today's order flow is unchanged until an agency switches it on). Nothing else built yet.

**2026-12-14:** Task 1 done. `route_management` is in the module catalogue (Logistics, needs orders, drivers, vehicles, dispatch; off for new agencies; path `/route-management`). Checked: `test_module_access.py` 48 passed, `ruff check` and `ruff format`, `mypy --strict` on the license domain, `lint-imports` 7 kept. Not run: the PostgreSQL integration test `test_platform_agency_provisioning.py` (its extras assertion now lists the new module); it skipped here because no database is running. Next: Route fields and the pure route matcher.

**2026-12-14:** Owner confirmed the backend reuses the mobile apps' LocationIQ key (shared 5,000-a-day quota; noted in PLAN.md). The key is not in this coding session yet, so the live Autocomplete check is waiting on it. Starting task 2 (Route fields and the pure RouteMatcher), which does not need the key.
