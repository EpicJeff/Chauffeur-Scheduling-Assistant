# Light models on a room fireplace face out

## Problem

A model light fixture (a lamp, or a TV model on a light) placed on a room fireplace lies flat, face up. The same model on a plain wall faces out of the wall.

The Lights tool reads the facing from the surface it hit. A wall hit carries its facing. A room fireplace hit carries only a point, so the tool falls back to "floor" and stores an upward mount.

## Fix

When the Lights tool hits a room fireplace, it takes the fireplace's outward facing from the wall the fireplace is built on (the same rule the Library already uses for items hung on a fireplace), turned with the building. The point is already on the fireplace's front face, so the model sits flush on the chimney breast.

This covers placing or moving (Move) a model fixture, and area lights on Clicked face. Explicit Out keeps the fixed lot direction, as on walls. Line fixtures drawn on a fireplace now default to Out/In as on a wall.

Fixtures already saved flat on a fireplace keep their stored facing until moved. Use Move once to fix them.

## Out of scope

- Fixtures following a fireplace when the fireplace moves.
- Library items hung on fireplaces. They already face out correctly.

## Checks

- Editor tests: a fireplace placement stores the wall's outward normal, including on a rotated building. A move onto a fireplace does the same. A plain wall is unchanged.
- A demo still of a model fixture on a room fireplace, before and after.

## Pieces

One piece: it lands as soon as it is reviewed.
