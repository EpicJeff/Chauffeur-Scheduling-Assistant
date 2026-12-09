# Plan: Argyle's card stays on screen

Design: `docs/design/argyle-card-stays.md` (approved 2026-12-08). One piece.

## Task 1 (Codex): a live voice reply sends no push

Files: `chauffeur/services/agent_tools_v2.py` (`_post_chat_message`),
`chauffeur/main.py` (`_run_argyle_mention`, `_fanout_message_notifications`),
`chauffeur/services/app_voice.py` (`run`, credential reply), tests.

- `_post_chat_message(..., shown_live_to: str = None)` stores the internal
  field `shown_live_to` (a member id) like `phone_request_id`.
- `_run_argyle_mention`: when `phone_turn` is set, call `phone_turn.check()`
  just before posting; if it passes, pass `shown_live_to=sender['id']`. If it
  raises `Stopped`, post without the mark (the push goes out as today).
- `app_voice.run` credential reply: same mark (the turn is live there).
- `_fanout_message_notifications`: for the recipient whose id equals the
  stored message's `shown_live_to`, skip web push and HA notify, and call
  `storage.set_last_read(channel_id, member_id, message['ts'])`. Every other
  recipient and message is unchanged.
- The field never reaches clients' rendering in a way that matters; it is
  fine if it appears in the message JSON.

Tests first, in `chauffeur/tests/test_app_voice.py` (or a new
`tests/test_voice_reply_quiet.py`), run as plain scripts:
1. live voice turn reply: `send_push_to_member` and HA notify not called for
   the asker; asker's last read >= reply ts; message stored in the channel.
2. stopped turn (turn.stopped = True before posting): push sent.
3. typed DM reply (no phone turn): push sent.
4. a message with `shown_live_to` for member A in a group still pushes B.

Gate: `tests/test_app_voice.py`, the new test, `tests/test_fanout_scope.py`,
`tests/test_kid_pushes.py`, `tests/test_app_voice_host.py`.

## Task 2 (Gemini): a follow-up listen keeps the card

Files: `chauffeur/static/app_voice.js`, `chauffeur/static/pwa_home.js`,
`chauffeur/static/pwa_shell.css` (and the Argyle home markup where the
listening strip lives), `tools/build_tailwind.py` rerun if template classes
change, tests.

- `ChauffeurPhoneVoice.start(opts)` exposes whether this listen is a
  conversation-mode continuation (explicit flag the host can read, for
  example a third `meta` argument to `host.status` or `voice.continuing`).
- `pwa_home.js` host: on `starting`/`listening`/`thinking` of a continuation
  while `mode === 'answer'`, stay in answer mode. Show a slim listening strip
  above the ask field (status text, Send, Cancel; Send = `finishTalk`,
  Cancel = cancel the talk and keep the card), and drive the compact orb's
  listening/thinking state and mic level. Hide the dock's field while the
  strip shows only if it must; the card stays put.
- When a new transcript arrives (`host.transcript`), the answer area is
  replaced as today. Idle/no-speech/cancel of a continuation leaves the card
  and removes the strip. Error after a heard answer keeps the card (today's
  `preserveAnswer`).
- Hold-to-talk start keeps today's full listening view.

Tests: jsdom in `tests/test_pwa_home.py` (continuation keeps
`data-mode="answer"` and the card; strip visible; Cancel and no-speech keep
the card; new transcript replaces it; hold start still goes to listening),
`tests/test_app_voice_host.py` (continuation flag), live Chromium in
`tests/test_pwa_argyle_home_live.py` at 390 and 360 with the voice routes
stubbed (`/api/app-voice/*`), a card reply with `continue_conversation: true`.
Stills (light, dark, 390, 360: card held while listening; after Cancel) in
`scratch/card-stays/` (git-ignored).

## Task 3 (me): check and land

Phone-size look check of the stills and a stubbed spoken turn in conversation
mode, capabilities entry, version bump, final review, `em.py ready`, `land`.
