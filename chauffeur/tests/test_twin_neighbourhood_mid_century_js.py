"""Street-baked geometry regressions for the two mid-century traces."""
import json

from twin_editor_dom import run_node
from twin_neighbourhood_template_gate import DRIVER_SETUP, ROOT, template_kit


DRIVER = DRIVER_SETUP + r"""
const {ROOF_THICKNESS}=await import(file('static/twin/trim_dims.js'));
const {createTypeBatches}=await import(file('static/twin/neighbourhood/batch.js'));
const ft=.3048;
const section=(body,id)=>body.roof.sections.find(s=>s.id===id);
const partAt=hit=>hit?.object.geometry.userData.partRanges.find(
 r=>hit.faceIndex*3>=r.start&&hit.faceIndex*3<r.start+r.count)?.kind;

function flatRoofClearance(source,body) {
 const flats=body.roof.sections.filter(s=>s.kind==='flat');
 const failures=[];
 for(const geometry of Object.values(source)){
  const {position}=geometry.attributes;
  for(const range of geometry.userData.partRanges){
   if(!['casing','window_frame','pane','glass','garage_door'].includes(range.kind))continue;
   for(let i=range.start;i<range.start+range.count;i++){
    const k=geometry.index.getX(i);
    const x=position.getX(k)/ft,y=-position.getZ(k)/ft,z=position.getY(k)/ft-body.base;
    for(const flat of flats){
     const [x0,y0,x1,y1]=R.roofBounds(flat);
     if(x<x0||x>x1||y<y0||y>y1)continue;
     if(z>flat.plate-ROOF_THICKNESS+1e-4)failures.push({roof:flat.id,kind:range.kind,x,y,z});
    }
   }
  }
 }
 assert.equal(failures.length,0,JSON.stringify(failures.slice(0,5)));
}

function eichlerJoins(body,cast) {
 const gable=section(body,'court-gable');
 const failures=[];
 for(const [id,sign,side] of [['left-flat',1,2],['right-flat',-1,0]]){
  const wing=section(body,id), seam=wing.rect[side];
  const [,start,,end]=R.roofBounds(gable);
  const stations=[.003,.025,.08,.13,.18,.25,.35,.45,.55,.65,.75,.82,.9,.97,.997]
   .map(fraction=>start+(end-start)*fraction);
  const courtEnd=body.walls.find(w=>w.id==='main-w1').to[1];
  for(const y of [courtEnd,section(body,'left-flat').rect[3]]){
   stations.push(y-.05,y+.05);
  }
  stations.push((gable.rect[1]+courtEnd)/2);
  for(const y of stations){
   for(const z of [wing.plate+.008,wing.plate+.12,wing.plate+.26,(wing.plate+gable.plate)/2,gable.plate-.12]){
    for(const slope of [0,-.003]){
     const h=cast(seam-sign*3,y,z,sign,0,slope);
     const x=h?.point.x/ft;
     const part=partAt(h);
     const closesJoin=['wall_skin','batten','roof','fascia','soffit','gable-skin','roof-step','porch_ceiling'].includes(part)
      ||part?.startsWith('roof-plane:court-gable:');
     const across=sign*(x-seam);
     if(!h||across< -2.1||across>.4||!closesJoin)
      failures.push({id,y,z,slope,x,part:partAt(h)});
    }
   }
  }
 }
 assert.equal(failures.length,0,JSON.stringify(failures.slice(0,8)));
}

function deckRim(body,cast) {
 const flat=section(body,'storage-flat');
 const misses=[];
 for(const [i,dx,dy] of [[0,0,1],[1,-1,0],[2,0,-1],[3,1,0]]){
  const wall=body.walls.find(w=>w.id==='storage-w'+i);
  const length=wallLength(wall);
  for(let u=.5;u<length-.2;u+=.5){
   const x=wall.from[0]+(wall.to[0]-wall.from[0])*u/length;
   const y=wall.from[1]+(wall.to[1]-wall.from[1])*u/length;
   for(const depth of [.08,.16,.24]){
    // The stair guard can occlude the finish on the passage side.
    const h=cast(x-dx,y-dy,flat.plate-depth,dx,dy,0,hit=>i!==3||partAt(hit)!=='stair:rail');
    const finish=h?.object.geometry.userData.slot;
    if(partAt(h)!=='fascia'||finish?.accent!=='#efefeb')
     misses.push({i,u,depth,part:partAt(h),finish});
   }
  }
 }
 assert.equal(misses.length,0,JSON.stringify(misses.slice(0,5)));
}


// The trace loops run counterclockwise. Check the authored right face without
// consulting the level outline that the generator uses to select that face.
const courtWalls=['main-w1','main-w8'];
function exteriorFinishes(body,cast,court=false) {
 const misses=[];
 for(const wall of body.walls.filter(w=>w.exterior)){
  const length=wallLength(wall);
  const axis=wall.to.map((v,k)=>(v-wall.from[k])/length);
  const out=[axis[1],-axis[0]];
  const level=body.levels.find(l=>l.id===wall.level);
  const openings=body.openings.filter(o=>o.wall===wall.id);
  const finish=wall.faces?.right||wall.materials?.siding||level.materials?.siding||body.materials.siding;
  const probe=(at,z,filter)=>{
   const point=wall.from.map((v,k)=>v+axis[k]*at+out[k]*(wall.thickness/2+.3));
   return cast(...point,z+level.elevation,-out[0],-out[1],0,h=>h.distance/ft<.38&&filter(h));
  };
  // Use exposed wall between apertures, or a low/high patch above or below them.
  const stations=[.27,length-.27,length/2,...openings.map(o=>o.at)];
  const heights=[.04,1.35,2.35,4.45,7.75,8.2,8.45];
  const matchesFinish=(at,z,cladding=false)=>{
    const h=probe(at,z,h=>['wall_skin','batten'].includes(partAt(h)));
    const slot=h?.object.geometry.userData.slot;
    return slot?.id===finish.id&&(!finish.accent||slot.accent===finish.color)
     &&(!cladding||slot.slot==='cladding');
  };
  // At the blank court walls, end caps can carry the correct finish even
  // after the main cladding face has flipped. Sample away from the returns.
  const hasFinish=court&&courtWalls.includes(wall.id)
   ?[1.35,2.35,4.45].every(z=>matchesFinish(length/2,z,true))
   :heights.some(z=>stations.some(at=>matchesFinish(at,z)));
  if(!hasFinish)misses.push(wall.id+' '+finish.id);
  for(const o of openings){
   const casing=[.045,.1,.18,.25].some(d=>probe(o.at,o.head+d,h=>partAt(h)==='casing'));
   if(!casing)misses.push(o.id+' casing');
  }
 }
 assert.deepEqual(misses,[]);
}

function* bakedTriangles(source,accept) {
 for(const g of Object.values(source)){
  const p=g.attributes.position;
  for(const range of g.userData.partRanges){
   if(!accept(range.kind))continue;
   for(let i=range.start;i<range.start+range.count;i+=3){
    yield [i,i+1,i+2].map(j=>{
     const k=g.index.getX(j);
     return [p.getX(k)/ft,-p.getZ(k)/ft,p.getY(k)/ft];
    });
   }
  }
 }
}

const bounds=points=>[0,1,2].map(k=>{
 const values=points.map(p=>p[k]);
 return [Math.min(...values),Math.max(...values)];
});
const overlaps=(a,b)=>a.every(([lo,hi],k)=>hi>b[k][0]+1e-4&&lo<b[k][1]-1e-4);
const guard=kind=>kind==='porch-sides-frame'||kind==='porch-sides-lower';
const stairPart=kind=>kind?.startsWith('stair:');

function deckFloor(body,cast) {
 const deck=body.porches[0];
 const [a,b,c,d,e]=deck.polygon;
 const tread=deck.stairs[0].materials.tread;
 const [sx,sy]=deck.stairs[0].at;
 const step=cast(sx,sy+deck.stairs[0].tread_in/24,deck.floor+1,0,0,-1,h=>partAt(h)==='stair:tread');
 const stairSlot=step?.object.geometry.userData.slot;
 assert.equal(stairSlot?.id,tread.id);
 const wood=hit=>partAt(hit)==='porch-floor'
  &&hit.object.geometry.userData.slot.id===tread.id
  &&hit.object.geometry.userData.slot.accent===stairSlot.accent;
 const samples=[[(a[0]+b[0])/2,(b[1]+c[1])/2],[(d[0]+a[0])/2,(d[1]+e[1])/2]];
 for(const [x,y] of samples){
  const top=cast(x,y,30,0,0,-1);
  assert.ok(top&&Math.abs(top.point.y/ft-body.base-8.9)<1e-4,'deck or bridge floor height');
  assert.ok(wood(top),'deck or bridge finish '+JSON.stringify(top.object.geometry.userData.slot));
 }
 for(const index of [0,1,2,4,5]){
  const a=deck.polygon[index],b=deck.polygon[(index+1)%deck.polygon.length];
  const length=Math.hypot(b[0]-a[0],b[1]-a[1]);
  const dx=(b[1]-a[1])/length,dy=(a[0]-b[0])/length;
  const x=(a[0]+b[0])/2,y=(a[1]+b[1])/2;
  const top=cast(x-dx*.02,y-dy*.02,deck.floor+.1,0,0,-1,h=>partAt(h)==='porch-floor');
  assert.ok(wood(top)&&Math.abs(top.point.y/ft-body.base-8.9)<1e-4,'deck top at edge '+index);
  for(const height of [8.85,8.73]){
   const edge=cast(x+dx*.3,y+dy*.3,height,-dx,-dy,0,h=>partAt(h)==='porch-floor');
   assert.ok(wood(edge)&&Math.abs(edge.distance/ft-.3)<1e-4,'deck edge finish on edge '+index);
  }
 }
}

function deckGuards(body,cast) {
 const deck=body.porches[0];
 // Edges 0, 1, 2 and 5 are exposed. Edge 3 abuts the house and 4 is
 // the stair entry; hard-code their roles so deleting a guard cannot exempt it.
 for(const index of [0,1,2,5]){
  const a=deck.polygon[index],b=deck.polygon[(index+1)%deck.polygon.length];
  const length=Math.hypot(b[0]-a[0],b[1]-a[1]);
  const dx=(b[1]-a[1])/length,dy=(a[0]-b[0])/length;
  for(const f of [.4/length,.2,.4,.6,.8,1-.4/length]){
   const x=a[0]+f*(b[0]-a[0]),y=a[1]+f*(b[1]-a[1]);
   const hits=(z,kind)=>cast(x+dx*.5,y+dy*.5,deck.floor+z,-dx,-dy,0,
    h=>h.distance/ft<.8&&partAt(h)===kind);
   assert.ok([2.85,2.95,3,3.05].some(z=>hits(z,'porch-sides-frame')),
    'missing deck guard on edge '+index+' at '+f);
   // A central cable sits halfway between the deck and the bottom of the 3.5 in rail.
   assert.ok(hits((3-3.5/12)/2,'porch-sides-lower'),'missing deck infill on edge '+index+' at '+f);
  }
 }
}

function stairLandings(body,cast) {
 const deck=body.porches[0],stair=deck.stairs[0];
 const [x,y]=stair.at;
 const rise=deck.floor/Math.ceil(deck.floor/(stair.riser_in/12));
 const tread=stair.tread_in/12;
 const run=(Math.ceil(deck.floor/(stair.riser_in/12))-1)*tread;
 for(const fraction of [-.499,-.25,0,.25,.499]){
  const across=x+stair.width_ft*fraction;
  for(const [station,height] of [[y-run+tread/2,rise],[y+tread/2,deck.floor]]){
   const hit=cast(across,station,height+1,0,0,-1,h=>partAt(h)==='stair:tread');
   assert.ok(hit&&Math.abs(hit.point.y/ft-body.base-height)<.1,
    'stair tread at '+station+' across '+fraction+' should be '+height);
  }
  const bridge=cast(across,y+tread/2,deck.floor+1,0,0,-1,h=>partAt(h)==='porch-floor');
  assert.ok(bridge&&Math.abs(bridge.point.y/ft-body.base-deck.floor)<.1,'bridge meets the top tread');
 }
}

function stairOpeningClearance(body,source) {
 const stairBounds=bounds([...bakedTriangles(source,stairPart)].flat());
 stairBounds[2][0]=body.base;
 const openingParts=new Set(['casing','window_frame','pane','glass','door','door_frame','slider']);
 const deck=body.porches[0];
 const [a,b]=[deck.polygon[3],deck.polygon[4]];
 const bridgeBounds=[[a[0],deck.polygon[5][0]],[b[1],a[1]],
  [body.base+deck.floor-.5,body.base+deck.floor]];
 const railBounds=[...bakedTriangles(source,guard)].map(bounds);
 const collisions=[...bakedTriangles(source,kind=>openingParts.has(kind))]
  .map(bounds).filter(box=>[stairBounds,bridgeBounds,...railBounds].some(volume=>overlaps(box,volume)));
 assert.equal(collisions.length,0,'opening geometry in the stair or bridge volume');
}

for(const template of input.templates){
 const id=template.id;
 for(const fit of [0,-1,-.5,-.15,1]){
  const plan=T.stretchPlan(template.plan,template.elastic,[0,fit*T.axisLimit(template,'y')*template.depth_ft]);
  for(const path of template.accent_finishes||[]){
   path.reduce((record,key)=>record[key],plan).accent=true;
  }
  const body=plan.buildings[0];
  const bake=await bakeType({...plan,neighbourhoodType:{id,own:true}},input.kit,'high');
  const source=bake.source,material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
  const meshesFor=source=>Object.values(source).map(g=>new THREE.Mesh(g,material));
  const caster=meshes=>(x,y,z,dx,dy,dz,accept=()=>true)=>new THREE.Raycaster(
    new THREE.Vector3(x*ft,(z+body.base)*ft,-y*ft),
    new THREE.Vector3(dx,dz,-dy).normalize()
   ).intersectObjects(meshes,false).find(accept);
  const meshes=meshesFor(source),cast=caster(meshes);
  console.log(id,fit,'triangles',meshes.reduce((n,m)=>n+m.geometry.index.count/3,0),'draws',meshes.length);
  try{
   await test(id+' '+fit+' exterior finishes and casings',()=>exteriorFinishes(body,cast,id==='mid_century_a'));
   if(fit===-.5||fit===-.15)continue;
   if(id==='mid_century_b'){
    await test(id+' '+fit+' deck and bridge wood floor',()=>deckFloor(body,cast));
    await test(id+' '+fit+' deck guards',()=>deckGuards(body,cast));
    await test(id+' '+fit+' stair landings',()=>stairLandings(body,cast));
    await test(id+' '+fit+' cedar deck and stair slot',()=>{
     const deck=body.porches[0],stair=deck.stairs[0];
     const [a,b,c,d,e]=deck.polygon;
     const [x,y]=stair.at;
     const steps=Math.ceil(deck.floor/(stair.riser_in/12));
     const run=(steps-1)*stair.tread_in/12;
     const rise=deck.floor/steps;
     const samples=[
      ['porch-floor',cast((a[0]+b[0])/2,(b[1]+c[1])/2,30,0,0,-1)],
      ['porch-floor',cast((d[0]+a[0])/2,(d[1]+e[1])/2,30,0,0,-1)],
      ['stair:tread',cast(x,y-run+stair.tread_in/24,rise+.1,0,0,-1)],
      ['stair:riser',cast(x,y-run-.5,rise/2,0,1,0)],
     ];
     const slots=samples.map(([kind,hit])=>{
      assert.equal(partAt(hit),kind);
      return hit.object.geometry.userData.slot;
     });
     for(const slot of slots){
      assert.equal(slot.id,'lap_siding_cedar');
      assert.equal(slot.accent,'#bea17e');
      assert.equal(slot,slots[0]);
     }
     assert.ok(meshes.length<=15,'cedar parts share one draw');
     const [key]=Object.entries(bake.slots).find(([,slot])=>
      slot.id===slots[0].id&&slot.accent===slots[0].accent);
     const material=new THREE.MeshStandardMaterial();
     const palette=input.midCenturyPalette;
     const batches=createTypeBatches({
      assign:{lot:{type:id,position:[0,0],rotation:0,scale:[1,1],mirror:false,palette}},
      records:[{id:'lot',outline:[[0,0],[1,0],[1,1],[0,1]]}],
      height:()=>0,materialFor:()=>({material,colour:'#ffffff'}),
     });
     try{
      batches.add({id,accentJitter:palette.jitter},
       {source:{[key]:source[key]},slots:{[key]:bake.slots[key]},dispose(){}});
      const [batch]=batches.meshes;
      const [{id:instance}]=batch.userData.instances;
      const tint=batch.getColorAt(instance,new THREE.Color()).toArray();
      const linearByte=b=>new THREE.Color().setRGB(b/255,b/255,b/255,THREE.SRGBColorSpace).r;
      tint.forEach((value,i)=>{
       const byte=[190,161,126][i];
       assert.ok(value>=linearByte(Math.round(byte*(1-palette.jitter)))-1e-6
        &&value<=linearByte(Math.round(byte*(1+palette.jitter)))+1e-6,
        'cedar channel '+i+' is within lot jitter');
      });
     }finally{
      batches.dispose();
      material.dispose();
     }
    });
    await test(id+' '+fit+' stair opening clearance',()=>stairOpeningClearance(body,source));
    await test(id+' '+fit+' stair-facing storage and open ground',()=>{
     const storage=body.levels.find(l=>l.id==='storage');
     assert.equal(storage.elevation,0);
     const main=body.walls.find(w=>w.id==='main-w1');
     const storageWall=body.walls.find(w=>w.id==='storage-w3');
     const deck=body.porches[0], [x,y]=deck.stairs[0].at;
     assert.ok(main.from[0]<x&&x<storageWall.from[0]);
     assert.ok(y>storageWall.to[1]&&y<storageWall.from[1]);
     for(const f of [.15,.4,.7,.9]){
      const station=main.from[1]+(y-main.from[1])*f;
      const ground=cast(x,station,.4,0,0,-1,h=>!stairPart(partAt(h)));
      const cover=cast(x,station,.4,0,0,1,h=>!stairPart(partAt(h)));
      assert.ok(!ground,'passage floor or slab');
      assert.ok(!cover||cover.point.y/ft-body.base>deck.floor,'passage ceiling or deck extension');
     }
    });
    await test(id+' '+fit+' missing guard control',()=>{
     const withoutFront=(x,y,z,dx,dy,dz,accept)=>cast(x,y,z,dx,dy,dz,
      h=>accept(h)&&Math.abs(-h.point.z/ft-body.porches[0].polygon[0][1])>.3);
     assert.throws(()=>deckGuards(body,withoutFront),/missing deck guard on edge 0/);
     const withoutCables=(x,y,z,dx,dy,dz,accept)=>cast(x,y,z,dx,dy,dz,
      h=>accept(h)&&partAt(h)!=='porch-sides-lower');
     assert.throws(()=>deckGuards(body,withoutCables),/missing deck infill/);
     const [cornerX,cornerY]=body.porches[0].polygon[0];
     const withCornerGap=(x,y,z,dx,dy,dz,accept)=>cast(x,y,z,dx,dy,dz,
      h=>accept(h)&&Math.hypot(h.point.x/ft-cornerX,-h.point.z/ft-cornerY)>.6);
     assert.throws(()=>deckGuards(body,withCornerGap),/missing deck guard on edge 0/);
    });
    await test(id+' '+fit+' lifted stair control',()=>{
     const lifted=(x,y,z,dx,dy,dz,accept)=>{
      const original=cast(x,y,z-.4,dx,dy,dz,h=>partAt(h)==='stair:tread'&&accept(h));
      if(original)original.point.y+=.4*ft;
      return original;
     };
     assert.throws(()=>stairLandings(body,lifted),/stair tread/);
    });
    await test(id+' '+fit+' restored window control',async()=>{
     const retained=body.openings.find(o=>o.id==='main-w1-2-estimate');
     const withWindow=structuredClone(plan);
     withWindow.buildings[0].openings.push({...retained,id:'main-w1-1-estimate',at:6.805});
     const control=await bakeType({...withWindow,neighbourhoodType:{id,own:true}},input.kit,'high');
     try{
      assert.throws(()=>stairOpeningClearance(body,control.source),/opening geometry/);
     }finally{
      for(const g of Object.values(control.source))g.dispose();
     }
    });
   }
   await test(id+' '+fit+' flat roof clearance',()=>flatRoofClearance(source,body));
   await test(id+' '+fit+' derived opening heads',()=>{
    assert.deepEqual(body.openings.filter(o=>o.id.startsWith('derived-')&&o.head<6).map(o=>o.id),[]);
    if(id==='mid_century_b'){
     assert.ok(!body.openings.some(o=>o.wall==='storage-w3'),'storage return is blank');
     for(const wall of ['main-w1','main-w2']){
      const windows=body.openings.filter(o=>o.wall===wall&&o.kind==='window');
      assert.deepEqual(windows.map(o=>[o.width,o.sill,o.head]),
       Array.from({length:wall==='main-w1'?1:2},()=>[3.5,2.9,6.7]));
      if(wall==='main-w1')assert.equal(windows[0].id,'main-w1-2-estimate');
     }
    }
   });
   if(id==='mid_century_a'){
    if(fit===0)for(const wallId of courtWalls){
     await test(id+' flipped '+wallId+' control',async()=>{
      const wall=body.walls.find(w=>w.id===wallId);
      const length=wallLength(wall);
      const out=[(wall.to[1]-wall.from[1])/length,(wall.from[0]-wall.to[0])/length];
      const changed=structuredClone(plan);
      const {outline}=changed.buildings[0].levels.find(l=>l.id===wall.level);
      const start=outline.findIndex((p,i)=>p.every((v,k)=>v===wall.from[k])
       &&outline[(i+1)%outline.length].every((v,k)=>v===wall.to[k]));
      assert.ok(start>=0,'court wall lies on the authored outline');
      outline.splice(start+1,0,...[wall.from,wall.to].map(p=>p.map((v,k)=>v+out[k]*.4)));
      const control=await bakeType({...changed,neighbourhoodType:{id,own:true}},input.kit,'high');
      try{
       assert.throws(()=>exteriorFinishes(body,caster(meshesFor(control.source)),true),new RegExp(wallId+' '));
      }finally{
       for(const g of Object.values(control.source))g.dispose();
      }
     });
    }
    await test(id+' '+fit+' wing joins',()=>eichlerJoins(body,cast));
    await test(id+' '+fit+' grey clerestory',()=>{
     const opening=body.openings.find(o=>o.id==='clerestory');
     const wall=body.walls.find(w=>w.id===opening.wall);
     const h=cast(wall.from[0]+opening.at,wall.from[1]-2,opening.head+.18,0,1,0);
     assert.equal(partAt(h),'casing');
     assert.equal(h.object.geometry.userData.slot.accent,'#64686b');
     assert.ok(Object.values(source).some(g=>g.userData.slot.accent==='#64686b'
      &&g.userData.partRanges.some(r=>r.kind==='window_frame')),'grey window frame survives the bake');
    });
   }
   if(id==='mid_century_b')await test(id+' '+fit+' white deck rim',()=>deckRim(body,cast));
  }finally{
   material.dispose();
   for(const mesh of meshes)mesh.geometry.dispose();
  }
 }
}
console.log(passed+' passed, '+failed+' failed');
process.exitCode=failed?1:0;
"""


if __name__ == '__main__':
    directory = ROOT / 'static/twin/neighbourhood/templates'
    templates = [json.loads((directory / f'mid_century_{letter}.json').read_text(encoding='utf-8'))
                 for letter in 'ab']
    mid_century = json.loads((directory.parent / 'kits/mid_century.json').read_text(encoding='utf-8'))
    code, output = run_node(DRIVER, dict(root=ROOT.as_posix(), templates=templates, kit=template_kit(),
                                         midCenturyPalette=mid_century['palette']))
    print(output)
    raise SystemExit(code if code is not None else 1)
