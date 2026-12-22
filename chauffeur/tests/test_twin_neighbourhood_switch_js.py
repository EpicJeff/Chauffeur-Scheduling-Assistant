"""Device switch lifecycle with real neighbourhood geometry, plus both controls."""
from pathlib import Path
import sys
from twin_editor_dom import PRELUDE, run_node
from twin_live_node_rig import run
from test_twin_neighbourhood_geometry_js import DRIVER as GEOMETRY

ROOT = Path(__file__).resolve().parents[1]
DRIVER = GEOMETRY.split('const data=fixture();')[0].replace(
    "if (spec === 'three')", "if(spec.startsWith('three/addons/'))return {url:pathToFileURL(input.root+'/static/vendor/three-r187/addons/'+spec.slice(13)).href,shortCircuit:true};\n    if (spec === 'three')") + r"""
globalThis.window={chfBase:'../'};
const file=p=>pathToFileURL(input.root+'/'+p).href;
const {createNeighbourhoodSwitch,NEIGHBOURHOOD_KEY}=await import(file('static/twin/neighbourhood/switch.js'));
const {mountNeighbourhood}=await import(file('static/twin/neighbourhood/view.js'));
const {defaultStage}=await import(file('static/twin/stage_settings.js'));
const THREE=await import('three');
const storage=(value=null)=>({writes:[],getItem(){return value;},setItem(k,v){this.writes.push([k,v]);value=v;}});
function rig(storage,search='',delayed=false){
 const scene=new THREE.Scene(),plan={buildings:[],site:{lot:ring(-30,-10,60,20)}};
 let fetches=0,mounts=0,changes=0,stage=defaultStage(plan),release;
 const gate=delayed?new Promise(r=>release=r):Promise.resolve();
 const sw=createNeighbourhoodSwitch({storage:()=>storage,search,mount(){
  mounts++;return mountNeighbourhood(scene,{plan,tier:'low',stage:defaultStage(plan,fixture()),edgeHeight:()=>0,
   fetchData:async()=>{fetches++;await gate;return fixture();}});
 },afterChange(handle){changes++;stage=defaultStage(plan,handle?.group.parent?handle.data:null);}});
 return {sw,scene,plan,release,get fetches(){return fetches;},get mounts(){return mounts;},get stage(){return stage;},get changes(){return changes;}};
}
async function check(name,fn){try{await fn();passed++;console.log('PASS',name);}catch(e){failed++;console.log('FAIL',name,e.stack);}}
await check('empty and inaccessible storage default off without any fetch or mount',async()=>{
 for(const s of [storage(),{getItem(){throw Error('private');},setItem(){throw Error('private');}}]){
  const t=rig(s);await t.sw.ready;assert.equal(t.sw.enabled,false);assert.equal(t.sw.handle,null);assert.equal(t.mounts,0);assert.equal(t.fetches,0);assert.equal(t.stage.radius,defaultStage(t.plan).radius);
 }
 const t=createNeighbourhoodSwitch({storage(){throw Error('private getter');},mount(){throw Error('must stay off');}});await t.ready;assert.equal(t.enabled,false);
});
await check('remembered on mounts; off disposes every group and material and restores defaultStage',async()=>{
 const s=storage('on'),t=rig(s);await t.sw.ready;assert.equal(t.mounts,1);assert.equal(t.scene.children.length,1);assert.equal(t.stage.radius,450);
 const h=t.sw.handle,materials=new Set();h.group.traverse(o=>{if(o.material)materials.add(o.material);});let released=0;for(const m of materials)m.addEventListener('dispose',()=>released++);
 const fetches=t.fetches;await t.sw.setEnabled(false);assert.equal(t.sw.handle,null);assert.equal(h.group.parent,null);assert.equal(h.group.children.length,0);assert.equal(t.scene.children.length,0);assert.equal(released,materials.size);assert.equal(t.stage.radius,defaultStage(t.plan).radius);
 await h.reload();assert.equal(t.fetches,fetches);assert.deepEqual(s.writes,[[NEIGHBOURHOOD_KEY,'off']]);
});
await check('off on off on leaves exactly one live group',async()=>{
 const t=rig(storage());await t.sw.ready;await t.sw.setEnabled(true);await t.sw.setEnabled(false);await t.sw.setEnabled(true);assert.equal(t.scene.children.length,1);assert.equal(t.mounts,2);await t.sw.stop();assert.equal(t.scene.children.length,0);
});
await check('rapid repeated on and on off on settle cancelled mounts and leave one group',async()=>{
 const t=rig(storage(),'',true);await t.sw.ready;const first=t.sw.setEnabled(true),again=t.sw.setEnabled(true);assert.equal(t.mounts,1);assert.equal(t.sw.busy,true);
 await t.sw.setEnabled(false);await first;await again;assert.equal(t.sw.handle,null);const last=t.sw.setEnabled(true);assert.equal(t.mounts,2);t.release();await last;assert.equal(t.scene.children.length,1);assert.equal(t.sw.busy,false);await t.sw.stop();
});
await check('query forces initial state and never writes device storage, including subsequent toggles',async()=>{
 for(const [search,saved,on]of [['?neighbourhood=1','off',true],['?neighbourhood=0','on',false]]){
  const s=storage(saved),t=rig(s,search);await t.sw.ready;assert.equal(t.sw.enabled,on);assert.equal(t.mounts,on?1:0);await t.sw.setEnabled(!on);await t.sw.setEnabled(on);assert.deepEqual(s.writes,[]);await t.sw.stop();
 }
});
for(const asynchronous of [false,true])await check(`failed ${asynchronous?'async':'sync'} mount rolls back storage and leaves off/stop usable`,async()=>{
 const s=storage();let disposals=0;
 const sw=createNeighbourhoodSwitch({storage:()=>s,mount(){if(!asynchronous)throw Error('mount failed');return {ready:Promise.reject(Error('mount failed')),dispose(){disposals++;}};}});
 await sw.ready;await assert.rejects(sw.setEnabled(true),/mount failed/);
 assert.equal(sw.busy,false);assert.equal(sw.enabled,false);
 await sw.setEnabled(false);await sw.stop();
 assert.notEqual(s.getItem(NEIGHBOURHOOD_KEY),'on');assert.equal(disposals,asynchronous?1:0);
});
await check('rejected ready and throwing dispose leave stored off and switching usable',async()=>{
 const s=storage();let mounts=0,disposals=0;
 const sw=createNeighbourhoodSwitch({storage:()=>s,mount(){
  if(++mounts===1)return {ready:Promise.reject(Error('mount failed')),dispose(){disposals++;throw Error('dispose failed');}};
  return {ready:Promise.resolve(),dispose(){disposals++;}};
 }});
 await sw.ready;await assert.rejects(sw.setEnabled(true),/dispose failed/);
 assert.equal(s.getItem(NEIGHBOURHOOD_KEY),'off');assert.equal(sw.enabled,false);assert.equal(sw.busy,false);assert.equal(sw.handle,null);
 await sw.setEnabled(false);
 await sw.setEnabled(true);assert.equal(sw.enabled,true);assert.equal(mounts,2);
 await sw.stop();assert.equal(disposals,2);
});
await check('private writes stay usable through on and off',async()=>{
 const sw=createNeighbourhoodSwitch({storage:()=>({getItem(){return null;},setItem(){throw Error('private');}}),mount:()=>({ready:Promise.resolve(),dispose(){}})});
 await sw.ready;await sw.setEnabled(true);assert.equal(sw.enabled,true);await sw.stop();
});
console.log(`${passed}/${passed+failed} passed`);if(failed)process.exit(1);
"""

