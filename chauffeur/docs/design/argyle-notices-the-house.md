# Argyle notices the house

Status: approved by the owner 2027-01-01. Approval summary: `argyle-notices-the-house-approval.md`.

## Goal

Argyle works out for itself what is worth watching in this house, asks in the moment, acts on a yes and remembers the answer. The owner writes no automations.
Reference case: everyone has left and the garage is open. Argyle notices, asks, closes it, confirms it closed.

Out of scope: who drives what; double bookings and schedule-only findings (the double-booked build); changing or writing Home Assistant automations.

## Owner decisions

- No hand-written rule list. Argyle comes up with the checks, asks, and remembers.
- No daily question limit. A sensitivity setting, Low / Medium / High, decides what is worth asking about.
- "Always do this" may cover closing the garage and locking doors with nobody home. Per thing, only after the person picks it, and Argyle says so every time.

## How it works

### 1. Finding what to watch (nightly, one or two model calls)

Input: devices by room with their kind and current state, a per-device summary of history (how often, when, how long), home/away patterns, existing checks with their answers, and retired checks. Large houses are sent in batches by room. It goes to the model provider Argyle already uses. No coordinates, addresses or calendar titles are sent.

Output: checks in a closed form that code validates. Anything else is rejected.

- **Conditions, all must hold:** a device in a given state; a reading above or below a value; nobody home / someone home; nobody detected in a room or building; a time window; after dark; and how long it must have held.
- **One action or none:** a device and a service from the allowed table below.
- **Words:** a title, the question, and why it is worth watching.
- **Importance:** urgent, important or minor (section 4).

A check's identity is its devices plus its condition types plus its action, never a name the model picked, so "Don't ask again" holds whatever the model calls it next time. If the call fails, existing checks keep running.

A person can also say or type "watch for ..." and gets a check in the same form. Water leak, smoke, gas and carbon monoxide sensors get a check from their Home Assistant device class, with no model involved. These notices are an extra and do not replace the alarms themselves.

### 2. Replay before asking

Each check is replayed over the history Home Assistant has kept for every device and person it uses.

| Result | Meaning | What happens |
|---|---|---|
| Ready | Enough history, sensible rate | May ask |
| Frequent | Would have asked on most days | The nightly pass tries to narrow it. If it is still frequent it starts Off, with its count shown, and a person may switch it on. Urgent checks are never held for this |
| Untested | Too little history, or a device is not recorded | Watches silently for 7 days, then is judged on what it saw. A person can switch it on sooner |

The page shows the number of days really tested per check. The depth of this house's history is not measured yet; Home Assistant's default is about 10 days. Hazard checks skip the replay.

**First start:** nothing notifies until a parent has seen the list, with what each check would have asked and when, and taps Start. Later finds show as New on the page and follow the table.

### 3. Watching live (code only)

A worker subscribes to the existing Home Assistant feed (`ha_events`). It looks only at checks that use the changed device, keeps timers for durations, and does a full pass every minute because the feed can drop events. Current state is always read from the cache, never inferred from an event. While Home Assistant is unreachable it asks nothing.

**Nobody home** is true only when every household member with a linked person entity is known to be away. Any unknown or unavailable location makes it not true. Members with no linked phone cannot be seen, so the question says "every phone I can see is out". Recent indoor motion is mentioned in the question, and turns an automatic action back into a question.

**Nobody detected in a room or building.** Argyle finds out for itself what can sense people in each place. The nightly pass maps every room and building to its evidence:

| Evidence | How it is used |
|---|---|
| Presence or occupancy sensor | Strongest. Empty once it has been clear for a few minutes |
| Motion sensor; a camera's motion or person detection | Empty only after a longer quiet spell, because someone sitting still looks the same |
| Signs of use: a TV playing, a door just opened, a light or switch just used by hand | Can show that someone is there, never that a place is empty |

- It looks at the whole device, not just sensors filed under the room: a camera's motion entity is found through the camera it belongs to, and the place through the device's area, its name or its building.
- Code checks each choice: the entity exists, is reporting, and has been seen both detecting and clear in the history. One that has never changed is listed as unproven and not relied on until it has.
- Every source in a place must be clear. Any one of them detecting someone means not empty. If one stops reporting, the place is unknown, which never counts as empty.
- A camera covers only what it sees, and one pointing at the yard says nothing about indoors. Argyle judges this from names and areas and can be wrong, so the page lists what it uses for each place and a person can add, remove or correct a source.
- It uses the detection Home Assistant already reports. It does not look at camera pictures. A camera that reports no motion or person detection to Home Assistant cannot be used.
- A place with no usable source is listed as such. Checks there can only use "nobody home".

### 4. Asking

Notification plus a card on Argyle home with the same buttons. Example:

> Every phone I can see is out and the garage door has been open 6 minutes.
> **Close the garage door** / Not this time / Always do this / Don't ask again

- Goes to parents by default; a setting adds other adults. Only people the control rules let act on that device get the action.
- First answer wins; the other cards then show who answered.
- Where a phone does not show notification buttons, tapping the notification opens the card.
- **Not this time** stays quiet until the situation ends and comes back.
- If the situation ends by itself, the card closes.
- **Sensitivity** (setting, starts at Medium) decides which checks may ask. There is no limit on the number of questions.

