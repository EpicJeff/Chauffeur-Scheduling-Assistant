"""Flat roof deck supports and bake freshness through the real generator."""
import json
import sys
from pathlib import Path

from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const {buildTwin}=await import(file('static/twin/twin_generator.js'));
const {PORCH_SLAB_FT,POST_SLAB_FT}=await import(file('static/twin/twin_porch_foundation.js'));
const {keyInputs,BAKE_GENERATOR_VERSION}=await import(file('static/twin/bake/key_inputs.js'));
const square=(x0,y0,x1,y1)=>[[x0,y0],[x1,y0],[x1,y1],[x0,y1]];
const po={id:'porch',polygon:square(0,-6,10,0),floor:2,columns:[{at:[.5,-5.5],size:.5},{at:[9.5,-5.5],size:.5}]};
const b={id:'b',position:[7,-3],rotation:27,base:3,levels:[{id:'L1',elevation:0,ceiling:10,outline:square(0,0,10,10)},
 {id:'L2',elevation:10,ceiling:8,outline:square(0,0,10,10)}],walls:[],rooms:[],openings:[],
 roof:{sections:[{id:'roof',kind:'shed',rect:[0,-6,10,10],plate:10,pitch:2,overhang:0,low_side:'y0'}]},porches:[po],stairs:[],anchors:[],items:[]};
const plan={units:'ft',materials:{},buildings:[b],site:{terraces:[]}};
const build=(p=plan,tier='low',reuseMaterials)=>buildTwin(p,input.kit,tier,{viewing:true,editableLevel:'b:L1',reuseMaterials});
for(const [label,kind,rect,clearance,foundation,expected,state] of [
 ['resting','flat',[0,-6,10,0],.4,{type:'enclosed'},[]],
 ['resting solid','flat',[0,-6,10,0],.2,{type:'solid'},[]],
 ['partial','flat',[0,-6,9,0],.2,{type:'enclosed'},['foundation-beams','foundation-posts','foundation-skirt']],
 ['elevated','flat',[0,-6,10,0],.6,{type:'posts'},['foundation-beams','foundation-posts']],
 ['ghost roof','flat',[0,-6,10,0],.2,{type:'posts'},['foundation-beams','foundation-posts'],'ghost'],
 ['proposal roof','flat',[0,-6,10,0],.2,{type:'posts'},['foundation-beams','foundation-posts'],'proposal'],
 ['pitched','shed',[0,-6,10,0],.2,{type:'posts'},['foundation-beams','foundation-posts']],
]){
 const p=structuredClone(plan),building=p.buildings[0],porch=building.porches[0];
 building.roof.sections=[{id:'test-roof',kind,rect,state,plate:8,pitch:kind==='flat'?0:2,overhang:0,low_side:'y0'}];
 Object.assign(porch,{floor:8+clearance+(foundation.type==='solid'?PORCH_SLAB_FT:POST_SLAB_FT),foundation,columns:[]});
 const postsStamp=foundation.type==='solid'?'':'+porch-posts-1';
 const skirtStamp=foundation.type==='enclosed'?'+porch-skirt-2':'';
 assert.equal(keyInputs({plan:p}).generator,BAKE_GENERATOR_VERSION+skirtStamp+postsStamp+
   (expected.length?'':'+roof-deck-supports-1'),label+' bake stamp');
 const scene=build(p);await scene.ready;
 const parts=scene.pieces.get('b:porch').filter(o=>o.isMesh&&!o.layers.isEnabled(31))
  .flatMap(o=>(o.userData.snapRanges||[o.userData]).map(r=>r.bakePart));
 assert.deepEqual([...new Set(parts.filter(part=>part?.startsWith('foundation')))].sort(),expected,label);
}
console.log('Passed: 7 roof deck geometry and bake stamp cases');

"""

if __name__ == '__main__':
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'kit': kit})
    print(output)
    sys.exit(code or 0)
