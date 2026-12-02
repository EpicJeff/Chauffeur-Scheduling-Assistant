# Study aids cover everything; practice tests draw from a pool

Status: DESIGN, awaiting owner approval (2026-12-02).
Short version for approval: `study-full-coverage-summary.md`.
Builds on `canvas-study-aids.md`, `study-questions-test-the-subject.md` and
`study-cards-rebuild.md`. Their locked rules still hold: aids belong to the
unit, answers are checked and never self-graded, questions test the subject
and not the lesson plan, the taught line decides what is studied.

## Problem (v2.499.1028)

- Cards are capped at 3 to 8 per material item and 120 per unit, and the
  study sheet has one section of at most 12 bullets per item. A 30-page
  reading is read in full over several daily chunks but ends up as about 8
  cards. Nothing measures what was left out.
- A practice test is one fixed set of 10 to 15 questions per test, built from
  the first 30,000 characters of taught material. Later material in a big
  unit never appears, and every retake is the same test.

## Owner's rules (2026-12-02)

1. **A point list is the coverage map.** All of a unit's material is read in
   chunks, so nothing is cut off, and every point it covers is listed. The
   points are grouped under topics.
2. **The study sheet and flashcards are built against the list.** Every point
   gets at least one card and appears on the sheet. Code checks this, and
   missing points are filled in.
3. **Question pool.** At least one question per point, mixing recall with
   "why" questions. The pool grows as more of the unit is taught.
4. **Each practice test draws 10 to 15 questions from the pool.** The draw
   spreads across topics and favours questions the student hasn't seen or got
   wrong, so every retake is different.
5. **Each aid shows a short "Covers: ..." list,** so a gap is visible at a
   glance.

## The point list

A **point** is one self-contained fact or idea, stated in a full sentence
under 200 characters, for example "Chloroplasts turn light energy into
chemical energy stored in glucose." It belongs to a topic (a short heading)
and to the material item it came from.

- **Outline step** (`study_outline` workflow): one call reads up to 30,000
  characters of material. Long items continue at the next chunk, as the daily
  digest cursor does today. Out comes `{topics: [{name, points: [text]}]}` for
  that chunk. The prompt passes the unit's existing topic names, so new points
  join existing topics instead of creating near-copies.
- Points follow the subject rules: no lesson-plan points ("students will",
  "Lesson 3"). `is_plan_question` also screens points.
- **Changed material:** its points are outlined again. A point whose
  normalised text matches an old one keeps its id. Old points not returned are
  retired (hidden, not deleted), and their cards are hidden in the same way as
  a rebuild hides them today.
- Points from material past the taught line are listed too, in **Coming up**,
  as the sheet already does. Cards and questions on them are built but do not
  enter today's deck or a practice test until the line passes them.
- **Bounds:** at most 40 points per 30,000-character chunk and 600 per unit.
  The sanitizer drops empty or overlong points and duplicates.

## Building against the list

- **Build step** (`study_unit` workflow, reworked): the input is the
  uncovered points (id, topic and text), at most 40 per call. The points carry
  the facts, so raw material is not re-sent. The output is:
  - `bullets: [{point_id, text}]`;
  - `cards: [{point_id, front, answer}]`: 1 to 3 per point;
  - `questions: [{point_id, style: "recall"|"why", prompt, answer}]`: 1 to 2
    per point, with a "why" question wherever the point has a cause, reason or
    effect.

  Every answer uses the existing answer shape and checking.
- **Coverage check (code):** a point is covered when it has at least one sheet
  bullet, at least one visible card and at least one question.
  - Uncovered points go to the next build call, which asks for only the
    missing pieces.
  - A point still uncovered after two tries is marked **not covered** and
    shown that way.
- **The sheet:** one section per topic. Each bullet is tagged with its point
  ids. Sections fold into Coming up by the same rule as today.
- **Caps:** the fixed 8 cards per item and 120 per unit are replaced by the
  point rule: 1 to 3 cards per point, and at most 1,200 cards per unit.
  Today's cards stay capped at 30.
- **Order of work each day:** outline pending material first, then build
  uncovered points. Units whose test is soonest come first, as today.

## The question pool and the draw

- **The pool** holds a unit's questions, each tied to a point. It grows as
  more points are built and as the taught line moves.
