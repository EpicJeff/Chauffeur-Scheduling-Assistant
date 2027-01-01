# Double-booked: ask which event, then settle the rest

Full design: `chauffeur/docs/design/double-booked.md`

## Piece 1: the double-booked question

**You can:** settle a double-booking in one tap, and undo it.

- When one person has two overlapping events in different places, the app asks: "Sam is double-booked Thursday: soccer 5:00 or piano 5:15?" There is one button per event.
- It shows with your other alerts and in the event window, on phone and dashboard. You can also tell Argyle. Parents and adults can answer.
- **The event not picked:** that person is marked as not going, that day only. Others still go and still get a driver. If nobody is left, it needs no driver but stays on the calendar, marked as not going.
- Drivers are then worked out again for that day. Google Calendar is not changed and nobody is messaged. Cancel is still there for an event that is really off.
- **No more silent choice.** Today the app quietly takes someone off a shared event when it overlaps their own. It will still assume that until you answer, but it will tell you and ask.
- **No false "No driver yet"** when the real reason is that the person is already at something else. If somebody else still needs that ride, the alert stays.
- If an event moves and they no longer overlap, the choice stops applying.

## Piece 2: Mind suggestions you can trust

**You can:** tap a suggestion knowing what it will do.

- **Only real drivers.** The Mind is told who can drive, and the app drops any drive suggestion naming someone whose driver profile is disabled.
- **Dismissed stays dismissed.** Dismissing or snoozing an insight about a weekly event also covers the following weeks. If the event moves to another day or time, it may come up again.
- **Buttons say what they do,** with a line underneath:
  - "Assign Dana to Thursday pickup": changes the schedule now, nobody is messaged.
  - "Ask Dana to take Thursday pickup": sends Dana a message.
  - "Talk it over with Argyle": opens a chat, nothing changes yet.
  - "Make a plan": writes steps for you to approve.
- If the action turns out to be a different kind from the label, nothing runs and you see the corrected button first.
- Schedule alerts and approval cards in chat get the same line.

## How it will be checked

- Full schedule runs for each kind of overlap: before an answer, after it, and after Undo.
- Proof that answering for one day never changes the weekly event.
- Mind tests with a disabled driver, a dismissed insight a week later, and a mismatched action.
- Pictures of the phone and dashboard with invented data.
- Schedule refresh time before and after.

## Not included

Noticing things at home from live devices, and learning from past drives. Those are separate ideas.
