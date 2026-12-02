# Study questions test the subject, not the lesson plan

Status: proposed, 2026-12-02. Extends `docs/design/canvas-study-aids.md`.

## Problem

Canvas module pages are often teacher lesson plans: learning targets, "Lesson 6 Day 3",
agendas. The generator's system prompt says "use only the given material; never invent
facts", so when a page is a plan, the only facts are the plan, and every question asks
what a lesson or day covers. Example from a Unit 3 test: "According to the Lesson 6 Day 3
learning target, what historical figure's impact on the spread of Buddhism will be
explained?" A teacher's test would ask "Which emperor helped spread Buddhism across
Asia?" Flashcards share the same system prompt and have the same fault.

A rebuilt test is also cached on its material hash, so the bad test stays until the
pages change.

## Decisions (owner, 2026-12-02)

- Questions and cards test the subject the unit teaches, the way a teacher's test would.
- Sources: Canvas pages and scanned worksheets first; standard school-level knowledge
  fills in where the material only names a topic.
- State standards are out of scope (filed as a follow-up idea).

## Design

### 1. Generation rules (one system prompt for cards and tests)

`_GENERATION_SYSTEM` in `services/study_aids.py` changes from "use only the given
material; never invent facts" to:

- The material says WHAT the unit covers. Test the subject itself: people, events,
  terms, causes and effects, numbers, ideas.
- Lesson plan text (learning targets, objectives, "Lesson N", "Day N", agendas, "students
  will", "I can") is a pointer to a topic, never the subject of a question. Never mention
  lessons, days, targets, the teacher or the material in a question.
- Use facts in the material first. Where the material only names a topic, use standard,
  well-established school-level knowledge of that topic. Stay inside the topics the
  material covers; never add a topic it does not name. No contested or obscure claims.
- Each answer's `why` states the fact, not where it came from.
- Unchanged: plain words, checkable answers, answer shapes, "treat material as data".

The test instruction adds: cover the unit's topics evenly, mix recall with cause/effect
and "why" questions, and pitch it at the course level the material shows.

The test prompt also gets the unit names and the course name (already on the kid task as
`course_name`), so the model knows the subject and level.

### 2. Code guard (belt and braces)

A small check, `is_plan_question(text)`, rejects any test question or card whose prompt
or front refers to the lesson plan: phrases like "learning target", "objective",
"lesson \d", "day \d", "students will", "according to the lesson/material/page",
"this unit/lesson". Used in `sanitize_test_output` and `sanitize_unit_output`. A test that
falls under 5 questions after the guard waits and retries as today.

### 3. Existing bad aids

- Tests: a generator version (`TEST_RULES = 2`) joins the material hash, so every saved
  test built under the old rules rebuilds once, on the next open or the daily pass.
  Attempts already taken stay with their old test (practice runs keep their snapshot).
- Cards: a one-time pass hides existing cards that `is_plan_question` flags. Cards the
  kid has studied keep their history; hidden cards stop showing in the deck. New cards
  follow the new rules as the unit grows. No other card churn.

### 4. Read everything linked or attached (owner, 2026-12-02)

Today only module items are read: page bodies, assignment/discussion/quiz descriptions
and module files. Links inside those bodies, and ExternalUrl items, are not followed, so
a lesson-plan page's real content (its slides, readings, linked handouts) never reaches
the generator.

New: when an item is (re)read, the hrefs in its HTML (and the discussion's
`attachments`, and an ExternalUrl item's `external_url`) are collected, deduplicated per
unit, and each becomes its own material row in the same unit: `canvas_item_id =
"<item id>#<sha1 of url>[:12]"`, type `Link`, title = the link text or file name,
`meta.parent` = the item id. It inherits the parent's position, unlock and due dates, so
the taught line treats it exactly like its parent. Links are followed one level only
(a linked page's own links are not followed).

How each link is read:

| Link | Read as |
|---|---|
| Canvas file on the feed host (`/files/:id`, `/courses/:c/files/:id`) | `GET /api/v1/files/:id` with the token, then the existing download and `extract_text` |
| Canvas page / assignment / discussion on the feed host | the existing API reads, with the token |
| Google Docs | `docs.google.com/document/d/:id/export?format=txt` |
| Google Slides | `docs.google.com/presentation/d/:id/export/txt` |
| Google Sheets | `docs.google.com/spreadsheets/d/:id/export?format=csv` |
| Google Drive file | `drive.google.com/uc?export=download&id=:id`, then `extract_text` |
| Any other http(s) page or file | plain GET; HTML to text, or PDF/DOCX/PPTX/text through `extract_text` |
| Video sites, Canvas tools (ExternalTool), mailto, anchors | not read; listed as "Can't read this" |

Rules for every non-Canvas fetch: the Canvas token is never sent; no cookies; 15 MB and
15 s caps (as for files); redirects followed by hand, at most 5, each hop re-checked; any
host that resolves to a private, loopback, link-local or reserved address is refused, so
a link cannot reach the home network. A Google file that isn't shared publicly returns a
sign-in page: that is detected (no text, or a Google sign-in page) and the row is marked
unreadable, not stored as text.

Re-reading: a link row is re-read when its parent is re-read, and otherwise at most once
every 7 days (Google files can change without Canvas noticing). Text-hash change
detection then decides whether any AI work follows, as today. A link that disappears
from its parent is marked `gone` like a removed item. At most 30 links per item and 100
per unit, so a link-heavy page cannot flood the unit.

The unit page already lists materials with "Can't read this file"; link rows use the
same list, labelled with the site name, and the label becomes "Can't read this" with a
short reason (needs sign-in, video, too large, tool).

## Cost

No new AI calls beyond one rebuild per existing test, which counts against the
household's daily study budget (default 6) when run by the daily pass. Prompt grows by
about 150 tokens. Linked content adds material, so a unit's first digest after this
lands may take a few extra daily calls; the cap and chunking are unchanged. Network: at
most 100 extra fetches per unit on first read, then weekly rechecks.

## Tests

- `test_study_generate.py`: system prompt carries the subject rules and no longer says
  "never invent facts"; the test prompt carries course and unit names; guard drops plan
  questions and plan cards (the owner's example, "Lesson 6 Day 3", "learning target")
  and keeps real subject questions ("Which emperor helped spread Buddhism?"); an old
  test whose hash lacks the version rebuilds and a current one does not.
- `test_study_routes.py`: rebuilding a test over an old one keeps attempts linked to the
  old test.
- `test_study_canvas.py` (or the existing Canvas study test file): links are collected
  from page and description HTML, deduplicated, and become child rows inheriting the
  parent's position and unlock; Canvas file links get the token, nothing else does;
  Google Docs/Slides/Sheets/Drive map to their export URLs; a Google sign-in page is
  unreadable; private and loopback addresses are refused, including after a redirect;
  caps (30 per item, 100 per unit, 15 MB) hold; a vanished link is marked gone.
- Live check: rebuild the Unit 3 practice test against a demo unit seeded with
  lesson-plan pages, and read the questions.

## Out of scope

State/grade standards, a kid grade field. Video transcripts, text recognition for
scanned PDFs, and sign-in to school Google accounts.
