# Status

Implemented 2026-12-31. Not yet tried against Meta or a real model.

| Check | Result |
|---|---|
| Backend `pytest` (unit, integration, tenant isolation; PostgreSQL 16 + Redis) | 3145 passed, 1 failed: the PostgreSQL 17 version check |
| `ruff`, `ruff format`, `mypy --strict`, `lint-imports`, OpenAPI drift | clean |
| Dashboard `nx run-many -t test lint`, `nx build dashboard` | pass |
| Settings > WhatsApp in a browser, faked API | new message renders |

The double-booking test books 2 orders without the row lock and 1 with it.