| Sensitivity | Asks about | Example |
|---|---|---|
| Low | Urgent: immediate need or danger | Leak, smoke, gas, CO; a door, gate or garage left open or unlocked |
| Medium | Also important, not immediate | The pool house lights are on and nobody is detected there |
| High | Also minor: anything it notices | The office fan has been on all afternoon with nobody in there |

- Code sets hazards, doors, gates, garages and locks to urgent. The model picks the importance of everything else and cannot mark it urgent; the page shows the choice and a person can move a check up or down.
- Checks above the current sensitivity stay on the page, silent, showing what they would have asked. Changing the setting takes effect at once.
- Sensitivity limits questions, not actions: a check set to Always keeps acting at any setting.
- Quiet 22:00 to 06:00 (setting): only urgent checks ask.
- Each button names the exact action, with one effect line written by code, following the rule shared with the double-booked build.

### 5. Acting

State is read fresh first; if the situation is over, nothing moves and the card says so. The call goes through `control_rules`. The result is read back, waiting up to 60 seconds for a door. If it did not work, Argyle says so and does not retry, because a garage door may have reversed on an obstruction.

| Action | On a tap | "Always do this" |
|---|---|---|
| Lights on or off; media pause or off; fan or switch off | Yes | Yes |
| Close garage, gate or blinds; lock; close a valve | Yes | Yes |
| Heating or cooling set point, within the range seen in history | Yes | Yes |
| Arm the alarm; turn a switch on | Yes | Never |
| Unlock, open a door, garage or gate, disarm | Never offered | Never |

An automatic action runs on the authority of the person who chose Always. Permissions are checked every time; if that person may no longer control the device, the check goes back to asking. Choosing Always needs whatever proof the control rules ask for. Garage, gate and lock actions notify every time. Others are listed on the page.

### 6. Remembering

Every answer is kept with its context: time, weekday, who was home, what was done. The nightly pass reads it and may narrow a check, for example to after 21:00. It may not widen a check that has Always; a wider version is a new question. Changes made by Argyle are marked on the page.

### 7. The page: What Argyle has learned

Beside the Mind page, for parents, phone and desktop. A Places list shows how Argyle tells whether each room and building is empty, with sources a person can correct. Each check shows what it watches, why, its replay result, what it did and when, and its mode: **Ask / Always / Off**, plus Forget. Also: watch for something, look again now, a test question for a check, the sensitivity, quiet hours, who is asked, and one switch for the whole feature. Argyle can list and change the same things by voice or text.

Without Home Assistant the page says it is not connected.

### 8. Lights that come and go by themselves

Added 2027-01-01 from the owner's first list: camera spotlights were listed as left on.

A light that comes on by itself also goes off by itself, so it was never left on. Argyle tells these apart from evidence, never from the name:

- **Built into a camera or motion light:** it belongs to the same device as a camera or person detector, and it is normally on for 30 minutes or less.
- **Seen while every linked phone was out:** it came on and went off several times with nobody home, judged over the hours that light runs.
- **On a timer:** it comes on and goes off at set times, more evenly than a person would.

Once recognised, a light stays recognised until the history speaks against it. A quiet week is not evidence against it; 30 days without new evidence ends it.

Argyle does not suggest "left on" checks for these, and removes ones it suggested earlier if nobody has touched them. Checks a person asked for, answered or changed stay, and the list says which ones. The Learned page lists these lights with the reason, and a person can correct it either way. A correction always wins over the evidence.

## Cost

One or two model calls a night, plus one when a person asks for a new check. No model call in the moment. The live worker does one lookup per state change. Replay reads history once per device, at night, one at a time.

## Pieces

1. **Notices, asks, acts, remembers.** Everything above. Usable: the garage case works end to end, with a page to review and change what it learned.
2. **Habits and the family's day.** Argyle spots things people do by hand at similar times ("the porch light goes off around 23:00 most nights") and offers to take them over. Checks may also use the family calendar as a condition, for example the car is not plugged in and the first drive is early tomorrow. Usable: a parent can hand a routine to Argyle.

## Testing

- Pure tests for the check form, evaluator, durations, unknown locations, replay and identity.
- Place tests: a building whose only source is a camera, a room with presence and motion that disagree, an outdoor camera, a source that stops reporting, and one that has never changed.
- A stand-in Home Assistant drives the garage case end to end: leave, ask, tap, close, read back; also a door that reverses, a lost connection, two people answering at once, and permission removed after Always.
- Page and card looks at phone and desktop size on demo data, with a demo shot.
- After landing, on the real house: the list is reviewed by the owner before Start, then one real question is answered from a phone. Measured and reported: days of history available, phone locations included, and the time from change to notification.

## Risks

- **Weak ideas from the model.** The closed form, replay, sensitivity and the list before Start contain this; the list itself is the quality test.
- **Short history.** More checks start as Untested, so the first week is quieter.
- **A garage door moving unattended.** Argyle relies on the opener's own safety sensors. It is never automatic until a person chooses it.
