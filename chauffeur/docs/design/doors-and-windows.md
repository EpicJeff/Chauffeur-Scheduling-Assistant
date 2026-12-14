# Doors and windows: real defaults, types, leaves, fitted models

Build 645d06, 2026-12-14. Seven owner reports, one design.

## What is wrong today

- A built-in door is one flat box inside four frame boxes (`twin_generator.js`, the `h.kind === 'door'` branch). `glass: half` is the only option.
- `panels` only draws extra mullions on windows. Doors ignore it, so there is no double door.
- A window is one pane in a frame. No hung, casement or slider look, no grilles.
- `fitOpening` (`objects.js`) squeezes the whole model into the wall thickness, so a model with a leaf swung open is crushed flat.
- Some panes look clear from one side and solid from the other.
- Every new door is 3 ft wide, so a door cannot go on a wall shorter than 3 ft.

## Piece 1: fixes that work on what you already have

1. **Glass clear from both sides.** First reproduce it in the demo house, find the cause, then fix it. It could be the exterior reflection pane, the wall cut, or interior lining left over the hole. A Chromium test looks through the same pane from both sides.
2. **Models keep their depth.** `fitOpening` stretches width and height to the opening as now. Depth then scales by the same factor as width and height (uniform), not down to the wall thickness. The frame's depth is measured from the model's jambs (the vertices near its left and right edges) and centred in the wall. A leaf or sash that swings open can then stick out past the wall face. The same rule applies to porch door models.
3. **Doors on narrow walls.** Every place that adds an opening (the drop tool, the draw tool, the scene tools, the agent's `house_design`) caps the width to the wall length. A 2 ft closet wall gets a 2 ft door that fills the wall. Frame, casing and the wall cut must allow no wall left on either side: casing is clipped at the wall ends, and no sliver mesh is made. The server check already allows `at ± width/2` to reach the wall ends. A test covers that.

**What you can do once it lands:** your imported open-leaf models look right, glass reads both ways, and your four full-wall closet openings can be drawn.

## Piece 2: real doors

New shared builder `static/twin/door_leaf.js`, used by the wall door branch.

- **Style** (`door_style`): `six_panel` (default), `two_panel`, `three_panel`, `four_panel`, `five_panel` (stacked shaker), `flush` (slab), `full_lite`, `half_lite`, `fifteen_lite`, `louvered`. Real stiles and rails (4.5 in stiles, 7.25/9 in rails), raised panels with a bevel on High and flat recessed panels on Medium. Low draws a slab with its glass only.
- **Exterior or interior** comes from the wall. Exterior: 1.75 in leaf, threshold, deadbolt above the knob. Interior: 1.375 in leaf, no threshold.
- **Leaves** (`panels`, labelled "Leaves" on a door): 1 to 4. The width is split evenly. Swing alternates so that a pair opens from the centre. With 3 leaves, two meet in the centre and the third swings the other way from its neighbour. `hinge` sets the first leaf. A knob goes on each leaf's free edge, and a pair gets an astragal.
- **Hardware**: knob, rose and hinges in a new built-in `door_hardware` look (satin nickel). One extra material per building, not one per door.
- **Old data**: `glass: half` reads as `half_lite`. Nothing is removed. The old field stays readable, and the card writes the new one.
- Every part stays a material slot (`door`, `pane`, `window_frame`, `casing`, `door_hardware`), so library materials and per-item overrides keep working.

**What you can do once it lands:** set any door's style and leaves on the card, including single, double and triple doors.

## Piece 3: real windows

New builder `static/twin/window_unit.js`.

- **Type** (`window_type`): `double_hung` (default), `single_hung`, `casement`, `slider`, `awning`, `fixed`, `picture`. Each draws real sashes (meeting rail, check rail, sash frames) set back in the frame.
- **Units** (`panels`, labelled "Units" on a window): 1 to 6 side by side with mullions. This is the common ganged cased window.
- **Grilles** (`grille`): `none` (default), `colonial` (grid), `prairie` (border), `top_only` (colonial in the upper sash). `grille_rows` and `grille_cols` per sash, defaulting from the sash size (about 10 in squares).
- The existing `split: double_hung` maps to `double_hung`. Windows without a type keep drawing as `double_hung`, which is the closest match to today and an improvement on it.

**What you can do once it lands:** cased multi-unit windows with grilles, without a model.

## Cost (design for performance)

- **Draws:** doors and windows merge into the building batch by material, so draws grow only by new materials. That is +1 (`door_hardware`) per building. No new samplers and no shader changes.
- **Triangles:** a six-panel door is about 600 on High, 150 on Medium and 24 on Low. A double-hung window with a colonial grille is about 400 on High. The owner's house, at about 40 openings, adds under 25k triangles. Measured and reported per piece against main on the demo house at High.
- Bake: the new geometry is static and goes into the lightmap like today's frames.

## Out of scope

Opening and closing animation, leaf pivots on imported models, garage doors (already styled), porch screen doors, sliders as their own door kind.

## Split

Codex implements each piece test-first. A different maker reviews each piece. I check the looks in Chromium (demo house: default overview, a building focus, and close-ups inside and out) and post before and after shots.
