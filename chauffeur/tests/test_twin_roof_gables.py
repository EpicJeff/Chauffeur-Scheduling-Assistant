"""Gable metrology on invented houses. No saved household data or paid reads."""
import base64
from copy import deepcopy
from io import BytesIO
import math
from pathlib import Path
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import twin_roof_gables as g
from services import twin_photo_metrology as met

SECTION = {'id': 'roof-a', 'rect': [0, 0, 30, 24], 'kind': 'gable',
           'ridge': 'y', 'plate': 10, 'overhang': 1}


def pose(x=15, y=-65, target=(15, -1, 16)):
    distance = math.hypot(target[0]-x, target[1]-y)
    return np.array([1500., x, y, 6., math.atan2(target[0]-x, target[1]-y),
                     math.atan2(target[2]-6, distance), .004, 1000., 650.])


def project(cam, world):
    fw, right, up = met._axes(cam[:7])
    delta = np.asarray(world)-cam[1:4]
    depth = delta @ fw
    return np.array([cam[7]+cam[0]*(delta @ right)/depth,
                     cam[8]-cam[0]*(delta @ up)/depth]).T


def fixture(pitch=8, *, cam=None, section=None, photo=0, noise=None, end='y0'):
    section = section or SECTION
    target = next(t for t in g.targets([section]) if t['end'] == end)
    cam = pose() if cam is None else cam
    axis = target['axis']; across = 1-axis
    lo, hi = target['span']; middle = (lo+hi)/2
    def point(along, height):
        p = [0., 0., height]; p[axis] = target['at']; p[across] = along
        return p
    peak = np.array(point(middle, target['plate']+(hi-lo)*pitch/24))
    feet = [np.array(point(v, target['plate'])) for v in (lo, hi)]
    pixels = project(cam, [peak, *[peak+(f-peak)*t for f in feet for t in (.06, .48, .90)]])
    if noise is not None:
        pixels += noise.normal(0, 1.5, pixels.shape)
    trace = {'photo': photo, 'side': target['side'], 'main': True, 'sure': True,
             'peak': pixels[0].tolist(), 'edges': [pixels[1:4].tolist(), pixels[4:7].tolist()]}
    camera = g.camera({'used': True, 'camera': cam.tolist()})
    return trace, camera, target


def result(*traces, cameras=None, sections=None):
    return g.measure(list(traces), cameras or {0: g.camera({'used': True, 'camera': pose().tolist()})},
                     g.targets(sections or [SECTION]))


def test_clean_pitches_and_camera_forms():
    for pitch in (3, 4, 5, 6.5, 8, 10, 12, 14):
        for x in (15, -49):
            cam = pose(x=x)
            trace, facade, _ = fixture(pitch, cam=cam)
            for camera in (facade, g.camera(roof_camera=met.Camera(
                    np.r_[cam[0]/2000, cam[1:7]], (2000, 1300), np.zeros((7, 7)), [], [], 0, {}))):
                # The roof camera's principal point is the image centre.
                output = result(trace, cameras={0: camera})
                assert output['pitches']['roof-a']['pitch'] == pitch, output
    facade = g.camera({'used': True, 'camera': pose().tolist()}, object())
    assert facade['source'] == 'facade' and facade['sd'][1:4] == [.5]*3
    assert g.camera({'used': False, 'camera': pose().tolist()}) is None


def test_noise_recovery():
    passed = total = 0
    for pitch in (3, 4, 5, 6.5, 8, 10, 12, 14):
        for x in (15, -49):
            for seed in range(100):
                trace, camera, _ = fixture(pitch, cam=pose(x=x), noise=np.random.default_rng(seed))
                output = result(trace, cameras={0: camera})
                value = output['pitches'].get('roof-a', {}).get('pitch', math.inf)
                passed += abs(value-pitch) <= .5
                total += 1
    print(f'1.5 px noise: {passed}/{total} ({passed/total:.1%}) within half a pitch')
    assert passed/total >= .95


def test_pose_error_and_edge_on():
    trace, camera, _ = fixture()
    for index, change in ((4, .01), (1, .5), (2, .5), (3, .5)):
        moved = deepcopy(camera); moved['params'][index] += change
        output = result(trace, cameras={0: moved})
        assert abs(output['pitches']['roof-a']['pitch']-8) <= .5, output
    trace, camera, _ = fixture(cam=pose(x=-180, y=-18))
    output = result(trace, cameras={0: camera})
    assert not output['pitches'] and output['flags'] and output['diagnostics'], output


