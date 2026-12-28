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
from services import twin_build as tb, twin_store as ts, twin_edit
import test_twin_build as engine


def run_rooms(start, end, openings=None, *, hand_piece=None, x=10, spans=((0, 30),), cross=False, doors=True, builds=1):
    engine._fresh()
    source = ts.save_source('drawing', 'invented.pdf', engine._pdf(1))
    ts.set_page_roles([dict(source=source, page=1, role='floor', level='Main', building='house')])
    draft = engine.draft_answer([[.2, .1], [.7, .1], [.7, .5], [.2, .5]])
    for i, (lo, hi) in enumerate(spans):
        draft['building']['walls'].append(dict(id=f'partition-{i}', level='L1',
            **{'from': [x, lo], 'to': [x, hi]}, height=9, thickness=.5, exterior=False))
    if cross:
        draft['building']['walls'].append(dict(id='cross', level='L1',
            **{'from': [0, 15], 'to': [30, 15]}, height=9, thickness=.5, exterior=False))
    draft['building']['openings'] = [dict(id=f'door-{i}', wall=f'partition-{i}', kind='door',
        at=5, width=3, sill=0, head=7) for i in range(len(spans) if doors else 0)]
    if doors and spans == ((0, 30),):
        draft['building']['openings'].append(dict(id='passage', wall='partition-0', kind='passage',
            at=20, width=4, sill=0, head=7))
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
                    **{'from': start, 'to': end}, height=8.5, thickness=.33, exterior=False)]}
            return super().__call__(kind, images, context, run=run, step=step)

    settle = tb._settle

    def edit_after_draft(build, step, result, *args, **kwargs):
        settle(build, step, result, *args, **kwargs)
        if hand_piece and step['kind'] == 'draft':
            house = next(h for h in ts.current()['buildings'] if h['id'] == 'house')
            piece = (next(w for w in house['walls'] if not w['exterior']) if hand_piece == 'wall'
                     else next(o for o in house['openings'] if o['kind'] == 'door'))
            twin_edit.save({'op': 'set', 'building': 'house', 'piece': piece['id'],
                            'field': 'thickness' if hand_piece == 'wall' else 'width',
                            'value': .75 if hand_piece == 'wall' else 3.5}, 'test-person')

    with patch.object(tb, '_settle', side_effect=edit_after_draft):
        for _ in range(builds):
            bid = tb.start({'part': 'house'}, reader=Reader(), inline=True)
            assert engine._accept_all(bid)['state'] == 'done'
    house = next(h for h in ts.current()['buildings'] if h['id'] == 'house')
    return house, contexts


def check_openings(start, end, shift=.01):
    house, _ = run_rooms(start, end)
    assert len(house['openings']) == 2, house['openings']
    after = next(w for w in house['walls'] if w.get('src', {}).get('step') == 'draft_rooms-1')
    assert after['read_geometry'] == {'from': start, 'to': end}, after
    assert after['height'] == 8.5 and after['thickness'] == .33, after
    assert after['from'][0] == start[0] and after['to'][0] == end[0], after
    for opening in house['openings']:
        wall = next(w for w in house['walls'] if w['id'] == opening['wall'])
        assert wall['level'] == 'L1' and not wall['exterior'], wall
        assert opening['state'] == wall['state'] == 'settled', (opening, wall)
        geom = tb._geometry(opening, 'opening', house)
        center = [sum(geom[k][i] for k in ('from', 'to')) / 2 for i in (0, 1)]
        # A detailed rooms carrier replaces the coarse draft run. The opening
        # follows its projection onto that line, including a reversed read.
        expected_center = tb.twin_joints._project(
            [10, 5 if opening['kind'] == 'door' else 20], {'from': start, 'to': end})
        assert math.dist(center, expected_center) <= shift, (center, expected_center)
    intervals = sorted(sorted((w['from'][1], w['to'][1])) for w in house['walls']
        if not w['exterior'] and w['level'] == 'L1'
        and abs(w['from'][0] - 10) <= 1 and abs(w['to'][0] - 10) <= 1)
    for i, first in enumerate(intervals):
        for second in intervals[i + 1:]:
            assert min(first[1], second[1]) - max(first[0], second[0]) <= .01, intervals
    # Keep useful uncovered ends, but discard sub-foot stubs before snapping.
    hi = max(30, start[1], end[1])
    expected = [0, hi if hi >= 31 else 30]
    assert math.dist([intervals[0][0], intervals[-1][1]], expected) <= .01, intervals
    assert all(end - start >= 1 for start, end in intervals), intervals


