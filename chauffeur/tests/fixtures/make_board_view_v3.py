"""Writes tests/fixtures/board_view_v3.json, the slice-2 board contract sample (boards you answer).

Run from chauffeur/: python tests/fixtures/make_board_view_v3.py
The JSON is committed; this script documents how it was built and keeps it
consistent (totals, sources, summary lines, image paths, poll and tray) when it
has to change.
Spec: docs/superpowers/specs/2026-11-28-boards-slice-2-amendments.md and boards spec section 7;
plan docs/superpowers/plans/2026-11-28-boards-slice-2.md Task 1.

Views:
  options         the outfit board seen by a kid (Avery): two rounds, the second adds a
                  "Dress" slot; Look 1 liked by two people, Look 3 dropped; two slots kept;
                  search over_child; a combine target; a purchase; can without commit.
  options_parent  the same board seen by a parent (Sam): search over_adult, can.commit.
  compare         a private copy (copied_from with ids hidden), seen by a parent: shortlist
                  of two, search off with the parent's note and link.
  contact         seen by a kid: search room.
  list            seen by a parent: a round is live, search live.
search_samples holds one search object per state, for renderer tests.
"""
import copy
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from services import boards_contract as C  # noqa: E402

PID = '0f1e2d3c4b5a69788796a5b4c3d2e1f0'
COPY_PID = '1a2b3c4d5e6f708192a3b4c5d6e7f801'
BOARD = 'b1a7d1e2f3a4b5c6d7e8f90a1b2c3d4e'
SHOES = 'b2a7d1e2f3a4b5c6d7e8f90a1b2c3d4e'
CAMPS = 'c1a1e2f3a4b5c6d7e8f90a1b2c3d4e5f'
PACK = 'd1a1e2f3a4b5c6d7e8f90a1b2c3d4e5f'
PLUMB = 'e1a1e2f3a4b5c6d7e8f90a1b2c3d4e5f'
SEP = C.SEPARATOR
T0 = 1795000000.0  # 2026-11-18, epoch seconds
HOSTILE_NAME = '<b>Zo\'e "Z"</b>'
HOSTILE_NOTE = 'dress <img src=x onerror=alert(1)> "options" it\'s'
BLOCKED = C.check_line('That store blocks automated readers.')
SLOW = C.check_line(C.NOT_IN_TIME)
NOT_SHOWN = C.check_line(C.NOT_THIS_ITEM)


def img(pid, bid, n):
    return f'api/projects/{pid}/boards/{bid}/image/lk_{n:010x}'


def money(x, source, currency='USD'):
    return {'amount': x, 'currency': currency, 'source': source}


def page(label, value):
    return {'label': label, 'value': value, 'source': 'page'}


def search(label, value):
    return {'label': label, 'value': value, 'source': 'search'}


def item(bid, iid, slot, title, store, n, price, facts=(), *, checked='page', missing=(), note=None, image=None, pid=PID):
    """A v2 item. A page-checked item has a photo unless image=False; a search-only item never has one."""
    if image is None:
        image = checked == 'page'
    return {'id': iid, 'slot_id': slot, 'title': title,
            'url': f'https://demo.invalid/{store.lower().replace(" ", "-").replace(chr(39), "")}/{n}',
            'store': store, 'image': img(pid, bid, n) if image else None, 'price': price,
            'facts': list(facts), 'checked': checked, 'missing': list(missing), 'check_note': note}


def total(items):
    prices = [i['price'] for i in items]
    if not prices or any(p is None for p in prices) or len({p['currency'] for p in prices}) != 1:
        return None
    sources = {p['source'] for p in prices}
    source = 'search' if 'search' in sources else ('page' if sources == {'page'} else None)
    return money(round(sum(p['amount'] for p in prices), 2), source, prices[0]['currency'])


def option(oid, title, note, items, rnd=0, like=(), drop=(), mine=None):
    return {'id': oid, 'title': title, 'note': note, 'round': rnd, 'total': total(items), 'items': items,
            'poll': {'like': list(like), 'drop': list(drop)}, 'mine': mine, 'dropped': bool(drop)}


