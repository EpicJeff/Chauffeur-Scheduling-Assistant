"""Slow-frame guard numbers, real DOM actions and mounted render-loop seams in Node."""
import json
import sys
from twin_editor_dom import PRELUDE, run_node
from test_twin_editor_ortho_js import BASE_DRIVER, ROOT

DRIVER = PRELUDE + r"""
const {createSlowFrameDetector,lawnCostKey,estimateLawnDensity,rankCosts,mountSlowFrameGuard}=
 await import(file('static/twin/editor/slow_frame_guard.js'));
const flags={busy:false,visible:true};
const slow=(d,start=0,end=3000)=>{let hits=0;for(let t=start;t<=end;t+=125)hits+=+d.frame(t,flags);return hits;};
let d=createSlowFrameDetector();assert.equal(slow(d,0,2875),0);assert.equal(d.frame(3000,flags),true);
assert.equal(d.frame(3125,flags),false);d.reset();assert.equal(slow(d),1);
d=createSlowFrameDetector();for(let i=0;i<100;i++)assert.equal(d.frame(i*1000/11,flags),false);
for(const block of [{busy:true,visible:true},{busy:false,visible:false}]) {
 d=createSlowFrameDetector();slow(d,0,2500);assert.equal(d.frame(2625,block),false);
 for(let t=2750;t<6750;t+=125)assert.equal(d.frame(t,flags),false,'reset and one second grace');
 assert.equal(d.frame(6750,flags),true);
}
d=createSlowFrameDetector();slow(d,0,2500);assert.equal(d.frame(3625,flags),false);
assert.equal(slow(d,3750,6500),0);assert.equal(d.frame(6625,flags),true);
// A short hitch followed by sustained fast drawing must not trigger.
d=createSlowFrameDetector();d.frame(0,flags);d.frame(500,flags);
for(let t=516;t<6000;t+=16)assert.equal(d.frame(t,flags),false);
assert.equal(estimateLawnDensity({frameMs:120,lawnTriangles:300,totalTriangles:300,density:600}),170);
assert.equal(estimateLawnDensity({frameMs:120,lawnTriangles:240,totalTriangles:300,density:600}),58);
assert.equal(estimateLawnDensity({frameMs:120,lawnTriangles:150,totalTriangles:300,density:600}),25);
assert.equal(estimateLawnDensity({frameMs:120,lawnTriangles:20,totalTriangles:100,density:600}),null);
assert.equal(estimateLawnDensity({frameMs:34,lawnTriangles:100,totalTriangles:100,density:600}),null);
assert.equal(estimateLawnDensity({frameMs:120,lawnTriangles:100,totalTriangles:100,density:25}),null);
assert.equal(estimateLawnDensity({frameMs:NaN,lawnTriangles:100,totalTriangles:100,density:600}),null);
const look={blades_per_sqft:600,width_mm:3,blades_near_ft:12,blades_far_ft:140};
for(const [key,value] of Object.entries({blades_per_sqft:700,width_mm:4,blades_near_ft:15,blades_far_ft:200}))
 assert.notEqual(lawnCostKey({...look,[key]:value},'high'),lawnCostKey(look,'high'));
assert.notEqual(lawnCostKey(look,'max'),lawnCostKey(look,'high'));
assert.equal(lawnCostKey({},'high'),lawnCostKey(look,'high'),'effective Auto values');
const stats={drawCalls:412,triangles:3400000,fps:8},grass={drawnNow:2100000,triangles:3000000,tier:'high'};
assert.deepEqual(rankCosts({grass,stats}),[{id:'lawn',label:'Lawn',detail:'2.1M blades in view'},
 {id:'scene',label:'Scene',detail:'412 draws, 3.4M triangles'}]);
assert.deepEqual(rankCosts({grass:{...grass,triangles:1},stats}).map(x=>x.id),['scene']);
function fixture(edit=true,g=grass) {
 const host=document.createElement('div');document.body.append(host);let timing,pauses=0,resumes=0,opened=0;
 const plan={site:{look:{lawn:{...look}}}},ops=[];
 const view={tier:'high',renderer3:{domElement:{parentElement:host}},stats:()=>stats,grassStats:()=>g,
  pauseRendering(){this.renderingPaused=true;pauses++;},resumeRendering(){this.renderingPaused=false;resumes++;},
  onFrameTiming(fn){timing=fn;return ()=>{timing=null;};}};
 const guard=mountSlowFrameGuard({view,getPlan:()=>plan,canEdit:()=>edit,op:async o=>ops.push(o),openLawnCard:()=>opened++});
 const frames=(start,end)=>{for(let t=start;t<=end;t+=125)timing(t,flags);};
 const buttons=()=>[...host.querySelectorAll('button')];
 const click=async text=>{const button=buttons().find(b=>b.textContent.startsWith(text));assert.ok(button,text);
  const e=makeEvent('click');button.dispatchEvent(e);await Promise.all(e._promises);};
 return {host,plan,ops,view,guard,frames,buttons,click,counts:()=>({pauses,resumes,opened})};
}
let m=fixture();m.frames(0,3000);assert.equal(m.view.renderingPaused,true);
assert.match(m.host.textContent,/The picture dropped under 10 frames a second, so drawing is paused\./);
await m.click('Resume');assert.equal(m.host.children.length,0);m.frames(3125,10000);assert.equal(m.counts().pauses,1);
m.plan.site.look.lawn.width_mm=4;m.frames(10125,14000);assert.equal(m.counts().pauses,2);
await m.click('Lower lawn density to');assert.equal(m.ops.length,1);
assert.deepEqual(m.ops[0],{op:'set_yard_look',part:'lawn',values:{blades_per_sqft:100}});
assert.equal(m.view.renderingPaused,false);m.guard.dispose();m.host.remove();
m=fixture();m.frames(0,3000);await m.click('Open lawn card');assert.equal(m.counts().opened,1);
assert.equal(m.view.renderingPaused,false);m.guard.dispose();m.host.remove();
m=fixture(false);m.frames(0,3000);assert.deepEqual(m.buttons().map(b=>b.textContent),['Resume']);
const escape=makeEvent('keydown',{key:'Escape'});document.dispatchEvent(escape);
assert.equal(escape.defaultPrevented,true);assert.equal(m.view.renderingPaused,false);m.guard.dispose();m.host.remove();
m=fixture(true,null);m.frames(0,3000);assert.deepEqual(m.buttons().map(b=>b.textContent),['Resume','Open lawn card']);
await m.click('Resume');m.frames(3125,10000);assert.equal(m.counts().pauses,1);
stats.triangles*=2;m.frames(10125,14000);assert.equal(m.counts().pauses,2);m.guard.dispose();
assert.equal(m.view.renderingPaused,false,'dispose releases the pause');m.host.remove();
console.log('PASS guard detector, estimates, costs, keys, actions, suppression and cleanup');
"""

