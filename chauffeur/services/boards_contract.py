"""The presentation-board contract (spec docs/superpowers/specs/2026-11-27-presentation-boards-design.md,
version 2 from docs/superpowers/specs/2026-11-28-boards-search-first-design.md).

The server (services/boards.py) produces these shapes and the phone and admin
renderers (templates/components/board_sheet.html, renderBoardCard in
templates/app.html) consume them. tests/fixtures/board_view_v2.json is a sample
of every shape; tests/fixtures/board_view_v1.json is the slice-1 sample (the
*_V1 key sets), kept so renderers still draw a slice-1 view unchanged.
tests/test_board_contract.py holds both fixtures to these key sets,
and the server's own tests hold boards.view / boards.card / boards.row to them,
so a drift on either side fails a test both sides run.

Shapes
------
view (GET api/projects/<pid>/boards/<bid>, boards.view(board, viewer)):
    VIEW_KEYS; slots[] use SLOT_KEYS; options[] use OPTION_KEYS; option.items[]
    use ITEM_KEYS; item.facts[] use FACT_KEYS; price and total use MONEY_KEYS
    or are null; item.image is a relative path IMAGE_PATH or null; can uses
    CAN_KEYS (all false in slice 1: a control is drawn only when its flag is
    true); search_footers is a list of Google Search Suggestions HTML strings
    (one per round that has one, possibly empty), drawn only inside
    <iframe sandbox="allow-popups" srcdoc=...> (never allow-scripts).

Sources (version 2)
    fact.source and price.source: 'page' | 'search' | None (None = a slice-1
    board, drawn exactly as before). A 'search' fact or price is drawn with the
    suffix SEPARATOR + FROM_SEARCH ("Sizes 6 to 10 · from search").
    total.source: 'search' when any item price is from search, 'page' when all
    are from a page, None when any is None (slice 1). A 'search' total is drawn
    ABOUT_WORD + ' ' + price ("about $118").
    item.checked: 'page' (the page was read) | 'search' (it was not) | None.
    item.missing: display labels of the facts asked for and found nowhere,
    possibly empty; drawn as MISSING_PREFIX + ', '.join(missing) + '.' in the
    item's muted note row, only when non-empty. In a compare table a label
    another column shows and this item misses reads NOT_FOUND.
    item.check_note: null, or the finished line the server wrote with
    check_line(reason) ("Couldn't open the page (that store blocks automated
    readers). Shown from search."); drawn as text, verbatim, in the muted note
    row. When checked == 'search' and item.image is null, the photo slot shows
    the placeholder with the store's initial.
    A fact whose label is PHONE_LABEL is a tel: link only when its source is
    'page'; otherwise plain text with its tag.
card (ChatMessage.card, boards.card(board)): CARD_KEYS, kind == 'board';
    hero = up to 4 image paths from option 1, nulls dropped.
row (one entry of projects.rows, boards.row(board)): ROW_KEYS with
    kind == 'board', group == 'now', actions == [], sheet uses ROW_SHEET_KEYS
    with kind == 'board'.
mission_done card: gains DONE_CARD_BOARD_KEY, a list of DONE_BOARD_KEYS
    dicts (empty when the mission made no board).

summary_line
    options / compare: "{n options} {noun} · from {price}", or "{n} {noun}"
    when no complete price exists. "from about {price}" when that minimum is
    a total or price whose source is 'search' ("3 looks · from about $118"). "from" is the minimum complete option
    total (multi-slot) or the minimum item price (single slot, compare); it is
    omitted when those minimums span currencies.
    list: "{n items} {noun}", never a price.
    Price format: "$118" (USD, whole), "$118.50" (USD, cents), "118 EUR".
    The separator is " · " (U+00B7).

Opening a board on the phone or admin page:
    window.dispatchEvent(new CustomEvent(OPEN_EVENT, {detail: {projectId, boardId}}))
Deep link: "#board-<project_id>-<board_id>" (ids are lowercase hex, no dashes).
"""
import re

