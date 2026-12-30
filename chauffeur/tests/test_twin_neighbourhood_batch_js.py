"""Batched exterior placement, material separation, winding and ownership."""
from pathlib import Path
import sys
from twin_editor_dom import run_node
from test_twin_neighbourhood_types_js import LOADER
ROOT = Path(__file__).resolve().parents[1]
DRIVER = LOADER + r"""
const THREE=await import('three');
const {createTypeBatches,textureUnits,materialAliases}=await import(file('static/twin/neighbourhood/batch.js'));
const {tint}=await import(file('static/twin/neighbourhood/houses.js'));

// Review 9: abort after the first eight instances, with the other mirror
// uploaded but unused. Keep a pre-existing user of the shared batch alive.
{
 const material=new THREE.MeshStandardMaterial(),g=new THREE.BoxGeometry();
 const fit={type:'old',position:[0,0],rotation:0,scale:[1,1],mirror:false,palette:{wall:'#aabbcc'}};
 const assign={old:fit,...Object.fromEntries(Array.from({length:9},(_,i)=>['new'+i,{...fit,type:'new',mirror:i===8}]))};
 const b=createTypeBatches({assign,records:Object.keys(assign).map(id=>({id,outline:[[0,0],[1,0],[1,1]]})),height:()=>0,materialFor:()=>({material})});
 const baked=()=>({source:{wall:g.clone()},slots:{wall:{slot:'cladding',id:'siding'}},dispose(){this.source.wall.dispose();}});
 try{
  b.add({id:'old'},baked());const mesh=b.meshes[0],bytes=mesh.geometry.attributes.position.array.byteLength,old=mesh.userData.instances[0];
  const steps=b.addSteps({id:'new'},baked(),{hidden:true});assert.equal(steps.next().done,false);steps.return();b.cancel('new');
  assert.equal(mesh.userData.geometryCount,1,'zero-user mirror geometry reclaimed');assert.equal(mesh.userData.instances.length,1);assert.equal(mesh.getVisibleAt(old.id),true);
  assert.ok(mesh.geometry.attributes.position.array.byteLength<=bytes*2);
 }finally{b.dispose();material.dispose();g.dispose();}
}

// Picked finishes can receive automatic folds but never become their source.
{
 const f=[{slot:'cladding',id:'brick_red',count:1,picked:true},{slot:'cladding',id:'lap_siding_smooth',count:100},
  {slot:'porch',id:'white_plaster_02',count:1,picked:true},{slot:'porch',id:'board_and_batten',count:1,picked:true}];
 const a=materialAliases(f,3);
 assert.equal(a.get(JSON.stringify(['cladding','lap_siding_smooth'])),'brick_red');
 assert.ok(!a.has(JSON.stringify(['cladding','brick_red'])));
 assert.ok(!a.has(JSON.stringify(['porch','board_and_batten'])));
}
// A hundred houses, with several pieces folded into one finish, exceed the
// initial instance capacity. Exercise the yielding API as well as sync add.
{
 const rows=Object.fromEntries(Array.from({length:120},(_,i)=>['many-'+i,{type:'many',position:[i*60,0],rotation:.4,scale:[.8,.86],mirror:!!(i%2),palette:{wall:'#aabbcc'}}]));
 const material=new THREE.MeshStandardMaterial(),sources={a:new THREE.BoxGeometry(),b:new THREE.BoxGeometry()},slots={a:{slot:'cladding',id:'brick'},b:{slot:'cladding',id:'brick'}};
 const b=createTypeBatches({assign:rows,records:Object.keys(rows).map(id=>({id,outline:[[0,0],[1,0],[1,1]]})),height:()=>0,materialFor:()=>({material})});
 let disposals=0,slices=0,next;const steps=b.addSteps({id:'many'},{source:sources,slots,dispose(){disposals++;Object.values(sources).forEach(g=>g.dispose());}},{hidden:true});
 do{next=steps.next();slices++;for(const m of b.meshes)for(const i of m.userData.instances)assert.equal(m.getVisibleAt(i.id),false,'unfinished type hidden at every yield');}while(!next.done);
 b.show('many');for(const m of b.meshes)for(const i of m.userData.instances)assert.equal(m.getVisibleAt(i.id),true);
 assert.equal(next.value.length,120);assert.ok(slices>20);assert.equal(b.meshes.length,1);assert.equal(b.meshes[0].instanceCount,240);
 assert.ok(b.meshes[0].maxInstanceCount>=240);b.dispose();assert.equal(disposals,1);material.dispose();
}
// Aborted and throwing additions roll back hidden instances in existing batches.
for(const throws of [false,true]){
 const row={type:'failed',position:[0,0],rotation:0,scale:[1,1],mirror:false,palette:{wall:'#aabbcc'}};
 const material=new THREE.MeshStandardMaterial(),g=new THREE.BoxGeometry();let disposals=0;
 const b=createTypeBatches({assign:{a:row},records:[{id:'a',outline:[[0,0],[1,0],[1,1]]}],height:()=>0,
  materialFor:(_,d)=>{if(d.id==='bad')throw Error('invented add failure');return {material};}});
 const steps=b.addSteps({id:'failed'},{source:{a:g,b:g},slots:{a:{slot:'cladding',id:'ok'},b:{slot:'roof',id:'bad'}},dispose(){disposals++;g.dispose();}},{hidden:true});
 assert.equal(steps.next().done,false);
 for(const m of b.meshes)for(const i of m.userData.instances)assert.equal(m.getVisibleAt(i.id),false);
 if(throws)assert.throws(()=>{while(!steps.next().done){}},/invented add failure/);else steps.return();
 for(const m of b.meshes){assert.equal(m.userData.instances.length,0);assert.equal(m.userData.triangles,0);}
 b.dispose();b.dispose();assert.equal(disposals,1);material.dispose();
}
// Detailed, unmapped finishes use the requested linear colour, including
// a pending map and the flat fallback after a failed texture load.
for(const [id,slot,finish] of [['board_and_batten','cladding','#26384f'],['painted_trim','door','#303536']]){
 const material=new THREE.MeshStandardMaterial({color:'#e8e9e4'}),g=new THREE.BoxGeometry();
 const row={type:'flat',position:[0,0],rotation:0,scale:[1,1],mirror:false,palette:{wall:finish,door:finish}};
 const b=createTypeBatches({assign:{flat:row},records:[{id:'flat',outline:[[0,0],[1,0],[1,1]]}],height:()=>0,
  materialFor:()=>({material,colour:'#e8e9e4',meanColor:'#aaaaaa'})});
 b.add({id:'flat'},{source:{flat:g},slots:{flat:{id,slot}},dispose(){g.dispose();}});
 const [mesh]=b.meshes,draws=b.meshes.length;
 for(const event of [null,'texturesattached']){
  if(event)material.dispatchEvent({type:event});
  const effective=mesh.getColorAt(0,new THREE.Color()).multiply(material.color).toArray(),target=new THREE.Color(finish).toArray();
  assert.ok(effective.every((v,i)=>Math.abs(v-target[i])<1e-6),id+' exact flat finish');
  assert.equal(b.meshes.length,draws);assert.equal(textureUnits(material),3);
 }
 b.dispose();material.dispose();
}

// Folding changes the shared finish, while each original piece keeps its
// palette role, accent and natural-floor rule (including late map updates).
for(const direction of ['none','painted_trim','concrete_floor_02']){
 const aliases=new Map();
 if(direction!=='none')for(const slot of ['porch','foundation'])aliases.set(JSON.stringify([slot,direction]),direction==='painted_trim'?'concrete_floor_02':'painted_trim');
 const row={type:'colours',position:[0,0],rotation:0,scale:[1,1],mirror:false,palette:{wall:'#aa2222',trim:'#f0f0f0'}};
 const descriptors={posts:{slot:'porch',id:'painted_trim'},floor:{slot:'porch',id:'concrete_floor_02'},
  natural:{slot:'porch',id:'concrete_floor_02',naturalFloor:true},accent:{slot:'porch',id:'painted_trim',accent:'#112244'},
  concrete:{slot:'foundation',id:'painted_trim'},otherBase:{slot:'foundation',id:'concrete_floor_02'}};
 for(const [key,d]of Object.entries(descriptors)){
  const swatch='#8899aa',g=new THREE.BoxGeometry(),material=new THREE.MeshStandardMaterial({color:swatch}),map=new THREE.Texture();
  let requested;const requestedIds=[];
  const b=createTypeBatches({assign:{colours:row},records:[{id:'colours',outline:[[0,0],[1,0],[1,1]]}],height:()=>0,aliases,colourFor:()=>({meanColor:'#aabbcc'}),
   materialFor:(_,descriptor)=>{requested??=descriptor.id;requestedIds.push(descriptor.id);return {material,colour:swatch,meanColor:'#aabbcc'};}});
  b.add({id:'colours',accentJitter:0},{source:{[key]:g},slots:{[key]:d},dispose(){g.dispose();}});
  assert.equal(requested,aliases.get(JSON.stringify([d.slot,d.id]))||d.id,direction+' material lookup');
  for(const mapped of [false,true,false]){
   material.map=mapped?map:null;material.color.set(mapped?'#ddeeff':swatch);material.dispatchEvent({type:'texturesattached'});
   const rgb=b.meshes[0].getColorAt(0,new THREE.Color()).toArray();
   const finish=(d.naturalFloor?'#aabbcc':null)||d.accent||(d.slot==='foundation'&&d.id==='painted_trim'?'#9d9991':key==='posts'?row.palette.trim:row.palette.wall);
   const expected=d.naturalFloor&&!aliases.has(JSON.stringify([d.slot,d.id]))?[1,1,1]:d.accent?new THREE.Color(finish).toArray().map((v,i)=>v/(new THREE.Color(mapped?'#aabbcc':swatch).toArray()[i]*(mapped?material.color.toArray()[i]:1))):tint(finish,mapped?'#aabbcc':swatch,mapped,mapped?material.color.toArray():null,true);
   assert.ok(rgb.every((v,i)=>Math.abs(v-expected[i])<1e-6),direction+' '+key+' mapped='+mapped);
  }
  assert.deepEqual(requestedIds,[aliases.get(JSON.stringify([d.slot,d.id]))||d.id],'folded natural floor reads colour without creating its own material');
  b.dispose();map.dispose();material.dispose();
 }
}
// Secondary slots collapse before either defining house finish is touched.
{
 const finishes=['cladding','roof','porch','foundation'].flatMap(slot=>['a','b','c'].map((id,i)=>({slot,id,count:i+1})));
 for(let budget=12;budget>=4;budget--){
  const aliases=materialAliases(finishes,budget);
  if([...aliases.keys()].some(k=>['cladding','roof'].includes(JSON.parse(k)[0])))
   for(const slot of ['porch','foundation'])assert.equal(new Set(['a','b','c'].map(id=>aliases.get(JSON.stringify([slot,id]))||id)).size,1);
 }
}
const source={},slots={};
for(const id of ['brick','plaster']){
 const key='cladding:'+id;source[key]=new THREE.BoxGeometry(4,3,2).translate(.75,0,0);slots[key]={slot:'cladding',id,role:'siding'};
}
const assign={a:{type:'one',position:[30,70],rotation:.7,scale:[1.1,.9],mirror:false,palette:{wall:'#aabbcc',trim:'#ffffff',roof:'#334455'}},b:{type:'one',position:[-20,90],rotation:-.4,scale:[.9,1.1],mirror:true,palette:{wall:'#bbccaa',trim:'#eeeeee',roof:'#445566'}}};
assign.c={...assign.a,position:[40,80]};
assign.d={...assign.a,type:'two',position:[5000,0]};
const records=Object.keys(assign).map(id=>({id,outline:[[1,2],[2,2],[2,3],[1,3]]}));

for(const attachedFirst of [true,false]){
 const flat='#f4f1ea',mean='#8e887b',texture=new THREE.Texture();
 const material=new THREE.MeshStandardMaterial({color:flat});
 const change=(map,colour)=>{material.map=map;material.color.set(colour);material.dispatchEvent({type:'texturesattached'});};
 if(attachedFirst)change(texture,'#ffffff');
 const batches=createTypeBatches({assign,records,height:()=>0,materialFor:()=>({material,colour:flat,meanColor:mean})});
 const key='cladding:plaster';
 batches.add({id:'one'},{source:{[key]:source[key]},slots:{[key]:slots[key]},dispose(){}});
 const [mesh]=batches.meshes,count=mesh.instanceCount;
 const check=(reference,mapped)=>{
  assert.equal(batches.meshes[0],mesh);assert.equal(mesh.instanceCount,count);
  const actual=new THREE.Color();mesh.getColorAt(0,actual);
  const expected=tint(assign.a.palette.wall,reference,mapped,mapped?material.color.toArray():null,true);
  assert.ok(actual.toArray().every((v,i)=>Math.abs(v-expected[i])<1e-6));
 };
 check(attachedFirst?mean:flat,attachedFirst);
 change(texture,'#ffffff');check(mean,true);
 material.color.set(flat);material.dispatchEvent({type:'materialparamschange'});check(mean,true);
 change(texture,'#ffffff');check(mean,true);
 change(null,flat);check(flat,false);
 batches.dispose();
 assert.equal(material._listeners?.texturesattached?.length||0,0);
 assert.equal(material._listeners?.materialparamschange?.length||0,0);
 texture.dispose();material.dispose();
}
for(const id of ['painted_trim','concrete_floor_02','lap_siding_smooth']){
 const swatch='#817a70',mean='#aa8f77',tileTint='#ccbbaa';
 const material=new THREE.MeshStandardMaterial({color:swatch});
 const texture=new THREE.Texture(),geometry=new THREE.BoxGeometry();
 const slot={slot:'porch',id,role:'patio_concrete'};
 const batches=createTypeBatches({assign,records,height:()=>0,
  materialFor:()=>({material,colour:swatch,meanColor:mean})});
 batches.add({id:'one'},{source:{floor:geometry,post:geometry},slots:{floor:{...slot,naturalFloor:true},post:slot},dispose(){}});
 assert.equal(batches.meshes.length,1,'floor and post use the same draw batch');
 const [mesh]=batches.meshes;
 const count=mesh.instanceCount/2;
 const close=(actual,expected)=>assert.ok(actual.every((v,i)=>Math.abs(v-expected[i])<1e-6));
 const check=(base,mapped)=>{
  for(let i=0;i<count;i++){
   const floor=mesh.getColorAt(i,new THREE.Color());
   const post=mesh.getColorAt(i+count,new THREE.Color());
   const lot=assign[mesh.userData.instances[i].house].palette[id==='painted_trim'?'trim':'wall'];
   close(floor.toArray(),[1,1,1]);
   close(floor.multiply(material.color).toArray(),tint(base));
   close(post.toArray(),tint(lot,mapped?mean:swatch,mapped,mapped?material.color.toArray():null,true));
  }
 };
 check(swatch,false);
 material.map=texture;material.color.set(tileTint);material.dispatchEvent({type:'texturesattached'});
 check(tileTint,true);
 material.map=null;material.color.set(swatch);material.dispatchEvent({type:'texturesattached'});
 check(swatch,false);
 batches.dispose();geometry.dispose();texture.dispose();material.dispose();
}
{
 const swatch='#817a70',mean='#aa8f77',geometry=new THREE.BoxGeometry(),texture=new THREE.Texture();
 const material=new THREE.MeshStandardMaterial({color:swatch});
 const batches=createTypeBatches({assign,records,height:()=>0,materialFor:()=>({material,colour:swatch,meanColor:mean})});
 batches.add({id:'one'},{source:{base:geometry},slots:{base:{slot:'foundation',id:'painted_trim'}},dispose(){}});
 const [mesh]=batches.meshes;
 const check=mapped=>{
  for(const {house,id} of mesh.userData.instances){
   const finish='#9d9991';
   const expected=tint(finish,mapped?mean:swatch,mapped,mapped?material.color.toArray():null,true);
   assert.ok(mesh.getColorAt(id,new THREE.Color()).toArray().every((v,i)=>Math.abs(v-expected[i])<1e-6),'only flat painted foundations use neutral concrete');
  }
 };
 check(false);material.map=texture;material.color.set('#ccbbaa');material.dispatchEvent({type:'texturesattached'});check(true);
 material.map=null;material.color.set(swatch);material.dispatchEvent({type:'texturesattached'});check(false);
 batches.dispose();geometry.dispose();texture.dispose();material.dispose();
}
const mats=new Map();let sourceDisposals=0;
for(const g of Object.values(source))g.addEventListener('dispose',()=>sourceDisposals++);
let released=false;const baked={source,slots,dispose(){if(released)return;released=true;Object.values(source).forEach(g=>g.dispose());}};
const batches=createTypeBatches({assign,records,height:(x,y)=>x+y,materialFor:(key,d)=>{const material=new THREE.MeshStandardMaterial({color:'#aabbcc'});mats.set(d.id,material);return {material,colour:'#aabbcc'};}});
batches.add({id:'one'},baked);
assert.equal(batches.meshes.length,2,'brick and plaster never share a batch');
for(const mesh of batches.meshes){
 assert.ok(mesh.isBatchedMesh);assert.equal(mesh.instanceCount,3);assert.equal(mesh.userData.instances.length,3);
 assert.equal(mesh.userData.geometryCount,2,'one geometry per type and reflection parity');
 for(const {house,id,geometryId} of mesh.userData.instances){
  const f=assign[house],m=new THREE.Matrix4();mesh.getMatrixAt(id,m);
  const expected=new THREE.Matrix4().compose(new THREE.Vector3(f.position[0],3,-f.position[1]),new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0,1,0),f.rotation),new THREE.Vector3(f.scale[0]/.3048,1/.3048,f.scale[1]/.3048));
  assert.ok(m.elements.every((v,i)=>Math.abs(v-expected.elements[i])<1e-4));assert.ok(m.determinant()>0,'reflection is baked so all instance windings agree');
  const colour=new THREE.Color();mesh.getColorAt(id,colour);const c=tint(f.palette.wall,'#aabbcc',false,null,true);assert.ok(colour.toArray().every((v,i)=>Math.abs(v-c[i])<1e-5));
  // Ray from the outside toward the transformed +X face; FrontSide must hit,
  // including the reflected geometry (whose +X face came from source -X).
  const centre=new THREE.Vector3().applyMatrix4(m),direction=new THREE.Vector3(1,0,0).transformDirection(m);
  const range=mesh.getGeometryRangeAt(geometryId,{}),bounds=new THREE.Box3();mesh.getBoundingBoxAt(geometryId,bounds);assert.ok(Math.abs(bounds.min.x-(f.mirror?-2.75:-1.25))<1e-6,'actual reflected vertices');
  const g=new THREE.BufferGeometry();g.setAttribute('position',mesh.geometry.attributes.position);g.setIndex(mesh.geometry.index);g.setDrawRange(range.start,range.count);
  const o=new THREE.Mesh(g,new THREE.MeshBasicMaterial({side:THREE.FrontSide}));o.matrixAutoUpdate=false;o.matrix.copy(m);o.updateMatrixWorld(true);
  assert.ok(new THREE.Raycaster(centre.clone().addScaledVector(direction,100),direction.clone().negate()).intersectObject(o).length,'mirrored exterior faces outward');o.material.dispose();
 }
}
const extra=Object.fromEntries(Object.entries(source).map(([key,g])=>[key,g.clone()]));let extraDisposals=0;for(const g of Object.values(extra))g.addEventListener('dispose',()=>extraDisposals++);
batches.add({id:'two'},{source:extra,slots,dispose(){Object.values(extra).forEach(g=>g.dispose());}});
for(const mesh of batches.meshes){assert.equal(mesh.userData.geometryCount,3);assert.equal(mesh.instanceCount,4);assert.ok(mesh.boundingSphere.containsPoint(new THREE.Vector3(5000,3,0)),'progressive types update live culling bounds');}
const m=new THREE.MeshStandardMaterial();const tex=new THREE.Texture();for(const prop of ['map','normalMap','roughnessMap','metalnessMap','aoMap','alphaMap'])m[prop]=tex;
assert.equal(textureUnits(m),9,'six map samplers plus matrices, indirect and colour data textures');assert.ok(textureUnits(m)<16);
const mapped=new THREE.MeshStandardMaterial();for(const name of ['map','normalMap','roughnessMap','aoMap'])mapped[name]=new THREE.Texture();
assert.equal(textureUnits(mapped),7);assert.ok(textureUnits(mapped)<16,'mapped brick kit stays below sixteen units');
for(const name of ['map','normalMap','roughnessMap','aoMap'])mapped[name].dispose();mapped.dispose();
const finishes=[{slot:'cladding',id:'brick',count:10},{slot:'cladding',id:'plaster',count:1},{slot:'roof',id:'shingle',count:8},{slot:'roof',id:'tile',count:2}];
assert.equal(materialAliases(finishes,4).size,0);const aliases=materialAliases(finishes,2);
assert.equal(aliases.get(JSON.stringify(['cladding','plaster'])),'brick');assert.equal(aliases.get(JSON.stringify(['roof','tile'])),'shingle');
const reduced=createTypeBatches({assign,records,height:()=>0,aliases,colourFor:()=>({meanColor:'#aabbcc'}),materialFor:()=>({material:new THREE.MeshStandardMaterial(),colour:'#aabbcc'})});
reduced.add({id:'one'},{source,slots,dispose(){}});assert.equal(reduced.meshes.length,1);assert.equal(reduced.meshes[0].instanceCount,6);reduced.dispose();
let gpu=0,textures=0;for(const mesh of batches.meshes){mesh.geometry.addEventListener('dispose',()=>gpu++);for(const t of [mesh._matricesTexture,mesh._indirectTexture,mesh._colorsTexture])t.addEventListener('dispose',()=>textures++);}
batches.dispose();batches.dispose();assert.equal(sourceDisposals,2);assert.equal(extraDisposals,2);assert.equal(gpu,2);assert.equal(textures,6);
for(const material of mats.values())material.dispose();
console.log('ok instance fit/palette, two material ids, reflection winding, nine texture units, exact disposal counts');
// The actual GPU instance-colour path must preserve authored brick hues.
for(const mid of ['brick_red','brick_brown','brick_buff']){
 const geometry=new THREE.BoxGeometry(4,3,2),material=new THREE.MeshStandardMaterial({color:'#ffffff'});
 for(const prop of ['map','normalMap','roughnessMap'])material[prop]=new THREE.Texture();
 assert.equal(textureUnits(material),6,'three PBR maps plus existing batch data textures');
 const brick=createTypeBatches({assign,records,height:()=>0,materialFor:()=>({material,colour:'#ffffff'})});
 brick.add({id:'one'},{source:{brick:geometry},slots:{brick:{slot:'cladding',id:mid,role:'siding'}},dispose(){geometry.dispose();}});
 for(const mesh of brick.meshes)for(const {id}of mesh.userData.instances){
  const colour=new THREE.Color();mesh.getColorAt(id,colour);
  assert.ok(Math.abs(colour.r-colour.g)<1e-6&&Math.abs(colour.g-colour.b)<1e-6,'no palette hue in brick');
  assert.ok(colour.r>=.94&&colour.r<=1.06,'brick value jitter bounded to six percent');
 }
 brick.dispose();for(const prop of ['map','normalMap','roughnessMap'])material[prop].dispose();material.dispose();
}
console.log('ok authored brick actual batch colours and unchanged three-map texture usage');

const accent='#363638',reference='#eeeeee',accentSlots=['cladding','trim','door','garage','porch'];
const accentAssign={a:assign.a,b:assign.b};
for(const aliased of [false,true]){
 const source={},slots={};let released=0;
 const add=(key,slot,id,accent)=> {
  source[key]=new THREE.BoxGeometry(4,3,2).translate(accent?.75:0,0,0);
  source[key].addEventListener('dispose',()=>released++);
  slots[key]={slot,id,role:'siding',...(accent?{accent}:{})};
 };
 add('main','cladding','pale');
 for(const slot of accentSlots)add(slot,slot,aliased&&slot==='cladding'?'rare':'pale',accent);
 const material=new THREE.MeshStandardMaterial({color:reference});
 const aliases=materialAliases([{slot:'cladding',id:'pale',count:2},{slot:'cladding',id:'rare'}],1);
 const batches=createTypeBatches({assign:accentAssign,records,height:()=>0,aliases,colourFor:()=>({meanColor:'#aabbcc'}),
  materialFor:()=>({material,colour:reference})});
 batches.add({id:'one',accentJitter:0},{source,slots,dispose(){Object.values(source).forEach(g=>g.dispose());}});
 assert.equal(batches.meshes.length,accentSlots.length);
 const wall=batches.meshes.find(m=>m.userData.slot==='cladding');
 assert.equal(wall.instanceCount,4);
 assert.equal(wall.userData.geometryCount,4,'main and accent each have a mirrored geometry');
 assert.ok(wall.maxInstanceCount>=4);
 const read=(mesh,id)=>mesh.getColorAt(id,new THREE.Color()).toArray();
 const close=(values,expected)=>values.every((v,i)=>Math.abs(v-expected[i])<1e-5);
 for(const mesh of batches.meshes){
  const instances=mesh.userData.instances;
  const accents=mesh===wall?instances.slice(2):instances;
  for(const {id} of accents)
   assert.ok(close(read(mesh,id).map((v,i)=>v*tint(reference)[i]),tint(accent)),mesh.userData.slot+' reaches the dark accent');
 }
 assert.ok(!close(read(wall,0),read(wall,1)),'main palette differs by lot');
 assert.ok(!close(read(wall,0),read(wall,2)),'main and accent differ');
 let gpu=0,textures=0;
 for(const mesh of batches.meshes){
  mesh.geometry.addEventListener('dispose',()=>gpu++);
  for(const texture of [mesh._matricesTexture,mesh._indirectTexture,mesh._colorsTexture])
   texture.addEventListener('dispose',()=>textures++);
 }
 batches.dispose();batches.dispose();material.dispose();
 assert.equal(released,6);assert.equal(gpu,5);assert.equal(textures,15);
}
const sourceAccent=new THREE.BoxGeometry(),materialAccent=new THREE.MeshStandardMaterial();
const colourful=createTypeBatches({assign:accentAssign,records,height:()=>0,
 materialFor:()=>({material:materialAccent,colour:'#ffffff'})});
const bakedAccent={source:{accent:sourceAccent},slots:{accent:{slot:'cladding',id:'pale',accent}},dispose(){}};
for(let i=0;i<2;i++)colourful.add({id:'one',accentJitter:.06},bakedAccent);
const coloured=colourful.meshes[0];
const colourAt=id=>coloured.getColorAt(id,new THREE.Color()).toArray();
const lotColours=[colourAt(0),colourAt(1)];
assert.deepEqual(lotColours,[colourAt(2),colourAt(3)],'stable per lot key');
assert.notDeepEqual(...lotColours,'nonzero jitter differs between these lot keys');
// The kit jitters RGB bytes by 6%, with rounding, before converting to linear.
for(const rgb of lotColours)rgb.forEach((v,i)=>{
 const byte=parseInt(accent.slice(1+i*2,3+i*2),16);
 const hex=n=>'#'+Math.round(byte*n).toString(16).repeat(3);
 assert.ok(v>=tint(hex(.94))[0]-1e-7&&v<=tint(hex(1.06))[0]+1e-7);
});
colourful.dispose();sourceAccent.dispose();materialAccent.dispose();
console.log('ok shared accent batches, aliasing, mirrors, disposal, and stable kit jitter');
"""

