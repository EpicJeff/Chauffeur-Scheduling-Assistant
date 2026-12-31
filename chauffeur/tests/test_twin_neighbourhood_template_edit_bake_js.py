"""Edited street plans really build: near house and far-away house.

Run from chauffeur/: python tests/test_twin_neighbourhood_template_edit_bake_js.py
One plan for each operation, as saved and stretched both ways.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
import twin_street_edits as edits

PARTS = 4
# Each operation on a different kind of house.
PLANS = {'repaint': 'colonial_c', 'delete window': 'ranch_b', 'add window': 'suburban_garage_b', 'move wall': 'craftsman_c',
         'add dormer': 'saltbox_a', 'add porch': 'modern_box_a', 'add fireplace': 'tudor_revival_a',
         'add outside fireplace': 'cape_cod_a', 'add porch fireplace': 'transitional_a'}
# What each one takes, where that is more than one step.
STEPS = {'add porch fireplace': [edits.add_porch, lambda b, m: iter([dict(op='add_porch_fireplace', porch=b['porches'][-1]['id'], width_ft=4)])]}

CHECKS = r"""
const {buildLightHouse}=await import(file('static/twin/neighbourhood/light_builder.js'));
const {templateFromEdit}=await import(file('static/twin/neighbourhood/template_edit.js'));
const {stretchPlan,axisLimit}=await import(file('static/twin/neighbourhood/templates.js'));
const FT=.3048;
let failed=0;
const test=async(label,fn)=>{try{await fn();}catch(e){failed++;console.log('FAIL '+label+': '+e.message);}};
// Both kinds of house as plain lists of points and triangles.
const nearParts=b=>Object.entries(b.source).map(([key,g])=>({key,slot:g.userData.slot.slot,position:g.attributes.position.array,normal:g.attributes.normal?.array,index:g.index.array}));
const farParts=h=>h.meshes.map((m,i)=>({key:'far '+i,slot:m.slot.slot,position:m.position,normal:m.normal,index:m.index}));
function sound(parts,label){
 assert.ok(parts.length>2,label+' has parts');
 for(const p of parts){
  assert.ok(p.index.length>=3&&p.position.length>=9,label+' empty part '+p.key);
  assert.ok(p.position.every(Number.isFinite),label+' bad position in '+p.key);
  assert.ok(!p.normal||p.normal.every(Number.isFinite),label+' bad normal in '+p.key);
  assert.ok(p.index.every(i=>i>=0&&i*3<p.position.length),label+' bad index in '+p.key);
 }
}
// Triangle area of the named slots inside a box in plan feet [x0,y0,x1,y1], above z feet.
function area(parts,r,z,slots){
 let sum=0;
 for(const p of parts)if(!slots||slots.includes(p.slot))for(let i=0;i<p.index.length;i+=3){
  const t=[0,1,2].map(k=>{const j=p.index[i+k]*3;return [p.position[j]/FT,-p.position[j+2]/FT,p.position[j+1]/FT];});
  const c=[0,1,2].map(k=>(t[0][k]+t[1][k]+t[2][k])/3);
  if(c[0]<r[0]||c[0]>r[2]||c[1]<r[1]||c[1]>r[3]||c[2]<z)continue;
  const u=t[1].map((v,k)=>v-t[0][k]),v=t[2].map((v,k)=>v-t[0][k]);
  sum+=Math.hypot(u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0])/2;
 }
 return sum;
}
const box=p=>[Math.min(...p.map(v=>v[0])),Math.min(...p.map(v=>v[1])),Math.max(...p.map(v=>v[0])),Math.max(...p.map(v=>v[1]))];
const grow=(r,by)=>[r[0]-by,r[1]-by,r[2]+by,r[3]+by];
// The new piece is really drawn. Measured where only that piece can be.
function present(name,b,added,parts,where){
 const base=b.base||0;
 if(name==='add dormer'){
  const s=b.roof.sections.find(s=>s.id===added('dormers'));
  // Above its plate, over a roof that stays lower there.
  const seen=area(parts,grow(s.rect,.5),s.plate+base);
  assert.ok(seen>8,where+' dormer '+seen);
  assert.ok(area(parts,grow(s.rect,.5),s.plate+base,['cladding'])>1,where+' dormer walls');
 }
 if(name==='add porch'){
  const p=b.porches.find(p=>p.id===added('porches')),r=box(p.polygon),roof=b.roof.sections.find(s=>s.roof_group===p.id);
  const seen=area(parts,r,roof.plate-1+base);
  assert.ok(seen>(r[2]-r[0])*(r[3]-r[1])*.8,where+' porch roof '+seen);
  for(const c of p.columns){const post=area(parts,grow([...c.at,...c.at],c.size),1+base);assert.ok(post>1,where+' porch post '+post);}
 }
 if(name==='add porch fireplace'){
  const p=b.porches.find(p=>p.id===added('porches')),f=p.fireplaces[0];
  const seen=area(parts,grow([...f.at,...f.at],3),1+base,['foundation','cladding']);
  assert.ok(seen>20,where+' porch fireplace '+seen);
 }
 if(name==='add outside fireplace'){
  const f=b.fireplaces[0],w=b.walls.find(w=>w.id===f.host.wall),n=Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);
  const at=w.from.map((v,k)=>v+(w.to[k]-v)*f.at/n);
  // The chase stands clear of the wall, on the side away from the room.
  const d=w.to.map((v,k)=>(v-w.from[k])/n),out=f.host.side==='left'?[d[1],-d[0]]:[-d[1],d[0]];
  const corner=(along,off)=>at.map((v,k)=>v+d[k]*along+out[k]*off),half=f.width_ft/2+.5;
  const seen=area(parts,box([corner(-half,(w.thickness||0)/2+.5),corner(half,4)]),1+base);
  assert.ok(seen>20,where+' outside chimney '+seen);
 }
}
for(const {base,opened,edited,name}of input.rows)await test(base.id+' '+name,async()=>{
 const {template}=templateFromEdit(base,opened,edited),was=opened.buildings[0],now=edited.buildings[0];
 const added=kind=>(now[kind]||[]).find(v=>!(was[kind]||[]).some(o=>o.id===v.id))?.id;
 // Control: the house as it was must not pass the same check.
 if(['add dormer','add porch','add porch fireplace','add outside fireplace'].includes(name)){
  const plan=structuredClone(base.plan);plan.buildings[0].id=base.id;plan.neighbourhoodType={id:base.id,template:base.id};
  const bake=await bakeType(plan,kit,'high'),light=await buildLightHouse(base,kit);
  try{for(const parts of [nearParts(bake),farParts(light)])assert.throws(()=>present(name,template.plan.buildings[0],added,parts,'before'),e=>{console.log('CONTROL '+e.message);return true;});}
  finally{bake.dispose();}
 }
 const sizes=[['as saved',[0,0]]];
 for(const [word,sign]of [['narrow',-1],['wide',1]]){
  const d=[template.frontage_ft,template.depth_ft].map((n,k)=>sign*n*axisLimit(template,k?'y':'x'));
  if(d.some(Boolean))sizes.push([word,d]);
 }
 assert.equal(sizes.length,3,'this plan stretches');
 for(const [word,delta]of sizes){
  const label=name+' '+word,t=structuredClone(template);t.plan=stretchPlan(template.plan,template,delta);
  const b=t.plan.buildings[0],plan=structuredClone(t.plan);plan.buildings[0].id=t.id;plan.neighbourhoodType={id:t.id,template:t.id};
  const bake=await bakeType(plan,kit,'high'),light=await buildLightHouse(t,kit);
  try{
   for(const [kind,parts]of [['near',nearParts(bake)],['far',farParts(light)]]){
    const where=label+' '+kind;sound(parts,where);
    present(name,b,added,parts,where);
    console.log('BUILT '+where+': '+parts.reduce((n,p)=>n+p.index.length/3,0)+' triangles');
   }
  }finally{bake.dispose();}
 }
});
process.exitCode=failed?1:0;
"""


def part(index):
    from twin_editor_dom import run_node
    from test_twin_neighbourhood_bake_js import SETUP
    from twin_neighbourhood_template_gate import template_kit
    rows = []
    with tempfile.TemporaryDirectory(prefix='template-bake-', ignore_cleanup_errors=True) as scratch, \
            patch.dict(os.environ, CHAUFFEUR_DATA_DIR=scratch):
        from services import twin_street_houses as street, twin_store as store
        with patch.object(store, 'DATA_DIR', scratch):
            for name, ident in list(PLANS.items())[index::PARTS]:
                editor = edits.Editor(street, store, ident)
                if name in STEPS:
                    editor.reset()
                    plan = [editor.first(step, keep=True) for step in STEPS[name]][-1]
                else:
                    plan = editor.first(*edits.CORE[name])
                assert plan, (name, ident, editor.refused)
                rows.append(dict(base=edits.built(ident), opened=editor.row['opened'], edited=plan, name=name))
                editor.close()
    code, text = run_node(SETUP + CHECKS, dict(root=ROOT.as_posix(), rows=rows, kit=template_kit()), timeout=900)
    print(text)
    assert code is not None, 'Node is required'
    return code


def main():
    jobs = [subprocess.Popen([sys.executable, __file__, '--part', str(i)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding='utf-8', env=dict(os.environ, PYTHONIOENCODING='utf-8')) for i in range(PARTS)]
    texts = [job.communicate()[0] for job in jobs]
    print('\n'.join(texts))
    assert all(job.returncode == 0 for job in jobs), 'an edited house did not build'
    built = sum(line.startswith('BUILT ') for text in texts for line in text.splitlines())
    assert built == len(PLANS) * 6, built
    print(f'ok {built} edited houses build, near and far')


if __name__ == '__main__':
    if '--part' in sys.argv:
        sys.exit(part(int(sys.argv[-1])))
    main()
