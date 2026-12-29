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


def run_rooms(start, end, openings=None, *, hand_piece=None, x=10, spans=((0, 30),), cross=False, doors=True, builds=1, settled=None):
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
        if settled:
            settled(step)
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


def test_later_builds_keep_a_wall_whose_read_was_refused():
    for doors in (False, True):
        for builds in (1, 2, 3):
            house, _ = run_rooms([10, 32], [10, -1], doors=doors, builds=builds)
            live = [w for w in house['walls'] if not w['exterior'] and w['state'] != 'ghost']
            assert [(w['from'], w['to']) for w in live] == [([10, 0], [10, 30])], (doors, builds, live)
            assert [o['state'] for o in house['openings']] == ['settled'] * (2 if doors else 0), house['openings']


def settle_rooms(first, second, *, edit=None, times=2):
    """A first rooms read, an optional hand edit, then a second read settled again and again."""
    answer = [first]
    outline = [[0, 0], [40, 0], [40, 40], [0, 40]]
    wall = lambda i, ends, step: dict(id=i, level='L1', state='settled', exterior=False, height=9,  # noqa: E731
        thickness=.5, src={'step': step}, read_geometry=dict(zip(('from', 'to'), copy.deepcopy(ends))),
        **dict(zip(('from', 'to'), copy.deepcopy(ends))))
    house = {'id': 'house', 'levels': [dict(id='L1', elevation=0, outline=outline)], 'roof': {'sections': []},
             'walls': [wall('drawn', ([10, 0], [10, 32.5]), 'draft')], 'rooms': [], 'openings': []}
    build = {'existing': True, 'inputs': {'building': {'id': 'house'}}}
    step = {**tb._step('draft_rooms'), 'reread': True}
    history = []
    for index in range(1 + times):
        if index == 1:
            answer[0] = second
            if edit:
                edit(house)
        before = copy.deepcopy(dict(walls=[w for w in house['walls'] if w['state'] != 'ghost'], openings=house['openings']))
        ends = answer[0]
        tb._merge_draft(build, step, {'rooms': [], 'openings': [], 'walls': [dict(id='read', level='L1', exterior=False,
            height=9, thickness=.33, **{'from': list(ends[0]), 'to': list(ends[1])})]}, house, tombstones=[])
        tb._check_draft_rooms(house, step, [], set(), before)
        history.append(copy.deepcopy(house))
    return history


def test_refused_reread_keeps_the_earlier_rooms_wall():
    first, *later = settle_rooms(([10.2, 0], [10.2, 32]), ([10.2, -.8], [10.2, 32]))
    good = next(w for w in first['walls'] if w['src']['step'] == 'draft_rooms')
    for house in later:
        kept = next(w for w in house['walls'] if w['id'] == good['id'])
        assert kept['state'] == 'settled' and (kept['from'], kept['to']) == (good['from'], good['to']), house['walls']
        assert sum(f['text'].startswith('Kept the earlier wall') and f['piece'] == good['id'] for f in house['flags']) == 1
    # A good read afterwards moves the wall again and clears the flag.
    *_, last = settle_rooms(([10.2, 0], [10.2, 32]), ([10.3, 0], [10.3, 32]))
    live = [w for w in last['walls'] if w['src'].get('step') == 'draft_rooms']
    assert len(live) == 1 and live[0]['from'][0] == 10.3 and not last.get('flags'), last


def test_refused_reread_far_away_restores_nothing():
    first, *later = settle_rooms(([10.2, 0], [10.2, 32]), ([20, -3], [20, 32]))
    for house in later:
        assert not any(f['text'].startswith('Kept the earlier wall') for f in house['flags']), house['flags']


def test_edited_leftover_does_not_take_the_place_of_the_read_wall():
    def edit(house):
        stub = next(w for w in house['walls'] if w['src']['step'] == 'draft')
        stub['thickness'] = .75
        stub['src'] = {'person': True}
    for leftover in (.3, .9, 1.1, 2.5, 5):
        top = 32.5 - leftover
        first, *later = settle_rooms(([10.25, 0], [10.25, top]), ([10.35, 0], [10.35, top]), edit=edit)
        for house in later:
            live = [w for w in house['walls'] if w['state'] != 'ghost']
            assert len(live) == 2, (leftover, live)
            assert any(w['src'].get('person') and w['thickness'] == .75 for w in live), (leftover, live)
            assert any(math.dist(w['from'], w['to']) > top - .1 for w in live), (leftover, live)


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