def test_known_limit_read_past_the_floor_loses_its_extension():
    # Known limit: the whole read is refused when it runs past the floor edge, so
    # its valid 2 ft extension (30 to 32) is lost. The drawn wall and its doors stay.
    house, contexts = run_rooms([10, 32], [10, -1])
    before = next(w for w in contexts[0]['walls'] if not w['exterior'])
    live = [w for w in house['walls'] if not w['exterior'] and w['state'] != 'ghost']
    assert len(live) == 1 and live[0]['id'] == before['id'], live
    assert live[0]['from'] == [10, 0] and live[0]['to'] == [10, 30], live
    assert sorted((o['kind'], o['at'], o['state'], o['wall']) for o in house['openings']) == [
        ('door', 5, 'settled', before['id']), ('passage', 20, 'settled', before['id'])], house['openings']


def test_known_limit_second_build_loses_a_wall_without_doors():
    # Known fault: when the same house is built again, a refused read past the
    # floor edge takes the place of a drawn wall without doors, and nothing is flagged.
    for builds, live in ((1, 1), (2, 0)):
        house, _ = run_rooms([10, 32], [10, -1], doors=False, builds=builds)
        interior = [w for w in house['walls'] if not w['exterior']]
        assert sum(w['state'] != 'ghost' for w in interior) == live, (builds, interior)
        assert any(w['state'] == 'ghost' for w in interior), (builds, interior)
        if not live:
            assert not any('wall' in f.get('text', '').lower() for f in house.get('flags', [])), house['flags']


def test_new_doors_at_a_joined_from_end_stay():
    # On a first build no door is lost; the doors still move with the joined end.
    for start in (30.05, 30.3, 30.8):
        house, _ = run_rooms([10, start], [10, 0], [dict(id='new', wall='detail',
            kind='bifold', at=1.5 if start < 30.8 else 2.2, width=3, sill=0, head=7)])
        assert len(house['openings']) == 3, house['openings']
        assert all(o['state'] == 'settled' for o in house['openings']), house['openings']


def test_known_limit_joined_wall_end_moves_its_doors():
    # Known limit: the read's end at 30.05 joins the drawn joint at 30 and the
    # doors move with it, by that .05 ft and no more.
    check_openings([10, 30.05], [10, 0], shift=.05 + 1e-6)


def test_parallel_wall_two_feet_away_stays_whole():
    house, _ = run_rooms([12, 0], [12, 30])
    interior = [w for w in house['walls'] if not w['exterior'] and w['level'] == 'L1']
    assert len(interior) == 2, interior
    assert any(w['from'] == [12, 0] and w['to'] == [12, 30]
               and w['state'] == 'settled' for w in interior), interior


def test_person_wall_and_opening_keep_their_carrier():
    for hand_piece in ('wall', 'opening'):
        house, contexts = run_rooms([10.5, 30], [10.5, 0], hand_piece=hand_piece)
        before = next(w for w in contexts[0]['walls'] if not w['exterior'])
        after = next(w for w in house['walls'] if w['id'] == before['id'])
        for key in ('from', 'to', 'src', 'height', 'thickness'):
            assert after[key] == before[key], (hand_piece, key, before, after)
        assert len(house['openings']) == 2, house['openings']
        for opening in house['openings']:
            assert opening['wall'] == after['id'] and opening['state'] == 'settled', opening
            assert opening['at'] == (5 if opening['kind'] == 'door' else 20), opening
        edited = after if hand_piece == 'wall' else next(o for o in house['openings'] if o['kind'] == 'door')
        assert edited['src']['person'], edited
        assert edited['thickness' if hand_piece == 'wall' else 'width'] == (.75 if hand_piece == 'wall' else 3.5)


