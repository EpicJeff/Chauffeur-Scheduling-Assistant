# Study aids from Canvas modules and scanned worksheets

Status: DESIGN, awaiting owner approval (2026-12-01).
Short version for approval: `canvas-study-aids-summary.md`.

## Goal

Give each child a study sheet, flashcards and a practice test for every unit
they are studying. The aids start as soon as the unit's material shows up and
grow with it, so studying is spread over the two or three weeks of a unit
instead of crammed into the last few days. Material comes from two places:
the course modules in Canvas, and worksheets the family scans, because Canvas
does not hold all of the work.

## Principles (locked with the owner, 2026-12-01)

1. **Aids belong to the unit, not the test.** A unit is a Canvas module, or a
   unit the family makes by hand for a class without modules. A test links to
   one or more units.
2. **Grow, don't churn.** New material adds new cards and new sheet sections.
   Existing cards and sections keep their ids, wording and order, so the deck
   never reshuffles under the child.
3. **Teachers differ.** Some release a unit bit by bit and some open it all at
   once. A per-unit "taught up to here" line handles both. Material past the
   line sits in a folded **Coming up** section and is not mixed into today's
   cards. With no signal at all, everything counts as taught and the child
   skips what they haven't seen.
4. **Answers are checked, never self-reported.** Every card and question
   carries its correct answer and how to check it. The child answers, and
   Chauffeur decides right or wrong: in code where the answer is cut and
   dried, and with an AI grader where judgment is needed. The child never
   marks their own answer. (Owner, 2026-12-01.)
5. **Cards come back on a schedule, and progress shows.** Each checked
   answer moves the card for spaced repetition. The owner's ruling: this is
   study progress, not a grade. The child and their parents see the same
   progress bar for each unit: **Known** (box 3 and up), **Learning** (boxes
   1 and 2) and **Not started**. There are no streaks, no points, and nothing
   leaves the family.
6. **Practice tests are checked and kept as progress.** Each attempt keeps
   its date, its right count and the questions missed. The child and parents
   see "Last practice: 11 of 14, Tuesday". Missed questions can be retried
   on their own.
7. **Canvas stays read-only and on its own host.** This uses the same
   write-only token the family already pasted for class names.
8. **Honest about gaps.** An item we cannot read (a video, a Google Slides
   link, a locked quiz) is listed by name as "not read". A unit waiting on the
   AI allowance says "updating, next try at …"; nothing is invented to fill
   the space.

## Material

### From Canvas (daily, with the hourly feed sync, at most every 20 h per course)

For each child's `tasks` feed that has a Canvas token, and each course that
is current (it has an open item on the child's list, or an item due in the
last 21 days):

- `GET /api/v1/courses/:id/modules?include[]=items&include[]=content_details&per_page=50`
  as the student. This returns the modules the child can see, in teacher
  order, with each item's position, type, `content_id`, `unlock_at`, due date
  and the student's `completion_requirement.completed`.
- Text is read for these item types:
  - **Page:** `GET /courses/:id/pages/:url`, the body HTML converted to plain text.
  - **Assignment / Discussion:** the description, as plain text.
  - **Quiz:** the description only. Quiz questions are never fetched.
  - **File:** `GET /files/:id` gives the size, type and a signed download URL.
    - PDF: text through `pypdfium2`, which is already a dependency (40 pages at most).
    - DOCX and PPTX: text from their XML using the standard library.
    - Plain text: read as is.
    - Files over 15 MB are skipped.
  - **ExternalUrl, ExternalTool, SubHeader:** the title only, listed as not read.
- **Change detection.** An item is re-read only when Canvas's `updated_at` or
  its size changes. Text is stored with a hash, and an item whose text is
  unchanged produces no AI work.
- **Security.** Unchanged in spirit. The token goes only to the feed's own
  https host. Pagination stops at any other host. A file's signed download
  URL may redirect to Canvas's file storage host; that request is sent
  **without** the token (requests drops `Authorization` on a cross-host
  redirect, and we also download with a fresh header set to be sure). Only
  GET is used. The `canvas_courses.py` docstring and the capabilities entry
  are updated to list the new endpoints.

### From scans

- **Add worksheet** sits in School on the unit page, the class, and a test's
  detail sheet. One worksheet is 1 to 6 photos.
- One `vision` pool call per worksheet (foreground: someone is waiting),
  following the planner photo path:
  - **In:** the printed content, as readable text.
  - **Kept separate:** the child's own handwritten answers, labelled
    `student wrote:`. They are context only and never marked right or wrong.
  - **Out:** a short title.
- A review screen shows the text. The child or a parent can fix it, then
  saves. Photos are not kept: they are dropped once the text is saved.
- The scan is filed under a class. It goes to the unit of that class's next
  test by default, or the newest unit if no test is known, and the person can
  pick another unit. A scan counts as taught and moves the line forward.
