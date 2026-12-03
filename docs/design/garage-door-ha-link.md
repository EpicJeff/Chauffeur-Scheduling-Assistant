# Garage doors: link on the door, open the right way, roll on a track

Three owner items in one build:
- Pick the Home Assistant entity for a garage door on its card.
- Open garage door lies the wrong way round.
- Garage doors that animate.

## 1. Link on the door

Today the only link is a garage *cover* device dragged onto the door, and nothing on the door says so. A contact sensor can't drive it.

A selected garage door's Properties card gets a **Home Assistant** row:
- **Open/closed from**: an entity field with suggestions. Garage covers come first, then contact sensors of class `garage_door`, `door` or `opening`. Any `cover.*` or `binary_sensor.*` can be typed, even with HA away.
- **Status line**, always shown:
  - `Follows <name> (picked here)`, with the live state;
  - `Follows <name> (placed on this door)`;
  - or `Not linked. Pick a sensor, or drag a garage door device onto it.`
- **Clear** empties the field.

**Which link wins.** The picked entity wins. Otherwise a device placed on the door drives it: a garage cover as today, or now also a contact sensor. Every link that works today keeps working.

**What counts as open:**
- cover: `open` or `opening`;
- contact sensor: `on`;
- anything else, stale or unavailable: closed.

**Storage.** New opening field `entity`, garage doors only, saved with the existing `set_object` op (undo included). The server accepts `null`, `cover.*` or `binary_sensor.*`. The house stream adds each picked entity, as it already does for lamps' `light_entity`.

## 2. Open the right way

Today the whole door hinges at the head and flips inward. The bottom ends up at the back, with the outside face down. A sectional door ends with:
- its bottom edge at the header;
- the outside face up and the inside face down, as seen from inside the garage;
- the top section furthest back, under the ceiling.

The new fully-open pose matches this.

## 3. Roll on a track

The door becomes **one skinned mesh per material part, with one bone per section**.

**Track.** Rollers ride a standard track: straight up the jambs, round a 15 in radius, then straight back under the ceiling. Each section's pose comes from where its bottom and top rollers sit on that path, so the sections fold round the curve as a real door does.

**Motion:**
- A full open or close takes 12 s, a typical opener's travel time.
- A cover's `opening` / `closing` state starts the move as soon as HA reports it.
- A contact sensor only reports open or closed, so the move plays when its state flips.
- If the state reverses mid-travel, the door reverses from where it is.
- The page loading, a rebuild or a stale stream sets the pose without animating.

**Ticking.** The pose steps in the existing render loop, only while a door is moving. A door at rest costs nothing per frame.

Closed is the bind pose, so a closed door looks exactly as it does today. It stays out of the bake and out of static-matrix freezing, both already handled.

## Cost

**Draws.** Unchanged: the door keeps one draw per material part, about 3. Triangles are unchanged, except the carriage strap splits at section joints (a few boxes).

**Shaders.** New skinning variants of the door's materials (colour and shadow depth), about 3–6 programs. They compile in the existing warm-up so the first open never stalls. I'll report the program count after shaders settle. No new samplers or textures.

**CPU.** A handful of bone matrices per moving door per frame.

## Out of scope

- Partial opening from a cover's position (40% draws as moving toward fully open).
- Contact sensors on ordinary doors and windows.
- A PIN on the panel.

## Checks

- **Server:** field validation; refused on non-garage openings; stream set includes it.
- **JS by node:** link precedence (picked, placed cover, placed sensor, none); open mapping; track math (closed = bind pose; open = bottom at header, inside face down, top furthest back; sections stay on the track and never overlap); reversing mid-travel.
- **Browser, demo house:**
  - pick a sensor and see the status line;
  - flip the demo state;
  - clip of the door rolling open and shut, outside and inside views;
  - before/after stills of the open pose;
  - draws and program counts before/after.