def test_refusals_and_one_edge_confirmation():
    a, ca, _ = fixture(6)
    b, cb, _ = fixture(6, photo=1, cam=pose(x=-35))
    a['edges'][1] = b['edges'][1] = None
    assert not result(a)['pitches']
    assert result(a, b, cameras={0: ca, 1: cb})['pitches']['roof-a']['pitch'] == 6
    # Repeating the same evidence is not a second photo.
    assert not result(a, deepcopy(a))['pitches']
    opposite, co, _ = fixture(6, photo=1, cam=pose(y=90), end='y1')
    opposite['edges'][1] = None
    output = result(a, opposite, cameras={0: ca, 1: co})
    assert output['pitches']['roof-a']['ends'] == ['y0', 'y1'], output
    other, cc, _ = fixture(10, photo=1)
    assert not result(fixture(6)[0], other, cameras={0: ca, 1: cc})['pitches']
    uneven = fixture(6)[0]
    uneven['edges'][1] = fixture(12)[0]['edges'][1]
    assert not result(uneven)['pitches']
    unsure = fixture()[0]; unsure['sure'] = False
    assert not result(unsure)['pitches']
    for pitch in (2, 16):
        assert not result(fixture(pitch)[0])['pitches']


def test_geometry_assignment_and_ties():
    trace, camera, _ = fixture()
    trace['block'] = 'wrong'
    behind = {**SECTION, 'id': 'behind', 'rect': [0, 16, 30, 40]}
    assert result(trace, sections=[behind, SECTION])['pitches']['roof-a']['pitch'] == 8
    tie = {**SECTION, 'id': 'tied'}
    output = result(trace, sections=[SECTION, tie])
    assert not output['pitches'] and output['diagnostics']
    trace['block'] = 'roof-a'
    assert set(result(trace, sections=[SECTION, tie])['pitches']) == {'roof-a'}
    cross = {**SECTION, 'id': 'cross', 'rect': [3, -9, 13, 7], 'plate': 7,
             'dormer_of': 'roof-a'}
    tr, _, _ = fixture(10, section=cross)
    assert result(tr, sections=[SECTION, cross])['pitches']['cross']['pitch'] == 10
    porch = {**cross, 'id': 'porch', 'rect': [5, -12, 25, 4], 'plate': 8}
    tr, _, _ = fixture(5, section=porch)
    assert result(tr, sections=[SECTION, porch])['pitches']['porch']['pitch'] == 5


def test_targets_and_turned_ridge():
    assert len(g.targets([SECTION])) == 2
    assert len(g.targets([{**SECTION, 'plan_form_evidence': False}])) == 4
    for field in ({'ghost': True}, {'kind': 'flat'}, {'kind': 'shed'}, {'gambrel': {'break': .5}}, {'support': 'posts'}):
        assert not g.targets([{**SECTION, **field}])
    assert len(g.targets([{**SECTION, 'kind': 'hip'}])) == 2
    assert result(fixture(8)[0], sections=[{**SECTION, 'kind': 'hip'}])['pitches']['roof-a']['ends'] == ['y0']
    assert len(g.targets([{**SECTION, 'support': {'kind': 'walls'}}])) == 2
    assert not g.targets([{**SECTION, 'state': 'ghost'}])
    assert not g.targets([{**SECTION, 'support': {'kind': 'post'}}])
    assert len(g.targets([SECTION], [{'id': 'a', 'plan_form_evidence': False}])) == 4
    parent = {**SECTION, 'id': 'parent', 'rect': [-10, 10, 40, 40]}
    child = {**SECTION, 'dormer_of': 'parent'}
    assert [t['end'] for t in g.targets([child, parent]) if t['section'] == 'roof-a'] == ['y0']
    assert [t['end'] for t in g.targets([{**SECTION, 'dormer_of': parent['rect']}])] == ['y0']
    asymmetric = {**SECTION, 'edges': [{'overhang_ft': 2}, {}, {'overhang_ft': .25}, {}]}
    assert sorted(t['at'] for t in g.targets([asymmetric])) == [-2, 24.25]
    turned = {**SECTION, 'ridge': 'x', 'plan_form_evidence': False}
    tr, _, _ = fixture(8)
    output = result(tr, sections=[turned])
    assert output['pitches']['roof-a']['ridge'] == 'y', output
    tr['edges'][1] = None
    assert not result(tr, sections=[turned])['pitches']
    tr, _, _ = fixture(8)
    # Seeing only the top cannot turn a guessed ridge.
    for edge in tr['edges']:
        edge[-1] = edge[1]
    assert not result(tr, sections=[turned])['pitches']