def search_state(state, used=6, cap=6, parent=False):
    off_parent = state == 'off' and parent
    return {'state': state, 'label': C.SEARCH_LABELS[state], 'used': used, 'cap': cap,
            'note': 'Missions are turned off.' if off_parent else None,
            'link': 'work?tab=projects#missions-settings' if off_parent else None}


def rnd(index, note, at, by, live=False):
    return {'index': index, 'note': note, 'started_at': at, 'by_name': by, 'live': live}


def can(search, combine_with, *, parent, commit, private=False):
    return {'react': True, 'keep': True, 'find_more': search['state'] != 'off', 'copy': not private,
            'combine': bool(combine_with), 'commit': parent and commit == 'buy'}


def board(bid, title, ask, layout, noun, commit, summary, slots, options, *, search, rounds, parent,
          footers=(), keeps=None, shortlist=(), reactions=None, combine_with=(), purchase=None,
          copied_from=None, private=False, pid=PID):
    combine_with = list(combine_with)
    return {'id': bid, 'project_id': pid, 'title': title, 'ask': ask, 'layout': layout, 'noun': noun,
            'commit': commit, 'version': 7 if bid == BOARD else 2, 'copied_from': copied_from,
            'summary_line': summary, 'slots': slots, 'options': options, 'keeps': dict(keeps or {}),
            'shortlist': list(shortlist), 'reactions': dict(reactions or {}),
            'can': can(search, combine_with, parent=parent, commit=commit, private=private),
            'search_footers': list(footers), 'search': search, 'rounds': rounds,
            'combine_with': combine_with, 'purchase': purchase,
            'dropped_count': sum(1 for o in options if o['dropped'])}


# Google's searchEntryPoint.renderedContent, as in the v2 fixture.
FOOTER = (
    '<style>.container{align-items:center;border-radius:8px;display:flex;font-family:Google Sans,Roboto,sans-serif;'
    'font-size:14px;line-height:20px;padding:8px 12px}.chip{display:inline-block;border:solid 1px;border-radius:16px;'
    'min-width:14px;padding:5px 16px;text-align:center;user-select:none;margin:0 8px;background-color:#fff;'
    'border-color:#d2d2d2;color:#5e5e5e;text-decoration:none}.carousel{overflow:auto;scrollbar-width:none;'
    'white-space:nowrap;margin-right:-12px}.headline{display:flex;margin-right:4px}</style>'
    '<div class="container"><div class="headline"><svg class="logo-light" width="18" height="18" viewBox="9 9 35 35">'
    '<path fill="#4285F4" d="M42 26.4c0-1.1-.1-2.2-.3-3.2H26v6.1h9a7.7 7.7 0 0 1-3.3 5v4.2h5.4c3.1-2.9 4.9-7.1 4.9-12.1z">'
    '</path></svg></div><div class="carousel">'
    '<a class="chip" href="https://www.google.com/search?q=black+2+inch+block+heel+pumps&amp;client=app-vertex-grounding">'
    'black 2 inch block heel pumps</a>'
    '<a class="chip" href="https://www.google.com/search?q=women%27s+black+dress+heels+under+%2460&amp;client=app-vertex-grounding">'
    'women\'s black dress heels under $60</a></div></div>')
FOOTER_2 = FOOTER.replace('black 2 inch block heel pumps', 'black concert dress knee length').replace(
    'black+2+inch+block+heel+pumps', 'black+concert+dress+knee+length')

# Round 0 slots, then round 1 ("dress options") adds a Dress slot. Slots are never removed.
outfit_slots = [{'id': 's0', 'role': 'Dress or top'}, {'id': 's1', 'role': 'Skirt'},
                {'id': 's2', 'role': 'Tights'}, {'id': 's3', 'role': 'Heels 2"'}, {'id': 's4', 'role': 'Dress'}]
