"""Yard piece hosts on invented site records; executable Python/Node mirrors."""
import copy
import json
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.pop('HA_BASE_URL', None)
os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='chauffeur_yard_hosts_')
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from services import twin_model, twin_model_hosts as hosts, twin_model_ops as ops
from services.twin_piece_frames import piece_frame, cascade_piece_items
from twin_live_node_rig import run
from test_twin_room_fireplaces_contract import building


def fixture():
    house=building();house['position']=[-100,-100]
    return dict(schema=3, units='ft', buildings=[house], site=dict(
        hardscape=[dict(id='hardscape:0', polygon=[[0,0],[10,0],[10,10],[0,10]]),
                   dict(id='hardscape:path',kind='path',points=[[0,32],[10,32],[15,35]],width=3)],
        terraces=[dict(id='pad:0', polygon=[[20,0],[30,0],[30,10],[20,10]], height=2,
                       blend=0, edges=[dict(edge='sharp', wall=dict(material='stone')), *[dict(edge='slope') for _ in range(3)]])],
        fence=[dict(id='fence:0', type='panel', height=6, polyline=[[0,20],[8,20],[8,28],[16,28]])],
        pool=dict(id='pool:0', polygon=[[40,0],[50,0],[50,10],[40,10]], features=[
            dict(id='spa:0', kind='spa', polygon=[[42,2],[46,2],[46,6],[42,6]], raise_in=12)]),
        fire_pit=[dict(id='fire_pit:0', at=[20,20], radius=2, shape='round')],
        fireplaces=[dict(id='yard_fire:0', at=[30,20], rotation=30)], furniture=[], devices=[]))


REFS = [dict(kind=k, id=i, site=True, **extra) for k,i,extra in [
    ('pad','hardscape:0',{}), ('pad','pad:0',{}), ('retaining_wall','pad:0',dict(segment=0)),
    ('fence','fence:0',dict(segment=0)), ('pool','pool:0',{}), ('spa','spa:0',{}),
    ('fire_pit','fire_pit:0',{}), ('yard_fireplace','yard_fire:0',{}), ('pad','hardscape:path',dict(segment=1))]]


def host(ref):
    return dict(piece=copy.deepcopy(ref), at=[1,.1,1], normal=[0,1,0])


