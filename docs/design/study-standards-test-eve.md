# Study aids: test-eve check, grade standards, graded tests

Builds on `canvas-study-aids.md`, `study-questions-test-the-subject.md`,
`study-cards-rebuild.md` and `study-full-coverage.md`. Their locked rules stay:
aids test the subject, material first, nothing outside the unit's topics,
answers checked by code or the AI grader, no streaks, cards never churn.

## Pieces

1. **Test-eve check.** Parents see, in their evening brief, how ready each kid
   is for an upcoming test, and can send the kid a short review in one tap.
2. **Grade standards.** Each kid has a grade and each class can carry its
   state standards. Aids are pitched at the grade, units show the standards they
   cover, and thin units are filled from the matching standards.
3. **Graded test feeds practice.** Not approved by this design. It depends on
   what the school's Canvas actually shows for a graded test (score only, quiz
   question results, rubric, comments or the marked paper). It gets its own
   short design once that is checked.

Each piece lands on its own.

## Piece 1: test-eve check

### Settings (household, School page, Study section)

| Key | Default | Range | Meaning |
|---|---|---|---|
| `study_eve_days_before` | 1 | 1 to 7 | The check starts this many evenings before a test and repeats each evening until the test. 1 = the evening before only. |
| `study_review_questions` | 5 | 3 to 15 | Questions in a short review. |

Registered in `settings_registry.py` (section `kids`, page `school`, anchor
`study`), edited on the School page beside the daily AI calls setting.

### The line

`study_aids.test_eve_rows(today, days_before)` returns one row per kid test
(a kid task the study code treats as a test) due within the window. One
builder, shared by the brief, the Argyle tool and the School page.

Row fields: member, task id, course, test title, due date, days away, linked
unit ids, `practice` (attempt count, best and last `right/total` with day),
`cards` (Known/Learning/Not started across linked units), `shaky` (up to 3
topic names), `ready` (`no_aids` | `no_practice` | `shaky` | `solid`).

**Shaky topics.** A point is shaky when its latest checked answer, from a
practice question or its cards, was wrong, or its cards are still Learning
after being reviewed. Topics are ranked by shaky point count; ties go to the
topic with the most recent miss. A later right answer clears a miss.
`solid` = at least one practice attempt and no shaky points.

Text, one line per test, no names beyond the kid's first name:

- `Sam · Clouds quiz (Science) Thu: practice 11/14 (Tue), shaky on cell walls, photosynthesis`
- `Sam · Clouds quiz (Science) Thu: no practice yet, 12 of 40 cards known`
- `Sam · Clouds quiz (Science) Thu: ready, practice 14/14 (Wed)`
- `Sam · Clouds quiz (Science) Thu: no study aids linked` (with "Pick unit" on the card)

### Where it shows

- **Parent evening brief.** `family_digest.build_household_briefing` gains a
  `study` block; `main._send_tomorrow_digests` appends the lines under a
  "Tests coming up" heading and attaches a chat card with one **Send short
  review** button per test (and **Pick unit** where unlinked). Silent when no
  test is in the window. Parents and adults who can see that kid only.
- **School page (parents).** The same rows at the top of the kid's School tab,
  with the same buttons, so nothing depends on the chat.
- **Argyle.** `study_test_eve` (read) and `send_short_review` tools, both
  voice-private, both using the shared builder and the shared send.

### Short review

`study_aids.short_review(task_id, member_id, n, sent_by)` draws `n` questions
in code, no AI call: shaky points first (topics in turn), then unseen, then
oldest seen, from the linked units' taught pool. Stored as a draw test row with
`kind='review'` and `sent_by`. If the pool is empty it says so and offers
New practice test instead; it never starts an AI build from the brief.

The kid gets it as a My Day row ("Short review: Clouds quiz, 5 questions") and an
Argyle DM line, outside kid quiet hours (queued to the morning otherwise). It
opens in the existing test player; results count as a practice attempt.
The kid can also start one themselves: **Short review** beside New practice
test on the test's Study page. Sending again replaces an unopened review
without attempts or pending answers,
regardless of its build day. Opened reviews are retained; My Day shows only
the newest unattempted review for each test until its due date has passed.

