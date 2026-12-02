# Study aids from Canvas and scanned worksheets: summary for approval

Full design: `docs/design/canvas-study-aids.md`.

**What it does.** Each child gets a study sheet, flashcards and a practice
test for every unit they are studying. They start as soon as the material
shows up and grow with the unit, so studying is spread over the two or three
weeks of a unit instead of crammed at the end.

**Material.**
- **Canvas:** a daily read of each current course's modules, using the
  family's existing read-only token. We read pages, assignment text, and
  PDF, Word and PowerPoint files. Videos, Slides and quiz questions are
  listed as "not read".
- **Worksheets:** in School, tap **Add worksheet** and take 1 to 6 photos.
  One AI call turns them into text the child can fix. The photos are dropped
  afterwards, and the child's own answers are never marked.

**Growing, not churning.** Once a day, any unit with new material gets new
cards and sheet sections. Existing cards stay exactly as they are. A
**taught up to here** line follows the teacher's pace: what's unlocked,
what's been due, what Canvas shows as done, and what's been scanned. When a
whole module opens at once, material past the line folds into **Coming up**.
The child or a parent can move the line.

**Answers are checked, not self-reported.** Every card and question stores
its correct answer and how to check it:
- **Checked in code:** multiple choice, terms (small spelling slips
  forgiven, except in spelling units), and numbers with units.
- **AI grader:** short and explain answers are judged against the answer's
  key points, on the cheap Gemma/Lite pool.
- **Grader unavailable:** the answer waits as "not checked yet". The child
  never grades themselves.

**Tests.** A test links to its unit through its Canvas link. When there is
no link, the family picks the unit once. The practice test (10 to 15
questions, each with an explanation and its source) is built a week ahead or
on tap, and refreshed if new material lands. Each attempt is kept as
progress ("Last practice: 11 of 14, Tuesday"), and missed questions can be
retried.

**Flashcards on a schedule.** A checked answer sets when a card comes back
(1 to 14 days). The child gets one "Cards to review" row on My Day.
Each unit shows a progress bar to the child and their parents: **Known 22 ·
Learning 8 · Not started 18**. That's study progress, not a grade. There are
no streaks or points.

**Where.** PWA School has a Units list per class, a unit page, and a
**Study** button on test cards. The kid evening digest gets one line, and
kid quiet hours apply. Argyle can list units, open aids, make a practice
test and move the taught line. Helpers see nothing.

**AI budget.** Automatic study calls are capped at 6 a day for the household
(a setting) and go through the existing admission ledger. A unit waiting
for budget says when it will try next. Tapped actions are foreground.

**Not in this build:** the wall panel, Google Classroom, editing cards (they
can be hidden), and reading videos or Slides.
