# House view picks up editor saves live (piece 5 of robot mower build 92c23c)

Owner ask 2026-12-10: "as much as the twin viewer picks up edits automatically without reloading as I can get."

## Today
- `/house/twin` (twin_view.js `boot()`) reads `api/house/twin` once. Editor saves append a round in `twin_store._append_round` and nothing tells open house views.
- Material catalogue changes already reach open views (`material_watch.js`): one tab per browser holds `api/stream` (Web Lock `chf-material-stream` + BroadcastChannel), panels get `chf-server-update` from nav.
- A twin tab already holds 2 long-lived streams; a third per tab hangs tabs (memory twin-tab-stream-limit). No new per-tab stream.
- `view.rebuild(plan, {yardLater:true})` exists (editor path), reuses the yard, dispatches `twinrebuilt`; live layers (mowers, mow zones, security, modes, water) already re-sync on `twinrebuilt`.

## Design
1. **Server signal.** `twin_store` gets a change listener list; `_append_round` (when it moves `current`) and any other write that changes what `api/house/twin` returns (site, stage, round restore/clear) call it after the lock is released. main.py registers one that sets `LAST_TWIN_TIME`; `/api/stream` emits `data: twin` (new message; existing consumers match `update` exactly and ignore it). Not `update`: editor saves are frequent and would make the dashboard, shopping and boards refetch.
2. **Cheap revision read.** `GET /api/house/twin/revision` -> `{round, site, stage}` fingerprints (no fixture attach, no plan body).
3. **One shared stream per browser.** Move the lock + channel + EventSource from `material_watch.js` into `static/twin/server_stream.js`; it dispatches `chf-server-update` (on `update`, 1.5 s debounce, non-panel pages only, as today) and `chf-twin-update` (on `twin`, 400 ms debounce, all pages). nav.html forwards `twin` as `chf-twin-update` on panels. material_watch keeps its behaviour on top of it.
4. **Plan watcher** `static/twin/plan_watch.js`, mounted in `boot()` after the view: on `chf-twin-update`, window focus, visibility to visible and a 60 s safety poll, read the revision; if the round changed, read `api/house/twin` (kit only if `kit_id` changed) and call `view.rebuild(plan, {yardLater:true})`; site/stage changes go through the view's existing setters (or rebuild if none). One read in flight, latest wins; skipped while hidden; a probe run (`?probe=1`) is never interrupted.
5. **Keep the person's place.** Camera, level, focus, view mode, time/weather previews, open card and selection survive a refresh. A focused building or level that was deleted falls back to the house overview.
6. **Bake.** The rebuild starts the bake as the editor does; changed pages re-bake, unchanged pages keep their lightmaps.

## Out of scope
- Models library and lamp anchors already follow their own catalogue reads; HA links (layout) are re-read by the keeper. Settings-page twin settings (tier, quality) still need a reload.

## Cost
- Idle: zero extra connections; one tiny GET per save burst per open view.
- Per save: one plan read + one `view.rebuild` (same work as the editor's own rebuild; yard reused). Report the time of a rebuild on the demo house and draws/tris/programs before and after (must match a fresh load).

## Tests (write first)
- Python: `twin` message on `/api/stream` after a hand edit, not `update`; revision endpoint changes with the round, not with HA state.
- JS (node): server_stream one-holder fan-out (two fake tabs), debounce; plan_watch: no rebuild on same round, one rebuild per burst, latest wins, hidden skip, focus check.
- Live (Playwright, manager): open `/house/twin` and `/house/editor`; move an object in the editor; the house view shows it within 2 s without reload, camera unchanged; a second house tab also updates; materials watcher still works.
