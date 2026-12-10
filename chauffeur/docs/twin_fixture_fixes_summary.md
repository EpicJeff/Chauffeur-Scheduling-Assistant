# Twin fixtures on models, line corners, covered shade: approval summary

Full design: `docs/twin_fixture_fixes_design.md`.

**1. Line lights at corners.** Cause: a line light is cut into up to 4 equal straight pieces along its total length, ignoring corners. A piece that spans a corner becomes a chord across it, so the light leaves the wall and faces the wrong way (your deck strip). Fix: pieces never cross a corner; each straight run gets its own pieces (budget 8), each facing from its own run. Same pieces feed the live lights, the bake and the glow. One rebake.

**2. Shade that matches.** Cause: three separately tuned fills. Open up-facing shade gets the full clear-sky blue; covered up-facing shade swaps it for a warm desaturated ground bounce; walls get half sky, half ground, which reads grey. Fix: one shade model for all surfaces: sky visibility x sky light + the rest from one bounce colour (the one walls already get), with the sky white-balanced against sun + sky so open shade reads slightly cool, not blue. Measured on a demo scene (tree shade, porch slab, shaded wall at 10:00, 13:00, 17:00): hue and chroma of the three patches before and after. No new samplers or uniforms. One rebake.

**3. Any light on any surface.** Cause: the placement pick finds the model first but returns no point or normal, so a click on a model throws or drops to the ground. Fix: the pick returns the hit point and face normal; models, porch columns, stairs and other drawn pieces become placeable for point, spot, line, area and lamp models. A light placed on a model is anchored to it and moves and deletes with it.

**4. Anchor rotation and gizmos.** Anchors store a full rotation (pitch, yaw, roll). The panel shows Position and Rotation fields, with quick buttons Down, Up, Front, Back, Left, Right. The Library preview gets the editor's move/rotate gizmo on the selected anchor. Old anchors keep working.

**5. The TV screen is the light.** Light anchors get a shape: point, spot, line or area. An area light (anchor or placed fixture) can name a glow part of the model under it. Then no white rectangle is drawn: that part glows with its own material (its texture times the light's colour and brightness) while the area light lights the room. Off, the part looks as today. No new sampler.

**6. Preview fixture light in the editor.** A "Preview light" switch on each fixture's card and "Preview all fixtures" beside Day / Night / Now / Live. The editor drives the house page's real-time lights and glow from the plan you are editing, so changes show at once. Real-time only: the editor does not show lightmaps, so there is no baked bounce and it reads slightly harder than a baked house page. Look-only: nothing goes to Home Assistant, nothing is saved, the bake is unchanged. Zero cost when off; on, the house page's Lights-mode cost for the tier.

**Pieces, landed in order:**
1. Line lights follow their corners.
2. Shade that matches.
3. Lights on models, with anchor rotation and gizmos.
4. The TV screen is the light.
5. Preview fixture light in the editor.

**Makers:** Codex for pieces 1, 3 and 5 and the anchor data in 4; Gemini for piece 2 and the glow material in 4. Each reviewed by the other maker. Nothing a person can do today is removed.
