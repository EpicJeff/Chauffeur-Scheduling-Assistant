# Plan: Argyle speaks on the phone

Design: `argyle-speaks-on-phone.md` (approved 2026-12-10). One piece.

## Task 1 (Codex): phone playback, speech result log, live check voice mode

Tests first, then code.

**Server**
- `services/app_voice.py`: move the speech decision out of `run()` into `decide_speech(turn, reply, result) -> (speech, eligible)`. `run()` calls it; behaviour identical (existing `tests/test_app_voice.py`, `tests/test_app_voice_spoken.py`, `tests/test_voice_private_answers.py` must stay as they are).
- `main.py`: `POST /api/app-voice/{request_id}/speech-result` with `{outcome: 'played'|'failed', path: 'element'|'context'|null, error: <error name, max 40 chars, [A-Za-z]+>, first_audio_ms: int|null}`. Same auth as `/speech` (`_phone_voice_turn`, active=False). Validates, writes one `logger.info` line (`phone speech <outcome> path=.. error=.. first_audio_ms=..`), returns `{status:'ok'}`. No reply text logged.
- `services/argyle_check.py` `run_check(ask, actor, voice=False)`: with `voice=True`, run the agent under a dry `app_voice.Turn` set in `app_voice.current` (member/token of the actor, the DM channel dict or a stub, `stage='running'`, deadline now+30, `had_safe_history=False`, no message posted), so `before_tool`/`tool_result` apply; `turn.check()` must not fail for the check (pass a turn whose check is a no-op, e.g. a subclass). Then `decide_speech`, then `app_voice_audio.speak(speech)`; return `voice: {speech, eligible, audio_type, audio_bytes}` or `voice: {speech, eligible, audio_error: '<fixed label>'}` on ValueError/other. Never return audio bytes.
- `main.py /api/argyle/check`: accepts optional boolean `voice`.
- `tools/argyle_live.py`: asks with `"voice": true` send `voice: true`; scoring adds key `audio`: pass when `voice.audio_type` starts with `audio/` and `audio_bytes > 0`; failure reason names the audio error. Asks without `voice` unchanged. `tools/argyle_live_asks.json`: add 3 voice asks: one card (`"What's on today?"` expecting the day app card AND audio), two plain (e.g. weather-free safe reads already in the set; pick two existing asks' texts with new ids `voice-*`).

**Phone (`static/app_voice.js`)**
- `unlockAudio()` (runs in the tap): also creates `this.player` once per session (an `Audio` element, `playsInline`), sets `src` to a short silent WAV data URI and calls `play()` (catch and ignore). Keep the AudioContext unlock.
- `play()`: fetch `/speech` as before; then try the primed `this.player` (swap `src` to the blob URL, `play()`); on rejection, fall back to `decodeAudioData` of the same bytes + `BufferSource` on `this.audioContext` (resume first). Same onplaying/onended handling for both (status Speaking…, timings, continueConversation after the end). If both fail: show `Speech didn't play (<error name>).` via the host status (or the panel status) for ~2.5 s, then continue the conversation if `continue_conversation`, else the existing fail path. Never call `continueConversation` before the reason is shown.
- After each attempt, POST `speech-result` (fire and forget, keepalive).
- `releaseAudio()` stops current playback (element pause / source stop) but keeps the primed player; a new `releasePlayer()` drops it, called wherever `releaseAudioContext()` ends a session (idle status, fail, stop without continuing).
- Setup-my-voice code (`speak()` near line 486) untouched.

**Tests to write first**
- `tests/test_app_voice_host.py` (jsdom harness): (a) autoplay policy that rejects `play()` on any Audio element not first played during the tap-time unlock: turns 1, 2, 3 in conversation mode each play (no tap for 2 and 3); (b) element rejected and context path used; (c) both fail: status shows "Speech didn't play", speech-result posted with `failed`, conversation continues after the message.
- `tests/test_app_voice.py` or a new `tests/test_app_voice_speech_result.py`: endpoint validation, auth, log line, no text.
- `tests/test_argyle_check.py`: voice mode returns speech + audio_type/bytes with `app_voice_audio.speak` stubbed; private tool -> PRIVATE_LINE; route -> fixed directions line; speak error -> audio_error; no DM posts.
- `tests/test_argyle_live.py`: `audio` scoring pass/fail; voice flag sent only for voice asks.

## Task 2 (EM): headless check, live check, bump, review, owner phone test, land