def _refused_wall(identity, start=0, end=30, *, x=10, level='L1', source='draft_rooms:L1', **extra):
    return dict(id=identity, level=level, state='settled', exterior=False, height=9,
                thickness=.5, src={'step': source, 'sheet': '', 'page': 1},
                **{'from': [x, start], 'to': [x, end]}, **extra)


def _refused_house(walls, openings=(), levels=1):
    return dict(id='house', name='Invented house', walls=copy.deepcopy(walls),
                openings=copy.deepcopy(list(openings)), rooms=[], roof={'sections': []},
                levels=[dict(id=f'L{i + 1}', name=f'Floor {i + 1}', elevation=9*i, ceiling=9,
                             outline=[[0, 0], [40, 0], [40, 40], [0, 40]]) for i in range(levels)])


def _refused_build(house):
    engine._fresh()
    ts.push_round(dict(units='ft', buildings=[house], site={}, materials={}), 'build')
    step = tb._step('draft_rooms', level='L1')
    build = dict(id='12400000000000000000000000000000', existing=True, generation=ts.generation(), cost=0,
                 inputs={'building': {'id': 'house'}, 'shell': {'levels': copy.deepcopy(house['levels'])}},
                 steps=[step], events=[], seq=0, state='done', pause=None)
    return build, step


def _settle_refused(build, step, walls, openings=(), **result):
    step['reread'] = True
    fragment = dict(rooms=[], walls=copy.deepcopy(walls), openings=copy.deepcopy(list(openings)))
    with ts.LIFECYCLE, tb._LOCK:
        tb._settle(build, step, dict(fragment=fragment, **result))
    return next(h for h in ts.current()['buildings'] if h['id'] == 'house')


def test_refused_reread_respects_wall_and_part_deletions():
    for part in (False, True):
        walls = [_refused_wall('host', 0, 15 if part else 30)]
        if part:
            walls.append(_refused_wall('host~2', 15, 30))
        build, step = _refused_build(_refused_house(walls))
        deleted = 'host~2' if part else 'host'
        twin_edit.save({'op': 'delete', 'building': 'house', 'id': deleted}, 'test')
        assert any(t['kind'] == 'wall' for t in ts.tombstones())
        for _ in range(3):
            house = _settle_refused(build, step, [_refused_wall('read', -.8, 30)])
            live = [w for w in house['walls'] if w['state'] != 'ghost']
            assert not any(w['id'] == deleted for w in house['walls']), house['walls']
            if part:
                assert [(w['id'], w['from'], w['to']) for w in live] == [('host', [10, 0], [10, 15])], live
            else:
                assert not live, live


def test_refused_reread_preserves_opening_positions_and_other_floor():
    # A wall with a live door is a fixed host: the read is trimmed, not refused.
    walls = [_refused_wall('host'), _refused_wall('upstairs', level='L2', source='draft_rooms:L2')]
    openings = [dict(id='door', wall='host', kind='door', at=12, width=3, sill=0, head=7,
                     state='settled', src={'step': 'draft', 'sheet': '', 'page': 1}),
                dict(id='upper-door', wall='upstairs', kind='door', at=8, width=3, sill=0, head=7,
                     state='settled', src={'step': 'draft', 'sheet': '', 'page': 1})]
    build, step = _refused_build(_refused_house(walls, openings, levels=2))
    before = ts.current()['buildings'][0]
    upstairs = next(w for w in before['walls'] if w['level'] == 'L2')
    door = next(o for o in before['openings'] if o['id'] == 'door')
    geometry = tb._geometry(door, 'opening', before)
    history = []
    for _ in range(3):
        house = _settle_refused(build, step, [_refused_wall('read', -.8, 30)])
        assert next(w for w in house['walls'] if w['id'] == 'upstairs') == upstairs
        actual = next(o for o in house['openings'] if o['id'] == 'door')
        assert actual['state'] == 'settled' and tb._geometry(actual, 'opening', house) == geometry, house
        assert next(o for o in house['openings'] if o['id'] == 'upper-door') == next(
            o for o in before['openings'] if o['id'] == 'upper-door')
        history.append(house)
    assert history[0] == history[1] == history[2]


