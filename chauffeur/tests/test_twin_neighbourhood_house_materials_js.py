"""Street material choices exercise real batch, flat colour and traced plans."""
import json
from pathlib import Path
from test_twin_neighbourhood_types_js import LOADER, ROOT
from twin_editor_dom import run_node

DRIVER = LOADER.split('const {houseTypes', 1)[0] + r"""
const THREE=await import('three');
const {MATERIAL_CHOICES,houseParts,pickedFinish}=await import(file('static/twin/neighbourhood/colours.js'));
const {decodeLight}=await import(file('static/twin/neighbourhood/light.js'));
const {resolveHouseParts}=await import(file('static/twin/neighbourhood/houses.js'));
const {KIT_MATERIALS,typePlan,planMainFinishes}=await import(file('static/twin/neighbourhood/types.js'));
const {createTypeBatches,materialAliases}=await import(file('static/twin/neighbourhood/batch.js'));
const {pickedColour,slotColour}=await import(file('static/twin/neighbourhood/houses.js'));
const wall={slot:'cladding',id:'lap_siding_smooth',accent:'#aa3344'},roof={slot:'roof',id:'architectural_shingle'};
const parts=houseParts([{slot:wall,area:900},{slot:roof,area:1000}]);
for(const part of ['wall','roof'])for(const key of MATERIAL_CHOICES[part]){
 const slot=part==='wall'?wall:roof,picks={materials:{[part]:key},colours:{}};
 assert.equal(pickedFinish(slot,parts,picks).id,KIT_MATERIALS[key]);
 const fit={type:'test',position:[0,0],rotation:0,scale:[1,1],mirror:false,palette:{wall:'#aabbcc',roof:'#445566'}};
 const material=new THREE.MeshStandardMaterial(),geometry=new THREE.BoxGeometry();
 const b=createTypeBatches({assign:{a:fit,b:fit},records:['a','b'].map(id=>({id,outline:[[0,0],[1,0],[1,1]]})),height:()=>0,
   partsFor:()=>parts,picksFor:id=>id==='a'?picks:null,materialFor:()=>({material})});
 try{b.add({id:'test'},{source:{one:geometry},slots:{one:slot},dispose(){geometry.dispose();}});
  const own=b.meshes.find(m=>m.userData.instances.some(i=>i.house==='a'));
  assert.equal(own.userData.materialId,KIT_MATERIALS[key]);
  assert.equal(b.meshes.find(m=>m.userData.instances.some(i=>i.house==='b')).userData.materialId,slot.id);
 }finally{b.dispose();material.dispose();}
}
assert.equal(pickedColour(wall,parts,{materials:{wall:'brick'},colours:{wall:'#ff0000'}}),null);
const f=[{slot:'cladding',id:'picked',count:1,picked:true},{slot:'cladding',id:'auto',count:100}];
assert.equal(materialAliases(f,1).get(JSON.stringify(['cladding','auto'])),'picked');
assert.equal(materialAliases(f.map(r=>({...r,picked:true})),1).size,0);
for(const t of input.templates){
 const type={id:t.id,template:t,spec:{template:t.id,optional:[],delta:[0,0],colours:{wall:'#aabbcc',trim:'#eeeeee',roof:'#445566',door:'#223344'}}};
 const before=typePlan(type),after=typePlan(type,{wall:'board_and_batten',roof:'slate'});
 const light=decodeLight(readFileSync(input.root+'/static/twin/neighbourhood/light/'+t.id+'.bin'));
 const main=resolveHouseParts(light.meshes).main;
 const b=before.buildings[0];
 assert.deepEqual(planMainFinishes(before).wall,main.wall,t.id);
 const refs=value=>!value||typeof value!=='object'?[]:[...(value.part?[value]:[]),...Object.values(value).flatMap(refs)];
 assert.ok(refs(after).some(r=>r.part==='wall'&&r.id==='board_and_batten'),t.id);
 assert.equal(after.buildings[0].materials.roof.id,'slate_roof',t.id);
 assert.ok(refs(after).some(r=>r.part==='roof'&&r.id==='slate_roof'));
 assert.deepEqual(typePlan(type),before);
 assert.deepEqual(after.buildings[0].chimneys,before.buildings[0].chimneys);
}
const {bakeType}=await import(file('static/twin/neighbourhood/bake.js'));
for(const name of ['suburban_1990s_a','contemporary_farmhouse_c','modern_prairie_a','mid_century_b']){
 const t=input.templates.find(t=>t.id===name),type={id:t.id,template:t,spec:{template:t.id,optional:t.optional.map(o=>o.id),delta:[0,0],colours:{wall:'#aabbcc',trim:'#eeeeee',roof:'#445566',door:'#223344'}}};
 const before=typePlan(type),light=decodeLight(readFileSync(input.root+'/static/twin/neighbourhood/light/'+t.id+'.bin')),main=resolveHouseParts(light.meshes).main;
 const bake=await bakeType(typePlan(type,{wall:'board_and_batten',roof:'slate'},main),input.kit,'high');
 const plain=await bakeType(typePlan(type,{wall:'lap_siding_smooth',roof:'standing_seam'},main),input.kit,'high');
 try{
  assert.ok(Object.values(bake.slots).some(s=>s.part==='wall'&&s.id==='board_and_batten'),name);
  assert.ok(Object.values(bake.slots).some(s=>s.part==='roof'&&s.id==='slate_roof'),name);
  const battens=b=>Object.values(b.source).reduce((n,g)=>n+(g.userData.partRanges||[]).filter(r=>r.part==='batten'||r.kind==='batten'||r.bakePart==='batten').reduce((v,r)=>v+r.count,0),0);
  // New battens are real triangles, rather than just a changed slot descriptor.
  console.log('material bake',name,Object.values(bake.source).reduce((n,g)=>n+g.index.count,0),Object.values(plain.source).reduce((n,g)=>n+g.index.count,0),'battens',battens(bake),battens(plain));
  assert.ok(Object.values(bake.source).reduce((n,g)=>n+g.index.count,0)>Object.values(plain.source).reduce((n,g)=>n+g.index.count,0),name+' batten geometry');
  assert.ok(battens(bake)>battens(plain),name+' actual batten triangles');
  if(name==='contemporary_farmhouse_c'){
   const resolver=resolveHouseParts(light.meshes),fit={type:type.id,position:[0,0],rotation:0,scale:[1,1],mirror:false,palette:{wall:'#aabbcc',roof:'#445566',trim:'#eeeeee'}};
   const material=new THREE.MeshStandardMaterial(),batch=createTypeBatches({assign:{a:fit},records:[{id:'a',outline:[[0,0],[1,0],[1,1]]}],height:()=>0,partsFor:()=>resolver,
    picksFor:()=>({materials:{wall:'board_and_batten'},colours:{wall:'#ff0000',wall2:'#0000ff'}}),materialFor:()=>({material})});
   try{
    batch.add(type,{...bake,dispose(){}});const mesh=batch.meshes.find(m=>m.userData.slot==='cladding'&&m.userData.materialId==='board_and_batten');assert.ok(mesh);
    const colours=mesh.userData.instances.map(i=>mesh.getColorAt(i.id,new THREE.Color()).getHexString());
    assert.ok(colours.includes('ff0000')&&colours.includes('0000ff'),'main and second walls stay separately coloured in one material batch');
   }finally{batch.dispose();material.dispose();}
  }
  assert.deepEqual(typePlan(type),before);
 }finally{bake.dispose();plain.dispose();}
}
console.log('All choices, per-house batches, folding and '+input.templates.length+' plans passed');
"""

if __name__ == '__main__':
    templates = [json.loads(p.read_text(encoding='utf-8')) for p in
                 sorted((ROOT / 'static/twin/neighbourhood/templates').glob('*.json'))
                 if not p.name.endswith('.trace.json')]
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    manifest = json.loads((ROOT / 'twin_library/manifest.json').read_text(encoding='utf-8'))
    kit['manifest'] = {k: {**v, 'files': {}} for k, v in manifest.items()}
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'templates': templates, 'kit': kit})
    print(output)
    assert code == 0
