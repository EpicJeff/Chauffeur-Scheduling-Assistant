# Usage events: plan

Design: `docs/design/usage-events.md` (approved 2026-12-06). One piece.

## Task 1 (Codex): log, hooks, setting, tests

Files:
- new `chauffeur/services/usage_log.py`
  - `TYPES = {'page_open', 'panel_open', 'app_tab', 'argyle_request', 'editor_save'}`, `CLIENT_TYPES = {'app_tab'}`.
  - `log(type: str, category: str | None = None) -> bool`: refuses unknown type or a category failing `^[a-z0-9]+(?:[-_][a-z0-9]+)*$` / over 32 chars; writes `{"ts": <now, local offset, seconds>, "type", "category"?}` as one line to `<dir>/YYYY-MM.jsonl` under a module lock; returns False and never raises on any error (logs one warning per process).
  - `usage_dir()`: `CHAUFFEUR_USAGE_DIR` env, else `/share/chauffeur_usage` when `/share` exists, else `<data dir>/usage` (beside the database, same as `twin_store`).
  - Retention: on the first write into a new month file, delete `YYYY-MM.jsonl` files older than 13 months in that folder only.
  - Reads `usage_log_enabled` from settings (cached cheaply; setting off = write nothing, return False).
- `chauffeur/models/schemas.py` `Settings`: `usage_log_enabled: bool = True`; `services/settings_registry.py` entry; a toggle on the page the registry points at (hand path).
- `chauffeur/main.py`:
  - middleware: successful (200, `text/html`) GET of a page route in a fixed map → `page_open` with the route slug (`/` → `root`, `/app` → `app`, ...), or `panel_open` when `panel=true` is in the query.
  - `POST /api/usage` `{type, category}`: only `CLIENT_TYPES`, 204 on success, 400 otherwise (also 204 when the setting is off). Auth rule in `services/auth.py`, same tier as the phone app's member reads.
  - `PUT /api/house/twin/plan` success → `editor_save` / `house`.
- `chauffeur/services/agent_router.py` `process_agent_request`: one `argyle_request` per call, skipped when `propose_only`; category `voice` (source voice), `panel` (at_panel), `dm` (source family), `chat` (pwa/admin), else `other`.
- `chauffeur/templates/app.html` view switch (around `currentView = view`): fire-and-forget `fetch(base() + 'api/usage', ...)` with `{type: 'app_tab', category: view}` when the view changes; never throws, never blocks.
- new `chauffeur/tests/test_usage_log.py` (written first).

## Task 2 (Claude review)
Review job against the brief and report.

## Task 3: hub usage block
After landing, `em.py tell hub` with the yaml from the design.
