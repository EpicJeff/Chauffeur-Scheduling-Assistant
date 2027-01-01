# Argyle notices the house

Full design: `argyle-notices-the-house.md`.

**What you get.** Argyle works out what is worth watching in your house, asks in the moment, acts on your yes and remembers. You write no automations.

**How it works**
- **Nightly:** AI looks at your devices, rooms and their history and writes the checks. One or two calls a night, to the AI provider Argyle already uses. Device names and home/away patterns are sent; coordinates and addresses are not.
- **Live:** plain code watches the Home Assistant feed. No AI call in the moment, and nothing depends on the Mind.
- **Hazards:** water leak, smoke, gas and CO sensors are always watched, without AI. This does not replace the alarms.

**Before the first notification.** Each check is replayed over your stored history. You see what it would have asked and when, then tap Start. A check that would ask on most days starts Off, with its count shown, unless it is urgent. Checks that history can't test are marked Untested and watch silently for 7 days, unless you switch them on sooner. I have not yet measured how far back your history goes, so the page shows the real number of days.

**The question**
> Every phone I can see is out and the garage door has been open 6 minutes.
> Close the garage door / Not this time / Always do this / Don't ask again

- It goes to parents. The first answer wins.
- If your phone doesn't show the buttons, tapping the notification opens a card with them.

**Sensitivity** replaces the daily limit. It starts at Medium.

| Setting | Asks about |
|---|---|
| Low | Immediate need or danger: hazards, a door, gate or garage left open or unlocked |
| Medium | Also important things, like the pool house lights on with nobody detected there |
| High | Anything it notices |

You can move any single check up or down. Anything set to Always keeps acting at every setting. From 22:00 to 06:00 only the Low group asks; you can change the hours.

**What it may do**

| Action | When you tap | "Always do this" |
|---|---|---|
| Lights; media, fans and switches off; heating and cooling | Yes | Yes |
| Close garage, gate or blinds; lock doors; close a valve | Yes | Yes |
| Arm the alarm; turn a switch on | Yes | Never |
| Unlock, open a door, gate or garage, disarm | Never | Never |

Your existing device permissions apply every time. It checks the door again before acting and confirms the result. If a door did not close, it tells you and does not retry. Garage, gate and lock actions always notify you.

**Who is home.** An unknown phone location never counts as away. Someone without a linked phone can't be seen, so the question says "every phone I can see". Recent motion indoors turns an automatic action back into a question.

**Is a room or building empty?** Argyle looks for whatever can sense people there: presence detectors, motion sensors, and a camera's own motion or person detection. Motion and cameras need a longer quiet spell than a presence detector, because someone sitting still looks the same. All must be clear, and one that stops reporting never counts as empty. The page shows what it uses for each place, and you can correct it. It does not look at camera pictures.

**The page: What Argyle has learned.** For parents, on phone and desktop. Set each check to Ask, Always or Off, or forget it. You can also tell Argyle to watch for something.

**Pieces, in order**
1. **Notices, asks, acts, remembers.** The garage case works end to end, and you have the page.
2. **Habits and the family's day.** Argyle offers to take over things you do by hand at similar times, and uses the calendar, for example: early drive tomorrow and the car isn't plugged in.

**Not included.** Double bookings (the other build), who drives what, and changing your Home Assistant automations.

**Main risk.** The quality of the AI's ideas. Your list before Start is the real test of that.
