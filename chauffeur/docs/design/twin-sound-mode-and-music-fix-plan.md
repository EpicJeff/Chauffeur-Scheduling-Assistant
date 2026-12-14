# Plan: Sound mode + music fix

Design: `twin-sound-mode-and-music-fix.md` (approved 2026-12-13).

## Piece 1: Sound in the mode bar

**Task 1 (Codex): Sound mode control + Legend settings.**
- `static/twin/live/modes.js`: a standalone mode-bar control registered beside, not inside, the mode registry. It is not in `ids`, `enabled`, `saveModes`, All or solo. The Sound control is appended after the visual modes, with `aria-pressed` and a speaker icon. Its Legend section (`mode_key.js` sections, `key.content` adopted nodes) appears while sound is on.
- `static/twin/live/glance_icons.js`: a `volume` (speaker) icon if none exists.
- `static/twin/sound/mount.js`: driven by the mode control instead of `#twin-sound-toggle`. Volume, Music and status nodes are built by the sound mount and handed to the Legend as content. Same prefs (`prefs.js`), same gesture rules. The tap on the mode button is the unlock gesture.
- `templates/house_twin.html`: remove the `#twin-sound` fieldset and its wall-mode CSS exception. Move the styles to the Legend controls.
- Tests: `test_twin_sound_page.py`, `test_twin_sound_contract_js.py`, `test_twin_modes_js.py`, `test_twin_mode_key_js.py`, `test_house_twin_mode_key_live.py` and `test_demo_capture.py` updated. A new node test covers the Sound toggle: All, solo and setModes leave it alone, and its Legend section has the volume and music controls.
- `tools/demo_capture.py`: the twin-sound shot shows the mode bar Sound control with the Legend open.

## Piece 2: music keeps playing

**Task 2 (Claude): live diagnosis.** Real viewer, real MA, and a silent stand-in Sendspin room player. Log, once a second, the analyser level, the listen/stop calls, the twin queue state, Sendspin's console and the audio context states. The output is a timeline per acceptance scenario and the confirmed faults.

**Task 3 (Codex): fixes.**
- `static/twin/sound/music.js`, `engine.js`, `music_sources.js`
- `services/twin_sound_music.py`
- Tests: `test_twin_sound_music.py`, `test_twin_sound_music_js.py` and `test_twin_sound_engine_js.py`, plus regressions for each confirmed fault.

**Task 4 (Claude): live acceptance.** The design's table, with numbers and a clip.

## Split
Codex implements tasks 1 and 3. Gemini reviews them. Claude runs the live jobs (2 and 4), which need a browser and the real MA.