def test_refused_reread_keeps_leftover_and_recovers_host_ghost():
    walls = [_refused_wall('host'), _refused_wall('leftover', 30, 35, source='draft')]
    why = 'This door lost its wall; place it again.'
    openings = [dict(id='left-door', wall='leftover', kind='door', at=2, width=2, sill=0, head=7,
                     state='settled', src={'step': 'draft', 'sheet': '', 'page': 1}),
                dict(id='lost-door', wall='host', kind='door', at=20, width=3, sill=0, head=7,
                     state='ghost', position=[1, 2], ghost_by='hosts', hosts_why=why, why=why,
                     src={'step': 'draft', 'sheet': '', 'page': 1},
                     read_geometry={'from': [10, 3.5], 'to': [10, 6.5]})]
    build, step = _refused_build(_refused_house(walls, openings))
    before = ts.current()['buildings'][0]
    left = next(o for o in before['openings'] if o['id'] == 'left-door')
    house = _settle_refused(build, step, [_refused_wall('read', -.8, 30)])
    assert next(o for o in house['openings'] if o['id'] == 'left-door') == left
    recovered = next(o for o in house['openings'] if o['id'] == 'lost-door')
    assert recovered['state'] == 'settled' and recovered['at'] == 5, recovered


def test_refused_reread_does_not_restore_outside_or_removed_floor():
    for mode in ('shrink', 'rename', 'remove'):
        walls = [_refused_wall('host', x=30)]
        if mode == 'remove':
            walls.append(_refused_wall('upstairs', x=35, level='L2', source='draft_rooms:L2'))
        house = _refused_house(walls, levels=2 if mode == 'remove' else 1)
        build, step = _refused_build(house)
        def change(plan):
            target = plan['buildings'][0]
            if mode == 'shrink':
                target['levels'][0]['outline'] = [[0, 0], [20, 0], [20, 40], [0, 40]]
            elif mode == 'rename':
                target['levels'][0]['name'] = 'Renamed floor'
            else:
                target['levels'] = [l for l in target['levels'] if l['id'] != 'L1']
                target['walls'] = [w for w in target['walls'] if w['level'] != 'L1']
            return plan
        ts.update_current(change, kind='edit')
        house = _settle_refused(build, step, [_refused_wall('read', -.8, 30, x=30)])
        live = [w for w in house['walls'] if w['state'] != 'ghost' and w['level'] == 'L1']
        assert bool(live) == (mode == 'rename'), (mode, house)
        if mode != 'rename':
            assert not any(f['text'].startswith('Kept the earlier wall') for f in house['flags']), house['flags']


def test_refused_reread_valid_replacement_has_no_duplicate_walls():
    build, step = _refused_build(_refused_house([_refused_wall('host')]))
    house = _settle_refused(build, step, [_refused_wall('valid', 0, 15, x=10.25),
                                        _refused_wall('refused', 15, 42, x=10.25)])
    live = [w for w in house['walls'] if w['state'] != 'ghost']
    assert len({w['id'] for w in house['walls']}) == len(house['walls']), house['walls']
    for i, wall in enumerate(live):
        for other in live[i+1:]:
            span = tb._wall_span_on_trace(wall, other, .5, math.dist(wall['from'], wall['to']))
            assert span is None or span[1] - span[0] < 1e-6, live
    assert sum(math.dist(w['from'], w['to']) for w in live) == 30, live
    good = _settle_refused(build, step, [_refused_wall('valid', x=10.5)])
    live = [w for w in good['walls'] if w['state'] != 'ghost']
    assert len(live) == 1 and live[0]['from'][0] == 10.5, live
    assert not any(f['text'].startswith('Kept the earlier wall') for f in good['flags']), good['flags']