CONTROLS = r"""
const stored=new Map();globalThis.localStorage=window.localStorage={getItem:k=>stored.get(k)??null,setItem:(k,v)=>stored.set(k,String(v)),clear:()=>stored.clear()};
const {mountNeighbourhoodControl}=await import(file('static/twin/neighbourhood/control.js'));
const {createNeighbourhoodSwitch}=await import(file('static/twin/neighbourhood/switch.js'));
const checks=[],check=(n,f)=>checks.push([n,f]);
check('viewer and wall stylesheet dims disabled controls and excludes disabled hover',()=>{
 const html=readFileSync(root+'/templates/house_twin.html','utf8');
 const disabled=html.match(/#twin-controls button:disabled\s*\{([^}]+)\}/)?.[1]||'';
 assert.match(disabled,/opacity:\s*\.5\s*;/,'busy controls are visibly dimmed');
 assert.match(disabled,/cursor:\s*default\s*;/);
 assert.ok(!html.includes('#twin-controls button:hover,'),'disabled controls get no hover highlight');
 assert.ok(!html.includes('#twin-modes button:hover .twin-mode-tip'),'disabled controls get no hover tooltip');
});
check('viewer and wall strip control uses house icon, busy state and Legend',async()=>{
 for(const wall of [false,true]){
  localStorage.clear();if(wall)document.documentElement.setAttribute('data-twin-wall','');
  const t=await rig({devices:[]});let finish,mounts=0;
  const sw=createNeighbourhoodSwitch({storage:()=>localStorage,mount(){mounts++;return {ready:new Promise(r=>finish=r),dispose(){}};}});await sw.ready;
  Object.defineProperties(t.view,{neighbourhoodEnabled:{get:()=>sw.enabled},neighbourhoodBusy:{get:()=>sw.busy}});
  t.view.setNeighbourhoodEnabled=v=>sw.setEnabled(v);t.view.subscribeNeighbourhood=fn=>sw.subscribe(fn);
  const control=mountNeighbourhoodControl(t.view);
  try{
   const button=document.querySelector('[data-mode="neighbourhood"]');assert.ok(button.querySelector('svg'));assert.equal(button.getAttribute('aria-label'),'Neighbourhood');assert.equal(button.getAttribute('aria-pressed'),'false');
   button.click();assert.equal(button.disabled,true);assert.equal(button.getAttribute('aria-busy'),'true');button.click();assert.equal(mounts,1);finish(true);await wait(5);
   assert.equal(button.disabled,false);assert.equal(button.getAttribute('aria-pressed'),'true');assert.equal(button.getAttribute('aria-busy'),'false');
   const section=document.querySelector('[data-mode-key="neighbourhood"]');assert.ok(section);assert.ok(section.textContent.includes('Shows the streets and houses around yours.'));
   t.live.setModes([]);assert.equal(sw.enabled,true);button.click();await wait(5);assert.equal(sw.enabled,false);assert.equal(button.getAttribute('aria-pressed'),'false');
  }finally{control.stop();await sw.stop();t.cleanup();document.documentElement.removeAttribute('data-twin-wall');}
 }
});
check('editor toggle shares the state and is disabled while mounting',async()=>{
 const button=document.createElement('button');button.dataset.editorNeighbourhood='';document.body.append(button);
 let finish;const sw=createNeighbourhoodSwitch({storage:()=>localStorage,search:'?neighbourhood=0',mount:()=>({ready:new Promise(r=>finish=r),dispose(){}})});await sw.ready;
 const view={get neighbourhoodEnabled(){return sw.enabled;},get neighbourhoodBusy(){return sw.busy;},setNeighbourhoodEnabled:v=>sw.setEnabled(v),subscribeNeighbourhood:fn=>sw.subscribe(fn)};
 let paints=0;const setAttribute=button.setAttribute.bind(button);button.setAttribute=(k,v)=>{if(k==='aria-busy')paints++;setAttribute(k,v);};
 const control=mountNeighbourhoodControl(view,{editor:true});
 try{assert.equal(paints,1,'initial subscription paints once');assert.equal(button.getAttribute('aria-pressed'),'false');button.click();assert.equal(button.disabled,true);assert.equal(button.textContent,'Turning on…');finish();await wait(5);assert.equal(button.disabled,false);assert.equal(button.textContent,'On');assert.equal(button.getAttribute('aria-pressed'),'true');button.click();await wait(5);assert.equal(sw.enabled,false);assert.equal(button.textContent,'Off');}
 finally{control.stop();await sw.stop();button.remove();}
});
let failed=0;for(const[n,f]of checks)try{await f();console.log('PASS '+n);}catch(e){failed++;console.log('FAIL '+n+' '+e.stack);}
assert.deepEqual(domErrors,[]);assert.deepEqual(escaped,[]);process.exit(failed?1:0);
"""

