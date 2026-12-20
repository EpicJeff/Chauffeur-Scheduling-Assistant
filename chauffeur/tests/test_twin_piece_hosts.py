"""Piece hosts: executable Python/JS contracts on invented building geometry."""
import copy
import json
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.pop('HA_BASE_URL', None)
os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='chauffeur_piece_hosts_')
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from test_twin_room_fireplaces_contract import building
from twin_live_node_rig import run
from services import twin_model, twin_model_hosts as hosts, twin_model_ops as ops, twin_model_bridge as bridge
from services.twin_piece_frames import piece_frame


def fixture():
    b = building()
    b['runs'] = [dict(id='run:0', host=dict(wall='middle', side='left'), at=12,
                      elements=[dict(type='base', width_in=36)])]
    b['rooms'].append(dict(id='porch', kind='porch', level='ground',
                          polygon=[[0, 16], [20, 16], [20, 26], [0, 26]], floor_offset_ft=.25))
    b['porches_detail'] = [dict(id='porch', floor=3, polygon=b['rooms'][-1]['polygon'],
        columns=[dict(id='post:0', at=[0, 26], size=.5)],
        stairs=[dict(id='pstair:0', at=[4, 26], width_ft=3)],
        doors=[dict(id='pdoor:0', at=[9, 26], width_ft=3)],
        fireplaces=[dict(id='pfire:0', at=[16, 26], width_ft=4)])]
    b['stairs'] = [dict(id='stair:0', level='ground', **{'from':[2, 2], 'to':[7, 2]},
                        width=3, rise_to=12, risers=15)]
    b['chimneys'] = [dict(id='chimney:0', at=[5, 5], size_ft=[3, 3], top_ft=3)]
    return b


REFS = [dict(kind='run', id='run:0'), dict(kind='stair', id='stair:0'),
        dict(kind='chimney', id='chimney:0')] + [dict(kind=k, id=i, porch='porch') for k, i in
        [('porch_post', 'post:0'), ('porch_stair', 'pstair:0'), ('porch_door', 'pdoor:0'), ('porch_fireplace', 'pfire:0')]]


def host(ref, at=None, normal=None):
    return dict(piece=copy.deepcopy(ref), at=at or [.2, .3, 2], normal=normal or [0, 1, 0])


