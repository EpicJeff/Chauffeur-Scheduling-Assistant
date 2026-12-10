# Twin fixtures on models, line corners and covered shade: design

Five owner bugs, one build. Causes were found in the code first; each section states the cause, the fix and how it is checked.

## 1. Multi-segment line lights break at corners

**Cause.** `linePieces()` (`static/twin/live/fixture_geometry.js`) cuts the whole path into 1 to 4 equal lengths and turns each one into a straight rectangle from its start point to its end point. A piece that spans a corner becomes a chord across the corner: the light sits off the drawn line, faces the wrong way for `out`/`in`, and the next piece starts somewhere else. The live `RectAreaLight` pool, the bake (`rectPieces`, `emitterSamples`) and the glow tube read the same pieces, so the artifact shows everywhere. Separate fixtures drawn end to end never span a corner, which is why they look right.

**Fix.** Pieces never cross a corner. Each straight run gets `ceil(run / 4 ft)` pieces; when the total passes the piece budget (8), the longest runs keep theirs and short runs fall to one piece each; a run never has zero. Each piece faces from its own run's direction. `t` (palette position) stays the arc-length midpoint, so multicolour lines do not change.

Live pool: a line's pieces count against the tier's `area` quota. A 3-run line on Low (quota 2) would show one run dark when not baked. The pool takes a line's pieces together or the nearest pieces first, and anything over the quota is lit by the bake as today (the line is an exact baked rect on every tier up to `bakedRects`).

**Bake.** Piece geometry is a bake input, so the bake version moves: one rebake.

**Check.** Unit tests on `linePieces` (L, U and zig-zag paths: every piece lies on the path, piece normals follow their run, budget respected). Screenshot an L-shaped line under a porch ceiling, before and after, live and baked.

## 2. Covered and shaded surfaces do not match

**Cause.** Shade light comes from three separate terms that were tuned apart:
- the hemisphere sky colour is the sky's cosine-weighted irradiance normalised to its peak channel, so open up-facing shade gets the full blue of a clear sky;
- up-facing surfaces under a roof swap that blue for `coverDelta` (`twin_view.js` `applyIndoorSky`): a desaturated ground colour at 0.65 plus a sun bounce, which reads warm brown;
- vertical faces get half sky and half hemisphere ground, which cancels to a neutral grey and is darker.

So the same tile reads blue in tree shade, brown under the pool house roof, and grey on a wall, as in the owner's capture.

