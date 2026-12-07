# Usage records endpoint

The Product Hub pulls Chauffeur's usage log as records (contract: Product Hub `docs/usage-records.md`). The log already exists (`services/usage_log.py`, [usage-events.md](usage-events.md)); this adds the read side.

## Endpoint

`GET /api/usage/records?after=<cursor>&limit=<1..1000>` with `Authorization: Bearer <token>`.

- Missing, wrong or unconfigured token: 401 JSON, never a redirect. Constant-time compare (`hmac.compare_digest`).
- `limit` missing means 1000; outside 1..1000 or not a number: 400. A malformed `after`: 400.
- 200 JSON `{"records": [...], "next": "<cursor>", "more": bool}`, nothing else.
- Auth table: `('GET', '/api/usage/records', ANYONE, None)`; the bearer check is the route's own, because the caller is the hub, not a member or panel.

## Token

An add-on option `usage_records_token` (schema `password?`), read from `/data/options.json`; `CHAUFFEUR_USAGE_TOKEN` overrides it for dev and tests. Shorter than 32 characters or empty counts as unset, and then every call is 401. The app is public through the tunnel, so this token is the only lock on the endpoint and it opens nothing else.

At landing I generate one value and give it to you once in this chat: paste it into Home Assistant (Chauffeur add-on, Configuration) and into Windows Credential Manager as `product-hub/chauffeur`, then restart the add-on.

## Ids and cursors

The month files are append-only and retention deletes whole months, so a line's place never changes.

- Record id: `<YYYY-MM>:<line number>`, 1-based, for example `2026-12:155`. Stable and unique.
- Cursor: `<YYYY-MM>:<lines consumed>`, for example `2026-12:155` means "after line 155 of December". Start (no `after`, no files yet) is `start`.
- Reading: month files in order from the cursor's month; skip consumed lines; take the rest; then the next month file. A month deleted by retention is simply skipped, so old cursors keep working.
- A final line without a newline is not consumed while it is the newest month (a write may be in progress). Once a later month exists it is consumed.
- Invalid lines (bad JSON, unknown type, ts or category off the hub schema) are skipped but still consumed, so the cursor always advances and a page is never empty with `more: true`.
- `next` covers every line consumed; with nothing new it echoes the current cursor and `more: false`.
- Records carry only `id`, `ts`, `type` and `category` (when present). The log never had free text, and rows are rebuilt field by field so nothing else can leak.

Size: a row is about 100 bytes, so 1000 records is about 100 KB, far under 4 MB. Reading a month file is a few hundred KB at most; no index or table is needed.

## Not changing

Logging, the five types, retention (13 months), the Usage log setting. With logging switched off, the endpoint still serves what was logged.

## Tests

`tests/test_usage_records.py` through TestClient with a temp usage folder:
401 missing/bad/unset/short token and no redirect; page shape and only allowed fields; ids stable across two reads; paging 2,500 rows across two months with `limit=1000` (3 pages, no gaps or repeats); empty page echoes cursor with `more: false`; new rows after the last cursor appear; retention-deleted month skipped; partial last line held then consumed; invalid lines skipped without stalling; bad `limit`/`after` 400. Plus `tests/test_auth.py` for the route rule, and the hub's `usage_conformance.py` run against a local server.

## Pieces

One piece. The day it lands, the hub can pull Chauffeur's use once the token is in both places.
