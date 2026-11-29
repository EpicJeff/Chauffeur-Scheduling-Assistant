"""The presentation-board contract: the shared fixtures keep the agreed shapes.

Server and renderers both build against tests/fixtures/board_view_v4.json; this
test holds that fixture to services/boards_contract.py so neither side drifts.
tests/fixtures/board_view_v3.json (slice 2, the *_V3 key sets) stays valid too.
tests/fixtures/board_view_v2.json (search first, the *_V2 key sets) and
tests/fixtures/board_view_v1.json (slice 1, the *_V1 key sets) stay as earlier
samples: a stored slice-1 or v2 board must still render unchanged.
Run from chauffeur/: python tests/test_board_contract.py
"""
import json
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services import boards_contract as C  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures')
DATA = json.load(open(os.path.join(FIXTURES, 'board_view_v1.json'), encoding='utf-8'))
V2 = json.load(open(os.path.join(FIXTURES, 'board_view_v2.json'), encoding='utf-8'))
V3 = json.load(open(os.path.join(FIXTURES, 'board_view_v3.json'), encoding='utf-8'))
V4 = json.load(open(os.path.join(FIXTURES, 'board_view_v4.json'), encoding='utf-8'))
V1_SETS = dict(view=C.VIEW_KEYS_V1, item=C.ITEM_KEYS_V1, money=C.MONEY_KEYS_V1, fact=C.FACT_KEYS_V1,
               option=C.OPTION_KEYS_V2, can=C.CAN_KEYS_V2, controls=False)
V2_SETS = dict(view=C.VIEW_KEYS_V2, item=C.ITEM_KEYS, money=C.MONEY_KEYS, fact=C.FACT_KEYS,
               option=C.OPTION_KEYS_V2, can=C.CAN_KEYS_V2, controls=False)
V3_SETS = dict(view=C.VIEW_KEYS_V3, item=C.ITEM_KEYS, money=C.MONEY_KEYS, fact=C.FACT_KEYS,
               option=C.OPTION_KEYS, can=C.CAN_KEYS, controls=True)
V4_SETS = dict(V3_SETS, view=C.VIEW_KEYS)


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def _keys(obj, want, where):
    check(isinstance(obj, dict), f'{where}: not an object')
    got = set(obj)
    check(got == set(want), f'{where}: keys {sorted(got ^ set(want))} differ from the contract')


def _money(m, where, keys):
    if m is None:
        return
    _keys(m, keys, where)
    check(isinstance(m['amount'], (int, float)) and isinstance(m['currency'], str), f'{where}: bad money')


def _check_shapes(data, sets):
    for name, view in data['views'].items():
        _keys(view, sets['view'], f'view {name}')
        check(view['layout'] in C.LAYOUTS, f'{name}: layout')
        check(view['commit'] in C.COMMITS, f'{name}: commit')
        _keys(view['can'], sets['can'], f'{name}.can')
        check(all(isinstance(x, bool) for x in view['can'].values()), f'{name}: can flags are booleans')
        if not sets['controls']:
            check(not any(view['can'].values()), f'{name}: slice 1 draws no controls, can must be all false')
        slot_ids = set()
        for s in view['slots']:
            _keys(s, C.SLOT_KEYS, f'{name} slot')
            slot_ids.add(s['id'])
        for o in view['options']:
            _keys(o, sets['option'], f'{name} option {o.get("id")}')
            _money(o['total'], f'{name} option total', sets['money'])
            for i in o['items']:
                _keys(i, sets['item'], f'{name} item {i.get("id")}')
                check(i['slot_id'] in slot_ids, f'{name} item {i["id"]}: unknown slot')
                _money(i['price'], f'{name} item price', sets['money'])
                check(len(i['facts']) <= C.MAX_FACTS, f'{name} item {i["id"]}: too many facts')
                for fact in i['facts']:
                    _keys(fact, sets['fact'], f'{name} fact')
                    check(len(fact['value']) <= C.MAX_FACT_VALUE, f'{name} fact value over {C.MAX_FACT_VALUE}')
                check(i['url'].startswith(('http://', 'https://')), f'{name} item {i["id"]}: url scheme')
    cards = data['cards'].values() if isinstance(data['cards'], dict) else data['cards']
    for card in cards:
        _keys(card, C.CARD_KEYS, 'card')
        check(card['kind'] == 'board', 'card kind')
        check(len(card['hero']) <= C.MAX_HERO and None not in card['hero'], 'card hero')
    for row in data['rows']:
        _keys(row, C.ROW_KEYS, 'row')
        check(row['kind'] == 'board' and row['group'] == 'now' and row['actions'] == [], 'row kind/group/actions')
        _keys(row['sheet'], C.ROW_SHEET_KEYS, 'row.sheet')
        check(row['sheet']['kind'] == 'board', 'row.sheet kind')
    done = data['mission_done']
    check(done['kind'] == 'mission_done', 'done card kind')
    for b in done[C.DONE_CARD_BOARD_KEY]:
        _keys(b, C.DONE_BOARD_KEYS, 'done card board')


