"""Actual opened-editor roof siding versus the shipped street, all 42 plans.

Sample the rendered triangles in square feet, not authored section rectangles.
All workspaces and Node inputs live under TEMP.
"""
import json
import os
from pathlib import Path
import sys
import tempfile
import subprocess

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
from twin_editor_dom import PRELUDE, run_node
from test_twin_neighbourhood_types_js import LOADER
from twin_neighbourhood_template_gate import template_kit

DRIVER = LOADER.split('const {houseTypes', 1)[0] + r"""
const THREE=await import('three');
const {buildTwin,PICK_LAYER}=await import(file('static/twin/twin_generator.js'));
const {disposeBuiltTwin}=await import(file('static/twin/neighbourhood/bake.js'));
const FT=.3048, tolerance=.5, spacing=.2;
function triangles(twin,onlyRoofSiding=false){
 twin.root.updateMatrixWorld(true);
 const out=[];
 twin.root.traverseVisible(m=>{
  if(!m.isMesh||m.layers.isEnabled(PICK_LAYER)||!m.geometry?.attributes.position||Array.isArray(m.material))return;
  const p=m.geometry.attributes.position,ix=m.geometry.index;
  const ranges=m.userData.snapRanges||[{...m.userData,start:0,count:ix?.count||p.count}];
  for(const r of ranges){
   if(onlyRoofSiding&&(r.kind!=='roof'||!['siding','cladding'].includes(m.material.name)))continue;
   for(let i=r.start;i<r.start+r.count;i+=3){
    const v=[0,1,2].map(k=>new THREE.Vector3().fromBufferAttribute(p,ix?ix.getX(i+k):i+k).applyMatrix4(m.matrixWorld).divideScalar(FT));
    const tri=new THREE.Triangle(...v),area=tri.getArea();if(area<1e-9)continue;
    out.push({tri,area,piece:r.pieceId,role:m.material.name,box:new THREE.Box3().setFromPoints(v)});
   }
  }
 });return out;
}
// Hash expanded triangle bounds. Closest-point distance tests the complete
// street surface, including edges, instead of just comparing vertex sets.
function indexSurfaces(rows){
 const bins=new Map(),key=(x,y,z)=>x+','+y+','+z;
 for(const r of rows){const b=r.box.clone().expandByScalar(tolerance);
  for(let x=Math.floor(b.min.x);x<=Math.floor(b.max.x);x++)
   for(let y=Math.floor(b.min.y);y<=Math.floor(b.max.y);y++)
    for(let z=Math.floor(b.min.z);z<=Math.floor(b.max.z);z++){
     const k=key(x,y,z);if(!bins.has(k))bins.set(k,[]);bins.get(k).push(r);
    }
 }
 const near=new THREE.Vector3();
 return p=>(bins.get(key(Math.floor(p.x),Math.floor(p.y),Math.floor(p.z)))||[])
  .some(r=>r.tri.closestPointToPoint(p,near).distanceToSquared(p)<=tolerance*tolerance+1e-8);
}
const failures=[],inventory=[];
for(const row of input.rows){
 const plan=structuredClone(row.base.plan);plan.neighbourhoodType={id:row.base.id,template:row.base.id};
 const editor=buildTwin(row.opened,input.kit,'high',{streetHouse:true}),street=buildTwin(plan,input.kit,'high',{viewing:true,exteriorBake:true});
 try{
  await Promise.all([editor.ready,street.ready]);
  const drawn=triangles(editor,true),matches=indexSurfaces(triangles(street)),missing=new Map();
  let checked=0;
  for(const r of drawn){
   const {a,b,c}=r.tri,n=Math.max(1,Math.ceil(Math.max(a.distanceTo(b),b.distanceTo(c),c.distanceTo(a))/spacing));
   const normal=r.tri.getNormal(new THREE.Vector3()),axis=['x','y','z'].find(k=>Math.abs(normal[k])>.999);
   const plane=axis?axis+'='+((a[axis]+b[axis]+c[axis])/3).toFixed(2):'sloped';
   const id=r.piece+' '+r.role+' '+plane;
   let bad=0;
   // Two centroids per barycentric grid cell: n*n equal-area samples.
   for(let i=0;i<n;i++)for(let j=0;j<n-i;j++){
    const sample=(u,v)=>{
     const p=a.clone().addScaledVector(b.clone().sub(a),u/n).addScaledVector(c.clone().sub(a),v/n);
     checked++;if(!matches(p))bad+=r.area/(n*n);
    };
    sample(i+1/3,j+1/3);if(i+j<n-1)sample(i+2/3,j+2/3);
   }
   if(bad){const old=missing.get(id)||{surface:id,area:0,box:new THREE.Box3()};old.area+=bad;old.box.union(r.box);missing.set(id,old);}
  }
  const extra=[...missing.values()].filter(r=>r.area>.1).map(r=>({surface:r.surface,area:+r.area.toFixed(3),box:[r.box.min.toArray(),r.box.max.toArray()]}));
  const entry={plan:row.base.id,triangles:drawn.length,samples:checked,extra};inventory.push(entry);
  console.log('SURFACES '+JSON.stringify(entry));if(extra.length)failures.push(entry);
 }finally{disposeBuiltTwin(editor);disposeBuiltTwin(street);}
}
assert.equal(inventory.length,42,'every shipped plan was built');
assert.equal(failures.length,0,'editor roof siding absent from street: '+JSON.stringify(failures));
console.log('OK all 42 editor roof siding surfaces within .5 ft of street');
"""

