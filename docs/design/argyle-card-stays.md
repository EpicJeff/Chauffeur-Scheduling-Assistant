# Argyle's card stays on screen (bug fix)

## What happens today

On the phone's Argyle home, a spoken ask runs, the card shows, and about a
second later the screen flips back to the full listening view and the card is
gone. The reply also pushes a notification to the same phone.

Cause, from the code:

1. **Conversation mode re-opens the mic.** The server sets
   `continue_conversation` on nearly every voice reply (conversation mode is on
   by default; only a sign-off ends it). When the reply is not safe to speak,
   the phone says the short line "I put that on your screen." (about a second),
   then `ChauffeurPhoneVoice.continueConversation()` starts the next listen.
2. **Listening replaces the answer.** The next listen reports `starting`, and
   `setVoiceUi('starting')` calls `setMode('listening')`, which hides the
   answer view and shows the full-screen listening view. The card is still in
   the DOM but hidden; if that listen hears nothing it comes back, but while
   the mic is open the owner sees only "Listening…".
3. **The reply is an ordinary Argyle DM message**, so the message fan-out
   pushes it to the asker like any other message. Nothing knows the reply was
   just handed to an open screen.

## The fix

**A. A follow-up listen keeps the card.** When the mic re-opens on its own in
conversation mode, Argyle home stays in its answer state: the card, the line
and the asked prompt stay where they are. Listening shows as:

- the compact orb in its listening state (driven by mic level, as now);
- one slim strip above the ask field: "Listening…" plus **Send** and
  **Cancel**, the same controls the full listening view has.

The card only changes when the owner actually asks the next thing (a new
transcript arrives, they type, or they tap a chip) or dismisses it (the
existing swipe down). A follow-up listen that hears nothing, or that the owner
cancels, simply ends and leaves the card. A listen the owner starts by holding
the orb still uses today's full listening view.

**B. No push for a reply that went to an open screen.** A voice turn's reply
is returned to the phone that is waiting for it. While that turn is live (not
stopped or cancelled), Argyle's reply message is marked as shown live to the
asker. The message fan-out then skips the push and the Home Assistant notify
for that person, and marks the message read for them, so Messages shows no
unread badge for it. The reply stays in the Argyle conversation as history.
If the owner leaves the app mid-turn, the turn stops, the mark is not set and
the push goes out as today.

Typed asks from Argyle home are out of scope: the server cannot tell whether
the screen is still open when a typed reply lands. If the owner sees the same
double-up there, it becomes its own item.

## Not changed

- Conversation mode itself, the sign-off rule and what is spoken.
- The full listening view for a hold-to-talk start.
- Pushes for every other message, and for voice turns that were stopped.
- Nothing a person can do is removed.

## Checks

- jsdom: a continuing listen after a card reply keeps `data-mode="answer"`,
  the card visible and the listening strip shown; Cancel and a no-speech end
  leave the card; a new transcript replaces it.
- Server: a live voice turn's Argyle reply sends no push and no HA notify to
  the asker and is marked read; a stopped turn's reply still pushes; typed
  replies still push.
- Chromium at phone size (390 and 360, light and dark): a real spoken-turn
  flow with the voice host stubbed at the network edge, in conversation mode,
  showing the card held through the follow-up listen. Stills to the owner.

## Work split

One piece. Task 1 (Codex): server quiet reply and tests. Task 2 (Gemini):
Argyle home follow-up listen strip, jsdom and live Chromium tests, stills.
Each reviewed by the other maker. I check it at phone size before landing.
