# Follow-up: one object lamp never reads fresh after a bake

Builds on `2026-12-21-bake-freshness-and-publish-gate.md`. That fix landed in v2.499.1196.

## What the owner sees
After a bake, the strip still says `Lighting out of date: object:main-house:item:19 (inputs changed)`. It is a lamp-type item, a TV model, sitting on a porch fireplace's mantel. Pressing Bake runs and finishes, then the strip shows the line again. Every other light reads fresh.

## What it means
"Inputs changed" for one light only means its quick signature differs from the one the bake stored. That signature covers its position, range and channel. An object lamp's position is read from its placed mesh in the live scene. The lead is that this lamp's position, or another signed field, comes out differently between the scene the bake signed and the scene the strip checks later. A mantel-hosted model that settles after its fireplace loads or rebuilds would do this.

## Approach
1. Reproduce on the owner's export in an isolated browser harness. Measure the light's signed fields at mount, after settle, after a rebuild and after a bake, and name the field that moves. If the stand-in assets hide the bug, use a demo-house lamp on a porch fireplace mantel.
2. Write a failing test, then fix the cause at its source. The bake signing and the strip keep using one shared position for the lamp. The fix works for any house, with no special case for this item.
3. Independent review by Codex, then a browser check: bake, then confirm the strip reads fresh with the lamp included. Land as v2.499.1197.

## Pieces
One piece. Once it lands, a bake clears the strip for this lamp, and Publish, which needs a complete bake, works again for this house.

## Makers
Claude job (browser repro and fix; Codex cannot drive a browser). Codex reviews.