def test_refused_reread_then_drawn_wall_check_and_saved_build_resume():
    from services import twin_drawn_walls, twin_register
    # A previous wall check moved this read by more than the identity tolerance.
    # With a drawn-wall answer, match_original_walls must recover its identity.
    host = _refused_wall('host', read_geometry={'from': [11.4, 0], 'to': [11.4, 30]})
    build, step = _refused_build(_refused_house([host]))
    record = dict(level='L1', source='invented', page=1,
                  rows=[{'from': [10, 0], 'to': [10, 30], 'thickness': .5}], ink={})
    registration = twin_register.make(1, 0, [0, 0], [0, 0])
    with (patch.object(ts, 'registration', return_value=registration),
          patch.object(twin_drawn_walls, 'ink_reader', return_value=lambda *args: True),
          patch.object(tb, '_apply_drawn_walls', wraps=tb._apply_drawn_walls) as check):
        house = _settle_refused(build, step, [_refused_wall('read', -.8, 30, x=11.4)], drawn_walls=[record])
        assert check.call_count == 1
        live = [w for w in house['walls'] if w['state'] != 'ghost']
        assert len(live) == 1 and live[0]['from'] == [10, 0] and live[0]['to'] == [10, 30], live
        tb._save(build)
        tb._forget()
        def no_read(*args, **kwargs):
            raise AssertionError('A complete saved build must not pay for another read')
        assert tb.resume(build['id'], reader=no_read, inline=True)['state'] == 'done'
        assert ts.current()['buildings'][0] == house


def test_refused_reread_keeps_unrelated_tentative_tile_wall():
    walls = [_refused_wall('host'),
             _refused_wall('tile', x=25, source='draft_tiles-1', confidence=.5)]
    build, step = _refused_build(_refused_house(walls))
    before = next(w for w in ts.current()['buildings'][0]['walls'] if w['id'] == 'tile')
    house = _settle_refused(build, step, [_refused_wall('read', -.8, 30)])
    assert next(w for w in house['walls'] if w['id'] == 'tile') == before
    assert len({w['id'] for w in house['walls']}) == len(house['walls'])


def _live_spans(house, x):
    return sorted(tuple(sorted((w['from'][1], w['to'][1]))) for w in house['walls'] if not w['exterior']
                  and w['state'] != 'ghost' and w['from'][0] == w['to'][0] == x)


def test_refused_read_beside_a_moved_wall_does_not_restore_it():
    # The wall moved from x=10 to x=14; another read only touches its old end.
    build, step = _refused_build(_refused_house([_refused_wall('host')]))
    for _ in range(3):
        house = _settle_refused(build, step, [_refused_wall('moved', x=14), _refused_wall('other', 29.7, 42)])
        assert _live_spans(house, 14) == [(0, 30)] and not _live_spans(house, 10), house['walls']


def test_refused_part_does_not_close_a_new_opening():
    build, step = _refused_build(_refused_house([_refused_wall('host', 0, 40, x=20)]))
    for _ in range(3):
        house = _settle_refused(build, step, [_refused_wall('low', 0, 12, x=20), _refused_wall('high', 25, 42, x=20)])
        assert _live_spans(house, 20) == [(0, 12), (25, 40)], house['walls']
        assert len({w['id'] for w in house['walls']}) == len(house['walls']), house['walls']


def test_refused_reread_keeps_tile_and_close_parallel_walls():
    cases = ([_refused_wall('tile', source='draft_tiles-1', confidence=.5)],
             [_refused_wall('host'), _refused_wall('beside', x=10.8)])
    for walls in cases:
        build, step = _refused_build(_refused_house(walls))
        for _ in range(3):
            house = _settle_refused(build, step, [_refused_wall('read', -.8, 30)])
            live = {w['id'] for w in house['walls'] if w['state'] != 'ghost'}
            assert live == {w['id'] for w in walls}, (walls, house['walls'])


REFUSED_ENDS = ((-.8, 30), (30, -.8), (-3, 30), (30, -3))


def _door_centre(house, identity=None):
    door, = [o for o in house['openings'] if identity in (None, o['id'])]
    assert door['state'] == 'settled', door
    place = tb._geometry(door, 'opening', house)
    return [(place['from'][i] + place['to'][i]) / 2 for i in (0, 1)]


def test_doors_on_a_put_back_wall_stay_in_place():
    door = dict(id='door', wall='tile', kind='door', at=12, width=3, sill=0, head=7, state='settled',
                src={'step': 'draft', 'sheet': '', 'page': 1})
    for start, end in REFUSED_ENDS:
        build, step = _refused_build(_refused_house([_refused_wall('tile', source='draft_tiles-1', confidence=.5)], [door]))
        for settle in range(3):
            house = _settle_refused(build, step, [_refused_wall('read', start, end)])
            assert math.dist(_door_centre(house), [10, 12]) < .02, (start, end, settle, house['openings'])


