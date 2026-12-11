# Sounds in the twin

Status: design, awaiting approval. Build 33cd78.

## Goal

The twin plays sound wherever it already shows something happening. A room whose
speaker is playing music plays that track in the room. The pool sounds like it is
running when its pump runs, louder as the pump speeds up. Waterfalls, fountains,
jets, fire, rain and wind sound like what they show. Machines that move in the
twin (mower, garage door, fans and HVAC) sound when they run.

## Decisions

- **Real track for music** (owner, 2026-12-11), by grouping a hidden twin
  Sendspin player with the room's real player (owner, same day). No stand-in music.
- **Sound follows the same state as the visual.** Every source takes its on/off
  and level from the code that drives the visual today: `effectTarget` /
  `createEffectDriver` (effect fixtures), `waterDrives` / `createWaterDrive` (pool
  and spa), `weatherState` (rain, wind), the live feed's states (media players,
  mowers, covers, fans, climate). No second interpretation of an entity.
- **Generated in code, no recorded clips.** Water, pump, fire, rain, wind and
  motors are Web Audio graphs over noise buffers and oscillators, so there is no
  asset licensing in this public repo and every parameter maps straight to the
  driver's `t` (flow, flame size, pump speed). A later build may add optional
  recorded loops per type; the source interface leaves room for that.
- **Off until turned on, per device.** Browsers only start audio after a tap. The
  twin's top bar gains a speaker button: tap turns sound on (and unlocks the
  audio context in that tap), long-press or a second control opens Volume
  (master) and a Music on/off. The choice is a device preference
  (`chf.twin.sound`, `chf.twin.soundVolume`, `chf.twin.soundMusic`), so a wall
  panel stays silent unless someone turns it on there.
- **Hidden tab or twin closed = silent.** The audio context suspends on
  `visibilitychange`; the music listener stops (below).

## The engine (`static/twin/sound/`)

- **One `AudioContext`**, created on the first enabling tap. Master gain, a
  compressor/limiter on the output, a shared generated room impulse
  (`ConvolverNode`, about 0.6 s) used as an indoor send.
- **Listener at the orbit focus**, oriented to the camera: position =
  `controls.target`, forward/up = the camera's. Focusing a room puts you in it.
  Updated in the existing frame hook, only when the camera moved.
- **Distance:** each source is a `PannerNode` (HRTF on Mid/High, equalpower on
  Low), inverse rolloff with a per-type reference distance (a speaker 6 ft, a
  pool 15 ft, rain is non-positional). Past 150 ft camera-to-focus distance the
  whole mix eases down to a quiet ambience, so the far overview is not a wall
  of sound.
- **Walls:** occlusion is the count of plan walls the listener-to-source segment
  crosses on the plan (2D segment test on the source's level, plus a floor/ceiling
  count between levels; openings with a door or window count half). Each crossing
  is about -6 dB and pulls a per-source low-pass down (20 kHz -> 600 Hz by three
  walls). Indoor sources and an indoor listener feed the room impulse.
  Recomputed when the listener moves more than 1 ft or the plan changes, not per
  frame.
- **Voice budget:** at most 12 live sources (8 on Low), chosen by audible level
  at the listener; the rest are stopped, not muted. Changes ease over about a
  second (the drivers already ease).
- **Cost target:** zero GPU cost (no draws, programs, uniforms or samplers). Main
  thread under 0.3 ms per frame with sound on (occlusion is cached); nothing at
  all until the first enabling tap. Measured and reported per piece: main-thread
  ms, active nodes, audio-thread load where the browser reports it, Pi 5 panel
  included.

## Sources

| Source | Driver | Sound |
|---|---|---|
| Pool / spa with a drive | `createWaterDrive` t | pump hum (pitch and level by t) at the equipment side, surface lapping from the water body |
| Waterfall, sheer descent | effect t, line | broadband splash along the line (a few emitters along it), level and brightness by t and fall height |
| Fountain, deck jet, spa jet, bubbler | effect t, point | jet hiss plus droplet patter; bubbler and spa jet as low gurgle |
| Fire effect, fire pit | effect t / pit state | low roar plus random crackle impulses; gas pits hiss instead |
| Steam, mist | effect t | soft hiss (mist only near the nozzle) |
| Rain | `weatherState` intensity | non-positional bed; drum-on-roof colour when the listener is under a roof |
| Wind | `weatherState` wind | gusting band-passed noise, follows the gust gain the sky uses |
| Room music | media player in the room | the actual track, see Music |
| Mower | lawn_mower state + position | motor hum at the mower |
| Garage door | cover opening/closing | motor and chain for the move's duration |
| Fan, HVAC | fan on / climate `hvac_action` | air hum, indoor |

## Music