def _items(data):
    return [(name, o, i) for name, v in data['views'].items() for o in v['options'] for i in o['items']]


def scenario_v1_fixture_still_valid():
    _check_shapes(DATA, V1_SETS)


def scenario_v2_fixture_still_valid():
    _check_shapes(V2, V2_SETS)
    check(C.VIEW_KEYS_V2 - C.VIEW_KEYS_V1 == {'search_footers'}, 'v2 view adds search_footers only')
    check(C.ITEM_KEYS - C.ITEM_KEYS_V1 == {'checked', 'missing', 'check_note'}, 'item additions')
    check(C.MONEY_KEYS - C.MONEY_KEYS_V1 == {'source'} and C.FACT_KEYS - C.FACT_KEYS_V1 == {'source'}, 'source added')
    for name, view in V2['views'].items():
        check(isinstance(view['search_footers'], list) and all(isinstance(x, str) for x in view['search_footers']),
              f'{name}: search_footers is a list of strings')
    check(len(V2['views']['options']['search_footers']) == 1, 'the outfit board carries one footer')


def scenario_v2_sources_are_enumerated():
    check(C.FACT_SOURCES == ('page', 'search') and C.CHECKED == ('page', 'search'), 'enums')
    for name, o, i in _items(V2):
        check(i['checked'] in C.CHECKED, f'{name} {i["id"]}: checked')
        check(isinstance(i['missing'], list) and all(isinstance(m, str) for m in i['missing']), f'{i["id"]}: missing')
        for f in i['facts']:
            check(f['source'] in C.FACT_SOURCES, f'{i["id"]}: fact source')
        if i['price'] is not None:
            check(i['price']['source'] in C.FACT_SOURCES, f'{i["id"]}: price source')
        if i['checked'] == 'search':
            check(i['image'] is None, f'{i["id"]}: a search-only item has no photo (photos only from opened pages)')
            check(isinstance(i['check_note'], str) and i['check_note'].endswith(C.SHOWN_FROM_SEARCH),
                  f'{i["id"]}: a search-only item says why')
        else:
            check(i['check_note'] is None, f'{i["id"]}: a page-checked item has no check note')
        t = o['total']
        if t is not None:
            want = 'search' if any(x['price']['source'] == 'search' for x in o['items']) else 'page'
            check(t['source'] == want, f'{name} {o["id"]}: total source follows its parts')


def scenario_v2_fixture_covers_the_cases():
    v = V2['views']
    outfit = v['options']
    check(len(outfit['slots']) > 1, 'multi-slot board')
    check(any(all(i['checked'] == 'page' and i['facts'] and all(f['source'] == 'page' for f in i['facts'])
                  for i in o['items']) for o in outfit['options']), 'an option fully checked on the page')
    blocked = C.check_line('That store blocks automated readers.')
    check(any(i['checked'] == 'search' and i['check_note'] == blocked and i['image'] is None
              and i['price'] and i['price']['source'] == 'search' and i['missing'] == ['Ships']
              for _, _, i in _items(V2)), 'the search-only item from the plan')
    check(any(o['total'] and o['total']['source'] == 'search' for o in outfit['options']), 'a search total')
    sep = C.SEPARATOR
    check(outfit['summary_line'] == f'3 looks{sep}from {C.ABOUT_WORD} $118', outfit['summary_line'])
    check(v['compare']['summary_line'] == f'3 camps{sep}from $310', v['compare']['summary_line'])
    shown = {f['label'] for o in v['compare']['options'] for i in o['items'] for f in i['facts']}
    check(any(set(i['missing']) & shown for o in v['compare']['options'] for i in o['items']),
          'a compare cell another column shows and this one misses')
    phones = [f['source'] for o in v['contact']['options'] for i in o['items'] for f in i['facts']
              if f['label'] == C.PHONE_LABEL]
    check('page' in phones and 'search' in phones, 'a page phone and a search phone')
    hostile_fact = any('<script>' in f['value'] and "'" in f['value'] and '"' in f['value']
                       for _, _, i in _items(V2) for f in i['facts'])
    hostile_note = any(i['check_note'] and '<img' in i['check_note'] and "'" in i['check_note'] and '"' in i['check_note']
                       for _, _, i in _items(V2))
    check(hostile_fact and hostile_note, 'hostile strings in a fact value and a check note')