def _across(identity, y, start=0, end=40):
    return {**_refused_wall(identity), 'from': [start, y], 'to': [end, y]}


def _kept_flags(house):
    return [f for f in house['flags'] if f['text'].startswith('Kept the earlier wall')]


def test_new_door_of_a_refused_read_stays_flagged_with_it():
    # Also beside a wall of the same read that crosses or meets the kept wall.
    for start, end in REFUSED_ENDS:
        for cross in ([], [_across('cross', 15)], [_across('cross', 15, 10)]):
            for y in (10, 15.9, 22):
                build, step = _refused_build(_refused_house([_refused_wall('host')]))
                for settle in range(3):
                    house = _settle_refused(build, step, [_refused_wall('read', start, end), *cross],
                                            [dict(id='new', wall='read', kind='door', at=abs(y - start), width=2, sill=0, head=7)])
                    case = (start, end, len(cross), y, settle, house['openings'], house['walls'])
                    door, = house['openings']
                    ghost = next(w for w in house['walls'] if w['id'] == door['wall'])
                    assert door['state'] == ghost['state'] == 'ghost', case
                    assert any(f.get('piece') == door['id'] for f in house['flags']), case
                    assert sum(b - a for a, b in _live_spans(house, 10)) == 30 and _kept_flags(house), case
                    assert len({w['id'] for w in house['walls']}) == len(house['walls']), case


def _new_door(at):
    return [dict(id='new', wall='read', kind='door', at=at, width=2.5, sill=0, head=7)]


def test_a_read_that_fits_replaces_a_kept_wall_with_a_door():
    # The flag being ticked, or another wall that splits the kept one, changes nothing.
    for x, end in ((10.8, 30), (10, 20), (10, 36)):
        for cross in ([], [_across('cross', 15, 10)]):
            for tick in (False, True):
                case = (x, end, len(cross), tick)
                build, step = _refused_build(_refused_house([_refused_wall('host')]))
                house = _settle_refused(build, step, [_refused_wall('read', -3, 30), *cross], _new_door(13))
                assert sum(b - a for a, b in _live_spans(house, 10)) == 30 and _kept_flags(house), (case, house['walls'])
                if tick:
                    index = next(i for i, f in enumerate(house['flags']) if f in _kept_flags(house))
                    twin_edit.save({'op': 'set', 'building': 'house', 'field': 'flag_ok',
                                    'value': {'index': index, 'text': house['flags'][index]['text']}}, 'test')
                for _ in range(2):
                    house = _settle_refused(build, step, [_refused_wall('read', 0, end, x=x), *cross], _new_door(10))
                    spans = _live_spans(house, x)
                    assert spans[0][0] == 0 and spans[-1][1] == end and sum(b - a for a, b in spans) == end, (case, spans)
                    assert all(w['state'] != 'ghost' for w in house['walls']), (case, house['walls'])
                    assert math.dist(_door_centre(house), [x, 10]) < .02, (case, house['openings'])
                    assert not _kept_flags(house), (case, house['flags'])


def test_deleted_refused_read_does_not_remove_the_wall():
    # Beside the kept rooms wall, and where a whole house is generated again.
    build, step = _refused_build(_refused_house([_refused_wall('host')]))
    house = _settle_refused(build, step, [_refused_wall('read', -3, 30)])
    for start, end in ((-3, 30), (0, 30)):
        for ghost in [w for w in house['walls'] if w['state'] == 'ghost']:
            twin_edit.save({'op': 'delete', 'building': 'house', 'id': ghost['id']}, 'test')
        house = _settle_refused(build, step, [_refused_wall('read', start, end)])
        assert _live_spans(house, 10) == [(0, 30)], (start, house['walls'])

    def drop_ghost(step):
        if step['kind'] == 'draft_rooms':
            house = next(h for h in ts.current()['buildings'] if h['id'] == 'house')
            for ghost in [w for w in house['walls'] if w['state'] == 'ghost']:
                dropped.append(ghost)
                twin_edit.save({'op': 'delete', 'building': 'house', 'id': ghost['id']}, 'test')
    for doors in (False, True):
        dropped = []
        house, _ = run_rooms([10, 32], [10, -1], doors=doors, builds=3, settled=drop_ghost)
        assert dropped and _live_spans(house, 10) == [(0, 30)], (doors, house['walls'])
        assert [o['state'] for o in house['openings']] == ['settled'] * (2 if doors else 0), house['openings']


