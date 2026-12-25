# Merged models: plan for the second half of the Models piece

Design: `2026-12-23-twin-baked-tier.md`, section "Models piece" (approved 2026-12-24). The first half, reducers per model, landed in v2.499.1219.

**What the owner can do once it lands:** open the house on Low with fewer draws for the same models, choose texture resolution per model and per placed copy, and keep original materials where they matter.

**Goal (owner):** look like High, or as close as possible, and run like Low, about 30 fps on the panel.

## Why

On Low, a copy of the owner's house with reduced models is 396 draws and 584k triangles (v2.499.1219, PC). By material name, roughly 190 of those draws are model parts. One mesh per model should remove about 130 to 150. That is an estimate from the names; task 29 measures it.

## The idea: a "look"

A look is one finished file for one model as it is really dressed: the lightest detail level, its resolved part materials and one texture set. Copies dressed alike share it.

- **Its name is a key made from everything that decides its picture.** The viewer works out the key and uses the file only if that key exists. Anything newer than the last look, including an unpublished edit, draws the normal way. A stale look cannot show.
- **It replaces the detail level's file**, so the panel downloads one file instead of a level and its material textures.
- **Low uses it now and Baked will later.** Medium, High, Max and the editor keep the original materials.
- **It never enters a bake key.** Baked shadows still come from the middle level and the model records.

### Kept apart, as today

Parts that are see-through or cut out, glow, belong to a lamp or a hosted light, use a built-in look (mirror, screen, glass, water), or are skinned or morphing. They stay in the look's file as their own meshes with their part keys. A lamp with no chosen glow parts gets no look at all, because every part lights up. Robots, mowers, cars' live parts and heavy stand-ins get none either.

### Texture

- The reducers already carry each part's UVs onto the light mesh, and parts are never joined there. So the texture is made by drawing each part's colour into the new layout. The result matches what the Library's Compare already shows.
- **A plain-coloured part needs one small swatch**, shared by equal colours. A chart too small to hold a few texels also becomes a swatch of its average colour.
- Textured parts are unwrapped into flat charts: connected faces within 45 degrees of the chart's direction. Faces that would overlap in a chart start another.
- Two maps: colour (sRGB), and roughness with metalness at half size, left out when one value fits all. Library materials give the maps High uses, so a look is closer to High than Low is today.
- **Normal map: Auto by default**, with On and Off per model and per placed copy. Auto keeps bump detail from the model file's own materials and leaves Library and built-in materials flat. On includes any available normal maps on merged parts. The normal map uses the same size as colour and is redrawn into the new layout.
- Empty space is filled from the nearest colours so that smaller mip levels do not pick up background.
- It is drawn on the CPU in a worker. That makes it testable in Node and keeps it off the graphics card while the editor is in use.

### Resolution

Texels per foot of the model as placed. **Auto** is 32 a foot, up to 1024 a side. Any number can be chosen instead. There is no hard limit; the size and memory are shown. If a device cannot hold the texture, the maker halves it and says so. When copies that look the same ask for different values, the highest wins. How large the copy is placed counts too, in steps, so resizing a copy a little does not remake its look.

## Data

- Model record and placed copy (objects, openings, yard furniture): `texture_density` (positive number, or `null` for Auto on a model and "as the model" on a copy), `keep_materials` (true or false, or `null` on a copy to inherit), and `normal_maps` (true for On, false for Off, `null` for Auto on a model and "as the model" on a copy). None of them may change an atlas, lamp or occluder key.
- `DATA_DIR/twin/looks/<key>.glb`, and `looks.json`: `{version, looks: {<key>: {asset, bytes, width, height, triangles, draws, density}}}`.
- Routes: `GET /api/house/looks` and `GET /api/house/looks/{key}.glb` (WALL_OR_SERVICE), `PUT /api/house/looks/{key}.glb` and `PUT /api/house/looks` (PARENTS). Saving the list is a merge, so two desks cannot drop each other's work: the body is `{version, add: {<key>: row}, remove: [<key>]}` and the answer is `{version, looks, missing}`, where `missing` names added keys without a usable file. A save drops files that are in neither the new list nor the one before it and are over an hour old. A listed file that is lost or damaged leaves the list, so the editor makes it again.

## Who makes them

The house editor, for the published plan: after Publish, and when it opens and finds some missing. It works quietly in the background, one model at a time, and can be stopped by leaving. Nothing to press. A failure leaves that model drawing the normal way and is named in the status line.

## Tasks

| Id | Task | Maker |
|---|---|---|
| 25 | Which looks a plan needs, their keys, the new settings, and the store | Codex |
| 26 | The maker: unwrap, draw the textures, merge, write the file | Codex |
| 27 | The editor makes missing looks; Low draws them | Codex |
| 28 | Library and shelf controls, with size, memory and Compare | Codex |
| 29 | Check on real models, measure, version, review, land as a piece | Claude |

## Checks

- Keys: equal looks give equal keys in every tier; any change to a part's material, the level file, the fix, the density or the kept parts gives another. Atlas and lamp keys of a demo house stay byte for byte the same with looks on and off.
- Maker: made-up shapes in Node. Every texel of a face has the colour of the source at that point; no chart overlaps; swatches are shared; kept parts are untouched.
- Low on the demo house and, privately, on a copy of the owner's house: draws, triangles, texture memory, download size and pictures in the default overview, a room, and close up, before and after.
