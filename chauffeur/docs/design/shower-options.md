# Shower options: pan tile, tile height, framed glass, bench, fixtures (piece 4 of the r2 reopen)

Owner, 2026-12-18, on the walk-in shower:

1. The pan needs its own tile, separate from the walls. The wall tile needs a choice: up to the ceiling, or stopping at the glass top.
2. A frame around the shower glass, like their reference picture: black metal around a fixed panel and a hinged door on the front, and around the side glass.
3. A bench, with a choice of which wall it sits on.
4. Shower fixtures, chosen and placed: a rain head from the ceiling, a handheld on one wall, a regular head on another, and so on.

**Today** (`static/twin/bath_parts.js` `wet()`):

- One `tile` slot covers the walls (to the run top) and the pan.
- Walk-in: a frameless fixed front panel with a 24 in opening; alcove: a frameless panel plus a door.
- Side glass where a side is not against a wall.
- One head and valve on the back wall (walk-in: three quarters along, away from the opening).
- No bench.

All the new fields apply to `shower` elements, both `alcove` and `walk_in`. Frame and tile height also apply to a tub with `shower:'glass'`. Every field mirrors in `kitchen_runs.js` and `twin_runs.py`, appears in the card and in the Argyle run text, and its key is omitted at its default. Existing houses draw exactly as today until a field is set; the parity corpus is unchanged.

## Pieces

### Piece 4a: "Shower tile, frame and door"

Once it lands, the owner can give the pan its own tile, stop the wall tile at the glass, frame the glass in black (or any finish), give a walk-in a hinged door, and stand a freestanding tub's filler at its back.

**1. Pan tile: a new bath material slot `pan`** (role `shower_tile`, label **Shower floor**).

- It covers the pan and the alcove curb top.
- When unset, it follows the `tile` slot, so nothing changes for existing houses.
- It is one more material and one more draw on a bath run that sets it. It adds no texture units beyond that material's own maps.

**2. Wall tile height: `tile_top: 'ceiling' | 'glass'`** (default `ceiling`, as today).

- `glass` stops the back and side wall tile at the glass top: 76.5 in on a walk-in, 80 in on an alcove, 84 in on a tub shower.
- A 1/2 in bullnose cap finishes the tile edge.
- The painted wall shows above it.

**3. Framed glass: `frame: 'none' | 'framed'`** (default `none`, frameless as today).

- `framed` puts a 1 in square metal frame round every glass panel of the shower (front panel, door, side glass), with a top rail running across the front and the sides at the glass top.
- At High the frame members are separate boxes. At Low they are the same boxes, which are cheap.
- Frameless clamps and hinges are dropped when framed.
- The frame finish is a new bath material slot `frame`. Its default is matte black, a dark metal. It is separate from the fixture finish, as in the picture: black frame, bronze fixtures.

**4. Walk-in front: `front: 'panel' | 'door'`** (walk-in only; default `panel`, as today).

- `door` gives a fixed panel plus a hinged door. It uses the alcove's door rules: the existing `showerDoorIn` swing width and swing-clearance warning, with the door on the opening side (`glass_side` decides which side is the fixed panel).

**5. Freestanding tub filler on the back: `filler: 'left' | 'right' | 'back' | 'none'`** (owner, 2026-12-18; default `left`, as today).

- `back` stands the floor-mounted filler behind the middle of the tub's back long side (the run-local z = 0 side, the same side the bath floor frame treats as back), 6 in out from the tub, with its spout reaching over the rim toward the centre. It is the same standpipe, base, spout and handle as the end fillers, turned 90 degrees.
- The footprint and fit grow 10 in at the back instead of at an end (`counter.lo[1] = -10/12`), mirrored in `kitchen_runs.js` and `twin_runs.py`.
- A slipper tub keeps its raised end as it is with no filler at an end (the `left` rule).
- The Filler model slot fits the model in the same box, turned to the back.
- Card: Filler select gains **Back**. Argyle text: `filler=left|right|back|none`.
- Bake marker `+tub-back-filler-1`, present only when a tub uses `back`.
- Cost: the same parts as an end filler; no new draws.
- Tests: contract (both mirrors, `back` accepted, error text "Choose left, right, back or none for the tub filler."), frame footprint grows at the back, geometry High and Low (standpipe at x = w/2, z = -6 in; spout tip over the rim), editor option, marker. Demo `twin-bath-tub` gains a second freestanding tub with a back filler if it has room; otherwise switch its tub to `back`.

**6. Frame style and tile trim (owner, 2026-12-18 evening).**

- `frame: 'none' | 'semi' | 'framed'`, shown as **Frameless / Semi-frameless / Framed** (default `none`).
  - Frameless: bare glass with clamps and hinges (as today).
  - Semi-frameless: metal only at the outside edges: a U-channel where glass meets a wall, a channel along the curb or pan at each fixed pane's glass bottom, and a header across the glass top (front and glass sides). The door and the joints between panes are bare glass; the door keeps its hinges. Glass sits 1/16 in inside the channels.
  - Framed: as built (members round every pane, glass inset 1/16 in).
