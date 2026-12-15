"""Resolved offsets reach the effect drop, fire emitters and bake signature."""
from pathlib import Path
import sys
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const THREE=await import('three');
const {resolveFixture,resolveEmitters,emitterSignature}=await import(file('static/twin/live/emitters.js'));
const {bakeLights}=await import(file('static/twin/bake/runtime.js'));
const {buildEffects}=await import(file('static/twin/effects/index.js'));
const {effectLanding,rippleSources}=await import(file('static/twin/effects/water_ripples.js'));
const close=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} != ${b}`);
await test('lifted_spot_drag_and_repeated_paste_keep_stored_z',async()=>{
 const {createGizmo}=await import(file('static/twin/editor/gizmo.js'));
 const {createTypedValue}=await import(file('static/twin/editor/typed_value.js'));
 const {createClipboard}=await import(file('static/twin/editor/clipboard.js'));
 const {createSelection}=await import(file('static/twin/editor/selection.js'));
 const f={id:'fixture:00000000-0000-4000-8000-000000000001',shape:'spot',ref:'ground',at:[5,5,0],aim:[6,5,0]};
 const p={buildings:[],site:{lot:[[0,0],[50,0],[50,50],[0,50]],beds:[{polygon:[[0,0],[30,0],[30,30],[0,30]]}]},light_fixtures:{'light.a':[f]}};
 const camera=new THREE.OrthographicCamera(-20,20,20,-20,.01,1000);camera.position.set(0,100,.001);camera.lookAt(0,0,0);camera.updateMatrixWorld(true);
 const canvas=document.createElement('canvas'),layer=document.createElement('div');document.body.append(canvas,layer);
 canvas.getBoundingClientRect=()=>({left:0,top:0,right:1000,bottom:1000,width:1000,height:1000});
 const event=p=>{const v=new THREE.Vector3(p[0]*.3048,p[2]*.3048,-p[1]*.3048).project(camera);return {clientX:(v.x+1)*500,clientY:(1-v.y)*500,button:0};};
 let operation;const selected={kind:'light_fixture',id:f.id,entity_id:'light.a'};
 const gizmo=createGizmo({view:{camera,renderer3:{domElement:canvas},controls:new THREE.EventDispatcher(),groups:{levels:{}}},layer,
   typed:createTypedValue(layer),getPlan:()=>p,getSelection:()=>selected,getTool:()=> 'move',op:o=>{operation=o;}});
 for(const delta of [3,-3]){
   gizmo.draw();const h=gizmo.handles().find(h=>h.kind==='gizmo_move_x');assert.ok(h);close(h.centre[2],.27);
   assert.ok(gizmo.begin(event(h.at),h));gizmo.update(event([h.at[0]+delta,h.at[1],h.at[2]]));await gizmo.commit();
   assert.equal(operation.change.at[2],0);Object.assign(f,operation.change);close(resolveFixture(f,p).at[2],.27);
 }
 assert.deepEqual(f.at,[5,5,0]);assert.deepEqual(f.aim,[6,5,0]);
 const selection=createSelection();let ops;
 const clipboard=createClipboard({getPlan:()=>p,getModel:()=>p,selection,applyBatch:async rows=>{ops=rows;}});
 for(let i=0;i<3;i++){
   const current=p.light_fixtures['light.a'].at(-1),ref={kind:'light_fixture',pieceId:current.id};
   assert.equal(clipboard.copy([ref]).ok,true);
   assert.equal((await clipboard.paste({mode:1,target:{kind:'ground'},point:[10+i,10]})).ok,true);
   const pasted=ops[0].fixture;assert.equal(pasted.at[2],0);assert.equal(pasted.aim[2],0);
   close(resolveFixture(pasted,p).at[2],.27);p.light_fixtures['light.a'].push(pasted);
 }
});
const plan={buildings:[],site:{lot:[[0,0],[50,0],[50,50],[0,50]],pool:{id:'pool',polygon:[[0,0],[30,0],[30,30],[0,30]]}}};
const line={id:'line',shape:'line',ref:'absolute',path:[[5,5,4],[15,5,4]],facing:'out'};
for(const f of [{id:'point',shape:'point',ref:'absolute',at:[10,10,4]},line,{...line,snap:{host:{kind:'pool',id:'pool'},edge:{from:[0,0],to:[30,0]},t0:0,t1:1}}])await test('offset_resolves_'+f.shape+'_'+!!f.snap,()=>{
 const input={...f,offset_ft:-1},before=JSON.stringify(input),base=resolveFixture(f,plan),moved=resolveFixture(input,plan);
 const a=base.path||[base.at],b=moved.path||[moved.at];a.forEach((p,i)=>{close(b[i][0],p[0]);close(b[i][1],p[1]);close(b[i][2],p[2]-1);});assert.equal(JSON.stringify(input),before);
});
await test('offset_reaches_light_bake_key_and_fire_emitters',()=>{
 const p={...plan,light_fixtures:{'light.a':[{...line,offset_ft:0}]}},layout={markers:[],...p};
 const first=bakeLights(layout,null,p)[0],before=emitterSignature(resolveEmitters(layout,{},p));p.light_fixtures['light.a'][0].offset_ft=2;
 const second=bakeLights(layout,null,p)[0];assert.notEqual(second.signature,first.signature);assert.notEqual(emitterSignature(resolveEmitters(layout,{},p)),before);
 const fire={id:'fire',type:'fire',shape:'point',ref:'absolute',at:[10,10,0]},base=resolveEmitters({}, {}, {...plan,effect_fixtures:[fire]})[0];
 const raised=resolveEmitters({}, {}, {...plan,effect_fixtures:[{...fire,offset_ft:3}]})[0];close(raised.at[2],base.at[2]+3);
});
await test('yard_lift_invalidates_bake_and_live_keys_and_keeps_jitter_above_slab',async()=>{
 const {cheapSignatures}=await import(file('static/twin/bake/freshness.js'));
 const {emitterSamples}=await import(file('static/twin/bake/fixture_terms.js'));
 const {layoutKey}=await import(file('static/twin/live/live.js'));
 const f={id:'ground',shape:'spot',ref:'ground',at:[5,5,0],aim:[6,6,3]};
 const p={buildings:[],site:{},light_fixtures:{'light.a':[f]}},layout={markers:[],light_fixtures:p.light_fixtures};
 const keys=()=>{const lights=bakeLights(layout,null,p);return {signature:lights[0].signature,
   cheap:cheapSignatures(lights,null),live:layoutKey(layout,p)};};
 const before=keys();p.site.beds=[{polygon:[[0,0],[10,0],[10,10],[0,10]]}];const after=keys();
 for(const k of Object.keys(before))assert.notDeepEqual(before[k],after[k],k+' changes for resolved lift');
 const e=resolveEmitters(layout,{},p)[0];close(e.at[2],.27);
 assert.ok(emitterSamples([e]).every(s=>s.source.y>.12*.3048),'every jittered bake source clears the bed');
 p.site.beds[0].elevation=.4;const higher=keys();
 for(const k of Object.keys(after))assert.notDeepEqual(after[k],higher[k],k+' changes for slab elevation edit');
});
for(const type of ['waterfall','sheer'])await test(type+'_drop_and_ripple_landing_use_offset_height',()=>{
 const f={...line,type,size_min:1,size_max:1},p={...plan,effect_fixtures:[f]},base=buildEffects(p,{editor:true}).fixtures[0];
 f.offset_ft=2;const moved=buildEffects(p,{editor:true}).fixtures[0];close(moved.position[2],base.position[2]+2);
 const bounds=row=>new THREE.Box3().setFromObject(row.group),a=bounds(base),b=bounds(moved);
 close(b.max.y,a.max.y+2);close(b.min.y,a.min.y);close(b.min.y,effectLanding(p,moved.position).height);
 assert.equal(rippleSources(p)[0].id,'pool');
 f.drop_ft=moved.position[2]-effectLanding(p,moved.position).height;assert.equal(rippleSources(p).length,1);
 f.offset_ft=0;assert.equal(rippleSources(p).length,0,'manual drop hits water only at offset launch height');
});
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(output)
    sys.exit(code if code is not None else 1)