VIEW_DRIVER = BASE_DRIVER.replace('setAnimationLoop(fn){this.loop=fn;},',
    'setAnimationLoop(fn){this.loop=fn;}, compileAsync(){return globalThis.__slowCompile || Promise.resolve();},') + r"""
await test('viewer_and_wall_panel_ignore_pause',async()=>{
 for(const search of ['?test=1','?panel=true&kiosk=true']) {
  location.search=search;const savedClock=clock;clock=null;
  const v=await mountTwin(new Element(),{plan,kit,tier:'low',bake:false});clock=savedClock;
  v.pauseRendering();assert.equal(v.renderingPaused,false);v.resumeRendering();assert.equal(v.renderingPaused,false);v.dispose();
 }location.search='?test=1';
});
await test('paused_loop_keeps_timing_but_skips_all_frame_work_and_allows_explicit_draw',()=>{
 let renders=0,steps=0,timings=0,last;
 const original=view.renderer3.render;view.renderer3.render=()=>renders++;
 const remove=view.onFrameTiming((now,flags)=>{timings++;last={...flags};});
 const step=()=>steps++;view.frameSteps.add(step);
 try {
  view.pauseRendering();assert.equal(view.renderingPaused,true);frame(125);
  assert.equal(renders,0);assert.equal(steps,0);assert.equal(timings,1);assert.equal(last.visible,true);
  view.render();assert.ok(renders>0,'edits can explicitly draw while paused');renders=0;
  view.resumeRendering();frame(125);assert.ok(renders>0);assert.equal(steps,1);assert.equal(last.busy,false);
  view.ready=false;frame(125);assert.equal(last.busy,true);view.ready=true;
  document.hidden=true;frame(125);assert.equal(last.visible,false);document.hidden=false;
  remove();const before=timings;frame(125);assert.equal(timings,before);
 } finally {remove();view.resumeRendering();view.frameSteps.delete(step);view.renderer3.render=original;view.ready=true;document.hidden=false;}
});
await test('compile_hold_rebuild_and_probe_are_busy_at_timing_hook',async()=>{
 let last,release;
 const remove=view.onFrameTiming((now,flags)=>last={...flags});
 try {
  globalThis.__slowCompile=new Promise(resolve=>release=resolve);
  const compiling=view.renderer3.compileAsync(view.scene,view.camera);frame(125);assert.equal(last.busy,true,'compile hold');release();await compiling;
  delete globalThis.__slowCompile;
  frame(125);assert.equal(last.busy,false);
  const rebuilding=view.rebuild(structuredClone(plan));frame(125);assert.equal(last.busy,true,'rebuild');await rebuilding;
  frame(125);assert.equal(last.busy,false);
  const probing=view.runProbe(.001);frame(125);
  assert.equal(last.busy,true,'probe');frame(2500);await probing;
 } finally {delete globalThis.__slowCompile;remove();}
});
assert.equal(ops.length,0);abort.abort();view.dispose();finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(output)
    if code:
        sys.exit(code)
    from services.twin_model_bridge import assemble, flatten
    fixture = json.loads((ROOT / 'tests/fixtures/twin_model/household-2026-11-09.json').read_text(encoding='utf-8'))
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    code, output = run_node(VIEW_DRIVER, {'root': ROOT.as_posix(), 'flat': flatten(assemble(fixture)[0]), 'kit': kit}, timeout=240)
    print(output)
    sys.exit(code)
