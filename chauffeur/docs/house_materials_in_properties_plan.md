# House materials in Properties: plan

Design: `docs/house_materials_in_properties_design.md`. There is one task, done by Codex, then a Gemini review.

## Task 1: open House materials as a Properties page (Codex)

Files:
- `static/twin/editor/editor.js`: `openHouseMaterials(id)` (around line 147). Keep the rebuild rule (rebuild only for a different building, refresh rows on reopen). Replace `dialogs.openDialog('house-materials', …)` with
  `dock.properties.render(el('house-materials'), { crumbs: [building.name || building.id, 'House materials'], back: closeHouseMaterials })`,
  where `closeHouseMaterials` hides the node and calls `dock.properties.clear(node)` (the dock's previous-page rule returns to the building card or Nothing selected). Slots are disposed when the page is rebuilt for another building and on lifecycle abort, not on close. If House materials is open in the old dialog at the moment of this change, nothing else changes.
- `static/twin/editor/dialog.js`: remove the `dock` option and live mode (`dock === 'live'` branches, `data-dock`, aria-modal false). Every remaining dialog is modal.
- `static/twin/editor/editor.css`: remove the `#editor-dialog[data-dock="live"]` rules and the `#editor-dialog … #house-materials` rules (lines 570-573, 586, 590, 594). Add the Properties layout: `#house-materials section + section { margin-top: 16px; }`. Slot rows and the Lawn look and Water look cards must fit 364 px with no horizontal overflow (`min-width: 0`, wrapping).
- `templates/house_editor.html`: `#house-materials` (line 370) may stay in its hidden source holder; `dock.properties.render` adopts it.

Tests first (from `chauffeur/`, plain scripts, `HA_BASE_URL` unset):
- `tests/test_twin_editor_shell_js.py`: replace the live-dialog CSS assertion (line ~131) and the live-dialog test (~line 280-337). The new test opens House materials through the real entry point or an equivalent rig and checks these things. Properties crumbs read `<building> > House materials`. `#editor-dialog` stays hidden and the scene is not inert. Library select-then-apply and drag onto a slot still produce the same `set_material` ops (keep those assertions). Back returns to the previous Properties page. Rendering a selection card replaces the page. Reopening for the same building keeps the same slot nodes. Opening Settings afterwards is still modal.
- Unchanged and green: `tests/test_twin_house_materials_panel_js.py`, `tests/test_twin_yard_look_cards_js.py`.

Then: Gemini review, my browser before/after at dock width on the demo house, version bump and capabilities entry, land.
