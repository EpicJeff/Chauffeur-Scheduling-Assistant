# Baked tier: technical plan for the proof

Design: `2026-12-23-twin-baked-tier.md`, approved, piece 2. This plan settles how the light is stored, how placed models get light, how the device adds it up, and the sun.

**What the owner can do once it lands:** pick Baked for their own house, on the panel or anywhere else, and compare it with High and Low by day, dusk and night, with a lamp switched.

## Measured on a copy of the owner's house, dev PC

| Fact | Value |
|---|---|
| Light layout today | 9 pages of 2048, 69,081 charts, 22.3M texels |
| Charts under 4 texels across | 75% |
| Same charts capped at 4 texels a foot, 2 texel border | 16.3M texels, an estimated 18 pages of 1024 at 85% fill |
| One lamp at 4 a foot, 8 bits a channel, lossless | 0.5 MB, 18% of the 64 texel tiles lit |
| Sky at 4 a foot, same format | 4.3 MB |
| Cycles, 4 a foot, 64 samples, denoised on the GPU | 7 to 8 s a layer |

What follows from it:

- **Halving today's pages is not safe.** Most charts would be under 2 texels across, and light would bleed between neighbours. Baked gets its own layout, packed for 4 a foot with full borders.
- **Layers are small enough to store without loss.** 29 lamps, the sky and 12 sun positions come to about 70 MB of files, if the other lamps resemble the one measured and sun bounce resembles the sky. The device fetches only what it is showing.

## 1. Layout

- Built by the existing atlas code with `density` 4, `page` 1024 and `gutter` 2. Outdoor surfaces keep their own lower densities, capped at 4. The layout key includes these numbers, so it cannot be mistaken for the shadow bake's layout.
- **One set of coordinates, two resolutions.** Live light uses 1024 pages. The detail layer uses the same pages at 2048, so 8 texels a foot, with no second set of coordinates.
- High, Medium, Low and Max keep today's layout and bakes. No existing key changes.

## 2. Layers

| Layer | Count | Holds |
|---|---|---|
| Lamp | one a lamp | direct light and half of the bounced light of a white lamp at full output (owner, 2026-12-27; sky and sun keep all of theirs) |
| Sky | 1 | light and bounce from an even white sky |
| Sun bounce | 12 to start | bounce only, from a white sun: 3 times of year by 4 times of day; more if the pictures show a jump between them |
| Detail | 1 | sky at 8 a foot divided by sky at 4 a foot |

- **Colour is kept** in lamp, sky and sun layers, so a wood floor warms the wall beside it. Lamp colour multiplies it live. Cycles leaves a pink or purple tint on white light when it denoises colour; the fix is to denoise brightness and take the colour ratio from a blurred copy. If that fails, lamps fall back to one channel.
- **Detail is a ratio, not plain contact shadow.** The sky layer already contains contact shadow. Multiplying a second one over it would darken corners twice.
- The denoiser loses 1 to 2% of the sky's energy and 12% of lamp 0's. Each layer stores the mean of a short undenoised bake and is scaled to match it. The loss sits in the bright spot beside the lamp, so the picture is checked there too.

### File

One file a layer, `<bake key>/<layer id>.png`, and one `baked.json`.

- Pages are cut into 64 texel tiles. Tiles where every channel rounds to 0 are left out. The rest are packed into one RGB PNG, row by row.
- Value = `round(255 * sqrt(light / scale))`, `scale` being the layer's largest value. The square root spends the bits on dark areas.
- `baked.json`: version, layout key, page size, page count, vertex rows, and for each layer its id, kind, scale, tile list and file size, plus the direction for sun layers.
- PNG is read without colour management or premultiplied alpha, so every byte arrives as written.

## 3. Placed models

Models are not in the light layout, and their merged textures share small swatches between faces, so those coordinates cannot carry light.

