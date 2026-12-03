"""Real flatten -> Node porchRect -> editor route, including each reviewed repro."""
from copy import deepcopy
import json
import subprocess

from test_twin_add_porch_ops import seed, seed_proposal, post, garden, _house, _b, _client, _enforced, storage, ts, bridge, ops


def wing(east=26):
    model = _house(); b = _b(model)
    points = [[20, -8], [east, -8], [east, 10]]
    b['joints'] += [dict(id=f'wing-{i}', level='L1', at=p) for i, p in enumerate(points)]
    for i, pair in enumerate([['j2', 'wing-0'], ['wing-0', 'wing-1'], ['wing-1', 'wing-2'], ['wing-2', 'j3']]):
        b['walls'].append(dict(id=f'wing-wall-{i}', level='L1', joints=pair, kind='solid', exterior=True, height=9, thickness=.5))
    next(w for w in b['walls'] if w['id'] == 'e')['exterior'] = False
    b['rooms'].append(dict(id='wing', level='L1', kind='room', name='Wing',
                           polygon=[[20, 0], *points, [20, 10]], joints=['j2', 'wing-0', 'wing-1', 'wing-2', 'j3']))
    return model


def offset_partition_wing():
    model = wing(30); b = _b(model)
    for name, ends in [('partition-a', [[25, 0], [25, 10]]),
                       ('partition-b', [[24.4, -6], [24.4, -8]])]:
        ids = [f'{name}-{i}' for i in range(2)]
        b['joints'] += [dict(id=jid, level='L1', at=p) for jid, p in zip(ids, ends)]
        b['walls'].append(dict(id=name, level='L1', joints=ids, kind='solid',
                               exterior=False, height=9, thickness=.5))
    return model


def client_rect(model, press, drag):
    flat = _b(bridge.flatten(model))
    floor = {key: [v for v in flat[key] if v.get('level') == 'L1' and not v.get('derived')]
             for key in ('walls', 'joints', 'rooms')}
    script = """
import {readFileSync} from 'node:fs';
const source = readFileSync('static/twin/editor/porch_snap.js', 'utf8');
const {porchRect} = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));
const {floor, press, drag} = JSON.parse(readFileSync(0, 'utf8'));
console.log(JSON.stringify(porchRect(floor, press, drag, {roof:'none'})));
"""
    result = subprocess.run(['node', '--input-type=module', '-e', script],
                            input=json.dumps(dict(floor=floor, press=press, drag=drag)),
                            text=True, capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def run():
    client = _client(); failures = []
    cases = [
        ('baseline', _house(), [4, 0], [10, -6]),
        ('M1 joint', garden(_house(), [[3.3, -6.6], [0, -10]]), [4, 0], [10, -6]),
        ('M1 wall', garden(_house(), [[10.5, -2], [10.5, -12]]), [4, 0], [10, -6]),
        ('near corner', _house(), [4, 0], [11.4, -6]),
        ('inward fold', _house(), [4, 0], [10, 6]),
        ('L wing clamp', wing(), [14, 0], [24, -6]),
        ('offset partitions wing clamp', offset_partition_wing(), [14, 0], [24.5, -6]),
        ('proposal wall', garden(_house(), [[3, -6.5], [18, -6.5]], 'proposal'), [4, 0], [10, -6]),
        ('ghost wall', garden(_house(), [[3, -6.5], [18, -6.5]], 'ghost'), [4, 0], [10, -6]),
        ('unsettled targets', garden(_house(), [[11.5, -6.6], [0, -10]]), [4, 0], [11.4, -6]),
        ('collapsed size', _house(), [.2, 0], [.8, -.5]),
    ]
    with _enforced():
        for name, model, press, drag in cases:
            try:
                if name == 'proposal wall':
                    seed_proposal(model)
                else:
                    seed(model)
                model = ts.current_model()
                if name == 'proposal wall':
                    assert next(w for w in _b(model)['walls'] if w['id'] == 'garden')['state'] == 'proposal'
                result = client_rect(model, press, drag)
                if name in ('unsettled targets', 'collapsed size'):
                    reason = ('A porch corner lands just off another corner or wall: end it on that corner or at least 1 ft away.'
                              if name == 'unsettled targets' else 'A porch needs at least 4 by 4 feet.')
                    assert result['reason'] == reason, result
                    count = len(ts.rounds())
                    refused = post(client, dict(op='add_porch', building='B1', level='L1', roof='none',
                                                polygon=result['preview']), 400)
                    assert refused['error'] == result['reason'], refused
                    assert ts.current_model() == model and len(ts.rounds()) == count
                    print('  ok', name, 'client and route give the same atomic refusal')
                    continue
                assert not result.get('reason'), result
                if name == 'offset partitions wing clamp':
                    assert result['polygon'] == [[14, 0], [20, 0], [20, -6], [14, -6]], result
                operation = dict(op='add_porch', building='B1', level='L1', roof='none',
                                 polygon=result['polygon'], host_wall=result['host'])
                saved = post(client, operation)
                room = next(r for r in _b(saved['model'])['rooms'] if r['kind'] == 'porch')
                assert {tuple(p) for p in room['polygon']} == {tuple(p) for p in result['polygon']}, (room, result)
                # Independent fixed-point oracle: use the actual mutating draw snap on a fresh copy per corner.
                for point in result['polygon']:
                    oracle = deepcopy(_b(model))
                    oracle['walls'] = [w for w in oracle['walls'] if w.get('state') != 'proposal']
                    target = ops._joint(oracle, 'L1', point, snap=True)['at']
                    assert all(abs(a-b) <= 1e-9 for a, b in zip(point, target)), (point, target)
                print('  ok', name, 'client polygon equals stored polygon and is a draw fixed point')
            except AssertionError as exc:
                failures.append((name, str(exc)))
                print('  FAIL', name, str(exc))
    assert not failures, failures


if __name__ == '__main__':
    try:
        run()
    finally:
        storage.db.close()