def test_ghost_opening_hosts_match_context_and_merge():
    for states in (('ghost',), ('settled',), ('ghost', 'settled')):
        host = dict(id='host', level='L1', state='settled', exterior=False,
                    height=9, thickness=.5, src={'step': 'draft'},
                    **{'from': [10, 0], 'to': [10, 30]})
        house = {'id': 'house', 'levels': [dict(id='L1', elevation=0, outline=[[0, 0], [40, 0], [40, 40], [0, 40]])], 'roof': {'sections': []}, 'walls': [copy.deepcopy(host)], 'rooms': [],
                 'openings': [dict(id=f'door-{state}', wall='host', state=state, kind='door',
                     at=5 + i * 5, width=3, sill=0, head=7, src={'step': 'draft'},
                     ghost_by='hosts', read_geometry={'from': [10, 3.5 + i * 5], 'to': [10, 6.5 + i * 5]})
                     for i, state in enumerate(states)]}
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
        assert len(house['walls']) == 2 and house['walls'][0] == host, house['walls']
        tb._check_draft_rooms(house, step)
        live = [w for w in house['walls'] if w.get('state') != 'ghost']
        assert len(live) == 1, live
        for i, opening in enumerate(house['openings']):
            assert opening['state'] == 'settled' and opening['wall'] == live[0]['id'], opening
            geometry = tb._geometry(opening, 'opening', house)
            assert math.dist([sum(geometry[k][i] for k in ('from', 'to')) / 2 for i in (0, 1)], [10, 5 + i * 5]) < .01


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
    assert opening['state'] == 'settled', opening
    geometry = tb._geometry(opening, 'opening', house)
    geometry = dict(zip(('from', 'to'), sorted(geometry.values())))
    assert geometry == {'from': [10, 11.5], 'to': [10, 14.5]}, geometry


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
        house = {'walls': copy.deepcopy(hosts), 'rooms': [], 'levels': [dict(id='L1', elevation=0, outline=[[-5, -5], [20, -5], [20, 20], [-5, 20]])], 'roof': {'sections': []},
                 'openings': [dict(id=f'door-{i}', wall=w['id'], state='settled', kind='door', at=2, width=1, sill=0, head=7) for i, w in enumerate(hosts)]}
        start, end = ([10, 10], [-1, -1]) if reverse else ([-1, -1], [10, 10])
        fragment = {'rooms': [], 'walls': [dict(id='read', level='L1', exterior=False,
            height=9, thickness=.5, **{'from': start, 'to': end})]}
        original = copy.deepcopy(fragment)
        step = tb._step('draft_rooms')
        step['reread'] = True
        for attempt in range(2):
            tb._merge_draft({'existing': True}, step, fragment, house, tombstones=[])
            tb._check_draft_rooms(house, step)
            live = [w for w in house['walls'] if w.get('state') != 'ghost']
            assert len(live) == 1, live
            assert sorted((live[0]['from'][0], live[0]['to'][0])) == [-1, 10], live
            for i, opening in enumerate(house['openings']):
                assert opening['state'] == 'settled' and opening['wall'] == live[0]['id'], opening
                geometry = tb._geometry(opening, 'opening', house)
                centre = [sum(geometry[k][j] for k in ('from', 'to')) / 2 for j in (0, 1)]
                expected = hosts[i]['from'][0] + 2 / math.sqrt(2)
                assert math.dist(centre, [expected, expected]) < .01, centre
            ids = {w['id'] for w in live}
            if attempt == 0:
                first_ids = ids
            else:
                assert ids == first_ids
        assert fragment == original, 'the cached answer must remain untouched'


def test_seam_openings_survive():
    for spans, at, kind in ((((0, 15),), 15.5, 'door'), (((0, 15),), 16, 'door'),
                            (((0, 13.5), (16, 30)), 14.75, 'passage')):
        house, _ = run_rooms([10, 0], [10, 30], [dict(id='new', wall='detail', kind=kind,
            at=at, width=3, sill=0, head=7)], spans=spans)
        assert len(house['openings']) == len(spans) + 1, house['openings']
        assert all(o['state'] == 'settled' for o in house['openings']), house['openings']
        centres = [sum(tb._geometry(o, 'opening', house)[k][1] for k in ('from', 'to')) / 2
                   for o in house['openings']]
        expected = [lo + 5 for lo, _ in spans] + [at]
        assert all(abs(a - b) < .01 for a, b in zip(sorted(centres), sorted(expected))), centres
        assert all(o['width'] == 3 for o in house['openings']), house['openings']


def test_short_end_reaches_cross_wall():
    house, _ = run_rooms([10, 0], [10, 15], spans=((0, 14.1),), cross=True)
    host = next(w for w in house['walls'] if w['id'] == house['openings'][0]['wall'])
    assert sorted((host['from'][1], host['to'][1])) == [0, 15], host
    assert any(set(host['joints']) & set(w['joints']) for w in house['walls']
               if w['id'] != host['id'] and w['from'][1] == w['to'][1] == 15), house['walls']


