"""Checking a child's answer to a flashcard or practice-test question.

Design: docs/design/canvas-study-aids.md, "The answer shape" and "Checking".
Owner rule (2026-12-01): answers are CHECKED, never self-reported. Code
decides what is cut and dried; an AI grader decides only what code cannot;
when the grader is unavailable the answer is 'pending' ("not checked yet")
and never falls back to the child marking it.

Every door that stores an answer shape (generation, the practice-test
builder, any future hand edit) passes `sanitize_answer`; an item without a
checkable answer is dropped, never shown.

The answer shape:

    {"kind": "choice" | "term" | "number" | "short" | "explain",
     "correct": str,                 # canonical answer, shown after checking
     "accept": [str, ...],           # other right forms (<= MAX_ACCEPT)
     "choices": [str, ...],          # choice only, 2..MAX_CHOICES
     "correct_index": int,           # choice only
     "value": float, "tolerance": float, "unit": str | None,   # number only
     "key_points": [str, ...],       # short (optional) / explain (required)
     "exact_spelling": bool,         # term/short: spelling is the point
     "why": str}                     # one line shown after checking

A check result:

    {"status": "right" | "wrong" | "pending",
     "by": "code" | "grader" | None,
     "note": str | None,             # e.g. "right, spelled photosynthesis"
     "missing": [str, ...],          # grader: key points the answer lacked
     "correct": str, "why": str}     # echoed for the reveal
"""

KINDS = ('choice', 'term', 'number', 'short', 'explain')
MAX_ACCEPT = 8
MAX_CHOICES = 6
MAX_KEY_POINTS = 6
MAX_TEXT = 200          # correct / accept / choice / key point
MAX_WHY = 240
MAX_GIVEN = 1200        # the child's answer as sent to the grader


def sanitize_answer(raw) -> dict | None:
    """The bounded answer shape, or None when it is not checkable (unknown
    kind, choice without a valid index, number without a value, explain
    without key points, empty correct). Trims every string to its bound,
    drops empty accept/key-point entries, coerces exact_spelling to bool."""
    raise NotImplementedError


def normalize_text(s: str) -> str:
    """Lowercase, trim, collapse spaces, strip punctuation and leading
    articles (a, an, the)."""
    raise NotImplementedError


def check_local(answer: dict, given) -> dict:
    """Decide in code. Returns a check result whose status is 'right',
    'wrong', or 'undecided' (only for short/explain that code cannot
    settle). Never calls a model.

    choice: `given` is the picked index.
    number: parsed from text ("5", "5.0", "5 kg", "5000 g"); right within
      tolerance; a given unit is converted to the answer's unit when both
      are known (length, mass, volume, time, temperature); a unit that
      cannot be converted is wrong; no unit given is judged on the number.
    term: normalized match against correct + accept; else, unless
      exact_spelling, a spelling slip (edit distance 1 for 5-8 letters,
      2 for 9+, never for words under 5 letters or anything with digits)
      is right with note "right, spelled <correct>".
    short: as term when it matches; otherwise 'undecided'.
    explain: always 'undecided' unless the given text is empty (wrong)."""
    raise NotImplementedError


def grade(question: str, answer: dict, given: str, *, settings: dict = None) -> dict:
    """The AI grader for what check_local leaves undecided. One foreground
    call on the cheap pool (Gemma first, then Flash Lite):
    model_pools.call_pool_json('background', ..., background=False,
    workflow='study_grade', max_models=2). Returns a check result with by='grader'; on any failure,
    deferral or malformed reply returns status 'pending'."""
    raise NotImplementedError


def check(question: str, answer: dict, given, *, settings: dict = None) -> dict:
    """check_local, then grade() only when undecided."""
    raise NotImplementedError
