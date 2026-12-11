# Fireplace custom model facing and fit

Bug fix. A custom firebox model always faces the same side of the fireplace,
whatever rotation it has in the Model library, and it never keeps its proportions:
at 0/180 it is squished into the opening, at 90/270 it sticks out sideways. With
a hand-placed mount point it faces correctly but is narrow and deep.

## Cause

Two bugs in `fireplaceModelPlacement` (`static/twin/effects/fireplace_fixtures.js`)
and its install path in `twin_generator.js`.

1. **Facing.** With no mount point, the back is the back of the model's
   *original* bounds (model frame `-Z`), and `copyDir` turns it by the library
   turn. The loaded copy is turned by the same amount, so the two cancel: the
   library rotation has no effect.
2. **Fit.** The per-axis fit (`fbW / copy X`, `fbH / copy Y`, depth clamp on
   copy `Z`) is computed on the copy's own axes *before* the mount rotation. When
   the mount turns the copy (any mount that is not copy `-Z`), the opening width
   lands on the model's depth: narrow and deep.

## Fix

- **Default back follows the library rotation.** With no mount point, a firebox
  model's back is the copy's `-Z` (after the library's size and turn fix), front
  `+Z` faces the porch. Same convention as doors and windows. An explicit mount
  point keeps its meaning (it turns with the model).
- **Fit after orientation.** Work out which copy axis ends up along the opening
  width, height and depth after the mount rotation, and fit those: width to the
  opening width, height to the opening height, depth clamped as today. Holds for
  the default back and for any explicit mount point.
- Fire points and the live/baked fire light use the same transform, so the
  flames stay in the insert. The model-fireplace bake stamp moves on so baked
  pages rebuild.
- **Model library:** firebox and fireplace models with no mount point show a
  faint default-mount arrow where the back is assumed; it turns with the
  library rotation. Clicking it adds a real mount point there to edit. Nothing
  is written to models on import.
- Wall lamps share the fallback but are not changed here.

**What you get:** the insert you have now (with its mount point) fits the opening
with its proportions; a model without a mount point faces by its library rotation,
and the library shows which side is the back.

## Checks

- Node tests: +X-facing model, no mount, turn 90 and 270 face out; turn 0 and 90
  differ; with an explicit sideways mount point the opening width spans the
  model's real width (no squish); fire points stay inside the firebox. Existing
  fireplace light test stays green.
- Library page: ghost arrow shows for a firebox model without a mount, turns with
  rotation, click creates the mount point.
- Before/after screenshots with a demo insert (no real house).
