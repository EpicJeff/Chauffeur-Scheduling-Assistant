"""Saved street plans: overlay, revision caches and a live High/Low refresh."""
import json
from pathlib import Path
import subprocess
import sys

from twin_editor_dom import run_node
from test_twin_neighbourhood_view_js import DRIVER as VIEW

ROOT = Path(__file__).resolve().parents[1]
DRIVER = VIEW.split('// VIEW_CHECKS:')[0] + r"""
const {loadKits}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/kits.js'));
const {loadLight,encodeLight}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/light.js'));
const {houseTypes,typePlan}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/types.js'));
const {templateProblems,templateFootprint}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/templates.js'));
const original=JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/suburban_1990s_a.json','utf8'));
const revision=n=>String(n).repeat(64);
const isCopies=url=>url.pathname.endsWith('/api/house/twin/street-houses');
const copyLot=()=>v2House('copy-lot',templateFootprint(original).map(([x,y])=>[x,y-100]));
function library(){
 let copies=[],broken=false,reads=[];
 const fetchJson=async url=>{
  reads.push(String(url));
  if(isCopies(url)){if(broken)throw Error('copy list offline');return {copies:structuredClone(copies)};}
  if(url.pathname.endsWith('/kits/index.json'))return {version:1,kits:['suburban_1990s','cape_cod']};
  const row=JSON.parse(readFileSync(url,'utf8'));
  if(url.pathname.includes('/kits/'))row.templates=[original.id];
  return row;
 };
 return {fetchJson,reads,set copies(v){copies=v;},set broken(v){broken=v;}};
}
await check('copies overlay every kit and share one load, refresh reads only copies',async()=>{
 const lib=library(),copy=structuredClone(original);copy.plan.buildings[0].name='Saved house';
 lib.copies=[{id:copy.id,rev:revision(1),template:copy}];
 const [a,b]=await Promise.all([loadKits(lib.fetchJson),loadKits(lib.fetchJson)]);
 assert.equal(a,b);assert.deepEqual(a.problems,[]);
 const saved=a.templates.get('suburban_1990s')[0];
 assert.equal(saved,a.templates.get('cape_cod')[0]);assert.equal(saved.rev,revision(1));
 assert.equal(saved.plan.buildings[0].name,'Saved house');assert.deepEqual(templateProblems(saved),[]);
 assert.ok(!Object.keys(saved).includes('rev'));assert.ok(!JSON.stringify(saved).includes('"rev"'));
 const before=lib.reads.length;
 const unchanged=await loadKits(lib.fetchJson);assert.equal(a,unchanged);assert.equal(lib.reads.length,before);
 lib.copies=[{id:copy.id,rev:revision(2),template:copy}];
 const next=await loadKits(lib.fetchJson,{refreshCopies:true});
 assert.equal(next.templates.get('cape_cod')[0].rev,revision(2));assert.equal(saved.rev,revision(1),'old result stays immutable');
 assert.equal(lib.reads.length,before+1);assert.ok(isCopies(new URL(lib.reads.at(-1))));
 lib.copies=[];
 const reset=await loadKits(lib.fetchJson,{refreshCopies:true});
 assert.deepEqual(reset.templates.get('suburban_1990s')[0],original);assert.equal(reset.templates.get('cape_cod')[0].rev,undefined);
});
await check('mid-flight copy refresh reads once more after the in-flight read finishes',async()=>{
 const lib=library();
 let copyReads=0,releaseFirst=null,holdFirst=false;
 const wrapped=async url=>{
  if(isCopies(url)){
   copyReads++;
   const data=await lib.fetchJson(url);
   if(holdFirst){holdFirst=false;await new Promise(r=>{releaseFirst=r;});}
   return data;
  }
  return lib.fetchJson(url);
 };
 lib.copies=[{id:original.id,rev:revision(1),template:original}];
 await loadKits(wrapped);
 assert.equal(copyReads,1);
 holdFirst=true;
 lib.copies=[{id:original.id,rev:revision(2),template:original}];
 const first=loadKits(wrapped,{refreshCopies:true});
 while(!releaseFirst)await new Promise(r=>setTimeout(r,5));
 // A newer copy lands while the first refresh is still in flight; two callers ask for a refresh.
 lib.copies=[{id:original.id,rev:revision(3),template:original}];
 const second=loadKits(wrapped,{refreshCopies:true});
 const third=loadKits(wrapped,{refreshCopies:true});
 releaseFirst();
 const [r1,r2,r3]=await Promise.all([first,second,third]);
 assert.equal(r1.templates.get('cape_cod')[0].rev,revision(2));
 assert.equal(r2.templates.get('cape_cod')[0].rev,revision(3),'second caller sees the copy that landed mid-flight');
 assert.equal(r3,r2,'burst mid-flight shares one follow-up read');
 assert.equal(copyReads,3,'initial + first refresh + one follow-up refresh');
});
await check('bad copies and missing list keep builtins without kit retry',async()=>{
 const lib=library();lib.copies=[{id:original.id,rev:revision(1),template:{...original,version:999}}];
 let result=await loadKits(lib.fetchJson);
 assert.equal(result.kits.size,2);assert.deepEqual(result.templates.get('cape_cod')[0],original);
 assert.ok(result.problems.some(p=>p.includes(original.id)));assert.deepEqual(result.kitProblems,[]);
 lib.broken=true;result=await loadKits(lib.fetchJson,{refreshCopies:true});
 assert.ok(result.problems.some(p=>p.includes('copy list offline')));assert.deepEqual(result.kitProblems,[]);
 assert.deepEqual(result.templates.get('cape_cod')[0],original);
 const reads=lib.reads.length;assert.equal(await loadKits(lib.fetchJson),result);assert.equal(lib.reads.length,reads);
 lib.broken=false;lib.copies=[{id:original.id,rev:'../bad',template:original}];
 result=await loadKits(lib.fetchJson,{refreshCopies:true});assert.ok(result.problems.length);assert.equal(result.templates.get('cape_cod')[0].rev,undefined);
 // One lost answer is asked again; two keep the saved houses already shown.
 lib.copies=[{id:original.id,rev:revision(4),template:original}];await loadKits(lib.fetchJson,{refreshCopies:true});
 lib.broken=true;result=await loadKits(lib.fetchJson,{refreshCopies:true});
 assert.equal(result.templates.get('cape_cod')[0].rev,revision(4));assert.ok(result.copyProblems.length);
 lib.copies=[];const lost=loadKits(lib.fetchJson,{refreshCopies:true});await new Promise(r=>setTimeout(r,100));lib.broken=false;
 result=await lost;assert.deepEqual(result.copyProblems,[]);assert.equal(result.templates.get('cape_cod')[0].rev,undefined);
});
await check('type revisions survive plan copies and built-in keys stay identical',async()=>{
 const lib=library(),built=await loadKits(lib.fetchJson),records=[copyLot()];
 const choose=library=>houseTypes(records,{...library,mix:[{kit:'suburban_1990s',weight:1}]});
 const before=choose(built),type=before.types[0];
 lib.copies=[{id:original.id,rev:revision(1),template:original}];
 const saved=choose(await loadKits(lib.fetchJson,{refreshCopies:true}));
 assert.equal(saved.types[0].template.rev,revision(1));assert.notEqual(saved.types[0].key,type.key);
 assert.ok(saved.types[0].key.includes(revision(1)));
 assert.doesNotThrow(()=>typePlan(saved.types[0],{wall:'stucco'}));
 lib.copies=[];const reset=choose(await loadKits(lib.fetchJson,{refreshCopies:true}));
 assert.equal(reset.types[0].key,type.key);assert.deepEqual(reset.assign,before.assign);
});
await check('light cache and addresses include revision; editor hashes are accepted',async()=>{
 const bytes=readFileSync(input.root+'/static/twin/neighbourhood/light/'+original.id+'.bin');
 const seen=[],fetchBytes=async url=>{seen.push(String(url));return bytes;};
 await loadLight(original.id,fetchBytes);await loadLight(original.id,fetchBytes,revision(1));await loadLight(original.id,fetchBytes,revision(2));
 assert.ok(seen[0].endsWith('/light/'+original.id+'.bin'));
 assert.ok(seen[1].endsWith('/api/house/twin/street-houses/'+original.id+'/'+revision(1)+'.bin'));
 assert.ok(seen[2].endsWith('/'+revision(2)+'.bin'));
 await assert.rejects(loadLight(original.id,fetchBytes,'../bad'));
 const previous=globalThis.fetch;let reads=0;
 globalThis.fetch=async()=>({ok:true,arrayBuffer:async()=>{reads++;return bytes;}});
 try{
  const [a,b]=await Promise.all([loadLight(original.id),loadLight(original.id)]);assert.equal(a,b);
  const c=await loadLight(original.id,undefined,revision(3));assert.notEqual(a,c);
  assert.equal(await loadLight(original.id,undefined,revision(3)),c);assert.equal(reads,2);
 }finally{globalThis.fetch=previous;}
});
await check('copy and light addresses work behind ingress and in the editor',async()=>{
 const prefix='https://ha.test/api/hassio_ingress/demo-ingress/';
 registerHooks({load(url,ctx,next){
  if(!url.includes('?copy-address-scope='))return next(url,ctx);
  const source=next(url,{...ctx,format:'module'}),file=new URL(url),workspace=file.searchParams.get('copy-address-scope')==='editor'?'house/street/'+original.id+'/':'';
  return {...source,format:'module',source:String(source.source).replaceAll('import.meta.url',JSON.stringify(prefix+workspace+'static/twin/neighbourhood/'+file.pathname.split('/').at(-1)))};
 }});
 const previous=globalThis.fetch;
 try{for(const scope of ['household','editor']){
  const expected=prefix+(scope==='editor'?'house/street/'+original.id+'/':''),urls=[];
  globalThis.fetch=async url=>{urls.push(String(url));return {ok:true,json:async()=>{
   if(url.pathname.endsWith('/kits/index.json'))return {version:1,kits:['suburban_1990s']};
   if(isCopies(url))return {copies:[{id:original.id,rev:revision(5),template:original}]};
   if(url.pathname.endsWith('/kits/suburban_1990s.json'))return {...JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/kits/suburban_1990s.json','utf8')),templates:[original.id]};
   return original;
  },arrayBuffer:async()=>readFileSync(input.root+'/static/twin/neighbourhood/light/'+original.id+'.bin')};};
  const kits=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/kits.js').href+'?copy-address-scope='+scope);
  const lights=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/light.js').href+'?copy-address-scope='+scope);
  assert.equal((await kits.loadKits()).templates.get('suburban_1990s')[0].rev,revision(5));
  await lights.loadLight(original.id,undefined,revision(5));
  assert.ok(urls.includes(expected+'api/house/twin/street-houses'));
  assert.ok(urls.includes(expected+'api/house/twin/street-houses/'+original.id+'/'+revision(5)+'.bin'));
  assert.ok(urls.every(url=>url.startsWith(expected)));
 }}finally{globalThis.fetch=previous;}
});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function settled(v){for(let i=0;i<2000&&!v.settled;i++)await sleep(5);assert.ok(v.settled,JSON.stringify(v.metrics));}
function fakeBake(p){
 const source={wall:new THREE.BoxGeometry(),roof:new THREE.BoxGeometry()},b=p.buildings[0];
 return {source,slots:{wall:{slot:'cladding',id:b.materials.siding.id},roof:{slot:'roof',id:b.materials.roof.id}},stats:{build_ms:0,extract_ms:0},dispose(){Object.values(source).forEach(g=>g.dispose());}};
}
for(const tier of ['high','low'])await check('open street copies refresh houses only '+tier,async()=>{
 const d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=[copyLot()];
 const id=d.houses[0].id;d.house_colours={stamp:'picks',houses:{[id]:{colours:{wall:'#336699',garage:'#ff0066',detail:'#123456'},materials:{}}}};
 const lib=library(),lightReads=[],selections=[],bakes=[];let held=false,release;
 globalThis.observeHouseTypes=(options,result)=>selections.push(result);
 globalThis.testBake=p=>{bakes.push(p);return fakeBake(p);};
 const binary=readFileSync(input.root+'/static/twin/neighbourhood/light/'+original.id+'.bin');
 const {decodeLight}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/light.js'));
 const savedLight=decodeLight(binary);savedLight.hash='editor:'+original.id+':42';
 // A missing part is ignored, then becomes paintable again on reset.
 savedLight.meshes=savedLight.meshes.filter(m=>m.slot.slot!=='garage');
 const edited=structuredClone(original);
 edited.plan.buildings[0].name='Edited street house';
 edited.plan.buildings[0].openings=edited.plan.buildings[0].openings.filter(o=>o.kind!=='garage');
 assert.deepEqual(templateProblems(edited),[]);
 const v=mount(d,{tier,kit:{},viewer:true,fetchData:async()=>structuredClone(d),fetchKitJson:lib.fetchJson,
  materialFor:()=>({material:null,colour:null}),onChange(h){void h.setStage({...stage});},
  fetchLightBytes:async url=>{lightReads.push(String(url));if(held){held=false;await new Promise(r=>release=r);}return url.pathname.includes('/street-houses/')?encodeLight(savedLight):binary;}});
 try{
  await v.ready;await settled(v);
  const terrain=v.group.getObjectByName('neighbourhood-terrain'),roads=v.group.getObjectByName('neighbourhood-roads'),woods=v.group.getObjectByName('neighbourhood-woods');
  const birds=v.group.children.find(o=>o.userData.birds);let shown=woods,bare=0;
  assert.ok(terrain&&roads&&woods&&birds,'scenery is really mounted');
  let houseMesh=v.group.children.find(o=>o.isBatchedMesh||o.name==='neighbourhood-house-low-solid');assert.ok(houseMesh);
  for(const n of [1,2,0]){
   lib.copies=n?[{id:original.id,rev:revision(n),template:edited}]:[];
   const builds=selections.length,staticReads=lib.reads.filter(u=>!isCopies(new URL(u))).length;
   const watch=setInterval(()=>{if(!v.group.getObjectByName('neighbourhood-woods'))bare++;},1);
   await v.reload();for(let i=0;i<2000&&(!v.settled||v.group.getObjectByName(woods.name)===shown);i++)await sleep(5);
   clearInterval(watch);await settled(v);
   assert.equal(selections.length,builds+1,'one rebuild despite the unchanged map and stage sync');
   assert.equal(selections.at(-1).types[0].template.rev,n?revision(n):undefined);
   if(tier==='high')assert.equal(bakes.at(-1).buildings[0].name,n?'Edited street house':original.plan.buildings[0].name,'near house bakes the selected template');
   const nextHouse=v.group.children.find(o=>o.isBatchedMesh||o.name==='neighbourhood-house-low-solid');assert.notEqual(nextHouse,houseMesh);houseMesh=nextHouse;
   assert.equal(v.group.getObjectByName(terrain.name),terrain);assert.equal(v.group.getObjectByName(roads.name),roads);
   assert.equal(bare,0,'the planting never leaves the screen');assert.notEqual(v.group.getObjectByName(woods.name),shown,'planted again for the changed house');shown=v.group.getObjectByName(woods.name);
   for(let i=0;i<1000&&!v.group.children.some(o=>o.userData.birds);i++)await sleep(5);assert.ok(v.group.children.some(o=>o.userData.birds),'birds come back');
   assert.equal(lib.reads.filter(u=>!isCopies(new URL(u))).length,staticReads,'builtins never fetched again');
   assert.equal(v.houseLook(id).colours.wall,'#336699');assert.equal(v.houseLook(id).picked.colours.garage,'#ff0066');
   if(n)assert.ok(!v.houseLook(id).parts.includes('garage'));else assert.ok(v.houseLook(id).parts.includes('garage'));
  }
  assert.ok(lightReads.some(u=>u.endsWith('/'+revision(1)+'.bin')));assert.ok(lightReads.some(u=>u.endsWith('/'+revision(2)+'.bin')));
  assert.equal(lightReads.filter(u=>u.endsWith('/light/'+original.id+'.bin')).length,1,'reset safely reuses original only');
  const builds=selections.length;await v.reload();await settled(v);assert.equal(selections.length,builds,'unchanged copies do not rebuild');
  // A delayed answer for one saved light cannot fill the cache for its successor.
  held=true;lib.copies=[{id:original.id,rev:revision(6),template:original}];const pending=v.reload();
  for(let i=0;i<1000&&!release;i++)await sleep(5);assert.ok(release);
  lib.copies=[{id:original.id,rev:revision(7),template:original}];const newer=v.reload();
  await newer;release();await pending;await settled(v);
  assert.equal(selections.at(-1).types[0].template.rev,revision(7));
  assert.ok(lightReads.some(u=>u.endsWith('/'+revision(7)+'.bin')),'new revision gets its own file despite the old pending request');
 }finally{release?.();v.dispose();delete globalThis.observeHouseTypes;delete globalThis.testBake;}
});
for(const tier of ['high','low'])await check('copy arriving while woods are pending keeps the planting '+tier,async()=>{
 const d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=[copyLot()];
 const lib=library();let release,leases=0;
 const ready=new Promise(r=>release=r);globalThis.testBake=fakeBake;
 const v=mount(d,{tier,kit:{},viewer:true,fetchKitJson:lib.fetchJson,fetchData:async()=>structuredClone(d),
  acquireWoods:()=>{leases++;return {ready,release(){}};},materialFor:()=>({material:null,colour:null}),
  fetchLightBytes:async()=>readFileSync(input.root+'/static/twin/neighbourhood/light/'+original.id+'.bin'),
  onChange(h){void h.setStage({...stage});}});
 try{
  await v.ready;const terrain=v.group.getObjectByName('neighbourhood-terrain');
  lib.copies=[{id:original.id,rev:revision(8),template:original}];await v.reload();
  release(testAtlas);await settled(v);
  assert.ok(v.group.getObjectByName('neighbourhood-woods'),'pending woods get a new placement owner');
  assert.equal(v.group.getObjectByName(terrain.name),terrain);assert.equal(leases,1);
 }finally{release(testAtlas);v.dispose();delete globalThis.testBake;}
});
console.log(`${passed} passed, ${failed} failed`);process.exit(failed?1:0);
"""


if __name__ == '__main__':
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    manifest = json.loads((ROOT / 'twin_library/manifest.json').read_text(encoding='utf-8'))
    kit['manifest'] = {key: {**value, 'files': {}} for key, value in manifest.items()}
    captured_run = subprocess.run
    def stream_node(command, **options):
        options['capture_output'] = False
        result = captured_run(command, **options)
        result.stdout = result.stderr = ''
        return result
    subprocess.run = stream_node
    try:
        code, out = run_node(DRIVER, {'root': ROOT.as_posix(), 'kit': kit}, timeout=420)
    finally:
        subprocess.run = captured_run
    print(out)
    sys.exit(1 if code is None else code)