def _drop_ghosts(house):
    for ghost in [w for w in house['walls'] if w['state'] == 'ghost']:
        twin_edit.save({'op': 'delete', 'building': 'house', 'id': ghost['id']}, 'test')


def test_deleted_refused_read_stays_away_beside_a_shorter_wall():
    for old in (2, 12):
        for first in (-.9, -3):
            build, step = _refused_build(_refused_house([_refused_wall('host', 0, old, source='draft')]))
            _drop_ghosts(_settle_refused(build, step, [_refused_wall('read', first, 30)]))
            for start in (0, first):
                house = _settle_refused(build, step, [_refused_wall('read', start, 30)])
                assert _live_spans(house, 10) == [(0, old)], (old, first, start, house['walls'])


def test_deleted_refused_read_stays_away_beside_a_drawn_wall():
    # Within half a foot the read is that wall; farther off it would be a second one.
    door = dict(id='old', wall='host', kind='door', at=12, width=3, sill=0, head=7, state='settled',
                src={'step': 'draft', 'sheet': '', 'page': 1})
    for x in (10.4, 9.4, 10.6, 10.9):
        for doors in ((), [door]):
            build, step = _refused_build(_refused_house([_refused_wall('host', source='draft')], doors))
            _drop_ghosts(_settle_refused(build, step, [_refused_wall('read', -3, 30, x=x)]))
            for _ in range(2):
                house = _settle_refused(build, step, [_refused_wall('read', 0, 30, x=x)])
                live = [w for w in house['walls'] if w['state'] != 'ghost']
                assert len(live) == 1 and live[0]['from'][0] == (10.4 if x == 10.4 else 10), (x, len(doors), house['walls'])
                assert [o['state'] for o in house['openings']] == ['settled'] * len(doors), (x, house['openings'])


def test_deleted_refused_read_stays_away_beside_a_moved_drawn_wall():
    # The half foot counts from the line the wall was drawn on, as when a read replaces it.
    for drawn, x, replaced in ((10.6, 10, False), (10.9, 10.2, False), (9.2, 10.1, False), (10.6, 10.4, True)):
        build, step = _refused_build(_refused_house([_refused_wall('host', source='draft',
            read_geometry={'from': [drawn, 0], 'to': [drawn, 30]})]))
        _drop_ghosts(_settle_refused(build, step, [_refused_wall('read', -3, 30, x=x)]))
        for _ in range(2):
            house = _settle_refused(build, step, [_refused_wall('read', 0, 30, x=x)])
            live = [w for w in house['walls'] if w['state'] != 'ghost']
            assert len(live) == 1 and live[0]['from'][0] == (x if replaced else 10), (drawn, x, house['walls'])


def test_deleted_ghost_that_is_the_only_trace_keeps_the_wall_away():
    # An older version lost the wall. Deleting its ghost means the wall itself.
    rounds = []

    def lose(step):
        if step['kind'] == 'draft_rooms' and not rounds:
            rounds.append(1)

            def drop(plan):
                house = plan['buildings'][0]
                house['walls'] = [w for w in house['walls'] if w['exterior'] or w['state'] == 'ghost']
                return plan
            ts.update_current(drop, kind='build')
            _drop_ghosts(next(h for h in ts.current()['buildings'] if h['id'] == 'house'))
    house, _ = run_rooms([10, 32], [10, -1], doors=False, builds=2, settled=lose)
    assert all(w['exterior'] for w in house['walls']), house['walls']


def test_kept_wall_just_past_the_floor_edge_stays():
    for end in (40.2, 40.3, 40.45):
        build, step = _refused_build(_refused_house([_refused_wall('host', 0, end)]))
        for _ in range(3):
            house = _settle_refused(build, step, [_refused_wall('read', -3, 40)])
            (low, high), = _live_spans(house, 10)
            assert low == 0 and 39.95 <= high <= end + .01, (end, house['walls'])


