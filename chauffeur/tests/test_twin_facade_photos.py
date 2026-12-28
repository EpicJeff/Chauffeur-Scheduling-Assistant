"""Invented L-shaped house; image marks rendered independently of the fitter."""
import os
# Small solve matrices: many BLAS threads made solves about three times slower.
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
from copy import deepcopy
from io import BytesIO
import math
import os
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('CHAUFFEUR_DATA_DIR', tempfile.mkdtemp(prefix='facade-photos-'))
from services import twin_facade_photos as facade, twin_photo_metrology as metrology

SIZE = (1300, 1100)
FOCAL = .75  # Wide phone lens: retain wall-end anchors even after an 80 px crop.
ANGLES = {'front': 0, 'front-left': -60, 'front-right': 60, 'rear': 180}


def house():
    lower = [[0, 0], [14, 0], [14, -.8], [18, -.8], [18, -9], [34, -9], [34, 25], [0, 25]]
    upper = [[0, 0], [34, 0], [34, 25], [0, 25]]
    b = {'levels': [{'id': 'main', 'elevation': 0, 'ceiling': 10.2, 'outline': lower},
                    {'id': 'upper', 'elevation': 11.2, 'ceiling': 9.3, 'outline': upper}],
         'walls': [], 'rooms': [{'id': 'living', 'level': 'main', 'kind': 'living',
                                  'polygon': [[0, 0], [14, 0], [14, 25], [0, 25]]}], 'openings': []}
    for level, outline in [('main', lower), ('upper', upper)]:
        for i, (a, z) in enumerate(zip(outline, outline[1:] + outline[:1])):
            # Split the long rear edge to exercise joining.
            segments = [(a, z)] if i != len(outline) - 2 else [(a, [(a[0]+z[0])/2, a[1]]),
                                                                ([(a[0]+z[0])/2, a[1]], z)]
            for j, (p, q) in enumerate(segments):
                b['walls'].append({'id': f'{level}-{i}-{j}', 'level': level,
                                   'from': p, 'to': q, 'exterior': True})
    b['openings'] = [{'id': 'entry', 'wall': 'main-0-0', 'kind': 'door', 'at': 6,
                      'width': 3, 'sill': 0, 'head': 7, 'rooms': ['living']}]
    return b


def frame(w):
    a, b = np.array(w['from']), np.array(w['to'])
    return a, (b-a)/np.linalg.norm(b-a), np.linalg.norm(b-a)


def truth(ctx, count=2):
    out = []
    for w in ctx['walls']:
        a, u, length = frame(w)
        if length < 6:
            continue
        for n in range(count):
            station = length*(n+1)/(count+1)
            out.append({'wall': w['id'], 'level': w['level'], 'kind': 'window',
                        'station': station, 'center': (a+u*station).tolist(),
                        'width': min(2.6, length/(count+1)*.6), 'sill': 2.5, 'head': 7.4})
    return out


