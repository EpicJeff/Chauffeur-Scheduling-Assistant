# Roofs join cleanly: approval summary

Full design: docs/design/roof-joins.md

**Causes found on your house**
- Overlapping house roofs only trim their top skin. The lower roof's hidden piece keeps its thickness, soffit and fascia, and that's what shows inside.
- Awning-type roofs are never trimmed by house roofs, so they either poke through or leave a gap.
- The pool house patio shed stops 0.75 ft above the gable surface. The planes really meet 1.1 ft further in, so today a siding step fills the gap.
- First-floor wall (likely): a wall's top uses the highest of the nearby roofs, not the lowest. The Office's east wall has no second floor above it and rises to the upper gable. This gets confirmed in the browser before anything changes.

**1. Roof to roof trim (this build).** Each roof is a solid slab. Where two overlap, the one that runs into the other is cut at the line where the surfaces meet. The cut covers top, thickness, soffit, fascia and gutters. It keeps what sits above the other roof, plus what passes under its eave outside the walls. An awning is always the one trimmed, never the house roof. Overdrawing is how you join: draw into the other roof and the result is clean.

**2. High edge joins (this build).** A shed's high edge within 3 ft of another roof extends up its slope until it meets that roof (max 6 ft). Nothing is stored, so moving either roof keeps the join. The patio joins its gable with no edit.

**3. Wall tops (next build).** Walls stop at the lowest roof above their floor. Interior walls between flat-ceiling rooms stop at the ceiling (from the ceilings build).

**4. Covered patio (next build).** A new **Closed end** setting on a roof edge over an open porch side. It builds a beam at ceiling height from the post to the house. A real wall section sits on the beam, in the house wall's plane, with its siding and thickness. The porch also gets its flat ceiling and keeps its posts. You set it on the roof card (Argyle can too); it is never added automatically.

**Cost.** 1 to 3: no new shaders, samplers or draws, just trimmed triangles. 4: about +2 to 4 draws. Each landing reports draws, triangles, programs and build time on your house, and needs one lighting rebake.

**Delivery.** This build lands 1 and 2 (shared trim code; the patio join is the proof). 3 and 4 follow as their own builds after the ceilings build lands, since both use its flat ceilings. Every piece is proved with before/after captures of your house.
