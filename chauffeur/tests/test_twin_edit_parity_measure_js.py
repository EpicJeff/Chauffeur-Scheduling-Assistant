"""Exercise the live sampler's actual JS without Chromium or household data."""
import ast
from pathlib import Path
import sys
from twin_live_node_rig import run

ROOT = Path(__file__).resolve().parents[1]
DRIVER = r"""
let clock=100,seq=0;const frames=new Map();
globalThis.performance={now:()=>clock};
globalThis.requestAnimationFrame=fn=>{frames.set(++seq,fn);return seq;};
globalThis.cancelAnimationFrame=id=>frames.delete(id);
const flush=async()=>{for(let i=0;i<12;i++)await Promise.resolve();};
// Run later callbacks first and drain microtasks between callbacks, reproducing
// stop's callback preceding/cancelling the recurring sampler in the same batch.
const tick=async t=>{clock=t;for(const id of [...frames.keys()].reverse()){
 const fn=frames.get(id);if(fn){frames.delete(id);fn(t);await flush();}
}};
let observed,taskRecords=[{startTime:0,duration:75},{startTime:116,duration:1000}];
globalThis.PerformanceObserver=class {
 observe(options){observed=options;} disconnect(){}
 takeRecords(){return taskRecords;}
};
const canvas=document.createElement('canvas');document.body.append(canvas);
window.__editor={ready:true};
window.fetch=async()=>({ok:true,text:async()=>'{"plan":{}}'});
(eval('('+config.warm+')'))();
let finishCompile;
const v=window.__twin={plan:{buildings:[{id:'a'},{id:'b'}]},renderer3:{domElement:canvas},
 compileModelMaterials:()=>new Promise(resolve=>{finishCompile=resolve;}),
 bake:{state:()=>({key:'test',baking:false,done:2,total:2,stale:[]})},
 stats:()=>({triangles:64000}),afterNextRender:()=>new Promise(requestAnimationFrame),
 rebuild:async(_p,{timing})=>{clock+=1000;Object.assign(timing,{buildings_rebuilt:['a'],buildings_reused:['b'],yard_reused:true,yard_rebuilt_parts:[]});},
 settle:async(p,options)=>{if(options.op==null)await v.rebuild(p,{});else clock+=4;return {path:options.op==null?'rebuild':'deform'};},
 refreshBuildings:async()=>v.rebuild(v.plan,{})};
await (eval('('+config.instrument.replace("'/static/twin/edit_timing.js'","file('static/twin/edit_timing.js')")+')'))();
(eval('('+config.start+')'))();
canvas.dispatchEvent(new PointerEvent('pointerup',{bubbles:true}));
assert.equal(window.__parityMeasure.release,100);
assert.deepEqual(observed,{type:'longtask',buffered:true});
await v.settle(v.plan,{op:'move_wall'});
await tick(116);
await (await window.fetch('/api/house/editor/op',{method:'POST'})).text();
const refresh=v.refreshBuildings(['a']);await flush();
assert.equal(window.__parityMeasure.done,false,'a refresh must not terminate sampling');
const stop=window.__parityStop();await flush();
await tick(1116);await tick(1132);await flush();
await refresh;await stop;
const m=window.__parityMeasure;
assert.equal(m.worst_frame_ms,1000,'blocking refresh is present even when stop runs first');
assert.equal(m.long_tasks_ms,1000);assert.equal(m.max_long_task_ms,1000);
assert.equal(m.done,true);assert.equal(frames.size,0,'stop cancels the recurring sampler');
assert.deepEqual(window.__parityRefresh[0].rebuilds[0].rebuilt,['a']);
assert.equal(window.__parityRefresh[0].rebuilds[0].yard_reused,true);
const sample=()=>eval('('+config.sample+')')();
const first=sample();
assert.deepEqual(first.long_tasks,[[16,1000]],'only long tasks overlapping the release window');
assert.equal(first.answer_at,16);assert.equal(first.correction_path,null);
assert.deepEqual(first.settle_start,{release:0,correction:null});
assert.deepEqual(first.settle_end,{release:4,correction:null});
assert.deepEqual(first.refresh_start,[16]);assert.deepEqual(first.refresh_end,[1016]);
assert.equal(first.measure_start,100,'measurement start is navigation-relative');
assert.equal(first.shader_warmup_finished,true);assert.equal(first.bake_finished,true);
assert.equal(first.rebuild_log.length,1);assert.equal(first.rebuild_log[0].path,'refresh');
assert.equal(first.rebuild_log[0].start,16);assert.equal(first.rebuild_log[0].end,1016);
// A correction rebuild outside refreshes must appear too. Starting a window
// during warm-up/bake must say so without waiting those tasks away.
clock=1990;const compiling=v.compileModelMaterials();clock=2000;
v.bake.state=()=>({key:'test',baking:true,done:1,total:2,stale:['lamp']});
(eval('('+config.start+')'))();
canvas.dispatchEvent(new PointerEvent('pointerup',{bubbles:true}));
clock=2005;await (await window.fetch('/api/house/editor/op')).text();
await v.settle(v.plan,{op:null});
finishCompile();await compiling;
taskRecords=[{startTime:2005,duration:1000}];
const secondStop=window.__parityStop();await flush();await tick(3021);await tick(3037);await secondStop;
const second=sample();
assert.equal(second.measure_start,2000);assert.equal(second.shader_warmup_finished,false);assert.equal(second.bake_finished,false);
assert.equal(second.answer_at,5);assert.equal(second.correction_path,'rebuild');
assert.deepEqual(second.settle_start,{release:null,correction:5});assert.deepEqual(second.settle_end,{release:null,correction:1005});
assert.equal(second.rebuild_log.length,1,'includes correction rebuild and excludes the earlier window');
assert.equal(second.rebuild_log[0].path,'rebuild');assert.equal(second.rebuild_log[0].start,5);
assert.deepEqual(second.shader_log,[{source:'compileModelMaterials',start:-10,end:1005}],
 'compile begun before the window is recorded through its completion');
assert.deepEqual(second.refresh_start,[]);assert.deepEqual(second.long_tasks,[[5,1000]]);
assert.deepEqual(domErrors,[]);assert.deepEqual(escaped,[]);
console.log('Live sampler covers release through refresh paint; longest task and rebuild scope recorded');
"""

if __name__ == '__main__':
    # Read literals without importing the live test or its browser/fixture harness.
    tree = ast.parse((ROOT / 'tests/test_twin_edit_parity_live.py').read_text(encoding='utf-8'))
    scripts = {node.targets[0].id: ast.literal_eval(node.value)
               for node in tree.body if isinstance(node, ast.Assign)
               and isinstance(node.targets[0], ast.Name)
               and node.targets[0].id in ('INSTRUMENT', 'START_MEASURE', 'SAMPLE', 'WARM_INSTRUMENT')}
    sys.exit(run(DRIVER, {'instrument': scripts['INSTRUMENT'], 'start': scripts['START_MEASURE'], 'sample': scripts['SAMPLE'], 'warm': scripts['WARM_INSTRUMENT']}))
