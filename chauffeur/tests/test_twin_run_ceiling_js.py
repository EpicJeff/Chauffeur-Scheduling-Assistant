"""Drawn ceilings, kitchen fit and both run-top mirrors, on invented houses."""
import json
import math
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from services.twin_runs import run_top, run_fit
from twin_live_node_rig import run

ROOT = Path(__file__).resolve().parents[1]


def fixtures():
    outline = [[0, 0], [32, 0], [32, 28], [0, 28]]
    for name, plate, pitch, roof_level, vaulted in [
        ('owner L1', 10+1/12, 8, 'L1', False),
        ('owner L2', 10+1/12, 8, 'L2', False),
        ('knee wall', 8, 8, 'L1', False),
        ('equal plate', 10, 6, 'L1', False),
        ('vaulted', 10+1/12, 8, 'L1', True),
    ]:
        wall_y = 0 if name == 'equal plate' else 8
        roof_y = 0 if name == 'equal plate' else 8.25
        b = dict(id='b', position=[0, 0], base=0, materials={},
                 levels=[dict(id='L1', elevation=0, ceiling=10, outline=outline),
                         dict(id='L2', elevation=12, ceiling=9, outline=[[40,0],[50,0],[50,10],[40,10]])],
                 rooms=[dict(id='room', level='L1', polygon=outline, flat_ceiling=not vaulted,
                             ceiling_material='ceiling')],
                 walls=[dict(id='inside', level='L1', **{'from': [0,wall_y], 'to': [32,wall_y]},
                             height=10, thickness=.5)],
                 openings=[], items=[], fixtures=[], stairs=[],
                 roof=dict(sections=[dict(id='roof', level=roof_level, kind='gable', ridge='x',
                                         rect=[0,roof_y,32,28], plate=plate, pitch=pitch, overhang=1)]),
                 runs=[dict(id='run:0', kind='kitchen', host=dict(wall='inside', side='left'), at=20,
                            elements=[dict(type='base', width_in=36, upper=dict(type='stacked')),
                                      dict(type='range', width_in=36, upper=dict(type='chimney_hood'))])])
        top = 120 if not vaulted and plate >= 10 else (plate + pitch/12*(wall_y+.25-roof_y) - .25*(1 if vaulted else math.hypot(pitch/12,1)) - .02)*12
        yield dict(name=name, plan=dict(units='ft', site=dict(terraces=[]), materials={}, buildings=[b]), expected=top)


