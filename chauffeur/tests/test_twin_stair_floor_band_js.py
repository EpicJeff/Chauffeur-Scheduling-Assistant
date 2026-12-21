"""Wall rail continuity through the storey floor band (real Node geometry)."""
from pathlib import Path
import sys
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const {railingStretches,stairGeometry}=await import(file('static/twin/twin_stairs.js'));
const {boxGeometry}=await import(file('static/twin/twin_generator.js'));
const stair={id:'s',level:'L1',to_level:'L2',from:[2,4],to:[14,4],width:3,
 rise_to:9,risers:15,style:'closed',railing:{left:'auto',right:'none',guard:false}};
function fixture(height){return {
 levels:[{id:'L1',elevation:0,ceiling:8},{id:'ghost',elevation:8.2,state:'ghost'},
  {id:'proposal',elevation:8.4,state:'proposal'},{id:'L2',elevation:9,ceiling:8}],
 walls:['L1','L2'].map(level=>({id:level,level,from:[0,5.5],to:[20,5.5],
  thickness:.5,...(level==='L1'&&height!==undefined?{height}:{})})),openings:[]};}
await test('full_wall_has_one_wall_run',()=>{
 for(const height of [undefined,8,8-5e-7,10]){
  const runs=railingStretches(fixture(height),stair).left;
  assert.equal(runs.length,1,JSON.stringify(runs));assert.equal(runs[0].kind,'wall');
 }
});
await test('short_wall_stays_open',()=>assert.ok(railingStretches(fixture(4),stair).left.some(r=>r.kind==='open')));
await test('l_path_wall_side_has_no_open_run',()=>{
 const s={...stair,path:[[2,4],[10,4],[10,12]],to:[10,12],risers:20};
 const b=fixture();
 for(const level of ['L1','L2'])b.walls.push({id:level+'turn',level,from:[8.5,4],to:[8.5,18],thickness:.5});
 const runs=railingStretches(b,s).left;assert.ok(runs.length>=2);
 assert.ok(runs.every(r=>r.kind==='wall'),JSON.stringify(runs));
});
await test('straight_wall_geometry_has_no_balusters_or_newels',()=>{
 const parts=stairGeometry(stair,0,boxGeometry,fixture());
 assert.ok(parts.some(p=>p.part==='handrail'));
 assert.ok(!parts.some(p=>['baluster','newel'].includes(p.part)),parts.map(p=>p.part).join(','));
});
await test('openings_keep_their_sill_head',()=>{
 const b=fixture();b.openings=[{wall:'L1',at:5,width:3,sill:0,head:8.5}];
 assert.ok(railingStretches(b,stair).left.some(r=>r.kind==='open'));
});
await test('one_storey_wing_wall_keeps_its_own_top',()=>{
 const b=fixture();b.walls=b.walls.filter(w=>w.level==='L1');
 b.levels.find(l=>l.id==='L2').outline=[[0,10],[20,10],[20,20],[0,20]];
 assert.deepEqual(railingStretches(b,stair),railingStretches({...b,levels:b.levels.filter(l=>l.id!=='L2')},stair));
 assert.ok(railingStretches(b,stair).left.some(r=>r.kind==='open'));
 b.levels.find(l=>l.id==='L2').outline=[[0,0],[20,0],[20,10],[0,10]];
 const covered=railingStretches(b,stair);delete b.levels.find(l=>l.id==='L2').outline;
 assert.deepEqual(covered,railingStretches(b,stair));
});
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(output)
    sys.exit(code or 0)