def test_generating_again_with_a_refused_read_keeps_an_accepted_wall():
    # The wall is drawn, or only the first rooms read showed it.
    for spans in (((0, 30),), ()):
        ends = [[10, 0], [10, 30]]

        def read_past_the_floor(step):
            if step['kind'] == 'draft_rooms':
                ends[0][1] = -3
        house, _ = run_rooms(*ends, doors=False, spans=spans, builds=3, settled=read_past_the_floor)
        assert _live_spans(house, 10) == [(0, 30)], (spans, house['walls'])
        assert any(w['state'] == 'ghost' for w in house['walls']), house['walls']


def test_deleted_refused_read_stays_away_where_no_wall_stands():
    build, step = _refused_build(_refused_house([]))
    house = _settle_refused(build, step, [_refused_wall('read', -3, 30)])
    ghost, = house['walls']
    twin_edit.save({'op': 'delete', 'building': 'house', 'id': ghost['id']}, 'test')
    for _ in range(2):
        assert not _settle_refused(build, step, [_refused_wall('read', -3, 30)])['walls']


def test_refused_read_does_not_swallow_a_floor_detail_wall():
    ghost = _refused_wall('ghost', -3, 30)
    ghost.update(state='ghost', why="This interior wall extends outside its floor's outline.")
    house = _refused_house([ghost])
    detail = _refused_wall('detail', 13, 30, source='draft_tiles-1', confidence=.5)
    merged = tb._merge_list(house['walls'], [detail], 'wall', house, {}, tb._step('draft_tiles', level='L1'), tombstones=[])
    assert [w['id'] for w in merged if w['state'] != 'ghost'] == ['detail'], merged


def test_tile_door_that_the_refused_read_also_shows_stays():
    door = dict(id='door', wall='tile', kind='door', at=12, width=3, sill=0, head=7, state='settled',
                src={'step': 'draft', 'sheet': '', 'page': 1})
    for start, end in REFUSED_ENDS:
        for cross in ([], [_across('cross', 15)], [_across('cross', 15, 10)]):
            build, step = _refused_build(_refused_house([_refused_wall('tile', source='draft_tiles-1', confidence=.5)], [door]))
            for settle in range(3):
                house = _settle_refused(build, step, [_refused_wall('read', start, end), *cross], _new_door(abs(12.2 - start)))
                live = {w['id'] for w in house['walls'] if w['state'] != 'ghost' and w['from'][0] == w['to'][0]}
                near = [o for o in house['openings'] if o['state'] == 'settled' and o['wall'] in live]
                assert len(near) == 1 and len(house['openings']) == 1, (start, len(cross), settle, house['openings'], house['walls'])
                assert near[0]['width'] == 3 and math.dist(_door_centre(house), [10, 12]) < .02, (start, settle, near)


def test_refused_and_good_reads_that_overlap_do_not_double():
    for at in (8, 20):
        for source in ('draft_rooms:L1', 'draft_tiles-1'):
            build, step = _refused_build(_refused_house([_refused_wall('host', 0, 40, source=source)]))
            for settle in range(3):
                house = _settle_refused(build, step, [_refused_wall('read', -3, 22), _refused_wall('good', 18, 40)], _new_door(at + 3))
                spans = _live_spans(house, 10)
                assert abs(sum(b - a for a, b in spans) - 40) < .05 and all(
                    b <= c + .02 for (_, b), (c, _) in zip(spans, spans[1:])), (at, source, settle, spans)
                door, = house['openings']
                wall = next(w for w in house['walls'] if w['id'] == door['wall'])
                assert door['state'] == wall['state'], (at, source, settle, door, wall)


def test_new_door_past_the_kept_wall_is_flagged_where_it_was_read():
    build, step = _refused_build(_refused_house([_refused_wall('tile', source='draft_tiles-1', confidence=.5)]))
    for settle in range(3):
        house = _settle_refused(build, step, [_refused_wall('read', 42.5, 18)],
                                [dict(id='new', wall='read', kind='door', at=6, width=2.5, sill=0, head=7)])
        assert _live_spans(house, 10) in ([(0, 18), (18, 30)], [(0, 30)]), house['walls']
        assert house['openings'] and all(o['state'] == 'ghost' for o in house['openings']), (settle, house['openings'])


