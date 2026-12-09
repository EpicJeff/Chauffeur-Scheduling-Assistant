# Porch fireplace and foundation fixes

Three owner bugs on screened porches, fixed together and landed once, so the house needs one rebake.

## 1. Bump-out fireplace roof is missing its sides

**Seen:** the small shed roof over a bump-out fireplace shows its top and its underside. Its fascia sides, the front and both ends, are missing.

**Found so far:** in Node the generator emits the fascia mesh (`porch-fireplace-roof-fascia`, 8 to 10 triangles) with every face pointing outward, including the flattened 1:12 case. The geometry is correct. The faces are lost later, in batching, the bake, a material, or a visibility filter.

**Fix:** reproduce it in the browser with the `twin-porch-fireplace` demo shot, find the stage that drops the faces, and fix that stage. Do not patch the geometry to hide the problem. The fix must hold on every tier, baked and unbaked, and in the editor and the viewer.

**Test:** a Node test that runs the real path where the faces were lost and checks that the fascia survives it. Before and after captures: the default overview and a close-up of the fireplace.

## 2. Fireplace outside faces get their own material

**Rule:** Surround and Upper cover only the faces inside the porch. An inset fireplace has three such faces: the front and both sides. A bump-out fireplace has one: the front. The surround/upper split height is unchanged.

**New slot, Outside:** every other face of the body. That is the back of an inset fireplace, and on a bump-out the two sides, the back, the closed underside and any body above the porch roof. Outside defaults to the house's siding, the same material the wall behind it resolves to.

- The data gains `materials.outside` in `porch_fireplaces.js` and `twin_porch_fireplaces.py`. Old houses need no migration: an unset Outside means siding.
- Hand path: an **Outside** row on the fireplace card, beside Surround, Upper, Mantel and Hearth, with "From the house" as the empty choice.
- Argyle: the fireplace materials take `outside` through the same op the card uses.
- The mantel, hearth and firebox are unchanged.

**Cost:** +1 draw per fireplace that has outside faces, which is every fireplace except an inset one with no exposed back. No new samplers.

## 3. Foundation posts and beam: separate meshes, materials and real UVs

**Seen:** posts and the beam above them are one mesh with one material, "Posts and beam". Box UVs stretch one 0-to-1 tile across a whole 8 ft beam and a whole post, so brick and siding smear (owner reference).

**Fix:**
- `porchSupportGeometry` returns `posts` and `beams` as separate geometries. They become two meshes, bake parts `foundation-posts` and `foundation-beams`.
- The foundation materials gain a **beams** slot. The card shows **Posts** and **Beam** as two rows instead of "Posts and beam". Beam defaults to the kit's trim, the same as Posts does today. It does not copy the posts' choice, so a house with brick posts gets a timber-look beam.
- UVs are world-scale feet on every face, matching the skirt and walls. On sides, u runs along the face and v is height. On tops and bottoms, u and v are plan feet. Round posts use arc length for u. Square posts, mitred corner posts and beams all follow the rule, so courses line up from post to post at the same height.
- Python validation and Argyle's `set_porch_foundation` accept `beams`.

**Cost:** +1 draw per porch with posts. Same triangle count.

## Not in this build

Fire look-dev, acute porch corners, and the screened rail against the beam recheck. Those are filed separately.

## Checks

- The named Node and Python tests for the porch fireplace, porch foundation and shelves.
- The bake stamp gains a scoped suffix, so the house needs one rebake.
- Before and after captures of the bump-out roof, an inset and a bump-out fireplace with Outside set to a contrasting material, and enclosed posts and a beam with brick on the posts. Each in the default overview and in a close-up.
