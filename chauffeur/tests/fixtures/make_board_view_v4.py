"""Writes tests/fixtures/board_view_v4.json, the slice-2 fixes board contract sample.

Run from chauffeur/: python tests/fixtures/make_board_view_v4.py
The JSON is committed; this script documents how it was built and keeps it
consistent when it has to change. It starts from board_view_v3.json (every v3
view gains tray, search.reason and purchase.items) and adds a board whose looks
have different shapes.
Spec: docs/superpowers/specs/2026-11-28-boards-slice-2-fixes.md;
plan docs/superpowers/plans/2026-11-28-boards-slice-2-fixes.md Task 1.

Views:
  options, options_parent, compare, contact, list   the v3 views, upgraded.
  mixed         a parent (Sam) on a buy board with two dress looks (Dress, Tights,
                Shoes) and two separates looks (Top, Skirt, Tights, Shoes): five
                slots in all; a kept dress look is complete, so the tray offers Buy.
  mixed_child   the same board seen by a kid (Avery) with a partial tray.
tray_samples: one {viewer, keeps, search_state, tray} per tray case, on the mixed board.
search_samples: one search object per state, plus over_adult_month / over_child_month.
left_off_samples: [noun, count, reasons, line].
"""
import copy
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from services import boards_contract as C  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
V3 = json.load(open(os.path.join(HERE, 'board_view_v3.json'), encoding='utf-8'))
PID = V3['views']['options']['project_id']
MIXED = 'f1a7d1e2f3a4b5c6d7e8f90a1b2c3d4e'
SEP = C.SEPARATOR
T0 = 1795000000.0
SETTINGS_LINK = 'work?tab=projects#missions-settings'


def money(x, source, currency='USD'):
    return {'amount': x, 'currency': currency, 'source': source}


def page(label, value):
    return {'label': label, 'value': value, 'source': 'page'}


def search(label, value):
    return {'label': label, 'value': value, 'source': 'search'}


def search_state(state, *, reason=None, used=2, cap=6, parent=False):
    off = state == 'off'
    label = C.SEARCH_LABEL_MONTH if (state == 'over_adult' and reason == 'month') else C.SEARCH_LABELS[state]
    return {'state': state, 'label': label, 'used': used, 'cap': cap, 'reason': reason,
            'note': C.SEARCH_OFF if off else None, 'link': SETTINGS_LINK if off and parent else None}


def total(items):
    prices = [i['price'] for i in items]
    if not prices or any(p is None for p in prices) or len({p['currency'] for p in prices}) != 1:
        return None
    sources = {p['source'] for p in prices}
    source = 'search' if 'search' in sources else ('page' if sources == {'page'} else None)
    return money(round(sum(p['amount'] for p in prices), 2), source, prices[0]['currency'])


def shapes(view):
    order = [s['id'] for s in view['slots']]
    seen = []
    for o in view['options']:
        shape = tuple(sorted({i['slot_id'] for i in o['items']}, key=order.index))
        if shape not in seen:
            seen.append(shape)
    return seen, order


def tray(view, *, parent, asked=False, bought=False):
    """The contract's tray rule, written out once for the fixture (Task 3 implements it on the server)."""
    search = view['search']
    multi = view['layout'] == 'options' and len(view['slots']) > 1
    find = 'find_more' if search['state'] != 'off' else None
    if not multi:
        return {'state': 'shortlist', 'line': None, 'action': find, 'shape': [], 'total': None,
                'pieces': len(view['shortlist'])}
    kept = set(view['keeps'])
    if not kept:
        return {'state': 'none', 'line': None, 'action': find, 'shape': [], 'total': None, 'pieces': 0}
    all_shapes, order = shapes(view)
    best = sorted(all_shapes, key=lambda s: (-len(kept & set(s)), len(s), [order.index(x) for x in s]))[0]
    out = {'shape': list(best), 'total': None, 'pieces': len(kept)}
    items = {i['id']: i for o in view['options'] for i in o['items']}
    if set(best) == kept:
        t = total([items[iid] for iid in view['keeps'].values()])
        action = None
        if view['commit'] == 'buy':
            action = 'bought' if bought else 'buy' if parent else ('asked_buy' if asked else 'ask_buy')
        line = (C.TRAY_COMPLETE.format(n=len(kept), total=C.money_text(t)) if t
                else C.TRAY_COMPLETE_NO_PRICE.format(n=len(kept)))
        return {**out, 'state': 'complete', 'line': line, 'action': action, 'total': t}
    if not any(kept <= set(s) for s in all_shapes):
        return {**out, 'state': 'mixed', 'line': C.TRAY_MIXED, 'action': None}
    if search['state'] == 'off':
        return {**out, 'state': 'blocked', 'line': search['note'], 'action': None}
    return {**out, 'state': 'partial', 'line': C.TRAY_PARTIAL.format(k=len(kept), n=len(best)), 'action': 'find_more'}


