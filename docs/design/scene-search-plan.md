# Scene search: plan

Design: `docs/design/scene-search.md` (approved 2026-12-07). One piece.

## Task 1 (Codex): matching

`chauffeur/static/twin/editor/scene_tree.js`

- `export function sceneSearch(rows, query, { modelName } = {})` returns `null` for a blank query, else
  `{ matches: Set<rowKey>, context: Set<rowKey>, ranges: Map<rowKey, [start, end][]> }`.
  - `query` splits on whitespace; every word must match (AND), case-insensitive, at the start of a word.
    Word starts: string start, or after any non-alphanumeric character (space, `_`, `.`, `-`, `·`, `:`), or a lower-to-upper case change.
  - A row's searchable fields: `row.name`; type words for `row.kind` (table below); `row.piece?.entity_id`;
    `modelName?.(row.piece?.model)` and `row.piece?.model`; names of every ancestor row (`row.parent` chain).
  - `context` = ancestors of matches that do not match themselves.
  - `ranges` = matched spans inside `row.name` only (for bold), merged and sorted.
- Type words (in addition to the kind with `_` as space):
  `light_fixture`: light, fixture, lamp; `effect_fixture`: effect, fixture; `fixture`: fixture;
  `light`: light; anchor with `piece.object_kind === 'lamp'`: lamp, fixture, light; anchor/device rows with `piece.device`: device;
  supported roof (name starts "Awning" or `isSupported(piece)`): awning, roof; `porch_post`: post, porch; `porch_stair`: stairs, stair, porch;
  `terraces`: pad, terrace; `hardscape`: path, hardscape; `beds`: bed, planting; `edges`: edge; `planting`: plant; `yard_rooms`: yard room;
  `solar_zone`: solar; `opening`: opening, plus `piece.kind` (door, window).

## Task 2 (Codex): the filtered tree

`scene_tree.js` (`createSceneTree`), `chauffeur/templates/house_editor.html`, `chauffeur/static/twin/editor/editor.css`, `chauffeur/static/twin/editor/scene_tools.js`

- Template: `<div id="scene-search" role="search">` holding `<input id="scene-search-input" type="search" placeholder="Search scene" aria-label="Search scene" aria-controls="scene-tree">`,
  `<output id="scene-search-count">` and `<button id="scene-search-all" type="button" hidden>Select all</button>`, placed directly above `#scene-tree`, sticky at the top of the pane.
- `createSceneTree` takes `search: { input, count, selectAll }` (all optional) and `modelName`.
  - On input: compute `sceneSearch`; `visibleRows()` keeps only matches and context rows, all ancestors treated as expanded while a query is active. The user's own `expanded` map is untouched, so clearing restores it.
  - Disclosure clicks while searching toggle a separate search-only expansion map, cleared when the query changes.
  - Context rows get `data-scene-context` (dimmed in CSS); matched spans in the label wrap in `<mark>` (styled bold, no background).
  - Count text: `"N of M"` (M = all non-group rows) or `"No matches"`; empty when no query. Select all shows only with at least one selectable match.
  - Enter in the field: select the first matching row via the same `choose` path as a click (replace mode) and reveal it. Down arrow: focus the first visible row. Esc: clear when not empty (stopPropagation, preventDefault); when already empty, blur and let it propagate.
  - Select all: matches that are set-member rows (not group/building/level/floor rows), not hidden and not locked, through the existing range path (`select(row, { mode: 'range', refs })` or `selection.set(refs)`).
  - `refresh()` reapplies the current query to the new rows. The returned object gains `search(text)` and `query()`.
- Ctrl+F (and Cmd+F) in the editor when focus is not in an input, textarea, select or contenteditable: show the Scene dock tab, focus and select the field, preventDefault. Wire it where `createSceneTree` is created in `scene_tools.js` with the tools' abort signal.
- Library model names: pass `modelName` from `scene_tools.js` using `builtinLampModels()` and `window.twinManifest` the way `fixtures.js` `lookupModel` does.

## Task 3 (Codex): demo shot

`chauffeur/tools/demo_capture.py` (+ `demo_seed.py` only if the demo house lacks anchors): a `twin-scene-search` shot of the editor with the Scene search holding a query that matches several rows.

## Task 4 (me): checks and landing

- Gate: `tests/test_twin_scene_tree_js.py`, `tests/test_twin_porch_posts_editor_js.py`, `tests/test_twin_selection_js.py`, `tests/test_twin_gutters_editor_js.py`, `tests/test_twin_awning_editor_js.py`.
- Timing: `sceneSearch` over a 5,000-row plan per keystroke, reported in ms.
- Browser: demo house editor, default overview, filtered, cleared (expansion restored); before/after shown to the owner.
- `system_capabilities.md` entry, version bump, review by Gemini, land.

## Tests first (Codex, in `tests/test_twin_scene_tree_js.py`)

1. `sceneSearch` AND of words; prefix-of-word only (`nch` does not match "Anchor"); synonyms (`fixture` finds light and effect fixtures and lamp anchors; `awning` finds a supported roof); entity id part (`kitchen` finds `light.kitchen`); ancestor room name narrows; model name via `modelName`; blank query returns null; ranges for bold.
2. Tree: typing filters rendered rows to matches + dimmed context, auto-opened; clearing restores the earlier expansion exactly; count text; Enter selects first match; Esc clears then blurs; Down focuses first row; Select all skips hidden and locked rows; `refresh()` keeps the query; virtual (>300 rows) plan filtered to a few rows renders them all.
3. Ctrl+F focuses the field when the canvas has focus, and does nothing when an input has focus.