def render(ctx, side, index=0, *, noise=0, crop=0, count=2):
    angle = math.radians(ANGLES[side])
    d = np.array([math.sin(angle), -math.cos(angle)])
    xy = np.array([17, 8]) + (60 if side=='rear' else 47)*d
    forward = np.array([17, 8])-xy
    pose = np.array([1. if side=='rear' else FOCAL, *xy, 5., math.atan2(forward[0], forward[1]), .15, 0.])
    rng = np.random.default_rng(174 + index)

    def pixels(points):
        result = metrology.project(pose, np.array(points), SIZE) + [crop, 0]
        return (result + rng.normal(0, noise, result.shape)).tolist()

    marks = {'corners': [], 'floors': [], 'eaves': [], 'openings': []}
    seen = [w for w in ctx['walls'] if np.dot(xy-(np.array(w['from'])+w['to'])/2, w['normal']) > 1]
    ids = {c for w in seen for c in w['corners']}
    for cid, c in ctx['corners'].items():
        if cid in ids:
            base = ctx['levels'][c['level']]['base']
            marks['corners'].append({'corner': cid, 'points': pixels([[*c['at'], base+.3], [*c['at'], base+8]])})
    for w in seen:
        a, u, length = frame(w)
        z = ctx['levels'][w['level']]['plate']
        marks['eaves'].append({'wall': w['id'], 'points': pixels([[*(a+u*length*.2), z], [*(a+u*length*.8), z]])})
        if w['floor_anchor']:
            marks['floors'].append({'wall': w['id'], 'points': pixels([[5, 0, 0], [7, 0, 0]])})
    expected = []
    for o in truth(ctx, count):
        w = next(w for w in seen if w['id'] == o['wall']) if any(w['id'] == o['wall'] for w in seen) else None
        if w is None:
            continue
        a, u, _ = frame(w)
        right = np.array([-w['normal'][1], w['normal'][0]])
        sign = 1 if u@right > 0 else -1
        l, r = (a+u*(o['station']-sign*o['width']/2), a+u*(o['station']+sign*o['width']/2))
        base = w['base']
        marks['openings'].append({'wall': w['id'], 'kind': 'window',
                                  'corners': pixels([[*l, base+o['sill']], [*r, base+o['sill']],
                                                     [*r, base+o['head']], [*l, base+o['head']]])})
        expected.append(o)
    return {'photo': index, 'side': side, 'size': list(SIZE), 'marks': marks}, expected


def check_geometry(result, expected, tolerance):
    assert any(p['used'] for p in result['photos']), result
    for level, plate in result['plates'].items():
        target = {'main': 10.2, 'upper': 20.5}[level]
        assert abs(plate['value']-target) < tolerance, (level, plate, target)
        assert plate['error'] >= .1 and plate['photos']
    for target in expected:
        candidates = [o for o in result['openings'] if o['wall'] == target['wall']]
        assert candidates, (target, result)
        o = min(candidates, key=lambda o: math.dist(o['center'], target['center']))
        for key in ('width', 'sill', 'head'):
            assert abs(o[key]-target[key]) < tolerance, (key, target, o)
        assert math.dist(o['center'], target['center']) < tolerance, (target, o)
        assert all(error >= .1 for error in o['errors'].values())


def test_context_and_sketch():
    b = house()
    ctx = facade.contexts(b)
    shuffled = deepcopy(b)
    for key in ('walls', 'levels', 'openings', 'rooms'):
        shuffled[key].reverse()
    assert ctx == facade.contexts(shuffled)
    assert len(ctx['walls']) == 12
    png, walls, corners = facade.sketch(ctx, 'front')
    assert Image.open(BytesIO(png)).format == 'PNG'
    assert walls and corners
    assert all(next(w for w in ctx['walls'] if w['id'] == wid)['normal'][1] <= 0 for wid in walls)
    without_doors = facade.sketch({**ctx, 'doors': []}, 'front')[0]
    assert without_doors != png
    assert not facade.contexts({'walls': [], 'levels': []})['walls']


def test_open_upper_and_joint_representation():
    b = house()
    b['levels'][1].pop('outline')
    b['walls'] = [w for w in b['walls'] if w['id'] != 'upper-2-0' and w['id'] != 'upper-2-1']
    b['rooms'].append({'id': 'bed', 'kind': 'bedroom', 'level': 'upper',
                       'polygon': [[0, 0], [34, 0], [34, 25], [0, 25]]})
    ctx = facade.contexts(b)
    front = next(w for w in ctx['walls'] if w['level']=='upper' and w['from'][1]==w['to'][1]==0)
    assert np.allclose(front['normal'], [0, -1])
    b['joints'] = []
    for i, w in enumerate(b['walls']):
        w['joints'] = [f'{i}-a', f'{i}-b']
        for key, jid in zip(('from', 'to'), w['joints']):
            b['joints'].append({'id': jid, 'at': w.pop(key)})
    assert facade.contexts(b) == ctx