MOUNTED = PRELUDE + r"""
const THREE=await import('three');
const {buildTwin,buildingKey,PICK_LAYER}=await import(file('static/twin/twin_generator.js'));
const {disposeBuiltTwin}=await import(file('static/twin/neighbourhood/bake.js'));
const {mountTwin}=await import(file('static/twin/twin_view.js'));
const {bakeSource}=await import(file('static/twin/bake/source.js'));
""" + 'const FT=' + DRIVER.split('const FT=', 1)[1].split('const failures=', 1)[0] + r"""
const signature=t=>JSON.stringify(triangles(t,true).map(r=>[r.tri.a,r.tri.b,r.tri.c]
 .map(p=>p.toArray().map(v=>+v.toFixed(5))).sort().flat()).sort());
for(const row of input.rows){
 const shell=new Element();shell.className='editor-shell';const host=new Element();shell.append(host);
 const p=structuredClone(row.opened),kit=input.kit;
 const view=await mountTwin(host,{plan:p,kit,tier:'high',houseOnly:true,streetHouse:true,bake:false,liveUpdates:false});
 try{
  for(const edit of [false,true]){
   if(edit){p.buildings[0].materials.siding={id:'lap_siding',color:'#336699'};await view.rebuild(p,{preserveYard:true});}
   const expected=buildTwin(p,kit,'high',{streetHouse:true});await expected.ready;
   try{
    assert.equal(signature({root:view.scene}),signature(expected),row.base.id+' mounted '+edit);
    if(row.base.id==='prairie_a')assert.equal(triangles({root:bakeSource(expected.root,true)},true).length,0,'neutral street source keeps the open eaves');
   }
   finally{disposeBuiltTwin(expected);}
  }
  assert.notEqual(buildingKey(p,p.buildings[0],kit,'high'),buildingKey(p,p.buildings[0],kit,'high',{streetHouse:true}));
  console.log('OK mounted street roofs and rebuild '+row.base.id);
 }finally{view.dispose();}
}
"""


def main():
    with tempfile.TemporaryDirectory(prefix='street-roof-surfaces-', ignore_cleanup_errors=True) as scratch:
        os.environ['CHAUFFEUR_DATA_DIR'] = scratch
        from services import twin_street_houses as street
        rows = [dict(base=json.loads(street.builtins()[ident].read_text(encoding='utf-8')),
                     opened=street.open_work(ident, 'original')['opened'])
                for ident in sorted(street.builtins())]
        assert len(rows) == 42
        if '--mounted-only' not in sys.argv:
            code, output = run_node(DRIVER, dict(root=ROOT.as_posix(), kit=template_kit(), rows=rows), timeout=900)
            print(output)
            assert code == 0, 'opened editor has extra roof siding (see SURFACES inventory)'
        mounted = [r for r in rows if r['base']['id'] in ('bungalow_a', 'prairie_a', 'suburban_1990s_c', 'mid_century_a')]
        code, output = run_node(MOUNTED, dict(root=ROOT.as_posix(), kit=template_kit(), rows=mounted), timeout=300)
        print(output);assert code == 0, 'mounted street editor must pass the roof context through rebuilds'


def household_unchanged():
    """Compare the fixture's rendered roof siding against the job's old head."""
    import test_twin_baker_js as B
    B.household_pool_house()
    plan = B.twin_store.current()
    setup = DRIVER.split('const failures=', 1)[0]
    setup = setup.replace("},load(url,ctx,next){", """},load(url,ctx,next){
 if(url.endsWith('/twin_generator.js')){
  const source=input.generatorSource||readFileSync(new URL(url),'utf8');
  const marker='const steps = dormerParents ? clipTrianglesAboveSections(rawSteps, dormerParents) : rawSteps;';
  return {format:'module',shortCircuit:true,source:source.replace(marker,marker+`
   (globalThis.stepRows||=[]).push({index:allSections.indexOf(section),level:roofLevel(section)?.id,
    roof:section.roof,explicit:section.level,kind:section.kind,plate:section.plate,rect:section.rect,
    count:steps.length,positions:Array.from(steps)});`)};
 }
""")
    probe = setup + r"""
const t=buildTwin(input.plan,input.kit,'high');await t.ready;
console.log('HOUSE_ROOF '+JSON.stringify(globalThis.stepRows));disposeBuiltTwin(t);
"""
    old = subprocess.check_output(['git', 'show', 'HEAD:chauffeur/static/twin/twin_generator.js'], cwd=ROOT, encoding='utf-8')
    results = []
    for source in (old, None):
        code, output = run_node(probe, dict(root=ROOT.as_posix(), kit=template_kit(), plan=plan, generatorSource=source), timeout=300)
        assert code == 0,output
        results.append(json.loads(next(line.removeprefix('HOUSE_ROOF ') for line in output.splitlines() if line.startswith('HOUSE_ROOF '))))
    print('HOUSE_DIFF '+json.dumps([[{k:v for k,v in r.items() if k!='positions'} for r in (a,b)] for a,b in zip(*results) if a!=b]))
    assert results[0] == results[1], 'household roof siding must stay identical'


if __name__ == '__main__':
    if '--household' in sys.argv:
        household_unchanged()
    else:
        main()
