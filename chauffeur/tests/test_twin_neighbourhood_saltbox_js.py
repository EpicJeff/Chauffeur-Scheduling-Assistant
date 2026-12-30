"""Photo-measured saltbox roof joint and gable closure, at all three fits."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from twin_editor_dom import run_node
from twin_neighbourhood_template_gate import DRIVER_SETUP, template_kit

ROOT = Path(__file__).resolve().parents[1]
DRIVER = DRIVER_SETUP + r"""
const t=input.template,ft=.3048;
const fs=await import('node:fs');
const {decodeLight}=await import(file('static/twin/neighbourhood/light.js'));
const {FASCIA}=await import(file('static/twin/trim_dims.js'));
const light=decodeLight(fs.readFileSync(input.root+'/static/twin/neighbourhood/light/saltbox_a.bin'));
const {createTypeBatches}=await import(file('static/twin/neighbourhood/batch.js'));
function drawsFor(source,body){
 const material=new THREE.MeshStandardMaterial(),palette={wall:'#6b7a65',trim:'#eeeae1',roof:'#424449',door:'#191c1b'};
 const batch=createTypeBatches({assign:{probe:{type:'probe',position:[0,0],rotation:0,scale:[1,1],mirror:false,palette}},records:[{id:'probe',outline:body.footprint}],height:()=>0,materialFor:()=>({material,colour:'#ffffff'})});
 try{batch.add({id:'probe'},{source,slots:Object.fromEntries(Object.entries(source).map(([k,g])=>[k,g.userData.slot])),dispose(){}});return batch.meshes.length;}
 finally{batch.dispose();material.dispose();}
}
// Partition every triangle for broad-phase ray rejection only. No faces are
// removed; preserve original face indices so opening attribution stays exact.
function probeMeshes(geometries,material){
 const slices=[];
 for(const original of geometries){
  const p=original.attributes.position,index=original.index,buckets=new Map();
  for(let i=0;i<(index?.count||p.count);i+=3){
   const ids=[0,1,2].map(k=>index?index.getX(i+k):i+k);
   const key=[0,1,2].map(axis=>Math.floor(ids.reduce((n,j)=>n+p.getComponent(j,axis),0)/(3*8*ft))).join(',');
   if(!buckets.has(key))buckets.set(key,{ids:[],faces:[]});
   const row=buckets.get(key);row.ids.push(...ids);row.faces.push(i/3);
  }
  for(const row of buckets.values()){
   const g=new THREE.BufferGeometry();g.setAttribute('position',p);g.setIndex(row.ids);g.userData=original.userData;
   // Shared position attributes need bounds calculated from this slice's indices.
   g.boundingBox=new THREE.Box3();for(const j of row.ids)g.boundingBox.expandByPoint(new THREE.Vector3().fromBufferAttribute(p,j));
   g.boundingSphere=g.boundingBox.getBoundingSphere(new THREE.Sphere());
   const mesh=new THREE.Mesh(g,material);
   mesh.raycast=function(ray,hits){const start=hits.length;THREE.Mesh.prototype.raycast.call(this,ray,hits);for(let i=start;i<hits.length;i++)hits[i].faceIndex=row.faces[hits[i].faceIndex];};
   slices.push(mesh);
  }
 }
 return slices;
}
for(const fit of [-1,0,1]){
 const delta=[fit*T.axisLimit(t,'x')*t.frontage_ft,0];
 const plan=T.stretchPlan(t.plan,t,delta),b=plan.buildings[0];plan.neighbourhoodType={template:t.id};
 for(const path of t.accent_finishes||[])path.reduce((v,k)=>v[k],plan).accent=true;
 const baked=await bakeType(plan,input.kit,'high');
 const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
 const meshes=Object.values(baked.source).map(g=>new THREE.Mesh(g,material));
 const point=(x,y,z)=>new THREE.Vector3(x*ft,(z+b.base)*ft,-y*ft);
 const cast=(a,c)=>{const o=point(...a),d=point(...c).sub(o);return new THREE.Raycaster(o,d.clone().normalize(),0,d.length()).intersectObjects(meshes);};
 const roof=id=>b.roof.sections.find(s=>s.id===id);
 const front=roof('main-front'),rear=roof('main-rear'),garage=roof('garage-rear'),gf=roof('garage-front');
 const [left,street,join,ridge]=front.rect,back=rear.rect[3],right=garage.rect[2];
 try{
 const mapx=x=>T.stretchPoints([[x-t.frontage_ft/2,0]],t,delta)[0][0];
 const lightGeometry=light.meshes.map(m=>{
  const g=new THREE.BufferGeometry(),p=Float32Array.from(m.position);
  for(let i=0;i<p.length;i+=3)p[i]=T.stretchPoints([[p[i]/ft,0]],t,delta)[0][0]*ft;
  g.setAttribute('position',new THREE.BufferAttribute(p,3));g.setIndex(Array.from(m.index));g.userData.slot=m.slot;g.userData.partRanges=m.ranges;return g;
 });
 const lightMeshes=lightGeometry.map(g=>new THREE.Mesh(g,material));
 const castOn=(set,a,c)=>{const o=point(...a),d=point(...c).sub(o);return new THREE.Raycaster(o,d.clone().normalize(),0,d.length()).intersectObjects(set);};
 await test('saltbox foundation follows every outside wall full and STREET light '+fit,()=>{
  let probes=0;
  for(const [label,set] of [['street',meshes],['light',lightMeshes]])for(let i=0;i<b.footprint.length;i++){
   const a=b.footprint[i],c=b.footprint[(i+1)%b.footprint.length],dx=c[0]-a[0],dy=c[1]-a[1],len=Math.hypot(dx,dy),n=[dy/len,-dx/len];
   for(let s=.31;s<len-.2;s+=.4){const x=a[0]+dx*s/len,y=a[1]+dy*s/len;
    if(Math.abs(y-street)<.01&&x>mapx(15.1)&&x<mapx(22.1))continue;
    if(Math.abs(y-back)<.01&&x>mapx(3.3)&&x<mapx(18.2))continue;
    const garageSide=x>join+.01;
    for(const z of [-.4,-1.2,-2.2]){
     const hits=castOn(set,[x+n[0]*2,y+n[1]*2,z],[x-n[0]*.5,y-n[1]*.5,z]);
     assert.ok(hits.length,label+' base hole '+[x,y,z]);
     // Above the lowered garage floor the wall/door, rather than concrete, is exposed.
     if(!garageSide||z< -2.1)assert.ok(hits.some(h=>h.object.geometry.userData.slot.slot==='foundation'&&h.object.geometry.userData.slot.accent?.toLowerCase()==='#b9b9ad'),label+' grey concrete at '+[x,y,z]);
     assert.ok(Math.abs(hits[0].distance/ft-2)<.55,label+' base at wall line');probes++;
    }
   }
  }console.log('SALTBOX_FOUNDATION '+JSON.stringify({fit,probes}));
 });
 await test('saltbox garage has no wall or trim above its roof '+fit,()=>{
  let probes=0;
  for(const [label,set] of [['street',meshes],['light',lightMeshes]])for(const y of [gf.rect[1]-.2,gf.rect[1],gf.rect[1]+.2,back-.2,back,back+.2]){
   const section=y<garage.rect[1]?gf:garage;
   const cy=Math.max(section.rect[1],Math.min(section.rect[3],y));
   const plane=R.sectionHeight(section,(section.rect[0]+section.rect[2])/2,cy)+(y-cy)*section.pitch/12*(section===gf?1:-1);
   for(let z=plane+.4;z<R.sectionHeight(y<ridge?front:rear,join,y)-1;z+=.3){
    const hits=castOn(set,[right+3,y,z],[join-.5,y,z]);
    // The main gable's siding is .5 ft outside its centreline.
    for(const h of hits)assert.ok(h.point.x/ft<=join+.55,label+' garage protrusion '+[y,z,h.point.x/ft]);
    probes++;
   }
  }
  // Probe the unroofed half-foot strip normal to the front/rear wall. A
  // right-side ray alone cannot distinguish it from the main gable skin.
  for(const [label,set] of [['street',meshes],['light',lightMeshes]])for(const rearSide of [false,true]){
   const y=rearSide?back:gf.rect[1],sign=rearSide?1:-1,base=rearSide?garage.plate:gf.plate;
   for(const dx of [.28,.36,.44])for(let z=base+.5;z<19.8;z+=.3){
    const hits=castOn(set,[join+dx,y+sign,z],[join+dx,y-sign*.4,z]);
    assert.equal(hits.length,0,label+' unroofed wall strip '+JSON.stringify({rearSide,dx,z,hits:hits.map(h=>({point:h.point.toArray().map(v=>v/ft),slot:h.object.geometry.userData.slot,part:h.object.geometry.userData.partRanges?.filter(r=>h.faceIndex*3>=r.start&&h.faceIndex*3<r.start+r.count)}))}));probes++;
   }
  }console.log('SALTBOX_GARAGE_CLEAR '+JSON.stringify({fit,probes}));
 });
 await test('saltbox pediment and garage doors retain white on a recoloured lot '+fit,()=>{
  const white=g=>g.userData.slot.accent?.toLowerCase()==='#eeeae1';
  for(const id of ['garage-door-1','garage-door-2']){
   const pieces=Object.values(baked.source).filter(g=>g.userData.slot.slot==='garage'&&g.userData.partRanges?.some(r=>r.pieceId?.endsWith(':'+id)));
   assert.ok(pieces.length,id+' rendered');
   assert.ok(pieces.every(white),id+' white accent');
  }
  for(const z of [8.5,9,9.5]){const [h]=cast([mapx(19.3),street-10,z],[mapx(19.3),street+.1,z]);assert.ok(h&&white(h.object.geometry),'pediment face white '+z);}
 });
 await test('saltbox white finishes survive in the light house '+fit,()=>{
  // The same viewpoints on both levels of detail: garage doors, pediment, pilasters.
  const spots=[[48.1,8,2],[58.85,8,2],[19.3,street+t.depth_ft/2,8.5],[17.15,street+t.depth_ft/2,4],[21.45,street+t.depth_ft/2,4]];
  for(const [label,set] of [['street',meshes],['light',lightMeshes]])for(const [sx,sy,z] of spots){
   const y=sy-t.depth_ft/2,[h]=castOn(set,[mapx(sx),y-10,z],[mapx(sx),y+1,z]);
   assert.equal(h?.object.geometry.userData.slot.accent?.toLowerCase(),'#eeeae1',label+' white at '+[sx,sy,z]+' '+JSON.stringify(h?.object.geometry.userData.slot));
  }
 });
 await test('saltbox stoop carries both pilasters '+fit,()=>{
  for(const [label,set] of [['street',meshes],['light',lightMeshes]])for(const x of [16.9,17.4,21.2,21.65,21.72]){
   const [h]=castOn(set,[mapx(x),street-10,-.3],[mapx(x),street+.1,-.3]);
   assert.equal(h?.object.geometry.userData.slot.accent?.toLowerCase(),'#999b98',label+' concrete below the pilaster at '+x);
  }
 });
 await test('saltbox entry surround is visible and clears the door '+fit,()=>{
  for(const x of [17.35,21.35])for(const z of [1,4,6.5]){
   const [h]=cast([mapx(x),street-10,z],[mapx(x),street+.1,z]);
   assert.ok(h&&h.object.geometry.userData.partRanges?.some(r=>r.kind==='column'&&h.faceIndex*3>=r.start&&h.faceIndex*3<r.start+r.count),'pilaster '+[x,z]);
  }
  const [h]=cast([mapx(19.35),street-10,7.6],[mapx(19.35),street+.1,7.6]);
  assert.ok(h&&h.object.geometry.userData.partRanges?.some(r=>r.kind==='porch-beam'&&h.faceIndex*3>=r.start&&h.faceIndex*3<r.start+r.count),'head panel');
 });
 const probeFull=probeMeshes(Object.values(baked.source),material),probeLight=probeMeshes(lightGeometry,material);
 await test('saltbox garage junction has no vertical slit full and light '+fit,()=>{
  let probes=0;const misses=[];
  for(const [label,set] of [['street',probeFull],['light',probeLight]])for(const behind of [false,true]){
   const y=behind?back:gf.rect[1],sign=behind?1:-1,section=behind?garage:gf;
   // Probe the wall below the OUTER eave trim, not the higher bearing plate.
   const edgeY=R.roofBounds(section)[behind?3:1],cx=(section.rect[0]+section.rect[2])/2;
   const top=Math.min(...R.planes(section).map(p=>p[0]*cx+p[1]*edgeY+p[2]))-FASCIA.depthFt-.1;
   for(let i=0;i<=32;i++){
    const sx=38+i*.05;if(!behind&&sx<=38.66)continue;
    for(let z=-2;z<top-.1;z+=.25){
     const [h]=castOn(set,[mapx(sx),y+sign*3,z],[mapx(sx),y-sign*20,z]);
     if(!h||Math.abs(-h.point.z/ft-y)>.55)misses.push({label,behind,sx,z,hit:h?.point.toArray().map(v=>v/ft)});
     probes++;
    }
   }
  }
  console.log('SALTBOX_SLIT '+JSON.stringify({fit,probes,misses:misses.length,examples:misses.slice(0,4)}));
  assert.equal(misses.length,0,'wall line coverage');
 });
 await test('saltbox porch cheeks stop oblique exterior rays full and light '+fit,()=>{
  let probes=0;const leaks=[];const porch=roof('rear-porch');
  for(const [label,set] of [['street',probeFull],['light',probeLight]])for(const side of [-1,1]){
   const edge=side===1?17.9:3.6,skin=edge+side*.25;
   for(const [dx,dy,eyeZ] of [[2.2,56.75,10.6],[5,60,8],[9,52,16],[2,49,20]]){
    const eye=[mapx(edge+side*dx),dy-t.depth_ft/2,eyeZ];
    for(let sy=27.5;sy<44.6;sy+=.2){
     const y=sy-t.depth_ft/2;
     const bottom=y<back?R.sectionHeight(rear,mapx(edge),y):porch.plate;
     const top=R.sectionHeight(porch,mapx(edge),y)-.15;
     for(let z=bottom+.12;z<top;z+=.2){
      const target=[mapx(skin),y,z],o=point(...eye),d=point(...target).sub(o).normalize();
      const [h]=new THREE.Raycaster(o,d,0,120*ft).intersectObjects(set);
      if(h){const hx=h.point.x/ft,hy=-h.point.z/ft,hz=h.point.y/ft-b.base;
       if(hy<back-.5&&hy>street-.6&&hx>left&&hx<join&&hz<R.sectionHeight(hy<ridge?front:rear,hx,hy)-.1)
        leaks.push({label,side,eye,target,hit:[hx,hy,hz],slot:h.object.geometry.userData.slot});
      }
      probes++;
     }
    }
   }
  }
  console.log('SALTBOX_CHEEKS '+JSON.stringify({fit,probes,leaks:leaks.length,counts:Object.fromEntries(['street','light'].flatMap(label=>[-1,1].map(side=>[label+side,leaks.filter(v=>v.label===label&&v.side===side).length]))),examples:leaks.slice(0,4)}));
  assert.equal(leaks.length,0,'oblique rays must not reach inside main house');
 });
 await test('saltbox right gable has no exposed opening parts above garage '+fit,()=>{
  let probes=0;const exposed=[];
  for(const [label,set] of [['street',probeFull],['light',probeLight]])for(let sy=7.9;sy<33.5;sy+=.05){
   const y=sy-t.depth_ft/2;
   const s=y<garage.rect[1]?gf:garage,top=R.sectionHeight(s,(s.rect[0]+s.rect[2])/2,y);
   for(let z=top+.002;z<R.sectionHeight(y<ridge?front:rear,join,y);z+=.05){
    for(const h of castOn(set,[right+4,y,z],[join-.5,y,z])){
     const ranges=h.object.geometry.userData.partRanges||[];
     const part=ranges.find(r=>h.faceIndex*3>=r.start&&h.faceIndex*3<r.start+r.count);
     if(part&&(part.openingId?.includes('main-w1')||part.pieceId?.includes('main-w1')))
      exposed.push({label,y,z,part});
    }probes++;
   }
  }
  console.log('SALTBOX_GABLE_OPENINGS '+JSON.stringify({fit,probes,exposed:exposed.length,examples:exposed.slice(0,3)}));
  assert.equal(exposed.length,0,'no main right gable aperture above garage roof');
  assert.ok(!b.openings.some(o=>o.id==='derived-main-w1-1'),'photo-absent right gable window omitted');
 });
 console.log('SALTBOX_LIGHT_METRICS '+JSON.stringify({fit,triangles:light.meshes.reduce((n,m)=>n+m.index.length/3,0),draws:drawsFor(Object.fromEntries(lightGeometry.map((g,i)=>[i,g])),b),materialGroups:light.meshes.length}));
 [...probeFull,...probeLight].forEach(m=>m.geometry.dispose());
 lightGeometry.forEach(g=>g.dispose());
 await test('saltbox unequal eaves and forward ridge '+fit,()=>{
  assert.ok(front.plate-rear.plate>=7);assert.ok(ridge<(street+back)/2);
  assert.ok(Math.abs(R.sectionHeight(front,left,ridge)-R.sectionHeight(rear,left,ridge))<.00001);
 });
 await test('saltbox shared rear plane without slit or doubled roof '+fit,()=>{
  let probes=0, surfaceOffset;
  const roofJoin=garage.rect[0];
  for(let i=1;i<=30;i++){
   const y=garage.rect[1]+(back-garage.rect[1])*i/31,z=R.sectionHeight(rear,join,y);
   for(const dx of [-.12,-.04,-.002,.002,.04,.12]){
    const s=dx<0?rear:garage;
    assert.ok(Math.abs(R.sectionHeight(s,(s.rect[0]+s.rect[2])/2,y)-z)<.02);
    for(const a of [[roofJoin+dx,y,z+2],[roofJoin+dx,back+12,z-9]]){
     const hits=cast(a,[roofJoin+dx,y,z-.015]).filter(h=>h.object.geometry.userData.slot.slot==='roof');
     assert.ok(hits.length,'rear roof miss '+[fit,dx,y]);
     const near=hits.filter(h=>h.point.distanceTo(point(roofJoin+dx,y,z))<.4*ft);
     const distances=[...new Set(near.map(h=>h.distance.toFixed(5)))];
     assert.equal(distances.length,1,'one rear roof face '+[fit,dx,y]);probes++;
     const hit=near[0],actualY=-hit.point.z/ft;
     const offset=hit.point.y/ft-b.base-R.sectionHeight(rear,(rear.rect[0]+rear.rect[2])/2,actualY);
     surfaceOffset??=offset;
     assert.ok(Math.abs(offset-surfaceOffset)<.02,'rendered roof surfaces share one plane');
    }
   }
  }
  console.log('SALTBOX_PLANE '+JSON.stringify({fit,probes}));
 });
 await test('saltbox main gables and garage end close to every rake '+fit,()=>{
  for(const x of [left,join,right]){
   const start=x===right?gf.rect[1]:street,split=x===right?garage.rect[1]:ridge,end=back;
   for(let y=start+.35;y<end-.35;y+=.25){
    const s=x===right?(y<split?gf:garage):(y<split?front:rear),z=R.sectionHeight(s,x,y);
    for(const below of [.25,.5,1]){
     if(x===join&&y>gf.rect[1]&&z-below<R.sectionHeight(y<garage.rect[1]?gf:garage,x,y)+.15)continue;
     const sign=x===left?-1:1;
     assert.ok(cast([x+sign*1.5,y,z-below],[x-sign*.08,y,z-below]).length,'gable hole '+[fit,x,y,z-below]);
    }
   }
  }
 });
 await test('saltbox front apertures exposed and window stacks aligned '+fit,()=>{
  for(const o of b.openings.filter(o=>/^(front-|upper-front-|garage-door)/.test(o.id))){
   const w=b.walls.find(w=>w.id===o.wall),l=b.levels.find(l=>l.id===w.level),x=w.from[0]+o.at,y=w.from[1];
   const eye=5.5-b.base;
   const visible=[.27,.43,.68].some(u=>[.33,.49,.64,.79].some(v=>{
    const station=x+(u-.5)*o.width,z=l.elevation+o.sill+v*(o.head-o.sill);
    const [h]=cast([station,street-25,eye],[station,y+.15,z+(z-eye)*.15/(y-street+25)]);
    return h?.object.geometry.userData.partRanges?.some(r=>(r.openingId===o.id||r.pieceId?.endsWith(':'+o.id))&&h.faceIndex*3>=r.start&&h.faceIndex*3<r.start+r.count);
   }));
   assert.ok(visible,o.id+' street hit');
  }
  for(const n of [1,2,4,5]){
   const a=b.openings.find(o=>o.id==='front-'+n),c=b.openings.find(o=>o.id==='upper-front-'+n);
   assert.equal(a.at,c.at,'stack '+n);
  }
 });
 await test('saltbox dense street and rear junction grid '+fit,()=>{
  let probes=0;
  // Coordinates map through the same elastic fit as the trace, preserving the measured region.
  const mapx=x=>T.stretchPoints([[x-t.frontage_ft/2,0]],t,delta)[0][0];
  for(const behind of [false,true])for(const side of [-25,0,25])for(const close of [false,true]){
   for(let sx=behind?0:34;sx<=(behind?45:46);sx+=.4)for(let z=6;z<=24;z+=.4){
    const x=mapx(sx),y=behind?back:street,s= sx>38.4?(behind?garage:gf):(behind?rear:front);
    if(sx>38.4&&!behind&&z>R.sectionHeight(rear,x,gf.rect[1])-.35)continue;
    // Project each target onto the exposed envelope, excluding space above its rake.
    const targetY=sx>38.4&&!behind?gf.rect[1]:y;
    const top=R.sectionHeight(s,x,targetY);
    if(z>top-.35)continue;
    const sign=behind?1:-1,origin=[x+side,targetY+sign*(close?10:30),close?2:5.5-b.base];
    const target=[x,targetY-sign*.3,z];
    assert.ok(cast(origin,target).length,'junction hole '+[fit,behind,side,close,sx,z]);probes++;
   }
  }
  console.log('SALTBOX_GRID '+JSON.stringify({fit,probes}));
 });
 const triangles=Object.values(baked.source).reduce((n,g)=>n+(g.index?.count||g.attributes.position.count)/3,0);
 assert.ok(triangles<25000,'full-house triangle limit');
 console.log('SALTBOX_METRICS '+JSON.stringify({fit,triangles,draws:drawsFor(baked.source,b),materialGroups:Object.keys(baked.source).length}));
 }finally{material.dispose();baked.dispose();}
}
console.log(`${passed} saltbox checks passed; ${failed} failed`);process.exitCode=failed?1:0;
"""

def main():
    template=json.loads((ROOT/'static/twin/neighbourhood/templates/saltbox_a.json').read_text(encoding='utf-8'))
    code, output=run_node(DRIVER,dict(root=ROOT.as_posix(),kit=template_kit(),template=template),timeout=600,below_normal=True)
    print(output)
    return code

if __name__=='__main__':
    raise SystemExit(main())
