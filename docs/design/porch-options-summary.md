# Porch options: summary for approval

Full design: `docs/design/porch-options.md`. Three pieces, each landing on its own.

**1. Sides: Screened or Railing**
- Porch card: Sides = Open / Railing / Screened, rail height (36 in default).
- Screened: framed panels between posts. Bottom plate, mid rail, top rail under the
  porch beam, a mullion on spans over 6 ft, screen above the mid rail. Below it:
  pickets, cable, panel, a knee wall or more screen.
- Railing: a guard rail on an open porch (pickets, cable, panel).
- Material slots: frame (defaults to the posts' material), screen, lower, knee wall.
- Any one side can be left open from its side card. House sides never get screens.
- Porches the floor-plan reader marked screened get the new framed look.
- Stairs leave a framed gap.
- Cost: frame +0 draws, screen +1, pickets +1, knee wall +1 if chosen. No new
  shaders or samplers. Screened houses rebake once.

**2. Porch doors**
- Side card: Add door. Width (2-6 ft; doubles over 4 ft), height, hinge, swing,
  model, frame and screen materials. Slide and width handles, Scene row.
- Screened side: screen door; railing side: gate. It cuts its own gap.
- A door on a side with stairs centres on them, and stairs centre on a door.
- Default door +0 draws. Not included: an open animation or a door sensor link.

**3. Fireplace**
- Side card: Add fireplace. Inset (into the porch) or Bump-out (past the edge, down
  to the ground, as in your second photo).
- Full-height wall to the beam, ceiling or roof. Surround material below a set
  height, upper material above. Optional beam mantel and hearth.
- Firebox model: replaces the built-in firebox, fitted like an opening's model.
- Fire: new **Fire** anchor kind on models (a point or a row along the logs). The
  built-in firebox has one. A model without one shows no fire, and the card offers to
  add it.
- Fire state: a linked switch decides; with no switch, a **Fire on** toggle
  decides, default off.
- Cost: +2 draws, about 150 triangles; a lit fire +2 draws and its light. No chimney
  above the roof yet.

**Order and overlap:** the roof-gap build is moving porch beams onto the post line.
Screens read the beam from the same value, and I recheck after it lands.

Approve to start piece 1.
