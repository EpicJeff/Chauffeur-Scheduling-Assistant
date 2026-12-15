"""Landing paths through real ops, normalization and the pure flight model."""
import copy
import math
import os
import tempfile

os.environ.pop('HA_BASE_URL', None)
os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='chauffeur_paths_')
from test_twin_model_ops_more import _house, _b
from services import twin_model_ops as ops, twin_model_bridge as bridge, twin_plan
from services.twin_stairs import (stair_flights, stair_path_problem, stair_footprint,
                                  stacking_problem, pair_blocked, stair_opening, _path_overlap)

PATHS = [ [[2,4],[14,4],[14,10]], [[2,4],[10,4],[10,10],[2,10]],
          [[2,4],[11,4],[11,7],[2,7]] ]
SHARES = [[11,4], [8,7], [8,7]]

def fixture(path, **kw):
    return {'id':'s', 'level':'L1', 'from':path[0], 'to':path[-1], 'path':path,
            'width':3, 'rise_to':9, 'risers':15, 'style':'closed', **kw}

REFUSALS = [
    (fixture([[0,0]]), 'Give an L or U stair 3 to 5 points.'),
    (fixture([[0,0],[8,0],[True,4]]), 'Give an L or U stair 3 to 5 points.'),
    (fixture([[0,0],[8,0],[16,0]]), 'Each turn of the stair must be 90 degrees.'),
    (fixture([[0,0],[8,0],[0,0]]), 'Each turn of the stair must be 90 degrees.'),
    (fixture([[0,0],[0,0],[0,8]]), 'Each turn of the stair must be 90 degrees.'),
    (fixture([[0,0],[4,0],[4,4],[0,4],[0,0],[4,0]]), 'Give an L or U stair 3 to 5 points.'),
    (fixture([[0,0],[8,0],[12,4]]), 'Each turn of the stair must be 90 degrees.'),
    (fixture([[0,0],[1,0],[1,8]]), 'Make each leg of the stair longer than its landings.'),
    (fixture([[0,0],[9,0],[9,2],[0,2]]), 'Make each leg of the stair longer than its landings.'),
    (fixture([[0,0],[10,0],[10,3],[7,3],[7,13]]), 'Make each leg of the stair longer than its landings.'),
    (fixture([[0,0],[4,0],[4,4]], rise_to=.5, risers=1), 'Add more rise or fewer turns.'),
    (fixture([[0,0],[8,0],[8,6],[0,6],[0,-2]]), 'The stair would cross itself.'),
    (fixture([[0,0],[4,0],[4,4]]), 'Make the stair longer (maximum pitch is 45 degrees).'),
    (fixture([[0,0],[30,0],[30,30]]), 'Make the stair shorter (minimum pitch is 20 degrees).'),
]
TWO_POINT_REFUSALS = [
    (fixture([[0,0],[1,0]]), 'Make the stair longer (maximum pitch is 45 degrees).'),
    (fixture([[0,0],[40,0]]), 'Make the stair shorter (minimum pitch is 20 degrees).'),
]

def stacking_cases():
    lower = fixture(PATHS[0], opening='headroom')
    upper_path = [[13,5],[13,17],[19,17]]
    upper = fixture(upper_path, id='upper', level='L2', rise_to=18)
    base = {'levels':[{'id':'L1','elevation':0}, {'id':'L2','elevation':9}],
            'walls':[], 'stairs':[lower, upper]}
    cases = [(base, 'The foot of this stair is over the opening below.')]
    clear = copy.deepcopy(base)
    clear['stairs'][1] = fixture([[30,5],[30,17],[36,17]], id='upper', level='L2', rise_to=18)
    cases.append((clear, None))
    solid = copy.deepcopy(base)
    solid['stairs'][1]['style'] = 'solid'
    cases.append((solid, 'Use closed or open for a stair above another flight.'))
    # A two-point lower path still uses the headroom-trimmed straight opening.
    straight = copy.deepcopy(base)
    straight['stairs'][0] = fixture([[2,4],[14,4]], rise_to=9, opening='headroom')
    straight['stairs'][1] = fixture([[2,4],[14,4],[14,10]], id='upper', level='L2', rise_to=18)
    cases.append((straight, None))
    # The real L opening leaves its first tread covered by the upper slab.
    covered = copy.deepcopy(base)
    covered['stairs'][1] = fixture(PATHS[0], id='upper', level='L2', rise_to=18)
    cases.append((covered, None))
    degenerate = copy.deepcopy(base)
    degenerate['stairs'][1] = {**upper, 'path':None, 'to':upper['from']}
    cases.append((degenerate, None))
    return cases

