"""Porch corner edits through the real ops, history and local preview paths."""
import copy
import math
import os
from pathlib import Path
import sys
import tempfile
import unittest

os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='porch_corners_')
os.environ.pop('HA_BASE_URL', None)
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
from test_twin_porch_stairs_ops import house, detail, command
from services import twin_model, twin_model_ops as ops, twin_model_bridge as bridge
from services import twin_porch_stairs as stairs
from twin_editor_dom import PRELUDE, run_node


def outline(points, records=()):
    model = house()
    b = model['buildings'][0]
    b['roofs'] = []
    b['joints'] = [dict(id=f'j{i}', level='L1', at=p) for i, p in enumerate(points)]
    b['walls'] = [dict(id=f'w{i}', level='L1', joints=[f'j{i}', f'j{(i+1)%len(points)}'],
                       kind='separator', exterior=True, thickness=.5) for i in range(len(points))]
    b['rooms'][0].update(polygon=copy.deepcopy(points), joints=[j['id'] for j in b['joints']])
    detail(model).update(polygon=copy.deepcopy(points), floor=3, stairs=copy.deepcopy(list(records)))
    return twin_model.normalize(model)[0]


def edit(kind, **fields):
    return dict(op=kind, building='pool-cottage', **fields)


L = [[0, 0], [12, 0], [12, 4], [6, 4], [6, 12], [0, 12]]