- **Light is stored at each corner point of the lightest model, one texel a point,** in extra pages after the surface pages. They use the same layers, files and summing. The vertex shader reads its texel by number, so a model costs no extra texture unit in the pixel shader.
- About 400k model triangles should need a few hundred thousand points, less than one 1024 page. To be counted by the exporter.
- **Large flat triangles** such as rugs are split until no edge is over 1 ft. The exporter and the viewer call the same function, so the points match. The added triangles are reported.
- **The bake ships the point map; the viewer does not work it out.** (Changed 2026-12-25 after review.) A second file lists, for each part of each model, the point number of every corner, and the added corners and triangles where edges were split. Corners are named by their place in the drawn part, which stays the same whether a model was merged with the yard or loaded late; coordinates do not. One exception: a mirrored model that loads late keeps its mirroring in the node's matrix, and its triangles run the other way round than in the yard merge. So corners are always counted in front-facing order: where the node's world matrix mirrors, each triangle is read last corner first. The viewer checks the corner count and a few corner positions, within 1 mm, and then only copies numbers. Working it out again on the panel would take many seconds and could differ in the last digit, and a difference loses the model's light.
- **What a lamp is doing never decides which parts get points.** Glow parts are told by how the model was authored, not by its brightness at that moment.
- **A placed model that is missing from the scene at export is named,** so the baker stops or warns instead of leaving it out.
- **Points buried inside another object** read black and would smear. The baker marks points that mostly see the backs of faces, and the packer gives them the average of their unburied neighbours.
- **An object is lit as a whole or not at all.** If any part of a model fails the check, the whole model keeps Low's lighting, so one object never looks half and half.
- Bake noise: 256 samples and an average over the corners that share a point.
- **Everything solid that stands still gets points** if it has no chart: models in cabinet runs, window frames, fireplaces, conduit. (Changed 2026-12-25: on the house copy these were 309k triangles left on Low's lighting beside baked walls.) Doors get points in their closed pose and keep that light when open.
- Robots and anything else that moves use today's light grid.

## 4. Adding the layers up

- **Two passes for a change.** The quick pass takes the finished tile and adds only what changed: new minus old multiplier, for the layers that moved. It needs that lamp's layer alone, so a switch shows at once. The exact pass then rebuilds the same tiles from all their layers in the background, so rounding never builds up. Where the exact pass is as cheap as the quick one, only the exact pass runs. (Changed 2026-12-25: rebuilding alone took 35 steps for one lamp in an invented 18 page house, and in daylight needs the sky and three sun layers decoded too.)
- **Quick passes are limited.** Each one rounds again, and in a model of the shader a lamp that kept changing drifted visibly within 5 to 10 seconds. A tile gets at most 3 quick passes, then an exact one, and its quiet time is its own, so one flickering lamp does not hold off the rest of the house.
- **The unit of work is a 64 texel tile, not a page.** The packer sorts charts by size, not by place, so one lamp can touch most pages while lighting a fraction of their tiles.
- For each tile to rebuild, every layer with light there is added in 16-bit float, then the direct sun, then a small dither, and the result goes to a waiting area of 1,024 tiles. Finished pages are `R11F_G11F_B10F`, 4 bytes a texel, in one texture array: surface pages first, then vertex pages. Vertex tiles get no dither.
- **Only touched tiles.** A lamp that changes rebuilds only the tiles its layer lists. Sky and sun changes rebuild all lit tiles.
- **Spread over frames:** a fixed number of tiles a frame while the picture is still, none during an orbit. The waiting area is copied into the finished pages in one frame, so a lamp switch shows at once, not in patches. A change larger than the waiting area goes in several copies.
- **One smaller mip level, no more.** The 2 texel border supports one halving; further levels would bleed between charts.
- **Fetching:** a worker fetches and decodes the PNGs and hands over only the tiles asked for. Decoded layers stay in main memory up to a limit, 256 MB to start: the sky and each sun are about 50 MB decoded, a lamp about 10, so sky and three suns alone need 200. Past the limit, layers that are switched off go first, then the most recently used of the rest, because a full rebuild reads them in a circle and dropping the oldest would miss every time. Files stay in the browser's cache by bake key.
- **Memory on the graphics side:** live light 18 pages, 75 MB, or 94 MB with its one mip level (design: 117). Detail, one channel compressed, 38 MB, or 50 MB with mipmaps (design: 44). The waiting area and the tiles on their way in add about 28 MB, to be measured.
- If the device cannot draw to the packed float format, the tier is not offered and says so.

## 5. Sun

- **Bounce:** the two or four nearest sun layers are blended by the sun's position.
- **Direct sun:** one 2048 shadow map of the house, drawn when the sun has moved enough. Then the tiles being rebuilt are drawn in the light layout with position and normal, testing that map with a soft edge. This runs in the tile rebuild, so an ordinary frame pays nothing for it.
- **How often:** when shadows would move by more than one light texel at 10 ft from the caster, about every 2 minutes at most. The threshold is set from pictures.
- Leaves cast from their captured cards, so tree shadows stay broken up.
- **Risk:** at 4 a foot a shadow edge is 3 inches wide per texel. Task 37 reports pictures at 4 and 8 a foot on the pages with sunlit floors.

## 6. Frame

- **Plain:** colour texture x (live light x detail) + glow, tone mapped in the same shader. Three texture units.
- **Depth first.** (Added 2026-12-25 after measuring Low on the house copy.) Rooms shade 4.2 to 5.9 layers a pixel, the overview 1.6; the budget is 2. Sorting draws by distance only reaches 3.9 to 4.5, because surfaces are merged across a whole floor. Writing depth first brings it to 1. So large settled surface triangles, 0.05 square metres and up, are drawn twice: depth only, merged into a few position-only meshes, then colour. Models and small triangles are not in the depth pass. Measured on the house copy: overview 1.05 layers and 309 draws (Low: 1.41 and 361), rooms 1.3 to 1.5 layers (Low: 4.1 to 5.8), for 66k extra triangles and no visible change. A limit of 0.2 square metres gave 2.1 to 3.3 layers in rooms. The cost by the synthetic test is about 7 ms for 250k triangles on the panel, against about 4 ms for each layer saved. The panel decides whether it stays on for the overview.
- **Settled solids are opaque.** Today the viewer marks every solid surface see-through and clipped, so floors can fade. Baked does that only while a fade is running.
- **Draws:** Low takes 342 in the overview with looks on: 58 are truly solid or cut-out, 284 marked see-through, most of them solid. Grouped by floor and texture, solids need fewer. Plain colour and glow travel with the corners, so they do not split draws.
- **Rich:** adds surface detail and one captured reflection, for floors, counters, glass and water.
- Static surfaces are merged by material within a building level, so floors and cutaways still hide on their own. Budget: 150 draws, 250k triangles, 33 ms.
- Rooms, focus, cutaways, picking, live devices and controls work as on Low. Anything without baked light draws with Low's lighting.

## 7. When the bake is out of date

The bake key covers the layout, every lamp's place and shape, every placed model's look and position, and the surface colours. For the proof one key covers the whole house. If it does not match, Baked says the house has changed since its bake and draws the Low way. Relighting only what changed belongs to the full tier.

## 8. Making the bake

1. The PC bake page builds the house as it does today and exports the neutral scene: surfaces, model points, blockers, lamps, surface colours.
2. The baker, Cycles in Blender, turns the scene into layers. **The owner chose Cycles only on 2026-12-25;** we do not build our own.
3. The packer writes the files and uploads them to the add-on under the bake key. `baked.json` goes last, so an interrupted upload never counts.

The bake runner starts Blender in the background from a path set on the PC. Without one, the button says Blender is needed. Nothing is installed automatically.

The projected time is 42 layers x 8 s, about 6 minutes, plus model points at 4 to 7 s a layer if they cannot share the same bake. That can pass the 5 minute goal; the first full run measures it. Measured on 2026-12-27: 84 minutes.

## Tasks

| # | Work | Maker | Proof it works |
|---|---|---|---|
| 31 | Layer format, storage and routes (`static/twin/baked/format.js`, `services/twin_baked.py`) | Codex | Node and Python tests: round trip, missing tiles, interrupted upload, permissions |
| 39 | Layout at 4 a foot, scene export with model points and split triangles (`static/twin/baked/layout.js`, `scene_export.js`) | Codex | Tests on the demo house: no chart under 2 texels, same points in export and viewer |
| 40 | The bake ships the point map; lamp state never decides which parts are lit; missing models are named (`static/twin/baked/point_map.js`, storage and routes) | Codex | A model merged late gets the same points as on time; size and viewer time on the house copy |
| 34 | Baker run from the PC bake runner: all layers, energy match, buried points, packing, upload | Codex | Full bake of the house copy, with time and a seam and leak check by picture |
| 35 | Adding the layers up; live lamps and time of day (`static/twin/baked/sum.js`) | Codex | Sum equals the reference within 1/255; no work during an orbit |
| 36 | Plain surfaces and models under baked light, depth first, merged draws (`static/twin/baked/frame.js`) | Codex | Layers a pixel, draws and triangles on the house copy; hiding and fades as on Low |
| 41 | Rich surfaces, lamp glow, smooth edges. Needs real layers from 34 | Gemini | Pictures against High; texture units |
| 42 | Plants and trees: captured normals and openness on the cards, self-shadow, shade from neighbours, crown-shaped ground shadows (`static/twin/baked/plants.js`) | Gemini | Crown brightness, spread and shadow area against High; redraw time |
| 37 | Sun shadow into the light pages | Gemini | Pictures over a day; cost of a page |
| 38 | Baked as a choice, off by default; out of date and unsupported messages | Codex | Tests, and pictures in the views the owner uses |
| 9 | Review, land as a piece, panel readings | Claude | 33 ms go, 33 to 50 owner decides, above 50 stop |

31, 39, 35 and 40 need no baker, so they go first. A made-up layer set of the demo house stands in until 34.

Nothing reaches the owner before task 9. The piece lands whole: storage or a baker without the tier to look at would give the owner nothing to do.

## Open risks, in the order they are met

1. Seams and light leaks at 4 a foot in thin charts.
2. Noise and black points on models.
3. Time on the panel to fetch, decode and sum when a lamp switches.
4. The plain frame holding 33 ms with the real house: the panel test used synthetic shapes.