def run():
    model = _house(2)
    _b(model)['levels'][1]['elevation'] = 9
    bid = _b(model)['id']
    def add(s):
        return {'op':'add_stair','building':bid, **{k:v for k,v in s.items() if k not in ('id','risers')}}
    def refuse(source, operation, message):
        before = copy.deepcopy(source)
        try: ops.apply(source, operation)
        except ops.Refused as exc: assert str(exc) == message, str(exc)
        else: raise AssertionError('accepted: '+message)
        assert before == source
    for path, shares in zip(PATHS, SHARES):
        s = fixture(path)
        assert stair_path_problem(s, 0) is None
        pieces = stair_flights(s, 0)
        assert [f['risers'] for f in pieces['flights']] == shares
        assert len(pieces['landings']) == 1
        assert math.isclose(pieces['flights'][-1]['top'], 9)
        assert len(stair_footprint(s,0)) == len(shares)+len(pieces['landings'])
        changed = ops.apply(model, add(s))[0]
        stored = _b(changed)['stairs'][0]
        assert stored['from'] == path[0] and stored['to'] == path[-1] and stored['risers'] == 15
        tuple_input = fixture(tuple(tuple(p) for p in path))
        normalized = _b(ops.apply(model, add(tuple_input))[0])['stairs'][0]
        assert normalized['path'] == path and all(type(p) is list for p in normalized['path'])
    for s, message in REFUSALS:
        assert stair_path_problem(s,0) == message
        assert stair_flights(s,0) is None
        refuse(model,add(s),message)
    for s, message in TWO_POINT_REFUSALS:
        refuse(model, add(s), message)
    for path in (PATHS[0], [[2,4],[14,4]]):
        expected = stair_flights(fixture(path), 0)
        for risers in (None, 0, -2):
            candidate = fixture(path, risers=risers)
            if risers is None:
                candidate.pop('risers')
            assert stair_flights(candidate, 0) == expected
        for rise in (0, -1):
            assert stair_flights(fixture(path, rise_to=rise), 0) is None
    square = [[0,0],[2,0],[2,2],[0,2]]
    for polygon in ([], [[0,0]], [[0,0],[2,0]]):
        assert _path_overlap(polygon, square) == _path_overlap(square, polygon) == 0
    for building, message in stacking_cases():
        assert stacking_problem(building) == message
        if message == 'The foot of this stair is over the opening below.':
            assert pair_blocked(building, building['stairs'][1], building['stairs'][0], 'foot')
    straight = ops.apply(model, add(fixture([[2,4],[14,4]])))[0]
    assert 'path' not in _b(straight)['stairs'][0]
    changed = ops.apply(model,add(fixture(PATHS[0])))[0]
    s = _b(changed)['stairs'][0]
    update = {'op':'update_stair','building':bid,'id':s['id']}
    sloped_message = 'Sloped stair ceilings work on straight stairs only.'
    refuse(model, {**add(fixture(PATHS[0])), 'ceiling':'sloped'}, sloped_message)
    refuse(changed, {**update, 'ceiling':'sloped'}, sloped_message)
    sloped = ops.apply(model, {**add(fixture([[2,4],[14,4]])), 'ceiling':'sloped'})[0]
    refuse(sloped, {**update, 'id':_b(sloped)['stairs'][0]['id'], 'path':PATHS[0]}, sloped_message)
    raw_sloped = bridge.flatten(changed)
    _b(raw_sloped)['stairs'][0]['ceiling'] = 'sloped'
    clean, notes = twin_plan.normalize(raw_sloped)
    assert 'ceiling' not in _b(clean)['stairs'][0]
    assert any('sloped stair ceilings work on straight stairs only' in note for note in notes)
    moved = ops.apply(changed,{**update,'from':[20,20],'to':[14,32]})[0]
    assert _b(moved)['stairs'][0]['path'] == [[20,20],[20,32],[14,32]]
    assert _b(changed)['stairs'][0]['path'] == PATHS[0]
    changed_path = [[2,4],[14,4],[14,11]]
    reshaped = ops.apply(changed,{**update,'path':changed_path})[0]
    assert _b(reshaped)['stairs'][0]['to'] == changed_path[-1]
    refuse(changed,{**update,'to':[15,10]},'Drag the landings to reshape an L or U stair.')
    dropped = ops.apply(changed,{**update,'path':None})[0]
    assert 'path' not in _b(dropped)['stairs'][0]
    assert _b(dropped)['stairs'][0]['from'] == s['from']
    assert _b(dropped)['stairs'][0]['to'] == s['to']
    raw = bridge.flatten(changed)
    _b(raw)['stairs'][0]['path'] = [[0,0],[4,0],[5,5]]
    clean, notes = twin_plan.normalize(raw)
    assert 'path' not in _b(clean)['stairs'][0]
    assert f'Dropped invalid stair path on {s["id"]}; expected 3 to 5 points with 90 degree turns.' in notes
    raw = bridge.flatten(changed)
    _b(raw)['stairs'][0]['from'] = [99,99]
    clean, _ = twin_plan.normalize(raw)
    assert _b(clean)['stairs'][0]['from'] == PATHS[0][0]
    assert _b(bridge.assemble(bridge.flatten(changed))[0])['stairs'][0]['path'] == PATHS[0]
    _b(changed)['levels'].append({'id':'L3','elevation':18,'ceiling':9})
    refuse(changed,{'op':'add_stair','building':bid,'level':'L2','rise_to':18,
                   'from':[13,2], 'to':[13,14], 'style':'solid'},
           'Use closed or open for a stair above another flight.')
    refuse(changed, add(stacking_cases()[0][0]['stairs'][1]),
           'The foot of this stair is over the opening below.')
    legacy = copy.deepcopy(_b(changed))
    legacy['stairs'].append({'id':'upper','level':'L2','from':[13,2],'to':[13,14],
                             'width':3,'rise_to':18,'risers':15,'style':'solid'})
    assert stacking_problem(legacy, legacy) is None
    edited = copy.deepcopy(legacy)
    edited['stairs'][0]['path'] = [[2,4],[5,4],[5,10],[14,10]]
    assert stair_opening(edited['stairs'][0], cut={'start':0, 'elevation':9}), 'needed nosing starts a connected suffix through the next landing'
    assert stacking_problem(edited, legacy) == 'Use closed or open for a stair above another flight.'
    print('PASS path ops, literal riser shares, refusals, moves, saved plans and stacking')

if __name__ == '__main__': run()