**How it works (owner, 2026-12-11: group with the real player).** The twin page
registers a hidden Sendspin player through the app's existing relay
(`/api/sendspin/ws`, `music_logic.js`), named `Chauffeur twin <4 chars of device
id>` (unique per device, as the music arc requires). When the music the listener
hears loudest is a room whose player is playing through Music Assistant, the
server joins the twin player to that room's player as a group member
(`players/cmd/group` with the room's player as leader). Music Assistant then
sends the same stream, in sync, to the real speaker and the twin; nothing is
played twice, so a one-stream-per-account service (Spotify) is not a problem.
Leaving the room, turning Music off, hiding the tab or closing the twin removes
the twin from the group (`players/cmd/ungroup`); the real speaker plays on
untouched. The audio comes out of the twin's panner in that room, with the wall
rules above.

One twin player per device, not one per real player: only one room is heard at
a time, so the device's single twin player moves between groups. That keeps one
Sendspin socket per device and one entry in Music Assistant's list.

- **Fallback where grouping is refused.** Music Assistant groups only players
  that list each other in `can_group_with`. Where the room's player will not take
  the twin player (likely for some Sonos or Cast speakers, depending on the MA
  version), the twin plays a copy instead: the room's current item on the twin's
  own queue, seeked to the room's elapsed time, following track changes. A copy
  runs a moment behind and may be refused by Spotify's one-stream rule; such a
  room then shows "Music here can't be shared with the twin". The spike decides
  which rooms group, and whether the copy fallback is worth keeping at all.
- **Guard against a stuck group.** The server keeps a lease: a twin player still
  grouped 60 s after its page last checked in is ungrouped by the server, so a
  crashed tab never leaves a speaker grouped. The twin player is never made the
  group leader and never sets the group's volume; its loudness is the twin's
  own mix.
- **One stream at a time.** Only the loudest music room plays; walking the focus
  to another music room hands over (cross-fade about 1 s). Two songs mixing is
  noise, and one stream keeps bandwidth flat.
- **Server endpoint** `POST /api/house/sound/listen {room, player_id?}` (join or
  copy, and renews the lease) and `.../stop` (ungroup), signed-in household tier, rule in `services/auth.py`. The MA token
  stays on the server. Commands through `ma_api.command`.
- **Hidden from music lists.** The twin player is filtered from the music card,
  the panel and Argyle's player choice, so nobody plays to it by mistake.
- **What cannot play.** A room playing something Music Assistant does not own
  (a TV app, a phone casting or AirPlaying straight to a speaker), or a house
  with no MA token, plays no audio: the room shows its existing playing state
  and the sound card says "Music here isn't from Music Assistant" (or "needs the
  Music Assistant token"). No fake music.
- **Known limits, said up front.** While the twin is grouped, the room's player
  shows as a group in Music Assistant and Home Assistant (with the twin player as
  a member). Grouped playback is synced by Music Assistant, so in that room you
  hear the speaker and the twin together, closely aligned; Music on/off sits
  beside Volume for when you do not want that.

**Spike first (piece 2, task 1).** On the house's MA 2.11 with the token: list
each real player's `can_group_with` against a registered twin Sendspin player;
join and leave a playing speaker (Spotify and radio) and confirm the speaker
never stops or skips; measure sync offset and join time; confirm sendspin-js
output can be routed into a Web Audio panner. Where grouping is refused, try the
copy fallback the same way. Results go to the owner, room by room, before piece
2 is built; if no room groups, the owner chooses copy or dropping music.

## Pieces

1. **Sound engine and the yard.** Speaker button, volume, listener, distance and
   walls; pool and spa pump and water, every water and fire effect, fire pits,
   rain and wind. Once it lands the owner can turn sound on and hear the pool
   come up with the pump, the waterfall and the weather, from wherever they
   focus.
2. **Room music.** The spike, then the twin player grouped with the room's
   real player (copy fallback per the spike), server endpoint and list filtering. Once it lands, focusing a room
   that is playing plays its track there.
3. **Machines.** Mower, garage door, fans and HVAC. Once it lands those sound
   when they run.

## Tests

- Node tests for the pure parts: source level from driver state, occlusion
  count against fixture plans (through a wall, through a door, between levels),
  voice selection under the budget, mix ease-down by camera distance, preference
  load/save, music source choice and hand-over.
- A TestClient test running `/api/house/sound/listen` and `/stop` against a fake
  `ma_api.command`, plus the auth rule; no token -> the fixed message.
- Music list filtering pinned in the music logic tests.
- Browser check on demo data: sound on, an `OfflineAudioContext` render of a
  known scene checked for non-silence per source and silence when off; numbers
  above recorded. Listening is the owner's: each piece ships with a short clip
  recorded from the demo scene for the chat.
- Demo shot `twin-sound` (speaker button and volume open) in
  `tools/demo_capture.py` / `tools/demo_seed.py`.

## Out of scope

Recorded sample packs, per-source volume sliders, sound in the editor (the
editor stays silent), doorbell and alarm sirens (their own question: they are
alerts, not ambience), syncing the copy sample-accurately with the speakers.