class YardPieceHosts(unittest.TestCase):
    def test_frames_world_points_and_normals_match_js(self):
        p=fixture(); cases=[]
        for ref in REFS:
            f=piece_frame(p,ref); self.assertIsNotNone(f,ref)
            cases.append(dict(ref=ref, frame=f, host=host(ref), point=hosts.world_point(p,host(ref),.12)))
        self.assertEqual(run(r'''
const {pieceFrame}=await import(file('static/twin/piece_frames.js'));
const {hostPoint}=await import(file('static/twin/twin_hosts.js'));
const {hostSurfaceNormal}=await import(file('static/twin/model_anchors.js'));
for(const c of config.cases){const f=pieceFrame(config.plan,c.ref);assert.ok(f,c.ref.kind);
 f.origin.forEach((v,i)=>assert.ok(Math.abs(v-c.frame.origin[i])<1e-6));
 assert.ok(Math.abs(f.yaw_deg-c.frame.yaw_deg)<1e-6);
 hostPoint(config.plan,c.host,.12).forEach((v,i)=>assert.ok(Math.abs(v-c.point[i])<1e-6));
 assert.ok(Math.abs(Math.hypot(...hostSurfaceNormal(config.plan,c.host))-1)<1e-6);}
''',dict(plan=p,cases=cases)),0)

    def test_validation_and_scope(self):
        p=fixture()
        for ref in REFS: self.assertIsNone(twin_model._host_error(host(ref),p),ref)
        for ref in [dict(REFS[0],kind='unknown'),dict(REFS[0],id='missing'),
                    dict(REFS[3],segment=-1),dict(REFS[3],segment=8),dict(REFS[3],segment=True)]:
            self.assertIsNotNone(twin_model._host_error(host(ref),p))
        p['site']['fence'][0]['state']='ghost'
        self.assertIsNotNone(twin_model._host_error(host(REFS[3]),p))
        self.assertIn('site',twin_model._host_error(host(REFS[0]),dict(id='house')))
        self.assertIsNotNone(twin_model._host_error(host(dict(kind='chimney',id='x')),p))
        h=host(REFS[0]); h['normal']=[0,2,0]
        self.assertIsNotNone(twin_model._host_error(h,p))
        h['normal']=[0,1,0]; h['at'][0]=float('nan')
        self.assertIsNotNone(twin_model._host_error(h,p))

    def test_follow_keeps_records_and_adjacent_segments(self):
        p=fixture(); items=[dict(id=str(i),host=host(dict(REFS[3],segment=i))) for i in range(3)]
        saved=copy.deepcopy(items); points=[hosts.world_point(p,i['host']) for i in items]
        p['site']['fence'][0]['polyline'][1]=[9,21]
        self.assertNotEqual(points[0],hosts.world_point(p,items[0]['host']))
        self.assertNotEqual(points[1],hosts.world_point(p,items[1]['host']))
        self.assertEqual(points[2],hosts.world_point(p,items[2]['host']))
        self.assertEqual(items,saved)

    def test_each_structure_follows_rigid_edits_without_record_changes(self):
        from services.twin_piece_frames import site_piece_record, piece_vector
        cases=[]
        for ref in REFS:
            p=fixture();h=host(ref);item=dict(id='hung',host=h)
            p['site']['furniture']=[item];saved=copy.deepcopy(item)
            old=hosts.world_point(p,h);q=copy.deepcopy(p);record=site_piece_record(q,ref)
            turn=dict(yaw_deg=37)
            def moved(at):
                v=piece_vector(turn,[*at,0]);return [v[0]+3,v[1]+4]
            for key in ('polygon','polyline','points'):
                if key in record: record[key]=[moved(at) for at in record[key]]
            if 'at' in record:record['at']=moved(record['at'])
            record['rotation']=record.get('rotation',0)+37
            expected=piece_vector(turn,old);expected[0]+=3;expected[1]+=4
            actual=hosts.world_point(q,h)
            for a,b in zip(actual,expected):self.assertAlmostEqual(a,b,places=6)
            self.assertEqual(q['site']['furniture'][0],saved)
            cases.append(dict(plan=q,host=h,point=actual))
        self.assertEqual(run(r'''
const {hostPoint}=await import(file('static/twin/twin_hosts.js'));
for(const c of config.cases)hostPoint(c.plan,c.host).forEach((v,i)=>assert.ok(Math.abs(v-c.point[i])<1e-6));
''',dict(cases=cases)),0)

    def test_cascade_both_mirrors_and_ghost_retention(self):
        p=fixture()
        for ref in REFS:
            before=copy.deepcopy(p); before['site']['furniture']=[dict(id='hung',host=host(ref))]
            before['site']['devices']=[dict(id='device:test',device='test',host=host(ref))]
            after=copy.deepcopy(before)
            from services.twin_piece_frames import site_piece_record
            record=site_piece_record(after,ref)
            record['state']='ghost'; cascade_piece_items(before,after)
            self.assertEqual(len(after['site']['furniture']),1)
            for key in ('hardscape','terraces','fence','fire_pit','fireplaces'):
                after['site'][key]=[r for r in after['site'][key] if r is not record]
            if record is after['site']['pool']: after['site']['pool']=None
            elif record in (after['site']['pool'] or {}).get('features',[]): after['site']['pool']['features'].remove(record)
            js=copy.deepcopy(after); cascade_piece_items(before,after)
            self.assertEqual(after['site']['furniture'],[],ref); self.assertEqual(after['site']['devices'],[],ref)
            self.assertEqual(run(r'''
const {cascadePieceItems}=await import(file('static/twin/piece_frames.js'));
cascadePieceItems(config.before,config.after);assert.deepEqual(config.after.site.furniture,[]);assert.deepEqual(config.after.site.devices,[]);
''',dict(before=before,after=js)),0)

    def test_bake_marker_is_conditional(self):
        p=fixture()
        self.assertEqual(run(r'''
const {keyInputs}=await import(file('static/twin/bake/key_inputs.js'));
const stamp=()=>keyInputs({plan:config.plan}).generator;
assert.ok(!stamp().includes('+yard-piece-host-1'));
config.plan.site.furniture=[{id:'hung',asset:'box',host:config.host}];
assert.ok(stamp().includes('+yard-piece-host-1'));
config.plan.site.furniture[0].state='ghost';assert.ok(!stamp().includes('+yard-piece-host-1'));
''',dict(plan=p,host=host(REFS[0]))),0)

    def test_operations_hang_follow_delete_and_undo(self):
        from services.twin_piece_frames import resolve_piece_host
        from services import twin_fixtures
        p=twin_model.normalize(fixture())[0]
        for ref in [REFS[0],REFS[3],REFS[7]]:
            h=resolve_piece_host(p,dict(piece=ref,face='top') if ref['kind']=='pad' else dict(piece=ref,face='front',z=1))
            q,_=ops.apply(p,dict(op='add_site_item',list='furniture',id='furniture:lamp',asset='house_sconce',host=h))
            self.assertEqual(q['site']['furniture'][0]['host'],h)
            q,_=ops.apply(q,dict(op='place_device',device='invented_sensor',host=h))
            q,_=ops.apply(q,dict(op='add_light_fixture',entity_id='light.invented',fixture=dict(id='fixture:00000000-0000-4000-8000-000000000073',shape='point',host=h)))
            self.assertIsNotNone(twin_fixtures.piece_fixture_point(q,q['light_fixtures']['light.invented'][0]['anchor']))
            old=copy.deepcopy(q); saved=copy.deepcopy(q['site']['furniture'][0]); point=hosts.world_point(q,h)
            name={'pad':'hardscape','fence':'fence','yard_fireplace':'fireplaces'}[ref['kind']]
            q,_=ops.apply(q,dict(op='move_site_item',list=name,id=ref['id'],by=[2,3]))
            self.assertEqual(q['site']['furniture'][0],dict(saved,at=hosts.world_point(q,h)[:2]))
            saved=copy.deepcopy(q['site']['furniture'][0])
            self.assertAlmostEqual(math.dist(hosts.world_point(q,h),[point[0]+2,point[1]+3,point[2]]),0)
            for delete in [dict(op='delete_site_item',list=name,id=ref['id']),dict(op='delete',id=ref['id'])]:
                after,_=ops.apply(q,delete)
                self.assertEqual(after['site']['furniture'],[])
                self.assertEqual(after['site']['devices'],[])
                self.assertEqual(after['light_fixtures'].get('light.invented',[]),[])
                self.assertEqual(q['site']['furniture'][0],saved,'undo input includes structure and children')
            self.assertEqual(run(r'''
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {pieceFixturePoint}=await import(file('static/twin/piece_fixture_hosts.js'));
const {hostPoint}=await import(file('static/twin/twin_hosts.js'));
const {markerLotPoint}=await import(file('static/twin/live/marker_position.js'));
const fixture=config.plan.light_fixtures['light.invented'][0];
const point=pieceFixturePoint(config.plan,fixture.anchor);
point.at.forEach((v,i)=>assert.ok(Math.abs(v-fixture.at[i])<1e-6));
const device=config.plan.site.devices[0],at=markerLotPoint(config.plan,{yard:true,device_id:device.device,at:[0,0,0]});
assert.deepEqual(at,hostPoint(config.plan,device.host,device.offset || 0));
for(const op of config.ops){const r=applyLocal(config.plan,op);assert.ok(r,JSON.stringify(op));assert.deepEqual(r.plan.site.furniture,[]);assert.deepEqual(r.plan.site.devices,[]);assert.deepEqual(r.plan.light_fixtures['light.invented'],[]);}
''',dict(plan=q,ops=[dict(op='delete_site_item',list=name,id=ref['id']),dict(op='delete',id=ref['id'])])),0)

    def test_demo_has_three_live_yard_hosts(self):
        from tools.demo_seed import yard_piece_hosts_demo_model
        p=yard_piece_hosts_demo_model()
        items=[i for i in p['site']['furniture'] if (i.get('host') or {}).get('piece',{}).get('site') is True]
        self.assertEqual(len(items),3)
        for i in items:self.assertIsNone(twin_model._host_error(i['host'],p))

    def test_delete_is_one_history_step_for_all_dependents(self):
        from test_twin_house_save_stable import MemoryHouse, TestClient, main
        from test_twin_model_ops_more import _people
        from services import twin_store
        p=twin_model.normalize(fixture())[0]; h=host(REFS[3])
        p,_=ops.apply(p,dict(op='add_site_item',list='furniture',asset='house_sconce',host=h))
        p,_=ops.apply(p,dict(op='place_device',device='invented_sensor',host=h))
        p,_=ops.apply(p,dict(op='add_light_fixture',entity_id='light.invented',fixture=dict(shape='point',host=h)))
        with MemoryHouse(p,persist=True):
            prior=twin_store.current_id(); saved=copy.deepcopy(twin_store.current_model())
            response=TestClient(main.app).post('/api/house/editor/op',headers=_people()['parent'],
                json=dict(op=dict(op='delete_site_item',list='fence',id='fence:0')))
            self.assertEqual(response.status_code,200,response.text)
            now=twin_store.current_model()
            self.assertEqual(now['site']['furniture'],[]);self.assertEqual(now['site']['devices'],[])
            self.assertFalse(now.get('light_fixtures'))
            twin_store.revert(prior)
            self.assertEqual(twin_store.current_model(),saved)

    def test_retaining_wall_cap_reseats_then_reports_a_miss(self):
        from twin_editor_dom import run_node
        from test_twin_yard_reuse_js import PREFIX
        from services.twin_piece_frames import resolve_piece_host
        p=fixture();p['site']={'terraces':p['site']['terraces']}
        h=resolve_piece_host(p,dict(piece=REFS[2],face='top'))
        front=resolve_piece_host(p,dict(piece=REFS[2],face='front'))
        self.assertEqual(front['normal'],[0,-1,0])
        self.assertAlmostEqual(front['at'][1],-.04)
        p['site']['furniture']=[dict(id='cap-lamp',name='Cap lamp',asset='unavailable',at=[25,0],host=h)]
        code,output=run_node(PREFIX+r'''
const {buildYard}=await import(file('static/twin/twin_yard.js'));
const {yardSeat}=await import(file('static/twin/piece_host_reseat.js'));
const {pieceHostChecks}=await import(file('static/twin/piece_host_checks.js'));
const {disposeObject}=await import(file('static/twin/twin_library.js'));
const plan=input.plan,h=plan.site.furniture[0].host,saved=structuredClone(plan.site.furniture[0]);
const build=p=>buildYard(p,{materials:{},manifest:{}},'low',{stage:{centre:[25,0,0],radius:5,neighbourhood:false}});
let a=(await build(plan)).group;assert.equal(pieceHostChecks(plan).length,0);
const next=structuredClone(plan);next.site.terraces[0].edges[0].wall.above_in=3;
let b=(await build(next)).group;
assert.ok(Math.abs(yardSeat(next,h.piece,h.at,h.normal).point[2]-2.25)<1e-5);
const miss=structuredClone(next);miss.site.terraces[0].polygon[1][0]=24;miss.site.terraces[0].polygon[2][0]=24;
let c=(await build(miss)).group;
assert.deepEqual(pieceHostChecks(miss).map(c=>c.text),['Cap lamp is off its surface']);
assert.deepEqual(next.site.furniture[0],saved);assert.deepEqual(miss.site.furniture[0],saved);
for(const g of [a,b,c])disposeObject(g);
''',dict(root=Path(__file__).resolve().parents[1].as_posix(),plan=p),timeout=45)
        self.assertEqual(code,0,output)

    def test_fence_point_removal_cascades_one_segment(self):
        p=fixture();p['site']['furniture']=[dict(id=str(i),host=host(dict(REFS[3],segment=i))) for i in range(3)]
        q=copy.deepcopy(p);q['site']['fence'][0]['polyline'].pop(1)
        js=copy.deepcopy(q);cascade_piece_items(p,q)
        self.assertEqual([i['id'] for i in q['site']['furniture']],['1','2'])
        self.assertEqual([i['host']['piece']['segment'] for i in q['site']['furniture']],[0,1])
        self.assertEqual(run(r'''
const {cascadePieceItems}=await import(file('static/twin/piece_frames.js'));
// Reframing uses trig in both runtimes; compare at the established mirror precision.
const stable=v=>JSON.parse(JSON.stringify(v,(_,x)=>typeof x==='number'?Math.round(x*1e8)/1e8:x));
cascadePieceItems(config.before,config.after);assert.deepEqual(stable(config.after),stable(config.expected));
''',dict(before=p,after=js,expected=q)),0)

    def test_each_kind_delete_entry_points(self):
        cases=[]
        for ref in REFS:
            p=twin_model.normalize(fixture())[0]
            p,_=ops.apply(p,dict(op='add_site_item',list='furniture',asset='house_sconce',host=host(ref)))
            name={'pad':'terraces' if ref['id']=='pad:0' else 'hardscape','retaining_wall':'terraces',
                  'fence':'fence','pool':'pool','fire_pit':'fire_pit','yard_fireplace':'fireplaces'}.get(ref['kind'])
            specific=dict(op='delete_pool_feature',id=ref['id']) if ref['kind']=='spa' else dict(op='delete_site_item',list=name,id=ref['id'])
            for operation in [specific,dict(op='delete',id=ref['id'])]:
                after,_=ops.apply(p,operation)
                self.assertEqual(after['site']['furniture'],[],operation)
                cases.append(dict(plan=p,op=operation))
        self.assertEqual(run(r'''
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
for(const c of config.cases){const r=applyLocal(c.plan,c.op);assert.ok(r,JSON.stringify(c.op));assert.deepEqual(r.plan.site.furniture,[]);}
''',dict(cases=cases)),0)

    def test_render_mesh_reseat_picker_clipboard_and_reuse(self):
        from twin_editor_dom import run_node
        import subprocess
        from test_twin_yard_reuse_js import PREFIX
        from services.twin_model_bridge import flatten
        p=flatten(twin_model.normalize(fixture())[0])
        p['site']['lot']=[[-5,-5],[55,-5],[55,35],[-5,35]]
        p['site']['furniture']=[dict(id='furniture:hung',asset='box',name='Patio lamp',at=[10,5],
            host=dict(piece=REFS[0],at=[10,5,.15],normal=[1,0,0]))]
        kit=json.loads((Path(__file__).resolve().parents[1]/'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'));kit['manifest']={}
        def run_checked(*args,**kwargs):
            try:return run_node(*args,**kwargs)
            except subprocess.TimeoutExpired as exc:
                print((exc.stdout or b'').decode('utf-8',errors='replace') if isinstance(exc.stdout,bytes) else exc.stdout)
                raise
        code,output=run_checked(PREFIX+r'''
const THREE=await import('three');
const {buildYard}=await import(file('static/twin/twin_yard.js'));
const {pieceHostChecks}=await import(file('static/twin/piece_host_checks.js'));
const {yardSeat}=await import(file('static/twin/piece_host_reseat.js'));
const {sitePieceSurfaceAt,itemOperation}=await import(file('static/twin/editor/library.js'));
const {createClipboard}=await import(file('static/twin/editor/clipboard.js'));
const {createSelection}=await import(file('static/twin/editor/selection.js'));
const {transformOperation}=await import(file('static/twin/editor/transform_caps.js'));
const {disposeObject}=await import(file('static/twin/twin_library.js'));
const {GLTFLoader}=await import('three/addons/loaders/GLTFLoader.js');
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {fingerprintScene}=await import(file('static/twin/scene_parity.js'));
// Grass blades and plants are covered by their own parity corpus; compare all structural and furniture geometry here.
const signature=root=>fingerprintScene(root,{skip:o=>['grass','plants'].includes(o.userData.yardPart)});
GLTFLoader.prototype.loadAsync=async()=>({scene:new THREE.Group().add(new THREE.Mesh(new THREE.BoxGeometry(.3,.6,.1),new THREE.MeshStandardMaterial()))});
input.kit.manifest.box={model:'model.gltf',files:{'model.gltf':true}};
window.location={href:'http://test/house/twin'};
globalThis.fetch=async()=>new Response('{}',{status:404});
for(const tier of ['low','high']){
 const plan=structuredClone(input.plan),item=plan.site.furniture[0],saved=structuredClone(item),h=item.host;
 const opts={stage:{centre:[25,0,-15],radius:45,neighbourhood:false}};
 const root=(await buildYard(plan,input.kit,tier,opts)).group;
 const drawn=[];root.traverse(o=>{if(o.isMesh&&(o.userData.pieceId===item.id||(o.userData.snapRanges || []).some(r=>r.pieceId===item.id)))drawn.push(o);});
 assert.ok(drawn.length,'hosted furniture has real render geometry');
 assert.equal(pieceHostChecks(plan).length,0);
 assert.ok(yardSeat(plan,h.piece,h.at,h.normal).hit);
 root.scale.setScalar(.3048);root.updateMatrixWorld(true);
 const ray=new THREE.Ray(new THREE.Vector3(12*.3048,.15*.3048,-5*.3048),new THREE.Vector3(-1,0,0));
 const picked=sitePieceSurfaceAt(plan,{kind:'hardscape',id:'hardscape:0'},ray,root);assert.ok(picked);
 const op=itemOperation(picked,{id:'box',kind:'furniture'});assert.equal(op.list,'furniture');assert.equal(op.host.piece.site,true);
 const proxy=new THREE.Mesh(new THREE.BoxGeometry(100,100,100),new THREE.MeshBasicMaterial());proxy.layers.set(31);Object.assign(proxy.userData,{kind:'hardscape',pieceId:'hardscape:0'});root.add(proxy);
 assert.ok(sitePieceSurfaceAt(plan,{kind:'hardscape',id:'hardscape:0'},ray,root).point[0]<10.001,'proxy cannot replace render hit');root.remove(proxy);
 const batches=[],selection=createSelection();selection.set([{kind:'furniture',pieceId:item.id}]);
 const clipboard=createClipboard({getPlan:()=>plan,selection,applyBatch:async ops=>batches.push(ops)});
 assert.ok(clipboard.copy().ok);assert.ok((await clipboard.duplicate(selection.members())).ok);
 assert.deepEqual(batches.at(-1)[0].host.piece,h.piece);
 const slide=transformOperation(plan,{kind:'furniture',pieceId:item.id},{move:[0,1,0]});assert.equal(slide.op,'move_site_item');assert.equal(slide.host.at[1],6);
 for(const op of [slide,{op:'move_site_item',list:'fence',id:'fence:0',by:[2,1]},
     {op:'update_site_shape',list:'fireplaces',id:'yard_fire:0',rotation:57}]){
   const edited=applyLocal(plan,op);assert.ok(edited);
   const base=(await buildYard(structuredClone(plan),input.kit,tier,opts)).group;
   const warm=(await buildYard(edited.plan,input.kit,tier,{...opts,previous:base})).group;warm.userData.adoptParts();
   const cold=(await buildYard(structuredClone(edited.plan),input.kit,tier,opts)).group;
   assert.deepEqual(signature(warm),signature(cold),'yard edit with hung items matches cold geometry '+JSON.stringify(op));
   disposeObject(base,{keepMaterials:new Set(warm.userData.materials.values())});disposeObject(warm);disposeObject(cold);
 }
 const grow=structuredClone(plan);grow.site.hardscape[0].polygon[1][0]=10.25;grow.site.hardscape[0].polygon[2][0]=10.25;
 const next=(await buildYard(grow,input.kit,tier,{...opts,previous:root})).group;next.userData.adoptParts();
 assert.ok(Math.abs(yardSeat(grow,h.piece,h.at,h.normal).point[0]-10.25)<1e-5,'render face grows outwards');
 assert.deepEqual(grow.site.furniture[0],saved,'reseating never rewrites items');
 const shrink=structuredClone(grow);shrink.site.hardscape[0].polygon[1][0]=4;shrink.site.hardscape[0].polygon[2][0]=4;
 const miss=(await buildYard(shrink,input.kit,tier,{...opts,previous:next})).group;miss.userData.adoptParts();
 assert.deepEqual(pieceHostChecks(shrink).map(c=>c.text),['Patio lamp is off its surface']);
 for(const r of [root,next,miss])disposeObject(r);
}
''',dict(root=Path(__file__).resolve().parents[1].as_posix(),plan=p,kit=kit),timeout=240)
        self.assertEqual(code,0,output)



    def test_derived_at_and_free_rehost_roundtrip(self):
        p=twin_model.normalize(fixture())[0]
        h=host(REFS[3]);h['normal']=[0,0,1]
        p,_=ops.apply(p,dict(op='add_site_item',list='furniture',id='furniture:bench',asset='box',host=h))
        p,_=ops.apply(p,dict(op='place_device',device='invented_sensor',host=h))
        operations=[dict(op='move_site_item',list='fence',id='fence:0',by=[5,0]),
                    dict(op='move_site_item',list='furniture',id='furniture:bench',by=[1,0])]
        initial=copy.deepcopy(p);expected=[]
        for operation in operations:
            previous=hosts.world_point(p,p['site']['furniture'][0]['host'])
            p,_=ops.apply(p,operation)
            item=p['site']['furniture'][0]
            self.assertAlmostEqual(hosts.world_point(p,item['host'])[0]-previous[0],5 if operation['list']=='fence' else 1)
            for item in p['site']['furniture']+p['site']['devices']:
                self.assertEqual(item['at'],hosts.world_point(p,item['host'])[:2])
            expected.append(copy.deepcopy(p['site']))
        self.assertEqual(run(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const stable=v=>JSON.parse(JSON.stringify(v,(_,x)=>typeof x==='number'?Math.round(x*1e8)/1e8:x));
let p=config.plan;
for(let i=0;i<config.ops.length;i++){p=applyLocal(p,config.ops[i]).plan;assert.deepEqual(stable(p.site.furniture),stable(config.expected[i].furniture));assert.deepEqual(stable(p.site.devices),stable(config.expected[i].devices));}
""",dict(plan=initial,ops=operations,expected=expected)),0)
        free=twin_model.normalize(fixture())[0]
        free,_=ops.apply(free,dict(op='add_site_item',list='furniture',id='furniture:bench',asset='box',at=[12,12]))
        initial=copy.deepcopy(free)
        operations=[dict(op='move_site_item',list='furniture',id='furniture:bench',host=host(REFS[0])),
                    dict(op='move_site_item',list='furniture',id='furniture:bench',host=None,at=[15,15]),
                    dict(op='delete_site_item',list='hardscape',id='hardscape:0')]
        for operation in operations:free,_=ops.apply(free,operation)
        self.assertEqual(len(free['site']['furniture']),1)
        self.assertNotIn('host',free['site']['furniture'][0]);self.assertEqual(free['site']['furniture'][0]['at'],[15,15])
        self.assertEqual(run(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
let p=config.plan;for(const op of config.ops)p=applyLocal(p,op).plan;
assert.deepEqual(p.site.furniture,config.expected);
""",dict(plan=initial,ops=operations,expected=free['site']['furniture'])),0)

    def test_segment_edits_all_kinds_and_vertices(self):
        from services.twin_piece_frames import piece_vector
        cases=[]
        for kind,collection,field,closed in [('fence','fence','polyline',False),('pad','hardscape','points',False),('retaining_wall','terraces','polygon',True)]:
            for edit in ('insert','remove'):
                for vertex in (0,2):
                    with self.subTest(kind=kind,edit=edit,vertex=vertex):
                        p=fixture();points=[[0,0],[8,0],[16,0],[24,0],[24,8]]
                        record=dict(id='segments',**{field:points})
                        if kind=='pad':record.update(kind='path',width=3)
                        if closed:record.update(height=2,edges=[dict(edge='sharp',wall=dict(material='stone')) for _ in points])
                        p['site'][collection]=[record]
                        count=len(points) if closed else len(points)-1
                        ref=dict(kind=kind,id='segments',site=True)
                        p['site']['furniture']=[dict(id=str(i),host=dict(piece=dict(ref,segment=i),at=[6,0,1],normal=[0,0,1])) for i in range(count)]
                        # A second item on the first half of the middle split.
                        p['site']['devices']=[dict(id='first-half',host=dict(piece=dict(ref,segment=1),at=[1,0,1],normal=[0,0,1]))]
                        p['light_fixtures']={'light.invented':[dict(id=str(i),anchor=dict(host=dict(kind='piece',piece_kind=kind,id='segments',site=True,segment=i),local=[6,0,1],normal=[0,0,1])) for i in range(count)]}
                        q=copy.deepcopy(p);new=q['site'][collection][0]
                        if edit=='insert':
                            point=[-4,0] if vertex==0 else [12,0]
                            new[field].insert(vertex,point)
                            if closed:new['edges'].insert(vertex,dict(edge='sharp',wall=dict(material='stone')))
                        else:
                            new[field].pop(vertex)
                            if closed:new['edges'].pop(vertex)  # terrain_tools removes the outgoing edge record
                        js=copy.deepcopy(q);cascade_piece_items(p,q)
                        items=q['site']['furniture']
                        if edit=='remove':
                            removed=vertex if closed else max(0,vertex-1)
                            self.assertEqual([i['id'] for i in items],[str(i) for i in range(count) if i!=removed])
                            self.assertEqual([i['host']['piece']['segment'] for i in items],list(range(count-1)))
                            self.assertEqual([f['id'] for f in q['light_fixtures']['light.invented']],[i['id'] for i in items])
                            for item in items:
                                prior=next(i for i in p['site']['furniture'] if i['id']==item['id'])
                                world=hosts.world_point(p,prior['host']);frame=piece_frame(q,item['host']['piece'])
                                if piece_frame(p,prior['host']['piece'])['yaw_deg']==frame['yaw_deg']:
                                    self.assertAlmostEqual(math.dist(world,hosts.world_point(q,item['host'])),0)
                                else:
                                    segment=item['host']['piece']['segment'];points=new[field]
                                    along=piece_vector(dict(yaw_deg=-frame['yaw_deg']),[world[i]-frame['origin'][i] for i in range(3)])[0]
                                    expected=max(0,min(math.dist(points[segment],points[(segment+1)%len(points)]),along))
                                    self.assertAlmostEqual(item['host']['at'][0],expected)
                                    self.assertEqual(item['host']['at'][1:],prior['host']['at'][1:])
                                    self.assertEqual(item['host']['normal'],prior['host']['normal'])
                        elif vertex==2:
                            self.assertEqual([i['host']['piece']['segment'] for i in items],list(range(0,1))+[2]+list(range(3,count+1)))
                            self.assertAlmostEqual(items[1]['host']['at'][0],2)
                            self.assertEqual(q['site']['devices'][0]['host']['piece']['segment'],1)
                            self.assertEqual(q['site']['devices'][0]['host']['at'],[1,0,1])
                        else:
                            self.assertEqual([i['host']['piece']['segment'] for i in items][:count-1],list(range(1,count)))
                        cases.append(dict(before=p,after=js,expected=q))
        self.assertEqual(run(r"""
const {cascadePieceItems}=await import(file('static/twin/piece_frames.js'));
const stable=v=>JSON.parse(JSON.stringify(v,(_,x)=>typeof x==='number'?Math.round(x*1e8)/1e8:x));
for(const c of config.cases){cascadePieceItems(c.before,c.after);assert.deepEqual(stable(c.after),stable(c.expected));}
""",dict(cases=cases)),0)

    def test_topology_projects_along_and_keeps_face_coordinates(self):
        from services.twin_piece_frames import piece_vector
        cases=[]
        for kind,collection,field in [('fence','fence','polyline'),('pad','hardscape','points')]:
            for edit in ('split','merge','merge-turn','tie'):
                p=fixture();points=[[0,0],[8,0],[16,0],[24,0]]
                if edit=='merge-turn':points[1]=[8,4]
                p['site'][collection]=[dict(id='segments',kind='path',width=3,**{field:points})]
                ref=dict(kind=kind,id='segments',site=True,segment=1)
                h=dict(piece=ref,at=[6 if edit=='split' else 4 if edit=='tie' else 2,0,1],normal=[0,.6,.8])
                p['site']['furniture']=[dict(id='lamp',host=h)]
                p['site']['devices']=[dict(id='sensor',host=copy.deepcopy(h))]
                p['light_fixtures']={'light.invented':[dict(id='fixture',anchor=dict(host=dict(kind='piece',piece_kind=kind,id='segments',site=True,segment=1),local=h['at'][:],normal=h['normal'][:],facing=[1,0,0]))]}
                q=copy.deepcopy(p)
                if edit in ('split','tie'):q['site'][collection][0][field].insert(2,[12,.04 if edit=='split' else 0])
                else:q['site'][collection][0][field].pop(1)
                target=2 if edit=='split' else 1 if edit=='tie' else 0
                world=hosts.world_point(p,h);frame=piece_frame(q,dict(ref,segment=target))
                local=piece_vector(dict(yaw_deg=-frame['yaw_deg']),[world[i]-frame['origin'][i] for i in range(3)])
                a,b=q['site'][collection][0][field][target:target+2]
                expected=[max(0,min(math.dist(a,b),local[0])),*h['at'][1:]]
                case=dict(before=p,after=copy.deepcopy(q),target=target,at=expected,normal=h['normal'],facing=[1,0,0])
                cases.append(case);cascade_piece_items(p,q)
                with self.subTest(kind=kind,edit=edit):
                    for item in q['site']['furniture']+q['site']['devices']:
                        self.assertEqual(item['host']['piece']['segment'],target)
                        self.assertAlmostEqual(math.dist(item['host']['at'],expected),0)
                        self.assertEqual(item['host']['normal'],h['normal'])
                        if edit in ('merge','tie'):
                            self.assertAlmostEqual(math.dist(hosts.world_point(q,item['host']),world),0)
                        if edit=='merge-turn':self.assertAlmostEqual(hosts.world_point(q,item['host'])[1],0)
                    if edit=='split':self.assertTrue(0<=q['site']['furniture'][0]['host']['at'][0]<=math.hypot(4,.04))
                    anchor=q['light_fixtures']['light.invented'][0]['anchor']
                    self.assertEqual(anchor['host']['segment'],target)
                    self.assertAlmostEqual(math.dist(anchor['local'],expected),0)
                    for name in ('normal','facing'):
                        self.assertEqual(anchor[name],case[name])
        self.assertEqual(run(r"""
const {cascadePieceItems}=await import(file('static/twin/piece_frames.js'));
const near=(a,b)=>a.forEach((v,i)=>assert.ok(Math.abs(v-b[i])<1e-7));
for(const c of config.cases){cascadePieceItems(c.before,c.after);
 for(const item of [...c.after.site.furniture,...c.after.site.devices]){
  const h=item.host;assert.equal(h.piece.segment,c.target);near(h.at,c.at);assert.deepEqual(h.normal,c.normal);
  if(c.target===2)assert.ok(h.at[0]>=0&&h.at[0]<=Math.hypot(4,.04));
 }
 const a=c.after.light_fixtures['light.invented'][0].anchor;
 assert.equal(a.host.segment,c.target);near(a.local,c.at);assert.deepEqual(a.normal,c.normal);assert.deepEqual(a.facing,c.facing);
}
""",dict(cases=cases)),0)

    def test_topology_projection_clamps_to_segment_ends(self):
        cases=[]
        for along,expected in [(-30,0),(30,16)]:
            p=fixture();p['site']['fence'][0]['polyline']=[[0,0],[8,4],[16,0],[24,0]]
            h=host(dict(REFS[3],segment=1));h['at'][0]=along
            p['site']['furniture']=[dict(id='lamp',host=h)]
            q=copy.deepcopy(p);q['site']['fence'][0]['polyline'].pop(1);original=copy.deepcopy(q)
            cascade_piece_items(p,q);actual=q['site']['furniture'][0]['host']
            self.assertEqual(actual['at'],[expected,.1,1]);self.assertEqual(actual['normal'],h['normal'])
            cases.append(dict(before=p,after=original,expected=actual))
        self.assertEqual(run(r"""
const {cascadePieceItems}=await import(file('static/twin/piece_frames.js'));
for(const c of config.cases){cascadePieceItems(c.before,c.after);assert.deepEqual(c.after.site.furniture[0].host,c.expected);}
""",dict(cases=cases)),0)

    def test_terrace_editor_removal_retains_surviving_wall(self):
        cases=[]
        for vertex,segment,target in [(2,1,1),(0,3,2)]:
            p=fixture();pad=p['site']['terraces'][0]
            pad['edges']=[dict(edge='sharp',wall=dict(material='stone')) if i in (segment,vertex) else dict(edge='slope') for i in range(4)]
            h=host(dict(REFS[2],segment=segment));p['site']['furniture']=[dict(id='lamp',host=h),dict(id='removed',host=host(dict(REFS[2],segment=vertex)))]
            q=copy.deepcopy(p);q['site']['terraces'][0]['polygon'].pop(vertex);q['site']['terraces'][0]['edges'].pop(vertex)
            cases.append(dict(before=p,after=copy.deepcopy(q),target=target,at=h['at']))
            cascade_piece_items(p,q)
            with self.subTest(vertex=vertex):
                self.assertEqual([i['id'] for i in q['site']['furniture']],['lamp'])
                self.assertEqual(q['site']['furniture'][0]['host']['piece']['segment'],target)
                self.assertEqual(q['site']['furniture'][0]['host']['at'][1:],h['at'][1:])
        self.assertEqual(run(r"""
const {cascadePieceItems}=await import(file('static/twin/piece_frames.js'));
const {hostPoint}=await import(file('static/twin/twin_hosts.js'));
for(const c of config.cases){cascadePieceItems(c.before,c.after);assert.deepEqual(c.after.site.furniture.map(i=>i.id),['lamp']);
 const h=c.after.site.furniture[0].host;assert.equal(h.piece.segment,c.target);assert.deepEqual(h.at.slice(1),c.at.slice(1));}
""",dict(cases=cases)),0)

    def test_terrace_corner_lamp_stays_inside_wall_bounds(self):
        from services.twin_piece_frames import piece_bounds
        p=twin_model.normalize(fixture())[0];pad=p['site']['terraces'][0]
        pad['edges']=[dict(edge='sharp',wall=dict(material='stone')) if i==1 else dict(edge='slope') for i in range(4)]
        h=host(dict(REFS[2],segment=1))
        p,_=ops.apply(p,dict(op='add_site_item',list='furniture',id='furniture:lamp',asset='box',host=h))
        polygon=copy.deepcopy(pad['polygon']);edges=copy.deepcopy(pad['edges']);polygon.pop(2);edges.pop(2)
        operation=dict(op='update_pad',id='pad:0',polygon=polygon,edges=edges)
        q,_=ops.apply(p,operation);actual=q['site']['furniture'][0]['host']
        lo,hi=piece_bounds(q,actual['piece'])
        self.assertTrue(lo[1]<=actual['at'][1]<=hi[1],(actual,lo,hi))
        self.assertEqual(actual['at'][1:],h['at'][1:]);self.assertEqual(actual['normal'],h['normal'])
        self.assertEqual(run(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const q=applyLocal(config.plan,config.op).plan,h=q.site.furniture[0].host,[lo,hi]=config.bounds;
assert.ok(lo[1]<=h.at[1]&&h.at[1]<=hi[1]);h.at.forEach((v,i)=>assert.ok(Math.abs(v-config.expected.at[i])<1e-7));assert.deepEqual(h.normal,config.expected.normal);
""",dict(plan=p,op=operation,expected=actual,bounds=[lo,hi])),0)

    def test_polygon_frame_edits_preserve_world_pose_both_mirrors(self):
        from services.twin_piece_frames import site_piece_record, piece_vector
        cases=[]
        for ref in [REFS[i] for i in (0,1,4,5)]:
            for edit in ('remove0','drag0','drag1','drag2','move','rotate'):
                p=fixture();h=dict(piece=copy.deepcopy(ref),at=[2,1,0],normal=[0,.6,.8])
                p['site']['furniture']=[dict(id='lamp',host=copy.deepcopy(h))]
                p['site']['devices']=[dict(id='sensor',host=copy.deepcopy(h))]
                p['light_fixtures']={'light.invented':[dict(id='fixture',anchor=dict(host=dict(kind='piece',piece_kind=ref['kind'],id=ref['id'],site=True),local=h['at'][:],normal=h['normal'][:],facing=[1,0,0]))]}
                q=copy.deepcopy(p);polygon=site_piece_record(q,ref)['polygon']
                if edit=='remove0':polygon.pop(0)
                elif edit.startswith('drag'):
                    vertex=int(edit[-1]);polygon[vertex][1]+=1 if ref['kind']=='spa' else 4
                else:
                    for point in polygon:
                        v=piece_vector(dict(yaw_deg=37 if edit=='rotate' else 0),[*point,0]);point[:]=[v[0]+3,v[1]+4]
                original=copy.deepcopy(q);cascade_piece_items(p,q)
                with self.subTest(ref=ref,edit=edit):
                    if edit in ('move','rotate','drag2'):
                        self.assertEqual(q,original)
                    else:
                        old_frame=piece_frame(p,ref);new_frame=piece_frame(q,ref)
                        for item in q['site']['furniture']+q['site']['devices']:
                            self.assertAlmostEqual(math.dist(hosts.world_point(q,item['host']),hosts.world_point(p,h)),0)
                            self.assertAlmostEqual(math.dist(piece_vector(new_frame,item['host']['normal']),piece_vector(old_frame,h['normal'])),0)
                        anchor=q['light_fixtures']['light.invented'][0]['anchor']
                        self.assertAlmostEqual(math.dist(hosts.world_point(q,dict(piece=ref,at=anchor['local'],normal=anchor['normal'])),hosts.world_point(p,h)),0)
                        for key in ('normal','facing'):
                            self.assertAlmostEqual(math.dist(piece_vector(new_frame,anchor[key]),piece_vector(old_frame,p['light_fixtures']['light.invented'][0]['anchor'][key])),0)
                cases.append(dict(before=p,after=original,expected=q))
        self.assertEqual(run(r"""
const {cascadePieceItems}=await import(file('static/twin/piece_frames.js'));
const stable=v=>JSON.parse(JSON.stringify(v,(_,x)=>typeof x==='number'?Math.round(x*1e8)/1e8:x));
for(const c of config.cases){cascadePieceItems(c.before,c.after);assert.deepEqual(stable(c.after),stable(c.expected));}
""",dict(cases=cases)),0)

    def test_polygon_frame_edits_through_operations_and_batches(self):
        from services.twin_piece_frames import site_piece_record
        cases=[]
        for ref in [REFS[i] for i in (0,1,4,5)]:
            for edit in ('remove0','drag0','drag1','batch','move','rotate'):
                p=fixture()
                if ref['kind']!='spa':p['site']['pool']['features']=[]
                p=twin_model.normalize(p)[0];h=dict(piece=copy.deepcopy(ref),at=[2,1,0],normal=[0,.6,.8])
                p,_=ops.apply(p,dict(op='add_site_item',list='furniture',id='furniture:lamp',asset='box',host=h))
                p,_=ops.apply(p,dict(op='place_device',device='invented_sensor',host=h))
                p,_=ops.apply(p,dict(op='add_light_fixture',entity_id='light.invented',fixture=dict(shape='point',host=h)))
                polygon=copy.deepcopy(site_piece_record(p,ref)['polygon'])
                def operation(points):
                    if ref==REFS[1]:return dict(op='update_pad',id=ref['id'],polygon=copy.deepcopy(points),edges=copy.deepcopy(p['site']['terraces'][0]['edges'][1:] if len(points)==3 else p['site']['terraces'][0]['edges']))
                    if ref['kind']=='spa':return dict(op='update_pool_feature',id=ref['id'],polygon=copy.deepcopy(points))
                    return dict(op='update_site_shape',list='pool' if ref['kind']=='pool' else 'hardscape',id=ref['id'],polygon=copy.deepcopy(points))
                if edit in ('remove0','batch'):polygon.pop(0)
                elif edit.startswith('drag'):polygon[int(edit[-1])][1]+=1 if ref['kind']=='spa' else 4
                else:
                    from services.twin_piece_frames import piece_vector
                    polygon=[[v[0]+.1,v[1]+.1] for point in polygon for v in [piece_vector(dict(yaw_deg=1 if edit=='rotate' else 0),[*point,0])]]
                op=operation(polygon)
                if edit=='batch':
                    polygon[1][1]+=.5;op=dict(op='batch',ops=[op,operation(polygon)])
                q,_=ops.apply(p,op)
                with self.subTest(ref=ref,edit=edit):
                    for list_name in ('furniture','devices'):
                        actual=q['site'][list_name][0]['host']
                        if edit in ('move','rotate'):self.assertEqual(actual,h)
                        else:self.assertAlmostEqual(math.dist(hosts.world_point(q,actual),hosts.world_point(p,h)),0)
                    if edit not in ('move','rotate'):
                        anchor=q['light_fixtures']['light.invented'][0]['anchor']
                        self.assertAlmostEqual(math.dist(hosts.world_point(q,dict(piece=ref,at=anchor['local'],normal=anchor['normal'])),hosts.world_point(p,h)),0)
                cases.append(dict(plan=p,op=op,expected=q))
        self.assertEqual(run(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const near=(a,b)=>a.forEach((v,i)=>assert.ok(Math.abs(v-b[i])<1e-7,`${v} != ${b[i]}`));
for(const c of config.cases){const result=applyLocal(c.plan,c.op);assert.ok(result,JSON.stringify(c.op));const q=result.plan;
 for(const list of ['furniture','devices']){near(q.site[list][0].host.at,c.expected.site[list][0].host.at);near(q.site[list][0].host.normal,c.expected.site[list][0].host.normal);}
 near(q.light_fixtures['light.invented'][0].anchor.local,c.expected.light_fixtures['light.invented'][0].anchor.local);
}
""",dict(cases=cases)),0)

    def test_cascade_words_exclude_unplaced_devices_and_scope_explicit_ids(self):
        p=twin_model.normalize(fixture())[0]
        p,_=ops.apply(p,dict(op='place_device',device='invented_sensor',host=host(REFS[3])))
        for op in [dict(op='unplace_device',device='invented_sensor'),dict(op='batch',ops=[dict(op='unplace_device',device='invented_sensor')])]:
            q,words=ops.apply(p,op);self.assertEqual(q['site']['devices'],[]);self.assertNotIn('hosted item',words)
        # A hand-authored id collision across collections must not mask a cascade.
        p['site']['furniture']=[dict(id='shared',host=host(REFS[3]))]
        p['site']['devices'][0]['id']='shared'
        q=copy.deepcopy(p);q['site']['furniture']=[];q['site']['devices']=[]
        for op in [dict(op='delete_site_item',list='furniture',id='shared'),dict(op='batch',ops=[dict(op='delete_site_item',list='furniture',id='shared'),dict(op='delete',id='fence:0')])]:
            self.assertIn('1 hosted item',ops._yard_cascade_words(p,q,'Deleted.',op))

    def test_cascade_words_exclude_explicit_deletes_and_keep_collection_identity(self):
        p=twin_model.normalize(fixture())[0]
        p,_=ops.apply(p,dict(op='add_site_item',list='furniture',id='furniture:lamp',asset='box',host=host(REFS[3])))
        for operation in [dict(op='delete_site_item',list='furniture',id='furniture:lamp'),dict(op='delete',id='furniture:lamp'),dict(op='batch',ops=[dict(op='delete',id='furniture:lamp'),dict(op='delete',id='fence:0')])]:
            with self.subTest(operation=operation):
                _,words=ops.apply(p,operation);self.assertNotIn('hosted item',words)
        q=copy.deepcopy(p);q['site']['devices']=[dict(id='furniture:lamp')];q['site']['furniture']=[]
        self.assertIn('1 hosted item',ops._yard_cascade_words(p,q,'Changed.'))
        p['site']['devices']=[dict(host=host(REFS[3]))]
        self.assertIsInstance(ops._yard_hosted_ids(p),set)

    def test_hand_edit_omits_derived_yard_at_corrections(self):
        from test_twin_house_save_stable import MemoryHouse
        from services import twin_store, twin_model_bridge
        p=twin_model.normalize(fixture())[0]
        p,_=ops.apply(p,dict(op='add_site_item',list='furniture',id='furniture:lamp',asset='box',host=host(REFS[3])))
        p,_=ops.apply(p,dict(op='place_device',device='invented_sensor',host=host(REFS[3])))
        p,_=ops.apply(p,dict(op='add_site_item',list='furniture',id='furniture:free',asset='box',at=[3,3]))
        with MemoryHouse(p,persist=True):
            start=len(twin_store.fixes())
            q,_=ops.apply(p,dict(op='move_site_item',list='fence',id='fence:0',by=[5,0]))
            q['site']['furniture'][1]['at']=[4,3]
            twin_store.save_hand_edit(twin_model_bridge.flatten(q),'Move the fence and free bench',base=twin_store.current_id())
            paths=[f['path'] for f in twin_store.fixes()[start:]]
            self.assertTrue(any(path.startswith('site.fence') for path in paths),paths)
            self.assertIn('site.furniture[id=furniture:free].at[0]',paths)
            self.assertFalse(any(path.startswith(('site.furniture[id=furniture:lamp].at','site.devices[')) for path in paths),paths)
            saved=twin_store.current_model()
            self.assertEqual(saved['site']['furniture'][0]['at'],q['site']['furniture'][0]['at'])
            # A person moving on a host still has a host-local correction.
            moved,_=ops.apply(saved,dict(op='move_site_item',list='furniture',id='furniture:lamp',by=[1,0]))
            start=len(twin_store.fixes())
            twin_store.save_hand_edit(twin_model_bridge.flatten(moved),'Slide the lamp',base=twin_store.current_id())
            self.assertTrue(any(f['path'].startswith('site.furniture[id=furniture:lamp].host.at') for f in twin_store.fixes()[start:]))

    def test_delete_preview_device_key_and_scope_refusal(self):
        p=fixture()
        with self.assertRaisesRegex(ops.Refused,'site item cannot host on a building piece'):
            ops.apply(p,dict(op='add_site_item',list='furniture',asset='box',host=dict(piece=dict(kind='chimney',id='x'),face='front')))
        self.assertEqual(run(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {keyInputs}=await import(file('static/twin/bake/key_inputs.js'));
const p=config.plan,stamp=keyInputs({plan:p}).generator;
p.site.devices=[{id:'d',host:config.host}];assert.equal(keyInputs({plan:p}).generator,stamp);
for(const list of ['yard_rooms','mow_zones','beds','planting']){
 p.site[list]=[{id:'delete-me'}];assert.equal(applyLocal(p,{op:'delete_site_item',list,id:'delete-me'}),null);
}
""",dict(plan=p,host=host(REFS[0]))),0)

    def test_wall_removal_counts_dependents_and_cable_width(self):
        from services.twin_piece_frames import piece_bounds
        p=twin_model.normalize(fixture())[0]
        p['site']['fence'][0]['type']='cable'
        lo,hi=piece_bounds(p,REFS[3]);self.assertAlmostEqual(hi[1]-lo[1],2/12)
        p,_=ops.apply(p,dict(op='add_site_item',list='furniture',asset='box',host=host(REFS[2])))
        q,words=ops.apply(p,dict(op='update_pad',id='pad:0',edges=[dict(edge='slope') for _ in range(4)]))
        self.assertEqual(q['site']['furniture'],[]);self.assertRegex(words,r'1.*(hosted|hung|attached)')


    def test_library_body_drag_pad_then_lawn(self):
        self.assertEqual(run(r"""
globalThis.previewApplyLocalCalls=0;
registerHooks({load(url,ctx,next){const loaded=next(url,ctx);if(url.endsWith('/editor/local_ops.js'))return {...loaded,source:String(loaded.source).replace('export function applyLocal(plan, operation) {','export function applyLocal(plan, operation) { globalThis.previewApplyLocalCalls++;')};return loaded;}});
const {createLibrary}=await import(file('static/twin/editor/library.js'));
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
for(const id of ['library-panel','rail-move','rail-library','piece-card','device-tools','device-options','device-note','device-cancel','device-options-note','editor-scene'])if(!document.getElementById(id)){
 const node=document.createElement('div');node.id=id;document.body.append(node);
}
document.getElementById('rail-move').setAttribute('aria-pressed','true');
const canvas=document.createElement('canvas');document.body.append(canvas);
canvas.getBoundingClientRect=()=>({left:0,top:0,width:1000,height:1000});
const scene=new THREE.Scene(),camera=new THREE.PerspectiveCamera(45,1,.001,1000);
camera.position.set(0,10,0);camera.lookAt(0,0,0);camera.updateMatrixWorld(true);
const mesh=new THREE.Mesh(new THREE.BoxGeometry(20*.3048,.3*.3048,20*.3048),new THREE.MeshBasicMaterial());
mesh.position.set(0,0,0);mesh.userData={kind:'hardscape',pieceId:'patio'};scene.add(mesh);
let plan={buildings:[],site:{hardscape:[{id:'patio',polygon:[[-10,-10],[10,-10],[10,10],[-10,10]]}],furniture:[]}},picked;
const previews=[],sent=[],signal=new AbortController();
const view={scene,camera,renderer3:{domElement:canvas},controls:new THREE.EventDispatcher(),pick:()=>picked,pickAll:()=>[],previewSelectionBox:(...args)=>previews.push(args)};
view.controls.enabled=true;
const library=createLibrary({view,kit:{},getPlan:()=>plan,tools:{selection:()=>({kind:'furniture',id:'bench'})},canEdit:()=>true,signal:signal.signal,
 op:async op=>{sent.push(op);plan=applyLocal(plan,op).plan;}});
const event=x=>({clientX:x,clientY:500,button:0,pointerId:7});
const clone=globalThis.structuredClone;
const move=x=>{let clones=0;const calls=globalThis.previewApplyLocalCalls;
 globalThis.structuredClone=(...args)=>{clones++;return clone(...args);};
 try{library.pointerMove(event(x));}finally{globalThis.structuredClone=clone;}
 assert.equal(clones,0,'pointer move does not clone');assert.equal(globalThis.previewApplyLocalCalls,calls,'pointer move does not applyLocal');};
for(const lawnFirst of [false,true]){
 plan.site.furniture=[{id:'bench',asset:'box',at:[0,0]}];sent.length=0;previews.length=0;
 assert.equal(library.pointerDown(event(500)),true);
 if(lawnFirst){picked=null;move(520);}
 picked={kind:'hardscape',id:'patio'};move(550);
 assert.ok(previews.some(p=>p[0]==='bench'),'yard hover previews selection');
 library.pointerUp(event(550));await wait(1);
 assert.equal(sent.length,1);assert.equal(sent[0].host.piece.id,'patio');
 // Pick the bench at its derived point, then drop it on ordinary ground.
 assert.equal(library.pointerDown(event(550)),true);picked=null;
 move(590);library.pointerUp(event(590));await wait(1);
 assert.equal(sent.length,2);assert.equal(sent[1].host,null);assert.ok(!plan.site.furniture[0].host);
}
plan.site.furniture=[{id:'bench',asset:'box',at:[0,0],host:{piece:{kind:'pad',id:'missing',site:true},at:[0,0,0],normal:[0,0,1]}}];
assert.equal(library.pointerDown(event(500)),true);picked=null;move(560);library.pointerUp(event(560),true);
assert.deepEqual(escaped,[]);assert.deepEqual(domErrors,[]);signal.abort();
"""),0)


    def test_host_key_is_scoped_and_seating_skips_water(self):
        from twin_editor_dom import run_node
        from test_twin_yard_reuse_js import PREFIX
        p=fixture();p['buildings']=[];p['site']['furniture']=[dict(id='bench',at=[1,20],asset='unavailable',host=host(REFS[3]))]
        code,output=run_node(PREFIX+r"""
const {yardPartKeys,yardKey,buildYard}=await import(file('static/twin/twin_yard.js'));
const {disposeObject}=await import(file('static/twin/twin_library.js'));
const p=input.plan,kit={materials:{},manifest:{}},key=p=>yardPartKeys(p,kit,'low').furniture,original=key(p);
let q=structuredClone(p);q.site.pool.depth=10;assert.equal(key(q),original,'unreferenced pool');
q=structuredClone(p);q.site.devices=[{id:'d',host:{piece:{kind:'pool',id:'pool:0',site:true},at:[1,0,0],normal:[0,0,1]}}];assert.equal(key(q),original,'devices do not feed furniture');
assert.notEqual(yardKey(q,kit,'low'),yardKey(p,kit,'low'),'device seats still invalidate the whole-yard reuse guard');
q=structuredClone(p);q.site.fence[0].polyline[3][0]+=2;assert.equal(key(q),original,'unused fence segment');
q=structuredClone(p);q.site.fence[0].polyline[1][0]+=2;assert.notEqual(key(q),original,'used segment changes');
for(const style of [{corner:'rounded'},{smooth:true}]){
 const pathPlan=structuredClone(p);pathPlan.site.hardscape=[{id:'path',kind:'path',points:[[0,0],[8,0],[16,0],[24,0],[32,0]],width:3,...style}];
 pathPlan.site.furniture[0].host.piece={kind:'pad',id:'path',site:true,segment:1};const before=key(pathPlan);
 for(const vertex of [0,3]){const next=structuredClone(pathPlan);next.site.hardscape[0].points[vertex][1]+=2;assert.notEqual(key(next),before,'path neighbour '+vertex);}
 const next=structuredClone(pathPlan);next.site.hardscape[0].points[4][1]+=2;assert.equal(key(next),before,'distant path point');
}
const stage={centre:[25,0,-15],radius:45,neighbourhood:false},start=performance.now();
const root=(await buildYard(p,kit,'low',{modelSource:true,stage})).group;
assert.ok(root.userData.hostSeatingCost);assert.equal(root.userData.hostSeatingCost.waterSimulations,0);
console.log('HOST_SEATING_COST '+JSON.stringify({...root.userData.hostSeatingCost,totalModelMs:performance.now()-start}));disposeObject(root);
const {yardSeat}=await import(file('static/twin/piece_host_reseat.js'));
for(const ref of [{kind:'pool',id:'pool:0',site:true},{kind:'retaining_wall',id:'pad:0',site:true,segment:0}]){
 const q=structuredClone(p);q.site.furniture[0].host={piece:ref,at:[2,0,.4],normal:[0,0,1]};
 const modeled=(await buildYard(q,kit,'low',{modelSource:true,stage})).group;
 assert.equal(modeled.userData.hostSeatingCost.waterSimulations,0);
 const modelSeat=yardSeat(q,ref,q.site.furniture[0].host.at,[0,0,1]);
 const drawn=(await buildYard(q,kit,'low',{stage})).group,drawnSeat=yardSeat(q,ref,q.site.furniture[0].host.at,[0,0,1]);
 assert.deepEqual(modelSeat,drawnSeat,'model-only seating matches the full yard for '+ref.kind);
 console.log('HOST_SEATING_COST '+ref.kind+' '+JSON.stringify(modeled.userData.hostSeatingCost));disposeObject(modeled);disposeObject(drawn);
}
const before=(await buildYard(p,kit,'low',{stage})).group,withDevice=structuredClone(p);
withDevice.site.devices=[{id:'device:invented',device:'invented',host:{piece:{kind:'fence',id:'fence:0',site:true,segment:0},at:[0,0,6],normal:[0,0,1]}}];
const after=(await buildYard(withDevice,kit,'low',{stage,previous:before})).group;
assert.ok(after.userData.yardReusedParts.includes('furniture'),'device seating retains furniture meshes');
assert.ok(yardSeat(withDevice,withDevice.site.devices[0].host.piece,[0,0,6],[0,0,1]),'device seat refreshed while furniture is reused');
after.userData.adoptParts();disposeObject(before,{keepMaterials:new Set(after.userData.materials.values())});disposeObject(after);


""",dict(root=Path(__file__).resolve().parents[1].as_posix(),plan=p),timeout=90)
        print(output);self.assertEqual(code,0,output)


    def test_gizmo_free_bench_patio_lawn(self):
        from twin_editor_dom import PRELUDE, run_node
        from test_twin_gizmo3d_js import DRIVER
        extra=r"""
plan=makePlan();plan.site.hardscape=[{id:'patio',polygon:[[0,0],[10,0],[10,10],[0,10]]}];
plan.site.furniture=[{id:'bench',asset:'box',at:[3,3]}];selected={kind:'furniture',id:'bench'};tool='move';setOrtho('top',[3,3,0]);
pointerSurface={kind:'piece',ref:{kind:'pad',id:'patio',site:true},local:{at:[4,4,.3],normal:[0,0,1]}};
let yardOp=await drag('gizmo_move_free',h=>[h.at[0]+1,h.at[1]+1,h.at[2]],true);
assert.equal(yardOp.host.piece.id,'patio');plan=applyLocal(plan,yardOp).plan;
pointerSurface=null;
yardOp=await drag('gizmo_move_free',h=>[h.at[0]+12,h.at[1],h.at[2]],true);
assert.equal(yardOp.host,null);plan=applyLocal(plan,yardOp).plan;
assert.equal(plan.site.furniture[0].elevation,0);assert.ok(!plan.site.furniture[0].host);
plan=applyLocal(plan,{op:'delete_site_item',list:'hardscape',id:'patio'}).plan;assert.equal(plan.site.furniture.length,1);
"""
        driver=DRIVER.replace("console.log('PASS gizmo3d",extra+"\nconsole.log('PASS gizmo3d")
        code,output=run_node(PRELUDE+driver,dict(root=Path(__file__).resolve().parents[1].as_posix()),timeout=180)
        self.assertEqual(code,0,output)

    def test_yard_picker_indexes_once_and_casts_once_per_move(self):
        self.assertEqual(run(r"""
const {sitePieceSurfaceAt}=await import(file('static/twin/editor/library.js'));
const p={buildings:[],site:{fence:[{id:'f',polyline:[[0,0],[4,0],[8,0],[12,0]]}]}},sceneRoot=new THREE.Group();sceneRoot.scale.setScalar(.3048);
for(let segment=0;segment<3;segment++){
 const m=new THREE.Mesh(new THREE.BoxGeometry(4,4,.2),new THREE.MeshBasicMaterial());m.position.set(segment*4+2,2,0);m.userData={kind:'fence',pieceId:'f',segment};sceneRoot.add(m);
}
const ray=new THREE.Ray(new THREE.Vector3(6*.3048,2*.3048,2*.3048),new THREE.Vector3(0,0,-1)),cache={};
let traversals=0,updates=0,casts=0;
const traverse=sceneRoot.traverseVisible.bind(sceneRoot),update=sceneRoot.updateMatrixWorld.bind(sceneRoot),cast=THREE.Raycaster.prototype.intersectObjects;
sceneRoot.traverseVisible=fn=>{traversals++;traverse(fn);};sceneRoot.updateMatrixWorld=(...args)=>{updates++;return update(...args);};
THREE.Raycaster.prototype.intersectObjects=function(...args){casts++;return cast.apply(this,args);};
for(let i=0;i<5;i++)assert.equal(sitePieceSurfaceAt(p,{kind:'fence',id:'f'},ray,sceneRoot,{cache}).ref.segment,1);
assert.equal(traversals,1);assert.equal(updates,1);assert.equal(casts,5);
THREE.Raycaster.prototype.intersectObjects=cast;
"""),0)


    def test_segment_batch_reindexes_before_later_member(self):
        p=twin_model.normalize(fixture())[0]
        p,_=ops.apply(p,dict(op='add_site_item',list='furniture',id='furniture:lamp',asset='box',host=host(dict(REFS[3],segment=2))))
        operation=dict(op='batch',ops=[
            dict(op='update_site_shape',list='fence',id='fence:0',polyline=[[0,20],[4,20],[8,20],[8,28],[16,28]]),
            dict(op='update_site_shape',list='fence',id='fence:0',polyline=[[0,20],[4,20],[8,20],[8,24],[8,28],[16,28]])])
        q,_=ops.apply(p,operation)
        self.assertEqual(q['site']['furniture'][0]['host']['piece']['segment'],4)
        self.assertEqual(run(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const q=applyLocal(config.plan,config.op).plan;assert.equal(q.site.furniture[0].host.piece.segment,4);
""",dict(plan=p,op=operation)),0)
        q,words=ops.apply(q,dict(op='update_site_shape',list='fence',id='fence:0',polyline=[[0,20],[4,20],[8,20],[8,24],[16,28]]))
        self.assertEqual(len(q['site']['furniture']),1)
        q,words=ops.apply(q,dict(op='update_site_shape',list='fence',id='fence:0',polyline=[[0,20],[4,20],[8,20],[8,24]]))
        self.assertEqual(q['site']['furniture'],[]);self.assertIn('1 hosted item',words)


    def test_reindexed_wall_removal_uses_original_identity(self):
        p=fixture();p['site']['furniture']=[dict(id='hung',host=host(REFS[2]))]
        q=copy.deepcopy(p);pad=q['site']['terraces'][0]
        pad['polygon'].insert(0,[18,0]);pad['edges'].insert(0,dict(edge='slope'));pad['edges'][1]=dict(edge='slope')
        js=copy.deepcopy(q);cascade_piece_items(p,q)
        self.assertEqual(q['site']['furniture'],[])
        self.assertEqual(run(r"""
const {cascadePieceItems}=await import(file('static/twin/piece_frames.js'));
cascadePieceItems(config.before,config.after);assert.deepEqual(config.after.site.furniture,[]);
""",dict(before=p,after=js)),0)


    def test_path_pick_projects_segments_once(self):
        self.assertEqual(run(r"""
const {sitePieceSurfaceAt}=await import(file('static/twin/editor/library.js'));
const count=60,points=Array.from({length:count+1},(_,i)=>[i*4,0]);let reads=0;
const tracked=new Proxy(points,{get(target,key,receiver){if(typeof key==='string'&&/^\d+$/.test(key))reads++;return Reflect.get(target,key,receiver);}});
const p={buildings:[],site:{hardscape:[{id:'path',kind:'path',points:tracked,width:3}]}},sceneRoot=new THREE.Group();sceneRoot.scale.setScalar(.3048);
const mesh=new THREE.Mesh(new THREE.BoxGeometry(count*4,.3,3),new THREE.MeshBasicMaterial());mesh.position.set(count*2,.15,0);mesh.userData={kind:'hardscape',pieceId:'path'};sceneRoot.add(mesh);
const ray=new THREE.Ray(new THREE.Vector3((count*4-2)*.3048,4*.3048,0),new THREE.Vector3(0,-1,0));
const hit=sitePieceSurfaceAt(p,{kind:'hardscape',id:'path'},ray,sceneRoot,{cache:{}});
assert.equal(hit.ref.segment,count-1);assert.ok(reads<count*12,`path projection should be linear; ${reads} point reads for ${count} segments`);
"""),0)

if __name__=='__main__': unittest.main()
