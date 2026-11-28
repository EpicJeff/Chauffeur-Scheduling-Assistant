"""The presentation-board contract (spec docs/superpowers/specs/2026-11-27-presentation-boards-design.md,
version 2 from docs/superpowers/specs/2026-11-28-boards-search-first-design.md, version 3 from
docs/superpowers/specs/2026-11-28-boards-slice-2-amendments.md and boards spec section 7).

The server (services/boards.py) produces these shapes and the phone and admin
renderers (templates/components/board_sheet.html, renderBoardCard in
templates/app.html) consume them. tests/fixtures/board_view_v3.json is a sample
of every shape; tests/fixtures/board_view_v2.json (the *_V2 key sets) and
tests/fixtures/board_view_v1.json (the *_V1 key sets) are the earlier samples,
kept so renderers still draw a stored slice-1 or search-first board unchanged.
tests/test_board_contract.py holds the fixtures to these key sets,
and the server's own tests hold boards.view / boards.card / boards.row to them,
so a drift on either side fails a test both sides run.

Version 3 (slice 2: boards you answer)
--------------------------------------
view gains VIEW_KEYS - VIEW_KEYS_V2:
    search: SEARCH_KEYS, from boards.search_state(board, viewer). state is one of
        SEARCH_STATES; label is SEARCH_LABELS[state] (None for 'off': no button is
        drawn). used / cap are today's rounds and board_rounds_per_day (ints).
        note / link are strings only for 'off' with a parent viewer (the switch to
        turn on, and the relative page#anchor where it lives); otherwise None.
        A tap: 'room' posts find_more; 'over_adult' confirms FIND_MORE_CONFIRM
        in the page, then posts with over_limit=true; 'over_child' posts (the
        server answers with an approval card to the parents); 'live' and 'asked'
        are drawn disabled.
    rounds: ROUND_KEYS per round, oldest first. index matches option.round;
        note is the typed note or COMBINE_ROUND_NOTE or None; started_at is epoch
        seconds; by_name is a first name or None; live is true while that round's
        mission runs.
    combine_with: COMBINE_KEYS per board in the same project with the same layout
        that the viewer can see, this board excluded; empty when none.
    purchase: None, or PURCHASE_KEYS (at is epoch seconds).
    dropped_count: how many options carry at least one drop.
    copied_from (already a v1 key, null until now): None, or COPIED_KEYS; board_id
        and project_id are None when the viewer can no longer see the source, and
        the COPIED_FROM line is then plain text, not a link.
    keeps (v1 key, now filled): {slot_id: item_id}, one kept item per slot on a
        multi-slot options board. shortlist (v1 key): [item_id], any number, on
        one-slot, compare and list boards. reactions (v1 key): the stored
        {option_id: {member_id: 'like'|'drop'}}; renderers draw poll and mine.
    Item ids are unique per board, except that a round reusing a kept item
        reuses that item and its id, so the same id may sit in several options
        (it is one piece: Keep state shows on every copy; counts take distinct ids).
option gains OPTION_KEYS - OPTION_KEYS_V2:
    poll: {'like': [first names], 'drop': [first names]}, drawn as the poll line
        POLL_MARK + ' ' + name joined by SEPARATOR ("♥ Avery · ♥ Sam").
    mine: the viewer's own reaction, 'like' | 'drop' | None.
    dropped: true when any drop exists; dropped options sit after the swipe behind
        DROPPED_FOLD, each with BRING_BACK.
can gains 'combine'. Flags are real per viewer (version 1 and 2 views carry all
    false). react / keep: the viewer can see the board. find_more: search.state
    is not 'off'. copy: can see and the project is not private. combine:
    combine_with is not empty. commit: a parent viewer on a commit == 'buy' board.
    A control is drawn only when its flag is true; the server refuses it anyway.
card: same CARD_KEYS. card.kept counts keeps plus shortlist. A new round posts
    one more card with note = round_note(n, noun, kept_roles). When a board is
    combined into another, its cards are rewritten to the target's card with
    note = COMBINED_INTO.format(title=target title), so a tap opens the target.
Every write (react, keep, restore, find_more, copy, combine, buy) sends the
    board's version and answers {'status': 'success', 'board': view}; a stale
    version answers 409 {'message': STALE, 'board': fresh view}.

Shapes
------
view (GET api/projects/<pid>/boards/<bid>, boards.view(board, viewer)):
    VIEW_KEYS; slots[] use SLOT_KEYS; options[] use OPTION_KEYS; option.items[]
    use ITEM_KEYS; item.facts[] use FACT_KEYS; price and total use MONEY_KEYS
    or are null; item.image is a relative path IMAGE_PATH or null; can uses
    CAN_KEYS (all false in slice 1: a control is drawn only when its flag is
    true); search_footers is a list of Google Search Suggestions HTML strings
    (one per round that has one, possibly empty), drawn unmodified (Gemini API
    terms) inside <iframe sandbox=FOOTER_SANDBOX srcdoc=FOOTER_BASE + html>
    (never allow-scripts), one block under the SEARCHED_ON_GOOGLE label.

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

VIEW_KEYS_V2 = VIEW_KEYS_V1 | {'search_footers'}
VIEW_KEYS = VIEW_KEYS_V2 | {'search', 'rounds', 'combine_with', 'purchase', 'dropped_count'}
SLOT_KEYS = frozenset({'id', 'role'})
OPTION_KEYS_V2 = frozenset({'id', 'title', 'note', 'round', 'total', 'items'})
OPTION_KEYS = OPTION_KEYS_V2 | {'poll', 'mine', 'dropped'}
ITEM_KEYS = ITEM_KEYS_V1 | {'checked', 'missing', 'check_note'}
MONEY_KEYS = MONEY_KEYS_V1 | {'source'}
FACT_KEYS = FACT_KEYS_V1 | {'source'}
FACT_SOURCES = ('page', 'search')
CHECKED = ('page', 'search')
CAN_KEYS_V2 = frozenset({'react', 'keep', 'find_more', 'copy', 'commit'})
CAN_KEYS = CAN_KEYS_V2 | {'combine'}

# Version 3.
REACTIONS = ('like', 'drop')
POLL_KEYS = frozenset(REACTIONS)
POLL_MARK = '♥'
SEARCH_KEYS = frozenset({'state', 'label', 'used', 'cap', 'note', 'link'})
SEARCH_STATES = ('room', 'over_child', 'over_adult', 'asked', 'live', 'off')
SEARCH_LABELS = {
    'room': 'Find more',
    'over_child': 'Ask a parent for more',
    'over_adult': "Find more (over today's limit)",
    'live': 'Finding more…',
    'asked': 'Asked a parent',
    'off': None,
}
ROUND_KEYS = frozenset({'index', 'note', 'started_at', 'by_name', 'live'})
COMBINE_KEYS = frozenset({'id', 'title'})
PURCHASE_KEYS = frozenset({'option_id', 'by_name', 'at'})
COPIED_KEYS = frozenset({'title', 'board_id', 'project_id'})

# Version 3 copy, verbatim. Placeholders are str.format names.
STALE = 'The board changed; look again.'
FIND_MORE_CONFIRM = "Today's {n} rounds are used. Run one more?"
ASK_CARD = '{name} wants more {noun} for {title}'
ASK_APPROVE = 'Approve'
ASK_DISMISS = 'Not now'
ROUND_CARD = '{n} more {noun}'
ROUND_CARD_KEPT = ' around your kept {roles}'
DROPPED_FOLD = 'Dropped ({n})'
BRING_BACK = 'Bring back'
LIKE_LABEL = 'Like'
DROP_LABEL = 'Drop'
KEEP_LABEL = 'Keep'
KEPT_LABEL = 'Kept'
MORE_LIKE_THIS = 'More like this'
ADD_NOTE = 'Add a note'
COPY_LABEL = 'Make my own copy'
COPIED_FROM = 'Copied from: {title}'
COMBINE_LABEL = 'Combine with…'
COMBINE_CONFIRM = 'Combine {source} into {target}? {source} will be removed; everything on it moves to {target}.'
COMBINE_ROUND_NOTE = 'From {title}'
COMBINED_INTO = 'Combined into {title}'
SINGLE_ITEM_REFUSAL = 'Each option on this board is a full set; add the pieces that go with it.'
BUY_LOOK = 'Buy this look'
BUY_ONE = 'Buy this'
BUY_LINE = '{name} chose {option} to buy.'
BOUGHT_LABEL = 'Chosen to buy'
OPEN_AT = 'Open at {store}'
SEARCHED_ON_GOOGLE = 'Searched on Google'
COUNT_LINE_SETS = '{n} {noun} · {m} pieces: {c} checked on the store page, {u} from search only.'
COUNT_LINE_ONE = '{n} {noun}: {c} checked on the store page, {u} from search only.'
FOOTER_SANDBOX = 'allow-popups allow-popups-to-escape-sandbox'
FOOTER_BASE = '<base target="_blank">'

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


def join_and(words):
    """'a' / 'a and b' / 'a, b and c'."""
    words = list(words)
    if len(words) < 2:
        return ''.join(words)
    return ', '.join(words[:-1]) + ' and ' + words[-1]


def round_note(n, noun, kept_roles=()):
    """The new-round card note: "2 more looks", or "2 more looks around your kept dress and heels"."""
    note = ROUND_CARD.format(n=n, noun=noun)
    roles = [r.lower() for r in kept_roles if r]
    return note + (ROUND_CARD_KEPT.format(roles=join_and(roles)) if roles else '')


def poll_line(poll):
    """"♥ Avery · ♥ Sam" from option.poll (likes only; drops fold the option instead)."""
    return SEPARATOR.join(POLL_MARK + ' ' + name for name in poll.get('like') or [])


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
