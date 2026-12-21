"""Vanity-owned model lamps: server operations and real JS placement parity."""
import copy
import json
import os
import sys
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
os.environ.pop('HA_BASE_URL', None)
os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='bath_lamps_')
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from test_twin_runs_ops import house, command
from services import twin_model_ops as ops, twin_model_bridge as bridge, twin_runs, twin_fixtures
from services import twin_bath_lights as bath
from twin_editor_dom import PRELUDE, run_node


def vanity(sinks=1):
    p,_=ops.apply(house(),command('add',kind='bath',wall='middle',side='left',at=8,
        preset='double_vanity' if sinks==2 else 'single_vanity'))
    return p,p['buildings'][0],p['buildings'][0]['runs'][0]


def install(style='sconces',sinks=1,model=None):
    p,b,r=vanity(sinks)
    fs=bath.mirror_fixtures(p,b,r,0,style,model)
    ids=[f'fixture:00000000-0000-4000-8000-{i+1:012d}' for i in range(len(fs))]
    p['light_fixtures']={'light.vanity':[{**f,'id':fid} for f,fid in zip(fs,ids)]}
    r['elements'][0]['upper']={**r['elements'][0].get('upper',{}),'type':'mirror',
        'lights':dict(style=style,entity='light.vanity',ids=ids,**({'model':model} if model else {}))}
    return p,b,r


