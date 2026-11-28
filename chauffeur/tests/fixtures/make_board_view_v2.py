"""Writes tests/fixtures/board_view_v2.json, the search-first board contract sample.

Run from chauffeur/: python tests/fixtures/make_board_view_v2.py
The JSON is committed; this script documents how it was built and keeps it
consistent (totals, sources, summary lines, image paths) when it has to change.
Spec: docs/superpowers/specs/2026-11-28-boards-search-first-design.md, 4.4 to 4.6.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from services.boards_contract import check_line  # noqa: E402

PID = '0f1e2d3c4b5a69788796a5b4c3d2e1f0'
BOARD = 'b1a7d1e2f3a4b5c6d7e8f90a1b2c3d4e'
CAMPS = 'c1a1e2f3a4b5c6d7e8f90a1b2c3d4e5f'
PACK = 'd1a1e2f3a4b5c6d7e8f90a1b2c3d4e5f'
PLUMB = 'e1a1e2f3a4b5c6d7e8f90a1b2c3d4e5f'
NONE = {'react': False, 'keep': False, 'find_more': False, 'copy': False, 'commit': False}
SEP = ' · '
BLOCKED = check_line('That store blocks automated readers.')
SLOW = check_line('Not checked in time.')
NOT_SHOWN = check_line('The page did not show this item.')


def img(bid, n):
    return f'api/projects/{PID}/boards/{bid}/image/lk_{n:010x}'


def money(x, source, currency='USD'):
    return {'amount': x, 'currency': currency, 'source': source}


def page(label, value):
    return {'label': label, 'value': value, 'source': 'page'}


def search(label, value):
    return {'label': label, 'value': value, 'source': 'search'}


def item(bid, iid, slot, title, store, n, price, facts=(), *, checked='page', missing=(), note=None, image=None):
    """A v2 item. A page-checked item has a photo unless image=False; a search-only item never has one."""
    if image is None:
        image = checked == 'page'
    return {'id': iid, 'slot_id': slot, 'title': title,
            'url': f'https://demo.invalid/{store.lower().replace(" ", "-").replace(chr(39), "")}/{n}',
            'store': store, 'image': img(bid, n) if image else None, 'price': price,
            'facts': list(facts), 'checked': checked, 'missing': list(missing), 'check_note': note}


def total(items):
    prices = [i['price'] for i in items]
    if not prices or any(p is None for p in prices) or len({p['currency'] for p in prices}) != 1:
        return None
    sources = {p['source'] for p in prices}
    source = 'search' if 'search' in sources else ('page' if sources == {'page'} else None)
    return money(round(sum(p['amount'] for p in prices), 2), source, prices[0]['currency'])


def option(oid, title, note, items):
    return {'id': oid, 'title': title, 'note': note, 'round': 0, 'total': total(items), 'items': items}


def board(bid, title, ask, layout, noun, commit, summary, slots, options, footers=()):
    return {'id': bid, 'project_id': PID, 'title': title, 'ask': ask, 'layout': layout, 'noun': noun,
            'commit': commit, 'version': 1, 'copied_from': None, 'summary_line': summary,
            'slots': slots, 'options': options, 'keeps': {}, 'shortlist': [], 'reactions': {},
            'can': dict(NONE), 'search_footers': list(footers)}


# Google's searchEntryPoint.renderedContent: inline style plus chips linking to google.com.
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

outfit_slots = [{'id': 's0', 'role': 'Dress or top'}, {'id': 's1', 'role': 'Skirt'},
                {'id': 's2', 'role': 'Tights'}, {'id': 's3', 'role': 'Heels 2"'}]
look1 = [  # every item read on its page
    item(BOARD, 'i1', 's0', 'Black midi dress', 'Demo Dresses', 1, money(79, 'page'),
         [page('Sizes', 'XS to XL'), page('Ships', 'Free, 3 to 5 days')]),
    item(BOARD, 'i2', 's2', 'Opaque tights, 80 denier', 'Demo Hosiery', 2, money(12, 'page'),
         [page('Sizes', 'S to L')], missing=['Ships']),
    item(BOARD, 'i3', 's3', 'Block heel pump, 2 in', 'Demo Shoes', 3, money(33, 'page'),
         [page('Sizes', '6 to 11'), page('Ships', 'Free, 2 to 4 days')]),
]
look2 = [  # the heels store blocks readers: search-only item, so the total is "about"
    item(BOARD, 'i4', 's0', 'Black button-down shirt', 'Demo Shirts', 4, money(34, 'page'), [page('Sizes', 'XS to XXL')]),
    item(BOARD, 'i5', 's1', 'Black A-line skirt', 'Demo Skirts', 5, money(41, 'page'),
         [page('Sizes', '0 to 16'), search('Ships', 'Free over $50')]),
    item(BOARD, 'i6', 's2', 'Sheer black tights', 'Demo Hosiery', 6, money(9, 'page'), []),
    item(BOARD, 'i7', 's3', 'Pointed pump, 2 in', 'Big Demo Store', 7, money(34, 'search'),
         [search('Sizes', '5 to 12')], checked='search', missing=['Ships'], note=BLOCKED),
]
look3 = [  # hostile strings; one item with no price (null total); one not checked in time
    item(BOARD, 'i8', 's0', 'Wrap dress', 'O\'Neil "&" <b>', 8, money(98, 'page'),
         [page('Sizes', '"<script>x</script> it\'s')]),
    item(BOARD, 'i9', 's2', 'Fleece-lined tights', 'Demo Hosiery', 9, None,
         [search('Sizes', 'One size')], checked='search', missing=['Price', 'Ships'], note=SLOW),
    item(BOARD, 'i10', 's3', 'Strap heel, 2 in', 'Demo Shoes', 10, money(55, 'search'), [],
         checked='search', missing=['Sizes', 'Ships'],
         note='Couldn\'t open the page (<img src=x onerror=alert(1)> it\'s "odd"). Shown from search.'),
]
outfit = board(BOARD, 'Concert outfit',
               'Find an outfit for a band concert: black dress, or black button-down and skirt, black tights, black 2-inch heels.',
               'options', 'looks', 'buy', f'3 looks{SEP}from about $118', outfit_slots, [
                   option('o1', 'Look 1', 'Midi dress, opaque tights, block heel', look1),
                   option('o2', 'Look 2', 'Button-down and skirt with a pointed pump', look2),
                   option('o3', 'Look "3" <script>x</script> it\'s', '<img src=x onerror=alert(1)>', look3),
               ], footers=[FOOTER])
assert [o['total'] for o in outfit['options']] == [money(124, 'page'), money(118, 'search'), None]

camp_rows = [
    ('Lakeside Day Camp', 'Demo Parks', money(310, 'page'),
     [page('Dates', 'Jul 13 to 17'), page('Ages', '6 to 12'), page('Price', '$310/wk'), page('Hours', '9:00 to 3:00')], 'page', [], None),
    ('Maker Camp', 'Demo Makerspace', money(395, 'page'),
     [page('Dates', 'Jul 13 to 17'), page('Ages', '8 to 13'), page('Price', '$395/wk')], 'page', ['Hours'], None),
    ('Nature Explorers', 'Demo Reviews', money(340, 'search'),
     [search('Dates', 'Jul 13 to 17'), search('Price', '$340/wk')], 'search', ['Ages', 'Hours'], BLOCKED),
]
camps = board(CAMPS, 'Summer day camps', 'Compare day camps for a 9-year-old, a week in July, under $400.', 'compare',
              'camps', 'book', f'3 camps{SEP}from $310', [{'id': 's0', 'role': 'Camp'}], [
                  option(f'o{n}', name, None, [item(CAMPS, f'i{n}', 's0', name, store, 20 + n, price, facts,
                                                    checked=checked, missing=missing, note=note)])
                  for n, (name, store, price, facts, checked, missing, note) in enumerate(camp_rows, 1)])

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
                 ])

pack = board(PACK, 'Camp packing list', 'What to buy for sleepaway camp.', 'list', 'things', 'none', '3 things',
             [{'id': 's0', 'role': 'Thing'}], [
                 option('o1', 'Packing list', None, [
                     item(PACK, 'i1', 's0', 'Water bottle, 24 oz', 'Demo Outdoors', 31, money(18, 'page')),
                     item(PACK, 'i2', 's0', 'Headlamp', 'Demo Outdoors', 32, None, missing=['Price']),
                     item(PACK, 'i3', 's0', 'Name labels, 100', 'Demo Labels', 33, money(8.5, 'search'),
                          checked='search', note=BLOCKED)])])


def card(b, kept=0, note=None):
    hero = [i['image'] for i in b['options'][0]['items'] if i['image']][:4]
    return {'kind': 'board', 'board_id': b['id'], 'project_id': PID, 'title': b['title'],
            'summary_line': b['summary_line'], 'kept': kept, 'hero': hero, 'note': note}


def row(b, kept=0):
    sub = b['summary_line'] + (f'{SEP}{kept} kept' if kept else '')
    return {'kind': 'board', 'group': 'now', 'title': b['title'], 'subtitle': sub,
            'sheet': {'kind': 'board', 'id': b['id'], 'project_id': PID}, 'actions': []}


data = {
    '_about': 'Presentation-board contract sample, version 2 (search first). Keys are held by '
              'services/boards_contract.py; regenerate with python tests/fixtures/make_board_view_v2.py.',
    'views': {'options': outfit, 'compare': camps, 'contact': plumbers, 'list': pack},
    'cards': [card(outfit), card(camps), card(plumbers), card(pack, kept=2, note='3 more looks around your kept dress and heels')],
    'rows': [row(outfit), row(pack, kept=2)],
    'mission_done': {'kind': 'mission_done', 'mission_id': 'e1a1e2f3a4b5c6d7e8f90a1b2c3d4e5f',
                     'summary': 'Three looks from about $118.', 'drafts': [], 'open': [],
                     'boards': [{'board_id': BOARD, 'project_id': PID, 'title': 'Concert outfit'}]},
    'deep_links': {'good': f'#board-{PID}-{BOARD}', 'bad': ['#board-', '#board-xyz-123', '#board-abc', f'#board-{PID}-{BOARD}-x']},
}

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'board_view_v2.json')
with open(out, 'w', encoding='utf-8', newline='\n') as f:
    json.dump(data, f, indent=1, ensure_ascii=False)
    f.write('\n')
print(out)
