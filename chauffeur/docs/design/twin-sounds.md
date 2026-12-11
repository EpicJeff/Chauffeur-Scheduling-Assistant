# Sounds in the twin

Status: design, awaiting approval. Build 33cd78.

## Goal

The twin plays sound wherever it already shows something happening. A room whose
speaker is playing music plays that track in the room. The pool sounds like it is
running when its pump runs, louder as the pump speeds up. Waterfalls, fountains,
jets, fire, rain and wind sound like what they show. Machines that move in the
twin (mower, garage door, fans and HVAC) sound when they run.

## Decisions

- **Real track for music** (owner, 2026-12-11), played as a copy on a hidden
  twin Sendspin player (revised after the spike: grouping drops the room's audio
  for 2 to 4 s on every join). No stand-in music.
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

**How it works: a mirror by copy (revised 2026-12-11 after the spike; the
owner asked for a mirror of whatever the speakers play).** The twin page registers a
hidden Sendspin player through the app's existing relay (`/api/sendspin/ws`,
`music_logic.js`), named `Chauffeur twin <4 chars of device id>`, with one stable
id per device (the spike found old web clients left behind as dead players, so
the id is kept in `localStorage`, never minted per page load).

The source is what the room's speaker **reports**, not Music Assistant's queue.
Music Assistant fills `players/get` -> `current_media` for anything the speaker
plays, however it was started: a Spotify track started from the Sonos app shows
`uri: spotify:track:<id>`, title, artist, duration, `elapsed_time` and
`elapsed_time_last_updated`, while that room's MA queue stays idle. When the
music the listener hears loudest is a playing room, the server plays a **copy**
of that item on the twin player (`player_queues/play_media` on the twin's
queue), then seeks to the room's live position
(`elapsed_time + (now - elapsed_time_last_updated)`) plus the measured start
latency. The item is resolved in this order: an MA queue item's own uri; a
provider uri the speaker reports, mapped to MA's provider instance
(`spotify:track:<id>` -> `<spotify instance>://track/<id>`, same for Apple
Music, TIDAL, Deezer); a radio station by its stream or name; otherwise a
library/search match on title + artist + duration (within 2 s), and no audio if
nothing matches. The server follows the room: when the reported item changes,
pauses or stops, the copy does the same (checked on each lease renewal, every
10 s, and on the live feed's media-player change). The audio comes out of the
twin's panner in that room, with the wall rules above. The room's real player
is never commanded.

A paused room keeps the copy paused while it is the selection, but never takes the selection.

**Why copy and not grouping (spike, one Sonos room, MA 2.11.0rc6).**
Grouping worked (join 0.3 s, leave seamless, speaker volume untouched), but
every join restarted the room's own stream: a 2 to 4 s dropout for anyone in
that room, on a track and on radio alike. The twin would interrupt the house
each time someone focused a room. Grouping is also refused by half the
speakers (older single Sonos speakers and Chromecast). A copy never touches the room, works on every speaker, and
started in 0.86 s, staying within 1.4 s of the speaker after one seek (the seek
latency correction brings that under 0.5 s). Spotify played the room and the
copy at once on the same account. The cost: the copy is not sample-locked to
the speaker, which only matters to someone standing in that room with the twin
open, and they have Music off.

One twin player per device: only one room is heard at a time, so the device's
single twin player moves between rooms.

**Into the panner.** sendspin-js 3.2.1 has a `media-element` output mode: its
scheduler renders into a `MediaStreamAudioDestinationNode` and plays that
stream through an `audioElement` we pass in. The twin passes a muted element
and takes `audioElement.srcObject` into its own context with
`createMediaStreamSource` -> the room's `PannerNode`, so the music gets the same
distance, walls and voice budget as every other source. The twin player is a
second `SendspinPlayer` beside the music card's own, with its own stable id.
This route is the first thing the build proves in Chrome; if the stream cannot
be tapped, music plays unpanned at the room's computed level and the design
comes back to the owner.

- **Guard against a stuck copy.** The server keeps a lease: a copy whose page
  has not checked in for 60 s is stopped. The twin's player volume is set once
  at registration and its loudness is the twin's own mix; the room's volume is
  never read into or written from the twin.
- **One stream at a time.** Only the loudest music room plays; walking the focus
  to another music room hands over (cross-fade about 1 s).
  With one stream per device, during the ~1 s handover fade the outgoing room
  briefly carries the new room's audio.
- **Server endpoint** `POST /api/house/sound/listen {room, player_id}` (start or
  follow the copy, renews the lease) and `.../stop`, signed-in household tier,
  rule in `services/auth.py`. The MA token stays on the server. Commands through
  `ma_api.command`.
- **Hidden from music lists.** The twin player is filtered from the music card,
  the panel and Argyle's player choice, so nobody plays to it by mistake.
- **What cannot play.** Sound with no track behind it cannot be mirrored by any
  route: TV audio over HDMI, line-in. A Sonos never sends its audio out, and
  for these it reports no title. AirPlay from a phone is mirrored when the
  sender shares its song info: the spike saw `source_id: airplay`, an empty
  `uri`, but title, artist, duration and a live elapsed time, so it resolves by
  search (step 5 above). Those rooms, a track with no
  match, a provider that refuses a second stream, or a house with no MA token
  play no audio: the room shows its existing playing state and the sound card
  says why ("TV sound can't be mirrored", "No match for this track", "needs the
  Music Assistant token"). No fake music.

## Pieces

1. **Sound engine and the yard.** Speaker button, volume, listener, distance and
   walls; pool and spa pump and water, every water and fire effect, fire pits,
   rain and wind. Once it lands the owner can turn sound on and hear the pool
   come up with the pump, the waterfall and the weather, from wherever they
   focus.
2. **Room music.** The twin player playing a copy of the room's track, server
   endpoint, lease and list filtering. Once it lands, focusing a room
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