def test_trace_mapping_and_lower_outlier():
    crops = [{'photo': 3, 'side': 'left', 'main': False, 'peak': [100, 50],
              'box': [20, 10, 220, 110], 'scale': 5.5, 'size': [1100, 550]}]
    context = g.trace_context(crops)
    assert context == [{'crop': 0, 'size': [1100, 550], 'faces': 'left', 'peak_near': [440., 220.]}]
    edges = [[[110, 110], [220, 220], [400, 220]], [[220, 110], [330, 220]]]
    output = g.trace_edges(crops, {'gables': [{'crop': 0, 'peak': None, 'left': edges[0], 'right': edges[1], 'sure': True}]})
    assert output[0]['edges'][0] == [[40., 30.], [60., 50.]], output
    assert output[0]['edges'][1] == [[60., 30.], [80., 50.]]
    assert output[0]['peak'] is None
    assert not g.trace_edges(crops, {'gables': [{'crop': 7}]})


def test_crops_bounds_duplicates_and_limits():
    buf = BytesIO(); Image.new('RGB', (1600, 1000)).save(buf, 'PNG')
    photo = {'mime': 'image/png', 'b64': base64.b64encode(buf.getvalue()).decode()}
    def mark(x, width=80):
        return {'block': None, 'side': 'front', 'main': True, 'peak': [x, 30],
                'low': [[max(0, x-width), 100], [min(1599, x+width), 100]]}
    rows = [mark(10), mark(12), *[mark(x) for x in range(100, 1500, 95)]]
    fragment = {'photos': [{'photo': 0, 'gables': rows}, {'photo': 1, 'gables': [mark(400)]},
                           {'photo': 2, 'gables': [mark(400)]}]}
    crops = g.find_crops([photo, photo, {'b64': 'broken'}], fragment)
    assert len(crops) == 12 and {c['photo'] for c in crops} == {0, 1}
    border = g.find_crops([photo], {'photos': [{'photo': 0, 'gables': rows[:2]}]})
    assert len(border) == 1 and border[0]['box'][0] == 0
    c = border[0]; assert max(c['size']) == 1100
    assert Image.open(BytesIO(base64.b64decode(c['image']['b64']))).format == 'JPEG'
    point = g.trace_context(border)[0]['peak_near']
    back = [point[i]/c['scale']+c['box'][i] for i in (0, 1)]
    assert np.max(np.abs(np.array(back)-c['peak'])) < 1
    assert g.find_crops([], {}) == []


def test_missing_nonfinite_and_order():
    assert g.measure([], {}, []) == {'pitches': {}, 'flags': [], 'diagnostics': []}
    assert g.targets([{}, {'id': ['bad']}, {**SECTION, 'rect': [0, 0, float('nan'), 24]}]) == []
    trace, camera, _ = fixture()
    for field in ('peak', 'edges'):
        bad = deepcopy(trace)
        if field == 'peak': bad[field][0] = float('nan')
        else: bad[field][0][0][0] = float('inf')
        assert not result(bad)['pitches']
    assert not result(trace, cameras={1: camera})['pitches']
    bad = deepcopy(camera); bad['sd'][0] = float('nan')
    assert not result(trace, cameras={0: bad})['pitches']
    skewed, high_error, _ = fixture(cam=pose(x=-49))
    high_error['sd'][4] = 1.
    assert not result(skewed, cameras={0: high_error})['pitches']
    assert not g.measure([trace], {0: camera}, [{}])['pitches']
    assert g.camera({'used': True, 'camera': [float('inf')]*9}) is None
    b, cb, _ = fixture(photo=1, cam=pose(x=-30))
    behind = {**SECTION, 'id': 'behind', 'rect': [0, 20, 30, 44]}
    first = result(trace, b, cameras={0: camera, 1: cb}, sections=[SECTION, behind])
    second = result(b, trace, cameras={1: cb, 0: camera}, sections=[behind, SECTION])
    assert first == second


