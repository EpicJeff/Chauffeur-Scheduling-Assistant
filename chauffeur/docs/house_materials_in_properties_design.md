# House materials in Properties

## Problem
House materials opens as a centred 760 px window over the 3D view. It dims the scene and locks it, so you cannot see or orbit what you are changing: siding, roof, lawn look, water look.

## Change
House materials opens as a page in the Properties panel (the lower half of the right dock), like every other card.

- **No window and no dimming.** The 3D view keeps its full size and stays live: you can orbit, zoom and pan while you change a material, and lawn and water previews show on the scene uncovered.
- **The Library stays usable.** It sits in the top half of the same dock, so select-then-apply and drag onto a slot work the same way they do now.
- **Getting there:** the same three buttons as today (House menu, the building card's House materials button, and the empty Properties' House materials button) open the page. The header reads `<building name> > House materials`.
- **Getting out:** Back returns to what Properties showed before (the building card, or Nothing selected). Selecting something in the scene replaces the page, like any other Properties page. Pressing House materials while the page is already showing keeps your place (scroll and open fields survive, the keep-place rule). Opening it again after leaving rebuilds it, so undo or Argyle edits made in the meantime never show stale.
- **Layout at dock width (364 px):** the same groups (Walls and floors, Trim, Openings, Porch and stairs, Roof and ceilings, Fixtures, Yard) and the same slot rows. The Lawn look and Water look cards wrap to the panel width, with no horizontal scroll. A long list scrolls inside Properties, and the dock splitter still sets how much height Properties gets.

## Removed (UI plumbing only, no user capability)
- The `dock: 'live'` dialog mode (dialog.js) and its CSS. House materials was its only user. Settings, Houses and the other centred dialogs are unchanged.

## Cost
No render cost: no new draws, shaders or textures. The 3D view no longer resizes or renders behind a scrim. The shelf is rebuilt on each open after leaving; pressing House materials while it is already showing keeps its nodes and scroll position. Leaving the page (Back, another Properties page or selection, Start over, loading another house, or closing the editor) disposes its slots, restores any unsaved yard-look preview and stops the look-card timer. A disposed page cannot return through Properties history.

## Checks
- JS tests: opening House materials renders into Properties (the crumbs, Back restores the previous page, the scene is not inert, there is no `#editor-dialog`); the slot and look-card tests pass unchanged; the shell tests drop the live-dialog CSS assertion.
- Browser, demo house: before and after screenshots of the default overview with House materials open, plus a lawn-look change seen on the scene. Check the look cards at 364 px for overflow.
