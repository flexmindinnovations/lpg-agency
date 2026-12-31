# Status

Started 2026-12-30.

## 2026-12-30: all tasks built

Verified: backend ruff, mypy, import-linter and OpenAPI check pass; 3141 tests
pass and 1 fails only locally (the database version test wants PostgreSQL 17,
the container has 16). Dashboard tests, lint and build pass; the settings screen
was checked in a browser against a local backend. `api_client` and
`customer_app` analyze and tests pass on Flutter 3.47.9.

Not verified: the backend Docker image build, and Download/Share on a real phone.

Open for the accountant: whether an unsigned (no uploaded signature) invoice is
acceptable, and the HSN digits needed.

Not included: round-off, discounts, cylinder deposits.