class Corners(unittest.TestCase):
    def refused(self, model, operation, message):
        saved = copy.deepcopy(model)
        with self.assertRaises(ops.Refused) as caught:
            ops.apply(model, operation)
        self.assertEqual(str(caught.exception), message)
        self.assertEqual(model, saved)

    def test_split_pull_and_tap(self):
        original = house()
        pulled, _ = ops.apply(original, edit('split_wall', wall='w0', at=8, to=[8, -4]))
        b = pulled['buildings'][0]
        self.assertEqual(len(b['rooms'][0]['polygon']), 5)
        self.assertIn([8, -4], b['rooms'][0]['polygon'])
        self.assertNotIn([8, 0], b['rooms'][0]['polygon'])
        straight, _ = ops.apply(original, edit('split_wall', wall='w0', at=8))
        self.assertIn([8, 0], [j['at'] for j in straight['buildings'][0]['joints']])
        self.assertEqual(straight['buildings'][0]['rooms'][0]['polygon'], original['buildings'][0]['rooms'][0]['polygon'])
        self.assertEqual(detail(straight)['columns'], detail(original)['columns'])

    def test_split_stair_span_and_short_refusals(self):
        model, _ = ops.apply(house(), command('add', at=[8, 0], width_ft=4))
        for at in (6.01, 8, 9.99):
            self.refused(model, edit('split_wall', wall='w0', at=at, to=[at, -4]),
                         'Move or narrow the stairs first.')
        ops.apply(model, edit('split_wall', wall='w0', at=6))  # Touching is safe.
        for at in (.5, 15.5):
            self.refused(house(), edit('split_wall', wall='w0', at=at, to=[8, -4]), ops._SHORT)
        self.refused(house(), edit('split_wall', wall='w0', at=8, to=[.2, 0]), ops._SHORT)

    def test_split_pull_carries_wall_hosts(self):
        model = house()
        b = model['buildings'][0]
        b['openings'] = [dict(id='window', wall='w0', kind='window', at=12, width=2, sill=3, head=6)]
        b['items'] = [dict(id='item', asset='chair', host=dict(wall='w0', side='left', at=12, z=1))]
        after, _ = ops.apply(model, edit('split_wall', wall='w0', at=8, to=[8, -4]))
        b = after['buildings'][0]
        opening, item = b['openings'][0], b['items'][0]
        self.assertEqual(opening['wall'], item['host']['wall'])
        self.assertNotEqual(opening['wall'], 'w0')
        self.assertAlmostEqual(opening['at'], 4 + math.sqrt(80) - 8)
        self.assertAlmostEqual(item['host']['at'], opening['at'])

    def test_flight_overlap_and_touching(self):
        model = outline(L, [dict(at=[8, 4], width_ft=2), dict(at=[6, 6], width_ft=2)])
        b = model['buildings'][0]
        self.assertEqual(stairs.porch_stair_overlap_error(b, b['rooms'][0], detail(model)),
                         'Those stairs would run into each other.')
        for operation in (edit('move_joint', joint='j0', to=[-1, 0]),
                          edit('move_joints', joints=[dict(joint='j0', to=[-1, 0])]),
                          edit('move_wall', wall='w0', by=-1),
                          edit('split_wall', wall='w0', at=6, to=[6, -2])):
            self.refused(model, operation, 'Those stairs would run into each other.')
        detail(model)['stairs'] = [dict(at=[11, 4], width_ft=2), dict(at=[6, 11], width_ft=2)]
        self.assertIsNone(stairs.porch_stair_overlap_error(b, b['rooms'][0], detail(model)))
        ops.apply(model, edit('move_joint', joint='j0', to=[-1, 0]))
        # Two risers leave one outer tread; touching rectangles do not overlap.
        detail(model)['floor'] = 1
        detail(model)['stairs'] = [dict(at=[7, 4], width_ft=2), dict(at=[6, 5+11/12], width_ft=2)]
        self.assertIsNone(stairs.porch_stair_overlap_error(b, b['rooms'][0], detail(model)))
        detail(model)['floor'] = 0
        for stair in detail(model)['stairs']:
            footprint = stairs.porch_stair_footprint(b, b['rooms'][0], stair, detail(model))
            self.assertEqual(footprint[0], footprint[-1], 'at-grade flight has zero run')
        self.assertIsNone(stairs.porch_stair_overlap_error(b, b['rooms'][0], detail(model)))

    def test_degenerate_footprint_starts_with_zero_edge(self):
        rectangle = [[-1, -1], [2, -1], [2, 2], [-1, 2]]
        degenerates = [[[0, 0], [0, 0], [1, 0], [1, 0]], [[0, 0]] * 4]
        for degenerate in degenerates:
            self.assertFalse(stairs._footprints_overlap(degenerate, rectangle))
            self.assertFalse(stairs._footprints_overlap(rectangle, degenerate))
        code, output = run_node(PRELUDE + r'''
// Expose the internal helper only in this test's module loader.
registerHooks({load(url,ctx,next) {
 const result=next(url,ctx);
 if(url===file('static/twin/porch_stairs.js')) return {...result,source:result.source+'\nexport {footprintsOverlap};'};
 return result;
}});
const {footprintsOverlap}=await import(file('static/twin/porch_stairs.js'));
for(const degenerate of input.degenerates) {
 assert.equal(footprintsOverlap(degenerate,input.rectangle),false);
 assert.equal(footprintsOverlap(input.rectangle,degenerate),false);
}
''', dict(root=ROOT.as_posix(), rectangle=rectangle, degenerates=degenerates))
        self.assertEqual(code, 0, output)

    def test_delete_corner_projects_stairs(self):
        model = outline([[0, 0], [8, -4], [16, 0], [16, 8], [0, 8]],
                        [dict(at=[4, -2], width_ft=2), dict(at=[12, -2], width_ft=2)])
        after, _ = ops.apply(model, edit('delete', id='j1'))
        self.assertEqual(len(after['buildings'][0]['rooms'][0]['polygon']), 4)
        self.assertEqual([s['at'] for s in detail(after)['stairs']], [[4, 0], [12, 0]])
        # A derived room side spans the tap-split joint, but only the stair
        # whose own foot is on a merged wall should be carried.
        for at, expected in (([4, 0], [4, 0]), ([12, 0], [10, 2])):
            with self.subTest(at=at):
                model = outline([[0, 0], [8, 0], [16, 0], [16, 8], [0, 8]],
                                [dict(at=at, width_ft=2)])
                after, _ = ops.apply(model, edit('delete', id='j2'))
                self.assertEqual(detail(after)['stairs'][0]['at'], expected)
        for x in (7.5, 8, 7 + 2e-6):
            model = outline([[0, 0], [8, 0], [16, 0], [16, 8], [0, 8]],
                            [dict(at=[x, 0], width_ft=2)])
            self.refused(model, edit('delete', id='j2'), 'Move or narrow the stairs first.')
        # Touching (or penetrating by less than EPS) is still safe.
        for x in (7, 7 + .5e-6):
            model = outline([[0, 0], [8, 0], [16, 0], [16, 8], [0, 8]],
                            [dict(at=[x, 0], width_ft=2)])
            after, _ = ops.apply(model, edit('delete', id='j2'))
            self.assertEqual(detail(after)['stairs'][0]['at'], [x, 0])
        for state in ('ghost', 'proposal'):
            model = outline([[0, 0], [8, 0], [16, 0], [16, 8], [0, 8]],
                            [dict(at=[12, 0], width_ft=2)])
            b = model['buildings'][0]
            b['joints'].extend([dict(id='unused-a', level='L1', at=[9, 0]),
                                dict(id='unused-b', level='L1', at=[15, 0])])
            b['walls'].insert(0, dict(id='unused', level='L1', kind='separator', state=state,
                                      joints=['unused-a', 'unused-b'], exterior=True, thickness=.5))
            # Exercise the nearest-wall rule directly: input normalization
            # would first split the real wall at the auxiliary joints.
            after, _ = ops.apply(model, edit('delete', id='j2'), _normalized=(model, []))
            self.assertEqual(detail(after)['stairs'][0]['at'], [10, 2])

    def test_new_inside_corner_and_later_side_moves(self):
        model = house()
        detail(model).update(floor=3, stairs=[dict(at=[5, 0], width_ft=2), dict(at=[11, 0], width_ft=2)])
        operation = edit('split_wall', wall='w0', at=8, to=[8, 4])
        # These used to collide with six outside treads; five now clear the corner.
        cases = [dict(plan=bridge.flatten(model), op=operation, refused=False)]
        ops.apply(model, operation)
        detail(model)['stairs'] = [dict(at=[5.5, 0], width_ft=2), dict(at=[10.5, 0], width_ft=2)]
        cases.append(dict(plan=bridge.flatten(model), op=operation, refused=True))
        self.refused(model, operation, 'Those stairs would run into each other.')
        detail(model)['stairs'] = [dict(at=[3, 0], width_ft=2), dict(at=[13, 0], width_ft=2)]
        cases.append(dict(plan=bridge.flatten(model), op=operation, refused=False))
        ops.apply(model, operation)
        model = outline(L, [dict(at=[8, 4], width_ft=2), dict(at=[6, 11], width_ft=2)])
        b = model['buildings'][0]
        self.assertIsNone(stairs.porch_stair_overlap_error(b, b['rooms'][0], detail(model)))
        for operation in (edit('move_joint', joint='j4', to=[6, 9]),
                          edit('move_joints', joints=[dict(joint='j4', to=[6, 9]), dict(joint='j5', to=[0, 9])]),
                          edit('move_wall', wall='w4', by=3)):
            self.refused(model, operation, 'Those stairs would run into each other.')
            cases.append(dict(plan=bridge.flatten(model), op=operation, refused=True))
        code, output = run_node(PRELUDE + r'''
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
for(const c of input.cases) {
 const before=structuredClone(c.plan),result=applyLocal(c.plan,c.op);
 assert.equal(result===null,c.refused,JSON.stringify(c.op));assert.deepEqual(c.plan,before);
}
''', dict(root=ROOT.as_posix(), cases=cases))
        self.assertEqual(code, 0, output)

    def test_delete_refusals(self):
        self.refused(outline([[0, 0], [8, -4], [16, 0], [16, 8], [0, 8]],
                             [dict(at=[.8, -.4], width_ft=4)]), edit('delete', id='j1'),
                     'The stairs would not fit on the joined side.')
        self.refused(outline([[0, 0], [8, -4], [16, 0], [16, 8], [0, 8]],
                             [dict(at=[7, -3.5], width_ft=4), dict(at=[9, -3.5], width_ft=4)]),
                     edit('delete', id='j1'), 'Those stairs would run into each other.')
        self.refused(outline([[0, 0], [8, 0], [0, 8]]), edit('delete', id='j1'),
                     'A porch needs at least three corners.')
        self.refused(house(), edit('delete', id='j2'),
                     'Only a joint between two walls of the same kind can be removed.')
        crossing = outline([[0, 0], [10, 0], [10, 10], [5, 10], [5, 4], [3, 4], [3, 10], [0, 10]])
        self.refused(crossing, edit('delete', id='j0'), ops._CROSS)

    def test_history_one_step_and_undo(self):
        from test_twin_house_save_stable import MemoryHouse, TestClient, main
        from test_twin_model_ops_more import _people
        from services import twin_store
        with MemoryHouse(outline([[0, 0], [12, 0], [12, 12], [6, 12], [0, 6]]), persist=True):
            client = TestClient(main.app)
            for operation in (edit('split_wall', wall='w3', at=math.sqrt(18), to=[6, 6]),
                              edit('delete', id='j1')):
                before = copy.deepcopy(twin_store.current_model())
                prior, count = twin_store.current_id(), len(twin_store.rounds())
                response = client.post('/api/house/editor/op', headers=_people()['parent'], json={'op': operation})
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(len(twin_store.rounds()), count + 1)
                if operation['op'] == 'split_wall':
                    polygon = twin_store.current_model()['buildings'][0]['rooms'][0]['polygon']
                    self.assertEqual(len(polygon), 6)
                    self.assertEqual({tuple(p) for p in polygon},
                                     {(0, 0), (12, 0), (12, 12), (6, 12), (6, 6), (0, 6)})
                twin_store.revert(prior)
                self.assertEqual(twin_store.current_model(), before)

    def test_local_transport_footprints_and_derived_posts(self):
        model, _ = ops.apply(house(), command('add', at=[4, 0], width_ft=2))
        detail(model)['columns'] = [dict(id='post:hand', at=[4, 1], size=.5)]
        operation = edit('split_wall', wall='w0', at=8, to=[8, -4])
        pulled, _ = ops.apply(model, operation)
        self.assertEqual(detail(pulled)['stairs'][0]['at'], [4, -2])
        self.assertEqual(detail(pulled)['columns'][0]['id'], 'post:hand')
        new_joint = next(j['id'] for j in pulled['buildings'][0]['joints'] if j['at'] == [8, -4])
        removed, _ = ops.apply(pulled, edit('delete', id=new_joint))
        self.assertEqual(detail(removed)['columns'], detail(pulled)['columns'])
        fixtures = []
        flat = outline(L, [dict(at=[8, 4], width_ft=2), dict(at=[6, 6], width_ft=2)])
        raised = copy.deepcopy(flat)
        high = copy.deepcopy(flat)
        from services.twin_register import to_world
        for m, polygon, height in (
                (raised, [[-1, -1], [13, -1], [13, 13], [-1, 13]], 2.5),
                (high, [[1, 1], [3, 1], [3, 3], [1, 3]], 4)):
            b = m['buildings'][0]
            b.update(position=[40, 20], rotation=90)
            m['site']['terraces'] = [dict(polygon=[to_world(b, p) for p in polygon], height=height, blend=0)]
        high['buildings'][0]['foundation'] = dict(mode='auto', offset_ft=1)
        detail(high)['stairs'] = [dict(at=[11, 4], width_ft=2), dict(at=[6, 11], width_ft=2)]
        saved_base = copy.deepcopy(high['buildings'][0])
        saved_base.pop('foundation')
        self.assertIsNone(stairs.porch_stair_overlap_error(saved_base, saved_base['rooms'][0], detail(high), model=high))
        # Keep the raised lot below a valid fixed plinth while retaining the
        # same absolute porch top as the flat fixture (3 ft).
        raised['buildings'][0]['base'] = 3
        detail(raised)['floor'] = 0
        null_floor = copy.deepcopy(flat)
        detail(null_floor)['floor'] = None
        null_floor['buildings'][0]['levels'][0]['elevation'] = 3
        for m, expected_run, expected_overlap in (
                (flat, 5 * 11/12, True), (raised, 0, False),
                (high, 13 * 11/12, True), (null_floor, 5 * 11/12, True)):
            b = m['buildings'][0]
            footprint = stairs.porch_stair_footprint(b, b['rooms'][0], detail(m)['stairs'][0], detail(m), model=m)
            self.assertAlmostEqual(math.dist(footprint[0], footprint[-1]), expected_run)
            self.assertEqual(bool(stairs.porch_stair_overlap_error(b, b['rooms'][0], detail(m), model=m)), expected_overlap)
            if m['site'].get('terraces'):
                terrain_op = edit('move_joint', joint='j0', to=[-1, 0])
                if expected_overlap:
                    self.refused(m, terrain_op, 'Those stairs would run into each other.')
                else:
                    ops.apply(m, terrain_op)
        touching = []
        for penetration in (0, .5e-6, 2e-6):
            m = outline(L, [dict(at=[7, 4], width_ft=2), dict(at=[6, 5+11/12-penetration], width_ft=2)])
            # Two risers now leave one outer tread; preserve the edge-contact test.
            detail(m)['floor'] = 1
            b = m['buildings'][0]
            self.assertEqual(bool(stairs.porch_stair_overlap_error(b, b['rooms'][0], detail(m))), penetration > 1e-6)
            touching.append(m)
        for m in (model, flat, raised, high, null_floor, *touching):
            b = m['buildings'][0]
            fixtures.append(dict(plan=bridge.flatten(m), room=b['rooms'][0], porch=detail(m),
                                 footprints=[stairs.porch_stair_footprint(b, b['rooms'][0], s, detail(m), model=m) for s in detail(m)['stairs']],
                                 error=stairs.porch_stair_overlap_error(b, b['rooms'][0], detail(m), model=m)))
        code, output = run_node(PRELUDE + r'''
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const stair=await import(file('static/twin/porch_stairs.js'));
const {porchSupportGeometry}=await import(file('static/twin/twin_porch_foundation.js'));
const result=applyLocal(input.plan,input.operation); assert.ok(result);
for(const name of ['porches','porches_detail']) {
 const p=result.plan.buildings[0][name][0];
 assert.deepEqual(p.stairs,input.expected.stairs);assert.deepEqual(p.columns,input.expected.columns);
}
for(const f of input.fixtures) {
 const b=f.plan.buildings[0];
 const actual=f.porch.stairs.map(s=>stair.porchStairFootprint(b,f.room,s,f.porch,null,f.plan));
 assert.deepEqual(actual,f.footprints);
 assert.equal(stair.porchStairOverlapError(b,f.room,f.porch,f.plan),f.error);
 if(f.plan.site.terraces?.length) {
  const op={op:'move_joint',building:b.id,joint:'j0',to:[-1,0]};
  assert.equal(applyLocal(f.plan,op)===null,!!f.error,'terrain-aware preview refusal');
 }
}
const layouts=input.plans.map(plan=>{
 const b=plan.buildings[0],p=b.porches[0];
 const g=porchSupportGeometry(plan,b,p,3,0);
 const corners=g.outline.map((at,edge)=>g.postLayout.some(p=>p.edge===edge&&Math.hypot(p.at[0]-at[0],p.at[1]-at[1])<1e-8));
 assert.ok(corners.every(Boolean));g.posts?.dispose();g.beams?.dispose();g.skirt?.dispose();return g.outline;
});
assert.equal(layouts[1].length,5);assert.equal(layouts[2].length,4);
assert.ok(layouts[1].some(p=>p[1]<-3));assert.ok(layouts[2].every(p=>p[1]>=0));
''', dict(root=ROOT.as_posix(), plan=bridge.flatten(model), operation=operation,
          expected=detail(pulled), fixtures=fixtures, plans=[bridge.flatten(m) for m in (model, pulled, removed)]))
        self.assertEqual(code, 0, output)

    def test_flight_terrain_render_parity(self):
        from services.twin_register import to_world
        from services.twin_terrain import ground_at
        fixtures = []
        # A width-crossing depression, including a strip missed by 1 ft samples.
        for strip, position, rotation in (
                ((-1, 8), [0, 0], 0), ((7.1, 7.2), [0, 0], 0),
                ((-1, 8), [40, 20], 37), ((7.1, 7.2), [40, 20], 37)):
            model = outline([[0, 0], [16, 0], [16, 8], [0, 8]], [dict(at=[8.5, 0], width_ft=4)])
            b = model['buildings'][0]
            b.update(position=position, rotation=rotation)
            left, right = strip
            polygon = [[left, -15], [right, -15], [right, 0], [left, 0]]
            model['site']['terraces'] = [dict(polygon=[to_world(b, p) for p in polygon], height=-2, blend=0)]
            fixtures.append((model, 9))
        # On the sharp pad boundary ground is 2 ft; just outside it is 0 ft.
        # Exercise the outward direction on both opposite sides of the porch.
        for y in (0, 8):
            model = outline([[0, 0], [16, 0], [16, 8], [0, 8]], [dict(at=[8.5, y], width_ft=4)])
            b = model['buildings'][0]
            b['base'] = 2
            detail(model)['floor'] = 1
            model['site']['terraces'] = [dict(polygon=[[0, 0], [16, 0], [16, 8], [0, 8]], height=2, blend=0)]
            self.assertEqual(ground_at(model['site']['terraces'], [8.5, y]), 2)
            fixtures.append((model, 6))
        cases = []
        for model, count in fixtures:
            b, porch = model['buildings'][0], detail(model)
            room, stair = b['rooms'][0], porch['stairs'][0]
            footprint = stairs.porch_stair_footprint(b, room, stair, porch, model=model)
            self.assertAlmostEqual(math.dist(footprint[0], footprint[-1]), (count - 1) * 11/12)
            override = stairs.porch_stair_footprint(b, room, stair, porch, ground_height=0, model=model)
            self.assertAlmostEqual(math.dist(override[0], override[-1]), 5 * 11/12)
            cases.append(dict(plan=bridge.flatten(model), porch=porch, footprint=footprint,
                              override=override, count=count))
        code, output = run_node(PRELUDE + r'''
// Import the validator first: it must load on its own, before the renderer.
const {porchStairFootprint,porchStairFrame}=await import(file('static/twin/porch_stairs.js'));
const {stairFlight}=await import(file('static/twin/pad_edge_geometry.js'));
const {buildingBase}=await import(file('static/twin/twin_ground.js'));
for(const f of input.cases) {
 const b=f.plan.buildings[0],room=b.rooms[0],s=f.porch.stairs[0];
 const footprint=porchStairFootprint(b,room,s,f.porch,null,f.plan);
 assert.deepEqual(footprint,f.footprint,'exact Python/JS terrain footprint');
 assert.deepEqual(porchStairFootprint(b,room,s,f.porch,0,f.plan),f.override,'explicit ground override');
 const frame=porchStairFrame(b,room,s),angle=(b.rotation||0)*Math.PI/180;
 const rotate=p=>[Math.cos(angle)*p[0]-Math.sin(angle)*p[1],Math.sin(angle)*p[0]+Math.cos(angle)*p[1]];
 const a=rotate(frame.a),pos=b.position||[0,0];
 const worldFrame={...frame,a:a.map((v,i)=>v+pos[i]),axis:rotate(frame.axis),out:rotate(frame.out)};
 let risers=0;
 stairFlight(f.plan,worldFrame,buildingBase(f.plan,b)+f.porch.floor,s,(g,part)=>{
  if(part==='riser')risers++; g.dispose();
 });
 assert.equal(risers,f.count-1,'one fewer outer block than risers');
 assert.equal(Math.round(Math.hypot(...footprint[3].map((v,i)=>v-footprint[0][i]))/(s.tread_in/12)),risers,
  'validator run equals emitted outer blocks');
 assert.equal(porchStairFootprint(b,room,s,f.porch).length,4,'no plan means flat grade');
}
''', dict(root=ROOT.as_posix(), cases=cases))
        self.assertEqual(code, 0, output)


if __name__ == '__main__':
    unittest.main()
