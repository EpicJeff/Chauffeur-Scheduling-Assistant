"""Marked retaining-wall attachments survive cuts, steps and host edits."""
from copy import deepcopy
from pathlib import Path
import sys
import traceback

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services.twin_fixtures import resolve_snap, validate, follow_host_moves, remember_batch_references, _resolve


def scene():
    pad = dict(id='pad', height=1, blend=0, polygon=[[0,0],[10,0],[10,10],[0,10]],
               edges=[dict(edge='sharp', wall=dict(top='follow', cap=dict(thickness_in=3)))]+
                     [dict(edge='sharp') for _ in range(3)])
    mark = dict(kind='point', points=[[3,0]], heights=[1], blends=[2])
    model = dict(buildings=[], site=dict(terraces=[pad], grade_marks=[mark]))
    snap = dict(host=dict(kind='retaining_wall', id='pad'), edge={'from':[0,0], 'to':[10,0]}, t0=0, t1=1)
    return model, snap


def fixture(model, snap):
    return dict(id='fixture:00000000-0000-4000-8000-000000000001', shape='line', ref='absolute',
                path=resolve_snap(model, snap), snap=deepcopy(snap))


def test_near_cut_validates_and_keeps_final_endpoint():
    model, snap = scene()
    for reverse in (False, True):
        snap['t0'], snap['t1'] = ((.9, .0999999995) if reverse else (.0999999995, .9))
        value = fixture(model, snap)
        assert validate(value)['path'] == value['path']
        assert value['path'][-1][0] == 10*snap['t1']


def test_sharp_crossing_keeps_both_heights():
    model, snap = scene()
    model['site']['terraces'].append(dict(id='cross',height=4,blend=0,
        polygon=[[5,-2],[12,-2],[12,2],[5,2]], edges=[dict(edge='sharp') for _ in range(4)]))
    for reverse in (False, True):
        snap['t0'], snap['t1'] = ((.9, .1) if reverse else (.1, .9))
        path = resolve_snap(model, snap)
        step = [q for q in path if abs(q[0]-5) < 1e-9]
        expected = [4.25,1.25] if reverse else [1.25,4.25]
        assert [q[2] for q in step] == expected, step
        validate(fixture(model, snap))


def test_rigid_move_across_mark_reach():
    before, snap = scene()
    before['site']['grade_marks'] = [dict(kind='point',points=[[25,0]],heights=[5],blends=[5])]
    before['light_fixtures'] = {'light.test': [fixture(before, snap)]}
    after = deepcopy(before)
    after['site']['terraces'][0]['polygon'] = [[x+15,y] for x,y in before['site']['terraces'][0]['polygon']]
    for old, new, ends in ((before, after, [[15,0],[25,0]]), (after, deepcopy(before), [[0,0],[10,0]])):
        follow_host_moves(old, new)
        value = new['light_fixtures']['light.test'][0]
        _resolve(new, value)
        assert not value.get('detached'), value
        assert list(value['snap']['edge'].values()) == ends


def test_nudged_marked_full_edge_stays_attached():
    before, snap = scene()
    for reverse in (False, True):
        stored = deepcopy(snap)
        if reverse:
            stored['edge'] = {'from':[10,0], 'to':[0,0]}
        after = deepcopy(before)
        after['site']['terraces'][0]['polygon'][0][1] += .2
        value = fixture(before, stored)
        _resolve(after, value)
        assert not value.get('detached'), value
        ends = [[10,0],[0,.2]] if reverse else [[0,.2],[10,0]]
        assert [q[:2] for q in (value['path'][0],value['path'][-1])] == ends


def test_explicit_snap_uses_intermediate_pad_boundary():
    for marked in (False, True):
        before, snap = scene()
        if not marked:
            before['site'].pop('grade_marks')
        intermediate = deepcopy(before)
        intermediate['site']['terraces'][0]['polygon'] = [[x+2,y] for x,y in before['site']['terraces'][0]['polygon']]
        snap['edge'] = {'from':[2,0], 'to':[12,0]}
        intermediate['light_fixtures'] = {'light.test':[fixture(intermediate,snap)]}
        refs = {}
        value = intermediate['light_fixtures']['light.test'][0]
        remember_batch_references(intermediate, dict(op='update_light_fixture',entity_id='light.test',
            id=value['id'],change={'snap':snap}), refs)
        after = deepcopy(intermediate)
        after['site']['terraces'][0]['polygon'] = [[x+3,y] for x,y in intermediate['site']['terraces'][0]['polygon']]
        follow_host_moves(before, after, _references=refs)
        value = after['light_fixtures']['light.test'][0]
        _resolve(after,value)
        assert not value.get('detached'), (marked,value)
        assert value['snap']['edge'] == {'from':[5,0],'to':[15,0]}


if __name__ == '__main__':
    tests = [v for k,v in sorted(globals().items()) if k.startswith('test_')]
    passed = 0
    for test in tests:
        try:
            test()
            passed += 1
            print('ok  ', test.__name__)
        except Exception:
            print('FAIL', test.__name__)
            traceback.print_exc(limit=4)
    print(f'{passed}/{len(tests)} passed')
    sys.exit(passed != len(tests))
