# Usage events

The Product Hub can roll up a local usage log into weekly counts on its Usage tab and hand them to the PM. Chauffeur writes that log.

## What the hub reads

JSON Lines files (`*.jsonl`, any subfolders) in one folder. One row per event:

```json
{"ts": "2026-12-06T18:05:38-05:00", "type": "page_open", "category": "meals"}
```

The hub keeps only `ts`, `type` and `category` (lowercase slug, at most 32 characters) and drops every other field. Weekly counts of 1 and 2 show as `<3`.

## Where the log lives

- The add-on already maps `/share`. It writes to `/share/chauffeur_usage/YYYY-MM.jsonl`, one file per month.
- From the PC, that folder is `\\homeassistant.local\share\chauffeur_usage` (checked: the share is reachable from the hub's machine today).
- Outside the add-on (dev, tests) it falls back to `<data dir>/usage`. `CHAUFFEUR_USAGE_DIR` overrides both, so tests write to a temp folder.
- Retention: files older than 13 months are deleted on the first write of a new month.

## What gets logged (first set)

No person, name, id or free text in any row.

| type | category | where it is logged |
|---|---|---|
| `page_open` | page slug from a fixed map (`home`, `app`, `meals`, `house`, `calendar`, `trips`, `study`, …) | server, on a browser load of a page route; not when `?panel=true` |
| `panel_open` | the board or page slug | server, on a page route loaded with `?panel=true` |
| `app_tab` | the phone app tab slug (`my-day`, `house`, `rides`, …) | phone app, one small beacon per tab switch |
| `argyle_request` | channel: `chat`, `voice`, `panel`, `dm`, `other` | `process_agent_request`, once per request |
| `editor_save` | `house` | the twin editor's plan save, once per save |

Unknown types and categories are refused at the logger (types are a fixed list; categories must match the slug rule), so a typo cannot leak text into the log.

## Shape

- `services/usage_log.py`: `log(type, category=None)`. Appends one line under a lock, never raises, never slows a request (a failed write is dropped and noted once in the log). Reads the on/off setting.
- `POST api/usage` with `{"type": "app_tab", "category": "<slug>"}`: accepts only the client-side types (`app_tab`), returns 204. Auth rule: any signed-in member or trusted place, same tier as the phone app's other reads.
- A setting **Usage log** (on by default) in `settings_registry.py`, shown on the Settings page's privacy section, so it can be switched off by hand.
- With no `/share` or no Home Assistant, logging goes to the fallback folder; nothing else changes.

## Records endpoint

Since v2.499.1060 the hub can also pull the log over HTTP as records with stable ids and cursors: see [usage-records-endpoint.md](usage-records-endpoint.md). The folder read below still works.

## Hub side

After this lands, the Hub's Chauffeur project gets:

```yaml
usage:
  kind: events
  cache: "\\\\homeassistant.local\\share\\chauffeur_usage"
  metrics:
    - {key: page_opens, label: Page opens, unit: count, type: page_open, top: true}
    - {key: panel_opens, label: Panel opens, unit: count, type: panel_open}
    - {key: app_tabs, label: Phone app tabs, unit: count, type: app_tab, top: true}
    - {key: argyle_requests, label: Argyle requests, unit: count, type: argyle_request, top: true}
    - {key: editor_saves, label: House editor saves, unit: count, type: editor_save}
```

That file lives in the Product-Hub repo, so this build asks the Hub to add it rather than editing it here.

## Cost

One file append per event; no package, table or page. A panel logs per page load, not per data refresh.

## Tests

- Logger: row shape, slug and type refusal, month file naming, retention, fallback folder, setting off writes nothing, a write failure does not raise.
- `POST api/usage` through TestClient: accepted type writes a row, unknown type 400, server-only type refused.
- A page route through TestClient writes `page_open`, with `?panel=true` writes `panel_open`.
- `process_agent_request` writes `argyle_request` with its channel (model call stubbed).

## Pieces

One piece: the log, its hooks and the setting land together. The day it lands, the hub can show weekly use once the usage block is added.
