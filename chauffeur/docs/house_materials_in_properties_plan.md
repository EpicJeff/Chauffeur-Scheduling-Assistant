# House materials in Properties: plan

Design: `docs/house_materials_in_properties_design.md`. There is one task, done by Codex, then a Gemini review.

## Task 1: open House materials as a Properties page (Codex)

Files:
- `static/twin/editor/editor.js`: `openHouseMaterials(id)` rebuilds the shelf on each open after leaving (or for a different building). A re-press while showing refreshes rows without rebuilding or scrolling. Cancel armed Properties tools through the shared delegate cancel path before opening. Render with `back: closeHouseMaterials`, `onLeave: closeHouseMaterials` and `reveal: !showing`.
  `closeHouseMaterials` disposes slots, empties and hides the host, clears the building id and clears it from Properties. Back returns to the preceding page or Nothing selected. Any replacement page, non-empty selection (including multi-select), Start over, house load or editor close disposes the shelf, restoring unsaved previews and stopping timers.
- `static/twin/editor/dock.js`: optional `onLeave` runs once on replacement or clear, guarded against a callback clearing the page again. Disposed pages never become another page's previous page.
- `static/twin/editor/dialog.js`: remove the `dock` option and live mode (`dock === 'live'` branches, `data-dock`, aria-modal false). Every remaining dialog is modal.
- `static/twin/editor/editor.css`: remove the `#editor-dialog[data-dock="live"]` rules and the `#editor-dialog … #house-materials` rules (lines 570-573, 586, 590, 594). Add the Properties layout: `#house-materials section + section { margin-top: 16px; }`. Slot rows and the Lawn look and Water look cards must fit 364 px with no horizontal overflow (`min-width: 0`, wrapping).
- `templates/house_editor.html`: `#house-materials` (line 370) may stay in its hidden source holder; `dock.properties.render` adopts it.

Tests first (from `chauffeur/`, plain scripts, `HA_BASE_URL` unset):
- `tests/test_twin_editor_shell_js.py`: Properties crumbs read `<building> > House materials`. `#editor-dialog` stays hidden and the scene is not inert. Library select-then-apply and captured drag onto a slot still produce the same `set_material` ops. Back returns to the previous Properties page. Selection and multi-select replace the page; deselect shows Nothing selected. Reopening builds fresh slot nodes, while re-pressing keeps them. `onLeave` runs once on replacement and clear, including re-entry, and the disposed page is never previous. Opening Settings afterwards is still modal.
- `tests/test_twin_editor_history_js.py`: boot real editor.js and verify Back restores the saved lawn look without a round; reopen builds a fresh input, re-press keeps the input and scroll, and selection followed by deselection never restores House materials.
- Update live glass/surface selectors to Properties and keep yard-look demo shot names; reveal each look card separately and leave Lawn look's top visible. Live checks require a browser and are not part of this job's test run.
- Unchanged and green: `tests/test_twin_house_materials_panel_js.py`, `tests/test_twin_yard_look_cards_js.py`.

Then: Gemini review, my browser before/after at dock width on the demo house, version bump and capabilities entry, land.