def test_trace_entry_three_points_and_hidden_peak():
    trace, camera, _ = fixture(8)
    crops = [{'photo': 0, 'side': 'front', 'main': True, 'peak': trace['peak'],
              'box': [0, 0, 2000, 1300], 'scale': 1., 'size': [2000, 1300]}]
    for count in (2, 3):
        left, right = deepcopy(trace['edges'])
        if count == 2:
            left, right = [left[0], left[-1]], [right[0], right[-1]]
        raw = {'gables': [{'crop': 0, 'peak': None, 'left': left, 'right': right, 'sure': True}]}
        mapped = g.trace_edges(crops, raw)
        assert result(*mapped, cameras={0: camera})['pitches']['roof-a']['pitch'] == 8
    # A lower point that wandered onto a different feature uses upper-middle.
    raw['gables'][0]['left'][-1][0] += 60
    mapped = g.trace_edges(crops, raw)
    assert result(*mapped, cameras={0: camera})['pitches']['roof-a']['pitch'] == 8


def test_wide_gable_from_a_slightly_turned_camera():
    wide = {**SECTION, 'rect': [0, 0, 44, 24]}
    cam = pose(x=-40, y=-55, target=(22, -1, 16))
    trace, _, target = fixture(9, cam=cam, section=wide)
    turned = cam+np.array([0, 0, 0, 0, .012, 0, 0, 0, 0])
    corners = []
    for edge, corner in zip(trace['edges'], target['span']):
        a, b = g._hits(turned, np.array(edge)[[0, -1]], 1, target['at'])
        corners.append(a[2]+(corner-a[0])*(b[2]-a[2])/(b[0]-a[0])-target['plate'])
    camera = {0: g.camera({'used': True, 'camera': turned.tolist()})}
    assert max(corners)-min(corners) > 1, corners
    assert abs(result(trace, cameras=camera, sections=[wide])['pitches']['roof-a']['raw']-9) < .6
    # The same gable five feet above its wall is another roof's.
    assert not result(trace, cameras=camera, sections=[{**wide, 'plate': 5}])['pitches']


def test_photos_a_little_apart_share_the_pitch():
    a, ca, _ = fixture(6)
    b, cb, _ = fixture(7.4, photo=1, cam=pose(x=-35))
    row = result(a, b, cameras={0: ca, 1: cb})['pitches']['roof-a']
    assert 6 < row['raw'] < 7.4 and row['error'] >= .69, row


def test_disagreeing_photos_keep_middle_with_one_plain_flag():
    for pitches, flagged in (((8, 9), False), ((8, 10), True), ((7, 9), True)):
        a, ca, _ = fixture(pitches[0])
        b, cb, _ = fixture(pitches[1], photo=1, cam=pose(x=-35))
        output = result(a, a, b, cameras={0: ca, 1: cb})
        row = output['pitches']['roof-a']
        assert min(pitches) < row['raw'] < max(pitches), output
        assert len(output['flags']) == int(flagged), output
        if flagged:
            assert output['flags'][0]['section'] == 'roof-a'
            assert 'Two photos show different slopes' in output['flags'][0]['text']
        assert output == result(b, a, cameras={1: cb, 0: ca})


def test_edge_overhang_moves_the_plane():
    edges = [{'overhang_ft': 2}, {}, {'overhang_ft': 0}, {}]
    at = {t['end']: t['at'] for t in g.targets([{**SECTION, 'edges': edges}])}
    assert at == {'y0': -2, 'y1': 24}


def span_blocks(count=2):
    return [dict(id=chr(97+i), rect=[30*i/count, 0, 30*(i+1)/count, 24],
                 level='down', storey='lower', plate=10) for i in range(count)]


def test_spans_cover_two_three_and_four_blocks_without_mutation():
    for count in (2, 3, 4):
        blocks = span_blocks(count)
        trace, camera, _ = fixture()
        before = deepcopy((blocks, trace, camera))
        found = g.spans([trace], {0: camera}, blocks)
        assert len(found) == 1, found
        assert found[0]['members'] == [b['id'] for b in blocks] and found[0]['pitch'] == 8, found
        assert found[0]['ends'] == ['y0'] and found[0]['photos'] == [0]
        assert (blocks, trace, camera) == before
        assert g.spans([trace], {0: camera}, blocks[::-1]) == found


