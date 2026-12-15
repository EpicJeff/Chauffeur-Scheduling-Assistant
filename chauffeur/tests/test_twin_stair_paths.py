"""Landing paths through real ops, normalization and the pure flight model."""
import copy
import math
import os
import tempfile

os.environ.pop('HA_BASE_URL', None)
os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='chauffeur_paths_')
from test_twin_model_ops_more import _house, _b
from services import twin_model_ops as ops, twin_model_bridge as bridge, twin_plan
from services.twin_stairs import stair_flights, stair_path_problem, stair_footprint, stacking_problem

PATHS = [ [[2,4],[14,4],[14,10]], [[2,4],[10,4],[10,10],[2,10]],
          [[2,4],[11,4],[11,7],[2,7]] ]
SHARES = [[11,4], [6,3,6], [8,7]]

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
    (fixture([[0,0],[4,0],[4,4]], rise_to=.5, risers=1), 'Add more rise or fewer turns.'),
    (fixture([[0,0],[8,0],[8,6],[0,6],[0,-2]]), 'The stair would cross itself.'),
    (fixture([[0,0],[4,0],[4,4]]), 'Make the stair longer (maximum pitch is 45 degrees).'),
    (fixture([[0,0],[30,0],[30,30]]), 'Make the stair shorter (minimum pitch is 20 degrees).'),
]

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
        assert len(pieces['landings']) == (2 if path is PATHS[1] else 1)
        assert math.isclose(pieces['flights'][-1]['top'], 9)
        assert len(stair_footprint(s,0)) == len(shares)+len(pieces['landings'])
        changed = ops.apply(model, add(s))[0]
        stored = _b(changed)['stairs'][0]
        assert stored['from'] == path[0] and stored['to'] == path[-1] and stored['risers'] == 15
    for s, message in REFUSALS:
        assert stair_path_problem(s,0) == message
        assert stair_flights(s,0) is None
        refuse(model,add(s),message)
    straight = ops.apply(model, add(fixture([[2,4],[14,4]])))[0]
    assert 'path' not in _b(straight)['stairs'][0]
    changed = ops.apply(model,add(fixture(PATHS[0])))[0]
    s = _b(changed)['stairs'][0]
    update = {'op':'update_stair','building':bid,'id':s['id']}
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
    legacy = copy.deepcopy(_b(changed))
    legacy['stairs'].append({'id':'upper','level':'L2','from':[13,2],'to':[13,14],
                             'width':3,'rise_to':18,'risers':15,'style':'solid'})
    assert stacking_problem(legacy, legacy) is None
    edited = copy.deepcopy(legacy)
    edited['stairs'][0]['path'] = [[2,4],[5,4],[5,10],[14,10]]
    assert stacking_problem(edited, legacy) == 'Use closed or open for a stair above another flight.'
    print('PASS path ops, literal riser shares, refusals, moves, saved plans and stacking')

if __name__ == '__main__': run()
