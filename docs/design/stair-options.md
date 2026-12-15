# More options for stairs

Build de6645. Owner request: stairs that are hollow but closed (treads and risers),
stairs stacked floor over floor, railings that follow the real walls, several railing
looks, and every common layout (straight, L, U).

## Today

- An interior stair is one straight flight: `from`, `to`, `width` (2-8 ft), `level`,
  `to_level`/`rise_to`, `risers = ceil(rise / 7.5 in)`, `style` solid|open,
  `ceiling` flat|sloped, `rail` none|left|right|both (metal posts and a handrail).
- Geometry: `static/twin/twin_stairs.js` `stairGeometry`. Server rules:
  `services/twin_model_ops.py` `add_stair`/`update_stair`; local mirror `stairProblem`
  in `static/twin/editor/local_ops.js`. Shelf: `static/twin/editor/stair_shelf.js`.
- Floor openings: `stairHoles` (twin_generator.js) cuts the **whole flight footprint**
  on every level the flight passes. Every consumer (slabs, room ceilings, first-person
  floor picking, live modes) goes through it, except the stairwell ceiling block, which
  calls `stairOpening` directly.
- Why stacking fails: an upper flight that starts above the lower flight starts over a
  hole, and a solid upper flight fills down to its floor, into the lower flight's head
  space.

## Piece 1: closed stairs and stacked flights

**What the owner can do once it lands:** model a house whose flights stack straight up,
floor over floor, with closed stairs (treads and risers, hollow, finished underside),
and see the real head clearance of each flight.

### Body styles

`style`: `solid` | `closed` | `open`. Solid and open are unchanged.

`closed` (new, default for new stairs):
- Treads 1 in thick with a 1 in nosing past the riser, risers 3/4 in.
- A closed stringer (skirt) on each side: a sloped band 11 in deep, measured square
  to the pitch, from the floor at the foot to the head floor.
- A sloped underside 11 in below the nosing line (square to the pitch), from where it
  meets the floor near the foot to the head. It wears the ceiling finish, so from below
  it reads as a plastered soffit.
- Hollow: the wedge under it stays empty, so walls can close it off as a closet.
- Materials: treads `stair_tread`; risers and stringers a new `stair_riser` slot
  (fallback: interior trim/paint role); underside the building ceiling.

### Opening above: head clearance

New field `opening`: `full` | `headroom`.
- `full` (absent means full) is today's behaviour, so existing houses do not change.
- `headroom` (default for new stairs) cuts a floor only where the flight needs head
  space: from the point where nosing height + 6 ft 8 in reaches the underside of that
  floor's slab, to the head. The foot of the flight sits under real floor.
- One function owns this: `stairOpening(stair, inset, { building, cutLevel })` returns
  the trimmed rectangle. `stairHoles` and the stairwell ceiling block both use it, so
  slabs, cut edges, ceilings, picking and first-person all agree.
- The sloped stairwell ceiling starts at the trimmed edge, not at the foot.

### Stacking rules

- A closed or open flight may sit over another flight's opening; its underside becomes
  the ceiling the lower flight sees.