def test_floor_permission():
    b = house()
    assert any(w['floor_anchor'] for w in facade.contexts(b)['walls'])
    b['rooms'][0]['kind'] = 'garage'
    assert not any(w['floor_anchor'] for w in facade.contexts(b)['walls'])
    b['rooms'][0]['kind'] = 'living'
    b['openings'][0]['kind'] = 'garage'
    assert not any(w['floor_anchor'] for w in facade.contexts(b)['walls'])
    # Two ordinary doors on one joined wall: one enters the garage. The
    # garage's lower sill cannot become the house's zero just because an
    # entry door also exists somewhere on that wall.
    b = house()
    b['rooms'][0]['polygon'] = [[0,0],[8,0],[8,25],[0,25]]
    b['rooms'].append({'id':'garage-room', 'level':'main', 'kind':'garage',
                       'polygon':[[8,0],[14,0],[14,25],[8,25]]})
    b['openings'][0]['at'] = 3
    b['openings'].append({'id':'garage-entry', 'wall':'main-0-0', 'kind':'door', 'at':11,
                          'width':3, 'sill':-1.2, 'head':6, 'rooms':['garage-room']})
    ctx = facade.contexts(b)
    read, _ = render(ctx, 'front-left')
    w = next(w for w in ctx['walls'] if w['floor_anchor'])
    corners = opening_pixels(ctx,w,'front-left',11,3,-1.2,6)
    read['marks']['floors'] = [{'wall':w['id'], 'points':corners[:2]}]
    read['marks']['openings'].append({'wall':w['id'], 'kind':'door', 'corners':corners})
    result = facade.solve(ctx, [read])
    door = next(o for o in result['openings'] if o['kind']=='door')
    assert abs(door['sill']+1.2)<.15, (door, result)
    assert any('outside the known non-garage door sill' in r['reason'] for r in result['rejected'])


def test_exact_single_and_joint():
    ctx = facade.contexts(house())
    read, expected = render(ctx, 'front-left')
    check_geometry(facade.solve(ctx, [read]), expected, .15)
    reads = [render(ctx, side, i)[0] for i, side in enumerate(ANGLES)]
    check_geometry(facade.solve(ctx, reads), truth(ctx), .15)


def test_measurements_override_initial_heights_and_are_deterministic():
    ctx = facade.contexts(house())
    reads = [render(ctx, side, i)[0] for i, side in enumerate(ANGLES)]
    guesses = deepcopy(ctx)
    guesses['levels']['main']['plate'] = 8.5
    guesses['levels']['upper']['plate'] = 18.7
    before = deepcopy(reads)
    result = facade.solve(guesses, reads)
    check_geometry(result, truth(ctx), .15)
    assert result == facade.solve(guesses, reads)
    assert before == reads


def test_noise_and_crop():
    ctx = facade.contexts(house())
    for crop, noise in [(0, 3), (80, 0), (80, 3)]:
        reads = [render(ctx, side, i, noise=noise, crop=crop if i==2 else 0)[0] for i, side in enumerate(ANGLES)]
        result = facade.solve(ctx, reads)
        try:
            check_geometry(result, truth(ctx), .4)
        except AssertionError as exc:
            raise AssertionError(('crop/noise', crop, noise, 'right camera', result['photos'][2], exc)) from exc


def test_unseen_and_invalid_photos():
    ctx = facade.contexts(house())
    read, _ = render(ctx, 'front')
    read['marks']['eaves'] = [m for m in read['marks']['eaves'] if next(w for w in ctx['walls'] if w['id']==m['wall'])['level']=='main']
    assert 'upper' not in facade.solve(ctx, [read])['plates']
    assert facade.solve(ctx, []) == {'photos': [], 'plates': {}, 'openings': [], 'rejected': []}
    for mode in ('empty', 'few', 'mirror'):
        r, _ = render(ctx, 'front-left')
        if mode == 'empty':
            r['marks'] = {key: [] for key in r['marks']}
        elif mode == 'few':
            r['marks']['corners'] = r['marks']['corners'][:1]
            r['marks']['floors'] = []
        else:
            for rows in r['marks'].values():
                for row in rows:
                    for p in row.get('points', row.get('corners', [])):
                        p[0] = SIZE[0]-p[0]
        result = facade.solve(ctx, [r])
        assert not result['photos'][0]['used'] and result['photos'][0]['reason'], (mode, result)


