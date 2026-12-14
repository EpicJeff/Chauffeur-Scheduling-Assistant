# Twin Sound, round 2: music-first controls and the Sonos stop cycle

Follows `twin-sound-mode-and-music-fix.md` (v2.499.1133). The owner found two problems on their own setup:
1. Music still barely plays. MA shows the owner's twin player start at the right place, play 4-5 s, go idle with its queue intact, then restart about 1 s later, in a 6 s cycle. Round 1's live checks used a Sendspin stand-in room and never a Sonos room, so they missed it.
2. The environment drowns the music, and it can only be silenced by turning music off.

## Piece 1: Music-first controls (lands first)
**What the owner can do with it:** turn Sound on and hear music and device sounds at full level, with rain and wind off, or turn the environment on and set its level against the music.

- **Sound** (the mode-bar button) turns on music plus device sounds: pool pump, water features, fire pits, mower, garage door, fans and HVAC. The separate "Music on/off" toggle goes, as the owner asked.
- The **Environment** toggle in the Sound key covers rain, wind and pool-surface lapping. It defaults to **off**, is remembered per device, and is hidden while Sound is off.
- The **Environment volume** slider sits under the toggle, defaults to 0.5, and only moves the environment bus.
- **Music at full level, gently placed** (revised after owner feedback: music vanished on turning away or leaving the room):
  - Unit gain in the speaker's room, straight to the output. System volume is the only control. No master slider, overview fade or compressor, so nothing ducks it.
  - **Direction:** an equal-power stereo pan toward the speaker, not HRTF. Turning away moves it left or right and never makes it quieter.
  - **Distance:** full level within 15 ft, then inverse (-6 dB per doubling), with no floor.
  - **Walls** (revised again at the owner's word: full occlusion is fine, it must just be gradual): each wall or storey floor crossed costs a step, with a muffle. 0 walls: 0 dB, 20 kHz. 1: -6 dB, 4 kHz. 2: -12 dB, 2 kHz. 3: -20 dB, 1.2 kHz. 4 or more: silent.
  - **Fade:** a wall-count change ramps over 1 s (not 0.3 s), so walking through a door or up the stairs fades rather than steps. Below -40 dB overall the music is silent. The music voice stays alive while silent, so the stream never stops because of where you stand.
  - **Expected:** next room about -6 dB and duller; upstairs from a downstairs speaker about -12 to -20 dB; pool house from the main house (two exterior walls, 60+ ft) about -32 dB or silent.
- **Environment indoors:** when the listener is inside, the environment bus drops by 18 dB and passes through a 700 Hz lowpass, so rain and wind are a soft, muffled bed. Outdoors, it plays at the slider level.
- **Device sounds** keep their positional model (distance, walls, room send) at today's default level (0.7). They have no slider.
- **Graph:**
  - `music → lowpass → gain (distance × walls) → stereo pan → destination`.
  - `devices → master (0.7 × overview) → compressor → destination`.
  - `environment → envGain (slider × toggle × indoor duck) → lowpass → master`.
  - The environment has its own bus, so the toggle is free: off is gain 0, and its voices are not created at all.
- **Prefs:** `chf.twin.soundEnv` (on/off) and `chf.twin.soundEnvVolume`. The old `chf.twin.soundVolume` and `chf.twin.soundMusic` keys are ignored. Music is always on with Sound.
- **Cost:** no GPU change. Turning the environment off saves 2-3 voices (rain, wind, surface). The engine still runs within the 12/8 voice budget, and music keeps its own slot.
- **Tests:** prefs, mode key content (toggle and slider), engine routing (music bypasses master and compressor at gain 1, env bus gain = slider × toggle, env voices absent when off), and an updated page test.

## Piece 2: The Sonos stop cycle
**What the owner can do with it:** listen to a Sonos room in the twin continuously, through song changes, without restarts.

- First, a live diagnosis job runs on the real Sonos room (read-only: no command ever goes to a room player), with the server's listen decisions, the client's listen/stop causes, and MA polled at 0.2-0.5 s. It reproduces the 6 s cycle and names the stopper. The suspects are: the client calling listen far more often than every 10 s (position-jump churn on Sonos reports); a server branch reaching `_stop` (discovery flaking to `not_ma`, room state flicker, a refused start); or MA/Sendspin ending the twin stream itself.
- The fix targets the cause found. It is tested with a recorded Sonos-shaped state sequence.
- **Acceptance:** live on a playing Sonos room, the twin plays 3 minutes with no idle and no restart, and follows one natural song change.
- Server listen decisions get a debug log line each, so the next field fault can be read from the add-on log.

## Not in scope
The `ma_api` 60 s re-probe and the global start lock (follow-ups offered at the round 1 landing).