look1 = [  # every item read on its page
    item(BOARD, 'i1', 's0', 'Black midi dress', 'Demo Dresses', 1, money(79, 'page'),
         [page('Sizes', 'XS to XL'), page('Ships', 'Free, 3 to 5 days')]),
    item(BOARD, 'i2', 's2', 'Opaque tights, 80 denier', 'Demo Hosiery', 2, money(12, 'page'),
         [page('Sizes', 'S to L')], missing=['Ships']),
    item(BOARD, 'i3', 's3', 'Block heel pump, 2 in', 'Demo Shoes', 3, money(33, 'page'),
         [page('Sizes', '6 to 11'), page('Ships', 'Free, 2 to 4 days')]),
]
look2 = [  # the heels store blocks readers: a search-only item, so the total is "about"
    item(BOARD, 'i4', 's0', 'Black button-down shirt', 'Demo Shirts', 4, money(34, 'page'), [page('Sizes', 'XS to XXL')]),
    item(BOARD, 'i5', 's1', 'Black A-line skirt', 'Demo Skirts', 5, money(41, 'page'),
         [page('Sizes', '0 to 16'), search('Ships', 'Free over $50')]),
    item(BOARD, 'i6', 's2', 'Sheer black tights', 'Demo Hosiery', 6, money(9, 'page'), []),
    item(BOARD, 'i7', 's3', 'Pointed pump, 2 in', 'Big Demo Store', 7, money(34, 'search'),
         [search('Sizes', '5 to 12')], checked='search', missing=['Ships'], note=BLOCKED),
]
look3 = [  # hostile strings; one item with no price (null total); one not checked in time. Dropped.
    item(BOARD, 'i8', 's0', 'Wrap dress', 'O\'Neil "&" <b>', 8, money(98, 'page'),
         [page('Sizes', '"<script>x</script> it\'s')]),
    item(BOARD, 'i9', 's2', 'Fleece-lined tights', 'Demo Hosiery', 9, None,
         [search('Sizes', 'One size')], checked='search', missing=['Price', 'Ships'], note=SLOW),
    item(BOARD, 'i10', 's3', 'Strap heel, 2 in', 'Demo Shoes', 10, money(55, 'search'), [],
         checked='search', missing=['Sizes', 'Ships'],
         note='Couldn\'t open the page (<img src=x onerror=alert(1)> it\'s "odd"). Shown from search.'),
]
# Round 1: full outfits built around a dress, reusing the kept tights and heels.
look4 = [
    item(BOARD, 'i11', 's4', 'Black knee-length sheath dress', 'Demo Dresses', 11, money(64, 'page'),
         [page('Sizes', '2 to 18'), page('Ships', 'Free, 3 to 5 days')]),
    copy.deepcopy(look1[1]), copy.deepcopy(look1[2]),
]
look5 = [
    item(BOARD, 'i12', 's4', 'Black long-sleeve jersey dress', 'Big Demo Store', 12, money(45, 'search'),
         [search('Sizes', 'XS to 3X')], checked='search', missing=['Ships'], note=NOT_SHOWN),
    copy.deepcopy(look1[1]), copy.deepcopy(look1[2]),
]
OUTFIT_ROUNDS = [rnd(0, None, T0, 'Sam'), rnd(1, HOSTILE_NOTE, T0 + 3600, 'Avery')]
OUTFIT_KEEPS = {'s2': 'i2', 's3': 'i3'}
OUTFIT_REACTIONS = {'o1': {'mem_avery': 'like', 'mem_sam': 'like'}, 'o3': {'mem_zoe': 'drop'}}
COMBINE = [{'id': SHOES, 'title': 'Concert shoes'}]
PURCHASE = {'option_id': 'o1', 'by_name': 'Sam', 'at': T0 + 7200}
OUTFIT_ASK = ('Find an outfit for a band concert: black dress, or black button-down and skirt, '
              'black tights, black 2-inch heels.')


def outfit_options(viewer_like):
    return [
        option('o1', 'Look 1', 'Midi dress, opaque tights, block heel', look1,
               like=['Avery', 'Sam'], mine=viewer_like),
        option('o2', 'Look 2', 'Button-down and skirt with a pointed pump', look2),
        option('o3', 'Look "3" <script>x</script> it\'s', '<img src=x onerror=alert(1)>', look3, drop=[HOSTILE_NAME]),
        option('o4', 'Look 4', 'Sheath dress with your kept tights and heels', look4, rnd=1),
        option('o5', 'Look 5', 'Jersey dress with your kept tights and heels', look5, rnd=1),
    ]