VIEW = PRELUDE + r"""
registerHooks({resolve(spec,ctx,next){
 if(spec==='./twin_yard.js')return {url:data(`import {Group} from '${three}';export const yardKey=(p,k,t,o)=>JSON.stringify(o);export const yardMaterialKey=()=>'';export const yardPartKeys=(p,k,t,o)=>({terrain:JSON.stringify(o.stage)});export async function buildYard(p,k,t,o){const group=new Group();group.name='test-yard';return {group};}`),shortCircuit:true};
 return next(spec,ctx);
}});
const {mountTwin}=await import(file('static/twin/twin_view.js'));
const {defaultStage}=await import(file('static/twin/stage_settings.js'));
let mapReads=0;const originalFetch=globalThis.fetch;
input.map.houses.forEach(h=>{h.outline=h.outline.map(([x,y])=>[x+100,y]);h.local.origin[0]+=100;});
globalThis.fetch=async url=>String(url).endsWith('api/house/twin/neighbourhood')?(mapReads++,Response.json(input.map)):originalFetch(url);
location.search='?test=1';
const view=await mountTwin(new Element(),{plan:input.plan,kit:{materials:{}},tier:'low',bake:false,liveUpdates:false});
try {
 assert.equal(view.neighbourhood,null,'actual view defaults off');assert.equal(view.neighbourhoodEnabled,false);assert.equal(mapReads,0);assert.equal(view.stage.neighbourhood,false);
 await view.setNeighbourhoodEnabled(true);assert.equal(mapReads,1);assert.equal(view.neighbourhood.group.parent,view.scene);assert.equal(view.stage.radius,450);
 const h=view.neighbourhood,wall=h.group.getObjectByName('neighbourhood-house-wall:lap-siding').material;
 let retired=0;wall.addEventListener('dispose',()=>retired++);
 await view.setNeighbourhoodEnabled(false);assert.equal(view.neighbourhood,null);assert.equal(h.group.parent,null);assert.equal(retired,1);assert.equal(view.stage.neighbourhood,false);assert.equal(view.stage.radius,defaultStage(input.plan).radius);
 await view.reloadNeighbourhood();assert.equal(mapReads,1);
 await view.setNeighbourhoodEnabled(true);assert.equal(mapReads,2);assert.notEqual(view.neighbourhood.group.getObjectByName('neighbourhood-house-wall:lap-siding').material,wall);
 assert.equal(view.scene.children.filter(o=>o.name==='neighbourhood').length,1);
 const mounting=view.setNeighbourhoodEnabled(false);await mounting;
 console.log('PASS mounted view default, repeated switch, stage fallback and material eviction');
} finally {view.dispose();globalThis.fetch=originalFetch;}

const until=async(predicate,message)=>{
 const end=performance.now()+5000;
 while(!predicate()&&performance.now()<end)await new Promise(r=>setTimeout(r,10));
 assert.ok(predicate(),message);
};
let failures=0;
async function check(name,fn){try{await fn();console.log('PASS '+name);}catch(error){failures++;console.log('FAIL '+name+' '+error.stack);}}
await check('early exposed view accepts a safe neighbourhood subscription',async()=>{
 let exposed,subscription,error;
 Object.defineProperty(window,'__twin',{configurable:true,get:()=>exposed,set(v){exposed=v;try{subscription=v.subscribeNeighbourhood(()=>{});}catch(e){error=e;}}});
 const v=await mountTwin(new Element(),{plan:input.plan,kit:{materials:{}},tier:'low',bake:false,liveUpdates:false});
 try{assert.equal(error,undefined);assert.equal(typeof subscription,'function');subscription();}
 finally{v.dispose();Object.defineProperty(window,'__twin',{configurable:true,writable:true,value:exposed});}
});
for(const restore of [false,true])await check(restore?'lot removed then restored reattaches neighbourhood':'editor empty mount then real plan recovers at neighbourhood radius',async()=>{
 const savedSearch=location.search,savedFetch=globalThis.fetch;
 location.search='?test=1&neighbourhood=1';
 globalThis.fetch=async url=>String(url).endsWith('api/house/twin/neighbourhood')?Response.json(input.map):originalFetch(url);
 const host=new Element();host.className='editor-shell';
 const empty={buildings:[],site:{}};
 const v=await mountTwin(host,{plan:restore?input.plan:empty,kit:{materials:{}},tier:'low',bake:false,liveUpdates:false});
 try{
  await v.setNeighbourhoodEnabled(true);
  if(restore){
   assert.equal(v.neighbourhood.group.parent,v.scene);
   await v.rebuild(empty);await until(()=>!v.neighbourhood.group.parent,'removing the lot detaches neighbourhood');
  }else assert.equal(v.neighbourhood.group.parent,null);
  await v.rebuild(input.plan);
  await until(()=>v.neighbourhood.group.parent===v.scene,'restored lot attaches neighbourhood');
  assert.equal(v.stage.radius,defaultStage(input.plan,input.map).radius);
  assert.equal(v.scene.children.filter(o=>o.name==='neighbourhood').length,1);
 }finally{v.dispose();location.search=savedSearch;globalThis.fetch=savedFetch;}
});
await check('editor real plan arriving during empty mount recovers after settling',async()=>{
 const savedSearch=location.search,savedFetch=globalThis.fetch;let release;
 const gate=new Promise(r=>release=r);location.search='?test=1&neighbourhood=1';
 globalThis.fetch=async url=>{if(String(url).endsWith('api/house/twin/neighbourhood')){await gate;return Response.json(input.map);}return originalFetch(url);};
 const host=new Element();host.className='editor-shell';
 const v=await mountTwin(host,{plan:{buildings:[],site:{}},kit:{materials:{}},tier:'low',bake:false,liveUpdates:false});
 try{
  assert.equal(v.neighbourhoodBusy,true);
  // The real plan arrives while the empty mount's fetch is still blocked.
  // Settling must resync that latest plan after the busy mount finishes.
  await v.rebuild(input.plan);assert.equal(v.neighbourhoodBusy,true);
  release();await v.setNeighbourhoodEnabled(true);
  await until(()=>v.neighbourhood.group.parent===v.scene,'settled mount recovers the latest plan');
  assert.equal(v.stage.radius,defaultStage(input.plan,input.map).radius);
  assert.equal(v.scene.children.filter(o=>o.name==='neighbourhood').length,1);
 }finally{release();v.dispose();location.search=savedSearch;globalThis.fetch=savedFetch;}
});
if(failures)process.exit(1);
"""

if __name__ == '__main__':
    import json
    from test_twin_neighbourhood_contract_js import ready
    code, out = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=120)
    print(out)
    controls = run(CONTROLS)
    plan = json.loads((ROOT / 'tests/fixtures/twin_poolhouse.plan.json').read_text(encoding='utf-8'))
    view, out = run_node(VIEW, {'root': ROOT.as_posix(), 'plan': plan, 'map': ready()})
    print(out)
    sys.exit(1 if code is None or code or controls or view else 0)
