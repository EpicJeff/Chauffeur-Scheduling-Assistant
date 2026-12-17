"""Room fireplace record and plan geometry agree across Python and Node."""
import copy
import json
import sys
import unittest
from pathlib import Path
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from twin_live_node_rig import run
from services import twin_room_fireplaces as fires


def building():
    points = [[0, 0], [20, 0], [20, 16], [0, 16], [10, 0], [10, 16]]
    return dict(id='demo', name='Demo', levels=[dict(id='ground', elevation=3, ceiling=9)],
                joints=[dict(id=f'j{i}', level='ground', at=p) for i, p in enumerate(points)],
                walls=[dict(id='south', joints=['j0', 'j1'], level='ground', thickness=.5, exterior=True),
                       dict(id='east', joints=['j1', 'j2'], level='ground', thickness=.5, exterior=True),
                       dict(id='north', joints=['j2', 'j3'], level='ground', thickness=.5, exterior=True),
                       dict(id='west', joints=['j3', 'j0'], level='ground', thickness=.5, exterior=True),
                       dict(id='middle', joints=['j4', 'j5'], level='ground', thickness=.4, exterior=False)],
                rooms=[dict(id='left', level='ground', state='settled', floor_offset_ft=.5,
                            polygon=[[0, 0], [10, 0], [10, 16], [0, 16]]),
                       dict(id='right', level='ground', state='settled',
                            polygon=[[10, 0], [20, 0], [20, 16], [10, 16]])], openings=[], fireplaces=[])


def fp(wall='middle', side='left', **kw):
    return dict(id='fire:0', host=dict(wall=wall, side=side), at=8, **kw)


def cases():
    out = []
    def add(b, f, error=None):
        assert fires.room_fireplace_error(b, f) == error, (f, error, fires.room_fireplace_error(b, f))
        out.append(dict(building=b, fp=f, error=error, frame=fires.room_fireplace_frame(b, f),
                        default=fires.default_room_fireplace_at(b, f['host']['wall'], f['host']['side'], 6)))
    b = building()
    for side, face, room, floor in [('left', [9.8, 8], 'left', 3.5), ('right', [10.2, 8], 'right', 3)]:
        f = fp(side=side); frame = fires.room_fireplace_frame(b, f)
        assert frame['face'] == face and frame['room']['id'] == room and frame['floor'] == floor
        assert frame['along'] == [0, 1] and frame['length'] == 16
        add(copy.deepcopy(b), f)
    # Connected walls (including exterior ones) are centre lines, as host _point.
    for side, face in [('left', [8, .25]), ('right', [8, -.25])]:
        f = fp('south', side); frame = fires.room_fireplace_frame(b, f)
        if side == 'left':
            assert frame['face'] == face and frame['start'] == .25 and frame['end'] == 19.75
        else:
            # The return walls are wholly behind the outward-facing side.
            assert frame['start'] == 0 and frame['end'] == 20
        add(copy.deepcopy(b), f, None if side == 'left' else fires.NO_ROOM)
    # Legacy flat exterior walls without footprints are drawn on the outside face.
    legacy = copy.deepcopy(b)
    for w in legacy['walls']:
        w['from'], w['to'] = [next(j['at'] for j in b['joints'] if j['id'] == jid) for jid in w.pop('joints')]
    assert fires.room_fireplace_frame(legacy, fp('south'))['face'] == [8, .5]
    add(legacy, fp('south'))
    reversed_wall = copy.deepcopy(legacy)
    w = reversed_wall['walls'][0]; w['from'], w['to'] = w['to'], w['from']
    assert fires.room_fireplace_frame(reversed_wall, fp('south','right'))['face'] == [12, .5]
    add(reversed_wall, fp('south','right'))
    outside = fires.room_fireplace_frame(reversed_wall, fp('south','left'))
    assert outside['start'] == 0 and outside['end'] == 20
    add(copy.deepcopy(reversed_wall), fp('south','left'), fires.NO_ROOM)
    add(copy.deepcopy(b), fp('absent'), fires.CHOOSE_WALL)
    ghost = copy.deepcopy(b); ghost['walls'][-1]['state'] = 'ghost'
    add(ghost, fp(), fires.CHOOSE_WALL)
    add(copy.deepcopy(b), fp(placement='flush'), fires.OUTSIDE_WALL)
    add(copy.deepcopy(b), {**fp('south'), 'at': 2}, fires.DOES_NOT_FIT)
    for placement, sill, error in [('breast', 0, fires.OPENING), ('breast', 10, None), ('flush', 10, fires.OPENING)]:
        other = copy.deepcopy(b); other['openings'] = [dict(id='window', wall='south', at=8, width=3, sill=sill, head=sill+2)]
        add(other, fp('south', placement=placement), error)
    for side, placement, error in [('left', 'breast', fires.OTHER_FIREPLACE), ('right', 'breast', None), ('right', 'flush', fires.OTHER_FIREPLACE)]:
        other = copy.deepcopy(b); other['fireplaces'] = [fp('south', side, placement=placement)]
        other['fireplaces'][0]['id'] = 'fire:1'
        add(other, fp('south'), error)
    blocked = copy.deepcopy(b); blocked['openings'] = [dict(id='door', wall='south', at=5, width=3, sill=0, head=7)]
    assert fires.default_room_fireplace_at(blocked, 'south', 'left', 6) == 13.125
    add(blocked, {**fp('south'), 'at': 13.125})
    filled = copy.deepcopy(b); filled['openings'] = [dict(id='big',wall='south',at=10,width=20,sill=0,head=7)]
    assert fires.default_room_fireplace_at(filled,'south','left',6) is None
    add(filled,fp('south'),fires.OPENING)
    return out