def test_retrace_settles_three_times():
    # The same cached read settled again must leave the house as it was.
    import json
    for receipt in (False, True):
        for case in ('minus-one', 'minus-three', 'door', 'notch', 'lean'):
            engine._fresh()
            source = ts.save_source('drawing', 'invented.pdf', engine._pdf(1))
            ts.set_page_roles([dict(source=source, page=1, role='floor', level='Main', building='house')])
            draft = engine.draft_answer([[.2, .1], [.7, .1], [.7, .5], [.2, .5]])
            polygon = ([[0,0],[40,0],[40,40],[0,40],[0,25],[20,25],[20,15],[0,15]]
                       if case == 'notch' else [[0,0],[40,0],[40,40],[0,40]])
            draft['building']['levels'][0]['outline'] = polygon
            draft['building']['walls'] = [dict(id=f'edge-{i}', level='L1',
                **{'from': a, 'to': b}, height=9, thickness=.5, exterior=True)
                for i,(a,b) in enumerate(zip(polygon,polygon[1:]+polygon[:1]))]
            x = 10
            draft['building']['walls'].append(dict(id='partition', level='L1',
                **{'from': [x,5 if case == 'lean' else 0], 'to': [x,30 if case != 'notch' else 10]},
                height=9, thickness=.5, exterior=False))
            start, end = ([39.9,5], [40.1,32]) if case == 'lean' else ([10,32], [10,-3 if case == 'minus-three' else -1])
            read = dict(rooms=[], walls=[dict(id='detail', level='L1',
                **{'from': start, 'to': end}, height=8.5, thickness=.33, exterior=False)])
            if case == 'door':
                read['openings'] = [dict(id='door', wall='detail', kind='door', at=10, width=3, sill=0, head=7)]
            class Reader(engine.Reader):
                def __call__(self, kind, images, context, *, run, step):
                    if kind == 'outline': return {'error': 'Skip disposable first look'}
                    if kind in ('draft', 'draft_level'): return copy.deepcopy(draft)
                    if kind == 'draft_rooms':
                        if case == 'lean':
                            # Keep the drawn perimeter out of this containment case:
                            # nearby exterior joints exercise a different weld policy.
                            def isolate(plan):
                                house = plan['buildings'][0]
                                host, = [w for w in house['walls'] if not w['exterior']]
                                host.update({'from': [39.8,5], 'to': [39.8,30]})
                                for key in ('joints', 'read_geometry', 'footprint'):
                                    host.pop(key, None)
                                house['walls'] = [host]
                                house['rooms'] = []
                                house['joints'] = []
                                return plan
                            ts.update_current(isolate, kind='edit')
                        return copy.deepcopy(read)
                    return super().__call__(kind, images, context, run=run, step=step)
            with patch.object(tb, '_published_wall_check', wraps=tb._published_wall_check) if receipt else patch.object(tb, '_published_wall_check', return_value=None):
                bid = tb.start({'part':'house'}, reader=Reader(), inline=True)
                assert engine._accept_all(bid)['state'] == 'done'
                build = tb._get(bid)
                step = next(s for s in build['steps'] if s['kind'] == 'draft_rooms')
                cached = json.loads(tb._cache_path(build, step).read_text(encoding='utf-8'))
                first = copy.deepcopy(ts.current()['buildings'][0])
                for _ in range(2):
                    with ts.LIFECYCLE, tb._LOCK:
                        tb._settle(build, step, copy.deepcopy(cached))
                    actual = ts.current()['buildings'][0]
                    assert actual == first, (receipt, case, {k:(first[k],actual.get(k)) for k in first if first[k] != actual.get(k)})
                live = [w for w in first['walls'] if not w['exterior'] and w['state'] != 'ghost']
                assert len(live) == 1, (case, live)


if __name__ == '__main__':
    failed = 0
    cases = ((15, 0), (30, 0), (0, 34), (34, 0), (34, 2))
    tests = [('rooms_host_' + str(pair), lambda pair=pair: check_openings([10, pair[0]], [10, pair[1]]))
             for pair in cases]
    noisy = (([10.5, 30], [10.5, 0]), ([9.9, 0], [10.1, 30]),
             ([10.2, 34], [10.2, 0]))
    tests.extend(('noisy_rooms_host_' + str(pair), lambda pair=pair: check_openings(*pair))
                 for pair in noisy)
    tests.extend((t.__name__, t) for t in (
        test_known_limit_read_past_the_floor_loses_its_extension, test_known_limit_joined_wall_end_moves_its_doors,
        test_known_limit_second_build_loses_a_wall_without_doors, test_new_doors_at_a_joined_from_end_stay,
        test_retrace_settles_three_times, test_seam_openings_survive, test_short_end_reaches_cross_wall))
    tests.append(('parallel_wall_two_feet_away_stays_whole', test_parallel_wall_two_feet_away_stays_whole))
    tests.append(('person_wall_and_opening_keep_their_carrier', test_person_wall_and_opening_keep_their_carrier))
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
