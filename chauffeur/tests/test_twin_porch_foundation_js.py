"""Real generator, material reuse, terrain, bake and porch shelf under Node."""
import json
import sys
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node
from twin_solid_normals import NORMAL_CHECKS

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + NORMAL_CHECKS + r"""
const THREE=await import(three);
// Observe the real individual solids immediately before the production merge.
// Checking only the merged mesh can hide broken corner contours and edge pairs.
registerHooks({load(url,ctx,next){
 const loaded=next(url,ctx);
 if(!url.endsWith('/BufferGeometryUtils.js'))return loaded;
 return {...loaded,source:loaded.source.toString().replace(
  'function mergeGeometries( geometries, useGroups = false ) {',
  'function mergeGeometries( geometries, useGroups = false ) { globalThis.captureFoundationParts?.(geometries);')};
}});
const {createHash}=await import('node:crypto');
const {buildTwin}=await import(file('static/twin/twin_generator.js'));
const {groundAt,buildingBase}=await import(file('static/twin/twin_ground.js'));
const {insetPorch,porchPlinthGeometry,porchFoundationRole,PORCH_SLAB_FT,POST_SLAB_FT,PORCH_BEAM_FT,porchFoundation,porchOnGrade,porchSupportGeometry,worldFeetUVs}=await import(file('static/twin/twin_porch_foundation.js'));
const {porchFoundationShelf}=await import(file('static/twin/editor/porch_foundation_shelf.js'));
const {atlasJob,covered}=await import(file('static/twin/bake/atlas_transport.js'));
const {buildAtlas}=await import(file('static/twin/bake/atlas.js'));
const {disposeObject}=await import(file('static/twin/twin_library.js'));
const near=(a,b,why='')=>assert.ok(Math.abs(a-b)<2e-5,`${why}: ${a} != ${b}`);
const square=(x0,y0,x1,y1)=>[[x0,y0],[x1,y0],[x1,y1],[x0,y1]];
const checkFeetUVs=(g,round=false)=>{
 const p=g.attributes.position,uv=g.attributes.uv,n=g.attributes.normal;
 for(let i=0;i<p.count;i+=3){
  if(Math.abs(n.getY(i))>.99){
   for(let j=i;j<i+3;j++){near(uv.getX(j),p.getX(j),'cap u is plan x');near(uv.getY(j),p.getZ(j),'cap v is plan z');}
  }else{
   for(let j=i;j<i+3;j++)near(uv.getY(j),p.getY(j),'side courses align to building height');
   for(let j=i;j<i+3;j++){
    const k=i+(j-i+1)%3;if(Math.abs(p.getY(j)-p.getY(k))>1e-6)continue;
    const chord=Math.hypot(p.getX(j)-p.getX(k),p.getZ(j)-p.getZ(k));
    const feet=round ? .5*Math.asin(Math.min(1,chord/.5)):chord;
    near(Math.abs(uv.getX(j)-uv.getX(k)),feet,'horizontal UV distance follows face length');
   }
  }
 }
};
const rotated=worldFeetUVs(new THREE.BoxGeometry(20,5,.5).rotateY(.63).translate(7,-3,11));
checkFeetUVs(rotated);rotated.dispose();
// Split supports retain physical dimensions, with one UV unit per foot.
for(const type of ['posts','enclosed'])for(const post_shape of ['square','round']){
 const g=porchSupportGeometry({site:{terraces:[]}}, {}, {polygon:square(0,-8,20,0),
  foundation:{type,post_shape,spacing_ft:8}},6,0);
 assert.ok(g.posts?.isBufferGeometry&&g.beams?.isBufferGeometry,'separate post and beam geometry');
 checkFeetUVs(g.posts,post_shape==='round');checkFeetUVs(g.beams);
 g.beams.computeBoundingBox();g.posts.computeBoundingBox();
 near(g.beams.boundingBox.min.y,g.beamBottom);near(g.beams.boundingBox.max.y,g.slabBottom);
 const top=type==='enclosed'?g.beamBottom:g.slabBottom;
 near(g.posts.boundingBox.max.y,top);
 const p=g.beams.attributes.position,uv=g.beams.attributes.uv,n=g.beams.attributes.normal;
 const side=[];for(let i=0;i<p.count;i++)if(n.getZ(i)>.99&&p.getZ(i)>7)side.push(i);
 const span=(attr,ids,axis)=>Math.max(...ids.map(i=>attr.getComponent(i,axis)))-Math.min(...ids.map(i=>attr.getComponent(i,axis)));
 assert.ok(side.length);const length=span(p,side,0);assert.ok(length>=16);
 assert.ok(Math.abs(span(uv,side,0)/length-1)<.05,'long beam side tiles in feet');
 const pp=g.posts.attributes.position,pn=g.posts.attributes.normal,puv=g.posts.attributes.uv;
 const at=g.postLayout[0].at,postSide=[];
 for(let i=0;i<pp.count;i++)if(Math.abs(pn.getY(i))<.01&&Math.hypot(pp.getX(i)-at[0],pp.getZ(i)+at[1])<.36)postSide.push(i);
 assert.ok(postSide.length);near(span(puv,postSide,1),top,'tall post v is height in feet');
 if(post_shape==='round')assert.ok(Math.abs(span(puv,postSide,0)/(Math.PI*.5)-1)<.05,'round post u is circumference');
 g.posts.dispose();g.beams.dispose();g.skirt?.dispose();
}
// Test actual triangle winding: lighting normals alone cannot prove FrontSide visibility.
for(const [label,polygon] of [
 ['CCW rectangle',square(0,-6,10,0)],['CW rectangle',square(0,-6,10,0).reverse()],
 ['L-shaped porch',[[0,-6],[10,-6],[10,-2],[4,-2],[4,0],[0,0]]],
 ['CW L-shaped porch',[[0,0],[4,0],[4,-2],[10,-2],[10,-6],[0,-6]]]]){
 const porch={polygon,foundation:{lip_in:1}},outline=insetPorch(polygon,1/12);
 const geometry=porchPlinthGeometry({site:{terraces:[]}}, {}, porch,1.75,0);
 checkBoundaryNormals(geometry,outline,{top:1.75,bottom:0,label});
 const material=new THREE.MeshBasicMaterial({side:THREE.FrontSide}),mesh=new THREE.Mesh(geometry,material);
 const hits=new THREE.Raycaster(new THREE.Vector3(2,1,9),new THREE.Vector3(0,0,-1)).intersectObject(mesh);
 assert.ok(hits.length,`${label}: front is visible from outside`);
 near(-hits[0].point.z,-6+1/12,`${label}: first hit is inset front edge`);
 assert.ok(hits[0].face.normal.z>0,`${label}: front normal faces the ray`);
 geometry.dispose();material.dispose();
}
console.log('Passed: outward porch sides, up/down caps and FrontSide front raycast (rectangle and L, both windings)');
const po={id:'porch',polygon:square(0,-6,10,0),floor:2,columns:[{at:[.5,-5.5],size:.5},{at:[9.5,-5.5],size:.5}]};
const b={id:'b',position:[7,-3],rotation:27,base:3,levels:[{id:'L1',elevation:0,ceiling:10,outline:square(0,0,10,10)},
 {id:'L2',elevation:10,ceiling:8,outline:square(0,0,10,10)}],walls:[],rooms:[],openings:[],
 roof:{sections:[{id:'roof',kind:'shed',rect:[0,-6,10,10],plate:10,pitch:2,overhang:0,low_side:'y0'}]},porches:[po],stairs:[],anchors:[],items:[]};
const plan={units:'ft',materials:{},buildings:[b],site:{terraces:[]}};
const build=(p=plan,tier='low',reuseMaterials)=>buildTwin(p,input.kit,tier,{viewing:true,editableLevel:'b:L1',reuseMaterials});
const geometryDigest=out=>{const hash=createHash('sha256');out.root.traverse(o=>{
 if(!o.isMesh||o.layers.isEnabled(31))return;hash.update(o.material.name);
 for(const key of Object.keys(o.geometry.attributes).sort())hash.update(Buffer.from(o.geometry.attributes[key].array.buffer));
 if(o.geometry.index)hash.update(Buffer.from(o.geometry.index.array.buffer));
 });return hash.digest('hex');};
const before=build();await before.ready;
// The real generator and static batcher preserve both source parts. Matching
// trim shares one draw; a posts override never becomes the beam's fallback.
for(const beams of [undefined,null,{id:'siding',color:'#123456'}]){
 const p=structuredClone(plan),foundation={type:'posts',materials:{posts:{id:'base',color:'#abcdef'}}};
 if(beams!==undefined)foundation.materials.beams=beams;
 p.buildings[0].porches[0].foundation=foundation;
 const scene=build(p);await scene.ready;
 const parts=part=>scene.pieces.get('b:porch').filter(o=>o.isMesh&&!o.layers.isEnabled(31))
  .flatMap(o=>(o.userData.snapRanges||[o.userData]).filter(r=>r.bakePart===part).map(r=>({mesh:o,range:r})));
 const posts=parts('foundation-posts'),beam=parts('foundation-beams');
 assert.equal(posts.length,1);assert.equal(beam.length,1);
 assert.notEqual(posts[0].mesh.material,beam[0].mesh.material,'beam does not inherit post override');
 assert.equal(beam[0].mesh.material.name,beams?'siding':'trim');
 if(beams)assert.equal(beam[0].mesh.material.color.getHexString(),'123456');
}
const defaultParts=before.pieces.get('b:porch').filter(o=>o.isMesh&&!o.layers.isEnabled(31));
const batchFor=part=>defaultParts.find(o=>o.userData.snapRanges?.some(r=>r.bakePart===part));
assert.ok(batchFor('foundation-posts'));assert.equal(batchFor('foundation-posts'),batchFor('foundation-beams'),'same trim merges back into one draw');
const baselineDigest=geometryDigest(before);
for(const [label,kind,rect,clearance,foundation,expected] of [
 ['resting','flat',[0,-6,10,0],.2,{type:'enclosed'},[]],
 ['resting solid','flat',[0,-6,10,0],.2,{type:'solid'},[]],
 ['partial','flat',[0,-6,9,0],.2,{type:'enclosed'},['foundation-beams','foundation-posts','foundation-skirt']],
 ['elevated','flat',[0,-6,10,0],1.5,{type:'posts'},['foundation-beams','foundation-posts']],
 ['pitched','shed',[0,-6,10,0],.2,{type:'posts'},['foundation-beams','foundation-posts']],
]){
 const p=structuredClone(plan),building=p.buildings[0],porch=building.porches[0];
 building.roof.sections=[{id:'test-roof',kind,rect,plate:8,pitch:kind==='flat'?0:2,overhang:0,low_side:'y0'}];
 Object.assign(porch,{floor:8+clearance+(foundation.type==='solid'?PORCH_SLAB_FT:POST_SLAB_FT),foundation,columns:[]});
 const scene=build(p);await scene.ready;
 const parts=scene.pieces.get('b:porch').filter(o=>o.isMesh&&!o.layers.isEnabled(31))
  .flatMap(o=>(o.userData.snapRanges||[o.userData]).map(r=>r.bakePart));
 assert.deepEqual([...new Set(parts.filter(part=>part?.startsWith('foundation')))].sort(),expected,label);
}
console.log('Posts fixture digest:',baselineDigest);
// The split foundation uses world-feet UVs and a new mesh order; preserve a
// complete scene digest alongside physical layout, normals and UV checks.
assert.equal(baselineDigest,'06a72ed6f06ebdb9f8829d8b935f80873235b17f2ab8fbe53c5a334ca219d4f0','posts fixture framing baseline');
// Missing foundations now build real piers, just like explicit default posts.
po.foundation={type:'posts'};
const posts=build();await posts.ready;assert.equal(geometryDigest(posts),baselineDigest);
po.foundation={type:'solid',material:'stone',lip_in:1};
const goldenSolid=build();await goldenSolid.ready;
// Same framing delta as posts; weather splitting changes plinth 223->249
// triangles and slab 12->64, with identical source geometry and bounds.
assert.equal(geometryDigest(goldenSolid),'b80a66f538080c0e16a035a57f6dafa31cfe03e5ed56384eeb771ceeb152c640',
 'solid fixture framing baseline');
const goldenPlinth=porchPlinthGeometry({site:{terraces:[]}}, {}, {polygon:square(0,-6,10,0),foundation:{lip_in:1}},1.75,0);
const gh=createHash('sha256');for(const key of Object.keys(goldenPlinth.attributes).sort())gh.update(Buffer.from(goldenPlinth.attributes[key].array.buffer));
assert.equal(gh.digest('hex'),'4c4738591318f9c31de569b73e85261ad9944953bc6e661dfa9b8206cdf48067');
goldenPlinth.dispose();
const angle=b.rotation*Math.PI/180;
const world=p=>[b.position[0]+Math.cos(angle)*p[0]-Math.sin(angle)*p[1],b.position[1]+Math.sin(angle)*p[0]+Math.cos(angle)*p[1]];
// A sloped layer and a sharp nested layer cross the rotated porch.
plan.site.terraces=[{id:'yard',polygon:square(-30,-30,30,-7),height:-3,blend:12},
 {id:'step',polygon:square(10,-30,12,30),height:-1,blend:0}];
po.foundation={type:'solid',material:'stone',lip_in:1};
const solid=build();await solid.ready;
const plinths=solid.pieces.get('b:porch').filter(o=>o.isMesh&&o.material.name==='base');
assert.ok(plinths.length);assert.ok(plinths.every(o=>covered(solid.root).includes(o)&&o.receiveShadow));
const outline=insetPorch(po.polygon,1/12),top=po.floor-PORCH_SLAB_FT;
outline.flat().forEach((v,i)=>near(v,[[1/12,-6+1/12],[10-1/12,-6+1/12],[10-1/12,-1/12],[1/12,-1/12]].flat()[i]));
assert.deepEqual(insetPorch([...po.polygon].reverse(),1/12),outline);
const closed=insetPorch([...po.polygon,po.polygon[0]],1/12);
assert.equal(closed.length,4);assert.ok(closed.every(p=>outline.some(q=>Math.hypot(p[0]-q[0],p[1]-q[1])<1e-8)));
const concave=[[0,0],[10,0],[10,4],[4,4],[4,10],[0,10]];
assert.deepEqual(insetPorch(concave,.25),[[.25,.25],[9.75,.25],[9.75,3.75],[3.75,3.75],[3.75,9.75],[.25,9.75]]);
for(const lip of [0,4/12])assert.ok(insetPorch([[0,0],[10,2],[8,8],[-2,6]],lip).flat().every(Number.isFinite));
const boundary=p=>Math.abs(p[0]-outline[0][0])<1e-5||Math.abs(p[0]-outline[1][0])<1e-5||Math.abs(p[1]-outline[0][1])<1e-5||Math.abs(p[1]-outline[2][1])<1e-5;
const heights=new Map();let bottomCount=0,topCount=0;
for(const mesh of plinths){assert.equal(mesh.parent.userData.levelKey,'b:L1','base belongs to the lowest floor peel/cut domain');
 const p=mesh.geometry.attributes.position,n=mesh.geometry.attributes.normal;
 for(let i=0;i<p.count;i++){
  const x=p.getX(i),y=-p.getZ(i),h=p.getY(i);assert.ok(h<=top+1e-5);
  if(Math.abs(h-top)<1e-5){topCount++;continue;}
  if(!boundary([x,y]))continue;bottomCount++;
  const [wx,wy]=world([x,y]);const expected=groundAt(plan,wx,wy)-b.base;
  // At a terrace step there are two legitimate one-sided ground heights.
  const adjacent=[expected,...[[1e-5,0],[-1e-5,0],[0,1e-5],[0,-1e-5]].map(([dx,dy])=>groundAt(plan,wx+dx,wy+dy)-b.base)];
  assert.ok(adjacent.some(v=>Math.abs(h-v)<3e-5),`bottom ${x},${y},${h} follows ground ${adjacent}`);
  const key=`${x.toFixed(4)},${y.toFixed(4)}`;if(!heights.has(key))heights.set(key,new Set());heights.get(key).add(h.toFixed(3));
 }
}
assert.ok(bottomCount>20&&topCount>5);assert.ok([...heights.values()].some(v=>v.size>1),'step has a vertical skirt instead of a ramp');
const roofPosts=solid.pieces.get('b:porch').filter(o=>o.isMesh&&o.material.name==='trim');assert.ok(roofPosts.length);
for(const o of roofPosts){
 const p=o.geometry.attributes.position;assert.ok([...Array(p.count).keys()].every(i=>p.getY(i)>=po.floor-1e-5),'no below-floor posts');
 assert.ok([...Array(p.count).keys()].some(i=>p.getY(i)>po.floor+3),'roof-support posts remain');
}
const slab=solid.pieces.get('b:porch').find(o=>o.isMesh&&o.material.name==='patio_concrete');
slab.geometry.computeBoundingBox();near(slab.geometry.boundingBox.min.y,top);near(slab.geometry.boundingBox.max.y,po.floor);
const options={room:{density:1,page:256,gutter:2}};
const postsPlan=structuredClone(plan);postsPlan.buildings[0].porches[0].foundation.type='posts';
const postTerrain=build(postsPlan);await postTerrain.ready;
assert.notEqual(atlasJob(solid.root,plan,options).cacheKey,atlasJob(postTerrain.root,postsPlan,options).cacheKey);
const atlas=buildAtlas(solid.root,plan,options);
assert.ok(plinths.every(m=>m.geometry.attributes.uv3),'plinth receives baked-light UVs');
const high=build(plan,'high');await high.ready;
assert.equal(buildAtlas(high.root,plan,options).key,atlas.key,'solid porch bakes identically on every tier');
// Existing stairs still start at grade and meet the unchanged deck edge.
const steppedPlan=structuredClone(plan),sb=steppedPlan.buildings[0];
sb.position=[0,0];sb.rotation=0;sb.base=0;steppedPlan.site.terraces=[];
sb.stairs=[{id:'steps',level:'L1',from:[4,-10],to:[4,-6],width:4,risers:4,rise_to:po.floor}];
const solidSteps=build(steppedPlan);await solidSteps.ready;
sb.porches[0].foundation.type='posts';const postSteps=build(steppedPlan);await postSteps.ready;
const stairPositions=o=>o.pieces.get('b:steps').flatMap(m=>[...m.geometry.attributes.position.array]);
assert.deepEqual(stairPositions(solidSteps),stairPositions(postSteps));
const stairBounds=new THREE.Box3();for(const o of solidSteps.pieces.get('b:steps')){o.geometry.computeBoundingBox();stairBounds.union(o.geometry.boundingBox);}
near(stairBounds.min.y,0);near(stairBounds.max.y,po.floor);near(stairBounds.min.z,6);
let prior=solid;
for(const material of ['brick','concrete','stone','brick']){
 po.foundation.material=material;
 const next=build(plan,'low',prior.materials);await next.ready;
 const role=porchFoundationRole(material);assert.ok(next.pieces.get('b:porch').some(o=>o.material?.name===role));
 const repeat=build(plan,'low',next.materials);await repeat.ready;
 assert.equal(repeat.materials.size,next.materials.size);for(const [key,value] of repeat.materials)assert.equal(value,next.materials.get(key),'no material per rebuild');
 prior=repeat;
}
// Offset/auto-base and room-backed porches meet at the same slab underside.
b.rooms=[{id:'porch',kind:'porch',level:'L1',polygon:po.polygon,floor_offset_ft:-.5}];
b.foundation={mode:'auto',offset_ft:3,thickness_ft:1};
const roomSolid=build();await roomSolid.ready;
const roomSlab=roomSolid.pieces.get('b:porch').find(o=>o.material?.name==='patio_concrete');
roomSlab.geometry.computeBoundingBox();near(roomSlab.geometry.boundingBox.min.y,po.floor-.5-PORCH_SLAB_FT);
// The slab's sides wear the porch floor's own finish, never the bare default.
b.rooms[0].floor_material={id:'base',color:'#123456'};
const finished=build();await finished.ready;
const deckTop=po.floor-.5,deckParts=finished.pieces.get('b:porch').filter(o=>{
 if(!o.isMesh||o.layers.isEnabled(31))return false;o.geometry.computeBoundingBox();
 const {min,max}=o.geometry.boundingBox;return max.y<=deckTop+1e-5&&max.y>deckTop-PORCH_SLAB_FT+1e-3&&min.y>=deckTop-PORCH_SLAB_FT-1e-5;});
assert.ok(deckParts.some(o=>Math.abs(o.geometry.boundingBox.min.y-(deckTop-PORCH_SLAB_FT))<1e-5),'slab body found');
assert.ok(deckParts.some(o=>Math.abs(o.geometry.boundingBox.max.y-deckTop)<1e-5),'floor face found');
assert.equal(new Set(deckParts.map(o=>o.material)).size,1,'porch slab sides share the floor finish');
delete b.rooms[0].floor_material;
// Runtime support layout, terrain contact, floor slab and skirt construction.
const testPlan=structuredClone(plan),tb=testPlan.buildings[0],tp=tb.porches[0];
tb.rooms=[];tb.foundation={mode:'fixed'};tb.base=0;tb.position=[0,0];tb.rotation=0;testPlan.site.terraces=[];
tp.foundation={type:'posts',post_in:6,post_shape:'square',spacing_ft:4,lip_in:1};
const support=porchSupportGeometry(testPlan,tb,tp,tp.floor,0);
assert.equal(support.postLayout.length,10,'3 intervals on long edges, 2 on short edges, corners once');
assert.equal(new Set(support.postLayout.map(p=>p.at.join(','))).size,10);
for(const corner of support.outline)assert.ok(support.postLayout.some(p=>Math.hypot(p.at[0]-corner[0],p.at[1]-corner[1])<1e-6));
for(let i=0;i<support.postLayout.length;i++){
 const p=support.postLayout[i],q=support.postLayout[(i+1)%support.postLayout.length];
 assert.ok(Math.hypot(p.at[0]-q.at[0],p.at[1]-q.at[1])<=4+1e-6);
 near(p.bottom,0);near(p.top,tp.floor-4/12);
}
near(support.slabBottom-support.beamBottom,8/12);
// Check actual vertices and FrontSide bottom contact, not just layout metadata.
const sm=new THREE.Mesh(support.posts,new THREE.MeshBasicMaterial({side:THREE.FrontSide}));
for(const p of support.postLayout){
 const hit=new THREE.Raycaster(new THREE.Vector3(p.at[0],-10,-p.at[1]),new THREE.Vector3(0,1,0)).intersectObject(sm)[0];
 assert.ok(hit);near(hit.point.y,p.bottom);assert.ok(hit.face.normal.y<0);
}
for(const {vertices,normal,centre} of trianglesOf(support.posts)){
 if(Math.abs(normal.y)<1e-6&&vertices.every(v=>v.y<support.beamBottom-1e-5)){
  const p=support.postLayout.reduce((best,p)=>Math.hypot(centre.x-p.at[0],-centre.z-p.at[1])<Math.hypot(centre.x-best.at[0],-centre.z-best.at[1])?p:best);
  assert.ok(normal.dot(new THREE.Vector3(centre.x-p.at[0],0,centre.z+p.at[1]))>0,'post side faces outward');
 }
}
const open=build(testPlan);await open.ready;
const deck=open.pieces.get('b:porch').find(o=>o.material?.name==='patio_concrete');deck.geometry.computeBoundingBox();
near(deck.geometry.boundingBox.min.y,tp.floor-4/12);near(deck.geometry.boundingBox.max.y,tp.floor);
checkBoundaryNormals(deck.geometry,tp.polygon,{top:tp.floor,bottom:tp.floor-4/12,label:'supported porch slab'});
for(const {vertices,normal}of [support.posts,support.beams].flatMap(trianglesOf)){
 if(vertices.every(v=>Math.abs(v.y-support.slabBottom)<1e-5))assert.ok(normal.y>0,'post/beam top faces up');
 if(vertices.every(v=>Math.abs(v.y-support.beamBottom)<1e-5))assert.ok(normal.y<0,'rim underside faces down');
}
assert.equal(support.skirt,null,'posts have no skirt');
const centreRay=new THREE.Raycaster(new THREE.Vector3(5,-1,3),new THREE.Vector3(0,1,0));
assert.equal(centreRay.intersectObject(sm).length,0,'interior below porch is air');
for(const polygon of [square(0,-6,10,0).reverse(),[[0,0],[10,0],[10,4],[4,4],[4,10],[0,10]]]){
 const porch={polygon,foundation:{type:'posts',spacing_ft:4}},g=porchSupportGeometry(testPlan,tb,porch,2,0);
 for(const corner of g.outline)assert.ok(g.postLayout.some(p=>Math.hypot(p.at[0]-corner[0],p.at[1]-corner[1])<1e-6),'every inset corner has a pier');
 for(let i=0;i<g.postLayout.length;i++)assert.ok(Math.hypot(...g.postLayout[i].at.map((v,k)=>v-g.postLayout[(i+1)%g.postLayout.length].at[k]))<=4+1e-6);
 g.posts.dispose();g.beams.dispose();
}
// Sloped and layered pads, with building rotation and base applied per pier.
testPlan.site.terraces=[{polygon:square(-20,-20,2,20),height:-3,blend:12},{polygon:square(5,-8,7,8),height:-1,blend:0}];
tb.position=[1,-1];tb.rotation=18;tb.base=2;
for(const shape of ['square','round']){
 tp.foundation.post_shape=shape;
 const g=porchSupportGeometry(testPlan,tb,tp,tp.floor,tb.base),mesh=new THREE.Mesh(g.posts,sm.material);
 const a=tb.rotation*Math.PI/180;
 for(const p of g.postLayout){
  const wx=tb.position[0]+Math.cos(a)*p.at[0]-Math.sin(a)*p.at[1],wy=tb.position[1]+Math.sin(a)*p.at[0]+Math.cos(a)*p.at[1];
  near(p.bottom,groundAt(testPlan,wx,wy)-tb.base);
  const hit=new THREE.Raycaster(new THREE.Vector3(p.at[0],-20,-p.at[1]),new THREE.Vector3(0,1,0)).intersectObject(mesh)[0];
  assert.ok(hit);near(hit.point.y,p.bottom);
 }
 g.posts.dispose();g.beams.dispose();
}
// Enclosures stay at the perimeter, split exactly at pad boundaries, one merged skirt.
tb.position=[0,0];tb.rotation=0;tb.base=0;
testPlan.site.terraces=[{polygon:square(-20,-20,20,20),height:-2,blend:0},{polygon:square(4,-20,6,20),height:-1,blend:0}];
tp.foundation={...tp.foundation,type:'enclosed',post_shape:'square'};
const stats={};
for(const skirt of ['panel','lattice']){
 tp.foundation.skirt=skirt;
 const g=porchSupportGeometry(testPlan,tb,tp,tp.floor,0),mesh=new THREE.Mesh(g.skirt,sm.material);
 assert.equal(g.spans.length,g.postLayout.length,'one skirt span between every pair of neighbouring posts');
 assert.ok(g.skirt&&!g.skirt.groups.length,'all opening slabs merged for one draw call');
 assert.ok(g.skirt.attributes.position.count<=36*(g.spans.length+4),'36 vertices per slab, plus four pad cuts');
 near(Math.max(...Array.from(g.skirt.attributes.position.array).filter((_,i)=>i%3===1)),g.beamBottom);
 assert.equal(centreRay.intersectObject(mesh).length,0,'skirt leaves interior empty');
 let hits=0,gaps=0;
 for(let x=.7;x<9.3;x+=.07){
  const hit=new THREE.Raycaster(new THREE.Vector3(x,.5,8),new THREE.Vector3(0,0,-1),0,3).intersectObject(mesh)[0];
  if(hit){hits++;assert.ok(hit.face.normal.z>0,'skirt front faces outward');}else gaps++;
 }
 assert.ok(hits>gaps*4,'geometry is a continuous surface between posts; material makes the holes');
 // Both one-sided ground heights exist at a sharp layer step, never bridged by a ramp.
 const pos=g.skirt.attributes.position;
 for(const x of [4,6])for(const height of [-2,-1])assert.ok(Array.from({length:pos.count},(_,i)=>i).some(i=>Math.abs(pos.getX(i)-x)<1e-5&&Math.abs(pos.getY(i)-height)<1e-5),`skirt ${skirt} reaches x=${x} height=${height}`);
 for(const {vertices}of trianglesOf(g.skirt)){
  if(vertices.every(v=>v.z>5 || v.z<1))for(const x of [4,6])assert.ok(!(Math.min(...vertices.map(v=>v.x))<x-1e-5&&Math.max(...vertices.map(v=>v.x))>x+1e-5),'skirt splits at sharp pad boundaries');
 }
 const scene=build(testPlan);await scene.ready;
 const surfaces=scene.pieces.get('b:porch').filter(o=>o.isMesh&&o.material.name===(skirt==='panel'?'siding':'lattice'));
 assert.ok(surfaces.length);assert.ok(surfaces.every(o=>o.castShadow));
 if(skirt==='lattice'){
  assert.ok(surfaces.every(o=>!covered(scene.root).includes(o)),'cutout excluded from bake receivers');
  const {occluders}=await import(file('static/twin/bake/bake_pass.js'));
  const blockers=occluders({scene:scene.root});let found=false;blockers.traverse(o=>{if(o.material===surfaces[0].material)found=true;});
  assert.equal(found,false,'cutout excluded from baked shadow casting');
 }else assert.ok(surfaces.every(o=>covered(scene.root).includes(o)),'opaque siding still bakes');
 assert.ok(new Set(scene.pieces.get('b:porch').filter(o=>o.isMesh&&!o.layers.isEnabled(31))).size<=5,'bounded porch draw calls');
 stats[skirt]=g;g.posts.dispose();g.beams.dispose();
}
assert.deepEqual(stats.panel.skirt.attributes.position.array,stats.lattice.skirt.attributes.position.array,'legacy modes use identical simple surfaces');
assert.deepEqual(porchFoundation({skirt:'panel'}).materials.skirt,{id:'siding'});
assert.deepEqual(porchFoundation({skirt:'lattice',materials:{skirt:null}}).materials.skirt,{id:'lattice'});
assert.deepEqual(porchFoundation({skirt:'panel',materials:{skirt:{id:'lattice',color:'#123456'}}}).materials.skirt,{id:'lattice',color:'#123456'});
assert.ok(!Object.hasOwn(porchFoundation({skirt:'panel'}),'skirt'));
// Pin the split post/beam geometry and world-feet UVs (square and round).
const geomDigest=(...geometries)=>{const h=createHash('sha256');for(const g of geometries){for(const k of Object.keys(g.attributes).sort())h.update(Buffer.from(g.attributes[k].array.buffer));if(g.index)h.update(Buffer.from(g.index.array.buffer));}return h.digest('hex');};
{
 const pPlan={units:'ft',materials:{},buildings:[],site:{terraces:[]}},pb={id:'b',position:[0,0],rotation:0,base:0};
 for(const [post_shape,expected] of [['square','d877a4c1ddc7a4d4ce172692c9d671e60c94b62a52ac585088d317e8e8b3658e'],
  ['round','d5aa32d3dbc95b6bcbf8d058f5125ce861e3998c2a97e1a11d05e8b76e8a5338']]){
  const g=porchSupportGeometry(pPlan,pb,{id:'p',polygon:square(0,-6,10,0),floor:2,foundation:{type:'posts',lip_in:1,post_in:6,post_shape,spacing_ft:4}},2,0);
  assert.equal(geomDigest(g.posts,g.beams),expected,`non-enclosed ${post_shape} split foundation digest`);
  assert.equal(g.skirt,null);g.posts.dispose();g.beams.dispose();
 }
}
// Pin axis-aligned enclosed split geometry, UVs, panels and unchanged layout too.
for(const [inset,expected] of [
 [0,'addbd9498e6e6935c470676db827dc3f2c47b020cc078db3c03db733fd6e7b5e'],
 [2.75,'1c3c67e475c3470e9e41f1f9ba5e6a46f77df8427fcb68c2c4e996b65db11a4f'],
 [5.5,'7a75d7df5ad8c2061e6c943d1053c4e226bf27d6f3da9e6ef365b029e4dcd2ea'],
])for(const reverse of [false,true]){
 const polygon=square(0,0,12,8);if(reverse)polygon.reverse();
 const g=porchSupportGeometry({site:{terraces:[]}}, {}, {polygon,
  foundation:{type:'enclosed',post_in:6,lip_in:1,post_shape:'square',spacing_ft:4,skirt_inset_in:inset}},3,0);
 const h=createHash('sha256');
 for(const geo of [g.posts,g.beams,g.skirt]){
  for(const k of Object.keys(geo.attributes).sort())h.update(Buffer.from(geo.attributes[k].array.buffer));
  if(geo.index)h.update(Buffer.from(geo.index.array.buffer));
 }
 h.update(JSON.stringify({posts:g.postLayout,spans:g.spans,outline:g.outline}));
 assert.equal(h.digest('hex'),expected,'axis-aligned enclosed split buffers and layout');
 g.posts.dispose();g.beams.dispose();g.skirt.dispose();
}
// Helper verifying skirt panels between full-size posts, flush with outer post face (or inset by skirt_inset_in).
const checkBetweenPostsSkirt=(g,polygon,foundation,label)=>{
 const f=porchFoundation(foundation),lip=f.lip_in/12,width=f.post_in/12,depth=.5/12;
 const rawInset=Number.isFinite(f.skirt_inset_in)?f.skirt_inset_in:0;
 const inset=Math.max(0,Math.min(Math.max(0,f.post_in-.5),rawInset))/12;
 const wantOut=lip+inset,wantIn=lip+inset+depth;
 const ring=insetPorch(polygon,0),outline=g.outline;
 const edges=ring.map((p,i)=>{
  const q=ring[(i+1)%ring.length],dx=q[0]-p[0],dy=q[1]-p[1],len=Math.hypot(dx,dy);
  const ux=dx/len,uy=dy/len,inX=-uy,inY=ux;
  const oa=outline[i],ob=outline[(i+1)%outline.length],olen=Math.hypot(ob[0]-oa[0],ob[1]-oa[1]);
  const oux=(ob[0]-oa[0])/olen,ouy=(ob[1]-oa[1])/olen;
  const spans=g.spans.filter(s=>s.edge===i).map(s=>[
   (s.from[0]-oa[0])*oux+(s.from[1]-oa[1])*ouy,
   (s.to[0]-oa[0])*oux+(s.to[1]-oa[1])*ouy,
  ]).sort((a,b)=>a[0]-b[0]);
  return {p,ux,uy,inX,inY,oa,ob,olen,oux,ouy,spans,out3:new THREE.Vector3(uy,0,ux)};
 });
 // Every skirt vertex lies on outer (lip+inset) or inner (lip+inset+depth) plane of its span edge, within 1e-6 ft.
 const pos=g.skirt.attributes.position;
 for(let i=0;i<pos.count;i++){
  const qx=pos.getX(i),qy=-pos.getZ(i);
  const ok=edges.some(e=>{
   const dIn=(qx-e.p[0])*e.inX+(qy-e.p[1])*e.inY;
   if(Math.abs(dIn-wantOut)>=1e-6&&Math.abs(dIn-wantIn)>=1e-6)return false;
   const t=(qx-e.oa[0])*e.oux+(qy-e.oa[1])*e.ouy;
   return e.spans.some(([lo,hi])=>t>=lo-1e-6&&t<=hi+1e-6);
  });
  assert.ok(ok,`${label}: skirt vertex ${i} (${qx.toFixed(5)},${qy.toFixed(5)}) on outer/inner plane within span bounds`);
 }
 // Along each edge, skirt outer & inner faces cover EXACTLY the gaps between post faces,
 // with zero overlap into any post footprint and no gap > 1e-6 ft.
 const tris=trianglesOf(g.skirt);
 const mergeIntervals=list=>{
  list.sort((a,b)=>a[0]-b[0]);const out=[];
  for(const [lo,hi] of list){if(out.length&&lo<=out[out.length-1][1]+1e-6)out[out.length-1][1]=Math.max(out[out.length-1][1],hi);else out.push([lo,hi]);}
  return out;
 };
 for(const [ei,e] of edges.entries()){
  const outIntervals=[],inIntervals=[];
  for(const {vertices,normal} of tris){
   const dot=normal.dot(e.out3);
   if(dot>.999&&vertices.every(v=>Math.abs((v.x-e.p[0])*e.inX+(-v.z-e.p[1])*e.inY-wantOut)<1e-6)){
    const ts=vertices.map(v=>(v.x-e.oa[0])*e.oux+(-v.z-e.oa[1])*e.ouy);
    if(e.spans.some(([lo,hi])=>Math.min(...ts)>=lo-1e-6&&Math.max(...ts)<=hi+1e-6))outIntervals.push([Math.min(...ts),Math.max(...ts)]);
   }
   if(dot<-.999&&vertices.every(v=>Math.abs((v.x-e.p[0])*e.inX+(-v.z-e.p[1])*e.inY-wantIn)<1e-6)){
    const ts=vertices.map(v=>(v.x-e.oa[0])*e.oux+(-v.z-e.oa[1])*e.ouy);
    if(e.spans.some(([lo,hi])=>Math.min(...ts)>=lo-1e-6&&Math.max(...ts)<=hi+1e-6))inIntervals.push([Math.min(...ts),Math.max(...ts)]);
   }
  }
  const mergedOut=mergeIntervals(outIntervals),mergedIn=mergeIntervals(inIntervals);
  assert.equal(mergedOut.length,e.spans.length,`${label} edge ${ei}: one outer interval per post gap`);
  assert.equal(mergedIn.length,e.spans.length,`${label} edge ${ei}: one inner interval per post gap`);
  for(let k=0;k<e.spans.length;k++){
   assert.ok(Math.abs(mergedOut[k][0]-e.spans[k][0])<1e-6&&Math.abs(mergedOut[k][1]-e.spans[k][1])<1e-6,
    `${label} edge ${ei} span ${k}: outer face matches post gap exactly`);
   assert.ok(Math.abs(mergedIn[k][0]-e.spans[k][0])<1e-6&&Math.abs(mergedIn[k][1]-e.spans[k][1])<1e-6,
    `${label} edge ${ei} span ${k}: inner face matches post gap exactly`);
  }
 }
 // No skirt vertex enters the interior of any post footprint (evaluated in each post's edge frame).
 for(let i=0;i<pos.count;i++){
  const qx=pos.getX(i),qy=-pos.getZ(i);
  for(const p of g.postLayout){
   const e=edges[p.edge];
   const dx=qx-p.at[0],dy=qy-p.at[1];
   const u=dx*e.ux+dy*e.uy,v=dx*e.inX+dy*e.inY;
   const inside=Math.abs(u)<width/2-1e-6&&Math.abs(v)<width/2-1e-6;
   assert.equal(inside,false,`${label}: skirt vertex ${i} overlaps post at (${p.at})`);
  }
 }
 // Posts keep full post_in width below the beam, and square posts' outer face sits flush at lip_in/12
 // with no vertex proud of the skirt outer plane (or the adjacent skirt plane at corners).
 const sp=g.posts.attributes.position;
 for(const p of g.postLayout){
  const e=edges[p.edge],isCorner=Math.hypot(p.at[0]-e.oa[0],p.at[1]-e.oa[1])<1e-6;
  const verts=[];
  for(let i=0;i<sp.count;i++){
   const y=sp.getY(i);if(y>=g.beamBottom-1e-5)continue;
   const x=sp.getX(i),py=-sp.getZ(i);
   if(Math.hypot(x-p.at[0],py-p.at[1])<=width*Math.SQRT2/2+1e-4)verts.push([x,py]);
  }
  assert.ok(verts.length>=8,`${label}: post at (${p.at}) has below-beam vertices`);
  const us=verts.map(([x,py])=>(x-p.at[0])*e.ux+(py-p.at[1])*e.uy);
  const vs=verts.map(([x,py])=>(x-p.at[0])*e.inX+(py-p.at[1])*e.inY);
  const spanU=Math.max(...us)-Math.min(...us),spanV=Math.max(...vs)-Math.min(...vs);
  assert.ok(Math.abs(spanU-width)<1e-4&&Math.abs(spanV-width)<1e-4,`${label}: enclosed post keeps full post_in width (${spanU}x${spanV} vs ${width})`);
  if(f.post_shape==='square'){
   assert.ok(Math.abs(Math.min(...us)+width/2)<1e-6&&Math.abs(Math.max(...us)-width/2)<1e-6,
    `${label}: square post side faces meet panel ends within 1e-6 ft`);
   const minDIn=Math.min(...verts.map(([x,py])=>(x-e.p[0])*e.inX+(py-e.p[1])*e.inY));
   assert.ok(Math.abs(minDIn-lip)<1e-6,`${label}: square post outer face at lip_in/12 (${minDIn} vs ${lip})`);
   if(isCorner){
    const prev=edges[(p.edge-1+edges.length)%edges.length];
    const prevMinDIn=Math.min(...verts.map(([x,py])=>(x-prev.p[0])*prev.inX+(py-prev.p[1])*prev.inY));
    assert.ok(Math.abs(prevMinDIn-lip)<1e-6,`${label}: corner post adjacent outer face at lip_in/12 (${prevMinDIn} vs ${lip})`);
   }
  }
 }
};
// Flat terrain: one 12-triangle closed slab per between-posts span, flush with lip_in/12,
// with full-size posts, outward cap/edge normals and feet UVs on both large faces.
testPlan.site.terraces=[];delete tp.foundation.skirt;
const flat=porchSupportGeometry(testPlan,tb,tp,tp.floor,0);
assert.equal(flat.skirt.attributes.position.count,36*flat.spans.length,'one 12-triangle slab per between-posts span');
checkBetweenPostsSkirt(flat,tp.polygon,tp.foundation,'rectangular enclosed porch (square)');
const uv=flat.skirt.attributes.uv,pos=flat.skirt.attributes.position;
const widthFt=tp.foundation.post_in/12,outShift=widthFt/2-.5/24;
for(let si=0;si<flat.spans.length;si++){
 const s=flat.spans[si],len=Math.hypot(s.to[0]-s.from[0],s.to[1]-s.from[1]);
 const unit=[(s.to[0]-s.from[0])/len,(s.to[1]-s.from[1])/len],out=[unit[1],-unit[0]];
 const outward=new THREE.Vector3(unit[1],0,unit[0]);
 const mid=[(s.from[0]+s.to[0])/2+out[0]*outShift,(s.from[1]+s.to[1])/2+out[1]*outShift];
 for(const sign of [-1,1]){
  const start=new THREE.Vector3(mid[0],.5,-mid[1]).addScaledVector(outward,sign);
  const hits=new THREE.Raycaster(start,outward.clone().multiplyScalar(-sign),0,1.1).intersectObject(new THREE.Mesh(flat.skirt,sm.material));
  assert.ok(hits.length,'slab visible from inside and outside with FrontSide material');
  assert.ok(hits[0].face.normal.dot(outward)*sign>.99);
  near(hits[0].distance,1-.5/24,'half-inch slab depth');
 }
 let caps=0;
 for(let i=si*36;i<(si+1)*36;i+=3){
  const normal=new THREE.Vector3().fromBufferAttribute(flat.skirt.attributes.normal,i);
  if(Math.abs(normal.dot(outward))<.99)continue;caps++;
  for(let k=0;k<3;k++){
   near(uv.getY(i+k),pos.getY(i+k),'cap UV height is in feet');
   const delta=(pos.getX(i+k)-pos.getX(i))*unit[0]-(pos.getZ(i+k)-pos.getZ(i))*unit[1];
   near(uv.getX(i+k)-uv.getX(i),delta,'cap UV width is in feet on both faces');
  }
 }
 assert.equal(caps,4,'two triangles per large face');
}
for(const {vertices,normal,centre}of trianglesOf(flat.skirt)){
 if(Math.abs(normal.y)>.99)assert.ok(normal.y*(centre.y-flat.beamBottom/2)>0,'slab top/bottom outward');
}
flat.posts.dispose();flat.beams.dispose();flat.skirt.dispose();
// Round posts on enclosed foundation keep full post_in diameter and skirt spans sit flush between them.
{
 const roundPorch={id:'rporch',polygon:tp.polygon,floor:2,foundation:{type:'enclosed',lip_in:1,post_in:6,post_shape:'round',spacing_ft:4}};
 const rg=porchSupportGeometry(testPlan,tb,roundPorch,2,0);
 checkBetweenPostsSkirt(rg,tp.polygon,roundPorch.foundation,'rectangular enclosed porch (round)');
 rg.posts.dispose();rg.beams.dispose();rg.skirt.dispose();
}
// L-shaped (concave) enclosed porch: flush and between-posts on every edge (both windings).
for(const [label,lPoly] of [['CCW L-shaped',[[0,-6],[10,-6],[10,-2],[4,-2],[4,0],[0,0]]],
 ['CW L-shaped',[[0,0],[4,0],[4,-2],[10,-2],[10,-6],[0,-6]]]]){
 const lPorch={id:'lporch',polygon:lPoly,floor:2,foundation:{type:'enclosed',lip_in:1,post_in:6,post_shape:'square',spacing_ft:4}};
 const lg=porchSupportGeometry(testPlan,tb,lPorch,2,0);
 assert.equal(lg.skirt.attributes.position.count,36*lg.spans.length,'one 12-triangle slab per L-porch span');
 checkBetweenPostsSkirt(lg,lPoly,lPorch.foundation,label);
 lg.posts.dispose();lg.beams.dispose();lg.skirt.dispose();
}
// 45-degree rotated enclosed rectangle (12 x 8, floor 3, post_in 6, lip 1, spacing 4):
// every post's outer face sits on the skirt's outer plane within 1e-6 ft, no post vertex
// stands proud of any outer skirt plane, no panel overlaps a post footprint, no gap > 1e-6 ft.
{
 const c=Math.SQRT1_2,rot45=([x,y])=>[x*c-y*c,x*c+y*c];
 const poly45=[[0,0],[12,0],[12,8],[0,8]].map(rot45);
 for(const insetVal of [0, 2.75]){
  const p45={id:'p45',polygon:poly45,floor:3,foundation:{type:'enclosed',lip_in:1,post_in:6,post_shape:'square',spacing_ft:4,skirt_inset_in:insetVal}};
  const g45=porchSupportGeometry(testPlan,tb,p45,3,0);
  checkBetweenPostsSkirt(g45,poly45,p45.foundation,`45-deg enclosed rectangle (inset ${insetVal})`);
  // Convex check: NO support vertex below beam (any post) extends past ANY of the 4 outer skirt planes.
  const ring45=insetPorch(poly45,0),sp45=g45.posts.attributes.position;
  for(let i=0;i<sp45.count;i++){
   if(sp45.getY(i)>=g45.beamBottom-1e-5)continue;
   const x=sp45.getX(i),py=-sp45.getZ(i);
   for(let ei=0;ei<ring45.length;ei++){
    const a=ring45[ei],b=ring45[(ei+1)%ring45.length],len=Math.hypot(b[0]-a[0],b[1]-a[1]);
    const inX=-(b[1]-a[1])/len,inY=(b[0]-a[0])/len;
    const dIn=(x-a[0])*inX+(py-a[1])*inY;
    assert.ok(dIn>=1/12-1e-6,`45-deg post vertex (${x.toFixed(5)},${py.toFixed(5)}) past edge ${ei} outer skirt plane (dIn=${dIn})`);
   }
  }
  g45.posts.dispose();g45.beams.dispose();g45.skirt.dispose();
 }
 // Non-90-degree chamfered corner (135-deg interior angle) also keeps all post vertices behind every skirt plane.
 const bayPoly=[[0,0],[10,0],[12,2],[12,8],[0,8]];
 const pBay={id:'pbay',polygon:bayPoly,floor:3,foundation:{type:'enclosed',lip_in:1,post_in:6,post_shape:'square',spacing_ft:4}};
 const gBay=porchSupportGeometry(testPlan,tb,pBay,3,0);
 const bayRing=insetPorch(bayPoly,0),spBay=gBay.posts.attributes.position;
 for(let i=0;i<spBay.count;i++){
  if(spBay.getY(i)>=gBay.beamBottom-1e-5)continue;
  const x=spBay.getX(i),py=-spBay.getZ(i);
  for(let ei=0;ei<bayRing.length;ei++){
   const a=bayRing[ei],b=bayRing[(ei+1)%bayRing.length],len=Math.hypot(b[0]-a[0],b[1]-a[1]);
   const inX=-(b[1]-a[1])/len,inY=(b[0]-a[0])/len;
   const dIn=(x-a[0])*inX+(py-a[1])*inY;
   assert.ok(dIn>=1/12-1e-6,`chamfered bay post vertex (${x.toFixed(5)},${py.toFixed(5)}) past edge ${ei} outer skirt plane (dIn=${dIn})`);
  }
 }
 // Verify chamfered skirt panels sit flush on every edge's outer/inner plane and never enter interior of corner miter posts.
 assert.equal(gBay.skirt.attributes.position.count,36*gBay.spans.length,'one 12-triangle slab per chamfered bay span');
 gBay.posts.dispose();gBay.beams.dispose();gBay.skirt.dispose();
}
// Short chamfers must not fold the mitre contour back across itself. Exercise
// actual per-post solids, including the old bay, acute and concave neighbours.
{
 const cross=(a,b,c)=>(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
 const area=poly=>poly.reduce((s,p,i)=>{const q=poly[(i+1)%poly.length];return s+p[0]*q[1]-p[1]*q[0];},0)/2;
 const key=p=>p.map(v=>v.toFixed(6)).join(',');
 const footprint=geometry=>{
  const neighbours=new Map(),points=new Map();
  for(const {vertices,normal} of trianglesOf(geometry)){
   if(Math.abs(normal.y)>1e-5)continue;
   const ends=new Map(vertices.map(v=>{const p=[v.x,-v.z];return [key(p),p];}));
   assert.equal(ends.size,2,'each post side triangle has one footprint edge');
   const [a,b]=[...ends.keys()];for(const [u,v] of [[a,b],[b,a]]){
    if(!neighbours.has(u))neighbours.set(u,new Set());neighbours.get(u).add(v);
   }
   for(const [k,p] of ends)points.set(k,p);
  }
  assert.ok(points.size>=3,'post has a footprint');
  for(const ns of neighbours.values())assert.equal(ns.size,2,'footprint boundary is a loop');
  const start=points.keys().next().value,ordered=[];let last=null,at=start;
  do{
   assert.ok(ordered.length<points.size,'footprint is one simple loop');ordered.push(points.get(at));
   const next=[...neighbours.get(at)].find(k=>k!==last);last=at;at=next;
  }while(at!==start);
  assert.equal(ordered.length,points.size,'all footprint vertices in one loop');
  if(area(ordered)<0)ordered.reverse();
  for(let i=0;i<ordered.length;i++)for(let j=i+1;j<ordered.length;j++){
   if(j===i+1||(i===0&&j===ordered.length-1))continue;
   const a=ordered[i],b=ordered[(i+1)%ordered.length],c=ordered[j],d=ordered[(j+1)%ordered.length];
   const ab=[cross(a,b,c),cross(a,b,d)],cd=[cross(c,d,a),cross(c,d,b)];
   const crosses=ab[0]*ab[1]<-1e-14&&cd[0]*cd[1]<-1e-14;
   const onSegment=(p,u,v)=>Math.abs(cross(u,v,p))<1e-8&&p.every((x,k)=>x>=Math.min(u[k],v[k])-1e-8&&x<=Math.max(u[k],v[k])+1e-8);
   assert.ok(!crosses&&![onSegment(a,c,d),onSegment(b,c,d),onSegment(c,a,b),onSegment(d,a,b)].some(Boolean),'post footprint has no crossing or touching non-adjacent edges');
  }
  return ordered;
 };
 const checkSolid=(geometry,label)=>{
  const p=geometry.attributes.position,ix=geometry.index,edges=new Map();let volume=0;
  for(let i=0;i<(ix?.count??p.count);i+=3){
   const vs=[0,1,2].map(j=>new THREE.Vector3().fromBufferAttribute(p,ix?ix.getX(i+j):i+j));
   assert.ok(new THREE.Vector3().crossVectors(vs[1].clone().sub(vs[0]),vs[2].clone().sub(vs[0])).lengthSq()>1e-16,`${label}: no degenerate triangle`);
   volume+=vs[0].dot(new THREE.Vector3().crossVectors(vs[1],vs[2]))/6;
   const ks=vs.map(v=>key(v.toArray()));
   for(let j=0;j<3;j++){
    const a=ks[j],b=ks[(j+1)%3],k=[a,b].sort().join('|');
    const entry=edges.get(k)||{count:0,direction:0};entry.count++;entry.direction+=a<b?1:-1;edges.set(k,entry);
   }
  }
  for(const {count,direction} of edges.values()){
   assert.equal(count,2,`${label}: every welded edge used exactly twice`);
   assert.equal(direction,0,`${label}: welded edges run in opposite directions`);
  }
  assert.ok(volume>1e-8,`${label}: positive signed volume`);
  const poly=footprint(geometry);geometry.computeBoundingBox();
  checkBoundaryNormals(geometry,poly,{bottom:geometry.boundingBox.min.y,top:geometry.boundingBox.max.y,label});
  return poly;
 };
 const triangulate=poly=>THREE.ShapeUtils.triangulateShape(poly.map(p=>new THREE.Vector2(...p)),[]).map(ids=>ids.map(i=>poly[i]));
 const intersectionArea=(subject,clip)=>{
  let result=subject;
  for(let i=0;i<clip.length&&result.length;i++){
   const a=clip[i],b=clip[(i+1)%clip.length],next=[];
   result.forEach((p,j)=>{
    const q=result[(j+1)%result.length],dp=cross(a,b,p),dq=cross(a,b,q);
    if(dp>=0)next.push(p);
    if((dp>=0)!==(dq>=0))next.push(p.map((v,k)=>v+(q[k]-v)*dp/(dp-dq)));
   });result=next;
  }
  return Math.abs(area(result));
 };
 const overlap=(a,b)=>triangulate(a).reduce((sum,t)=>sum+triangulate(b).reduce((s,u)=>s+intersectionArea(t,u),0),0);
 assert.ok(Math.abs(overlap(square(0,0,1,1),square(.5,.5,1.5,1.5))-.25)<1e-10,'overlap check detects positive intersection area');
 const cases=[
  ['short chamfer',[[0,0],[10,0],[10.3,.3],[10.3,8],[0,8]]],
  ['bay',[[0,0],[10,0],[12,2],[12,8],[0,8]]],
  ['acute',[[0,0],[12,0],[2,8]]],
  ['concave',[[0,0],[12,0],[12,8],[7,5],[0,8]]],
 ];
 for(const [name,polygon] of cases)for(const reverse of [false,true])for(const inset of [0,2.75,5.5]){
  const label=`${name} ${reverse?'CW':'CCW'} inset ${inset}`,captured=[];
  globalThis.captureFoundationParts=parts=>captured.push(parts.map(g=>g.clone()));
  let g;
  try{g=porchSupportGeometry({site:{terraces:[]}}, {}, {polygon:reverse?[...polygon].reverse():polygon,
   foundation:{type:'enclosed',post_shape:'square',post_in:6,lip_in:1,spacing_ft:4,skirt_inset_in:inset}},3,0);}
  finally{delete globalThis.captureFoundationParts;}
  assert.equal(captured.length,3,'captured real post, beam and panel merges');
  const solids=captured[0].filter(s=>{s.computeBoundingBox();return s.boundingBox.max.y<=g.beamBottom+1e-6&&s.boundingBox.min.y<g.beamBottom-1e-6;});
  assert.equal(solids.length,g.postLayout.length,'every emitted post checked individually');
  const polys=solids.map((s,i)=>{checkFeetUVs(s);return checkSolid(s,`${label} post ${i}`);});
  const panels=captured[2].map(footprint),ring=insetPorch(polygon,0);
  for(let i=0;i<polys.length;i++){
   const post=g.postLayout[i],poly=polys[i],isCorner=Math.hypot(...post.at.map((v,k)=>v-g.outline[post.edge][k]))<1e-6;
   const touched=isCorner?[(post.edge+ring.length-1)%ring.length,post.edge]:[post.edge];
   for(const ei of touched){
    const a=ring[ei],b=ring[(ei+1)%ring.length],len=Math.hypot(b[0]-a[0],b[1]-a[1]);
    const distance=p=>cross(a,b,p)/len-1/12;
    assert.ok(poly.some((p,j)=>Math.abs(distance(p))<1e-6&&Math.abs(distance(poly[(j+1)%poly.length]))<1e-6),`${label}: post has an outer face flush with touched edge ${ei}`);
   }
   if(name!=='concave')for(const p of poly)for(let ei=0;ei<ring.length;ei++){
    const a=ring[ei],b=ring[(ei+1)%ring.length];
    assert.ok(cross(a,b,p)/Math.hypot(b[0]-a[0],b[1]-a[1])>=1/12-1e-6,`${label}: post stays behind every outer plane`);
   }
   if(name!=='concave')for(let j=0;j<poly.length;j++)assert.ok(cross(poly[j],poly[(j+1)%poly.length],poly[(j+2)%poly.length])>=-1e-6,`${label}: convex corner footprint`);
   for(const panel of panels)assert.ok(overlap(poly,panel)<1e-6,`${label}: no positive-area panel/post overlap`);
   for(let j=0;j<i;j++)assert.ok(overlap(poly,polys[j])<1e-6,`${label}: no positive-area post/post overlap`);
  }
  // Both outer and inner corners of each panel end contact the final post
  // boundary, proving that trimming a post cannot leave an endpoint gap.
  for(const span of g.spans){
   const dx=span.to[0]-span.from[0],dy=span.to[1]-span.from[1],length=Math.hypot(dx,dy),out=[dy/length,-dx/length];
   for(const end of [span.from,span.to])for(const shift of [.25-inset/12,.25-inset/12-.5/12]){
    const p=end.map((v,k)=>v+out[k]*shift);
    assert.ok(polys.some(poly=>poly.some((a,j)=>{
     const b=poly[(j+1)%poly.length],len=Math.hypot(b[0]-a[0],b[1]-a[1]);
     return Math.abs(cross(a,b,p))/len<1e-6&&p.every((v,k)=>v>=Math.min(a[k],b[k])-1e-6&&v<=Math.max(a[k],b[k])+1e-6);
    })),`${label}: panel endpoint touches the final post footprint`);
   }
  }
  if(name==='short chamfer'){
   const shortEdge=g.outline.findIndex((a,i)=>Math.hypot(...a.map((v,k)=>v-g.outline[(i+1)%g.outline.length][k]))<.2);
   assert.ok(shortEdge>=0);assert.ok(!g.spans.some(s=>s.edge===shortEdge),`${label}: no panel where the corner posts meet`);
  }
  for(const s of captured.flat())s.dispose();g.posts.dispose();g.beams.dispose();g.skirt.dispose();
 }
 console.log('Passed: per-post manifold edges, outward winding, positive volume, simple footprints, flush faces and no overlaps (24 corner fixtures)');
}
// Skirt inset: 0/absent = flush, 2.75 on 6 in post = centred, out-of-range clamps cleanly.
{
 assert.equal(porchFoundation().skirt_inset_in,0,'absent skirt_inset_in defaults to 0 (flush)');
 for(const [label,insetVal,expectedIn] of [
  ['inset 0 (flush)',0,0],
  ['inset 2.75 on 6 in post (centred)',2.75,2.75],
  ['negative clamps to 0',-3,0],
  ['above post_in-0.5 clamps to 5.5',20,5.5],
 ]){
  const p={id:'iporch',polygon:tp.polygon,floor:2,foundation:{type:'enclosed',lip_in:1,post_in:6,post_shape:'square',spacing_ft:4,skirt_inset_in:insetVal}};
  const ig=porchSupportGeometry(testPlan,tb,p,2,0);
  checkBetweenPostsSkirt(ig,tp.polygon,p.foundation,label);
  if(insetVal===2.75){
   // Centred on posts: skirt centre plane equals post centre line (lip + post_in/2 = 1/12 + 3/12 = 4/12).
   const southVerts=[];const ip=ig.skirt.attributes.position;
   for(let i=0;i<ip.count;i++)if(ip.getX(i)>1&&ip.getX(i)<9&&-ip.getZ(i)<-5)southVerts.push(-ip.getZ(i));
   near((Math.min(...southVerts)+Math.max(...southVerts))/2,-6+4/12,'2.75 in inset centres skirt on 6 in posts');
  }
  if(insetVal===20){
   const southVerts=[];const ip=ig.skirt.attributes.position;
   for(let i=0;i<ip.count;i++)if(ip.getX(i)>1&&ip.getX(i)<9&&-ip.getZ(i)<-5)southVerts.push(-ip.getZ(i));
   near(Math.max(...southVerts),-6+1/12+6/12,'clamped inset inner face aligns with post inner face');
  }
  ig.posts.dispose();ig.beams.dispose();ig.skirt.dispose();
 }
}
// Porch foundation card: Skirt inset row shows only for enclosed foundations, saves and validates.
{
 const cardRoom={id:'pcard',kind:'porch',level:'L1',polygon:tp.polygon,foundation:{type:'posts'}};
 const cardB={id:'cb',position:[0,0],rotation:0,base:2,levels:[{id:'L1',elevation:0,ceiling:10}],rooms:[cardRoom],walls:[],openings:[],anchors:[],items:[],stairs:[]};
 const cardPlan={units:'ft',materials:{},buildings:[cardB],site:{terraces:[]}};
 const opsSent=[],errs=[];
 const host=document.createElement('div');document.body.append(host);
 const library={selected:()=>null,onSelect:()=>()=>{},reveal:async()=>{}};
 porchFoundationShelf(host,cardRoom,cardB,{
  getPlan:()=>cardPlan,getKit:()=>input.kit,library,ownSlot:undefined,canEdit:()=>true,
  queue:fn=>Promise.resolve().then(fn),
  op:async o=>{opsSent.push(structuredClone(o));cardRoom.foundation=structuredClone(o.foundation);},
  report:e=>errs.push(e.message),onSaved:()=>{},
 });
 const field=lbl=>host.querySelectorAll('input,select').find(n=>n.getAttribute('aria-label')===lbl);
 const insetInput=field('Skirt inset (in)');
 assert.ok(insetInput,'Skirt inset (in) input exists on porch foundation card');
 assert.equal(shown(insetInput),false,'Skirt inset hidden for posts foundation');
 field('Foundation').value='solid';await fire(field('Foundation'),'change');
 assert.equal(shown(insetInput),false,'Skirt inset hidden for solid foundation');
 field('Foundation').value='enclosed';await fire(field('Foundation'),'change');
 assert.equal(shown(insetInput),true,'Skirt inset shown for enclosed foundation');
 const beforeOps=opsSent.length;
 insetInput.value='2.75';await fire(insetInput,'change');
 assert.equal(opsSent.length,beforeOps+1,'changing Skirt inset sends set_porch_foundation op');
 assert.equal(opsSent.at(-1).foundation.skirt_inset_in,2.75,'op carries skirt_inset_in=2.75');
 insetInput.value='-1';await fire(insetInput,'change');
 assert.equal(opsSent.length,beforeOps+1,'negative Skirt inset refused by card');
 assert.ok(errs.length>=1,'error reported for negative Skirt inset');
}
// Smooth ground retains one-foot sampling accuracy along the skirt's own line, in world space.
testPlan.site.terraces=[{polygon:square(-20,-20,2,20),height:-3,blend:12}];
tb.position=[1,-1];tb.rotation=18;tb.base=2;
const slope=porchSupportGeometry(testPlan,tb,tp,tp.floor,tb.base);
const slopeRing=insetPorch(tp.polygon,0);
const bottomHeights=new Set(),angleSlope=tb.rotation*Math.PI/180;
let diffFromPostLine=0;
for(const {vertices,normal} of trianglesOf(slope.skirt)){
 if(Math.abs(normal.y)>.01)continue;
 const capEdge=slopeRing.findIndex((p,e)=>{
  const q=slopeRing[(e+1)%slopeRing.length],l=Math.hypot(q[0]-p[0],q[1]-p[1]);
  const ux=(q[0]-p[0])/l,uy=(q[1]-p[1])/l,inX=-uy,inY=ux;
  const dot=normal.x*uy+normal.z*ux;
  if(Math.abs(dot)<.999)return false;
  const want=dot>0?tp.foundation.lip_in/12:tp.foundation.lip_in/12+.5/12;
  return vertices.every(v=>Math.abs((v.x-p[0])*inX+(-v.z-p[1])*inY-want)<1e-5);
 });
 if(capEdge<0)continue;
 for(const v of vertices){
  if(v.y>=slope.beamBottom-1e-5)continue;
  const sx=v.x-normal.x*.5/24,sy=-(v.z-normal.z*.5/24);
  const wx=tb.position[0]+Math.cos(angleSlope)*sx-Math.sin(angleSlope)*sy,wy=tb.position[1]+Math.sin(angleSlope)*sx+Math.cos(angleSlope)*sy;
  const expected=groundAt(testPlan,wx,wy)-tb.base;
  near(v.y,expected,'skirt follows sloped ground along skirt line');
  bottomHeights.add(v.y.toFixed(3));
  const p=slopeRing[capEdge],q=slopeRing[(capEdge+1)%slopeRing.length],l=Math.hypot(q[0]-p[0],q[1]-p[1]);
  const inX=-(q[1]-p[1])/l,inY=(q[0]-p[0])/l,shift=tp.foundation.post_in/24-.5/24;
  const ox=sx+inX*shift,oy=sy+inY*shift;
  const owx=tb.position[0]+Math.cos(angleSlope)*ox-Math.sin(angleSlope)*oy,owy=tb.position[1]+Math.sin(angleSlope)*ox+Math.cos(angleSlope)*oy;
  diffFromPostLine=Math.max(diffFromPostLine,Math.abs(v.y-(groundAt(testPlan,owx,owy)-tb.base)));
 }
}
assert.ok(bottomHeights.size>4,'slope retains multiple terrain heights');
assert.ok(diffFromPostLine>1e-3,'ground is sampled on the skirt line rather than the recessed post line');
slope.posts.dispose();slope.beams.dispose();slope.skirt.dispose();
tb.position=[0,0];tb.rotation=0;tb.base=0;
// Ground rule: all corners must be within nine inches (world-space, all types).
for(const type of ['posts','enclosed','solid']){
 tp.foundation.type=type;testPlan.site.terraces=[];tp.floor=.75;
 assert.ok(porchOnGrade(testPlan,tb,tp,tp.floor));
 const onGrade=build(testPlan);await onGrade.ready;
 const below=onGrade.pieces.get('b:porch').filter(o=>o.isMesh&&o.material.name==='trim').flatMap(o=>Array.from(o.geometry.attributes.position.array).filter((_,i)=>i%3===1));
 assert.ok(below.every(y=>y>=tp.floor-1e-5),'no piers/beam when slab on grade');
 tp.floor=.751;assert.ok(!porchOnGrade(testPlan,tb,tp,tp.floor));
 testPlan.site.terraces=[{polygon:square(-20,-20,20,20),height:.1,blend:0}];
 assert.ok(porchOnGrade(testPlan,tb,tp,tp.floor));
}
tp.floor=.7;testPlan.site.terraces=[{polygon:square(-1,-7,1,-5),height:-1,blend:0}];
assert.ok(!porchOnGrade(testPlan,tb,tp,tp.floor),'one corner beyond nine inches prevents slab-on-grade');
// Geometry fields invalidate both bake paths; finish slots retain the atlas.
tp.floor=2;testPlan.site.terraces=[];
tp.foundation={type:'enclosed',lip_in:1,post_in:6,post_shape:'square',spacing_ft:8,materials:{posts:null,skirt:null,solid:null}};
const baseScene=build(testPlan);await baseScene.ready;
const baseKey=atlasJob(baseScene.root,testPlan,options).cacheKey;
for(const [field,value] of Object.entries({type:'posts',lip_in:2,post_in:8,post_shape:'round',spacing_ft:4,skirt_inset_in:2.75,
 materials:{posts:{id:'trim',color:'#123456'}},})){
 const p=structuredClone(testPlan);p.buildings[0].porches[0].foundation[field]=value;
 const low=build(p);await low.ready;const hi=build(p,'high');await hi.ready;
 if(field==='materials')assert.equal(atlasJob(low.root,p,options).cacheKey,baseKey,field);
 else assert.notEqual(atlasJob(low.root,p,options).cacheKey,baseKey,field);
 assert.equal(buildAtlas(low.root,p,options).key,buildAtlas(hi.root,p,options).key,`${field}: tiers identical`);
}
for(const slot of ['posts','beams','skirt','solid'])for(const ref of [{id:'base'},{id:'base',color:'#abcdef'}]){
 const p=structuredClone(testPlan);p.buildings[0].porches[0].foundation.materials[slot]=ref;
 const scene=build(p);await scene.ready;
 // The enclosed skirt defaults to cutout lattice; an opaque base enters the bake set.
 if(slot==='skirt')assert.notEqual(atlasJob(scene.root,p,options).cacheKey,baseKey,slot);
 else assert.equal(atlasJob(scene.root,p,options).cacheKey,baseKey,slot);
}
// Same reference across slots and rebuilds is the same cached material instance.
const {materialSlot,kitMaterial}=await import(file('static/twin/twin_library.js'));
const cache=new Map(),role=r=>{if(!cache.has(r))cache.set(r,kitMaterial(r,input.kit,'low'));return cache.get(r);};
const ref={id:'painted_trim',color:'#123456'};
assert.equal(materialSlot(ref,'trim',input.kit,'low',cache,role),materialSlot({...ref},'siding',input.kit,'low',cache,role));
assert.equal(materialSlot(null,'trim',input.kit,'low',cache,role),role('trim'));
const reused=build(testPlan,'low',baseScene.materials);await reused.ready;
for(const [key,value]of baseScene.materials)assert.equal(reused.materials.get(key),value);
const secondPlan=structuredClone(testPlan);secondPlan.buildings[0].porches.push({...structuredClone(tp),id:'second',polygon:tp.polygon.map(([x,y])=>[x+12,y])});
const two=build(secondPlan,'low',baseScene.materials);await two.ready;
const firstLattice=baseScene.pieces.get('b:porch').find(o=>o.material.name==='lattice').material;
assert.equal(two.pieces.get('b:second').find(o=>o.material.name==='lattice').material,firstLattice,'second porch reuses material');
assert.equal(two.materials.size,baseScene.materials.size,'second porch creates no new material');
console.log('Passed: solid/posts golden digests/normals, terrain/steps, corners/spacing, post shapes/contact, beam/slab, simple enclosure slabs/vertex bound, draw bound, grade, slots, bake exclusions/tiers/cache');
"""

if __name__ == '__main__':
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'kit': kit})
    print(output)
    sys.exit(code or 0)
