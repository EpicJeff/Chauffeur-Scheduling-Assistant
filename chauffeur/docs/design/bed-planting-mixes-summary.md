# Plant beds place their own plants: summary

Full design: `bed-planting-mixes.md` (same folder).

## Piece 1: Beds fill themselves

What you can do when it lands: build a planting mix once, drop it on any number of beds, Shuffle each one, and edit the mix to update every bed that uses it.

- **Planting mixes in the Library:** a new Mixes tab beside Plants and Models.
  - Each row is one plant: a kit preset, one of your species, or an imported plant model.
  - **Size:** min and max width, depth and height in feet. Proportions are locked by default.
  - **Density:** how often the row is picked compared with the other rows.
  - **Clumping:** group size range, from tight to loose.
  - **Placement:** edge (with a band width), centre or anywhere.
  - **Spacing:** how close each plant may sit to its neighbours.
  - **Facing:** random or fixed.
  - **For the whole mix:** how full the bed gets, and an edge inset.
  - **Preview:** a live sample bed with a 6 ft figure, plus a cost readout (triangles and plants per 100 sq ft).
- **Bed card:** a mix picker, seed and Shuffle, the plant count and triangles, and an Edit mix link. You can also drag a mix from the dock onto a bed.
- **Layout:**
  - Plants are laid out by Poisson-disk sampling that respects each plant's own size, in clumps.
  - They keep clear of hand-placed plants, ground lights, devices, paths and buildings.
  - The layout is repeatable: the same bed, mix and seed always give the same layout. Changing "how full" thins the plants without reshuffling them.
- **Make editable plants:** turns the bed's plants into ordinary plants in one undo step.
- **Cost on High:**
  - Each plant row builds at most 3 variants, and every plant is a copy of one.
  - Each bed's plants merge into one group per material in the viewer, so there are no extra draws per plant.
  - Beds farther than 120 ft away switch to the Low cards.
- **Cost on Low:** one card per plant look, as today.
- **Cost overall:** no new shaders or textures.
- **Budget proven on the demo house before landing:** under 300 ms to build a 150 sq ft bed, and zero extra draws.
- **Baked light, seasons and Argyle:**
  - Generated plants block baked light and drop autumn leaves like hand-placed plants.
  - Editing a mix makes baked light stale only in houses that use it.
  - Argyle can set a bed's mix and Shuffle it.

## Piece 2: Hand edits inside a bed

What you can do when it lands: fix single plants in a mix-filled bed and keep live updates.

- Click a generated plant to select it, then choose one of:
  - **Remove:** leaves an empty spot.
  - **Move:** pins the plant where you drop it.
  - **Make editable:** this plant only.
  - **Select bed.**
- The bed remembers removed and moved plants through Shuffle and mix edits.
- Removed spots and pinned plants move with the bed.
- **Restore removed plants** on the bed card clears the removed spots.
- Argyle can remove and move plants in a bed too.

## Not in this build

These are ideas for later:
- the yard builder and art director using mixes
- tall plants placed at the back
- ground cover as a continuous mat
