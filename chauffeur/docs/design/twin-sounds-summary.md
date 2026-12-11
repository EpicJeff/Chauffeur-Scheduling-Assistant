# Sounds in the twin: approval summary

Full design: `docs/design/twin-sounds.md`.

**What you get.** The twin plays sound wherever it shows something happening.
Each sound follows the same state as its visual.

**Engine.** Web Audio with HRTF panning. The listener sits at the orbit focus
and faces the way the camera faces, so focusing on a room puts you in it.
Sound fades with distance. Each wall between you and a source takes about
6 dB off and muffles it. Indoor sources get a little room reverb. At most 12
sources play at once (8 on Low). From a far overview the mix eases down to a
quiet ambience. There is no GPU cost.

**Turning it on.** A speaker button in the twin's top bar, plus Volume and a
Music on/off. Sound is off until someone turns it on on that device, so wall
panels stay quiet. A hidden tab is silent.

**Sounds are generated in code**, not recorded clips. That means no licence
questions, and the pump speed or flow level drives the sound directly.

**Music (real track, grouped with the real speaker).** Each device's twin
registers one hidden Sendspin player. When you focus a room that is playing
through Music Assistant, the server adds the twin player to that room's
speaker as a group member. Music Assistant then sends the same stream, in
sync, to the speaker and the twin, so nothing plays twice and Spotify's
one-stream rule doesn't apply. When you move to another room, turn Music off
or close the twin, the twin player leaves the group and the speaker plays on.
A server-side lease removes the twin player from the group if a tab crashes.
The twin player is never the group leader and never touches the group's
volume. It is hidden from the music card, the panels and Argyle.

**Limits:**
- Music Assistant groups only players that accept each other. Some Sonos or
  Cast speakers may refuse a Sendspin member. For those rooms the fallback is
  a copy of the same item from the same point, a moment behind the speaker.
- While the twin is listening, that room shows as a group in Music Assistant
  and Home Assistant.
- Rooms playing something Music Assistant doesn't own, such as a TV app or a
  phone casting straight to a speaker, play no audio. The twin says why.
- **Test first:** a short test on your Music Assistant checks which rooms
  group, the sync and join time, and that the speaker never skips. You get
  the results room by room before music is built.

**Pieces:**
1. **Engine and yard.** Pool and spa pump and water, every water and fire
   effect, fire pits, rain and wind. You can turn sound on and hear the pool
   speed up with the pump.
2. **Room music.** The test, then a room's track playing there, grouped with
   its speaker, when you focus on it.
3. **Machines.** Mower, garage door, fans and HVAC.

**Not included:** recorded sample packs, per-source volume sliders, sound in
the editor, doorbell and alarm sirens.

**Checks:** Node tests for levels, wall counts, the source limit and hand-over.
A server test for the music endpoint. Each piece also gets cost numbers (Pi
panel included) and a short demo clip in the chat for you to listen to.