def scenario_check_and_missing_lines():
    check(C.check_line('That store blocks automated readers.') ==
          "Couldn't open the page (that store blocks automated readers). Shown from search.", 'blocked')
    check(C.check_line('The page took too long to read.') ==
          "Couldn't open the page (the page took too long to read). Shown from search.", 'slow page')
    check(C.check_line(C.NOT_IN_TIME) == 'Not checked in time. Shown from search.', 'not in time kept whole')
    check(C.check_line(C.NOT_THIS_ITEM) == 'The page did not show this item. Shown from search.', 'not this item')
    check(C.check_line(C.CHECKS_USED) == 'This mission has used its page checks. Shown from search.', 'checks used')
    check(C.check_line('HTTP 403 from the store.') == "Couldn't open the page (HTTP 403 from the store). Shown from search.",
          'an acronym keeps its case')
    check(C.check_line(None) == "Couldn't open the page. Shown from search.", 'no reason')
    check(C.missing_line([]) is None and C.missing_line(['Sizes', 'Ships']) == "Couldn't find: Sizes, Ships.", 'missing')


def scenario_image_paths_relative():
    paths = [i['image'] for d in (DATA, V2) for v in d['views'].values() for o in v['options'] for i in o['items'] if i['image']]
    paths += [p for d in (DATA, V2) for c in d['cards'] for p in c['hero']]
    paths += [i['image'] for v in V3['views'].values() for o in v['options'] for i in o['items'] if i['image']]
    paths += [p for c in V3['cards'].values() for p in c['hero']]
    check(paths, 'fixture has images')
    for p in paths:
        check(not p.startswith('/'), f'{p}: image paths are relative (ingress)')
        m = C.IMAGE_PATH.match(p)
        check(m, f'{p}: not an image route path')


def scenario_summary_lines_follow_the_rule():
    sep = C.SEPARATOR
    v = DATA['views']
    check(v['options']['summary_line'] == f'3 looks{sep}from $118', v['options']['summary_line'])
    check(v['compare']['summary_line'] == f'3 camps{sep}from $310', v['compare']['summary_line'])
    check(v['list']['summary_line'] == '3 things', v['list']['summary_line'])
    totals = [o['total'] for o in v['options']['options']]
    check(totals[1] is None, 'an option missing a price has a null total')
    check(totals[0] == {'amount': 118, 'currency': 'USD'}, 'look 1 total is the sum of its prices')
    totals = [o['total'] for o in V2['views']['options']['options']]
    check(totals == [{'amount': 124, 'currency': 'USD', 'source': 'page'},
                     {'amount': 118, 'currency': 'USD', 'source': 'search'}, None], totals)


def scenario_deep_links():
    for d in (DATA, V2, V3):
        links = d['deep_links']
        m = C.DEEP_LINK.match(links['good'])
        check(m and m.group(1) == d['views']['options']['project_id'] and m.group(2) == d['views']['options']['id'],
              'good deep link parses to project and board')
        for bad in links['bad']:
            check(not C.DEEP_LINK.match(bad), f'{bad} must not parse')


def scenario_fixture_carries_hostile_strings():
    for d in (DATA, V2):
        o3 = d['views']['options']['options'][2]
        check('<script>' in o3['title'] and "'" in o3['title'] and '"' in o3['title'], 'option 3 title is hostile')
        check(any("'" in i['store'] and '<b>' in i['store'] for i in o3['items']), 'a hostile store name')


