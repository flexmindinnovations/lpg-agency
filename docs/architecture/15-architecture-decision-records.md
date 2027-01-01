# 15 — Architecture Decision Records (ADRs)

## Purpose
Records the **why** behind every major architectural decision made across `docs/architecture/`, in standard ADR format (Context, Decision, Consequences, Alternatives), so future engineers understand the reasoning — not just the outcome — even a decade from now.

## Format
Each ADR: **Status** (Accepted / Amended / Superseded), **Context**, **Decision**, **Consequences**, **Alternatives Considered**.

Superseded ADRs keep their original text **verbatim and unedited**. A supersession block is added above the original, naming the replacing ADR and explaining why the decision changed. Nothing is deleted. Amended ADRs keep their decision but restate the enforcement mechanism where the technology changed underneath it.

## Reading Order
ADR-001 … ADR-011 were written during the original architecture phase. ADR-012 … ADR-026 were added during **Phase 0 — Documentation Reconciliation (2026-08-09)**, when the backend stack was confirmed as Python/FastAPI/PostgreSQL and the remaining open technology decisions were settled. If you only read one section, read the [Summary Table](#summary-table).

---

## ADR-001: Monorepo for Backend + All Three Clients

**Status:** Accepted — *amended by [ADR-025](#adr-025-polyglot-monorepo-layout-amends-adr-001) (physical layout)*

**Context:** The platform consists of a backend and three clients (Dashboard, Customer App, Driver App) that share contracts (API/OpenAPI), design tokens, and release cadence concerns. A small team (per SRS team structure: ~10 people) needs to coordinate cross-cutting changes efficiently.

**Decision:** Use a single monorepo housing backend, Dashboard (Nx), and mobile (Flutter workspace).

**Consequences:** Atomic cross-cutting PRs; single CI/CD system to maintain; requires disciplined build tooling (Nx affected-detection, path-filtered GitHub Actions) to keep CI times reasonable as the repo grows (`14-folder-structure.md`).

**Alternatives Considered:** Polyrepo — rejected due to coordination overhead for a small team building tightly-coupled contract-sharing clients; revisit if teams grow and gain independent release cadences.

---

## ADR-002: Modular Monolith over Microservices (Phase 1)

**Status:** Accepted — *amended 2026-08-09: deployable unit is a FastAPI application, not ASP.NET Core*

> **Amendment note (Phase 0, 2026-08-09):** The decision — one deployable application, internally structured by Clean Architecture layers and DDD bounded contexts — is **unchanged and stack-independent**. Only the runtime changed: the single deployable is a **FastAPI application** (per [ADR-012](#adr-012-python-313--fastapi-as-the-backend-platform)), and cross-module communication uses an in-process domain-event dispatcher (per [ADR-014](#adr-014-application-services-with-an-explicit-cross-cutting-pipeline-supersedes-adr-004)) rather than in-process MediatR. Module-boundary enforcement moves from NetArchTest to Python import-linter (per [ADR-024](#adr-024-architecture-boundary-enforcement-in-python)).

**Context:** The SRS defines 11 bounded contexts (`02-domain-driven-design.md`). Microservices would allow independent scaling/deployment per context but introduce distributed-systems complexity (network calls, eventual consistency, distributed transactions) that a small team must operate.

**Decision:** Build a single deployable ASP.NET Core application internally structured by Clean Architecture layers and DDD bounded contexts (modules), not as separate services.

**Consequences:** Lower operational overhead; in-process MediatR for cross-module communication (no network hop); strong transactional consistency for the Cylinder Ledger/Inventory invariants (BR-01–BR-15, BR-29) without distributed-transaction complexity. Requires enforced module boundaries (architecture tests, `03-backend-architecture.md` §1) to prevent the modules from becoming entangled — the primary risk of this pattern.

**Alternatives Considered:** Microservices from day one — rejected as premature for Phase 1 team size and unstabilized bounded contexts; documented extraction path if specific modules (Reporting, Notifications) later demonstrate independent scaling needs (`01-system-architecture.md` §11).

---

## ADR-003: Shared Database, Discriminator-Column Multi-Tenancy

**Status:** Accepted — *amended by [ADR-017](#adr-017-postgresql-rls--repository-scoping-for-tenant-isolation-amends-adr-003) (enforcement mechanism)*

> **Amendment note (Phase 0, 2026-08-09):** The decision — shared database, shared schema, `tenant_id` discriminator, defense in depth — is **unchanged**. The enforcement layers were rebound from EF Core Global Query Filters + SQL Server RLS to **SQLAlchemy repository scoping + PostgreSQL Row-Level Security**, and the pipeline-level scoping moved from a MediatR behavior to a FastAPI request-scoped dependency. See [ADR-017](#adr-017-postgresql-rls--repository-scoping-for-tenant-isolation-amends-adr-003).

**Context:** D-01 confirms the platform is multi-tenant SaaS from Phase 1. Multi-tenancy can be implemented via shared-schema-with-discriminator, schema-per-tenant, or database-per-tenant.

**Decision:** Shared Azure SQL database, shared schema, `TenantId` discriminator column on every tenant-scoped table, enforced via EF Core Global Query Filters + SQL Server Row-Level Security + pipeline-level scoping (`06-database-architecture.md` §2).

**Consequences:** Lower operational overhead (single set of migrations/backups/monitoring) at expected initial tenant scale; requires defense-in-depth tenant-isolation enforcement (multiple layers, since a single missed filter is a data-leak risk) and dedicated isolation tests in CI.

**Alternatives Considered:** Database-per-tenant — rejected for Phase 1 due to higher DevOps overhead; documented as the scale-out path for large/contractually-isolated tenants (`06-database-architecture.md`).

---

## ADR-004: CQRS via In-Process MediatR (Not Event Sourcing)

> ### ⛔ SUPERSEDED
> **Superseded on:** 2026-08-09 · **By:** [ADR-014 — Application Services with an Explicit Cross-Cutting Pipeline](#adr-014-application-services-with-an-explicit-cross-cutting-pipeline-supersedes-adr-004)
>
> **Why superseded:** MediatR is a .NET library. It does not exist in Python, and no direct equivalent is warranted. The *substance* of this decision survives entirely — CQRS as an in-process pattern against a single database, no event sourcing in Phase 1 — and so does the deferred-not-rejected stance on event sourcing for the Cylinder Ledger. What changed is only the mechanism that carried it: five MediatR `IPipelineBehavior` implementations became explicit FastAPI dependencies and an application-service decorator chain. Those five behaviors encoded real business rules (BR-28 audit logging, BR-30 tenant scoping) and were deliberately re-expressed, not dropped.

**Status:** Superseded

**Context:** The system needs clear read/write separation for maintainability and query performance, without the operational complexity of a fully event-sourced system, given the ledger/inventory domains already carry natural transactional-integrity requirements best served by conventional relational transactions initially.

**Decision:** CQRS as an in-process pattern (MediatR commands/queries against the same database), not full event sourcing or physically separate read/write stores.

**Consequences:** Simpler mental model and lower infrastructure cost for Phase 1; a documented, compatible seam exists for a future move toward event sourcing for the Cylinder Ledger specifically, since its transaction log already resembles an event stream (`02-domain-driven-design.md` §10).

**Alternatives Considered:** Event Sourcing for Cylinder Ledger — deferred, not rejected outright; revisit once the team has operational experience with the simpler model and a concrete need (e.g., temporal replay/audit requirements beyond what the append-only transaction table already provides) emerges.

---

## ADR-005: Azure SQL Database over Cosmos DB

> ### ⛔ SUPERSEDED
> **Superseded on:** 2026-08-09 · **By:** [ADR-013 — PostgreSQL as the Primary Relational Store](#adr-013-postgresql-as-the-primary-relational-store-supersedes-adr-005)
>
> **Why superseded:** The *reasoning* in this ADR is correct and was carried forward unchanged — the Cylinder Ledger and Inventory domains genuinely require multi-row, multi-table ACID transactions and strong relational integrity, and a NoSQL store genuinely is a poor fit. What changed is which relational engine: **PostgreSQL**, not Azure SQL, per `AGENTS.md` and the PostgreSQL-native physical schema in `docs/data/03-database-schema.md`. The rejection of Cosmos DB stands on the original grounds.

**Status:** Superseded

**Context:** The Cylinder Ledger and Inventory domains require strict multi-row, multi-table transactional consistency (a delivery confirmation must atomically update Order, Ledger, and Inventory — BR-29) and strong relational integrity (foreign keys, check constraints preventing negative balances).

**Decision:** Azure SQL Database (relational) as the primary data store, not Cosmos DB or another NoSQL store.

**Consequences:** Native ACID transactions across aggregates within a request; requires more deliberate multi-tenant sharding/partitioning planning than a NoSQL store's typically simpler horizontal partitioning story (mitigated by the documented scale-out path in `06-database-architecture.md` §8–9).

**Alternatives Considered:** Cosmos DB — rejected; while it offers simpler global distribution, its eventual-consistency defaults and weaker cross-partition transactional guarantees are a poor fit for the ledger's correctness-critical invariants.

---

## ADR-006: Flutter for Both Mobile Apps

**Status:** Accepted — unaffected by the backend stack change

**Context:** Two mobile apps (Customer, Driver) are needed across Android and iOS, with a small team.

**Decision:** Single Flutter codebase (shared packages, per-app targets — `05-mobile-architecture.md` §1), matching the SRS's explicit technology direction.

**Consequences:** One codebase/skillset serves both apps and both platforms; strong offline/local-storage ecosystem (Drift/SQLite) supports the mandatory offline-first Driver App requirement (D-24).

**Alternatives Considered:** Native (Kotlin/Swift) — rejected; doubles engineering effort for a 2-Flutter-developer team allocation (per SRS team structure) building three total client apps across two platforms.

---

## ADR-007: Azure SignalR Service for Real-Time Updates

> ### ⛔ SUPERSEDED
> **Superseded on:** 2026-08-09 · **By:** [ADR-015 — FastAPI WebSockets with a Redis Pub/Sub Backplane](#adr-015-fastapi-websockets-with-a-redis-pubsub-backplane-supersedes-adr-007)
>
> **Why superseded:** SignalR is a .NET real-time framework, and Azure SignalR Service is its managed backplane; neither applies to a FastAPI backend. The *requirement* is unchanged and was in fact **confirmed as Phase 1 scope** during Phase 0 — live order status, delivery status, driver assignment, dispatcher operations, and dashboard updates. The horizontal-scalability reasoning also survives intact: real-time fan-out must not be bound to a single API instance. The replacement achieves it with FastAPI WebSockets and a Redis Pub/Sub backplane, using Redis the platform already operates rather than adding a managed service. The rejection of client polling stands on the original grounds.

**Status:** Superseded

**Context:** Customers need live order/delivery status tracking (`modules/order-management.md` §4.4); the API must scale horizontally (multiple stateless instances).

**Decision:** SignalR with the Azure SignalR Service backplane (not in-process SignalR), so real-time connections are managed independently of API instance count/lifecycle.

**Consequences:** True horizontal scalability for real-time features; slightly higher infrastructure cost/complexity than in-process SignalR, justified by the confirmed 500+ concurrent users/tenant scaling target (D-34).

**Alternatives Considered:** Polling from clients instead of push — rejected; higher latency, higher unnecessary API load, and a worse UX than the SRS's real-time tracking expectation.

---

## ADR-008: Offline-First Architecture for the Driver App (Not Customer App)

**Status:** Accepted — unaffected by the backend stack change

**Context:** D-24 confirms mandatory offline-first architecture for the Driver App specifically, given field delivery conditions with unreliable connectivity; the Customer App has no equivalent explicit requirement.

**Decision:** Full offline-first design (local DB, sync queue, conflict resolution — `05-mobile-architecture.md` §3) for the Driver App; a simpler cache-and-refresh pattern for the Customer App.

**Consequences:** Significant engineering investment concentrated where it matters most (field delivery reliability directly protects revenue and customer trust); avoids over-engineering the Customer App, which typically operates in areas with better connectivity.

**Alternatives Considered:** Offline-first for both apps uniformly — rejected as unnecessary scope/cost for the Customer App given no confirmed business requirement; the residual open item in `docs/engineering/open-questions.md` around this elevation's schedule impact is specifically about the Driver App, reinforcing that this is the higher-stakes app.

---

## ADR-009: URL-Segment API Versioning

**Status:** Accepted — unaffected by the backend stack change

**Context:** Three independently-releasing clients consume the same API; backward compatibility across mobile app store rollout windows (`13-deployment.md`) is essential.

**Decision:** `/api/v1/...` URL-segment versioning (`07-api-architecture.md` §3), incrementing only for breaking changes.

**Consequences:** Simple to reason about, debug, and log; older mobile app versions continue functioning against `v1` while a `v2` rolls out gradually to app stores. Requires discipline in defining what constitutes a "breaking" vs. "additive" change.

**Alternatives Considered:** Header-based versioning — rejected for weaker discoverability/debuggability versus URL-segment versioning.

---

## ADR-010: Server-Rendered, Template-Based Printing Engine

**Status:** Accepted — *amended by [ADR-016](#adr-016-python-rendering-stack-for-the-printing-engine-amends-adr-010) (rendering libraries)*

> **Amendment note (Phase 0, 2026-08-09):** The decision — one server-side, tenant-configurable, block-based template engine serving thermal, A4, and PDF from a single template definition — is **unchanged and remains Accepted**. Only the rendering libraries were rebound from .NET (QuestPDF, ZXing.Net, QRCoder) to Python equivalents. See [ADR-016](#adr-016-python-rendering-stack-for-the-printing-engine-amends-adr-010).

**Context:** The SRS requires printing across many document types (invoice, receipts, ledger, multiple report types) and multiple output formats (thermal, A4, PDF), consumed by the Dashboard and indirectly by mobile.

**Decision:** A single, tenant-configurable, block-based template engine rendered server-side (`09-printing-architecture.md`), rather than per-document-type client-rendered layouts.

**Consequences:** One engine to maintain, consistent output regardless of originating client, easy extension for Phase 2's cylinder-level QR/barcode labels; requires careful template-editor design to prevent tenants from removing legally-required fields (GST breakdown).

**Alternatives Considered:** Client-side print CSS per document type — rejected; would duplicate layout logic across Dashboard and mobile and per output format.

---

## ADR-011: Shared Component Library as the Accessibility Enforcement Mechanism

**Status:** Accepted — unaffected by the backend stack change

**Context:** D-35 confirms WCAG 2.2 AA is a Phase 1 launch requirement, applied across a large surface area of Dashboard screens/features.

**Decision:** Concentrate accessibility implementation in `libs/shared/ui` (`04-frontend-architecture.md` §5, `11-accessibility-strategy.md` §2) so feature teams inherit compliance rather than re-implementing it, backed by automated (axe-core in CI) and manual (screen-reader) testing gates.

**Consequences:** Consistent compliance quality across features; concentrates risk (and testing investment) in a smaller, well-understood surface area (the shared library) rather than spreading it thin across every feature team.

**Alternatives Considered:** Per-feature accessibility ownership — rejected for inconsistent quality and duplicated effort.

---
---

# Phase 0 Decisions (2026-08-09)

The following ADRs were recorded during Phase 0 — Documentation Reconciliation, when the backend stack was confirmed and the outstanding technology questions were settled by the product owner.

---

## ADR-012: Python 3.13 + FastAPI as the Backend Platform

**Status:** Accepted

**Context:** The repository carried two complete, internally consistent, mutually exclusive backend architectures. `docs/architecture/` (authored first) specified ASP.NET Core 8 / C# / EF Core / MediatR / Azure SQL. `AGENTS.md`, `knowledge/`, and all 20 documents in `docs/data/` — including a complete PostgreSQL physical schema with SQLAlchemy-specific design notes — specified Python 3.13 / FastAPI / SQLAlchemy 2.x / PostgreSQL.

`AGENTS.md` declares itself authoritative on conflict. No application code had been written against either stack, so the cost of the decision was entirely documentary.

**Decision:** The backend platform is **Python 3.13+ / FastAPI / SQLAlchemy 2.x / Alembic / Pydantic v2 / PostgreSQL / Redis**. The ASP.NET Core architecture is superseded. The superseded documents are preserved under `docs/architecture/superseded/` rather than deleted.

> **Amended 2026-12-03.** The folder `docs/architecture/superseded/` was removed in the documentation cleanup. Its files remain in git history (commit `9a46a307`), and this ADR together with ADR-013 … ADR-026 records what replaced them.

**Consequences:**
- Six architecture documents (`01`, `03`, `06`, `09`, `13`, `14`) required full rewrites; the remainder needed only mechanism rebinding.
- ADR-004, ADR-005, and ADR-007 are superseded (their reasoning largely survives; their mechanisms do not).
- The Python ecosystem brings the AI/ML libraries relevant to the documented Phase 2 roadmap (demand forecasting, route optimization) into the same runtime as the business logic.
- FastAPI's Pydantic-driven OpenAPI generation makes the API contract a by-product of correctly-typed code rather than a separately maintained artifact — see [ADR-026](#adr-026-code-first-openapi-generation-with-the-generated-spec-as-the-frozen-client-contract).
- **Cost:** Python has no direct equivalent to MediatR's pipeline behaviors or NetArchTest's boundary assertions. Both had to be designed explicitly (ADR-014, ADR-024) rather than adopted off the shelf. This is real work that the .NET stack would have provided ready-made.
- Static typing is opt-in rather than enforced by the compiler; strict `mypy` in CI is therefore not optional but load-bearing.

**Alternatives Considered:**
- **Keep ASP.NET Core** and supersede the `docs/data/` layer instead — rejected. It would contradict `AGENTS.md`'s explicit authority, discard a complete and more recent PostgreSQL schema design, and reverse a direction the product owner has confirmed.
- **Run both** (e.g. .NET for transactional modules, Python for analytics) — rejected outright for Phase 1: two runtimes, two dependency ecosystems, two deployment pipelines, and a distributed transaction boundary through the middle of the Cylinder Ledger, for a team of ten.

---

## ADR-013: PostgreSQL as the Primary Relational Store (supersedes ADR-005)

**Status:** Accepted · **Supersedes:** ADR-005 · *amended by [ADR-027](#adr-027-supabase-as-the-managed-postgresql-host-amends-adr-013-adr-022) (host named)*

> **Amendment note (2026-08-09):** The engine decision — PostgreSQL, via SQLAlchemy 2.x with Alembic migrations — is **unchanged**. ADR-027 names **Supabase** as the managed host and reaffirms that **Alembic remains the sole owner of schema**: Supabase's own migration tooling must not be used.

**Context:** ADR-005 correctly established that the Cylinder Ledger and Inventory domains require multi-row, multi-table ACID transactions and strong relational integrity, and correctly rejected Cosmos DB on those grounds. That analysis is unaffected by the backend language. What it got wrong, relative to the confirmed stack, was the engine.

**Decision:** **PostgreSQL** is the primary relational store, accessed via SQLAlchemy 2.x with Alembic migrations. The authoritative physical schema is `docs/data/03-database-schema.md`, which is already PostgreSQL-native.

**Consequences:**
- Native features the design already depends on: Row-Level Security for tenant isolation (ADR-017), `gen_random_uuid()` for offline-safe client-generated IDs (required by the offline-first Driver App), `timestamptz`, `JSONB` for audit before/after state, GIN/`tsvector` full-text search for customer lookup, and partial indexes.
- Full-text search comes for free, removing a search-service dependency the design would otherwise have acquired later (noted in `docs/data/04-database-indexing.md`).
- Heap storage means UUID primary keys carry none of the clustered-index fragmentation penalty they would on SQL Server — the UUID-PK decision costs less here than it would have.
- No vendor lock-in to a single cloud's managed SQL offering; PostgreSQL runs identically in Docker locally and on any cloud's managed Postgres.
- Optimistic concurrency must be application-managed (`version` column via SQLAlchemy's `version_id_col`), since PostgreSQL has no native `rowversion`.
- **Cost:** connection pooling under a horizontally-scaled async application needs deliberate attention (server-side pooling, e.g. PgBouncer, is likely required at scale) in a way Azure SQL's model would have handled differently.

**Alternatives Considered:** Cosmos DB or another NoSQL store — rejected, on the original ADR-005 grounds, which remain valid. Azure SQL — superseded by ADR-012's language change; retaining SQL Server behind a Python ORM would have meant giving up RLS ergonomics, `JSONB`, and native full-text search for no compensating benefit.

---

## ADR-014: Application Services with an Explicit Cross-Cutting Pipeline (supersedes ADR-004)

**Status:** Accepted · **Supersedes:** ADR-004

**Context:** ADR-004 chose CQRS as an in-process pattern, implemented through MediatR, with five `IPipelineBehavior` implementations providing cross-cutting concerns uniformly: validation, tenant scoping, audit logging, transaction management, and performance logging. Two of those five encode binding business rules — BR-30 (tenant scoping) and BR-28 (audit logging) — so they could not simply be dropped along with the library.

Python has MediatR-style dispatch libraries, but adopting one would add an indirection layer that FastAPI's own dependency-injection system already provides more idiomatically and more legibly.

**Decision:** Retain **CQRS as an in-process pattern** — commands mutate through aggregates, queries read through optimized read paths, both against the same database, no event sourcing in Phase 1. Implement it with **explicit application services** (one per use case) invoked directly by thin routers, with cross-cutting concerns delivered by two complementary mechanisms:

| Original MediatR behavior | Replacement mechanism |
|---|---|
| `ValidationBehavior` | Pydantic v2 request models (shape/format) + explicit domain-invariant checks inside aggregates |
| `TenantScopingBehavior` | Request-scoped FastAPI dependency resolving tenant from the JWT, setting `app.current_tenant_id` on the transaction, plus repository-level scoping — see ADR-017 |
| `AuditLoggingBehavior` | SQLAlchemy session event hooks (`before_flush`) capturing before/after state, plus explicit audit writes in the Unit of Work commit path |
| `TransactionBehavior` | Unit of Work as a request-scoped async context manager; one transaction per command |
| `PerformanceLoggingBehavior` | ASGI middleware timing every request, plus per-use-case timing in the application-service decorator |

Full detail in `03-backend-architecture.md`.

**Consequences:**
- Control flow is directly readable — a router calls a named service which calls named collaborators. New engineers trace a request without learning a dispatch abstraction. This directly addresses the risk ADR-004's own document flagged ("MediatR pipeline overuse… can obscure control flow for new engineers").
- Cross-cutting concerns are no longer guaranteed by a single pipeline registration. Tenant scoping and transaction management must be structurally impossible to bypass rather than merely conventional — enforced through the session factory (a session cannot be obtained without a tenant context) and by boundary tests (ADR-024).
- The deferred-not-rejected stance on event sourcing for the Cylinder Ledger carries over unchanged.
- Trade-off accepted: slightly more explicit wiring per use case, in exchange for legibility and no dispatch-library dependency.

**Alternatives Considered:**
- **A Python mediator library** (e.g. a `mediatr`-style package) — rejected; it would replicate MediatR's indirection cost without MediatR's ecosystem maturity, and FastAPI's DI already covers the need.
- **Decorators alone for all five concerns** — rejected for transaction and tenant scoping specifically; a decorator can be forgotten, whereas a session factory that refuses to produce an unscoped session cannot.

---

## ADR-015: FastAPI WebSockets with a Redis Pub/Sub Backplane (supersedes ADR-007)

**Status:** Accepted · **Supersedes:** ADR-007

**Context:** Real-time updates are **confirmed Phase 1 scope**: order status, delivery status, driver assignment, dispatcher operational updates, and dashboard live updates. ADR-007's core constraint remains true — the API runs as multiple stateless instances, so a client connected to instance A must receive an event raised on instance B. Azure SignalR Service solved this for .NET; it is not applicable to FastAPI.

**Decision:** **FastAPI native WebSockets** for client connections, with **Redis Pub/Sub** as the cross-instance backplane. Publication happens behind a transport-agnostic `RealtimePublisher` interface, so the transport can evolve (to SSE, to a managed service, to a broker) without touching domain or application code.

Channels are namespaced by tenant — `tenant:{tenant_id}:...` — and subscription is authorized per connection against the same RBAC permissions as the equivalent REST endpoint. Cross-tenant subscription is structurally impossible.

**Consequences:**
- Uses infrastructure the platform already operates. Redis is already committed for caching, sessions, and rate limiting; the backplane adds no new managed service, no new vendor, and no new cost line.
- Cloud-portable — nothing here binds to Azure, consistent with ADR-022 deliberately leaving hosting topology open.
- WebSocket connections are stateful, which constrains horizontal scaling in a way stateless HTTP does not: the hosting platform must support long-lived connections and sticky-free fan-out, and connection count becomes a first-class capacity metric (`12-observability.md`).
- Redis Pub/Sub is fire-and-forget with no delivery guarantee. This is acceptable because **real-time push is an enhancement, never the source of truth** — every client can reconstruct correct state from the REST API, and the mobile apps already do so on reconnect. Any future requirement for guaranteed delivery means Redis Streams or a real broker, not a patch to this design.
- Redis becomes a availability dependency for real-time features specifically; its failure degrades live updates to polling rather than breaking core operations.

**Alternatives Considered:**
- **Server-Sent Events (SSE)** — genuinely close, and simpler (plain HTTP, automatic reconnection). Rejected as the primary transport because it is unidirectional, and the Driver and Dispatcher flows benefit from a bidirectional channel. Retained as the natural fallback behind the same abstraction where a browser or proxy blocks WebSockets.
- **Client polling** — rejected on ADR-007's original grounds: higher latency, wasted API load, worse UX.
- **A managed real-time service** (Azure Web PubSub, Pusher, Ably) — rejected for Phase 1; it adds vendor cost and lock-in for a problem Redis already solves at this scale.

---

## ADR-016: Python Rendering Stack for the Printing Engine (amends ADR-010)

**Status:** Accepted · **Amends:** ADR-010 · **Library selection: deferred**

**Context:** ADR-010's architectural decision — one server-side, tenant-configurable, block-based template engine — stands. Its .NET rendering libraries (QuestPDF for PDF, ZXing.Net/QRCoder for codes) do not.

**Decision:** Keep the engine architecture unchanged. Rebind rendering to Python:

| Concern | Direction |
|---|---|
| A4 / PDF | HTML+CSS intermediate rendered to PDF by a Python renderer. Candidates: **WeasyPrint** (CSS Paged Media, strong typographic control) or **ReportLab** (programmatic layout). |
| Thermal (58/80 mm) | ESC/POS byte-stream generation from the same block model — no HTML intermediate. |
| Barcode / QR | Python `qrcode` and `python-barcode` (Code 128 per `knowledge/08-printing-summary.md`). |

**The specific PDF library is deliberately not selected in Phase 0.** The choice hinges on rendering fidelity for GST-compliant invoice layouts and multi-page report pagination, which is an empirical question best answered by a spike against real templates during Phase 17 (Printing). Recorded as DW-07 in the Phase 0 task list.

**Consequences:**
- The block-based template model is renderer-agnostic by design, so the deferral costs nothing — the template definitions, `DocumentType` composition, preview pipeline, and caching policy are all independent of which library produces the bytes.
- The HTML+CSS intermediate for A4/PDF means print layouts can reuse the design-token vocabulary, keeping printed output visually consistent with the Dashboard.
- WeasyPrint carries native system dependencies (Pango, Cairo), which affects the container image. This is a deployment consideration to weigh during the spike, not a blocker.

**Alternatives Considered:** Headless-browser rendering (Playwright/Chromium to PDF) — high fidelity, but a heavy runtime dependency for a server-side batch capability, and Playwright is already committed for E2E testing where that weight is justified. Kept as a fallback if neither candidate meets fidelity requirements.

---

## ADR-017: PostgreSQL RLS + Repository Scoping for Tenant Isolation (amends ADR-003)

**Status:** Accepted · **Amends:** ADR-003

**Context:** ADR-003's decision — shared database, shared schema, `tenant_id` discriminator, defense in depth — is unchanged and remains correct. Its four enforcement layers were EF Core Global Query Filters, SQL Server RLS, a MediatR `TenantScopingBehavior`, and NetArchTest assertions. All four mechanisms are .NET-specific. BR-30 does not care which mechanism enforces it, but it does require that *something* does, at more than one layer.

**Decision:** Four equivalent layers, PostgreSQL/Python-native:

| # | Layer | Mechanism |
|---|---|---|
| 1 | Database | **PostgreSQL Row-Level Security** policies on every tenant-scoped table, predicated on `current_setting('app.current_tenant_id')` |
| 2 | Session | `SET LOCAL app.current_tenant_id = '<uuid>'` issued at the start of every request transaction by a FastAPI dependency, from the verified JWT claim |
| 3 | Application | Repositories are constructed with a tenant context; the session factory does not produce a session without one |
| 4 | CI | Boundary tests (ADR-024) asserting every tenant-scoped model declares `tenant_id`, plus integration tests that attempt cross-tenant reads and assert they return nothing |

The ordering matters: layer 1 is the backstop that holds even if application code is wrong, which is the property that makes this defense in depth rather than defense in repetition.

**Consequences:**
- Stronger than the superseded design in one specific respect: because RLS is predicated on a session variable rather than on the ORM, it protects **raw SQL, reporting queries, and future BI tool connections** automatically — the exact bypass path the original document worried about.
- The application's PostgreSQL role must not hold `BYPASSRLS`. Migrations and administrative jobs run under a separate role. This is a deployment requirement, not merely a convention.
- Every request must set the session variable before any query, making it a hard requirement of the request lifecycle rather than a per-query concern.
- The RLS-predicate-vs-application-filter drift risk noted in the superseded document is materially reduced, since the predicate is defined once in migrations rather than mirrored in ORM configuration.

**Alternatives Considered:** Application-layer filtering only — rejected; a single forgotten `WHERE tenant_id = ...` is a cross-tenant data breach, and this is precisely the class of bug that defense in depth exists to survive. Schema-per-tenant — rejected on ADR-003's original operational-overhead grounds.

---

## ADR-018: Angular 22 + Nx Workspace under `frontend/`

**Status:** Accepted

**Context:** `AGENTS.md` and `knowledge/` specified Angular 22 without naming a workspace tool. `docs/architecture/04-frontend-architecture.md` specified Angular 20 and an Nx monorepo with `enforce-module-boundaries`. The version conflict needed resolving, and Nx needed to be either confirmed or dropped, since it determines the entire frontend folder structure and cannot be retrofitted cheaply.

**Decision:** **Angular 22** with strict TypeScript, in an **Nx workspace rooted at `frontend/`**. The repository folder is **`frontend/`** and is not renamed to `dashboard/`; the Nx application inside it may be named `dashboard`.

Nx is adopted specifically for its `enforce-module-boundaries` lint rule and affected-project detection.

**Consequences:**
- Feature libraries cannot import each other directly — the lint rule makes the bounded-context isolation from `02-domain-driven-design.md` mechanically enforced on the frontend, mirroring what import-linter does on the backend (ADR-024). This is the main reason Nx earns its complexity here.
- Affected-project detection keeps monorepo CI times bounded as the workspace grows (the risk ADR-001 flagged).
- The workspace can host a future second Angular application (e.g. a customer web portal) without restructuring.
- **Cost:** Nx is a real abstraction over the Angular CLI with its own upgrade cadence, generators, and failure modes. For a single application it is arguably over-tooling; the boundary enforcement and the documented 8-feature-library structure are what justify it.
- Angular 22 is a deliberate choice to build on current APIs (signal-based `input()`/`output()`, modern control flow, deferred loading) rather than starting two major versions behind.

**Alternatives Considered:**
- **Plain Angular CLI workspace** — simpler, one less tool. Rejected because module-boundary enforcement would fall back to code review, and the whole point of the feature-library structure is that boundaries hold without vigilance.
- **Micro-frontends (Module Federation)** — rejected for Phase 1, on the original document's grounds: Nx's library modularity provides the internal boundaries without independent-deployment complexity.

---

## ADR-019: Signals-First State Management with NgRx SignalStore

**Status:** Accepted

**Context:** Three documents gave three different answers. `AGENTS.md`/`knowledge/09` said Signals-first with RxJS confined to HTTP, WebSockets, timers, and streams. `docs/architecture/04` said Signals plus NgRx SignalStore for shared feature state. `docs/implementation/engineering-standards.md` said "NgRx or Elf" with `async`-pipe-first templates, `@Input()`/`@Output()` decorators, and Cypress — a materially older position that conflicts with signal-based component APIs.

Left unresolved, each feature would pick a different pattern.

**Decision:** A single ordered rule set:

1. **Angular Signals** for local and component state. This is the default and covers most cases.
2. **NgRx SignalStore** for complex feature-level or shared application state where centralized reactive state is genuinely justified — a list with server-side filter/sort/pagination, state shared across sibling routes, state that must survive navigation.
3. **No classic NgRx** Store/Actions/Reducers/Effects unless a documented architectural need exists and is recorded as an ADR.
4. **RxJS** for HTTP streams, WebSocket streams, debounced input, complex async orchestration, and interop with libraries that emit Observables. Convert to Signals at the boundary with `toSignal()` so templates stay signal-based.
5. **Never** introduce a state-management library for simple component state.

**Consequences:**
- One decision procedure, applied per situation, rather than three competing defaults.
- Rule 2 is a judgement call by design. The guard against sprawl is that reaching for SignalStore requires a stated reason at review time, not that the rule is mechanical.
- `docs/implementation/engineering-standards.md` required correction on three counts: state library, template idiom, and component test tooling (Cypress → Playwright + Storybook, per `AGENTS.md`).
- **TanStack Query is not adopted.** The superseded frontend document floated it as optional for Reporting. Adding a fourth state mechanism alongside Signals, SignalStore, and RxJS contradicts the intent of this ADR; SignalStore covers the caching and refetch needs at Phase 1 scale.

**Alternatives Considered:** Signals-only, no SignalStore — attractively simple, rejected because hand-rolled shared state for the larger feature modules reproduces SignalStore badly. Classic NgRx — rejected for boilerplate disproportionate to the need, on the original document's grounds.

---

## ADR-020: AG Grid Enterprise Behind an Application-Level Abstraction

**Status:** Accepted · *amended by [ADR-028](#adr-028-hybrid-ui-component-strategy-primeng-primary-ag-grid-community-default-ag-grid-enterprise-optional-amends-adr-020) (component-library strategy)*

> **Amendment note (2026-08-09):** The core replaceability mechanism decided here — AG Grid encapsulated behind an application-level wrapper in `libs/shared/ui`, feature libraries never importing AG Grid types directly, the licence key never committed — is **unchanged and remains binding**. What changed: AG Grid Enterprise is no longer adopted as "the standard" by default. **AG Grid Community is now the default grid engine**; AG Grid Enterprise becomes an **optional, per-instance upgrade**, enabled only when a documented feature requirement needs an Enterprise-only capability and a licence is available. **PrimeNG is adopted** as the primary Angular UI component library, reversing this ADR's "PrimeNG is not adopted" consequence below. See [ADR-028](#adr-028-hybrid-ui-component-strategy-primeng-primary-ag-grid-community-default-ag-grid-enterprise-optional-amends-adr-020) for the full hybrid decision, the PrimeNG licensing analysis, and the design-token integration requirement. The text below is preserved verbatim as the original decision record.

**Context:** `AGENTS.md` and `knowledge/02` mandate AG Grid Enterprise. The superseded frontend document instead prescribed Angular CDK + Material with "PrimeNG only where beneficial," and never mentioned AG Grid. The enterprise-grid requirements in `docs/srs/non-functional.md` §7 and `docs/ui/14-data-grid-guidelines.md` (grouping, column chooser, saved views, export, virtualization at scale) are substantial, and AG Grid Enterprise is a **commercial, paid-licence** product — so the choice carries a procurement dependency, not just a technical one.

**Decision:** **AG Grid Enterprise is the standard enterprise data-grid implementation**, subject to three binding constraints:

1. It is **encapsulated behind application-level reusable grid components** in `libs/shared/ui`.
2. Feature libraries **must not** import AG Grid types or call AG Grid APIs directly. They configure the wrapper through an application-defined column/dataset contract.
3. The **commercial licence requirement is documented** and the licence key is supplied as environment configuration, never committed.

The architecture must remain replaceable if licensing or product requirements change.

**Consequences:**
- Constraint 2 is what makes constraint 3 meaningful. A grid abstraction that leaks AG Grid types is not replaceable, regardless of intent — so this is a lint-and-review concern, not a naming convention.
- PrimeNG is **not** adopted. With AG Grid for data grids and Angular Material + CDK for interaction primitives, it has no remaining role, and a third component library would fragment the design-token implementation.
- Accessibility remains enforced at the wrapper layer per ADR-011 — AG Grid's own a11y behaviour is verified once, in the shared component, not per feature.
- **Open dependency:** licence procurement is unconfirmed (recorded as DW-08). This blocks Phase 4 (Angular Foundation), not Phase 0 or 1.
- The wrapper adds indirection that will occasionally feel like friction when a feature wants a niche AG Grid capability. That friction is the mechanism working as intended; the escape hatch is to extend the wrapper's contract, not to bypass it.

**Alternatives Considered:** Angular Material table + CDK virtual scroll — no licence cost, but would mean building grouping, column management, and saved views by hand; rejected as a larger long-term cost than the licence. PrimeNG DataTable — rejected; a third component library for one capability.

---

## ADR-021: RFC 7807 Problem Details as the API Error Contract

**Status:** Accepted

**Context:** `knowledge/05-api-standards.md` specified a `{"success": false, "error": {"code", "message"}}` envelope. `knowledge/09-engineering-standards.md`, `docs/data/10-api-design-guidelines.md` §12, `docs/data/18-error-catalog.md`, and `docs/implementation/engineering-standards.md` all specified RFC 7807 Problem Details. Four sources to one, and the detailed error catalogue — the document an implementer would actually work from — was on the RFC 7807 side.

**Decision:** **RFC 7807 Problem Details, extended with `error_code`**, is the single error contract for every endpoint, with `Content-Type: application/problem+json`. `docs/data/18-error-catalog.md` is the authoritative catalogue of error codes. `knowledge/05-api-standards.md` is corrected.

**Consequences:**
- A documented internet standard rather than a bespoke envelope: HTTP status carries the category, `type`/`title`/`detail`/`instance` carry the human- and machine-readable context, and the `error_code` extension carries the platform-specific code that clients branch on.
- Success responses return the resource directly, not wrapped in `{"success": true, "data": ...}` — the HTTP status already conveys success, and unwrapping a redundant envelope in three clients is pure ceremony.
- Field-level validation failures use the `errors` extension, populated from Pydantic v2 validation output.
- Consistent with `snake_case` JSON naming, already decided in `docs/data/10-api-design-guidelines.md`.

**Alternatives Considered:** The `{success, error}` envelope — rejected; it duplicates information HTTP already carries and is not interoperable with tooling that understands `application/problem+json`.

---

## ADR-022: Azure as Target Cloud, Hosting Topology Deliberately Deferred

**Status:** Accepted (direction) · **Topology and IaC tool: deferred** · *amended by [ADR-027](#adr-027-supabase-as-the-managed-postgresql-host-amends-adr-013-adr-022) (database host)*

> **Amendment note (2026-08-09):** The **database no longer maps to Azure Database for PostgreSQL** — it is hosted on Supabase (ADR-027). Everything else in this ADR stands: Azure remains the target for application hosting, the topology and IaC tool remain deferred, and object storage, secrets and CI/CD map as described below.

**Context:** The superseded deployment document committed to a full Azure topology — App Service Premium v3, Azure Functions, Azure SignalR, Azure SQL Elastic Pool, Bicep IaC — all of which followed from the .NET and SQL Server decisions. With those superseded, the equivalent choices reopen. Committing to a specific topology now, with no running code, no measured load, and no operational experience, would be guessing.

**Decision:** **Azure remains the target cloud.** The specific hosting topology (Azure Container Apps vs App Service vs other container hosting) and the IaC tool (Bicep vs Terraform) are **explicitly deferred** to a dedicated deployment architecture decision, to be taken before production deployment.

Phase 0 establishes only the **Azure-compatible architectural direction**:

- The backend is a containerized ASGI application — deployable to any Azure container host, and identical locally under Docker.
- PostgreSQL is hosted on **Supabase** (amended by ADR-027 — originally expected to map to Azure Database for PostgreSQL Flexible Server).
- Redis maps to Azure Cache for Redis, serving cache, sessions, rate limiting, and the real-time backplane (ADR-015).
- Object storage maps to Azure Blob Storage (D-40), with per-category containers and short-lived signed URLs.
- Secrets map to Azure Key Vault, accessed by managed identity — never in source control or pipeline variables.
- CI/CD is GitHub Actions.
- Four environments — Dev, QA, Staging, Production — provisioned identically by IaC, differing only in scale and secrets.

**Consequences:**
- Nothing in the application architecture binds to a specific Azure hosting product, so the deferred decision stays genuinely open rather than being pre-empted by implementation.
- Containerization makes local development and production topologically similar from the start, which is worth more at this stage than a committed topology.
- The one constraint the deferral must respect: **WebSocket support and long-lived connections** are required by ADR-015, which rules out any host that cannot sustain them.
- **Recorded as DW-05.** This must be decided before production, and the decision needs its own ADR.

**Alternatives Considered:** Committing now to Container Apps + Terraform — rejected as premature; the trade-offs depend on operational factors (scaling behaviour, cost at real load, team familiarity) that are not yet observable. Cloud-agnostic Kubernetes from day one — rejected as disproportionate operational overhead for a modular monolith and a team of ten.

---

## ADR-023: Background Job Architecture (Conceptual; Library Deferred)

**Status:** Accepted (architecture) · **Library selection: deferred** · *resolved by [ADR-029](#adr-029-arq-as-the-background-job-library-resolves-adr-023s-deferral)*

> **Resolution note (2026-08-09, Phase 2):** The architecture below is unchanged and remains binding. The deferred library selection is resolved: **ARQ**. See ADR-029 for the spike outcome and reasoning.

**Context:** The superseded backend document assigned scheduled and deferred work to Azure Functions (timer-triggered) and Hangfire (on-demand). Both are .NET/Azure-bound. The workload itself is unchanged and well-specified: refill reminders (D-26), scheduled reports (D-28), complaint SLA breach scanning (D-20), low-stock alerts (FR-IM-04), daily reconciliation prompts (D-31), and notification retries.

**Decision:** Define the architecture; defer the library.

**Architecture:**
- Jobs are **application-layer use cases**, invoked by a worker process — never logic that exists only inside a scheduler. The same use case is callable from an API request, a test, or a job runner.
- The worker is a **separate process from the API**, sharing the same codebase and domain layer, so long-running work never competes with request latency.
- Redis is the broker/queue substrate, consistent with ADR-022's portability goal.
- Every job runs inside a tenant context (ADR-017) — a job that iterates tenants sets the context per tenant, never running unscoped.
- Jobs are **idempotent** and safe to retry; scheduled jobs tolerate double-firing.
- Job outcomes are observable: success/failure rate, duration, and queue depth are first-class metrics (`12-observability.md`), and a scheduled job failing silently is itself an incident — the SLA breach scanner protects a customer-facing guarantee.

**Library selection is deferred** to Phase 2 (Backend Foundation), with a spike over **ARQ** (async-native, Redis-backed, minimal), **Dramatiq** (simple, robust), and **Celery** (mature, heavyweight, largest ecosystem). The decision hinges on async-native ergonomics and operational simplicity at this scale, and does not affect anything designed above. Recorded as DW-06.

**Consequences:**
- The deferral is safe precisely because jobs are use cases: swapping runners changes the invocation shim, not business logic.
- A separate worker process means one more deployable unit and one more thing to monitor — accepted, because the alternative (in-process background tasks) makes API latency hostage to batch work.
- FastAPI's built-in `BackgroundTasks` is suitable only for trivial post-response side effects, never for the scheduled/durable workload above.

**Alternatives Considered:** Cloud-managed scheduling (Azure Functions timers) — rejected for Phase 1; it splits business logic across two runtimes and two deployment models, and binds to a hosting decision ADR-022 deliberately defers. In-process `asyncio` scheduling — rejected; work is lost on restart and duplicated across instances.

---

## ADR-024: Architecture-Boundary Enforcement in Python

**Status:** Accepted

**Context:** ADR-002's modular monolith and the Clean Architecture dependency rule are only real if something enforces them. The superseded design used NetArchTest/ArchUnitNET in CI, explicitly *"not just convention."* That mechanism does not exist in Python, and the risk it mitigated — boundary erosion into a big ball of mud, foreclosing the future extraction path — is unchanged.

**Decision:** Enforce boundaries in CI with **`import-linter`** contracts, complemented by strict `mypy` and targeted tests:

| Rule | Enforced by |
|---|---|
| Domain imports nothing from application, infrastructure, or api | import-linter layered contract |
| Application imports domain only; never infrastructure or api | import-linter layered contract |
| Bounded-context modules do not import each other's internals | import-linter independence contract |
| No SQLAlchemy import outside infrastructure | import-linter forbidden contract |
| No FastAPI import outside the api layer | import-linter forbidden contract |
| Every tenant-scoped model declares `tenant_id` | targeted test over the model registry |
| Cross-tenant reads return nothing | integration test with two seeded tenants |
| Full type coverage at layer boundaries | `mypy --strict` in CI |

These run on every pull request and are merge-blocking, exactly as the architecture tests were in the superseded design.

**Consequences:**
- The dependency rule becomes mechanical rather than a review-time judgement, which is the only way it survives contributor turnover.
- Contracts must be written and maintained alongside the module structure — a real if modest cost, and the direct replacement for what NetArchTest would have provided ready-made (a cost noted honestly in ADR-012).
- Together with Nx `enforce-module-boundaries` on the frontend (ADR-018), both halves of the codebase enforce module isolation the same way, for the same reason.

**Alternatives Considered:** Convention plus code review — rejected on ADR-002's own reasoning; boundary erosion is gradual, individually defensible, and invisible until it is expensive. Custom AST checks — rejected; import-linter already covers the needed contract types.

---

## ADR-025: Polyglot Monorepo Layout (amends ADR-001)

**Status:** Accepted · **Amends:** ADR-001

**Context:** ADR-001's monorepo decision stands. Its physical layout in the superseded folder-structure document did not match the repository: it named the web folder `/dashboard` (the repository has `frontend/`), used .NET solution/project names for the backend, and described a `/docs` sub-structure (`/modules`, `/workflows`, `/requirements`, `/questions`) that never existed.

**Decision:** The confirmed top-level layout is:

```
backend/         FastAPI application (Clean Architecture layers)
frontend/        Nx workspace containing the Angular 22 dashboard application
mobile/          Flutter workspace: customer app, driver app, shared packages
docs/            Detailed specifications
knowledge/       Concise summaries for developers and AI agents
planning/        Current phase and per-feature PLAN/TASKS/STATUS
infrastructure/  Infrastructure as code (created in a later phase)
scripts/         Local dev setup, seed data, code generation
.github/         CI/CD workflow definitions
```

**No existing top-level directory is renamed.** `frontend/` stays `frontend/`. The Nx *application* inside it may be named `dashboard`; the *folder* is not.

**Consequences:**
- Documentation paths now match reality, which is the point — every cross-reference in the architecture set depends on it.
- `infrastructure/`, `scripts/`, and `.github/` do not yet exist and are created in later phases as they acquire content; they are documented here so their location is not improvised.
- The folder-name-vs-app-name distinction is a small deliberate inconsistency, accepted because renaming an existing directory to satisfy a document is the wrong direction of accommodation.

**Alternatives Considered:** Renaming `frontend/` to `dashboard/` for documentation consistency — rejected by explicit decision; the documents were corrected instead.

---

## ADR-026: Code-First OpenAPI Generation, with the Generated Spec as the Frozen Client Contract

**Status:** Accepted

**Context:** `AGENTS.md`, `knowledge/02`, `knowledge/05`, and `docs/implementation/engineering-standards.md` all describe the platform as "OpenAPI First" and state that clients consume typed clients generated from the spec. `docs/data/12-openapi-specification.md` states the opposite as explicitly: *"Code-first, not spec-first"* — Pydantic models and route decorators are the source of truth, and FastAPI generates `/openapi.json`.

These are reconcilable, but the reconciliation was never written down, so an implementer could reasonably have built either workflow.

**Decision:** **Code-first generation; contract-first consumption.**

1. Pydantic v2 models and FastAPI route metadata are the **single source of truth**. No hand-maintained YAML.
2. The generated `openapi.json` is **exported as a build artifact** on every backend build and **committed** to the repository.
3. Clients (Angular, both Flutter apps) generate typed API clients from that committed artifact — never from a running server, never hand-written.
4. A **CI check fails the build if the committed spec differs from the freshly generated one**, so the artifact can never silently drift from the implementation.
5. A change to the committed spec is a **contract change**: visible in the diff, reviewed as such, and subject to the versioning rules in ADR-009.

"OpenAPI first" is therefore true where it matters — no client is written against an unspecified API, and the spec is reviewed before clients consume it. It simply is not hand-authored.

**Consequences:**
- Eliminates the failure mode of spec-first workflows: a hand-maintained document drifting from the code it describes. The CI check makes drift impossible rather than merely discouraged.
- Contract changes become visible in pull-request diffs, which is exactly what "the contract is part of the public interface" requires operationally.
- The discipline lands on **code quality**: route metadata, response models, error responses, and examples must be complete, because they *are* the contract. `docs/data/12-openapi-specification.md` §2–6 defines those conventions.
- **Cost:** designing an API means writing Pydantic models rather than sketching YAML. In practice this is a fair trade, since the models are needed regardless.

**Alternatives Considered:** True spec-first (author YAML, generate server stubs) — rejected; it fights FastAPI's design, and the drift risk it introduces is worse than the design-discipline benefit it offers. Generating clients from a running server — rejected; makes client builds depend on a live environment and leaves no reviewable contract artifact.

---

## ADR-027: Supabase as the Managed PostgreSQL Host (amends ADR-013, ADR-022)

**Status:** Accepted · **Amends:** ADR-013 (engine unchanged, host named), ADR-022 (database no longer maps to Azure)

**Context:** ADR-013 chose PostgreSQL and ADR-022 named Azure as the target cloud, expecting the database to map to Azure Database for PostgreSQL Flexible Server — while deliberately deferring the *application* hosting topology. A Supabase project has since been provisioned (`ayqphthelemlnbtnknkp`) and its MCP server added at project scope.

Supabase is a platform, not only a database host: it bundles Auth, Storage, Realtime, Edge Functions and its own migration tooling, each of which overlaps a decision this project has already made. Adopting it wholesale would supersede ADR-012, ADR-015, D-37/D-38 and D-40 and would amount to a re-architecture.

**Decision:** Supabase is adopted as the **managed PostgreSQL host, and nothing more**.

| Concern | Owner | Unchanged ADR |
|---|---|---|
| Database engine and hosting | **Supabase** (managed PostgreSQL) | ADR-013 engine stands; host named here |
| Schema and migrations | **Alembic** | ADR-013 |
| Backend and API | **FastAPI** | ADR-012 |
| Authentication and RBAC | **The platform's own Identity module** | D-37, D-38 |
| Real-time | **FastAPI WebSockets + Redis Pub/Sub** | ADR-015 |
| Object storage | **Azure Blob Storage** | D-40 |
| Background jobs | **Separate worker process, Redis queue** | ADR-023 |
| Application hosting | **Azure**, topology still deferred | ADR-022 |

**Supabase Auth, Storage, Realtime, and Edge Functions are not adopted.** Using them later is a decision requiring its own ADR, because each supersedes a confirmed decision rather than complementing it.

### Two constraints that must hold

These are the failure modes this decision introduces. Both are cheap to respect now and expensive to unpick later.

**1. Alembic is the sole owner of schema.**

Supabase ships its own migration system, a SQL editor, and an MCP `apply_migration` tool. **None of them may be used to change schema.** Two migration systems on one database produce a schema that neither can reliably describe, and the damage surfaces as a failed deploy in an environment nobody was watching.

Practically:
- Every DDL change goes through an Alembic migration, reviewed and applied by the pipeline (ADR-013, `06-database-architecture.md` §10).
- The Supabase SQL editor and the MCP's `apply_migration` are for **reading and diagnosis only**.
- `supabase/migrations/` is not created and must stay absent.

**2. `service_role` must never be the application's connection.**

Supabase issues a `service_role` key that **bypasses Row-Level Security by design**. ADR-017 makes PostgreSQL RLS the backstop that holds when application code is wrong; a connection that bypasses RLS removes that backstop entirely and silently.

Practically:
- The application connects as a **dedicated role that is `NOSUPERUSER` and `NOBYPASSRLS`**, exactly as the local Docker environment already provisions `lpg_app`.
- The `service_role` key and the `postgres` superuser are for migrations and administration only, never for request-path connections.
- A CI check should assert the application's configured role cannot bypass RLS. Recorded as DW-18.

**Consequences:**

- **Verified compatible.** Every extension ADR-013 depends on is available: `pgcrypto` (already installed), `citext`, `pg_trgm`. Note they live in the `extensions` schema on Supabase, not `public`, so migrations must reference them accordingly.
- **`SET LOCAL` was the right call.** Supabase pools connections through Supavisor; transaction-mode pooling is compatible with `SET LOCAL` but not with session-level state. ADR-017 chose `SET LOCAL` for exactly this reason and needs no change — a decision made for one reason paying off for another.
- **Local development is unaffected.** Docker Compose PostgreSQL 17 remains the local environment (`infrastructure/`). Keeping a local database means tests do not depend on network access or a shared remote, and preserves the environment parity Phase 1 established.
- **Vendor exposure is bounded to hosting.** Because only managed Postgres is used, migrating to another managed PostgreSQL is a connection-string change plus a data migration — not a rewrite. That is the entire point of declining the platform features.
- **Options this opens, deliberately not taken now:** `pgmq` and `pg_cron` are available and are plausible alternatives to a Redis-backed job queue (ADR-023); `pg_partman` supports the partitioning path in `06-database-architecture.md` §11; `pgaudit` and `pgtap` are relevant to BR-28 auditing and tenant-isolation testing. Each would need its own decision.
- **Cost:** Supabase's free and lower tiers pause or throttle idle projects, which is fine for development and unsuitable for production. Production tier selection is part of the deferred deployment decision (DW-05).

**Alternatives Considered:**
- **Azure Database for PostgreSQL Flexible Server** — the original ADR-022 expectation. Not rejected on merit; Supabase was provisioned and offers a faster path to a working hosted database. Remains the fallback, and the connection-string-level coupling keeps that fallback cheap.
- **Supabase as a full platform** — explicitly declined. It would supersede five confirmed decisions and reshape Phases 2 and 6, for benefits the project has not established it needs.
- **Supabase for Auth only, alongside the custom Identity module** — declined; two identity systems is worse than either one.

---

## ADR-028: Hybrid UI Component Strategy — PrimeNG Primary, AG Grid Community Default, AG Grid Enterprise Optional (amends ADR-020)

**Status:** Accepted · **Amends:** ADR-020

**Context:** ADR-020 adopted AG Grid Enterprise as the standard data-grid implementation and, as a direct consequence, dropped PrimeNG: *"With AG Grid for grids and Angular Material + CDK for interaction primitives, it has no remaining role, and a third component library would fragment the design-token implementation."* That reasoning held given a single-library assumption where AG Grid Enterprise covered grids and Material/CDK covered everything else.

The product owner has since confirmed a **valid PrimeNG licence** exists and wants PrimeNG restored as the platform's primary UI component library, with AG Grid narrowed to a data-grid-only role and its Enterprise tier made conditional rather than standard.

**A licence key was found hardcoded in `frontend/apps/dashboard/src/app/app.config.ts`** as an unreferenced constant, during this review — a real, uncommitted secret in a tracked source file. It was removed before it could enter git history, per the same rule ADR-020 itself established for the AG Grid licence key (*"the licence key is supplied as environment configuration, never committed"*). The key decodes (JWT payload, not verified cryptographically here) to a **Community-tier, dev-type** PrimeUI licence issued 2026-07-18, expiring 2027-07-18 — consistent with the free tier, not a paid Commercial licence.

**PrimeNG's licensing model is corrected here, not assumed.** Checked directly against the npm registry and the package's own `LICENSE.md` (`primeng@22.0.0`, `license: "SEE LICENSE IN LICENSE.md"` — not an SPDX-free identifier): current-generation PrimeNG ships under a proprietary **PrimeUI License** with two tiers — a free **Community License** for organisations/individuals meeting PrimeTek's eligibility criteria, and a paid **Commercial License** otherwise. This is **not MIT**, correcting an assumption present nowhere in this repository's committed documentation but worth stating plainly so it is never asserted later. Whether this organisation qualifies for the Community tier is a licensing/eligibility question only the product owner can answer — this ADR does not resolve it, and treats the existing key as unverified with respect to eligibility until confirmed.

**Decision:** Adopt a **hybrid UI component strategy**, replacing ADR-020's single-library standard:

1. **PrimeNG is the primary Angular UI component library** for forms, inputs, overlays, navigation, and general-purpose components.
2. **AG Grid Community is the default complex data-grid engine.** It remains encapsulated behind the existing `libs/shared/ui` wrapper (ADR-020 constraints 1–2 carry forward unchanged).
3. **AG Grid Enterprise is optional**, enabled only per-instance when a documented feature requirement identifies an Enterprise-only capability (server-side row model at scale, range selection, Excel export, pivoting, etc.) **and** a licence is available. Enabling it is a feature-level decision made against a documented requirement, not a platform default.
4. **Angular CDK remains available** for low-level accessibility, overlay, drag/drop, scrolling, and interaction primitives — unchanged from ADR-020/ADR-011.
5. **Angular Material may be used selectively** where it provides a superior primitive or integration not otherwise covered; it is no longer the primary visual component library.
6. **Tailwind CSS v4 remains the layout/utility layer**, unchanged.
7. **Design tokens (`libs/shared/design-tokens`) remain the single source of visual truth.** PrimeNG and AG Grid **must consume the centralized token system wherever their theming APIs allow** — PrimeNG via `@primeuix/themes`' CSS-custom-property-based preset system (which can be bound to the existing token output rather than a separate PrimeNG theme file), AG Grid via its CSS custom-property theming API (Theming API, not legacy Sass themes). **No vendor-specific styling values may be hardcoded into application styles** — the same rule §7 of `04-frontend-architecture.md` already applies to raw hex/px values applies equally to PrimeNG- or AG Grid-specific tokens.

**Version selected:** `primeng@22.0.0`, whose peer dependencies (`@angular/core`, `@angular/cdk`, `@angular/common`, `@angular/forms`, `@angular/router`, `@angular/platform-browser`, all `^22.0.0`) match the installed Angular 22.0.8 / Angular CDK 22.1.1 exactly. Paired with `@primeuix/themes@3.0.0` for token-based theming and `primeicons` for iconography. **Not yet installed** — this ADR authorises the direction; the dependency addition, theme-token wiring, and first PrimeNG component happen in Phase 4 (Angular Web Foundation) implementation, not in Phase 0/1 documentation work.

**Consequences:**
- **The AG Grid wrapper's replaceability guarantee, and its constraints, are unaffected.** Constraint 2 from ADR-020 (feature libraries never import AG Grid types directly) is exactly what makes narrowing AG Grid's default tier from Enterprise to Community a two-line configuration change rather than a rewrite — the abstraction is doing the job it was built for.
- **DW-08 is resolved, not merely deferred.** ADR-020 recorded AG Grid Enterprise licence procurement as an unconfirmed dependency blocking Phase 4. Since AG Grid Community — not Enterprise — is now the default, there is no standing licence-procurement blocker. Enterprise licence procurement becomes a **per-feature decision**, triggered only if a future feature's documented requirements genuinely need an Enterprise-only capability, evaluated at that time against the actual requirement rather than provisioned speculatively.
- **A third component library returns, deliberately.** ADR-020's fragmentation concern is addressed structurally, not dismissed: the token-consumption requirement (Decision point 7) is what prevents PrimeNG and AG Grid from each carrying their own hardcoded visual language. If either library's theming API cannot express a given token faithfully, that is a real constraint to document per-component when it is hit — not a reason to hardcode around it.
- **Accessibility enforcement is unaffected.** ADR-011's shared-library concentration strategy still applies: PrimeNG components used across features should be wrapped or configured centrally in `libs/shared/ui` where they carry accessibility-relevant behaviour, the same way the AG Grid wrapper already concentrates grid accessibility. `docs/architecture/11-accessibility-strategy.md` had already anticipated PrimeNG's possible return in its third-party component audit language — that anticipation is now realised rather than contradicted.
- ~~PrimeNG licence eligibility remains an open item for the product owner, not engineering.~~ **DW-22 resolved 2026-08-09.** The Community-tier key found in source is dev-type; PrimeTek's published criteria (`primeui.dev/licenses/community`) require **all** of: under $1M USD annual gross revenue, fewer than 5 developers (4-seat cap), fewer than 10 total employees, and never more than $3M USD in outside funding. The product owner confirmed fewer than 5 developers and $0 annual revenue — both comfortably within threshold, and the two figures most likely to disqualify a small team. Employee count and outside-funding history were not separately itemised but are not in tension with either confirmed figure. Community-tier is treated as eligible; licenses run 12 months, renewable at no cost by reconfirming eligibility, with a 30-day grace period after expiry — worth reconfirming at each renewal, not just once.
- **Licence key handling mirrors AG Grid's existing rule exactly.** Whichever tier applies, the PrimeNG licence key is supplied as build-time environment configuration from the secret store and is **never committed** — the same constraint ADR-020 established for AG Grid, now applied consistently to both vendor licences. The exact PrimeNG API for supplying a licence key at bootstrap (a provider function vs. an environment-read at app init) was not confirmed against current PrimeNG docs during this review and must be verified before Phase 4 wiring, not assumed.
- **No functional or test-affecting change to the existing frontend.** `frontend/libs/shared/ui/src/lib/data-grid/data-grid.component.ts` and its AG Grid Community usage are unchanged; this ADR is a documentation and direction change only. Phase 2 remains not started.

**Alternatives Considered:**
- **Leave ADR-020 as-is (AG Grid Enterprise standard, PrimeNG dropped)** — rejected; the product owner has a business reason (an existing licence, a preference for PrimeNG's component breadth) that the original single-library assumption didn't anticipate.
- **Adopt PrimeNG for everything, including data grids (`p-table`/`p-treeTable`), dropping AG Grid entirely** — rejected; AG Grid's Community tier already meets the documented grid requirements (`docs/ui/14-data-grid-guidelines.md`) more directly for grouping/virtualization-at-scale than PrimeNG's table components, and the existing wrapper investment (with its 9 passing tests proving real AG Grid Community rendering) would be discarded for no functional gain.
- **Make AG Grid Enterprise a blanket default again "just in case"** — rejected; that reintroduces DW-08's speculative procurement dependency for capabilities no current feature has requested, which is exactly what the Community-default reverses.
- **Skip the design-token consumption requirement and let PrimeNG ship its own default theme** — rejected; it would reintroduce the visual fragmentation ADR-020 originally worried about, just with PrimeNG's default look instead of a hand-rolled one.

> **Implementation note (2026-08-09, same day, Phase 1 close-out — T-68):** The "Not yet installed" line above is superseded. PrimeNG is installed (`primeng@22.0.0`, `@primeuix/themes@3.0.0`, `primeicons@8.0.0`) and wired: `LpgPrimeNgPreset` (`libs/shared/design-tokens/src/lib/primeng-preset.ts`) binds every PrimeNG semantic/primitive token to the existing design-token custom properties, `providePrimeNG()` is registered in `apps/dashboard/src/app/app.config.ts`, and the previously-open "exact PrimeNG API for supplying a licence key" question is resolved: `providePrimeNG({ license })`, a plain string input, fed from a git-ignored `prime-license.ts` (template: `prime-license.example.ts`) — never committed, absence never fails the build. Brought forward from Phase 4 to Phase 1 close-out on explicit instruction, not a phase-ordering change to this ADR's own reasoning. **While implementing this, a pre-existing Phase 1 defect was found and fixed** (unrelated to PrimeNG's own correctness): `styles.css` and the AG Grid wrapper referenced `var(--semantic-color-*)`-prefixed custom properties the token generator has never emitted (real names are the bare `--color-*`/`--spacing-*`/`--radius-*`); every such reference had resolved to nothing since the original Phase 1 commit. Full record: [`planning/features/01-repository-foundation/TASKS.md`](../../planning/features/01-repository-foundation/TASKS.md) (T-68) and [`STATUS.md`](../../planning/features/01-repository-foundation/STATUS.md).


> **Addendum (2026-12-03, feature 77 — smaller initial bundle):** the preset no longer extends the whole `@primeuix/themes/aura` preset. `primeng-preset.ts` builds Aura from `aura/base` plus the token sets of the components the dashboard renders (28 of about 100), because the preset loads at start-up and the full set cost 129 kB of the initial bundle. A component without its tokens renders unstyled, so `ui-conventions.spec.ts` fails when a `primeng/*` import has no Aura tokens in the preset. The injected theme CSS was compared before and after on seven screens in both themes and is identical.

---

## ADR-029: ARQ as the Background Job Library (resolves ADR-023's deferral)

**Status:** Accepted · **Resolves:** ADR-023's deferred library selection (DW-06)

**Context:** ADR-023 fixed the background-job *architecture* — jobs as application-layer use cases, a separate worker process, Redis as the broker, per-tenant context, idempotent/retry-safe — and deferred only which library runs it, pending a Phase 2 spike over three candidates: **ARQ** (async-native, Redis-backed, minimal), **Dramatiq** (simple, robust), **Celery** (mature, heavyweight, largest ecosystem). The decision was scoped to hinge on "async-native ergonomics and operational simplicity at this scale."

That framing turns out to answer itself once stated precisely. Every other piece of this backend is async-first and non-negotiably so: FastAPI, SQLAlchemy 2.x's async engine, asyncpg, the Redis client, the WebSocket/Pub/Sub real-time layer (ADR-015). A job library whose own execution model is synchronous forces one of two costs onto every job: wrapping each task body in `asyncio.run()` (a new event loop per job, unable to share connection pools with the rest of the process) or adopting a sync ORM/driver path solely for jobs (a second persistence stack to maintain). Neither is "operationally simple" at this scale; both are exactly the kind of friction ADR-012 already paid down once by choosing an async stack throughout.

**Decision:** **ARQ** is the background job library.

| Candidate | Execution model | Broker | Verdict |
|---|---|---|---|
| **ARQ** | Native `asyncio` — a job is `async def job(ctx, ...)`, run directly on the event loop | Redis (already committed, ADR-015) | **Selected** |
| Dramatiq | Threads/processes calling sync task functions | Redis or RabbitMQ (would add a broker if not Redis) | Rejected — sync-first; async work needs a wrapper per task |
| Celery | Prefork worker pool, sync-first, with an async story that exists but is not its native model | Redis, RabbitMQ, or others | Rejected — heaviest operationally (broker + optional result backend + worker pool tuning) for a benefit (ecosystem maturity, exotic routing) this platform's job list doesn't need |

Concretely: ARQ jobs are plain `async def` functions receiving a context dict, run on ARQ's own asyncio event loop in the worker process — no thread pool, no process pool, no second connection-pooling story. It depends on nothing but `redis` (already a hard dependency) and integrates directly with the same `asyncpg`/SQLAlchemy async session machinery every other part of this codebase already uses. Scheduled (cron-style) jobs are a first-class ARQ feature, covering the Refill Reminder / Scheduled Report / SLA Breach Scanner / Low Stock Alert / Reconciliation Reminder triggers from ADR-023's job table without an additional scheduler process.

**Consequences:**
- **No new infrastructure dependency.** ARQ's broker is the same Redis instance already serving cache, sessions, rate limiting, and the real-time Pub/Sub backplane — consistent with ADR-015's "no new managed service" reasoning, extended here to jobs.
- **A job function looks like every other function in this codebase** — `async def`, awaiting the same repositories, the same Unit of Work, the same tenant-scoping seam (ADR-017). There is no second calling convention for background code to learn.
- **Smaller ecosystem than Celery.** Accepted deliberately: the job list ADR-023 documents (six triggers, all in-house) does not need Celery's routing/canvas/multi-broker breadth, and that breadth is exactly the operational surface area this decision avoids paying for.
- **Worker process is still separate from the API** (ADR-023 unchanged) — `arq.worker.run_worker` is its own entry point, deployed and scaled independently.
- **No business job is implemented by this decision.** Phase 2 delivers the worker skeleton and the job-function contract (tenant-scoped, idempotent, observable, retry-safe); the six real jobs arrive with the phases that need them.

**Alternatives Considered:**
- **Dramatiq** — genuinely close second; simpler operationally than Celery. Rejected on the async-mismatch grounds above — its actor model expects synchronous callables, and this platform has no synchronous data-access path to hand it.
- **Celery** — rejected; the most mature option, but its operational surface (broker + optional separate result backend + prefork worker tuning + a sync-first execution model requiring `asgiref`-style bridging for async work) is disproportionate to six well-specified, in-house jobs run by a small team, and duplicates infrastructure ADR-015 already committed to (Redis) if a different broker were chosen for Celery's sake.
- **FastAPI `BackgroundTasks`** — not a candidate; ADR-023 already rejected it for anything beyond trivial post-response side effects, since it has no persistence, no retry, and dies with the worker process.
- **Cloud-managed scheduling (Azure Functions timers)** — rejected on ADR-023's original grounds: splits business logic across two runtimes and binds to a hosting decision ADR-022 deliberately still defers.

---

## ADR-030: S3-Compatible File Storage Port, MinIO for Every Environment That Exists Today

**Status:** Accepted

**Context:** D-40 requires cloud object storage for KYC documents, delivery photos, signatures, and invoices. `docs/architecture/13-deployment.md` had already sketched the shape — object storage sits behind a port, and "local development uses Docker Compose with PostgreSQL, Redis, and a MinIO-compatible object store, so local and deployed topologies stay structurally similar" — but nothing had been built. Phase 3 (`planning/features/03-shared-infrastructure/`) closes it.

The complication: `13-deployment.md` also names **Azure Blob Storage** as the illustrative production target, but hosting topology itself is explicitly undecided (ADR-022, "Azure hosting topology + IaC tool... Before production"). Azure Blob does not speak the S3 protocol natively. Building an Azure-SDK-specific adapter now would mean committing engineering effort to a vendor nobody has actually chosen yet — the same speculative-commitment problem ADR-022 itself was written to avoid.

**Decision:** A vendor-agnostic `FileStorage` protocol (`application/common/ports.py` — `upload`, `download`, `delete`, `exists`, presigned `url`), with **one concrete adapter today**: `S3CompatibleFileStorage` (`infrastructure/storage/client.py`), built on `aioboto3` against **MinIO**. MinIO runs in Docker Compose for local and UAT, exactly as `13-deployment.md` already anticipated. Bucket existence is ensured idempotently on connect (`head_bucket` → `create_bucket` on miss), mirroring the `CREATE EXTENSION IF NOT EXISTS` pattern the database migrations already use — a developer starting from a fresh MinIO volume needs no manual setup step.

**No production adapter is built yet.** `.env.prod.example`'s storage section is deliberately empty with a comment explaining why — filling it in against a real bucket before the hosting-topology decision is made would be the same premature-commitment problem restated. Whatever gets chosen (Azure Blob via its own SDK, or an S3-compatible managed service that lets `S3CompatibleFileStorage` be reused as-is) is a second, later adapter behind the same port.

**Consequences:**
- **The port, not the vendor, is the actual deliverable.** Domain and application code that will eventually call `FileStorage` (Phase 8 KYC, Phase 11 delivery photos, Phase 13 invoices) depend only on the protocol — a future production adapter is additive, not a rewrite.
- **`aioboto3` matches the codebase's async-everywhere posture** (ADR-029's reasoning applied here too) — no sync boto3 call wrapped in a thread pool, no second connection-pooling story.
- **MinIO is a genuinely real backing service for tests, never a mock** — `tests/integration/test_file_storage.py` uploads, downloads, and fetches a real presigned URL over HTTP against a real container, the same "real PostgreSQL/Redis, never SQLite/a mock" discipline `docs/implementation/testing-strategy.md` already establishes for the rest of the backend.
- **Presigned URLs, not proxied downloads, are the retrieval path** — the API process never streams object bytes for anything but small/cached content, keeping large files off its own bandwidth and memory.
- **A new discovered-work item, not a silent gap:** production object storage remains unresolved until hosting topology is decided (added to the Deferred Decisions table below, alongside ADR-022 itself).

**Alternatives Considered:**
- **Build the Azure Blob adapter now, since `13-deployment.md` already named it** — rejected; hosting topology is explicitly still open, and Azure Blob's SDK is a different API surface than S3, meaning this work would be thrown away if a different vendor (or a different cloud entirely) is eventually chosen.
- **A local filesystem adapter for dev/test instead of MinIO** — rejected; `13-deployment.md` had already committed to MinIO specifically so local and deployed topologies "stay structurally similar," and a filesystem adapter would test a code path (`open()`/`os.path`) the production adapter never uses, which is exactly the gap real-backing-service testing exists to close.
- **Defer the port itself until a vendor is chosen** — rejected; the port is cheap to define and unblocks every future business module's design (KYC upload, delivery photo capture) from waiting on an infrastructure decision that is genuinely unrelated to their own logic.

---

## ADR-031: Brand Colour Moves from Blue to Deep Forest Green

**Status:** Accepted

**Context:** The platform's `color-action-primary` had been blue (`primitive.color.blue.600`/`.400`) since Phase 1, chosen as a conventional, accessible default rather than a deliberate brand choice — nothing in `docs/business/` or the SRS specifies a brand colour. Ahead of Phase 4 (Angular Web Foundation), the product owner shared design/colour-palette inspiration (a set of high-saturation pairings — Aureolin/Bistre, Cream Vanilla/Cherry Cola, Lime Green/Vibrant Red, Butter/Green) and asked for a refreshed direction appropriate to a B2B gas agency platform.

Most of the supplied palettes were rejected on concrete, product-specific grounds, not taste:
- **Vibrant Red / Cherry Cola as a brand colour** would collide with `color-status-danger`, which is already red — in a platform tracking flammable-gas cylinders, a primary "Create Order" button and a safety/leak alert reading as the same signal is a real defect, not a style question.
- **Lime Green / Aureolin yellow** fail WCAG AA contrast as button fills or text without heavy darkening, and are fatiguing across an 8-hour dispatcher shift on a screen that is stared at all day, unlike a marketing hero banner.
- **Butter cream + deep forest green** was the one pairing that is genuinely enterprise-usable as supplied — the green has real contrast headroom and reads as stable/trustworthy rather than loud.

**Decision:** `color-action-primary` (and its hover/focus-ring derivatives) moves to a new primitive scale, `forest` — a deep, deliberately blue-shifted green, distinct from `primitive.color.green` (kept, unchanged, for `color-status-success`). A new `cream` primitive and a new semantic pairing, `color-highlight-background`/`color-highlight-color` (forest + cream), covers active/selected states such as the active sidebar item — the pairing the supplied inspiration actually showed, applied to a highlight role rather than as a default surface. Full values and contrast ratios: `docs/ui/10-color-system.md` §2–3.

High-contrast mode's `color-action-primary` **stays pure blue** (`hcBlue`, unchanged) rather than switching to a high-contrast green. High-contrast mode exists specifically to serve low-vision and colour-vision-deficient users; pure blue is the better-tested, more universally distinguishable choice on the protanopia/deuteranopia (red-green) confusion axis, independent of whatever the brand hue is in light/dark mode.

**Consequences:**
- **Zero code changes outside `design-tokens/tokens.json`.** The PrimeNG preset (`primeng-preset.ts`) derives its entire palette from `var(--color-action-primary)` via `color-mix()`, and the AG Grid wrapper and every component style reference semantic/component tokens, never a hex value directly — this is the token architecture (ADR — see `04-frontend-architecture.md` §7) paying for itself exactly as intended. Verified live: light/dark/high-contrast themes, PrimeNG buttons/tabs/dialog, all correct with no component touched.
- **Blue is no longer overloaded.** It previously meant both "brand" and "info" simultaneously; it now means `color-status-info` only, which is a clearer signal, not a loss.
- **Tenant branding (D-31, `10-color-system.md` §5) is unaffected.** A tenant's own configured primary colour already overrides only `color-action-primary` and its derived states, never status/surface/text tokens — the platform default changing brand colour doesn't touch that mechanism.
- **The blue-shift in `forest` is a deliberate colour-vision-deficiency mitigation, not just an aesthetic choice** — a green with a higher blue channel sits further from the pure red/green confusion line than a yellow-leaning "grass" green would, making it more distinguishable from `color-status-danger` (red) for red-green colour-blind users even though both are nominally "green-ish" and "reddish" respectively.

**Alternatives Considered:**
- **Adopt one of the high-saturation palettes as supplied** — rejected per the Context section above; each has a concrete accessibility or semantic-collision problem for this specific product, not a subjective taste objection.
- **Use `primitive.color.green` (already existing, used for `color-status-success`) as the new brand colour too** — rejected; a brand button and a success toast in the identical hue is the same collision problem red-as-brand would have created, just with the other status colour.
- **Keep blue** — rejected; the product owner explicitly asked for a refreshed direction, and blue was never a deliberate brand choice to begin with, just Phase 1's accessible default.

---

## ADR-032: `ng-openapi-gen` for the Generated Angular API Client

**Status:** Accepted

**Context:** ADR-026 established the contract discipline — Pydantic/FastAPI generate `openapi.json`, it is committed as a build artifact, and clients generate typed code from *that* artifact, never hand-written or generated from a live server — but never named a specific generator tool for the Angular client. Phase 4 (`docs/implementation/roadmap.md`'s "generated API client" line item) closes that gap. At the time of this decision, the committed spec (`backend/openapi/openapi.json`, OpenAPI 3.1.0) describes only the two health-check endpoints — no business API surface exists yet (Phase 6+).

**Decision:** **`ng-openapi-gen`** (config: `frontend/ng-openapi-gen.json`, script: `npm run generate:api-client`), generating into `libs/shared/data-access/src/lib/generated/` (re-exported from the library's public `index.ts`, alongside the hand-written interceptors already there).

The deciding factor: `ng-openapi-gen`'s generated functions accept an injected `HttpClient` and call `http.request(...)` directly — meaning every generated call flows through the *same* Angular `HttpClient` pipeline as everything else in the app, including `correlationIdInterceptor` and `problemDetailsInterceptor` (already registered in `app.config.ts`). A generator that ships its own `fetch`/`axios` instance (several popular ones do) would bypass both silently — a generated call would carry no correlation ID and would not translate RFC 7807 error responses the way every other call in this codebase does.

**Not wired into `app.config.ts` yet.** `provideApiConfiguration(rootUrl)` needs a real backend base URL, and this codebase currently has no established pattern for supplying one from the Angular app (no `environment.ts` files, no dev-server proxy config) — inventing one now, for a client with no consumer, would be guessing at frontend deployment architecture that hasn't been decided. That wiring belongs with whichever phase makes the first real API call (Phase 6, most likely), when there is an actual base URL (and CORS/proxy story) to configure against.

**Consequences:**
- **Regeneration is a script, not automatic.** `npm run generate:api-client` must be re-run after a backend contract change, same manual step the token pipeline (`node scripts/generate-tokens.mjs`) already requires — deliberately not wired into a pre-build hook, so a spec change is a visible, reviewable diff rather than something that silently changes on every install.
- **Generated code is committed**, matching the same philosophy ADR-026 applies to the spec itself: `libs/shared/data-access/src/lib/generated/**` is real, checked-in code (`/* DO NOT EDIT */`), excluded from ESLint and Prettier (it is not held to hand-written-code style rules) but still reviewed in diffs when it changes.
- **Currently generates almost nothing** — 3 models and 1 service function, for the two health endpoints. That is expected, not a shortfall of this decision; the tool and the wiring are proven correct now, cheaply, against a real (if small) spec, rather than deferred until a large business API surface makes a wrong tool choice expensive to unwind.

**Alternatives Considered:**
- **`@hey-api/openapi-ts`** — actively maintained, generates a modern client, but defaults to its own `fetch`-based client rather than Angular's `HttpClient`; making it interceptor-compatible would mean writing and maintaining a custom Angular `HttpClient` adapter for it. Rejected in favour of a generator that is `HttpClient`-native by default.
- **`openapi-typescript`** — generates types only, no request functions. Rejected; it would still require hand-writing every service method, which is most of the work a generator exists to remove.
- **Generating from a live running server instead of the committed spec** — rejected outright; ADR-026 already settled this, and doing otherwise here would quietly reopen a decision this ADR depends on staying closed.

---

## ADR-033: Angular `fileReplacements` for Frontend Environment Configuration (resolves ADR-032's deferral)

**Status:** Accepted

**Context:** ADR-032 generated the API client but deliberately left it unwired, since no frontend environment-config pattern existed yet and inventing one for a client with no consumer would have meant guessing at deployment architecture. That gap is now being closed directly (ahead of the phase originally expected to need it), so the generated client can be exercised end-to-end as soon as a real endpoint exists.

**Decision:** Use Angular's own `fileReplacements` mechanism (`@angular/build:application`'s `production` build configuration in `apps/dashboard/project.json`), not a runtime-fetched config file or a bespoke injection token.

- `apps/dashboard/src/environments/environment.model.ts` — the shared `Environment` interface (`production: boolean`, `apiUrl: string`), kept in its own file. It cannot live inside `environment.ts` itself: `fileReplacements` swaps the *entire contents* of `environment.ts` for `environment.prod.ts` in production builds, so a type re-exported from `environment.ts` would vanish under that swap the moment the importing file and the defining file collapsed into the same file (this was caught by a real production build failure — `TS2724` — during implementation, not anticipated up front).
- `apps/dashboard/src/environments/environment.ts` — dev default, `apiUrl: 'http://localhost:8000/api/v1'` (absolute, since the backend's local dev instance runs on its own port, not behind the Angular dev server; the backend's `LPG_CORS_ORIGINS` dev default already allows `http://localhost:4200` for this).
- `apps/dashboard/src/environments/environment.prod.ts` — `apiUrl: '/api/v1'`, a same-origin **relative** path, not a real domain. ADR-022 leaves production hosting topology undecided; a relative path assumes the SPA and API share an origin (directly, or behind a reverse proxy routing `/api/*` to the backend) without committing to infrastructure nobody has chosen yet. Revisit when ADR-022 resolves.
- `app.config.ts` — `provideApiConfiguration(environment.apiUrl)` added to the provider list, alongside the existing `provideHttpClient`/interceptor registration, so every generated client call is configured with the right root URL per build.

**No separate frontend "uat" environment file.** The backend's DEV/UAT/PROD split (ADR-027 era work) is a *database and deployed-instance* split; it does not imply a distinct frontend build target. A frontend "uat" configuration would still point at whatever backend instance is running wherever it's deployed — there is no separate frontend artifact to build until frontend hosting per environment is actually decided. Two configurations (`development`, `production`) match what exists today; a third can be added trivially via the same `fileReplacements` mechanism if a real need appears.

**Why `fileReplacements` over a runtime-loaded `config.json`:** a build-time swap keeps the API base URL known and typed at compile time, requires no extra network round-trip before the app can make its first real call, and is the mechanism Angular ships and documents for exactly this purpose — no bespoke loader to write or maintain. The tradeoff (a rebuild is required to change the URL) is acceptable: this codebase already rebuilds per environment for other reasons (this is a monorepo with backend/frontend versioned together, not a "build once, promote the same artifact" pipeline).

**Consequences:**
- Verified both ways: `nx build dashboard --configuration=development` embeds `http://localhost:8000/api/v1` in the output bundle; `nx build dashboard --configuration=production` embeds `/api/v1` with no trace of the dev URL. Production bundle size (647.67kb) stays under the 660kb budget set in ADR-028-era work.
- `Environment`'s split into its own file is a small extra indirection future contributors need to know about — documented in the doc-comment on `environment.model.ts` itself, not just here.
- The generated API client (ADR-032) is now live end-to-end (configured, injectable, interceptor-covered) even though it still only has health-check endpoints to call — same "prove it cheaply now" reasoning ADR-032 already applied to the generator choice itself.

**Alternatives Considered:**
- **Runtime-fetched `assets/config.json`** — would allow changing the API URL without a rebuild (useful for a "build once, deploy many" pipeline). Rejected for now: this monorepo doesn't have that pipeline, and it adds an async load gate before the app can be considered configured, for a benefit this project doesn't currently need. Revisit if ADR-022's eventual hosting story turns out to need it.
- **A single environment file with runtime `window.location`-based branching** — rejected; it would make production behaviour depend on where the app happens to be loaded from rather than on an explicit, reviewable build configuration.

---

## ADR-034: SQLCipher-Encrypted Drift via `package:sqlite3`'s Build-Hook Source Selection (implements 05-mobile-architecture.md §7)

**Status:** Accepted

**Context:** Phase 5 (Flutter Application Foundations) closes the one concrete gap left in `mobile/packages/local_storage`: `05-mobile-architecture.md` §7 and ADR-006/ADR-008 already fixed the requirement — the Driver App's on-device database must be Drift/SQLite, encrypted at rest via SQLCipher — but no implementation existed, only a `LocalDatabase` interface and a `NoopLocalDatabase` placeholder with a doc comment saying, correctly, "a no-op implementation used until Drift is wired in." The sync queue and conflict resolution that also live in `05-mobile-architecture.md` §3 are explicitly **not** part of this: `local_storage`'s own doc comment scopes those to Phase 11, once the Driver App has real offline features to drive them, and this ADR does not build them — the schema added here is one foundation table, not business data.

**A real ecosystem trap surfaced during implementation, not anticipated up front:** the obvious dependency, `sqlcipher_flutter_libs`, resolves today to version `0.7.0+eol` — its own README states plainly that "starting from version 0.7.0, this package no longer does anything," because `package:sqlite3` moved from bundling native libraries via Flutter asset bundling (the `0.6.x`-era mechanism `sqlcipher_flutter_libs` patched into) to Dart's newer build-hooks system for `sqlite3` v3.x, which `drift: ^2.34.3` now requires (`sqlite3: ^3.4.0`). Downgrading to the old `sqlite3` v2.x + `sqlcipher_flutter_libs` v0.6.x combination to dodge this was considered and rejected — it would mean pinning `drift` itself to a stale major version, trading one ecosystem risk for a worse one (an unmaintained core dependency).

**Decision:** Use `package:sqlite3`'s build-hook `source: sqlcipher` selection instead — declared as a `hooks.user_defines` block in **both** `local_storage/pubspec.yaml` (so the package's own tests exercise it) and `driver_app/pubspec.yaml` (hooks resolve against the root package of whatever is actually being built, so the app declaring it is not optional):

```yaml
hooks:
  user_defines:
    sqlite3:
      source: sqlcipher
```

`DriftLocalDatabase` (`local_storage/lib/src/drift_local_database.dart`) wraps a Drift `NativeDatabase.createInBackground`, setting `PRAGMA key = "x'<hex>'"` in the `setup` callback. The 256-bit key is generated once with `Random.secure()` and held in platform secure storage (Keychain/Keystore) via `flutter_secure_storage` — never written to disk in plaintext, never sent to the server. `loadEncryptionKey` and `resolveFile` are injectable constructor parameters (defaulting to secure storage and `path_provider`'s app-support directory respectively), specifically so unit tests exercise the real SQLCipher-encrypted file on a real temp directory without touching a platform channel.

**Verified, not assumed** — four tests in `local_storage/test/drift_local_database_test.dart` prove the encryption is real, not just configured:
1. Open/write/read/close with a key round-trips correctly.
2. Data persists correctly across a close-and-reopen with the same key.
3. **The file on disk does not start with SQLite's plaintext magic header** (`"SQLite format 3 "`) and does not contain the inserted plaintext value anywhere in its raw bytes — the actual proof of encryption at rest, not just that a passphrase was supplied somewhere.
4. **Opening the same file with the wrong key fails** — surfaced a genuine SQLCipher HMAC page-decryption failure (`hmac check failed for pgno=1`), the real cryptographic signal, not a mocked one.

**A real bug found and fixed along the way:** the first version of `open()` let a failed sanity-check query (`SELECT 1`, used to fail loudly on a bad key rather than lazily on some unrelated later call) leave the `NativeDatabase.createInBackground` background isolate running, orphaned, still holding its file handle open — the wrong-key test above kept failing its cleanup step until this was fixed by explicitly closing the executor on that failure path before rethrowing. Left unfixed, a wrong/corrupted key on a real device would have leaked an isolate and a file lock on every failed unlock attempt, not just in tests.

**Consequences:**
- **The generated Drift code (`app_database.g.dart`) is committed**, not gitignored — a `.gitignore` exception was added specifically for it. `.github/workflows/mobile-ci.yml` has no `build_runner` step; without committing the generated file, a fresh checkout wouldn't compile at all. This matches the same "generated code is committed" philosophy ADR-026/ADR-032 already apply on the backend (OpenAPI spec) and frontend (Angular API client) — not a new precedent, an extension of an existing one.
- Verified locally (Windows, `flutter test`) for `local_storage` and `driver_app` (wired via a Riverpod provider, opened in `main()` before the first frame — see `driver_app/lib/main.dart`). **Not yet verified on the `ubuntu-latest` CI runner** (`.github/workflows/mobile-ci.yml`) — the hooks mechanism worked locally without any experimental flag being explicitly enabled, but Linux is a different platform for the underlying binary the hook downloads; the next CI run of this change is the actual confirmation, and this line should be removed once it goes green.
- The Customer App does **not** get `DriftLocalDatabase` — per ADR-008, it uses simple cache-and-refresh, not offline-first, and has no `local_storage` dependency to begin with.
- `SchemaMetadata`, the one table added, is a foundation table only (a key/value pair), not a preview of the real Phase 11 schema — deliberately, to keep this phase infrastructure-only, matching how Phase 2 built one illustrative repository rather than real business tables.

**Alternatives Considered:**
- **Pin `sqlite3` to v2.x + `sqlcipher_flutter_libs` v0.6.x** — rejected: forces pinning `drift` to a stale major version too, and the old Flutter-asset-bundling mechanism is exactly what the ecosystem has moved away from.
- **`source: sqlite3mc`** (SQLite3MultipleCiphers) instead of `source: sqlcipher` — a real, more permissively-licensed alternative the same hook supports, and one that even offers an SQLCipher-compatible cipher mode. Rejected only to keep fidelity with `05-mobile-architecture.md` §7's explicit wording ("SQLCipher"); worth reconsidering if SQLCipher's licensing (BSD with a commercial option; the bundled build links OpenSSL) ever becomes a real constraint.
- **Full Dart native-assets/hooks experimental flag path** (`flutter config --enable-native-assets`, custom source builds) — unnecessary; the pre-built `source: sqlcipher` binaries the hook downloads already cover this project's target platforms without any custom compilation.

---

## ADR-035: JWT (RS256, `pyjwt[crypto]`) and Argon2id for Phase 6 Authentication, with SECURITY DEFINER Functions Resolving Tenant Before Auth

**Status:** Accepted

**Context:** Phase 6 replaces Phase 2's interim `HeaderTenantResolver` (never a security boundary, never wired to a reachable endpoint) with real authentication. `17-api-security.md` §1 had left the JWT library as an open "python-jose or PyJWT-equivalent" choice; password hashing wasn't named at all. A harder problem than picking libraries turned out to be architectural: this platform's tenant isolation is PostgreSQL RLS (ADR-017), enforced even against the table owner via `FORCE ROW LEVEL SECURITY`. Login has to look up a user **by email or phone, before any tenant context exists to scope the query by** — a chicken-and-egg problem RLS creates by design.

**Decision — libraries:** `pyjwt[crypto]` (RS256, asymmetric — private key held only by the auth-issuing service) for JWT signing; `argon2-cffi` (Argon2id) for password hashing, cost parameters configurable via `Settings`, not hardcoded. `Sha256TokenHasher` (stdlib, not Argon2) hashes refresh/reset tokens specifically — they're already 256-bit random values, so a fast hash is correct and Argon2 there would only burn CPU with no security benefit.

**Decision — the login lookup problem:** narrowly-scoped **`SECURITY DEFINER`** PostgreSQL functions, one per unique-key-based operation (`auth_find_user_by_email`, `auth_find_user_by_phone`, plus one each for the credential-mutation paths login/refresh/reset actually need — recording a login, rotating a password hash). Each function is owned by the migration/admin role, has `SET search_path` pinned (preventing search-path hijacking), and has `EXECUTE` **explicitly revoked from `PUBLIC`** before being granted only to `lpg_app`/`lpg_app_uat` — PostgreSQL grants `EXECUTE` to `PUBLIC` by default on a new function, which would otherwise let any future role bypass RLS through it. Application code never runs as a role with `BYPASSRLS`; the function itself is the one deliberate, narrowly-scoped seam, not a general escape hatch.

**A non-obvious PostgreSQL behavior this decision depends on, verified directly (`docker exec psql`) before relying on it in code:** `SELECT * FROM function_returning_composite()` always returns exactly one row — an all-`NULL` row on no match, never zero rows. Every repository method built on these functions checks for `NULL`, not for an empty result set.

**Consequences:**
- **Identity use cases (`login.py`, `otp_verify.py`, `refresh_token.py`, `logout.py`, `password_reset.py`) deliberately do not use `UnitOfWork`** — each repository write self-commits via one `SECURITY DEFINER` call, and none of these flows have the multi-aggregate atomicity requirement BR-29's delivery-confirmation example describes. This is a documented divergence from Phase 2's `RenameTenantUseCase` precedent, not an oversight.
- Refresh-token rotation follows the reuse-detection shape `IdempotencyService` already established: presenting an already-rotated token triggers `revoke_all_for_user` — full session revocation, not just rejection of the one reused token.
- Live (non-claims) permission re-checks are reserved for four high-sensitivity actions (`reconciliation:approve`, `credit_notes:approve`, `orders:cancel_approve`, any `super_admin` cross-tenant action) — every other authorization decision trusts the JWT `scope` claim, matching `17-api-security.md` §4's stated "fast, no-database-round-trip" intent.
- **A critical, previously-latent FastAPI bug was found and fixed while building this**, unrelated to auth specifically but discovered only because Phase 6 finally exercised the affected code path end-to-end: `from __future__ import annotations` combined with `TYPE_CHECKING`-only imports of a type referenced inside `Annotated[X, Depends(...)]` breaks `typing.get_type_hints()` for the **whole** function's signature — FastAPI silently falls back to treating every parameter as a required query field (a 422 "Field required" on every dependency, with nothing pointing at the actual cause). Found via a genuine end-to-end HTTP smoke test, not a mocked one. Fixed in every affected router/dependency module (`api/v1/routers/auth.py`, `api/v1/dependencies/identity.py`, `dependencies/tenant.py`) and proactively in `dependencies/unit_of_work.py`, which had the identical latent bug since Phase 2, just never triggered because no router had used it yet. A scoped `ruff` per-file-ignore for `TC001`/`TC002`/`TC003` in these two directories exists specifically so the linter's own "move this behind `TYPE_CHECKING`" suggestion can never silently reintroduce this.

**Alternatives Considered:**
- **`python-jose`** — rejected in favor of `pyjwt[crypto]`, already a transitive dependency via `redis`, actively maintained, and the simpler API for this project's single-issuer RS256 use case.
- **A superuser or `BYPASSRLS` role for the login lookup** — rejected outright: defeats the entire RLS tenant-isolation model (ADR-017) for the sake of one query, and every future query run as that role would inherit the same blanket bypass.
- **Resolving tenant from a subdomain/header before login, then scoping the lookup normally** — rejected for this phase: no subdomain/tenant-bootstrapping mechanism exists yet in either the Dashboard or the mobile apps (the OTP login screens' plain "Tenant ID" text field is the explicit placeholder for this), and email login is meant to work without the client already knowing its tenant.

---

## ADR-036: Shell-Bypass Routing for Unauthenticated Routes — Component-less Parent Route, Not a Route-Aware Shell

**Status:** Accepted

**Context:** `app.html` unconditionally wrapped every route in `<lpg-app-shell>` (`04-frontend-architecture.md`'s "app-agnostic, data-driven" shell design) — correct until Phase 6 needed a route, `/login`, that must render **without** the sidebar/top-bar chrome, and without requiring a session to reach it at all.

**Decision:** `app.html` becomes a bare `<router-outlet />`. A new component-less parent route, `ShellLayout` (`apps/dashboard/src/app/shell/shell-layout.ts`), hosts what `app.html` used to — `<lpg-app-shell [navGroups]="navGroups"><router-outlet /></lpg-app-shell>` — and every existing route becomes its child, gated by a new `authGuard`. `/login` (and its `forgot-password`/`reset-password` siblings, `libs/auth/feature-login`) is declared as a **sibling** route outside `ShellLayout`, and declared **first** in `app.routes.ts`'s route array — Angular's router tries top-level routes in declaration order, and `ShellLayout`'s own catch-all child route (`**` → `NotFound`) would otherwise swallow `/login` before the dedicated sibling route ever got a chance to match, since `ShellLayout`'s parent path (`''`) consumes zero segments as a prefix match.

**Consequences:**
- `AppShellComponent` itself needed **zero changes** — it stays exactly as data-driven and route-agnostic as `04-frontend-architecture.md` already specified; the routing restructure is what changed, not the shell.
- The four shell-chrome tests (skip link, landmarks, theme trigger) that used to target `App` directly now target `ShellLayout` in isolation (`shell/shell-layout.spec.ts`) — `App`'s own spec shrinks to a one-line "renders a bare router outlet" smoke test plus route-structure assertions.
- `authGuard` (`libs/shared/data-access/src/lib/auth.guard.ts`) is the one new thing every existing (and future) route under `ShellLayout` picks up automatically, by virtue of being nested under it — no per-route `canActivate` needed beyond the one on `ShellLayout`'s own route config.

**Alternatives Considered:**
- **Make `AppShellComponent` itself route-aware** (e.g. an `@Input() showChrome` toggled by a route data flag) — rejected: breaks the shell's documented app-agnostic design goal (ADR-018's stated intent of the shell library eventually hosting a second Angular app), and pushes routing knowledge into a `type:ui` library that has no business knowing about routes at all.
- **A `NoShellLayout` no-op wrapper component instead of a bare `app.html`** — considered for symmetry with `ShellLayout`, rejected as unnecessary indirection; a plain `<router-outlet />` at the root needs no wrapping component of its own.

---

## ADR-037: Hand-Written Flutter `api_client` for Phase 6, Deferring Spec-Generation

**Status:** Accepted — explicit revisit trigger set

**Context:** ADR-026/ADR-032 established "generated is the contract" for the Angular Dashboard (`ng-openapi-gen` against the committed OpenAPI spec). Phase 6 needs an equivalent HTTP client for the Flutter apps' ~8 `/auth/*` endpoints, and no Dart/Flutter OpenAPI-generator tooling was evaluated or selected — doing that evaluation for eight endpoints would be disproportionate effort against the actual surface area being covered.

**Decision:** A hand-written, thin `dio`-based wrapper (`mobile/packages/api_client`) — `ApiClient` owns the configured `Dio` instance and a bearer-attach-plus-one-silent-refresh-and-retry interceptor (the mobile counterpart of the Dashboard's `authInterceptor`), and `AuthApi` hand-writes one method per `/auth/*` route, each returning `core`'s `Result<T>` rather than throwing. Request/response shapes (`TokenPair`, `Principal`) are plain hand-written classes mirroring the backend's Pydantic schemas field-for-field, not generated from the OpenAPI spec.

**Consequences:**
- **This ADR is its own revisit trigger**: once a business-domain phase (Customer, Order, Delivery) adds a comparably wide endpoint surface to what the mobile apps consume, re-evaluate Dart/Flutter OpenAPI-generator tooling the way `ng-openapi-gen` was evaluated for Angular — this is a temporary, phase-scoped divergence from ADR-026/032's philosophy, not a reversal of it.
- `ApiClient`'s `getAccessToken`/`refreshAccessToken`/`onSessionExpired` are constructor-injected closures rather than a direct dependency on `auth`'s `TokenStorage`/`AuthRepository` — `auth` depends on `api_client`, never the reverse; `mobile/apps/*/lib/main.dart` is where the two are wired together.
- A real Dio-specific behavior had to be designed around, not just discovered: `dio.fetch()` on retry re-runs the **entire** interceptor chain, including `onRequest` — unlike the Dashboard's RxJS interceptor, where `next()` continues only the remaining chain from the interceptor's own position. `refreshAccessToken`'s implementation must persist the new token to the same store `getAccessToken` reads from **before** returning it, or the retry silently reattaches the stale token. Documented inline in `ApiClient`'s `onError` handler and exercised directly in `api_client_test.dart`.

**Alternatives Considered:**
- **`openapi_generator` (Dart/Flutter OpenAPI generator)** — rejected for this phase only, not permanently: the tooling evaluation and generator-output review it would need isn't justified for eight endpoints; revisit per the trigger above.
- **A single monolithic `AuthService` class combining HTTP calls, token storage, and Riverpod state** — rejected in favor of the three-package/three-layer split (`api_client` → `auth`'s `AuthRepository` → `auth`'s `AuthController`), matching this codebase's existing preference for testable layers over one convenient class (mirrors the backend's application/infrastructure separation).

---

## ADR-038: `ComplianceDocument` as a Standalone Aggregate, Not a Driver/Vehicle Child Entity

**Status:** Accepted

**Context:** The Driver & Vehicle Compliance Pack (`docs/research/feature-gap-analysis.md` D24 · `planning/features/20-regulatory-compliance`) needed to model statutory documents — driving licence, DL hazmat endorsement, TREM card, driver training certificate for a driver; RC, insurance, fitness, PUC, PESO transport licence for a vehicle. Both owner kinds need identical behavior: add, replace (renewal resets verification to pending), verify/reject, list, and a tenant-wide "expiring/expired" query feeding both the dashboard's Expiry filter and the nightly notification cron. Modelling this as a child entity nested inside `Driver` and again inside `Vehicle` would mean two near-duplicate collections, two sets of child-mutation methods on two otherwise-unrelated aggregates, and two repository code paths for what is, behaviourally, one concept with a two-value discriminator.

**Decision:** `ComplianceDocument` is its own `AggregateRoot`, keyed by `(owner_type, owner_id)` rather than living inside `Driver`/`Vehicle`. One domain module (`domain/delivery/compliance_document.py`), one repository (`ComplianceDocumentRepository` / `SqlAlchemyComplianceDocumentRepository`), one table (`delivery.compliance_document`), one set of endpoints reused by both owner kinds (`GET/POST /drivers/{id}/documents` and `/vehicles/{id}/documents` are thin wrappers over the same use cases; `PUT/POST /compliance-documents/{id}` and `GET /compliance-documents` are owner-agnostic). `doc_types_for_owner()` and `REQUIRED_DOC_TYPE_FOR_OWNER` are the only places owner-specific behaviour lives, both pure lookups with no branching duplicated elsewhere.

**Consequences:**
- Registering a driver or a vehicle is a two-step flow (upload the scan → `POST /drivers|vehicles` with the resulting `blob_ref` + required fields) rather than the document being an optional afterthought — `RegisterDriverUseCase`/`RegisterVehicleUseCase` create the owner aggregate **and** its required `ComplianceDocument` (`driving_licence` / `vehicle_rc`) in the same `UnitOfWork`, so a driver or vehicle can never exist in the system without its one mandatory compliance document already on file.
- The frontend gets one shared `lpg-compliance-documents-panel` component (`frontend/libs/shared/ui`) instead of two near-identical ones — it takes a `docTypeOptions` list and owner-scoped uploader/mutator functions as inputs, the same "endpoint-agnostic, functions as inputs" shape `lpg-document-upload` already established.
- The nightly `check_compliance_expiry` cron (Part E) and the dashboard's tenant-wide `GET /compliance-documents?expiry=` filter both query one table with one `owner_type` discriminator column, rather than needing a `UNION` (or two separate queries merged in application code) across a driver-documents table and a vehicle-documents table.
- The cost: every query that wants "this driver's documents" filters on `(owner_type='driver', owner_id=...)` instead of a natural foreign key — acceptable here since the owner-id index (`idx_delivery_compliance_document_owner`) makes that filter as cheap as a foreign-key lookup, and the alternative (two child-entity collections) would have duplicated the add/replace/verify domain logic instead of just this one composite index.

**Alternatives Considered:**
- **Child entity on `Driver`, and a second one on `Vehicle`** — rejected: doubles the domain logic (add/replace/verify) and the repository code for behaviour that is identical except for which four-vs-five-member `doc_type` set is valid, and would need a `UNION` (or two merged queries) everywhere the dashboard or the expiry cron needs a tenant-wide, owner-kind-agnostic view.
- **A generic polymorphic "attachment" table with no `doc_type` domain vocabulary** — rejected: verification lifecycle (pending → verified / pending → rejected → pending-on-replace), the no-expiry exception for a TREM card, and the "required document type per owner" rule are real domain invariants (`ComplianceDocument._validate_dates`, `REQUIRED_DOC_TYPE_FOR_OWNER`) that belong in the aggregate, not left to callers to enforce ad hoc against an untyped blob reference.

---

## ADR-039: Batch-Level Weighment Records, Not Per-Cylinder Serial Tracking

**Status:** Accepted

**Context:** The Weighment subsystem (`docs/research/feature-gap-analysis.md` R1 · `planning/features/20-regulatory-compliance`) implements the two checks MDG 2022 requires — a 10% random sample at goods receipt (cl. 1.2(iv)) and a 100% check before load-out (cl. 1.4(c)(d)). The phase's own `PLAN.md` describes this as "per-cylinder weighment records linked to the delivery," which would mean a `WeighmentRecord` referencing individual cylinder serials. No cylinder-serial identity exists yet anywhere in the system — that is subsystem 3 of this same phase ("Cylinder Identity"), the plan document's own words calling it "the deepest schema change here," and explicitly a later, separate slice of work. Weighment could not wait for it: an agency with no working scale evidence at all is itself an MDG irregularity regardless of what else is missing, making Weighment the phase's own Tier 0 (cheap effort, high consequence) priority.

**Decision:** `WeighmentRecord` (`domain/compliance/weighment_record.py`) records against `(cylinder_type_id, reference_type, reference_id)` — a goods-receipt note or a route — carrying `total_cylinders_in_batch`, `cylinders_checked`, and `underweight_cylinder_count` as counts, not a list of cylinder serials. A record answers "how many of this cylinder type were checked, out of how many in this batch, and how many failed" — the literal shape of evidence the MDG clauses ask for — without needing an identity that doesn't exist yet.

**Consequences:**
- The 100% load-out gate (ADR-040) can enforce "every cylinder type on the manifest has a passing check" by comparing `cylinders_checked == total_cylinders_in_batch` per `(cylinder_type_id, route_id)` — a count comparison, not a join against a serial-tracked inventory that doesn't exist.
- `underweight_cylinder_count` is a count, not a set of specific serials to segregate — MDG's own remedy ("segregate and return in the same truck," R1) is satisfied by the count triggering a `fail` result and downstream staff attention; today's system has no cylinder-serial reference to attach a segregation instruction to individually. Same reasoning `compute_weighment_result()` documents inline.
- The upgrade path is additive, not a redesign: once Cylinder Identity lands, a `cylinder_serial_ids: list[str] | None` column can be added to `WeighmentRecord` (nullable, so every record made before that migration stays valid exactly as recorded) without touching `total_cylinders_in_batch`/`cylinders_checked`/`underweight_cylinder_count`, the load-out gate's comparison, or any endpoint contract already shipped.
- The cost accepted now: a `WeighmentRecord` cannot answer "was cylinder serial X specifically checked" — only "N of this type were checked in this batch, M failed." Acceptable because no other part of the system can answer that question yet either; per-cylinder audit granularity is a real future improvement, not a regression from an existing capability.

**Alternatives Considered:**
- **Defer Weighment until Cylinder Identity ships, then build both together** — rejected: makes the phase's own highest-priority, cheapest item wait on its own hardest item for no domain reason: the MDG checks this implements don't require per-serial identity to be evidenced correctly.
- **Add a placeholder `cylinder_serial_ids` column now, populated with synthetic IDs** — rejected: synthetic identity is worse than no identity — it would look queryable and traceable without being either, and would need its own migration to unwind once real cylinder serials exist.

---

## ADR-040: Weighment Load-Out Gate as Tenant-Opt-In Configuration, Not Unconditional

**Status:** Accepted

**Context:** MDG 2022 cl. 1.4(c)(d) requires 100% of cylinders checked before dispatch — a real, hard requirement, not a soft default. The natural implementation wires this straight into `LoadVehicleForRouteUseCase`'s `planned → loaded` transition, raising `WeighmentCheckRequiredError` (409) when a manifest cylinder type has no passing `load_out_full_check` record for the route. Wiring it in unconditionally, however, was verified — not assumed — to break production: running the full backend test suite (not just the new Weighment unit tests) after that first wiring showed 3 pre-existing integration tests failing where they previously passed (`test_order_endpoints_smoke.py` ×2, `test_route_endpoints_smoke.py` ×1), each now getting a 409 on a `planned → loaded` transition that used to succeed. That is concrete proof, not speculation, that shipping the gate unconditionally would immediately block every tenant's real dispatch workflow on deploy — no existing tenant has ever recorded a weighment, since the feature is new.

**Decision:** `LoadVehicleForRouteUseCase` resolves a `weighment_gate_enabled` `TenantConfiguration` key (default: **not set / off**) before enforcing the check — `_weighment_gate_enabled(tenant_id)` short-circuits to "allowed" whenever the flag is off, or whenever the use case wasn't constructed with both a `WeighmentRecordRepository` and a `TenantConfigurationRepository` (the same optional-dependency, backward-compatible-constructor idiom already used elsewhere in this codebase for additive preconditions). A tenant enables enforcement deliberately, once it has scales registered and staff trained on the workflow — the same "resolve from tenant configuration, default off" pattern this repo already uses for other rollout-sensitive behaviour, not a new idiom invented for this feature.

**Consequences:**
- Every existing tenant's dispatch workflow is unaffected on deploy — the 3 previously-broken integration tests pass again with the flag left at its default, verified directly rather than assumed.
- A tenant that wants the MDG requirement enforced in the software (not just followed on paper) can turn it on once ready, and 5 dedicated unit tests cover the matrix this creates: gate off + no record (allowed), gate on + no record (blocked), gate on + failing record (blocked), gate on + passing record (allowed), and no repositories wired at all (allowed, defensive default).
- The cost accepted: the software does not *force* MDG compliance for a tenant that never turns the flag on — enforcement is opt-in, matching how the rest of this rollout (and the tenant-configuration idiom generally) treats a hard regulatory requirement that the software can evidence but not compel a paper-only agency to adopt on a specific date. This was surfaced to and decided by the user directly, not assumed unilaterally, once the test failures made the alternative's real-world cost concrete rather than theoretical.

**Alternatives Considered:**
- **Ship the gate unconditionally, fix the 3 broken tests to route around it** — rejected: the tests weren't wrong, they were the first real evidence the change breaks production dispatch for every tenant with zero weighment history; "fixing" them would have hidden that fact rather than resolved it.
- **Keep the gate's code but never wire it into the use case's DI** — rejected: would ship dead code with no path to ever actually enforce the MDG requirement without a further release, for no benefit over a config flag that's off by default and equally safe.

---

## ADR-041: TDT Star Rating as a `domain/compliance` Module, with a Two-Pass Repository Query for Cross-Quarter Correctness

**Status:** Accepted

**Context:** TDT (Targeted Delivery Time) — the OMC's quarterly delivery-turnaround rating, booking date → delivery date, 5★ down to 1★, fines scaling on repeat sub-threshold quarters (`planning/features/20-regulatory-compliance/PLAN.md` §2) — is "fully computable from data already in `orders.order_status_history`," confirmed directly against the live schema: `OrderStatusHistoryModel` already records every `to_status` transition with a timestamp, append-only, and the order state machine already has real `booked`/`delivered` statuses. Two placement questions needed resolving before any code: which bounded context owns the domain logic, and how to query `order_status_history` for a quarter without corrupting exactly the slow-delivery cases the feature exists to catch.

**Decision (placement):** `domain/compliance/tdt_rating.py`, sibling to `weighment_record.py`, not `application/reporting`. `application/reporting`'s existing queries (`get_driver_performance.py` et al.) are one-line passthroughs to a nightly-refreshed materialized view — zero domain logic, nothing unit-testable without a database. TDT needs real domain logic (banding a day-count into a star against tenant-configured thresholds, a fine-percent lookup) with a named future-change risk — the MDG-edition question — pulled into free functions (`compute_star_for_order`, `compute_quarterly_rating`, `compute_fine_percent`) specifically so a future edition changing a threshold is a `TenantConfiguration` value change (no code change), and a future edition changing the *banding rule itself* is a one-function change, exactly `compute_weighment_result()`'s documented reasoning (ADR-039's own sibling module). TDT also needs a **live in-quarter projection**, which a nightly-stale materialized view cannot serve — the new `TdtRatingRepository` queries `order_status_history` directly instead, scoped to the current quarter, a small bounded slice.

Every band threshold and fine percentage is tenant-configured, MDG-edition-stamped reference data (`TenantConfiguration` keys `tdt_star_rating_bands`/`tdt_fine_schedule`, each embedding its own `mdg_edition` string) — never a hardcoded constant, since which MDG edition applies (2022 vs. an unconfirmed later revision) is a genuine open question this codebase cannot resolve by reading code (`PLAN.md`'s own open-questions list, item 1). Both keys resolve as of the *quarter's end date*, not "now," via `GetEffectiveTenantConfigurationQuery`'s existing `at` parameter — so a closed quarter's published rating stays reproducible even if the tenant edits its band config afterward; the live projection resolves "now" within the still-open quarter under the same rule, not a special case.

**Decision (query correctness):** `order_status_history` has **no `tenant_id` column and no RLS of its own** — confirmed via migration `7c3f1a9e2b4d`'s own comment ("scoped transitively through orders.order via FK"), the same precedent `inventory.inventory_transaction` already established. Every TDT query joins through the RLS-protected `orders.order` table for tenant isolation, verified by a dedicated cross-tenant-leak test (`TestTdtRatingCrossTenantIsolation`), not left to implicit RLS-suite coverage.

A single filtered query — `WHERE changed_at BETWEEN quarter_start AND quarter_end` applied before aggregating each order's `booked`/`delivered` timestamps — would silently drop a `booked` transition that falls in an *earlier* quarter than its matching `delivered` transition, corrupting exactly the slow-delivery cases this feature exists to catch (an order booked in month 1 of a quarter but delivered after month-end would be miscounted, or its true multi-quarter delay hidden). `SqlAlchemyTdtRatingRepository.get_fulfillment_records` instead runs two passes: a subquery finds every order with a `delivered` transition inside the requested window, then an *unfiltered* aggregation recovers each such order's true `booked_at` from its entire history, not just the rows inside the window. Regression-tested directly (`test_an_order_booked_in_a_prior_quarter_still_counts_its_true_gap`).

**Consequences:**
- The domain module is fully unit-testable with zero database (21 tests, `test_domain_tdt_rating.py`), and the two use cases (`GetQuarterlyTdtRatingUseCase`, `GetLiveTdtProjectionUseCase`) share one code path — the live projection is the quarterly use case called with `current_quarter_bounds(today)` instead of caller-supplied bounds, not a duplicated implementation.
- `_aggregate_overall_stars` (simple arithmetic mean of per-order stars, rounded and clamped 1-5) and the fine-schedule "which quarters count as low" determination are explicitly flagged in their own docstrings as **unconfirmed** against the actual MDG clause text — isolated as their own functions for exactly the same one-function-change reason as every other rule in this module, not because the formula is settled.
- The frontend's generic "Set a configuration value" single-line input (Tenant Config page) cannot reasonably edit either key's array-of-objects shape, so a dedicated structured sub-form (`compliance/feature-tdt-rating`) was built instead, reached via a link from that page rather than a new top-level nav entry — the same "don't force a generic editor onto structured data" reasoning, applied on the frontend.
- The cost accepted: TDT rating cannot be computed for an order that was cancelled or never delivered within the queried window — `HAVING delivered_at IS NOT NULL` (the same "delivered/undelivered" boundary Weighment's own load-out gate already draws) excludes them from this pass entirely, an explicit open policy question (below), not a silent assumption.

**Alternatives Considered:**
- **`application/reporting`, alongside `get_driver_performance.py`** — rejected: that module's queries are deliberately dumb passthroughs to a nightly materialized view; TDT needs real domain logic and a live (not nightly-stale) projection, both of which that pattern cannot serve without becoming a different pattern in the same file.
- **Filter `order_status_history` by the quarter window before aggregating booked/delivered per order** — rejected after being caught during design review, before it ever reached a test failure: it silently drops or corrupts exactly the slow-delivery, cross-quarter cases the feature exists to catch. The two-pass design fixes this and is covered by a dedicated regression test.
- **Hardcode MDG 2022's day-thresholds as constants, ship the tenant-config keys later** — rejected: the applicable edition is explicitly unconfirmed (`PLAN.md` open question 1); hardcoding a guess would bake in exactly the assumption this module's own docstrings warn against, for a feature whose only purpose is a fine calculation a tenant might be legally on the hook for.

---

## ADR-042: `CylinderUnit` as a New `compliance` Aggregate, Not an Extension of `InventoryLocation`

**Status:** Accepted

**Context:** Cylinder Identity (`planning/features/20-regulatory-compliance/PLAN.md` §3, its own words: "the deepest schema change here") needed to model individual, serially-identified cylinders — today, `InventoryLocation` (`domain/inventory/inventory_location.py`) tracks cylinders **only** as bulk counts by `(cylinder_type_id, status)`, confirmed directly: zero per-serial identity exists anywhere in this codebase. That gap makes two regulatory requirements structurally impossible to evidence: Rule 26, Gas Cylinders Rules 2016 (a cylinder may not be charged/filled while its periodical retest is due) and MDG 2022 cl. 1.4(b) (a due-for-test cylinder must be segregated and returned to the bottling plant, not filled or delivered) — `docs/research/feature-gap-analysis.md` R3, D1. **The exact statutory retest interval is not known** — Rule 35(1) defers to IS 15975, which prior research never retrieved (§7, item 2); the commonly-quoted "5 years" is US DOT/49 CFR, not Indian LPG cylinders.

**Decision (placement):** `domain/compliance/cylinder_unit.py`, sibling to `scale.py` and `weighment_record.py`, not `domain/inventory`. Structurally, `CylinderUnit` is the closest analog to `Scale` — identity (serial, cylinder type) and a compliance-relevant date (`test_due_date`) live on **one** aggregate, the same way `Scale` holds `asset_tag` and `certificate_expiry_date` together rather than the `ComplianceDocument`-style split (a driver/vehicle's licence document is a separable, swappable attachment; a cylinder's own retest due date is intrinsic to the unit, not swappable). This mirrors ADR-038/039's own reasoning for keeping a compliance-specific serialized-asset concept out of the bounded context it's physically adjacent to but conceptually distinct from — `CylinderUnit` references `tenant.cylinder_type` and a `(custody_type, custody_ref_id)` polymorphic location (matching `WeighmentRecord`'s own no-FK precedent, extended to four custody kinds — `warehouse`/`vehicle`/`customer`/`bottling_plant` — since a unit can sit at a customer's premises, which `InventoryLocation` cannot model at all) without importing or mutating `InventoryLocation` itself.

**Decision (scope):** a narrow, additive slice — matching every prior Phase 20 slice's own restraint (D24, Weighment, TDT rating all shipped this way). `CylinderUnit` is a new, independent registry; it does not touch `RecordGoodsReceiptUseCase`, `LoadTransferUseCase`, `DeliverOrderUseCase`, `LoadVehicleForRouteUseCase`, or reconciliation — all confirmed unchanged. Wiring per-unit custody into those bulk flows (so every delivery captures exactly which serial a customer received) needs a serial-carrying load manifest, which doesn't exist today (`LoadVehicleLine`/`LoadedLine` carry only `(cylinder_type_id, quantity)`) — a materially larger integration, deferred to a future slice, not attempted here. This plan's real regulatory teeth is instead the unit-level `receive()` command: an **application-layer** 409 (`CylinderDueForStatutoryTestError`), checked by `ReceiveCylinderUnitUseCase` itself before the domain command runs — matching `LoadVehicleForRouteUseCase`'s own precedent for an MDG-rule block (application-layer check, `ConflictError`, 409) rather than `Scale`/`InventoryLocation`'s domain-invariant pattern (422), since a due-for-test cylinder is a *valid request that conflicts with current state*, not a malformed one.

**Consequences:**
- `CylinderUnit`'s condition-status transition graph (`_CONDITION_TRANSITIONS`) is a deliberate **fork**, not an import, of `InventoryLocation`'s own private `_STATUS_TRANSITIONS` — that graph encodes bulk-*balance* semantics specifically (its own docstring explains `filled⇄empty` is absent there because "a different physical unit leaving to the customer" doesn't apply to a bulk counter the same way). A single serialized unit's graph legitimately differs: `filled → empty` is modelled (a unit really is delivered, later returned, as the same cylinder), and `repair → empty` (not `repair → filled`) — a repaired unit re-enters the fillable pool empty and must go through the same Rule-26-gated `receive()` as any other empty unit, not implicitly re-charged. `CYLINDER_STATUSES` itself (the public value vocabulary) **is** imported, so the two graphs can never drift on what a valid status even is, only on which moves are legal.
- `is_due_for_test()` treats a unit with no `test_due_date` on file (never tested) as **not** due — a deliberate, documented policy choice, not a researched answer, so the registry stays usable for onboarding existing bulk stock without requiring a first test before every unit can even be registered. A real gap against Rule 26's intent, carried forward as an open question, not silently resolved.
- `retire()` is a distinct, permanent `is_retired` flag, not an overload of `condition_status='scrap'` — a scrapped-but-tracked unit and a retired-from-the-registry unit are different things, and Rule 27's lifetime-record requirement means a retired unit's row must stay individually queryable (confirmed live: it drops out of the default listing but `GET /cylinder-units/{id}` still returns it).
- `WeighmentRecord.cylinder_serial_ids` — already anticipated by ADR-039 as a future column once Cylinder Identity lands — is **not** added by this slice; a natural next step, not built now.
- The cost accepted: no route-level load-out hard gate exists yet for due-for-test units (the manifest gap above) — a tenant relying solely on route loading, never on the unit-level `receive()` flow, gets no automatic block. The registry's due-status filter (`due_soon`/`overdue`) is a manual worklist for this gap today, not a substitute for the future gate.

**Alternatives Considered:**
- **Extend `InventoryLocation` with a per-unit serial list** — rejected: conflates the bulk-balance model with per-unit identity, the exact reason ADR-039 gave for keeping Weighment batch-level rather than per-serial in the first place.
- **A generic polymorphic "asset" table spanning scales, cylinders, and future serialized things** — rejected, same reasoning ADR-038 gave against a generic "attachment" table: real domain invariants (the condition-transition graph, the custody-consistency check, the Rule-26 gate) belong on a typed aggregate, not left to callers to enforce ad hoc against an untyped blob.
- **A route-level load-out hard gate now, alongside the unit-level one** — rejected: bulk load manifests don't carry serials yet, so a route-level block would have to key off *some* units being tracked while most bulk stock isn't — an ambiguous, likely-surprising trigger condition, the same category of risk ADR-040 found the hard way with Weighment's own unconditional gate. Deferred until a real serial manifest exists.

---

## ADR-043: Delivery Authentication Code as an Optional, Non-Gating POD Field — No Domain-Layer Change

**Status:** Accepted

**Context:** Delivery Authentication Code (`planning/features/20-regulatory-compliance/PLAN.md` §4) — the OMC issues its own separate 6-digit code to the consumer's mobile at a large and growing share of deliveries (`docs/research/feature-gap-analysis.md` R13, coverage 53%→~90%), explicitly distinct from this platform's own internal delivery OTP, which already exists and already gates `out_for_delivery → delivered` (`OtpStore.verify()`, checked in `DeliverOrderUseCase.execute()` before `order.deliver()` runs). Unlike every other Phase 20 slice (D24, Weighment, TDT rating, Cylinder Identity — each a new, independent, additive registry), this one **modifies an existing, working, production flow**: `DeliverOrderUseCase`, the `orders.proof_of_delivery` table, and both delivery-capture UIs (Angular dashboard, Flutter driver app — the latter confirmed as the actual primary delivery-capture surface in production use).

**Decision (no domain change):** `Order.deliver()` (`domain/order/order.py`) takes no POD/OTP/DAC parameters at all — its own docstring states "POD completeness (OTP, signature, photo, GPS) is validated by the use case, not here." `dac_code` slots in exactly where the existing signature/photo/gps/payment/amount fields already sit: pure persistence into `ProofOfDeliveryEntry`, written *after* the state transition already succeeded. Zero domain-layer changes were needed or made.

**Decision (optional, never gates delivery):** DAC coverage is ~90%, not 100% — gating on it, the way the internal OTP gates, would incorrectly block the roughly one-in-ten deliveries that legitimately have none. `dac_code` is nullable throughout every layer (DB column, `ProofOfDeliveryEntry`, `DeliverOrderCommand`, both frontend forms) and the only validation applied is format (`^\d{6}$`, DB `CHECK` + Pydantic `pattern`) — never authenticity. This platform has no OMC portal API to check a DAC against (`PLAN.md`'s own open question elsewhere: "no public evidence of a documented distributor integration API... assume manual reconciliation"), so "validate" here is scoped explicitly to shape, not correctness.

**Decision (three stacks in lockstep, not silently):** the field is threaded through the backend, the Angular dashboard's Deliver drawer, and the Flutter driver app in the same commit sequence, because a delivery recorded from either UI must carry it the same way. The Flutter side needed particular care: `packages/sync_engine/lib/src/sync_coordinator.dart` replays a queued offline operation by `jsonDecode`-ing its stored payload and POSTing it verbatim later — the hand-built JSON map in `delivery_mutations.dart`'s `_queueDelivery` **is** the eventual HTTP body, not a re-serialization of a typed model. `dacCode` had to be added to that map explicitly, separately from the typed `ProofOfDeliverySubmission` object `_deliverInline` (the online path) constructs — missing either one would silently drop DAC for exactly one of the two paths, with no error anywhere. Both paths are covered by dedicated tests asserting the field's presence (or, when omitted, its absence — never a sent `null`) in the actual outgoing payload.

**Consequences:**
- A `dac_coverage` reporting metric was scoped out of this slice, not built. The one existing precedent for a similar percentage-style column, `cash_accuracy` on the Driver Performance report, was found on inspection to be a hardcoded `1.0` literal in `rpt.mv_driver_performance_daily`'s refresh SQL — a stub, not a real computed value — so there was no safe pattern to extend. A real `dac_coverage` aggregate means touching that materialized view's refresh SQL, a separate, higher-risk change to a used, nightly-refreshed artifact; left as an explicit, named next step.
- The dashboard's Deliver drawer turned out, while verifying this change live, to require the `driver` role's own `orders:deliver` permission — the same role that (by this codebase's own design) cannot freely browse the staff-facing order-detail page by ID. This is a pre-existing characteristic of the role/permission model, not something this slice introduced or changed; noted here only because it shaped how the frontend change was verified (a real submitted request confirmed reaching the backend with `dac_code` included, rejected only on this unrelated, pre-existing permission dimension — the full authorized round-trip is proven by the backend integration test instead).

**Alternatives Considered:**
- **Gate delivery on a present-and-valid DAC, same as the internal OTP** — rejected: would incorrectly block the ~10% of deliveries with no OMC-issued code, a regression the moment this shipped for any tenant not yet at full OMC rollout.
- **Attempt authenticity validation against an OMC system** — rejected: no such integration exists or is documented as available anywhere in this codebase's research; would be inventing a check this platform cannot actually perform.
- **Build the `dac_coverage` KPI in the same slice** — rejected: the only extension point (`cash_accuracy`) is itself unverified stub logic; conflating "ship the capture" with "fix a pre-existing reporting stub and add a new real metric on top of it" would have doubled this slice's risk for a benefit (a KPI) the roadmap ranks separately from capture itself.

---

## ADR-044: Compliance Calendar Licence Registry as Two New `ComplianceDocument` Owner Types, Not a New Aggregate

**Status:** Accepted

**Context:** `planning/features/20-regulatory-compliance/PLAN.md` §7 bundles several regulatory items in one prose paragraph: PESO Form F (explosive-storage licence, per warehouse) and insurance renewal tracking — both roadmap item #4, Tier 0 — alongside biennial safety inspection (roadmap item #22, Tier 1, its own "inspection job" domain concept per research row D13) and the 12-hour accident-notification workflow (roadmap item #23, Tier 1, R5/R18). This is the same PLAN.md tiering-vs-prose-bundling pattern found and split three times already this phase (Weighment, TDT rating — ADR-041, Cylinder Identity — ADR-042). This slice builds **only** the Tier-0 licence-expiry registry, deferring the rest.

**Decision (extend, don't duplicate):** `ComplianceDocument` (`domain/delivery/compliance_document.py`, D24/ADR-038) was already a generic aggregate keyed by `(owner_type, owner_id)`, with its repository, application use cases (Add/Replace/Verify/List), and the nightly `check_compliance_expiry` expiry cron all confirmed fully generic over `owner_type` before writing any code. Only three owner-type-specific spots needed widening: the DB `CHECK` constraint (`compliance_document_owner_type_check`, verified live via `docker exec lpg-postgres psql` before and after the migration), the domain `COMPLIANCE_OWNER_TYPES` frozenset (a binary `if/else` `doc_types_for_owner()` dispatch became a dict lookup, now exhaustive-safe for 4 owner types instead of 2), and the API schema `ComplianceOwnerType` Literal. A new aggregate would have duplicated all of the above for no behavioral difference — the same reasoning ADR-038 itself already established for driver vs. vehicle.

**Decision (owners):** `warehouse` → the existing `Warehouse` master-data aggregate (`admin.py`'s `GET/POST /admin/warehouses`), not `InventoryLocation` (a stock-ledger construct that happens to share the string `"warehouse"` as one of its `location_type` values) — `Warehouse.id` is the correct, already-listable identity for a *licence*, as opposed to a *stock position*. `tenant` → the caller's own `principal.tenant_id`, no picker needed; the aggregate still allows multiple documents/renewals over time per owner, same as any other.

**Decision (new endpoints, existing gates left alone):** four new thin wrapper endpoints (`GET`/`POST /warehouses/{id}/documents`, `GET`/`POST /tenant/documents`) mirror the existing driver/vehicle wrappers exactly, reusing the existing generic use cases verbatim — zero new application-layer code. They are gated by two new permissions, `compliance:manage`/`compliance:read`, granted only to `super_admin, agency_admin, manager` (the same role set as the existing `compliance:verify`) — these are admin-tier licences, not day-to-day operational documents like a driver's licence. The existing generic `PUT /compliance-documents/{id}` (replace) and `POST /compliance-documents/{id}/verify` endpoints are reused unchanged for the new owner types too, since neither has an owner-type check inside it; their current gates (`drivers:manage`, `compliance:verify`) were deliberately left untouched rather than narrowed, because `drivers:manage`/`drivers:read` are granted much more broadly (`dispatcher`, and `warehouse_staff`/`accountant`/`driver` respectively — confirmed via `a1b2c3d4e5f6_create_delivery_schema.py`'s role matrix) and narrowing them would have risked locking out current driver/vehicle-page callers for a benefit (tighter warehouse/tenant document permissions) achievable more narrowly by just not reusing those gates on the *new* endpoints.

**Decision (frontend reuses the panel wholesale):** the new Compliance Calendar page does not build a bespoke grid — it hosts `<lpg-compliance-documents-panel>` twice, exactly the way the driver and vehicle detail drawers already do (a warehouse picker driving one panel instance, plus a second, always-visible instance for the tenant's own documents). The panel was already fully endpoint-agnostic via its `documents`/`docTypeOptions`/`managePermission`/`uploader`/`addDocument`/`replaceDocument`/`verifyDocument` inputs, confirmed by reading it in full before deciding — this reduced the frontend slice to two new service methods plus a thin page, not a new registry component.

**Consequences:**
- `dispatcher` can technically replace or verify a warehouse/tenant compliance document without holding the new `compliance:manage`/`compliance:verify`-adjacent grant, because the shared generic replace endpoint's gate (`drivers:manage`) is broader than `compliance:manage`'s role set. This is a known, pre-existing-pattern-consistent minor looseness (the same trade the driver/vehicle endpoints already accept for each other), not a regression introduced here, and is named explicitly rather than fixed by touching a shared gate.
- Biennial safety inspection (D13), the 12-hour accident/insurance-claim workflow (R5/R18), fire NOC / trade licence (mentioned only in the broader D7 research row, not in PLAN.md §7's own text), and a `dac_coverage`-style calendar completeness KPI are all explicitly deferred, not silently dropped.

**Alternatives Considered:**
- **A new `WarehouseComplianceDocument`/`TenantComplianceDocument` aggregate** — rejected: would duplicate the repository, all four use cases, and the expiry cron's owner-iteration logic for zero behavioral difference; ADR-038 already settled this question for driver vs. vehicle and nothing about warehouse/tenant changes the answer.
- **Narrow the existing generic replace/list endpoints' gates to `compliance:manage`/`compliance:read`** — rejected: `drivers:manage`/`drivers:read` are granted far more broadly (dispatcher; warehouse_staff, accountant, driver), so narrowing would lock out current driver/vehicle-page callers who hold the broader permission but not the new, narrower one.
- **Build a bespoke Compliance Calendar grid/drawer component** — rejected: `<lpg-compliance-documents-panel>` already does everything the page needs and is proven in production on two other owner types; a bespoke component would duplicate its add/replace/verify/reject form logic for no new capability.

---

## ADR-045: AI Model Gateway as a Provider-Agnostic Tool-Calling Port, Gemini as the First Adapter, a Fixed Read-Only Tool Registry as the First Consumer

**Status:** Accepted

**Context:** The user supplied a full target architecture for an "AI-native" evolution of this platform: events tell the system what happened; AI reasons and orchestrates; tools — never raw database access — execute through existing domain services and RBAC exactly as if a human had typed the same request into the UI; existing domain events communicate the result. The user's own document's §35 "Recommended First Implementation" — confirmed as the chosen scope via `AskUserQuestion` over two alternative framings — is exactly what this slice builds: an AI Orchestrator, a Tool Registry of read-only tools, Gemini as the first provider behind a swappable abstraction, an AI audit trail, and a read-only "AI Command Center" page. Nothing in this slice mutates anything — no approval/risk engine is needed yet, because no tool can write. This is Phase 21's substrate (`21-ai-foundation`) and, narrowed hard, a safer precursor to Phase 23's A12 "Internal analytics copilot" (`23-ai-assistive-interfaces`) — not A12 itself: instead of text-to-SQL over a curated semantic layer, the model picks from a **fixed menu of vetted, pre-built tools**, which removes SQL-generation/injection risk entirely at the cost of being less open-ended.

**Decision (tool-calling port, not a plain-generation one):** `ModelGatewayPort` (`application/ai/ports.py`) has exactly one method, `run_with_tools()`, taking a `tool_executor` callback the *application layer* supplies — the adapter drives Gemini's native function-calling loop internally but never knows what a "tool" means business-wise, keeping the hexagonal boundary correct (infrastructure speaks only the wire protocol; the application layer owns what each tool actually does). No plain non-tool `generate()` method was added — YAGNI; add one only when a future feature (e.g. a deferred structured-output classifier) actually needs it. `GeminiModelGateway` (`infrastructure/ai/gemini_adapter.py`) was built against the real installed `google-genai` SDK, not guessed — its turn/role shape (append the model's own function-call turn, then a `role="user"` turn carrying the function response) was confirmed by reading the SDK's own internal automatic-function-calling reference implementation (`google.genai.chats`), not invented. `infrastructure/ai/factory.py`'s `get_model_gateway()` is the entire "provider configurable" story: it picks the adapter class from `Settings.ai_provider` (only `"gemini"` implemented; an unknown value raises rather than silently falling back), the same swap-by-config-plus-new-adapter-class shape `FileStorage`/`DocumentOcrPort` already prove for storage/OCR.

**Decision (kill switch and budget checked in the use case, never the port):** `AskAiAssistantUseCase` checks `ai_gateway_enabled` (a new `TenantConfiguration` key, default-off) and the effective daily token budget *before* the gateway is ever touched — mirrors `weighment_gate_enabled`'s check-in-the-use-case shape (ADR-040) exactly, not baked into a lower layer. Both checks, and the budget ceiling's default (`DEFAULT_AI_DAILY_TOKEN_BUDGET = 100_000`, overridable per tenant via `ai_daily_token_budget`), read through the existing `GetEffectiveTenantConfigurationUseCase` — no new resolution mechanism.

**Decision (per-tool permission filtering is the real prompt-injection defense):** each `ToolDefinition` in the static `TOOL_REGISTRY` (`application/ai/tools.py`) declares a `required_permission`; the orchestrator filters the registry against the calling principal's actual grants *before* Gemini ever sees a tool exists, and a hallucinated or out-of-grant tool-call name is rejected by the `tool_executor` closure, never executed — exactly the backend-gate-not-system-prompt-wording defense the user's own architecture document specifies. `ai:read` (new permission, granted only to `super_admin, agency_admin, manager`) gates the endpoint itself; each tool's own permission (`orders:read`, `inventory:read`, `complaints.manage` — all pre-existing) gates that specific tool's visibility, so a principal missing one still gets an answer built from whichever tools they do hold.

**Decision (three read-only tools, zero-argument, mostly thin wraps):** `get_inventory_overview` and `get_open_complaints_summary` wrap existing repository methods that had no use case of their own yet (`InventoryLocationRepository.get_balance_summary()`; `ComplaintRepository.count_complaints()` called three times, once per non-terminal status, since the repository takes one status at a time). `get_today_delivery_status` is the one genuinely new query — no existing use case answers "today's order-status counts" or "delayed" at all — narrowed to `stale_out_for_delivery_count` (orders still `out_for_delivery` from *before* today, the clearest "should have finished, didn't" signal) rather than a fuller staleness sweep across every non-terminal status. Every tool is zero-argument, removing parameter-schema/argument-validation surface entirely for this slice; parameterized tools are a natural, easy follow-up once this pattern is proven. Branch-level scoping was deliberately left out — branch-scoping for orders/routes today lives in two different *private* router functions (`order.py`'s `_resolve_scope`, `route.py`'s `_resolve_read_scope`) with no reusable application-layer helper, and inventory/complaints have no branch concept at all — so these tools are correctly tenant-wide (RLS-isolated) but not further narrowed by branch.

**Decision (append-only run ledger, no bespoke audit path):** `ai.assistant_run` (one row per `POST /ai/ask` call: question, tools used, provider/model, token/latency accounting, status) is a plain frozen entity — same "not an `AggregateRoot`" shape as `WeighmentRecord`/`ProofOfDeliveryEntry` — written via a normal repository `add()` inside a UoW, which rides `AuditRecorder`'s existing generic `before_flush` hook for a free audit trail. It deliberately does **not** store prompt/response text bodies: full prompt/response capture for evaluation is Phase 21's own later scope, and a genuine DPDP retention-policy question given complaint/order text can carry customer-identifying content — not just a schema decision to make casually.

**Consequences:**
- **A real bug was caught by live verification, not by any automated test written before it was found.** The generic Tenant Configuration "Set Value" admin form has no dedicated toggle for `ai_gateway_enabled` (a plain text-value input, same as every other scalar key) — it persists whatever string an operator types, so `config_value` can genuinely be the *string* `"false"`, not the JSON boolean `false`. A naive `bool(config_value)` reads that as truthy (`bool("false") is True` in Python — it only checks for a non-empty string), so a tenant "disabled" through the real UI was actually still answering questions. Caught during the plan's own live-verification step (set the flag to `"false"` through the real admin page, asked a question, got a real answer instead of the disabled message), fixed with a dedicated `_is_truthy_config_value()` helper (string-aware: `"false"/"0"/"no"/""` are falsy) plus a regression test asserting the literal string `"false"` disables the gateway. This class of bug is a live risk for `weighment_gate_enabled` too (same generic-form, same `bool()`-cast shape, ADR-040) — it has simply never been exercised there yet, since no dev-environment row for that key exists. Named here, not fixed there — out of scope for this slice.
- `ai_gateway_enabled`/`ai_daily_token_budget` were added to the frontend's `RECOGNIZED_CONFIG_KEYS`/`CONFIG_KEY_INFO` catalog (`tenant-configuration-page.ts`) so an admin can actually discover and set them through the existing generic page — the catalog is a curated allow-list for the "Set Value" dropdown, not dynamically sourced from the backend's own recognized-key set, and was found to already be several keys behind the backend before this slice (only 3 of roughly 10 backend-recognized keys were listed). Only this slice's own two keys were added; the pre-existing gap for other features' keys is named, not retroactively fixed.
- The Gemini model name is a moving target: the adapter was originally built against `gemini-2.0-flash` (a name that seemed current at implementation time) and only discovered to be retired — with the real current model, `gemini-3.6-flash`, named directly in the provider's own 404 response — during live verification with a real API key. `Settings.gemini_model`'s default was corrected before this shipped; a wrong model name degrades to `disabled_reason: "provider_error"` (never a raw 500), so a future rename is a config change, not an incident.
- The system prompt explicitly asks for plain text, not markdown (`_SYSTEM_PROMPT`'s own instruction) — the AI Command Center's answer is rendered as plain text, and Gemini's default `**bold**`/`### heading` markdown style read as literal asterisks and hash marks in the UI before this instruction was added; confirmed live before and after.

**Alternatives Considered:**
- **A generic `generate()` method on the port, with tool declarations as an optional parameter** — rejected: every consumer this slice has needs tools; a generation-only path with no consumer is speculative surface, added only when a real feature needs it.
- **Budget/kill-switch checks inside the Gemini adapter** — rejected: would make the check provider-specific (every future adapter would need to reimplement it) and breaks the established `weighment_gate_enabled` precedent of checking tenant configuration in the use case, not a lower layer.
- **A DB-backed, admin-configurable tool registry** — rejected for this slice: three tools, all read-only, all zero-argument, is small enough that a static, code-reviewed list is the safer and simpler choice; a dynamic registry is real added complexity (who can register a tool? what's the authorization model for *that*?) with no current requirement driving it.
- **Full Phase 21 evaluation harness (golden datasets, adversarial suite) in this slice** — rejected: this is genuinely larger, separate scope: a real evaluation pipeline needs curated test data and a defined pass/fail bar this slice has no reason to invent yet. The run ledger captures enough (tokens, latency, status, tools used) to bootstrap one later.

## ADR-046: Zero-Click Driver Auto-Assignment — Deterministic Scoring, Not an AI Tool, Opt-In Kill Switch, No New System-Principal Bypass

**Status:** Accepted

**Context:** The user asked for order-to-delivery fulfillment automation — the moment an order is confirmed, automatically assign an available driver in the right region, notify everyone, and let the order flow through with zero dispatcher clicks. Research surfaced a real tension worth deciding explicitly, not silently resolving either way: driver assignment today is entirely manual (a plain, unfiltered dropdown), and this project's own prior planning documents state the same guardrail principle three separate times — ADR-045 ("no approval/risk engine is needed *yet*, because no tool can write"), `21-ai-foundation/PLAN.md` §5 ("nothing... may take an irreversible action — no auto-cancel, no auto-credit-denial, no auto-complaint-closure"), and `23-ai-assistive-interfaces/PLAN.md`'s opening rule ("the model never decides anything that carries money, entitlement, or compliance weight... every state change goes through the existing use cases... exactly as if a human had typed it into the UI"). Shown this tension directly (quoting the above) against two more conservative alternatives — suggest-and-confirm, and hybrid auto-only-when-unambiguous — the user chose full autonomy: always zero-click, no human confirmation step. This ADR records that choice and the mitigations shipped alongside it, matching the shape every prior "opt out of the default-safe path" feature in this codebase has used (`weighment_gate_enabled`, ADR-040; `ai_gateway_enabled`, ADR-045): an explicit, default-off, per-tenant toggle — never silently defaulted to on.

**Decision (deterministic scoring, not an LLM/AI tool):** `SuggestDriverAndVehicleForOrderUseCase` (`application/delivery/auto_assignment.py`) is plain filtering and sorting — same branch as the order, `status == "active"`, no currently-open route, tie-broken by today's existing stop count — never a model call. This directly follows the same guardrail principle the user was shown before choosing full autonomy: picking the least-loaded idle driver is a data query, not a judgment call an LLM should make, and a deterministic function is testable, auditable, and carries no hallucination risk. The AI Command Center (ADR-045) is untouched by this feature — no new tool was added to `TOOL_REGISTRY`, and this use case is invoked directly by a background job, never through the model gateway.

**Decision (event-driven trigger, reusing two already-proven patterns rather than inventing a third):** `Order.confirm()` already fires `BookingConfirmed` — no new domain event was needed. A new handler (`infrastructure/events/auto_assignment_handlers.py`) enqueues a new ARQ job (`auto_assign_driver`, `infrastructure/jobs/auto_assignment_jobs.py`) with a deterministic `_job_id` (ARQ's own dedupe primitive — the same pattern `check_compliance_expiry` already uses for "a retried or overlapping trigger enqueues the job at most once"). The job itself calls the exact same `AssignOrderUseCase` a human's click already uses — no parallel mutation path was built. This mirrors the existing `bulk_cancel_orders` job's own precedent: a background job calling a real mutating use case directly, with no principal, no `require_permission` check in the call path — that pattern already existed and works in this codebase; this feature reuses it rather than building a new bypass.

**Decision (no new system-principal/RBAC concept):** research confirmed no system/service-actor concept exists anywhere in this codebase — use cases take no `principal` argument at all, only plain scalar attribution fields, and permission enforcement lives solely at the FastAPI router layer. Rather than inventing a new bypass mechanism, this feature reuses the one that already exists (background jobs calling use cases directly) and solves attribution with a fixed, well-known sentinel actor id (`AUTO_ASSIGNMENT_ACTOR_ID`, `infrastructure/jobs/auto_assignment_jobs.py`) plus a `user_display_name` of `"System (Auto-Assignment)"` threaded through `RequestTenantContext`. No migration was needed for this — confirmed directly against the models that no FK constraint exists on any attribution column (`OrderModel.changed_by`, `AuditLogModel.actor_id`), so the existing Audit Log admin page shows the sentinel actor's display name correctly with zero frontend change.

**Decision (a Postgres advisory lock closes a real, verified gap, not an assumed one):** the two-orders-one-driver race was originally expected to be caught by this codebase's existing optimistic-concurrency machinery — verified directly against every relevant model and it does not actually exist at the ORM layer (`version` is a plain, unenforced integer column; no model sets `__mapper_args__ = {"version_id_col": ...}`; no `with_for_update` exists anywhere in this codebase). `auto_assign_driver` closes this gap explicitly with `pg_advisory_xact_lock(hashtext(driver_id))`, scoped to the job's own transaction and auto-released on commit/rollback, followed by a freshness re-check before the actual assignment call. The dead `version` column itself is named as pre-existing, unrelated debt — flagged, not fixed, as part of this feature.

**Decision (the kill switch, and every failure path, favor the untouched manual flow over a stuck order):** `auto_assignment_enabled` (new `TenantConfiguration` key, default-off) is checked with `is_truthy_config_value()` — promoted out of `application/ai/use_cases.py` (ADR-045) into `application/common/config.py` now that this feature is a second real consumer of the same jsonb-string-`"false"` handling that key's own bug fix already established. Every exit path in the job — disabled tenant, order already assigned by a human, no eligible candidate, the driver taken by a concurrent job inside the advisory lock — is a logged, safe no-op that leaves the order exactly as reachable as it was before the job ran (`confirmed`, ready for the existing manual assign flow), never a crash, never a stuck or half-mutated order. The no-eligible-candidate path additionally enqueues a new `order_unassignable_staff` in-app notification (branch-scoped via the existing `EmployeeBranchStaffResolver`, the same resolution `delivery_failed_staff` already uses) — the same "ranked queue for human review" pattern this codebase already uses for diversion detection (`22-ai-operational-intelligence/PLAN.md` Slice D: "No auto-suspension, ever"), applied to this feature's own failure path rather than its happy path.

**Consequences:**
- **Auto-assignment is genuinely the exception to this codebase's own repeated guardrail principle, not an extension of it** — recorded here explicitly rather than left implicit, so a future reader understands this was a deliberate, informed choice (the user was shown the tension and chose it) and not an oversight. Every mitigation above exists specifically because this feature's default state is "acts without a human," unlike every AI-adjacent feature that came before it.
- **The Dispatch Board "Auto-assigned" badge was scoped out.** `RouteStopResponse` — what the Dispatch Board actually renders — is built via `model_validate()` at eleven separate call sites in `routers/route.py` with no shared response-building helper; adding a computed field would mean touching all eleven, a materially larger change than originally scoped. The existing Audit Log admin page already shows the sentinel actor with zero changes (verified live), so dispatchers are not actually blind to which assignments were automated — deferred, not silently dropped, and named as a candidate follow-up if a shared route-response helper is ever built for other reasons.
- **Two more gaps were found and deliberately left unfixed, named rather than silently worked around**: the dead `version`/optimistic-concurrency column (real, pre-existing, unrelated to this feature beyond motivating the advisory-lock mitigation), and the lack of a bulk driver/vehicle-availability query (`SuggestDriverAndVehicleForOrderUseCase` accepts one query per candidate driver/vehicle rather than a single bulk `LEFT JOIN` — accepted for now on the same "infrequent call, realistic branch sizes" reasoning `GetTodayDeliveryStatusUseCase` already uses, ADR-045; revisit if branch sizes grow).

**Alternatives Considered:**
- **Suggest-and-confirm (a ranked suggestion surfaces on the Dispatch Board, one click to confirm)** — the option that best matches this codebase's own stated guardrail philosophy, and the one this ADR's own Context section recommended; not chosen. The user explicitly opted for full autonomy after being shown the tradeoff.
- **Hybrid: auto-assign only when exactly one eligible candidate exists, otherwise suggest-and-confirm** — a middle ground threading between the literal request and the existing guardrail principle; also not chosen, for the same reason.
- **An LLM-driven assignment tool added to the AI Command Center's `TOOL_REGISTRY`** — rejected outright, independent of the autonomy-level question: picking a driver by branch/idleness/load is a deterministic data query, and routing it through a model would add latency, cost, and a hallucination surface for a decision that needs none of the reasoning an LLM provides.
- **A new system-principal/JWT-minting concept for the background actor** — rejected: the existing `bulk_cancel_orders` job already proves "a background job calls a mutating use case directly, no principal, attribution via a plain scalar field" works in this codebase; inventing a parallel authentication concept for one feature would be new, untested surface for no benefit the existing pattern doesn't already provide.

---

## ADR-047: A Single Global Error-Toast Interceptor Replaces Per-Component Toasting, Rather Than a Per-Request Opt-In Mechanism

**Status:** Accepted

**Context:** The user reported two related problems with a screenshot: toast detail text was nearly unreadable in dark mode, and alerts were inconsistent across the app — some mutations toasted, three real features (`order-detail`, `feature-dispatch`, `feature-inventory`) showed nothing at all on success or error beyond an inline `<p-message>` banner, and the notification bell/drawer failed completely silently (no error handler at all, an uncaught RxJS error). The user asked for a global handler, not one-off patches, and explicitly chose "Full consolidation" — one shared mechanism, migrating every existing hand-rolled call site onto it — over a smaller targeted-gap-fill alternative.

Both problems were root-caused against the live source. The contrast bug: `LpgPrimeNgPreset`'s `semantic.surface[0]` remap (used for the form-field inset-well look) collides with Aura's own Toast preset, whose `detailColor` formula is the only Aura component-preset formula in this app's actually-used severity paths that reads `{surface.0}` — every other hit across 20 Aura component presets referencing that token lands in an unused `contrast`/rare variant, confirmed by auditing all of them. The inconsistency: 27 files hand-duplicated a local `isAppError`/`errorMessageFor` pair, 18 of those also hand-rolled a `messageService.add({severity:'error',...})` call — most with a switch carrying no real cases beyond a generic `default:`, a few with genuinely feature-specific codes worth keeping (login's `INVALID_CREDENTIALS`, license activation's `LICENSE_ACTIVATION_FAILED`).

**Decision (the toast fix stays scoped to the preset, mirroring the existing `button.root.secondary` precedent):** a new `components.toast` entry in `primeng-preset.ts` overrides `detailColor` to `var(--color-text-primary)` for every severity — the narrowest fix that addresses the actual collision without touching `semantic.surface[0]` itself (which the form-field inset-well look still needs).

**Decision (the interceptor is the sole error-toaster for mutations, not a per-request-configurable one):** Angular's generated API client (`libs/shared/data-access/generated/fn/...`, wrapped by thin hand-written services) exposes no per-call `HttpContext`/options hook at the component call site — threading one through every generated function and hand-written wrapper across 20+ files was out of scope. Rather than a component-configurable interceptor (which would have required exactly that threading to avoid double-toasting), `globalErrorToastInterceptor` became the single place that auto-toasts a failed **mutating** request (POST/PUT/PATCH/DELETE only — matching the user's own "data modification, new record" framing, and avoiding turning every incidental GET failure across dozens of data-grid loads into a toast, a much bigger behavior change than asked for). Two exclusions: auth endpoints (login/refresh/otp render their error inline via `<p-message>`, a distinct existing UX choice — double-toasting would be redundant) and any 401 (`authInterceptor`'s own "Session Expired" dialog already covers it). Registered in `app.config.ts` as `[correlationId, globalErrorToast, problemDetails, auth]` — positioned so its response handling runs after `problemDetailsInterceptor`'s conversion (needs the typed `AppError`) and after `authInterceptor`'s own 401 handling has had its chance, extending the existing ordering comment there rather than replacing it.

**Decision (consolidation means centralizing specificity, not losing it):** the ~18 files' one-or-two genuinely distinct error codes (six `DUPLICATE_*` codes across cylinder units/vehicles/drivers/customers, plus the two above) were folded into one canonical `errorMessageFor` (`problem-details.ts`), replacing 18 scattered copies of the same boilerplate. Codes with no shared override fall back to the backend's own RFC 7807 `detail` text rather than a flat generic string — the existing `order-status.util.ts` precedent (2-file reuse) already did this for `RESOURCE_NOT_FOUND`; this generalizes it. `NotifyService` (`success`/`info`/`warn`/`error` over `MessageService`) is the one place every feature now reaches for a toast — replacing the per-file `MessageService.add()` calls this consolidation removed.

**Decision (a real DI bug, found live-verifying this ADR's own interceptor, not assumed away):** both `ShellLayout` and `PlatformShell` declared their own component-level `MessageService` provider, shadowing the root instance (`app.config.ts`) for their whole subtree — including their own `<p-toast>`. `NotifyService` is `providedIn: 'root'`, so it always resolves its own dependencies against the root injector regardless of which component calls it; nothing published through it would ever have reached either shell's toast. Verified live: a triggered 422 produced zero toasts until both redundant providers were removed. One shared instance across the whole app is also just the correct shape for a genuinely *global* handler, not two independently-scoped toast queues.

**Consequences:**
- The 3 previously-silent gap features (`order-detail`, `feature-dispatch`, `feature-inventory`) get error coverage automatically from the interceptor, plus an explicit `NotifyService.success(...)` call added to each one's own centralized success handler (`applyUpdate`/`refreshAfterMutation`) — existing inline `<p-message>` banners stay, complementary to the toast, not a duplicate.
- A handful of GET requests that genuinely needed error feedback (the notification drawer's user-initiated load, `manage-permissions-dialog`'s two loads, `feature-customers`' three loads) keep an explicit `NotifyService.error(...)` call, each commented with why — the interceptor's mutating-methods-only scope doesn't cover them by design. The notification bell's own background poll (`refreshUnreadCount`) deliberately stays silent-but-logged rather than toasting, to avoid nagging on transient network blips — a deliberate choice, not an oversight.
- `login-page`/`reset-password-page` were deliberately **not** migrated — their inline-banner error UX is a distinct, pre-existing choice this feature left alone.
- Two incidental, unrelated fixes surfaced and were folded in rather than left as new red gates: a pre-existing `no-empty-function` lint failure in `feature-cylinder-units.ts` (two already-silent GET handlers, untouched by this feature otherwise), and the shell `MessageService` DI bug above.

**Alternatives Considered:**
- **Per-request `HttpContext` opt-out/override tokens**, letting each of the 18 files keep fine-grained control while still routing through one interceptor — rejected: infeasible without threading a context parameter through every generated API function and hand-written service wrapper, a far larger change than the toast-consolidation task itself.
- **Targeted gap-fill only** (fix the 3 silent features and the drawer/poll, leave the 18 existing toast call sites as-is) — the smaller alternative presented to the user; not chosen. The user explicitly picked full consolidation.
- **Keep each of the 18 files' own error-toast call alongside the new interceptor**, opting into "the interceptor is a safety net only" — rejected: guaranteed double-toasting for every one of those files with no clean way to suppress it (same `HttpContext` threading problem above).

---

## ADR-048: Agency Provisioning Through a `SECURITY DEFINER` Insert Function, a Two-Step Create With Compensation, and a One-Time Setup Link Returned in the Response

**Status:** Accepted

**Context:** The Platform Console (`super_admin`) could list, suspend, reactivate, close and license agencies but had no way to *create* one. `0242df1a3871` documented why: `tenant.tenant`'s RLS policy predicates on `id = app.current_tenant_id`, which makes an INSERT impossible through any tenant-scoped connection (before a tenant exists there is no session context that could satisfy the check), so provisioning was left as a seed operation. The only creation path in the codebase was `scripts/seed_dev_user.py`, which embeds a well-known password and is dev-only — a production database had no way to get its first agency. Discovered while deploying the first production instance (DigitalOcean Droplet, 2026-09-25).

**Decision (a narrow `SECURITY DEFINER` function, the same trust boundary the Platform Console already uses for reads):** migration `d5b9e3a7f1c4` adds `tenant.tenant_provision(...)` — an INSERT of exactly one row, `EXECUTE` revoked from PUBLIC and granted only to the application role, reachable only through the `/platform/*` dependency chain (a verified, live-checked `super_admin`). This mirrors `tenant.tenant_list_all()` (`fdd3afde337c`) rather than adding an RLS `INSERT` policy for platform sessions, which would have widened what every future platform-scoped query could do to that table. `TenantRepository` gains `add()`, backed by that function; a unique-constraint hit on `uq_tenant_slug` becomes a `ConflictError` (409).

**Decision (two steps, because they cannot share a transaction, with an explicit compensation):** the tenant row goes in through the platform Unit of Work, but the first admin is created by the existing `InviteStaffUserUseCase`, whose repositories open their *own* tenant-scoped sessions (`SqlAlchemyStaffUserRepository(database, tenant_id)`). The tenant must therefore be committed first. `ProvisionTenantUseCase` orders it: validate → pre-check the admin email (globally unique) → commit the tenant → invite the admin. If the invite fails after the tenant is durable, an injected `abort_provisioning` callable closes the half-created tenant and the error is re-raised, so no admin-less shell is left active; only the (closed) slug remains. `InviteStaffUserUseCase` was reused, not copied — its body moved into `invite()`, which also returns the raw setup token; `execute()` keeps its signature.

**Decision (audit is written by hand, because the audit hook cannot see a function call):** `AuditRecorder` captures ORM changes at `before_flush`; a `SELECT tenant.tenant_provision(...)` never touches the ORM, so it would have produced no audit row. `SqlAlchemyTenantRepository.add()` therefore adds an `AuditLogModel` itself, attributed to the acting Super Admin under the existing platform sentinel tenant id (`PLATFORM_AUDIT_TENANT_ID`, migration `63c55035ebbb`). `SqlAlchemyUnitOfWork` gained a public `tenant_context` accessor for this rather than repositories reaching into a private attribute.

**Decision (the setup link is returned once in the API response):** the agency's first admin is created without a password and activated through the existing password-reset flow, but the only `EmailSender` in production is `LoggingEmailSender` (logs, sends nothing), so an emailed invite reaches no one. `POST /platform/agencies` returns `setup_path` (`/reset-password?token=…`) and its expiry; the raw token is never stored (only its hash) and is shown to the Super Admin once, who relays it. **Known consequence:** `LoggingEmailSender` also writes the invite body — including the raw token — to the server log, exactly as the existing staff-invite endpoint already does; it should be replaced by a real provider, not patched here.

**Decision (slug = future subdomain, validated as a DNS label now):** `Tenant.provision()` (domain layer, single source of truth) requires a lowercase 3–40 character DNS label (`a-z0-9`, single hyphens, no leading/trailing hyphen) and rejects reserved hostnames (`www`, `api`, `admin`, `platform`, …). The request schema mirrors the pattern for field-level 422s. The stricter format is deliberate so a later per-agency-subdomain rollout needs no data migration; subdomain routing itself (wildcard DNS, Host-header tenant resolution, on-demand TLS) is **not** part of this ADR and needs its own, since `ADR` for Phase 6 explicitly deferred it.

**Consequences:**
- A new agency's admin **cannot sign in until a license is issued and activated** (`LoginUseCase` blocks `PENDING_ACTIVATION`). That is existing, correct behaviour and is left unchanged; the Create-agency success panel links to Licenses. Issuing a license inside the same call was considered and deferred.
- No default branches, warehouses or cylinder types are seeded; the agency admin creates them through the existing admin screens.
- `pyproject.toml`'s import-linter allow-list gained one entry (`routers.platform -> repositories.identity`), justified inline: the staff-user repository is bound to a tenant id that does not exist until the request is being handled, the same reason every other platform entry is there.
- Permissions are per-user (`identity_user_permission`), materialised from the role at creation; the invite path already does this, which is why the first admin works immediately. (`scripts/bootstrap_super_admin.py` had to do it by hand and initially did not — see `infrastructure/deploy/DEPLOY.md` §7.)

**Alternatives Considered:**
- **An RLS `INSERT` policy on `tenant.tenant` for platform sessions** — rejected: widens what any platform-scoped query can do to the table, versus a function that can do exactly one thing.
- **Doing tenant + user + token in one SQL function** — rejected: moves business rules (role, token hashing, permission materialisation) into SQL, against this codebase's "logic lives in domain/application" rule, and duplicates `InviteStaffUserUseCase`.
- **Copying the invite logic into the new use case** — rejected: duplicates token/permission behaviour that must stay identical to the staff-invite path.
- **Creating the admin first, then the tenant** — rejected: `identity_user.tenant_id` needs the tenant to exist, and RLS scopes the user insert to it.
- **Returning a generated password instead of a setup link** — rejected: a chosen-once password shown in a response is a worse credential than a single-use, expiring token the admin exchanges for their own password.

---

## ADR-049: Super Admin Agency-User Recovery — Setup Links Limited to `agency_admin`, 24-Hour Single-Use Lifetime, Explicit Audit Attributed to the Target Agency

**Status:** Accepted

**Context:** ADR-048 let a Super Admin create an agency and its first admin, returning a one-time setup link. Production use on 2026-09-26 exposed the gap that design left: the link is single-use and expired after **1 hour** (`password_reset_token_ttl_seconds`), the only email sender in production is `LoggingEmailSender` (logs, delivers nothing), and there is no authenticated change-password endpoint — so an agency whose first admin missed the link, lost it, or forgot the password was **locked out with no recovery path**. A Super Admin also had no way to add a second admin.

**Decision (three Platform Console routes, one privilege):** `GET /platform/agencies/{id}/users` (metadata only), `POST /platform/agencies/{id}/admins` (add an `agency_admin`, returns a setup link) and `POST /platform/agencies/{id}/users/{user_id}/setup-link` (fresh link for an existing admin). All three use the existing live-checked `tenant:manage_platform` permission — no new permission, because they belong to the same tier as suspend/close.

**Decision (recovery is limited to `agency_admin` accounts):** other staff are recovered by their agency's admins. This keeps a Super Admin's reach to the smallest set that still un-sticks an agency, and a deactivated admin is refused rather than silently reactivated. Another agency's user is invisible through row-level security, so it is a 404 — never a hint that the id exists.

**Decision (setup links last 24 hours, still single-use):** a new `setup_link_ttl_seconds` (default 86 400) applies to every link a Super Admin issues, including Create agency (which was 1 h). A 1-hour link is unworkable when it is relayed by hand and read hours later. Ordinary forgot-password links stay at 1 hour, and the tenant-side `/admin/users` invite is unchanged. Issuing a new link **invalidates every older unused link** for that user through a new narrow `SECURITY DEFINER` function (`identity.auth_invalidate_password_reset_tokens`, migration `e7d1a3c5f9b2` — the token table is RLS-protected and is only ever reached through `auth_*` functions), so a link sent to the wrong place stops working the moment a new one exists.

**Decision (audit is written explicitly, and attributed to the target agency):** the audit hook only sees ORM changes made through a Unit of Work's own session, and the staff-user and reset-token repositories open their own sessions — these actions would leave no trace. A `PlatformAuditTrail` port (implemented by `SqlAlchemyPlatformAuditTrail`) writes `platform.agency_admin_added` / `platform.setup_link_issued` rows in the platform Unit of Work already scoped to the target agency. They are attributed to **that agency** (its own admins can see "platform staff issued a setup link for X") with the Super Admin as the actor, rather than to the platform sentinel tenant used for cross-tenant reads — transparency to the agency is part of the control. The audit details never contain a token or password (asserted by a test).

**Trust tradeoff (recorded, accepted):** the Platform Console was designed to keep the Super Admin out of agency business data (D-01). Minting an admin, or a reset link for one, is an indirect way in. It is kept because it is the only recovery path while no email provider exists; it is bounded by the three decisions above and made visible by the audit entry.

**Consequences:**
- `ConfirmPasswordResetUseCase` does not revoke a user's existing refresh tokens, so a recovered account keeps its old sessions until they expire. This predates the feature and is recorded as a known gap, not fixed here.
- The raw link is returned in an API response and `LoggingEmailSender` still writes it to the server log (as in ADR-048) until an email provider replaces it.
- `pyproject.toml`'s import-linter allow-list gained one entry (`routers.platform -> persistence.audit_trail`), justified inline like its neighbours.
- Deactivating or removing an agency user from the Platform Console is deliberately not included.

**Alternatives Considered:**
- **Recover any user, not just admins** — rejected: widens a Super Admin's reach for no recovery benefit.
- **Attribute the audit rows to the platform sentinel tenant** — rejected: the affected agency would never see the action.
- **Rely on the automatic audit hook** — impossible here (separate sessions), so a test proves the explicit entry exists.
- **Keep the 1-hour lifetime and just re-issue** — rejected: it turns every hand-off into a race.
- **Revoke a user's sessions when a link is issued** — sensible, but a behaviour change to the shared reset flow; deferred.

---


## ADR-050: Show the Login OTP in the Driver App for Testing, via the Existing Non-Production Dev Inbox and a Client-Side Opt-In

**Status:** Accepted (temporary — to be removed when an SMS/WhatsApp gateway is integrated)

**Context:** The Driver App signs in with Agency Code + phone OTP (ADR-035). No SMS provider exists yet (Phase 14), so testers could only learn the code from the API log. The product owner asked to show the current OTP on the login screen for testing, and to remove it once a gateway is integrated. The original login design and contract are unchanged.

**Decision (reuse the existing dev inbox, change nothing in the backend):** `LoggingOtpDelivery` already stores each issued code under `dev:otp-inbox:{phone}`, and `GET /api/v1/dev/otp-inbox/{phone}` reads it back. `api/app.py` registers that route only when `not settings.is_production`. After a successful `POST /auth/otp/request` the Driver App reads the code from it and shows it in a banner above the code field.

**Decision (client-side opt-in):** the app does the lookup only when `SHOW_DEV_OTP` is true, which defaults to true in debug builds and false in release builds. A release build never asks for the code, and in production the route does not exist, so a lookup there fails and no banner appears.

**Consequences:**
- The OTP endpoints, their contract and the login flow are untouched; there is no new server code to keep or remove.
- In any non-production environment (not only local) the code is already readable by anyone from the dev inbox route. This change does not widen that, but a shared staging backend should not run a debug build of the app in front of real users.
- The shared droplet may be run as UAT (`LPG_ENVIRONMENT=uat` in its `.env`; `docker-compose.prod.yml` now reads it, default `production`) so testers on real phones get the code. The backend needs no change: `uat` is an existing environment and production is the only mode that disables the route. While it is `uat`, every number's code is readable by anyone who can reach the server, so it must hold test data only and go back to `production` before real users (`infrastructure/deploy/DEPLOY.md` section 11).
- Removal is deleting `dev_otp_provider.dart`, the banner and lookup in `login_screen.dart`, and `AuthApi.fetchDevOtp`.

**Alternatives Considered:**
- **Return the code in the `/auth/otp/request` response** — rejected: it changes the documented contract and the response every environment returns.
- **Password first, then OTP** (built, then reverted on 2026-10-12) — rejected by the product owner: it departs from the original design and acceptance criteria.
- **A new backend flag and response field** — rejected: more code to remove later for no gain over the existing dev route.

---

## ADR-051: Create a Customer App Login on an Agency-Registered Customer's First OTP Sign-in

**Status:** Accepted

**Context:** Customers added on the dashboard (`RegisterCustomerUseCase`) get a `customer.customer` row but no `identity.identity_user`, and no endpoint creates or links one. Customer App sign-in (Agency Code + phone OTP, ADR-035) therefore failed with "No account is associated with this number" for every real customer; the only workaround was `backend/scripts/seed_e2e_customer.py` run against the database. The product owner chose, on 2026-10-15, that an agency-registered customer gets their login automatically on first sign-in, over a dashboard "Enable app login" action.

**Decision:** When `/auth/otp/verify` matches the code and no login exists for the phone number in the tenant, `VerifyOtpUseCase` asks a new `CustomerLoginProvisioner` port to create one. The adapter, in one transaction scoped to that tenant, loads the customer with that phone number; if `Customer.can_get_app_login` (no login yet, status `onboarding`, `pending_approval` or `active`) it creates a `customer`-role login with the customer's branch and phone, no email or password, materialises the role's permissions, and links it to the customer. Otherwise nothing is created and the existing generic `InvalidCredentialsError` is returned.

**Consequences:**
- Only a number the agency itself registered can gain a login, and only after proving possession of it with the OTP; there is still no open self-registration (`FR-CM-01`).
- The response for an unknown number is unchanged, so a probing client still cannot tell "no account" from other failures.
- User creation now has one code path, `insert_identity_user`, shared with `SqlAlchemyStaffUserRepository.add`, so permissions are always materialised.
- `/auth/otp/verify` now needs `LPG_KYC_ENCRYPTION_KEY` (to load the customer), which every non-local deployment already sets.
- No migration and no API contract change.

**Alternatives Considered:**
- **Dashboard "Enable app login" button** — rejected by the product owner: an extra staff step for every customer.
- **Keep seeding logins by script** — rejected: needs database access on the server for every tester.

---

## ADR-052: Mobile Design System — Semantic Lucide Icons, Bundled Inter, and a Shared Component Kit

**Status:** Accepted

**Context:** The Customer and Driver apps styled screens individually: raw `Icons.*`, `Colors.white`, numeric spacing and per-screen text styles, so the two apps did not look like one product and rebranding meant editing every screen. The product owner asked for a production UI overhaul on 2026-10-17 without supplying brand assets yet, while three other workstreams (payments, SMS, WhatsApp ordering) are adding screens in parallel.

**Decision:** `mobile/packages/design_system` becomes the only source of visual decisions for both apps:
- Colours, spacing, radii and type still come from the generated tokens (`design-tokens/tokens.json`); the theme adds an `LpgColors` ThemeExtension with surface roles, a hero gradient and elevation shadows, for light, dark and high contrast.
- Icons are addressed by meaning through `LpgIcons`, backed by Lucide (`lucide_icons_flutter`, ISC licence). `phosphor_flutter` was tried first and rejected: it does not compile on current Flutter (`IconData` is now `final`).
- The Inter typeface (SIL OFL) is bundled in the package so text renders identically on every device.
- Screens are assembled from the package's component kit; statuses, money and dates go through `LpgFormat` and one presentation file per app.
- Every animation honours `MediaQuery.disableAnimations`, and nothing animates forever once loaded.

**Consequences:**
- Rebranding is one token edit plus a regenerate, one `LpgBrandMark` image, and one font swap (package README, "Rebranding").
- New screens from other workstreams get the look by using the kit; raw Material styling in an app is now a review finding.
- Two new runtime dependencies in `design_system`: `lucide_icons_flutter` and `intl`; app bundles grow by the Inter font files.
- Widget tests that matched on Material icons or unformatted amounts were updated to the new output (Indian digit grouping, `d MMM yyyy` dates).

**Alternatives Considered:**
- **Material Symbols only** — rejected: dated look the product owner asked to move away from, and no semantic layer.
- **A third-party Flutter UI kit** — rejected: would fight the token pipeline the web dashboard shares.

---

## ADR-053: Online Payments Through Razorpay Payment Links, Behind a Provider-Agnostic Gateway Port

**Status:** Accepted

**Context:** `payment-flow.md` Path A (online prepayment) had no implementation; the Customer App's Payment Methods screen was a placeholder. The product owner asked for Razorpay on 2026-10-17. Three channels need to take money: the Customer App, staff on the dashboard, and the WhatsApp ordering assistant being built in parallel. Invoices are only generated at delivery (BR-17), so a prepayment exists before any invoice does.

**Decision:**
- A new `OnlinePayment` aggregate (`domain/accounting/online_payment.py`, table `accounting.online_payment`) records each gateway attempt for an order: `created -> paid | expired | cancelled`. Once paid it is *applied* to the order's invoice as an ordinary `accounting.payment` with method `online_gateway`: immediately if the invoice exists, otherwise by `GenerateInvoiceForOrderUseCase` when the invoice is generated at delivery.
- The integration uses Razorpay **Payment Links** (a hosted checkout URL), not the native Checkout SDK. One URL works in every channel: the app opens it in the browser, staff can share it, WhatsApp can send it. No native SDK or app-store payment review is needed.
- `PaymentGateway` (`application/accounting/payment_gateway.py`) is the port; `infrastructure/payments/razorpay.py` the only adapter, chosen by `LPG_PAYMENTS_PROVIDER`. It calls Razorpay's REST API with `httpx`; the synchronous `razorpay` SDK is not used.
- Amount due is computed once, in `CreateOrderPaymentLinkUseCase`: the invoice's outstanding balance if invoiced; otherwise the confirmed order's total plus GST at the tenant's current rate (the same arithmetic as invoice generation), minus anything already paid online. An open link for the same amount is reused, so repeated taps never create two payable links.
- Confirmation arrives by webhook (`POST /api/v1/payments/razorpay/webhook`, HMAC-SHA256 of the raw body with the webhook secret). The webhook has no JWT, so the tenant comes from the link's `notes.tenant_id`, which we wrote and the signature protects; the session is then opened for that tenant and RLS confines the lookup. `POST /online-payments/{id}/refresh` asks Razorpay directly, for local dev without a public URL and for missed webhooks.
- Credentials are platform-wide env vars. A test key (`rzp_test_…`) is refused when `LPG_ENVIRONMENT=production`.

**Consequences:**
- Prepaid orders are visible through `GET /orders/{id}/online-payments`, not yet on the order or driver screens; the driver app cannot yet tell a prepaid order from a cash one (TASKS.md follow-up).
- A prepayment larger than the delivered invoice (short delivery) applies only the outstanding amount and logs `online_payment_excess_needs_refund`; automated refunds are a follow-up.
- All agencies collect into one Razorpay account. Per-agency accounts (separate keys or Razorpay Route) are a follow-up once the commercial model is decided.
- New permission `payments:create` (customer + money-handling staff roles).

**Alternatives Considered:**
- **Razorpay Checkout SDK (`razorpay_flutter`) with order + signature verification** — rejected for now: native-only, does not serve WhatsApp or staff, and still needs the webhook for reliability.
- **Recording prepayment on `Order`** — rejected: payments belong to accounting, and an order field cannot hold several attempts or their gateway ids.

---

## ADR-054: MSG91 as the SMS Provider, Behind a Template-Based `SmsChannel` Port

**Status:** Accepted

**Context:** No SMS was ever sent. Login and delivery OTPs went to `LoggingOtpDelivery` (a log line plus the non-production dev inbox) and order status SMS to `StubSmsChannel`. The product owner asked on 2026-10-17 for a production SMS gateway. In India every A2P SMS must match a template registered on a DLT portal against a registered sender header, so a port that takes free text can't work with any compliant provider.

**Decision:** MSG91 is the default provider (India-first, DLT support, OTP-friendly pricing). `SmsChannel.send` now takes an `SmsTemplate` key and its variables alongside the plain-text body; each key maps to a provider template ID through `LPG_SMS_TEMPLATE_*` settings. `Msg91SmsChannel` calls the Flow API; sender ID, DLT entity and DLT template IDs live on the MSG91 template. `OtpDeliveryPort.send` gains a `purpose` (`login`, `delivery`) so the two OTPs use different templates. `LPG_SMS_PROVIDER=stub` (the default) keeps today's behaviour, so nothing changes until credentials are set. Details and the template wording: `planning/features/36-sms-gateway/PLAN.md`.

**Consequences:**
- Every SMS needs a registered template; a missing template ID fails that message and is recorded as failed in `notification_log`, never sent as free text.
- `/auth/otp/request` returns 503 when the provider is down instead of pretending to send. The delivery OTP on `/depart` stays best-effort: the departure is already committed.
- The non-production dev inbox (ADR-050) still fills when a real provider is configured, so UAT testing keeps working.
- One sender ID serves every agency for now; per-agency senders are deferred.
- Twilio or Gupshup is one new adapter class and one branch in `build_sms_channel`.

**Alternatives Considered:**
- **Twilio** — rejected as default: higher India pricing and DLT registration is done through Twilio support rather than self-serve.
- **Gupshup** — viable; MSG91 preferred for its OTP tooling. Remains the natural second adapter.
- **MSG91's own OTP API (it generates the code)** — rejected: `OtpService` already generates, hashes and rate-limits codes, and the Flow API serves OTP and order messages alike.

---

## ADR-055: WhatsApp Customer Assistant on Meta's Cloud API, Driven by the Model Gateway With Customer-Scoped Tools and a Two-Step Booking

**Status:** Accepted

**Context:** The product owner asked (2026-10-17) for a WhatsApp AI assistant covering the customer flow: booking refills, tracking, payment and the rest. Customers already message agencies on WhatsApp; the order model already records `booking_source="whatsapp"` but only for staff typing those orders in. ADR-045 built a provider-agnostic `ModelGatewayPort` with a Gemini adapter for the staff-facing AI Command Center. A separate thread is adding Razorpay payments.

**Decision:**
- **Channel:** Meta's WhatsApp Cloud API directly (no BSP). `GET/POST /api/v1/webhooks/whatsapp`: the POST is authenticated only by `X-Hub-Signature-256` (HMAC-SHA256 of the raw body with the Meta app secret), parses messages, and enqueues one `handle_whatsapp_message` ARQ job per message, keyed by Meta's message id; it never calls the model in the request. Left out of the OpenAPI document (Meta's contract, not a client contract).
- **Tenant routing:** each agency sets its Meta phone number id in the `whatsapp_phone_number_id` Tenant Configuration key. `tenant.whatsapp_resolve_tenant_id` (SECURITY DEFINER, same bootstrap pattern as `auth_resolve_tenant_id_by_slug`) returns the tenant only when exactly one live tenant claims the number. One Meta app can serve every agency; its credentials are platform settings (`LPG_WHATSAPP_*`).
- **Customer identity:** the sender's number, in E.164, matched against `customer.phone_number` in that tenant. Unknown numbers get a fixed reply, with no model call.
- **Model:** a second `ModelGatewayPort` adapter, `AnthropicModelGateway` (`ai_provider="anthropic"`, default model `claude-opus-5-5`, effort `low`, server-side refusal fallback on). The port gains optional `history` (plain-text earlier turns). Gemini stays supported and gets `history` too.
- **Tools:** nine customer tools (`application/whatsapp/tools.py`): account, cylinder options and prices, prepare order, place order, list orders, track, cancel, payment link, raise complaint. None takes a customer, phone or tenant argument; orders are found by number only among the sender's own orders; RLS scopes everything to the tenant. This backend boundary, not the prompt, is the safety line (as in ADR-045).
- **Two-step booking:** `prepare_order` stores a pending quote (`messaging.whatsapp_conversation`); `place_order` books it only if the quote was made before the message being answered and is under 30 minutes old, and clears it in the order's own transaction. The model cannot propose and book in one turn, and a repeated "yes" cannot book twice.
- **Controls:** `whatsapp_ai_enabled` kill switch (default off; messages are still logged). Model runs are recorded in `ai.assistant_run` (role `whatsapp_customer`) and count against the existing `ai_daily_token_budget`; a spent budget or a provider failure gets a fixed "unavailable" reply.
- **Payments:** a `PaymentLinkPort`. `GatewayPaymentLinks` calls ADR-053's `CreateOrderPaymentLinkUseCase` (scoped to the customer), so amount, link reuse and the Razorpay webhook behave exactly as for the Customer App. With no gateway keys, `UnconfiguredPaymentLinks` returns nothing and the assistant offers cash or UPI on delivery.
- **Secrets:** blank `LPG_WHATSAPP_*` / `LPG_ANTHROPIC_API_KEY` values are treated as unset, so an empty app secret or verify token can never accept a forged webhook.
- **Storage:** new `messaging` schema: `whatsapp_message` (append-only log; unique `(tenant_id, direction, wa_message_id)` dedupes Meta's retries) and `whatsapp_conversation`. Both under RLS.

**Consequences:**
- Customer message text is stored (log and `assistant_run.question`). That is new personal data at rest; a retention policy is still owed (the same open DPDP question ADR-045 named).
- Only replies inside Meta's 24-hour customer-service window are sent. Proactive order-status messages need approved templates and are not built.
- The shared AI budget means heavy WhatsApp traffic can exhaust the Command Center's budget for the day.
- Each tool call opens its own transaction, because a `UnitOfWork` commits once.

**Alternatives Considered:**
- **A BSP (Gupshup, Twilio, Interakt)** — rejected as the default: adds a vendor and per-message markup; the Cloud API is free to integrate and the sender is one adapter class to swap.
- **Letting the model book directly, guarded by the prompt** — rejected: an order is a commitment the model alone should not make.
- **A separate WhatsApp token budget** — deferred: one budget is simpler until real traffic says otherwise.
## ADR-056: One-Step Trip Sheet — Load and Dispatch a Route in One Transaction

**Status:** Accepted

**Context:** Dispatch took up to seven actions on two screens (2026-10-19 report: "this process is confusing"). The office planned a route, assigned orders one drawer at a time, typed the load lines by hand with no stock shown, then opened each order on the Orders page to click Dispatch. The order of steps was a trap: an order assigned before the van was loaded reserved nothing (D-08 backorder), so the driver could never record its delivery. Indian distributors work from a trip sheet instead: pick the delivery man and van, list the cash memos going out, issue the cylinders they need from the godown, send the van.

**Decision:**
- New `LoadAndDispatchRouteUseCase` behind `POST /routes/{id}/load-and-dispatch` (`routes:manage`), on a `planned` or `loaded` route, in one transaction: adds the given confirmed orders, loads from the chosen warehouse whatever the trip's orders need beyond the van's free filled stock plus any spares, reserves every order's cylinders (including the backorder of orders added before loading), and moves `assigned` orders to `ready_for_dispatch`.
- On `planned` it is the `-> loaded` transition (so the driver's `route_ready` push still fires) and the loaded quantities become the manifest. On `loaded` it is a top-up: the manifest grows and the driver's load confirmation is cleared.
- Domain additions: `Order.reserve_backorder()` (before departure only) and `Route.add_to_load_manifest()`. The weighment gate is shared with `LoadVehicleForRouteUseCase` through `LoadOutWeighmentGate`.
- The order page gets **Send out** in place of Assign and Dispatch, for a confirmed order (or one on a trip that isn't loaded yet): pick a new trip's driver and van or an open trip, and a godown; the drawer shows the order's cylinders against the van and godown, then calls the same endpoint (after `POST /routes` for a new trip). A progress line (Booked, Confirmed, On a trip, Out for delivery, Delivered) shows where the order is and which trip it is on. The Dispatch page stays for planning several orders at once.
- The Dispatch page becomes a trip sheet: one drawer with driver, van, date, orders, and a load sheet showing need, free van stock, spares and godown stock per cylinder type (a shortage blocks the button). Board columns are renamed for what happens next (Not loaded, Ready to leave, On the road, Back to settle, Settled). The manual Load Vehicle form, per-order Assign/Add Stop drawers and Start Route button are removed from the page.

**Consequences:**
- The older endpoints (`/routes/{id}/load`, `/assign-order`, `/orders/{id}/dispatch`) stay for the Orders page, the Driver App and integrations; nothing on the server was removed.
- Godown stock on the sheet is a guide; the server still refuses a short load with 409 `INSUFFICIENT_STOCK` and moves nothing.
- Availability at booking (orderable cylinders, feature 44) counts warehouses and vans together, so moving stock to the van and reserving it does not change it.

**Alternatives Considered:**
- **Keep the separate steps and only add hints** — rejected: the order of steps itself was the trap.
- **Make the frontend chain the existing calls** — rejected: a failure halfway would leave a half-loaded van or orders released with nothing reserved.
## ADR-057: Identity Changes Audited Explicitly; Licence Drives Tenant Status; Least-Privilege Drivers; No Raw Database Errors

**Status:** Accepted

**Context:** The 2026-10-20 QA pass (planning/features/47-qa-fixes) found identity changes missing from the audit log, tenants on an active licence still shown as trial, drivers holding broad `*:read` grants, and SQL text leaking into API errors.

**Decision:**
- Identity use cases record action, entity, before/after and actor through an `AuditTrail` application port (`SqlAlchemyAuditTrail`), because the identity repositories open their own sessions and the generic audit hook never sees them.
- Activating a licence, or changing an active licence's plan, updates the tenant's status and `subscription_plan` in the same unit of work; a data migration aligned existing rows.
- The driver role holds only what the driver app's own-delivery workflow needs; self-service endpoints (`/drivers/me`) authorise by identity.
- `DBAPIError` is translated by SQLSTATE into domain-neutral problem types at the API boundary; anything unknown is a generic 500.

**Consequences:** every new identity use case must call `AuditTrail`; future driver needs get narrow self-scoped endpoints, not read grants.

## ADR-058: GST per Cylinder Type, Exclusive by Default; Invoices Held Instead of Issued at 0%

**Status:** Accepted

**Context:** One tenant-wide GST rate cannot fit domestic (5%) and commercial (18%) LPG, and a missing rate silently produced 0% tax invoices.

**Decision:**
- `tenant.cylinder_type` carries the HSN code and GST rate; the tenant-wide `gst_rate_percent` is a fallback only.
- When no rate resolves, invoice generation raises `GST_NOT_CONFIGURED`; the order stays uninvoiced and can be issued from the Invoices screen once configured.
- Invoices snapshot supplier state, place of supply, customer GSTIN, and HSN and rate per line; CGST/SGST versus IGST is derived from the snapshot.
- Price-list amounts and the cancellation charge are before GST and GST is added on top (product owner decision, 2026-10-21). A tenant may opt into GST-inclusive prices with `prices_include_gst = true`.

**Consequences:** agencies must set HSN and GST on each cylinder type before invoicing; past 0% invoices need an accounting correction outside the system; "+ GST" labels do not yet follow the opt-in flag.

## ADR-059: Two-Person Stock Count Reconciliation, Applied on Approval

**Status:** Accepted

**Context:** A stock count changed stock when recorded and again when approved, and the counter could approve their own count.

**Decision:** a count records book quantity and variance only. A different user with `reconciliation:approve` approves it, which applies the variance exactly once under a row lock, or rejects it with a reason. A check constraint backs the single decision. The migration closed old pending counts as rejected, since their stock had already been applied.

**Consequences:** book stock stays as it was until approval; the location page shows pending counts.

## ADR-060: Booking Rules, Order Editing and Cancellation Decisions

**Status:** Accepted

**Context:** Bookings ignored the cylinder cap and credit limit, could not be edited, failed deliveries could not be rescheduled with a date, and cancellation requests could only be approved.

**Decision:**
- `cylinder_holding_cap` and `credit_limit_default` are tenant configuration keys holding a number or a map by customer type; unset means no limit. The cap counts cylinders held plus open-order quantities; the credit check uses outstanding finalised invoices.
- New state edge `failed_delivery -> confirmed` (reschedule) releases the vehicle reservation and detaches the route stop.
- `PATCH /orders/{id}` (under `orders:confirm`) amends booked and confirmed orders; a confirmed order is repriced.
- A cancellation request can be rejected with a reason; the one-pending-per-order index excludes rejected rows.
- `GasLeakSafety` complaints are always Critical.

**Consequences:** no settings screen yet for the cap key; the WhatsApp booking path checks the cap only at confirmation.

## ADR-061: In-App Notifications Written After Commit; WebSocket Authentication by First Frame

**Status:** Accepted

**Context:** In-app alerts depended on the background worker and silently disappeared without it, and the WebSocket token travelled in the URL where proxies log it.

**Decision:**
- Domain-event handlers in the API process write in-app notification rows in a fresh unit of work right after the business transaction commits; each row raises `notification.created` for realtime fan-out. Email, SMS and push are still enqueued to arq.
- Recipients are chosen by permission code plus branch scope under RLS.
- WebSocket clients authenticate with a first-frame auth message and wait for `ready`; failure closes with 1008. Tokens refresh in-band. `?token=` remains only for installed apps; query secrets are redacted from server logs. The `order:{id}` intent checks ownership and the driver intent subscribes by driver id.

**Consequences:** one extra short transaction per notifying action; a notification failure is logged and never fails the business action.

## ADR-062: Customer-Readable Delivery Code, Support Contacts and Payment Availability for the Apps

**Status:** Accepted

**Decision:**
- Departure and resend write the delivery code's plaintext to Redis with the OTP's TTL; only the owning customer can read it, through `GET /orders/{id}/delivery-code`, while the order is out for delivery. Postgres keeps only the hash.
- `emergency_helpline_number` (default 1906) and `customer_support_phone` are tenant configuration served by `GET /support/contacts`; the app falls back to 1906 offline.
- Apps ask whether online payment is configured before offering Pay Online.
- A driver's active route is the one on the road first (in progress, then loaded, then planned).

## ADR-063: Dashboard-Wide UI Conventions (Amends ADR-028)

**Status:** Accepted

**Decision:**
- PrimeNG overlays append to `<body>` app-wide; drawers stay inline for their focus handling.
- One date format ("20 Oct 2026", "20 Oct 2026, 10:09", Asia/Kolkata, dd/mm/yyyy inputs) only through `@lpg/shared/util`.
- One toast service (`AppMessageService`); features never provide their own `MessageService`.
- Forms keep submit enabled and show messages on touch or submit through `lpg-form-field`.
- Status chips colour only from `--component-chip-*` tokens.
- List pages show failures through `lpg-data-grid`'s `[error]`/`(retry)`, never an empty grid.

## ADR-064: Standard Dashboard Page Layout (Amends ADR-063)

**Status:** Accepted

**Context:** Pages placed their buttons, filters and pagers differently. Back buttons duplicated the breadcrumb, the invoices pager overlapped the table, filter controls had different heights, and one banner per held invoice pushed the table off screen.

**Decision:**
- Page actions (New, Register, Send out, Cancel, ...) go in `<ng-template lpgPageActions>`; the shell renders them right-aligned in the breadcrumb row. There is no Back button: the breadcrumb is the way back.
- Filters sit in one `.data-toolbar` row of unlabelled controls (name in placeholder and `aria-label`), all `--component-control-height` tall: search first, then selects and `lpg-date-range-filter`, a text "Clear filters" button, and `lpg-export-button` (icon with tooltip) at the far end.
- Server-paged lists pass `totalRecords`, `page`, `serverPageSize` and `(pageChange)` to `lpg-data-grid`, which renders the pager inside its own card footer. A separate `p-paginator` under a grid is not used.
- Alerts that scale with data (invoices waiting to be issued) show one slim banner with a "View all" dialog, never a list.
- Action buttons are compact (`--component-action-height`, 2rem): page actions in the breadcrumb row and every button inside a drawer or dialog are sized by one global rule, with no per-button `size`. The breadcrumb row is `--component-action-height` plus `--spacing-sm` either side, and the page content starts `--spacing-sm` below it. A secondary link inside a banner or sentence ("View all") is `.lpg-link-button`, a button drawn as an underlined link.
- An order page shows its invoice in a card above the order lines: the invoice number as a link, a status chip (Unpaid, Partially paid, Paid, Refunded, Cancelled; an `issued` invoice reads "Unpaid" everywhere), totals, and Issue invoice when a delivered order has none. The number opens the same invoice details drawer as the Invoices page (`lpg-invoice-detail-drawer` from `@lpg/accounting/invoice-detail`), which carries view, payments, refunds, print and send to the customer (`POST /invoices/{id}/send`, event `InvoiceSentToCustomer`, notification `invoice_sent`).
- A piece of one feature that other features embed (with its own data calls) lives in its own library tagged `type:shared-feature`; features and the app may depend on it, and it may depend only on ui, util, data-access and design tokens. Features still never import each other (ADR-018 otherwise unchanged).
- Detail pages grow with their content (no fixed `block-size: 100%` on the host), so the shell's bottom padding stays below the last section.

**Consequences:** Filter and button heights match across pages; every list page migrated in one change. New pages follow the same pattern.

## ADR-065: Incremental Deploy Pipeline

**Status:** Accepted

**Context:** A one-line change took about 9 minutes to deploy and re-downloaded every package. Base images used floating tags (`node:24-slim` changed digest between two runs on one day), which invalidated the cached `npm ci` and `uv sync` layers; every change re-ran all front-end lint and tests and rebuilt both images; image builds waited for both gates.

**Decision:**
- Base images in both Dockerfiles are pinned by digest; Dependabot proposes updates weekly.
- A `changes` job compares each service's folder with the commit its last deployed image was built from (the `org.opencontainers.image.revision` label on `lpg-<service>:main`). An unchanged service skips its gate and build; its deployed image is re-tagged to the new SHA with `imagetools create`. Any doubt (no `:main`, no label, re-tag failure, manual run) builds in full.
- `:main` moves only after a healthy deploy (`promote` job), so it always means "what is running".
- Image builds run in parallel with the gates; only the deploy waits for both. An image whose gate fails is never deployed.
- Layer cache is stored in the registry (`:buildcache`); `node_modules` and the Nx result cache are cached in the front-end gate.
- Object-storage settings can be installed from optional GitHub environment secrets (`LPG_STORAGE_*`); all four required values must be present, otherwise the server's settings are untouched.

**Consequences:** One-sided changes deploy in roughly 3-4 minutes. Base-image security updates arrive through Dependabot PRs rather than on every build. Orphan `<sha>` image tags can exist for commits that failed a gate.

## ADR-066: Payment Profile, UPI QR and Cash Controls

**Status:** Accepted

**Context:** Cash handover compared one declared number with one expected number. There was nowhere to record the agency's bank or UPI details, invoices could not show how to pay, and Razorpay could only be exercised with real keys.

**Decision:**
- The agency's bank and UPI details live in tenant configuration under `payment_profile` (historised like other settings), validated on write. Printing and the QR endpoint read it; only admins write it.
- A UPI payment link (`upi://pay?pa=&pn=&am=&cu=INR&tn=`) is generated server-side for the outstanding amount and rendered as a QR PNG with the existing QR generator. Apps show the PNG; no new mobile dependency.
- `LPG_PAYMENTS_PROVIDER=mock` adds a keyless gateway adapter for demos and tests; a staff-only endpoint simulates payment. In production it also needs `LPG_PAYMENTS_ALLOW_MOCK=true`, because staff could otherwise mark invoices paid with no money moving.
- Cash handover keeps its append-only shape. New columns are nullable: `denominations` (JSON note counts, must add up to the declared amount), `variance_reason` (required when the amount differs from expected), `upi_expected` (informational mode split). Review and segregation of duties are unchanged.
- Cash in hand and the daily cash book are read models over proof of delivery, handovers and reviews; they add no new write path.

**Consequences:** Any agency can print invoices with pay-by-UPI, and see what each driver carries. Real Razorpay keys switch the provider without code changes.

**Amendment (2026-10-29):** The profile is now checked before it is trusted. `POST /payment-profile/verify` looks an IFSC up in Razorpay's public IFSC directory (keyless, not tied to the agency's account) and checks a UPI ID's handle against a list of known banks and apps; saving refuses an IFSC no branch holds, and does not block when the directory is unreachable. Confirming that a UPI ID or account exists, and whose it is, needs a payment-provider account and is deliberately not claimed. "Set up payments" is a step in the Home setup checklist (`payments`: a UPI ID or bank account is saved). Feature: `planning/features/51-payment-setup-verification`.

## ADR-067: Per-Agency Razorpay Credentials

**Status:** Accepted

**Context:** ADR-053 read one Razorpay key pair and webhook secret from server environment variables. The platform is multi-agency and each agency collects into its own Razorpay account, so a single environment key sends every agency's money to one account and cannot be edited per agency without a deploy.

**Decision:**
- Each agency saves its own key id, key secret and webhook secret in `accounting.payment_gateway_credential` (one row per tenant, row-level security like every tenant table). Agency admins (`tenant:configure`) edit them in Settings > Online Payments.
- Secrets are Fernet-encrypted at rest with the existing `LPG_KYC_ENCRYPTION_KEY` (already provisioned in every non-local environment), so no new server secret is needed. They are write-only: the API returns a masked key id, `rzp_test_`/`rzp_live_` mode and "is set" flags, never a secret. The audit hook redacts `*_encrypted` columns, so the audit log records who changed credentials and when, not their values.
- Payment-link creation, refresh, availability, the UPI QR order quote and the WhatsApp assistant resolve the gateway per tenant: the agency's own key if saved, else the platform default (`LPG_RAZORPAY_*` or the demo gateway). Existing deployments keep working unchanged.
- Each agency has its own webhook URL, `POST /payments/razorpay/webhook/{token}`. The opaque token (24 random bytes, unique, rotatable) maps to the tenant through the `SECURITY DEFINER` function `accounting.payment_credential_resolve_tenant`, then that agency's own webhook secret verifies the signature. An event whose `notes.tenant_id` differs from the token's tenant is ignored, so one agency's secret can never settle another's payments. The old shared URL still serves agencies on the platform account.
- Agency test keys (`rzp_test_`) are accepted in any environment and shown as "Test mode" in the dashboard: they cannot move money, and an agency trying the integration is the normal path. The server-level `LPG_PAYMENTS_ALLOW_TEST_KEYS` guard for the platform key (PR #93) is unchanged.

**Consequences:** Agencies onboard themselves to Razorpay without a deploy. Losing `LPG_KYC_ENCRYPTION_KEY` now also loses saved Razorpay secrets (agencies re-enter them). A payment link created under one account is refreshed with whichever account the agency has at that moment, so changing keys while links are open leaves those links unrefreshable until they expire. Feature: `planning/features/54-per-agency-razorpay`.

## ADR-068: Per-Agency Notification Settings

**Status:** Accepted

**Context:** What each system event sends, and on which channels, was fixed in code (`infrastructure/notification/catalog.py`). Agencies could not quieten a noisy alert or turn on push for one they care about without a deploy.

**Decision:**
- An agency overrides the channels (in-app, push, SMS, email) per event type in `notification.notification_preference` (one row per tenant and type, row-level security). Each channel column is nullable: NULL means "use the catalogue default", so a default that changes later still reaches agencies that never touched the event. Saving exactly the defaults deletes the row.
- Agency admins (`tenant:configure`) edit them in Settings > Notifications, which lists every catalogue event grouped by the app that receives it (customer, driver, admin app and dashboard). `GET/PUT/DELETE /notification-settings[/{type}]`.
- `NotificationResolver.prepare` applies the override once for every path (event handlers, crons, the worker). In-app rows are skipped when in-app is off, and the worker sends only the enabled external channels. An event with every channel off is dropped.
- Safety: critical events (cancellation waiting for approval, failed delivery, cash shortfall, expiring compliance document, order cancelled and failed-delivery notices to customers, payment received) always keep their in-app alert; the API rejects switching it off. SMS is offered only where a DLT template exists and email only where the catalogue has one. Delivery codes and login OTPs are not notifications and are unaffected.
- Recipients are unchanged: staff alerts go to people holding the event's permission (RBAC, editable under Users & roles), scoped to their branch. Choosing recipient roles per event is deliberately not duplicated here.

**Consequences:** No app change is needed: the apps already show whatever in-app and push alerts arrive. Push device registration and the in-app inbox are untouched. Feature: `planning/features/58-notification-settings`.


## ADR-069: One Stop Flow: Deliver, Pay, Complete

**Status:** Accepted

**Context:** The driver app recorded the delivery and the payment on one long form, but nothing stopped a driver completing the order with nothing collected, and the flow had three faults. (1) Each tap generated a fresh `Idempotency-Key`, so a repeat after a lost response or a second tap re-ran the delivery against a delivery code that the first request had already used up, and the driver saw "code expired" for a delivery that had gone through. (2) After success the app jumped to the Today tab but left the old Record delivery screen alive in the Deliveries tab's stack, so the driver found it again "on the same screen". (3) Money already received online (Razorpay) was invisible to the driver, so cash could be collected twice.

**Decision:** The standard LPG doorstep sequence is the flow: arrive and verify, hand over full cylinders and collect empties, confirm with the customer's delivery code (and optional signature/photo), collect the payment, then complete. The driver app presents this as three steps on one screen, **Cylinders, Payment, Confirm**, and submits once.
- **The order is completed only when the payment is settled.** `POST /orders/{id}/deliver` stays the single atomic call, so there is never a delivered order whose payment was forgotten. The balance due is `payable for the quantities delivered` (price plus GST, line by line exactly as the invoice computes it) minus captured online payments. The call is refused with `409 PAYMENT_NOT_SETTLED` when the amount collected is less than the balance (₹0.50 tolerance) unless the method is `credit`. The check runs before the delivery code is verified, so a driver sent back to collect the money keeps a valid code.
- **Exceptions:** short delivery prices the smaller quantity; an order paid in full online needs ₹0 collected; a part-paid order needs only the rest; a customer on account is recorded as `credit` (offered only where the agency configured a credit limit) and the invoice stays open; a partial payment is recorded by choosing On credit and entering what was actually received: that amount is kept and the invoice shows the balance outstanding. A failed delivery keeps its existing path and takes no payment.
- **Never record more than was due.** The amount stored as collected is capped at the balance due, so an online payment is not also counted as cash in the driver's hand, and the end-of-day cash handover expects only real cash.
- **A repeat of a completed delivery is not an error.** If the order is already delivered, the call returns the recorded proof of delivery instead of failing on the used-up code. The app also keeps one idempotency key per submission.
- `GET /orders/{id}/settlement?delivered=<type>:<qty>` returns payable, paid online and balance due, so the driver app shows "Paid online, do not collect again" and the exact amount. Offline, the app falls back to the cached order total; the server's check is the same rule and only ever lowers what is owed.
- **Customers on credit.** The agency's existing credit limit (by customer type, `credit_limit_default`) decides whether On credit is offered and how much may sit on a customer's account (BR-19). `payment_method: credit` puts the whole balance on account and records no cash; a partial payment is the received method with a lower amount plus `balance_on_account: true`. The on-account amount is checked against the limit with the customer's outstanding invoices, and the delivery is refused with `CREDIT_LIMIT_EXCEEDED` when it would pass it. The invoice is left open, so the amount shows in the customer's outstanding balance, the receivables report and the office's payment recording; credit is excluded from the cash expected at handover (which counts only `cash`). The approver is the driver recorded on the proof of delivery. Per-customer credit eligibility and payment terms (days) are not built yet: they follow in a separate change.
- Cash handover (end of day, counted notes) and the admin cash book are unchanged and remain a separate step.
- No new order status: `delivered` now implies settled or on account, and the invoice carries `paid`, `partially_paid` or `issued`. The dashboard and admin app deliver forms start from the amount payable.

**Consequences:** Deliveries cannot be completed unpaid by accident; credit is an explicit choice that appears in the invoice and the customer's balance. An offline queued delivery is only rejected at sync time if the cached total was lower than the server's balance, which cannot happen in practice. The driver APK must be rebuilt. Feature: `planning/features/59-driver-stop-flow`.

## Summary Table

| ADR | Decision | Status |
|---|---|---|
| 001 | Monorepo | Accepted — amended by 025 |
| 002 | Modular monolith (not microservices) | Accepted — amended (FastAPI runtime) |
| 003 | Shared DB, discriminator multi-tenancy | Accepted — amended by 017 |
| 004 | CQRS via in-process MediatR | ⛔ **Superseded by 014** |
| 005 | Azure SQL (not Cosmos DB) | ⛔ **Superseded by 013** |
| 006 | Flutter for both mobile apps | Accepted |
| 007 | Azure SignalR Service | ⛔ **Superseded by 015** |
| 008 | Offline-first Driver App only | Accepted |
| 009 | URL-segment API versioning | Accepted |
| 010 | Server-rendered printing engine | Accepted — amended by 016 |
| 011 | Shared-library accessibility enforcement | Accepted |
| 012 | Python 3.13 + FastAPI backend | Accepted |
| 013 | PostgreSQL primary relational store | Accepted (supersedes 005) — amended by 027 |
| 014 | Application services + explicit cross-cutting pipeline | Accepted (supersedes 004) |
| 015 | FastAPI WebSockets + Redis Pub/Sub | Accepted (supersedes 007) |
| 016 | Python rendering stack for printing | Accepted (amends 010); library deferred |
| 017 | PostgreSQL RLS + repository tenant scoping | Accepted (amends 003) |
| 018 | Angular 22 + Nx under `frontend/` | Accepted |
| 019 | Signals-first + NgRx SignalStore | Accepted |
| 020 | AG Grid Enterprise behind an abstraction | Accepted — amended by 028, Community now default |
| 021 | RFC 7807 error contract | Accepted |
| 022 | Azure target cloud; topology deferred | Accepted (direction only) — amended by 027 |
| 023 | Background job architecture | Accepted (architecture) — resolved by 029 (library: ARQ) |
| 024 | Python architecture-boundary enforcement | Accepted |
| 025 | Polyglot monorepo layout | Accepted (amends 001) |
| 026 | Code-first OpenAPI, generated spec as contract | Accepted |
| 027 | Supabase as managed PostgreSQL host **only** | Accepted (amends 013, 022) |
| 028 | Hybrid UI strategy — PrimeNG primary, AG Grid Community default, Enterprise optional | Accepted (amends 020) |
| 029 | ARQ as the background job library | Accepted (resolves 023's deferral) |
| 030 | S3-compatible file storage port, MinIO for every environment that exists today | Accepted |
| 031 | Brand colour moves from blue to deep forest green | Accepted |
| 032 | `ng-openapi-gen` for the generated Angular API client | Accepted |
| 033 | Angular `fileReplacements` for frontend environment configuration | Accepted (resolves 032's deferral) |
| 034 | SQLCipher-encrypted Drift via `package:sqlite3`'s build-hook source selection | Accepted (implements 05-mobile-architecture.md §7) |
| 035 | JWT (RS256, `pyjwt[crypto]`) + Argon2id; `SECURITY DEFINER` functions resolve tenant before auth | Accepted |
| 036 | Shell-bypass routing for unauthenticated routes — component-less parent route | Accepted |
| 037 | Hand-written Flutter `api_client` for Phase 6, deferring spec-generation | Accepted (explicit revisit trigger) |
| 038 | `ComplianceDocument` as a standalone aggregate, not a Driver/Vehicle child entity | Accepted |
| 039 | Batch-level weighment records, not per-cylinder serial tracking | Accepted |
| 040 | Weighment load-out gate as tenant-opt-in configuration, not unconditional | Accepted |
| 041 | TDT star rating as a `domain/compliance` module, two-pass repository query for cross-quarter correctness | Accepted |
| 042 | `CylinderUnit` as a new `domain/compliance` aggregate, not an `InventoryLocation` extension | Accepted |
| 043 | Delivery Authentication Code as an optional, non-gating POD field — no domain-layer change | Accepted |
| 044 | Compliance Calendar licence registry as two new `ComplianceDocument` owner types, not a new aggregate | Accepted |
| 045 | AI Model Gateway as a provider-agnostic tool-calling port, Gemini as the first adapter, a fixed read-only tool registry as the first consumer | Accepted |
| 046 | Zero-click driver auto-assignment — deterministic scoring, opt-in kill switch, no new system-principal bypass | Accepted |
| 047 | Global error-toast interceptor replaces per-component toasting, not a per-request opt-in mechanism | Accepted |
| 048 | Agency provisioning through a `SECURITY DEFINER` insert function, a two-step create with compensation, and a one-time setup link returned in the response | Accepted |
| 049 | Super Admin agency-user recovery — setup links limited to `agency_admin`, 24-hour single-use lifetime, explicit audit attributed to the target agency | Accepted |
| 050 | Show the login OTP in the Driver App for testing, via the existing non-production dev inbox and a client-side opt-in | Accepted |
| 051 | Create a Customer App login on an agency-registered customer's first OTP sign-in | Accepted |
| 052 | Mobile design system: semantic Lucide icons, bundled Inter, shared component kit | Accepted |
| 053 | Online payments through Razorpay payment links behind a provider-agnostic gateway port | Accepted |
| 054 | MSG91 SMS provider behind a template-based `SmsChannel` port (DLT) | Accepted |
| 055 | WhatsApp customer assistant on Meta's Cloud API, model gateway with customer-scoped tools, two-step booking | Accepted |
| 056 | One-step trip sheet: load and dispatch a route in one transaction | Accepted |
| 057 | Identity changes audited explicitly; licence drives tenant status; least-privilege drivers; no raw DB errors | Accepted |
| 058 | GST per cylinder type, exclusive by default; invoices held instead of 0% | Accepted |
| 059 | Two-person stock count reconciliation, applied on approval | Accepted |
| 060 | Booking rules (cap, credit limit), order editing, reschedule and cancellation rejection | Accepted |
| 061 | In-app notifications written after commit; WebSocket first-frame auth | Accepted |
| 062 | Customer-readable delivery code, support contacts, payment availability for apps | Accepted |
| 063 | Dashboard-wide UI conventions (amends 028) | Accepted |
| 064 | Standard dashboard page layout (amends 063) | Accepted |
| 065 | Incremental deploy pipeline | Accepted |
| 066 | Payment profile, UPI QR and cash controls | Accepted |
| 067 | Per-agency Razorpay credentials | Accepted |
| 068 | Per-agency notification settings | Accepted |
| 069 | Push notification deep-link contract and live screen sync | Accepted |
| 070 | One Settings area with per-section routes replaces scattered agency-admin pages; old URLs redirect | Accepted |

## ADR-069: Push Notification Deep-Link Contract and Live Screen Sync

**Status:** Accepted

**Context.** Tapping a push opened the wrong screen or none: the cold-start route was applied before the session was restored (the auth guard then redirected to `/`), the three apps mapped `reference_type` differently, inbox taps and push taps used separate code, and a push arriving while an app was open did not refresh the customer app's screens.

**Decision.**
- Every push carries one data block, built in `notification/delivery.py`: `type` (catalog key), `reference_type` and `reference_id` (omitted when the event has no entity). `reference_type` values are `order`, `invoice`, `route`, `complaint`, `customer`, `cash_handover`, `price_list_proposal`, `compliance_document`, `inventory_location`. The same fields ride on the `notification.new` realtime message.
- `notificationRoute(app, referenceType, referenceId)` in `mobile/packages/core` is the only mapping from that pair to an app route. Push taps (foreground, background, cold start, tray) and inbox-row taps all use it, so they land on the same screen. Unknown types fall back to the app's inbox (`/notifications` customer, `/` driver Today, `/alerts` admin).
- `DeepLinkGate` holds a tapped route until the session is authenticated, then navigates once. A cold-start or signed-out tap therefore survives session restore and login.
- Live sync: every app shell invalidates its order, trip, invoice and inbox providers (whole families, so open detail screens refetch) on three signals: a foreground push, a `/ws` event, and app resume. After a socket drop the `realtime.reconnected` marker triggers a full refetch.

**Consequences.** Adding a notification for a new entity means adding its `reference_type` to `notificationRoute` for each app that can receive it. Navigating a user away from a screen whose entity changed state is left to that screen's own status handling.

## ADR-070: One Settings Area With Per-Section Routes Replaces Scattered Agency-Admin Pages; Old URLs Redirect

**Status:** Accepted

**Context:** Four agency-wide admin pages (Tenant Config, Feature Flags, License, Linked Devices) each had a sidebar entry and an `/admin/...` route, while the personal My Profile page was reachable only from the user menu. The agency code that drivers and customers type to sign in to the mobile apps was shown on no dashboard screen an agency admin could open. Adding it to the Profile page (first attempt) mixed a tenant-wide fact into a page every role sees.

**Decision:** A single Settings area at `/settings` with a section nav in two groups. **Account** (My Profile) is open to every role; **Agency** (Agency, Configuration and its TDT Rating sub-page, Feature Flags, License, Linked Devices) is tenant-wide, and each section carries the same `permissionGuard` its `/admin` route had. Every section stays its own lazy child route, so deep links, lazy loading and per-section guards are unchanged; the shell component only supplies the frame and hides sections the user cannot open. The sidebar shows one always-visible Settings item; the command palette lists each section by name. The old URLs (`/profile`, `/admin/tenant-config[/tdt-rating]`, `/admin/feature-flags`, `/admin/license[/devices]`) redirect to the new ones. `license.guard` exempts `/settings/license*` (previously `/admin/license*`) so a blocked tenant can still reach activation. A new read-only Agency section, backed by the existing `GET /admin/tenant`, shows the agency code with its sign-in hint. Inside Settings, cards are flat: `lpg-section-card` (and the TDT section card) read optional `--card-border` / `--card-shadow` custom properties that the Settings content area sets to `none`.

**Consequences:**
- Frontend only; no backend, API or OpenAPI change. The server still re-enforces every permission regardless of what the nav shows.
- The license-guard exemption now depends on the `/settings/license` URL prefix; moving that page again means changing the guard and `LicenseRequired` together.
- A tenant with a blocked license can open `/settings/license`, but the other Settings sections in the nav bounce back to `/license-required` until the nav learns the license state.
- Custom properties inherit through view encapsulation, so flattening cards needs no `::ng-deep` and no change to cards outside Settings.
- The legacy redirects are a compatibility cost to retire once old links are gone.
- Operational master data (Branches, Warehouses, Cylinder Types, Pricing, Users & Roles, Employees, Audit Log) stays in the sidebar; this ADR moves only the four pages above plus Profile.

**Alternatives Considered:**
- **Sections on the Profile page** — rejected: Profile is open to every role and holds personal data; agency-wide, permission-gated sections would make it change shape by role and mix two scopes.
- **One page with tabs but no per-section routes** — rejected: loses deep links, lazy loading and route-level guards.
- **Keep separate sidebar entries** — rejected: four of the Administration group's ten items were rarely-used agency settings crowding the operational list.

## ADR-071: Device Registration and Access Control for the Driver and Admin Apps

**Status:** Accepted (2026-11-05, owner-approved plan `planning/features/61-mobile-ui-revamp/`, Epic 11). Legal wording under *Privacy* is **unverified** and needs the agency's adviser.

**Context:** Linked Devices (Settings) was always empty: nothing registered a phone, revoking had no effect, and there was no `admin_app` type. An agency could not decide which phones may use the Driver and Admin apps, and a lost or ex-employee phone could not be shut out.

**Decision:**
- **Identity.** Each app instance makes a random install ID kept in secure storage and sends it as `X-Device-Id` (plus `X-App-Type`) on every request. The server stores only its SHA-256 (`platform.linked_device.device_identifier`); the Android ID / iOS vendor ID is stored the same way (`hardware_ref`). IMEI and serial cannot be read by normal apps on Android 10+ and never on iOS, so they are an optional admin-typed note (`asset_note`), not a proof. Model, manufacturer, OS and app version, platform and a user-typed device name are stored in plain text.
- **States.** `pending`, `approved`, `blocked`, `removed` (moves: pending→approved/blocked; approved→blocked; blocked→approved; anything but removed→removed; a removed phone that signs in again reopens as pending). Only **approved** phones hold a seat against the plan's `device_caps` for that app type (`admin_app` is uncapped by default). Approving or unblocking over the limit is refused with `DEVICE_LIMIT_REACHED`; nothing is ever auto-evicted.
- **Per-agency mode `device_control`** — *Superseded 2026-11-27 by the amendment at the end of this ADR.* (tenant configuration key, validated on write): `off` (default; nothing enforced, nothing recorded), `observe` (phones register themselves, approved while seats remain, nobody blocked) and `enforce`. It replaces the plan's grace-period wording: a deploy changes nothing for existing agencies, and an admin moves an agency from `off` through `observe` to `enforce`. An unreadable value means `off`, never `enforce`.
- **Scope.** Driver and Admin apps only. The Customer app is not registered or approved (many households install freely; an OTP login). Staff on the web dashboard carry no device and are unaffected; a *driver* login is always treated as the Driver app, so it cannot dodge the check by omitting headers.
- **Who decides.** Agency admin (`license:manage_tenant`); managers do not approve devices.
- **Enforcement (server-side).** The app sends `X-Device-Id` (its install ID) and `X-App-Type` on every request, and its phone details in the `device` object of the sign-in, OTP-verify and refresh bodies. Sign-in and refresh record the phone and put its record id in the access token (`did`, `app` claims) and on the refresh token (`identity.refresh_token.device_id`). Every authenticated request goes through `get_tenant_context`, which checks the phone against a Redis-cached status (about 30 s, cleared at once by an admin action); the realtime connection checks at connect, on token refresh and on every quiet 30-second cycle. A request whose `X-Device-Id` does not hash to the phone recorded in the token is refused, so a stolen token is useless on another phone. Under `enforce`: pending/blocked/removed phones are refused (`DEVICE_PENDING`, `DEVICE_BLOCKED`, `DEVICE_REMOVED`, 403); a driver session with no phone, or a session on a different phone, gets `DEVICE_REQUIRED` (401) so the app's silent refresh re-binds it. A waiting phone can sign in (it needs a session to ask) but only reaches `GET /devices/me`. A refresh token opened on a phone can be redeemed only from that phone. Blocking or removing revokes that phone's refresh tokens (post-commit handler, `identity.auth_revoke_all_refresh_tokens_for_device`), clears the cached status and publishes `device.status_changed` on the user's realtime channel; the user also gets a `device_blocked_user` push. The message carries no identifier: the app asks `GET /devices/me`.
- **Hardening (security review, `docs/reviews/2026-11-05-device-control-security-review.md`).** A connected phone is re-checked every 30 seconds however busy its connection is, and one login may have at most 5 phones waiting for approval (`DEVICE_QUEUE_FULL`).
- **Audit.** Register, approve, block, unblock, remove and rename/note each write a named audit entry (`device.registered` …) in the same transaction as the change; the generic ORM audit hook also records the row diff, except for `last_seen_at`-only updates. The IMEI/serial note text is never written to an audit entry.
- **Offline drivers.** A blocked driver's queued deliveries stay on the phone untouched and resume on unblock; nothing is wiped.

**Consequences:**
- A phone that signs in under `enforce` before an admin approves it gets a session that can only ask "am I approved yet?"; the app shows "Waiting for approval".
- `device_identifier` and `hardware_ref` are one-way hashes: the dashboard shows an 8-character reference (`device_ref`, `phone_ref`) to tell phones apart, not the IDs. A reinstall changes the install ID and looks like a new phone; the Android-ID reference helps an admin recognise it.
- The dashboard is deliberately outside device control, so an admin password still works there. For the same reason the Admin app is only as strong as the staff password: someone holding it can use the API without the app's headers and is treated as a dashboard session. Device control stops a *phone*, not a credential; remove the person's login to stop that.
- Cache lag: the status cache lives about 30 seconds and the mode about 60 seconds; an admin action also clears the status cache at once.
- Old `PATCH /admin/license/devices/{id}/revoke` is replaced by `POST …/remove` (it never had anything to act on).

**Privacy (DPDP — unverified legal wording):** collect only the fields above; say why in the app ("so your agency knows which phones are using its apps"); no identifier is written to application logs in plain text; a retention period for removed devices is still to be set with the agency's adviser.

**Alternatives Considered:**
- **Pairing code first** — stricter but adds a step for every new phone; kept as optional story 11.9, not built.
- **Hardware IDs (IMEI/serial) as the key** — not readable by normal apps; rejected.
- **Grace period after release** — replaced by the `off`/`observe`/`enforce` mode, which is explicit and reversible.

**Amendment, 2026-11-27 (feature 71, owner request) — phones are always listed:**
The owner found Linked Devices empty after phones had signed in: the default mode, `off`, recorded nothing, and nothing on the page said a switch had to be turned first.
- There are two modes. `observe` is the default and `off` is removed; a stored `off`, or any unreadable value, reads as `observe`, never `enforce`. No migration is needed.
- The dashboard shows one switch, **Approve new phones first** (`enforce` when on).
- **A blocked phone is refused in both modes**, at sign-in and on every request (`DEVICE_BLOCKED`). The admin chose that phone; the mode only decides whether a phone needs approval. This replaces "`observe` never blocks".
- In `observe` a failure to record a phone (no licence yet, too many waiting phones, an error) is logged as `device_record_failed` and the sign-in continues. In `enforce` it still refuses.
- The app asks the user to name the phone only under `enforce`.
- Privacy: because phones are now recorded for every agency by default, the in-app notice and the retention period noted above apply to all of them.
- **Checking the device only at sign-in** — rejected: a blocked phone would keep working until its token expired.

## ADR-072: One Record Per Phone Per Agency; The Agency Names a New Phone, the User Confirms It Once

**Status:** Accepted (2026-11-07, owner request). Builds on ADR-071.

**Context:** The Driver and Admin apps asked for a phone name before the first sign-in and the name travelled to the server on every sign-in. The only identity was the random install ID, which changes when the app is reinstalled or its data cleared, so the same physical phone could be registered twice, and nothing stopped two phones sharing a name.

**Decision:**
- **Identifier.** The most stable id a normal app can read: the Android ID (`android_id` package; scoped to app signing key + user + device, so it survives reinstall and updates, and changes only on factory reset) and the iOS vendor ID. The hardware **serial number is not used**: from Android 10 it needs a privileged permission and is blocked for normal apps, and iOS never exposes it. The id is stored only as a SHA-256 (`platform.linked_device.hardware_ref`), as before.
- **One record per phone.** Unique index `uq_linked_device_tenant_app_hardware` on `(tenant_id, app_type, hardware_ref)` where `hardware_ref` is not null. (`app_type` is part of the key because the Driver and Admin apps on one phone hold separate seats.) At sign-in the server matches by hardware reference first, then by install ID. A known phone that arrives with a new install ID keeps its record, approval and name; only the install ID is replaced (`DeviceIdentifierRebound` clears the cached record). A removed phone that comes back is reopened, never duplicated. The migration retires older duplicates of one phone (the most recently seen stays) and keeps their history.
- **Names.** The sign-in no longer carries a name. A new phone gets `device_<first 8 hex of its hardware hash>` (install-ID hash if the phone reports no hardware id) with `name_confirmed = false`. `GET /devices/me` returns `needs_name`; the app then shows the "Name this phone" step once, after sign-in and before the waiting screen, with the generated name pre-filled. `PUT /devices/me/name` (allowed while the phone is pending) saves it. A phone the agency already has (including after a reinstall) is never asked.
- **No duplicate names.** Within an agency, names of devices that are not removed are unique, compared ignoring case and spacing. Registration auto-suffixes (`Van 2` -> `Van 2 2`); naming itself or an admin rename is refused with `409 DUPLICATE_DEVICE_NAME` and the message suggests a free name. Enforced in the use cases rather than by a database index, because existing data may already hold duplicate names.

**Consequences:**
- The generated name uses a hash prefix, not the real hardware id or serial, so the name reveals nothing about the phone.
- Whoever knows another phone's Android ID and holds a login in the same agency could make their phone take over that record. The Android ID is not shown anywhere (the dashboard shows only a short hash reference) and an approved record's takeover is visible in the audit trail and in `last_user_name`; the install ID stays the credential the per-request check uses.
- A factory reset gives a new Android ID, so that phone registers again as new, which is correct.
- Older app builds still send a name; it is used for a new phone (confirmed) and ignored for a known one.

**Alternatives Considered:**
- **Hardware serial / IMEI** - not readable by normal apps (see above); rejected as in ADR-071.
- **Database unique index on names** - rejected: would fail the migration on existing data and turn a race into a 500; the use cases suggest a free name instead.
- **Asking for the name before sign-in** - impossible to skip for a known phone, because the agency is not known until the user signs in.

## ADR-073: Test APKs Share One Signing Key; An Agency Admin Can Delete a Linked Device

**Status:** Accepted (2026-11-08, owner request). Builds on ADR-071 and ADR-072.

**Context:** Reinstalling the Admin or Driver app on the same phone asked for the phone's name again and added a row to Linked Devices. The server already keeps one record per phone (ADR-072), matched by the hashed Android ID, so the ID itself was changing. Android scopes `ANDROID_ID` by app signing key, user and device. The "Mobile test APKs" workflow built APKs signed with the debug key, and a fresh CI runner creates a new debug key on every run, so each install from a new run looked like a new phone. The production list matched this: each duplicate followed a workflow run, with a different hardware reference.

**Decision:**
- **One shared signing key for test builds.** `mobile/signing/internal-test.keystore` (public password, documented in `mobile/signing/README.md`) signs release-mode APKs of the Customer, Driver and Admin apps whenever no real release key (`android/key.properties`) exists. CI and local builds therefore agree. Play releases still use the upload key and are unchanged. Moving an installed test app from the old debug key to this one needs a one-time uninstall.
- **Delete a linked device.** `DELETE /admin/license/devices/{id}` (`license:manage_tenant`) removes the record for good, in any state. A refresh token's device reference cascades, so its sessions end. The audit trail keeps a `device.deleted` entry with the name, app and last state. After commit, `DeviceDeleted` clears the cached access record and tells the signed-in app to re-check. A phone that signs in again is a new record. The application role needs `DELETE` on `platform.linked_device`, granted by migration `b3e6d1f8a427`; row-level security still confines it to the caller's agency. The dashboard shows a Delete button on each table row, after a confirmation.

**Consequences:**
- A phone keeps its identity across test builds and reinstalls, so no repeat naming prompt and no new row.
- The test key is public: anyone with it can sign an app that installs over an internal test build. It must never be used for a store upload or an app customers install.
- Deleting is permanent and cannot be undone; history remains in the audit log only. "Remove" stays for the softer case where the record should be kept.

**Alternatives Considered:**
- **Key held as a GitHub secret** - safer, but local builds would not share it, and forgetting to set it would silently bring the problem back.
- **Match phones by something other than the Android ID** (serial, IMEI) - not readable by normal apps (ADR-072).
- **Soft-delete only** - the point is to stop rows piling up.

## ADR-074: Frosted Glass on Chrome Only, Blurred Live by the Compositor

**Status:** Superseded for the web dashboard by [ADR-078](#adr-078-dashboard-one-shared-frosted-background-no-live-blur) (2026-11-25); still in force for mobile. Originally accepted (2026-11-17, owner request). Narrows the earlier "no backdrop blur" rules (web Phase 29 pull-back; mobile sheet change that removed the per-open screen capture).

**Context:** Backdrop blur was removed twice for flicker on open (web) and dropped frames (mobile screen capture while a sheet slid up, blur on every card). The owner wants the One UI / iOS frosted look back, on top of the paper grain.

**Decision:**
- **Chrome only:** web header, sidebar, dialogs, drawers, toasts; mobile navigation bar and sheets. Never cards, rows, cells or fields.
- **GPU/compositor blur only** (`backdrop-filter`, Flutter `BackdropFilter`): no bitmap capture, no JS or CPU blur. One filter per surface, clipped, in its own layer (`isolation: isolate` on web, `RepaintBoundary` on mobile). Blur radius is never animated or transitioned.
- **Tokens** (`--glass-*`, `LpgGlassTokens`) sit beside the existing theme tokens, no new theme mechanism. Light/dark: blur 16, grain 0.065/0.08, tint from the surface tokens (bars 60/55%, overlays 88/94% because they sit over arbitrary content).
- **Grain** is the existing tile, never generated at run time. On web the page's fixed grain layer already covers header and sidebar, so only surfaces above it carry their own.
- **Fallback** (no support, reduced transparency, print, high contrast, or mobile `LpgGlassPolicy.blur` off): nearly solid tint plus the same grain.
- **Contrast:** header/sidebar sit over the page only (>= 6.9:1 secondary text light, 5.3:1 dark). Overlays are tinted so secondary text stays >= 4.5:1 over realistic backdrops; the dark overlay reaches 4.3:1 only over a mid-grey/white backdrop because the existing dark secondary text colour is itself only 5.4:1 on the page.

**Consequences:** Live blur costs raster time on low-end phones and was a prior jank source; it is limited to a few small surfaces and has one switch (`LpgGlassPolicy.blur`). Mobile has no saturation boost (no backdrop colour filter in Flutter). Device performance is unmeasured at merge time.

**Alternatives Considered:** a pre-blurred snapshot (what mobile did; drops frames on open); blur on cards (too many layers); runtime noise (cost, flicker).

## ADR-075: Dashboard Charts Use Apache ECharts, Behind Our Own Wrapper, Loaded Only Where Drawn

**Status:** Accepted (2026-11-19). Supplements ADR-028 (PrimeNG primary; AG Grid Community only). Research: `docs/research/dashboard-revamp.md`.

**Context:** The Home dashboard needs animated bar, line/area, bullet and histogram charts (later heatmap, Sankey, timeline) that work in light, dark and high-contrast themes, with a text and table alternative. Chart.js (via PrimeNG `p-chart`) covers only core types, is canvas-only, and was loaded whole. AG Charts Community puts heatmap, gauge, treemap and Sankey behind Enterprise. ApexCharts' licence needs sales contact for a multi-tenant SaaS.

**Decision:** Apache ECharts 6.1 (Apache-2.0), imported from `echarts/core` with only the chart types used and the SVG renderer, behind our own `ChartComponent` in the secondary entry point `@lpg/shared/ui/charts` (never re-exported from the main barrel, same pattern as the data grid). Widgets are loaded with `@defer`. Colours are read from the design tokens by one shared `ChartThemeService`; no hard-coded colours. Every chart has a text alternative and a "View as table" view.

**Consequences:** The chart chunk is about 173 kB transferred (605 kB raw), loaded only on Home. Chart.js stays until the licence page is migrated. ECharts has no documented keyboard navigation, so the table view and the "see all" link are the keyboard route. Dedicated chart design tokens and a per-theme contrast test are still to do.

**Alternatives Considered:** Chart.js plus plugins (smaller, but no Sankey/treemap, canvas-only); AG Charts (Enterprise-gated types); ApexCharts and Highcharts (licence cost/terms); `ngx-echarts` (a verified drop-in if we would rather not own about 100 lines of wrapper).

## ADR-076: Sign-In Security Events Go to the Audit Log; Every Domain Event Gets One Log Line

**Status:** Accepted (2026-11-23). Builds on the generic audit hook (`persistence/audit.py`) and the explicit `AuditTrail` (DA-24).

**Context:** The audit log already recorded every data change made in a Unit of Work (orders, payments, handovers) and explicit staff-management actions. Sign-in traffic left no trace there, because login, OTP, refresh and logout run before any tenant context exists and use no Unit of Work. Domain events (order placed, delivered, payment collected, ...) were dispatched but never logged.

**Decision:** (1) A `SecurityEventRecorder` port (`application/audit/security_events.py`) is called by the login, OTP request/verify, refresh, logout and password-reset use cases. Its SQLAlchemy implementation writes a structured `security_event` log line first, then one `audit.audit_log` row (`entity_name = auth_session`, actions `auth.*`) in its own short transaction, and never raises into the sign-in flow. An event with no known tenant (unknown email) is stored under the platform sentinel tenant, readable only by the Platform Console. Token refresh is logged but not persisted, because it fires every few minutes per device. (2) `CorrelationIdMiddleware` binds `client_ip` and a sanitised `user_agent` into the log context, so every log line and audit row carries them with the correlation id. (3) `DomainEventDispatcher` writes one `domain_event` log line per dispatched event with its ids, status and amounts (free text and collections are left out).

**Consequences:** No migration. Emails and phone numbers are stored masked; passwords, OTPs, tokens and hashes are never passed in. `client_ip` is the direct peer address, so behind a reverse proxy it is the proxy's address until `X-Forwarded-For` handling is decided (same limitation as the rate limiter). Order, payment and handover changes keep being audited by the generic hook; the new log lines make them searchable by event name.

**Addendum (2026-11-23):** (4) The generic audit hook now also writes one `data_change` log line per recorded change, so every module's writes are searchable in the logs even when the aggregate raises no domain event. (5) A change made by a background job is attributed to `System: <job_name>` instead of a bare "System". (6) Read access to personal or regulated data is recorded through the same recorder as `access.*` actions: a customer's KYC documents, the GST/sales/driver/consumption reports and printed invoices (`api/v1/dependencies/access_log.py`). The record is made only after the permission check passes. Creating a customer or driver phone login was already audited by the hook (the login is an ordinary ORM row); a test now pins that.

**Alternatives Considered:** Persisting every refresh (rejected: table growth); writing failed-login rows only to logs (rejected: the admin Audit Log is where office users look); a separate security table (rejected: duplicates the viewer, filters and RLS).

## ADR-077: Modules Are Off by Default, Switched On Per Agency and Gated by Request Path

**Status:** Accepted · 2026-11-25

**Context:** A super admin needs to decide which parts of the product each agency sees. The first version (ADR-070 era, `platform.tenant_module_setting`) listed three modules that were on unless switched off, and enforced them with a decorator on each router, which meant a forgotten decorator left a route open.

**Decision:**
- The catalog of 14 switchable modules lives in code (`domain/license/modules.py`) with a group, the modules each one needs (`requires`) and the API paths it owns. No migration is needed to add a module.
- **A module is off unless an `enabled = true` row exists.** A new agency starts with nothing on (amended 2026-12-03: it starts with every module except the extras; see the addendum below). Home, Notifications, Settings and the Administration screens (branches, godowns, cylinder types, pricing, users, employees, audit log) are always available so the agency admin can sign in and be set up.
- One dependency, `require_module_access`, is attached when each module-owned router is included in `app.py`. It maps the request path to a module (`module_for_path`) and answers 403 `MODULE_DISABLED` when that module is off. Route-level decorators are gone, so a new route is covered by its path.
- Dependencies are enforced on write: a module cannot be switched on before the modules it needs, nor off while a module that needs it is on. The Platform Console greys out a locked switch and says why; Turn all on / Turn all off apply the switches in dependency order.
- Migration `d9e1a3b5c7f2` writes `enabled = true` for every existing agency and module that has no row, so nothing changes for agencies that already exist. Dev and demo seed scripts switch every module on.
- The dashboard hides sidebar items, guards routes and hides Home tiles for modules that are off. Until the list has loaded, or if it fails to load, nothing switchable is shown; the API remains the authority.

**Alternatives Considered:** Keeping modules on by default (rejected: contradicts the requirement that a new agency sees nothing until configured); a decorator per route (rejected: easy to forget); tying modules to licence plan tiers (rejected: modules are an operator decision per agency, independent of licensing).

**Addendum (2026-11-26, owner decision):** Orders requires Inventory as well as Customers. Only cylinders with filled stock can be booked (`application/order/orderable.py`), and stock is recorded through Inventory, so Orders without it could leave an agency unable to book anything. Dispatch and Invoices need Inventory through Orders. Migration `e4b7c9a2d513` switches Inventory on for any agency that has Orders on. Rejected: skipping the stock check when Inventory is off, which would accept bookings for cylinders the agency may not have.

**Addendum (2026-12-03, owner decision):** A new agency starts with every module on except three extras: AI Command Center, Scales and Cylinder Units (`ToggleableModule.on_for_new_agency = False`). `ProvisionTenantUseCase` switches the others on (`SwitchOnNewAgencyModulesUseCase`) right after committing the tenant, in the tenant's own scope; if that fails, the half-created tenant is closed like a failed invite. The module list in the API carries `on_for_new_agency`, and the Platform Console's "All modules" switch turns on only those modules (it still turns every module off), so the extras are always switched on one by one. Before this, a new agency started with nothing on and "All modules" switched on all 14, which is how the extras ended up visible. Existing agencies keep their switches; nothing is migrated. Rejected: keeping new agencies empty and only changing "All modules" (the owner wants a new agency ready to use).

**Not covered yet:** online-payment and payment-profile endpoints (they share a router with unauthenticated gateway webhooks) and the WhatsApp assistant are not switchable.

## ADR-068: Uploads on the Server's Own Disk

**Status:** Accepted (2026-11-25). Supersedes the S3-compatible adapter of ADR-030 and the production object-storage deferral.

**Context:** Each agency is hosted on its own server, and the production object-storage settings (`LPG_STORAGE_*`, a DigitalOcean Space) were never configured, so KYC, delivery-photo and certificate uploads failed with 503. Requiring a separate paid service and four secrets per agency was not worth it.

**Decision:** (1) `LocalDiskFileStorage` implements the unchanged `FileStorage` port over `LPG_STORAGE_LOCAL_DIR` (a persistent Docker volume, `uploads-data`, in production). Keys are relative paths, validated against traversal. (2) Nothing is served publicly: `FileStorage.url()` returns a short-lived HMAC-signed link to `GET /files/view` (key derived from `LPG_KYC_ENCRYPTION_KEY`, or `LPG_STORAGE_URL_SIGNING_KEY`), and the original downloads through `GET /files/download` with normal authentication and tenant scoping. (3) Raster images are stored as the untouched original plus a WebP copy (long edge 1600 px, quality 80, kept only if smaller); views use the copy, downloads and OCR use the original; PDFs and undecodable files (HEIC) are stored as they are. (4) `GET /files/usage` and a low-free-space warning in readiness give disk visibility.

**Consequences:** No storage secrets; deploys never wipe uploads because the volume persists. The disk is the only copy, so backups matter (DEPLOY.md). Moving to an object store later means adding another adapter behind the same port. MinIO, moto and `aioboto3` were removed.

**Alternatives Considered:** Keeping S3 as the default (rejected: extra service and credentials per agency); public static serving of the directory (rejected: KYC documents must be authenticated).

## ADR-078: Dashboard: One Shared Frosted Background, No Live Blur

**Status:** Superseded by [ADR-082](#adr-082-dashboard-solid-surfaces-no-transparency) (2026-12-03). Was: Accepted (2026-11-25, owner request). Supersedes ADR-074 for the web dashboard. Amended by [ADR-081](#adr-081-dashboard-calm-grain-background-glass-only-on-drawers) (2026-12-03): new background image, nearly solid cards, and a live blur on drawers and the phone sidebar.

**Context:** Tables, panels and overlays painted their own backgrounds (a data grid alone stacked several solid layers over the frosted page), so the app did not read as one surface. The owner asked for a single frosted, grainy background that every element shares, without extra layers, for performance.

**Decision:**
- **One background** (`--app-backdrop`, dashboard `styles.css`): page tint, four soft brand glows, a sheen and the grain. The grain's strength is baked into the tile's alpha; the second full-window grain layer, the haze textures and the per-overlay grain layers are gone.
- **One see-through surface** (`--surface-pane`) for sidebar, header, cards, tables and page panels. Inside the page, drawers and dialogs the three surface colour tokens are remapped to the pane or a faint wash, so feature screens need no changes.
- **Overlays are opaque copies of that look**, so page text never shows through them: drawers and the phone sidebar use pane + background (`--app-panel`); dialogs, menus, dropdowns, toasts and the command palette use pane + grain + tint without the window-sized glows (`--app-float`).
- **No `backdrop-filter` anywhere.** The frosted look comes from the soft background.
- **One exception:** the data grid header is a solid colour per theme, because AG Grid keeps it in a sticky strip over the scrolling rows.
- High contrast and reduced transparency use solid panes.
- **Readability first** (owner feedback, 2026-11-25): grain strength halved, the light pane raised to 72% white, darker secondary text and borders in both themes, a separate placeholder colour, and control borders at 3:1 or better. The header no longer has its own compositor layer (`translateZ(0)`), which can soften text on Windows.

**Consequences:** Fewer painted layers and one definition to change. Overlays do not blur what is behind them. `background-attachment: fixed` was tried to line overlays up with the page and does not hold on PrimeNG overlays. Frame times were not measured for this change; live blur was already off on the header, sidebar, drawers, dialogs and menus, so a large speed difference should not be assumed.

**Alternatives Considered:** see-through overlays with live blur (costs scroll performance, and showed text sharp through a dropdown while it faded in); see-through grid header (row text shows through the column names).

## ADR-079: Cylinder Types Come From a Standard Size List

**Status:** Accepted (2026-11-26, owner decision). Supersedes the "configurable sizes" part of D-04 (see D-43).

**Context:** Agencies could type any cylinder name and weight, which produced records such as `19KG_Domestic`, a 19 kg cylinder labelled domestic. The owner wants only industry sizes, picked from a list.

**Decision:**
- The list lives in code (`domain/tenant/cylinder_catalog.py`) with a stable code, name, category and gas weight. It follows the sizes IndianOil and HPCL publish.
- A type is created with a `size_code`; name and weight come from the list. Each size is added once per agency.
- **No migration and no size column.** A record is on the list when its name and weight both match an entry; the API reports `size_code` and `category` from that match. Renaming a list entry would take existing records off the list.
- A type that orders, stock records, prices, invoices, the cylinder ledger or compliance records refer to keeps its size and cannot be deleted; it can be deactivated. The exception is an older off-list record, which may take a list size of the same weight. Delete is a soft delete. *(Amended 2026-11-27, feature 71: every new cylinder now gets a price, so a price on its own no longer stops a delete. It still fixes the size. Orders, stock records, invoices, OMC rate updates, the cylinder ledger and compliance records still block both.)*
- A unit test fails if a table gains a `cylinder_type_id` column without being added to the in-use check.
- The free-text rename and weight endpoints are removed.

**Consequences:** A size missing from the list needs a release. Older records keep working and the dashboard asks for them to be fixed. The in-use check and the delete are not one locked step, so a record written at the same moment could point at a deleted type. The category is not yet used to pick GST or to refuse a domestic cylinder for a commercial customer (audit TAX-1).

**Alternatives Considered:** A platform-wide size table that a super admin edits (rejected for now: the sizes rarely change); a `size_code` column with a data migration (rejected: hand-typed names cannot be mapped to a category safely); keeping free text with suggestions (rejected: does not stop wrong sizes).

## ADR-080: Per-Agency WhatsApp Setup

**Status:** Accepted

**Context:** ADR-055 read one Meta access token, app secret and verify token from server environment variables, and mapped a receiving number to its agency through a Tenant Configuration key. Every agency has its own WhatsApp Business number (and can have its own Meta app), so connecting a number needed a deploy and a database edit.

**Decision:**
- Each agency saves its phone number ID, optional business account ID, access token and app secret in `messaging.whatsapp_credential` (one row per tenant, row-level security). Agency admins (`tenant:configure`) edit them in Settings > WhatsApp. The phone number ID is unique across agencies, so a number belongs to one agency.
- The access token and app secret are Fernet-encrypted with the existing `LPG_KYC_ENCRYPTION_KEY` (as in ADR-067), write-only through the API, and redacted in the audit log. The verify token is generated by the server, stored in clear and shown for copying: it only answers Meta's subscription handshake and protects no data.
- Each agency has its own webhook, `GET/POST /api/v1/webhooks/whatsapp/{token}`. The opaque token maps to the tenant through the `SECURITY DEFINER` function `messaging.whatsapp_credential_resolve_tenant`; that agency's verify token answers the handshake and its app secret checks `X-Hub-Signature-256` over the raw body. Only messages addressed to the agency's saved number are queued, so one agency's secret cannot inject messages into another. The token and verify token can be rotated together.
- The queued job carries the tenant and replies with that agency's access token. The token-less shared routes and `LPG_WHATSAPP_*` settings remain for a platform-run number.
- "Test connection" reads the number's display name from the Graph API with the saved token, so a wrong token or number ID is found before a customer messages.

**Amendment (2026-12-31):** the "Answer customers on WhatsApp" switch is the only switch for an agency with its own number. The `whatsapp_ai_enabled` Tenant Configuration key (ADR-055) now applies to the shared platform number only. Before this, such an agency also had to set the key, and the settings page showed "Connected" while nothing was answered. An agency that had set the key to false but left the switch on is now answered.

**Consequences:** Agencies onboard their own number without a deploy. Losing `LPG_KYC_ENCRYPTION_KEY` also loses saved WhatsApp tokens (agencies re-enter them). Message templates, proactive messages and Embedded Signup are not part of this change. Feature: `planning/features/72-whatsapp-settings`; security follow-ups: `planning/features/72-whatsapp-settings/SECURITY.md`.

## ADR-081: Dashboard: Calm Grain Background, Glass Only on Drawers

**Status:** Superseded by [ADR-082](#adr-082-dashboard-solid-surfaces-no-transparency) (2026-12-03). Was: Accepted (2026-12-03, owner request). Amends [ADR-078](#adr-078-dashboard-one-shared-frosted-background-no-live-blur).

**Context:** The owner asked for a modern glass look with a grain background that still looks professional. The blue, coral and violet mesh behind the dashboard competed with the data: it tinted the light sidebar pink, and see-through cards changed colour down the page. The light theme's action colour was navy while the dark theme's was bright blue. A preview offered two strengths; the owner chose the quieter one (Subtle) and asked for dark mode to be quieter still.

**Decision:**
- **Background:** still one baked image per theme (ADR-078), now a neutral page colour with faint brand glows at the edges and a fine monochrome grain. Light: glows about 11%, grain about 3 levels. Dark: glows about 4%, grain about 2 levels. `scripts/make-app-backgrounds.py` rebuilds both images. A CI check keeps each image under 160 KB.
- **Cards and tables are nearly solid:** 92% white in light mode and 95% in dark mode, with no blur. The header, sidebar and page panels use the shared pane at 72% (light) and 84% (dark), also without blur. In this shell the page scrolls beside and below the header and sidebar, not under them, so a blur there would cost paint time and show nothing.
- **Glass only on drawers and the phone sidebar:** they slide in over the page, so they get a live `backdrop-filter` (`--glass-blur`: 18px, saturation 140% light and 115% dark) over a tint (`--surface-glass`: 86% light, 90% dark). Nothing scrolls behind them while they are open. Dialogs, menus, dropdowns and toasts stay opaque, as ADR-078 decided. High contrast and reduced transparency set the blur to `none` and the tint to a solid colour. Browsers without blur keep the opaque panel. A CI check allows `backdrop-filter` only through `--glass-blur` in the dashboard `styles.css`.
- **Scrim:** the mask behind drawers and dialogs is a token (`--overlay-mask`), lighter in light mode (32% slate) so a glass drawer over it stays white. Dark mode keeps 60%.
- **One brand blue:** the light theme's action colour, focus ring, active menu item, avatar and filled button move from navy `#162b66` to `#2864cc`, the filled-button blue dark mode already used. White text on it is 5.5:1, and as text it is 5.0:1 or better on every light surface.

**Consequences:** The page reads calmer and lines up between themes. One live blur is on screen only while a drawer is open; its cost on low-end machines has not been measured. Scrolling tables is not affected, because no scrolling content is blurred and cards only became more opaque.

**Alternatives Considered:** the Rich strength from the preview (more colour and a stronger blur; the owner chose Subtle); making the page scroll under a frosted header (a blur on every scroll frame, the cost that ADR-078 removed); glass dialogs (a pinned footer inside a dialog would need its own blur to hide what scrolls under it).


> **Amended 2026-12-03 (owner request, feature 79):** buttons in a filter bar (`.data-toolbar`), small ones too, are as tall as the selects and inputs beside them (`--component-control-height`); Dispatch's Kanban / Table buttons were 29px next to 43px fields. Page actions in the breadcrumb row and buttons in drawers and dialogs stay compact (`--component-action-height`, 2rem, 12px labels), as this ADR decided: making them control height too was tried the same day and reverted at the owner's request. The search box at the top of a dropdown runs edge to edge with an underline only (Material style); a thicker underline in the action colour is its focus indicator.
---

## ADR-082: Dashboard: Solid Surfaces, No Transparency

**Status:** Accepted (2026-12-03, owner request). Supersedes [ADR-078](#adr-078-dashboard-one-shared-frosted-background-no-live-blur) and [ADR-081](#adr-081-dashboard-calm-grain-background-glass-only-on-drawers).

**Context:** With the glass look of ADR-081 live, the owner could not see the glass: cards were 92–95% solid and the drawer blur barely showed. A trial with see-through cards and frosted drawers and dialogs showed that a blur is only visible over detailed content, which our soft background does not have. The owner chose solid surfaces "like modern enterprise applications" instead.

**Decision:**
- **Page:** one plain colour, `--app-canvas` (light `#f3f4f6`, dark `#0b1118`, high contrast `#ffffff`). No background image: `app-bg-{light,dark}.webp` and `scripts/make-app-backgrounds.py` are removed.
- **Surfaces:** solid. `--surface-pane` (light `#ffffff`, dark `#101720`) for the header, sidebar, tables, page panels, drawers, dialogs, menus, dropdowns and toasts; `--component-card-background` (the same colours) for cards. No shadow on cards.
- **No blur:** no `backdrop-filter` anywhere. `--surface-glass` and `--glass-blur` are removed, and so is the reduced-transparency override, which has nothing left to change.
- Kept from ADR-081: the brand blue `#2864cc`, the scrim token `--overlay-mask`, and the edge and line tokens (still named `--glass-*`).
- `ui-conventions.spec.ts` fails on any live blur, and on a see-through page, pane or card colour.

**Consequences:** The dashboard reads like other enterprise applications: grey page, white panels (dark: near-black page, dark-grey panels). Nothing is blended while scrolling. Two images (about 195 kB) no longer download. Faint washes of the text colour (`--surface-inset`) still mark rows and bands inside a surface; they sit on a solid surface, so nothing behind shows through.

**Alternatives Considered:** see-through cards with frosted drawers and dialogs (tried; the blur was hard to see and the owner preferred solid); a frosted header that the page scrolls under (the usual way to make a blur visible, at the cost of a blur on every scroll frame; not wanted).

**Amendment (2026-12-03, owner request, feature 80):** no shadow on the sidebar either: the round collapse button on its edge loses its small shadow and keeps its border. Our styles add no blur, but PrimeNG's own blur on toasts is kept (owner request). Tried the same day and dropped, because the owner prefers the colours already deployed: a brand-navy sidebar (with blue, white and flame-orange selected items) and navy primary buttons. The sidebar, selected item and buttons stay as before: white sidebar, brand-blue selected item and buttons.

## ADR-083: Route-Based Dispatch: Routes Carry a Path, Customers Map to Them Automatically

**Status:** Accepted for phase 1 (2026-12-14, owner). Proposed on 2026-12-13 from the owner's request; the plan is [`planning/features/82-route-based-dispatch/PLAN.md`](../../planning/features/82-route-based-dispatch/PLAN.md). Phases 2 and 3 are planned, not accepted.

**Context:** Dispatch was built for households: each order is assigned to a driver and van by hand. A commercial agency plans a route from point A to point B each morning, and every order along it should join that route. Today a `Route` is a driver, van, branch and date with no geography, so an order cannot be matched to it, and the office assigns each order through four overlapping paths.

**Decision:**
- The existing `Route` aggregate is extended, not paralleled: a route number, start and end points, optional via points, the driving path, a corridor width, a cutoff time and an optional `repeat_of`. A route is created each day; repeating one is a copy with a new number.
- A confirmed order is matched to a route by a pure domain service (`RouteMatcher`), first rule that applies: the customer's fixed route; the address point within the corridor of an open route's path for the date; the same pincode; otherwise the Unrouted queue. The match also runs when a route is created or changed, so orders waiting for a not-yet-created route are picked up. Distance uses haversine, as `route_optimization.py` does; no spatial database extension is added.
- A delivery address needs a six-digit pincode and is geocoded when saved. Addresses without a location are listed for the office to fix, never blocked.
- Place search and the driving path sit behind ports (`PlaceSearchPort`, `RoutePathPort`) with adapters chosen by configuration, the same pattern as `FileStorage` and `ModelGatewayPort`. The first adapter is LocationIQ's free plan, with one platform key in backend configuration; Google Maps Platform is an optional adapter, and self-hosted Photon and OSRM are the recorded later move. The backend makes the calls; no provider key goes in the web bundle.
- One action, Load & depart, builds the load from the orders on the route and starts the trip. Stock is reserved against that planned load. The ten order statuses (D-07) are unchanged; `assigned` and `ready_for_dispatch` change automatically.
- The feature is a per-agency module (`route_management`). Agencies without it keep the current flow.
- Phase 2 adds dated unavailability, an `interrupted` route state, relief crews, next-day rescheduling with stock back to the godown, and an incident record. DO-23 (one open trip per crew) becomes one per crew per shift, to match D-22; this needs the owner's sign-off.

**Consequences:** Admins handle exceptions only. Matching is deterministic and explainable, and its quality depends on address quality, hence the pincode rule and the fix-up list. The provider is replaceable. The free plan allows 5,000 requests a day and 2 a second, shared by every agency on the one key, so the search box waits after the last keystroke, asks for three characters, caches results for at most 48 hours, shows "Search by LocationIQ.com", and falls back to typing the start and end when the limit is hit. Whether search-as-you-type is included in the free plan is not yet confirmed. Liability and reporting duties after an incident are not decided and are not encoded.

**Alternatives Considered:** a separate route-template aggregate with default crews (rejected: the owner says routes are not repeated in general, and a copy covers repetition with one concept fewer); matching by pincode only (simple and exact, but cannot place customers "between A and B" and fails on large pincodes); matching on a drawn polygon (more precise, harder for an admin); a spatial database extension (not needed at this scale); calling Google from the browser (exposes the key); Google as the first adapter (the owner chose the free plan; Google's terms also limit storing place data).

**Amendment (2026-12-14, owner):** corridor 3 km either side by default, adjustable per route; an order after the cutoff moves to the next day and the customer is told; old addresses without a pincode go on a fix-up list; crew substitution is tap-to-confirm first; the DO-23 change waits for phase 2; liability after an incident stays undecided and only the neutral incident record is built.

**Amendment (2026-12-15, owner):** the alternative "a separate route-template aggregate" is reversed by [ADR-084](#adr-084-master-routes-an-agency-keeps-its-routes-and-starts-them-each-day). The rest of this decision stands.

---

## ADR-084: Master Routes: An Agency Keeps Its Routes and Starts Them Each Day

**Status:** Accepted (2026-12-15, owner). Amends ADR-083; plan: [`planning/features/82-route-based-dispatch/PLAN.md`](../../planning/features/82-route-based-dispatch/PLAN.md), "Master routes".

**Context:** ADR-083 made a route one day's trip and chose "copy to another day" for repetition. The owner says an agency's routes are mostly the same every day: the admin should create the routes once, then each day start them, confirm the driver and van, and have the right customers and orders on them, without rebuilding anything.

**Decision:**
- A **master route** is a new aggregate (`delivery.master_route`) per agency: a name, a branch, a start, an end, via points, the driving path, a corridor width, covered pincodes, a default cutoff time of day, and an optional default driver and van (suggestions only). It can be deactivated, never deleted.
- A **trip** (the existing `Route`) is one day's run of a master route. Starting a master route for a date creates a trip that copies its road and rules, takes the day's driver, van and cutoff (defaults from the master, each changeable), and records `master_route_id`. A trip can still be made with no master route ("one-off route"), and existing trips stay as they are.
- **Standing customers:** an admin links a customer's delivery address to one master route (`delivery.master_route_member`, one master route per address). This is the "fixed route" rule of ADR-083, now stored. When a trip of that master route exists for the order's day, the order goes to it first; otherwise the road and pincode rules apply as before. The admin can still add or remove orders on a day's trip.
- Orders waiting for a trip are mapped when a trip is started (the existing `RoutePlanned` sweep), so a day's standing customers fill their trip by themselves.
- `repeat_of` and "Copy to another day" stay for one-off routes.

**Consequences:** The admin sets a road up once, and a day's work is "start the routes, confirm the crews". The matcher gains a master-route identity on trips and a standing-member lookup on orders. More tables to isolate (both get row-level security). Editing a master route changes future trips only; a trip already started keeps what it copied.

**Alternatives Considered:** keeping only "copy a trip" (rejected by the owner: it asks the admin to find and copy yesterday's trip every day); a master route that fixes the driver and van (rejected: crews change with leave and breakdowns, so they are suggestions); linking whole customers instead of addresses (rejected: a commercial customer's addresses can lie on different roads).

**Amendment (2026-12-15, owner, after trying it on the server): simpler.** Master routes are a module of their own at `/routes`, apart from Dispatch. A master route is now **a name and a road** (start, end, via points), plus its standing customers. It no longer carries a usual driver and van, a distance from the road, covered pincodes or a cutoff time in the dashboard: the driver and van are chosen each time a route is started, and orders close at the agency's usual time. A trip of a master route takes the customers linked to the route and the orders staff add by hand; **it does not gather orders by the road or by pincode**. Those two rules (ADR-083) remain for one-off routes only. Starting a route is done in Dispatch only. The now-unused master route fields (`default_driver_id`, `default_vehicle_id`, `corridor_km`, `covered_pincodes`, `cutoff_time`) and the "trips today" count stay in the backend until a cleanup migration drops them (planning/features/82-route-based-dispatch/TASKS.md). This supersedes the parts of the Decision above that give a master route a corridor, pincodes, a cutoff and a default crew, and say a trip applies the road and pincode rules after the standing customers.


**Amendment (2026-12-16, owner): customers on the form, an advisory range, and landmark ends.**
- **Customers are set with the route.** The New/Edit form has a "Customers on this route" section: the admin searches customers and adds any number; every address of a picked customer joins. Create and update take `address_ids`; an update sets the whole list (adds the missing, removes the absent) and the one-master-per-address rule still refuses an address that rides another route. The details drawer still adds and removes one at a time.
- **Range alert, not a rule.** Each customer address is checked against the road: the straight line start, via points, end, with a **fixed 3 km** reach (`MASTER_ROUTE_RANGE_KM`, no setting on the form). The result is `inside`, `outside` (with the distance) or `unchecked` (the address has no map pin, or the road has an end that is not on the map). Outside and unchecked addresses are still kept, with a warning on the form and a chip in the list; nothing is blocked. The straight line is used, not the drawn path, so the answer is the same before and after the route is saved. `POST /route-management/master-routes/check-customers` answers this for the form (it has no saved route yet); `GET` of a master route marks its members the same way.
- **Landmark ends.** When place search is down or its daily limit is used, Start and End can be a **landmark**: a "place or landmark" and an optional city, standardised to one label ("Kondhwa, Pune"), with an optional pasted map position ("18.52, 73.85"). A point may therefore have **no coordinates** (both or neither, and then a non-blank label: database check `ck_master_route_points`). The route's details show "Not on the map yet" with **Find on map**, which looks the label up once search works and saves the position. Until then its customers are `unchecked`.
- **Where an unlocated point is allowed.** Only on a master route and the trips started from it. A one-off route still needs both ends on the map, and a trip with an unlocated end has no driving path (`_path_for` skips routing).
- Migration `e5b9c3d7f104` makes the master route's four coordinate columns nullable, adds `ck_master_route_points`, and relaxes `ck_route_plan_complete` on `delivery.route`. Its downgrade refuses to run while landmark rows exist, rather than deleting them.

**Amendment (2026-12-17, owner): delete.** "Never deleted" is relaxed. A master route **no trip was ever started from** (any day or state) can be deleted: `DELETE /route-management/master-routes/{id}` (`routes:manage`, 204), with a confirmation in the dashboard; its customer links go with it (`ON DELETE CASCADE`), so those addresses are free to join another route. Migration `a2d7c4e9b186` grants the application role DELETE on `delivery.master_route` (it had SELECT, INSERT and UPDATE only). A master route with trips cannot be deleted (409, naming the route and the trip count): a trip remembers its master route, and the database would otherwise set that link to null and lose it. It can only be switched off.

**Amendment (2026-12-17, owner): save trips ahead; DO-23 is per day.** The owner wants to create and save trips before starting them, with the same driver and van on several days. DO-23 changes from "one open trip per driver and per van" to **one open trip per driver and per van per day**: a saved (planned) trip blocks that crew only on its own day (409 `DRIVER_ALREADY_ON_TRIP` / `VEHICLE_ALREADY_ON_TRIP`, now naming the day). The crew check is `RouteRepository.find_open_route`, filtered by day. A second guard sits at **Start trip** (load and dispatch of a planned trip): the driver and the van must not be out on another trip (loaded or on the road), so saving ahead never puts a crew in two places. The driver's "current trip" (`get_active_route_for_driver`) still prefers the one on the road, then a loaded one, and now the planned trip nearest today. The per-shift version of DO-23 (phase 2, D-22) is unchanged. In the dashboard, Dispatch's header button is **Create a trip** (drawer "Create a trip", "Save trip" and "Save and add another"); a saved trip's card has **Start trip**.


## ADR-085: Online Payments: The Webhook Decides, the Redirect Only Informs

**Status:** Accepted (2026-12-29, owner). Builds on ADR-053 (Razorpay payment links) and ADR-067 (per-agency accounts); plan: [`planning/features/88-payment-result-and-records/PLAN.md`](../../planning/features/88-payment-result-and-records/PLAN.md); rule: BR-39.

**Context:** A customer who paid a Razorpay link was never sent back to us, a failed try was not recorded, the Razorpay payment id was stored but never shown, and an invoice's online payment line had no reference. The owner wants the customer returned to the dashboard or the app, and Razorpay's response kept and shown to staff and, where needed, the customer.

**Decision:**
- **The server decides, the browser only informs.** A payment is `paid` only from a verified webhook or a server-side fetch of the link. The redirect's query string is a browser address anyone can type, so it never changes state and its status is never displayed.
- **A public result page** (`/payment-result`, outside sign-in, `noindex`) is where the link's callback sends the customer. It calls `GET /api/v1/payments/result` (rate limited, `Cache-Control: no-store`), which finds the agency from the online payment id with a `SECURITY DEFINER` function (the pattern of the webhook token lookup), verifies `razorpay_signature` (HMAC-SHA256 with the agency's key secret over `payment_link_id|reference_id|status|payment_id`), refreshes from Razorpay while pending, and answers with a small public result. Any failure gives the same neutral answer. The signature formula is Razorpay's documented one and is confirmed against real test-mode redirects in task 10 of the plan.
- **Each notice is logged once.** An append-only `accounting.online_payment_event` table, unique on `(provider, provider_event_id)` with RLS per agency, records applied, ignored, duplicate and unknown-link outcomes. The kept payload is built from an **allowlist** (`minimise_event`), so contact details never reach the database and new Razorpay fields are dropped by default.
- **Key fields live on the payment** (`acquirer_reference`, `method_detail`, `failure_code`, `failure_reason`, `failed_attempts`, `last_failed_at`); the API returns the payment id, method, failure reason and failed-try count but not the acquirer reference. The invoice payment line takes the Razorpay payment id as its reference.
- **`payments:audit`** is a new permission (super admin, agency admin, accountant, on roles and on existing users) for the gateway log endpoint.
- **The callback address defaults** to `<DASHBOARD_URL>/payment-result` when `LPG_PAYMENT_LINK_CALLBACK_URL` is blank and the dashboard is on https.
- **Customer app (phase B):** the result page offers "Open the app" through Android App Links (`/app/orders/<id>`, verified by `/.well-known/assetlinks.json` on the dashboard host, which names the app's signing key); the order screen derives the open payment from the server's list and re-checks it, storing nothing on the phone. iOS Universal Links are out of scope for now. The public result answer names the order id only when the redirect signature verified.

**Consequences:** Failures are recorded only once an agency ticks `payment.failed` in its Razorpay webhook (the settings page now lists four events and says so). The public endpoint is the one new unauthenticated read; it is rate limited, reveals nothing without a valid signature, and its query string is redacted from logs. The log grows without a purge, like the audit log.

**Alternatives Considered:** trusting the redirect's status (rejected: forgeable); storing Razorpay's whole payload (rejected by the owner: it holds the customer's phone, email and UPI address); recording only successful payments (rejected by the owner); opening the customer app directly with no web page (rejected: WhatsApp and staff links still need a page).

---

## ADR-086: Invoice PDFs Are Rendered by WeasyPrint, With Three Layouts an Agency Chooses From

**Status:** Accepted (2026-12-30, owner). Amends ADR-016 (rendering library) and settles its deferred library selection; plan: [`planning/features/89-invoice-templates/PLAN.md`](../../planning/features/89-invoice-templates/PLAN.md); rule: BR-40.

**Context:** xhtml2pdf, used since Phase 18, supports little CSS: amounts wrapped onto two lines and the rupee sign could not be printed. The customer app drew its own, different PDF without the statutory particulars.

**Decision:**
- **WeasyPrint** renders every PDF (invoice and cylinder label), with the Inter font bundled in the backend package. It needs Pango and HarfBuzz-Subset in the image and in CI, and is imported on first use so a machine without them can still run everything else.
- **The renderer loads nothing external:** only `data:` URLs and the bundled fonts.
- **One template, three layouts** (`clean`, `business`, `household`). An agency picks one for household and one for business customers, an accent colour, what optional blocks show, and a logo and signature (tenant config `invoice_template`; images re-encoded to PNG under `tenant/{id}/branding/`). No free-form editor, so a statutory particular cannot be removed.
- **The apps fetch the server's PDF** (`POST /print-jobs/document`), so there is one invoice.

**Consequences:** The customer app needs a connection to download an invoice. A reprint uses the agency's current look; the amounts and parties are still the ones snapshotted at issue. A developer on Windows needs the Pango libraries to render PDFs locally.

**Alternatives Considered:** keeping xhtml2pdf (rejected: the layout limits are the problem); Playwright/Chromium (rejected: a browser in the API image); per-agency HTML templates (rejected: unsafe to render and able to break the law's required fields).

---

## Deferred Decisions

Decisions deliberately left open, each with a defined trigger point:

| Item | Decide by | Reference |
|---|---|---|
| Azure hosting topology (Container Apps vs App Service vs other) and IaC tool (Bicep vs Terraform) | Before production deployment | ADR-022 · DW-05 |
| ~~PDF rendering library~~ — decided: WeasyPrint | Done | ADR-086 |
| AG Grid Enterprise licence procurement (only if a future feature needs it) | As triggered — no longer a standing Phase 4 blocker | ADR-020 · ADR-028 · DW-08 |
| Supabase production tier (lower tiers pause idle projects) | Before production | ADR-027 · DW-05 |
| WebSocket connection/subscription authorization (Phase 3's `RealtimePublisher` was built without it — needed real Authentication first) | Immediate fast-follow after Phase 6, not tied to a later numbered phase | ADR-015 · ADR-035 |
| MFA for Super Admin | Post-MVP (SRS recommends, doesn't require, for this role only) | 08-security-architecture.md |
| Entra ID SSO — schema seam exists (`identity_user.sso_subject`/`sso_provider`), no working OAuth flow | When an Azure AD app registration and hosting decision exist | ADR-022 |

## Review Cadence
ADRs are reviewed at each major phase gate and annually thereafter in production. Superseded decisions are marked **Superseded**, with a link to the new ADR, never deleted — preserving the historical reasoning trail this document exists to provide. The Phase 0 supersessions above are the first application of that policy; the superseded architecture documents themselves were removed on 2026-12-03 and remain in git history (commit `9a46a307`); see the amendment to ADR-012.

---

## ADR-087: WhatsApp Inbox: Staff Reply From the Dashboard and Take Chats Over

**Status:** Accepted (2026-12-31). Extends ADR-055 and ADR-080.

**Context:** The assistant's chats were stored but nobody could read them or
step in.

**Decision:** The dashboard shows the chats and lets staff with
`whatsapp:reply` answer. A staff reply pauses the assistant for that chat until
someone resumes it, so a customer never gets two answers. Free-form replies are
refused more than 24 hours after the customer's last message, as Meta requires.
Staff send from the agency's own number, or from the platform's shared number
only when that number is routed to the agency.

**Consequences:** A paused chat gets no automatic answer until it is resumed;
the screen says so and the list marks it. Writing after 24 hours would need
approved message templates, which are not built.

---

## ADR-088: WhatsApp Menu: Buttons Follow Fixed Steps, Typed Questions Go to the Assistant

**Status:** Accepted (2026-12-31). Extends ADR-055.

**Context:** Every message went to the model, so a routine booking cost tokens,
failed without an AI key and depended on the customer typing clearly.

**Decision:** A registered customer picks a language once and gets a menu of
WhatsApp buttons and lists. Taps follow fixed steps that call the same customer
tools as the assistant, with no model call; typed questions still go to the
model. A button's id carries the step, so the only stored state is the language
and an awaited complaint description. A confirm button names its quote, so an
old one cannot book a newer order.

**Amendment (2027-01-01):** WhatsApp allows three buttons or a list, never
both, so a longer set shows its first two as buttons and the rest behind
"More options". Labels too long for a button (addresses) stay a list.

**Consequences:** The options are a list in code; changing them needs a
deployment. Menu text lives in three languages in `application/whatsapp/texts.py`,
while errors from business rules are still in English. "Talk to staff" pauses
the assistant and the menu until staff resume the chat.
