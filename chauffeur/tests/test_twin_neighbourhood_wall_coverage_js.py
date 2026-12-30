"""Probe baked street walls across traced templates and procedural demo houses."""
import argparse
import os
import sys
import tempfile
from unittest.mock import patch

from twin_neighbourhood_template_gate import (
    DRIVER_SETUP, HORIZONTAL_RAYS, LOWER_ROOF_SIDE, ROOT, run_wall_shards, template_kit,
)

sys.path.insert(0, str(ROOT))
from tools.demo_seed import demo_plan, neighbourhood_demo

DRIVER = DRIVER_SETUP + HORIZONTAL_RAYS + LOWER_ROOF_SIDE + r"""
const {houseTypes,housePosition,typePlan}=await import(file('static/twin/neighbourhood/types.js'));
const {loadKits}=await import(file('static/twin/neighbourhood/kits.js'));
const {houseFromKit,kitColours}=await import(file('static/twin/neighbourhood/kit.js'));
const {houseParts}=await import(file('static/twin/neighbourhood/houses.js'));
const {NEAR_FT,NEAR_MAX}=await import(file('static/twin/neighbourhood/view.js'));
const {defaultStage}=await import(file('static/twin/stage_settings.js'));
const {yardRect,lotRect,distanceFromLot}=await import(file('static/twin/yard_bounds.js'));
const {wallFloorProfile,openingFloor}=await import(file('static/twin/twin_floors.js'));
const {isSupported}=await import(file('static/twin/roof_supports.js'));
const {ROOF_THICKNESS}=await import(file('static/twin/trim_dims.js'));
// At a wall inside the storey outline the lower roof identifies the
// exposed face even when the rooms join on either side.
function exposedWallSide(body, w, level, lower, sides) {
 const inside=sides.map(p=>contains(level.outline,p));
 if(inside.every(Boolean)) {
  const roofSide=lowerRoofSide(lower,sides);
  if(roofSide!==null)return roofSide;
  // A full foundation outline can include an attached wing. At their join
  // both roofs end at the wall, and the roof on the other level is outside.
  const wingSide=lowerRoofSide(lower.filter(roof=>roof.level!==level.id),sides);
  if(wingSide!==null)return wingSide;
  const rooms=sides.map(p=>body.rooms.some(r=>r.level===w.level&&contains(r.polygon,p)));
  if(rooms[0]!==rooms[1])return rooms[0]?1:0;
  return null;
 }
 return inside[0]?1:0;
}

function exposedWallCoverage(body, w, level, roofs, meshes, ft, floor, openings) {
 const length=wallLength(w);
 const [dx,dy]=w.to.map((v,i)=>(v-w.from[i])/length);
 const right=[dy,-dx];
 const midpoint=w.from.map((v,i)=>(v+w.to[i])/2);
 const authoredSide=contains(level.outline,midpoint.map((v,i)=>v+.1*right[i]))?1:0;
 const half=w.footprint?w.thickness/2:0,base=body.base||0;
 const plate=level.elevation+(w.height??level.ceiling);
 const lowerRoofs=roofs.filter(s=>s.plate<plate-.08);
 let rays=0;
 const misses=[];
 for(const along of bandSamples(.1,length-.1)) {
  const sides=[1,-1].map(sign=>w.from.map((v,i)=>v+[dx,dy][i]*along+right[i]*sign*(half+.03)));
  const side=exposedWallSide(body,w,level,lowerRoofs,sides);
  if(side===null)continue;
  const normal=right.map(v=>side?-v:v);
  const outward=new THREE.Vector3(normal[0],0,-normal[1]);
  const point=offset=>w.from.map((v,i)=>v+[dx,dy][i]*along+normal[i]*offset);
  const inside=point(-w.thickness/2-.03),outside=sides[side];
  const lower=lowerRoofs.flatMap(s=>{
   if(!inRoofRect(s,outside))return [];
   const height=R.sectionHeight(s,...outside);
   return height===null?[]:[height];
  });
  if(!lower.length)continue;
  const face=point(Math.max(0,half-1e-5));
  const top=Math.min(plate,R.heightAt(roofs,...inside)??plate,R.heightAt(roofs,...face)??plate);
  const bottom=Math.max(...lower,level.elevation+floor.bottom(along));
  for(const z of bandSamples(bottom+.05,top-.05)) {
   if(openings.some(([a,b,lo,hi])=>along>a&&along<b&&z>=lo+level.elevation&&z<=hi+level.elevation))continue;
   const origin=new THREE.Vector3(outside[0]*ft,(z+base)*ft,-outside[1]*ft);
   const hits=new THREE.Raycaster(origin,outward.clone().negate(),0,.07*ft)
    .intersectObjects(meshes.at(origin.y),false);
   const hit=hits.some(h=>{
    const start=h.object.userData.faceStarts[h.faceIndex];
    return h.object.geometry.userData.partRanges.some(r=>start>=r.start&&start<r.start+r.count&&r.kind==='wall_skin');
   });
   rays++;
   // The bake groups wall bodies with siding, so a coincident wall-skin
   // hit can survive a reversed wall even though its finish faces inward.
   const wrongFace=side!==authoredSide&&sides.every(p=>contains(level.outline,p));
   if(!hit||wrongFace)misses.push({wall:w.id,along:+along.toFixed(3),z:+z.toFixed(3),...(!hit&&{noSkin:true}),
    ...(wrongFace&&{wrongFace})});
  }
 }
 return {rays,misses};
}

async function checkReversedExposedWall(plan, wall, level, roofs, ft, floor, openings, original) {
 const reversedPlan=structuredClone(plan),body=reversedPlan.buildings[0];
 const reversed=body.walls.find(w=>w.id===wall.id);
 [reversed.from,reversed.to]=[reversed.to,reversed.from];
 // Mitred corners run from-left, to-left, to-right, from-right.
 if(reversed.footprint){const [a,b,c,d]=reversed.footprint;reversed.footprint=[c,d,a,b];}
 const baked=await bakeType(reversedPlan,input.kit,'high');
 const material=new THREE.MeshBasicMaterial();
 const skins=Object.values(baked.source).filter(g=>['cladding','roof'].includes(g.userData.slot.slot));
 const meshes=horizontalRayMeshes(skins,material);
 try {
  const length=wallLength(wall);
  const apertures=openings.map(([lo,hi,sill,head])=>[length-hi,length-lo,sill,head]);
  const {rays,misses}=exposedWallCoverage(body,reversed,level,roofs,meshes,ft,
   {bottom:along=>floor.bottom(length-along)},apertures);
  console.log('EXPOSED_WALL_REVERSED '+JSON.stringify({template:body.id,wall:wall.id,
   originalRays:original.rays,rays,misses:misses.length,missedByRay:misses.filter(m=>m.noSkin).length}));
  assert.ok(original.rays>0&&original.misses.length===0,'authored wall must cover the exposed band');
  assert.ok(rays>0&&misses.length>0,'reversing the wall must register exposed-band misses');
  // C keeps a coincident skin at some stations; B must lose its skin outright.
  if(body.id==='split_level_b')assert.ok(misses.some(m=>m.noSkin),'a reversed wall must fail the ray test itself');
 }finally{meshes.dispose();baked.dispose();material.dispose();}
}
// Find closed ridge ends on this wall's storey in each roof's local frame.
// The authored section profile keeps the expected coverage independent of the bake.
function wallGables(body, w, normal) {
 const gables=[];
 for(const s of body.roof.sections) {
  // A walled dormer carries a roof group; procedural roof-only dormers do not.
  if(s.level!==w.level||s.porch||s.dormer_of&&!s.roof_group||isSupported(s))continue;
  const axis=s.ridge==='y'?1:0,across=1-axis;
  const from=roofPoint(s,w.from,true),to=roofPoint(s,w.to,true);
  const outer=roofPoint(s,w.from.map((v,i)=>v+normal[i]*(w.footprint?w.thickness/2:0)),true);
  if(Math.abs(from[axis]-to[axis])>1e-4)continue;
  const direction=(to[across]-from[across])/wallLength(w);
  const along=u=>(u-from[across])/direction;
  for(const side of [0,1]) {
   const key=`${'xy'[axis]}${side}`,end=s.rect[axis+2*side];
   if(!['gable','clip'].includes(R.endKind(s,key))||s.gable_ends?.[key]==='open')continue;
   if(Math.min(Math.abs(from[axis]-end),Math.abs(outer[axis]-end))>1e-4)continue;
   const span=[along(s.rect[across]),along(s.rect[across+2])].sort((a,b)=>a-b);
   if(span[1]<=0||span[0]>=wallLength(w))continue;
   const openings=body.openings.filter(o=>o.section===s.id&&o.gable===(side?'rear':'front')).map(o=>{
    const centre=along(o['xy'[across]]);
    return [centre-o.width/2,centre+o.width/2,s.plate+o.sill,s.plate+o.head];
   });
   const roofEdge=R.roofBounds({...s,roof_frame:null})[axis+2*side];
   gables.push({section:s,axis,end,span,openings,rakeDistance:Math.abs(from[axis]-roofEdge)});
  }
 }
 return gables;
}

// Midpoints less than one foot apart in each direction catch a one-foot strip.
function bandSamples(lo,hi) {
 const count=Math.ceil((hi-lo)/.65);
 return Array.from({length:Math.max(0,count)},(_,i)=>lo+(hi-lo)*(i+.41)/count);
}

// The rim continues the exposed finish and batten rhythm of the wall above.
function rimCoverage(body, meshes, roofMeshes, ft) {
 const misses=[];
 let rays=0;
 const part=h=>{
  const start=h.object.userData.faceStarts[h.faceIndex];
  return h.object.geometry.userData.partRanges.find(r=>start>=r.start&&start<r.start+r.count)?.kind;
 };
 for(const wall of body.walls.filter(w=>w.exterior&&w.footprint)) {
  const level=body.levels.find(l=>l.id===wall.level);
  if(!body.levels.some(l=>l.elevation<level.elevation))continue;
  const length=wallLength(wall),[dx,dy]=wall.to.map((v,i)=>(v-wall.from[i])/length);
  const midpoint=wall.from.map((v,i)=>(v+wall.to[i])/2);
  const sign=contains(level.outline,[midpoint[0]+dy*.1,midpoint[1]-dx*.1])?-1:1;
  const outward=new THREE.Vector3(sign*dy,0,sign*dx);
  // A mitred return can cross the ray at the same distance as the facade.
  const onFace=h=>h.face.normal.dot(outward)>.999&&Math.abs(h.distance/ft-.4)<.005;
  for(let station=.5;station<length;station+=1) {
   const [x,y]=wall.from.map((v,i)=>v+[dx,dy][i]*station);
   const hitAt=z=>{
    const start=wall.thickness/2+.4;
    const origin=new THREE.Vector3(x*ft,(z+(body.base||0))*ft,-y*ft).addScaledVector(outward,start*ft);
    return new THREE.Raycaster(origin,outward.clone().negate(),0,(start+.001)*ft)
     .intersectObjects(meshes.at(origin.y),false);
   };
   const upper=hitAt(level.elevation+.07);
   const upperSkin=upper.find(h=>part(h)==='wall_skin'&&onFace(h));
   const hasBatten=(hits,skin)=>hits.some(h=>part(h)==='batten'&&h.face.normal.dot(outward)>.999&&
    skin.distance-h.distance>.02*ft&&skin.distance-h.distance<.1*ft);
   for(const inset of [.13,.4,.67,.87,1.08,1.28,1.48,1.68,1.88]) {
    const z=level.elevation-inset,hits=hitAt(z);
    const rim=hits.find(h=>part(h)==='storey_rim'&&onFace(h));
    if(!rim||hits[0].object.geometry.userData.slot.slot==='roof')continue;
    if(inset>.8) {
     // A side roof can be parallel to the horizontal ray yet entirely
     // cover the panel below the shingles at the wall line.
     const origin=rim.point.clone().addScaledVector(outward,.001*ft);
     origin.y=(level.elevation+(body.base||0)+.01)*ft;
     if(new THREE.Raycaster(origin,new THREE.Vector3(0,-1,0),0,(inset+.01)*ft)
      .intersectObjects(roofMeshes,false).length)continue;
    }
    const skin=hits.find(h=>part(h)==='wall_skin'&&onFace(h));
    const rimSlot=rim.object.geometry.userData.slot;
    const overlap=!!skin&&rimSlot.id==='board_and_batten';
    // An opening or a roof can hide the skin that the rim would continue.
    const upperSlot=upperSkin&&upper[0].object.geometry.userData.slot.slot!=='roof'
     ?upperSkin.object.geometry.userData.slot:null;
    if(upperSlot)rays++;
    const wrongSlot=!!upperSlot&&(rimSlot.slot!==upperSlot.slot||rimSlot.id!==upperSlot.id);
    const rimBatten=hasBatten(hits,rim);
    const upperBatten=upperSlot&&hasBatten(upper,upperSkin);
    const strayBatten=!!upperSlot&&rimBatten&&!upperBatten;
    const missingBatten=!!upperBatten&&!rimBatten;
    if(overlap||wrongSlot||strayBatten||missingBatten)
     misses.push({wall:wall.id,point:[x,y,z].map(v=>+v.toFixed(3)),overlap,
      rimSlot:rimSlot.id,upperSlot:upperSlot?.id,wrongSlot,strayBatten,missingBatten});
   }
  }
 }
 return {rays,misses};
}

// A roof-following skirt below the slab is an exterior face. In particular,
// a strip end that turns into the slab at a garage corner can make a flap.
function rimReturnsBelowSlab(body, skins, ft, includeSplitFinishes) {
 const levels=body.levels.map(l=>l.elevation).sort((a,b)=>a-b);
 const walls=body.walls.filter(w=>w.exterior&&w.footprint).map(w=>{
  const length=wallLength(w),[dx,dy]=w.to.map((v,i)=>(v-w.from[i])/length);
  const level=body.levels.find(l=>l.id===w.level);
  const midpoint=w.from.map((v,i)=>(v+w.to[i])/2);
  const sign=contains(level.outline,[midpoint[0]+dy*.1,midpoint[1]-dx*.1])?-1:1;
  const along=([x,y])=>(x-w.from[0])*dx+(y-w.from[1])*dy;
  const distance=([x,y])=>sign*((x-w.from[0])*dy-(y-w.from[1])*dx)-w.thickness/2;
  const edge=w.footprint.filter(p=>Math.abs(distance(p))<1e-5).map(along);
  return {elevation:level.elevation,distance,along,lo:Math.min(...edge),hi:Math.max(...edge)};
 });
 const misses=[];
 let faces=0;
 for(const geometry of skins) {
  if(!includeSplitFinishes&&geometry.userData.slot.id!=='board_and_batten')continue;
  const {index,attributes:{position,normal}}=geometry;
  for(const {kind,start,count} of geometry.userData.partRanges)if(kind==='storey_rim') {
   for(let i=start;i<start+count;i+=3) {
    const vertices=[0,1,2].map(k=>index.getX(i+k));
    if(Math.abs(normal.getY(vertices[0]))>.001)continue;
    const points=vertices.map(v=>[position.getX(v)/ft,-position.getZ(v)/ft,position.getY(v)/ft-(body.base||0)]);
    const highest=Math.max(...points.map(p=>p[2])),lowest=Math.min(...points.map(p=>p[2]));
    const level=levels.find(z=>z>=highest-.01);
    if(lowest>=level-.805)continue;
    faces++;
    if(!walls.some(w=>w.elevation===level&&points.every(p=>Math.abs(w.distance(p))<.005&&
     w.along(p)>=w.lo-.005&&w.along(p)<=w.hi+.005)))
     misses.push(points.map(p=>p.map(v=>+v.toFixed(3))));
   }
  }
 }
 return {faces,misses};
}

// The floor plan marks a partition shared with an attached wing as interior.
// Its rake can still face outdoors above the wing's roof. Probe that exposed
// band at the roof end, independently of the wall's exterior classification.
function sharedRakeCoverage(body, meshes, ft) {
 const misses=[];
 let rays=0;
 const roofs=body.roof.sections.filter(s=>!s.porch&&!s.dormer_of&&!isSupported(s));
 for(const section of roofs) {
  const axis=section.ridge==='y'?1:0, along=1-axis;
  for(const side of [0,1]) {
   const key='xy'[axis]+side,sign=side?1:-1,end=section.rect[axis+2*side];
   if(!['gable','clip'].includes(R.endKind(section,key))||section.gable_ends?.[key]==='open')continue;
   for(const wall of body.walls.filter(w=>w.level===section.level&&!w.exterior&&w.kind!=='separator'&&w.state!=='ghost')) {
    const a=roofPoint(section,wall.from,true),b=roofPoint(section,wall.to,true);
    if(Math.max(Math.abs(a[axis]-end),Math.abs(b[axis]-end))>.001)continue;
    const lo=Math.max(section.rect[along],Math.min(a[along],b[along]));
    const hi=Math.min(section.rect[along+2],Math.max(a[along],b[along]));
    const at=(u,offset=0)=>roofPoint(section,axis?[u,end+sign*offset]:[end+sign*offset,u]);
    const start=Math.abs(R.roofBounds({...section,roof_frame:null})[axis+2*side]-end)+.04;
    const [dx,dy]=at(0,1).map((v,i)=>v-at(0)[i]);
    const openings=body.openings.filter(o=>o.section===section.id&&o.gable===(side?'rear':'front'));
    for(const u of bandSamples(lo+.05,hi-.05)) {
     const point=at(u),top=R.sectionHeight(section,...point)-.27;
     const covers=roofs.filter(s=>s!==section&&s.level===section.level)
       .map(s=>R.sectionHeight(s,...at(u,.001))).filter(h=>h!==null);
     if(!covers.length)continue;
     const bottom=Math.max(section.plate,...covers)+.035;
     if(top<=bottom)continue;
     for(const z of bandSamples(bottom,top)) {
      if(openings.some(o=>Math.abs(o['xy'[along]]-u)<o.width/2+.05&&
       z>section.plate+o.sill-.05&&z<section.plate+o.head+.05))continue;
      const [x,y]=at(u,start),origin=new THREE.Vector3(x*ft,(z+(body.base||0))*ft,-y*ft);
      const hits=new THREE.Raycaster(origin,new THREE.Vector3(-dx,0,dy),0,(start+.02)*ft)
       .intersectObjects(meshes.at(origin.y),false);
      const hit=hits.find(h=>{
       const {slot,partRanges}=h.object.geometry.userData;
       const face=h.object.userData.faceStarts[h.faceIndex];
       return h.distance>=(start-wall.thickness/2-.07)*ft&&slot.slot==='cladding'&&
        partRanges.some(r=>r.kind==='wall_skin'&&face>=r.start&&face<r.start+r.count);
      });
      rays++;
      if(!hit||(/^lap_siding_/.test(body.materials?.siding?.id)&&hit.object.geometry.userData.slot.id!==body.materials.siding.id))
       misses.push({kind:'shared rake',section:section.id,wall:wall.id,point:[...point,z].map(v=>+v.toFixed(3)),
        material:hit?.object.geometry.userData.slot.id});
     }
    }
   }
  }
 }
 return {rays,misses};
}

// Lap faces share a world-height origin and map one UV unit per foot.
// Recover the gradients from the triangle as the normal-map shader does.
function lapUvProblems(skins, ft) {
 const problems=[], counts={wall_skin:0,storey_rim:0};
 for(const geometry of skins) {
  const {slot,partRanges}=geometry.userData;
  if(!/^lap_siding_/.test(slot.id))continue;
  const {position,uv}=geometry.attributes, index=geometry.index;
  for(const {kind,start,count} of partRanges) {
   if(!(kind in counts))continue;
   for(let i=start;i<start+count;i+=3) {
    const [a,b,c]=[0,1,2].map(j=>index.getX(i+j));
    const p=j=>new THREE.Vector3().fromBufferAttribute(position,j).divideScalar(ft);
    const origin=p(a), e=p(b).sub(origin), f=p(c).sub(origin);
    const cross=e.clone().cross(f);
    // A sub-millimetre clipping shard does not give a stable derivative
    // after the positions and UVs have both been rounded to Float32.
    if(cross.length()<.002*Math.max(e.length(),f.length())||Math.abs(cross.clone().normalize().y)>1e-4)continue;
    const along=new THREE.Vector3(cross.z,0,-cross.x).normalize();
    const eRun=e.dot(along), fRun=f.dot(along), det=eRun*f.y-fRun*e.y;
    const gradient=get=>{
     const de=get.call(uv,b)-get.call(uv,a), df=get.call(uv,c)-get.call(uv,a);
     return [(de*f.y-df*e.y)/det,(eRun*df-fRun*de)/det];
    };
    const [uRun,uUp]=gradient(uv.getX), [vRun,vUp]=gradient(uv.getY);
    const phaseError=Math.max(...[a,b,c].map(j=>Math.abs(uv.getY(j)-position.getY(j)/ft)));
    counts[kind]++;
    if(phaseError>.005||Math.max(Math.abs(Math.abs(uRun)-1),Math.abs(uUp),Math.abs(vRun),Math.abs(vUp-1))>.008)
     problems.push({kind,point:origin.toArray().map(v=>+v.toFixed(3)),
      gradient:[uRun,uUp,vRun,vUp].map(v=>+v.toFixed(3)),phaseError});
   }
  }
 }
 return {problems,counts};
}

// Probe height differences at the edge of a shed where its overhang meets
// a lower roof on the same level. Cast back across the joint from the low side.
function shedRoofJoints(body, meshes, roofMeshes, ft) {
 const misses=[];
 let rays=0;
 const porches=body.roof.sections.filter(s=>s.porch&&s.kind==='gable'&&!s.roof_frame&&!isSupported(s));
 const base=body.base||0;
 for(const upper of body.roof.sections.filter(s=>s.kind==='shed'&&!s.roof_frame&&!isSupported(s))) {
  const axis=upper.low_side[0]==='x'?1:0, along=1-axis;
  const edge=R.roofBounds(upper);
  for(const lower of body.roof.sections.filter(s=>s!==upper&&s.level===upper.level&&!s.porch&&!isSupported(s))) {
   for(const sign of [-1,1]) {
    const point=(u,depth=0)=>axis===0?[edge[sign>0?2:0]+depth*sign,u]:[u,edge[sign>0?3:1]+depth*sign];
    for(const u of bandSamples(edge[along],edge[along+2])) {
     const [x,y]=point(u), high=R.sectionHeight(upper,...point(u,-.001));
     const low=R.sectionHeight(lower,...point(u,.04));
     if(high===null||low===null||high-low<.36||high-low>1)continue;
     // The two planes behind a cross gable can meet below its roof. Verify
     // the higher skin actually spans the seam before expecting an outside wall.
     const covered=porches.some(porch=>porch.level===upper.level&&porch!==lower&&[-.06,.06].every(offset=>{
      const [x,y]=point(u,offset),h=R.sectionHeight(porch,x,y);
      if(h===null||h-ROOF_THICKNESS<high+.02)return false;
      const origin=new THREE.Vector3(x*ft,(h+base+.04)*ft,-y*ft);
      const [hit]=new THREE.Raycaster(origin,new THREE.Vector3(0,-1,0),0,.08*ft).intersectObjects(roofMeshes,false);
      return hit&&Math.abs(hit.point.y/ft-base-h)<.012;
     }));
     // Two retained roof faces can meet at this height even when the
     // lower section in the plan is far below the joint. Verify the skin
     // at the seam itself as well as on both sides.
     const continued=[-.06,0,.06].every(offset=>{
      const [x,y]=point(u,offset);
      const origin=new THREE.Vector3(x*ft,(high+base+.012)*ft,-y*ft);
      return new THREE.Raycaster(origin,new THREE.Vector3(0,-1,0),0,.024*ft)
       .intersectObjects(roofMeshes,false).length>0;
     });
     // Every candidate station on the current fits is covered, so the
     // pinned side-ray count is zero. The masked suburban_1990s_b case
     // exercises the check.
     if(covered||continued)continue;
     const [ox,oy]=point(u,.04), z=(high+low)/2;
     const origin=new THREE.Vector3(ox*ft,(z+base)*ft,-oy*ft);
     const direction=new THREE.Vector3(axis===0?-sign:0,0,axis===1?sign:0);
     const hits=new THREE.Raycaster(origin,direction,0,.09*ft).intersectObjects(meshes.at(origin.y),false);
     rays++;
     if(!hits.length)misses.push({upper:upper.id,lower:lower.id,point:[x,y,z]});
    }
   }
  }
 }
 return {rays,misses};
}

async function streetWallRays(type, kitId, label, caseId) {
 const plan=typePlan(type),body=plan.buildings[0],ft=.3048;
 const baked=await bakeType(plan,input.kit,'high');
 const material=new THREE.MeshBasicMaterial(); // Match the street's front-face culling.
 const counts={wall:0,gable:0,fullStoreyGable:0,band:0,missedWall:0,missedGable:0,missedBand:0};
 const misses=[];
 const skins=Object.values(baked.source).filter(g=>['cladding','roof'].includes(g.userData.slot.slot));
 const meshes=horizontalRayMeshes(skins,material);
 const template=!!type.spec.template;
 const uvCheck=template?lapUvProblems(skins,ft):null;
 const roofMeshes=template?skins.filter(g=>g.userData.slot.slot==='roof').map(g=>new THREE.Mesh(g,material)):[];
 const roofJoints=template?shedRoofJoints(body,meshes,roofMeshes,ft):null;
 const sharedRakes=template?sharedRakeCoverage(body,meshes,ft):null;
 const boardSiding=template&&skins.some(g=>g.userData.slot.id==='board_and_batten');
 const rims=template?rimCoverage(body,meshes,roofMeshes,ft):null;
 // Keep checking the Craftsman B rear flap after its rim changes finish.
 const rimReturns=boardSiding?rimReturnsBelowSlab(body,skins,ft,type.spec.template==='craftsman_b'):null;
 if(sharedRakes)misses.push(...sharedRakes.misses);
 let cornerRays=0;
 let exposedRays=0;
 const exposedMisses=[];
 try {
  if(caseId==='suburban_1990s_b authored') {
   // Remove the cover from the baked roof rays, retaining the trimmed
   // wall mesh. Rebaking without the cover would restore the shed's siding.
   const cover=body.roof.sections.find(s=>s.id==='garage-wall-roof');
   const openRoof=roofMeshes.map(mesh=>{
    const open=new THREE.Mesh(mesh.geometry,mesh.material);
    open.raycast=(ray,hits)=>{
     const original=[];
     mesh.raycast(ray,original);
     hits.push(...original.filter(({point:p})=>Math.abs(p.y/ft-(body.base||0)-
      (R.sectionHeight(cover,p.x/ft,-p.z/ft)??Infinity))>.001));
    };
    return open;
   });
   const open=shedRoofJoints(body,meshes,openRoof,ft);
   assert.ok(open.misses.some(m=>m.upper==='lower-front'&&m.lower==='garage-roof'),
    'opening the cover must expose the missing shed step');
  }
  const bearingRoofs=body.roof.sections.filter(s=>!s.porch&&!isSupported(s)&&!s.dormer_of);
  const exposedRoofs=template?R.mitredSections(bearingRoofs):[];
  const reverseWall={'split_level_b authored':'garage-w1-1','split_level_c authored':'living-w9-2'}[caseId];
  const exterior=body.walls.filter(w=>w.exterior);
  for(const w of exterior) {
   const level=body.levels.find(l=>l.id===w.level),length=wallLength(w);
   assert.ok(length>0,w.id+' must retain a wall run');
   const [dx,dy]=w.to.map((v,i)=>(v-w.from[i])/length);
   const right=w.from.map((v,i)=>(v+w.to[i])/2+[dy,-dx][i]*.1);
   const sign=contains(level.outline,right)?-1:1;
   const normal=[sign*dy,-sign*dx],outward=new THREE.Vector3(normal[0],0,-normal[1]);
   const gables=wallGables(body,w,normal);
   const floor=wallFloorProfile(body,w);
   const profiled=['cape_cod_a','dutch_colonial_a','saltbox_a'].includes(type.spec.template);
   // These traces have full-height wall carriers cut by their bearing roof.
   // A walled dormer also has its own roof, distinct from its lower host.
   const wallRoofs=profiled
    ?body.roof.sections.filter(s=>s.level===level.id&&!s.porch&&!isSupported(s))
    :level.half?bearingRoofs:[];
   const openings=body.openings.filter(o=>o.wall===w.id).map(o=>{
    const {offset,step_down_ft}=openingFloor(body,w,o.at);
    return [o.at-o.width/2,o.at+o.width/2,o.sill+offset-step_down_ft,o.head+offset];
   });
   if(template) {
    const exposed=exposedWallCoverage(body,w,level,exposedRoofs,meshes,ft,floor,openings);
    exposedRays+=exposed.rays;
    exposedMisses.push(...exposed.misses);
    if(w.id===reverseWall)
     await checkReversedExposedWall(plan,w,level,exposedRoofs,ft,floor,openings,exposed);
   }
   const inset=Math.min(.1,length/10);
   const cutsFor=spans=>[...new Set([inset,length-inset,...spans.flat()])]
     .filter(u=>u>=inset&&u<=length-inset).sort((a,b)=>a-b);
   const cuts=cutsFor(openings.map(o=>o.slice(0,2)));
   let wallRays=0;
   const fractions=[.25,.5,.75];
   const samples=cuts=>cuts.slice(1).flatMap((end,i)=>[.19,.47,.81].map(f=>cuts[i]+f*(end-cuts[i])));
   const probe=(kind,along,x,y,z,section,rakeDistance=0)=>{
    const half=w.footprint?w.thickness/2:0;
    const start=Math.max(w.thickness/2+.5,rakeDistance+.02);
    const origin=new THREE.Vector3(x*ft,(z+(body.base||0))*ft,-y*ft).addScaledVector(outward,start*ft);
    const ray=new THREE.Raycaster(origin,outward.clone().negate(),0,(start+.02)*ft);
    const hits=ray.intersectObjects(meshes.at(origin.y),false);
    // The bake drops wall IDs. Stop just past the centreline to avoid
    // counting the inner face. Battens are decorative, so look through them.
    // At a gable, roof skin out to the authored rake or siding within two
    // inches of the outside face can seal the contact first.
    const part=h=>{
     const start=h.object.userData.faceStarts[h.faceIndex];
     return h.object.geometry.userData.partRanges.find(r=>start>=r.start&&start<r.start+r.count)?.kind;
    };
    let hit=kind==='band'?hits.find(h=>['wall_skin','storey_rim'].includes(part(h))):
     kind==='wall'?hits.find(h=>part(h)==='wall_skin'):hits.find(h=>
      (part(h)==='wall_skin'&&h.distance>=(start-half-.17)*ft)||h.object.geometry.userData.slot.slot==='roof');
    counts[kind]++;
    if(kind==='gable'&&!level.half)counts.fullStoreyGable++;
    if(hit)return;
    // A short facade ray can start inside a perpendicular wall's mitred
    // solid. Internal panel ends used to give that ray an accidental hit.
    // Retry only a failed wall probe, from beyond the enclosing solid, with
    // its original centreline endpoint and all other probes unchanged.
    if(kind==='wall'){
     const original=origin.clone();let distance=start;
     for(let attempt=0;attempt<body.walls.length;attempt++){
      const point=[origin.x/ft,-origin.z/ft];
      const enclosing=body.walls.find(v=>{
       if(v===w||!v.footprint||v.state==='ghost'||v.kind==='separator'||!contains(v.footprint,point))return false;
       const l=body.levels.find(l=>l.id===v.level),len=wallLength(v);if(!l||!len)return false;
       const along=((point[0]-v.from[0])*(v.to[0]-v.from[0])+(point[1]-v.from[1])*(v.to[1]-v.from[1]))/len;
       const floor=wallFloorProfile(body,v),bottom=l.elevation+floor.bottom(Math.max(0,Math.min(len,along)));
       const roof=R.heightAt(bearingRoofs,...point),top=Math.min(l.elevation+(v.height??l.ceiling),roof??Infinity);
       if(z<=bottom+.01||z>=top-.01)return false;
       return !body.openings.some(o=>{if(o.wall!==v.id||Math.abs(along-o.at)>=o.width/2)return false;
        const f=openingFloor(body,v,o.at);return z>=l.elevation+o.sill+f.offset-f.step_down_ft&&z<=l.elevation+o.head+f.offset;});
      });
      if(!enclosing)break;
      const extra=Math.max(...enclosing.footprint.map(p=>(p[0]-point[0])*normal[0]+(p[1]-point[1])*normal[1]))+.03;
      origin.addScaledVector(outward,extra*ft);distance+=extra;
     }
     if(distance>start){
      const retry=new THREE.Raycaster(origin,outward.clone().negate(),0,(distance+.02)*ft)
       .intersectObjects(meshes.at(origin.y),false);
      hit=retry.find(h=>part(h)==='wall_skin');
      console.log('ENCLOSED_WALL_PROBE '+JSON.stringify({caseId,wall:w.id,z,from:original.toArray().map(v=>v/ft),to:origin.toArray().map(v=>v/ft),hit:!!hit}));
      if(hit)return;
     }
    }
    counts['missed' +kind[0].toUpperCase()+kind.slice(1)]++;
    misses.push({wall:w.id,kind,section,along:+along.toFixed(3),point:[x,y,z].map(v=>+v.toFixed(3)),
      first:hits[0]&&[part(hits[0]),+(start-hits[0].distance/ft).toFixed(3)]});
   };
   // Sample away from exact panel seams, which often fall at the midpoint.
   for(const along of samples(cuts)) {
    const x=w.from[0]+dx*along,y=w.from[1]+dy*along;
    const bottom=floor.bottom(along);
    // A half storey follows its bearing roof; a porch roof must never
    // lower the expected wall height in this probe.
    const half=w.footprint?w.thickness/2:0;
    const roof=R.heightAt(wallRoofs,x+sign*dy*half,y-sign*dx*half);
    const top=Math.min(w.height??level.ceiling,roof===null?Infinity:roof-level.elevation);
    for(const z of fractions.map(f=>bottom+f*(top-bottom))) {
     if(openings.some(([a,b,lo,hi])=>along>a&&along<b&&z>=lo&&z<=hi))continue;
     wallRays++;
     probe('wall',along,x,y,z+level.elevation);
    }
   }
   assert.ok(wallRays,w.id+' must get wall rays');
   const upper=body.levels.filter(l=>l.elevation>level.elevation).sort((a,b)=>a.elevation-b.elevation);
   const lower=body.levels.filter(l=>l.elevation<level.elevation).sort((a,b)=>b.elevation-a.elevation);
   for(const along of bandSamples(inset,length-inset)) {
    const x=w.from[0]+dx*along,y=w.from[1]+dy*along;
    const point=offset=>[x+normal[0]*offset,y+normal[1]*offset];
    const half=w.footprint?w.thickness/2:0;
    const inside=point(-w.thickness-.03),outside=point(half+.03),face=point(half);
    const next=upper.find(l=>contains(l.outline,inside)&&!contains(l.outline,outside));
    const previous=lower.find(l=>contains(l.outline,inside));
    const roofCap=(lo,ceilingLevel)=>Math.max(lo,...body.roof.sections.flatMap(s=>{
     const host=body.levels.find(l=>l.id===s.level);
     if(s.dormer_of||!host||host.elevation>=ceilingLevel.elevation)return [];
     const height=R.sectionHeight(s,...face);
     return height===null?[]:[height];
    }));
    if(next) {
     // Where the upper volume continues this facade, the lower wall owns the
     // band up to the slab. An intervening roof may screen part of that run.
     const plate=level.elevation+(w.height??level.ceiling);
     for(const z of bandSamples(roofCap(plate,next),next.elevation))
      probe('band',along,x,y,z);
    }
    if(previous&&contains(previous.outline,outside)) {
     // A setback exposes the upper wall's base above the lower roof. Walk
     // outward to the authored lower facade to get its plate, including short
     // garage walls and raised wings that differ from the level ceiling.
     const facing=exterior.filter(v=>v.level===previous.id).flatMap(v=>{
      const a=v.from.map((n,i)=>n-[x,y][i]),b=v.to.map((n,i)=>n-[x,y][i]);
      const u=a[0]*dx+a[1]*dy,t=b[0]*dx+b[1]*dy;
      if(u*t>0||Math.abs(u-t)<1e-6)return [];
      const at=u/(u-t),depth=(a[0]+at*(b[0]-a[0]))*normal[0]+(a[1]+at*(b[1]-a[1]))*normal[1];
      return depth>half?[[depth,previous.elevation+(v.height??previous.ceiling)]]:[];
     }).sort((a,b)=>a[0]-b[0])[0];
     if(facing)for(const z of bandSamples(roofCap(facing[1],level),level.elevation))
      probe('band',along,x,y,z);
    }
   }
   if(template&&w.footprint&&lower.length)for(const [vertex,sign] of [[w.from,1],[w.to,-1]]) {
    const corner=exterior.find(v=>v!==w&&v.level===w.level&&[v.from,v.to].some(p=>
     Math.hypot(p[0]-vertex[0],p[1]-vertex[1])<1e-5)&&
     Math.abs((v.to[0]-v.from[0])*dy-(v.to[1]-v.from[1])*dx)>1e-5);
    if(!corner)continue;
    const half=w.thickness/2;
    const support=lower[0];
    const outer=w.footprint.filter(p=>Math.abs((p[0]-w.from[0])*normal[0]+(p[1]-w.from[1])*normal[1]-half)<1e-5)
     .sort((a,b)=>sign*((a[0]-b[0])*dx+(a[1]-b[1])*dy))[0];
    if(!outer)continue;
    for(const inset of [.05,.2]) {
     const [x,y]=outer.map((v,i)=>v+[dx,dy][i]*sign*inset);
     const inside=[x-normal[0]*(half+.02),y-normal[1]*(half+.02)];
     const covered=contains(support.outline,inside)||exterior.some(v=>v.level===support.id&&v.footprint&&contains(v.footprint,inside));
     const roof=Math.max(-Infinity,...body.roof.sections.flatMap(s=>{
      if(s.level!==support.id||s.dormer_of)return [];
      const h=R.sectionHeight(s,x,y);
      return h===null?[]:[h];
     }));
     const outside=[x+normal[0]*.03,y+normal[1]*.03];
     // A traced wall run can end inside a same-storey projection. That
     // end has no exterior rim to cover (the entry tower on 1990s D).
     if(contains(level.outline,outside))continue;
     const slab=level.elevation-.8;
     // A coplanar lower wall owns the span from its plate to the rim.
     // Use the mitred outer edge so a station past the centreline vertex
     // still checks the siding that should meet at the tip.
     const plates=exterior.filter(v=>v.level===support.id&&v.footprint).flatMap(v=>{
      const onFace=v.footprint.filter(p=>Math.abs((p[0]-x)*normal[0]+(p[1]-y)*normal[1])<1e-5);
      if(onFace.length!==2||Math.abs((v.to[0]-v.from[0])*dy-(v.to[1]-v.from[1])*dx)>1e-5)return [];
      const stations=onFace.map(p=>(p[0]-x)*dx+(p[1]-y)*dy);
      if(stations[0]*stations[1]>0)return [];
      return [support.elevation+(v.height??support.ceiling)];
     });
     const bottom=plates.length?Math.min(slab,...plates):
      contains(support.outline,outside)&&Number.isFinite(roof)?roof:slab;
     const lo=Math.max(bottom,roof);
     if(!covered||lo>=level.elevation-.02)continue;
     for(const z of [lo+.01,lo+.5*(level.elevation-lo),level.elevation-.01]) {
      const origin=new THREE.Vector3(x*ft,(z+(body.base||0))*ft,-y*ft).addScaledVector(outward,.45*ft);
      const hits=new THREE.Raycaster(origin,outward.clone().negate(),0,.48*ft).intersectObjects(meshes.at(origin.y),false);
      cornerRays++;
      if(!hits.length)misses.push({kind:'corner',wall:w.id,corner:corner.id,inset,point:[x,y,z]});
     }
    }
   }
   for(const {section,axis,end,span,openings:gableOpenings,rakeDistance} of gables) {
    const cuts=cutsFor([span,...openings.map(o=>o.slice(0,2)),...gableOpenings.map(o=>o.slice(0,2))]);
    for(const along of samples(cuts).filter(u=>span[0]<u&&u<span[1])) {
     const x=w.from[0]+dx*along,y=w.from[1]+dy*along;
     const roofLocal=roofPoint(section,[x,y],true);
     roofLocal[axis]=end;
     const point=roofPoint(section,roofLocal);
     const top=R.sectionHeight(section,...point);
     if(top===null||top-section.plate<.08)continue;
     // The back of an attached gable can be inside another roof volume.
     // Use the other section's footprint so a porch eave cannot mask a hole.
     const enclosing=bearingRoofs.filter(s=>s!==section).flatMap(s=>{
      const local=roofPoint(s,point,true);
      if(local.some((v,i)=>v<=s.rect[i]+1e-4||v>=s.rect[i+2]-1e-4))return [];
      return [[body.levels.find(l=>l.id===s.level)?.elevation??0,R.sectionHeight(s,...point)]];
     });
     for(const z of fractions.map(f=>section.plate+f*(top-section.plate))) {
      if(enclosing.some(([floor,roof])=>roof!==null&&z>=floor&&z<roof-.02))continue;
      if(openings.some(([a,b,lo,hi])=>along>a&&along<b&&z>=lo+level.elevation&&z<=hi+level.elevation)||
         gableOpenings.some(([a,b,lo,hi])=>along>a&&along<b&&z>=lo&&z<=hi))continue;
      probe('gable',along,x,y,z,section.id,rakeDistance);
     }
    }
   }
  }
 }finally{meshes.dispose();baked.dispose();material.dispose();}
 console.log('STREET_WALL_RAYS '+JSON.stringify({caseId,kitId,label,template:type.spec.template,...counts,cornerRays,
  lap:uvCheck?.counts,roofRays:roofJoints?.rays??0,sharedRakes:sharedRakes?.rays??0,
  rims:rims?.rays??0,rimDrops:rimReturns?.faces??0,exposedRays}));
 if(rims?.misses.length)console.log('RIM_MISSES '+JSON.stringify({caseId,count:rims.misses.length,
  examples:rims.misses.slice(0,8)}));
 if(rimReturns?.misses.length)console.log('RIM_RETURN_MISSES '+JSON.stringify({caseId,count:rimReturns.misses.length,
  examples:rimReturns.misses.slice(0,8)}));
 if(uvCheck?.problems.length)console.log('LAP_UV_MISSES '+JSON.stringify({caseId,count:uvCheck.problems.length,
  examples:uvCheck.problems.slice(0,4)}));
 if(roofJoints?.misses.length)console.log('ROOF_JOINT_MISSES '+JSON.stringify({caseId,misses:roofJoints.misses.slice(0,8)}));
 if(misses.length)console.log('STREET_WALL_MISSES '+JSON.stringify({caseId,misses:misses.slice(0,12)}));
 if(exposedMisses.length)console.log('EXPOSED_WALL_MISSES '+JSON.stringify({caseId,count:exposedMisses.length,
  walls:[...new Set(exposedMisses.map(m=>m.wall))],examples:exposedMisses.slice(0,6)}));
 assert.equal(exposedMisses.length,0,'exposed wall above a lower roof');
 assert.ok(counts.wall>0,label+' must get wall rays');
 assert.deepEqual([misses.length,uvCheck?.problems.length??0,roofJoints?.misses.length??0],[0,0,0],
  'outside wall, lap UV or roof joint checks failed');
 assert.equal(rims?.misses.length??0,0,'rim finish and battens must continue the wall above');
 assert.equal(rimReturns?.misses.length??0,0,'rim below the slab must follow an exterior wall plane');
}

const {kits,templates:kitTemplates,problems}=await loadKits(url=>JSON.parse(readFileSync(url,'utf8')));
assert.deepEqual(problems,[]);
const lot=lotRect(input.demoPlan),demoLot=[lot[0],-lot[3],lot[2],-lot[1]];
const stage=defaultStage(input.demoPlan,input.demo),centre=[stage.centre[0],-stage.centre[1]];
const rect=yardRect(input.demoPlan),demoRect=[rect[0],-rect[3],rect[2],-rect[1]];
const parts=houseParts(input.demo,()=>0,{rect:demoRect,lotRect:demoLot,centre,radiusFt:stage.radius,tier:'high'});
let shells=parts.next();while(!shells.done)shells=parts.next();
const records=shells.value.records,distance=r=>distanceFromLot(housePosition(r),demoLot,centre);
const demoTypes=(kit,templates=kitTemplates)=>houseTypes(records,{kits,templates,mix:[{kit,weight:1}],
 tier:'high',distance,seed:input.demo.seed??0,near:NEAR_MAX});
// Expected [authored templates, procedural demo types, fitted demo template types].
const expectedCoverage={
 ranch:[1,16,0],dutch_colonial:[1,15,0],craftsman:[4,14,1],suburban_garage:[3,13,3],
 raised_ranch:[2,16,0],split_level:[3,16,1],cape_cod:[1,16,1],colonial:[1,16,0],
 georgian_brick:[0,15,0],saltbox:[0,16,0],bungalow:[1,15,0],foursquare:[1,15,1],
 tudor_revival:[1,15,0],minimal_traditional:[0,15,0],mid_century:[2,16,2],
 contemporary_farmhouse:[3,15,0],farmhouse:[1,16,0],neo_traditional:[4,14,1],
 suburban_1990s:[5,15,1],spanish_revival:[0,16,0],prairie:[1,15,0],
 shingle_cottage:[1,16,1],modern_box:[2,15,0],pueblo:[0,15,0],transitional:[2,15,1],modern_prairie:[1,16,0],
};
// Keep a representative of each kit in the default sweep. Pin the seven
// porch regressions and the three procedural cases with repaired gables.
const regressionTypes={
 bungalow:'type:demo-neighbour-2',contemporary_farmhouse:'type:demo-neighbour-2',
 craftsman:'own:demo-neighbour-3',farmhouse:'type:demo-neighbour-20',
 foursquare:'own:demo-neighbour-4',prairie:'own:demo-neighbour-7',
 suburban_garage:'own:demo-neighbour-15',neo_traditional:'own:demo-neighbour-4',
 raised_ranch:'type:demo-neighbour-2',split_level:'type:demo-neighbour-2',
};
assert.deepEqual([...kits.keys()].sort(),Object.keys(expectedCoverage).sort(),'wall gate kit roster');
const cases=[];
const add=(type,kitId,label)=>cases.push({type,kitId,label,caseId:label});
const outline=[[-26,-18],[26,-18],[26,0],[0,0],[0,18],[-26,18]];
for(const [kitId,kit] of kits) {
 const templates=kitTemplates.get(kitId)||[],selected=demoTypes(kitId,new Map());
 // Exercise this kit's procedural geometry and only its own fitted plans;
 // cross-style borrowing and shrinking add no new wall geometry cases.
 const procedural=selected.types.filter(t=>!t.spec.template);
 const fittedSelection=demoTypes(kitId,new Map([[kitId,templates]]));
 const fitted=fittedSelection.types.filter(t=>t.spec.template&&!fittedSelection.assign[t.record.id]?.shrunk);
 // A previously fitted subject may now be represented by the same narrowed
 // plan. Retain enough of those subjects to preserve the main roster too.
 for(const type of fittedSelection.types.filter(t=>t.spec.template&&fittedSelection.assign[t.record.id]?.shrunk))
  if(fitted.length<expectedCoverage[kitId][2])fitted.push(type);
 const counts=[templates.length,procedural.length,fitted.length];
 assert.ok(counts.every((n,i)=>n>=expectedCoverage[kitId][i]),kitId+' retains every procedural/fitted case');
 console.log('WALL_COVERAGE '+JSON.stringify({kitId,counts}));
 const representative=regressionTypes[kitId]?procedural.find(t=>t.id===regressionTypes[kitId]):procedural[0];
 assert.ok(representative,kitId+' default procedural representative');
 const extraProcedural=[];
 if(kitId==='craftsman') {
  const id='demo-neighbour-5',fit=selected.assign[id],record=records.find(r=>r.id===id);
  assert.ok(fit&&record&&distance(record)<=NEAR_FT,'reported demo lot must get a street bake');
  assert.equal(fit.type,'own:demo-neighbour-5','reported demo lot assignment');
  const type=selected.types.find(t=>t.id===fit.type);
  assert.ok(type,'reported demo lot type must exist');
  assert.equal(type.spec.template,undefined,'reported demo lot uses the volume fallback');
  extraProcedural.push(type);
 }
 for(const template of templates) {
  const depth=T.axisLimit(template,'y')*template.depth_ft;
  for(const [fit,delta] of [['authored',[0,0]],['min depth',[0,-depth]],['max depth',[0,depth]]]) {
   const type={id:template.id,own:true,template,spec:{template:template.id,delta,
     colours:kitColours(kit,template.id),optional:template.optional.map(o=>o.id)}};
   const label=template.id+' '+fit;
   add(type,kitId,label);
  }
 }
 const fullTypes=[...procedural,...fitted];
 for(const type of input.full?fullTypes:[representative,...extraProcedural,...fitted]) {
  const label=type.spec.template?type.spec.template+' demo '+type.record.id+' delta '+JSON.stringify(type.spec.delta)
    :kitId+' '+type.id;
  add(type,kitId,label);
 }
 for(const seed of ['wall-0','wall-1','wall-2']) {
  const label=kitId+' L '+seed;
  const type={id:label,own:true,record:{outline,front:0},spec:houseFromKit(kit,outline,seed)};
  assert.equal(typePlan(type).buildings[0].levels[0].outline.length,6,label+' retained L outline');
  add(type,kitId,label);
 }
 const fullPorch=kit.features.porch.kind.find(([kind,weight])=>
  weight>0&&['full_width','wrap'].includes(kind));
 if(kit.features.porch.chance>0&&fullPorch) {
  const label=kitId+' L full front porch';
  const spec=houseFromKit(kit,outline,'wall-2');
  spec.porch={kind:fullPorch[0],depth_ft:8};
  const type={id:label,own:true,record:{outline,front:0},spec};
  const [front]=typePlan(type).buildings[0].porches;
  assert.ok(front&&Math.max(...front.polygon.map(p=>p[0]))-
   Math.min(...front.polygon.map(p=>p[0]))>=26,label+' porch spans the front volume');
  add(type,kitId,label);
 }
}

// The full roster restores seven procedural subjects previously displaced by
// fitted plans. Prairie adds 18 default subjects (8 new-kit and 10 traced)
// and 33 full subjects (23 new-kit and 10 traced): 237->255, 599->632.
// Saltbox adds its three fits to both: 258 and 635.
assert.equal(cases.length,input.full?635:258,'wall probe case count');
console.log('STREET_WALL_CASES '+JSON.stringify(cases.map(c=>c.caseId)));
for(const [i,{type,kitId,label,caseId}] of cases.entries()) {
 if(i%input.shards!==input.shard)continue;
 await test(label+' street wall skin',()=>streetWallRays(type,kitId,label,caseId));
}
console.log(`${passed} street wall checks passed; ${failed} failed`);
if(failed)process.exitCode=1;
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--full', action='store_true', help='probe every selected procedural demo type')
    args = parser.parse_args()
    code, rows = run_wall_shards(DRIVER, dict(root=ROOT.as_posix(), kit=template_kit(),
                                 demo=neighbourhood_demo('plan'), demoPlan=demo_plan(), full=args.full),
                                 'STREET_WALL_CASES ', 'STREET_WALL_RAYS ', 1800 if args.full else 900, count=6)
    # Keep the historical aggregate pins on their original subjects, and
    # verify the newly restored full-only procedural cases separately.
    if args.full:
        added_ids = {'craftsman type:demo-neighbour-2',
                     'suburban_garage own:demo-neighbour-16',
                     'suburban_garage own:demo-neighbour-3',
                     'suburban_garage type:demo-neighbour-2',
                     'neo_traditional type:demo-neighbour-2',
                     'suburban_1990s type:demo-neighbour-2'}
        added = [row for row in rows if row['caseId'] in added_ids]
        assert {row['caseId'] for row in added} == added_ids
        assert all(row[key] == 0 for row in added for key in
                   ('missedWall', 'missedGable', 'missedBand'))
        print('RESTORED_PROCEDURAL_WALL_CONTRIBUTION', added)
        rows = [row for row in rows if row['caseId'] not in added_ids]
    saltbox = [row for row in rows if row.get('template') == 'saltbox_a']
    assert len(saltbox) == 3, 'Saltbox authored/min/max contribution'
    assert all(row[key] == 0 for row in saltbox for key in ('missedWall', 'missedGable', 'missedBand'))
    print('SALTBOX_WALL_CONTRIBUTION', saltbox)
    rows = [row for row in rows if row.get('template') != 'saltbox_a']
    prairie = [row for row in rows if row['kitId'] == 'modern_prairie' or row.get('template') == 'prairie_a']
    assert {row['kitId'] for row in prairie} == {'modern_prairie', 'prairie'}
    print('PRAIRIE_WALL_CONTRIBUTION', prairie)
    assert all(row[key] == 0 for row in prairie for key in ('missedWall', 'missedGable', 'missedBand'))
    rows = [row for row in rows if row['kitId'] != 'modern_prairie' and row.get('template') != 'prairie_a']
    transitional = [row for row in rows if row['kitId'] == 'transitional']
    assert len(transitional) == (27 if args.full else 12), 'Transitional contribution in full/default run'
    print('TRANSITIONAL_WALL_CONTRIBUTION', transitional)
    assert all(row[key] == 0 for row in transitional for key in ('missedWall', 'missedGable', 'missedBand'))
    rows = [row for row in rows if row['kitId'] != 'transitional']
    # Keep every landed-house pin independently: adding the Tudor must not
    # conceal a change in an older house. Its own measured contribution is
    # reported separately, including all ray categories and triangle counts.
    # Keep the old-house pins unchanged; publish each new house's own contribution.
    for template_id in ('foursquare_a', 'farmhouse_a'):
        contribution = [row for row in rows if row.get('template') == template_id]
        assert len(contribution) == (4 if template_id == 'foursquare_a' else 3), template_id+' fits plus demo roster'
        print('STYLE13_WALL_CONTRIBUTION', template_id, contribution)
        assert all(row[key] == 0 for row in contribution for key in
                   ('missedWall', 'missedGable', 'missedBand'))
    rows = [row for row in rows if row.get('template') not in ('foursquare_a', 'farmhouse_a')]
    tudor_rows = [row for row in rows if row.get('template') == 'tudor_revival_a']
    assert len(tudor_rows) == 3, 'Tudor authored/min/max roster'
    print('TUDOR_WALL_CONTRIBUTION', tudor_rows)
    assert tuple(sum(row[key] for row in tudor_rows) for key in
                 ('wall', 'gable', 'fullStoreyGable', 'band')) == (819, 849, 849, 0)
    assert sum(row['lap']['wall_skin'] for row in tudor_rows) == 2238
    assert all(row[key] == 0 for row in tudor_rows for key in
               ('missedWall', 'missedGable', 'missedBand', 'cornerRays', 'roofRays',
                'sharedRakes', 'rims', 'rimDrops', 'exposedRays'))
    rows = [row for row in rows if row.get('template') != 'tudor_revival_a']
    totals = tuple(sum(row[key] for row in rows) for key in ('wall', 'gable', 'fullStoreyGable', 'band'))
    print('STREET_WALL_TOTALS (wall, gable, full-storey gable, band)', totals)
    corners, roof_joints = (sum(row[key] for row in rows) for key in ('cornerRays', 'roofRays'))
    lap_walls, lap_rims = (sum(row.get('lap', {}).get(kind, 0) for row in rows)
                          for kind in ('wall_skin', 'storey_rim'))
    extra_totals = (corners, roof_joints, lap_walls, lap_rims)
    shared_rakes = sum(row['sharedRakes'] for row in rows)
    rims = sum(row['rims'] for row in rows)
    rim_drops = sum(row['rimDrops'] for row in rows)
    print('STREET_WALL_TOTALS (rim finish rays, fitted skirt faces)', rims, rim_drops)
    # The raised-ranch B front correction removes six rim stations across its fits.
    # B's shallower step and shorter west wall remove 111 rim stations.
    # Its split front carrier still adds two fitted skirt faces at each depth.
    # The raised porch roofs leave 2,315 Denver and 1,962 Boulder rim
    # finish rays across the three fits, down 388 and 420 respectively.
    # The split-level templates and the fitted Blackburn lot add 2,697 rim
    # finish rays and 24 fitted skirt faces. The procedural probes stay in.
    # C's pent and opening changes remove 30 rim rays and 12 skirt faces.
    # From main, rim finish rays fall by 245: neo_traditional_b -132,
    # suburban_garage_a -105, and neo_traditional_d -8.
    # Six raised-ranch fits add 3,417 rim finish rays and no fitted skirts.
    # The four cottage fits contribute 2,031 rim finish rays, down from 2,067.
    # Four Cape Cod fits and three Dutch Colonial fits add 630 rim rays.
    # Bungalow adds 93 rim rays per fit and no skirt faces.
    assert (rims, rim_drops) == (48012, 57)
    print('STREET_WALL_TOTALS (shared rake)', shared_rakes)
    # Neo-traditional C's saddle starts at the outer face, so it no longer
    # covers the shared-rake samples taken just past the wall centreline.
    # The cottage pediment adds 60 samples along its shared entry rake.
    assert shared_rakes == 3212
    traced = {}
    for row in rows:
        if 'template' in row:
            traced.setdefault(row['template'], {})[row['label']] = row['exposedRays']
    for template, cases in sorted(traced.items()):
        fits = [cases[f'{template} {fit}'] for fit in ('min depth', 'authored', 'max depth')]
        print(f'EXPOSED_WALL_RAYS {template} min/authored/max={fits} all_cases={sum(cases.values())}')
    assert {template for template, cases in traced.items() if not any(cases.values())} == {
        'mid_century_a',  # Its wings sit under flat roofs.
        'mid_century_b',  # The storage roof is across the stair gap.
        'ranch_b',  # The intersecting roofs share one wall plate.
        'raised_ranch_b',  # Its side gable has no attached lower roof.
        'shingle_cottage_b',  # The flat bearing roof is under the balcony slab.
        'cape_cod_a',  # Its explicit dormer hosts are covered by the roof-detail probes.
        'craftsman_d',  # The two roof heights meet on a shared interior rake.
        'suburban_garage_b',  # Its only low roof covers the porch, outside this survey.
        'bungalow_a',  # Its dormer has an explicit parent and its porch is outside this survey.
    }
    exposed = sum(row['exposedRays'] for row in rows)
    print('STREET_WALL_TOTALS (exposed above an adjacent roof)', exposed)
    # The wider survey adds 11,194 rays on the original templates. C's
    # pent, wall and openings then remove 18 of those rays at its three fits.
    # From main, exposed wall rays fall by 83: split_level_b -160,
    # suburban_garage_a -57, suburban_1990s_b +186, and neo_traditional_d -52.
    # Raised-ranch A contributes 496 exposed-wall rays at each fit.
    # The split-level rear gable fills the corner and removes 40 exposed-wall rays.
    # Three Dutch Colonial fits add 1,011 exposed-wall rays above the wing.
    assert exposed == 38008
    print('STREET_WALL_TOTALS (corner, roof joint, lap wall, lap rim)', extra_totals)
    # The retraced B perimeter removes 114 band rays across the three fits.
    # The porch roofs screen 60 Denver and 90 Boulder band rays. Across
    # three fits each, the modern boxes contribute (2772, 432, 432, 3504).
    # Nine split-level depth fits and one demo fit add (3486, 927, 927, 2051).
    # C's three fits add 171 wall rays and 225 band rays, and remove 27
    # gable rays, all on full-storey gables.
    # From main, wall rays change by -54 (neo_traditional_b -54).
    # Gable rays change by +45 (neo_traditional_b -27, neo_traditional_d +72).
    # Full-storey gable rays change by +72 (neo_traditional_d +72).
    # Band rays change by -112 (suburban_garage_a -45, suburban_1990s_b -3,
    # neo_traditional_d -64). Both rosters include the updated traced cases.
    # Raised-ranch fits add (2178, 162, 162, 2990) in both rosters.
    # Raised-ranch B adds 27 wall rays and removes 14 band rays across its fits.
    # Mid-century B removes 39 wall rays per case across three depth fits
    # and two demo lots. Mid-century A contributes the same rays as before.
    # Splitting B's storage level and dropping its stair-side window changes
    # the five B cases by -60 wall rays and -22 band rays in each roster.
    # Both rosters probe the same three ranch depth fits. Its right gable
    # adds 63 gable and full-storey gable rays per fit, with zero misses.
    # The cottage retrace contributes (2316, 252, 252, 1832) across both
    # rosters, replacing (2388, 340, 340, 1872) from its previous trace.
    # Removing the two cottage left-side windows removes 96 wall samples
    # across the four cottage fits shared by both rosters.
    # The seven new template cases contribute (2553, 623, 407, 0).
    # Cape Cod's split entry facade and resized dormer openings add 72 wall samples.
    # Bungalow alone adds (738, 405, 405, 0), preserving every old case.
    assert totals == ((179295, 39635, 37331, 34708) if args.full else (77742, 18779, 17738, 34708))
    # Since v2.499.1204, older houses add 199 lap-wall triangles: +236 from
    # suburban_1990s_d's cut wall tops and -37 at craftsman_c's minimum depth
    # from its shorter cross roof. They lose 220 lap-rim triangles: -244 from
    # the entry tower band finish on suburban_1990s_d and +24 from craftsman_b's
    # band taking the lap finish. The modern boxes add 468 corner rays and
    # 400 lap-wall and 48 lap-rim triangles over the farmhouse baseline.
    # The split-level cases add 360 corner rays and use no lap siding.
    # Neo-traditional C roof cuts add 138 lap-wall triangles, including 81
    # from the adjusted garage rake and rear saddle.
    # From main, corner rays fall by 72 (neo_traditional_b -72) and roof
    # joint rays fall by 20 (suburban_garage_a -3, suburban_1990s_b -9,
    # neo_traditional_d -8).
    # Lap wall triangles change by -2,304 (neo_traditional_b -1,116,
    # suburban_garage_a -264, suburban_1990s_b +83, neo_traditional_d -1,007).
    # Lap rim triangles change by -152 (neo_traditional_b -24,
    # suburban_1990s_b +8, neo_traditional_d -136).
    # The suburban_1990s_e eave adds four lap wall triangles at each
    # traced depth and removes 48 from the fitted demo, a net loss of 36.
    # The garage B gable finishes add 76 lap-wall triangles per case over
    # six cases. The dormer cladding break adds two per fit on neo-traditional B.
    # Raised-ranch fits add (360, 0, 16900, 432).
    # Raised-ranch B adds 18 corner rays, 600 lap-wall and 48 lap-rim triangles.
    # The shingle cottage still adds 216 corner rays per fit, now four fits.
    # The seven Cape Cod and Dutch Colonial cases add (0, 0, 16653, 400).
    # The entry segments, dormer apertures and frieze cuts add 610 lap-wall triangles.
    # Bungalow adds 5,826 lap-wall and 96 lap-rim triangles over its three fits.
    # Hand-authored bungalow side/upper units: +18 wall, +180 gable rays,
    # and -304 lap-wall triangles across the same three traced fits.
    # Interior panel ends are no longer generated; all ray counts are unchanged.
    expected = (6057, 0, 78490, 5274)
    assert extra_totals == expected, f'corner, roof joint, lap wall, lap rim: {extra_totals} != {expected}'
    return code


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='chauffeur_wall_gate_data_', ignore_cleanup_errors=True) as data_dir:
        with patch.dict(os.environ, CHAUFFEUR_DATA_DIR=data_dir):
            sys.exit(main())
