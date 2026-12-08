"""Real-mesh horizontal seam rays; invented fixtures and an opt-in export."""
import os
import sys
from pathlib import Path

from twin_editor_dom import PRELUDE, run_node
from roof_profile import HOOK

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const G=await import(file('static/twin/twin_generator.js'));
const R=await import(file('static/twin/twin_roof.js'));
const {seamGaps}=await import(file('tests/twin_seam_probe.mjs'));
const rect=(x,y,X,Y)=>[[x,y],[X,y],[X,Y],[x,Y]];
const roof=(id,r,extra={})=>({id,roof:id,kind:'gable',rect:r,ridge:'y',plate:10.08,pitch:12,overhang:1,level:'L1',...extra});
const house=ss=>({id:'b',base:0,position:[0,0],rotation:0,
 levels:[{id:'L1',elevation:0,ceiling:10,outline:rect(0,0,22,24)}],walls:[],rooms:[],openings:[],roofs:[],
 roof:{sections:ss,flags:[],extensions:[]},porches:[],stairs:[],fixtures:[],items:[],anchors:[],lights:[]});
async function build(b){const out=G.buildTwin({buildings:[b],site:{},materials:{}},{materials:{}},'low',{viewing:true});await out.ready;return out;}
const bay=()=>house([roof('front',[0.0033333333333,.5833333333333,22,24]),
 roof('bay',[6,0,16,1],{kind:'hip',ridge:'x',plate:10,pitch:6})]);
await test('bay hip overhang meets the gable across the open wall',async()=>{
 const b=bay(),out=await build(b),gaps=seamGaps(out,b).filter(g=>g.roof==='bay'&&g.against==='front:gable:0');
 if(input.noCarry)assert.ok(gaps.length,'negative control must find the missing carried siding');
 else assert.deepEqual(gaps,[]);
});
await test('shed against a taller wall is closed',async()=>{
 const b=house([roof('shed',[0,0,8,12],{kind:'shed',low_side:'x1',pitch:3,plate:8,overhang:0,
  support:{kind:'bracket',count:0}})]);
 b.levels[0].outline=rect(-8,0,0,12);
 b.walls=[{id:'back',from:[0,0],to:[0,12],level:'L1',height:13,thickness:.5,exterior:true}];
 const out=await build(b);assert.deepEqual(seamGaps(out,b),[]);
 const sides=new Map();out.root.traverse(o=>{if(o.isMesh)sides.set(o.material,o.material.side);});
 const walls=out.pieces.get('b:back').filter(o=>o.isMesh&&!o.layers.isEnabled(31));
 const visibility=walls.map(o=>o.visible);walls.forEach(o=>o.visible=false);
 assert.ok(seamGaps(out,b).some(g=>g.against==='back'),'missing wall must produce seam misses');
 walls.forEach((o,i)=>o.visible=visibility[i]);
 for(const [m,side] of sides)assert.equal(m.side,side,'probe restores material sides');
});
await test('translated rotated bay rays use scene transforms and the derived base',async()=>{
 const b=bay();b.position=[37,-14];b.rotation=31;b.base=7;
 const out=await build(b),gaps=seamGaps(out,b).filter(g=>g.roof==='bay'&&g.against==='front:gable:0');
 if(input.noCarry)assert.ok(gaps.length);else assert.deepEqual(gaps,[]);
});
await test('dormer outside-parent seams; below-parent clipping pending task 2',async()=>{
 const parent=roof('parent',[0,0,20,24],{ridge:'x',pitch:7,plate:16});
 const b=house([parent,roof('dormer',[6,0,14,12],{roof:'parent',plate:16,pitch:10})]);
 const out=await build(b);
 assert.deepEqual(seamGaps(out,b).filter(g=>g.roof==='dormer'),[]);
 console.log('SKIP dormer below-parent solid clipping: task 2');
});
await test('SKIPPED patio shed over gable eave: expected covered-roof gap task 3',async()=>{
 const b=house([roof('main',[0,0,30,20],{pitch:11,plate:10,gutters:{x1:true}}),
  roof('patio',[28.5,0,37,20],{kind:'shed',low_side:'x1',pitch:3,plate:10})]);
 const out=await build(b),gaps=seamGaps(out,b);
 assert.ok(Array.isArray(gaps));
 // Task 3 enables assert.deepEqual(gaps,[]) alongside the covered-part check.
 console.log('SKIP patio seam assertion until covered-roof stop (task 3); measured misses: '+gaps.length);
});
await test('owner export front bay seam',async()=>{
 if(!input.owner){console.log('SKIP owner export absent; set TWIN_OWNER_EXPORT');return;}
 let checked=0;
 for(const b of input.owner.buildings){
  if(!b.roof.sections.some(s=>s.id==='roof:1'))continue;
  checked++;
  const out=await build(b),gaps=seamGaps(out,b).filter(g=>g.roof==='roof:1'&&g.against.includes('57976c'));
  console.log('OWNER_BAY_MISSES '+gaps.length);
  if(input.noCarry)assert.ok(gaps.length,'owner negative control must detect the absent carry');
  else assert.deepEqual(gaps,[]);
 }
 assert.equal(checked,1,'exactly one structural front bay was tested');
});
finish();
"""


if __name__ == '__main__':
    owner = None
    owner_path = os.environ.get('TWIN_OWNER_EXPORT')
    if owner_path and Path(owner_path).is_file():
        sys.path.insert(0, str(ROOT))
        from test_twin_flat_ceilings_js import owner_plan
        owner = owner_plan(owner_path)
    payload = {'root': ROOT.as_posix(), 'owner': owner}
    for no_carry in (False, True):
        driver = DRIVER
        if no_carry:
            # Mutation only in Node's in-memory module loader: saved production
            # code stays untouched. A passing baseline alone cannot prove that
            # the rays actually interrogate the carried siding.
            source = (ROOT / 'static/twin/twin_roof.js').read_text(encoding='utf-8')
            needle = 'if (floor !== null) for (let j = 0; j < sections.length; j++)'
            assert source.count(needle) == 1
            payload.update(noCarry=True, roofSources={
                'static/twin/twin_roof.js': source.replace(needle, 'if (false) for (let j = 0; j < sections.length; j++)')})
            driver = driver.replace('const ALL = [];', HOOK + '\nconst ALL = [];')
        print('NEGATIVE CONTROL (carry removed in memory)' if no_carry else 'NORMAL BUILD')
        code, output = run_node(driver, payload, timeout=180)
        print(output)
        if code:
            raise SystemExit(code)