def test_bad_anchor_and_wall():
    ctx = facade.contexts(house())
    for key in ('corners', 'eaves', 'openings'):
        reads = [render(ctx, side, i)[0] for i, side in enumerate(ANGLES)]
        mark = reads[1]['marks'][key][0]
        if key == 'openings':
            shared_wall = next(w['id'] for w in ctx['walls'] if w['level']=='main' and w['from']==[0.,0.] and w['to']==[14.,0.])
            mark = next(o for o in reads[1]['marks'][key] if o['wall']==shared_wall)
            mark['wall'] = 'unknown'
        else:
            for point in mark['points']:
                point[0] += 95
                point[1] -= 65
        result = facade.solve(ctx, reads)
        check_geometry(result, truth(ctx), .4)
        assert result['rejected']


def test_overlap_odd_photo_and_hidden_edges():
    ctx = facade.contexts(house())
    for mode in ('overlap', 'odd', 'hidden'):
        reads = [render(ctx, side, i)[0] for i, side in enumerate(ANGLES)]
        shared_wall = next(w['id'] for w in ctx['walls'] if w['level']=='main' and w['from']==[0.,0.] and w['to']==[14.,0.])
        row = next(o for o in reads[1]['marks']['openings'] if o['wall']==shared_wall)
        if mode == 'overlap':
            reads[1]['marks']['openings'].append(deepcopy(row))
        elif mode == 'odd':
            for p in row['corners']:
                p[1] += 55
        else:
            row['corners'][2] = row['corners'][3] = None
            row['corners'][1][0] = row['corners'][0][0] + .5
        result = facade.solve(ctx, reads)
        check_geometry(result, truth(ctx), .4)
        assert result['rejected'], (mode, result)
        if mode == 'hidden':
            target = next(o for o in truth(ctx) if o['wall']==shared_wall)
            measured = min((o for o in result['openings'] if o['wall']==shared_wall),
                           key=lambda o: math.dist(o['center'], target['center']))
            assert measured['errors']['width'] > .75
            assert 1 not in measured['photos']
        if mode == 'odd':
            target = next(o for o in truth(ctx) if o['wall']==shared_wall)
            measured = min((o for o in result['openings'] if o['wall']==shared_wall),
                           key=lambda o: math.dist(o['center'], target['center']))
            assert measured['photos']==[0,2]


def opening_pixels(ctx, wall, side, station, width, sill, head, depth=0):
    angle = math.radians(ANGLES[side])
    d = np.array([math.sin(angle), -math.cos(angle)])
    xy = np.array([17, 8])+(60 if side=='rear' else 47)*d
    forward = np.array([17, 8])-xy
    pose = [1. if side=='rear' else FOCAL, *xy, 5., math.atan2(forward[0], forward[1]), .15, 0.]
    a, u, _ = frame(wall)
    normal = np.array(wall['normal'])
    sign = 1 if u @ np.array([-normal[1], normal[0]]) > 0 else -1
    l, r = [a+u*(station+delta*sign*width/2)+normal*depth for delta in (-1, 1)]
    return metrology.project(pose, [[*l, wall['base']+sill], [*r, wall['base']+sill],
                                     [*r, wall['base']+head], [*l, wall['base']+head]], SIZE).tolist()


