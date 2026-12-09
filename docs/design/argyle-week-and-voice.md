# Argyle: the week card, and Argyle talks back

## Piece 1 — The day card shows a range of days

**Today:** the `day` card shows one date only, so "the week ahead" comes back as a text blob.

**Change:**
- The `day` card takes an optional `through` date. `date..through` is the range: at most 14 days, and `through` is never before `date`. A weekday in `through` counts from the start date, so "this weekend" is `{date: saturday, through: sunday}`.
- The compact view in Argyle home is one block per day: a header such as "Tue 10 · 4 things", the first 3 rows (the same row builder as the day card), and "+2 more". Runs of empty days fold into one quiet line ("Wed, Fri: nothing on"). Today drops rows that are already past.
- Tapping a day's header opens that day's full card, as it works today. **Show all** lists every row of every day.
- Data comes from one server read for the whole range: a new `GET /api/members/{id}/days?start&end`, built on the same function as the existing `/day` endpoint, with the same rule on who may read it. One request, not seven. The range shows events and drives; routines and chores stay on the single-day card.
- Argyle reads those same rows before he writes his line, so "Tuesday and Thursday are busy" always matches what the card draws.
- **Hand path:** typing "week", "this week", "week ahead", "next week" or "weekend" in Argyle home opens the range card instantly, without asking the model.

**Once it lands:** you can ask for the week ahead, the weekend or the next few days and get one card you can scan.

## Piece 2 — Argyle answers out loud when you talk to him

**Today:** he speaks only when you start with the microphone, and only if every tool he used is on a short list of about 20. Anything else gets the flat line "I put that on your screen". When he does speak, he reads the whole reply text aloud, up to 1,200 characters.

**Change:**
- **You talk, he talks.** Every reply to a spoken question is spoken. Typed messages still get text only.
- **He says a spoken line, not the screen text.**
  - A card or board reply speaks only its one- or two-sentence line, never the rows.
  - A short text reply (about two sentences) is spoken as it is.
  - For a longer reply, the model writes a short spoken version in the same answer, so there is no extra model call. If it doesn't, he says the first two sentences.
- **Tone.** Voice turns get prompt guidance: lead with the takeaway, talk like a person, no lists, and at most the one or two times that matter. For example: "Here's your week. Tuesday and Thursday look packed; the weekend's quiet."
- **Privacy.** The phone uses the same speakable rules as the house speakers, with the same row checks. Private things are still never read aloud: mail, study, threads, private or sensitive events. For those he says a natural line that gives no detail, such as "That one's private, so it's on your screen."
- **Cost.** Same speech path (Home Assistant TTS) and no extra model call. The spoken text is shorter, so the first audio arrives sooner.

**Once it lands:** a spoken conversation stays spoken. He answers in a sentence or two about what's on the card, and only private content stays on the screen.

## Tests

- **Piece 1:** checks for `through` (validation and the weekday rules); the range endpoint (access rule, empty days, the 14-day cap); the auth route rule; a run of the compact range view in node (blocks, folded empty days, "+N more"); the typed phrases.
- **Piece 2:** a spoken line for card, short and long replies; the private-tool line; the shared speakable policy, including private calendar rows staying silent; the phone voice host still plays the audio.

## Decisions to confirm

- Typed messages stay silent. Recommended: the phone is often in a shared room, and a typed message is a quiet choice.
- At most 14 days per card.
