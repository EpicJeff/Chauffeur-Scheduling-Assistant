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
  if(['modern_prairie_a','prairie_a'].includes(t.id))await check('grey porch floor retains listed accent','porch-floor','porch',t.id==='modern_prairie_a'?'#8f8d87':'#7d7f7c',true);
  if(t.id==='modern_prairie_a'){
   for(const id of ['wing-w0','main-w2'])await test(t.id+' '+id+' dark brick face',()=>{
    const wall=plan.buildings[0].walls.find(w=>w.id===id);assert.ok(wall);
    assert.equal(wall.faces.right.id,'brick_painted');assert.equal(wall.faces.right.color,'#302728');assert.equal(wall.faces.right.accent,true);
   });
   await check('dark brick wall faces retain accent','wall_skin','cladding','#302728',true,g=>g.userData.slot.id==='brick_painted'&&g.userData.slot.accent==='#302728');

   await check('dark wall panels keep navy','wall_skin','cladding','#1f2c37',true,g=>g.userData.slot.accent==='#1f2c37');
   await check('red entry keeps its accent','door','door','#b52b36',true);
   await test(t.id+' brick piers retain brick',()=>assert.ok(Object.values(baked.source).some(g=>g.userData.slot.id==='brick_painted'&&g.userData.slot.accent==='#302728'&&g.userData.partRanges.some(r=>r.kind==='column'))));
  }
  if(t.id==='prairie_a'){
   await test(t.id+' slab faces remain inside pedestal outer faces',()=>{
    const b=plan.buildings[0],deck=b.porches.find(p=>p.id==='front-porch');
    const bounds=p=>[Math.min(...p.map(v=>v[0])),Math.min(...p.map(v=>v[1])),Math.max(...p.map(v=>v[0])),Math.max(...p.map(v=>v[1]))];
    const slab=bounds(deck.polygon);
    for(const p of b.porches.filter(p=>p.id.startsWith('pedestal-'))){
     const box=bounds(p.polygon),left=(box[0]+box[2])/2<(slab[0]+slab[2])/2;
     assert.ok(slab[1]-box[1]>.02,'front slab face recessed from pedestal');
     assert.ok(left?slab[0]-box[0]>.02:box[2]-slab[2]>.02,'side slab face recessed from pedestal');
     let faces=0;
     for(const g of Object.values(baked.source))for(const r of g.userData.partRanges.filter(r=>r.kind==='porch-floor')){
      const a=g.attributes.position;
      for(let i=r.start;i<r.start+r.count;i+=3){
       const v=[0,1,2].map(j=>[a.getX(i+j)/.3048,-a.getZ(i+j)/.3048,a.getY(i+j)/.3048-(b.base||0)]);
       if(Math.max(...v.map(q=>q[2]))>deck.floor+.001||Math.min(...v.map(q=>q[2]))>=deck.floor-.001)continue;
       const xs=v.map(q=>q[0]),ys=v.map(q=>q[1]);
       if(Math.max(...ys)-Math.min(...ys)<1e-4&&Math.max(...xs)>box[0]&&Math.min(...xs)<box[2]){
        assert.ok(ys[0]-box[1]>.02,'rendered deck face clears pedestal front over its height');faces++;
       }
       if(Math.max(...xs)-Math.min(...xs)<1e-4&&Math.max(...ys)>box[1]&&Math.min(...ys)<box[3]){
        assert.ok(left?xs[0]-box[0]>.02:box[2]-xs[0]>.02,'rendered deck face clears pedestal side over its height');faces++;
       }
      }
     }
     assert.ok(faces>0,'actual deck slab faces checked');

    }
   });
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
