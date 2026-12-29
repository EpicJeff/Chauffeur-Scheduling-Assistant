"""Real traced street bakes preserve porch trim, concrete and listed accents."""
import json
import sys
from pathlib import Path

from twin_editor_dom import run_node
from twin_neighbourhood_template_gate import DRIVER_SETUP, template_kit

ROOT = Path(__file__).resolve().parents[1]
DRIVER = DRIVER_SETUP + r"""
const {createTypeBatches}=await import(file('static/twin/neighbourhood/batch.js'));
const {jitter}=await import(file('static/twin/neighbourhood/kit.js'));
const palette={wall:'#253a53',trim:'#e8e9e4',roof:'#34383e',door:'#303536'};
const house='dark-wall',amount=input.jitter;
for(const t of input.templates){
 const plan=structuredClone(t.plan);
 for(const path of t.accent_finishes||[])path.reduce((v,k)=>v[k],plan).accent=true;
 plan.neighbourhoodType={template:t.id};
 const baked=await bakeType(plan,input.kit,'high'),materials=[];
 const batches=createTypeBatches({assign:{[house]:{type:t.id,position:[0,0],rotation:0,scale:[1,1],mirror:false,palette}},
  records:[{id:house,outline:plan.buildings[0].footprint}],height:()=>0,
  materialFor:()=>{const material=new THREE.MeshStandardMaterial({color:'#eeeeee'});materials.push(material);return {material,colour:'#eeeeee'};}});
 try{
  batches.add({id:t.id,accentJitter:amount},baked);
  const check=async(name,kind,slot,colour,accent=false,select=null)=>test(t.id+' '+name,()=>{
   const rows=Object.entries(baked.source).filter(([,g])=>g.userData.slot.slot===slot&&(!select||select(g))&&g.userData.partRanges.some(r=>r.kind===kind)
    &&!(t.id==='contemporary_farmhouse_a'&&slot==='foundation'&&g.userData.slot.accent));
   assert.ok(rows.length,'actual '+kind+' geometry exists');
   for(const [key,g] of rows){
    const descriptor=g.userData.slot;
    assert.equal(descriptor.accent,accent?colour:undefined,'listed accent survives extraction');
    const mesh=batches.meshes.find(m=>m.userData.slot===slot&&m.userData.materialId===descriptor.id);
    const keys=Object.keys(baked.source).filter(k=>baked.slots[k].slot===slot&&baked.slots[k].id===descriptor.id);
    const instance=mesh.userData.instances[keys.indexOf(key)];
    const actual=mesh.getColorAt(instance.id,new THREE.Color()).multiply(mesh.material.color).toArray();
    const expected=new THREE.Color(accent?jitter(colour,amount,house+':accent'):colour).toArray();
    assert.ok(actual.every((v,i)=>Math.abs(v-expected[i])<1e-6),'rendered '+kind+' '+JSON.stringify({actual,expected}));
   }
  });
  if(t.id==='modern_prairie_a'){
   await check('dark wall panels keep navy','wall_skin','cladding','#314656',true,g=>g.userData.slot.accent==='#314656');
   await check('red entry keeps its accent','door','door','#b52b36',true);
   await test(t.id+' brick piers retain brick',()=>assert.ok(Object.values(baked.source).some(g=>g.userData.slot.id==='brick_brown'&&g.userData.partRanges.some(r=>r.kind==='column'))));
  }
  if(t.id==='prairie_a'){
   await check('cream columns keep their accent','column','porch','#d7d0b8',true);
   await check('brick-red door keeps its accent','door','door','#823d35',true);
  }
  if(!['modern_prairie_a','prairie_a','transitional_d'].includes(t.id))await check('post follows pale trim','column','porch',palette.trim);
  if(t.id==='transitional_a')await check('solid base keeps authored grey','foundation','foundation','#94918a',true);
  if(t.id==='transitional_d'){
   await check('solid base keeps authored grey','foundation','foundation','#94918a',true);
   await check('stair rail keeps charcoal','stair:rail','trim','#303536',true);
   await check('porch frame keeps charcoal','porch-sides-frame','trim','#303536',true);
   await check('porch pickets keep charcoal','porch-sides-lower','trim','#303536',true);
  }
  if(t.id==='contemporary_farmhouse_a')await check('unaccented base uses neutral concrete','foundation','foundation','#9d9991');
 }finally{batches.dispose();materials.forEach(m=>m.dispose());}
}
console.log('PORCH_COLOURS '+passed+' checks passed; '+failed+' failures');
if(failed)process.exitCode=1;
"""


def main():
    directory = ROOT / 'static/twin/neighbourhood'
    names = ('transitional_a', 'transitional_d', 'contemporary_farmhouse_a', 'modern_prairie_a', 'prairie_a')
    templates = [json.loads((directory / f'templates/{name}.json').read_text(encoding='utf-8')) for name in names]
    kit = json.loads((directory / 'kits/transitional.json').read_text(encoding='utf-8'))
    code, output = run_node(DRIVER, dict(root=ROOT.as_posix(), kit=template_kit(), templates=templates,
                                       jitter=kit['palette']['jitter']), timeout=600)
    print(output)
    return 1 if code is None else code


if __name__ == '__main__':
    sys.exit(main())