- Refused, with a plain message, on both the server and the local mirror:
  - a **solid** flight whose footprint crosses an opening below it ("Use closed or open
    for a stair above another flight.");
  - a flight whose foot (the first tread's depth) stands over an opening on its own
    level ("The foot of this stair is over the opening below.").
- The stair card shows **Head clearance** (the lowest clear height over the flight, to
  the slab or the flight above). Below 6 ft 8 in it is shown as a warning, not refused.

### Editor

The stair card gains **Style: Closed / Solid / Open** and **Opening above: Head
clearance / Full length**. Nothing else moves. Existing stairs keep their stored style
and full opening until the owner changes them.

### Cost

Closed stair, 14 risers: 14 treads + 14 risers + 2 stringers + 1 underside, all boxes
or quads, merged per material in one bucket each: +1 draw for the `stair_riser`
material, the rest batch with existing tread and ceiling buckets. No new program,
sampler or pass. Triangles: about 360 per flight. No `BAKE_GENERATOR_VERSION` change:
only houses whose stairs change rebake.

## Piece 2: railings

**What the owner can do once it lands:** give each stair its real railings: a handrail
on brackets where a wall runs beside the flight, a balustrade with newel posts where the
side is open, in wood or metal, plus a guard around the open edges upstairs.

### Model

New field `railing` (replaces how `rail` is drawn, `rail` stays readable):

```
railing: {
  look: 'posts' | 'wood_spindles' | 'metal_spindles' | 'knee_wall',
  left: 'auto' | 'wall' | 'open' | 'none',
  right: 'auto' | 'wall' | 'open' | 'none',
  guard: true | false
}
```

- A stair without `railing` draws exactly as today from `rail` (look `posts`, the side
  from `rail`). Nothing an owner has today changes or disappears.
- New stairs: `look: wood_spindles`, both sides `auto`, `guard: true`.

### Auto sides, from the real walls

Each side of the flight is sampled along its run (every 3 in). A sample is **walled**
when a wall on any level stands beside the side line (within half its thickness + 4 in,
parallel within 10 degrees), its height span covers the handrail height there, and no
opening in it covers that point. Runs of samples become stretches:
- **Walled stretch:** a wall handrail, 1.5 in round, 36 in above the nosing line, on
  brackets at most 4 ft apart, returned into the wall at both ends.
- **Open stretch:** a balustrade on the stair edge: handrail 36 in above the nosing,
  balusters per the look, a newel post at the bottom, and a half newel where the
  stretch meets a wall end.

This is exactly the owner's case: a wall on one side, and on the other side a wall that
stops partway down, with the railing taking over below it.

`wall` and `open` force a side; `none` leaves it bare.

### Looks

| Look | Balusters | Handrail | Newel |
|---|---|---|---|
| Simple posts (today's) | posts at 4 ft | square metal | none |
| Wood spindles | 1.75 in square, 2 per tread | shaped wood | 3.5 in square, capped |
| Metal spindles | 0.5 in round, 3 per tread | wood | 3.5 in square wood |
| Knee wall | raked half wall 36 in, wall finish | wood cap | none |

Spacing keeps gaps under 4 in. New material slots `stair_baluster` and `stair_newel`;
the handrail keeps `stair_rail`.

### Guard upstairs

With `guard` on, every edge of the opening except the head edge gets a level guard
36 in above that floor, same look, where no wall stands on it. The flight's balustrade
meets it at a newel at the head.

### Cost

All balusters of one stair are built as one geometry per material before they reach the
generator, so a stair adds at most 3 merged buckets (rail, baluster, newel), shared with
every other stair in the building. Wood spindles on a 14-riser flight with one open side
and a guard: about 40 boxes, about 500 triangles. No new program, sampler or pass.

## Piece 3: landings, L and U stairs

**What the owner can do once it lands:** draw a quarter-turn (L) or switchback (U)
stair with landings, closed, solid or open, with railings and head-clearance openings,
and walk it in first person.

### Model

- Optional `path`: the centreline from foot to head, 2 to 5 points, each turn exactly
  90 degrees. `from`/`to` stay written as `path[0]`/`path[last]`, so every reader that
  needs only the ends keeps working.
- Each interior point is a landing, a square of the stair width centred on the turn. Two
  turns closer together than the width merge into one half landing (a U). The gap between
  the parallel flights of a U is the length of the middle leg minus the width (0 = no
  well).
- Risers are shared out over the flights by length, with equal rise. Each landing sits at
  a riser boundary. Pitch rules apply to each flight.

### Openings, ceilings, railings

- The opening is the union of the flight strips and landings that need head space,
  as **one** outline per level (an L or U polygon), so slabs triangulate cleanly.
- Closed undersides: one sloped plane per flight and a flat underside under each landing.
- Railings run along the path: auto sides sample each flight and landing edge; the inner
  side of a U gets a continuous balustrade round the well.
- First-person stair travel follows the path through the landings.

### Editor

Drawing a stair: click the foot, click each turn, double-click the head; segments snap to
90 degrees. The card gets **Shape: Straight / L / U**, and each landing gets a drag handle.

### Cost

Same parts as straight stairs, plus one box per landing. No new material, program,
sampler or pass.

## Not in this build

Winder treads, curved and spiral stairs, glass and cable railings, turned (lathe)
spindles. Each can follow as its own item.

## Who does what

- Codex: all implementation, test first.
- Gemini: reviews (Claude review job if Gemini is out).
- Claude (manager): contracts, look checks in the views the owner uses, before/after shots.