### Tests first

- `test_study_test_eve.py`: window edges for 1 and 7 days, shaky ranking and
  clearing, each `ready` state, line text, short review draw order and size,
  empty pool, replace-unstarted, quiet hours deferral, visibility (helpers and
  other families see nothing).
- Brief: a TestClient-free run of `_send_tomorrow_digests` with a fake DM
  sink, checking lines and card buttons.
- Routes: `POST /api/study/tests/{task_id}/short-review`, settings round trip,
  auth tier rules in `services/auth.py`.
- Demo shot `study-test-eve` (brief card + School rows) with invented data.

### Cost

No AI calls. One query per kid with tests in the window; the brief already
runs once an evening.

## Piece 2: grade standards

### Grade, state, subject

- **Grade** per kid: `members.school_grade` (`K`, `1` to `12`) and
  `school_grade_year` (the school year it was set for). It moves up one at the
  school-year start from the school settings; a parent can correct it on the
  kid's profile and on the School page. Unset = behave as today.
- **State** once per household: setting `school_state` (US state, two letters).
- **Subject** per class: `school_classes.subject`, guessed from the class name
  (`Science 7` -> Science) and editable on the class.

Every outline and generation prompt gains one context line when known:
"Student: grade 7, Tennessee. Subject: Science." The system rule adds: pitch
vocabulary and difficulty at that grade; still test only the unit's topics.
No forced rebuild: new material uses it, and the existing Rebuild cards button
applies it to a unit on demand.

### Where standards come from

Per class, a `standards` source, chosen in this order:

1. **Lookup (when a key is set).** Setting `standards_api_key` (write-only,
   never returned by any API, like the Canvas token). `services/standards.py`
   calls the Common Standards Project API: the state's jurisdiction, then
   standard sets whose education levels include the kid's grade and whose
   subject matches the class. One match is used; several are offered as a
   pick on the class ("Tennessee · Science · Grade 7"). Requests go only to
   the API host, over https.
2. **Link from a parent.** No key, no match, or the parent prefers it: the
   class shows **Add standards link**. One link per class is enough even when
   it covers a whole grade's subject. It is read with the existing material
   reader (PDF, Word, web page), then split into standards (code, text,
   topic) by AI in 12,000-character chunks, foreground, on save.
3. Neither: grade and subject still shape the prompts.

Stored per class: `standards_source` (`api:<set id>` or `link:<url>`),
`standards` list (`code`, `text`, `topic`), `standards_read_at`. Refreshed
when the grade changes or the parent taps Refresh; never daily.

### Use in units

- **Matching.** After a unit's outline, one AI call picks the standards its
  topics address (codes only, validated against the class list). Stored on
  the unit as `standards`; the unit page shows "Standards: 7.LS1.1, 7.LS1.2"
  with each code's text on tap. A parent can remove a match; a removed code
  stays removed.
- **Thin material.** A unit is thin when its taught material has under 8
  points or under 1,500 readable characters. Then the outline adds points
  from the matched standards' text, marked `source='standard'`, inside those
  standards only. They are built against like any point (bullet, cards,
  questions) and shown with a small "from the standard" tag on the sheet.
  When real material later covers the same idea, the material point wins and
  the standard point retires (existing retire path, cards hidden not deleted).
- **Budget.** Matching is 1 automatic call per unit, inside the daily
  allowance, soonest test first. Thin-unit points ride the existing outline
  and generation calls.

### Tests first

- `test_study_standards.py`: grade roll at year start (and not twice),
  subject guess, prompt context line present only when known, API client
  against a fake server (jurisdiction, set filter by grade and subject, one
  vs several matches, refusal, wrong host refused), key never in any
  response, link split with a fake model, matching validation (unknown codes
  dropped), removed match stays removed, thin rule edges, standard point
  retired by a material point, no change for a kid with no grade.
- Demo shot `study-standards` (class standards card + unit standards line).

## Out of scope

Graded tests (piece 3, after the Canvas check), the wall panel, standards
outside the US, per-kid overrides of the two piece-1 settings.
