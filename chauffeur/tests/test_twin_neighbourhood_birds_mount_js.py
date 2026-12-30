"""Real neighbourhood build exits and optional bird failure isolation."""
from pathlib import Path
from twin_editor_dom import run_node
from test_twin_neighbourhood_view_js import DRIVER as VIEW
ROOT=Path(__file__).resolve().parents[1]
DRIVER=VIEW.split('// VIEW_CHECKS:')[0].replace(" if(spec==='./plants.js'", """ if(spec==='./birds.js'&&ctx.parentURL.endsWith('/neighbourhood/view.js'))return {url:'data:text/javascript,'+encodeURIComponent(`
 export * from '${pathToFileURL(input.root+'/static/twin/neighbourhood/birds.js').href}';
 import {birdPerchSteps as steps} from '${pathToFileURL(input.root+'/static/twin/neighbourhood/birds.js').href}';
 export function* birdPerchSteps(root){globalThis.birdCalls++;while(globalThis.holdBirds)yield;if(globalThis.failBirds)throw Error('perch failed');return yield* steps(root);}`),shortCircuit:true};
 if(spec==='./plants.js'""") + r"""
for(const mode of ['low','baked','missing kit','empty','failure']){
 globalThis.birdCalls=0;globalThis.failBirds=mode==='failure';
 const d=fixture();d.houses=mode==='empty'?[]:[house(0,-100,'gable',0,40,32)];d.mix=libraryMix;
 const opts={viewer:true,kit:input.kit,tier:mode==='baked'?'baked':'low'};
 if(mode==='missing kit')opts.fetchKitJson=async()=>{throw Error('offline');};
 const v=mount(d,opts);assert.equal(await v.ready,true,mode);assert.ok(globalThis.birdCalls>0,mode+' bird step');
 assert.ok(v.metrics.firstViewMs>=0);assert.ok(v.data);assert.ok(v.group.children.length>0);
 if(mode==='failure'){assert.match(v.metrics.birdsError,/perch failed/);assert.ok(!v.group.getObjectByName('neighbourhood-birds'));}
 else assert.ok(v.group.getObjectByName('neighbourhood-birds'),mode);
 v.dispose();
}
// Slow optional work leaves street timing published and permits a new build.
globalThis.failBirds=false;globalThis.holdBirds=true;globalThis.birdCalls=0;
const pending=mount(fixture(),{viewer:true,tier:'low'});
for(let i=0;i<2000&&!globalThis.birdCalls;i++)await new Promise(r=>setTimeout(r,5));
assert.ok(globalThis.birdCalls);assert.ok(pending.metrics.firstViewMs>0);assert.equal(pending.settled,false);assert.ok(pending.group.children.length);
const original=pending.ready;const replacement=pending.setStage({...stage,radius:400});globalThis.holdBirds=false;
assert.equal(await original,false,'new build supersedes birds');assert.equal(await replacement,true);pending.dispose();
console.log('mounted birds passed');
"""
if __name__=='__main__':
 code,out=run_node(DRIVER,{'root':ROOT.as_posix()});print(out);raise SystemExit(1 if code is None else code)
