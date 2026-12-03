# Garage doors: link, open pose, rolling motion (summary)

Full design: docs/design/garage-door-ha-link.md

1. **Link on the door.** A garage door's card gets an **Open/closed from** field with suggestions: garage covers first, then door and garage contact sensors. A status line always says what the door follows (picked here, placed on the door, or not linked), with its live state. **Clear** empties the field.
   - A picked entity beats a placed device.
   - A placed contact sensor now drives the door too.
   - Every link that works today keeps working.
2. **Open the right way.** When open, the bottom edge sits at the header and the inside face points down, as you see it from inside the garage. The top section is furthest back under the ceiling.
3. **Roll on a track.** One skinned mesh per material part, one bone per section. The sections follow a real track: up the jambs, round a 15 in radius, back under the ceiling.
   - A full open or close takes 12 s and reverses mid-travel.
   - A cover starts moving on `opening` / `closing`; a contact sensor plays the move when its state flips.
   - A page load sets the pose without animating.

**Cost:**
- Draws and triangles: unchanged.
- Shaders: about 3–6 skinning programs, warmed up front.
- No new textures.
- Per frame: nothing while the door is at rest.

**Out of scope:**
- Partial opening from a cover's position.
- Contact sensors on ordinary doors.
- A panel PIN.

**Checked by:**
- tests for the server and the logic;
- a browser clip of the door rolling inside and out;
- before/after stills;
- draw and program counts.
