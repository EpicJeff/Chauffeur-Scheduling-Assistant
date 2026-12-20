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
        elements=copy.deepcopy(r['elements']);elements[0]['upper']['lights']['model']='house_pendant'
        changed,_=ops.apply(p,command('update',run=r['id'],elements=elements))
        self.assertEqual([v['at'] for v in changed['light_fixtures']['light.vanity']],[v['at'] for v in p['light_fixtures']['light.vanity']])
        self.assertTrue(all(v['model']=='house_pendant' for v in changed['light_fixtures']['light.vanity']))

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

    def test_http_slide_and_width_are_each_one_undo_round(self):
        from test_twin_house_save_stable import MemoryHouse,TestClient,main
        from test_twin_model_ops_more import _people
        from services import twin_store
        p,b,r=install()
        with MemoryHouse(p,persist=True):
            client=TestClient(main.app)
            for fields in [dict(at=9),dict(elements=[dict(type='vanity',width_in=60,upper=r['elements'][0]['upper'])])]:
                before=copy.deepcopy(twin_store.current_model()); prior=twin_store.current_id()
                response=client.post('/api/house/editor/op',headers=_people()['parent'],json={'op':command('update',run=r['id'],**fields)})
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
const pick=mirrorLightBatch(p,b,r,0,'model',{model:'polyhaven:house_pendant'});
assert.equal(pick.op,'batch');assert.equal(pick.ops.filter(o=>o.op==='update_light_fixture').length,2);
assert.ok(pick.ops.slice(0,-1).every(o=>!('at' in o.change)),'picker keeps positions');
const elements=pick.ops.at(-1).elements;
assert.equal(elements[0].upper.lights.model,'polyhaven:house_pendant');
const changed={...r,elements};
const replace=mirrorLightBatch(p,b,changed,0,'replace');
assert.ok(replace.ops.filter(o=>o.op==='update_light_fixture').every(o=>o.change.model==='polyhaven:house_pendant'));
const style=mirrorLightBatch(p,b,changed,0,'add',{style:'bar',entity:'light.vanity'});
assert.equal(style.ops.at(-1).elements[0].upper.lights.model,'polyhaven:house_pendant');
for(const model of ['house_tv','missing',42]){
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
assert.ok(swap.plan.light_fixtures['light.vanity'].every(f=>f.model==='house_pendant'));
console.log('PICK '+JSON.stringify(pick));
""",dict(root=Path(__file__).resolve().parents[1].as_posix(),plan=bridge.flatten(p)))
        self.assertEqual(code,0,output)
        batch=json.loads(next(line[5:] for line in output.splitlines() if line.startswith('PICK ')))
        changed,_=ops.apply(p,batch)
        self.assertEqual([v['at'] for v in changed['light_fixtures']['light.vanity']],[v['at'] for v in p['light_fixtures']['light.vanity']])
        self.assertTrue(all(v['model']=='house_pendant' for v in changed['light_fixtures']['light.vanity']))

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
for(const [id,valid] of [['house_pendant',true],['house_tv',false]]){
 selected={...manifest[id],id};for(const own of slots)own.refresh?.();assert.equal(use.disabled,!valid);
}
selected={...manifest.house_pendant,id:'house_pendant'};for(const own of slots)own.refresh?.();
fire(use,'click');for(let i=0;i<10;i++)await new Promise(resolve=>setTimeout(resolve,0));
assert.equal(errors.length,0,errors.map(e=>e.message).join(','));assert.equal(ops.length,1);assert.equal(ops[0].op,'batch');
assert.equal(ops[0].ops.filter(o=>o.op==='update_light_fixture').length,2);
assert.equal(ops[0].ops.at(-1).elements[0].upper.lights.model,'house_pendant');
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
const bare={site:{},buildings:[],light_fixtures:{'light.vanity':[{id:'a',shape:'point',at:[0,0,1]}]}};
assert.equal(keyInputs({plan:bare}).generator.includes('+vanity-fixtures-1'),false);
assert.deepEqual(keyInputs({plan:bare}),oldKeyInputs({plan:bare}),'bare fixtures retain all previous key inputs');
""",dict(root=Path(__file__).resolve().parents[1].as_posix(),oldKeys=subprocess.check_output(['git','show','HEAD:chauffeur/static/twin/bake/key_inputs.js'],encoding='utf-8')))
        self.assertEqual(code,0,output)

    def test_js_python_parity(self):
        cases=[]
        for style,width,mirror,ceiling,sinks in [('sconces',60,24,9,1),('sconces',36,36,9,1),
                ('bar',60,40,9,1),('bar',60,40,6,1),('pendants',36,30,8,1),('pendants',72,68,10,2)]:
            p,b,r=vanity(sinks);r['elements'][0].update(width_in=width,upper=dict(type='mirror',width_in=mirror))
            b['position']=[3,4];b['rotation']=37;b['base']=2
            for room in b['rooms']:room.update(flat_ceiling=True,ceiling=ceiling)
            expected=bath.mirror_fixtures(p,b,r,0,style)
            cases.append(dict(plan=bridge.flatten(p),style=style,expected=expected))
        code,output=run_node(PRELUDE+r"""
window.twinManifest=JSON.parse(readFileSync(input.root+'/twin_library/manifest.json'));
const {mirrorFixtures}=await import(file('static/twin/editor/bath_lights.js'));
const close=(a,b)=>{if(typeof a==='number')assert.ok(Math.abs(a-b)<1e-8,`${a} != ${b}`);
else if(Array.isArray(a)){assert.equal(a.length,b.length);a.forEach((v,i)=>close(v,b[i]));}
else if(a&&typeof a==='object'){assert.deepEqual(Object.keys(a).sort(),Object.keys(b).sort());for(const k in a)close(a[k],b[k]);}
else assert.equal(a,b);};
for(const c of input.cases){const b=c.plan.buildings[0];close(mirrorFixtures(c.plan,b,b.runs[0],0,c.style),c.expected);}
""",dict(root=Path(__file__).resolve().parents[1].as_posix(),cases=cases))
        self.assertEqual(code,0,output)

if __name__=='__main__': unittest.main()
