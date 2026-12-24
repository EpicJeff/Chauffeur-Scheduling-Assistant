"""Viewer lamp handoff with a fake clock and manually linked programs."""
from pathlib import Path
import subprocess
import tempfile

from test_twin_baker_js import node


DRIVER = r"""
import assert from 'node:assert/strict';
const {bakeLoadingStatus, createBakeExpectation, createPoolWarmup} = await import(process.argv[2]);
const flush = async () => { for (let n=0; n<12; n++) await Promise.resolve(); };

function setup(expected = false, panel = false, schedule = null, queued = false, lampsWhileLoading = false) {
  let time=0, shown='hidden', desired='point', paints=[], loading=[], warnings=[];
  const timers=new Map(), jobs=[];
  const clock={now:()=>time, setTimer(fn,ms){const id={};timers.set(id,[time+ms,fn]);return id;},
    clearTimer:id=>timers.delete(id)};
  const host={panel, children:[], ownerDocument:{createElement(){return {dataset:{},
    setAttribute(key,value){this[key]=value;},remove(){host.children=host.children.filter(node=>node!==this);}};}},
    append(node){this.children.push(node);}};
  const display=bakeLoadingStatus(host);
  const holds=[];
  const bake=createBakeExpectation(expected, {status:pending=>{
    display(pending);loading.push([host.panel,pending]);
    if(pending){ assert.equal(host.children.length,1); const [strip]=host.children;
      assert.equal(strip.id,'twin-bake-status');assert.equal(strip.role,'status');
      assert.equal(strip.textContent,'Loading baked lighting');assert.ok(Object.hasOwn(strip.dataset,'loading'));
    } else assert.equal(host.children.length,0);
  }, lampsWhileLoading, hold:work=>holds.push(work), ...clock});
  const wall={covered:true}, prop={covered:false};
  const compile=(set, {include,signal,priority})=>{
    const materials=[wall,prop].filter(include);
    return new Promise((resolve,reject)=>{
      const job={set,materials,priority,linked:false,link(){job.linked=true;resolve();},fail:reject};
      jobs.push(job);signal.addEventListener('abort',resolve,{once:true});
    });
  };
  const mount=()=>createPoolWarmup({bake,compile,covered:o=>o.covered,caster:()=>desired, current:()=>shown,
    show:set=>{shown=set;paints.push(set);}, afterFrames:schedule?.afterFrames, queued,
    warn:error=>warnings.push(error), ...clock});
  const warm=mount();
  return {warm,mount,bake,jobs,paints,loading,warnings,wall,prop,host,holds,get shown(){return shown;},
    caster(type){desired=type;warm.sync();},
    async advance(ms){time+=ms;for(const [id,[at,fn]] of timers)if(at<=time){timers.delete(id);fn();}await flush();},
    frame(){if(shown!=='hidden')assert.ok(jobs.some(j=>j.set===shown&&j.linked));}};
}

// Pages that keep arriving, then shaders that take minutes, never fall back.
{
  const t=setup(true,false,null,true);t.warm.intent(true);let pages, committed=0, link;
  t.bake.found();
  const done=t.bake.install(()=>new Promise(resolve=>{link=resolve;}),()=>{committed++;},
    {pagesReady:new Promise(resolve=>{pages=resolve;})});
  for(let page=0;page<4;page++){await t.advance(60000);t.bake.found();}
  assert.equal(t.bake.pending(),true,'240 s of arriving pages');
  t.bake.arrived();pages(true);await t.advance(100000);
  assert.equal(t.bake.pending(),true,'only shaders are left');
  for(const job of t.jobs)job.link();link(true);await flush();await done;
  assert.equal(committed,1);assert.equal(t.bake.pending(),false);
}
// Low lights its rooms with real-time lamps until the bake replaces them.
{
  const t=setup(true,true,null,true,true);t.warm.intent(true);
  const first=t.jobs.find(job=>job.set==='point');
  assert.deepEqual(first.materials,[t.wall,t.prop],'covered walls take part');
  assert.equal(t.shown,'hidden','not before the shaders are linked');
  first.link();await flush();t.frame();
  assert.equal(t.shown,'point');assert.equal(t.bake.pending(),true);
  assert.deepEqual(t.loading,[[true,true]],'the loading message stays');
  assert.deepEqual(t.jobs.map(job=>job.set),['point'],'other light sets do not delay the bake');
  let link, committed=0;
  const done=t.bake.install(set=>{assert.equal(set,'point');return new Promise(resolve=>{link=resolve;});},
    ()=>{committed++;assert.equal(t.shown,'point');});
  await flush();assert.equal(t.shown,'point','the lamps stay on while the bake is prepared');
  link();await done;
  assert.equal(committed,1);assert.equal(t.shown,'point');assert.deepEqual(t.loading,[[true,true],[true,false]]);
  t.warm.stop();t.bake.stop();
}
// An abandoned install counts its wait again.
{
  const t=setup(true);t.warm.intent(true);const stop=new AbortController();
  t.bake.found();const done=t.bake.install(()=>new Promise(()=>{}),()=>assert.fail('abandoned'),{signal:stop.signal});
  t.bake.arrived();stop.abort();await done;
  await t.advance(89000);assert.equal(t.bake.pending(),true);
  await t.advance(2000);assert.equal(t.bake.pending(),false);
}

{
  const t=setup(); t.warm.intent(true);assert.equal(t.host.children.length,0);
  assert.deepEqual(t.jobs.map(j=>j.set),['point']);
  for(let i=0;i<3;i++)t.frame();
  t.jobs[0].link();await flush();t.frame();
  assert.deepEqual(t.paints,['point']);assert.deepEqual(t.jobs.map(j=>j.set),['point','spot','hidden']);
  t.warm.stop();
}
for(const event of ['off','caster','time','stop','remount']) {
  const t=setup();t.warm.intent(true);
  const first=t.jobs[0];
  if(event==='off')t.warm.intent(false);
  if(event==='caster')t.caster('spot');
  if(event==='time')t.warm.invalidate();
  if(event==='stop'||event==='remount')t.warm.stop();
  first.link();await flush();assert.equal(t.shown,'hidden',event);
  if(event==='caster'||event==='time'){t.jobs.at(-1).link();await flush();t.frame();}
  if(event==='remount'){const next=setup();next.warm.intent(true);next.jobs[0].link();await flush();next.frame();next.warm.stop();}
  t.warm.stop();
}
{
  const t=setup(true,true); t.warm.intent(true);
  assert.deepEqual(t.jobs[0].materials,[t.prop]);t.jobs[0].link();await flush();
  assert.equal(t.shown,'hidden');assert.deepEqual(t.loading,[[true,true]]);
  let link, visible=false;
  const result=t.bake.install((set)=>{assert.equal(set,'point');return new Promise(r=>link=r);},()=>{visible=true;t.paints.push('baked');});
  assert.equal(visible,false);link();await result;
  assert.deepEqual(t.paints.slice(0,2),['baked','point']);assert.deepEqual(t.loading,[[true,true],[true,false]]);
  t.warm.invalidate();assert.equal(t.shown,'point','time look keeps the visible pool');
  t.warm.stop();t.bake.stop();
}
for(const reason of ['missing manifest','failure','layer overflow','controller stopped','deadline']) {
  const t=setup(true); t.warm.intent(true);
  if(reason==='deadline'){await t.advance(89999);assert.equal(t.bake.pending(),true);await t.advance(1);}
  else t.bake.fallback();
  assert.equal(t.bake.pending(),false,reason);assert.deepEqual(t.loading,[[false,true],[false,false]]);
  assert.deepEqual(t.jobs.at(-1).materials,[t.wall,t.prop]);t.jobs.at(-1).link();await flush();t.frame();
  let adopted=false;await t.bake.install(async()=>{},()=>{adopted=true;});assert.equal(adopted,true);
  t.warm.stop();t.bake.stop();
}
{
  const t=setup(true,false,null,true);t.warm.intent(true);t.bake.fallback();
  t.jobs.at(-1).link();await flush();
  await t.bake.install(async()=>true,()=>{});
  t.bake.restoreOriginals();await flush();
  assert.equal(t.shown,'point','a completed full fallback warm-up keeps the lamps on');
  assert.deepEqual(t.paints,['point']);
  t.warm.stop();t.bake.stop();
}
for(const [reason,queued] of [['timeout',false],['throw',false],['throw',true]]) {
  const t=setup(false,false,null,queued);t.warm.intent(true);assert.deepEqual(t.loading,[]);
  if(reason==='timeout'){await t.advance(119999);assert.equal(t.shown,'hidden');await t.advance(1);}
  else {t.jobs[0].fail(new Error('compile failed'));await flush();}
  assert.equal(t.shown,'point');assert.equal(t.warnings.length,1);t.warm.stop();
}
{
  const t=setup(true,false,null,true);t.warm.intent(true);
  const onlyUncovered=t.jobs[0];
  const adoption=t.bake.install(async()=>true,()=>{});
  onlyUncovered.fail(new Error('uncovered material failed'));
  await adoption;
  assert.equal(t.bake.pending(),false,'a source error does not reject linked bake clones');
  assert.equal(t.shown,'point');assert.equal(t.warnings.length,1);
  t.warm.stop();t.bake.stop();
}
{
  const t=setup(true,false,null,true);t.warm.intent(true);
  const adoption=t.bake.install(async()=>{throw new Error('clone failed');},()=>assert.fail('adopted failed clones'));
  t.jobs[0].link();
  await assert.rejects(adoption,/Baked lamp shaders/);
  t.bake.fallback();
  t.jobs.at(-1).fail(new Error('original material failed'));
  await flush();
  assert.equal(t.shown,'point');assert.equal(t.warnings.length,1);
  t.warm.stop();t.bake.stop();
}
{
  const t=setup(false,false,null,true);t.warm.intent(true);
  t.jobs[0].link();await flush();
  t.jobs.find(job=>job.set==='spot').link();await flush();
  t.jobs.find(job=>job.set==='hidden').link();await flush();
  const count=t.jobs.length;
  t.caster('spot');assert.equal(t.shown,'spot');
  t.caster('point');assert.equal(t.shown,'point');
  assert.equal(t.jobs.length,count,'orbiting reuses both finished sets');
  t.bake.materialsChanged();await flush();
  t.caster('spot');
  assert.equal(t.shown,'point','the old spot warm-up is stale after a material edit');
  assert.equal(t.jobs.at(-1).set,'spot');
  t.jobs.at(-1).link();await flush();assert.equal(t.shown,'spot');
  t.warm.stop();t.bake.stop();
}
{
  const t=setup(true,false,null,true,true);t.warm.intent(true);
  t.jobs[0].link();await flush();
  const links=[];
  const adoption=t.bake.install((set,{signal})=>new Promise(resolve=>{
    links.push({set,resolve});signal.addEventListener('abort',()=>resolve(false),{once:true});
  }),()=>assert.equal(t.shown,'spot','adopt under the latest prepared lamp set'));
  t.caster('spot');t.jobs.find(job=>job.set==='spot').link();await flush();
  assert.equal(t.shown,'spot');
  assert.deepEqual(links.map(job=>job.set),['point','spot']);
  links.at(-1).resolve(true);await adoption;
  t.warm.stop();t.bake.stop();
}
for(const pagesFinish of [true,false]) {
  const t=setup(true); t.warm.intent(true);
  await t.advance(80000); t.bake.found();
  await t.advance(70000); assert.equal(t.bake.pending(),true);
  if(pagesFinish) {
    t.jobs[0].link();
    await t.bake.install(async()=>{},()=>{});
    assert.equal(t.shown,'point');
  } else await t.advance(20000);
  assert.equal(t.bake.pending(),false);
  t.warm.stop();
}
{
  const frames = [];
  const t=setup(false,false,{afterFrames(count, fn){frames.push({count,fn});}});
  t.warm.intent(true); t.jobs[0].link(); await flush();
  assert.deepEqual(t.jobs.map(job=>job.set),['point']);
  assert.equal(frames[0].count,2);
  t.frame(); t.frame(); frames[0].fn();
  assert.deepEqual(t.jobs.map(job=>job.set),['point','spot','hidden']);
  t.warm.stop();
}
{
  const t=setup(); t.warm.intent(true); t.warm.intent(false);
  t.warm.intent(true);
  assert.equal(t.jobs.length,2,'discard a stale round on new intent');
  t.warm.stop();
}
const regressions = [];
async function check(run) { try { await run(); } catch (error) { regressions.push(error); } }
for (const beforeFirstPool of [false,true]) await check(async()=>{
  const t=setup(false,false,null,true);
  if (beforeFirstPool) t.warm.stop();
  await t.bake.install(async()=>true,()=>{});
  t.warm.stop();
  const remounted=t.mount();remounted.intent(true);t.jobs.at(-1).link();await flush();
  assert.equal(t.shown,'point');
  t.bake.restoreOriginals();
  assert.equal(t.shown,'hidden',beforeFirstPool?'adoption before the first pool':'adoption before a remount');
  remounted.stop();t.bake.stop();
});
await check(async()=>{
  const t=setup(false,false,null,true);
  await t.bake.install(async()=>true,()=>{});
  t.warm.intent(true);t.jobs.at(-1).link();await flush();
  const count=t.jobs.length;
  t.bake.restoreOriginals();t.warm.sync();await flush();
  assert.deepEqual(t.jobs.slice(count).map(job=>job.set),['hidden'],'restore links the held set before lamp sync');
  t.warm.stop();t.bake.stop();
});
await check(async()=>{
  const t=setup(false,false,null,true,true);
  t.warm.intent(true);t.jobs[0].link();await flush();
  const swap=t.bake.replaceScene();swap.holdPicture();
  const count=t.jobs.length;
  swap.resume(true);await flush();
  const submissions=t.jobs.slice(count).map(job=>job.set);
  assert.deepEqual([submissions,t.shown],[['hidden'],'hidden'],'swap submits hidden first, even on Low');
  t.warm.stop();t.bake.stop();
});
await check(async()=>{
  const t=setup(false,false,null,true), cause=new Error('driver failed');
  try { await assert.rejects(t.bake.install(async()=>{throw cause;},()=>{}),{cause}); }
  finally { t.warm.stop();t.bake.stop(); }
});
if (regressions.length) throw new AggregateError(regressions,'Bake handover regressions');
console.log('Viewer warm-up cases passed');
"""


if __name__ == '__main__':
    module = Path(__file__).resolve().parents[1] / 'static/twin/live/viewer_lighting.js'
    with tempfile.TemporaryDirectory(prefix='twin_viewer_lighting_') as directory:
        driver = Path(directory) / 'viewer.mjs'
        driver.write_text(DRIVER, encoding='utf-8')
        raise SystemExit(subprocess.run([node(), str(driver), module.as_uri()], timeout=45).returncode)