# ---- version 3 (slice 2: boards you answer) ----

def scenario_v3_fixture_matches_keys():
    _check_shapes(V3, V3_SETS)
    check(C.VIEW_KEYS_V3 - C.VIEW_KEYS_V2 == {'search', 'rounds', 'combine_with', 'purchase', 'dropped_count'}, 'v3 view keys')
    check(C.OPTION_KEYS - C.OPTION_KEYS_V2 == {'poll', 'mine', 'dropped'}, 'v3 option keys')
    check(C.CAN_KEYS - C.CAN_KEYS_V2 == {'combine'}, 'v3 can adds combine')
    check(C.POLL_KEYS == {'like', 'drop'} and C.REACTIONS == ('like', 'drop'), 'reactions')
    for name, v in V3['views'].items():
        _keys(v['search'], C.SEARCH_KEYS_V3, f'{name}.search')
        check(isinstance(v['search']['used'], int) and isinstance(v['search']['cap'], int), f'{name}: used/cap ints')
        slot_ids = {s['id'] for s in v['slots']}
        item_ids = {i['id'] for o in v['options'] for i in o['items']}
        option_ids = {o['id'] for o in v['options']}
        indexes = [r['index'] for r in v['rounds']]
        check(indexes and indexes == list(range(len(indexes))), f'{name}: rounds indexed from 0')
        for r in v['rounds']:
            _keys(r, C.ROUND_KEYS, f'{name} round')
            check(isinstance(r['started_at'], (int, float)) and isinstance(r['live'], bool), f'{name}: round types')
        for o in v['options']:
            _keys(o['poll'], C.POLL_KEYS, f'{name} {o["id"]} poll')
            check(o['round'] in indexes, f'{name} {o["id"]}: round index exists')
            check(o['mine'] in (None,) + C.REACTIONS, f'{name} {o["id"]}: mine')
            check(o['dropped'] == bool(o['poll']['drop']), f'{name} {o["id"]}: dropped follows the drops')
        check(v['dropped_count'] == sum(o['dropped'] for o in v['options']), f'{name}: dropped_count')
        for c in v['combine_with']:
            _keys(c, C.COMBINE_KEYS, f'{name} combine_with')
            check(c['id'] != v['id'], f'{name}: combine_with excludes itself')
        if v['purchase'] is not None:
            _keys(v['purchase'], C.PURCHASE_KEYS_V3, f'{name} purchase')
            check(v['purchase']['option_id'] in option_ids, f'{name}: purchase names an option')
        if v['copied_from'] is not None:
            _keys(v['copied_from'], C.COPIED_KEYS, f'{name} copied_from')
        if v['layout'] == 'options' and len(v['slots']) > 1:
            check(not v['shortlist'] and set(v['keeps']) <= slot_ids, f'{name}: multi-slot boards keep per slot')
            for sid, iid in v['keeps'].items():
                check(any(i['id'] == iid and i['slot_id'] == sid for o in v['options'] for i in o['items']),
                      f'{name}: kept {iid} sits in slot {sid}')
        else:
            check(not v['keeps'] and set(v['shortlist']) <= item_ids, f'{name}: single-slot boards shortlist')
        for oid, by in v['reactions'].items():
            check(oid in option_ids and all(r in C.REACTIONS for r in by.values()), f'{name}: reactions')
        can = v['can']
        check(can['find_more'] == (v['search']['state'] != 'off'), f'{name}: can.find_more follows search')
        check(can['combine'] == bool(v['combine_with']), f'{name}: can.combine follows combine_with')
        check(not can['commit'] or v['commit'] == 'buy', f'{name}: commit only on buy boards')
    outfit = V3['views']['options']
    for c in V3['cards'].values():
        if c['board_id'] == outfit['id']:
            check(c['kept'] == len(outfit['keeps']) + len(outfit['shortlist']), 'card kept counts the tray')


