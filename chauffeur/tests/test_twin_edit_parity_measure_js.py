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
globalThis.PerformanceObserver=class {
 observe(){} disconnect(){}
 takeRecords(){return [{startTime:116,duration:1000}];}
};
const canvas=document.createElement('canvas');document.body.append(canvas);
const v=window.__twin={plan:{buildings:[{id:'a'},{id:'b'}]},renderer3:{domElement:canvas},
 stats:()=>({triangles:64000}),afterNextRender:()=>new Promise(requestAnimationFrame),
 rebuild:async(_p,{timing})=>{clock+=1000;Object.assign(timing,{buildings_rebuilt:['a'],buildings_reused:['b'],yard_reused:true,yard_rebuilt_parts:[]});},
 refreshBuildings:async()=>v.rebuild(v.plan,{})};
await (eval('('+config.instrument.replace("'/static/twin/edit_timing.js'","file('static/twin/edit_timing.js')")+')'))();
(eval('('+config.start+')'))();
canvas.dispatchEvent(new PointerEvent('pointerup',{bubbles:true}));
assert.equal(window.__parityMeasure.release,100);
await tick(116);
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
assert.deepEqual(domErrors,[]);assert.deepEqual(escaped,[]);
console.log('Live sampler covers release through refresh paint; longest task and rebuild scope recorded');
"""

if __name__ == '__main__':
    # Read literals without importing the live test or its browser/fixture harness.
    tree = ast.parse((ROOT / 'tests/test_twin_edit_parity_live.py').read_text(encoding='utf-8'))
    scripts = {node.targets[0].id: ast.literal_eval(node.value)
               for node in tree.body if isinstance(node, ast.Assign)
               and isinstance(node.targets[0], ast.Name)
               and node.targets[0].id in ('INSTRUMENT', 'START_MEASURE')}
    sys.exit(run(DRIVER, {'instrument': scripts['INSTRUMENT'], 'start': scripts['START_MEASURE']}))