# --- the v3 views, upgraded -------------------------------------------------
views = copy.deepcopy(V3['views'])
for name, v in views.items():
    parent = v['can']['commit'] or name in ('options_parent', 'compare', 'list')
    s = v['search']
    reason = 'day' if s['state'] in ('over_adult', 'over_child') else None
    v['search'] = search_state(s['state'], reason=reason, used=s['used'], cap=s['cap'], parent=parent)
    if v['purchase']:
        bought = next(o for o in v['options'] if o['id'] == v['purchase']['option_id'])
        v['purchase']['items'] = [i['id'] for i in bought['items']]
    v['tray'] = tray(v, parent=parent)


# --- the mixed-shapes board ---------------------------------------------------
def item(iid, slot, title, store, n, price, facts=(), *, checked='page', missing=(), note=None):
    return {'id': iid, 'slot_id': slot, 'title': title,
            'url': f'https://demo.invalid/{store.lower().replace(" ", "-")}/{n}', 'store': store,
            'image': f'api/projects/{PID}/boards/{MIXED}/image/lk_{n:010x}' if checked == 'page' else None,
            'price': price, 'facts': list(facts), 'checked': checked, 'missing': list(missing), 'check_note': note}


def option(oid, title, note, items):
    return {'id': oid, 'title': title, 'note': note, 'round': 0, 'total': total(items), 'items': items,
            'poll': {'like': [], 'drop': []}, 'mine': None, 'dropped': False}


mixed_slots = [{'id': 'm0', 'role': 'Dress'}, {'id': 'm1', 'role': 'Top'}, {'id': 'm2', 'role': 'Skirt'},
               {'id': 'm3', 'role': 'Tights'}, {'id': 'm4', 'role': 'Shoes'}]
BLOCKED = C.check_line('That store blocks automated readers.')
mixed_options = [
    option('p1', 'Dress look 1', 'Knee-length dress, opaque tights, Mary Janes', [
        item('j1', 'm0', 'Girls knee-length black dress', 'Demo Dresses', 101, money(52, 'page'),
             [page('Sizes', '10 to 16'), page(C.FIT_LABEL, "Girls'")]),
        item('j2', 'm3', 'Opaque tights, girls', 'Demo Hosiery', 102, money(12, 'page'), [page('Sizes', 'M to XL')]),
        item('j3', 'm4', 'Mary Jane block heel, 2 in', 'Demo Shoes', 103, money(38, 'page'), [page('Sizes', '4 to 9')]),
    ]),
    option('p2', 'Dress look 2', 'Long-sleeve dress with sheer tights', [
        item('j4', 'm0', 'Long-sleeve jersey dress', 'Big Demo Store', 104, money(45, 'search'),
             [search('Sizes', 'XS to XL')], checked='search', missing=['Ships'], note=BLOCKED),
        item('j5', 'm3', 'Sheer black tights', 'Demo Hosiery', 105, money(9.39, 'page')),
        item('j6', 'm4', 'Strap block heel, 2 in', 'Demo Shoes', 106, money(41, 'page'), [page('Sizes', '5 to 10')]),
    ]),
    option('p3', 'Separates 1', 'Button-down and pleated skirt', [
        item('j7', 'm1', 'Black button-down blouse, girls', 'Demo Shirts', 107, money(24, 'page'),
             [page(C.FIT_LABEL, "Girls'")]),
        item('j8', 'm2', 'Pleated knee-length skirt', 'Demo Skirts', 108, money(29, 'page')),
        item('j9', 'm3', 'Opaque tights, girls', 'Demo Hosiery', 109, money(12, 'page')),
        item('j10', 'm4', 'Mary Jane block heel, 2 in', 'Demo Shoes', 110, money(38, 'page')),
    ]),
    option('p4', 'Separates 2', 'Knit top and A-line skirt', [
        item('j11', 'm1', 'Black knit top', 'Demo Shirts', 111, money(19, 'page')),
        item('j12', 'm2', 'A-line skirt', 'Demo Skirts', 112, money(27, 'page')),
        item('j13', 'm3', 'Fleece-lined tights', 'Demo Hosiery', 113, money(14, 'page')),
        item('j14', 'm4', 'Pointed flat', 'Big Demo Store', 114, money(30, 'search'), [],
             checked='search', missing=['Sizes'], note=BLOCKED),
    ]),
]
totals = [o['total'] for o in mixed_options]
MIXED_SUMMARY = f'4 looks{SEP}from {C.ABOUT_WORD} ${min(t["amount"] for t in totals):g}'


def mixed_view(*, parent, keeps, state='room', reason=None, asked=False, bought=False):
    s = search_state(state, reason=reason, used=6 if state.startswith('over') else 2, parent=parent)
    v = {'id': MIXED, 'project_id': PID, 'title': 'Band concert outfit',
         'ask': 'Five black band concert outfits for a girl: dress looks and skirt-and-shirt looks.',
         'layout': 'options', 'noun': 'looks', 'commit': 'buy', 'version': 4, 'copied_from': None,
         'summary_line': MIXED_SUMMARY, 'slots': copy.deepcopy(mixed_slots), 'options': copy.deepcopy(mixed_options),
         'keeps': dict(keeps), 'shortlist': [], 'reactions': {},
         'can': {'react': True, 'keep': True, 'find_more': state != 'off', 'copy': True, 'combine': False,
                 'commit': parent},
         'search_footers': [], 'search': s, 'rounds': [{'index': 0, 'note': None, 'started_at': T0,
                                                         'by_name': 'Sam', 'live': False}],
         'combine_with': [], 'purchase': None, 'dropped_count': 0}
    v['tray'] = tray(v, parent=parent, asked=asked, bought=bought)
    return v