def scenario_v3_search_states_have_labels():
    check(set(C.SEARCH_LABELS) == set(C.SEARCH_STATES), 'every state has a label entry')
    check(C.SEARCH_LABELS == {'room': 'Find more', 'over_child': 'Ask a parent for more',
                              'over_adult': "Find more (over today's limit)", 'live': 'Finding more…',
                              'asked': 'Asked a parent', 'off': None}, C.SEARCH_LABELS)
    samples = V3['search_samples']
    check(set(samples) == set(C.SEARCH_STATES), 'one sample per state')
    for state, s in samples.items():
        _keys(s, C.SEARCH_KEYS_V3, f'sample {state}')
        check(s['state'] == state and s['label'] == C.SEARCH_LABELS[state], f'sample {state} label')
        check((s['note'] is not None) == (state == 'off') and (s['link'] is not None) == (state == 'off'),
              f'sample {state}: note and link only when off (parent viewer)')
    views = V3['views']
    states = {name: v['search']['state'] for name, v in views.items()}
    check(states == {'options': 'over_child', 'options_parent': 'over_adult', 'compare': 'off',
                     'contact': 'room', 'list': 'live'}, states)
    off = views['compare']['search']
    check(off['label'] is None and off['note'] and not off['link'].startswith('/') and '#' in off['link'],
          'off for a parent: no label, a note and a relative page#anchor link')
    for name, v in views.items():
        if v['search']['state'] != 'off':
            check(v['search']['note'] is None and v['search']['link'] is None, f'{name}: no note unless off')
    check(any(r['live'] for r in views['list']['rounds']), 'live state comes with a live round')


def scenario_v3_copy_constants_format():
    sep = C.SEPARATOR
    check(C.STALE == 'The board changed; look again.', 'stale')
    check(C.FIND_MORE_CONFIRM.format(n=6) == "Today's 6 rounds are used. Run one more?", 'confirm')
    check(C.ASK_CARD.format(name='Avery', noun='looks', title='Concert outfit') ==
          'Avery wants more looks for Concert outfit', 'ask card')
    check((C.ASK_APPROVE, C.ASK_DISMISS) == ('Approve', 'Not now'), 'ask buttons')
    check(C.round_note(2, 'looks') == '2 more looks', 'round card')
    check(C.round_note(3, 'looks', ['Dress or top', 'Heels 2"']) ==
          '3 more looks around your kept dress or top and heels 2"', 'round card with kept roles')
    check(C.round_note(3, 'looks', ['Top', 'Skirt', 'Heels']) ==
          '3 more looks around your kept top, skirt and heels', 'three roles')
    check(C.join_and([]) == '' and C.join_and(['a']) == 'a' and C.join_and(['a', 'b']) == 'a and b', 'join_and')
    check(C.DROPPED_FOLD.format(n=2) == 'Dropped (2)' and C.BRING_BACK == 'Bring back', 'dropped fold')
    check(C.COPY_LABEL == 'Make my own copy', 'copy label')
    check(C.COPIED_FROM.format(title='Concert outfit') == 'Copied from: Concert outfit', 'copied from')
    check(C.COMBINE_LABEL == 'Combine with…', 'combine label')
    check(C.COMBINE_ROUND_NOTE.format(title='Concert shoes') == 'From Concert shoes', 'combine round note')
    check(C.COMBINED_INTO.format(title='Concert outfit') == 'Combined into Concert outfit', 'combined into')
    check('{source}' in C.COMBINE_CONFIRM and '{target}' in C.COMBINE_CONFIRM, 'combine confirm names both boards')
    check(C.SINGLE_ITEM_REFUSAL == 'Each option on this board is a full set; add the pieces that go with it.', 'refusal')
    check((C.BUY_LOOK, C.BUY_ONE) == ('Buy this look', 'Buy this'), 'buy labels')
    check(C.BUY_LINE.format(name='Sam', option='Look 1') == 'Sam chose Look 1 to buy.', 'buy line')
    check(C.OPEN_AT.format(store='Demo Shoes') == 'Open at Demo Shoes', 'open at')
    check(C.SEARCHED_ON_GOOGLE == 'Searched on Google', 'footer label')
    check(C.FOOTER_SANDBOX == 'allow-popups allow-popups-to-escape-sandbox' and 'allow-scripts' not in C.FOOTER_SANDBOX,
          'footer sandbox')
    check(C.FOOTER_BASE == '<base target="_blank">', 'footer base')
    check(C.COUNT_LINE_SETS.format(n=4, noun='looks', m=8, c=6, u=2) ==
          f'4 looks{sep}8 pieces: 6 checked on the store page, 2 from search only.', 'count line sets')
    check(C.COUNT_LINE_ONE.format(n=3, noun='dresses', c=2, u=1) ==
          '3 dresses: 2 checked on the store page, 1 from search only.', 'count line one')
    check(C.poll_line({'like': ['Avery', 'Sam'], 'drop': ['Riley']}) == f'♥ Avery{sep}♥ Sam', 'poll line')
    check(C.poll_line({'like': [], 'drop': []}) == '', 'empty poll')
    lines = V3['count_lines']
    check(lines['sets'] == f'5 looks{sep}12 pieces: 8 checked on the store page, 4 from search only.', lines['sets'])
    check(lines['one'] == '3 plumbers: 1 checked on the store page, 2 from search only.', lines['one'])
    for name in ('STALE', 'FIND_MORE_CONFIRM', 'ASK_CARD', 'ROUND_CARD', 'ROUND_CARD_KEPT', 'DROPPED_FOLD', 'BRING_BACK',
                 'COPY_LABEL', 'COPIED_FROM', 'COMBINE_LABEL', 'COMBINE_ROUND_NOTE', 'COMBINED_INTO',
                 'SINGLE_ITEM_REFUSAL', 'BUY_LOOK', 'BUY_ONE', 'BUY_LINE', 'OPEN_AT', 'SEARCHED_ON_GOOGLE',
                 'COUNT_LINE_SETS', 'COUNT_LINE_ONE'):
        check(isinstance(getattr(C, name), str), f'{name} is a copy constant')