DRIVER = r"""
const f = await import(file('static/twin/room_fireplaces.js'));
const rounded = (k,v) => typeof v==='number' ? Math.round(v*1e9)/1e9+0 : v;
for (const c of config.cases) {
  assert.equal(f.roomFireplaceError(c.building,c.fp),c.error);
  assert.deepEqual(JSON.parse(JSON.stringify(f.roomFireplaceFrame(c.building,c.fp),rounded)),JSON.parse(JSON.stringify(c.frame,rounded)));
  assert.equal(f.defaultRoomFireplaceAt(c.building,c.fp.host.wall,c.fp.host.side,6),c.default);
  assert.deepEqual(f.roomFireplace(c.fp),c.parsed);
}
for(const c of config.records){const r=structuredClone(c.input);assert.equal(f.recordError(r),c.error);assert.deepEqual(r,c.output);}
assert.equal(f.nextId({fireplaces:[{id:'fire:0'},{id:'fire:2'}]}),'fire:1');
console.log('Room fireplace Python / JS contract passed');
"""


class ReviewContract(unittest.TestCase):
    def test_band_and_mantel_style(self):
        records = []
        for band, style in [(0, 'shelf'), (4, 'full'), (-1, 'full'), (20, 'full')]:
            raw = fp(band_in=band, mantel={'style': style})
            value = copy.deepcopy(raw)
            self.assertIsNone(fires.record_error(value))
            self.assertEqual(value.get('band_in', 0), max(0, min(12, band)))
            self.assertEqual(value['mantel'], {} if style == 'shelf' else {'style': 'full'})
            records.append(dict(raw=raw, canonical=value, parsed=fires.room_fireplace(raw)))
        bad = fp(mantel={'style': 'columns'})
        self.assertEqual(fires.record_error(bad), 'Choose shelf or full for the mantel style.')
        self.assertEqual(run(r"""
const f=await import(file('static/twin/room_fireplaces.js'));
for(const c of config.records){const r=structuredClone(c.raw);assert.equal(f.recordError(r),null);assert.deepEqual(r,c.canonical);assert.deepEqual(f.roomFireplace(c.raw),c.parsed);}
assert.equal(f.recordError({...config.records[0].raw,mantel:{style:'columns'}}),'Choose shelf or full for the mantel style.');
""", dict(records=records)), 0)

    def check_frame(self, b, f, error=None, **expected):
        frame = fires.room_fireplace_frame(b, f)
        self.assertEqual(fires.room_fireplace_error(b, f), error)
        if error == fires.CHOOSE_WALL:
            self.assertIsNone(frame)
        else:
            for key, value in expected.items():
                self.assertAlmostEqual(frame[key], value)
        self.assertEqual(run(r"""
const f=await import(file('static/twin/room_fireplaces.js'));
assert.equal(f.roomFireplaceError(config.building,config.fp),config.error);
const frame=f.roomFireplaceFrame(config.building,config.fp);
assert.deepEqual(JSON.parse(JSON.stringify(frame)),config.frame);
""", dict(building=b, fp=f, error=error, frame=frame)), 0)

    def test_split_room_separator_is_not_a_host(self):
        b = building()
        b['walls'][-1].update(kind='separator', thickness=0)
        self.check_frame(b, fp(), fires.CHOOSE_WALL)

    def test_clear_span_ignores_continuations_and_separators(self):
        for cross_kind, thickness, deduction in [(None, 0, 0), ('separator', 4, 0), ('solid', .33, .165)]:
            with self.subTest(cross_kind=cross_kind):
                b = building()
                b['walls'][0]['joints'][1] = 'j4'
                b['walls'].append(dict(b['walls'][0], id='continuation', joints=['j4', 'j1']))
                b['walls'] = [w for w in b['walls'] if w['id'] != 'middle']
                if cross_kind:
                    b['walls'].append(dict(id='cross', joints=['j4', 'j5'], level='ground', kind=cross_kind, thickness=thickness))
                self.check_frame(b, {**fp('south'), 'at': 5}, end=10-deduction, start=.25)

    def test_null_wall_default(self):
        b = building()
        self.assertIsNone(fires.default_room_fireplace_at(b, None))
        self.assertEqual(run(r"""
const f=await import(file('static/twin/room_fireplaces.js'));
assert.equal(f.defaultRoomFireplaceAt(config.building,null),null);
""", dict(building=b)), 0)

    def test_far_side_partition_does_not_shorten_fireplace_host(self):
        b=building()
        b['walls'][0]['joints'][1]='j4'
        b['joints'][5]['at']=[10,-6]
        # The middle partition is behind south's left face: the full ten-foot
        # host remains available, but a fireplace still cannot span its joint.
        self.check_frame(b,{**fp('south'),'at':7},end=10,start=.25)
        self.check_frame(b,{**fp('south'),'at':7.1},fires.DOES_NOT_FIT,end=10,start=.25)

    def test_unsplit_t_wall_through_fireplace_host_end(self):
        b=building();b['walls'][0]['joints'][1]='j4'
        b['walls'][-1].pop('joints')
        b['walls'][-1].update({'from':[10,-4],'to':[10,16]})
        self.check_frame(b,{**fp('south'),'at':6.8},end=9.8,start=.25)
        self.check_frame(b,{**fp('south'),'at':7},fires.DOES_NOT_FIT,end=9.8,start=.25)

    def test_flush_chase_clears_far_side_exterior_return(self):
        b=building()
        b['walls']=[dict(id='host',level='ground',exterior=True,thickness=.5,footprint=True,
                         **{'from':[10,16],'to':[10,8]}),
                    dict(id='return',level='ground',exterior=True,thickness=.5,
                         **{'from':[10,8],'to':[20,8]})]
        b['rooms']=[dict(id='L',level='ground',polygon=[[0,0],[20,0],[20,8],[10,8],[10,16],[0,16]])]
        f={**fp('host','right'),'at':5}
        self.check_frame(b,f,start=0,end=8)
        self.check_frame(b,{**f,'placement':'flush'},fires.DOES_NOT_FIT,start=0,end=7.75)
        self.check_frame(b,{**f,'placement':'flush','at':4.75},start=0,end=7.75)


if __name__ == '__main__':
    if not unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(ReviewContract)).wasSuccessful():
        sys.exit(1)
    results = cases()
    for c in results: c['parsed'] = fires.room_fireplace(c['fp'])
    records = []
    for raw in [fp(placement='breast', width_ft=6, depth_ft=2, firebox={'width_in':36}, mantel={}, fire={'on':False}),
                fp(placement='flush', depth_ft=4, materials={'surround': {'id':'porch_brick'}}),
                {**fp(), 'at':float('inf')}, fp(width_ft=2), fp(fire={'on':'yes'}), fp(placement='wrong')]:
        value = copy.deepcopy(raw); error = fires.record_error(value)
        # JSON has no infinities; test their rejection separately.
        if raw['at'] == float('inf'):
            assert error; continue
        records.append(dict(input=raw, output=value, error=error))
    assert records[0]['output'] == dict(id='fire:0',host={'wall':'middle','side':'left'},at=8,mantel={})
    sys.exit(run(DRIVER, dict(cases=results, records=records)))
