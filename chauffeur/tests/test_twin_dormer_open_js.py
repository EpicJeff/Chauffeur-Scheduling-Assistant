"""Dormer openings through the real generator, using invented houses only."""
from pathlib import Path
import sys
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
// Count the real visibility entry point, including calls from mounted renders.
registerHooks({load(url,ctx,next){
 const loaded=next(url,ctx);
 return url.endsWith('/twin_visibility.js')?{...loaded,source:loaded.source.toString().replace(
  'function enforce(root) {','function enforce(root) { globalThis.__dormerVisibilityEnforces=(globalThis.__dormerVisibilityEnforces||0)+1;')}:loaded;
}});
const G=await import(file('static/twin/twin_generator.js'));
const R=await import(file('static/twin/twin_roof.js'));
const P=await import(file('tests/twin_through_roof_probe.mjs'));
const {structurePatch}=await import(file('static/twin/structure_patch.js'));
const {keyInputs}=await import(file('static/twin/bake/key_inputs.js'));
{
 const stamp=plan=>keyInputs({plan}).generator;
 const ordinary={buildings:[],site:{}};
 assert.equal(stamp(ordinary),'windows-wall-cap-1','unmarked plan keeps exact stamp');
 assert.equal(stamp({...ordinary,site:{grade_marks:[]}}),stamp(ordinary));
 assert.equal(stamp({...ordinary,site:{grade_marks:[{kind:'point',points:[[0,0]],heights:[4],blends:[10]}]}}),
  stamp(ordinary)+'+marks-over-pads-1');
 console.log('PASS marks_only_advance_generator_stamp_when_present');
}
const build=async b=>{const o=G.buildTwin({buildings:[b],site:{},materials:{}},{materials:{}},'low',{viewing:true});await o.ready;return o;};
function hits(rows,x,y){return rows.flatMap(({tri:[a,b,c],...r})=>{
 const d=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1]);if(Math.abs(d)<1e-9)return [];
 const u=((b[1]-c[1])*(x-c[0])+(c[0]-b[0])*(y-c[1]))/d,v=((c[1]-a[1])*(x-c[0])+(a[0]-c[0])*(y-c[1]))/d;
 return u>=-1e-6&&v>=-1e-6&&u+v<=1+1e-6?[{...r,z:u*a[2]+v*b[2]+(1-u-v)*c[2]}]:[];
});}
function wallHit(rows,axis,line,u,z){return rows.some(({tri})=>{
 if(tri.some(p=>Math.abs(p[axis]-line)>2e-4))return false;
 const [a,b,c]=tri.map(p=>[p[1-axis],p[2]]),d=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1]);
 if(Math.abs(d)<1e-10)return false;
 const s=((b[1]-c[1])*(u-c[0])+(c[0]-b[0])*(z-c[1]))/d,t=((c[1]-a[1])*(u-c[0])+(a[0]-c[0])*(z-c[1]))/d;
 return s>=-1e-5&&t>=-1e-5&&s+t<=1+1e-5;
});}
const underside=(s,p,flat)=>{
 const pl=R.planes(s).reduce((a,b)=>(a[0]*p[0]+a[1]*p[1]+a[2]<b[0]*p[0]+b[1]*p[1]+b[2]?a:b));
 return R.sectionHeight(s,...p)-.25*(flat?Math.hypot(pl[0],pl[1],1):1)-.02;
};
// Scoped replacements must account for changed owners OUTSIDE the scope too.
async function patchParity(before,after,label){
 const old=await build(before),full=await build(after),scope=structurePatch(before,after);
 assert.ok(scope&&!scope.fallback,label+' scope');
 const patch=G.buildStructurePatch({buildings:[after],site:{},materials:{}},after,scope,{materials:{}},'low',{viewing:true});await patch.ready;
 const ids=new Set([...old.pieces.keys(),...full.pieces.keys(),...patch.pieces.keys()].map(k=>k.slice(after.id.length+1)));
 for(const id of ids){
  const actual=P.pieceTriangleBuffers(scope.owners.has(id)?patch:old,after,id);
  assert.deepEqual(actual,P.pieceTriangleBuffers(full,after,id),label+' all owners '+id+(scope.owners.has(id)?' replaced':' retained'));
 }
}
let failed=0;
const fixtures=P.openDormerFixtures(),windowed=structuredClone(fixtures[0]);windowed.id+='-window';
windowed.openings=[{id:'window',section:'d',gable:'front',kind:'window',x:9,width:2,sill:0,head:2}];
const doored=structuredClone(windowed);doored.id+='-door';
Object.assign(doored.openings[0],{id:'door',kind:'door',sill:-3});
for(const b of [...fixtures,windowed,doored]){
 try{
 const out=await build(b),rows=P.triangles(out,b),d=b.roof.sections[1],room=b.rooms[0];
 const wallPins={"open-dormer-vaulted":["9cadf95dab30ce92102206fc293debf98b9b378d1bf82fa4fe055530e0982917","ae9ecec8f84034e3add22715097df6b4f99577e649b1418a910266deb94fb8c7"],"open-dormer-flat":["05500632205057ae63c8a30786956859188317597d920253d5f5306b5333f91e","bd33ca07baa42e0726514059e5b94402cc85d3e6868daa97a6f662382a86bae5"],"open-dormer-attic":["ac934eccd764965bb4f9845b7667313b0793106d0a8ccabdfe22ba1d902c68ab","0ecfcdad0d4f63a2d4f15330477b6be1a43fe89eab4c000bf0fd640bb2a24a00"],"open-dormer-hip":["3741e00938e8dafd3b53c60c50df9b2b86422ad8757ca148ef66319931c638e7","d2e1953467eb6e0d2e56aa032fb36f0e3d27aa62d4c20218966c4bebe9ac4a87"],"open-dormer-intersection":["6cf2053ea65b18be73947c6a25b31ec9c570672abee06d4dd741e680ecf30a20","a27ab10485917a2b9753f7bad2576e049e966a32f6e773a0590e40fdd903e2b1"]};
 const drawPins={'open-dormer-vaulted':14,'open-dormer-flat':13,'open-dormer-attic':11,'open-dormer-hip':14,'open-dormer-intersection':15};
 if(drawPins[b.id])assert.equal(P.cost(out,0).draws,drawPins[b.id],'starting-head draw count');
 let probes=0;
 // Offsets avoid shared triangle edges, where a ray legitimately hits both.
 for(let x=d.rect[0]+.137;x<d.rect[2]-.1;x+=.43)for(let y=d.rect[1]+.179;y<d.rect[3]-.1;y+=.47){
  const parent=R.sectionHeight(b.roof.sections[0],x,y),top=R.sectionHeight(d,x,y);
  if(parent===null||top<parent+.5)continue;probes++;
  const ray=hits(rows,x,y);
  assert.ok(!ray.some(r=>r.pieceId==='parent'&&r.z>parent-.5),'parent shell blocks opening '+[x,y]);
  if(room){
   const cs=ray.filter(r=>r.pieceId===room.id&&r.part==='ceiling');
   if(room.flat_ceiling){
    const expected=Math.min(b.levels[0].elevation+b.levels[0].ceiling,underside(d,[x,y],true));
    assert.equal(cs.length,1,'one flat dormer ceiling at interior point '+[x,y]);
    assert.ok(cs.every(r=>Math.abs(r.z-expected)<1e-3),'flat dormer ceiling respects min rule '+[x,y]);
   }else assert.ok(cs.length&&cs.every(r=>r.z>top-.5),'room ceiling blocks dormer '+[x,y]);
  }
 }
 assert.ok(probes>20);
 const solo=structuredClone(b);solo.roof.sections.pop();const before=await build(solo);
 assert.ok(keyInputs({plan:{buildings:[b]}}).generator.includes('+dormer-open-1'),'dormer geometry invalidates old lighting once');
 assert.ok(!keyInputs({plan:{buildings:[solo]}}).generator.includes('+dormer-open-1'),'ordinary houses keep their lighting stamp');
 assert.equal(keyInputs({plan:{buildings:[b]}}).generator.includes('+dormer-flat-1'),!!room?.flat_ceiling,'only flat dormer rooms advance the receiver stamp');
 assert.ok(!keyInputs({plan:{buildings:[solo]}}).generator.includes('+dormer-flat-1'),'ordinary flat rooms keep their lighting stamp');
 for(const [x,y] of [[2,2],[18,2],[2,12],[18,12]]){
  const sig=o=>[...new Set(hits(P.triangles(o,b),x,y).filter(r=>r.pieceId==='parent'||r.part==='ceiling').map(r=>JSON.stringify([r.pieceId,r.material,+r.z.toFixed(5)])))].sort();
  assert.deepEqual(sig(out),sig(before),'outside opening unchanged');
 }
 if(wallPins[b.id])for(const [i,id] of ['w1','w3'].entries())assert.equal(P.wallBuffers(out,b,id),wallPins[b.id][i],'unaffected side wall position/normal/UV bytes match starting head');
 const walls=rows.filter(r=>r.pieceId===(room?.id||d.id)&&r.part==='dormer-wall');
 assert.ok(walls.length>=6,'room or attic owns interior cheeks and front');
 if(!room)assert.ok(walls.every(r=>r.kind==='roof'&&r.material==='porch_ceiling'),'attic interior keeps roof ownership and existing soffit batch');
 if(room){
  assert.ok(walls.length>=6,'room owns interior cheeks and front');
  assert.ok(walls.every(r=>r.kind==='room'&&r.material==='interior_wall'&&r.levelId===room.level&&r.levelKey===b.id+':'+room.level));
  assert.ok(rows.filter(r=>r.pieceId===room.id&&r.part==='ceiling').every(r=>r.levelId===room.level),'ceilings retain room level');
  for(const object of out.pieces.get(b.id+':'+room.id)||[]){
   const own=(object.userData.snapRanges||[object.userData]).filter(r=>r.pieceId===room.id);
   if(own.some(r=>r.part==='dormer-wall'))assert.equal(object.material.color.getHexString(),'ddeeff','room wall finish');
   if(own.some(r=>r.part==='ceiling'))assert.equal(object.material.color.getHexString(),'eeeeee','room ceiling finish');
  }
 }
 // Horizontal rays on every wall, including just .025 ft above its lower
 // join, prove a gap narrower than the required .05 ft cannot hide there.
 let seams=0;
 for(let axis=0;axis<2;axis++)for(const end of [0,2]){
  const line=d.rect[axis+end],lo=d.rect[1-axis],hi=d.rect[3-axis];
  for(let u=lo+.19;u<hi-.1;u+=.31){
   const p=axis?[u,line]:[line,u],parent=underside(b.roof.sections[0],p,room?.flat_ceiling);
   const top=room?.flat_ceiling?Math.min(underside(d,p,true),b.levels[0].elevation+b.levels[0].ceiling):underside(d,p,false);
   const bottom=parent;
   if(top<bottom+.1)continue;
   for(const z of [bottom+.025,(bottom+top)/2,top-.025]){
    if(b.openings.some(o=>axis===1&&end===0&&u>o.x-o.width/2&&u<o.x+o.width/2&&z>d.plate+o.sill&&z<d.plate+o.head))continue;
    assert.ok(wallHit(walls,axis,line,u,z),'open wall seam '+[axis,line,u,z]);seams++;
   }
  }
 }
 assert.ok(seams>30);
 const centre=[(d.rect[0]+d.rect[2])/2,(d.rect[1]+d.rect[3])/2];
 for(const {tri:[a,c,e]} of walls){
  const normal=[(c[1]-a[1])*(e[2]-a[2])-(c[2]-a[2])*(e[1]-a[1]),(c[2]-a[2])*(e[0]-a[0])-(c[0]-a[0])*(e[2]-a[2])];
  assert.ok(normal[0]*(centre[0]-a[0])+normal[1]*(centre[1]-a[1])>0,'interior wall faces room');
 }
 if(b.openings.length){
  assert.ok(!wallHit(walls,1,d.rect[1],9,17),'window/door is open in interior wall');
 }
 for(const {tri:[a,c,e],pieceId,material} of rows.filter(r=>['parent','d'].includes(r.pieceId)&&['roof','siding','trim'].includes(r.material))){
   const mid=[0,1,2].map(k=>(a[k]+c[k]+e[k])/3);
   const parent=R.sectionHeight(b.roof.sections[0],mid[0],mid[1]);
   if(parent===null||mid[2]<parent-.25-1e-4)continue;
   const nx=(c[1]-a[1])*(e[2]-a[2])-(c[2]-a[2])*(e[1]-a[1]),ny=(c[2]-a[2])*(e[0]-a[0])-(c[0]-a[0])*(e[2]-a[2]);
   for(let axis=0;axis<2;axis++)for(const end of [0,2]){
    const line=d.rect[axis+end];
    if([a,c,e].every(p=>Math.abs(p[axis]-line)<1e-4)&&mid[1-axis]>=d.rect[1-axis]-1e-4&&mid[1-axis]<=d.rect[3-axis]+1e-4)
     assert.ok((axis?ny:nx)*(end===0?1:-1)<=1e-6,pieceId+' '+material+' cannot face opening interior');
   }
 }
 assert.deepEqual(P.throughRoofHits(out,b),[]);
 for(const edit of ['dormer','parent','room',...(b.openings.length?['window']:[])]){
  if(edit==='room'&&!room)continue;
  const next=structuredClone(b);
  if(edit==='window')next.openings[0].width+=.4;
  else if(edit==='room')next.rooms[0].wall_material={color:'#ffeeaa'};else next.roof.sections[edit==='dormer'?1:0].plate+=.3;
  await patchParity(b,next,'patch '+edit);
 }
 console.log('PASS',b.id);
 }catch(e){failed++;console.error('FAIL',b.id,e.stack);}
}
assert.equal(failed,0,failed+' dormer fixtures failed');
const {mountTwin}=await import(file('static/twin/twin_view.js'));
for(const editor of [false,true]){
 const b=structuredClone(fixtures[0]);b.levels.unshift({id:'L1',elevation:0,ceiling:8,outline:P.rect(0,0,20,16)});
 const shell=new Element();if(editor)shell.className='editor-shell';const host=new Element();shell.append(host);
 const view=await mountTwin(host,{plan:{buildings:[b],site:{},materials:{}},kit:{materials:{}},tier:'low',bake:false,liveUpdates:false});
 try{
  const checkRenderWork=()=>{
   globalThis.__dormerVisibilityEnforces=0;view.render();
   assert.equal(!!globalThis.__dormerVisibilityEnforces,editor,'only editor discovers dynamic hidden pieces per frame');
  };
  checkRenderWork();
  const ranges=[];view.scene.traverse(o=>{for(const r of o.userData.snapRanges||[])if(r.pieceId==='room'&&r.part==='ceiling')ranges.push({o,r,before:Array.from(o.geometry.attributes.position.array.slice(r.start*3,(r.start+r.count)*3))});});
  assert.ok(ranges.length,'ceiling ranges exist in mounted '+editor);
  view.showLevels([b.id+':L1']);
  checkRenderWork();
  for(const {o,r} of ranges){const a=o.geometry.attributes.position.array;for(let i=r.start*3;i<(r.start+r.count)*3;i++)assert.equal(a[i],a[r.start*3+(i-r.start*3)%3],'hidden level suppresses roof ceiling ranges');}
  view.showLevels(null);
  checkRenderWork();
  for(const {o,r,before} of ranges)assert.deepEqual(Array.from(o.geometry.attributes.position.array.slice(r.start*3,(r.start+r.count)*3)),before,'restoring levels restores exact ceiling bytes');
  const FT=.3048;
  view.setCameraState({position:[9*FT,16.5*FT,-6*FT],target:[7.5*FT,16.5*FT,-2*FT]});
  const picked=view.pick(720,450);
  assert.equal(picked?.kind,'room','dormer interior selects room');
  assert.equal(picked?.id,'room');
  assert.equal(picked?.part,'dormer-wall');
  view.setView(b.id+':L2');
  if(!editor)assert.notEqual(view.pick(720,450)?.part,'dormer-wall','viewer floor cutaway rejects dormer wall above the cut');
 }finally{view.dispose();}
}
console.log('PASS viewer/editor room level hiding');
{
 const b=structuredClone(fixtures[0]),outline=P.rect(6,2,12,7);
 b.id='floor-over-dormer';b.levels.push({id:'L3',elevation:15,ceiling:4,outline});
 b.rooms.push({id:'upper',level:'L3',polygon:outline,ceiling_material:{color:'#eeeeee'}});
 const out=await build(b),rows=P.triangles(out,b);
 const upper=hits(rows,9,4).filter(r=>r.part==='ceiling'&&r.pieceId==='upper');
 const lower=hits(rows,9,4).filter(r=>r.part==='ceiling'&&r.pieceId==='room');
 assert.ok(upper.length&&upper.every(r=>r.z>17),'room above the slab owns dormer ceiling');
 assert.ok(lower.length&&lower.every(r=>r.z<15),'lower room stays under the upper floor');
 assert.ok(hits(rows,9,8).some(r=>r.part==='ceiling'&&r.pieceId==='room'&&r.z>17),'lower room owns uncovered remainder');
 assert.deepEqual(P.throughRoofHits(out,b),[]);
 const next=structuredClone(b);next.rooms[1].polygon=P.rect(6,2,12,6);
 await patchParity(b,next,'partial floor patch');
 console.log('PASS dormer ownership follows partial upper floors');
}
"""

FIX_DRIVER = DRIVER.split('let failed=0;')[0] + r"""
const {mountTwin}=await import(file('static/twin/twin_view.js'));
let failures=0;
async function fixTest(name,fn){try{await fn();console.log('PASS',name);}catch(e){failures++;console.error('FAIL',name,e.stack);}}
const fixtures=P.openDormerFixtures();
await fixTest('opening perimeter has no inward parent roof bands or ray hits',async()=>{
 for(const b of fixtures){
  const out=await build(b),rows=P.triangles(out,b),[parent,d]=b.roof.sections;
  const bands=rows.filter(r=>r.pieceId===parent.id&&r.material==='roof'&&r.tri.every(p=>{
   const top=R.sectionHeight(parent,...p);return top!==null&&p[2]>=top-.25-1e-4&&p[2]<=top+1e-4;
  })&&[0,1].some(axis=>[0,2].some(end=>r.tri.every(p=>Math.abs(p[axis]-d.rect[axis+end])<1e-4
    &&p[1-axis]>=d.rect[1-axis]-1e-4&&p[1-axis]<=d.rect[3-axis]+1e-4))));
  assert.equal(bands.length,0,b.id+' parent roof on opening planes');
  const T=await import('three'),ray=new T.Ray();let probes=0;
  for(const axis of [0,1])for(const end of [0,2])for(let u=d.rect[1-axis]+.21;u<d.rect[3-axis]-.1;u+=.37){
   const p=axis?[u,d.rect[axis+end]]:[d.rect[axis+end],u],z=R.sectionHeight(parent,...p);
   if(z===null||R.sectionHeight(d,...p)<z+.1)continue;
   const target=new T.Vector3(p[0],p[1],z-.125),origin=new T.Vector3((d.rect[0]+d.rect[2])/2,(d.rect[1]+d.rect[3])/2,z-.125);
   ray.set(origin,target.clone().sub(origin).normalize());probes++;
   for(const r of rows.filter(r=>r.pieceId===parent.id&&r.material==='roof')){
    const hit=ray.intersectTriangle(...r.tri.map(p=>new T.Vector3(...p)),false,new T.Vector3());
    assert.ok(!hit||hit.distanceTo(target)>1e-4,b.id+' cheek bottom ray hits parent roof');
   }
  }
  assert.ok(probes>20);
 }
});
await fixTest('vaulted ceilings do not depend on parent/dormer section order',async()=>{
 for(const b of fixtures.filter(b=>['open-dormer-vaulted','open-dormer-hip'].includes(b.id))){
  const reversed=structuredClone(b);reversed.roof.sections.reverse();
  const a=P.triangles(await build(b),b),c=P.triangles(await build(reversed),reversed);
  const ceiling=rows=>rows.filter(r=>r.part==='ceiling'&&r.pieceId==='room');
  for(let x=.17;x<20;x+=.31)for(let y=.19;y<16;y+=.37){
   const sig=rows=>[...new Set(hits(ceiling(rows),x,y).map(h=>+h.z.toFixed(3)))].sort();
   assert.deepEqual(sig(c),sig(a),b.id+' ceiling '+[x,y]);
  }
  const sample=hits(ceiling(c),5.75,5);assert.ok(sample.length);
  assert.ok(sample.every(h=>Math.abs(h.z-(R.sectionHeight(b.roof.sections[0],5.75,5)-.27))<1e-4),'bearing outline excludes overhang');
 }
});
await fixTest('level masking preserves roof shells and hidden-level vertex buffers',async()=>{
 for(const editor of [false,true]){
  const b=structuredClone(fixtures[0]);b.levels.unshift({id:'L1',elevation:0,ceiling:8,outline:P.rect(0,0,20,16)});
  const shell=new Element(),host=new Element();if(editor)shell.className='editor-shell';shell.append(host);
  const view=await mountTwin(host,{plan:{buildings:[b],site:{},materials:{}},kit:{materials:{}},tier:'low',bake:false,liveUpdates:false});
  try{
   const visible=o=>{for(let p=o;p;p=p.parent)if(!p.visible)return false;return true;};
   const roof=[],hidden=[];view.scene.traverse(o=>{
    if(o.geometry?.attributes.position)for(const r of o.userData.snapRanges||[])if(r.kind==='roof')roof.push({o,r,shown:visible(o),values:Array.from(o.geometry.attributes.position.array.slice(r.start*3,(r.start+r.count)*3))});
   });
   view.groups?.levels?.[b.id+':L2']?.traverse(o=>{if(o.geometry?.attributes.position)hidden.push({o,values:Array.from(o.geometry.attributes.position.array)});});
   // Viewer does not expose editor groups; find its level root through tags.
   if(!hidden.length)view.scene.traverse(o=>{if(o.userData.levelKey===b.id+':L2'&&o.isGroup)o.traverse(c=>{if(c.geometry?.attributes.position)hidden.push({o:c,values:Array.from(c.geometry.attributes.position.array)});});});
   assert.ok(roof.length&&hidden.length);
   let terrainCalls=0,grassCalls=0;
   const T=await import('three'),terrain=new T.Mesh(new T.BoxGeometry(),new T.MeshStandardMaterial()),grass=new T.InstancedMesh(new T.BoxGeometry(),new T.MeshStandardMaterial(),1);
   terrain.userData.visibilityGeometry=()=>{terrainCalls++;return null;};
   grass.userData.yardGrass=true;grass.userData.instancePiece=()=>{grassCalls++;return {kind:'pad',pieceId:'yard'};};view.scene.add(terrain,grass);
   const checkRoof=()=>{for(const {o,r,values,shown} of roof){assert.equal(visible(o),shown,'roof shell stays visible '+r.pieceId);assert.deepEqual(Array.from(o.geometry.attributes.position.array.slice(r.start*3,(r.start+r.count)*3)),values,'roof shell unchanged '+r.pieceId);}};
   view.showLevels([b.id+':L1']);checkRoof();
   for(const {o,values} of hidden)assert.deepEqual(Array.from(o.geometry.attributes.position.array),values,'hidden level group must not deform');
   assert.equal(terrainCalls,0,'level-only masking skips terrain visibilityGeometry');assert.equal(grassCalls,0,'level-only masking skips yard grass');
   view.showLevels(null);checkRoof();
   if(editor){view.setHiddenPieces(['L2'],[]);checkRoof();view.setHiddenPieces([],[]);checkRoof();}
  }finally{view.dispose();}
 }
});
await fixTest('room over attic shrink closes all patch owners',async()=>{
 const b=structuredClone(fixtures.find(b=>b.id==='open-dormer-attic')),outline=P.rect(6,2,12,7);
 b.levels.push({id:'L3',elevation:15,ceiling:4,outline});b.rooms.push({id:'upper',level:'L3',polygon:outline,ceiling_material:{color:'#eeeeee'}});
 const next=structuredClone(b);next.rooms[0].polygon=P.rect(6,2,12,6);
 await patchParity(b,next,'room over attic shrink');
});
await fixTest('attic cheeks meet parent and dormer undersides without room clearance',async()=>{
 const b=fixtures.find(b=>b.id==='open-dormer-attic'),[parent,d]=b.roof.sections,out=await build(b);
 const walls=P.triangles(out,b).filter(r=>r.part==='dormer-wall');
 for(const x of [d.rect[0],d.rect[2]])for(let y=d.rect[1]+.23;y<d.rect[3]-.1;y+=.37){
  const low=R.sectionHeight(parent,x,y)-.25,high=R.sectionHeight(d,x,y)-.25;
  if(high<low+.1)continue;
  assert.ok(wallHit(walls,0,x,y,low+.001),'attic bottom flush');
  assert.ok(wallHit(walls,0,x,y,high-.001),'attic top flush');
 }
});
assert.equal(failures,0,failures+' fix regressions failed');
"""

FLAT_DRIVER = DRIVER.split('let failed=0;')[0] + r"""
// A closed-interior control retains the same authored house and roof solids.
// Only the interior-opening switch and room/attic additions are disabled.
registerHooks({load(url,ctx,next){
 if(url.endsWith('/twin_generator.js?closed'))return {format:'module',shortCircuit:true,source:readFileSync(new URL(file('static/twin/twin_generator.js')),'utf8')
  .replace('const dormerOpenings = [...(dormerParentsBySection || [])]', 'const dormerOpenings = []')
  .replaceAll('roofEnvelope(sections, {', 'roofEnvelope(sections, { openDormers:false,')};
 return next(url,ctx);
}});
const C=await import(file('static/twin/twin_generator.js')+'?closed');
const closed=async b=>{const out=C.buildTwin({buildings:[b],site:{},materials:{}},{materials:{}},'low',{viewing:true});await out.ready;return out;};
function ownerBuffers(out,b,id){
 const rows=[],seen=new Set();
 for(const o of out.pieces.get(b.id+':'+id)||[]){
  if(seen.has(o)||!o.isMesh||o.layers.isEnabled(31))continue;seen.add(o);
  const g=o.geometry,indices=g.index?.array||Array.from({length:g.attributes.position.count},(_,i)=>i);
  for(const r of o.userData.snapRanges||[{...o.userData,start:0,count:indices.length}]){
   if(r.pieceId!==id)continue;
   rows.push(JSON.stringify([o.material.name,r.bakePart||'',r.count,Object.keys(g.attributes).sort().map(name=>{
    const a=g.attributes[name];return [name,Array.from(indices.slice(r.start,r.start+r.count)).flatMap(i=>Array.from({length:a.itemSize},(_,k)=>a.getComponent(i,k)))];
   })]));
  }
 }
 return rows.sort();
}
function flatFixture(kind){
 const b=structuredClone(P.openDormerFixtures()[1]);b.id='flat-'+kind;
 const d=b.roof.sections[1];d.rect=kind==='above'?[6,7,12,9]:kind==='slanted'?[6,0,12,3]:[6,2,12,8];
 if(kind==='cap-crossing'){d.rect=[6,0,12,3];d.plate=13;}
 if(kind==='exact-cap'){d.rect=[6,0,12,3];d.pitch=0;d.plate=14.27;}
 return b;
}
let failures=0;
for(const kind of ['above','slanted','crossing','cap-crossing','exact-cap','existing'])try{
 const b=kind==='existing'?P.openDormerFixtures()[1]:flatFixture(kind),room=b.rooms[0],[parent,d]=b.roof.sections,level=b.levels[0],plane=level.elevation+level.ceiling;
 const under=(s,x,y)=>underside(s,[x,y],true);
 // Existing y=0..7 spans parent undersides both below and above z=14.
 const samples=[d.rect[1],d.rect[3]].map(y=>under(parent,9,y));
 assert.equal(samples.every(z=>z>plane)?'above':samples.every(z=>z<plane)?'slanted':'crossing',kind==='existing'?'crossing':['cap-crossing','exact-cap'].includes(kind)?'slanted':kind,'fixture classification');
 const out=await build(b),rows=P.triangles(out,b),ceilings=rows.filter(r=>r.pieceId===room.id&&r.part==='ceiling');
 assert.ok(keyInputs({plan:{buildings:[b]}}).generator.includes('+dormer-flat-1'),'flat dormer receiver geometry rebakes once');
 if(kind==='above'){
  assert.deepEqual(ownerBuffers(out,b,room.id),ownerBuffers(await closed(b),b,room.id),'above-plane room buffers equal closed-interior build, including triangle order');
  const attic=rows.filter(r=>r.pieceId===d.id&&r.part==='dormer-wall');
  assert.ok(attic.length>=6,'above-plane attic interior exists');
  assert.ok(attic.every(r=>r.kind==='roof'&&r.material==='porch_ceiling'),'attic roof ownership/soffit batch');
  assert.ok(!rows.some(r=>r.pieceId===room.id&&r.part==='dormer-wall'),'no room dormer faces above plane');
 }
 let rays=0,seams=0;
 for(let x=.17;x<20;x+=.41)for(let y=.19;y<16;y+=.43){
  const h=hits(ceilings,x,y);assert.ok(h.length,'room ceiling is closed '+[x,y]);
  assert.ok(h.every(r=>r.z<=plane+1e-4),'room ceiling never exceeds plane '+[x,y]);
  if(x>d.rect[0]+.05&&x<d.rect[2]-.05&&y>d.rect[1]+.05&&y<d.rect[3]-.05){
   const z=Math.min(plane,under(d,x,y));
   assert.equal(h.length,1,'one ceiling at interior point '+[x,y]);
   assert.ok(h.every(r=>Math.abs(r.z-z)<1e-3),'up ray hits min(flat,dormer underside) '+[x,y]);rays++;
  }
 }
 if(kind==='exact-cap'){
  const h=hits(ceilings,8.13,1.37);
  assert.equal(h.length,1,'coplanar dormer underside emits one ceiling');
  assert.ok(Math.abs(h[0].z-plane)<1e-4);
 }
 const walls=rows.filter(r=>r.part==='dormer-wall'),owned=walls.filter(r=>r.pieceId===room.id);
 assert.ok(owned.every(r=>r.tri.every(p=>p[2]<=plane+1e-4)),'room walls stop at cap');
 for(const axis of [0,1])for(const end of [0,2]){
  const line=d.rect[axis+end];
  for(let u=d.rect[1-axis]+.19;u<d.rect[3-axis]-.1;u+=.31){
   const p=axis?[u,line]:[line,u],low=under(parent,...p),high=Math.min(plane,under(d,...p));
   if(high>low+.06){
    for(const z of [low+.025,(low+high)/2,high-.025])assert.ok(wallHit(owned,axis,line,u,z),'room cap/cheek seam '+[...p,z]);
    seams++;
   }else if(low>plane+.06){
    const bottom=R.sectionHeight(parent,...p)-.25,top=R.sectionHeight(d,...p)-.25;
    if(top>bottom+.06)for(const z of [bottom+.025,top-.025])assert.ok(wallHit(walls.filter(r=>r.pieceId===d.id),axis,line,u,z),'attic underside seam '+[...p,z]);
    seams++;
   }
  }
 }
 assert.ok(rays>20&&seams>20,'dense outline/seam probes');
 // Probe both sides of every parent/flat and dormer/flat exchange line at
 // .025 ft spacing as well; a .05 ft opening between ceiling batches fails.
 let exchanges=0;
 for(const s of [parent,d])for(const f of R.planes(s))for(let x=d.rect[0]+.17;x<d.rect[2]-.1;x+=.31){
  if(Math.abs(f[1])<1e-8)continue;
  const y=(plane-f[2]+.25*Math.hypot(f[0],f[1],1)+.02-f[0]*x)/f[1];
  if(y<=d.rect[1]+.05||y>=d.rect[3]-.05||Math.abs(under(s,x,y)-plane)>1e-4)continue;
  for(const offset of [-.025,0,.025]){
   const h=hits(ceilings,x,y+offset),z=Math.min(plane,under(d,x,y+offset));
   assert.ok(h.length&&h.every(r=>Math.abs(r.z-z)<1e-3),'flat exchange seam '+[x,y+offset]);exchanges++;
  }
 }
 if(['crossing','cap-crossing','existing'].includes(kind))assert.ok(exchanges>20,'exchange seam exercised');
 assert.deepEqual(P.throughRoofHits(out,b),[],'flat dormer fixtures stay within roof solids');
 for(const edit of ['dormer','parent','room']){
  const next=structuredClone(b);
  if(edit==='room')next.rooms[0].polygon=P.rect(0,0,11,16);
  else next.roof.sections[edit==='dormer'?1:0].plate+=.3;
  await patchParity(b,next,'flat '+kind+' '+edit);
 }
 console.log('PASS flat',kind);
}catch(e){failures++;console.error('FAIL flat',kind,e.stack);}
assert.equal(failures,0,failures+' flat-ceiling regressions failed');
"""

STAIR_DRIVER = DRIVER.split('let failed=0;')[0] + r"""
const {stairOpening}=await import(file('static/twin/twin_ceilings.js'));
const {clipHalf}=await import(file('static/twin/pool_features.js'));
function stairFixture(upper){
 const b=structuredClone(P.openDormerFixtures()[1]),outline=P.rect(0,0,20,16);
 b.id=upper?'dormer-upper-stair':'dormer-lower-stair';
 b.levels=[{id:'L1',elevation:0,ceiling:upper?8:10,outline},
  {id:'L2',elevation:upper?8:10.8,ceiling:upper?6.8:8,outline:upper?outline:P.rect(14,8,20,16)}];
 const level=upper?'L2':'L1';
 b.walls.forEach(w=>{w.level=level;});
 b.rooms=[{...b.rooms[0],id:upper?'r2':'r1',level}];
 if(!upper)b.rooms.push({id:'r2',level:'L2',polygon:P.rect(14,8,20,16),flat_ceiling:true});
 b.roof.sections.forEach(s=>{s.level=level;});
 b.roof.sections[0].plate=upper?10:6;
 b.roof.sections[1].rect=[6,0,12,3];
 b.roof.sections[1].plate=upper?16:12;
 b.stairs=[{id:'st1',level:'L1',to_level:'L2',from:[7,2],to:[11,2],width:2,
  rise_to:b.levels[1].elevation,risers:16,opening:'full',ceiling:'flat',style:'closed',rail:'none'}];
 return b;
}
let failures=0;
for(const upper of [true,false])try{
 const b=stairFixture(upper),room=b.rooms[0],out=await build(b),rows=P.triangles(out,b);
 const ceilings=rows.filter(r=>r.part==='ceiling'&&[room.id,'st1'].includes(r.pieceId));
 const hole=stairOpening(b.stairs[0]),owned=ceilings.filter(r=>r.pieceId===room.id);
 assert.ok(rows.some(r=>r.pieceId===room.id&&r.part==='dormer-wall'),'dormer actually opens into room');
 let probes=0;
 for(let x=7.13;x<10.9;x+=.31)for(let y=1.17;y<2.9;y+=.29){
  const h=hits(ceilings,x,y).filter(r=>r.z>(upper?b.levels[1].elevation:.1));
  if(upper){
   assert.equal(h.length,1,'one upper room/stair ceiling '+[x,y]+' '+JSON.stringify(h.map(r=>[r.pieceId,r.z])));
   assert.equal(h[0].pieceId,room.id,'room owns upper dormer ceiling');
   assert.ok(Math.abs(h[0].z-14.8)<1e-4,'upper dormer cap height');
  }else assert.equal(hits(owned,x,y).length,0,'lower dormer cap leaves stair hole open '+[x,y]);
  probes++;
 }
 assert.ok(probes>50);
 // Clip every actual ceiling triangle to the hole: a crossing face must fail
 // even if none of the ray grid or its vertices lands in the overlap.
 if(!upper)for(const {tri} of owned){
  let poly=tri.map(p=>p.slice(0,2));
  const sign=Math.sign(hole.reduce((s,a,i)=>{const c=hole[(i+1)%hole.length];return s+a[0]*c[1]-a[1]*c[0];},0));
  for(let i=0;i<hole.length&&poly.length;i++)poly=clipHalf(poly,hole[i],hole[(i+1)%hole.length],sign);
  const area=Math.abs(poly.reduce((s,a,i)=>{const c=poly[(i+1)%poly.length];return s+a[0]*c[1]-a[1]*c[0];},0))/2;
  assert.ok(area<1e-6,'no room ceiling triangle crosses lower stair hole');
 }
 const next=structuredClone(b);next.roof.sections[1].plate+=.3;
 await patchParity(b,next,(upper?'upper':'lower')+' stair dormer edit');
 console.log('PASS',upper?'upper dormer stair coverage and patch':'lower dormer stair hole and patch');
}catch(e){failures++;console.error('FAIL',upper?'upper stair':'lower stair',e.stack);}
assert.equal(failures,0,failures+' stair dormer regressions failed');
"""

if __name__ == '__main__':
    codes = []
    for driver in (FLAT_DRIVER, STAIR_DRIVER, FIX_DRIVER, DRIVER):
        code, output = run_node(driver, {'root': ROOT.as_posix()}, timeout=240)
        print(output)
        codes.append(code or 0)
    sys.exit(max(codes))