- **Practice test = a draw done in code, with no AI call.**
  - The candidates are pool questions on taught, visible points in the test's
    linked units.
  - Size: 15 when the pool has 15 or more questions; otherwise all of them,
    and below 10 the test says the pool is still small.
  - **Spread:** take topics in turn, then points within a topic, so every
    topic gets a question before any topic gets a second.
  - **Favour**, within each pick: questions never seen by this student first;
    then ones the student got wrong last time; then the oldest seen. Ties are
    broken at random.
  - **Variety:** when the pool has more than 15 questions, a draw never
    repeats the previous draw's set.
- Each draw is saved as its own test row. Its questions are copied in, along
  with their pool ids. The answer, finish, pending-check and retry-missed
  routes keep working unchanged, and so does the attempt history.
- A new table records each student's last result per pool question (seen on,
  right or wrong). It is written when an attempt finishes.
- **New practice test** on the test sheet and the unit page draws a fresh set
  instantly.
  - When the pool is still empty, the tap runs one foreground build for the
    linked units, as **Make practice test** does today.
  - The automatic weekly practice-test build goes away: the pool is built by
    the daily unit work.
- **Missed questions** still put that point's cards back to box 1.

## "Covers" on each aid

- **Study sheet, Flashcards and each practice test** show one line, for
  example: "Covers: Cell parts, Photosynthesis, Respiration, 1 gap". Tapping
  it opens the topic list with a count of points per topic and any gap
  points named.
- **On a practice test,** the line lists the topics this draw touches.
- **Unit page:** a coverage line ("42 points, all covered" or "42 points, 3
  not covered yet").
- **Argyle:** `get_study_aids` returns the topics and coverage, and
  `make_practice_test` draws a new set. Both hand paths exist.

## AI budget

Coverage costs more calls when a unit first arrives. For a typical unit:

- 1 to 3 outline calls;
- 1 to 3 build calls;
- sometimes one more call to fill gaps.

Today's automatic cap is 6 calls a day for the household. At that rate, the
first pass over two children's classes takes more than a week.

**Approved by the owner (2026-12-02):**

- Raise the `study_daily_calls` default from 6 to 20.
- Remove the upper limit of 30. Any whole number from 0 up is allowed, and 0
  still turns automatic building off.
- The limit currently comes off in three places: the server clamp
  (`study_aids._daily_cap`), and the School page's load and save clamps, plus
  the input's `max`. The settings text drops "default 6".

Units whose test is soonest still go first, and quiet days use none. A
household that has set its own value keeps it. Tapped actions stay
foreground.

## Migration

- `CARD_RULES` goes to 3, so every unit rebuilds once through the existing
  rebuild path, now as outline then build.
- **Cards:** the build step gets the old card fronts for each point's
  material. A front kept word for word keeps its id and review progress.
  Cards that aren't kept are hidden, as they are today.
- **Old sections** are replaced when the unit's rebuild finishes.
- **Old practice tests and their attempts stay readable.** New attempts use
  draws. `TEST_RULES` retires.

## Data (SQLite through `services/storage.py`)

| Table | New / changed fields |
|---|---|
| `study_points` (new) | id, unit_id, material_id, topic, text, position, added_on, hidden, tries |
| `study_questions` (new) | id, unit_id, point_id, material_id, style, prompt, answer, added_on, hidden |
| `study_question_seen` (new) | member_id, question_id, seen_on, right |
| `study_cards` | + point_id |
| `study_sections` | + topic; bullets carry point_ids |
| `study_tests` | + draw (bool); questions carry pool_id, point_id |

## Testing

- **Outline:** chunked material leaves no tail unread; points are stable
  across a changed item; plan points are dropped; topic reuse; bounds.
- **Build and coverage:** every point gets a bullet, card and question with a
  mocked pool; gaps refill; "not covered" after two tries; kept fronts keep
  progress.
- **Draw:**
  - spread across topics;
  - unseen first, then wrong, then oldest;
  - no repeat of the previous set;
  - a small pool;
  - taught-only questions;
  - hidden points excluded.
- **Routes:** TestClient for New practice test, the coverage fields, and the
  existing answer, finish and retry flow on a draw. The auth tiers are
  unchanged.
- **Live:** a Chromium run of the unit page, a Covers list and two draws
  against demo data, shown before and after.
