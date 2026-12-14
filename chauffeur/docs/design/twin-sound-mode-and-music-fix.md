# Sound as a visualization mode, and room music that keeps playing

Two owner reports on the twin viewer's sound (design `twin-sounds.md`, shipped .1113-.1120).

1. **Music doesn't play correctly.** It never starts when a room starts playing.
   Switching tabs away and back a few times gets some audio, which cuts out after
   about 15 seconds. Changing songs while it plays cuts it out again.
2. **Sound is a visualization.** It belongs in the mode bar, not as a one-off
   control in the corner. Volume and the music switch need a home: settings for
   the mode.

## Piece 1: Sound in the mode bar

**What you can do when it lands:** turn sound on and off from a Sound icon in the
mode bar, and set volume and music from that mode's section of the Legend card.

- A **Sound** mode (speaker icon) is registered after the visual modes. Tapping it
  turns sound on or off for this device. The tap is the audio unlock gesture, so
  the remembered-on, wait-for-first-gesture dance only remains for a page that
  loads with sound already on.
- Sound **stays out of All and of solo** (hold / right-click / Shift = show only
  this mode). All and solo change what you see; they never start or stop audio,
  so a wall panel never becomes loud because someone pressed All. Sound keeps its
  own per-device setting (off by default) rather than the shared mode list.
- **Settings for a mode.** The Legend card already has one section per enabled
  mode. A mode can now add controls to its section, not just a key. Sound's
  section holds Volume (slider), Music on/off and the music status line
  ("Song · Artist", "This speaker isn't in Music Assistant", ...). This is the
  general mechanism, so later modes can carry their own settings the same way.
  When sound turns on, the Legend opens on its section once, so the controls are
  found without hunting.
- The old corner Sound fieldset is removed; every control it had moves to the
  mode's section, so nothing a person could do is lost.
- Wall panels: the mode bar is already shown on the wall, so Sound is reachable
  there too, still off until someone turns it on.

Cost: no GPU work, no new draws or texture units. DOM only.

## Piece 2: room music that keeps playing

### What the code does today, and the likely faults

Each device's twin runs one hidden Sendspin player. When the sound engine picks a
playing room, the page posts `listen` every 10 s and the server copies the
room's item onto the twin player's queue, then seeks it to the room's position.
Reading the code turns up five ways it drops out. Each one matches part of the
report:

1. **Selection flapping stops the stream.** The engine drops the music source as
   soon as it is inaudible (`audible <= .001`), for example in the overview or
   while orbiting away. Dropping it posts `stop`, and MA stops the twin queue.
   Coming back starts a fresh `play_media`, seek and buffer. The 4 s hold only
   covers a hand-over between rooms.
2. **A slow start is treated as a refusal, and then stopped.** The server waits
   5 s for the twin queue to report `playing`. A cold Sendspin player (first
   connect, decoder start) can take longer. That answer is `refused`, and
   `refused` stops the twin queue. The next renewal starts it again: play a
   little, stop, repeat.
3. **Renewals reseek.** Every renewal compares the twin queue's position with the
   room's and seeks if they differ by more than 2 s. A Sendspin seek clears its
   buffers and restarts the stream, which can be heard as a cut-out. The latency
   guess is added on every seek.
4. **A song change restarts the whole chain.** A new item becomes a new
   `play_media` plus seek. If that start is slow (fault 2) it is stopped.
5. **The tap is never re-checked.** The twin taps Sendspin's audio element
   stream once. If Sendspin's own audio context is suspended (it is created
   outside a gesture, after imports) or the element is paused by a stream end,
   nothing re-taps or resumes it. A hidden tab resets everything, which may be why
   switching tabs "fixes" it for a moment.

### Approach: measure first, then fix

**Step 1, live diagnosis.** A browser job runs the real viewer against the real
Music Assistant on this PC, with an analyser on the twin's music voice that logs
signal level once a second. Alongside it logs every `listen`/`stop` call and
answer, MA's twin queue state, Sendspin's console, and both audio contexts'
states. The "room" is a **silent stand-in**: a second headless Sendspin web
player registered in MA and given a marker in a demo layout. Music plays on it,
not on a speaker in the house. Nothing in the house makes a sound and no real
room is touched. The job reports a timeline of each scenario below. The fix is
aimed at the faults it confirms.

**Step 2, fixes, expected from the reading above (final list set by step 1):**

- **Keep the stream alive across flaps.** When music is dropped from the mix,
  fade it to silence but keep the twin queue playing for 30 s. Stop it only if
  the room stays out of the mix that long, or Music or Sound is turned off. A
  hidden tab still stops at once.
- **A slow start is pending, not refused.** Allow up to 15 s for the first start.
  Keep the lease while starting, and never stop a queue just because it was
  slow. `refused` is only for MA actually refusing a command.
- **Seek only on real drift.** Seek after a start, and on a renewal only if the
  measured drift is over 5 s. Measure the latency once per start; never add it
  again on top.
- **Song changes switch the item without stopping first.** Then a single seek.
- **Watch the tap.** Re-tap when Sendspin's stream object changes, and resume
  Sendspin's audio context from the sound toggle gesture. The analyser level
  feeds a status of "Buffering..." while the room plays but the twin is silent,
  so a silent mirror is visible instead of mysterious.

### Acceptance (live, against the real MA, stand-in room)

| Scenario | Pass |
|---|---|
| Room starts playing while the twin is open and focused on it | audio within 5 s, no tab switching |
| Continuous play | 10 minutes with no gap over 0.5 s |
| Three song changes on the room | audio back within 5 s each, no stop/restart loop |
| Orbit to the overview and back, twice | no stop sent; audio level only fades |
| Tab hidden, then shown | stops when hidden; back within 5 s |

The job reports the gap and start numbers per scenario. I post a short clip of
the level trace and the viewer. The node and server tests cover each fault:
start timeout, refusal, no stop on flap, drift threshold and song change.

**Not included:** grouping with the real speaker (ruled out earlier, because
joining restarts the room), mirroring TV or line-in, and device checks on the Pi
(owed as before).

## Order

Piece 1 first: it is small, it lands quickly, and it moves the controls the
music fix reports into. Piece 2 starts with the diagnosis job as soon as piece 1
is in review.
