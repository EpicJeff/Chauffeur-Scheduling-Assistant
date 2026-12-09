# Roofs and porches: approval summary

Full design: docs/design/roof-gaps-and-dormers.md

**What's wrong (causes in the code)**
- **Dormer:** a dormer is stored as part of its main roof, so the roof trim never cuts it. Its underside, eaves, gutters and back gable end show in the attic and rooms.
- **Front bay gap:** the gable end above the bay only extends down to a lower roof when both ends of the contact sit on that roof's main area. Here they sit in its overhang, so the extension is skipped and you see through.
- **Pool house patio:** the main roof sits below the patio roof everywhere they overlap, so the trim (which only cuts where one roof pokes through another) leaves it whole. Its eave, soffit and gutter carry on under the patio and drop below its front edge.
- **Porch framing:** on the patio front, the fascia is 1 ft out (the overhang), the beam is centred on the porch edge and the closed end is on the wall line. Those are three faces at three depths. The posts sit 4 in off the beam, and beams stop at the porch outline short of the roof corner.

**Fix**
1. **Watertight seams.** Wherever a roof meets a wall, gable end or roof, siding comes down to the roof or the roof reaches the wall.
2. **Dormers clipped by their roof.** Nothing of a dormer is drawn below the main roof's surface, and rooms look as if there were no dormer.
3. **A covered roof stops at its cover.** A lower roof running under a higher one ends at the higher roof's edge, with no eave, gutter or soffit underneath. The higher roof's edge comes down to meet it.
4. **Porch framing on one line.** The beam is centred on your posts, the closed end is flush with the beam face, the overhang gets a boxed soffit back to that face, and beams run to the corner post and butt there. Gutters stay on the fascia line. Your posts, overhangs and pitches never move; only the generated pieces follow them.

**Not in this build:** a walk-in dormer that opens into the room. I can file it as an idea.

**Proof**
- A seam probe casts rays along every roof edge near a wall or roof, and any miss is a gap. It runs on your export and on invented houses: a bay under a gable, a shed on a wall, a dormer, a patio over an eave, and gable, shed and wrap porches.
- Tests: no dormer below its roof, no covered roof under its cover, and beam, posts and end face lined up.
- Before/after captures of the bay, dormer and patio, which I check myself. Pictures in chat use invented houses only.

**Cost:** no new shaders, samplers or draws, and triangles about flat. One rebake.

**Pieces**
1. **Roofs meet cleanly:** the bay gap, dormers and patio roof stop.
2. **Porch framing lines up:** every porch roof.

**Split:** Codex builds the seam probe, the gaps and the covered-roof stop. Gemini does the dormer clip and porch framing. Each reviews the other.
