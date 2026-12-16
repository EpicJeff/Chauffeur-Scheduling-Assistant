# Better shutters, window packages and transoms

Build b0bcd6. Three hub items: better shutters (geometry, styles, material), transom option on windows, window packages with different-size units.

## Where we start

- `shutterBoxes` (`static/twin/house_pieces.js`) returns one slab per side, plus thin strips on High for louvred. Styles: `louvred`, `panel`. The slab sits 0.27 ft proud of the wall face, so it floats about 2.5 in off the wall.
- The renderer already resolves a per-window shutter material (`opening.materials.shutter`, surface kind `shutter`), but the window card's material lines (`editor/library.js`) never list it.
- A window opening with `panels: N` draws N equal-width units with `buildWindowUnit` (`static/twin/window_unit.js`), one shared `window_type` and grille. No transom exists.

## Piece 1: Shutters

What the owner can do when it lands: give any window real-looking shutters in five styles, size them, add shutter dogs, and pick their material and hardware finish.

### Data (`opening.shutters`, windows only)

```
{ style: 'louvred'|'panel'|'flat_panel'|'board_batten'|'bahama',
  width_ft: null|0.75..4,   // null = automatic
  dogs: bool }              // S-shaped holdbacks, default false
```

- `panel` keeps its stored id and is shown as **Raised panel**, so saved houses and the neighbourhood kits (`neighbourhood/kit.js` SHUTTER_STYLES) stay valid with no migration.
- Old records `{style}` read as `width_ft: null, dogs: false`.
- Validation in `services/twin_house_pieces.py shutters()`. The edit summary says "Board and batten shutters" and so on.

### Geometry (`house_pieces.js`, a new `shutterParts(opening, opts)` replacing `shutterBoxes`)

- **Mounting:** each shutter sits against the wall face, its inner edge on the casing's outer edge, and is 1.25 in thick. Height = opening height + casing (as today).
- **Width:** automatic = half the opening. For packages, it is capped at the outer unit's width. The existing neighbour clamp stays (halfway between shuttered neighbours, and a side is dropped under half width).
- **Styles:**
  - **Louvred:** two 2.25 in stiles; top, bottom and mid rails; slats at about 1.75 in pitch, tilted 30°.
  - **Raised panel:** stiles, three rails, two raised fields (bevelled 4-sided frustum each), upper short and lower tall.
  - **Flat panel:** the same frame with flat recessed fields.
  - **Board and batten:** 3 boards (2 for shutters under 14 in) with V-gaps, plus 2 battens (3 when taller than 5 ft) on the face, like the owner's photo.
  - **Bahama:** one top-hinged louvred panel the width of the casing, tilted out 20° from the head. It replaces the two side shutters.
- **Dogs:** a small S-scroll from a swept tube (8 segments) at each shutter's outer bottom edge.
- **Tiers:**
  - **High:** everything above.
  - **Medium:** frame, rails and fields, with louvres as front-face strips (no backs).
  - **Low:** one slab per shutter and no dogs.
- **Batching:** all parts merge into the building's static batch under part `shutter`. Dogs use a new part `shutter_hardware`.

### Materials

- The window card lists **Shutters** and, with dogs on, **Shutter hardware**.
- New surface kind `shutter_hardware` (label "Shutter hardware", building scope, item opening, fallback builtin `black_metal`). It is added to both the Python and JS kind tables (parity tested).

### Card and agent

- Window card:
  - Shutters: None / Louvred / Raised panel / Flat panel / Board and batten / Bahama.
  - Shutter width: Automatic or a number in ft.
  - Shutter dogs: on/off.
- Argyle's opening edit accepts the same fields (`agent_tools_v2.py` description, `twin_model_ops.py`). Same save path, so hand and agent results are identical.

### Cost budget (reported on the owner's house at High before landing)

- Louvred High: about 900 triangles a window (two shutters). Medium: about 400. Low: 24.
- No new draw calls except one for shutter hardware per building that uses dogs. No new textures or shaders.

## Piece 2: Window packages and transoms

What the owner can do when it lands: draw a package like the front window (narrow, wide, narrow with a transom across the top) as one opening that moves and resizes as one piece.

### Data (windows only)

```
unit_widths: null | [ft, ...]   // length = panels, each >= 1 ft, sum = width (±0.01)
unit_types:  null | [type|null, ...]  // per-unit window_type; null = the window's type
transom:     null | { height_ft: 0.75..3, grille: 'none'|'colonial'|'match' }
```

- Every unit shares the head and sill (owner decision 2026-12-16).
- Changing the opening's width scales `unit_widths` proportionally. Changing `panels` resets them to equal.
- The card offers **Layout: Equal / Wide centre** (wide centre needs an odd count of 3 or more) and **Centre width (ft)**. The sides split the rest equally. Both are stored as `unit_widths`, so Argyle can also set any list.
- The card offers **Centre type** when the layout is wide centre (for example a picture window between double-hungs), stored in `unit_types`.

### Transom

- The opening keeps one rectangular hole. The transom takes the top `height_ft`, above a transom bar (the same 0.16 ft frame member as the mullions).
- Transom dividers line up with the mullions below, so each unit has its own transom light, as in the owner's photo.
- `match` gives each light the colonial column count of the unit below and one row.
- Turning the transom on in the card raises the head by its height, so the units below keep their size. If the wall or the roof has no room, the edit is refused with the reason.
- Rectangular transoms only. Arched or eyebrow transoms are out of scope.

### Geometry

- `twin_generator.js`, window branch:
  - Unit centres come from `unit_widths`.
  - Each unit's type comes from `unit_types[i] || window_type`.
  - Units are built at height minus the transom.
  - The transom lights are `buildWindowUnit({type:'fixed'})` with the transom grille.
- Panes still enter the receiver atlas. `bake/geometry_key.js` keeps excluding grille-only fields, and the transom and unit fields are included.
- Cost: a transom adds one fixed unit per package unit. That is about the cost of a fixed window, with no new draws.

## Out of scope

- Units of different heights, arched transoms, sidelights on doors, and operable (opening and closing) shutters.

## Pieces

1. **Shutters.** Five styles, width, dogs, material and hardware slots, wall mounting.
2. **Window packages and transoms.** Unit widths and the wide-centre layout, the centre type, and the transom spanning the package.