def test_spans_refuse_single_partial_ambiguous_and_edge_on():
    blocks = span_blocks()
    single = {**SECTION, 'rect': blocks[0]['rect']}
    trace, camera, _ = fixture(section=single)
    assert not g.spans([trace], {0: camera}, blocks)
    # Two geometrically indistinguishable unions must not select one by order.
    overlap = [*blocks, dict(blocks[0], id='extra', rect=[-.5, 0, 0, 24])]
    trace, camera, _ = fixture()
    assert not g.spans([trace], {0: camera}, overlap)
    for mode in ('short', 'edge', 'side'):
        trace, camera, _ = fixture(cam=pose(x=-180, y=-18) if mode == 'side' else None)
        if mode == 'short':
            # One foot beyond the existing 2.5 ft corner allowance.
            for edge, x in zip(trace['edges'], (3.5, 26.5)):
                edge[-1] = project(pose(), [[x, -1, 10+min(x, 30-x)*8/12]])[0].tolist()
        if mode == 'edge':
            trace['edges'][1] = None
        assert not g.spans([trace], {0: camera}, blocks), mode


def test_spans_order_and_twenty_block_budget():
    from time import perf_counter
    blocks = [dict(id=f'b{i:02}', rect=[i*15, 0, (i+1)*15, 24],
                   level='down', storey='lower', plate=10) for i in range(20)]
    a, ca, _ = fixture()
    b, cb, _ = fixture(photo=1, cam=pose(x=-35))
    start = perf_counter()
    found = g.spans([a, b], {0: ca, 1: cb}, blocks)
    assert perf_counter()-start < 1
    assert len(found) == 1 and found[0]['members'] == ['b00', 'b01'], found
    assert g.spans([b, a], {1: cb, 0: ca}, blocks[::-1]) == found


def test_crop_priority_mirroring_and_usable():
    from unittest.mock import patch
    buf = BytesIO(); Image.new('RGB', (2000, 1300)).save(buf, 'PNG')
    photo = {'b64': base64.b64encode(buf.getvalue()).decode()}
    def mark(i, main=False, block=None, side='front'):
        x = 100+i*110
        return dict(block=block, side=side, main=main, peak=[x, 100],
                    low=[[x-10 if main else x-90, 110 if main else 400],
                         [x+10 if main else x+90, 110 if main else 400]])
    rows = [mark(i, i<5, str(i)) for i in range(16)]
    fragment = {'photos':[{'photo':0,'gables':rows}]}
    crops = g.find_crops([photo], fragment)
    assert len(crops)==12 and {str(i) for i in range(5)} <= {c.get('block') for c in crops}
    rows[1].update(block='0',side='rear')
    crops = g.find_crops([photo], fragment)
    assert {(c['block'],c['side']) for c in crops if c['main']} >= {('0','front'),('0','rear')}
    assert crops == g.find_crops([photo], {'photos':[{'photo':0,'gables':rows[::-1]}]})
    single = dict(block='main',side='front',main=True,peak=[100,100],low=[[325,185],None])
    groups = [{'photo':i,'gables':([single] if i==0 else [mark(j) for j in range(6 if i<3 else 4)])}
              for i in range(4)]
    chosen = g.find_crops([photo]*4, {'photos':groups}, usable={0,1,2})
    assert len(chosen)==12 and not any(c['photo']==3 for c in chosen)
    c = next(c for c in chosen if c.get('block')=='main')
    assert c['box'][0]==0 and c['box'][2]>=325
    assert chosen == g.find_crops([photo]*4, {'photos':[{**r,'gables':r['gables'][::-1]} for r in groups[::-1]]}, usable={0,1,2})
    one = dict(side='front', main=True, peak=[900,300], low=[[870,350],None])
    c = g.find_crops([photo], {'photos':[{'photo':0,'gables':[one]}]})[0]
    assert c['box']==[710,140,1090,510], c['box']
    both = dict(side='front', main=True,peak=[400,100],low=[[300,300],[500,300]])
    c = g.find_crops([photo], {'photos':[{'photo':0,'gables':[both]}]})[0]
    assert c['box']==[210,10,590,390] and c['size']==[1100,1100] and c['scale']==1100/380
    with patch.object(g.Image,'open',side_effect=AssertionError('must not decode')):
        assert g.find_crops([photo],fragment,usable=set())==[]



