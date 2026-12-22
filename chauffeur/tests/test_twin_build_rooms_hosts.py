"""Offline rooms-read regressions using invented walls and openings only."""
import copy
import math
import os
from pathlib import Path
import sys
import tempfile
import traceback
from unittest.mock import patch

os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='twin_rooms_hosts_')
os.environ.pop('HA_BASE_URL', None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from services import twin_build as tb, twin_store as ts
import test_twin_build as engine


def run_rooms(start, end, openings=None):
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
                return {'rooms': [], **({'openings': openings} if openings is not None else {}),
                        'walls': [dict(id='detail', level='L1',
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
        and abs(w['from'][0] - 10) <= 1 and abs(w['to'][0] - 10) <= 1)
    for i, first in enumerate(intervals):
        for second in intervals[i + 1:]:
            assert min(first[1], second[1]) - max(first[0], second[0]) <= .01, intervals
    # Keep useful uncovered ends, but discard sub-foot stubs before snapping.
    lo, hi = min(0, start[1], end[1]), max(30, start[1], end[1])
    expected = [lo if lo <= -1 else 0, hi if hi >= 31 else 30]
    assert math.dist([intervals[0][0], intervals[-1][1]], expected) <= .01, intervals
    assert all(end - start >= 1 for start, end in intervals), intervals


def test_parallel_wall_two_feet_away_stays_whole():
    house, _ = run_rooms([12, 0], [12, 30])
    interior = [w for w in house['walls'] if not w['exterior'] and w['level'] == 'L1']
    assert len(interior) == 2, interior
    assert any(w['from'] == [12, 0] and w['to'] == [12, 30]
               and w['state'] == 'settled' for w in interior), interior


def test_ghost_opening_hosts_match_context_and_merge():
    for states in (('ghost',), ('settled',), ('ghost', 'settled')):
        host = dict(id='host', level='L1', state='settled', exterior=False,
                    height=9, thickness=.5, src={'step': 'draft'},
                    **{'from': [10, 0], 'to': [10, 30]})
        house = {'id': 'house', 'levels': [], 'walls': [copy.deepcopy(host)], 'rooms': [],
                 'openings': [dict(wall='host', state=state) for state in states]}
        build = {'existing': True, 'inputs': {'building': {'id': 'house'}}}
        step = tb._step('draft_rooms')
        with patch.object(tb, '_draft_pages', return_value=[]), \
                patch.object(ts, 'current', return_value={'buildings': [house]}):
            _, context, _ = tb._images_context(build, step)
        shown = {w['id'] for w in context['settled']['walls']}
        assert shown == ({'host'} if 'settled' in states else set()), (states, shown)
        fragment = {'rooms': [], 'walls': [dict(id='read', level='L1', exterior=False,
            height=9, thickness=.5, **{'from': [10, 34], 'to': [10, 0]})]}
        tb._merge_draft(build, step, fragment, house, tombstones=[])
        if 'host' in shown:
            assert house['walls'][0] == host, house['walls']
            assert len(house['walls']) == 2, house['walls']
            assert house['walls'][1]['from'] == [10, 34] and house['walls'][1]['to'] == [10, 30]
        else:
            assert len(house['walls']) == 1, house['walls']
            assert house['walls'][0]['from'] == [10, 34] and house['walls'][0]['to'] == [10, 0], house['walls']


def test_crossing_wall_within_distance_tolerance_is_not_a_retrace():
    host = dict(level='L1', **{'from': [0, 0], 'to': [0, 2]})
    angle = math.radians(15)
    wall = dict(id='crossing', level='L1', **{'from': [-2 * math.sin(angle), 1 - 2 * math.cos(angle)],
                                           'to': [2 * math.sin(angle), 1 + 2 * math.cos(angle)]})
    assert tb._rooms_wall_remainders([wall], [host]) == [wall]


def test_rooms_wall_near_ghost_exterior_does_not_clear_settled_exterior():
    settled = dict(id='outside', level='L1', exterior=True, state='settled',
        src={'step': 'draft'}, **{'from': [0, 0], 'to': [20, 0]})
    ghost = dict(settled, id='ghost', state='ghost', **{'from': [0, 10], 'to': [10, 10]})
    house = dict(walls=[copy.deepcopy(settled), copy.deepcopy(ghost)],
                 rooms=[], openings=[])
    fragment = dict(rooms=[], walls=[dict(id='read', level='L1', exterior=False,
        height=9, thickness=.5, **{'from': [0, 10.5], 'to': [20, 10.5]})])
    tb._merge_draft({'existing': True}, tb._step('draft_rooms', level='L1'), fragment,
                    house, tombstones=[])
    assert next(w for w in house['walls'] if w['id'] == 'outside') == settled
    assert next(w for w in house['walls'] if w['id'] == 'ghost') == ghost
    assert any(not w['exterior'] and w['state'] == 'settled' for w in house['walls']), house['walls']


def test_rooms_context_includes_opening_hosts():
    _, contexts = run_rooms([10, 15], [10, 0])
    assert contexts
    for settled in contexts:
        for opening in settled['openings']:
            host = next((w for w in settled['walls'] if w['id'] == opening['wall']), None)
            assert host is not None and host['state'] == 'settled', (opening, settled['walls'])


def test_new_room_opening_survives_reversed_retraced_host():
    house, _ = run_rooms([10, 30], [10, 0], [
        dict(id='closet', wall='detail', kind='bifold', at=17, width=3, sill=0, head=7)])
    assert len(house['openings']) == 3, house['openings']
    opening = next(o for o in house['openings'] if o['kind'] == 'bifold')
    assert opening['state'] == 'settled' and math.isclose(opening['at'], 13), opening


def test_read_opening_recovers_when_its_wall_returns():
    wall = dict(id='host', level='L1', height=9, state='settled', exterior=False,
                **{'from': [10, 0], 'to': [10, 30]})
    why = 'This door lost its wall; place it again.'
    opening = dict(id='door', wall='host', kind='door', at=20, width=3, sill=0, head=7,
                   state='ghost', position=[1, 2], ghost_by='hosts', hosts_why=why,
                   why=why, src={'step': 'draft'},
                   read_geometry={'from': [10, 3.5], 'to': [10, 6.5]})
    person = dict(opening, id='person', src={'person': True})
    house = dict(walls=[wall], rooms=[], levels=[], openings=[opening, person],
                 flags=[{'piece': 'door', 'text': why}])
    tb._check_draft_rooms(house, tb._step('draft_rooms'))
    assert (opening['state'], opening['at']) == ('settled', 5), opening
    assert not house['flags'] and person['state'] == 'ghost'


def test_rooms_reread_only_shows_openings_it_should_skip():
    wall = dict(id='host', level='L1', state='settled', exterior=False)
    step = tb._step('draft_rooms', level='L1')
    openings = [dict(id='owned', wall='host', src={'step': step['id']}),
                dict(id='person', wall='host', src={'step': step['id'], 'person': True}),
                dict(id='draft', wall='host', src={'step': 'draft'})]
    house = dict(id='house', walls=[wall], levels=[], openings=openings)
    build = {'inputs': {'building': {'id': 'house'}}}
    with (patch.object(tb, '_draft_pages', return_value=[]),
          patch.object(ts, 'current', return_value={'buildings': [house]})):
        _, context, _ = tb._images_context(build, step)
    assert [o['id'] for o in context['settled']['openings']] == ['person', 'draft']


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
    noisy = (([10.5, 30], [10.5, 0]), ([9.9, 0], [10.1, 30]),
             ([10.2, 34], [10.2, 0]), ([10, 30.05], [10, 0]))
    tests.extend(('noisy_rooms_host_' + str(pair), lambda pair=pair: check_openings(*pair))
                 for pair in noisy)
    tests.append(('parallel_wall_two_feet_away_stays_whole', test_parallel_wall_two_feet_away_stays_whole))
    tests.append(('ghost_opening_hosts_match_context_and_merge', test_ghost_opening_hosts_match_context_and_merge))
    tests.append(('crossing_wall_within_distance_tolerance_is_not_a_retrace',
                  test_crossing_wall_within_distance_tolerance_is_not_a_retrace))
    tests.append(('rooms_context_includes_opening_hosts', test_rooms_context_includes_opening_hosts))
    tests.append(('new_room_opening_survives_reversed_retraced_host',
                  test_new_room_opening_survives_reversed_retraced_host))
    tests.append(('read_opening_recovers_when_its_wall_returns',
                  test_read_opening_recovers_when_its_wall_returns))
    tests.append(('rooms_reread_only_shows_openings_it_should_skip',
                  test_rooms_reread_only_shows_openings_it_should_skip))
    tests.append(('multiple_diagonal_hosts_and_reread', test_multiple_diagonal_hosts_and_reread))
    tests.append(('rooms_wall_near_ghost_exterior_does_not_clear_settled_exterior',
                  test_rooms_wall_near_ghost_exterior_does_not_clear_settled_exterior))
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
