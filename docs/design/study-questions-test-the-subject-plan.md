# Plan: study questions test the subject

Design: `docs/design/study-questions-test-the-subject.md` (approved 2026-12-02).

The two tasks touch separate files and share one seam: link material rows
(`type='Link'`, `meta.parent`, `meta.unread_reason`). They run one after the other.

## Task 1: read everything linked or attached (Codex)

Files: `chauffeur/services/study_canvas.py`, `chauffeur/static/pwa_study.js` (unreadable
label), `chauffeur/tests/test_study_canvas.py`, the material-list API in `chauffeur/main.py`
only if it does not already return `meta`.

- `_item_text` also returns the links found in the item's raw HTML (page body,
  description, discussion message), the discussion's `attachments`, and an ExternalUrl
  item's `external_url`.
- New `collect_links(html) -> list[(url, label)]`: hrefs only, http(s), fragments and
  mailto dropped, absolute against the feed base, deduplicated, at most 30.
- New `read_link(base, token, course_id, url) -> (text, size, reason)`: Canvas file and
  Canvas page/assignment/discussion URLs on the feed host through the existing API reads
  with the token; Google Docs, Slides, Sheets and Drive through their export URLs; other
  http(s) through a guarded fetch; video sites (YouTube, Vimeo, etc.) and ExternalTool
  get reason `video` / `tool` without a fetch.
- Guarded fetch `_fetch_public(url)`: no token, no cookies, a fresh header set; manual
  redirects (at most 5), each hop re-checked; refuse any host that resolves to a
  non-global address (`ipaddress.ip_address(...).is_global` on every `getaddrinfo`
  result); 15 MB streamed cap, 15 s timeout; HTML to text via `web.html_to_text`, other
  types via `extract_text`. A redirect to `accounts.google.com` or an HTML reply from a
  Google export URL means reason `sign-in`.
- In `read_course`: each link becomes a material via `upsert_canvas_material` with
  `canvas_item_id = f'{item_id}#{sha1(url)[:12]}'`, `type='Link'`, title from link text
  or file name (fallback: host), the parent's `position` and the parent's `unlock_at`,
  `due_at`, `completed`, `module_position`, `drip`; `meta.parent`, `meta.url`,
  `meta.read_at`, `meta.unread_reason`. A link row is re-read when its parent is re-read
  or when `read_at` is 7 days old. Link rows of a parent that is not re-read stay
  `seen`; a link that left its parent is marked `gone`. At most 100 link rows per unit
  per read.
- `pwa_study.js`: the unreadable badge reads "Can't read this" plus a short reason
  (needs sign-in, video, tool, too large) when `meta.unread_reason` is set.

## Task 2: questions test the subject (Gemini)

Files: `chauffeur/services/study_aids.py`, `chauffeur/tests/test_study_generate.py`,
`chauffeur/tests/test_study_aids.py`.

- Rewrite `_GENERATION_SYSTEM` per design section 1.
- Test instruction: cover topics evenly, mix recall with cause and effect, pitch at the
  course level; prompt adds `course` (the task's course display name) and `units`
  (unit names).
- `is_plan_question(text) -> bool` and its use in both sanitizers.
- `TEST_RULES = 2` folded into the test's material hash.
- One-time hide of plan-style cards, run from `run_daily` behind an app-state marker
  `study_plan_cards_v2`.

## Then

Reviews by the other maker, a live check with a demo unit of lesson-plan pages and
linked slides, capabilities entry, version bump, land.
