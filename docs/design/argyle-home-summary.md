# Argyle home — approval summary

Full design: docs/design/argyle-home.md

**What it is:** an opt-in phone mode where the app is Argyle (the orb, larger and
centred). Opening it shows the card you most likely need. You ask by voice or
typing, and Argyle answers with one of the phone's own cards or a text bubble.
Dismissing a card returns to Argyle.

**Settled in the chat**
- No tab bar. A swipe up or a floating button opens the full app. An entry in
  More takes you back into Argyle home.
- The cards are the phone app's own surfaces, not wall cards: Next thing, Needs
  you, Your day, Plan day, Drive, Chores, Lists, Household tasks, Projects,
  Rewards. Each one is live and drawn by its own builder, so it always matches
  its screen.
- Opt-in per person. Today's app stays the default.

**Chat cards come too:** everything Argyle shows in the DM today works in Argyle
home with its buttons: proposals (Approve/Dismiss), "Can you?" asks (Yes/No),
mission questions and option chips, mission done, project cards, program
courses, presentation boards, test eve.

**Cards Argyle builds itself:** for questions no screen covers, Argyle builds a
card from a fixed set of parts (header, fact rows, list, big number, time rows,
person chips, known images, note). The phone draws it in its own look. Buttons
only open a card or screen, send a chip reply, or make a proposal you approve.
No links, scripts or HTML, and the server checks every card. "Keep" saves a card,
and opening it again reruns its reads with no model call, so it stays current.
The Mind can attach built cards to what it notices, from its own budget. Catalog
cards always come first, so the same question gives the same card.

**How answers work**
- Common questions (my day, who's driving, chores, lists…) show their card
  instantly with no model call. They work offline and when the model is down.
- Open questions go to Argyle. Its one new tool, show_card, can only use catalog
  cards. The same answer appears in the Argyle DM.
- Each answer is a short label, a line or two, an offer button where one fits,
  then the card.
- Suggestion chips, a strip of recent cards (dismissed ones swipe back), and
  typing as fully supported as voice.

**The greeting card:** the app's facts pick it (waiting on your yes, then a drive
in the next few hours, then what's coming up, then your day). Argyle writes the
line above it. It shows a "why this card" line, and a swipe shows the runner-up.
A model pick on every open would be slower than My Day, and the model budget
can't pay for it.

**Pieces**
1. Argyle home on the phone: the catalog, chat cards, greeting, chips, recent
   cards. You can live in it the day it lands.
2. Cards Argyle builds: built cards, Keep, background cards from the Mind.
3. Talking to the card: "move that to 4", offers that act on a yes, and
   notifications that open into Argyle home with their card up.

**Later builds:** kids' Argyle home, the kitchen panel with wall cards, the
polished avatar.