- All shower metal uses the **Frame** slot: frame members, channels, header, and the frameless or semi-frameless clamps and hinges. When the Frame slot is unset on a frameless shower, the clamps and hinges keep today's hardware finish, so existing houses look the same. A Frame finish on frameless fittings also draws clamps and hinges at Low.
- `trim: 'bullnose' | 'metal' | 'none'`, shown as **Tile trim** (default `bullnose`). It finishes every exposed tile edge: the top edge when the tile stops below the ceiling, and each vertical edge where the tile ends on a wall rather than in a corner or behind glass. Bullnose is a 1/2 in rounded tile edge in the tile slot. Metal is a 3/8 in edge profile in the Frame slot (owner: one slot for all shower metal). None leaves a raw edge. Default bullnose now also appears on exposed vertical edges of existing showers (a visual fix; the bake key marker changes).
- Cost: Framed or semi-frameless glass, metal tile trim, or a Frame finish on frameless fittings adds one Frame draw per finish; bullnose adds none.

**Bake:** marker `+shower-frame-3`, present only when any of these is set or a shower has an exposed tile edge.

**Demo** `twin-bath-shower` gains a framed walk-in with a door, tile to the glass, and a contrasting hex mosaic pan in demo materials. It is captured at High and Low.

### Piece 4b: "Shower bench and fixtures"

**Approved:** the owner saw 4a landed (v2.499.1179) and said to continue with 4b on 2026-12-18.

Notes settled for the build: whether a side is tiled depends on the run layout (a side against a wall is tile, a free side is glass), so a bench or fixture on a glass side is a red fit issue with the refusal text, and that part is not drawn; the contract refuses only what it can see in the element. The bench's exposed front top edge takes the shower's tile trim (bullnose, metal or none), as other exposed tile edges do.

Once it lands, the owner can add a tiled bench on a chosen wall and lay out the shower's fixtures: rain head, wall heads, handheld and valves.

**5. Bench: `bench: {wall: 'back'|'left'|'right', depth_in: 12-20 (15), height_in: 16-20 (18)}`**, or absent for no bench.

- A tiled box against that wall, running the full inside length of the wall, with its top in the wall tile and its front in the wall tile.
- `left`/`right` are refused where that side is glass: "A bench needs a tiled wall; that side is glass."
- Fit warning: "The bench leaves under 24 in to stand." when the inside depth (or width, for side benches) minus the bench depth is under 24 in.

**6. Fixtures: `fixtures: [{kind, wall, at_in?, model?}]`** (0 to 6). When the field is absent, today's single head and valve on the back wall draw as now.

| Kind | What is drawn |
| --- | --- |
| `head` | Wall arm and head at 80 in, its valve below at 48 in. |
| `rain` | A 12 in square head on a ceiling drop arm at 82 in or 6 in below the ceiling (whichever is lower). `wall: 'ceiling'`, placed at the inside centre or at `at_in` from the back wall. |
| `handheld` | A 30 in slide bar from 36 in to 66 in, a handset in its holder and a hose loop, plus a valve at 48 in. |
| `valve` | A valve on its own, for a shared control. |
| `body_spray` | Three small round jets at 36, 44 and 52 in. |

- **`wall`** is `back`, `left`, `right` or `ceiling`. `ceiling` is for rain only. A side wall must be tiled, with the same refusal as the bench.
- **`at_in`** is the distance along that wall from the back corner (side walls) or from the left corner (back wall). It defaults to the wall centre and is clamped 4 in inside the wall.
- **`model`** is optional, a Library model for that fixture. It is fitted in a box by kind and uses the hardware finish. The run model fit rules from piece 2 apply.
- Valves under heads and handhelds on the same wall within 8 in of each other merge into one.
- Fit warning: "Two fixtures overlap on the {wall} wall." when slide bars, heads or jets overlap.
- The existing `upper`-less shower head `model` field stays. With `fixtures` set, it is migrated into the first `head` entry on load.

**Card:** a Fixtures list on a shower element, with **Add fixture** (kind) and per row Wall, Position (in) and Model, plus a remove button. A Bench select (None / Back / Left / Right) with Depth and Height when set.

**Argyle:** the bath element text gains `bench={wall,depth_in,height_in}` and `fixtures=[{kind,wall,at_in}]`.

**Bake:** marker `+shower-fixtures-1`, present only when `bench` or `fixtures` is set.

**Demo** `twin-bath-shower` gains a back-wall bench, a ceiling rain head, a handheld on the left wall and a head with a valve on the right. It is captured at High and Low.

**Cost.**

- Bench: 2 boxes in the tile slot, no new draw.
- Fixtures: boxes and cylinders in the hardware slot, no new draw.
- Report the triangle numbers for the demo at High and Low.

## Tests

- **Contract** (both mirrors):
  - each field's range, defaults and refusals (side glass for bench, side fixtures, ceiling only for rain, at most 6 fixtures, front only on walk-in);
  - the `pan` and `frame` slots;
  - the head `model` migration.
- **Geometry** at High and Low:
  - pan in its own slot, falling back to tile;
  - tile top at the glass with its cap;
  - frame members round every panel, and none when frameless;
  - walk-in door and swing warning;
  - bench box and its fit warning;
  - each fixture kind's position, the valve merge, the overlap warning, and the rain drop below a low ceiling.
- **Editor:** each control shows only where it applies, and the fixtures list adds, edits and removes rows.
- **Parity corpus:** unchanged for houses without the new fields.
