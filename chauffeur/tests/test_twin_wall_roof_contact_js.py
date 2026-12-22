"""Ordinary split-level and half-storey walls must meet surviving roofs and slabs."""
from pathlib import Path
import sys
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const THREE=await import('three');
const {buildTwin}=await import(file('static/twin/twin_generator.js'));
const {disposeBuiltTwin}=await import(file('static/twin/neighbourhood/bake.js'));
const {keyInputs,sameKeyInputs,BAKE_GENERATOR_VERSION}=await import(file('static/twin/bake/key_inputs.js'));
const rect=(x,y,X,Y)=>[[x,y],[X,y],[X,Y],[x,Y]];
const b={id:'b',base:0,position:[0,0],rotation:0,
 levels:[{id:'garage',elevation:0,ceiling:9,outline:rect(0,0,20,29)},
  {id:'main',elevation:3.25,ceiling:9,outline:rect(20,6,40,40)},
  {id:'upper',elevation:13.25,ceiling:8,outline:rect(20,6,40,40)}],
 walls:[{id:'front',level:'main',from:[20,6],to:[40,6],height:9,thickness:.5,exterior:true},
  {id:'side',level:'main',from:[20,29],to:[20,6],height:9,thickness:.5,exterior:false},
  {id:'upper-side',level:'upper',from:[20,40],to:[20,6],height:8,thickness:.5,exterior:true}],
 rooms:[],openings:[],porches:[],stairs:[],fixtures:[],items:[],anchors:[],lights:[],
 roof:{sections:[
  {id:'garage-roof',level:'garage',kind:'gable',rect:[0,0,20,29],ridge:'x',plate:9,pitch:6,overhang:1},
  {id:'body',level:'upper',kind:'gable',rect:[20,8,40,40],ridge:'x',plate:21.25,pitch:8,overhang:1},
  {id:'cross',level:'upper',kind:'gable',rect:[20,6,35,24],ridge:'y',plate:21.25,pitch:10,overhang:1}
 ],extensions:[]}};
