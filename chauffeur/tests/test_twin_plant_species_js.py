"""Species rendering, selective yard refresh and worker identities, with real EZ-Tree."""
from pathlib import Path
import json
import subprocess
import sys
from twin_editor_dom import run_node
from test_twin_tree_once_js import PREFIX

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PREFIX + r"""
const THREE = await import('three');
// Texture decoding and WebGL are browser responsibilities; geometry is real.
THREE.TextureLoader.prototype.load = function(url, done) {
 const texture = new THREE.Texture({width:16,height:16}); queueMicrotask(()=>done?.(texture)); return texture;
};
let cardBakes=0;
const render=Renderer.prototype.render;
Renderer.prototype.render=function(scene,...args){if(scene.children.some(o=>o.branchesMesh))cardBakes++;return render.call(this,scene,...args);};
const yard = await import(file('static/twin/twin_yard.js'));
const species = await import(file('static/twin/plant_species.js'));
const {plantSeason} = await import(file('static/twin/sky/seasons.js'));
const {authoredGeometry} = await import(file('static/twin/bake/geometry_key.js'));
function baseline(path) {
 const source=input.baseline[path].replace(/((?:from|import)\s*['"])(\.[^'"]+)(['"])/g,(_,a,s,b)=>a+new URL(s,file(path)).href+b);
 return import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
}
const oldYard = await baseline('static/twin/twin_yard.js');
const oldKey = await baseline('static/twin/bake/geometry_key.js');
const options={branch:{levels:3},leaves:{count:30},bark:{tint:0x246824}};
const record=(id,revision=1)=>({id,name:id,base:'Oak Medium',kind:'tree',season:'evergreen',options,revision});
const registry=(revision=1)=>({A:record('A',revision),B:record('B'),unused:record('unused')});
const plan=()=>({buildings:[],site:{planting:['a1','a2','b','preset'].map((id,i)=>({id,kind:'tree',preset:'Oak Medium',
 ...(i<3?{species:i<2?'A':'B'}:{}),at:[i*4,0],height:12,seed:3}))}});
const vertices=t=>[t.branchesMesh.geometry.attributes.position.count,t.leavesMesh.geometry.attributes.position.count];
const geometry=t=>{const out=[];t.traverse(o=>{if(o.geometry)out.push({attributes:Object.fromEntries(Object.entries(o.geometry.attributes).map(([k,a])=>[k,Array.from(a.array)])),index:Array.from(o.geometry.index?.array||[])});});return out;};
await test('options_and_legacy_geometry',()=>{
 const changed={...options,branch:{levels:1}};
 const preset=yard.presetTree('Oak Medium',3),custom=yard.presetTree('Oak Medium',3,changed);
 assert.notEqual(vertices(custom)[0],vertices(preset)[0]);assert.notEqual(vertices(custom)[1],vertices(preset)[1]);
 assert.deepEqual(geometry(custom),geometry(yard.presetTree('Oak Medium',3,changed)));
 assert.deepEqual(geometry(preset),geometry(oldYard.presetTree('Oak Medium',3)),'no-options byte identity');
 assert.equal(custom.options.bark.tint,0x246824);
 for(const [label,settings] of [['preset',undefined],['species',options]]){
  const start=performance.now(),tree=yard.presetTree('Oak Medium',3,settings),ms=performance.now()-start;
  let triangles=0;tree.traverse(o=>{if(o.geometry)triangles+=(o.geometry.index?.count||o.geometry.attributes.position.count)/3;});
  console.log('MEASURE '+JSON.stringify({label,triangles,leafCards:tree.leavesMesh.geometry.attributes.position.count/4,generationMs:ms}));
 }
});
const objects=g=>g.children.filter(o=>o.userData.yardPart==='plants');
const build=(p,tier,previous=null)=>yard.buildYard(p,{materials:{}},tier,{previous,materials:new Map(previous?.userData.materials)});
for(const tier of ['high','low'])await test(tier+'_shares_and_rebuilds_only_changed_species',async()=>{
 species.setPlantSpecies(registry());cardBakes=0;const p=plan(),first=(await build(p,tier)).group,before=objects(first);
 assert.equal(before.length,4);
 const meshes=o=>{const out=[];o.traverse(m=>{if(m.isMesh)out.push(m);});return out;};
 assert.equal(meshes(before[0])[0].material,meshes(before[1])[0].material,'one species material set');
 if(tier==='high'){
  assert.equal(meshes(before[0])[1].material,meshes(before[1])[1].material,'one leaf material');
  assert.equal(meshes(before[0])[0].material.color.getHex(),options.bark.tint,'bark tint survives standard conversion');
 }else {assert.equal([...first.userData.materials.keys()].filter(k=>k==='plant_card:A@1').length,1,'one card for A');assert.equal(cardBakes,3,'one bake each for A, B, preset');}
 const baked=cardBakes;
 species.setPlantSpecies(registry(2));const next=(await build(p,tier,first)).group;next.userData.adoptParts();const after=objects(next);
 assert.notEqual(after[0],before[0]);assert.notEqual(after[1],before[1]);
 assert.equal(after[2],before[2]);assert.equal(after[3],before[3]);
 assert.equal(after[0].userData.seasonKind,'evergreen');
 assert.ok(![...next.userData.materials.values()].some(m=>m.userData.plantSpeciesLook==='A@1'),'old revisions are released from caches');
 if(tier==='low')assert.equal(cardBakes,baked+1,'only A rebakes');
});
await test('referenced_species_only_and_legacy_key',()=>{
 species.setPlantSpecies(registry());const p=plan(),key=authoredGeometry(p),yardKey=yard.yardKey(p,{},'high');
 species.setPlantSpecies({...registry(),unused:record('unused',2)});assert.equal(authoredGeometry(p),key);assert.equal(yard.yardKey(p,{},'high'),yardKey);
 species.setPlantSpecies(registry(2));assert.notEqual(authoredGeometry(p),key);assert.notEqual(yard.yardKey(p,{},'high'),yardKey);
 const plain=plan();plain.site.planting.forEach(p=>delete p.species);
 assert.equal(authoredGeometry(plain),oldKey.authoredGeometry(plain));
 species.setPlantSpecies({});assert.equal(authoredGeometry(p),oldKey.authoredGeometry(p));
});
await test('season_override_and_unknown_fallback',async()=>{
 assert.equal(plantSeason('Oak Medium','tree','evergreen'),'evergreen');
 assert.equal(plantSeason('Pine Medium','tree','deciduous'),'deciduous');
 species.setPlantSpecies({});const p=plan(),unknown=(await build(p,'high')).group;
 delete p.site.planting[0].species;const plain=(await build(p,'high')).group;
 assert.deepEqual(geometry(objects(unknown)[0]),geometry(objects(plain)[0]));
});
await test('atlas_worker_receives_referenced_revisions',async()=>{
 const {atlasJob}=await import(file('static/twin/bake/atlas_transport.js'));
 const {buildAtlas}=await import(file('static/twin/bake/atlas.js'));
 species.setPlantSpecies(registry(5));const p=plan(),root=new THREE.Group(),layout={room:{page:128,texels:1}};
 root.add(new THREE.Mesh(new THREE.PlaneGeometry(2,2),new THREE.MeshStandardMaterial({name:'floor'})));
 const job=atlasJob(root,p,layout);
 assert.deepEqual(job.plantSpecies,{A:{id:'A',revision:5},B:{id:'B',revision:1}});
 const key=buildAtlas(root,p,layout).key;
 let result;globalThis.self={postMessage:data=>{result=data;}};
 await import(file('static/twin/bake/atlas_worker.js'));
 species.setPlantSpecies({});self.onmessage({data:job});
 assert.equal(result.error,undefined);assert.equal(result.key,key,'worker/main atlas hashes match');
 species.setPlantSpecies(registry(6));assert.notEqual(atlasJob(root,p,layout).cacheKey,job.cacheKey);
 delete globalThis.self;
});
const settle=async()=>{for(let i=0;i<30;i++)await new Promise(r=>setTimeout(r,5));};
await test('watch_initial_failure_recovery_events_poll_and_refusal',async()=>{
 const {watchPlantSpecies}=await import(file('static/twin/plant_watch.js'));
 const oldInterval=globalThis.setInterval,oldClear=globalThis.clearInterval,native=globalThis.EventSource;
 let poll,period,reads=0,refreshes=0,revision=1,status=200,fail=true;const streams=[];
 globalThis.setInterval=(fn,ms)=>{poll=fn;period=ms;return 1;};globalThis.clearInterval=()=>{};
 globalThis.EventSource=class{constructor(url){this.url=url;streams.push(this);}close(){this.closed=true;}};
 const view={refreshPlants:async()=>refreshes++};let watch;
 try {
  watch=watchPlantSpecies(view,{api:async path=>{reads++;assert.equal(path,'api/house/twin/plants');if(fail)throw new TypeError('offline');return new Response(JSON.stringify({revision,species:registry(revision)}),{status});}});
  await watch.ready;assert.deepEqual(species.plantSpeciesMap(),{});assert.equal(period,60000);
  fail=false;await watch.check();assert.equal(refreshes,1,'a successful retry rebuilds the initial fallback');
  revision++;window.dispatchEvent(new Event('focus'));await settle();assert.equal(view.plantSpecies.A.revision,revision);
  revision++;document.dispatchEvent(new CustomEvent('chf-server-update'));await settle();assert.equal(view.plantSpecies.A.revision,revision);
  revision++;document.dispatchEvent(new CustomEvent('chf-plant-species'));await settle();assert.equal(view.plantSpecies.A.revision,revision);
  revision++;await poll();assert.equal(view.plantSpecies.A.revision,revision);
  const n=refreshes;await watch.check();assert.equal(refreshes,n,'same revision skips rebuild');
  await settle();const stream=streams[0];assert.ok(stream);revision++;const before=reads;
  for(let i=0;i<3;i++)stream.onmessage({data:'update'});await settle();assert.equal(reads,before);
  await new Promise(r=>setTimeout(r,1550));await settle();assert.equal(reads,before+1);assert.equal(view.plantSpecies.A.revision,revision);
  status=403;await watch.check();const stopped=reads;await poll();window.dispatchEvent(new Event('focus'));await settle();assert.equal(reads,stopped);assert.equal(stream.closed,true);
 }finally{watch?.stop();globalThis.setInterval=oldInterval;globalThis.clearInterval=oldClear;globalThis.EventSource=native;}
});
await test('mounted_editor_and_viewer_wait_then_refresh_selectively',async()=>{
 const {mountTwin}=await import(file('static/twin/twin_view.js'));
 const saved=globalThis.fetch;
 location.search='?test=1';
 for(const editor of [true,false]){
  let resolve,revision=1;const p=structuredClone(input.plan);p.site=plan().site;
  const response=()=>new Response(JSON.stringify({revision,species:registry(revision)}));
  globalThis.fetch=async url=>String(url).endsWith('api/house/twin/plants')
    ? (revision===1?new Promise(r=>resolve=()=>r(response())):response()):new Response('',{status:404});
  const host=new Element();if(editor){const shell=new Element();shell.className='editor-shell';shell.append(host);}
  let mounted=false,v;
  try{
   const pending=mountTwin(host,{plan:p,kit:{materials:{}},tier:'high',bake:false}).then(x=>{mounted=true;return x;});
   await settle();assert.equal(mounted,false);assert.ok(resolve,'initial species fetch holds mount');resolve();v=await pending;
   const root=()=>v.scene.getObjectByName('yard'),before=objects(root());assert.equal(before[0].userData.seasonKind,'evergreen');
   revision=2;await v.plantWatcher.check();await settle();const after=objects(root());
   assert.notEqual(after[0],before[0]);assert.notEqual(after[1],before[1]);assert.equal(after[2],before[2]);assert.equal(after[3],before[3]);
  }finally{v?.dispose();}
 }
 globalThis.fetch=saved;
});
await test('species_thumbnail_uses_options_and_revision',async()=>{
 const previews=[];
 registerHooks({resolve(spec,ctx,next){
  if(spec==='../model_thumbnails.js'&&ctx.parentURL.endsWith('/editor/library.js'))return {url:data(`export function createThumbnailRenderer(){return {render:tree=>{globalThis.speciesPreviews.push(tree);return Promise.resolve('picture');},dispose(){}};}`),shortCircuit:true};
  return next(spec,ctx);
 }});
 globalThis.speciesPreviews=previews;
 const {createThumbnails}=await import(file('static/twin/editor/library.js'));
 const thumbs=createThumbnails({}),entry={id:'A',species:true,base:'Oak Medium',kind:'tree',revision:1};
 species.setPlantSpecies({});await thumbs.picture(entry,false);assert.equal(previews.length,1);
 species.setPlantSpecies(registry());await thumbs.picture(entry,false);await thumbs.picture(entry,false);
 assert.equal(previews.length,2,'resolving an initially unknown species invalidates its fallback thumbnail');assert.equal(previews[1].options.leaves.count,30);assert.equal(previews[1].options.seed,1);
 species.setPlantSpecies({...registry(2),A:{...record('A',2),options:{leaves:{count:2}}}});
 await thumbs.picture(entry,false);assert.equal(previews.length,3);assert.equal(previews[2].options.leaves.count,2);
 thumbs.dispose();delete globalThis.speciesPreviews;
});
finish();
"""


def main():
    baseline = {p: subprocess.check_output(['git', 'show', 'HEAD:chauffeur/' + p], cwd=ROOT, encoding='utf-8')
                for p in ('static/twin/twin_yard.js', 'static/twin/bake/geometry_key.js')}
    plan = json.loads((ROOT / 'tests/fixtures/twin_poolhouse.plan.json').read_text(encoding='utf-8'))
    code, out = run_node(DRIVER, {'root': ROOT.as_posix(), 'baseline': baseline, 'plan': plan}, timeout=300)
    print(out)
    return code or 0


if __name__ == '__main__':
    sys.exit(main())
