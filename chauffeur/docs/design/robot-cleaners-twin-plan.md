# Robot vacuums and mops in the twin: plan

Design: [robot-cleaners-twin.md](robot-cleaners-twin.md). Piece 2 tasks get exact briefs
when piece 1 has landed.

## Facts confirmed from source (2026-12-14)

- HA core `vacuum.clean_area`: target a vacuum entity, data `{"cleaning_area_id": [area_id, ...]}`
  (ordered, multiple). Offered when `supported_features & 16384` (`VacuumEntityFeature.CLEAN_AREA`).
  Integrations map their segments to HA areas in the entity's registry options under
  `vacuum` (exact key confirmed by task 1 from `homeassistant/components/vacuum/`; the
  segment list is `last_seen_segments`). Other bits: PAUSE 4, STOP 8, RETURN_HOME 16,
  LOCATE 512, STATE 4096, START 8192.
- Roomba+ (`roomba_plus`, github johnnyh1975/ha_roomba_plus, docs only): supports
  `vacuum.clean_area`; `device_tracker.<robot>` with `x_mm`/`y_mm` attributes;
  `sensor.<robot>_current_room`; `sensor.<robot>_last_cleaned_<room id>` per room;
  `sensor.<robot>_mop_pad`, `_mop_tank_level`, `binary_sensor.<robot>_bin_full`. Task 1
  confirms attributes from the source and the owner-agnostic shape (no household install read).

## Contract (piece 1)

**Object kinds** (`static/twin/object_schema.json` `kinds`, same pattern as `mower`):
- `robot_vacuum` and `robot_mop`: `vacuum_entity` {type `vacuum`, label "Linked HA robot",
  default null}, `dock` {type `object_ref`, kind `cleaner_dock`, default null},
  `skip_rooms` {type `room_list`, label "Rooms it skips", default []} (room ids on any level).
- `cleaner_dock`: no extra fields.
- Built-in model ids `builtin-robot-vacuum`, `builtin-robot-mop`, `builtin-cleaner-dock`
  in `services/twin_objects.py` `BUILTIN_MODELS`, same rule as the mower's.
- Deleting a dock clears `dock` on robots linking it (as mowers).

**Rooms served** = rooms on the dock's level (robot's own level when no dock) minus
`skip_rooms`, excluding yard rooms. Each room carries its `ha_area` (may be null).

**Adapters** `services/cleaner_adapters.py` (pure, fakes in tests; mirrors `mower_adapters.py`):
- `adapter_for(vacuum_eid, registry) -> Adapter` by registry `platform`: `roomba_plus` ->
  RoombaPlus, else Generic.
- `Adapter.clean_support(vacuum_eid, states, registry) -> {"supported": bool, "reason": str|None, "areas": [area_id]|None}`.
  Generic: supported when CLEAN_AREA bit set; `areas` = the HA areas the integration
  mapped (from registry options) or None when unreadable; reason when not supported:
  "This robot's integration can't clean by room."
- `Adapter.clean(vacuum_eid, area_ids, ...) -> [(domain, service, data)]`; Generic:
  `[('vacuum', 'clean_area', {'entity_id': eid, 'cleaning_area_id': area_ids})]`.
- `Adapter.last_cleaned(vacuum_eid, states, registry) -> {area_id: iso}|None`; Generic None.
  RoombaPlus: from its per-room last-cleaned sensors, room -> HA area per its source.
- `Adapter.current_area(vacuum_eid, states, registry) -> area_id|None`; Generic None.
- `Adapter.care(vacuum_eid, states, registry) -> [{"label": str, "value": str, "warn": bool}]`
  (bin, pad, tank); Generic: `[]`.

**Run record** `services/cleaner_runs.py`, via `storage.get_app_state/set_app_state`
key `twin_cleaner_runs` (last 7 days, per vacuum entity):
- `record_start(eid, area_ids|None, at)` when Chauffeur sends a clean.
- `rooms_today(eid, history, served_areas, now) -> {area_id: {"state": "done"|"now"|"not_yet", "at": iso|None}}`.
  A run = vacuum history from `cleaning` until the next `docked`/`idle`/`returning`
  (`error` ends it unfinished). A finished run today marks its recorded areas done; a
  finished run of 20+ min with no recorded areas (started elsewhere) marks every served
  area done. Adapter `last_cleaned` times today win over the record. "now" = adapter
  `current_area` while cleaning, else the recorded areas of the open run.
  "Today" = local midnight onward.

**Endpoints** (`main.py` beside the mower routes; `services/auth.py` WALL rules):
- `GET /api/house/twin/cleaners/{object_id}/rooms` -> `{"ha": bool, "supported", "reason",
  "rooms": [{"building", "room", "name", "area_id", "state", "at", "can_clean": bool,
  "why": str|None}], "care": [...], "done": n, "of": n}`. No HA -> 200 with `ha` false,
  rooms all `not_yet`, `can_clean` false, why "Home Assistant is not connected.".
- `POST /api/house/twin/cleaners/{object_id}/clean` body `{"rooms": [[building, room], ...]}`:
  guard with `control_rules.guard`, every room served and linked to a mapped area, run the
  adapter calls, `record_start`. 400 plain sentence / 503 no HA / 502 HA refusal.
- Pause and Dock reuse `/api/ha/card/service` (`vacuum.pause`, `vacuum.return_to_base`).
- `cleaner_sources(model, catalogue, states)` in `services/twin_ha.py` beside
  `mower_sources`: `{object_id: {"vacuum": eid, "battery": eid|None}}`, sent with the live layer.

**Client** `static/twin/live/cleaners.js` + `static/twin/live/cleaning_rooms.js` (pure, node-tested):
- **Cleaning** mode (`registerMode({id: 'cleaning', ...})`): room states tint the existing
  per-room floor washes (the climate wash meshes in `modes.js`; +0 meshes), colours from
  `palette.js` (`cleanedToday`, `cleaningNow`), labels "Kitchen · cleaned 9:42" /
  "Hall · not yet" on the existing label layer; legend via `key()`.
- Robots and docks drawn parked on the dock (`dockPark` pattern); tap a robot -> card:
  "Vacuuming the Family room" / "Docked", "3 of 5 rooms done today", battery, care lines,
  room chips (tap to pick, several allowed), **Clean <room> next** (disabled with `why`),
  **Pause**, **Dock** (each only when the entity supports it).
- Tap a room floor in Cleaning mode picks/unpicks it for the selected robot (the only
  robot when there is one serving that room).
- Refresh `/rooms` on mount, on vacuum state change, and every 60 s while cleaning.

## Tasks

| # | Task | Maker |
|---|------|-------|
| 1 | Cleaner objects, adapters (Generic + Roomba+), run record, rooms and clean endpoints | codex |
| 2 | Cleaning mode, robot card, room picking, robots on docks, demo shot | codex |
| 3 | Built-in low-poly vacuum, mop and dock models | codex |
| 4 | Piece 1: look check, capabilities, version, review, land | claude (manager) |
| 5 | Position sniffing, Roomba+ pose, dock anchor and Fix position, glide | codex |
| 6 | Today's path on the floor, rooms done from the path, look check, land | codex |

Reviews: Gemini reviews Codex work where usage allows; otherwise a Claude review job.