- A scan can be renamed, moved to another unit, or deleted. Deleting it hides
  the cards and sections it produced.

## The taught line

Each unit has an ordered material list: Canvas items by module position,
with scans placed after the last taught item at the time they were added.
The automatic line sits after the furthest item that any of these signals
reach:

- the item is unlocked (`unlock_at` in the past) and the module is drip-fed
  (its items unlock on different dates);
- the item's due date has passed;
- Canvas marks the student's completion requirement as completed;
- the item is a scan.

If the module opened all at once and none of these signals exist,
everything counts as taught.

The child or a parent can move the line by hand ("We've covered up to
here"). A hand line wins, and the automatic line may only move it forward.

## The aids

The study pack is stored per unit:

- **Study sheet:** sections, each `{id, heading, bullets[], material_ids[],
  added_on}`, about one per material item or close group. Sections past the
  line fold into Coming up.
- **Flashcards:** `{id, front, answer, material_id, added_on, hidden}`, 3 to
  8 per material item and 120 per unit at most. The child types (or picks)
  the answer, then sees whether it was right, the correct answer, and a
  one-line why. The child can hide a card ("skip this one"); a hidden card
  never comes back through regeneration.
- **Practice test:** one per linked test task. 10 to 15 questions, mixing
  multiple choice, typed answers and worksheet-style items, built only from
  taught material. Each question has its answer, an explanation and the
  material it came from. Each answer is checked as it is given. At the end,
  the result and the missed questions are saved as the attempt.

### The answer shape (every card and question)

```
answer: {
  kind: "choice" | "term" | "number" | "short" | "explain",
  correct: "...",                  # the canonical answer, shown after
  accept: ["...", ...],            # other right forms (synonyms, symbols, spellings)
  choices: [...], correct_index,   # choice only
  value, tolerance, unit,          # number only (unit optional)
  key_points: ["...", ...],        # short/explain: what a right answer must contain
  why: "..."                       # one line, shown after checking
}
```

The sanitizer rejects an item with no checkable answer. For example, an
`explain` answer with no key points is dropped rather than shown.

### Checking

1. **In code, instantly:**
   - **choice:** by index.
   - **number:** parsed, within tolerance. A unit is compared when one is
     given; "5 kg" and "5000 g" are both right.
   - **term:** matched after trimming case, spacing, punctuation and
     articles, or matched to `accept`, or within a small spelling distance
     (one edit for 5 to 8 letters, two for longer words; never on numbers or
     symbols).
   - **short:** right when it matches `correct` or `accept` this way.
2. **AI grader, only when code can't decide:** a `short` answer that doesn't
   match, and every `explain` answer.
   - **One call per answer:** the question, the correct answer, the key
     points, and the child's answer go in. Out comes `{right: bool,
     missing: [...], note}`, plus one line of feedback shown to the child.
   - **Pool and budget:** the cheap pool (Gemma first, then Flash Lite),
     foreground. These are the household's high-allowance models (Gemma
     1,000 a day), so the Flash budget for building aids is not touched.
   - **Wait:** "Checking…" for about 1 to 3 seconds.
   - **Grader down or out of allowance:** the answer is held as **Not
     checked yet**. It does not move the card, and it is retried the next
     time the deck opens. The child is never asked to grade themselves.
3. **Spelling:** a spelling slip on a `term` is right but noted ("right,
   spelled *photosynthesis*"). It is wrong when the item marks spelling as
   part of the answer (`exact_spelling: true`, used for vocabulary and
   spelling units).

**Updates.** Once a day per unit that has new or changed taught-or-coming
material, one AI call (`study_unit` workflow):

- **In:** the unit's existing sections and card fronts, so it does not repeat
  them, plus the new material text.
- **Out:** sections and cards for the new material only.

Changed material replaces only its own sections and cards, keeping the ids
where the content still matches. Each call reads at most 30,000 characters
of new text; the rest waits for the next day, oldest first.

**Practice test timing.** Built 7 days before the test, or at once if the
test arrives sooner, or when someone taps **Make practice test**. Rebuilt at
most once a day when taught material changes after it was built.

**AI budget.** The work runs as background calls in the existing admission
ledger: one attempt each, and a provider failure pauses it. A new setting,
`study_daily_calls` (default 6), caps automatic study calls per day across
the household. When the cap or the shared background allowance is reached,
the unit waits and says so. Tapped actions (scan reading, Make practice
test, **Update now**) are foreground and count against the per-model
allowance. Expected load for two children with about six classes: 2 to 6
automatic calls on a day when teachers post, and none on quiet days.

**Hand edits.** In the first build a card can be hidden but not edited.
Editing is a follow-up if it's wanted.

## Linking tests to units

- A test task's `url` gives the Canvas assignment or quiz id. The unit is the
  module holding an item with that `content_id`.
- No match (a paper test, a test posted as a calendar event): the test sheet
  asks "Which unit is this test on?" and lets the person pick one or more
  units of that class. A pick by hand sticks.
- A unit made by hand (a class without modules) is a name plus scans; it
  works the same way.

## Spaced repetition

- Per child and card: a Leitner box (1 to 5) and the next due day. A wrong
  answer sends the card to box 1 (tomorrow). A right answer moves it up a
  box (1, 2, 4, 7 and 14 days). A practice test question that is missed
  puts the cards from the same material back to box 1.
- **Today's cards** = due cards from taught material across every current
  unit, capped at 30, with units whose test is soonest first. A unit's own
  deck can also be run in full at any time.
- **Progress for each unit:** a bar showing Known, Learning and Not started
  counts out of the unit's taught cards, for example "Known 22 · Learning 8 ·
  Not started 18". Coming-up cards are not counted. The child and their
  parents see the same bar, on the unit page and the class's Units list.
- **Household briefing:** stays clear of progress; it only says when a test
  is coming.
- Removing a unit, or a child's Canvas token, deletes that unit's review rows.

## Surfaces

- **PWA School (phone):**
  - **Class row:** gains **Units**.
  - **Unit page:**
    - top line: test date and taught line;
    - Study sheet, Flashcards (with today's due count), Coming up (folded);
    - Materials (Canvas items marked read / not read, scans);
    - Add worksheet and Update now.
  - **Test detail sheet:** **Study**, which opens the linked unit and its
    practice test, plus "Which unit is this test on?" when unlinked.
  - **My Day (child):** one "Cards to review: 12" row when cards are due.
- **Parents:** the same pages and progress bars for their children.
  Helpers see nothing (the same rule as kid tasks).
- **Kid evening digest:** at most one line, for example "📚 9 new flashcards
  in Biology Unit 3" or "📝 Practice test ready for Chapter 4 Quiz". Kid
  quiet hours apply.
- **Argyle tools (the hand path exists for each):**
  - `get_study_units`: units, taught line, counts;
  - `get_study_aids`: a unit's sheet and cards, or a practice test;
  - `make_practice_test`;
  - `set_taught_line`.
  
  Argyle does not take scans in this build.
- **Demo shots:** a unit page and a practice test, added to
  `tools/demo_capture.py` with invented data in `tools/demo_seed.py`.
- **Out of scope:** the wall panel, Google Classroom, editing cards, reading
  videos or Slides, and teacher-facing anything.

## Data (SQLite, through `services/storage.py`)

| Table | Key fields |
|---|---|
| `study_units` | id, member_id, class_key, canvas_course_id, canvas_module_id (null for hand-made), name, position, auto_line, hand_line, last_read, status_line |
| `study_materials` | id, unit_id, member_id, source (`canvas`/`scan`), canvas_item_id, type, title, position, text (≤ 60k chars), text_hash, readable, added_on, hidden |
| `study_sections` | id, unit_id, heading, bullets_json, material_ids_json, added_on |
| `study_cards` | id, unit_id, material_id, front, back, added_on, hidden |
| `study_reviews` | member_id, card_id, box, due_on, first_seen |
| `study_tests` | id, unit_ids_json, task_id, questions_json, built_on, material_hash |
| `study_attempts` | id, member_id, test_id, taken_at, right, total, missed_json, pending_json |
| `study_test_units` | task_id, unit_id, by_hand |

The new code goes in `services/study_canvas.py` (reading Canvas),
`services/study_scan.py` (worksheets) and `services/study_aids.py`
(generation, sanitising, scheduling, the taught line). The bounds live in a
`sanitize_*` function that every path goes through, in the same way as
`program_lessons.sanitize_script`.

## Testing

- **Canvas reading:** mocked HTTP covering paging, the host guard, no token
  on the file redirect, change detection, and per-type text extraction
  (fixture PDF, DOCX and PPTX).
- **Taught line:** drip-fed, all-at-once, completed requirements, a hand line
  that wins.
- **Generation:** a mocked pool. Ids stay stable across updates, hidden cards
  survive, the 30k character cap and deferral behave, the sanitizer
  rejects bad shapes.
- **Spaced repetition:** box moves, today's cap and ordering, the
  progress counts (Coming up excluded, hidden cards excluded).
- **Checking:** a table of answers for each kind: normalisation, spelling
  distance, exact spelling, number and unit conversion. Then the grader
  path: mocked pool right and wrong, "not checked yet" when the pool is down,
  and no call at all when code decides.
- **Routes:** TestClient for every route, and auth tiers: child own only,
  parent their children, helper refused.
- **Live:** a Chromium run of the unit page, a card flip and a practice test
  against demo data.

## Cost

- No new client dependency.
- The phone pages are plain DOM: one list per page and no canvas.
- Server: one daily read per current course, about 1 to 3 requests per
  module plus one per changed file.
- AI: as described in "AI budget" above.
- **Grading:** most answers are decided in code. Expect fewer than 30 grader
  calls a day per child, on the cheap pool.