def outfit_view(parent):
    opts = outfit_options('like')
    totals = [o['total']['amount'] for o in opts if o['total']]
    summary = f'5 looks{SEP}from {C.ABOUT_WORD} ${min(totals):g}'
    return board(BOARD, 'Concert outfit', OUTFIT_ASK, 'options', 'looks', 'buy', summary, outfit_slots, opts,
                 search=search_state('over_adult' if parent else 'over_child'), rounds=copy.deepcopy(OUTFIT_ROUNDS),
                 parent=parent, footers=[FOOTER, FOOTER_2], keeps=OUTFIT_KEEPS, reactions=OUTFIT_REACTIONS,
                 combine_with=COMBINE, purchase=PURCHASE)


outfit_kid = outfit_view(parent=False)
outfit_parent = outfit_view(parent=True)
assert [o['total'] for o in outfit_kid['options']] == [
    money(124, 'page'), money(118, 'search'), None, money(109, 'page'), money(90, 'search')]
assert outfit_kid['summary_line'] == f'5 looks{SEP}from about $90'

camp_rows = [
    ('Lakeside Day Camp', 'Demo Parks', money(310, 'page'),
     [page('Dates', 'Jul 13 to 17'), page('Ages', '6 to 12'), page('Hours', '9:00 to 3:00')], 'page', [], None),
    ('Maker Camp', 'Demo Makerspace', money(395, 'page'),
     [page('Dates', 'Jul 13 to 17'), page('Ages', '8 to 13')], 'page', ['Hours'], None),
    ('Nature Explorers', 'Demo Reviews', money(340, 'search'),
     [search('Dates', 'Jul 13 to 17')], 'search', ['Ages', 'Hours'], BLOCKED),
]
camps = board(CAMPS, 'Summer day camps', 'Compare day camps for a 9-year-old, a week in July, under $400.', 'compare',
              'camps', 'book', f'3 camps{SEP}from $310', [{'id': 's0', 'role': 'Camp'}], [
                  option(f'o{n}', name, None, [item(CAMPS, f'i{n}', 's0', name, store, 20 + n, price, facts,
                                                    checked=checked, missing=missing, note=note, pid=COPY_PID)])
                  for n, (name, store, price, facts, checked, missing, note) in enumerate(camp_rows, 1)],
              search=search_state('off', used=2, parent=True), rounds=[rnd(0, None, T0, 'Riley')], parent=True,
              shortlist=['i1', 'i3'], private=True, pid=COPY_PID,
              copied_from={'title': 'Summer day camps', 'board_id': None, 'project_id': None})

plumbers = board(PLUMB, 'Water heater plumber', 'A plumber for a leaking water heater, available this week.', 'options',
                 'plumbers', 'contact', '3 plumbers', [{'id': 's0', 'role': 'Plumber'}], [
                     option('o1', 'Demo Plumbing Co', None, [item(
                         PLUMB, 'i1', 's0', 'Demo Plumbing Co', 'Demo Plumbing Co', 41, None,
                         [page('Phone', '(555) 010-0141'), page('Hours', 'Mon to Sat 7 to 7'), page('Serves', 'Springfield')],
                         missing=['Rating'], image=False)]),
                     option('o2', 'Riverside Rooter', None, [item(
                         PLUMB, 'i2', 's0', 'Riverside Rooter', 'Demo Directory', 42, None,
                         [search('Phone', '(555) 010-0142'), search('Rating', '4.7 (212 reviews)')],
                         checked='search', missing=['Hours'], note=BLOCKED)]),
                     option('o3', 'Ace Demo Drains', None, [item(
                         PLUMB, 'i3', 's0', 'Ace Demo Drains', 'Demo Drains', 43, None,
                         [search('Phone', '(555) 010-0143')], checked='search', missing=['Rating', 'Hours'],
                         note=NOT_SHOWN)]),
                 ], search=search_state('room', used=1), rounds=[rnd(0, None, T0, 'Sam')], parent=False)