class BathLights(unittest.TestCase):
    def test_editor_boot_repair_waits_for_ha_and_attempts_once_even_on_error(self):
        import re
        from test_twin_editor_history_js import DRIVER, STUBS, ROOT
        from twin_live_node_rig import run
        p,b,r=install();lights=r['elements'][0]['upper']['lights'];lights['entity']='light.bathroom_vanity'
        p['light_fixtures'][lights['entity']]=p['light_fixtures'].pop('light.vanity')
        other=copy.deepcopy(r);other['id']='run:1';other['host']['side']='right'
        other['elements'][0]['upper']['lights']['ids']=[f'fixture:00000000-0000-4000-8000-{i:012d}' for i in (3,4)]
        p['light_fixtures'][lights['entity']]+=[{**copy.deepcopy(f),'id':fid} for f,fid in zip(p['light_fixtures'][lights['entity']],other['elements'][0]['upper']['lights']['ids'])]
        b['runs'].append(other)
        def replace_fragment(source, fragment, replacement):
            self.assertIn(fragment,source,f'Editor repair harness fragment missing: {fragment!r}')
            return source.replace(fragment,replacement)
        stubs=replace_fragment(STUBS,'message(){}',"message(text){(globalThis.repairNotes??=[]).push(text);}")
        stubs=replace_fragment(stubs,'available:false,devices:[]','available:!!globalThis.repairAvailable,devices:[]')
        stubs+="""
export const isSceneSearchTarget=()=>false,parseBedPlantRefId=()=>null,rememberBedPlantNote=()=>{};
export const mountSlowFrameGuard=()=>{},mountViewMode=()=>{},mountGameView=()=>{};
export const mountLightPreview=()=>({refresh(){},onChange:()=>()=>{},isAll:()=>false});
"""
        self.assertIn(' assert.equal(sessionStarts,1);',DRIVER,'Editor repair harness driver split fragment missing')
        driver=DRIVER.split(' assert.equal(sessionStarts,1);')[0]
        driver=replace_fragment(driver,"'./device_placement.js']","'./device_placement.js','../scene_parity.js']")
        driver=replace_fragment(driver,' let seq=0', ' plan=structuredClone(config.plan);globalThis.repairAvailable=false;\n let seq=0')
        driver=replace_fragment(driver,"else assert.fail('unexpected mutation '+JSON.stringify(op));",r"""
  else if(op.op==='batch'){
   if(config.refuse)return response(400,{error:'Repair refused for test'});
   for(const child of op.ops){
    if(child.op==='delete_light_fixture')plan.light_fixtures[child.entity_id]=plan.light_fixtures[child.entity_id].filter(f=>f.id!==child.id);
    if(child.op==='add_light_fixture')(plan.light_fixtures[child.entity_id]??=[]).push(structuredClone(child.fixture));
    if(child.op==='set_light_output')((plan.light_fixtures_meta??={})[child.entity_id]??={}).output_lm=child.output_lm;
    if(child.op==='update_run')plan.buildings.find(b=>b.id===child.building).runs.find(r=>r.id===child.run).elements=structuredClone(child.elements);
   }
  }else assert.fail('unexpected mutation '+JSON.stringify(op));
""")
        driver+=r"""
 await wait(20);assert.equal(writes.length,0,'unavailable HA defers repair');
 globalThis.repairAvailable=true;await libraryOptions.refreshModels();
 await until(()=>writes.length===1);
 if(!config.refuse){
  await until(()=>globalThis.repairNotes?.includes('Split vanity lights that were shared between bathrooms.'));
  assert.equal(writes[0].op.op,'batch');
  assert.notEqual(plan.buildings[0].runs[0].elements[0].upper.lights.entity,plan.buildings[0].runs[1].elements[0].upper.lights.entity);
 }else await until(()=>alerts.some(text=>String(text).includes('Repair refused')));
 await libraryOptions.refreshModels();await libraryOptions.refreshModels();await wait(20);
 assert.equal(writes.length,1,'saved or refused repair is never retried in this open');
 window.dispatchEvent(new Event('pagehide'));console.log('repair boot passed');process.exit(0);
}catch(error){console.error(error);process.exit(1);}
"""
        ids=sorted(set(re.findall(r'id="([\w-]+)"',(ROOT/'templates/house_editor.html').read_text(encoding='utf-8'))) | {'piece-card','rail-undo','rail-redo','rail-add-effect','rail-move','rail-rotate','rail-scale'})
        for refuse in (False,True):
            code,output=run(driver,dict(stubs=stubs,ids=ids,plan=bridge.flatten(p),refuse=refuse),timeout=45,capture=True)
            self.assertEqual(code,0,output)

    def test_demo_vanity_draw_cost_one_and_each(self):
        from tools.demo_seed import bath_vanities_demo_model
        plans=[bridge.flatten(bath_vanities_demo_model(lights_style=style)) for style in ('sconces','pendants')]
        for plan in plans: plan['light_fixtures']=twin_fixtures.attach_model_frames(plan['light_fixtures'])
        code,output=run_node(PRELUDE+r"""
const T=await import('three'),{GLTFLoader}=await import('three/addons/loaders/GLTFLoader.js');
const {buildFixtureModels}=await import(file('static/twin/fixture_models.js'));
const {buildTwin}=await import(file('static/twin/twin_generator.js'));
const {disposeObject}=await import(file('static/twin/twin_library.js'));
const manifest=JSON.parse(readFileSync(input.root+'/twin_library/manifest.json'));
const kit=JSON.parse(readFileSync(input.root+'/twin_kits/modern_farmhouse.json'));kit.manifest=manifest;
const source=new Map();
for(const model of ['house_sconce','house_pendant']){
 const raw=readFileSync(input.root+'/twin_library/bundled/'+model+'.glb');
 const gltf=await new Promise((resolve,reject)=>new GLTFLoader().parse(raw.buffer.slice(raw.byteOffset,raw.byteOffset+raw.byteLength),'',resolve,reject));
 gltf.scene.traverse(m=>{if(m.isMesh){m.userData.partKey=m.material.name;m.material.userData.partKey=m.material.name;}});source.set(model,gltf.scene);
}
const visibleMeshes=root=>{const out=[];root.traverseVisible(m=>{if(m.isMesh&&m.layers.isEnabled(0))out.push(m);});return out;};
for(const [i,p] of input.plans.entries())for(const tier of ['high','low']){
 const counts=[];
 for(const each of [false,true]){
  const plan=structuredClone(p),rows=Object.values(plan.light_fixtures).flat();
  if(each)plan.light_fixtures=Object.fromEntries(rows.map((f,i)=>['light.demo_'+i,[f]]));
  const built=buildFixtureModels(plan,kit,tier,{load:async id=>source.get(id).clone(true)});await built.ready;
  const meshes=visibleMeshes(built.group),textures=new Set();
  for(const m of meshes)for(const value of Object.values(m.material))if(value?.isTexture)textures.add(value);
  counts.push(meshes.length);assert.equal(textures.size,0);
  disposeObject(built.group);
 }
 assert.equal(counts[0],2,'One switch retains the demo fixture draw count');
 assert.equal(counts[1]-counts[0],1,'two lights add one glow draw in Each mode');
 const bare=structuredClone(p);delete bare.light_fixtures;
 const twin=buildTwin(bare,kit,tier);await twin.ready;
 const geometry=visibleMeshes(twin.root).filter(m=>!m.userData.fixtureModelGlow).length;
 console.log('DEMO COST '+JSON.stringify({style:i?'pendants':'sconces',tier,geometry,oneFixtures:counts[0],eachFixtures:counts[1],oneTotal:geometry+counts[0],eachTotal:geometry+counts[1],textures:0}));
 disposeObject(twin.root);
}
""",dict(root=Path(__file__).resolve().parents[1].as_posix(),plans=plans))
        self.assertEqual(code,0,output)
        for line in output.splitlines():
            if line.startswith('DEMO COST '): print(line)

    def test_rebind_server_batch_keeps_placement_output_and_http_undo(self):
        p,b,r=install(model='house_sconce')
        p['light_fixtures']['light.vanity'][0]['at'][2]+=1
        p['light_fixtures']['light.vanity'][0]['share']=.4
        p['light_fixtures_meta']={'light.vanity':dict(output_lm=825)}
        code,output=run_node(PRELUDE+r"""
const {mirrorLightBatch}=await import(file('static/twin/editor/bath_lights.js'));
const p=input.plan,b=p.buildings[0],r=b.runs[0];
const batch=mirrorLightBatch(p,b,r,0,'entities',{entity:'light.vanity',entities:[]});
assert.deepEqual(batch.ops.at(-1).elements[0].upper.lights.entities,['light.vanity_1','light.vanity_2']);
console.log('BATCH '+JSON.stringify(batch));
""",dict(root=Path(__file__).resolve().parents[1].as_posix(),plan=bridge.flatten(p)))
        self.assertEqual(code,0,output)
        batch=json.loads(next(line[6:] for line in output.splitlines() if line.startswith('BATCH ')))
        changed,_=ops.apply(p,batch)
        for i,fixture in enumerate(p['light_fixtures']['light.vanity']):
            self.assertEqual(changed['light_fixtures'][f'light.vanity_{i+1}'],[fixture])
            self.assertEqual(changed['light_fixtures_meta'][f'light.vanity_{i+1}']['output_lm'],825)
        from test_twin_house_save_stable import MemoryHouse,TestClient,main
        from test_twin_model_ops_more import _people
        from services import twin_store
        with MemoryHouse(p,persist=True):
            before=copy.deepcopy(twin_store.current_model());prior=twin_store.current_id()
            response=TestClient(main.app).post('/api/house/editor/op',headers=_people()['parent'],json={'op':batch})
            self.assertEqual(response.status_code,200,response.text)
            after=copy.deepcopy(twin_store.current_model())
            twin_store.revert(prior);self.assertEqual(twin_store.current_model(),before)
            twin_store.revert(response.json()['round']);self.assertEqual(twin_store.current_model(),after)

    def test_plain_rebind_python_js_card_and_http_undo(self):
        cases=[];models=[]
        from test_twin_house_save_stable import MemoryHouse,TestClient,main
        from test_twin_model_ops_more import _people
        from services import twin_store
        for before_each,after_each in ((False,False),(False,True),(True,True),(True,False)):
            with self.subTest(before_each=before_each,after_each=after_each):
                p,b,r=install(model='house_sconce')
                lights=r['elements'][0]['upper']['lights']
                if before_each:
                    rows=p['light_fixtures'].pop('light.vanity')
                    lights['entities']=['light.old_1','light.old_2']
                    p['light_fixtures']=dict(zip(lights['entities'],[[f] for f in rows]))
                for rows in p['light_fixtures'].values():
                    for f in rows: f['at'][2]+=.5;f['share']=.4
                p['light_fixtures_meta']={entity:dict(output_lm=825) for entity in p['light_fixtures']}
                # Existing target output must survive, including zero lumens.
                p['light_fixtures_meta']['light.new_1' if after_each else 'light.new']=dict(output_lm=0)
                elements=copy.deepcopy(r['elements']);next_lights=elements[0]['upper']['lights']
                next_lights['entity']='light.new'
                if after_each: next_lights['entities']=['light.new_1','light.new_2']
                else: next_lights.pop('entities',None)
                operation=command('update',run=r['id'],elements=elements)
                changed,_=ops.apply(p,operation)
                for i,fid in enumerate(lights['ids']):
                    source=bath.light_entity(lights,i);target=bath.light_entity(next_lights,i)
                    old=next(f for f in p['light_fixtures'][source] if f['id']==fid)
                    actual=next(f for f in changed['light_fixtures'][target] if f['id']==fid)
                    self.assertEqual(actual,old)
                    self.assertEqual(changed['light_fixtures_meta'][target]['output_lm'],0 if i==0 or not after_each else 825)
                cases.append(dict(plan=bridge.flatten(p),op=operation,expected=bridge.flatten(changed)))
                models.append(p)
                with MemoryHouse(p,persist=True):
                    before=copy.deepcopy(twin_store.current_model());prior=twin_store.current_id()
                    response=TestClient(main.app).post('/api/house/editor/op',headers=_people()['parent'],json={'op':operation})
                    self.assertEqual(response.status_code,200,response.text)
                    after=copy.deepcopy(twin_store.current_model())
                    self.assertEqual(after['light_fixtures'],changed['light_fixtures'])
                    twin_store.revert(prior);self.assertEqual(twin_store.current_model(),before)
                    twin_store.revert(response.json()['round']);self.assertEqual(twin_store.current_model(),after)
        code,output=run_node(PRELUDE+r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {mirrorLightBatch,mirrorPlacementSnapshot,followMirrorPlacements}=await import(file('static/twin/editor/bath_lights.js'));
const close=(a,b)=>{if(typeof a==='number')assert.ok(Math.abs(a-b)<1e-8);
else if(Array.isArray(a)){assert.equal(a.length,b.length);a.forEach((v,i)=>close(v,b[i]));}
else if(a&&typeof a==='object'){assert.deepEqual(Object.keys(a).sort(),Object.keys(b).sort());for(const k in a)close(a[k],b[k]);}
else assert.equal(a,b);};
for(const [index,c] of input.cases.entries()){
 // model_frame is derived outbound data, present only in the editor plan.
 for(const p of [c.plan,c.expected])for(const rows of Object.values(p.light_fixtures))for(const f of rows)f.model_frame={glow:['Diffuser']};
 const before=structuredClone(c.plan),local=applyLocal(c.plan,c.op);assert.ok(local);
 close(local.plan.light_fixtures,c.expected.light_fixtures);
 assert.deepEqual(local.plan.light_fixtures_meta,c.expected.light_fixtures_meta);
 const b=before.buildings[0],r=b.runs[0],lights=c.op.elements[0].upper.lights;
 const batch=mirrorLightBatch(before,b,r,0,'entities',{entity:lights.entity,entities:lights.entities||null});
 console.log('CARD '+JSON.stringify({index,batch}));
 const card=structuredClone(before);
 for(const o of batch.ops){
  if(o.op==='delete_light_fixture'){card.light_fixtures[o.entity_id]=card.light_fixtures[o.entity_id].filter(f=>f.id!==o.id);if(!card.light_fixtures[o.entity_id].length)delete card.light_fixtures[o.entity_id];}
  if(o.op==='add_light_fixture')(card.light_fixtures[o.entity_id]??=[]).push(structuredClone(o.fixture));
  if(o.op==='set_light_output')((card.light_fixtures_meta??={})[o.entity_id]??={}).output_lm=o.output_lm;
  if(o.op==='update_run')card.buildings[0].runs[0].elements=structuredClone(o.elements);
 }
 assert.ok(followMirrorPlacements(mirrorPlacementSnapshot(before),card));
 close(card.light_fixtures,local.plan.light_fixtures);
 assert.deepEqual(card.light_fixtures_meta,local.plan.light_fixtures_meta);
 close(c.plan,before);
}
""",dict(root=Path(__file__).resolve().parents[1].as_posix(),cases=cases))
        self.assertEqual(code,0,output)
        cards=[json.loads(line[5:]) for line in output.splitlines() if line.startswith('CARD ')]
        self.assertEqual(len(cards),len(cases))
        for card in cards:
            changed,_=ops.apply(models[card['index']],card['batch'])
            expected=cases[card['index']]['expected']
            self.assertEqual(changed['light_fixtures'],expected['light_fixtures'])
            self.assertEqual(changed['light_fixtures_meta'],expected['light_fixtures_meta'])
            self.assertEqual(changed['buildings'][0]['runs'][0]['elements'][0]['upper']['lights'],
                             expected['buildings'][0]['runs'][0]['elements'][0]['upper']['lights'])

    def test_geometry_and_rebind_python_js_and_http_undo(self):
        from test_twin_house_save_stable import MemoryHouse,TestClient,main
        from test_twin_model_ops_more import _people
        from services import twin_store
        cases=[]
        for each in (False,True):
            with self.subTest(each=each):
                p,b,r=install(model='house_sconce')
                lights=r['elements'][0]['upper']['lights']
                if each:
                    rows=p['light_fixtures'].pop('light.vanity')
                    lights['entities']=['light.old_1','light.old_2']
                    p['light_fixtures']=dict(zip(lights['entities'],[[f] for f in rows]))
                p['light_fixtures_meta']={entity:dict(output_lm=825) for entity in p['light_fixtures']}
                p['light_fixtures_meta']['light.new_1' if each else 'light.new']=dict(output_lm=0)
                elements=copy.deepcopy(r['elements']);upper=elements[0]['upper']
                upper['height_in']=24
                if not each: upper['lights']['entity']='light.new'
                if each: upper['lights']['entities']=['light.new_1','light.new_2']
                operation=command('update',run=r['id'],elements=elements)
                changed,_=ops.apply(p,operation)
                expected=bath.mirror_fixtures(changed,changed['buildings'][0],changed['buildings'][0]['runs'][0],0)
                for i,fid in enumerate(lights['ids']):
                    source=bath.light_entity(lights,i);target=bath.light_entity(upper['lights'],i)
                    self.assertNotIn(source,changed['light_fixtures'])
                    actual=next(f for f in changed['light_fixtures'][target] if f['id']==fid)
                    self.assertEqual(actual['at'],expected[i]['at'])
                    self.assertNotEqual(actual['at'],p['light_fixtures'][source][0]['at'])
                    self.assertEqual(changed['light_fixtures_meta'][target]['output_lm'],825 if each and i else 0)
                cases.append(dict(plan=bridge.flatten(p),op=operation,expected=bridge.flatten(changed)))
                with MemoryHouse(p,persist=True):
                    before=copy.deepcopy(twin_store.current_model());prior=twin_store.current_id()
                    client=TestClient(main.app);headers=_people()['parent']
                    response=client.post('/api/house/editor/op',headers=headers,json={'op':operation})
                    self.assertEqual(response.status_code,200,response.text)
                    after=copy.deepcopy(twin_store.current_model())
                    self.assertEqual(after['light_fixtures'],changed['light_fixtures'])
                    undo=client.post('/api/house/twin/revert',headers=headers,json={'round':prior})
                    self.assertEqual(undo.status_code,200,undo.text)
                    self.assertEqual(twin_store.current_model(),before)
                    redo=client.post('/api/house/twin/revert',headers=headers,json={'round':response.json()['round']})
                    self.assertEqual(redo.status_code,200,redo.text)
                    self.assertEqual(twin_store.current_model(),after)
        code,output=run_node(PRELUDE+r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
for(const c of input.cases){
 const local=applyLocal(c.plan,c.op);assert.ok(local);
 assert.deepEqual(local.plan.light_fixtures_meta,c.expected.light_fixtures_meta);
 assert.deepEqual(Object.keys(local.plan.light_fixtures).sort(),Object.keys(c.expected.light_fixtures).sort());
 for(const [entity,rows] of Object.entries(c.expected.light_fixtures))for(const expected of rows){
  const f=local.plan.light_fixtures[entity].find(f=>f.id===expected.id);assert.ok(f);
  for(let i=0;i<3;i++)assert.ok(Math.abs(f.at[i]-expected.at[i])<1e-8);
 }
}
""",dict(root=Path(__file__).resolve().parents[1].as_posix(),cases=cases))
        self.assertEqual(code,0,output)

    def test_off_wall_rebind_python_js_and_http_undo(self):
        from test_twin_house_save_stable import MemoryHouse,TestClient,main
        from test_twin_model_ops_more import _people
        from services import twin_store
        cases=[]
        for each in (False,True):
            with self.subTest(each=each):
                p,b,r=install(model='house_sconce')
                lights=r['elements'][0]['upper']['lights']
                if each:
                    rows=p['light_fixtures'].pop('light.vanity')
                    lights['entities']=['light.old_1','light.old_2']
                    p['light_fixtures']=dict(zip(lights['entities'],[[f] for f in rows]))
                for rows in p['light_fixtures'].values():
                    for f in rows: f['at'][2]+=.5;f['share']=.4
                p['light_fixtures_meta']={entity:dict(output_lm=825) for entity in p['light_fixtures']}
                p['light_fixtures_meta']['light.new_1' if each else 'light.new']=dict(output_lm=0)
                elements=copy.deepcopy(r['elements']);next_lights=elements[0]['upper']['lights']
                if each: next_lights['entities']=['light.new_1','light.new_2']
                else: next_lights['entity']='light.new'
                operations=[command('update',run=r['id'],at=30),
                            command('update',run=r['id'],elements=elements),
                            command('update',run=r['id'],at=8)]
                original=copy.deepcopy(p['light_fixtures'])
                with MemoryHouse(p,persist=True):
                    client=TestClient(main.app);headers=_people()['parent']
                    for step,operation in enumerate(operations):
                        changed,_=ops.apply(p,operation)
                        snapshot=bath.placement_snapshot(changed)[b['id'],r['id']][0][0]
                        self.assertEqual(snapshot[2],tuple(lights['ids']))
                        self.assertEqual(snapshot[1],tuple(bath.light_entity(lights if step==0 else next_lights,i)
                                                          for i in range(len(lights['ids']))))
                        if step<2: self.assertIsNone(snapshot[3])
                        else: self.assertIsNotNone(snapshot[3])
                        for i,fid in enumerate(lights['ids']):
                            source=bath.light_entity(lights,i)
                            target=source if step==0 else bath.light_entity(next_lights,i)
                            actual=next(f for f in changed['light_fixtures'][target] if f['id']==fid)
                            old=next(f for f in original[source] if f['id']==fid)
                            if step<2: self.assertEqual(actual,old)
                            else:
                                self.assertEqual(actual['at'],snapshot[3][i]['at'])
                                self.assertNotEqual(actual['at'],old['at'])
                                self.assertEqual(actual['model'],old['model'])
                                self.assertEqual(actual['share'],old['share'])
                            if step>0:
                                self.assertNotIn(source,changed['light_fixtures'])
                                self.assertEqual(changed['light_fixtures_meta'][target]['output_lm'],825 if each and i else 0)
                        cases.append(dict(plan=bridge.flatten(p),op=operation,expected=bridge.flatten(changed)))
                        before=copy.deepcopy(twin_store.current_model());prior=twin_store.current_id()
                        response=client.post('/api/house/editor/op',headers=headers,json={'op':operation})
                        self.assertEqual(response.status_code,200,response.text)
                        after=copy.deepcopy(twin_store.current_model())
                        self.assertEqual(after['light_fixtures'],changed['light_fixtures'])
                        self.assertEqual(after['light_fixtures_meta'],changed['light_fixtures_meta'])
                        undo=client.post('/api/house/twin/revert',headers=headers,json={'round':prior})
                        self.assertEqual(undo.status_code,200,undo.text)
                        self.assertEqual(twin_store.current_model(),before)
                        redo=client.post('/api/house/twin/revert',headers=headers,json={'round':response.json()['round']})
                        self.assertEqual(redo.status_code,200,redo.text)
                        self.assertEqual(twin_store.current_model(),after)
                        p=changed
        code,output=run_node(PRELUDE+r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {mirrorPlacementSnapshot}=await import(file('static/twin/editor/bath_lights.js'));
const close=(a,b)=>{if(typeof a==='number')assert.ok(Math.abs(a-b)<1e-8);
else if(Array.isArray(a)){assert.equal(a.length,b.length);a.forEach((v,i)=>close(v,b[i]));}
else if(a&&typeof a==='object'){assert.deepEqual(Object.keys(a).sort(),Object.keys(b).sort());for(const k in a)close(a[k],b[k]);}
else assert.equal(a,b);};
for(const c of input.cases){
 const local=applyLocal(c.plan,c.op);assert.ok(local);
 close(local.plan.light_fixtures,c.expected.light_fixtures);
 assert.deepEqual(local.plan.light_fixtures_meta,c.expected.light_fixtures_meta);
 const entry=[...mirrorPlacementSnapshot(local.plan).values()][0].expected[0];
 const lights=local.plan.buildings[0].runs[0].elements[0].upper.lights;
 assert.deepEqual(entry[2],lights.ids);
 assert.deepEqual(entry[1],lights.entities||lights.ids.map(()=>lights.entity));
 assert.equal(entry[3]===null,local.plan.buildings[0].runs[0].at===30);
}
""",dict(root=Path(__file__).resolve().parents[1].as_posix(),cases=cases))
        self.assertEqual(code,0,output)

    def test_ha_link_includes_deviceless_registry_and_state_lights(self):
        from services import twin_ha,ha_api
        from test_twin_house_save_stable import MemoryHouse,TestClient,main
        from test_twin_model_ops_more import _people
        with patch.object(ha_api,'mode',return_value='direct'), \
             patch.object(ha_api,'get_area_registry',return_value=[dict(area_id='bath',name='Bath')]), \
             patch.object(ha_api,'get_floor_registry',return_value=[]), \
             patch.object(ha_api,'get_entity_registry',return_value=[dict(entity_id='light.registry_only',device_id=None,area_id='bath')]), \
             patch.object(twin_ha.house,'_catalogue',return_value=[]):
            source=twin_ha.catalogue()
        self.assertEqual(source['devices'],[])
        self.assertEqual(source['light_entities'],[dict(entity_id='light.registry_only',area_id='bath')])
        p,_,_=install()
        with MemoryHouse(p,persist=True),patch.object(main,'_house_ha_context',return_value=(p,source)), \
             patch.object(ha_api,'get_states',return_value=[dict(entity_id=e,state='off',attributes={})
                                                          for e in ('light.bathroom_vanity','light.registry_only')]):
            response=TestClient(main.app).get('/api/house/ha/link',headers=_people()['parent'])
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(response.json()['light_entities'],[dict(entity_id='light.bathroom_vanity',area_id=None),
                                                               dict(entity_id='light.registry_only',area_id='bath')])

    def test_shared_switch_warning_python_js_parity(self):
        p,b,r=install()
        second=copy.deepcopy(r);second['id']='run:1';second['host']['side']='right';b['runs'].append(second)
        other_room=twin_runs.run_frame(b,second)['room']
        expected=f"These lights share a switch with {other_room.get('name') or other_room['id']}."
        self.assertIn(expected,[i['message'] for i in twin_runs.run_fit(b,r)])
        cases=[dict(plan=bridge.flatten(p),fit=twin_runs.run_fit(b,r))]
        second['host']['side']='left'
        self.assertFalse(any(i['message'].startswith('These lights share') for i in twin_runs.run_fit(b,r)))
        cases.append(dict(plan=bridge.flatten(p),fit=twin_runs.run_fit(b,r)))
        other=copy.deepcopy(b);other['id']='other-building';p['buildings'].append(other)
        self.assertTrue(any(i['message'].startswith('These lights share') for i in twin_runs.run_fit(b,r,plan=p)))
        cases.append(dict(plan=bridge.flatten(p),fit=twin_runs.run_fit(b,r,plan=p)))
        code,output=run_node(PRELUDE+r"""
const {runFit}=await import(file('static/twin/kitchen_runs.js'));
for(const c of input.cases){const b=c.plan.buildings[0];assert.deepEqual(runFit(b,b.runs[0],null,{plan:c.plan}),c.fit);}
""",dict(root=Path(__file__).resolve().parents[1].as_posix(),cases=cases))
        self.assertEqual(code,0,output)

    def test_each_light_follow_growth_and_validation(self):
        p,b,r=install('pendants')
        lights=r['elements'][0]['upper']['lights']
        lights['entities']=['light.vanity_1']
        p['light_fixtures']['light.vanity_1']=p['light_fixtures'].pop('light.vanity')
        self.assertEqual(bath.light_entity(lights,0),'light.vanity_1')
        self.assertEqual(bath.light_entity(dict(entity='light.one'),0),'light.one')
        elements=copy.deepcopy(r['elements']);elements[0].update(sinks=2,width_in=72)
        changed,_=ops.apply(p,command('update',run=r['id'],elements=elements))
        cr=changed['buildings'][0]['runs'][0];cl=cr['elements'][0]['upper']['lights']
        self.assertEqual(cl['entities'],['light.vanity_1','light.vanity_2'])
        for i,fid in enumerate(cl['ids']):
            self.assertEqual(changed['light_fixtures'][bath.light_entity(cl,i)][0]['id'],fid)
        moved,_=ops.apply(changed,command('update',run=cr['id'],at=9))
        mb=moved['buildings'][0];mr=mb['runs'][0]
        for i,fixture in enumerate(bath.mirror_fixtures(moved,mb,mr,0)):
            self.assertEqual(moved['light_fixtures'][cl['entities'][i]][0],{**fixture,'id':cl['ids'][i]})
        code,output=run_node(PRELUDE+r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {mirrorFixtures,mirrorLightDeletes}=await import(file('static/twin/editor/bath_lights.js'));
const {sceneRows}=await import(file('static/twin/editor/scene_tree.js'));
const b=input.plan.buildings[0],r=b.runs[0],got=applyLocal(input.plan,{op:'update_run',building:b.id,run:r.id,at:9});assert.ok(got);
const mb=got.plan.buildings[0],mr=mb.runs[0],l=mr.elements[0].upper.lights;
for(const [i,fixture] of mirrorFixtures(got.plan,mb,mr,0).entries())assert.deepEqual(got.plan.light_fixtures[l.entities[i]][0],{...fixture,id:l.ids[i]});
assert.deepEqual(mirrorLightDeletes(got.plan,[mr]).map(o=>o.entity_id),l.entities);
for(const id of l.ids)assert.ok(sceneRows(got.plan).some(row=>row.id===id&&row.name.startsWith('Vanity pendant')));
""",dict(root=Path(__file__).resolve().parents[1].as_posix(),plan=bridge.flatten(changed)))
        self.assertEqual(code,0,output)
        smaller=copy.deepcopy(cr['elements']);smaller[0]['sinks']=1
        shrunk,_=ops.apply(changed,command('update',run=cr['id'],elements=smaller))
        sl=shrunk['buildings'][0]['runs'][0]['elements'][0]['upper']['lights']
        self.assertEqual(sl['entities'],['light.vanity_1']);self.assertEqual(sl['ids'],cl['ids'][:1])
        for entities in ([],['switch.bad'],['light.one','light.two']):
            candidate={k:copy.deepcopy(v) for k,v in r.items() if k in (*twin_runs.FIELDS,'id')}
            candidate['elements'][0]['upper']['lights']['entities']=entities
            self.assertEqual(twin_runs.record_error(candidate),'Choose a light entity for each mirror light.')
            with self.assertRaisesRegex(ops.Refused,'Choose a light entity for each mirror light.'):
                ops.apply(p,command('update',run=r['id'],elements=candidate['elements']))

    def test_unplaceable_mirror_does_not_lock_building_and_can_recover(self):
        cases=[]
        p,b,r=install();r['at']=30
        operation=dict(op='set',building=b['id'],id='west',field='thickness',value=.75)
        changed,_=ops.apply(p,operation)
        self.assertEqual(changed['light_fixtures'],p['light_fixtures'])
        cases.append(dict(plan=bridge.flatten(p),operation=operation,expected=changed['light_fixtures']))
        message='The mirror lights cannot be placed; move the mirror inside the wall.'
        self.assertIn(message,[i['message'] for i in twin_runs.run_fit(b,r)])
        operation=command('update',run=r['id'],at=8)
        changed,_=ops.apply(p,operation);self.assert_placed(changed)
        cases.append(dict(plan=bridge.flatten(p),operation=operation,expected=changed['light_fixtures']))
        p,b,r=install();wall=next(w for w in b['walls'] if w['id']=='middle')
        operation=dict(op='move_joint',building=b['id'],joint=wall['joints'][1],to=[10,2])
        changed,_=ops.apply(p,operation)
        self.assertEqual([f['at'] for f in changed['light_fixtures']['light.vanity']],[f['at'] for f in p['light_fixtures']['light.vanity']])
        # Server normalization releases anchors outside the shortened wall;
        # the local preview leaves these unchanged for the server to judge.
        cases.append(dict(plan=bridge.flatten(p),operation=operation,expected=p['light_fixtures']))
        self.assertIn(message,[i['message'] for i in twin_runs.run_fit(changed['buildings'][0],changed['buildings'][0]['runs'][0])])
        code,output=run_node(PRELUDE+r"""
window.twinManifest=JSON.parse(readFileSync(input.root+'/twin_library/manifest.json'));
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {runFit}=await import(file('static/twin/kitchen_runs.js'));
const close=(a,b)=>{if(typeof a==='number')assert.ok(Math.abs(a-b)<1e-8);else if(Array.isArray(a)){assert.equal(a.length,b.length);a.forEach((v,i)=>close(v,b[i]));}else if(a&&typeof a==='object'){assert.deepEqual(Object.keys(a).sort(),Object.keys(b).sort());for(const k in a)close(a[k],b[k]);}else assert.equal(a,b);};
for(const c of input.cases){const got=applyLocal(c.plan,c.operation);assert.ok(got,JSON.stringify(c.operation));close(got.plan.light_fixtures,c.expected);}
const b=input.cases[0].plan.buildings[0];assert.ok(runFit(b,b.runs[0]).some(i=>i.message===input.message));
""",dict(root=Path(__file__).resolve().parents[1].as_posix(),cases=cases,message=message))
        self.assertEqual(code,0,output)

    def test_missing_mount_is_wall_compatible_only(self):
        lamp=dict(kind='lamp',anchors=[dict(kind='light',at=[0,0,0])])
        for style in ('sconces','bar'): self.assertIsNone(bath.lamp_error(lamp,style))
        self.assertEqual(bath.lamp_error(lamp,'pendants'),'Choose a ceiling lamp for pendants.')
        code,output=run_node(PRELUDE+r"""
const {lampModelError}=await import(file('static/twin/bath_lamp.js'));
for(const style of ['sconces','bar'])assert.equal(lampModelError(input.lamp,style),null);
assert.equal(lampModelError(input.lamp,'pendants'),'Choose a ceiling lamp for pendants.');
""",dict(root=Path(__file__).resolve().parents[1].as_posix(),lamp=lamp))
        self.assertEqual(code,0,output)

    def test_reused_run_id_does_not_collide_with_kept_pendants(self):
        p,b,r=install('pendants');elements=copy.deepcopy(r['elements']);elements[0].update(sinks=2,width_in=72)
        p,_=ops.apply(p,command('update',run=r['id'],elements=elements))
        p,_=ops.apply(p,command('delete',run=r['id']))
        p,_=ops.apply(p,command('add',kind='bath',wall='middle',side='left',at=8,preset='single_vanity'))
        b=p['buildings'][0];new=b['runs'][0];self.assertEqual(new['id'],r['id'])
        first='fixture:00000000-0000-4000-8000-000000000099'
        new['elements'][0]['upper']=dict(type='mirror',lights=dict(style='pendants',entity='light.vanity',ids=[first]))
        p['light_fixtures']['light.vanity'].append({**bath.mirror_fixtures(p,b,new,0)[0],'id':first})
        elements=copy.deepcopy(new['elements']);elements[0].update(sinks=2,width_in=72)
        changed,_=ops.apply(p,command('update',run=new['id'],elements=elements))
        ids=[f['id'] for rows in changed['light_fixtures'].values() for f in rows]
        self.assertEqual(len(ids),4,'both kept lamps and both new lamps survive normalization')
        self.assertEqual(len(ids),len(set(ids)))
        kept={f['id'] for f in p['light_fixtures']['light.vanity'] if f['id']!=first}
        owned=set(changed['buildings'][0]['runs'][0]['elements'][0]['upper']['lights']['ids'])
        self.assertTrue(kept.isdisjoint(owned))
        self.assertEqual(changed['light_fixtures'],ops.apply(p,command('update',run=new['id'],elements=elements))[0]['light_fixtures'])

    def test_unplaced_owned_lamps_follow_generic_host_including_batch(self):
        for state in ('ghost','proposal'):
            for batch in (False,True):
                p,b,r=install();r['state']=state
                move=dict(op='move_wall',building=b['id'],wall='middle',by=[1,0])
                operation=dict(op='batch',ops=[move,dict(op='set_yard_look',part='lawn',values={'tint':'#326534'})]) if batch else move
                changed,_=ops.apply(p,operation)
                for old,new in zip(p['light_fixtures']['light.vanity'],changed['light_fixtures']['light.vanity']):
                    self.assertAlmostEqual(new['at'][0],old['at'][0]+1)

    def test_batch_skip_set_unions_only_replaced_ids_through_editor(self):
        from services import twin_edit
        p,b,r=install()
        operation=dict(op='batch',ops=[command('update',run=r['id'],at=9),
            dict(op='set_yard_look',part='lawn',values={'tint':'#326534'})])
        for apply in (ops.apply,twin_edit.apply_model):
            with patch.object(twin_fixtures,'follow_host_moves',wraps=twin_fixtures.follow_host_moves) as follow:
                changed,_=apply(p,operation)
            self.assert_placed(changed)
            self.assertEqual(follow.call_args.kwargs['_skip_ids'],set(r['elements'][0]['upper']['lights']['ids']))

    def test_invalid_mirror_does_not_stop_other_mirrors_following(self):
        p,b,r=install();second=copy.deepcopy(r['elements'][0])
        second['upper']['lights']['ids']=[f'fixture:00000000-0000-4000-8000-{i:012d}' for i in (3,4)]
        r['elements'].append(second);r['elements'][0]['width_in']=72;r['at']=6
        for fid in second['upper']['lights']['ids']:
            p['light_fixtures']['light.vanity'].append({**copy.deepcopy(p['light_fixtures']['light.vanity'][0]),'id':fid})
        before=bath.placement_snapshot(p)
        self.assertIsNone(before[b['id'],r['id']][0][1][3])
        r['at']=5
        second_ids=set(second['upper']['lights']['ids'])
        untouched=copy.deepcopy(p['light_fixtures']['light.vanity'][2:])
        replaced=bath.follow_placements(before,p)
        self.assertEqual(replaced,set(r['elements'][0]['upper']['lights']['ids']))
        self.assertEqual(p['light_fixtures']['light.vanity'][2:],untouched)
        self.assertTrue(replaced.isdisjoint(second_ids))
        code,output=run_node(PRELUDE+r"""
const {mirrorPlacementSnapshot,followMirrorPlacements}=await import(file('static/twin/editor/bath_lights.js'));
const p=input.plan,b=p.buildings[0],before=mirrorPlacementSnapshot(p),kept=structuredClone(p.light_fixtures['light.vanity'].slice(2));
b.runs[0].at-=1;assert.equal(followMirrorPlacements(before,p),true);
assert.deepEqual(p.light_fixtures['light.vanity'].slice(2),kept);
""",dict(root=Path(__file__).resolve().parents[1].as_posix(),plan=bridge.flatten(p)))
        self.assertEqual(code,0,output)

    def test_local_structural_set_requires_lit_bath_in_target_building(self):
        p=bridge.flatten(house())
        code,output=run_node(PRELUDE+r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
for(const [field,id,value] of [['thickness','middle',.8],['ceiling','ground',10],['flat_ceiling','left',false]])
 assert.equal(applyLocal(input.plan,{op:'set',building:'demo',id,field,value}),null);
""",dict(root=Path(__file__).resolve().parents[1].as_posix(),plan=p))
        self.assertEqual(code,0,output)

    def test_stored_short_pendant_is_clamped(self):
        p,b,r=install('pendants');f=p['light_fixtures']['light.vanity'][0];f['pendant_drop_ft']=.125
        self.assertAlmostEqual(twin_fixtures.validate(f)['pendant_drop_ft'],bath.pendant_min_drop())
        changed,_=ops.apply(p,dict(op='set_yard_look',part='lawn',values={'tint':'#326534'}))
        self.assertAlmostEqual(changed['light_fixtures']['light.vanity'][0]['pendant_drop_ft'],bath.pendant_min_drop())

    def test_uncached_carried_model_survives_light_batch(self):
        p,b,r=install(model='import-uncached')
        code,output=run_node(PRELUDE+r"""
const {mirrorLightBatch}=await import(file('static/twin/editor/bath_lights.js'));
const p=input.plan,b=p.buildings[0],r=b.runs[0];
for(const style of ['sconces','pendants']){
 const batch=mirrorLightBatch(p,b,r,0,'add',{style,entity:'light.vanity'});
 assert.equal(batch.ops.at(-1).elements[0].upper.lights.model,'import-uncached');
 assert.ok(batch.ops.filter(o=>o.op==='add_light_fixture').every(o=>o.fixture.model==='import-uncached'));
}
""",dict(root=Path(__file__).resolve().parents[1].as_posix(),plan=bridge.flatten(p)))
        self.assertEqual(code,0,output)

    def test_argyle_owned_model_pick_names_bathroom_card(self):
        p,b,r=install()
        with self.assertRaisesRegex(ValueError,'Bathroom card'):
            ops.apply(p,dict(op='update_light_fixture',entity_id='light.vanity',id=r['elements'][0]['upper']['lights']['ids'][0],change={'model':'house_pendant'}),actor='argyle')

    def test_snapshot_ignores_sub_micrometre_noise(self):
        p,b,r=install();before=bath.placement_snapshot(p);p['light_fixtures']['light.vanity'][0]['at'][2]+=.3
        r['at']+=1e-8
        hand=copy.deepcopy(p['light_fixtures'])
        self.assertEqual(bath.follow_placements(before,p),set())
        self.assertEqual(p['light_fixtures'],hand)
        code,output=run_node(PRELUDE+r"""
const {mirrorPlacementSnapshot,followMirrorPlacements}=await import(file('static/twin/editor/bath_lights.js'));
const p=input.plan,b=p.buildings[0],before=mirrorPlacementSnapshot(p),hand=structuredClone(p.light_fixtures);
b.runs[0].at+=1e-8;assert.equal(followMirrorPlacements(before,p),true);assert.deepEqual(p.light_fixtures,hand);
""",dict(root=Path(__file__).resolve().parents[1].as_posix(),plan=bridge.flatten(p)))
        self.assertEqual(code,0,output)

    def assert_placed(self, p):
        b=p['buildings'][0];r=b['runs'][0];lights=r['elements'][0]['upper']['lights']
        self.assertEqual(p['light_fixtures'][lights['entity']],
            [{**f,'id':fid} for f,fid in zip(bath.mirror_fixtures(p,b,r,0),lights['ids'])])

    def test_follow_room_wall_opening_and_unrelated_ops(self):
        cases=[]
        for style in ('pendants','bar'):
            p,b,r=install(style)
            room=twin_runs.run_frame(b,r)['room'];room.update(flat_ceiling=True,ceiling=8)
            bath.follow_run(p,b,r)
            for operation in [dict(op='set',building=b['id'],id='ground',field='ceiling',value=7),
                    dict(op='set',building=b['id'],id=room['id'],field='flat_ceiling',value=False),
                    dict(op='set',building=b['id'],id=room['id'],field='floor_offset_ft',value=1),
                    dict(op='set',building=b['id'],id='middle',field='thickness',value=.75),
                    dict(op='set',building=b['id'],id='ground',field='ceiling',value=10)]:
                changed,_=ops.apply(p,operation);self.assert_placed(changed)
                cases.append(dict(plan=bridge.flatten(p),operation=operation,expected=changed['light_fixtures']))
        p,b,r=install('bar');room=twin_runs.run_frame(b,r)['room'];room.update(flat_ceiling=True,ceiling=6)
        elements=copy.deepcopy(r['elements']);elements[0]['upper']['frame']='framed'
        changed,_=ops.apply(p,command('update',run=r['id'],elements=elements));self.assert_placed(changed)
        self.assertNotEqual(p['light_fixtures'],changed['light_fixtures'])
        cases.append(dict(plan=bridge.flatten(p),operation=command('update',run=r['id'],elements=elements),expected=changed['light_fixtures']))
        p,b,r=install('sconces');r['fill']=True;r['at']=12
        next(w for w in b['walls'] if w['id']=='middle')['height']=9
        operation=dict(op='add_opening',building='demo',wall='middle',kind='door',at=4,width=3,sill=0,head=7)
        changed,_=ops.apply(p,operation);self.assert_placed(changed)
        self.assertNotEqual(p['light_fixtures'],changed['light_fixtures'])
        # An unrelated edit must keep even deliberately hand-adjusted positions.
        p['light_fixtures']['light.vanity'][0]['at'][2]+=.3
        changed,_=ops.apply(p,dict(op='set_yard_look',part='lawn',values={'tint':'#326534'}))
        self.assertEqual(changed['light_fixtures'],p['light_fixtures'])
        cases.append(dict(plan=bridge.flatten(p),operation=dict(op='set_yard_look',part='lawn',values={'tint':'#326534'}),expected=p['light_fixtures']))
        code,output=run_node(PRELUDE+r"""
window.twinManifest=JSON.parse(readFileSync(input.root+'/twin_library/manifest.json'));
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const close=(a,b)=>{if(typeof a==='number')assert.ok(Math.abs(a-b)<1e-8,`${a} != ${b}`);else if(Array.isArray(a)){assert.equal(a.length,b.length);a.forEach((v,i)=>close(v,b[i]));}else if(a&&typeof a==='object'){assert.deepEqual(Object.keys(a).sort(),Object.keys(b).sort());for(const k in a)close(a[k],b[k]);}else assert.equal(a,b);};
for(const c of input.cases){const got=applyLocal(c.plan,c.operation);assert.ok(got,JSON.stringify(c.operation));close(got.plan.light_fixtures,c.expected);}
""",dict(root=Path(__file__).resolve().parents[1].as_posix(),cases=cases))
        self.assertEqual(code,0,output)

    def test_split_merge_reanchors_and_deterministic_ids(self):
        p,b,r=install('pendants')
        # The run lies entirely on the far half of its host wall.
        p,_=ops.apply(p,command('update',run=r['id'],host=dict(wall='south',side='left'),at=8))
        split,_=ops.apply(p,dict(op='split_wall',building='demo',wall='south',at=3));self.assert_placed(split)
        joint=next(j for j in split['buildings'][0]['joints'] if j['at']==[3,0])
        merged,_=ops.apply(split,dict(op='delete',building='demo',id=joint['id']));self.assert_placed(merged)
        elements=copy.deepcopy(r['elements']);elements[0].update(sinks=2,width_in=72)
        operation=command('update',run=r['id'],elements=elements)
        a,_=ops.apply(p,operation);b,_=ops.apply(p,operation)
        self.assertEqual(a['light_fixtures'],b['light_fixtures'])
        import uuid
        self.assertEqual(uuid.UUID(a['light_fixtures']['light.vanity'][1]['id'][8:]).version,5)

    def test_model_swap_clears_placement_fields_and_style_resets(self):
        cases=[]
        for style in ('pendants','bar'):
            p,b,r=install(style)
            # Generic fixture swaps remain available after ownership is removed.
            del r['elements'][0]['upper']['lights']
            fixture=p['light_fixtures']['light.vanity'][0]
            change=dict(model='house_sconce')
            operation=dict(op='update_light_fixture',entity_id='light.vanity',id=fixture['id'],change=change)
            changed,_=ops.apply(p,operation)
            got=changed['light_fixtures']['light.vanity'][0]
            self.assertNotIn('pendant_drop_ft',got);self.assertNotIn('scale_axes',got)
            self.assertEqual(got['at'],fixture['at'])
            cases.append(dict(plan=bridge.flatten(p),operation=operation,expected=got))
        p,b,r=install(model='house_sconce');elements=copy.deepcopy(r['elements']);elements[0]['upper']['lights']['style']='pendants'
        changed,_=ops.apply(p,command('update',run=r['id'],elements=elements));self.assert_placed(changed)
        self.assertNotIn('model',changed['buildings'][0]['runs'][0]['elements'][0]['upper']['lights'])
        for style,model,message in [('sconces','house_pendant','Choose a wall lamp for sconces or a bar.'),('pendants','house_sconce','Choose a ceiling lamp for pendants.')]:
            p,b,r=install(style);elements=copy.deepcopy(r['elements']);elements[0]['upper']['lights']['model']=model
            with self.assertRaisesRegex(ValueError,message): ops.apply(p,command('update',run=r['id'],elements=elements))
        code,output=run_node(PRELUDE+r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
window.twinManifest=JSON.parse(readFileSync(input.root+'/twin_library/manifest.json'));
const {modelFrame}=await import(file('static/twin/model_anchors.js'));
for(const c of input.cases){
 const got=applyLocal(c.plan,c.operation);assert.ok(got);assert.deepEqual(got.plan.light_fixtures['light.vanity'][0],c.expected);
 const p=structuredClone(c.plan),f=p.light_fixtures['light.vanity'][0];f.model_frame=modelFrame(window.twinManifest[f.model]);
 const served=applyLocal(p,c.operation).plan.light_fixtures['light.vanity'][0];
 assert.deepEqual(served.model_frame,modelFrame(window.twinManifest.house_sconce),'model swap replaces derived served frame');
}
""",dict(root=Path(__file__).resolve().parents[1].as_posix(),cases=cases))
        self.assertEqual(code,0,output)

    def test_uncached_model_keeps_run_and_bake_stamps_without_mutation(self):
        p,b,r=install();r['elements'][0]['upper']['lights']['model']='polyhaven:import-x'
        code,output=run_node(PRELUDE+r"""
const {runError}=await import(file('static/twin/kitchen_runs.js'));
const {keyInputs}=await import(file('static/twin/bake/key_inputs.js'));
const p=input.plan,b=p.buildings[0],r=b.runs[0],before=structuredClone(p);
const expected=keyInputs({plan:p}).generator;
assert.equal(runError(b,r),null);assert.deepEqual(p,before);
delete r.elements[0].upper.lights.model;
assert.equal(keyInputs({plan:p}).generator,expected);assert.ok(expected.includes('+bath-1'));assert.ok(expected.includes('+runs-1'));
""",dict(root=Path(__file__).resolve().parents[1].as_posix(),plan=bridge.flatten(p)))
        self.assertEqual(code,0,output)

    def test_low_ceiling_drop_and_fit_note(self):
        p,b,r=install('pendants');room=twin_runs.run_frame(b,r)['room'];room.update(flat_ceiling=True,ceiling=6)
        self.assertAlmostEqual(bath.mirror_fixtures(p,b,r,0)[0]['pendant_drop_ft'],9/12)
        self.assertTrue(any(i['kind']=='lights' for i in twin_runs.run_fit(b,r)))
        frame=twin_fixtures.attach_model_frames(p['light_fixtures'])['light.vanity'][0]['model_frame']
        self.assertIn('cord',frame,'live and served plans carry the cord metadata used by the renderer')

    def test_lights_card_model_swap_updates_mirror_and_survives_replace(self):
        p,b,r=install('bar')
        code,output=run_node(PRELUDE+r"""
const manifest=JSON.parse(readFileSync(input.root+'/twin_library/manifest.json'));window.twinManifest=manifest;
globalThis.fetch=async url=>{const id=String(url).split('/').at(-1);return {ok:true,json:async()=>manifest[id]?{...manifest[id],id}:[],text:async()=>''};};
const {fixtureCard}=await import(file('static/twin/editor/fixtures.js'));
const p=input.plan,operations=[],errors=[],slots=[],selected={...manifest.house_sconce,id:'house_sconce'};
const library={selected:()=>selected,onSelect:()=>()=>{},reveal:async()=>{}};
const card=fixtureCard({entity_id:'light.vanity',getPlan:()=>p,canEdit:()=>true,op:async o=>operations.push(o),library,report:e=>errors.push(e),ownSlot:s=>slots.push(s)});document.body.append(card);
assert.ok(card.textContent.includes('Changes every lamp on this mirror'));
const use=card.querySelector('[data-library-slot="Model"] [data-slot-use]');assert.ok(use);assert.equal(use.disabled,false);
fire(use,'click');for(let i=0;i<10;i++)await new Promise(resolve=>setTimeout(resolve,0));
assert.equal(errors.length,0,errors.map(e=>e.message).join(','));assert.equal(operations.length,1);
const batch=operations[0];assert.equal(batch.op,'batch');assert.equal(batch.ops.at(-1).elements[0].upper.lights.model,'house_sconce');
console.log('BATCH '+JSON.stringify(batch));for(const slot of slots)slot.dispose?.();
""",dict(root=Path(__file__).resolve().parents[1].as_posix(),plan=bridge.flatten(p)))
        self.assertEqual(code,0,output)
        operation=json.loads(next(line[6:] for line in output.splitlines() if line.startswith('BATCH ')))
        changed,_=ops.apply(p,operation)
        replaced,_=ops.apply(changed,command('update',run=r['id'],at=r['at']+1))
        self.assertEqual(replaced['light_fixtures']['light.vanity'][0]['model'],'house_sconce')
        self.assertNotIn('scale_axes',replaced['light_fixtures']['light.vanity'][0])

    def test_room_ceiling_override_follow_pass(self):
        # Room ceilings can arrive in a composed/imported plan; the hand editor
        # exposes the level ceiling. Exercise the same post-op pass for both.
        p,b,r=install('pendants');before=bath.placement_snapshot(p,b['id'])
        twin_runs.run_frame(b,r)['room'].update(flat_ceiling=True,ceiling=7)
        bath.follow_placements(before,p,b['id']);self.assert_placed(p)
        code,output=run_node(PRELUDE+r"""
const {mirrorPlacementSnapshot,followMirrorPlacements,mirrorFixtures}=await import(file('static/twin/editor/bath_lights.js'));
const p=input.plan,b=p.buildings[0],r=b.runs[0],before=mirrorPlacementSnapshot(p,b.id);
b.rooms.find(r=>r.id==='left').ceiling=8;
assert.ok(followMirrorPlacements(before,p,b.id));
const lights=r.elements[0].upper.lights;
assert.deepEqual(p.light_fixtures[lights.entity],mirrorFixtures(p,b,r,0).map((f,i)=>({...f,id:lights.ids[i]})));
""",dict(root=Path(__file__).resolve().parents[1].as_posix(),plan=bridge.flatten(p)))
        self.assertEqual(code,0,output)

    def test_unlit_building_skips_placement_work(self):
        p,b,r=vanity()
        with patch.object(bath,'mirror_fixtures',side_effect=AssertionError('unlit mirror must not be measured')):
            self.assertEqual(bath.placement_snapshot(p),{})
            bath.follow_placements({},p)

    def test_identical_lit_mirrors_reordered_follow_their_owned_ids(self):
        p,b,r=install()
        second=copy.deepcopy(r['elements'][0]);second['upper']['lights']['ids']=[f'fixture:00000000-0000-4000-8000-{i:012d}' for i in (3,4)]
        r['elements'].append(second)
        for fid,fixture in zip(second['upper']['lights']['ids'],bath.mirror_fixtures(p,b,r,1)):
            p['light_fixtures']['light.vanity'].append({**fixture,'id':fid})
        bath.follow_run(p,b,r)
        operation=command('update',run=r['id'],elements=list(reversed(copy.deepcopy(r['elements']))))
        changed,_=ops.apply(p,operation);cb=changed['buildings'][0];cr=cb['runs'][0]
        for i,e in enumerate(cr['elements']):
            for fid,expected in zip(e['upper']['lights']['ids'],bath.mirror_fixtures(changed,cb,cr,i)):
                self.assertEqual(next(f for f in changed['light_fixtures']['light.vanity'] if f['id']==fid),{**expected,'id':fid})
        self.assertNotEqual(changed['light_fixtures'],p['light_fixtures'])
        code,output=run_node(PRELUDE+r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {mirrorFixtures}=await import(file('static/twin/editor/bath_lights.js'));
const got=applyLocal(input.plan,input.operation);assert.ok(got);
const p=got.plan,b=p.buildings[0],r=b.runs[0];
for(const [i,e] of r.elements.entries())for(const [slot,expected] of mirrorFixtures(p,b,r,i).entries()){
 const id=e.upper.lights.ids[slot];assert.deepEqual(p.light_fixtures['light.vanity'].find(f=>f.id===id),{...expected,id});
}
""",dict(root=Path(__file__).resolve().parents[1].as_posix(),plan=bridge.flatten(p),operation=operation))
        self.assertEqual(code,0,output)

    def test_models_and_pendant_basin_centres(self):
        for style,model,n in [('sconces','house_sconce',2),('bar','house_vanity_bar',1),('pendants','house_pendant',1)]:
            p,b,r=vanity(); fs=bath.mirror_fixtures(p,b,r,0,style)
            self.assertEqual(len(fs),n)
            for i,f in enumerate(fs):
                self.assertEqual((f['shape'],f['model']),('model',model))
                twin_fixtures.validate({**f,'id':f'fixture:00000000-0000-4000-8000-{i+1:012d}'})
        for sinks in (1,2):
            p,b,r=vanity(sinks); f=twin_runs.run_frame(b,r); span=f['elements'][0]
            fixtures=bath.mirror_fixtures(p,b,r,0,'pendants')
            self.assertEqual(len(fixtures),sinks)
            centres=([sum([span['lo_ft'],span['hi_ft']])/2] if sinks==1 else
                [span['lo_ft']+(span['hi_ft']-span['lo_ft'])*q for q in (.25,.75)])
            for fixture,x in zip(fixtures,centres):
                self.assertAlmostEqual(fixture['at'][1],x)
                self.assertEqual(fixture['mount_normal'],[0,0,-1])

    def test_picker_validation_and_canonical_id(self):
        p,b,r=install()
        for value in ['house_tv','missing','../../file',14]:
            candidate={k:copy.deepcopy(v) for k,v in r.items() if k in (*twin_runs.FIELDS,'id')}; candidate['elements'][0]['upper']['lights']['model']=value
            self.assertEqual(twin_runs.record_error(candidate),'Choose a lamp model with a light point.')
        candidate={k:copy.deepcopy(v) for k,v in r.items() if k in (*twin_runs.FIELDS,'id')};candidate['elements'][0]['upper']['lights']['model']='polyhaven:house_sconce'
        self.assertIsNone(twin_runs.record_error(candidate))
        self.assertEqual(candidate['elements'][0]['upper']['lights']['model'],'house_sconce')
        with patch('services.twin_model_records.get',return_value=dict(object_kind='lamp',anchors=[])):
            self.assertEqual(twin_runs.record_error(candidate),'Choose a lamp model with a light point.')

    def test_follow_slide_width_move_order_missing_and_model(self):
        p,b,r=install(model='house_sconce'); initial=copy.deepcopy(p)
        for fields in [dict(at=9),dict(elements=[dict(type='vanity',width_in=60,upper=r['elements'][0]['upper'])]),
                dict(host=dict(wall='south',side='left'),at=8),dict(uppers=dict(bottom_in=50))]:
            changed,_=ops.apply(p,command('update',run=r['id'],**fields))
            cb=changed['buildings'][0]; cr=cb['runs'][0]; lights=cr['elements'][0]['upper']['lights']
            expected=bath.mirror_fixtures(changed,cb,cr,0,lights['style'])
            for old,fid,f in zip(p['light_fixtures']['light.vanity'],lights['ids'],expected):
                actual=next(v for v in changed['light_fixtures']['light.vanity'] if v['id']==fid)
                self.assertEqual(actual,{**f,'id':fid})
                self.assertEqual(actual['model'],'house_sconce')
            self.assertNotEqual(changed['light_fixtures'],p['light_fixtures'])
            self.assertEqual(p,initial,'operations leave their input intact')
        p['light_fixtures']['light.vanity'].pop()
        changed,_=ops.apply(p,command('update',run=r['id'],at=9))
        self.assertEqual(len(changed['light_fixtures']['light.vanity']),1,'missing owned ids never respawn')

    def test_run_model_only_edit_preserves_positions_for_argyle(self):
        p,b,r=install()
        p['light_fixtures']['light.vanity'][0]['at'][2]+=1
        elements=copy.deepcopy(r['elements']);elements[0]['upper']['lights']['model']='house_vanity_bar'
        changed,_=ops.apply(p,command('update',run=r['id'],elements=elements))
        self.assertEqual([v['at'] for v in changed['light_fixtures']['light.vanity']],[v['at'] for v in p['light_fixtures']['light.vanity']])
        self.assertTrue(all(v['model']=='house_vanity_bar' for v in changed['light_fixtures']['light.vanity']))

    def test_sink_count_follows_and_missing_ids_never_respawn(self):
        p,b,r=install('pendants'); fid=r['elements'][0]['upper']['lights']['ids'][0]
        elements=copy.deepcopy(r['elements']);elements[0].update(sinks=2,width_in=72)
        changed,_=ops.apply(p,command('update',run=r['id'],elements=elements))
        lights=changed['buildings'][0]['runs'][0]['elements'][0]['upper']['lights']
        self.assertEqual(len(lights['ids']),2);self.assertEqual(lights['ids'][0],fid)
        self.assertEqual(len(changed['light_fixtures']['light.vanity']),2)
        elements=copy.deepcopy(changed['buildings'][0]['runs'][0]['elements']);elements[0]['sinks']=1
        single,_=ops.apply(changed,command('update',run=r['id'],elements=elements))
        self.assertEqual([v['id'] for v in single['light_fixtures']['light.vanity']],[fid])
        for ids in ([fid],[]):
            missing=copy.deepcopy(p);missing['light_fixtures']['light.vanity']=[]
            missing['buildings'][0]['runs'][0]['elements'][0]['upper']['lights']['ids']=ids
            shifted,_=ops.apply(missing,command('update',run=r['id'],at=9))
            self.assertFalse(shifted.get('light_fixtures',{}).get('light.vanity'))

    def test_http_run_and_room_geometry_are_each_one_undo_round(self):
        from test_twin_house_save_stable import MemoryHouse,TestClient,main
        from test_twin_model_ops_more import _people
        from services import twin_store
        p,b,r=install('pendants')
        with MemoryHouse(p,persist=True):
            client=TestClient(main.app)
            for operation in [command('update',run=r['id'],at=9),command('update',run=r['id'],elements=[dict(type='vanity',width_in=60,upper=r['elements'][0]['upper'])]),
                    dict(op='set',building=b['id'],id='ground',field='ceiling',value=8),
                    dict(op='set',building=b['id'],id='middle',field='thickness',value=.75)]:
                before=copy.deepcopy(twin_store.current_model()); prior=twin_store.current_id()
                response=client.post('/api/house/editor/op',headers=_people()['parent'],json={'op':operation})
                self.assertEqual(response.status_code,200,response.text)
                after=copy.deepcopy(twin_store.current_model())
                self.assertNotEqual(after['light_fixtures'],before['light_fixtures'])
                twin_store.revert(prior);self.assertEqual(twin_store.current_model(),before)
                twin_store.revert(response.json()['round']);self.assertEqual(twin_store.current_model(),after)

    def test_js_picker_replacement_and_local_follow(self):
        p,b,r=install(); p['light_fixtures']['light.vanity'][0]['at'][2]+=1
        code,output=run_node(PRELUDE+r"""
window.twinManifest=JSON.parse(readFileSync(input.root+'/twin_library/manifest.json'));
const {mirrorLightBatch,mirrorFixtures}=await import(file('static/twin/editor/bath_lights.js'));
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {recordError,FIELDS}=await import(file('static/twin/kitchen_runs.js'));
const p=input.plan,b=p.buildings[0],r=b.runs[0];
const pick=mirrorLightBatch(p,b,r,0,'model',{model:'polyhaven:house_vanity_bar'});
assert.equal(pick.op,'batch');assert.equal(pick.ops.filter(o=>o.op==='update_light_fixture').length,2);
assert.ok(pick.ops.slice(0,-1).every(o=>!('at' in o.change)),'picker keeps positions');
const elements=pick.ops.at(-1).elements;
assert.equal(elements[0].upper.lights.model,'house_vanity_bar');
const changed={...r,elements};
const replace=mirrorLightBatch(p,b,changed,0,'replace');
assert.ok(replace.ops.filter(o=>o.op==='update_light_fixture').every(o=>o.change.model==='house_vanity_bar'));
const style=mirrorLightBatch(p,b,changed,0,'add',{style:'bar',entity:'light.vanity'});
assert.equal(style.ops.at(-1).elements[0].upper.lights.model,'house_vanity_bar');
const incompatible=mirrorLightBatch(p,b,changed,0,'add',{style:'pendants',entity:'light.vanity'});
assert.ok(!('model' in incompatible.ops.at(-1).elements[0].upper.lights));
assert.ok(incompatible.ops.filter(o=>o.op==='add_light_fixture').every(o=>o.fixture.model==='house_pendant'));

for(const model of ['../../bad',42]){
 const bad=Object.fromEntries(Object.entries(structuredClone(r)).filter(([k])=>[...FIELDS,'id'].includes(k)));bad.elements[0].upper.lights.model=model;
 assert.equal(recordError(bad),'Choose a lamp model with a light point.');
}
const canonical=Object.fromEntries(Object.entries(structuredClone(r)).filter(([k])=>[...FIELDS,'id'].includes(k)));canonical.elements[0].upper.lights.model='polyhaven:house_sconce';
assert.equal(recordError(canonical),null);assert.equal(canonical.elements[0].upper.lights.model,'house_sconce');
const moved=applyLocal(p,{op:'update_run',building:b.id,run:r.id,at:r.at+1});assert.ok(moved);
const mb=moved.plan.buildings[0],mr=mb.runs[0];
assert.deepEqual(moved.plan.light_fixtures['light.vanity'],mirrorFixtures(moved.plan,mb,mr,0).map((f,i)=>({...f,id:r.elements[0].upper.lights.ids[i]})));
const swap=applyLocal(p,{op:'update_run',building:b.id,run:r.id,elements:pick.ops.at(-1).elements});assert.ok(swap);
assert.deepEqual(swap.plan.light_fixtures['light.vanity'].map(f=>f.at),p.light_fixtures['light.vanity'].map(f=>f.at));
assert.ok(swap.plan.light_fixtures['light.vanity'].every(f=>f.model==='house_vanity_bar'));
console.log('PICK '+JSON.stringify(pick));
""",dict(root=Path(__file__).resolve().parents[1].as_posix(),plan=bridge.flatten(p)))
        self.assertEqual(code,0,output)
        batch=json.loads(next(line[5:] for line in output.splitlines() if line.startswith('PICK ')))
        changed,_=ops.apply(p,batch)
        self.assertEqual([v['at'] for v in changed['light_fixtures']['light.vanity']],[v['at'] for v in p['light_fixtures']['light.vanity']])
        self.assertTrue(all(v['model']=='house_vanity_bar' for v in changed['light_fixtures']['light.vanity']))

    def test_real_card_lamp_slot_filters_and_batches(self):
        p,b,r=install()
        code,output=run_node(PRELUDE+r"""
const manifest=JSON.parse(readFileSync(input.root+'/twin_library/manifest.json'));
window.twinManifest=manifest;
globalThis.fetch=async url=>{
 const id=String(url).split('/').at(-1),data=manifest[id]?{...manifest[id],id}:{models:Object.entries(manifest).filter(([,v])=>v.kind==='model').map(([id,v])=>({...v,id})),imports:[]};
 return {ok:true,status:200,json:async()=>data,text:async()=>JSON.stringify(data)};
};
const {drawRunShelf}=await import(file('static/twin/editor/run_shelf.js'));
const p=input.plan,b=p.buildings[0],r=b.runs[0],slots=[],ops=[],errors=[];
let selected={...manifest.house_tv,id:'house_tv'},refresh=()=>{};
const library={selected:()=>selected,onSelect:fn=>{refresh=fn;return()=>{};},reveal:async()=>{}};
const host=document.createElement('div');document.body.append(host);
drawRunShelf(host,{kind:'run',building:b,piece:r},{getPlan:()=>p,getKit:()=>({manifest}),canEdit:()=>true,queue:fn=>fn(),op:async o=>ops.push(o),report:e=>errors.push(e),library,ownSlot:s=>slots.push(s)});
await new Promise(resolve=>setTimeout(resolve,0));
const slot=host.querySelector('[data-library-slot="Fixture model"]');assert.ok(slot);assert.ok(slot.textContent.includes('Built-in fixture'));
const use=slot.querySelector('[data-slot-use]');assert.ok(use.disabled,'non-lamp is refused');
for(const [id,valid] of [['house_vanity_bar',true],['house_pendant',false],['house_tv',false]]){
 selected={...manifest[id],id};for(const own of slots)own.refresh?.();assert.equal(use.disabled,!valid);
}
selected={...manifest.house_vanity_bar,id:'house_vanity_bar'};for(const own of slots)own.refresh?.();
fire(use,'click');for(let i=0;i<10;i++)await new Promise(resolve=>setTimeout(resolve,0));
assert.equal(errors.length,0,errors.map(e=>e.message).join(','));assert.equal(ops.length,1);assert.equal(ops[0].op,'batch');
assert.equal(ops[0].ops.filter(o=>o.op==='update_light_fixture').length,2);
assert.equal(ops[0].ops.at(-1).elements[0].upper.lights.model,'house_vanity_bar');
assert.ok(ops[0].ops.slice(0,-1).every(o=>!('at' in o.change)));
for(const slot of slots)slot.dispose?.();
""",dict(root=Path(__file__).resolve().parents[1].as_posix(),plan=bridge.flatten(p)))
        self.assertEqual(code,0,output)

    def test_glb_draw_sources_and_selective_keys(self):
        code,output=run_node(PRELUDE+r"""
const T=await import('three'),{GLTFLoader}=await import('three/addons/loaders/GLTFLoader.js');
const {buildFixtureModels}=await import(file('static/twin/fixture_models.js'));
const {modelLightSources,fixtureModelTransform,copyPoint}=await import(file('static/twin/model_anchors.js'));
const {keyInputs}=await import(file('static/twin/bake/key_inputs.js'));
registerHooks({load(url,ctx,next){
 if(url.endsWith('/bake/key_inputs.js?vanity-baseline'))return {format:'module',shortCircuit:true,source:input.oldKeys};
 return next(url,ctx);
}});
const {keyInputs:oldKeyInputs}=await import(file('static/twin/bake/key_inputs.js')+'?vanity-baseline');
const {disposeObject}=await import(file('static/twin/twin_library.js'));
const manifest=JSON.parse(readFileSync(input.root+'/twin_library/manifest.json'));
for(const [model,extra] of [['house_vanity_bar',{scale_axes:[2,1,1]}],['house_pendant',{pendant_drop_ft:1.5}]]){
 const raw=readFileSync(input.root+'/twin_library/bundled/'+model+'.glb');
 const gltf=await new Promise((resolve,reject)=>new GLTFLoader().parse(raw.buffer.slice(raw.byteOffset,raw.byteOffset+raw.byteLength),'',resolve,reject));
 gltf.scene.traverse(m=>{if(m.isMesh){m.userData.partKey=m.material.name;m.material.userData.partKey=m.material.name;}});
 const f={id:'fixture:a',shape:'model',ref:'absolute',model,at:[5,6,8],mount_normal:model==='house_pendant'?[0,0,-1]:[0,-1,0],model_frame:manifest[model],...extra};
 const p={site:{},buildings:[],light_fixtures:{'light.vanity':[f]}};
 const built=buildFixtureModels(p,{manifest},'high',{load:async()=>gltf.scene});await built.ready;
 try{
  const entry=built.entries.get(f.id);assert.ok(entry.model);
  const sources=modelLightSources(f,f.model_frame);assert.equal(sources.length,1);
  if(model==='house_vanity_bar'){
    assert.equal(sources[0].shape,'line');assert.ok(Math.abs(Math.hypot(...sources[0].path[0].map((v,i)=>v-sources[0].path[1][i]))-46/12)<1e-6);
    const tr=fixtureModelTransform(f,f.model_frame);assert.deepEqual(tr.scale,[2,1,1]);
  }else{
    assert.equal(sources[0].shape,'point');assert.ok(Math.abs(sources[0].at[2]-(8-1.5+3.5/12))<1e-6);
    const ys=[];entry.model.traverse(m=>{if(m.isMesh){const a=m.geometry.attributes.position;for(let i=0;i<a.count;i++)ys.push(a.getY(i));}});
    assert.ok(Math.abs(Math.max(...ys)-1.5*.3048)<1e-6,'canopy is on ceiling');assert.ok(Math.abs(Math.min(...ys))<1e-6);
    const shade=[];entry.model.traverse(m=>{if(m.isMesh&&m.userData.partKey==='Diffuser'){const a=m.geometry.attributes.position;for(let i=0;i<a.count;i++)shade.push(a.getY(i));}});
    assert.ok(Math.abs(Math.max(...shade)-7*.0254)<1e-6,'shade stays seven inches high');
  }
  const keys=keyInputs({plan:p,kit:{manifest}});assert.ok(keys.generator.includes('+vanity-fixtures-1'));
 }finally{disposeObject(built.group);}
}
for(const plan of [
 {buildings:[],light_fixtures:{'light.test':[{shape:'model',model:'house_sconce',at:[1,1,1]}]}},
 {buildings:[{items:[{asset:'polyhaven:house_sconce'}]}]},
 {buildings:[],site:{furniture:[{asset:'house_sconce'}]}}
])assert.ok(keyInputs({plan}).generator.includes('+vanity-lamps-2'),'sconce fixture/porch item/piece host invalidates the old bake');
const bare={site:{},buildings:[],light_fixtures:{'light.vanity':[{id:'a',shape:'point',at:[0,0,1]}]}};
assert.equal(keyInputs({plan:bare}).generator.includes('+vanity-fixtures-1'),false);
assert.deepEqual(keyInputs({plan:bare}),oldKeyInputs({plan:bare}),'bare fixtures retain all previous key inputs');
""",dict(root=Path(__file__).resolve().parents[1].as_posix(),oldKeys=subprocess.check_output(['git','show','bf45f1b0:chauffeur/static/twin/bake/key_inputs.js'],encoding='utf-8')))
        self.assertEqual(code,0,output)

    def test_js_python_parity(self):
        cases=[]
        for style,width,mirror,ceiling,sinks in [('sconces',60,24,9,1),('sconces',36,36,9,1),
                ('bar',60,40,9,1),('bar',60,40,6,1),('pendants',36,30,6,1),('pendants',36,30,8,1),('pendants',72,68,10,2)]:
            p,b,r=vanity(sinks);r['elements'][0].update(width_in=width,upper=dict(type='mirror',width_in=mirror))
            b['position']=[3,4];b['rotation']=37;b['base']=2
            for room in b['rooms']:room.update(flat_ceiling=True,ceiling=ceiling)
            expected=bath.mirror_fixtures(p,b,r,0,style)
            r['elements'][0]['upper']['lights']=dict(style=style,entity='light.vanity',ids=[])
            cases.append(dict(plan=bridge.flatten(p),style=style,expected=expected,fit=twin_runs.run_fit(b,r)))
        code,output=run_node(PRELUDE+r"""
window.twinManifest=JSON.parse(readFileSync(input.root+'/twin_library/manifest.json'));
const {mirrorFixtures}=await import(file('static/twin/editor/bath_lights.js'));
const {runFit}=await import(file('static/twin/kitchen_runs.js'));
const close=(a,b)=>{if(typeof a==='number')assert.ok(Math.abs(a-b)<1e-8,`${a} != ${b}`);
else if(Array.isArray(a)){assert.equal(a.length,b.length);a.forEach((v,i)=>close(v,b[i]));}
else if(a&&typeof a==='object'){assert.deepEqual(Object.keys(a).sort(),Object.keys(b).sort());for(const k in a)close(a[k],b[k]);}
else assert.equal(a,b);};
for(const c of input.cases){const b=c.plan.buildings[0];close(mirrorFixtures(c.plan,b,b.runs[0],0,c.style),c.expected);close(runFit(b,b.runs[0]),c.fit);}
""",dict(root=Path(__file__).resolve().parents[1].as_posix(),cases=cases))
        self.assertEqual(code,0,output)

if __name__=='__main__': unittest.main()
