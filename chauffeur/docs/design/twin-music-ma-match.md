# Twin speakers: show what is playing, and mirror it

Bug fix for placed speakers in the live twin and the room music mirror
(`twin-sounds.md`, piece 2).

## What goes wrong

1. **A Sonos is classed as a switch.** `twin_ha.catalogue()` picks a device's
   kind and primary entity by `_KINDS` order, and `switch` ranks above `media`.
   A Sonos device carries several switches (Crossfade, Loudness, Night sound,
   Status light...), so the device becomes a *switch* whose primary is one of
   those settings. Its marker shows the power icon, its on/off follows that
   setting rather than playback, its label never says what is playing, and a
   tap toggles the setting. This is why no speaker in the twin ever looks on.
2. **The mirror asks with the wrong entity.** A Sonos usually has two media
   players: the Sonos integration's and the one Music Assistant adds (with
   `mass_player_id`). The mirror takes the first `media_player.*` on the device;
   the server only accepts one with `mass_player_id`, so it answers "This
   speaker isn't in Music Assistant" and the room stays silent.

Both are read from the code. Live HA states are not readable from this build,
so the fixes cover both layouts (MA's player merged onto the Sonos device, or
on a device of its own).

## Fix

1. **A device with a media player is a speaker.** `media` ranks above
   `outlet` and `switch` in `_KINDS` (a lock, garage, camera, climate, light or
   fan device keeps its kind). Primary = the device's first media player, so
   the marker gets the play icon, lights while playing, and the ring gets
   play/pause, next, volume and source. The settings switches stay reachable as
   the device's accessories, as today. The kind is computed live from HA, so
   placed Sonos markers change with no re-placing.
2. **The marker says what is playing.** A media marker's label (and sheet
   status) reads `Title · Artist` while playing, `Paused` when paused, else the
   state as today.
3. **Mirror picks the right entity.** Among a placed device's media players,
   prefer one whose live state carries a non-twin `mass_player_id`; else the one
   playing or paused; else the first.
4. **Server finds the MA player for a plain entity.** With no `mass_player_id`,
   resolve the speaker's MA player: another HA media player with a non-twin
   `mass_player_id` and the same friendly name (case, spacing and a trailing
   " 2" folded), or an MA player (`players/all`, cached 60 s) whose id equals the
   entity id or whose name equals the friendly name. Exactly one match is used;
   none or several still read `not_ma`. The room player stays read-only.
5. **The `not_ma` message holds** while that room is the selected music source.

## Out of scope

Album art on the marker, grouped Sonos (member following a leader), TV and
line-in sources.

## Cost

No GPU cost: same sprites, a different icon and label text. One cached HA states
read and at most one `players/all` a minute, only while a non-MA speaker is the
selected room.

## Checks

Server tests: Sonos-shaped device (media player + switches + numbers) classes
as media with the media player primary; lock/light/fan devices keep their kind;
both MA resolution paths and the ambiguous case. JS tests: media label while
playing/paused; mirror entity choice. Screenshot of a demo speaker marker
playing vs idle. Live check by the owner on Pool Lounge.

## Pieces

One piece: placed Sonos speakers show playing and what is playing, and the
twin mirrors their music.