pack = board(PACK, 'Camp packing list', 'What to buy for sleepaway camp.', 'list', 'things', 'none', '3 things',
             [{'id': 's0', 'role': 'Thing'}], [
                 option('o1', 'Packing list', None, [
                     item(PACK, 'i1', 's0', 'Water bottle, 24 oz', 'Demo Outdoors', 31, money(18, 'page')),
                     item(PACK, 'i2', 's0', 'Headlamp', 'Demo Outdoors', 32, None, missing=['Price']),
                     item(PACK, 'i3', 's0', 'Name labels, 100', 'Demo Labels', 33, money(8.5, 'search'),
                          checked='search', note=BLOCKED)])],
             search=search_state('live', used=3), rounds=[rnd(0, None, T0, 'Sam'), rnd(1, 'cheaper', T0 + 600, 'Sam', live=True)],
             parent=True, shortlist=['i1'])


def card(b, kept=None, note=None):
    hero = [i['image'] for i in b['options'][0]['items'] if i['image']][:C.MAX_HERO]
    if kept is None:
        kept = len(b['keeps']) + len(b['shortlist'])
    return {'kind': 'board', 'board_id': b['id'], 'project_id': b['project_id'], 'title': b['title'],
            'summary_line': b['summary_line'], 'kept': kept, 'hero': hero, 'note': note}


def row(b):
    kept = len(b['keeps']) + len(b['shortlist'])
    sub = b['summary_line'] + (f'{SEP}{kept} kept' if kept else '')
    return {'kind': 'board', 'group': 'now', 'title': b['title'], 'subtitle': sub,
            'sheet': {'kind': 'board', 'id': b['id'], 'project_id': b['project_id']}, 'actions': []}


# Pieces are distinct item ids: a round that reuses a kept item reuses its id.
pieces = {i['id']: i for o in outfit_kid['options'] for i in o['items']}
kept_roles = [s['role'] for s in outfit_slots if s['id'] in OUTFIT_KEEPS]
data = {
    '_about': 'Presentation-board contract sample, version 3 (slice 2: boards you answer). Keys are held by '
              'services/boards_contract.py; regenerate with python tests/fixtures/make_board_view_v3.py.',
    'views': {'options': outfit_kid, 'options_parent': outfit_parent, 'compare': camps,
              'contact': plumbers, 'list': pack},
    'search_samples': {s: search_state(s, used=6 if s.startswith('over') else 2, parent=True)
                       for s in C.SEARCH_STATES},
    'cards': {
        'board': card(outfit_kid),
        'round': card(outfit_kid, note=C.round_note(2, 'looks', kept_roles)),
        'combined': card(outfit_kid, note=C.COMBINED_INTO.format(title='Concert outfit')),
        'compare': card(camps),
        'list': card(pack),
    },
    'rows': [row(outfit_kid), row(camps), row(pack)],
    'mission_done': {'kind': 'mission_done', 'mission_id': 'e1a1e2f3a4b5c6d7e8f90a1b2c3d4e5f',
                     'summary': 'Five looks from about $90.', 'drafts': [], 'open': [],
                     'boards': [{'board_id': BOARD, 'project_id': PID, 'title': 'Concert outfit'}]},
    'count_lines': {
        'sets': C.COUNT_LINE_SETS.format(n=len(outfit_kid['options']), noun='looks', m=len(pieces),
                                         c=sum(i['checked'] == 'page' for i in pieces.values()),
                                         u=sum(i['checked'] == 'search' for i in pieces.values())),
        'one': C.COUNT_LINE_ONE.format(n=3, noun='plumbers', c=1, u=2),
    },
    'deep_links': {'good': f'#board-{PID}-{BOARD}', 'bad': ['#board-', '#board-xyz-123', '#board-abc', f'#board-{PID}-{BOARD}-x']},
}

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'board_view_v3.json')
with open(out, 'w', encoding='utf-8', newline='\n') as f:
    json.dump(data, f, indent=1, ensure_ascii=False)
    f.write('\n')
print(out)
