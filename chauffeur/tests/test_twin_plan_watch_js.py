"""Execute the plan watcher with a deterministic browser clock and API."""
import json
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = r"""
const {watchTwinPlan}=await import(file('static/twin/plan_watch.js'));
let polls=[];globalThis.setInterval=fn=>{polls.push(fn);return polls.length;};globalThis.clearInterval=()=>{};
document.hidden=false;location.search='';
let revision={round:1,site:'a',stage:'a',kit_id:'kit'},reads=[],rebuilds=[],sites=[],stages=[],pending=null;
const plan={buildings:[]};
const view={plan, async rebuild(p,options){rebuilds.push([p,options]);this.plan=p;},setSite:s=>sites.push(s),setStage:s=>stages.push(s)};
const api=async path=>{
 reads.push(path);
 const body=JSON.stringify(path.endsWith('/revision')?{...revision}:path.includes('/kit/')?{materials:{},manifest:{}}:{round:revision.round,plan:{buildings:[],tag:revision.round},site:{bearing:revision.site},stage:{radius:100},kit_id:revision.kit_id});
 if(pending){const wait=pending;pending=null;await wait;}
 return new Response(body);
};
const flush=async()=>{for(let i=0;i<20;i++)await new Promise(r=>setImmediate(r));};
let w=watchTwinPlan(view,{api,revision:{...revision},getPlan:()=>view.plan});await w.check();
assert.equal(rebuilds.length,0,'same round does not rebuild');
revision.round=2;
document.dispatchEvent(new CustomEvent('chf-twin-update'));await flush();
assert.equal(rebuilds.length,1);assert.equal(rebuilds[0][1].yardLater,true);
assert.equal(reads.filter(p=>p.includes('/kit/')).length,0,'same kit is reused');
// A read in flight is followed by exactly one latest check for a trigger burst.
let release;pending=new Promise(r=>release=r);const busy=w.check();
for(let i=0;i<8;i++)w.check();revision.round=3;release();await busy;await flush();
assert.equal(rebuilds.length,2);assert.equal(view.plan.tag,3);
document.hidden=true;revision.round=4;let n=reads.length;
await w.check();window.dispatchEvent(new Event('focus'));polls[0]();await flush();assert.equal(reads.length,n);
document.hidden=false;document.dispatchEvent(new Event('visibilitychange'));await flush();assert.equal(view.plan.tag,4);
revision.round=5;window.dispatchEvent(new Event('focus'));await flush();assert.equal(view.plan.tag,5);
revision.site='b';revision.stage='b';n=rebuilds.length;await w.check();assert.equal(rebuilds.length,n);assert.ok(sites.length);assert.ok(stages.length);
view.setKit=()=>{};revision.kit_id='new-kit';await w.check();assert.equal(reads.filter(p=>p.includes('/kit/')).length,1);await w.check();assert.equal(reads.filter(p=>p.includes('/kit/')).length,1);
w.stop();n=reads.length;await w.check();assert.equal(reads.length,n);
location.search='?probe=1';w=watchTwinPlan(view,{api});await w.check();window.dispatchEvent(new Event('focus'));await flush();assert.equal(reads.length,n);w.stop();
location.search='';let denied=0;w=watchTwinPlan(view,{api:async()=>{denied++;return new Response('',{status:401});}});await w.check();await flush();await w.check();window.dispatchEvent(new Event('focus'));await flush();assert.equal(denied,1);w.stop();
// Exercise the actual mounted viewer, including navigation and camera state.
globalThis.bakeStarts=[];
registerHooks({resolve(spec,ctx,next){
 if(spec==='./bake/runtime.js'&&ctx.parentURL.endsWith('/twin_view.js'))return {url:data(`export function mountBake(view){globalThis.bakeStarts.push({round:view.round,lighting:view.lighting});view.bake={stop(){},active:()=>true};}`),shortCircuit:true};
 return next(spec,ctx);
}});
const {mountTwin}=await import(file('static/twin/twin_view.js'));
location.search='?test=1';
const host=new Element();document.body.append(host);
const mounted=await mountTwin(host,{plan:structuredClone(input.plan),kit:{materials:{}},tier:'low',bake:true});
mounted.materialWatcher.stop();
let closed=0;mounted.live={draw(){},stop(){},closeRoom(){closed++;}};
const bld=mounted.plan.buildings[0],floor=bld.levels[0],room=bld.rooms.find(r=>r.level===floor.id);
mounted.setTime('night');mounted.setWeatherPreview('rain');mounted.setSeasonPreview('winter');mounted.setViewMode('wireframe');
for(const nav of [{level:'house'},{building:bld.id,floor:floor.id},{building:bld.id,room:room.id}]){
 mounted.levels.go(nav,{immediate:true,idle:nav.level==='house'});
 if(nav.level==='house'){mounted.camera.position.x+=3;mounted.controls.target.x+=2;mounted.levels.setTilt(.25);}
 mounted.render();
 mounted.setSelection({selected:{kind:'room',building:bld.id,id:room.id},hover:null});
 const saved=mounted.saveView(),beforeClosed=closed;
 const next=structuredClone(mounted.plan);next.buildings[0].name='Refreshed house';
 await mounted.rebuild(next,{yardLater:true});
 assert.deepEqual(mounted.camera.position.toArray(),saved.position.toArray(),'camera position survives');
 assert.deepEqual(mounted.controls.target.toArray(),saved.target.toArray(),'camera target survives');
 assert.deepEqual(mounted.camera.quaternion.toArray(),saved.quaternion.toArray(),'camera look survives');
 assert.deepEqual(mounted.levels.save(),saved.navigation,'navigation and tilt survive');
 assert.equal(mounted.levels.tilt(),saved.navigationTilt,'look-up tilt survives');
 assert.equal(closed,beforeClosed,'open card is never closed during refresh');
 assert.equal(mounted.state.time,'night');assert.equal(mounted.state.weatherPreview,'rain');assert.equal(mounted.state.seasonPreview,'winter');assert.equal(mounted.viewMode(),'wireframe');
 assert.ok(mounted.selectionWorldBounds().length,'selection survives');
}
const extra=structuredClone(mounted.plan);extra.buildings[0].levels.push({...floor,id:'temporary-floor',elevation:100});
await mounted.rebuild(extra,{yardLater:true});mounted.levels.go({building:bld.id,floor:'temporary-floor'},{immediate:true});
await mounted.rebuild(structuredClone(input.plan),{yardLater:true});assert.equal(mounted.levels.snapshot().level,'house','deleted level falls back to overview');
mounted.levels.go({building:bld.id,floor:floor.id},{immediate:true});
const removed=structuredClone(mounted.plan);removed.buildings=[];
await mounted.rebuild(removed,{yardLater:true});assert.equal(mounted.levels.snapshot().level,'house','deleted focus falls back to overview');
const changedRevision={round:101,site:'fresh',stage:'fresh',kit_id:'kit'};
const planWatcher=watchTwinPlan(mounted,{revision:{...changedRevision,round:100},api:async path=>new Response(JSON.stringify(path.endsWith('/revision')?changedRevision:{...changedRevision,lighting:'saved-lighting',plan:input.plan}))});
await planWatcher.check();await flush();planWatcher.stop();
assert.equal(mounted.round,101);assert.equal(bakeStarts.at(-1).round,101,'rebuild starts bake on the new round');assert.equal(bakeStarts.at(-1).lighting,'saved-lighting');
mounted.dispose();
console.log('PASS plan watcher');
"""

if __name__ == '__main__':
    plan = json.loads((ROOT / 'tests/fixtures/twin_poolhouse.plan.json').read_text(encoding='utf-8'))
    code, output = run_node(PRELUDE + DRIVER, {'root': ROOT.as_posix(), 'plan': plan})
    print(output)
    raise SystemExit(code)
