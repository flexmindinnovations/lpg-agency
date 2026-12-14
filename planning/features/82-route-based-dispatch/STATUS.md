# Status - 82 Route-based dispatch

**2026-12-13:** Plan and ADR-083 written after the owner's answers on routes, addresses, route search and cutoff. No code yet. Waiting for the owner to approve the plan and decide the open items in PLAN.md: map provider and key (Google Maps was asked for; its terms on storing coordinates need checking), corridor width, behaviour after the cutoff, and liability after an incident.

**2026-12-14:** Owner approved the plan and ADR-083 for phase 1 and answered every open decision (see PLAN.md, Decisions). Map service is LocationIQ's free plan first. LocationIQ documents an Autocomplete API and does not exclude it from the free plan, but states no separate quota for it, so "search-as-you-type is included" is not confirmed until a live call. Phase 1 starting; nothing built yet.
