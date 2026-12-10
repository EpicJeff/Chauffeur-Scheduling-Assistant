"""Execute the editor preview against the real resolver, pool and glow modules."""
from pathlib import Path
import sys
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const THREE=await import('three');
const {mountLightPreview}=await import(file('static/twin/editor/light_preview.js'));
const {resolveEmitters}=await import(file('static/twin/live/emitters.js'));
const FT=.3048;
function setup(tier='low',compile=null){
 let plan={buildings:[],site:{},light_fixtures:{'light.demo':[
  {id:'point',shape:'point',ref:'absolute',at:[1,2,3]},
  {id:'spot',shape:'spot',ref:'absolute',at:[2,3,4],aim:[5,6,0],cone_deg:40,softness:.4},
  {id:'area',shape:'area',ref:'absolute',at:[3,4,5],size_ft:[2,3],facing:'down',rotation_deg:35},
  {id:'line',shape:'line',ref:'absolute',path:[[0,0,6],[4,0,6],[4,4,6]],width_in:.5,facing:'down'}]},light_fixtures_meta:{'light.demo':{output_lm:1200}}};
 const view={scene:new THREE.Scene(),tier,groups:{levels:{}},camera:new THREE.PerspectiveCamera(),frameSteps:new Set(),renderer3:{domElement:{parentElement:new THREE.EventDispatcher()}},emitterGain:2};
 if(compile)view.renderer3.compileAsync=compile;
 const signal=new AbortController();let changed=0;
 const preview=mountLightPreview(view,{getPlan:()=>plan,getLayout:()=>plan,signal:signal.signal});
 preview.onChange(()=>changed++);
 const frame=()=>{for(const step of view.frameSteps)step(0);};
 const lights=()=>view.scene.children.filter(o=>o.isLight);
 const active=type=>lights().find(o=>o[type]&&o.intensity>0);
 return {view,preview,frame,lights,active,signal,get plan(){return plan;},replace:p=>plan=p,changes:()=>changed};
}
await test('no preview creates no pool, glow, frame work or plan writes',()=>{
 const s=setup(),before=structuredClone(s.plan);s.preview.set('point',false);s.preview.all(false);s.frame();
 assert.equal(s.lights().length,0);assert.equal(s.view.scene.children.length,0);assert.equal(s.view.frameSteps.size,0);
 assert.deepEqual(s.plan,before);s.preview.stop();
});
await test('idle rebuild events never traverse; first switch binds the current scene',()=>{
 const s=setup();let traversals=0;const traverse=s.view.scene.traverse;
 s.view.scene.traverse=function(fn){traversals++;return traverse.call(this,fn);};
 const rebuild=()=>{for(const type of ['twinrebuilt','twinyardrebuilt'])s.view.renderer3.domElement.parentElement.dispatchEvent({type});s.view.scene.dispatchEvent({type:'twinfixturemodelsrebuilt'});};
 rebuild();assert.equal(traversals,0);
 const material=new THREE.MeshStandardMaterial({emissiveIntensity:.25});material.userData.fixtureModelGlow='point';s.view.scene.add(new THREE.Mesh(new THREE.BoxGeometry(),material));
 s.preview.set('point',true);assert.ok(traversals>0);assert.equal(material.emissiveIntensity,2);
 s.preview.all(false);const before=traversals;rebuild();assert.equal(traversals,before);
 s.preview.stop();
});
await test('point, spot and area use resolved physical geometry and output',()=>{
 const s=setup();const before=structuredClone(s.plan);let calls=0;
 Object.defineProperty(s.view,'bake',{get(){throw Error('preview touched bake');}});
 s.view.setLiveLamps=()=>{throw Error('preview changed lamp ownership');};
 s.view.setTime=()=>{throw Error('preview changed lighting choice');};
 globalThis.fetch=()=>{calls++;throw Error('preview called network');};
 for(const [id,type] of [['point','isPointLight'],['spot','isSpotLight'],['area','isRectAreaLight']]){
  s.preview.all(false);s.preview.set(id,true);s.frame();
  const e=resolveEmitters(s.plan,{'light.demo':{state:'on',attributes:{brightness:255}}},s.plan,{firePits:false}).find(e=>e.fixture_id===id);
  const light=s.active(type);assert.ok(light);assert.deepEqual(light.position.toArray(),e.position);
  assert.equal(light.intensity,type==='isRectAreaLight'?e.luminance:e.cd);
  assert.ok(light.color.equals(new THREE.Color().setRGB(...e.rgb.map(v=>v/255),THREE.SRGBColorSpace)));
  if(id==='spot'){assert.deepEqual(light.target.position.toArray(),[5*FT,0,-6*FT]);assert.equal(light.angle,40*Math.PI/360);assert.equal(light.penumbra,.4);}
  if(id==='area'){assert.equal(light.width,e.size_ft[0]*FT);assert.equal(light.height,e.size_ft[1]*FT);assert.ok(Math.abs(light.quaternion.x)>0);}
 }
 s.preview.stop();assert.equal(s.lights().length,0);assert.equal(s.view.scene.children.length,0);assert.deepEqual(s.plan,before);assert.equal(calls,0);
});
await test('edit and undo re-resolve geometry, output and glows; unchanged refresh is cheap',()=>{
 const s=setup();s.preview.set('area',true);s.frame();const old=structuredClone(s.plan),first=s.view.scene.children.find(o=>o.userData.fixtureGlow);
 let disposed=false;first.geometry.addEventListener('dispose',()=>disposed=true);
 const f=s.plan.light_fixtures['light.demo'][2];f.at=[8,9,10];f.size_ft=[5,6];s.plan.light_fixtures_meta['light.demo'].output_lm=2400;
 s.preview.refresh();s.frame();assert.ok(disposed);const second=s.view.scene.children.find(o=>o.userData.fixtureGlow);
 assert.notEqual(first,second);assert.equal(s.active('isRectAreaLight').width,5*FT);assert.deepEqual(second.position.toArray(),[8*FT,10*FT,-9*FT]);
 const output=s.active('isRectAreaLight').intensity;s.preview.refresh();s.frame();assert.equal(s.view.scene.children.find(o=>o.userData.fixtureGlow),second);
 s.replace(old);s.preview.refresh();s.frame();assert.equal(s.active('isRectAreaLight').width,2*FT);assert.notEqual(s.active('isRectAreaLight').intensity,output);
 assert.equal(s.view.scene.children.find(o=>o.userData.fixtureGlow).geometry.parameters.width,2*FT);
 s.preview.stop();
});
await test('quota overflow counts a line as lit if any piece is selected; camera and levels update',()=>{
 for(const tier of ['low','high']){
  const s=setup(tier);s.plan.light_fixtures['light.demo']=Array.from({length:10},(_,i)=>({id:'p'+i,shape:'point',ref:'absolute',at:[i+1,0,3]}));
  s.preview.refresh();s.preview.all(true);s.frame();assert.deepEqual(s.preview.overflow(),tier==='low'?['p4','p5','p6','p7','p8','p9']:[]);
  const events=s.changes();s.frame();assert.equal(s.changes(),events);
  s.view.camera.position.x=10*FT;s.frame();if(tier==='low')assert.deepEqual(s.preview.overflow(),['p0','p1','p2','p3','p4','p5']);
  s.preview.set('p0',false);assert.equal(s.preview.on('p0'),false);assert.ok(s.preview.on('p1'));assert.equal(s.preview.isAll(),false);
  s.plan.light_fixtures['light.demo']=[];s.preview.refresh();assert.equal(s.preview.on('p1'),false);assert.ok(s.lights().every(l=>!l.visible));s.preview.stop();
 }
 const s=setup();s.plan.light_fixtures['light.demo'][3].path=[[0,0,6],[12,0,6],[12,12,6]];
 s.preview.refresh();s.preview.set('line',true);s.frame();assert.deepEqual(s.preview.overflow(),[]);
 assert.equal(s.lights().filter(l=>l.isRectAreaLight&&l.intensity>0).length,2);
 s.plan.light_fixtures['light.demo'][3].building='house';s.plan.light_fixtures['light.demo'][3].level='L1';s.preview.refresh();
 s.view.groups.levels['house:L1']={visible:false};s.frame();assert.ok(!s.active('isRectAreaLight'));assert.deepEqual(s.preview.overflow(),[]);s.preview.stop();
});
await test('own-glow and model bindings restore exact previous emission on off and abort',()=>{
 const s=setup();s.plan.light_fixtures['light.demo'][2].glow_part='Screen';
 const material=new THREE.MeshStandardMaterial({emissive:'#123456',emissiveIntensity:.25});material.userData={fixtureModelGlow:'area',ownGlow:true};
 const original=material.emissive.clone();const mesh=new THREE.Mesh(new THREE.BoxGeometry(),material);s.view.scene.add(mesh);
 s.preview.refresh();s.preview.set('area',true);s.frame();assert.equal(s.view.scene.children.filter(o=>o.userData.fixtureGlow).length,0);assert.equal(material.emissiveIntensity,1);
 s.preview.set('area',false);assert.equal(material.emissiveIntensity,.25);assert.ok(material.emissive.equals(original));
 material.userData={fixtureModelGlowIds:['point']};s.view.scene.dispatchEvent({type:'twinfixturemodelsrebuilt'});s.preview.set('point',true);s.frame();assert.equal(material.emissiveIntensity,2);
 s.signal.abort();assert.equal(material.emissiveIntensity,.25);assert.ok(material.emissive.equals(original));assert.equal(s.view.frameSteps.size,0);assert.equal(s.view.scene.children.length,1);assert.equal(s.preview.on('point'),false);
 s.preview.set('point',true);assert.equal(s.lights().length,0);
});
await test('warm starts lazily, hides until compile resolves, and cannot revive a stopped pool',async()=>{
 let release,calls=0;const ready=new Promise(r=>release=r);const s=setup('high',()=>{calls++;return ready;});assert.equal(calls,0);
 s.preview.set('point',true);assert.ok(calls>=2);assert.ok(s.lights().every(l=>!l.visible));release();await ready;await Promise.resolve();await Promise.resolve();s.frame();assert.ok(s.lights().some(l=>l.visible));s.preview.stop();
 let finish;const other=setup('low',()=>new Promise(r=>finish=r));other.preview.set('point',true);other.preview.stop();finish();await Promise.resolve();await Promise.resolve();assert.equal(other.lights().length,0);
});
await test('fire sources and unknown ids cannot be previewed',()=>{
 const s=setup();s.plan.site.fire_pit={id:'pit',entity:'light.fire',at:[0,0]};s.plan.effect_fixtures=[{id:'effect',type:'fire',shape:'point',ref:'absolute',at:[0,0,0]}];
 s.preview.refresh();s.preview.set('pit',true);s.preview.set('effect',true);assert.equal(s.lights().length,0);
 s.preview.all(true);s.frame();assert.equal(s.preview.on('effect'),false);assert.equal(s.preview.on('pit'),false);assert.ok(s.lights().filter(l=>l.intensity>0).length<=6);s.preview.stop();
});
await test('real editor model builder tags lamp and own-image materials; one switch drives every anchor',async()=>{
 const {buildFixtureModels}=await import(file('static/twin/fixture_models.js'));
 const {disposeObject}=await import(file('static/twin/twin_library.js'));
 const s=setup('high'),source=new THREE.Group();
 for(const part of ['Bulb','Screen']){
  const material=new THREE.MeshStandardMaterial({emissive:'#112233',emissiveIntensity:.4});material.userData.partKey=part;
  const mesh=new THREE.Mesh(new THREE.BoxGeometry(.2,.2,.2),material);mesh.userData.partKey=part;source.add(mesh);
 }
 s.plan.light_fixtures['light.demo']=[{id:'model',shape:'model',model:'demo-model',ref:'absolute',at:[10,10,3],mount_normal:[0,0,1],
  model_frame:{glow:['Bulb'],anchors:[{id:'a',kind:'light',shape:'point',at:[0,.1,0],dir:[0,-1,0]},
   {id:'b',kind:'light',shape:'point',at:[.5,.1,0],dir:[0,-1,0]},
   {id:'screen',kind:'light',shape:'area',size:[1,1],at:[0,.2,0],dir:[0,-1,0],glow_part:'Screen'}]}}];
 const built=buildFixtureModels(s.plan,{},'high',{viewing:false,load:async()=>source});s.view.scene.add(built.group);await built.ready;
 const tagged=new Set();built.group.traverse(o=>{for(const m of [].concat(o.material||[]))if(m.userData.fixtureModelGlow||m.userData.fixtureModelGlowIds)tagged.add(m);});
 assert.ok(tagged.size>=2);const previous=[...tagged].map(m=>[m,m.emissive.clone(),m.emissiveIntensity]);
 s.preview.refresh();s.preview.set('model',true);s.frame();
 assert.equal(s.lights().filter(l=>l.isPointLight&&l.intensity>0).length,2);assert.ok(s.active('isRectAreaLight'));assert.deepEqual(s.preview.overflow(),[]);
 assert.equal(s.view.scene.children.filter(o=>o.userData.fixtureGlow).length,0);
 for(const m of tagged)assert.equal(m.emissiveIntensity,m.userData.ownGlow?1:2);
 s.preview.stop();for(const [m,color,intensity] of previous){assert.ok(m.emissive.equals(color));assert.equal(m.emissiveIntensity,intensity);}
 disposeObject(built.group);disposeObject(source);
});
await test('pool updates only after a content, visible candidate or half-foot camera change',()=>{
 const s=setup();s.preview.set('point',true);const light=s.active('isPointLight');let copies=0;
 const copy=light.position.copy;light.position.copy=function(v){copies++;return copy.call(this,v);};
 s.frame();s.preview.refresh();s.frame();assert.equal(copies,0);
 s.view.camera.position.x=.4*FT;s.frame();assert.equal(copies,0);
 s.view.camera.position.x=.6*FT;s.frame();assert.equal(copies,1);
 s.plan.light_fixtures['light.demo'][0].at[0]+=1;s.preview.refresh();s.frame();assert.equal(copies,2);s.preview.stop();
});
await test('changing a previewed area into a point disposes its former glow',()=>{
 const s=setup();s.preview.set('area',true);assert.equal(s.view.scene.children.filter(o=>o.userData.fixtureGlow).length,1);
 const f=s.plan.light_fixtures['light.demo'][2];f.shape='point';s.preview.refresh();s.frame();
 assert.equal(s.view.scene.children.filter(o=>o.userData.fixtureGlow).length,0);assert.ok(s.active('isPointLight'));assert.ok(s.preview.on('area'));s.preview.stop();
});
finish();
"""

if __name__ == '__main__':
    code, out = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(out)
    sys.exit(code or 0)