const ft=.3048;
for (const sameLevel of [false,true,'derived']) for (const centred of [false,true]) {
 const plan={schema:'chauffeur.twin.plan/2',units:'ft',site:{},materials:{},buildings:[structuredClone(b)]};
 // The proof house keeps its lowered garage on the main level rather than
 // borrowing a roof from a separate level; its raised body still meets an
 // occupied upper floor and must fill the wall and slab bands.
 if(sameLevel){
  const body=plan.buildings[0];
  body.levels=body.levels.filter(l=>l.id!=='garage');
  body.levels[0].outline=[[0,0],[20,0],[20,6],[40,6],[40,40],[20,40],[20,29],[0,29]];
  body.roof.sections[0].level='main';
  if(sameLevel==='derived')delete body.roof.sections[0].level;
  body.rooms=[{id:'sunken-garage',level:'main',polygon:rect(0,0,20,29),floor_offset_ft:-3.25}];
  body.walls[0].to=[22,6];
  body.walls.push({...body.walls[0],id:'front-away',from:[22,6],to:[40,6]});
 }
 if(centred)for(const w of plan.buildings[0].walls){
  const dx=w.to[0]-w.from[0],dy=w.to[1]-w.from[1],len=Math.hypot(dx,dy),n=[-dy/len*.25,dx/len*.25];
  w.footprint=[w.from.map((v,i)=>v+n[i]),w.to.map((v,i)=>v+n[i]),w.to.map((v,i)=>v-n[i]),w.from.map((v,i)=>v-n[i])];
 }
 const out=buildTwin(plan,{materials:{}},'high',{viewing:true});await out.ready;
 try {
  // Both porch-framing-1 and wall-roof-cap-1 are obsolete; this check only needs an old stamp.
  const current=keyInputs({plan}),saved={...current,generator:'wall-roof-cap-1'};
  assert.equal(current.generator,BAKE_GENERATOR_VERSION);
  assert.equal(current.generator,'windows-wall-cap-1');
  assert.ok(sameKeyInputs(current,keyInputs({plan:structuredClone(plan)})),'unchanged plan has stable inputs');
  assert.equal(sameKeyInputs(saved,current),false,'old saved bake must fail editor freshness without a plan edit');
  out.root.updateMatrixWorld(true);
  const meshes=[];out.root.traverse(o=>{if(o.isMesh&&!o.layers.isEnabled(31)&&!o.parent?.name.includes('Cut'))meshes.push(o);});
  const ray=(x,y,z,dx,dy)=>new THREE.Raycaster(new THREE.Vector3(x*ft,z*ft,-y*ft),new THREE.Vector3(dx,0,-dy),0,2*ft).intersectObjects(meshes,false);
  for(const x of [20.31,20.55,20.8,20.99,21.01,21.1,22])for(const z of [11.8,12,12.2,12.4])
   assert.ok(ray(x,5,z,0,1).length,`front wall hole at ${x},6,${z}; centred=${centred}`);
  // The same slab band continues on walls beyond the garage's overhang.
  if(sameLevel)for(const z of [12.2,12.4])
   assert.ok(ray(30,5,z,0,1).length,`uncovered body wall/slab hole at 30,6,${z}`);
  for(const y of [10,14,18,22,26])for(const z of [16,18,20])
   assert.ok(ray(19,y,z,1,0).length,`upper gable wall hole at 20,${y},${z}`);
  // The connected wall footprints also own the slab's exterior rim. Legacy
  // outside-line walls intentionally retain the old 0.02 ft floor-finish gap;
  // their wall/roof contact is checked above, without changing that convention.
  if(centred)for(const y of [6.1,6.5,7,10,14,18,22,26]) {
   const lower=9+Math.min(y,29-y)*.5;
   // Sample off exact float32 triangle borders, plus both sides of each
   // floor-band seam, so roundoff at an edge is not mistaken for a hole.
   const samples=[12.44,12.46,13.24,13.26].filter(z=>z>lower+.001);
   for(let z=lower+.031;z<20.9;z+=.17)samples.push(z);
   for(const z of samples)
    assert.ok(ray(19,y,z,1,0).length,`garage to gable carry hole at 20,${y},${z}`);
  }
  console.log('ok ordinary garage/body contact, '+(sameLevel==='derived'?'derived-level lowered roof, ':sameLevel?'same-level lowered roof, ':'borrowed roof, ')+(centred?'centred':'legacy')+' wall faces');
  console.log('ok old saved wall-cap bake inputs are stale, '+(centred?'centred':'legacy')+' wall faces');
 } finally {disposeBuiltTwin(out);}
}

