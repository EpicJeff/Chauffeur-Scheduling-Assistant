# Usage records endpoint: plan

Design: [usage-records-endpoint.md](usage-records-endpoint.md) (approved 2026-12-07). One task, one piece.

## Task 1 (Codex): endpoint, token, ids, cursors, tests

- `chauffeur/services/usage_log.py`: `read_records(after: str | None, limit: int) -> dict` (page builder) and `records_token() -> str | None`.
- `chauffeur/main.py`: `GET /api/usage/records` beside `POST /api/usage`.
- `chauffeur/services/auth.py`: `('GET', '/api/usage/records', ANYONE, None)` above the `POST /api/usage` rule.
- `chauffeur/config.yaml`: option `usage_records_token: ""`, schema `password?` (no version bump; the manager bumps).
- Tests first: `chauffeur/tests/test_usage_records.py` (new). Neighbours: `tests/test_usage_log.py`, `tests/test_auth.py`.

Review: Gemini. Then the manager runs the hub's `usage_conformance.py` against a local server, bumps the version, adds the capabilities entry and updates `usage-events.md`.
