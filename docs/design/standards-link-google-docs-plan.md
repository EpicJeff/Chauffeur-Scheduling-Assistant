# Plan: standards link reads Google Docs

Design: `standards-link-google-docs.md`. One task, maker Codex; review by Gemini.

## Task 1: shared export rewrite, tab, whole-document read, grade scope

Files: `chauffeur/services/study_canvas.py`, `chauffeur/services/standards.py`,
`chauffeur/tests/test_study_canvas.py`, `chauffeur/tests/test_study_standards.py`.

Interfaces:
- `study_canvas.public_export(url) -> tuple[str, str, bool]` returns
  `(fetch_url, name, export)`. Moved verbatim from `read_link` (Docs `document`,
  `presentation`, `spreadsheets`, `/u/<n>/` forms; Drive `file/d/` and
  `open?id=`). New: for `document` only, a `tab` query value matching
  `^t\.[A-Za-z0-9_-]{1,64}$` is appended as `&tab=<value>`; anything else is
  dropped. Non-Google URLs return `(url, last path segment unquoted, False)`.
- `study_canvas.export_refused(content, mime, final_url, export) -> bool`: the
  existing sign-in test from `read_link` (accounts.google.com final host, or an
  export whose body is HTML by MIME or by `<!doctype html`/`<html` prefix).
  `read_link` uses both helpers; behaviour unchanged apart from the tab.
- `standards.read_standards_link`: fetch `public_export(url)[0]`; if
  `export_refused(...)` → `_failure(class_id, 'refused')`. Text cap
  `MAX_LINK_CHARS = 240000`, chunk `LINK_CHUNK = 12000`, chunks run through a
  `ThreadPoolExecutor(max_workers=4)` (each task under
  `contextvars.copy_context().run`), results kept in chunk order; any error,
  deferred or no_key reply fails the whole read with nothing saved (as today).
  Source stays `'link:' + <url as pasted>`.
- Split payload: `{'text': chunk}` plus `'grade': 'K'|'1'..'12'` when
  `current_grade(member)` is set. `SPLIT_SYSTEM` gains: when a grade is given
  and the text covers several grades, keep only that grade's standards.

Tests first: see the brief.
