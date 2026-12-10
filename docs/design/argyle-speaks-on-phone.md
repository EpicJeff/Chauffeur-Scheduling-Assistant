# Argyle speaks on the phone (conversation mode)

Bug: in voice conversation mode on the phone, Argyle's replies show on screen but are never heard.

## Cause (from the code)

- The server already returns a speech line for every phone voice turn (`services/app_voice.py` `run()` always sets `speech`: the spoken line, the private line, the failed line, or "That's on your screen."). Card turns get the card's own line. So the server is not the gap, but the live check will prove it (below).
- The phone plays it wrong. `static/app_voice.js` `play()` fetches `/speech`, then plays the blob through a **new** `Audio()` element. By then the tap is long gone (recording, recognition, the agent turn and the speech fetch all sit between them). Mobile browsers, iOS Safari above all, block media playback outside a user gesture. In conversation mode the next turns never have a tap at all.
- The failure is silent. `play()`'s `catch` calls `continueConversation()` before anything is shown, so Argyle goes straight back to listening. `unlockAudio()` does unlock an `AudioContext` in the tap, but playback never uses it.

## Fix

1. **One primed audio element, made in the tap.** `unlockAudio()` (already called in the mic tap, before any await) also creates one `HTMLAudioElement` for the whole voice session and starts a tiny silent clip on it inside the gesture. Every reply then plays on that same element by swapping its `src`. iOS and Android treat an element that has played in a gesture as unlocked for later programmatic plays, including turns with no tap. A media element also plays with the iPhone's ring/silent switch on silent, which Web Audio does not.
2. **Fallback: the unlocked `AudioContext`.** If the element's `play()` is still rejected, decode the same bytes with `decodeAudioData` and play a `BufferSource` through the context that was resumed in the tap. Both paths fire the same "speaking" and "ended" handling, so conversation mode carries on only after the reply has been heard.
3. **Failures are shown and logged, never swallowed.** If both paths fail, the Argyle sheet shows "Speech didn't play" with the reason for a few seconds, and conversation mode continues. The phone also posts the reason (error name only, no text of the reply) to a small `/api/app-voice/{id}/speech-result` endpoint that writes one log line, so a failed device test can be read from the server log. A success posts too (`played`, path used, time to first audio).
4. **Lifetime.** The primed element lives for the voice session, released when it ends, like the context today. Setup-my-voice playback is untouched.

Rules kept unchanged: private events are never spoken (private line), directions say the fixed "Directions are ready on your phone.", typed replies stay silent, the speech text is still decided only by the server.

## Live check covers audio

The Argyle live check (`tools/argyle_live.py`, `/api/argyle/check`) gains a voice mode: `/api/argyle/check` with `"voice": true` decides the speech line with the same code the phone turn uses (the speech decision moves out of `run()` into one shared function), synthesizes it through the household voice, and returns the speech line plus the audio's type and byte count (not the audio). Asks marked `"voice": true` in the ask set must return non-empty `audio/*`. Three voice asks, one showing a card. Nothing is posted to the DM, as today.

## Done means

- Unit tests for the shared speech decision and the check's voice mode; the live check's voice asks pass on the live app.
- A headless Chrome run with autoplay blocked shows reply 2 and 3 of a conversation are played (primed element), and a forced rejection shows the message and logs it.
- **The owner's phone**, in conversation mode, speaks three asks in a row, one showing a card. The build is not called done until the owner has tried that.

One piece: the fix is only useful whole.