def test_reassign_neighbor_and_cross_photo_overlap():
    ctx = facade.contexts(house())
    wrong = next(w for w in ctx['walls'] if w['level']=='main' and w['from']==[0., 0.] and w['to']==[14., 0.])
    right = next(w for w in ctx['walls'] if w['level']=='main' and w['from']==[14., -.8] and w['to']==[18., -.8])
    reads = [render(ctx, side, i)[0] for i, side in enumerate(ANGLES)]
    for r in reads[:3]:
        r['marks']['openings'].append({'wall': wrong['id'] if r['photo']==1 else right['id'], 'kind': 'window',
                                      'corners': opening_pixels(ctx, right, r['side'], 2, 1.8, 2.5, 7.4)})
    result = facade.solve(ctx, reads)
    found = [o for o in result['openings'] if o['wall']==right['id']]
    assert len(found)==1 and found[0]['photos']==[0, 1, 2], (found, result['rejected'])
    assert abs(found[0]['width']-1.8)<.15
    assert any('moved off-wall' in r['reason'] for r in result['rejected'])
    reads[0]['marks']['openings'].append({'wall':wrong['id'], 'kind':'window',
                                         'corners':opening_pixels(ctx,wrong,'front',20,2,2.5,7.4)})
    result = facade.solve(ctx, reads)
    assert any('no facing wall spans' in r['reason'] for r in result['rejected'])
    # A wider partly occluded duplicate can fall outside the centre threshold,
    # yet overlap by > half the narrower frame; it must still form one group.
    walls = {w['id']: w for w in ctx['walls']}
    rows = []
    for p, center, width in [(0, 5., 8.), (1, 7.2, 4.)]:
        rows.append({'photo':p, 'center':center, 'width':width, 'sill':2., 'head':7.,
                     'sd':.5, 'full':True, 'square':1., 'tag':(p,'openings',0),
                     'row':{'wall':wrong['id'], 'kind':'window', 'corners':[[1,1]]*4}})
    rejected = []
    groups = facade._group(rows, walls, rejected)
    assert len(groups)==1


def test_high_and_bay():
    ctx = facade.contexts(house())
    w = next(w for w in ctx['walls'] if w['level']=='main' and w['from']==[0., 0.] and w['to']==[14., 0.])
    reads = [render(ctx, side, i)[0] for i, side in enumerate(ANGLES)]
    for r in reads[:3]:
        r['marks']['openings'].append({'wall':w['id'], 'kind':'window',
                                      'corners':opening_pixels(ctx,w,r['side'],7,2,12,15)})
    result = facade.solve(ctx, reads)
    high = [o for o in result['openings'] if o['high']]
    assert len(high)==1 and high[0]['level'] is None and high[0]['storey'] is None, result
    assert abs(high[0]['head']-15)<.15
    reads = [render(ctx, side, i)[0] for i, side in enumerate(ANGLES)]
    for r in reads[:3]:
        row = next(o for o in r['marks']['openings'] if o['wall']==w['id'])
        row.update(bay=True, corners=opening_pixels(ctx,w,r['side'],14/3,2.6,2.5,7.4,1.8))
    result = facade.solve(ctx, reads)
    bays = [o for o in result['openings'] if o['bay']]
    assert len(bays)==1 and abs(bays[0]['depth']-1.8)<.4, (bays, result['rejected'])


def test_photo_loses_many_marks():
    ctx = facade.contexts(house())
    wall = next(w for w in ctx['walls'] if w['level']=='main' and w['from']==[0.,0.] and w['to']==[14.,0.])
    reads = [render(ctx, side, i)[0] for i, side in enumerate(ANGLES) if i < 3]
    for r in reads:
        r['marks']['openings'] = [{'wall':wall['id'], 'kind':'window',
                                   'corners':opening_pixels(ctx,wall,r['side'],1+j*.6,.3,2.5,7.4)} for j in range(20)]
    # Inconsistent shifts cannot be explained by a crop (free principal point).
    for j, row in enumerate(reads[1]['marks']['openings']):
        for p in row['corners']:
            p[1] += 65 if j % 2 else -65
    result = facade.solve(ctx, reads)
    photo = next(p for p in result['photos'] if p['photo']==1)
    assert not photo['used'] and photo['reason'], result
    expected = [{'wall':wall['id'], 'center':[1+j*.6,0], 'width':.3, 'sill':2.5, 'head':7.4} for j in range(20)]
    check_geometry(result, expected, .15)


def test_speed():
    ctx = facade.contexts(house())
    reads = [render(ctx, side, i, count=8)[0] for i, side in enumerate(ANGLES)]
    for read in reads:
        read['marks']['openings'] = read['marks']['openings'][:15]
    assert [len(r['marks']['openings']) for r in reads] == [15]*4
    start = time.perf_counter()
    result = facade.solve(ctx, reads)
    elapsed = time.perf_counter()-start
    print('four-photo timing:', round(elapsed, 3), 'seconds;', [len(r['marks']['openings']) for r in reads], 'openings')
    assert elapsed < 15, elapsed
    assert all(p['used'] for p in result['photos']), result['photos']


