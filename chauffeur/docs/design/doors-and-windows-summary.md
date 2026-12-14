# Doors and windows: approval summary

Full design: `docs/design/doors-and-windows.md`.

**Piece 1: fixes on what you have**
- Glass reads clear from both sides. I reproduce it first, then fix it. A browser test looks through the same pane from inside and outside.
- Imported door and window models keep their depth. Width and height fit the opening, and depth scales uniformly. The frame (measured at the jambs) is centred in the wall, so an open leaf or sash sticks out past the wall instead of being crushed.
- Doors on narrow walls. A new opening's width is capped to the wall, so a 2 ft closet gets a 2 ft door that fills the whole wall. Casing is clipped at the wall ends.

**Piece 2: real doors**
- Styles: six-panel (default), two to five panel, flush, full lite, half lite, 15-lite, louvered. Real stiles and rails. Panels are raised on High, recessed on Medium, and a slab on Low.
- Exterior or interior comes from the wall: leaf thickness, threshold and deadbolt.
- `panels` on a door becomes **Leaves**, 1 to 4. Swing alternates so a pair opens from the centre, and with 3 the outer one swings opposite its neighbour. Knob on each free edge, astragal on pairs.
- Satin nickel hardware: one shared material.
- The old "Half glass" setting reads as half lite. Nothing is removed.

**Piece 3: real windows**
- Types: double hung (default), single hung, casement, slider, awning, fixed, picture. Each has real sashes.
- `panels` on a window becomes **Units**, 1 to 6 ganged with mullions.
- Grilles: none, colonial, prairie, top sash only, with row and column counts.

**Cost:** about +1 draw per building (hardware material). No new samplers or shader changes. Under 25k triangles for about 40 openings at High. Measured each piece against main.

**Out of scope:** open and close animation, leaf pivots in models, garage and porch doors.

**Split:** Codex builds each piece test-first, a different maker reviews it, and I check the looks in the browser and post before and after shots. Each piece lands when it is reviewed.
