# Baked tier: design

Status: approved; the proof piece ships in v2.499.1241 (2026-12-27), and the panel readings decide what follows. The short version is `2026-12-23-twin-baked-tier-approval.md`; the baker test is `2026-12-23-twin-baked-tier-bakeoff.md`.

## Goal

The twin looks close to High on the Raspberry Pi 5 wall panel and holds 30 frames a second while orbiting. Time of day still moves, and lamps controlled by Home Assistant still switch, dim and change colour live.

Baked is a new tier. High, Medium and Low stay, and a household without a baked house keeps using them.

## Where the panel stands

Readings from the owner's panel on 2026-12-23, on Low at native resolution (1920x962): 586 ms a frame, 603 draws, 1.67M triangles. A rough fit of two readings, each one or two frames long, puts about 505 ms in pixels and 80 ms in fixed work. The target is about 18 times faster, so lighting and geometry both have to change.

## What the panel can do

Measured 2026-12-23 on the panel: synthetic shapes, plain WebGL, nothing else on the page, every layer shaded. Median frame, graphics work included.

| Test | ms |
|---|---|
| Empty frame, without / with 4x smooth edges | 3.7 / 10.9 |
| Baked surface, 1 / 2 / 4 layers deep, smooth edges | 15.4 / 19.7 / 28.5 |
| Baked surface, 1 layer, no smooth edges | 7.4 |
| Rich surface (detail and reflection as well), 1 / 2 layers | 21.6 / 30.6 |
| Leaf cards, 2 layers | 15.6 |
| 100k / 250k / 500k / 1M triangles, 1 baked layer | 19.2 / 22.9 / 27.0 / 38.1 |
| 250k triangles in 100 / 600 draws | 23.3 / 23.9 |
| Rich, 2 layers, 250k triangles, 100 draws | 48.3 |
| Add 4 / 16 light layers into one 2048 page, mipmaps included | 11.5 / 13.2 |

- **Light has to come from textures.** A baked layer costs about 4 ms.
- **Rich surfaces everywhere miss the target** at 48 ms. The parts add up to about 38 ms; the cause of the other 10 ms is not known.
- **Plain baked surfaces, 2 layers and 250k triangles should take about 27 ms.** This is a sum of parts and was not measured together. The rich case shows such a sum can fall 10 ms short.
- **Draws are cheap for the graphics chip.** The app's own work per draw was not in this test.

## Budget and stop rule

| Per frame, orbiting, native resolution | Budget |
|---|---|
| Whole frame | 33 ms |
| Base and 4x smooth edges | 11 ms |
| Surfaces | 10 ms |
| Triangles, 250k at most | 7 ms |
| App work and overlays, 150 draws at most | 5 ms |

The proof is judged on the panel, with the owner's house, in the default overview and on each floor:

- **33 ms or better:** go.
- **33 to 50 ms:** the owner decides, with the pictures.
- **Above 50 ms:** stop.

If a view is over budget, cuts come in this order: rich surfaces only when near, no smooth edges while moving, fewer triangles, 75% resolution while moving.

These are engineering budgets that the build is held to. They are not limits on what a person may place; the editor shows cost, as it does for the lawn.

## Light

1. **Baked on the PC, as separate layers.** Each lamp with half of its bounce (owner, 2026-12-27); the sky with its bounce; bounce from the sun for a set of sun positions along its yearly path (start with 12, tune in the proof). Contact shadow is its own layer. Everything is path traced and denoised.
2. **The panel adds the layers into one light texture**, only when a lamp, the sun or the weather changes. Each layer is multiplied by its live brightness and colour. Every frame then reads that one texture.
3. **The sum is always rebuilt from its layers**, never adjusted by adding and subtracting, so it cannot drift.
4. **Direct sun** needs a sharp shadow that moves. The panel draws it into the light texture when the sun has moved enough, a page at a time, never during an orbit.
5. **Moving things** (doors, robots) take light from the existing light grid and get a simple soft shadow.
6. **Cutaway views** keep the light of the whole house, as today.
7. **After an edit**, the changed parts use today's lighting until the next bake.

The sky bake removed in November was blotchy. It used one 1024 shadow map for the whole lot and 32 directions. This one is path traced and denoised, and the owner lifted that removal on 2026-12-23.

### Memory