def scenario_v3_fixture_covers_the_cases():
    views = V3['views']
    kid, parent = views['options'], views['options_parent']
    check(kid['id'] == parent['id'] and kid['options'] == parent['options'], 'one board, two viewers')
    check(kid['slots'][-1]['role'] == 'Dress' and len(kid['rounds']) == 2, 'second round adds a Dress slot')
    check(any(o['round'] == 1 and any(i['slot_id'] == 's4' for i in o['items']) for o in kid['options']),
          'a round-1 option fills the new slot')
    check(any(len(o['poll']['like']) == 2 for o in kid['options']), 'an option liked by two people')
    check(kid['dropped_count'] == 1, 'one dropped option')
    check(len(kid['keeps']) == 2, 'a keep on two slots')
    kept = set(kid['keeps'].values())
    check(sum(1 for o in kid['options'] for i in o['items'] if i['id'] in kept) > len(kept),
          'a round reuses kept items by id')
    check(kid['combine_with'] and kid['purchase'], 'a combine target and a purchase')
    check(kid['can'] == {'react': True, 'keep': True, 'find_more': True, 'copy': True, 'combine': True, 'commit': False},
          kid['can'])
    check(parent['can']['commit'] is True, 'a parent on a buy board can commit')
    check(views['compare']['copied_from'] == {'title': 'Summer day camps', 'board_id': None, 'project_id': None},
          'a copy whose source the viewer cannot see')
    check(views['compare']['can']['copy'] is False, 'no copy of a private copy')
    check(len(views['compare']['shortlist']) == 2, 'a compare shortlist')
    check(any(i['checked'] == 'search' and i['image'] is None and i['missing'] and i['check_note']
              for _, _, i in _items(V3)), 'a v2 search-only item')
    check(len(kid['search_footers']) == 2, 'one footer per round')
    check(any(r['note'] and '<img' in r['note'] and "'" in r['note'] and '"' in r['note'] for r in kid['rounds']),
          'a hostile round note')
    names = [n for o in kid['options'] for k in C.REACTIONS for n in o['poll'][k]]
    check(any('<b>' in n and "'" in n and '"' in n for n in names), 'a hostile poll name')
    cards = V3['cards']
    check(cards['round']['note'] == C.round_note(2, 'looks', ['Tights', 'Heels 2"']), cards['round']['note'])
    check(cards['combined']['note'] == C.COMBINED_INTO.format(title=kid['title']), 'combined card note')
    check(kid['summary_line'] == f'5 looks{C.SEPARATOR}from {C.ABOUT_WORD} $90', kid['summary_line'])

def scenario_v3_fixture_still_valid():
    _check_shapes(V3, V3_SETS)
    check(C.SEARCH_KEYS - C.SEARCH_KEYS_V3 == {'reason'} and C.PURCHASE_KEYS - C.PURCHASE_KEYS_V3 == {'items'},
          'v4 adds search.reason and purchase.items only')


