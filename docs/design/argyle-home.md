# Argyle home: ask, and it shows you a card

Status: design, awaiting owner approval (build 237c87, 2026-12-07).

## The idea

The phone app becomes an animated Argyle you talk to, the way Muse works on the
Apple Watch and the Muse Charm, but on a screen big enough for real cards.
Opening the app shows Argyle plus the card it thinks you need. You ask for
anything else by voice or by typing. Argyle answers with a card when a card
fits, or with a text bubble when words are enough. Dismissing a card returns to
Argyle.

## Decisions settled in the chat

1. **No tab bar in Argyle home.** The screen is Argyle and its cards. A swipe up
   or a small floating button opens the full app as it is today. In the full
   app, an entry in More takes you back into Argyle home.
2. **The cards are the phone app's own cards**, not the wall's. The phone has
   been through many passes to get its surfaces right (the brief, the hero, Needs
   you, Plan, Household cards, the drive). Argyle home shows those, in the same
   phone look. Wall cards stay on the wall; they become the cards when Argyle
   home reaches the kitchen panel (a later build).
3. **Opt-in first.** Argyle home is a per-person switch. Today's app stays the
   default and unchanged until usage shows people staying in it.

## What you see

- **Argyle**: the existing tap-to-talk orb, larger and centred, with its
  listening, thinking and speaking states. (The polished character avatar is a
  separate idea; the orb is enough until it exists.)
- **The beat**: each answer is a small label (when or what), one or two plain
  lines, an offer where one fits ("Want me to ask Dana to cover it?" as a
  button), then the card under it.
- **The greeting card** on open (below).
- **Suggestion chips** under Argyle: "My day", "Who's driving", "Dinner",
  "Chores", "Lists", so people learn what they can ask.
- **Recent cards**: a strip of the last few cards. A dismissed card swipes back.
  This also fixes Argyle's replies vanishing from the overlay.
- **Typing is first class**: a text field is always there. Tapping the orb types,
  holding it talks, as today. Spoken questions get spoken answers; typed ones
  stay silent.
- **Full app**: swipe up, or the floating button. Back from the full app's top
  level returns to Argyle home.

## The card catalog (first release)

Each card is an existing phone surface, drawn by its own builder, and as live
as it is today (approve, tick, open a drive, edit):

| Card | What it is today |
|---|---|
| Next thing | The My Day hero (next drive, event, session or task, with its buttons) |
| Needs you | The My Day "Needs you" cards (asks, uncovered rides, conflicts) |
| Your day | The brief's day list for a date |
| Plan day | Plan's hour timeline for a date, with leave strips |
| Drive | The drive screen for one leg |
| Chores | Household's Chores card and its screen (mine, available, to check) |
| Lists | The shopping and household lists |
| Household tasks | Household's Tasks card |
| Projects | Household's Projects card |
| Rewards | Household's Rewards card |

Cards are moved into Argyle home from the builder's own node and returned on
dismiss, exactly as pushed screens already adopt them. There is never a second
copy or a second renderer, so a card can never disagree with the screen it came
from. Anything without a card shows as a bubble, with a "Open in the app" link
to the full screen.

### Cards and chips Argyle already shows in chat

Everything Argyle puts in the Argyle DM today shows in Argyle home too, with the
same buttons, drawn by the same `renderCard` builders and brought into the phone
look where they still use the old dark chat style:

| Card | Its buttons and chips |
|---|---|
| Action proposal | Approve / Dismiss (and each proposal's own actions) |
| Can you? (an ask to you) | Yes / No, then the outcome |
| Mission question | Option chips, plan questions with "You decide", Send answers |
| Mission done | The result |
| Project | Rename, audience, Plan it, Not a project |
| Program course | The course card |
| Presentation board | Opens the board sheet |
| Test eve | The study rows |

Answering one of these rewrites the same message, as today, so the DM and Argyle
home always agree.

### Cards Argyle builds itself

The catalog will never cover every question ("how much did we drive this
week?", "what's left before the trip?"). For those, Argyle composes a card on the
fly from a small, fixed set of parts, and one phone builder draws it in the
phone look:

- **Parts:** a header (label, title, line), fact rows (label and value, with a
  person's colour), a list (items, with a tick only when the item is a real
  chore, task or list item), a big number with a caption, time rows (time and
  title), person chips, an image from a known source (a family avatar, a
  moment, a project board image), and a short note.
- **Buttons do only safe things:** open a catalog card or a phone screen, send a
  reply to Argyle (a chip), or make an action proposal that you approve, the
  same path chat proposals use today. A built card never carries links, scripts
  or HTML. The server checks every card against the parts list and refuses
  anything else, and a refused card falls back to a bubble.
- **On the fly:** Argyle fills a built card from the tools it just ran, and the
  card shows "as of 4:12".
- **Kept cards stay fresh without the model:** a built card can name the read-only
  tools and fields it came from. Keep a card ("keep this", or the Keep button) and
  it joins your chips and recent cards. Opening it again reruns those reads on
  the server with no model call, so it stays current at no model cost. You remove
  a kept card by hand with a long-press.
- **In the background:** the Mind, which already watches the household on its
  own budget, can attach a built card to what it notices. The greeting can then
  offer it as a runner-up. This adds no model calls of its own.
- **Catalog cards come first.** Argyle is told to use a catalog card whenever one
  fits, so the same question still gives the same card. Kept cards that get used
  a lot are the list of real cards to build next. Usage records show which ones.

## How a question becomes a card

- **Common questions are instant.** A small phrase table on the phone ("my day",
  "today", "tomorrow", "who's driving", "next drive", "chores", "shopping list"
  and similar) shows its card at once with no model call. The words come from the
  same sentence builder My Day already uses. These work offline and when the
  model is down or limited.
- **Open questions go to Argyle.** Argyle gets one new tool, `show_card(card,
  params)`, restricted to the catalog above and checked on the server. Its
  reply message carries the card, so the same answer appears in the Argyle DM in
  Messages too. No card means a bubble.
- **The same question gives the same card.** The phone table is fixed, and
  Argyle's tool takes only catalog ids with checked parameters.
- **If Argyle can't be reached**, the bubble says so plainly, and the chips and
  instant cards keep working.

## The greeting card

You're right about the irony. My answer: **the app's own knowledge picks the
card, and Argyle says it.**

- Picking the card is a ranking over facts the phone already has: something
  waiting on your yes first, then a drive in the next few hours, then a session
  or event coming up, then your day. That answer is instant, the same every
  time, and works offline. A model guess here would cost a call on every open,
  and the shared model budget (12 background calls a day) can't pay for that.
  It would also make opening the app slower than today's My Day.
- Argyle's part is the line above the card ("Leave at 3:40 for practice;
  traffic's normal") and everything after it.
- A one-line "why this card" sits under it, and a swipe shows the runner-up.
- Per person: parents and drivers get drives and approvals first. An adult who
  doesn't drive gets their own rides, sessions and tasks.
- Later, without model cost: you could tell Argyle "mornings, show me dinner
  first", and the ranking would follow that. A setting would cover the same thing
  by hand.

## Who gets it

Adults on the phone, first release. Kids' stages have their own cards and
shell; a kids' Argyle home is a later build. Helpers and guests get it only
where they already reach Argyle.

## Must not break

- Every Argyle action stays reachable by hand: every card is a real phone
  surface, and the full app is one swipe away.
- Nothing is removed from the full app. More gains one entry; Profile gains the
  switch.
- The Argyle DM stays the record of every exchange.
- Works with no Home Assistant, with the model down, and offline (chips and
  instant cards).

## Pieces

1. **Argyle home on the phone.** The opt-in switch, Argyle home with the orb,
   the greeting card and its runner-up, chips, instant cards, `show_card` for
   open questions, every card and chip Argyle already shows in chat, the beat, bubbles, recent cards, the swipe and button to the
   full app, and the More entry back. *Once it lands you can live in Argyle home
   on your phone: open the app to your next thing and ask for any of the
   catalog's cards.*
2. **Cards Argyle builds.** The parts, the server check, on-the-fly cards, Keep
   and kept cards refreshing without the model, and the Mind's background cards.
   *Once it lands, you can ask Argyle anything and get a card back, even when no
   screen exists for it, and keep the ones you want.*
3. **Talking to the card.** Follow-ups act on the card on screen ("move that to
   4", "ask Dana"), and the offers in the beat do the action on a yes.
   Notifications open into Argyle home with their card up. *Once it lands, you can
   act on what you're looking at by saying so, and a notification lands you in
   Argyle home with that card up.*

Later builds, not this one: a kids' Argyle home, the kitchen panel as Argyle's
second home with wall cards, the polished avatar, and learning greeting
preferences.

## Measures

- Opening Argyle home to a painted greeting card: no slower than My Day today.
  Measured in the browser on a mid phone profile and reported.
- Instant cards: no network wait beyond the reads My Day already does.
- Usage: `app_tab` gains an `argyle_home` value; `argyle_request` already exists.
  These show whether people stay in it.