class PieceHosts(unittest.TestCase):
    def test_lean_host_and_delete_snapshots(self):
        from services.twin_piece_frames import piece_identities, cascade_piece_items
        b=fixture();b['items']=[dict(id='hung',asset='box',host=host(REFS[0]))]
        snapshot=hosts.snapshot(b)
        self.assertNotIn('piece_building',snapshot)
        self.assertEqual(set(snapshot['piece_frames'][('run','run:0',None)]),{'origin','yaw_deg','level'})
        identities=piece_identities(dict(buildings=[b]))
        self.assertEqual(set(identities['buildings'][0]),{'id','piece_identities'})
        self.assertTrue(all(isinstance(i,tuple) and len(i)==3 for i in identities['buildings'][0]['piece_identities']))
        after=copy.deepcopy(dict(buildings=[b]));after['buildings'][0]['runs']=[]
        cascade_piece_items(identities,after);self.assertEqual(after['buildings'][0]['items'],[])
        model=twin_model.normalize(dict(schema=3,units='ft',site={},buildings=[b]))[0]
        with patch.object(ops,'deepcopy',wraps=copy.deepcopy) as clone:
            ops.apply(model,dict(op='delete_run',building=b['id'],run='run:0'))
        self.assertFalse(any(call.args[0] is model for call in clone.call_args_list),'the untouched input is already held')

    def test_frames_and_points_match_js(self):
        b = fixture()
        flat = bridge.flatten(dict(schema=3, units='ft', site={}, buildings=[b]))['buildings'][0]
        cases = []
        for ref in REFS:
            f = piece_frame(b, ref)
            self.assertIsNotNone(f, ref)
            h = host(ref)
            cases.append(dict(ref=ref, frame=f, host=h, point=hosts.world_point(b, h, .12)))
        expected = [([9.8, 12, 3.5], 90), ([2, 2, 3], 0), ([5, 5, 0], 0),
                    ([0, 26, 3.25], 0), ([4, 26, 3.25], 180), ([9, 26, 3.25], 180), ([16, 26, 3.25], 180)]
        for c, (origin, yaw) in zip(cases, expected):
            self.assertEqual(c['frame']['origin'], origin)
            self.assertEqual(c['frame']['yaw_deg'], yaw)
        code = run(r'''
const {pieceFrame}=await import(file('static/twin/piece_frames.js'));
const {hostPoint,sameHostSurface}=await import(file('static/twin/twin_hosts.js'));
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} != ${b}`);
for(const c of config.cases){const f=pieceFrame(config.building,c.ref);assert.ok(f,c.ref.kind);
 f.origin.forEach((v,i)=>near(v,c.frame.origin[i]));near(f.yaw_deg,c.frame.yaw_deg);assert.equal(f.level,c.frame.level);
 hostPoint(config.building,c.host,.12).forEach((v,i)=>near(v,c.point[i]));
 assert.ok(sameHostSurface(c.host,structuredClone(c.host)));assert.ok(!sameHostSurface(c.host,{...c.host,piece:{...c.ref,id:'missing'}}));}
assert.equal(pieceFrame(config.building,{kind:'porch_side',id:'0',porch:'porch'}),null);
''', dict(building=flat, cases=cases))
        self.assertEqual(code, 0)

    def test_piece_face_uses_inward_without_out(self):
        from services import twin_piece_frames as frames
        b = fixture()
        request = dict(piece=REFS[-1], face='front')
        expected = frames.resolve_piece_host(b, request)
        original = frames.porch_fireplace_frame
        def inward_only(*args):
            result = dict(original(*args))
            result.pop('out', None)
            return result
        bounds = frames.piece_bounds(b, request['piece'])
        with patch.object(frames, 'piece_bounds', return_value=bounds), patch.object(frames, 'porch_fireplace_frame', side_effect=inward_only):
            self.assertEqual(frames.resolve_piece_host(b, request), expected)

    def test_validation_and_identity(self):
        b = fixture()
        for ref in REFS:
            h = host(ref)
            self.assertIsNone(twin_model._host_error(h, b), ref)
            self.assertTrue(hosts.same_host_surface(h, copy.deepcopy(h)))
            for bad in [dict(h, at=[math.inf, 0, 0]), dict(h, normal=[0, 2, 0]),
                        dict(h, at=[False, 0, 0]), dict(h, normal=[0, math.nan, 0]),
                        dict(h, piece=dict(ref, id='missing')), dict(h, piece=dict(ref, kind='nope'))]:
                self.assertIsNotNone(twin_model._host_error(bad, b))
            from services.twin_piece_frames import piece_record
            piece_record(b, ref)['state'] = 'ghost'
            self.assertIsNotNone(twin_model._host_error(h, b))
            piece_record(b, ref).pop('state')

    def test_delete_both_mirrors_and_generic(self):
        model = twin_model.normalize(dict(schema=3, units='ft', site={}, buildings=[fixture()]))[0]
        cases = []
        for ref in REFS:
            for generic in (False, True):
                m = copy.deepcopy(model); b = m['buildings'][0]
                b['items'] = [dict(id='hung', asset='box', host=host(ref)),
                              dict(id='other', asset='box', host=host(REFS[0] if ref != REFS[0] else REFS[3]))]
                b['flags'] = [dict(piece='hung', text='Check this item', level='ground', at=[1, 2])]
                if generic or ref['kind'] == 'stair':
                    op = dict(op='delete', building='demo', id=ref['id'])
                elif ref['kind'].startswith('porch_'):
                    field = ref['kind'].removeprefix('porch_')
                    op = dict(op='delete_'+ref['kind'], building='demo', porch='porch', **{field:ref['id']})
                else:
                    op = dict(op='delete_'+ref['kind'], building='demo', **{ref['kind']:ref['id']})
                saved = copy.deepcopy(m)
                after, _ = ops.apply(m, op)
                self.assertEqual([i['id'] for i in after['buildings'][0]['items']], ['other'], op)
                self.assertFalse(any(f.get('piece') == 'hung' for f in after['buildings'][0].get('flags', [])), op)
                self.assertEqual(m, saved, 'one undo snapshot retains host and its child')
                cases.append(dict(plan=bridge.flatten(m), op=op))
        self.assertEqual(run(r'''
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
for(const c of config.cases){const saved=structuredClone(c.plan),r=applyLocal(c.plan,c.op);
 assert.ok(r,JSON.stringify(c.op));assert.deepEqual(r.plan.buildings[0].items.map(i=>i.id),['other'],JSON.stringify(c.op));
 assert.ok(!r.plan.buildings[0].flags?.some(f=>f.piece==='hung'),'deleted items leave no check behind');
 assert.deepEqual(c.plan,saved,'undo source retains host and child');}
''', dict(cases=cases)), 0)

    def test_items_and_devices_only_and_history(self):
        model = twin_model.normalize(dict(schema=3, units='ft', site={}, buildings=[fixture()]))[0]
        h = host(REFS[0]); b = model['buildings'][0]
        for op in [dict(op='add_anchor', building='demo', kind='sensor', host=h)]:
            with self.assertRaises(ops.Refused): ops.apply(model, op)
        b['anchors'] = [dict(id='anchor', kind='sensor', host=dict(floor='left', u=.5, v=.5))]
        with self.assertRaisesRegex(ValueError, 'Only items'): hosts.rehost(b, 'anchor', h)
        asset = 'import-'+'a'*32
        with patch('services.twin_imports.get', return_value={'id':asset,'kind':'decor'}):
            after, _ = ops.apply(model, dict(op='add_item', building='demo', asset=asset, host=h))
        self.assertEqual(after['buildings'][0]['items'][-1]['host'], h)
        from test_twin_house_save_stable import MemoryHouse, TestClient, main
        from test_twin_model_ops_more import _people
        from services import twin_store
        with MemoryHouse(after, persist=True):
            prior = twin_store.current_id(); saved = copy.deepcopy(twin_store.current_model())
            response = TestClient(main.app).post('/api/house/editor/op', headers=_people()['parent'],
                json={'op':dict(op='delete_run', building='demo', run='run:0')})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(twin_store.current_model()['buildings'][0]['items'], [])
            twin_store.revert(prior)
            self.assertEqual(twin_store.current_model(), saved)

    def test_parent_deletes(self):
        model = twin_model.normalize(dict(schema=3, units='ft', site={}, buildings=[fixture()]))[0]
        b = model['buildings'][0]
        b['items'] = [dict(id='hung:'+str(i), asset='box', host=host(ref)) for i, ref in enumerate([*REFS,dict(kind='porch',id='porch')])]
        b['items'].append(dict(id='hung:porch',asset='box',host=host(dict(kind='porch',id='porch'))))
        # A legacy standalone porch has no connected room walls to remove.
        b['rooms'] = [r for r in b['rooms'] if r['id'] != 'porch']
        after, _ = ops.apply(model, dict(op='delete', building='demo', id='porch'))
        self.assertEqual([i['id'] for i in after['buildings'][0]['items']], ['hung:0', 'hung:1', 'hung:2'])
        from services import twin_edit
        other = building(); other['id'] = 'other'
        other['levels'][0]['name'] = 'Ground'
        for room in other['rooms']: room['name'] = room['id']
        other['items'] = [dict(id='unrelated', asset='box', host=dict(floor='left', u=.5, v=.5))]
        model['buildings'].append(other)
        model = twin_model.normalize(model)[0]
        after, _ = twin_edit.apply_model(model, dict(op='delete', building='demo', piece='demo'), ha_catalogue={})
        self.assertEqual([b['id'] for b in after['buildings']], ['other'])
        self.assertEqual([i['id'] for i in after['buildings'][0]['items']], ['unrelated'])
        self.assertEqual(after['buildings'][0]['items'][0]['host'], other['items'][0]['host'])

    def test_reversed_merge_keeps_world_point_and_normal(self):
        from services.twin_piece_frames import piece_vector
        from services import twin_fixtures
        b = building(); b['joints'].append(dict(id='split', level='ground', at=[20, 8]))
        wall = next(w for w in b['walls'] if w['id'] == 'east'); wall['joints'] = ['j1', 'split']
        b['walls'].append(dict(wall, id='east~1', joints=['j2', 'split']))
        b['runs'] = [dict(id='run:0', host=dict(wall='east~1', side='right'), at=4,
                         elements=[dict(type='base', width_in=36)])]
        b['items'] = [dict(id='hung', asset='box', host=host(REFS[0]), offset=.1)]
        model = twin_model.normalize(dict(schema=3, units='ft', site={}, buildings=[b]))[0]
        anchor=dict(host=dict(kind='piece',piece_kind='run',id='run:0',building=b['id']),
                    local=[-1,2,2],normal=[0,1,0],facing=[1,0,0])
        for shape in ('point','area','model','line'):
            f=dict(shape=shape,ref='absolute',at=[0,0,0],anchor=copy.deepcopy(anchor))
            if shape=='area':f.update(size_ft=[1,1],facing=[1,0,0])
            if shape=='model':f.update(model='house_sconce',mount_normal=[1,0,0])
            if shape=='line':
                f.pop('at');f.pop('anchor')
                f.update(path=[[0,0,0],[1,0,0]],anchors=[copy.deepcopy(anchor),dict(copy.deepcopy(anchor),local=[-2,2,2])],facing='out')
            model,_=ops.apply(model,dict(op='add_light_fixture',entity_id='light.invented',fixture=f))
        for shape in ('point','line'):
            f=dict(shape=shape,type='fire',ref='absolute',at=[0,0,0],anchor=copy.deepcopy(anchor))
            if shape=='line':
                f.pop('at');f.pop('anchor')
                f.update(path=[[0,0,0],[1,0,0]],anchors=[copy.deepcopy(anchor),dict(copy.deepcopy(anchor),local=[-2,2,2])],facing='out')
            model,_=ops.apply(model,dict(op='add_effect_fixture',fixture=f))
        def fixtures(m):return [*m['light_fixtures']['light.invented'],*m['effect_fixtures']]
        def anchors(f):return [a for a in [f.get('anchor'),*f.get('anchors',[])] if a]
        prior=[[twin_fixtures.piece_fixture_point(model,a) for a in anchors(f)] for f in fixtures(model)]
        b = model['buildings'][0]; h = b['items'][0]['host']
        point, normal = hosts.world_point(b, h, .1), piece_vector(piece_frame(b, h['piece']), h['normal'])
        after, _ = ops.apply(model, dict(op='delete', building='demo', id='split'))
        ab = after['buildings'][0]; ah = ab['items'][0]['host']
        for a, v in zip(hosts.world_point(ab, ah, .1), point): self.assertAlmostEqual(a, v)
        for a, v in zip(piece_vector(piece_frame(ab, ah['piece']), ah['normal']), normal): self.assertAlmostEqual(a, v)
        self.assertAlmostEqual(ah['normal'][1], -h['normal'][1])
        for f,points in zip(fixtures(after),prior):
            for a,(point,normal) in zip(anchors(f),points):
                actual=twin_fixtures.piece_fixture_point(after,a)
                for v,w in zip(actual[0],point):self.assertAlmostEqual(v,w)
                for v,w in zip(actual[1],normal):self.assertAlmostEqual(v,w)
                self.assertAlmostEqual(a['normal'][1],-anchor['normal'][1])
                self.assertAlmostEqual(a['facing'][0],-anchor['facing'][0])
        self.assertEqual(run(r'''
const {reframePieceItems}=await import(file('static/twin/piece_frames.js'));
const {pieceFixturePoint}=await import(file('static/twin/piece_fixture_hosts.js'));
const before=config.before,next=config.after,b=next.buildings[0];
const fixtures=p=>[...p.light_fixtures['light.invented'],...p.effect_fixtures];
const expected=structuredClone(fixtures(next)),actual=structuredClone(fixtures(before));
const expectedItem=structuredClone(b.items[0]);
b.items=structuredClone(before.buildings[0].items);
reframePieceItems(b,before.buildings[0],{kind:'run',id:'run:0'},actual);
const near=(a,b)=>a.forEach((v,i)=>assert.ok(Math.abs(v-b[i])<1e-6,`${a} != ${b}`));
const anchors=f=>[f.anchor,...f.anchors || []].filter(Boolean);
for(let i=0;i<actual.length;i++)for(let j=0;j<anchors(actual[i]).length;j++){
 const a=anchors(actual[i])[j],e=anchors(expected[i])[j];
 for(const k of ['local','normal','facing'])near(a[k],e[k]);
 const old=pieceFixturePoint(before,anchors(fixtures(before)[i])[j]),current=pieceFixturePoint(next,a);
 near(current.at,old.at);near(current.normal,old.normal);
}
near(b.items[0].host.at,expectedItem.host.at);near(b.items[0].host.normal,expectedItem.host.normal);
''',dict(before=bridge.flatten(model),after=bridge.flatten(after))),0)

    def test_mount_reseat_bake_clipboard_and_checks(self):
        plan = bridge.flatten(dict(schema=3, units='ft', site={}, buildings=[fixture()]))
        plan['buildings'][0]['items'] = [dict(id='hung', name='Picture', asset='box', host=host(REFS[0]))]
        kit = json.loads((Path(__file__).resolve().parents[1] / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
        kit['manifest'] = {}
        self.assertEqual(run(r'''
const {buildTwin,PICK_LAYER}=await import(file('static/twin/twin_generator.js'));
const {pieceFrame,pieceVector}=await import(file('static/twin/piece_frames.js'));
const {hostPoint}=await import(file('static/twin/twin_hosts.js'));
const {hostSurfaceNormal,hostedLampTransform,mountTransform,defaultWallMount,DEFAULT_MOUNT}=await import(file('static/twin/model_anchors.js'));
const {reseatPiecePoint}=await import(file('static/twin/piece_host_reseat.js'));
const {pieceHostChecks}=await import(file('static/twin/piece_host_checks.js'));
const {keyInputs}=await import(file('static/twin/bake/key_inputs.js'));
const {createClipboard}=await import(file('static/twin/editor/clipboard.js'));
const {hostedAt}=await import(file('static/twin/editor/lot_frame.js'));
const {createSelection}=await import(file('static/twin/editor/selection.js'));
const {createChecks}=await import(file('static/twin/editor/checks.js'));
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-5,`${a} != ${b}`);
const plan=config.plan,b=plan.buildings[0],item=b.items[0];
item.offset=.125;
hostedAt(b,item.host,hostPoint(b,item.host,item.offset),item.offset).at.forEach((v,i)=>near(v,item.host.at[i]));
const topHost={...item.host,normal:[0,0,1]};near(hostedAt(b,topHost,hostPoint(b,topHost,item.offset).slice(0,2),item.offset).at[2],topHost.at[2]);
const stamp=()=>keyInputs({plan}).generator;
assert.ok(stamp().includes('+piece-host-1'));item.state='ghost';assert.ok(!stamp().includes('+piece-host-1'));delete item.state;
const {placedCopies,occluderHash}=await import(file('static/twin/bake/model_occluders.js'));
const {lightKey}=await import(file('static/twin/bake/baker.js'));
const bakeKey=()=>lightKey({key:'atlas'},{device:'nearby-light',at:[0,0,0],reach:'room',occluders:occluderHash(placedCopies(plan),{x:0,y:0,z:0},100)},{bank:0,channel:0});
const oldHost=structuredClone(item.host),oldKey=bakeKey();item.host.at[0]+=1;
assert.notEqual(bakeKey(),oldKey,'moving a hung item invalidates the nearby light bake key');item.host=oldHost;
const selection=createSelection(),batches=[],ref={kind:'item',pieceId:'hung',buildingId:b.id};selection.set([ref]);
const cb=createClipboard({getPlan:()=>plan,selection,applyBatch:async ops=>batches.push(ops)});
assert.ok(cb.copy().ok);assert.ok((await cb.paste()).ok);assert.deepEqual(batches.at(-1)[0].host.piece,item.host.piece);
assert.ok((await cb.duplicate([ref])).ok);assert.deepEqual(batches.at(-1)[0].host.piece,item.host.piece);
const frame={size:[1,2,.2],anchors:[]},point=hostPoint(b,item.host);
for(const normal of [[0,1,0],[0,0,1],[0,0,-1]]){
 const hung={...item,host:{...item.host,normal}},n=hostSurfaceNormal(b,hung.host),t=hostedLampTransform(b,hung,point,frame);
 const expected=mountTransform({at:point,normal:n,rotationDeg:0,scale:[1,1,1],fallbackMount:normal[2]===0?defaultWallMount(frame):DEFAULT_MOUNT},frame);
 near(t.position.distanceTo(expected.position),0);near(t.quaternion.angleTo(expected.quaternion),0);
 const anchor=normal[2]===0?[0,1,-.1]:[0,0,0];
 const contact=new THREE.Vector3(...anchor).applyQuaternion(t.quaternion).add(t.position);
 near(contact.distanceTo(new THREE.Vector3(point[0]*.3048,point[2]*.3048,-point[1]*.3048)),0);
}
assert.equal(hostedLampTransform(b,{asset:'box',host:{wall:'middle',side:'left',at:8,z:4}},[1,2,3],frame),null);
// Actual run render geometry: a front panel 3 in deeper must reseat outward.
const f=pieceFrame(b,item.host.piece),n=pieceVector(f,[0,1,0]);
item.host.at=[-1.5,2,1.5];item.host.normal=[0,1,0];
// For this left wall the run grows toward -along, with inward = local +y.
let stored=hostPoint(b,item.host);b.runs[0].elements=[{type:'base',width_in:36}];
// Use a built-in to exercise its supported editable depth field.
b.runs[0].kind='built_in';b.runs[0].elements=[{type:'cabinet',width_in:36,depth_in:24,upper:{type:'none'}}];
const baseline=buildTwin(plan,config.kit,'high',{editableLevel:'demo:ground'});await baseline.ready;
const baseGroup=baseline.groups.levels['demo:ground'].children.find(g=>g.userData.buildingId==='demo');
const baseHit=reseatPiecePoint(stored,n,baseline.pieces.get('demo:run:0'),baseGroup);assert.ok(baseHit.hit);
item.host.at=pieceVector({...f,yaw_deg:-f.yaw_deg},baseHit.point.map((v,i)=>v-f.origin[i]));stored=hostPoint(b,item.host);
b.runs[0].elements[0].depth_in=27;
const saved=structuredClone(item),out=buildTwin(plan,config.kit,'high',{editableLevel:'demo:ground'});await out.ready;
const objects=out.pieces.get('demo:run:0'),group=out.groups.levels['demo:ground'].children.find(g=>g.userData.buildingId==='demo');
assert.ok(objects?.length,'real run meshes');
const hit=reseatPiecePoint(stored,n,objects,group);assert.ok(hit.hit,'deeper front hit');
near((hit.point[0]-stored[0])*n[0]+(hit.point[1]-stored[1])*n[1],.25);
const proxy=new THREE.Mesh(new THREE.BoxGeometry(100,100,100),new THREE.MeshBasicMaterial());proxy.layers.set(PICK_LAYER);
assert.equal(reseatPiecePoint(stored,n,[proxy],group).hit,false,'pick proxies excluded');
assert.deepEqual(item,saved,'generator never rewrites record');assert.equal(pieceHostChecks(plan).length,0);
// The point past a shortened run has no face and yields the visible check.
b.runs[0].elements[0].width_in=12;
const miss=buildTwin(plan,config.kit,'high',{editableLevel:'demo:ground'});await miss.ready;
assert.deepEqual(pieceHostChecks(plan).map(c=>c.text),['Picture is off its surface']);
assert.deepEqual(item,saved);
const shell=document.createElement('div');shell.className='editor-shell';document.body.append(shell);
const card=document.createElement('aside');card.id='piece-card';shell.append(card);
const canvas=document.createElement('canvas');shell.append(canvas);
// This test drives queue/show explicitly; the lightweight rig's animation
// cancellation is a no-op, so do not start a perpetual UI tick here.
globalThis.requestAnimationFrame=()=>0;globalThis.cancelAnimationFrame=()=>{};
const lifetime=new AbortController(),selected=[],panel={checks:count=>assert.equal(count,1)};
const checks=createChecks({renderer3:{domElement:canvas},ready:true},{api:{op:async()=>{}},
 getBuild:()=>null,getModel:()=>plan,getPlan:()=>plan,
 tools:{select:ref=>selected.push(ref),chooseFloor:()=>{}},panel,canEdit:()=>true,
 flags:{dismiss:()=>{},review:()=>{}},signal:lifetime.signal});
assert.equal(checks.queue().filter(c=>c.kind==='piece_host').length,1);checks.show(checks.queue()[0]);
assert.ok(document.getElementById('check-card').textContent.includes('Picture is off its surface'));
assert.ok(selected.some(r=>r.id==='hung'),'Fix it selects the hung item');lifetime.abort();
console.log('piece mount/reseat/marker/clipboard checks passed');
''', dict(plan=plan, kit=kit)), 0)

    def test_host_edits_match_cold_scene(self):
        from twin_editor_dom import run_node
        from test_twin_scene_parity_js import PREFIX
        model = twin_model.normalize(dict(schema=3, units='ft', site={}, buildings=[fixture()]))[0]
        b = model['buildings'][0]
        def with_legacy(model, legacy):
            plan = bridge.flatten(model)
            building = plan['buildings'][0]
            if not legacy:
                return plan
            building['lights'].append(dict(id='legacy-light',at=[2,2],level='ground',kind='recessed'))
            building['fixtures'].append(dict(id='free-counter',kind='counter',level='ground',rect=[1,1,3,3],height=3))
            return plan
        b['items'] = [dict(id='hung:'+str(i), asset='box', host=host(ref)) for i, ref in enumerate([*REFS,dict(kind='porch',id='porch')])]
        from services.twin_piece_frames import resolve_piece_host, piece_bounds
        b['items'][1]['host'] = host(REFS[1], at=[2.5,0,4.8], normal=[0,0,1])
        b['items'][2]['host'] = resolve_piece_host(b,dict(piece=REFS[2],face='front',z=piece_bounds(b,REFS[2])[1][2]-1))
        b['items'][7]['host'] = host(dict(kind='porch',id='porch'),at=[10,5,0],normal=[0,0,1])
        commands = [dict(op='update_run', building='demo', run='run:0', at=11),
                    dict(op='update_porch_post', building='demo', porch='porch', post='post:0', at=[1, 26]),
                    dict(op='update_porch_fireplace', building='demo', porch='porch', fireplace='pfire:0', at=[15, 26]),
                    dict(op='update_porch_stair', building='demo', porch='porch', stair='pstair:0', at=[3, 26]),
                    dict(op='update_porch_door', building='demo', porch='porch', door='pdoor:0', at=[10, 26]),
                    dict(op='set_object', building='demo', id='hung:0', properties=dict(rotation=30)),
                    dict(op='set_object', building='demo', id='hung:0', properties=dict(scale=1.2)),
                    dict(op='move_hosted', building='demo', id='hung:1', host=copy.deepcopy(b['items'][1]['host']), offset=.15),
                    dict(op='set_object', building='demo', id='hung:2', properties=dict(rotation=30)),
                    dict(op='move_hosted', building='demo', id='hung:7', host=copy.deepcopy(b['items'][7]['host']), offset=.15),
                    dict(op='update_chimney',building='demo',chimney='chimney:0',at=[6,5]),
                    dict(op='update_stair',building='demo',id='stair:0',to=[17,2]),
                    dict(op='add_item',building='demo',asset='box',host=host(REFS[2])),
                    dict(op='delete',building='demo',id='hung:0')]
        for legacy in (False, True):
            cases = [dict(op=op, after=with_legacy(ops.apply(model, op)[0], legacy)) for op in commands if not legacy or op['op'] in ('set_object','move_hosted','add_item','delete')]
            code, output = run_node(PREFIX+r'''
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {fingerprintScene}=await import(file('static/twin/scene_parity.js'));
const {pieceHostChecks}=await import(file('static/twin/piece_host_checks.js'));
const {GLTFLoader}=await import('three/addons/loaders/GLTFLoader.js');
window.location={href:'http://test/house/twin'};
globalThis.fetch=async()=>new Response('{}',{status:404});
kit.manifest.box={model:'model.gltf',files:{'model.gltf':true}};
GLTFLoader.prototype.loadAsync=async()=>({scene:new T.Group().add(new T.Mesh(new T.BoxGeometry(.3,.6,.1),new T.MeshStandardMaterial()))});
let collections=0,collectDepth=0;
const traverse=T.Object3D.prototype.traverse;
T.Object3D.prototype.traverse=function(callback){
 if(callback.name!=='collectPieceHostMesh')return traverse.call(this,callback);
 if(!collectDepth)collections++;
 collectDepth++;try{return traverse.call(this,callback);}finally{collectDepth--;}
};
const host=document.createElement('div');document.body.append(host);
const beforeCold=collections;
const v=await mountTwin(host,{plan:input.plan,kit,tier:'low',editor:true,bake:false,showAnchors:true});
await v.rebuild(input.plan);
assert.equal(collections-beforeCold,1,'cold build collects host meshes once for all hung items');
if(input.legacy){assert.ok(v.worldBox('legacy-light','demo'));assert.ok(v.worldBox('free-counter','demo'));}
assert.equal(pieceHostChecks(input.plan).filter(c=>['hung:1','hung:2','hung:7'].some(id=>c.id.endsWith(id))).length,0,'new host parity cases start on drawn faces');
assert.ok([...fingerprintScene(v.scene).values()].some(r=>r.owner==='demo:hung:0'),'the hung item has real render geometry');
// Runs use their dedicated drag builder and keep the existing safety refresh.
// Porch pieces use rebuildLevel, including its retained-preview release path.
for(const c of input.cases)for(const keep of c.op.op.startsWith('update_porch_')?[false,true]:[false]){
 await v.rebuild(input.plan);
 const next=applyLocal(input.plan,c.op) || (['add_item','delete'].includes(c.op.op)?{plan:c.after}:null);assert.ok(next,JSON.stringify(c.op));
 if(keep)v.rebuildLevel('demo','ground',next.plan,next.touched,{keep:true});
 const beforePatch=collections;
 const result=await v.settle(next.plan,{op:c.op.op});
 if(c.op.op==='update_porch_post'||['set_object','add_item','delete','move_hosted'].includes(c.op.op))assert.equal(result.path,'patch','hosted child edits take a patch: '+JSON.stringify(c.op));
 if(['set_object','add_item','delete','move_hosted'].includes(c.op.op))assert.equal(collections-beforePatch,1,'children-only patch collects live hosts once');
 for(let i=0;i<100&&(v.yardSettling||v.houseSettling);i++)await new Promise(r=>setTimeout(r,10));
 const actualChecks=pieceHostChecks(next.plan).map(c=>c.id).sort(),referencePlan=structuredClone(next.plan);
 const reference=buildTwin(referencePlan,kit,'low',{showAnchors:true,viewing:false});await reference.ready;
 assert.deepEqual(actualChecks,pieceHostChecks(referencePlan).map(c=>c.id).sort(),'partial edits retain unrelated surface checks '+JSON.stringify(c.op));disposeObject(reference.root);
 const proof=await v.verifyParity();assert.equal(proof.ok,true,c.op.op+' kept='+keep+' '+JSON.stringify(proof));
 await v.settle(c.after,{op:c.op.op});
 for(let i=0;i<100&&(v.yardSettling||v.houseSettling);i++)await new Promise(r=>setTimeout(r,10));
 assert.equal((await v.verifyParity()).ok,true,'server answer parity '+c.op.op);
}
// No rebuild between a structural porch patch and the next child-only patch:
// the child must use the newly generated post meshes, including its new face.
// Legacy lights/free fixtures intentionally use a whole-building fallback for
// structural edits; their child-only patches are exercised above.
if(!input.legacy){
await v.rebuild(input.plan);
const structural=applyLocal(input.plan,{op:'update_porch_post',building:'demo',porch:'porch',post:'post:0',size:.75});assert.ok(structural);
assert.equal((await v.settle(structural.plan,{op:'update_porch_post'})).path,'patch');
for(let i=0;i<100&&(v.yardSettling||v.houseSettling);i++)await new Promise(r=>setTimeout(r,10));
const mounted=structural.plan.buildings[0].items.find(i=>i.id==='hung:3'),h=structuredClone(mounted.host);h.at[2]+=.5;
const child=applyLocal(structural.plan,{op:'move_hosted',building:'demo',id:mounted.id,host:h});assert.ok(child);
const beforeChild=collections;
assert.equal((await v.settle(child.plan,{op:'move_hosted'})).path,'patch');
assert.equal(collections-beforeChild,1,'child edit collects the current structural meshes once');
for(let i=0;i<100&&(v.yardSettling||v.houseSettling);i++)await new Promise(r=>setTimeout(r,10));
const sequenceProof=await v.verifyParity();assert.equal(sequenceProof.ok,true,'structural then child edit matches cold scene '+JSON.stringify(sequenceProof));
}
v.dispose();T.Object3D.prototype.traverse=traverse;console.log('piece host cold/live parity passed');
''', dict(root=Path(__file__).resolve().parents[1].as_posix(), plan=with_legacy(model, legacy), cases=cases, legacy=legacy), timeout=180)
            self.assertEqual(code, 0, output)

    def test_follow_and_lost(self):
        b = fixture()
        for ref in [REFS[0], REFS[3], REFS[-1]]:
            b['items'] = [dict(id='hung', asset='test', host=host(ref))]
            record = copy.deepcopy(b['items'][0]); before = hosts.snapshot(b)
            if ref['kind'] == 'run': b['runs'][0]['at'] += 1
            else:
                key = 'columns' if ref['kind'] == 'porch_post' else 'fireplaces'
                b['porches_detail'][0][key][0]['at'][0] += 1
            old = hosts._point(before, record['host']); new = hosts.world_point(b, record['host'])
            self.assertAlmostEqual(math.dist(old, new), 1)
            hosts.follow(b, before)
            self.assertEqual(b['items'][0], record)
        before = hosts.snapshot(b); b['porches_detail'][0]['fireplaces'] = []
        hosts.follow(b, before)
        self.assertEqual(b['items'][0]['state'], 'ghost')
        with self.assertRaisesRegex(ValueError, 'The host piece is missing'):
            hosts.world_point(b, record['host'])

    def test_rotated_frames_and_split_keep_records(self):
        from services.twin_piece_frames import piece_vector
        cases = []
        for ref in [REFS[0], REFS[-1], REFS[3]]:
            b = fixture(); b['items'] = [dict(id='hung', asset='box', host=host(ref))]
            saved = copy.deepcopy(b['items'][0]); before = copy.deepcopy(b); snapshot = hosts.snapshot(b)
            old_frame = piece_frame(b, ref)
            if ref['kind'] == 'run': b['runs'][0].update(host=dict(wall='south', side='left'), at=8)
            elif ref['kind'] == 'porch_fireplace': b['porches_detail'][0]['fireplaces'][0]['at'] = [20, 22]
            else: b['porches_detail'][0]['columns'][0]['at'] = [2, 26]
            new_frame = piece_frame(b, ref)
            delta = piece_vector(dict(yaw_deg=new_frame['yaw_deg']-old_frame['yaw_deg']),
                                 [hosts.world_point(before, saved['host'])[i]-old_frame['origin'][i] for i in range(3)])
            expected = [new_frame['origin'][i]+delta[i] for i in range(3)]
            self.assertEqual(hosts.follow(b, snapshot), [])
            self.assertEqual(b['items'][0], saved)
            for a, v in zip(hosts.world_point(b, saved['host']), expected): self.assertAlmostEqual(a, v)
            cases.append(dict(building=bridge.flatten(dict(buildings=[b], site={}))['buildings'][0], host=saved['host'], expected=expected))
        self.assertEqual(run(r'''
const {hostPoint}=await import(file('static/twin/twin_hosts.js'));
for(const c of config.cases)hostPoint(c.building,c.host).forEach((v,i)=>assert.ok(Math.abs(v-c.expected[i])<1e-6));
''', dict(cases=cases)), 0)
        b = fixture(); b['items'] = [dict(id='hung', host=host(REFS[0]))]
        before = hosts.snapshot(b); saved = copy.deepcopy(b['items'][0]); point = hosts.world_point(b, saved['host'])
        b['joints'].append(dict(id='split', at=[10, 8], level='ground'))
        w = next(w for w in b['walls'] if w['id'] == 'middle'); w['joints'] = ['j4', 'split']
        b['walls'].append(dict(w, id='middle~1', joints=['split', 'j5']))
        hosts.follow(b, before)
        self.assertEqual(b['items'][0], saved)
        for a, v in zip(hosts.world_point(b, saved['host']), point): self.assertAlmostEqual(a, v)


if __name__ == '__main__':
    unittest.main()