LAYOUTS = ('options', 'compare', 'list')
COMMITS = ('buy', 'book', 'contact', 'none')

VIEW_KEYS_V1 = frozenset({
    'id', 'project_id', 'title', 'ask', 'layout', 'noun', 'commit', 'version',
    'copied_from', 'summary_line', 'slots', 'options', 'keeps', 'shortlist',
    'reactions', 'can'})
ITEM_KEYS_V1 = frozenset({'id', 'slot_id', 'title', 'url', 'store', 'image', 'price', 'facts'})
MONEY_KEYS_V1 = frozenset({'amount', 'currency'})
FACT_KEYS_V1 = frozenset({'label', 'value'})

VIEW_KEYS = VIEW_KEYS_V1 | {'search_footers'}
SLOT_KEYS = frozenset({'id', 'role'})
OPTION_KEYS = frozenset({'id', 'title', 'note', 'round', 'total', 'items'})
ITEM_KEYS = ITEM_KEYS_V1 | {'checked', 'missing', 'check_note'}
MONEY_KEYS = MONEY_KEYS_V1 | {'source'}
FACT_KEYS = FACT_KEYS_V1 | {'source'}
FACT_SOURCES = ('page', 'search')
CHECKED = ('page', 'search')
CAN_KEYS = frozenset({'react', 'keep', 'find_more', 'copy', 'commit'})

CARD_KEYS = frozenset({'kind', 'board_id', 'project_id', 'title', 'summary_line', 'kept', 'hero', 'note'})
ROW_KEYS = frozenset({'kind', 'group', 'title', 'subtitle', 'sheet', 'actions'})
ROW_SHEET_KEYS = frozenset({'kind', 'id', 'project_id'})
DONE_CARD_BOARD_KEY = 'boards'
DONE_BOARD_KEYS = frozenset({'board_id', 'project_id', 'title'})

OPEN_EVENT = 'chf-board-open'
DEEP_LINK = re.compile(r'^#board-([0-9a-f]+)-([0-9a-f]+)$')
IMAGE_PATH = re.compile(r'^api/projects/([0-9a-f]+)/boards/([0-9a-f]+)/image/(lk_[0-9a-f]{10})$')
SEPARATOR = ' · '
MAX_FACTS = 4
MAX_HERO = 4
MAX_FACT_VALUE = 40

ABOUT_WORD = 'about'
FROM_SEARCH = 'from search'
MISSING_PREFIX = "Couldn't find: "
NOT_FOUND = 'not found'
PHONE_LABEL = 'Phone'
SHOWN_FROM_SEARCH = 'Shown from search.'
# Reasons that are already a sentence about the check, not about the page.
NOT_IN_TIME = 'Not checked in time.'
NOT_THIS_ITEM = 'The page did not show this item.'
CHECKS_USED = 'This mission has used its page checks.'
WHOLE_NOTES = (NOT_IN_TIME, NOT_THIS_ITEM, CHECKS_USED)


def missing_line(missing):
    """The item's missing line, or None when nothing is missing."""
    return MISSING_PREFIX + ', '.join(missing) + '.' if missing else None


def check_line(reason):
    """The item.check_note line for a search-only item, from the look-up's reason.

    "That store blocks automated readers." ->
    "Couldn't open the page (that store blocks automated readers). Shown from search."
    The three WHOLE_NOTES are kept whole: "Not checked in time. Shown from search."
    A missing reason gives "Couldn't open the page. Shown from search."
    """
    reason = (reason or '').strip()
    if reason in WHOLE_NOTES:
        return reason + ' ' + SHOWN_FROM_SEARCH
    reason = reason.rstrip('.').strip()
    if not reason:
        return "Couldn't open the page. " + SHOWN_FROM_SEARCH
    if reason[0].isupper() and reason[1:2].islower():
        reason = reason[0].lower() + reason[1:]
    return "Couldn't open the page (" + reason + '). ' + SHOWN_FROM_SEARCH