def scenario_v4_fixture_matches_keys():
    _check_shapes(V4, V4_SETS)
    check(C.VIEW_KEYS - C.VIEW_KEYS_V3 == {'tray'}, 'v4 view adds tray only')
    for name, v in V4['views'].items():
        _keys(v['search'], C.SEARCH_KEYS, f'{name}.search')
        check(v['search']['reason'] in C.SEARCH_REASONS, f'{name}: search reason')
        _keys(v['tray'], C.TRAY_KEYS, f'{name}.tray')
        option_ids = {o['id'] for o in v['options']}
        item_ids = {i['id'] for o in v['options'] for i in o['items']}
        if v['purchase'] is not None:
            p = v['purchase']
            _keys(p, C.PURCHASE_KEYS, f'{name} purchase')
            check(p['option_id'] is None or p['option_id'] in option_ids, f'{name}: purchase option')
            check(p['items'] and set(p['items']) <= item_ids, f'{name}: purchase items are board items')
            if p['option_id']:
                bought = next(o for o in v['options'] if o['id'] == p['option_id'])
                check(p['items'] == [i['id'] for i in bought['items']], f'{name}: an option buy lists its items')
    mixed = V4['views']['mixed']
    shapes = {tuple(sorted(i['slot_id'] for i in o['items'])) for o in mixed['options']}
    check(len(shapes) == 2 and len(mixed['slots']) == 5, 'two shapes on one board, slots are the union')
    check({s['id'] for s in mixed['slots']} == {sid for shape in shapes for sid in shape}, 'every slot is used')
    check(mixed['purchase']['option_id'] is None, 'a kept look bought')
    check(any(f['label'] == C.FIT_LABEL for o in mixed['options'] for i in o['items'] for f in i['facts']),
          'a For fact')


def scenario_v4_tray_states_and_actions():
    samples = V4['tray_samples']
    check({s['tray']['state'] for s in samples.values()} >= {'none', 'partial', 'mixed', 'complete', 'blocked'},
          'every multi-slot tray state is sampled')
    for name, s in list(samples.items()) + [(n, {'tray': v['tray'], 'viewer': None}) for n, v in V4['views'].items()]:
        t = s['tray']
        _keys(t, C.TRAY_KEYS, f'tray {name}')
        check(t['state'] in C.TRAY_STATES and t['action'] in C.TRAY_ACTIONS, f'{name}: state/action enums')
        check(isinstance(t['shape'], list) and isinstance(t['pieces'], int), f'{name}: shape list, pieces int')
        _money(t['total'], f'{name} tray total', C.MONEY_KEYS)
        check(t['total'] is None or t['state'] == 'complete', f'{name}: total only when complete')
        if t['state'] in ('none', 'shortlist'):
            check(t['line'] is None and t['shape'] == [], f'{name}: no line or shape')
        if t['state'] == 'partial':
            check(t['line'] == C.TRAY_PARTIAL.format(k=t['pieces'], n=len(t['shape'])) and t['action'] == 'find_more',
                  f'{name}: partial line {t["line"]!r}')
        if t['state'] == 'mixed':
            check(t['line'] == C.TRAY_MIXED and t['action'] is None, f'{name}: mixed')
        if t['state'] == 'blocked':
            check(t['line'] == C.SEARCH_OFF and t['action'] is None, f'{name}: blocked uses the off line')
        if t['state'] == 'complete':
            want = (C.TRAY_COMPLETE.format(n=t['pieces'], total=C.money_text(t['total'])) if t['total']
                    else C.TRAY_COMPLETE_NO_PRICE.format(n=t['pieces']))
            check(t['line'] == want, f'{name}: complete line {t["line"]!r}')
    check(samples['complete_parent']['tray']['action'] == 'buy', 'a parent buys a complete look')
    check(samples['complete_child']['tray']['action'] == 'ask_buy', 'a child asks a parent to buy')
    check(samples['asked_buy_child']['tray']['action'] == 'asked_buy', 'an asked child sees Asked a parent')
    check(samples['bought_parent']['tray']['action'] == 'bought' and samples['bought_child']['tray']['action'] == 'bought',
          'a kept look already chosen to buy shows Chosen to buy for everyone')
    check(V4['views']['mixed']['tray']['action'] == 'bought', 'the mixed view bought its kept look')
    check(C.BOUGHT_LABEL == 'Chosen to buy', 'bought label')
    check(samples['complete_parent']['tray']['line'] == 'Your look: 3 pieces, about $95.39.',
          samples['complete_parent']['tray']['line'])
    check(samples['mixed_parent']['tray']['shape'] == ['m0', 'm3', 'm4'], 'closest-shape tie goes to fewer slots')
    check(samples['partial_parent']['tray']['line'] == 'Kept 2 of 3 pieces. Find more fills the rest.', 'partial copy')
    month = V4['search_samples']['over_adult_month']
    check(month['label'] == C.SEARCH_LABEL_MONTH and month['reason'] == 'month', 'month label')
    check(V4['search_samples']['over_child_month']['label'] == C.SEARCH_LABELS['over_child'], 'child month label')
    off, off_child = V4['search_samples']['off'], V4['search_samples']['off_child']
    check(off['note'] == C.SEARCH_OFF and off['link'] and off_child['note'] == C.SEARCH_OFF and off_child['link'] is None,
          'off: the note for everyone, the link for a parent only')
    for name, s in V4['search_samples'].items():
        _keys(s, C.SEARCH_KEYS, f'sample {name}')
        check(s['state'] == 'off' or (s['note'] is None and s['link'] is None), f'{name}: note only when off')