DRIVER = r"""
const {buildTwin}=await import(file('static/twin/twin_generator.js'));
const {runTop,runFrame,runDepth,runFit}=await import(file('static/twin/kitchen_runs.js'));
const {keyInputs}=await import(file('static/twin/bake/key_inputs.js'));
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-4,`${a} != ${b}`);
async function build(p){const o=buildTwin(p,config.kit,'high');await o.ready;return o;}
const source=(o,id='run:0')=>(o.pickObjects.get('b:'+id)?.userData.partObjects||[]).map(r=>r.object);
const slot=(o,s)=>source(o).filter(x=>x.userData.bakePart==='kitchen-run-'+s);
const verts=rows=>rows.flatMap(o=>{const p=o.geometry.attributes.position;
 return Array.from({length:p.count},(_,i)=>[p.getX(i),p.getY(i),-p.getZ(i)]);});
const tris=rows=>rows.reduce((s,o)=>s+(o.geometry.index?.count??o.geometry.attributes.position.count)/3,0);
const meshes=o=>{const rows=[];o.root.traverse(x=>{if(x.isMesh&&!x.layers.isEnabled(31))rows.push(x);});return rows;};
const volumeBounds=rows=>{const v=verts(rows);return [0,1,2].map(k=>[Math.min(...v.map(p=>p[k])),Math.max(...v.map(p=>p[k]))]);};
const regressions=[];
async function regression(name,fn){try{await fn();console.log('  ok '+name);}catch(e){regressions.push(name+': '+e.message);console.log('  FAIL '+name+': '+e.message);}}
function footprintSamples(o,b,rows){
 const f=runFrame(b,b.runs[0]),depth=runDepth(b.runs[0])/12;
 const corners=[[f.left_ft,0],[f.right_ft,0],[f.right_ft,depth],[f.left_ft,depth]].map(([at,d])=>
  f.face.map((v,j)=>v+f.along[j]*(at-f.start_ft)+f.inward[j]*d));
 const lo=[0,1].map(k=>Math.min(...corners.map(p=>p[k]))),hi=[0,1].map(k=>Math.max(...corners.map(p=>p[k]))),samples=[];
 for(const row of rows){
  const g=row.geometry.index?row.geometry.toNonIndexed():row.geometry,v=verts([{geometry:g}]);
  for(let i=0;i<v.length;i+=3){
   let poly=v.slice(i,i+3);
   for(const [axis,edge,sign] of [[0,lo[0],1],[0,hi[0],-1],[2,lo[1],1],[2,hi[1],-1]]){
    const clipped=[];poly.forEach((a,j)=>{const c=poly[(j+1)%poly.length],da=sign*(a[axis]-edge),dc=sign*(c[axis]-edge);
     if(da>=-1e-6)clipped.push(a);if((da<0)!==(dc<0))clipped.push(a.map((v,k)=>v+(c[k]-v)*da/(da-dc)));});poly=clipped;
   }
   samples.push(...poly.map(p=>p[1]));
  }
  if(g!==row.geometry)g.dispose();
 }
 return samples;
}
for(const c of config.cases){
 await regression(c.name+' JS top / Python parity',async()=>{
  const b=c.plan.buildings[0];near(runTop(b,b.runs[0]).top_in,c.expected);near(c.python,c.expected);
 });
 await regression(c.name+' drawn ceiling / stacked / fit / red',async()=>{
  const b=c.plan.buildings[0],r=b.runs[0],o=await build(c.plan),top=runTop(b,r).top_in/12;
  const samples=footprintSamples(o,b,source(o,'room').filter(x=>x.userData.part==='ceiling'));
  assert.ok(samples.length,'drawn ceiling covers run footprint');const lowest=Math.min(...samples);
  assert.ok(top<=lowest+1e-3&&top>lowest-.03,JSON.stringify({top,lowest}));
  near(volumeBounds(slot(o,'box'))[1][1],c.expected/12);
  near(volumeBounds(slot(o,'hood'))[1][1],c.expected/12);
  assert.deepEqual(runFit(b,r).filter(i=>i.kind==='ceiling'),c.fit);
  assert.equal(slot(o,'red').length,0,'stacked kitchen fits without red');
  const fixed=structuredClone(c.plan);Object.assign(fixed.buildings[0].runs[0],{kind:'built_in',top:{height_in:120},elements:[{type:'tall',width_in:36}]});
  const ov=await build(fixed);assert.equal(slot(ov,'red').length>0,c.expected<120,'120 in tall red agrees with ceiling');
  if(c.name==='equal plate'){
   near(lowest,10);
   const roofRows=meshes(o).filter(x=>x.userData.snapRanges?.some(r=>r.kind==='roof')); 
   const slab=footprintSamples(o,b,roofRows);
   assert.ok(slab.length,'roof slab sampled');
   assert.ok(Math.min(...slab)>=10-1e-4,'no roof slab sliver inside the flat room: '+Math.min(...slab));
  }
  console.log('CEILING_COST '+JSON.stringify({name:c.name,draws:meshes(o).length,triangles:tris(meshes(o)),ceilingTriangles:tris(source(o,'room').filter(x=>x.userData.part==='ceiling'))}));
 });
}
await regression('bearing bake marker is local to changed flat-ceiling geometry',async()=>{
 const stamp=p=>keyInputs({plan:p}).generator,marked=p=>stamp(p).includes('+flat-ceiling-bearing-1');
 for(const c of config.cases)assert.equal(marked(c.plan),['owner L1','owner L2','equal plate'].includes(c.name),c.name);
 const p=structuredClone(config.cases[0].plan),b=p.buildings[0];
 b.roof.sections[0].plate=12;assert.equal(marked(p),false,'high roof has no bevel at the room');
 b.roof.sections[0].plate=10;b.roof.sections[0].rect=[40,40,50,50];assert.equal(marked(p),false,'non-covering roof');
 b.roof.sections=[];assert.equal(marked(p),false,'no roof');
 b.rooms[0].ceiling=9;assert.equal(marked(p),true,'room ceiling override changes the drawn plane');
 const o=await build(p),samples=footprintSamples(o,b,source(o,'room').filter(x=>x.userData.part==='ceiling'));
 near(Math.min(...samples),9);near(runTop(b,b.runs[0]).top_in,108);
});
assert.deepEqual(regressions,[]);
"""

if __name__ == '__main__':
    cases = list(fixtures())
    failed = False
    for c in cases:
        b = c['plan']['buildings'][0]
        c['python'] = run_top(b, b['runs'][0])['top_in']
        c['fit'] = [i for i in run_fit(b,b['runs'][0]) if i['kind']=='ceiling']
        if abs(c['python']-c['expected']) > 1e-6:
            print(f"FAIL Python {c['name']}: {c['python']} != {c['expected']}", flush=True)
            failed = True
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    code = run(DRIVER, dict(kit=kit, cases=cases))
    sys.exit(code or int(failed))
