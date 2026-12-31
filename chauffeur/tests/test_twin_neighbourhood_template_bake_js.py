"""Template typePlan integration: authored and all four stretch-limit corners.

Uses the real bake quality gates and keeps scratch in TEMP.
"""
import json
import sys
from test_twin_neighbourhood_types_js import ROOT, LOADER
from test_twin_neighbourhood_template_proof_js import GATES
from twin_neighbourhood_template_gate import run_shards

DRIVER = LOADER.split('const {houseTypes', 1)[0] + r"""
const THREE=await import('three');
const R=await import(file('static/twin/twin_roof.js'));
const {bakeType,SLOTS}=await import(file('static/twin/neighbourhood/bake.js'));
const {typePlan}=await import(file('static/twin/neighbourhood/types.js'));
const T=await import(file('static/twin/neighbourhood/templates.js'));
const tri=g=>(g?.index?.count||g?.attributes.position.count||0)/3;
""" + GATES + r"""
let passed=0,failed=0;
for(const t of input.templates){
 for(const [sx,sy]of [[0,0],[-1,-1],[-1,1],[1,-1],[1,1]]){
  const name=t.id+' '+[sx,sy];
  try{
   const type={id:'type:'+name,template:t,spec:{kit:t.id.slice(0,t.id.lastIndexOf('_')),template:t.id,
    delta:[sx*T.axisLimit(t,'x')*t.frontage_ft,sy*T.axisLimit(t,'y')*t.depth_ft],optional:[],
    colours:{wall:'#b8bdaf',trim:'#f1eee5',door:'#403b35',roof:'#655d55'}}};
   const p=typePlan(type),bake=await bakeType(p,input.kit,'high');
   try{
    quality(bake,name);
    const world=structuredClone(p),b=world.buildings[0],base=b.base||0;
    for(const l of b.levels)l.elevation=Math.fround((l.elevation+base)*.3048)/.3048;
    for(const s of b.roof.sections)s.plate+=base;b.base=0;
    continuity(bake.source,world,name);roofContinuity(bake.source,world,name);
    console.log('TEMPLATE_BAKE '+JSON.stringify({id:t.id,stretch:[sx,sy],triangles:Object.values(bake.source).reduce((n,g)=>n+tri(g),0),draws:Object.keys(bake.source).length}));
   }finally{bake.dispose();}
   passed++;
  }catch(e){failed++;console.log('FAIL '+name+' '+e.stack);}
 }
}
console.log(`${passed}/${passed+failed} template bakes passed`);if(failed)process.exitCode=1;
"""

if __name__ == '__main__':
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    manifest = json.loads((ROOT / 'twin_library/manifest.json').read_text(encoding='utf-8'))
    kit['manifest'] = {k: {**v, 'files': {}} for k, v in manifest.items()}
    templates = [json.loads(p.read_text(encoding='utf-8'))
                 for p in sorted((ROOT / 'static/twin/neighbourhood/templates').glob('*.json'))
                 if not p.name.endswith('.trace.json')]
    # Four processes share the 210 bakes; each may take 15 minutes on a busy PC.
    count = 4
    payloads = [dict(root=ROOT.as_posix(), kit=kit, templates=templates[i::count]) for i in range(count)]
    cases, failed = [], False
    for _, code, lines in run_shards(DRIVER, payloads, 900, max_workers=count):
        failed |= code != 0
        rows = [json.loads(line[len('TEMPLATE_BAKE '):]) for line in lines if line.startswith('TEMPLATE_BAKE ')]
        cases += [(row['id'], *row['stretch']) for row in rows]
    expected = [(t['id'], *s) for t in templates for s in ((0, 0), (-1, -1), (-1, 1), (1, -1), (1, 1))]
    complete = sorted(cases) == sorted(expected)
    print(f'{len(cases)}/{len(expected)} template bakes passed in all')
    sys.exit(1 if failed or not complete else 0)