COMPLETE = {'m0': 'j4', 'm3': 'j5', 'm4': 'j6'}
PARTIAL = {'m0': 'j1', 'm3': 'j2'}
MIXED_KEEPS = {'m0': 'j1', 'm2': 'j8'}
views['mixed'] = mixed_view(parent=True, keeps=COMPLETE, bought=True)  # its purchase is this kept set
views['mixed']['purchase'] = {'option_id': None, 'by_name': 'Sam', 'at': T0 + 7200, 'items': sorted(COMPLETE.values())}
views['mixed_child'] = mixed_view(parent=False, keeps=PARTIAL, state='over_child', reason='month')

cases = [
    ('partial', 'parent', PARTIAL, 'room', None, False),
    ('partial', 'child', PARTIAL, 'over_child', 'month', False),
    ('mixed', 'parent', MIXED_KEEPS, 'room', None, False),
    ('mixed', 'child', MIXED_KEEPS, 'room', None, False),
    ('complete', 'parent', COMPLETE, 'room', None, False),
    ('complete', 'child', COMPLETE, 'room', None, False),
    ('asked_buy', 'child', COMPLETE, 'room', None, True),
    ('bought', 'parent', COMPLETE, 'room', None, 'bought'),
    ('bought', 'child', COMPLETE, 'room', None, 'bought'),
    ('blocked', 'parent', PARTIAL, 'off', None, False),
    ('blocked', 'child', PARTIAL, 'off', None, False),
    ('none', 'child', {}, 'room', None, False),
]
tray_samples = {}
for case, who, keeps, state, reason, asked in cases:
    v = mixed_view(parent=who == 'parent', keeps=keeps, state=state, reason=reason,
                   asked=asked is True, bought=asked == 'bought')
    tray_samples[f'{case}_{who}'] = {'viewer': who, 'keeps': keeps, 'search_state': state, 'tray': v['tray']}

search_samples = {s: search_state(s, reason='day' if s.startswith('over') else None,
                                  used=6 if s.startswith('over') else 2, parent=True) for s in C.SEARCH_STATES}
search_samples['off_child'] = search_state('off', parent=False)
search_samples['over_adult_month'] = search_state('over_adult', reason='month', used=6, parent=True)
search_samples['over_child_month'] = search_state('over_child', reason='month', used=6)

left_off_samples = [
    ['looks', 3, {'no_url': 2, 'no_slot': 1}, 'Left off: 3 looks (no store page for 2 pieces, 1 piece without a slot).'],
    ['looks', 2, {'no_record': 1, 'one_piece': 1}, 'Left off: 2 looks (1 piece not looked up, 1 with one piece).'],
    ['looks', 1, {'wrong_fit': 1}, 'Left off: 1 look (1 piece for someone else).'],
    ['dresses', 1, {'text': 1}, 'Left off: 1 dress (1 with a price or link in the text).'],
]
for noun, count, reasons, line in left_off_samples:
    assert C.left_off_line(noun, count, reasons) == line, (C.left_off_line(noun, count, reasons), line)


def card(b, note=None):
    hero = [i['image'] for i in b['options'][0]['items'] if i['image']][:C.MAX_HERO]
    return {'kind': 'board', 'board_id': b['id'], 'project_id': b['project_id'], 'title': b['title'],
            'summary_line': b['summary_line'], 'kept': len(b['keeps']) + len(b['shortlist']), 'hero': hero, 'note': note}


kept_items = {i['id']: i for o in views['mixed']['options'] for i in o['items']}
ask_card = card(views['mixed'], note=C.ASK_BUY_CARD.format(name='Avery', title='Band concert outfit'))
ask_card['hero'] = [kept_items[iid]['image'] for iid in COMPLETE.values() if kept_items[iid]['image']][:C.MAX_HERO]

data = {
    '_about': 'Presentation-board contract sample, version 4 (slice 2 fixes). Keys are held by '
              'services/boards_contract.py; regenerate with python tests/fixtures/make_board_view_v4.py.',
    'views': views,
    'tray_samples': tray_samples,
    'search_samples': search_samples,
    'left_off_samples': left_off_samples,
    'cards': {**copy.deepcopy(V3['cards']), 'mixed': card(views['mixed']), 'ask_buy': ask_card},
    'rows': copy.deepcopy(V3['rows']),
    'mission_done': copy.deepcopy(V3['mission_done']),
    'count_lines': copy.deepcopy(V3['count_lines']),
    'deep_links': copy.deepcopy(V3['deep_links']),
}

out = os.path.join(HERE, 'board_view_v4.json')
with open(out, 'w', encoding='utf-8', newline='\n') as f:
    json.dump(data, f, indent=1, ensure_ascii=False)
    f.write('\n')
print(out)
