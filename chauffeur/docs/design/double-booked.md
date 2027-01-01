# Double-booked: ask which event, then settle the rest

**Status: approved by the owner 2027-01-01.** Code facts here come from reading, not running.

Hub items covered by this build:

- `double-booked-ask-which-event-they-are-going-to-then-sort-out-the-rest`
- `mind-suggests-drivers-whose-profiles-are-disabled`
- `no-driver-alert-for-an-event-the-person-can-t-attend-because-they-are-double-booked`
- `mind-repeats-the-same-insight-every-week-for-recurring-events`
- `mind-action-buttons-don-t-say-what-they-will-do`

Out of scope: noticing things at home from live device events; learning from past drives.

## Today

- A person's own event overlapping a shared one: `matcher.resolve_passenger_double_bookings` drops them from the shared event. Only a log line says so.
- Other overlaps: the solver may drive only one of the two, so the other is left unassigned. `watchers._unassigned_findings` then raises "No driver yet" and `coverage_options.ladder` can offer a driver, who would not help.
- The only control is "Drop <name>" in the dashboard event window. It writes the event's settings, not a choice for that day.

## 1. Detect and ask

- One pure function finds double-bookings. Same person, two timed events, different known places, real overlap. Any overlap counts, because the solver's constraint 2b bans any overlap in different places. This includes the solo and shared case that is settled silently today.
- Not a double-booking: all-day, ignored, cancelled, skipped or trip-suppressed events, and ride groups.
- It runs before the silent drop, and its result is published with the schedule so every surface reads the same answer.
- A new finding kind, `double_booked`, asks: "Sam is double-booked Thursday: soccer 5:00 or piano 5:15?" with one button per event. It appears wherever findings appear, and in the event window on phone and dashboard.
- Until somebody answers, the schedule behaves as it does now, including the solo and shared default, but the question says what was assumed.
- Parents and adults answer. Argyle can take the answer too, through the same function.

## 2. Settle the event not picked

Owner's decision, 2027-01-01: **not going**. That person, that day only. Others still go and still get a driver. With nobody left, the event needs no driver and stays on the calendar, marked as not going. Google Calendar is not touched and nobody is asked anything. If the new plan changes a drive today or tomorrow, the usual "Schedule Updated" notice still goes out (found in review, 2027-01-01). The existing Cancel button stays for an event that is really off.

How it is kept:

- The choice lives in its own table, keyed by occurrence like `optional_events`. It is never written to event settings: a config on one occurrence replaces the whole series config.
- It is applied before the solver builds its passenger list, and it is part of the day's hash, so the day is solved again and drivers follow.
- Undo restores the question. If either event later moves so they no longer overlap, the choice stops applying.

## 3. No false "No driver yet"

Owner: "Don't tell me an event has no driver when that event is not assigned because the person has another event at the same time that is already scheduled with a driver."

- When that is why an event is unassigned, the `double_booked` question replaces the alert. No driver offer, no outside-hand offer, no negotiation search.
- A shared event where somebody else still needs the ride keeps its alert.

## 4. Only people who can drive

- The assign action already refuses a disabled driver. The Mind still offers them because it is never told who drives.
- The snapshot and the planner get a "WHO CAN DRIVE" section built from the same rule as `coverage_options.driver_options`.
- A check in code, not only in the prompt: a drive move naming somebody who cannot drive is dropped before it is stored.

## 5. A dismissed insight stays dismissed next week

- Today an insight's identity hashes the ids of single occurrences, so next week's is new.
- Each row also stores a series key: the recurring series behind its events, the people, and the domain. Events without a series id use title, weekday and person.
- Dismissing or snoozing holds for that series key. An occurrence that moved day or time may speak again.

## 6. Buttons that say what they do

Owner: "Is it going to send a message to someone to ask them to take a drive, or just reassign it, or open a chat with Argyle to discuss it? Who knows."

- The Mind returns a typed move (assign, ask, message, plan, discuss) with its target. Code writes the label from the type, never the model:
  - "Assign Dana to Thursday pickup", with "Changes the schedule now. Nobody is messaged."
  - "Ask Dana to take Thursday pickup", with "Sends Dana a message."
  - "Talk it over with Argyle", with "Opens a chat. Nothing changes yet."
  - "Make a plan", with "Writes steps for you to approve."
- One shared function takes a plain action type and target names and returns the label and effect line. It assumes nothing about schedules, so other features can use it.
- The same effect line sits under schedule-alert buttons and chat proposal cards.
- If working out the move gives a different kind of action from the label, nothing runs and the card shows the new label to tap.

## Pieces

1. **Double-booked question** (sections 1 to 3). After it lands the owner can answer a double-booking in one tap, undo it, and stops getting the false alert.
2. **A Mind you can trust to tap** (sections 4 to 6). After it lands, suggestions name only real drivers, buttons say what they do, and a dismissed weekly insight stays away.

## Checks

- Run, not grepped: a full refresh with an overlapping day, for each overlap shape, before and after an answer and after Undo.
- The series config is unchanged after an answer.
- Mind tests with a disabled driver, a dismissed weekly event one week later, and a move whose type changes at binding.
- Pictures of the question on phone and dashboard with invented data, plus a named demo shot.
- Refresh time before and after detection.
