# Study questions test the subject (summary)

Full design: `docs/design/study-questions-test-the-subject.md`.

**Cause.** Canvas pages are often lesson plans. The generator was told "use only the
material, never invent facts", so questions asked what Lesson 6 Day 3 covers. Flashcards
share the same rules. The real content usually sits in linked slides and readings, which
are never read today. Old tests stay cached until pages change.

**1. Questions test the subject.** Tests and cards ask about people, events, terms,
causes and numbers. Lesson plan text (targets, Lesson N, Day N, "students will") only
points to a topic and never appears in a question. Facts come from Canvas material and
worksheets first, then standard school-level knowledge where a page only names a topic.
Nothing outside the unit's topics, nothing obscure. The test also gets the course and
unit names, covers topics evenly and mixes recall with cause and effect. A code check
drops any question or card that still mentions lessons, days, targets or "the material".

**2. Read everything linked or attached.** Links inside pages and assignments, discussion
attachments and module web links each become material in the same unit, taught on the
same day as the page that links them:
- Canvas files and pages: read through Canvas as today.
- Google Docs, Slides, Sheets, Drive files: public text export; files not shared publicly
  show "Can't read this: needs sign-in".
- Other web pages, PDFs, Word, PowerPoint: read as text.
- Videos and Canvas tools: listed as not read.

Safety: the Canvas token goes only to Canvas; links can never reach the home network;
15 MB and 15 s limits; one level of links; at most 30 links per item, 100 per unit; links
rechecked weekly.

**3. Existing aids.** Every existing test rebuilds once under the new rules. Existing
plan-style cards are hidden once; study history is kept.

**Cost.** One rebuild per test and a few extra digest calls as linked content arrives,
all within the daily AI budget.

**Checks.** Unit tests for the rules, the check, link reading and safety, and the
rebuild; then a demo unit of lesson-plan pages with linked slides, with the rebuilt
questions read and shown.

**Later (filed as an idea).** State grade and subject standards.
