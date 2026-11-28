"""The presentation-board contract: the shared fixtures keep the agreed shapes.

Server and renderers both build against tests/fixtures/board_view_v2.json; this
test holds that fixture to services/boards_contract.py so neither side drifts.
tests/fixtures/board_view_v1.json stays as the slice-1 sample (the *_V1 key
sets): a stored slice-1 board must still render unchanged.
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
V1_SETS = dict(view=C.VIEW_KEYS_V1, item=C.ITEM_KEYS_V1, money=C.MONEY_KEYS_V1, fact=C.FACT_KEYS_V1)
V2_SETS = dict(view=C.VIEW_KEYS, item=C.ITEM_KEYS, money=C.MONEY_KEYS, fact=C.FACT_KEYS)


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
        _keys(view['can'], C.CAN_KEYS, f'{name}.can')
        check(not any(view['can'].values()), f'{name}: slice 1 draws no controls, can must be all false')
        slot_ids = set()
        for s in view['slots']:
            _keys(s, C.SLOT_KEYS, f'{name} slot')
            slot_ids.add(s['id'])
        for o in view['options']:
            _keys(o, C.OPTION_KEYS, f'{name} option {o.get("id")}')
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
    for card in data['cards']:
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


def scenario_v2_fixture_matches_keys():
    _check_shapes(V2, V2_SETS)
    check(C.VIEW_KEYS - C.VIEW_KEYS_V1 == {'search_footers'}, 'view adds search_footers only')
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
    for d in (DATA, V2):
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