def mapped_marks(trace, scale=2.6, rounding=0., noise=None):
    row = dict(crop=0, sure=True, peak=(np.array(trace['peak'])*scale).tolist())
    for side, edge in zip(('left', 'right'), trace['edges']):
        points = np.array(edge)*scale
        if noise is not None:
            points += noise.normal(0, scale, points.shape)
        line = points[-1]-points[0]
        points[1] += rounding*np.array([-line[1], line[0]])/np.linalg.norm(line)
        row[side] = points.tolist()
    crops = [dict(photo=0, side='front', main=True, box=[0,0,2000,1300], scale=scale)]
    return g.trace_edges(crops, {'gables':[row]})


def test_mark_rounding_and_real_bends():
    edge = [[0,0],[50,6],[100,0]]
    assert np.array_equal(g._straight_edge(edge, 2.6)[-1], edge[-1])
    for scale in (1.2, 3.6):
        bent = [[0,0],[50,30],[100,0]]
        assert np.array_equal(g._straight_edge(bent, scale)[-1], bent[1])
    for offset, keep in ((3.6, True), (3.8, False)):
        points = [[0,0],[50,offset],[100,0]]
        assert np.array_equal(g._straight_edge(points)[-1], points[-1] if keep else points[1])
    trace, camera, _ = fixture()
    mapped = mapped_marks(trace, rounding=6.)
    assert np.allclose(mapped[0]['edges'][0][-1], trace['edges'][0][-1])
    found = g.spans(mapped, {0:camera}, span_blocks(3))
    assert len(found)==1 and found[0]['members']==['a','b','c'], found


def test_corner_room_and_neighbour_assignment():
    section = {**SECTION, 'rect':[0,0,16.5,24]}
    cam = pose(x=8.25, target=(8.25,-1,14))
    for overshoot, accepted in ((3.3,True),(5.,False)):
        trace, camera, target = fixture(section=section, cam=cam)
        for edge, x in zip(trace['edges'], (-overshoot,16.5+overshoot)):
            edge[-1] = project(cam, [[x,target['at'],10+min(x,16.5-x)*8/12]])[0].tolist()
        output = result(trace,cameras={0:camera},sections=[section])
        assert bool(output['pitches'])==accepted, output
    neighbour = {**section, 'id':'neighbour', 'rect':[17,0,33.5,24], 'plate':10.4}
    for own in (section, neighbour):
        trace, camera, _ = fixture(section=own, cam=cam)
        output = result(*mapped_marks(trace,rounding=6),cameras={0:camera},sections=[section,neighbour])
        assert set(output['pitches']) <= {own['id']}, output


def test_seeded_shared_roof_jitter():
    from time import perf_counter
    start = perf_counter()
    rng = np.random.default_rng(152)
    trace, camera, _ = fixture()
    found_count = 0
    for _ in range(40):
        found = g.spans(mapped_marks(trace,noise=rng), {0:camera}, span_blocks(3))
        if found:
            found_count += 1
            assert found[0]['members']==['a','b','c'] and abs(found[0]['pitch']-8)<=1.5, found
    print(f'shared roof jitter: {found_count}/40')
    assert found_count >= 30, found_count
    assert perf_counter()-start < 20

TESTS = (test_mark_rounding_and_real_bends, test_corner_room_and_neighbour_assignment, test_seeded_shared_roof_jitter, test_crop_priority_mirroring_and_usable, test_disagreeing_photos_keep_middle_with_one_plain_flag,
         test_spans_cover_two_three_and_four_blocks_without_mutation,
         test_spans_refuse_single_partial_ambiguous_and_edge_on, test_spans_order_and_twenty_block_budget,
         test_wide_gable_from_a_slightly_turned_camera, test_photos_a_little_apart_share_the_pitch,
         test_edge_overhang_moves_the_plane, test_clean_pitches_and_camera_forms, test_noise_recovery, test_pose_error_and_edge_on,
         test_refusals_and_one_edge_confirmation, test_geometry_assignment_and_ties,
         test_targets_and_turned_ridge, test_trace_mapping_and_lower_outlier,
         test_crops_bounds_duplicates_and_limits, test_missing_nonfinite_and_order,
         test_trace_entry_three_points_and_hidden_peak)
if __name__ == '__main__':
    for test in TESTS:
        test()
        print('ok', test.__name__)
