"""Offline rooms-read regressions using invented walls and openings only."""
import copy
import math
import os
from pathlib import Path
import sys
import tempfile
import traceback

os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='twin_rooms_hosts_')
os.environ.pop('HA_BASE_URL', None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from services import twin_build as tb, twin_store as ts
import test_twin_build as engine


def run_rooms(start, end):
    engine._fresh()
    source = ts.save_source('drawing', 'invented.pdf', engine._pdf(1))
    ts.set_page_roles([dict(source=source, page=1, role='floor', level='Main', building='house')])
    draft = engine.draft_answer([[.2, .1], [.7, .1], [.7, .5], [.2, .5]])
    draft['building']['walls'].append(dict(id='partition', level='L1',
        **{'from': [10, 0], 'to': [10, 30]}, height=9, thickness=.5, exterior=False))
    draft['building']['openings'] = [dict(id=kind, wall='partition', kind=kind,
        at=at, width=width, sill=0, head=7)
        for kind, at, width in (('door', 5, 3), ('passage', 20, 4))]
    contexts = []

    class Reader(engine.Reader):
        def __call__(self, kind, images, context, *, run, step):
            if kind == 'outline':
                return {'error': 'Skip disposable first look'}
            if kind == 'draft':
                return copy.deepcopy(draft)
            if kind == 'draft_rooms':
                contexts.append(copy.deepcopy(context['settled']))
                return {'rooms': [], 'walls': [dict(id='detail', level='L1',
                    **{'from': start, 'to': end}, height=9, thickness=.5, exterior=False)]}
            return super().__call__(kind, images, context, run=run, step=step)

    bid = tb.start({'part': 'house'}, reader=Reader(), inline=True)
    assert engine._accept_all(bid)['state'] == 'done'
    house = next(h for h in ts.current()['buildings'] if h['id'] == 'house')
    return house, contexts


def check_openings(start, end):
    house, contexts = run_rooms(start, end)
    assert len(house['openings']) == 2, house['openings']
    before = next(w for w in contexts[0]['walls'] if not w['exterior'])
    after = next(w for w in house['walls'] if w['id'] == before['id'])
    for key in ('from', 'to', 'src', 'height', 'thickness'):
        assert after[key] == before[key], (key, before, after)
    for opening in house['openings']:
        wall = next(w for w in house['walls'] if w['id'] == opening['wall'])
        assert wall['level'] == 'L1' and not wall['exterior'], wall
        assert opening['state'] == wall['state'] == 'settled', (opening, wall)
        geom = tb._geometry(opening, 'opening', house)
        center = [sum(geom[k][i] for k in ('from', 'to')) / 2 for i in (0, 1)]
        assert math.dist(center, [10, 5 if opening['kind'] == 'door' else 20]) <= .01, center
    intervals = sorted(sorted((w['from'][1], w['to'][1])) for w in house['walls']
        if not w['exterior'] and w['level'] == 'L1'
        and abs(w['from'][0] - 10) <= .01 and abs(w['to'][0] - 10) <= .01)
    for i, first in enumerate(intervals):
        for second in intervals[i + 1:]:
            assert min(first[1], second[1]) - max(first[0], second[0]) <= .01, intervals
    # Trimming retains both uncovered ends; it must not discard useful detail.
    expected = sorted((0, 30, start[1], end[1]))
    assert intervals[0][0] == expected[0] and intervals[-1][1] == expected[-1], intervals


def test_rooms_context_includes_opening_hosts():
    _, contexts = run_rooms([10, 15], [10, 0])
    assert contexts
    for settled in contexts:
        for opening in settled['openings']:
            host = next((w for w in settled['walls'] if w['id'] == opening['wall']), None)
            assert host is not None and host['state'] == 'settled', (opening, settled['walls'])


def test_multiple_diagonal_hosts_and_reread():
    for reverse in (False, True):
        hosts = [dict(id=f'host-{i}', level='L1', state='settled', exterior=False,
                      height=9, thickness=.5, src={'step': 'draft'},
                      **{'from': [a, a], 'to': [b, b]})
                 for i, (a, b) in enumerate(((0, 4), (6, 8)))]
        house = {'walls': copy.deepcopy(hosts), 'rooms': [],
                 'openings': [dict(wall=w['id'], state='settled') for w in hosts]}
        start, end = ([10, 10], [-1, -1]) if reverse else ([-1, -1], [10, 10])
        fragment = {'rooms': [], 'walls': [dict(id='read', level='L1', exterior=False,
            height=9, thickness=.5, **{'from': start, 'to': end})]}
        original = copy.deepcopy(fragment)
        step = tb._step('draft_rooms')
        step['reread'] = True
        for attempt in range(2):
            tb._merge_draft({'existing': True}, step, fragment, house, tombstones=[])
            assert house['walls'][:2] == hosts
            assert sorted(sorted((round(w['from'][0], 6), round(w['to'][0], 6))) for w in house['walls']) == [
                [-1, 0], [0, 4], [4, 6], [6, 8], [8, 10]], house['walls']
            assert len({w['id'] for w in house['walls']}) == 5
            ids = {w['id'] for w in house['walls']}
            if attempt == 0:
                first_ids = ids
            else:
                assert ids == first_ids, 'reread must preserve fragment identities'
        assert fragment == original, 'the cached answer must remain untouched'


if __name__ == '__main__':
    failed = 0
    cases = ((15, 0), (30, 0), (0, 34), (34, 0), (34, 2), (32, -1))
    tests = [('rooms_host_' + str(pair), lambda pair=pair: check_openings([10, pair[0]], [10, pair[1]]))
             for pair in cases]
    tests.append(('rooms_context_includes_opening_hosts', test_rooms_context_includes_opening_hosts))
    tests.append(('multiple_diagonal_hosts_and_reread', test_multiple_diagonal_hosts_and_reread))
    for name, test in tests:
        try:
            test()
            print('PASS', name)
        except Exception:
            failed += 1
            print('FAIL', name)
            traceback.print_exc()
    print(f'{len(tests) - failed}/{len(tests)} passed')
    sys.exit(bool(failed))