def test_partly_refused_tile_wall_keeps_its_length_and_door():
    # (wall end, refused read, valid read, door)
    for top, refused, valid, at in ((30, (-.8, 20), None, 8), (40, (25, 42), None, 33), (40, (20, 42), (0, 20), 30)):
        door = dict(id='door', wall='tile', kind='door', at=at, width=3, sill=0, head=7, state='settled',
                    src={'step': 'draft', 'sheet': '', 'page': 1})
        build, step = _refused_build(_refused_house(
            [_refused_wall('tile', 0, top, source='draft_tiles-1', confidence=.5)], [door]))
        reads = [_refused_wall('read', *refused)] + ([_refused_wall('good', *valid)] if valid else [])
        for settle in range(3):
            house = _settle_refused(build, step, reads)
            spans = _live_spans(house, 10)
            assert abs(sum(b - a for a, b in spans) - top) < .05, (top, refused, settle, spans)
            assert all(b <= c + .02 for (_, b), (c, _) in zip(spans, spans[1:])), spans
            assert len({w['id'] for w in house['walls']}) == len(house['walls']), house['walls']
            assert math.dist(_door_centre(house), [10, at]) < .02, (top, refused, settle, house['openings'])
            assert any(f['text'].startswith('Kept the earlier wall') for f in house['flags']) or settle, house['flags']


def test_moved_whole_wall_still_claims_its_original_read():
    moved = _refused_wall('person', x=20)
    moved.update(src={'person': True}, read_geometry={'from': [10, 0], 'to': [10, 30]})
    other = _refused_wall('read-wall')
    house = _refused_house([moved, other])
    step = tb._step('draft_rooms', level='L1')
    tb._merge_draft({'existing': True}, step, dict(rooms=[], openings=[], walls=[_refused_wall('read')]),
                    house, tombstones=[])
    assert house['walls'] == [moved], house['walls']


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
        test_later_builds_keep_a_wall_whose_read_was_refused, test_refused_reread_keeps_the_earlier_rooms_wall,
        test_refused_reread_far_away_restores_nothing, test_edited_leftover_does_not_take_the_place_of_the_read_wall,
        test_new_doors_at_a_joined_from_end_stay,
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
    tests.extend((t.__name__, t) for t in (
        test_refused_reread_respects_wall_and_part_deletions,
        test_refused_reread_preserves_opening_positions_and_other_floor,
        test_refused_reread_keeps_leftover_and_recovers_host_ghost,
        test_refused_reread_does_not_restore_outside_or_removed_floor,
        test_refused_reread_valid_replacement_has_no_duplicate_walls,
        test_refused_reread_then_drawn_wall_check_and_saved_build_resume,
        test_refused_reread_keeps_unrelated_tentative_tile_wall,
        test_refused_read_beside_a_moved_wall_does_not_restore_it,
        test_refused_part_does_not_close_a_new_opening,
        test_doors_on_a_put_back_wall_stay_in_place,
        test_new_door_of_a_refused_read_stays_flagged_with_it,
        test_a_read_that_fits_replaces_a_kept_wall_with_a_door,
        test_deleted_refused_read_does_not_remove_the_wall,
        test_generating_again_with_a_refused_read_keeps_an_accepted_wall,
        test_deleted_refused_read_stays_away_beside_a_shorter_wall,
        test_deleted_refused_read_stays_away_beside_a_drawn_wall,
        test_deleted_refused_read_stays_away_beside_a_moved_drawn_wall,
        test_deleted_ghost_that_is_the_only_trace_keeps_the_wall_away,
        test_kept_wall_just_past_the_floor_edge_stays,
        test_deleted_refused_read_stays_away_where_no_wall_stands,
        test_refused_read_does_not_swallow_a_floor_detail_wall,
        test_tile_door_that_the_refused_read_also_shows_stays,
        test_refused_and_good_reads_that_overlap_do_not_double,
        test_new_door_past_the_kept_wall_is_flagged_where_it_was_read,
        test_partly_refused_tile_wall_keeps_its_length_and_door,
        test_refused_reread_keeps_tile_and_close_parallel_walls,
        test_moved_whole_wall_still_claims_its_original_read))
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