DRIVER += r"""
const check=async(name,fn)=>{await fn();console.log('ok '+name);};
await check('a porch piece folded into another finish never reads as a changed wall',async()=>{
 const slots={wall:{slot:'cladding',id:'lap_siding_smooth'},roof:{slot:'roof',id:'architectural_shingle'},porch:{slot:'porch',id:'lap_siding_smooth'}};
 const source=Object.fromEntries(Object.keys(slots).map(k=>[k,new THREE.BoxGeometry(k==='porch'?5:20,20,20)])),material=new THREE.MeshStandardMaterial();
 const row=()=>({type:'t',position:[0,0],rotation:0,scale:[1,1],mirror:false,palette:{wall:'#aabbcc',trim:'#ffffff',roof:'#444444'}}),outline=[[0,0],[1,0],[1,1]];
 const b=createTypeBatches({assign:{a:row(),b:row()},records:['a','b'].map(id=>({id,outline})),height:()=>0,materialFor:()=>({material,colour:'#ffffff'}),
  picksFor:id=>id==='b'?{colours:{},materials:{wall:'brick'}}:null,aliases:new Map([[JSON.stringify(['porch','lap_siding_smooth']),'painted_trim']])});
 try{b.add({id:'t'},{source,slots,dispose(){Object.values(source).forEach(g=>g.dispose());}});
  assert.ok(b.meshes.some(m=>m.userData.materialId==='painted_trim'),'the porch piece was folded');
  assert.deepEqual(JSON.parse(b.materialStamp('a')),{wall:'lap_siding_smooth',roof:'architectural_shingle'});
  assert.equal(JSON.parse(b.materialStamp('b')).roof,'architectural_shingle');assert.match(JSON.parse(b.materialStamp('b')).wall,/brick/);
 }finally{b.dispose();material.dispose();}
});
for(const authoredMap of [false,true])await check('fixed parts and unlimited exact map picks '+authoredMap,async()=>{
 const slots={wall:{slot:'cladding',id:'lap_siding_smooth',accent:'#aa3344'},trim:{slot:'trim',id:'painted_trim',accent:'#eeeeee'},
 trim2:{slot:'cladding',id:'painted_trim',accent:'#223344'},door:{slot:'door',id:'painted_trim',accent:'#334455'},garage:{slot:'garage',id:'painted_trim',accent:'#445566'},roof:{slot:'roof',id:'architectural_shingle',accent:'#222222'}};
 const source=Object.fromEntries(Object.keys(slots).map(k=>[k,new THREE.BoxGeometry()])),fit={type:'fixed',position:[0,0],rotation:0,scale:[1,1],mirror:false,palette:{wall:'#aabbcc',trim:'#ffffff',roof:'#444444'}};
 const materials=[];let picks=null;
 const b=createTypeBatches({assign:{a:fit},records:[{id:'a',outline:[[0,0],[1,0],[1,1]]}],height:()=>0,picksFor:()=>picks,
 materialFor:()=>{const material=new THREE.MeshStandardMaterial({color:'#345678',map:new THREE.Texture()});materials.push(material);return {material,colour:'#345678',meanColor:'#050709',authoredMap};}});
 try{b.add({id:'fixed',accentJitter:.1},{source,slots,dispose(){Object.values(source).forEach(g=>g.dispose());}});
 const original=b.meshes.map(m=>m.getColorAt(0,new THREE.Color()).toArray());
 for(const hex of ['#ffffff','#000000','#ff0066']){picks={colours:Object.fromEntries(['wall','trim','trim2','door','garage','roof'].map(p=>[p,hex]))};b.repaint('a');
 for(const m of b.meshes){const result=m.getColorAt(0,new THREE.Color()).multiply(new THREE.Color('#050709')).multiply(m.material.color).toArray(),target=new THREE.Color(hex).toArray();assert.ok(result.every((v,i)=>Math.abs(v-target[i])<1e-5));}}
 picks=null;b.repaint('a');b.meshes.forEach((m,i)=>assert.deepEqual(m.getColorAt(0,new THREE.Color()).toArray(),original[i]));
 }finally{b.dispose();materials.forEach(m=>{m.map.dispose();m.dispose();});}
});

"""

if __name__ == '__main__':
    code, out = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(out)
    sys.exit(1 if code is None else code)