def scenario_left_off_line_examples():
    for noun, count, reasons, line in V4['left_off_samples']:
        check(C.left_off_line(noun, count, reasons) == line, (C.left_off_line(noun, count, reasons), line))
    check(list(C.LEFT_OFF_REASONS) == ['no_url', 'no_record', 'no_slot', 'wrong_fit', 'one_piece', 'same_slot', 'text'],
          'reason order')
    check(C.left_off_line('looks', 2, {'no_slot': 0, 'no_url': 1, 'one_piece': 1}) ==
          'Left off: 2 looks (no store page for 1 piece, 1 with one piece).', 'zero counts skipped')
    check(C.FIT_REFUSAL.format(option=2, slot=2, role='Shirt', fit="Men's", who='girl') ==
          "Option 2, slot 2 (Shirt): the page says Men's; this is for a girl.", 'fit refusal')


def scenario_money_text_about():
    check(C.money_text({'amount': 113.39, 'currency': 'USD', 'source': 'search'}) == 'about $113.39', 'about')
    check(C.money_text({'amount': 40.0, 'currency': 'USD', 'source': 'page'}) == '$40', 'whole dollars')
    check(C.money_text({'amount': 118, 'currency': 'EUR', 'source': None}) == '118 EUR', 'other currency')
    check(C.TRAY_COMPLETE.format(n=4, total='about $113.39') == 'Your look: 4 pieces, about $113.39.', 'owner example')
    for name in ('TRAY_PARTIAL', 'TRAY_MIXED', 'TRAY_COMPLETE', 'TRAY_COMPLETE_NO_PRICE', 'ASK_BUY', 'ASKED_BUY',
                 'ASK_BUY_CARD', 'BUY_KEPT_LINE', 'REMOVE', 'SEARCH_LABEL_MONTH', 'FIND_MORE_CONFIRM_MONTH',
                 'SEARCH_OFF', 'LEFT_OFF', 'FIT_REFUSAL', 'FIT_LABEL'):
        check(isinstance(getattr(C, name), str), f'{name} is a copy constant')
    check(C.ASK_BUY_CARD.format(name='Avery', title='Band concert outfit') ==
          'Avery wants to buy this look for Band concert outfit', 'ask buy card')
    check(V4['cards']['ask_buy']['note'] == C.ASK_BUY_CARD.format(name='Avery', title='Band concert outfit'), 'ask card')


SCENARIOS = [v for k, v in list(globals().items()) if k.startswith('scenario_')]
if __name__ == '__main__':
    failed = 0
    for fn in SCENARIOS:
        try:
            fn()
            print('PASS', fn.__name__)
        except Exception:
            failed += 1
            print('FAIL', fn.__name__)
            traceback.print_exc()
    raise SystemExit(bool(failed))
