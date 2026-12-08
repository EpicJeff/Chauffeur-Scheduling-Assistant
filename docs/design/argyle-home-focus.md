# Argyle home, piece 4: agent + one thing

Addendum to `argyle-home.md`. Owner direction 2026-12-08: the screens got busy and read
like the regular app. What you see should be **Argyle + one card or response**, or
**Argyle + one suggestion**. Nothing else competes for the eye.

## The rule

At any moment the screen holds three things, top to bottom:

1. **Argyle** (the orb) and its line: one or two sentences.
2. **One thing**: a card, or a suggestion (one button), or nothing.
3. **The ask field** at the bottom.

No section labels, no chips row, no recent strip, no About row, no Dismiss pill, no
date line. Everything else is one gesture away, never on screen by default.

## States

- **Idle (open).** Orb, Argyle's greeting line, one card (the greeting card) or one
  suggestion ("Leave at 8:38 for practice" / "Ask Jordan to cover it?"). No carousel
  peek: the runner-up comes by swiping the card sideways.
- **Answer.** Orb (small), the line, one card or one suggestion. Your question is not
  repeated as a bubble; it stays as faint text in the ask field until you type again.
- **Suggestion.** When the answer is an action, not a view: the line and one button.
  The card it is about is a tap on the line ("see the day").
- **Listening / thinking.** Orb only, with its state, and the live transcript.

## Cards answer, they don't list

A card on Argyle home shows its answer at a glance: a summary block (the number,
the next thing, the one row that matters) and at most three rows. Tap the card for
the full card (the existing one, unchanged), as a sheet over Argyle home. The day
card, for example: "6 things · next: leave 8:38 for Pretend Meadow" plus the next
two rows.

## Where everything else goes (nothing removed)

- **Chips, kept cards, recent cards** live in one **shortcuts sheet**: tap the empty
  ask field (before typing) and it rises above the keyboard; type and it goes.
- **About the card**: the ask field's placeholder says "Ask about your day…" while a
  card is up; a small × inside the field drops it.
- **Dismiss**: swipe the card down. **Previous cards**: swipe right on the card, or the
  shortcuts sheet.
- **Full app**: the App button becomes an icon in the ask field row; swipe up still
  works.
- **Avatar** (profile) stays as a small top-right icon only.

## What stays the same

Server, cards, offers, notification landing, voice, Keep, the full app and the
opt-in switch. This is a layout and behaviour change on the phone only.

## Measures

- Count of distinct elements on screen in each state: target at most 5 (orb, line,
  card or button, field, app icon) against about 11 today.
- Open-to-greeting no slower than today (383 ms median on the demo profile).
- Looks checked at 390 and 360, light and dark, in every state.

## Pieces

One piece. *Once it lands, Argyle home shows Argyle and one thing at a time; every
shortcut and earlier card is a tap or swipe away.*

Mockups first (Gemini, demo data), owner approval, then the build.
