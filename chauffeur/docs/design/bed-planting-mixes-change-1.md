# Plant beds, change 1: no plant limits, show the cost, cheaper hand plants

Full design: `chauffeur/docs/design/bed-planting-mixes.md`, section "No plant limits; show the cost instead".

**Why.** The 300-plant yard limit was an unmeasured guard from the twin's first plan format, and saves over it lost plants quietly. Your rule: no hard limit on any one thing. Show what plants cost, the way the lawn does, and make them as cheap as possible.

## Piece 1, Beds fill themselves (adds to what's built)
- No cap on plants or beds. Saves stop truncating, and Make editable plants never refuses on count.
- **Plant cost readout like the lawn's:** `Plants 420 placed · 180 drawn now · 1.2M triangles · 38 draws`, live on the plant look card.
- **Make editable plants** shows the cost before and after in its confirm.
- **The slow-frame guard becomes generic.** It works from a list of cost sources, each ranked by its share of the frame and suggesting fixes from live data. Lawn moves in unchanged. Plants is added: lower the heaviest bed's fill to a worked-out level, or Select the heaviest beds and plant groups. Other heavy things (lights with shadows, water, models) can plug in later.

## Piece 2 (new), Cheap hand plants
- Hand-placed plants share one generated tree per look and seed, the way bed plants do. A converted bed costs the same as the bed.
- In the viewer, copies draw instanced: one draw per material per variant, each instance with its own season hue. The editor keeps per-plant picking.
- Hand plants swap to cards beyond 120 ft, as bed plants do.
- New hand plants use their look's 3 shared variants by default. A plant with its own seed still works and costs its own generation. Existing plants keep their seeds and look exactly as they do now.
- I'll prove it on the demo house with 300 hand plants over 6 looks at High: build time, generations, draws and triangles, close up and in the default overview, before and after.

## Piece 3, Hand edits inside a bed
Unchanged: Remove, Move and Make editable on single bed plants. It moves from piece 2 to piece 3 so cheap plants land first.

## Not in this build
The same treatment for walls, rooms, furniture, terraces, roof sections and fireplaces. Their caps also truncate quietly on save. I'll file that as its own idea.

## Time
About 6 hours more (worst 12). The build moves to about 20 hours likely, 40 worst.