// A surviving same-level roof blocks slab fill only under its overhang.
// Just outside either coverage edge the band must reach the slab, rather
// than ramping down across a whole uniformly sampled wall segment.
const coverageFailures=[];
for (const porchEnd of [40,36,39.2,39]) for (const centred of [false,true]) {
 const body=structuredClone(b);
 body.levels=body.levels.filter(l=>l.id!=='garage');
 body.levels[0].outline=[[0,0],[20,0],[20,6],[40,6],[40,40],[20,40],[20,29],[0,29]];
 body.roof.sections[0].level='main';
 body.rooms=[{id:'sunken-garage',level:'main',polygon:rect(0,0,20,29),floor_offset_ft:-3.25}];
 body.walls[0].to=[22,6];body.walls[0].height=7;
 body.walls.push({...body.walls[0],id:'front-away',from:[22,6],to:[40,6]});
 const porch={id:'porch-roof',level:'main',kind:'gable',rect:[32,1,porchEnd,6],ridge:'x',plate:10.25,pitch:4,overhang:1};
 body.roof.sections.push(porch);
 if(centred)for(const w of body.walls){
  const dx=w.to[0]-w.from[0],dy=w.to[1]-w.from[1],len=Math.hypot(dx,dy),n=[-dy/len*.25,dx/len*.25];
  w.footprint=[w.from.map((v,i)=>v+n[i]),w.to.map((v,i)=>v+n[i]),w.to.map((v,i)=>v-n[i]),w.from.map((v,i)=>v-n[i])];
 }
 // Exercise both a connected mitre and a legacy concave-corner extension.
 if(porchEnd>=39&&porchEnd<40){
  if(centred){
   const w=body.walls.find(w=>w.id==='front-away');
   w.footprint[1][0]+=.25;w.footprint[2][0]+=.25;
  }else body.walls.push({id:'concave-return',level:'main',from:[40,6],to:[40,4],height:9,thickness:.5,exterior:true});
  body.levels.find(l=>l.id==='upper').outline=rect(20,5,41,40);
 }
 // The opening introduces a second wall cut just 5e-6 ft beyond coverage.
 if(porchEnd===36)body.openings.push({id:'near-cut',wall:'front-away',at:37.000005-22-.25,width:.5,sill:1,head:2,kind:'window'});
 const plan={schema:'chauffeur.twin.plan/2',units:'ft',site:{},materials:{},buildings:[body]};
 const out=buildTwin(plan,{materials:{}},'high',{viewing:true});await out.ready;
 try {
  out.root.updateMatrixWorld(true);
  const meshes=[];out.root.traverse(o=>{if(o.isMesh&&!o.layers.isEnabled(31)&&!o.parent?.name.includes('Cut'))meshes.push(o);});
  const ray=(x,z)=>new THREE.Raycaster(new THREE.Vector3(x*ft,z*ft,-5.2*ft),new THREE.Vector3(0,0,-1),0,1.5*ft).intersectObjects(meshes,false);
  const coverStart=porch.rect[0]-porch.overhang,coverEnd=porch.rect[2]+porch.overhang;
  const xs=[coverStart-.5,coverStart-.25,coverStart-.1];
  if(coverEnd<40)xs.push(coverEnd+.1,coverEnd+.25,coverEnd+.5);
  const slab=body.levels.find(l=>l.id==='upper').elevation-.8;
  for(const x of xs)for(const z of [slab-.05,slab-.01])
   assert.ok(ray(x,z).length,`slab coverage transition hole at ${x},6,${z}; porchEnd=${porchEnd}; centred=${centred}`);
  for(const x of [coverStart,...(coverEnd<40?[coverEnd]:[])])
   assert.equal(ray(x,slab-.01).length,0,`coverage-edge vertex must stay below the slab band at ${x}; centred=${centred}`);
  if(porchEnd===39.2){
   assert.equal(ray(40.1,slab-.01).length,0,'coverage inside the corner extension must block slab fill');
   assert.ok(ray(40.21,slab-.01).length,'corner extension past actual coverage must fill');
  }
  if(porchEnd===39)
   assert.ok(ray(40.1,slab-.01).length,'exact-edge coverage must leave the corner extension filled');
  if(porchEnd===36){
   const tops=[];
   for(const mesh of meshes)for(const r of mesh.userData.snapRanges||[]){
    if(r.pieceId!=='front-away'||r.kind!=='wall')continue;
    const pos=mesh.geometry.attributes.position;
    for(let i=r.start;i<r.start+r.count;i++){
     const p=new THREE.Vector3().fromBufferAttribute(pos,i).applyMatrix4(mesh.matrixWorld);
     if(Math.abs(p.x/ft-37.000005)<2e-6)tops.push(p.y/ft);
    }
   }
   assert.ok(tops.length,'near-coincident opening cut reaches actual wall geometry');
   assert.ok(Math.max(...tops)<slab-.05,'cuts 5e-6 ft apart must share the blocked slab-band height');
  }
  console.log(`ok slab coverage steps, porchEnd=${porchEnd}, ${centred?'centred':'legacy'} wall faces`);
 } catch(error){coverageFailures.push(`${porchEnd}/${centred}: ${error.message}`);console.log('FAIL coverage',coverageFailures.at(-1));}
 finally {disposeBuiltTwin(out);}
}
assert.deepEqual(coverageFailures,[]);

