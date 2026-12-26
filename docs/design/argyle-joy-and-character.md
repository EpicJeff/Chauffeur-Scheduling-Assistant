# Argyle: answers that match, fun, and a character

Covers six hub items: answer text and card disagree, card polish, drive matcher, personal
day drives, fun and joy, agent avatars. Short version: `argyle-joy-and-character-summary.md`.

Rules that hold throughout: Argyle home shows Argyle and one thing (`argyle-home-focus.md`);
a number the app shows comes from the module that owns it; every Argyle ability has a hand
path; every piece passes the live ask set before and after landing.

## Piece 1: Answers and cards agree

**Chores.** `summaryChores` paints "All caught up" from an empty array before the first load,
and `fetchChores` turns a failed response into an empty list. This is the likely cause of the
mismatch and is reproduced in a test before the fix. The card gets three honest states:
loading, could not load (with retry), loaded. "All caught up" shows only when loaded data is
empty. A failed refresh keeps the last good data.
The answer text above a chores card becomes one line with the counts; the card carries the rows.

**My day.** The text uses `day_range.member_days`; the single-day card reads the My Day page,
which also has routines and study or program sessions. `member_days` gains the missing kinds
(program session, routine, homework due) from the modules that own them, plus the asker's
drives on other people's calendars. The single-day card and the `get_days` tool both read it,
through `/api/members/{id}/days`. The full My Day page is unchanged.
Text about other people's events that are not on the card is not added: my day is mine, the
family day is the family's. Rows keep today's visibility rules.

**Family week.** The range card currently ignores a family scope and shows one member.
`/api/family/days` returns the same row shape for the household, with names on each row;
the range card uses it for "this week" and "show the family's week". "My week" stays mine.

**Drive asks.** The matcher moves from keyword exclusion to intent: "who is going to drive to
the game Friday" matches; "drive me to", "navigate", drive-through, test drive, Google Drive,
hard drive and driveway do not. A drive ask about another member's single event attaches that
event's card, where the asker may see it. `get_calendar_events.member_name` text stops
claiming "my day".

**Polish.**
- `search_places` returns miles and a short address, so the model never sees metres. Places
  sharing a name show a street or town fragment.
- Dinner: the picture area appears only once the picture has loaded.
- Projects: the line reads "Learn to speak Brazilian Portuguese is at 9:00 PM".
- One clock format in text and cards: tool rows carry a 12-hour label.
- The restaurant-board live ask fails when the reply says it could not search. In check mode
  a web lookup is skipped by design, so the runner must tell the model "skipped by the
  check", not "failed".

New live asks: chores text against card, my day text against card, family week, three drive
phrasings, two non-drive phrasings, same-name places.

## Piece 2: Fun when you ask

"We're bored", "what should we do Saturday?", "something fun tonight, 30 minutes".

**Answer.** One card with up to three choices: at home, nearby, bigger. Each has a title, why it
fits ("dry until 4, everyone is free after 1"), how long, and where. Actions: **Plan it**,
**Another**, **Not for us**. Fewer than three good choices shows fewer.

**What it reads.** Free time from the cached schedule for the people asked about; the forecast;
taste from Argyle's household memory and past reactions; places through `search_places`; dated
local events through web research only when that is switched on.

**No invention.** A place must come from the place search. A dated event must carry the page it was
read from. Opening hours and prices are shown only with a source; otherwise the card says to
check. The server validates this; the model only chooses and words.

**Plan it.** Shows the calendar event (time, people, place) for one confirming tap, then adds it. A
child's pick goes to a parent as a request. Nothing is booked or bought.

**By hand.** A "Something fun" card in the app grid: ask for ideas, see saved ones, add your own,
plan, or remove. Works without Home Assistant, without web research and without a model
(your saved ideas and own entries).

**Records.** `services/fun.py` owns ideas and reactions: id, title, kind, window, people, place,
sources, state (offered, saved, planned, done, declined), who reacted. Cost: one model call per
ask, plus at most one web lookup, inside the existing budgets.

## Piece 3: Argyle brings it up

**An offered idea.** Once a day Argyle looks for a window of two hours or more in the next seven
days when at least two people are free together. If there is one worth using it prepares a
single idea and shows it on Argyle home as the one suggestion, behind anything that needs you.
No push. Default at most two a week. No idea on a packed day, when a household status such as
sick day is set, or within three days of a "not for us". It never says why it stayed quiet.

**Small joys**, sharing the same slot and weekly limit:
- a photo moment from this week in an earlier year, only from channels that person can see;
- something worth celebrating: a finished project, a first, a funded family goal.
Children's results are never compared, and private or sensitive records are never used.

**Afterwards.** One question on home, once: Loved it, Fine, Not again. Ignoring it is fine.

**Control.** Settings: ideas on or off, how many a week, memories on or off. No points, streaks,
badges or reminders.

## Piece 4: Argyle, the character

**Proof first, and it can stop here.** A standalone page with the character built in code on the
three.js already shipped: a small soft creature whose body is the glass orb. Rounded body,
large expressive eyes, small limbs, no human features. The proof shows: front, three-quarter
and close views; light and dark; phone home size (96 px) and large; a clip of idle, listening,
thinking, speaking, done, couldn't and needs-your-yes. Three different directions first as
stills, the owner picks one, then the clip. The owner says go or no-go. On no-go, the outcome
is an artist spec (rig, expressions, parts, budgets) and the orb stays.

**On go.** The character replaces the glass orb on Argyle home, driven through the orb's existing
state calls, so no caller changes. Mouth follows the reply audio level; reduced motion gets
stills; a failed or missing WebGL context falls back to today's orb. Small orbs elsewhere (nav,
grid) use a still.

**Budgets (phone).** At most 6 draws, 15k triangles, 2 programs, 4 texture units, 250 KB extra
download beyond the shared three.js file, 30 fps idle, paused when hidden or covered. three.js
loads after the greeting so open-to-greeting time does not change. Measured and reported.

## Piece 5: Dress your own Argyle

Each person chooses colours, material, eyes, and accessories (hats, glasses, scarves) on the same
rig, with live preview and thumbnails. All free, nothing earned. It is saved per person beside
Argyle's speaking style and is separate from family avatars. Your Argyle shows on your phone;
the wall panel and shared screens show the household's. Argyle can change it when asked.

## Checks

Piece 1 to 3: own tests per change, a test that executes each path, live ask set before and after,
phone pictures at 390 and 360, light and dark, demo data. Live runs after landing need the
owner to deploy the new version. Piece 4 and 5: the budgets above, pictures and clips.

## Split

Codex: server reads, tools, validation, live runner. Gemini: cards, character, editor. Claude:
contracts, design, review of the looks. Reviews go to a different maker than the builder.
