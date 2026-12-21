# Vanity light switches

Build 52a72a, follow-up to `vanity-light-fixtures.md`. One piece.

## Problem

Mirror lights default to `light.<room name slug>_vanity` (`run_shelf.js`). Two bathrooms with the same name share one entity, so they bake, run and preview as one switch: the glow batch in `fixture_models.js` is keyed by entity, so previewing one fixture lights every fixture on that entity. The entity box only applies when lights are added; lights already placed can't be moved to another entity.

## What changes

- **Switch choice per mirror.** The mirror-lights card gets a **Switch** choice:
  - **One switch** (default): every light on the mirror shares one entity. This is a plain wall switch or a smart switch.
  - **Each light** (smart bulbs): every light has its own entity.
- **Data.** `upper.lights.entity` stays: it is the mirror's switch. A new optional `upper.lights.entities` is a list that runs parallel to `ids`, and it is present only in Each light mode. The helper `lightEntity(lights, i)` returns `entities[i] ?? entity`. It exists in JS (`bath_lights.js`) and Python (`twin_bath_lights.py`), and every reader of `lights.entity` goes through it (follow-the-mirror, re-place, model swap, remove, scene tree names, validation).
- **Unique defaults.** The default is `light.<room slug>_vanity`. If that name is already used by a fixture outside this mirror, or by another mirror's lights, the default becomes `light.<room slug>_2_vanity`, then `_3` and so on. In Each light mode, the defaults are `<base>_1`, `<base>_2`, and so on. The house-light picker still lists this room's Home Assistant lights first.
- **Rebind.** Changing an entity on the card moves the existing lights in one undoable batch: delete under the old entity, then add under the new one with the same fixture id, model and placement. The old entity's output (lm) carries over when the new entity has none. Switching One ↔ Each rebinds the same way.
- **Shared-switch warning.** If a mirror's entity is also used by lights in another room, the run fit shows "These lights share a switch with <room>." It is a warning, not a refusal, since sharing can be deliberate. The card and Argyle both see it.
- **One-time repair.** When the editor opens, it checks for mirrors in different rooms (different building or room id) that share an entity. The editor holds the Home Assistant state and edits go through undo, so the check runs there. The check covers only entities that follow the generated pattern (`light.*_vanity`, optionally `_n`) and are not real Home Assistant lights. The first room, in building/level/room order, keeps the entity; the others get unique defaults and are rebound. The rebinds go out as one undoable batch. If Home Assistant can't be read, the repair waits for the next open. A real light that was picked on purpose is never split. Running the repair again changes nothing.
- **Argyle.** `update_run` accepts `lights.entities` (light ids, same length as `ids`). The tool text says that each room's mirror lights need their own entity and that the shared-switch warning is returned.

## Cost

One switch costs nothing: the draw count and bake keys are unchanged, except for mirrors whose entity is renamed. Each light adds one glow draw per extra light, because the glow batch is per entity. That is at most +3 draws for a two-sink mirror with pendants. There are no new texture units and no new shaders.

## Tests

- **Unique default:** two "Bathroom" rooms get different defaults.
- **Rebind:** keeps the id, model and placement, and undo restores the old entity.
- **Each light:** `entities` validates (length, pattern), follow-the-mirror moves each light under its own entity, and previewing one light lights only that light.
- **Repair:** splits the generated cross-room share, leaves a real Home Assistant light and a same-room share alone, and running it twice is a no-op.
- **Warning:** a shared cross-room entity raises the warning.
