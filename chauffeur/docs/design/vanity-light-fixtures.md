# Vanity light fixtures

Owner approved 2026-12-20. A piece of build 52a72a, landed before yard hosts.

## What changes

- Each bathroom mirror light (`upper.lights` on a bath run's mirror) is a `model` fixture wearing a lamp. Defaults by style: sconces wear `house_sconce`, the bar wears `house_vanity_bar` (scaled along width only to mirror width minus 4 in), pendants wear `house_pendant`. Light comes from the model's light anchors; the diffuser is the glow part.
- `upper.lights.model` picks any Library lamp with at least one light anchor ("Fixture model" slot on the mirror-lights card). Unset means the style default. Re-place and type changes keep the chosen model.
- Pendants: one per sink at the generator's basin centre, canopy on the ceiling (room flat ceiling, else level ceiling), 10 in out from the wall, shade bottom at mirror top minus 4 in, at least 70 in above the floor. The cord stretches; the shade and canopy keep their size.
- Lights follow the mirror. Any run update that moves or resizes the mirror re-places its lights server side in the same op (`services/twin_bath_lights.py`, called from the run-update path), so the editor, undo and Argyle agree. A hand-moved light resets. Fixture ids that no longer exist are skipped, never recreated.

## Cost

Two bundled lamps, each under 450 triangles and two materials plus glow. No new texture units. Bake keys are unchanged for bare fixtures; model fixtures that use `scale_axes` or `pendant_drop_ft` carry marker `+vanity-fixtures-1`.
