# Browse models online: plan

Design: `docs/superpowers/specs/2026-12-10-online-model-browser-design.md` (approved 2026-12-10).

## Contract (task 1, done by the manager)

- `chauffeur/static/twin/online_kind.js`: `onlineKind({query, chip, name, tags, categories, size}) -> {kind, from}`, `sizeCheck(kind, size) -> null | {height, fixes:[{label, scale}]}`, `CHIPS`. Test: `tests/test_online_kind_js.py`.
- A size fix is applied through the existing model record `fix` (`{turn: 0, height_m: height * scale}`, `twin_model_parts.validate_fix`), so no new scale field.

### HTTP contract (task 2 builds it, task 3 uses it)

All routes are PARENTS tier in `services/auth.py`.

| Route | Answer |
|---|---|
| `GET /api/house/models/sources/{source}?q=&chip=&cursor=` (`source` = `sketchfab` or `polyhaven`) | `{results: [Row], cursor: str\|null}` |
| `GET /api/house/models/sources/{source}/{source_id}/thumb` | 256 px image (cached) |
| `GET /api/house/models/sources/sketchfab/token` | `{set: bool}` (the token is never returned) |
| `PUT /api/house/models/sources/sketchfab/token` `{token}` | `{set: bool}`. An empty token clears it. |
| `POST /api/house/models/sources/{source}/{source_id}/download` | `{job}`. Refused 400 `Add your Sketchfab API token first.` without a token. |
| `GET /api/house/models/online/jobs/{job}` | `{state: queued\|running\|done\|failed, message, received, total, files: [{name, size}], main, source: Source}` |
| `GET /api/house/models/online/jobs/{job}/files/{name:path}` | The staged bytes (done jobs only). |
| `DELETE /api/house/models/online/jobs/{job}` | Cancels the job and removes its staging. |
| `PATCH /api/house/editor/imports/{asset_id}` gains an optional `online_job` | The server copies that done, unclaimed job's `source` onto the model entry as `source` and marks the job claimed. The client never sends source fields itself. |

`Row = {source, source_id, name, author, licence: {label, url|null}, thumbnail: <thumb route path>, page, triangles, bytes, tags: [str], categories: [str]}`
`Source = {site: 'sketchfab'|'polyhaven', id, name, author, licence: {label, url}, page}`

## Tasks

| # | Task | Maker | Piece |
|---|---|---|---|
| 1 | Contract: online_kind.js + node test, HTTP contract | manager | 1 |
| 2 | Server: model sources, token setting, download jobs, staged files, provenance | codex | 1 |
| 3 | Online panel: editor Online tab + Library Models tab, import through the existing path, kind and size fix, source line, demo shot | gemini | 1 |
| 4 | Piece 1: browser proof with a real token, review, land | manager | 1 |
| 5 | Drop straight in: drag a result onto a wall or floor, ghost, place on add | codex | 2 |
| 6 | Piece 2: browser proof, review, land | manager | 2 |

Detailed briefs live in the build folder (`work/brief-<n>.md`). Gate lists are explicit per brief.
