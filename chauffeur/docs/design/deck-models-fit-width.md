# Rangetop and cooktop models fit the opening width

## Problem

A Library rangetop model sits at the right height now, but it comes out too narrow for its opening. Deck models (rangetop, cooktop) are scaled uniformly to fit both the opening width and the slot depth: a rangetop slot spans the 25.5 in counter depth, while a cooktop fits a 22 in cut-out. Real rangetops with knobs run 26-28 in deep, so depth sets the scale and the width ends up short of the opening.

## Change

- Deck models scale to the opening width only. Depth never shrinks them. They are never scaled up.
- A model deeper than the counter keeps its back at the wall (or the island centre line) and its front stands proud of the counter, like a real rangetop's knob panel.
- New fit note when that happens: "Rangetop model is 27.0 in deep; its front sits 1.5 in past the counter." The width note ("shrunk to the 36 in slot") stays, and so does the note that the model is deeper than the cabinet below.
- The cabinet under a rangetop still drops to the model's underside, with the same minimum height and warning.
- Other run models (fridge, range, wall ovens and so on) are unchanged.

## Cost

No change in draws or triangles. Only the model's scale changes. The bake key marker moves to `+cooktop-rest-2`, so rooms with a deck model rebake once.

## Pieces

One piece: the fix lands as soon as it's reviewed.