At 8 texels a foot the owner's house needs 21 pages of 2048, 88M texels. One summed page set at that size would take 352 MB, too much for the panel. So there are two scales:

- **Live light at 4 texels a foot:** about 22M texels, 88 MB, or about 117 MB with mipmaps.
- **Contact shadow at 8 texels a foot:** it never changes, so it can be compressed to about 44 MB.

Lamp layers stay out of graphics memory; together they would take about 210 MB compressed at 4 a foot. They are read from the device's own storage when the sum is rebuilt.

### Switching a lamp

The lamp's own glow changes at once. The room light follows: about 80 ms of graphics work for the whole house (about 6 pages at 13 ms), spread over frames, plus the time to load the layers, which is not measured yet.

## Frame

- **Plain baked** material nearly everywhere: colour, live light, contact shadow and tone mapping in one shader.
- **Rich** material, with surface detail and a pre-made reflection, only for floors, counters, glass and water.
- Draw near to far, 4x smooth edges, lamp glow as sprites, no screen-space passes, native panel resolution. The panel's 75% browser zoom currently gives a 2560 wide picture on a 1920 screen.

**Differences from High that will remain:** plain surfaces will not show bumps reacting to a lamp, reflections will not show moving things, and shadow edges are limited to the light texture's resolution.

## Geometry

Low with the owner's models counts 381 draws and 1.19M triangles on the PC, most of it imported models. The panel shows another 222 draws and about 0.48M triangles that are not explained yet, so the first step of the proof counts them on the panel.

- Imported models get lighter through the models piece below.
- Plants and trees become captured cards; the lawn uses its far material.
- Static parts merge into few draws by material.

## Models piece

- **A publish step merges a model's parts** across materials into one mesh with one baked texture set. The editor keeps every part and its own material.
- **Kept apart:** glass, moving parts, glowing parts and parts tied to Home Assistant.
- **Each detail level gets a method** beside its percentage: Careful (today's, and the default), Merge first, or Crude. It also gets a limit on how far the shape may drift, and an option to remove doubled faces.
- **The Library shows the result** beside Full, with triangle counts, at the distance the level is used.
- **Texture resolution is set per model**, and a placed copy can override it. Size and memory are shown, with no hard limit. Copies that look the same share one texture, at the highest resolution any of them asks for.
- **"Keep original materials"** is available per model or per copy, with its draw cost shown.
- Unpublished edits draw the normal way.
- The middle detail level casts baked shadows, so changing its method marks the affected lamps for a new bake.

Existing models do not change until the owner changes their settings. Tried on the stored Low files, the crude method took the Outdoor Kitchen from 122k to 12k triangles, the Porch Swing from 74k to 4k and a Toilet from 26k to 4k. How they look has not been checked. Pool Equipment only reached 90k, because of its many small parts, so it needs Merge first.

## Baker

Today's baker has no sky and no real bounce. The bake-off tests our own baker, extended, against Blender Cycles on one room and one outside corner, and applies the owner's rule: Cycles wins if it gives higher quality in the same or less time. If quality is no better and it is slower, we stay with our own. Any other outcome goes to the owner.

If Cycles wins, only a PC with Blender can make a baked house.

**Bake time goal: 5 minutes for the full house, 30 seconds after one lamp moves.** Today, measured on the owner's house with 29 lamps, it is 6 min 37 s and 4 min 23 s, without sky or bounce. The new light adds work whose cost the bake-off measures, so this goal may not be met. Measured with the proof on 2026-12-27: 84 minutes for the full house. A later task makes bakes faster.

## Pieces

1. **Models.** The owner can make heavy models light, choose how, and see the result. Today's Low gets faster at once.
2. **Proof.** The owner can pick Baked for their own house on the panel and compare it with High and Low, by day, dusk and night, with a lamp switched. It lands as a choice that is off by default. The owner's go or no-go follows.
3. **Full tier.** Baked covers everything the twin can hold and is picked automatically on weak devices. Its tasks are set after the go.

The bake-off runs before the proof and lands nothing by itself.

## To prove, in this order

1. What the unexplained triangles and draws on the panel are.
2. Crude and merged models look right at the distance they are used.
3. A plain baked frame with 250k triangles holds the budget on the panel.
4. Time from switching a lamp to the full picture.
5. Cost and edge quality of the sun shadow at 4 texels a foot.
6. Seams, thin parts and light leaks in the denoised layers.