**Fix: one shade model.** Every surface's fill is `sky visibility x sky irradiance + (1 - sky visibility) x bounce`, with one bounce colour for all of them:
- **Sky visibility**: up = 1 in the open, vertical = 0.5, covered up-facing = the existing cover factor. Same formula for all.
- **Bounce**: the hemisphere ground colour (the sunlit ground irradiance times ground albedo), the same value vertical faces already get, not a separate desaturated mix. Covered and vertical shade then share one colour.
- **White balance**: the sky term is balanced against the combined sun + sky illuminant, the way a camera does, so open shade reads slightly cool, not blue. One constant (target: open-shade chroma at most a third of today's), set by measurement.

**Check.** A demo scene with a tree over paving, a covered porch slab and a shaded wall, captured at 10:00, 13:00 and 17:00. Report the mean hue and chroma of the three patches before and after; target: the three within a small hue spread, open shade modestly cool, covered and vertical shade the same family. Side-by-sides with the owner's view type (overview, porch close-up). No new samplers, no new uniforms (the ring lanes in use carry the new terms), so no cost change; report draws and program counts anyway.

## 3. Any light can be placed on a model; every surface is clickable

**Cause.** The fixture tool's surface pick (`fixtures.js` `surface()`) calls `library.surfaceAt()`, which returns a model-part hit first. That hit carries no point or normal, so a model under the cursor either throws or falls through to the ground. Walls, floors and ceilings work because only they carry a point.

**Fix.**
- The model-part pick returns the hit point and the face normal (world, then lot frame). `surface()` uses them for every hit kind it does not know, so models (house and yard), porch columns, stairs and other drawn pieces become placeable surfaces for point, spot, line and area fixtures and lamp models.
- A fixture placed on a model is anchored to it (`pointAnchor` already supports items): it moves, turns and is deleted with the model, like a fixture on a wall.
- Area on a model: `facing` defaults to the clicked face, as on a wall.

**Check.** Editor tests that place each fixture shape on a model item and a yard model, then move the model and read the fixture. Browser check on the demo house.

## 4. Anchor direction becomes a rotation, with gizmos

**Cause.** The Library anchor panel snaps the direction to four presets (Down, Up, Out, Back). There is no left/right axis and no roll, which an area anchor needs.

**Fix.**
- Anchors store `rotation_deg: [pitch, yaw, roll]` in the model frame. `dir` stays stored, derived from the rotation, so older readers and saved models keep working; an anchor with only `dir` reads as the rotation that gives it, roll 0. Server validation (`services/twin_model_anchors.py`) mirrors this.
- The panel shows Position (in) and Rotation (degrees) fields, with presets kept as quick buttons named for what they do: Down, Up, Front, Back, Left, Right.
- The Library preview gets the editor's move/rotate gizmo (`gizmo3d.js`) on the selected anchor; W/E switch move/rotate, as in the editor.

**Check.** Round-trip tests (old `dir` anchors, new rotations, server and JS agree to 1e-6). Browser check of the gizmo in the Library.

## 5. Area light as the model's own surface (the TV screen)

**Cause.** An area light always draws its emitter as a flat unlit rectangle (`fixture_glow.js`), so over a TV it hides the screen.

**Fix.**
- Light anchors get a `shape`: point, spot, line or area. Area anchors carry `size` (metres); line anchors carry `to`, as fire points do. All four light the scene through the existing emitter path (live pool and bake).
- An area light, as an anchor or a placed fixture, can name a **glow part**: a part of the model under it (the screen). When it names one, the white rectangle is not drawn. The part itself lights up using its own material: its base colour/texture, times the light's colour and brightness, as emission. Off, the part looks as it does today. On a TV this is the screen showing its own image while it lights the room.
- Picking the part: in the Library, "Glow part" lists the model's parts (click to pick, as material slots do). An area light placed on a model in the editor offers the clicked part.
- Cost: the glow part's material gains one emissive term from the texture it already samples; no new sampler. One program variant per glowing material.

**Check.** Demo TV model with a screen texture: off, on, dimmed and coloured, live and baked. Draws, programs and texture units before/after.

## 6. Preview fixture light in the editor

**Cause.** The editor never mounts the live light rig (`live/modes.js`, `createRealLights`, `createFixtureGlow`); it shows edit-time materials and fixture markers only, and it does not display the bake (`bake/runtime.js` keeps the editor's own materials). A fixture's light is only visible on the house page.

**Fix.**
- A "Preview light" switch on each light fixture's card, and "Preview all fixtures" beside Day / Night / Now / Live.
- A small editor module drives the existing real-light pool and line/area glow (and model lamp parts) from the plan being edited, treating switched fixtures as on at full output. It re-resolves on every plan change, undo and redo, so edits show on the next frame.
- Real-time only. The editor does not display lightmaps (a bake is stale the moment a fixture is edited), so the preview is direct light plus the tier's shadow caster, with no baked bounce; it reads slightly harder than a baked house page. Showing baked light for unchanged fixtures is out of scope.
- Look-only: nothing goes to Home Assistant, nothing is saved, the bake and its key are unchanged; switches clear when the editor closes. Fire pits, effects and live HA state stay house-page only.
- Tier quotas as on the house page; fixtures beyond the quota glow only and the card names them.
- Cost: zero when no preview is on (pool created on first switch). On: the house page's Lights-mode cost for the tier, same programs, no new samplers or uniforms. Warmed at editor load to avoid a first-switch hitch.

**Check.** Night scene with demo fixtures (point, spot, L line, area): previews off/on, edit colour and size live, undo. Draws, programs, texture units, frame time on Low and High.

## Pieces

1. **Line lights follow their corners** (section 1). The owner can draw one line light around a corner and see it lit evenly.
2. **Shade that matches** (section 2). Open, covered and wall shade read as one light.
3. **Lights on models** (sections 3 and 4). Click a TV, lamp or any model to place any light on it; set anchor rotation freely with fields and gizmos.
4. **The TV screen is the light** (section 5). Area (and line) anchors on models; an area light lights a model part with its own material.
5. **Preview fixture light in the editor** (section 6). Switch any fixture's light on in the editor and tweak it while seeing its light.

Pieces 1 and 2 need one rebake each when they land. None of this removes anything a person can do: the four direction presets stay as buttons.

## Makers

- Piece 1: Codex (geometry and tests). Review: Gemini.
- Piece 2: Gemini (shader and look iteration with captures). Review: Codex.
- Piece 3: Codex (editor pick, anchoring, server validation, gizmo wiring). Review: Gemini.
- Piece 4: Codex for anchor shapes and data, Gemini for the glow-part material. Review crosses.
- Piece 5: Codex (preview rig, then switches). Review: Gemini.