def test_solver_has_no_storage_or_file_io():
    ctx = facade.contexts(house())
    read, expected = render(ctx, 'front-left')
    with patch('builtins.open', side_effect=AssertionError('numerical solve opened a file')):
        result = facade.solve(ctx, [read])
    check_geometry(result, expected, .15)
    assert 'services.storage' not in sys.modules


def test_roomless_floor_anchors():
    b = house()
    b['rooms'] = []
    def anchored():
        return any(w['floor_anchor'] for w in facade.contexts(b)['walls'])
    assert anchored()  # No garage, front entry.
    b['openings'].append(dict(id='garage', wall='main-4-0', kind='garage', at=8, width=16))
    assert anchored()  # Front entry is beyond the garage's sideways region.
    b['openings'][0].update(wall='main-3-0', at=4)
    assert not anchored()  # Side entry enters the garage's region.
    b['openings'] = [dict(id='slider', wall='main-0-0', kind='slider', at=6, width=6)]
    assert anchored()


def test_low_windows_and_joint_camera_guard():
    ctx = facade.contexts(house())
    original = truth
    for sill in (-1.1, -4):
        def low_truth(context, count=2):
            rows = original(context, count)
            for o in rows:
                if o['level'] == ctx['lowest']:
                    o.update(sill=sill, head=5)
            return rows
        with patch(__name__+'.truth', side_effect=low_truth):
            read, _ = render(ctx, 'front-left')
        read['marks']['floors'] = []
        # Model the understated uncertainty reported by the problematic camera.
        with patch.object(facade._Fit, 'error', return_value=.3):
            result = facade.solve(ctx, [read])
        if sill == -4:
            assert not result['photos'][0]['used'], result
            assert result['photos'][0]['reason'] == 'door sills are far from the floor'
        else:
            assert result['photos'][0]['used'], result
            assert result['openings'] and all(o.get('heights') is False for o in result['openings']), result
            assert result['plates'], result
    read, _ = render(ctx, 'front-left')
    with patch.object(facade, '_implausible_sills', side_effect=[False, True]):
        result = facade.solve(ctx, [read])
    assert not result['photos'][0]['used'] and not result['openings'], result


def test_floor_plausibility_guard():
    ctx = {'lowest': 'main', 'ground': 4, 'walls': [{'id': 'w', 'level': 'main'}]}
    def row(kind, sill, **kw):
        return dict(row=dict(wall='w', kind=kind, **kw), sill=sill, high=False)
    assert facade._implausible_sills(ctx, [row('door', -4)])
    assert facade._implausible_sills(ctx, [row('window', 0), row('window', 1)])
    assert not facade._implausible_sills(ctx, [row('window', 0)])
    assert not facade._implausible_sills(ctx, [row('window', 0, bay=True), row('window', 1)])
    assert not facade._implausible_sills(ctx, [row('garage', 2)])


TESTS = (test_low_windows_and_joint_camera_guard, test_floor_plausibility_guard, test_roomless_floor_anchors, test_context_and_sketch, test_exact_single_and_joint, test_noise_and_crop,
         test_measurements_override_initial_heights_and_are_deterministic,
         test_unseen_and_invalid_photos, test_bad_anchor_and_wall,
         test_overlap_odd_photo_and_hidden_edges, test_open_upper_and_joint_representation,
         test_floor_permission, test_reassign_neighbor_and_cross_photo_overlap,
         test_high_and_bay, test_photo_loses_many_marks, test_solver_has_no_storage_or_file_io, test_speed)
if __name__ == '__main__':
    failures = []
    for test in TESTS:
        try:
            test()
        except Exception as exc:
            failures.append(test.__name__)
            import traceback
            print('FAIL', test.__name__, type(exc).__name__, str(exc)[:1800])
            print('at', traceback.extract_tb(exc.__traceback__)[-1])
        else:
            print('ok', test.__name__)
    if failures:
        raise SystemExit(1)
