# Approval summary: room fireplaces, cabinets, islands, built-ins, outdoor fireplaces

Full design: `docs/design/fireplaces-cabinets-built-ins.md`.

Five pieces, landed in your order. Each one is usable the day it lands, and nothing that exists today is removed.

**1. Room fireplaces, plus the mantel corner fix**
- A Fireplace tool sits beside Door and Window: click a wall face in a room.
- **Breast** (any wall): the fireplace stands out into the room, from the floor to the ceiling, and follows a vaulted roof underside.
- **Flush** (outside walls only): the firebox is set into the wall, with an outside chase clad in siding.
- **Add chimney above** places the existing chimney piece over it.
- It has the same card as the porch fireplace: firebox, mantel, hearth, Library insert, fire switch and materials. It refuses to overlap doors, windows or another fireplace.
- **Mantel and hearth ends:** the 2 in side overhang stops wherever a wall, corner post or porch side is within 2 in. This fixes the porch corner bug.
- **Code:** the porch fireplace builder moves out of the generator into one shared module. Porch output stays identical (its geometry tests guard this), so porch houses don't rebake.
- **Cost:** the same as a porch fireplace, up to 6 draws each, with no new shaders.
- Argyle gets add, update and delete. Rebake: only houses with a room fireplace, plus porch houses whose mantel gets trimmed.

**2. Kitchen runs on walls**
- Placed like a door. The run is as wide as its elements add up to.
- Base elements: base, sink, dishwasher, range, cooktop, oven or microwave tower, fridge, pantry, filler, corner. Each one picks an upper: cabinet, glass, open shelf, hood or none.
- Continuous counter and backsplash. Uppers stop at windows. Corners between runs are detected and mitred.
- Styles: slab, shaker, raised panel or glass doors; bar, knob, cup or no hardware; toe kick and crown. Library material slots.
- Appliances are procedural stainless, or a Library model fitted to the slot.
- **Cost:** about 6 draws for every run together, roughly 3k triangles for a 20-door kitchen, flat fronts below High, and no new textures.
- **Fit:** a run that doesn't fit shows its overrun in red and the card says by how much. Nothing shrinks on its own.

**3. Islands:** the same elements on a floor piece, with cabinets on one or both faces, a seating overhang and waterfall ends. It warns if the walkway is under 36 in.

**4. Built-ins:** shelves, closed cabinets, desk, window seat and bench with lockers, in the same styles.

**5. Outdoor fireplace:** freestanding masonry in the yard, with its own chimney, built by the shared fireplace module.

Approving approves all five pieces. Each one lands as soon as it is reviewed.
