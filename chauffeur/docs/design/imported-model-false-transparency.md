# Imported models: solid parts drawn see-through

Bug fix. Some glTF models exported from Live Home 3D show one material (the
stone base of an outdoor kitchen) as see-through in the twin, while it is
solid in Live Home 3D.

## Cause (from the owner's outdoor-kitchen export)

- The stone, `Pool Slate Dark`, is `alphaMode: MASK` (cutoff 0.5 by default).
  Its base colour texture is an **RGB PNG with no alpha channel** and its
  colour factor alpha is 1.0. Nothing can ever be cut: the part is solid, but
  the file calls it a cutout. The marble top is the same (MASK, JPEG).
- GLTFLoader turns MASK into `alphaTest = 0.5`. Our pipeline treats any
  `alphaTest > 0` material as not solid:
  - the post stack's ambient-occlusion depth and normal pre-pass leaves it out
    (`post.js` `excluded()`), so the AO of the cabinet *behind* the stone is
    computed and composited onto the stone. That is the ghosted door and drawer
    outlines on the stone in the owner's picture.
  - the bake and model occluders class it as non-opaque (`bake/source.js`,
    `model_occluder_meshes.js`, `model_levels.js`), so it neither casts baked
    shadow nor occludes.
- The same exporter writes BLEND with alpha 1.0 in other files, which goes
  wrong the same way (blended pass, no depth write). Real translucent parts in
  this file (`Translucent_Resin`, a vent hood, both alpha 0.8) are correct.

## Fix: trust the image format, not the alphaMode flag

When an imported glTF model loads (every tier, the editor, the Library
preview, and the generated `lod*.glb` levels), each material that arrives
with `alphaTest > 0` or `transparent` (not transmission glass) is made
**opaque** when it has no possible alpha source:

- colour factor alpha is 1.0 (BLEND) or at or above the cutoff (MASK),
- no alpha map, and no vertex colours with an alpha channel,
- the base colour map is absent, or its image cannot carry alpha: a JPEG, or
  a PNG whose header says grey or RGB (colour type 0 or 2) with no `tRNS`
  chunk. The format comes from the glTF image's `mimeType` or file extension
  and the PNG header bytes; no pixels are decoded or sampled.

Opaque means `alphaTest = 0`, `transparent = false`, `depthWrite = true`,
`opacity = 1`, and `material.userData.alphaMode = 'opaque'`, which the bake
already reads. Anything else (RGBA or palette PNG, WebP, KTX2, unknown) stays
exactly as the file says. Transmission glass keeps today's single-pass path.
Nothing on disk changes; models already imported are fixed on their next load.

Cost: a 33-byte PNG header read per image, once per load. No canvas, no new
draws, shaders or texture units. Parts that become opaque leave the
alpha-tested or blended paths, so they get cheaper, join AO, and cast baked
shadows again.

## Out of scope

- Ambient occlusion for real cutouts (leaves, lattices). They stay out of the
  AO pre-pass, as today.
- A per-part Surface override (Auto, Opaque, Cutout, Blend). Kept as an idea
  unless the auto rule proves wrong on real models.
- RGBA PNGs whose alpha is all 255. Telling those apart needs pixel sampling;
  added only if a real model shows it.
- Turning soft-edged blends into cutouts.
- Rewriting stored model files.

## Checks

- Node tests on the real loader path with invented fixtures: MASK on an RGB
  PNG and on a JPEG (become opaque), MASK on an RGBA PNG (stays cutout), PNG
  with `tRNS` (stays), BLEND at 1.0 on RGB (becomes opaque), BLEND at 0.8
  (stays blend), transmission glass (untouched).
- The changed area's existing tests.
- Look check with an invented demo model of the same shape, before and after:
  default overview, focused and close-up, shown in the chat. Then the owner
  checks the real grill island on the PC.