// The half-storey slab cuts the lower roof over the right half of this wall.
// The same wall must still meet the surviving roof on its left half.
const halfStorey={id:'half-storey',base:0,position:[0,0],rotation:0,
 levels:[{id:'main',elevation:0,ceiling:9,outline:rect(0,0,24,12)},
  {id:'upper',elevation:10,ceiling:6,half:true,outline:rect(12,-.3,24,12)}],
 walls:[{id:'front',level:'main',from:[0,0],to:[24,0],height:9,thickness:.5,exterior:true,
  footprint:[[0,.25],[24,.25],[24,-.25],[0,-.25]]}],
 rooms:[],openings:[],porches:[],stairs:[],fixtures:[],items:[],anchors:[],lights:[],
 roof:{sections:[
  {id:'lower',level:'main',kind:'gable',rect:[0,-1,24,12],ridge:'x',plate:8,pitch:4,overhang:1},
  {id:'upper-roof',level:'upper',kind:'gable',rect:[12,-1,24,12],ridge:'x',plate:16,pitch:6,overhang:1}
 ]}};
const {drawnTriangles}=await import(file('tests/twin_through_roof_probe.mjs'));
const halfPlan={schema:'chauffeur.twin.plan/2',units:'ft',site:{},materials:{},buildings:[halfStorey]};
const halfOut=buildTwin(halfPlan,{materials:{}},'high',{viewing:true});await halfOut.ready;
try {
 const faces=drawnTriangles(halfOut,halfStorey).map(row=>({...row,vertices:row.tri.map(p=>new THREE.Vector3(...p))}));
 const siding=faces.filter(r=>r.kind==='wall'&&r.pieceId==='front'&&r.material==='siding');
 const lowerSkin=faces.filter(r=>r.pieceId==='lower'&&r.material==='roof');
 const lowerSoffit=faces.filter(r=>r.pieceId==='lower'&&['soffit','porch_ceiling'].includes(r.material));
 const slab=faces.filter(r=>r.kind==='floor'&&r.pieceId==='floor:upper');
 const rayHits=(origin,direction,rows)=>{
  const ray=new THREE.Ray(new THREE.Vector3(...origin),new THREE.Vector3(...direction));
  return rows.flatMap(({vertices})=>{
   const hit=ray.intersectTriangle(...vertices,false,new THREE.Vector3());
   return hit?[hit]:[];
  });
 };
 for(const [x,cover] of [[5.1,'roof'],[9.2,'roof'],[16.2,'slab'],[21.3,'slab']]){
  for(const y of [-.16,.16]){
   const down=rows=>rayHits([x,y,20],[0,0,-1],rows).map(p=>p.z);
   const wallTop=Math.max(...down(siding));
   const underRoof=cover==='roof';
   const underside=Math.min(...down(underRoof?lowerSoffit:slab));
   // The wall may meet the roof within its thickness, but must stay below its top skin.
   const limit=underRoof?Math.max(...down(lowerSkin)):underside;
   const sample=`${cover} at (${x},${y})`;
   assert.ok(Number.isFinite(underside)&&Number.isFinite(limit),`missing ${sample}`);
   assert.ok(wallTop<=limit+1e-5,`wall rises to ${wallTop} through ${sample} at ${limit}`);
   assert.ok(underside-wallTop<=.05,`wall ends at ${wallTop} below ${sample} underside at ${underside}`);
   if(!underRoof)assert.equal(down(lowerSkin).length,0,`slab replaces lower roof at (${x},${y})`);
   assert.ok(rayHits([x,-1,underside-.05],[0,1,0],siding).length,`open wall below ${sample}`);
   assert.equal(rayHits([x,-1,limit+.01],[0,1,0],siding).length,0,`wall above ${sample}`);
  }
 }
 console.log('ok partial half-storey slab and surviving lower roof meet the exterior wall');
} finally {disposeBuiltTwin(halfOut);}

"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=120)
    print(output)
    sys.exit(code if code is not None else 1)
