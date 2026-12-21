"""Executable kitchen geometry contract, on invented records only."""
import json
import sys
from pathlib import Path
from twin_live_node_rig import run

ROOT = Path(__file__).resolve().parents[1]
DRIVER = r"""
const {buildTwin,buildOpeningPatch}=await import(file('static/twin/twin_generator.js'));
const {buildKitchenRuns}=await import(file('static/twin/kitchen_run_geometry.js'));
const {runCorners,runFit,runFrame,islandFrame,runTop,runDepth,BUILT_IN_TYPES,BUILT_IN_UPPERS,ELEMENT_TYPES,HOOK_RAIL_BAND_IN}=await import(file('static/twin/kitchen_runs.js'));
const {keyInputs}=await import(file('static/twin/bake/key_inputs.js'));
const {bakeSource}=await import(file('static/twin/bake/source.js'));
const {beginEdit}=await import(file('static/twin/edit_timing.js'));
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-4,`${a} != ${b}`);
function plan(elements=[{type:'base',width_in:36}],extra={}) {
 const outline=[[0,0],[32,0],[32,28],[0,28]];
 return {units:'ft',site:{terraces:[]},materials:{},buildings:[{id:'b',position:[0,0],base:0,materials:{},
  levels:[{id:'L',elevation:0,ceiling:9,outline}],rooms:[{id:'room',level:'L',polygon:outline}],
  walls:[{id:'south',level:'L',from:[0,0],to:[32,0],height:9,thickness:.5},
   {id:'west',level:'L',from:[0,28],to:[0,0],height:9,thickness:.5}],openings:[],items:[],fixtures:[],stairs:[],
  runs:[{id:'run:0',host:{wall:'south',side:'left'},at:20,elements,...extra}],
  roof:{sections:[]}}]};
}
async function build(p,tier='high',opts={}){const o=buildTwin(p,config.kit,tier,opts);await o.ready;return o;}
const source=(o,id='run:0')=>(o.pickObjects.get('b:'+id)?.userData.partObjects||[]).map(r=>r.object);
const slot=(o,s,id)=>source(o,id).filter(x=>x.userData.bakePart==='kitchen-run-'+s);
const verts=rows=>rows.flatMap(o=>{const p=o.geometry.attributes.position;let lod=false;for(let a=o.parent;a;a=a.parent)lod ||= !!a.isLOD;
 if(lod)o.updateWorldMatrix(true,false);
 return Array.from({length:p.count},(_,i)=>{const v=new THREE.Vector3().fromBufferAttribute(p,i);
  // Retained LOD leaves keep model-local buffers; the other parts are baked
  // in building feet. Compare both in the same frame (world uses metres).
  if(lod)v.applyMatrix4(o.matrixWorld).divideScalar(.3048);return [v.x,v.y,-v.z];});});
const tris=rows=>rows.reduce((s,o)=>s+(o.geometry.index?.count??o.geometry.attributes.position.count)/3,0);
const meshes=o=>{const rows=[];o.root.traverse(x=>{if(x.isMesh&&!x.layers.isEnabled(31))rows.push(x);});return rows;};
const countFronts=o=>source(o).reduce((n,x)=>n+(x.geometry.userData.kitchenFronts||0),0);
const volumeBounds=rows=>{const v=verts(rows);return [0,1,2].map(k=>[Math.min(...v.map(p=>p[k])),Math.max(...v.map(p=>p[k]))]);};
// Inspect emitted triangles in wall-local feet, including their outward normals.
function localTriangles(o,p,s,id='run:0'){
 const b=p.buildings[0],r=b.runs.find(r=>r.id===id),f=runFrame(b,r);
 return slot(o,s,id).flatMap(row=>{
  const g=row.geometry.index?row.geometry.toNonIndexed():row.geometry;if(!g.attributes.normal)g.computeVertexNormals();const a=g.attributes,out=[];
  for(let i=0;i<a.position.count;i+=3){
   const v=[0,1,2].map(j=>{const x=a.position.getX(i+j)-f.face[0],z=-a.position.getZ(i+j)-f.face[1];return [r.at+x*f.along[0]+z*f.along[1],a.position.getY(i+j)-f.floor,x*f.inward[0]+z*f.inward[1]];});
   const n=[a.normal.getX(i),a.normal.getY(i),-a.normal.getZ(i)];
   const world=[0,1,2].map(j=>new THREE.Vector3().fromBufferAttribute(a.position,i+j));
   const wn=world[1].clone().sub(world[0]).cross(world[2].clone().sub(world[0])).normalize();
   const winding=[wn.x*f.along[0]-wn.z*f.along[1],wn.y,wn.x*f.inward[0]-wn.z*f.inward[1]];
   out.push({v,winding,n:[n[0]*f.along[0]+n[2]*f.along[1],n[1],n[0]*f.inward[0]+n[2]*f.inward[1]],c:[0,1,2].map(k=>v.reduce((s,p)=>s+p[k]/3,0))});
  }if(g!==row.geometry)g.dispose();return out;
 });
}
const regressions=[];
async function regression(name,fn){try{await fn();console.log('  ok '+name);}catch(e){regressions.push(name+': '+e.message);console.log('  FAIL '+name+': '+e.message);}}
const bathParts=async(e,high=true,walls=[true,true],materials={})=>{
 const {buildBathParts}=await import(file('static/twin/bath_parts.js')),{kitchenRun}=await import(file('static/twin/kitchen_runs.js'));
 const p=kitchenRun({kind:'bath',materials,elements:[e]}),w=p.elements[0].width_in/12,boxes=[],curves=[];
 const f={elements:[{index:0,lo_ft:0,hi_ft:w}],line:{start:walls[0]?0:-1,end:walls[1]?w:w+1}};
 buildBathParts({THREE,box:(...b)=>boxes.push(b),route:(g,slot)=>{g.computeBoundingBox();curves.push({slot,g});},front(){},doors(){},fitted(){},cutCounter:()=>[],faucet(){}},{p,f,high,counts:{counters:0},wetTop:108});
 return {boxes,curves,w};
};
await regression('Vertical profiles replace exposed tile bands without buried or fighting faces',async()=>{
 for(const high of [true,false])for(const trim of ['bullnose','metal'])for(const walls of [[true,true],[false,false],[true,false],[false,true]])for(const kind of ['walk_in','alcove','tub'])for(const tile_top of ['ceiling','glass']){
  const type=kind==='tub'?'tub':'shower';
  const {boxes,curves,w}=await bathParts({type,variant:type==='shower'?kind:undefined,shower:type==='tub'?'glass':undefined,trim,tile_top},high,walls);
  const slot=trim==='metal'?'frame':'tile';
  const profiles=boxes.filter(b=>b[0]===slot&&b[4]-b[3]>1e-6&&b[2]-b[1]<4.57/12&&b[6]-b[5]<.57/12);
  const tile=boxes.filter(b=>b[0]==='tile'&&!profiles.includes(b));
  profiles.push(...curves.filter(c=>c.slot===slot&&Math.abs(c.g.boundingBox.max.y-c.g.boundingBox.min.y-c.g.parameters.height)<1e-6).map(c=>{const b=c.g.boundingBox;return [slot,b.min.x,b.max.x,b.min.y,b.max.y,b.min.z,b.max.z];}));
  assert.equal(profiles.length>0,type==='tub'||tile_top==='ceiling'||walls.some(Boolean),'profiles only at exposed edges');
  for(const p of profiles){
   assert.ok(tile.every(t=>![1,3,5].every(k=>Math.min(p[k+1],t[k+1])-Math.max(p[k],t[k])>1e-6)),'profile volume is outside all tile boxes: '+JSON.stringify({type,trim,walls,tile_top,p,overlap:tile.filter(t=>[1,3,5].every(k=>Math.min(p[k+1],t[k+1])-Math.max(p[k],t[k])>1e-6))}));
   // Internal butt joints share a plane; visible faces must never overlap a
   // tile face in that plane (the actual z-fighting condition).
   for(const t of tile)for(const k of [1,3,5])for(const pk of [k,k+1])if(Math.abs(p[pk]-t[pk])<1e-6)
    assert.ok(![1,3,5].filter(a=>a!==k).every(a=>Math.min(p[a+1],t[a+1])-Math.max(p[a],t[a])>1e-6),'no overlapping coplanar trim/tile faces');
   const touches=(a,b)=>[1,5].some(k=>(Math.abs(a[k+1]-b[k])<1e-6||Math.abs(a[k]-b[k+1])<1e-6)&&[1,3,5].filter(c=>c!==k).every(c=>Math.min(a[c+1],b[c+1])-Math.max(a[c],b[c])>1e-6));
   assert.ok(tile.some(t=>touches(p,t))||profiles.some(q=>q!==p&&touches(p,q)&&tile.some(t=>touches(q,t))),'tile meets assembled profile without a gap: '+JSON.stringify({type,trim,walls,p}));
  }
  if(trim==='metal'){
   const lips=profiles.filter(p=>p[5]>=((type==='shower'?36:30)/12)-1e-7);
   if(type==='tub'||walls[1])assert.ok(lips.length,'exposed side wall has front lips');
   for(const lip of lips){near(lip[6]-lip[5],1/192);assert.ok(lip[2]-lip[1]>=.5/12-1e-7,'lip covers full tile thickness');}
   for(const left of [true,false])if(type==='shower'&&tile_top==='ceiling'&&!walls[left?0:1]){
    const end=profiles.find(p=>p[5]===0&&Math.abs(p[2]-p[1]-1/192)<1e-6&&(left?Math.abs(p[1])<1e-6:Math.abs(p[2]-w)<1e-6));
    assert.ok(end,'back tile has full-thickness end lip');
    assert.ok(end[6]-end[5]>.5/12,'end lip covers full tile thickness and stands proud');
   }
  }
  curves.forEach(c=>c.g.dispose());
 }
});
await regression('Semi door has a header and no bottom channel',async()=>{
 for(const high of [true,false])for(const side of ['left','right']){
  const {boxes}=await bathParts({type:'shower',variant:'walk_in',front:'door',glass_side:side,frame:'semi',trim:'none'},high);
  const door=boxes.find(b=>b[0]==='glass');
  const across=b=>Math.min(b[2],door[2])-Math.max(b[1],door[1])>1e-6&&b[6]>door[5]&&b[5]<door[6];
  assert.ok(!boxes.some(b=>b[0]==='frame'&&b[3]<door[3]&&across(b)),'door bottom is bare');
  assert.ok(boxes.some(b=>b[0]==='frame'&&b[4]>door[4]&&across(b)),'header retained');
 }
});
await regression('Semi tub screen has channels without frameless clamps',async()=>{
 for(const high of [true,false]){
  const {boxes}=await bathParts({type:'tub',shower:'glass',frame:'semi',trim:'none'},high);
  assert.ok(!boxes.some(b=>b[0]==='frame'&&Math.abs(b[3]-15/12)<1e-7&&Math.abs(b[4]-16/12)<1e-7),'no one-inch clamps over the U channel');
 }
});
await regression('Door handles use Frame for both frame styles and follow frameless fittings',async()=>{
 for(const frame of ['none','semi','framed'])for(const materials of [{},{frame:{color:'#dd8800'}}]){
  const {boxes}=await bathParts({type:'shower',variant:'walk_in',front:'door',frame,trim:'none'},true,[true,true],materials);
  const handle=boxes.find(b=>Math.abs(b[3]-3)<1e-7&&Math.abs(b[4]-44/12)<1e-7);
  assert.ok(handle);assert.equal(handle[0],frame!=='none'||materials.frame?'frame':'hardware');
 }
});
await regression('Tub wing wall front and outer corner receive trim',async()=>{
 for(const high of [true,false])for(const trim of ['bullnose','metal']){
  const {boxes,curves,w}=await bathParts({type:'tub',shower:'glass',trim},high,[false,false]);
  const slot=trim==='metal'?'frame':'tile';
  for(const left of [true,false])assert.ok(boxes.some(b=>b[0]===slot&&b[3]<16/12&&b[4]>83/12&&b[5]>=29.5/12-1e-7&&(left?b[1]<.5/12:b[2]>w-.5/12)),'full wing front exposed, including outer corner');
  if(trim==='bullnose')for(const x of [.25/12,4.25/12,w-4.25/12,w-.25/12])assert.ok(curves.some(c=>c.slot==='tile'&&c.g.boundingBox.max.y-c.g.boundingBox.min.y>5&&Math.abs((c.g.boundingBox.min.x+c.g.boundingBox.max.x)/2-x)<1e-6),'both wing corners rounded');
  curves.forEach(c=>c.g.dispose());
 }
});
await regression('Semi channels, bare door/joints, metal ownership and exposed trim at High and Low',async()=>{
 const {buildBathParts}=await import(file('static/twin/bath_parts.js')),{kitchenRun}=await import(file('static/twin/kitchen_runs.js'));
 const draw=(e,high,materials={},walls=[true,true])=>{
  const p=kitchenRun({kind:'bath',materials,elements:[e]}),w=p.elements[0].width_in/12,boxes=[],curves=[];
  const f={elements:[{index:0,lo_ft:0,hi_ft:w}],line:{start:walls[0]?0:-1,end:walls[1]?w:w+1}};
  buildBathParts({THREE,box:(...b)=>boxes.push(b),route:(g,s)=>{g.computeBoundingBox();curves.push({slot:s,min:g.boundingBox.min.clone(),max:g.boundingBox.max.clone()});g.dispose();},front(){},doors(){},fitted(){},cutCounter:()=>[],faucet(){}},{p,f,high,counts:{counters:0},wetTop:108});return {boxes,curves,w};
 };
 for(const high of [true,false])for(const kind of ['walk_in','alcove','tub'])for(const walls of [[true,true],[false,false],[true,false],[false,true]])for(const side of ['left','right']){
  const e=kind==='tub'?{type:'tub',shower:'glass'}:{type:'shower',variant:kind,...(kind==='walk_in'?{front:'door',glass_side:side}:{})};
  const {boxes,w}=draw({...e,frame:'semi',trim:'none'},high,{},walls),glass=boxes.filter(b=>b[0]==='glass'),metal=boxes.filter(b=>b[0]==='frame');
  assert.ok(metal.length,'semi uses frame batch at both tiers');assert.ok(boxes.every(b=>b[1]>=-1e-6&&b[2]<=w+1e-6),'all boxes inside element');
  const overlap=(a,b)=>[1,3,5].every(k=>Math.min(a[k+1],b[k+1])-Math.max(a[k],b[k])>1e-7);
  for(const g of glass){
   assert.ok(!metal.some(b=>overlap(g,b)&&(b[4]-b[3]>5||b[4]-b[3]<=1/12+1e-7&&(b[2]-b[1]>2/12||b[6]-b[5]>2/12))),`glass has no solid channel/header intersections ${kind} ${walls} ${side}: ${JSON.stringify(g)} vs ${JSON.stringify(metal.filter(b=>overlap(g,b)))}`);
   assert.ok(metal.some(b=>Math.abs(g[3]-b[3]-1/192)<1e-6),'glass inset 1/16 above channel bottom');
   assert.ok(metal.some(b=>Math.abs(b[4]-g[4]-1/192)<1e-6),'glass inset 1/16 below header');
  }
  // No full-height post at either front pane joint, including the door edge.
  const fronts=glass.filter(g=>g[2]-g[1]>g[6]-g[5]);
  if(kind!=='tub'){
   assert.equal(fronts.length,2);const ends=fronts.flatMap(g=>[g[1],g[2]]).filter(x=>x>1/12&&x<w-1/12);
   assert.ok(!metal.some(b=>b[4]-b[3]>5&&ends.some(x=>b[1]<=x&&b[2]>=x)&&b[5]>2),'pane/door joints bare');
   assert.ok(metal.some(b=>Math.abs(b[4]-b[3]-2/12)<1e-6&&Math.abs(b[3]-12/12)<1e-6),'semi door keeps hinges even at Low');
  }
  if(!walls[0]&&kind!=='tub')assert.ok(metal.some(b=>b[4]-b[3]>6&&Math.abs(b[6]-b[5]-.75/12)<1e-6&&Math.abs(b[5]-.5/12)<1e-6),'back wall U-channel spans full side glass height');
 }
 for(const high of [true,false]){
  const e={type:'shower',variant:'walk_in',front:'door',trim:'none'},plain=draw(e,high,{},[false,false]).boxes,owned=draw(e,high,{frame:{color:'#cc8800'}},[false,false]).boxes;
  assert.equal(plain.filter(b=>b[0]==='frame').length,0);assert.ok(owned.some(b=>b[0]==='frame'),'Frame finish owns clamps/hinges');
  if(high)assert.ok(plain.filter(b=>b[0]==='hardware').length>owned.filter(b=>b[0]==='hardware').length,'unset frameless fittings retain hardware');
  for(const trim of ['bullnose','metal','none']){
   const raw={type:'shower',variant:'walk_in',tile_top:'glass',trim};
   const out=draw(raw,high,{},[true,true]),slot=trim==='metal'?'frame':'tile';
   const vertical=out.boxes.filter(b=>b[0]===slot&&b[4]-b[3]>6&&b[6]-b[5]<=.51/12&&b[5]>2);
   assert.equal(vertical.length,trim==='none'?0:trim==='metal'?2:1,'one open front wall tile edge (L profile has two legs)');
   if(trim!=='none')assert.ok(out.boxes.some(b=>b[0]===slot&&Math.abs(b[4]-76.5/12)<1e-6),'top trim');
   const corners=draw({...raw,front:'door'},high,{},[true,true]);assert.ok(!corners.boxes.some(b=>b[0]===slot&&b[4]-b[3]>6&&b[5]<1/12&&b[6]-b[5]<1/12&&b[2]-b[1]<1/12),'no trim in back corners');
   const capped=draw(raw,high,{},[false,false]),tall=draw({...raw,tile_top:'ceiling'},high,{},[false,false]);
   assert.equal(capped.boxes.filter(b=>b[0]===slot&&b[4]-b[3]>1&&b[5]<1/12&&b[2]-b[1]<1/12).length,0,'tile ends behind side glass have no vertical trim');
   assert.equal(tall.boxes.filter(b=>b[0]===slot&&b[4]-b[3]>1&&b[5]<1/12&&b[2]-b[1]<1/12).length,trim==='none'?0:trim==='metal'?4:2,'back tile above side glass has two exposed ends');
   assert.ok(tall.boxes.every(b=>b[1]>=-1e-6&&b[2]<=tall.w+1e-6));
  }
 }
});
await regression('Task50 shower slots, caps, frames and door at both tiers',async()=>{
 const {buildBathParts}=await import(file('static/twin/bath_parts.js')),{kitchenRun,showerDoorIn}=await import(file('static/twin/kitchen_runs.js'));
 for(const high of [true,false])for(const kind of ['walk_in','alcove','tub'])for(const against of [true,false])for(const side of ['left','right']){
  const e=kind==='tub'?{type:'tub',shower:'glass'}:{type:'shower',variant:kind,...(kind==='walk_in'?{front:'door',glass_side:side}:{})};
  const p=kitchenRun({kind:'bath',materials:{pan:{color:'#aaaaaa'}},elements:[{...e,tile_top:'glass',frame:'framed'}]}),w=p.elements[0].width_in/12;
  const f={elements:[{index:0,lo_ft:0,hi_ft:w}],line:{start:against?0:-1,end:against?w:w+1}};
  const draw=(p)=>{const boxes=[];buildBathParts({THREE,box:(...b)=>boxes.push(b),route:g=>g.dispose(),front(){},doors(){},fitted(){},cutCounter:()=>[],faucet(){}},{p,f,high,counts:{counters:0},wetTop:108});return boxes;};
  const boxes=draw(p),top=(kind==='tub'?84:kind==='walk_in'?76.5:80)/12;
  const tile=boxes.filter(b=>b[0]==='tile');assert.ok(tile.some(b=>Math.abs(b[4]-top)<1e-6));assert.ok(tile.some(b=>Math.abs(b[4]-b[3]-.5/12)<1e-6&&Math.abs(b[4]-top)<1e-6),'bullnose cap at tile edge');
  const glass=boxes.filter(b=>b[0]==='glass'),frame=boxes.filter(b=>b[0]==='frame');assert.ok(frame.length>=glass.length*3+1,'posts and bottoms per pane plus shared top rails');
  assert.ok(frame.every(b=>b[1]>=-1e-6&&b[2]<=w+1e-6),'all frame members stay inside the element x bounds');
  const rails=frame.filter(b=>Math.abs(b[4]-top)<1e-6&&Math.abs(b[4]-b[3]-1/12)<1e-6);
  const sideRails=rails.filter(b=>b[6]-b[5]>b[2]-b[1]);
  assert.equal(sideRails.length,kind==='tub'||against?0:2,'side rails only above side glass');
  if(kind==='tub'){assert.equal(rails.length,1);near(rails[0][2],w/2);near(rails[0][1],(against?.5:4.5)/12);}
  for(const g of glass){
   const front=g[2]-g[1]>g[6]-g[5];
   for(const [edge,k,sign] of [[front?g[1]:g[5],front?1:5,-1],[front?g[2]:g[6],front?2:6,1]])assert.ok(frame.some(b=>(b[k]-edge)*sign>0&&Math.abs(b[k]-edge-sign/192)<1e-6&&b[3]<g[3]&&Math.abs(b[4]-(g[4]+1/192-1/12))<1e-6),'post outer face strictly beyond glass end');
   assert.ok(frame.some(b=>b[4]>g[4]&&Math.abs(b[4]-g[4]-1/192)<1e-6&&Math.abs(b[4]-b[3]-1/12)<1e-6&&b[1]<=g[1]+1e-6&&b[2]>=g[2]-1e-6&&b[5]<=g[5]+1e-6&&b[6]>=g[6]-.7/12),'top rail strictly above glass');
   assert.ok(frame.some(b=>b[3]<g[3]&&Math.abs(g[3]-b[3]-1/192)<1e-6&&Math.abs(b[4]-b[3]-1/12)<1e-6),'bottom rail strictly below glass');
  }
  if(kind==='walk_in'){
   const front=glass.filter(b=>b[2]-b[1]>.4/12&&Math.abs(b[6]-p.elements[0].depth_in/12)<1e-6);assert.equal(front.length,2);assert.ok(front.some(b=>Math.abs(b[2]-b[1]+2/192-showerDoorIn(f.elements[0],f)/12)<1e-6),'member bounds retain shared swing width');
  }
  if(kind!=='tub')assert.ok(boxes.some(b=>b[0]==='pan'&&b[3]===0));
  const plain=structuredClone(p);delete plain.elements[0].frame;delete plain.materials.pan;
  const unframed=draw(plain);assert.equal(unframed.filter(b=>b[0]==='frame'||b[0]==='pan').length,0);
  const oldGlass=unframed.filter(b=>b[0]==='glass');assert.equal(glass.length,oldGlass.length);
  glass.forEach((g,i)=>{const old=oldGlass[i],front=old[2]-old[1]>old[6]-old[5];for(let k=1;k<=6;k++)near(g[k],old[k]+(k===3||front&&k===1||!front&&k===5?1/192:k===4||front&&k===2||!front&&k===6?-1/192:0));});
  if(kind!=='tub')assert.ok(unframed.some(b=>b[0]==='tile'&&b[3]===0&&b[4]<=2/12));
  if(high)assert.ok(unframed.filter(b=>b[0]==='hardware').length>boxes.filter(b=>b[0]==='hardware').length,'frameless clamps and hinges dropped');
 }
});
await regression('Task50 back filler position, spout and model orientation at both tiers',async()=>{
 const {buildFreestandingTub}=await import(file('static/twin/bath_parts.js')),{kitchenRun}=await import(file('static/twin/kitchen_runs.js'));
 for(const high of [true,false]){
  const p=kitchenRun({kind:'bath_floor',elements:[{type:'freestanding_tub',filler:'back'}]}),boxes=[],routes=[];
  buildFreestandingTub({THREE,box:(...b)=>boxes.push(b),route:(g,s)=>{if(s==='hardware')routes.push(g);else g.dispose();},fitted(){}},{p,high});
  if(high){const g=routes[0];g.computeBoundingBox();near((g.boundingBox.min.x+g.boundingBox.max.x)/2,66/24);near((g.boundingBox.min.z+g.boundingBox.max.z)/2,-.5);const tip=routes[2];tip.computeBoundingBox();assert.ok(tip.boundingBox.max.z>3/12);}
  else{const pipe=boxes[0],spout=boxes[1];near((pipe[1]+pipe[2])/2,66/24);near((pipe[5]+pipe[6])/2,-.5);assert.ok(spout[6]>=4/12);}
  routes.forEach(g=>g.dispose());
  p.elements[0].faucet_model='demo-model';let args;buildFreestandingTub({THREE,box(){},route:g=>g.dispose(),fitted:(...a)=>args=a},{p,high});assert.ok(args);near(args[3]-args[2],6/12);near(args[6],-7/12);near(args[7],4/12);
 }
});
await regression('Task50 conditional bake markers',async()=>{
 const stamp=p=>keyInputs({plan:p}).generator,base=plan([{type:'shower',variant:'walk_in'}],{kind:'bath'});
 assert.ok(stamp(base).includes('+shower-frame-3'));const dry=plan([{type:'vanity'}],{kind:'bath'});assert.ok(!stamp(dry).includes('+shower-frame-3'));assert.ok(!stamp(base).includes('+tub-back-filler-1'));
 for(const patch of [{tile_top:'glass'},{frame:'framed'},{frame:'semi'},{trim:'metal'},{trim:'none'},{front:'door'}]){const q=structuredClone(base);Object.assign(q.buildings[0].runs[0].elements[0],patch);assert.ok(stamp(q).includes('+shower-frame-3'));q.buildings[0].runs[0].state='proposal';assert.ok(!stamp(q).includes('+shower-frame-3'));}
 const q=structuredClone(base);q.buildings[0].runs[0].materials={pan:{color:'#aaaaaa'}};assert.ok(stamp(q).includes('+shower-frame-3'));
 const tub=plan([{type:'freestanding_tub',filler:'back'}],{kind:'bath_floor',host:{floor:'room'},at:[15,12]});assert.ok(stamp(tub).includes('+tub-back-filler-1'));tub.buildings[0].runs[0].elements[0].filler='left';assert.ok(!stamp(tub).includes('+tub-back-filler-1'));
});
await regression('Task50 overlapping end cabinets leave no rear bay',async()=>{
 for(const tier of ['high','low'])for(const custom of [false,true]){
  const p=plan([{type:'base',width_in:24}],{kind:'island',host:{floor:'room'},at:[15,12],faces:'both',back:{depth_in:12,...(custom?{elements:[{type:'base',width_in:9}]}:{})},ends:{left:'cabinet',right:'cabinet',depth_in:15}});
  const o=await build(p,tier),rear=source(o).flatMap(x=>{const a=x.geometry.attributes.position;return Array.from(a.array);});assert.ok(rear.every(Number.isFinite));
  // Automatic and hand-set rows must both omit the impossible rear cabinet.
  const other=structuredClone(p);other.buildings[0].runs[0].back={depth_in:12};const prior=await build(other,tier);assert.equal(tris(source(o)),tris(source(prior)));
 }
});
await regression('Task57 demo bench and fixture costs keep the existing draws',async()=>{
 const {kitchenStats}=await import(file('static/twin/kitchen_cost.js'));
 for(const tier of ['high','low']){
  const after=kitchenStats((await build(config.showerOptionsDemo,tier)).root,{tier});
  const before={draws:10,triangles:tier==='high'?4670:1944};
  assert.equal(after.draws,before.draws);
  const plain=structuredClone(config.showerOptionsDemo);for(const r of plain.buildings[0].runs||[])for(const e of r.elements||[]){delete e.bench;delete e.fixtures;}
  const withoutParts=kitchenStats((await build(plain,tier)).root,{tier});assert.equal(after.draws,withoutParts.draws,'new parts add no draws');
  console.log('TASK57_DEMO_COST '+JSON.stringify({shot:'twin-bath-shower',tier,before,withoutParts,after}));
 }
});
await regression('Task50 wet demo cost',async()=>{
 const {kitchenStats}=await import(file('static/twin/kitchen_cost.js'));
 for(const tier of ['high','low']){const base=await build(config.wetBathDemo,tier),o=await build(config.showerOptionsDemo,tier),before=kitchenStats(base.root,{tier}),after=kitchenStats(o.root,{tier});console.log('TASK50_DEMO_COST '+JSON.stringify({shot:['twin-bath-shower','twin-bath-tub'],tier,before,after}));assert.equal(after.draws-before.draws,2,'pan and frame each add one draw');}
});
await regression('Rear spans below six inches omit automatic and custom cabinets at both tiers',async()=>{
 for(const tier of ['high','low'])for(const width of [24,24.125,25,29.999,30])for(const custom of [false,true]){
  const p=plan([{type:'base',width_in:width}],{kind:'island',host:{floor:'room'},at:[15,12],faces:'both',back:{depth_in:12,...(custom?{elements:[{type:'base',width_in:9}]}:{})},ends:{left:'cabinet',right:'shelves',depth_in:12}});
  const o=await build(p,tier),rear=islandLocalTriangles(o,p,'doors').filter(t=>t.n[2]>.99&&Math.abs(t.c[2]-3)<1e-4&&t.c[0]>1+1e-6&&t.c[0]<(width-12)/12-1e-6);
  assert.equal(rear.length>0,width>=30,'six inches is the minimum rear cabinet span');
  assert.ok(source(o).every(x=>Array.from(x.geometry.attributes.position.array).every(Number.isFinite)));
 }
});
await regression('Task50 tile height and door alone add no draws',async()=>{
 const {kitchenStats}=await import(file('static/twin/kitchen_cost.js'));
 for(const tier of ['high','low']){
  const p=plan([{type:'shower',variant:'walk_in'}],{kind:'bath'}),base=kitchenStats((await build(p,tier)).root,{tier});
  for(const patch of [{tile_top:'glass'},{front:'door'},{tile_top:'glass',front:'door'}]){const q=structuredClone(p);Object.assign(q.buildings[0].runs[0].elements[0],patch);assert.equal(kitchenStats((await build(q,tier)).root,{tier}).draws,base.draws);}
  const shared=structuredClone(p);shared.buildings[0].runs[0].materials={tile:{color:'#334455'},hardware:{color:'#112233'}};
  const before=kitchenStats((await build(shared,tier)).root,{tier});shared.buildings[0].runs[0].elements[0].frame='framed';shared.buildings[0].runs[0].materials.pan={color:'#334455'};shared.buildings[0].runs[0].materials.frame={color:'#112233'};
  assert.equal(kitchenStats((await build(shared,tier)).root,{tier}).draws,before.draws+2,'pan and frame retain independent draws even when their finishes match tile and hardware');
  for(const filler of ['left','back']){const q=plan([{type:'freestanding_tub',filler}],{kind:'bath_floor',host:{floor:'room'},at:[15,12]}),stats=kitchenStats((await build(q,tier)).root,{tier});assert.equal(stats.draws,2);assert.equal(stats.triangles,tier==='high'?780:152);}
 }
});
await regression('Task47 turned pantry, upper filler, hutch and conditional bake markers',async()=>{
 const {kitchenRun,upperBottom,runFit}=await import(file('static/twin/kitchen_runs.js'));
 for(const tier of ['high','low']){
  for(const index of [0,1])for(const side of ['left','right'])for(const stacked of [false,true]){
   const elements=[{type:'base',width_in:24},{type:'base',width_in:24}];elements[index]={type:'pantry',width_in:9,faces:'end',upper:{type:stacked?'stacked':'none'}};
   const p=plan(elements);if(side==='right'){const wall=p.buildings[0].walls[0];[wall.from,wall.to]=[wall.to,wall.from];p.buildings[0].runs[0].host.side=side;p.buildings[0].runs[0].at=10;}
   const o=await build(p,tier),f=runFrame(p.buildings[0],p.buildings[0].runs[0]),s=f.elements[index],sign=(index===0?1:-1)*(side==='left'?1:-1),edge=sign>0?s.hi_ft:s.lo_ft;
   const ts=localTriangles(o,p,'doors'),end=ts.filter(t=>t.n[0]*sign>.99&&Math.abs(t.c[0]-edge)<1e-4);
   assert.ok(end.some(t=>t.c[1]<4.5),'end door');assert.equal(end.some(t=>t.c[1]>8),stacked,'turned topper');
    const carcass=localTriangles(o,p,'box').filter(t=>t.n[0]*sign>.99&&t.c[0]>s.lo_ft-1e-4&&t.c[0]<s.hi_ft+1e-4);
    assert.ok(carcass.length,'outward gable exists behind door');
    assert.ok(!carcass.some(t=>t.v.every(v=>Math.abs(v[0]-edge)<1e-4)),'no box face on outward door plane');
    const gablePlane=Math.max(...carcass.map(t=>t.c[0]*sign));near(gablePlane,edge*sign-.75/12);
    if(tier==='high'){
    const fields=ts.filter(t=>t.n[0]*sign>.99&&Math.abs(t.c[0]*sign-(edge*sign-.25/12))<1e-4);
    assert.ok(fields.some(t=>t.c[1]<7.5),'shaker field on main door');
    assert.equal(fields.some(t=>t.c[1]>8),stacked,'shaker field on turned topper');
    assert.ok(fields.every(t=>t.c[0]*sign>gablePlane),'shaker fields outside gable');
    }
   assert.ok(ts.some(t=>t.n[2]>.99&&t.c[0]>s.lo_ft&&t.c[0]<s.hi_ft&&Math.abs(t.c[2]-2)<1e-4),'finished room panel');
   const handles=localTriangles(o,p,'hardware').filter(t=>t.c[0]*sign>edge*sign);
   assert.equal(handles.length>0,tier==='high');if(tier==='high'){
     assert.ok(handles.every(t=>Math.abs(t.c[2]-1)<.25),'paired pulls meet in middle of turned face');
     for(const upper of stacked?[false,true]:[false]){
      const pulls=handles.filter(t=>(t.c[1]>=7.5)===upper);
      assert.equal(pulls.length,20,'two bar pulls per tier (back faces sit on the door plane)');
      assert.ok(pulls.some(t=>t.c[2]<1)&&pulls.some(t=>t.c[2]>1),'pulls straddle centre seam');
     }
    const main=handles.filter(t=>t.c[1]<7.5).flatMap(t=>t.v),centre=(Math.min(...main.map(v=>v[1]))+Math.max(...main.map(v=>v[1])))/2;
    assert.ok(centre>=36/12&&centre<=48/12,'main pantry pull at reachable height');
    const frontPlan=structuredClone(p),frontElement=frontPlan.buildings[0].runs[0].elements[index];delete frontElement.faces;frontElement.upper={type:'none'};
    const front=await build(frontPlan,tier),frontHandles=localTriangles(front,frontPlan,'hardware').filter(t=>t.c[0]>s.lo_ft&&t.c[0]<s.hi_ft&&t.v.every(v=>v[1]<3.75)).flatMap(t=>t.v);
    near(centre,(Math.min(...frontHandles.map(v=>v[1]))+Math.max(...frontHandles.map(v=>v[1])))/2);
    }
  }
  const p=plan([{type:'filler',width_in:3,variant:'fluted'}],{style:{crown:true}}),o=await build(p,tier);
  const ts=localTriangles(o,p,'doors').filter(t=>t.c[1]>4.5),vs=ts.flatMap(t=>t.v);
  near(Math.min(...vs.map(v=>v[1])),4.5);near(Math.max(...vs.map(v=>v[1])),7.5);
  near(Math.min(...vs.map(v=>v[2])),0);near(Math.max(...vs.map(v=>v[2])),tier==='high'?1+.25/12:1);
  assert.ok(ts.some(t=>Math.abs(t.n[0])>.99&&t.v.some(v=>v[2]<.01)),'open side returns');
  const stacked=plan([{type:'base',upper:{type:'stacked'}},{type:'filler',width_in:3}]),so=await build(stacked,tier),sf=runFrame(stacked.buildings[0],stacked.buildings[0].runs[0]).elements[1];
  near(Math.max(...localTriangles(so,stacked,'doors').filter(t=>t.c[0]>sf.lo_ft&&t.c[0]<sf.hi_ft).flatMap(t=>t.v.map(v=>v[1]))),9);
  for(const type of ['cabinet','glass','stacked']){
   const base=plan([{type:'base',width_in:30,upper:{type,...(type==='stacked'?{glass:'both'}:{})}}],{style:{crown:true,door:'glass'}}),hp=structuredClone(base);hp.buildings[0].runs[0].elements[0].upper.hutch=true;
   const plain=await build(base,tier),ho=await build(hp,tier),parsed=kitchenRun(hp.buildings[0].runs[0]);near(upperBottom(parsed,parsed.elements[0]),54);
   const key=t=>JSON.stringify(t.v.map(v=>v.map(x=>Math.round(x*1e4))));
   for(const slotName of ['box','doors','glass','hardware']){
    const ordinary=localTriangles(plain,base,slotName).filter(t=>t.v.every(v=>v[1]>=4.5-1e-4)).map(key).sort(),actual=localTriangles(ho,hp,slotName).filter(t=>t.v.every(v=>v[1]>=4.5-1e-4)&&t.c[1]>4.5+1e-4).map(key).sort();
    // The counter top panel shares the upper bottom plane; exclude that plane in both sets.
    assert.deepEqual(actual,localTriangles(plain,base,slotName).filter(t=>t.v.every(v=>v[1]>=4.5-1e-4)&&t.c[1]>4.5+1e-4).map(key).sort(),type+' preserves upper');
   }
   const counter=localTriangles(ho,hp,'doors').filter(t=>t.c[1]>3&&t.c[1]<4.5);assert.ok(counter.length);assert.ok(counter.flatMap(t=>t.v).every(v=>v[2]<=1+1e-4));
   assert.ok(!localTriangles(ho,hp,'glass').some(t=>t.c[1]>3&&t.c[1]<4.5),'counter doors solid');assert.equal(slot(ho,'backsplash').length,0);
  }
  const low=plan([{type:'base',upper:{type:'cabinet',hutch:true}}],{uppers:{bottom_in:41}}),lo=await build(low,tier);
  assert.ok(!localTriangles(lo,low,'doors').some(t=>t.c[1]>3&&t.c[1]<41/12),'no counter cabinet under 6 in');
  for(const width of [21,22]){
   const plain=plan([{type:'base',width_in:width}]),hutch=structuredClone(plain);hutch.buildings[0].runs[0].elements[0].upper={type:'cabinet',hutch:true};
   assert.equal(countFronts(await build(hutch,tier))-countFronts(await build(plain,tier)),width===21?1:2,'counter door pair threshold');
  }
  const windowPlan=plan([{type:'base',width_in:36,upper:{type:'cabinet',hutch:true}}]);windowPlan.buildings[0].openings=[{id:'low-window',kind:'window',wall:'south',at:18.5,width:1,sill:3.5,head:4.4}];
  const plainWindow=structuredClone(windowPlan);delete plainWindow.buildings[0].runs[0].elements[0].upper.hutch;
  const hutchWindow=await build(windowPlan,tier),normalWindow=await build(plainWindow,tier),upperKey=t=>JSON.stringify(t.v.map(v=>v.map(n=>Math.round(n*1e4))));
  for(const s of ['box','doors','hardware'])assert.deepEqual(localTriangles(hutchWindow,windowPlan,s).filter(t=>t.c[1]>4.5+1e-4).map(upperKey).sort(),localTriangles(normalWindow,plainWindow,s).filter(t=>t.c[1]>4.5+1e-4).map(upperKey).sort(),'low window preserves upper');
  for(const t of localTriangles(hutchWindow,windowPlan,'doors'))assert.ok(!(t.c[0]>18&&t.c[0]<19&&t.c[1]>3.5&&t.c[1]<4.4),'window cuts counter cabinet');
  const chimney=plan([{type:'base',width_in:30,upper:{type:'cabinet',hutch:true}},{type:'range',width_in:36,upper:{type:'chimney_hood'}},{type:'base',width_in:30}]),co=await build(chimney,tier);
  const canopySide=localTriangles(co,chimney,'backsplash').filter(t=>t.c[0]>17.5&&t.c[0]<17.75);assert.ok(canopySide.length);near(Math.min(...canopySide.flatMap(t=>t.v.map(v=>v[1]))),3);
 }
 const features=[['+run-end-turn-2',[{type:'pantry',faces:'end',width_in:9}],{}],['+run-filler-upper-1',[{type:'filler'}],{}],['+hutch-upper-1',[{type:'base',upper:{type:'cabinet',hutch:true}}],{}],['+island-end-behind-4',[{type:'base'}],{kind:'island',host:{floor:'room'},at:[12,12],ends:{left:'cabinet'}}],['+island-doors-21-1',[{type:'base'}],{kind:'island',host:{floor:'room'},at:[12,12],ends:{left:'cabinet'}}],['+island-doors-21-1',[{type:'base'}],{kind:'island',host:{floor:'room'},at:[12,12],faces:'both'}]];
 for(const [marker,e,extra] of features){
  assert.ok(!keyInputs({plan:plan()}).generator.includes(marker));
  const p=plan(e,extra);assert.ok(keyInputs({plan:p}).generator.includes(marker));p.buildings[0].runs[0].state='ghost';assert.ok(!keyInputs({plan:p}).generator.includes(marker));
  p.buildings[0].runs[0].state='proposal';assert.ok(!keyInputs({plan:p}).generator.includes(marker));delete p.buildings[0].runs[0].state;p.buildings[0].runs[0].elements[0].width_in=-1;assert.ok(!keyInputs({plan:p}).generator.includes(marker));
 }
 assert.ok(!keyInputs({plan:plan([{type:'filler',upper:{type:'cabinet'}}])}).generator.includes('+run-filler-upper-1'));
});
await regression('turned pantry body and topper split at the front-facing door threshold',async()=>{
 const {SIZES}=await import(file('static/twin/kitchen_runs.js')),saved=SIZES.base_depth_in;
 try{
  for(const tier of ['high','low'])for(const depth of [20,21,24]){
   // Kitchens currently default to 24 in; vary the shared size to exercise the face-width threshold.
   SIZES.base_depth_in=depth;
   const p=plan([{type:'pantry',width_in:9,faces:'end',upper:{type:'stacked'}}],{style:{door:'slab'}}),o=await build(p,tier);
   const n=depth<=21?1:2,ts=localTriangles(o,p,'doors').filter(t=>t.n[0]>.99&&Math.abs(t.c[0]-20)<1e-4&&t.v.some(v=>v[2]<(depth-.75)/12-1e-4));
   assert.equal(countFronts(o),2*n,'body and topper door count');
   for(const upper of [false,true])assert.equal(ts.filter(t=>(t.c[1]>=7.5)===upper).length,n*2,'each tier splits independently');
   assert.equal(slot(o,'hardware').length>0,tier==='high','Low preserves flat fronts without pulls');
  }
 }finally{SIZES.base_depth_in=saved;}
});
await regression('turned pantry demo cost stays in existing material slots',async()=>{
 const {kitchenStats}=await import(file('static/twin/kitchen_cost.js'));
 for(const tier of ['high','low']){
  const o=await build(config.endPantryDemo,tier),stats=kitchenStats(o.root,{tier});
  console.log('END_PANTRY_COST '+JSON.stringify(stats));
  assert.deepEqual(stats,{triangles:tier==='high'?2832:1032,draws:tier==='high'?6:5,tier});
 }
});
await regression('outside-corner pantry fits flush and colours only a real overrun red',async()=>{
 const {runFit,runSlideAt}=await import(file('static/twin/kitchen_runs.js'));
 for(const tier of ['high','low'])for(const side of ['left','right'])for(const faces of ['front','end']){
  const p=plan([{type:'pantry',width_in:9,faces,upper:{type:'none'}}],{at:32+2/12});
  const b=p.buildings[0],r=b.runs[0];
  b.rooms[0].polygon=b.levels[0].outline=[[0,-28],[34,-28],[34,28],[0,28]];
  b.walls=[{id:'south',level:'L',from:[0,0],to:[32,0],height:9,thickness:4/12},
   {id:'return',level:'L',from:[32,0],to:[32,side==='left'?-4:4],height:9,thickness:4/12}];
  r.host.side=side;if(side==='right')r.at-=9/12;
  const f=runFrame(b,r);near(f.line.end,32+2/12);
  near(runSlideAt(r,f,100),r.at);
  assert.ok(!runFit(b,r).some(i=>i.kind==='wall_end'));
  assert.equal(slot(await build(p,tier),'red').length,0,'flush pantry stays clear at either orientation');
  r.at+=.5/12;
  assert.deepEqual(runFit(b,r).filter(i=>i.kind==='wall_end'),[{element:0,kind:'wall_end',overrun_in:.5,message:'Pantry runs 0.5 in past the wall end.'}]);
  const red=slot(await build(p,tier),'red');assert.ok(red.length);
  assert.ok(verts(red).every(v=>v[0]>=32+2/12-1e-4),'red starts at the actual outer edge');
 }
});
await regression('Task47 filler returns beside open uppers and covered neighbours',async()=>{
 for(const tier of ['high','low'])for(const type of ['none','hood','floating_shelf','cabinet','glass','shelf','stacked','filler','niche','microwave','pantry']){
  const neighbour=type==='pantry'?{type:'pantry',width_in:24}:{type:['hood','microwave'].includes(type)?'range':type==='filler'?'filler':'base',width_in:24,upper:{type}};
  const p=plan([structuredClone(neighbour),{type:'filler',width_in:3},structuredClone(neighbour)]),o=await build(p,tier),s=runFrame(p.buildings[0],p.buildings[0].runs[0]).elements[1];
  const returns=localTriangles(o,p,'doors').filter(t=>t.v.every(v=>v[0]>=s.lo_ft-1e-4&&v[0]<=s.hi_ft+1e-4)&&t.c[1]>4.5&&t.c[2]<.8&&Math.abs(t.n[0])>.99);
  const open=['none','hood','floating_shelf'].includes(type);
  for(const edge of [s.lo_ft,s.hi_ft])assert.equal(returns.some(t=>Math.abs(t.c[0]-edge)<1e-4),open,type+' filler return');
 }
});
await regression('Freestanding tub shells, filler and model boxes at both tiers',async()=>{
 const {buildFreestandingTub}=await import(file('static/twin/bath_parts.js')),{kitchenRun}=await import(file('static/twin/kitchen_runs.js'));
 for(const high of [true,false])for(const variant of ['oval','slipper'])for(const filler of ['left','right','none']){
  const p=kitchenRun({kind:'bath_floor',elements:[{type:'freestanding_tub',variant,filler}]}),out=[],boxes=[],fits=[];
  const ctx={THREE,box:(...a)=>boxes.push(a),route:(g,slot)=>out.push({g,slot}),fitted:(...a)=>fits.push(a)};
  buildFreestandingTub(ctx,{p,high});
  assert.equal(out.filter(o=>o.slot==='fixture').length,1);const g=out[0].g;
  assert.equal(g.userData.tubSegments,high?32:8);g.computeBoundingBox();near(g.boundingBox.min.x,0);near(g.boundingBox.max.x,66/12);near(g.boundingBox.max.z-g.boundingBox.min.z,32/12);near(g.boundingBox.max.y,(variant==='slipper'?30:23)/12);
  const n=high?32:8,rings=high?9:8,normal=g.attributes.normal,pos=g.attributes.position,uv=g.attributes.uv;
  for(let k=0;k<rings;k++)for(const axis of ['X','Y','Z'])near(normal['get'+axis](k*(n+1)),normal['get'+axis](k*(n+1)+n));
  // The backrest is away from the filler, or on the right with no filler.
  const rim=(high?4:3)*(n+1),left=pos.getY(rim+n/2),right=pos.getY(rim);
  near(left,(variant==='slipper'&&filler==='right'?30:23)/12);
  near(right,(variant==='slipper'&&filler!=='right'?30:23)/12);
  // Each column follows the same ellipse normal angle at either tier.
  for(let j=0;j<n;j++){
   const t=j/n*Math.PI*2,x=(pos.getX(2*(n+1)+j)-33/12)/(33/12)**2,z=(pos.getZ(2*(n+1)+j)-16/12)/(16/12)**2;
   near(x*Math.sin(t)-z*Math.cos(t),0);
  }
  // High has a half-inch roll; Low keeps the existing simpler rim.
  if(high)for(const [k,inset,y] of [[3,.146,22.854],[4,.5,23],[5,.854,22.854],[6,1,22.5]]){
   near(pos.getX(k*(n+1)),(66-inset)/12);
   if(variant==='oval')near(pos.getY(k*(n+1)),y/12);
  }
  const bowl=(rings-2)*(n+1);near(pos.getX(bowl),33/12*(1+.80));near(pos.getZ(bowl+n/4),16/12*(1+.76));
  if(variant==='oval')near(pos.getY(bowl),6/12);
  // UV distances are feet, with a duplicate seam at the full perimeter.
  for(let k=0;k<rings;k++){
   const start=k*(n+1);near(uv.getX(start),0);
   for(let j=0;j<=n;j++){
    const i=start+j;near(uv.getY(i),pos.getY(i));
    if(j)near(uv.getX(i)-uv.getX(i-1),Math.hypot(pos.getX(i)-pos.getX(i-1),pos.getY(i)-pos.getY(i-1),pos.getZ(i)-pos.getZ(i-1)));
   }
  }
  // The floor fan owns its edge vertices, so shell smoothing cannot tilt it.
  const floorStart=g.index.getX(g.index.count-3*n+2),shellFloor=(rings-1)*(n+1);
  assert.ok(floorStart>=rings*(n+1));
  for(let j=0;j<=n;j++){
   for(const axis of ['X','Y','Z'])near(pos['get'+axis](floorStart+j),pos['get'+axis](shellFloor+j));
   near(normal.getX(floorStart+j),0);near(normal.getY(floorStart+j),1);near(normal.getZ(floorStart+j),0);
  }
  assert.equal(boxes.length+out.filter(o=>o.slot==='hardware').length>0,filler!=='none');
  if(filler!=='none'){
   const positions=boxes.filter(b=>b[0]==='hardware').map(b=>(b[1]+b[2])/2).concat(out.filter(o=>o.slot==='hardware').map(o=>{o.g.computeBoundingBox();return (o.g.boundingBox.min.x+o.g.boundingBox.max.x)/2;}));
   assert.ok(positions.some(x=>filler==='left'?x<0:x>66/12));
  }
  for(const o of out)o.g.dispose();
  p.elements[0].model='tub-model';p.elements[0].faucet_model='filler-model';out.length=boxes.length=0;
  buildFreestandingTub(ctx,{p,high});assert.equal(out.filter(o=>o.slot==='fixture').length,0);
  assert.deepEqual(fits[0].slice(0,2),['tub-model','0:tub']);[0,66/12,0,23/12,0,32/12].forEach((v,i)=>near(fits[0][i+2],v));
  assert.equal(fits.length,filler==='none'?1:2);
  if(filler!=='none'){const a=fits[1];assert.equal(a[0],'filler-model');near(a[5],38/12);assert.equal(a.at(-1),'hardware');}
  const q=plan([{type:'freestanding_tub',variant,filler}],{kind:'bath_floor',host:{floor:'room'},at:[15,12],rotation:37}),o=await build(q,high?'high':'low');
  assert.equal(slot(o,'fixture').length,1);assert.equal(slot(o,'hardware').length,filler==='none'?0:1);assert.equal(slot(o,'red').length,0);
 }
});
await regression('7a bath procedural fingerprints match HEAD at High and Low',async()=>{
 const {buildBathParts}=await import(file('static/twin/bath_parts.js')),{kitchenRun,BATH_TYPES}=await import(file('static/twin/kitchen_runs.js'));
 for(const high of [true,false]){
  const out=[],take=name=>(...v)=>out.push([name,...v]);
  for(const type of ['vanity','vessel_vanity','drawers','tower','knee','filler'])for(const variant of BATH_TYPES[type].variants.length?BATH_TYPES[type].variants:[null]){
   const e={type,...(variant?{variant}:{})},p=kitchenRun({kind:'bath',elements:[e]}),width=p.elements[0].width_in/12;
   buildBathParts({THREE,box:take('box'),route:(g,slot)=>{out.push([slot,Array.from(g.attributes.position.array)]);g.dispose();},front:take('front'),doors:take('doors'),fitted:take('fitted'),cutCounter:rects=>rects,faucet:(_box,...args)=>out.push(['faucet',...args])},
    {p,f:{elements:[{index:0,lo_ft:0,hi_ft:width}]},high,counts:{counters:0}});
  }
  const hash=createHash('sha256').update(JSON.stringify(out,(_k,v)=>typeof v==='number'?Math.round(v*1e6)/1e6:v)).digest('hex');
  assert.equal(hash,high?'88c0b5f474b5a0757e15818a53e8e214c094d27366b9d74a81e4ad87b5490f6b':'fef63ff484607585aaccb06f2a0e8c3555daf480efcc9b9d9ec18c08762be2d0');
 }
});
await regression('Bath types, basins, floating fronts, uppers, slots and fit at both tiers',async()=>{
 const {BATH_TYPES,runFit}=await import(file('static/twin/kitchen_runs.js'));
 for(const tier of ['high','low']){
  for(const type of Object.keys(BATH_TYPES)){
   const p=plan([{type}],{kind:'bath'}),o=await build(p,tier);
   assert.ok(source(o).length,type+' is drawn');assert.equal(slot(o,'appliance').length,0);
   assert.equal(slot(o,'fixture').length,['vanity','vessel_vanity','toilet','tub'].includes(type)?1:0);
   assert.equal(slot(o,'mirror').length,['vanity','vessel_vanity','knee'].includes(type)?1:0);
   for(const name of ['fixture','mirror'])for(const row of slot(o,name)){
    assert.equal(row.material.map,null);near(row.material.roughness,name==='mirror'?.03:.2);
    near(row.material.metalness,name==='mirror'?1:0);
   }
  }
  const p=plan([{type:'vanity',width_in:72,sinks:2}],{kind:'bath'}),o=await build(p,tier);
  const f=runFrame(p.buildings[0],p.buildings[0].runs[0]),s=f.elements[0],ct=34/12,cz=11.5/12;
  const counter=localTriangles(o,p,'counter');
  for(const x of [s.lo_ft+1.5,s.lo_ft+4.5]){
   assert.ok(localTriangles(o,p,'fixture').some(t=>Math.abs(t.c[0]-x)<.71),'basin at quarter');
   assert.ok(!counter.some(t=>t.n[1]>.9&&Math.abs(t.c[0]-x)<.4&&Math.abs(t.c[2]-cz)<.3),'counter cut');
   assert.ok(!localTriangles(o,p,'box').some(t=>t.c[1]>(34-2.25)/12-1e-4&&t.n[1]>.9&&Math.abs(t.c[0]-x)<.4&&Math.abs(t.c[2]-cz)<.3),'carcass top clears basin interior');
  }
  const floating=plan([{type:'vanity',variant:'floating'}],{kind:'bath'}),fo=await build(floating,tier);
  near(Math.min(...localTriangles(fo,floating,'box').flatMap(t=>t.v.map(v=>v[1]))),1);
  for(const variant of ['counter','floor']){
   const q=plan([{type:'tower',variant}],{kind:'bath'}),qo=await build(q,tier);
   near(Math.max(...localTriangles(qo,q,'box').flatMap(t=>t.v.map(v=>v[1]))),7);
   assert.equal(slot(qo,'counter').length,variant==='floor'?0:1);
  }
  for(const [type,extra] of [['mirror',{}],['mirror',{frame:'framed'}],['medicine',{mount:'surface'}],['medicine',{mount:'recessed'}],['shelf',{}]]){
   const q=plan([{type:'knee',upper:{type,...extra}}],{kind:'bath'}),qo=await build(q,tier);
   if(type==='shelf'){near(Math.max(...localTriangles(qo,q,'box').flatMap(t=>t.v.map(v=>v[1]))),59.5/12);continue;}
   const mv=localTriangles(qo,q,'mirror').flatMap(t=>t.v),sf=runFrame(q.buildings[0],q.buildings[0].runs[0]).elements[0];
   near(Math.min(...mv.map(v=>v[1])),40/12);near((Math.min(...mv.map(v=>v[0]))+Math.max(...mv.map(v=>v[0])))/2,(sf.lo_ft+sf.hi_ft)/2);
   if(extra.frame==='framed')assert.ok(localTriangles(qo,q,'hardware').length,'frame');
  }
  const vessel=plan([{type:'vessel_vanity'}],{kind:'bath'}),vo=await build(vessel,tier);
  assert.ok(localTriangles(vo,vessel,'counter').some(t=>t.n[1]>.9&&t.c[2]>.5&&t.c[2]<1.5),'vessel counter uncut');
  near(Math.max(...localTriangles(vo,vessel,'fixture').flatMap(t=>t.v.map(v=>v[1]))),39/12);
  const win=plan([{type:'vanity'}],{kind:'bath'});win.buildings[0].openings=[{id:'win',wall:'south',kind:'window',at:18.5,width:4,sill:3.5,head:7}];
  assert.ok(runFit(win.buildings[0],win.buildings[0].runs[0]).some(i=>i.kind==='window'));
  assert.ok(slot(await build(win,tier),'red').length,'mirror crossing window draws red');
  const warning=plan([{type:'vanity'}],{kind:'bath'});warning.buildings[0].runs.push({id:'run:1',kind:'island',host:{floor:'room'},at:[18.5,4],elements:[{type:'base',width_in:36}]});
  assert.equal(runFit(warning.buildings[0],warning.buildings[0].runs[0]).find(i=>i.kind==='clearance')?.message,'Under 21 in of space in front of the vanity.');
  assert.equal(slot(await build(warning,tier),'red').length,0,'clearance never red');
  const plate=plan([{type:'toilet',variant:'wall_hung',upper:{type:'medicine'}}],{kind:'bath'});
  assert.ok(runFit(plate.buildings[0],plate.buildings[0].runs[0]).some(i=>i.kind==='clearance'&&i.message==='The medicine cabinet covers the flush plate.'));
  assert.equal(slot(await build(plate,tier),'red').length,0,'flush plate warning stays card-only');
 }
});
await regression('Wet fixtures variants, interrupted counters, tile and glass at both tiers',async()=>{
 for(const tier of ['high','low'])for(const [type,variant] of [['toilet','floor'],['toilet','wall_hung'],['tub','alcove'],['tub','drop_in'],['shower','alcove'],['shower','walk_in']]){
  const p=plan([{type:'vanity'},{type,variant},{type:'vanity'}],{kind:'bath'}),o=await build(p,tier);
  const f=runFrame(p.buildings[0],p.buildings[0].runs[0]),s=f.elements[1];
  assert.ok(!localTriangles(o,p,'counter').some(t=>t.c[0]>s.lo_ft+1e-4&&t.c[0]<s.hi_ft-1e-4),'counter and splash stop');
  assert.equal(slot(o,'tile').length,type==='toilet'?0:1);
  assert.equal(slot(o,'glass').length,type==='shower'?1:0);
  if(type==='shower')near(Math.max(...localTriangles(o,p,'tile').flatMap(t=>t.v.map(v=>v[1]))),9);
 }
 for(const tier of ['high','low'])for(const glass_side of ['left','right']){
  const p=plan([{type:'shower',variant:'walk_in',glass_side}],{kind:'bath'}),o=await build(p,tier),f=runFrame(p.buildings[0],p.buildings[0].runs[0]);
  const xs=localTriangles(o,p,'glass').flatMap(t=>t.v.map(v=>v[0]));
  near(Math.min(...xs),f.elements[0].lo_ft);near(Math.max(...xs),f.elements[0].hi_ft);
 }
 const {buildBathParts}=await import(file('static/twin/bath_parts.js')), {kitchenRun}=await import(file('static/twin/kitchen_runs.js'));
 for(const high of [true,false])for(const [type,variant,h,d] of [['toilet','floor',30,28],['toilet','wall_hung',16,22],['tub','alcove',15,30],['tub','drop_in',22,26],['shower','walk_in',6,6]]){
  const p=plan([{type,variant,model:'model'}],{kind:'bath'}),b=p.buildings[0],r=b.runs[0],f=runFrame(b,r),calls=[];
  buildBathParts({THREE,box(){},route(){},front(){},doors(){},fitted:(...args)=>calls.push(args),cutCounter:()=>[],faucet(){}},{p:kitchenRun(r),f,high,counts:{counters:0},wetTop:108});
  const call=calls.find(c=>c[0]==='model');assert.ok(call);near(call[5]-call[4],h/12);near(call[7]-call[6],d/12);
 }
});
await regression('Wet solids attach, clear tile and stay inside the finished interior',async()=>{
 const {buildBathParts}=await import(file('static/twin/bath_parts.js')),{kitchenRun,showerDoorIn}=await import(file('static/twin/kitchen_runs.js'));
 const overlap=(a,b,axes)=>axes.every(k=>Math.min(a[k+1],b[k+1])-Math.max(a[k],b[k])>1e-6);
 for(const high of [true,false])for(const against of [false,true])for(const e of [
  {type:'toilet'},{type:'toilet',variant:'wall_hung'},
  {type:'tub',shower:'glass'},{type:'tub',variant:'drop_in'},
  {type:'shower',width_in:32},{type:'shower'},
  {type:'shower',variant:'walk_in'},{type:'shower',variant:'walk_in',glass_side:'right'}]){
  const p=kitchenRun({kind:'bath',elements:[e]}),width=p.elements[0].width_in/12,s={index:0,lo_ft:0,hi_ft:width};
  const f={elements:[s],line:{start:against?0:-1,end:against?width:width+1}},boxes=[],routes=[];
  buildBathParts({THREE,box:(...a)=>boxes.push(a),route:(g,slot)=>routes.push({g,slot}),front(){},doors(){},fitted(){},cutCounter:()=>[],faucet(){}},{p,f,high,counts:{counters:0}});
  const tile=boxes.filter(b=>b[0]==='tile'),glass=boxes.filter(b=>b[0]==='glass');
  for(const b of boxes.filter(b=>['hardware','glass'].includes(b[0])))for(const t of tile)
   assert.ok(!overlap(b,t,[1,3,5]),`${JSON.stringify(e)} ${b[0]} overlaps tile: ${b}`);
  for(const b of boxes.filter(b=>b[0]==='hardware'))for(const t of tile.filter(t=>t[5]===0&&Math.abs(t[6]-.5/12)<1e-6))
   if(overlap(b,t,[1,3]))assert.ok(b[5]>=t[6]-1e-6&&b[6]>t[6]+1e-6,'hardware sits proud of tiled wall');
  for(const {g,slot} of routes)if(slot==='hardware'){
   g.computeBoundingBox();assert.ok(g.boundingBox.min.z>=.5/12-1e-6,'valve is outside tile');
  }
  if(e.type==='toilet'){
   const fixture=boxes.filter(b=>b[0]==='fixture');
   assert.ok(fixture.some(b=>b[5]===0&&b[3]<15/12&&b[4]>=15/12),'rear body supports tank or attaches bowl to wall');
   if(high){
    const a=routes[0].g.attributes.position,points=Array.from({length:a.count},(_,i)=>[a.getX(i),a.getY(i),a.getZ(i)]);
    const rear=fixture.find(b=>b[5]===0),base=points.filter(v=>v[1]<=Math.min(...points.map(v=>v[1]))+1e-6);
    assert.ok(base.length);assert.ok(rear[6]>=Math.min(...base.map(v=>v[2]))-1e-6,'rear part reaches bowl at its base');
    near(rear[2]-rear[1],8/12);
    const mx=Math.max(...points.map(v=>Math.abs(v[0]-width/2))),wide=points.filter(v=>Math.abs(v[0]-width/2)>mx-.0001);
    assert.ok(Math.min(...wide.map(v=>v[1]))>.8*15.5/12,'ovoid widest just below rim');
    if(e.variant!=='wall_hung'){
     const foot=points.filter(v=>v[1]<.001);assert.ok(Math.max(...foot.map(v=>Math.abs(v[0]-width/2)))/mx<.62,'narrow trapway foot');
    }else{
     const block=fixture.find(b=>b[5]===0);near(block[4]-block[3],13.5/12);
     const front=points.filter(v=>v[2]>12.5/12);near(Math.min(...front.map(v=>v[1])),7/12);
    }
   }else{
    assert.ok(fixture.some(b=>b[5]===0&&Math.abs(b[6]-(e.variant==='wall_hung'?22:28)/12)<1e-6),'Low bowl reaches wall');
    if(e.variant!=='wall_hung')near(fixture[1][3],fixture[0][4]);
   }
   if(e.variant==='wall_hung'){
    const plate=boxes.find(b=>b[0]==='hardware');near(plate[5],0);near(plate[6],.4/12);
   }
  }else if(e.variant==='drop_in'){
   if(high){
    const a=routes.find(r=>r.slot==='fixture').g.attributes.position;
    assert.ok(Array.from({length:a.count},(_,i)=>[a.getX(i),a.getZ(i)]).some(v=>Math.abs(v[0]-4/12)<1e-6&&Math.abs(v[1]-4/12)<1e-6),'drop-in outer back corner meets deck');
   }
   const tops=boxes.filter(b=>b[0]==='fixture').map(b=>[b[1],b[2],b[5],b[6],b[4]]);
   for(const {g,slot} of routes)if(slot==='fixture'){
    const a=g.attributes.position;
    for(let i=0;i<a.count;i+=3){const v=[0,1,2].map(j=>[a.getX(i+j),a.getY(i+j),a.getZ(i+j)]);
     if(v.every(p=>Math.abs(p[1]-22/12)<1e-6))tops.push([Math.min(...v.map(p=>p[0])),Math.max(...v.map(p=>p[0])),Math.min(...v.map(p=>p[2])),Math.max(...v.map(p=>p[2])),22/12]);
    }
   }
   for(const [l,r,z0,z1,y] of tops)for(const t of tile)if(Math.abs(y-t[4])<1e-6)
    assert.ok(!overlap(['top',l,r,0,0,z0,z1],t,[1,5]),'fixture top cannot fight deck top');
  }else{
   const inset=(against?.5:e.type==='shower'?.375:4.5)/12,l=inset,r=width-inset;
   const frontGlass=glass.filter(b=>Math.abs(b[5]-((e.depth_in??(e.type==='shower'?36:30))-.375)/12)<1e-6);
   for(const b of frontGlass){assert.ok(b[1]>=l-1e-6&&b[2]<=r+1e-6,'front glass inside side panels');}
   if(e.type==='shower'&&e.variant!=='walk_in')near(frontGlass[0][2]-frontGlass[0][1],showerDoorIn(s,f)/12);
   if(e.variant==='walk_in'){
    near(frontGlass[0][2]-frontGlass[0][1],Math.max(0,r-l-2));
    const arm=boxes.find(b=>b[0]==='hardware'&&Math.abs(b[3]-79.5/12)<1e-6);
    near((arm[1]+arm[2])/2,e.glass_side==='right'?l+(r-l)/4:l+3*(r-l)/4);
   }
   if(e.type==='tub'&&high){
    const a=routes.find(r=>r.slot==='fixture').g.attributes.position;
    assert.ok(Array.from({length:a.count},(_,i)=>[a.getX(i),a.getY(i),a.getZ(i)]).some(v=>Math.abs(v[0]-l)<1e-6&&Math.abs(v[2])<1e-6),'outer back corner meets wall');
    const clamp=boxes.find(b=>b[0]==='hardware'&&Math.abs(b[3]-15/12)<1e-6);near(clamp[1],l);near(clamp[2],l+1/12);
   }
  }
  for(const {g} of routes)g.dispose();
 }
});
await regression('Alcove apron is the only fixture face at the tub front',async()=>{
 for(const tier of ['high','low']){
  const p=plan([{type:'tub'}],{kind:'bath'}),o=await build(p,tier);
  const front=localTriangles(o,p,'fixture').filter(t=>t.v.every(v=>Math.abs(v[2]-30/12)<1e-5)&&new THREE.Vector3(...t.v[1]).sub(new THREE.Vector3(...t.v[0])).cross(new THREE.Vector3(...t.v[2]).sub(new THREE.Vector3(...t.v[0]))).length()>1e-8);
  assert.equal(front.length,2,'one apron quad, no overlapping outer bowl face');
 }
});
await regression('Free shower sides are glass; wall sides are tile at both tiers',async()=>{
 const {buildBathParts}=await import(file('static/twin/bath_parts.js')),{kitchenRun,showerDoorIn}=await import(file('static/twin/kitchen_runs.js'));
 for(const high of [true,false])for(const [variant,glass_side] of [['alcove',null],['walk_in','left'],['walk_in','right']])for(const wall of ['none','left','right','both']){
  const p=kitchenRun({kind:'bath',elements:[{type:'shower',variant,width_in:32,trim:'none',...(glass_side?{glass_side}:{})}]}),width=32/12,s={index:0,lo_ft:0,hi_ft:width};
  const leftWall=['left','both'].includes(wall),rightWall=['right','both'].includes(wall),f={elements:[s],line:{start:leftWall?0:-1,end:rightWall?width:width+1}},boxes=[];
  buildBathParts({THREE,box:(...a)=>boxes.push(a),route:g=>g.dispose(),front(){},doors(){},fitted(){},cutCounter:()=>[],faucet(){}},{p,f,high,counts:{counters:0},wetTop:108});
  const pan=(variant==='walk_in'?.5:2)/12,glassTop=((variant==='walk_in'?.5:4)+76)/12,depth=3,l=(leftWall?.5:.375)/12,r=width-(rightWall?.5:.375)/12;
  const sides=boxes.filter(b=>b[0]==='glass'&&Math.abs(b[5]-.5/12)<1e-6);
  assert.equal(sides.length,2-Number(leftWall)-Number(rightWall));
  if(wall==='none')near((r-l)*12,32-.75);
  for(const [left,against] of [[true,leftWall],[false,rightWall]]){
   const lo=left?0:width-(against?.5:.375)/12,hi=left?(against?.5:.375)/12:width;
   const side=boxes.find(b=>b[0]===(against?'tile':'glass')&&Math.abs(b[1]-lo)<1e-6&&Math.abs(b[2]-hi)<1e-6&&Math.abs(b[6]-depth)<1e-6);
   assert.ok(side);near(side[3],against?0:pan);near(side[4],against?9:glassTop);near(side[5],against?0:.5/12);
  }
  assert.equal(boxes.filter(b=>b[0]==='tile'&&b[5]===0&&b[6]>2&&b[4]>1).length,Number(leftWall)+Number(rightWall),'no tile wings on free sides');
  const front=boxes.filter(b=>b[0]==='glass'&&Math.abs(b[5]-(depth-.375/12))<1e-6);
  assert.ok(front.every(b=>b[1]>=l-1e-6&&b[2]<=r+1e-6));
  if(variant==='alcove'){near(showerDoorIn(s,f),28);near((front[0][2]-front[0][1])*12,28);}
  else {near(front[0][2]-front[0][1],r-l-2);if(glass_side==='right')near(front[0][2],r);else near(front[0][1],l);}
  const panBox=boxes.find(b=>b[0]==='tile'&&b[2]-b[1]>1&&Math.abs(b[5]-.5/12)<1e-6&&Math.abs(b[4]-pan)<1e-6);assert.ok(panBox);
  near(panBox[1],leftWall?.5/12:0);near(panBox[2],rightWall?width-.5/12:width);near(panBox[5],.5/12);
  for(const g of sides)assert.ok(boxes.some(b=>b[0]==='tile'&&Math.abs(b[4]-g[3])<1e-6&&b[1]<=g[1]+1e-6&&b[2]>=g[2]-1e-6&&b[5]<=g[5]+1e-6&&b[6]>=g[6]-1e-6),'pan runs under the side glass');
  assert.equal(boxes.filter(b=>b[0]==='hardware'&&Math.abs(b[3]-pan)<1e-6&&Math.abs(b[4]-glassTop)<1e-6).length,high?sides.length:0,'High wall channels only');
  const clamp=(variant==='walk_in'?.5:4)/12;
  assert.equal(boxes.filter(b=>b[0]==='hardware'&&Math.abs(b[3]-clamp)<1e-6&&Math.abs(b[4]-(clamp+1/12))<1e-6).length,high?sides.length:0,'High corner clamps only, above the curb');
  for(const g of boxes.filter(b=>b[0]==='glass'))for(const t of boxes.filter(b=>b[0]==='tile'))
   assert.ok(![1,3,5].every(k=>Math.min(g[k+1],t[k+1])-Math.max(g[k],t[k])>1e-6),'glass never overlaps tile');
 }
});
await regression('Toilet Library models stay back to the wall at either tier',async()=>{
 const savedFetch=globalThis.fetch,savedBase=window.chfBase,id='bath-toilet-back-fit';
 globalThis.ProgressEvent ||= class ProgressEvent extends Event {constructor(type,init={}){super(type,init);Object.assign(this,init);}};
 const g=new THREE.BoxGeometry(2,4,1).translate(0,2,0).toNonIndexed(),pos=g.attributes.position.array,buf=Buffer.from(pos.buffer);
 const gltf=JSON.stringify({asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],meshes:[{primitives:[{attributes:{POSITION:0}}]}],
  buffers:[{uri:'data:application/octet-stream;base64,'+buf.toString('base64'),byteLength:buf.byteLength}],bufferViews:[{buffer:0,byteLength:buf.byteLength}],
  accessors:[{bufferView:0,componentType:5126,count:pos.length/3,type:'VEC3',min:[-1,0,-.5],max:[1,4,.5]}]});g.dispose();
 config.kit.manifest[id]={kind:'model',files:{[id+'.gltf']:{}},size:[2,4,1]};
 const {rememberImport}=await import(file('static/twin/twin_library.js'));rememberImport({id,...config.kit.manifest[id]});
 globalThis.fetch=async url=>{const u=typeof url==='string'?url:url?.url||String(url);if(u.includes(id))return new Response(gltf,{status:200,headers:{'content-type':'model/gltf+json'}});if(u.startsWith('data:'))return savedFetch(url);throw new Error('Unexpected toilet fixture fetch '+u);};window.chfBase='http://localhost/';
 try{for(const tier of ['high','low'])for(const variant of ['floor','wall_hung']){
  const p=plan([{type:'toilet',variant,model:id}],{kind:'bath'}),o=await build(p,tier),v=localTriangles(o,p,'model').flatMap(t=>t.v);
  assert.ok(v.length);near(Math.min(...v.map(v=>v[2])),0);near(Math.min(...v.map(v=>v[1])),variant==='floor'?0:11/12);
 }}finally{globalThis.fetch=savedFetch;window.chfBase=savedBase;delete config.kit.manifest[id];}
});
await regression('Wet wing walls, end tile panels, shortened tubs and head glass',async()=>{
 const {buildBathParts}=await import(file('static/twin/bath_parts.js')),{kitchenRun}=await import(file('static/twin/kitchen_runs.js'));
 for(const high of [true,false])for(const side of ['left','right'])for(const against of [false,true]){
  const p=plan([{type:'tub',shower:'glass',model:'tub'}],{kind:'bath'}),b=p.buildings[0],r=b.runs[0];
  const f=runFrame(b,r),span=f.elements[0];
  if(against)f.line[side==='left'?'start':'end']=side==='left'?span.lo_ft:span.hi_ft;
  const calls=[],boxes=[];
  buildBathParts({THREE,box:(...args)=>boxes.push(args),route(){},front(){},doors(){},fitted:(...args)=>calls.push(args),cutCounter:()=>[],faucet(){}},{p:kitchenRun(r),f,high,counts:{counters:0}});
  const fit=calls.find(c=>c[0]==='tub'),left=against&&side==='left'?.5:4.5,right=against&&side==='right'?.5:4.5;
  near(fit[2],span.lo_ft+left/12);near(fit[3],span.hi_ft-right/12);near(fit[3]-fit[2],(60-left-right)/12);
  const glass=boxes.find(c=>c[0]==='glass');near(glass[1],fit[2]);near(glass[2],(fit[2]+fit[3])/2);near(glass[3],15/12);near(glass[4],84/12);
  const panels=boxes.filter(c=>c[0]==='tile'&&c[6]-c[5]>2);
  assert.equal(panels.length,2);assert.equal(boxes.filter(c=>c[0]==='hardware'&&Math.abs(c[3]-15/12)<1e-6).length,high?2:0);
 }
});
await regression('Wet demo costs and conditional slot draws',async()=>{
 const {kitchenStats}=await import(file('static/twin/kitchen_cost.js'));
 for(const tier of ['high','low']){
  const o=await build(config.wetBathDemo,tier),stats=kitchenStats(o.root,{tier});
  const rows=meshes(o).filter(x=>x.userData.kitchenBatch||x.userData.bakePart?.startsWith('kitchen-run-')||x.geometry.userData.snapRanges?.some(r=>r.bakePart?.startsWith('kitchen-run-')));
  const programs=new Set(rows.map(x=>JSON.stringify([x.material.type,x.material.defines||{},x.material.customProgramCacheKey()])));
  const textures=new Set(rows.flatMap(x=>Object.values(x.material).filter(v=>v?.isTexture)));
  const draws=part=>rows.filter(x=>x.userData.bakePart==='kitchen-run-'+part||x.geometry.userData.snapRanges?.some(r=>r.bakePart==='kitchen-run-'+part)).length;
  console.log('BATH_WET_DEMO_COST '+JSON.stringify({...stats,programs:programs.size,textures:textures.size,tileDraws:draws('tile'),glassDraws:draws('glass')}));
  assert.equal(programs.size,tier==='high'?3:2);assert.equal(stats.draws,8);assert.equal(stats.triangles,tier==='high'?4794:1504);assert.equal(textures.size,0);assert.equal(draws('tile'),1);assert.equal(draws('glass'),1);
 }
});
await regression('Bath Library fit boxes replace basin faucet and mirror',async()=>{
 const {buildBathParts}=await import(file('static/twin/bath_parts.js'));
 const {kitchenRun}=await import(file('static/twin/kitchen_runs.js'));
 for(const type of ['vanity','vessel_vanity'])for(const high of [true,false]){
  const p=plan([{type,model:'basin',faucet_model:'tap',upper:{type:'mirror',model:'looking-glass'}}],{kind:'bath'});
  const r=p.buildings[0].runs[0],parsed=kitchenRun(r),f=runFrame(p.buildings[0],r),calls=[],boxes=[];
  buildBathParts({THREE,box:(...args)=>boxes.push(args),route:(g,slot)=>assert.equal(slot,'counter','models replace bowl geometry'),front(){},doors(){},
   fitted:(...args)=>calls.push(args),cutCounter:()=>[],faucet:()=>assert.fail('model replaces faucet')},
   {p:parsed,f,high,counts:{counters:0}});
  assert.equal(calls.length,3);
  const basin=calls.find(c=>c[0]==='basin'),tap=calls.find(c=>c[0]==='tap'),mirror=calls.find(c=>c[0]==='looking-glass');
  near(basin[3]-basin[2],(type==='vanity'?17:16)/12);near(basin[7]-basin[6],(type==='vanity'?13:16)/12);
  near(basin[5]-basin[4],(type==='vanity'?6:5)/12);assert.equal(basin.at(-1),'fixture');
  near(basin[5],(type==='vanity'?34-1.5:39)/12);
  near(tap[5]-tap[4],(type==='vanity'?6:12)/12);assert.equal(tap.at(-1),'hardware');
  near(mirror[4],40/12);near(mirror[5]-mirror[4],3);near(mirror[7]-mirror[6],.25/12);assert.equal(mirror.at(-1),'mirror');
  assert.ok(!boxes.some(b=>['fixture','mirror'].includes(b[0])));
 }
});
for(const check of ['interior','cut walls','under slab'])await regression('Bath undermount winding: '+check,async()=>{
 const p=plan([{type:'vanity',width_in:72,sinks:2}],{kind:'bath'}),o=await build(p,'high');
 const s=runFrame(p.buildings[0],p.buildings[0].runs[0]).elements[0],cz=11.5/12;
 const fixture=localTriangles(o,p,'fixture');
 if(check==='under slab')assert.ok(fixture.every(t=>t.v.every(v=>v[1]<=(34-1.5)/12+1e-5)),'undermount top is at or below counter underside');
 for(const x of [s.lo_ft+1.5,s.lo_ft+4.5]){
  if(check==='interior'){
   const overCentre=fixture.filter(t=>t.v.some(v=>Math.hypot(v[0]-x,v[2]-cz)<1e-5)&&Math.abs(t.winding[1])>1e-5);
   assert.ok(overCentre.length,'basin centre has triangles');
   const highest=overCentre.sort((a,b)=>b.c[1]-a.c[1])[0];
   assert.ok(highest.winding[1]>0,'highest basin interior triangle faces up');
  }
  if(check==='cut walls'){
   const walls=localTriangles(o,p,'counter').filter(t=>Math.abs(t.winding[1])<.9&&Math.hypot((t.c[0]-x)/(8.5/12),(t.c[2]-cz)/(6.5/12))<1.05);
   assert.ok(walls.length,'cut has side walls');
   assert.ok(walls.every(t=>t.winding[0]*(x-t.c[0])+t.winding[2]*(cz-t.c[2])>0),'cut walls face cut centre');
  }
 }
});
await regression('Bath narrow basins clear side panels and preserve cut ratio',async()=>{
 for(const tier of ['high','low'])for(const type of ['vanity','vessel_vanity']){
  const p=plan([{type,width_in:18}],{kind:'bath'}),o=await build(p,tier);
  const s=runFrame(p.buildings[0],p.buildings[0].runs[0]).elements[0],v=localTriangles(o,p,'fixture').flatMap(t=>t.v);
  const lo=Math.min(...v.map(v=>v[0])),hi=Math.max(...v.map(v=>v[0]));
  assert.ok(lo>s.lo_ft+.75/12&&hi<s.hi_ft-.75/12,'bowl clears both side panels');
  near(hi-lo,(type==='vanity'?(tier==='high'?16:15):16)/12);
  if(type==='vanity'&&tier==='high'){
   const x=(s.lo_ft+s.hi_ft)/2,cz=11.5/12;
   const walls=localTriangles(o,p,'counter').filter(t=>Math.abs(t.winding[1])<.9&&Math.hypot((t.c[0]-x)/(7.5/12),(t.c[2]-cz)/(7.5*13/17/12))<1.05);
   assert.ok(walls.length);const cut=walls.flatMap(t=>t.v);
   near(Math.max(...cut.map(v=>v[0]))-Math.min(...cut.map(v=>v[0])),15/12);
   near(Math.max(...cut.map(v=>v[2]))-Math.min(...cut.map(v=>v[2])),15*13/17/12);
  }
 }
});
await regression('Bath Library fixture and mirror keep material maps and properties',async()=>{
 const original=THREE.TextureLoader.prototype.load;
 THREE.TextureLoader.prototype.load=function(url,done){const t=new THREE.Texture({width:2,height:2});t.name=url;queueMicrotask(()=>done(t));return t;};
 const id='bath-test-mapped-material';
 config.kit.manifest[id]={kind:'material',household:true,revision:1,params:{tint:'#bbbbbb',roughness:.37,metalness:.7},maps:{base_color:'materials/bath-test/maps/invented.jpg'}};
 try{
  for(const name of ['fixture','mirror']){
   const p=plan([{type:'vanity'}],{kind:'bath',materials:{[name]:{id}}}),o=await build(p,'high');
   const rows=slot(o,name);assert.ok(rows.length);
   for(const row of rows){assert.ok(row.material.map?.isTexture,'Library '+name+' retains map');near(row.material.roughness,.37);near(row.material.metalness,.7);}
  }
 }finally{THREE.TextureLoader.prototype.load=original;delete config.kit.manifest[id];}
});
await regression('Bath fixture shares the counter household material instance',async()=>{
 const id='bath-shared-test';config.kit.manifest[id]={kind:'material',household:true,revision:1,params:{tint:'#bbbbbb',roughness:.37,metalness:0}};
 try{
  const p=plan([{type:'vanity'}],{kind:'bath',materials:{fixture:{id},counter:{id}}}),o=await build(p,'high');
  const fixtures=slot(o,'fixture'),counters=slot(o,'counter');assert.ok(fixtures.length&&counters.length);
  assert.equal(fixtures[0].material,counters[0].material,'one household finish is one material instance');
 }finally{delete config.kit.manifest[id];}
});
await regression('Bath backsplash fit colours only the affected upper red',async()=>{
 const {runFit}=await import(file('static/twin/kitchen_runs.js'));
 for(const tier of ['high','low'])for(const type of ['mirror','medicine','shelf','none']){
  const p=plan([{type:'vanity',upper:{type}}],{kind:'bath',counter_in:38,uppers:{bottom_in:36}});
  const issues=runFit(p.buildings[0],p.buildings[0].runs[0]).filter(i=>i.kind==='uppers');
  assert.equal(issues.length,['mirror','medicine'].includes(type)?1:0);
  if(issues.length)assert.equal(issues[0].message,'The mirror starts below the backsplash. Raise the uppers bottom.');
  const o=await build(p,tier),red=localTriangles(o,p,'red');assert.equal(red.length>0,['mirror','medicine'].includes(type));
  assert.ok(red.every(t=>t.v.every(v=>v[1]>=(type==='shelf'?54:36)/12-1e-4)),'lower cabinet is not red');
  const clear=structuredClone(p);clear.buildings[0].runs[0].uppers.bottom_in=42;
  const baseline=await build(clear,tier);
  for(const name of ['counter','fixture'])assert.deepEqual(localTriangles(o,p,name),localTriangles(baseline,clear,name),name+' keeps its finish below the upper');
 }
});
await regression('Bath demo costs pinned separately from existing scenes',async()=>{
 const {kitchenStats}=await import(file('static/twin/kitchen_cost.js'));
 assert.equal(Object.values(config.bathDemo.light_fixtures||{}).flat().length,2,'demo adds two sconces');
 const {mirrorFixtures}=await import(file('static/twin/editor/bath_lights.js'));
 const {sceneRows,sceneSearch}=await import(file('static/twin/editor/scene_tree.js'));
 const b=config.bathDemo.buildings[0],r=b.runs[0],lights=r.elements[0].upper.lights;
 const expected=mirrorFixtures(config.bathDemo,b,r,0,'sconces'),actual=config.bathDemo.light_fixtures[lights.entity];
 for(let i=0;i<2;i++)for(let k=0;k<3;k++)near(actual[i].at[k],expected[i].at[k]);
 const rows=sceneRows(config.bathDemo);
 for(const [i,id] of lights.ids.entries()){
  const row=rows.find(r=>r.id===id);assert.equal(row.name,`Vanity sconce ${i+1}`);assert.equal(row.parent.id,'rm1');assert.equal(row.building,b.id);
  assert.ok(sceneSearch(rows,'vanity sconce').matches.has(row.key));
 }
 console.log('BATH_DEMO_LIGHTS 2 (was 0)');
 for(const tier of ['high','medium','low']){
  const o=await build(config.bathDemo,tier),stats=kitchenStats(o.root,{tier});
  const rows=meshes(o).filter(x=>x.userData.kitchenBatch||x.userData.bakePart?.startsWith('kitchen-run-')||x.geometry.userData.snapRanges?.some(r=>r.bakePart?.startsWith('kitchen-run-')));
  const textures=new Set(rows.flatMap(x=>Object.values(x.material).filter(v=>v?.isTexture)));
  const programs=new Set(rows.map(x=>JSON.stringify([x.material.type,x.material.defines||{},x.material.customProgramCacheKey()])));
  console.log('BATH_DEMO_COST '+JSON.stringify({...stats,programs:programs.size,textures:textures.size}));
  assert.equal(stats.draws,6);assert.equal(stats.triangles,tier==='high'?1628:740);assert.equal(programs.size,tier==='low'?2:3);assert.equal(textures.size,0);
 }
});
await regression('Task 34 tall toppers share neighbouring split and keep appliances below it',async()=>{
 for(const tier of ['high','low'])for(const type of ['oven_tower','pantry','wine_column'])for(const height of [90,100,102,104,108,120]){
  const p=plan([{type,width_in:30,variant:type==='oven_tower'?'double_oven':type==='fridge'?'panel':undefined,upper:{type:'stacked'}},{type:'base',width_in:30,upper:{type:'stacked'}}],{style:{door:'slab',crown:true}});
  // Omit absent variant (record validation rejects an explicit undefined field).
  if(p.buildings[0].runs[0].elements[0].variant===undefined)delete p.buildings[0].runs[0].elements[0].variant;
  p.buildings[0].levels[0].ceiling=height/12;
  const o=await build(p,tier),s=runFrame(p.buildings[0],p.buildings[0].runs[0]).elements[0],split=height/12-Math.min(1.5,(height-54)/36);
  const topper=localTriangles(o,p,'doors').filter(t=>t.c[0]>s.lo_ft+1e-4&&t.c[0]<s.hi_ft-1e-4&&t.n[2]>.9&&t.v.every(v=>v[1]>=split-1e-4));
  assert.ok(topper.length,`${type} ${height} ${tier} topper exists`);
  near(Math.min(...topper.flatMap(t=>t.v.map(v=>v[1]))),split+(tier==='high'?1/192:0));
  near(Math.max(...topper.flatMap(t=>t.v.map(v=>v[1]))),height/12-(tier==='high'?1/192:0));
  near(Math.max(...topper.flatMap(t=>t.v.map(v=>v[2]))),2);
  for(const name of ['appliance','glass'])assert.ok(localTriangles(o,p,name).filter(t=>t.c[0]>s.lo_ft&&t.c[0]<s.hi_ft).every(t=>t.v.every(v=>v[1]<=split+1e-4)),`${type} appliance stays below split`);
  const crown=localTriangles(o,p,'box').filter(t=>t.c[0]>s.lo_ft&&t.c[0]<s.hi_ft&&t.c[1]>height/12-.25&&t.c[2]>=2-1e-4);
  assert.ok(crown.length,'crown at ceiling on topper');near(Math.max(...crown.flatMap(t=>t.v.map(v=>v[1]))),height/12);
  const ns=runFrame(p.buildings[0],p.buildings[0].runs[0]).elements[1],neighbour=localTriangles(o,p,'doors').filter(t=>t.c[0]>ns.lo_ft+1e-4&&t.c[0]<ns.hi_ft-1e-4&&t.n[2]>.9&&t.v.every(v=>v[1]>=split-1e-4));
  near(Math.min(...neighbour.flatMap(t=>t.v.map(v=>v[1]))),Math.min(...topper.flatMap(t=>t.v.map(v=>v[1]))));
  if(type==='oven_tower'&&height>=100&&height<=104){
   const rail=localTriangles(o,p,'doors').filter(t=>Math.abs(t.n[2])>.9&&t.c[0]>s.lo_ft&&t.c[0]<s.hi_ft&&t.c[1]>7+1e-4&&t.c[1]<split-1e-4);
   assert.equal(rail.length,4,'short front is a single fixed rail (front and back)');
   near(Math.min(...rail.flatMap(t=>t.v.map(v=>v[1]))),7);near(Math.max(...rail.flatMap(t=>t.v.map(v=>v[1]))),split);
   assert.ok(!localTriangles(o,p,'hardware').some(t=>t.c[0]>s.lo_ft&&t.c[0]<s.hi_ft&&t.c[1]>7&&t.c[1]<split),'rail has no pull');
  }
 }
});
await regression('Task 34 glass tiers at High and Low including built-ins and tall toppers',async()=>{
 for(const tier of ['high','low'])for(const glass of ['lower','top','both'])for(const type of ['base','pantry','oven_tower','fridge','cabinet']){
  if(glass==='lower'&&['pantry','oven_tower'].includes(type))continue;
  if(type==='fridge'&&glass!=='lower')continue;
  const p=type==='cabinet'?builtInPlan([{type,width_in:30,upper:{type:'stacked',glass}}],{style:{face_frame:false}}):plan([{type,width_in:30,upper:{type:'stacked',glass}}]);
  const o=await build(p,tier),read=name=>(type==='cabinet'?builtInLocalTriangles:localTriangles)(o,p,name),v=read('glass').flatMap(t=>t.v);
  assert.ok(v.length,`${type} ${glass} ${tier} has glass`);
  const split=type==='fridge'?8:7.5;
  assert.ok(glass==='both'?v.some(v=>v[1]<split):glass==='lower'?v.every(v=>v[1]<=split+1e-4):v.every(v=>v[1]>=split-1e-4),'glass only on requested tiers');
  if(tier==='low'){assert.equal(slot(o,'hardware').length,0,'no Low pulls');assert.equal(tris(slot(o,'glass')),glass==='both'?48:24,'flat Low glass panels');}
 }
});
await regression('Task 34 short laundry crowns need drawn support',async()=>{
 for(const tier of ['high','low'])for(const panels of ['both','left','right','none']){
  const p=builtInPlan([{type:'laundry',variant:'stacked',width_in:30,panels}],{top:{height_in:84},style:{crown:true}}),o=await build(p,tier);
  const crown=builtInLocalTriangles(o,p,'box').filter(t=>t.c[1]>81/12);
  assert.equal(crown.length>0,panels==='both','no floating crown without bridge or both panels');
 }
});
await regression('Task 34 stacked glass inherits global glass unless explicitly solid',async()=>{
 for(const tier of ['high','low'])for(const built of [false,true])for(const glass of [null,'solid','lower','top','both']){
  const e={type:built?'cabinet':'base',width_in:30,upper:{type:'stacked',...(glass?{glass}:{})}},p=built?builtInPlan([e],{style:{door:'glass',face_frame:false}}):plan([e],{style:{door:'glass'}}),o=await build(p,tier);
  const v=(built?builtInLocalTriangles:localTriangles)(o,p,'glass').flatMap(t=>t.v);
  assert.equal(v.length>0,glass!=='solid','absent glass inherits both glass tiers');
  if(glass==='top')assert.ok(v.every(v=>v[1]>=7.5-1e-4),'lower tier stays solid');
  if(glass==='lower')assert.ok(v.every(v=>v[1]<=7.5+1e-4),'top tier stays solid');
  if(!glass||glass==='both')assert.ok(v.some(v=>v[1]<7.5)&&v.some(v=>v[1]>7.5),'glass on both tiers');
 }
});
await regression('Task 34 one fridge panel shares a flush crown with the bridge',async()=>{
 for(const tier of ['high','low'])for(const panels of ['left','right']){
  const p=plan([{type:'fridge',panels}],{style:{crown:true}}),o=await build(p,tier),s=runFrame(p.buildings[0],p.buildings[0].runs[0]).elements[0];
  const crown=localTriangles(o,p,'box').filter(t=>t.c[1]>7.5);
  assert.ok(crown.length,'one crown across panel and bridge');
  near(Math.max(...crown.flatMap(t=>t.v.map(v=>v[2]))),(24+(tier==='high'?.5:0))/12);
  near(Math.min(...crown.flatMap(t=>t.v.map(v=>v[0]))),s.lo_ft);near(Math.max(...crown.flatMap(t=>t.v.map(v=>v[0]))),s.hi_ft);
 }
});
await regression('O1 M1 fridge panels flush with bridge and stacked fronts while body stands proud',async()=>{
 for(const tier of ['high','low'])for(const forward_in of [0,2])for(const alcove of [false,true])for(const type of ['cabinet','stacked','none'])for(const panels of ['both','left','right']){
  if(alcove&&type!=='cabinet')continue; // Alcoves own their single bridge in the record contract.
  const p=plan([{type:'fridge',variant:'bare',width_in:36,panels,forward_in,alcove,upper:{type}}],{style:{door:'slab',crown:true}});p.buildings[0].levels[0].ceiling=10;
  const o=await build(p,tier),s=runFrame(p.buildings[0],p.buildings[0].runs[0]).elements[0],d=(24+forward_in)/12;
  const all=localTriangles(o,p,'doors'),panel=all.filter(t=>t.v.every(v=>v[0]<=s.lo_ft+.75/12+1e-4)||t.v.every(v=>v[0]>=s.hi_ft-.75/12-1e-4));
  near(Math.max(...panel.flatMap(t=>t.v.map(v=>v[2]))),d);
  near(Math.max(...panel.flatMap(t=>t.v.map(v=>v[1]))),type==='stacked'?10:7.5);
  const fronts=all.filter(t=>t.n[2]>.9&&t.c[1]>6&&t.c[0]>s.lo_ft+.75/12&&t.c[0]<s.hi_ft-.75/12);
  if(type!=='none'||alcove){assert.ok(fronts.length,'bridge fronts exist');for(const t of fronts)near(t.c[2],d);}
  near(Math.max(...localTriangles(o,p,'appliance').flatMap(t=>t.v.map(v=>v[2]))),(30+forward_in)/12);
  if(type==='stacked'){
   const box=localTriangles(o,p,'box');
   assert.ok(!box.some(t=>t.c[2]>d-1e-4&&t.c[1]>6&&t.c[1]<9.75-1e-4),'no mid-height crown');
   const crown=box.filter(t=>t.c[2]>d&&t.c[1]>9.75-1e-4);assert.ok(crown.length,'ceiling crown exists');
   near(Math.min(...crown.flatMap(t=>t.v.map(v=>v[0]))),s.lo_ft-(panels!=='right'?1/192:0));near(Math.max(...crown.flatMap(t=>t.v.map(v=>v[0]))),s.hi_ft+(panels!=='left'?1/192:0));
  }
 }
});
await regression('Task 34 island cabinet and shelf outer gables reach floor without raw toe strips',async()=>{
 for(const tier of ['high','low'])for(const kind of ['cabinet','shelves'])for(const side of ['left','right']){
  const p=islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[12,12],faces:'both',seating:{side:'back',overhang_in:18},ends:{left:'none',right:'none',[side]:kind},elements:[{type:'base',width_in:36}]}]),o=await build(p,tier),f=islandFrame(p.buildings[0],p.buildings[0].runs[0]);
  const end=s=>islandLocalTriangles(o,p,s).filter(t=>t.v.every(v=>(side==='left'?v[0]>=-1e-4&&v[0]<=1+1e-4:v[0]>=2-1e-4&&v[0]<=3+1e-4)&&v[2]>=2-1e-4));
  const frontEnd=islandLocalTriangles(o,p,'doors').filter(t=>(side==='left'?t.n[0]<-.99:t.n[0]>.99)&&Math.abs(t.c[0]-(side==='left'?-.75/12:3+.75/12))<1e-4&&t.c[2]>=-1e-4&&t.c[2]<=2+1e-4);
  assert.ok(frontEnd.length,'finished front-run end panel');
  const fv=frontEnd.flatMap(t=>t.v);near(Math.min(...fv.map(v=>v[1])),0);near(Math.max(...fv.map(v=>v[1])),34.5/12);
  near(Math.min(...fv.map(v=>v[2])),0);near(Math.max(...fv.map(v=>v[2])),2);
  assert.ok(!islandLocalTriangles(o,p,'box').some(t=>(side==='left'?t.n[0]<-.99&&t.c[0]<=-.75/12+1e-4:t.n[0]>.99&&t.c[0]>=3+.75/12-1e-4)&&t.c[2]>=0&&t.c[2]<=2),'no raw box face outside finished front gable');
  for(const z of [2,f.counter.hi[1]]){
   const finish=end('doors').filter(t=>Math.abs(t.n[2])>.9&&Math.abs(t.c[2]-z)<1e-4);
   assert.ok(finish.length,'finished outer gable');near(Math.min(...finish.flatMap(t=>t.v.map(v=>v[1]))),0);
   assert.ok(!end('box').some(t=>Math.abs(t.c[2]-z)<1e-4),'no raw outer gable or toe strip');
  }
 }
});
await regression('Task 34 conditional bake stamp',async()=>{
 for(const element of [{type:'oven_tower',upper:{type:'stacked'}},{type:'fridge',upper:{type:'stacked'}},{type:'base',upper:{type:'stacked',glass:'top'}},{type:'base',upper:{type:'stacked',glass:'lower'}}]){
  const p=plan([element]),r=p.buildings[0].runs[0],stamp=()=>keyInputs({plan:p}).generator;
  assert.ok(stamp().includes('+stacked-tall-glass-1'));
  for(const state of ['ghost','proposal']){r.state=state;assert.ok(!stamp().includes('+stacked-tall-glass-1'));}delete r.state;
  r.host.wall='missing';assert.ok(!stamp().includes('+stacked-tall-glass-1'));
 }
 assert.ok(!keyInputs({plan:plan([{type:'base',upper:{type:'stacked'}}])}).generator.includes('+stacked-tall-glass-1'));
});
await regression('Glass lower changes the atlas key without a new generator stamp',async()=>{
 const {buildAtlas}=await import(file('static/twin/bake/atlas.js'));
 for(const tier of ['high','low'])for(const built of [false,true]){
  const e={type:built?'cabinet':'base',width_in:30,upper:{type:'stacked',glass:'top'}};
  const p=built?builtInPlan([e],{style:{face_frame:false}}):plan([e]),r=p.buildings[0].runs[0];
  const layout={room:{density:1,page:256,gutter:2}},top=await build(p,tier),stamp=keyInputs({plan:p}).generator;
  const topKey=buildAtlas(top.root,p,layout).key;
  r.elements[0].upper.glass='lower';const lower=await build(p,tier);
  assert.equal(keyInputs({plan:p}).generator,stamp,'existing glass marker covers lower');
  assert.notEqual(buildAtlas(lower.root,p,layout).key,topKey,'per-tier geometry invalidates bake');
 }
});
await regression('Final 5c oven rail bake marker covers non-stacked towers in the rail band',async()=>{
 const stamp=(variant,height_in)=>{const p=plan([{type:'oven_tower',variant,upper:{type:'none'}}]);p.buildings[0].runs[0].uppers={bottom_in:54,height_in};return keyInputs({plan:p}).generator.includes('+stacked-tall-glass-1');};
 assert.ok(stamp('oven_micro',20));assert.ok(stamp('double_oven',32));
 assert.ok(!stamp('oven_micro',18));assert.ok(!stamp('oven_micro',22));assert.ok(!stamp('double_oven',36));
 // Exactly 4 in keeps main's door (handle above the oven); under 4 in is a handle-less rail.
 const handleAbove=async height_in=>{const p=plan([{type:'oven_tower',upper:{type:'none'}}]);p.buildings[0].runs[0].uppers={bottom_in:54,height_in};
  return localTriangles(await build(p,'high'),p,'hardware').some(t=>t.c[1]>6+1e-3);};
 assert.ok(await handleAbove(22));assert.ok(!await handleAbove(20));
});
await regression('O1 flush fridge bake marker excludes ghost proposal invalid and panel fridges',async()=>{
 for(const panels of [undefined,'both','left','right','none'])for(const type of ['cabinet','stacked']){
  const p=plan([{type:'fridge',variant:'bare',...(panels?{panels}:{}),upper:{type}}]),r=p.buildings[0].runs[0],stamp=()=>keyInputs({plan:p}).generator;
  assert.equal(stamp().includes('+fridge-panels-flush-1'),panels!=='none');
  if(panels!=='none'&&type==='stacked')assert.ok(stamp().includes('+stacked-tall-glass-1+fridge-panels-flush-1'));
  for(const state of ['ghost','proposal']){r.state=state;assert.ok(!stamp().includes('+fridge-panels-flush-1'));}delete r.state;
  r.host.wall='missing';assert.ok(!stamp().includes('+fridge-panels-flush-1'));
 }
 assert.ok(!keyInputs({plan:plan([{type:'fridge',variant:'panel'}])}).generator.includes('+fridge-panels-flush-1'));
 assert.ok(keyInputs({plan:plan([{type:'fridge',alcove:true,panels:'none',forward_in:2}])}).generator.includes('+fridge-panels-flush-1'));
 assert.ok(!keyInputs({plan:plan([{type:'fridge',alcove:true,panels:'none',forward_in:0}])}).generator.includes('+fridge-panels-flush-1'));
});
await regression('Task 34 Library appliances fit wholly below the tall split',async()=>{
 for(const type of ['oven_tower','wine_column'])for(const tier of ['high','low']){
  const p=plan([{type,...(type==='oven_tower'?{variant:'double_oven'}:{}),model:'invented',upper:{type:'stacked'}}]),b=p.buildings[0],calls=[];b.levels[0].ceiling=7.5;
  const ctx={THREE,boxGeometry:(...v)=>new THREE.BoxGeometry(...v),mergeParts:parts=>parts[0],mesh:()=>new THREE.Mesh(),tagPart:o=>o,use(){},batch(){},bakeMatrix:(g,m)=>g.applyMatrix4(m),settledFinish:()=>({finish:new THREE.MeshStandardMaterial()}),buildApplianceModel:fit=>fit.measureOnly?null:calls.push(fit)};
  buildKitchenRuns(ctx,{building:b,runs:b.runs,level:b.levels[0],group:new THREE.Group(),tier,seed:'stacked-model'});
  assert.equal(calls.length,1);near(calls[0].height,(78-(type==='oven_tower'?24:0))/12);
  assert.ok(calls[0].matrix.elements[13]+calls[0].height<=78/12+1e-4,'model cavity ends at split');
 }
});
await regression('Task 34 stacked tall demo cost pin',async()=>{
 const {kitchenStats}=await import(file('static/twin/kitchen_cost.js'));
 assert.ok(config.stackedTallDemo,'dedicated stacked tall demo');
 for(const tier of ['high','low']){const o=await build(config.stackedTallDemo,tier);const stats=kitchenStats(o.root,{tier});console.log('STACKED_TALL_COST '+tier+' '+JSON.stringify(stats));assert.equal(stats.draws,6);assert.equal(stats.triangles,tier==='high'?4356:1668);}
});
await regression('Task 34 glass reuses the glass slot with one draw only when newly needed',async()=>{
 const {kitchenStats}=await import(file('static/twin/kitchen_cost.js'));
 for(const tier of ['high','low'])for(const existingGlass of [false,true]){
  const elements=[{type:'base',width_in:30,upper:{type:'stacked'}},...(existingGlass?[{type:'wine_column'}]:[])];
  const p=plan(elements),solid=await build(p,tier);p.buildings[0].runs[0].elements[0].upper.glass='top';const glazed=await build(p,tier);
  assert.equal(kitchenStats(glazed.root,{tier}).draws-kitchenStats(solid.root,{tier}).draws,existingGlass?0:1,'only first glass use adds a draw');
  const material=o=>slot(o,'glass')[0]?.material;
  if(existingGlass){const signature=m=>[m.type,m.transparent,m.opacity,m.side,m.defines,m.vertexColors,m.customProgramCacheKey()];assert.deepEqual(signature(material(glazed)),signature(material(solid)),'same glass shader configuration');}
 }
});
await regression('Task 59 side panels preserve opening widths for machines and models at both tiers',async()=>{
 for(const tier of ['high','low'])for(const type of ['dishwasher','beverage_fridge','fridge','wine_column'])for(const panels of ['both','none','left','right']){
  const e={type,width_in:24,panels,upper:{type:'none'}},p=plan([e]),o=await build(p,tier);
  const doorTriangles=localTriangles(o,p,'doors'),panel=[];
  for(let i=0;i<doorTriangles.length;i+=12){const box=doorTriangles.slice(i,i+12),v=box.flatMap(t=>t.v);if(Math.abs(Math.min(...v.map(v=>v[1])))<1e-5)panel.push(...box);}
  const n=panels==='both'?2:panels==='none'?0:1;assert.equal(panel.length,n*12,type+' '+panels+' panel boxes');
  const left=panels==='both'||panels==='left',right=panels==='both'||panels==='right';
  const machine=localTriangles(o,p,'appliance').flatMap(t=>t.v);
  const lo=runFrame(p.buildings[0],p.buildings[0].runs[0]).elements[0].lo_ft;
  near(Math.min(...machine.map(v=>v[0])),lo+(left?.75/12:0));near(Math.max(...machine.map(v=>v[0])),lo+(left?.75/12:0)+2);
  if(n){const v=panel.flatMap(t=>t.v);near(Math.min(...v.map(v=>v[1])),0);near(Math.max(...v.map(v=>v[1])),['fridge','wine_column'].includes(type)?7.5:34.5/12);near(Math.max(...v.map(v=>v[2])),2);}
  if(panels==='both'){
   const calls=[],ctx={THREE,boxGeometry:(...v)=>new THREE.BoxGeometry(...v),mergeParts:parts=>parts[0],mesh:()=>new THREE.Mesh(),tagPart:o=>o,use(){},batch(){},bakeMatrix:(g,m)=>g.applyMatrix4(m),settledFinish:()=>({finish:new THREE.MeshStandardMaterial()}),buildApplianceModel:fit=>fit.measureOnly?null:calls.push(fit)};
   const b=p.buildings[0],r=structuredClone(b.runs[0]);r.elements[0].model='test-panel-fit';
   buildKitchenRuns(ctx,{building:b,runs:[r],level:b.levels[0],group:new THREE.Group(),tier,seed:'panel-fit'});
   near(calls[0].width,24/12);
   if(type==='dishwasher'){
    const {runModelPlacement}=await import(file('static/twin/run_model_fit.js'));
    const box=new THREE.Box3(new THREE.Vector3(-.3048,0,0),new THREE.Vector3(.3048,34.5/12*.3048,.6));
    const fit=runModelPlacement(box,{},calls[0]);
    near(calls[0].height,34.5/12);near(fit.scale*.3048,1);
    near(fit.position.y+box.max.y*fit.scale,34.5/12);
   }
    if(type==='fridge')near(calls[0].frontMin,30/12);
  }
 }
});
await regression('Task 33 island and laundry panels at High and Low',async()=>{
 for(const tier of ['high','low']){
  for(const type of ['dishwasher','beverage_fridge'])for(const panels of ['both','left','right','none']){
   const p=islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[12,12],ends:{left:'none',right:'none'},seating:{side:'none'},elements:[{type,panels,forward_in:2}]}]),o=await build(p,tier);
   const doors=islandLocalTriangles(o,p,'doors'),panel=[];
   for(let i=0;i<doors.length;i+=12){const box=doors.slice(i,i+12);if(box.some(t=>t.v.some(v=>v[2]<0)))panel.push(...box);}
   assert.equal(panel.length,(panels==='both'?2:panels==='none'?0:1)*12);
   if(panel.length){near(Math.min(...panel.flatMap(t=>t.v.map(v=>v[2]))),-2/12);near(Math.max(...panel.flatMap(t=>t.v.map(v=>v[1]))),34.5/12);}
  }
  for(const variant of ['side_by_side','stacked'])for(const panels of ['both','left','right','none']){
   const p=builtInPlan([{type:'laundry',variant,width_in:60,panels,upper:{type:'none'}}]),o=await build(p,tier);
    const all=builtInLocalTriangles(o,p,'doors'),panel=[];
    for(let i=0;i<all.length;i+=12){const box=all.slice(i,i+12);if(box.some(t=>t.v.some(v=>Math.abs(v[1])<1e-5)))panel.push(...box);}
    assert.equal(panel.length,(panels==='both'?2:panels==='none'?0:1)*12);
   if(panel.length){near(Math.min(...panel.flatMap(t=>t.v.map(v=>v[1]))),0);near(Math.max(...panel.flatMap(t=>t.v.map(v=>v[1]))),(variant==='stacked'?108:38.5)/12);}
  }
 }
});
await regression('Task 33 bare fridge bridge clears each panel at both tiers',async()=>{
 for(const tier of ['high','low'])for(const panels of ['both','left','right','none']){
  const p=plan([{type:'fridge',width_in:36,panels}]),o=await build(p,tier),s=runFrame(p.buildings[0],p.buildings[0].runs[0]).elements[0];
  const left=['both','left'].includes(panels)?.75/12:0,right=['both','right'].includes(panels)?.75/12:0;
  for(const name of ['box','doors']){
   const all=localTriangles(o,p,name),bridge=[];
   for(let i=0;i<all.length;i+=12){const box=all.slice(i,i+12);if(box.every(t=>t.v.every(v=>v[1]>=72/12-1e-4)))bridge.push(...box);}
   assert.ok(bridge.length,`${tier} ${panels} ${name} bridge exists`);
   assert.ok(bridge.every(t=>t.v.every(v=>v[0]>=s.lo_ft+left-1e-4&&v[0]<=s.hi_ft-right+1e-4)),`${tier} ${panels} ${name} bridge clears panels above 72 in`);
  }
 }
});
await regression('Task 33 fridge panels cover the machine with low uppers',async()=>{
 for(const tier of ['high','low']){
  const p=plan([{type:'fridge'}],{uppers:{bottom_in:48,height_in:12}}),o=await build(p,tier);
  near(Math.max(...localTriangles(o,p,'doors').flatMap(t=>t.v.map(v=>v[1]))),70/12);
 }
});
await regression('Task 33 stacked laundry bridge closes the bay and supports the crown',async()=>{
 const {kitchenStats}=await import(file('static/twin/kitchen_cost.js'));
 for(const tier of ['high','low'])for(const panels of ['both','left','right','none'])for(const face_frame of [false,true]){
  const p=builtInPlan([{type:'laundry',variant:'stacked',width_in:30,panels}],{style:{crown:true,face_frame}}),o=await build(p,tier);
  const s=runFrame(p.buildings[0],p.buildings[0].runs[0]).elements[0],left=['both','left'].includes(panels)?.75/12:0,right=['both','right'].includes(panels)?.75/12:0;
  const read=name=>builtInLocalTriangles(o,p,name),bridge=read('doors').filter(t=>t.v.every(v=>v[1]>=81/12-1e-4)&&t.c[1]<105/12);
  assert.ok(bridge.length,`${tier} ${panels} laundry bridge doors above 81 in`);
  assert.ok(bridge.every(t=>t.v.every(v=>v[0]>=s.lo_ft+left-1e-4&&v[0]<=s.hi_ft-right+1e-4)),'laundry bridge between panels');
  // The intentional 1 in machine reveal and normal door reveals are the only openings.
  const fronts=bridge.filter(t=>t.n[2]>.9),ys=fronts.flatMap(t=>t.v.map(v=>v[1]));
  assert.ok(Math.min(...ys)<81.2/12&&Math.max(...ys)>104.8/12,'bridge fills the space to colTop');
  for(const y of [82,90,100,104])assert.ok(fronts.some(t=>Math.min(...t.v.map(v=>v[1]))<=y/12&&Math.max(...t.v.map(v=>v[1]))>=y/12),'no open void at '+y+' in');
  const box=read('box'),carcass=box.filter(t=>t.v.every(v=>v[1]>=81/12-1e-4&&v[1]<=105/12+1e-4)&&t.c[1]<105/12);
  assert.ok(carcass.length,'bridge has a carcass');
  near(Math.min(...carcass.flatMap(t=>t.v.map(v=>v[0]))),s.lo_ft+left);near(Math.max(...carcass.flatMap(t=>t.v.map(v=>v[0]))),s.hi_ft-right);
  const crown=box.filter(t=>t.c[1]>105/12),support=[...box.filter(t=>t.v.some(v=>v[1]<105/12-1e-4)&&t.v.every(v=>v[1]>=81/12-1e-4)),...read('doors').filter(t=>t.v.some(v=>Math.abs(v[1])<1e-5))];
  assert.ok(crown.length,'laundry crown spans the element');
  const xs=support.flatMap(t=>t.v.map(v=>v[0]));assert.ok(crown.every(t=>t.v.every(v=>v[0]>=Math.min(...xs)-1e-4&&v[0]<=Math.max(...xs)+1e-4)),'crown never extends past outer carcass/panels');
  if(tier==='low'){assert.equal(slot(o,'hardware').length,0,'Low bridge has no pulls');assert.ok(fronts.every(t=>t.v.every(v=>Math.abs(v[2]-30/12)<1e-4)),'Low bridge has flat fronts');}
  if(panels==='both'&&!face_frame)console.log('STACKED_LAUNDRY_COST '+JSON.stringify(kitchenStats(o.root,{tier})));
 }
});
await regression('Task 33 fridge panels carry one crown at either tier',async()=>{
 for(const tier of ['high','low']){
  const p=plan([{type:'fridge'}],{style:{crown:true}}),o=await build(p,tier);
  const plain=structuredClone(p);plain.buildings[0].runs[0].style.crown=false;const noCrown=await build(plain,tier);
  assert.equal(tris(slot(o,'box'))-tris(slot(noCrown,'box')),tier==='high'?24:12,'one crown, no duplicate on the fridge upper');
 }
});
await regression('Task 33 alcove bridge and pulled-forward panels',async()=>{
 for(const tier of ['high','low']){
  const p=plan([{type:'fridge',width_in:36,alcove:true,forward_in:2}],{style:{crown:true}}),o=await build(p,tier);
  const door=localTriangles(o,p,'doors'),panel=door.filter(t=>t.v.some(v=>Math.abs(v[1])<1e-5));
  near(Math.max(...panel.flatMap(t=>t.v.map(v=>v[1]))),90/12);near(Math.max(...panel.flatMap(t=>t.v.map(v=>v[2]))),26/12);
  const s=runFrame(p.buildings[0],p.buildings[0].runs[0]).elements[0],bridge=door.filter(t=>t.c[0]>s.lo_ft+.75/12&&t.c[0]<s.hi_ft-.75/12&&t.v.every(v=>v[1]>=70/12)&&t.v.every(v=>v[2]<=26/12+.001));
  assert.ok(bridge.length);assert.ok(bridge.every(t=>t.v.every(v=>v[0]>=s.lo_ft+.75/12-1e-4&&v[0]<=s.hi_ft-.75/12+1e-4)),'bridge between panels');
 }
});
await regression('Task 25 separate appliances demo cost at High and Low',async()=>{
 const {kitchenStats}=await import(file('static/twin/kitchen_cost.js'));
 for(const tier of ['high','low']){
  const o=await build(config.appliancesDemo,tier),stats=kitchenStats(o.root,{tier});
  const rows=meshes(o).filter(m=>m.userData.snapRanges?.some(r=>r.kind==='run')||m.userData.kind==='run');
  const textures=new Set(rows.flatMap(m=>Object.values(m.material).filter(v=>v?.isTexture)));
  assert.ok(rows.every(m=>m.material.isMeshStandardMaterial));assert.equal(textures.size,0);
  assert.ok(rows.every(m=>Array.from(m.geometry.attributes.position.array).every(Number.isFinite)),'all new demo positions are finite');
  console.log('APPLIANCES_DEMO_COST '+JSON.stringify({...stats,newShaderPrograms:0,newTextureUnits:textures.size}));
  // Task 33: beverage, wine and fridge each add two panels (+72 triangles at both tiers).
  assert.deepEqual(stats,{draws:8,triangles:tier==='high'?2966:1466,tier});
 }
});
await regression('Task 33 panel bake marker invalidates settled appliances once',async()=>{
 const stamp=p=>keyInputs({plan:p,kit:config.kit}).generator;
 for(const e of [{type:'dishwasher'},{type:'fridge'},{type:'beverage_fridge'},{type:'wine_column'}]){
  const p=plan([e]);assert.ok(stamp(p).includes('+appliance-panels-1+panels-outside-1'));
  e.panels='none';assert.ok(!stamp(p).includes('+appliance-panels-1+panels-outside-1'));delete e.panels;
  for(const state of ['ghost','proposal']){p.buildings[0].runs[0].state=state;assert.ok(!stamp(p).includes('+appliance-panels-1+panels-outside-1'));}
 }
 assert.ok(!stamp(plan()).includes('+appliance-panels-1'));
 for(const p of [builtInPlan([{type:'laundry',variant:'stacked'}]),builtInPlan([{type:'laundry',variant:'side_by_side'}]),...['dishwasher','beverage_fridge'].map(type=>islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[12,12],elements:[{type}]}]))]){
  const r=p.buildings[0].runs[0],e=r.elements[0];assert.ok(stamp(p).includes('+appliance-panels-1+panels-outside-1'));
  e.panels='none';assert.ok(!stamp(p).includes('+appliance-panels-1+panels-outside-1'));delete e.panels;
  for(const state of ['ghost','proposal']){r.state=state;assert.ok(!stamp(p).includes('+appliance-panels-1+panels-outside-1'));}
  delete r.state;r.host={wall:'missing'};assert.ok(!stamp(p).includes('+appliance-panels-1+panels-outside-1'));
 }
});
await regression('Task 25 appliances stamp is conditional on settled valid use',async()=>{
 const stamp=p=>keyInputs({plan:p,kit:config.kit}).generator;
 const base=stamp(plan());assert.ok(!base.includes('+kitchen-appliances-1'));
 for(const e of [{type:'rangetop'},{type:'base',forward_in:2},{type:'filler',variant:'fluted'},{type:'beverage_fridge'},{type:'wine_column'},{type:'appliance_bay'},{type:'fridge',alcove:true},{type:'sink',style:'apron'}]){
  const p=plan([e]);assert.ok(stamp(p).includes('+kitchen-appliances-1'),JSON.stringify(e));
  for(const state of ['ghost','proposal']){p.buildings[0].runs[0].state=state;assert.ok(!stamp(p).includes('+kitchen-appliances-1'));}
 }
 for(const e of [{type:'base',forward_in:0},{type:'filler',variant:'plain'},{type:'fridge',alcove:false},{type:'sink'}])assert.ok(!stamp(plan([e])).includes('+kitchen-appliances-1'));
});
await regression('Task63 rangetop doors and default drawers share both run builders',async()=>{
 for(const tier of ['high','low'])for(const island of [false,true])for(const variant of [undefined,'drawers','doors']){
  const e={type:'rangetop',width_in:36,upper:{type:'none'},...(variant?{variant}:{})};
  const p=island?islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[12,12],elements:[e]}]):plan([e]);
  const o=await build(p,tier),count=k=>source(o).reduce((n,m)=>n+(m.geometry.userData[k]||0),0);
  assert.equal(count('kitchenDoors'),variant==='doors'?2:0);assert.equal(count('kitchenDrawers'),variant==='doors'?0:2);
  const v=(island?islandLocalTriangles(o,p,'doors').filter(t=>t.c[2]<.1&&t.c[0]>.1&&t.c[0]<2.9):localTriangles(o,p,'doors')).flatMap(t=>t.v);
  near(Math.max(...v.map(v=>v[1])),30/12-(tier==='high'?1/192:0));
 }
 for(const [marker,e] of [['+cooktop-rest-2',{type:'cooktop',model:'test'}],['+cooktop-rest-2',{type:'rangetop',model:'test'}],['+rangetop-doors-1',{type:'rangetop',variant:'doors'}]])for(const island of [false,true]){
  const p=plan([structuredClone(e)],island?{kind:'island',host:{floor:'room'},at:[12,12]}:{}),stamp=()=>keyInputs({plan:p}).generator.includes(marker);
  assert.ok(stamp());assert.ok(!keyInputs({plan:p}).generator.includes('+cooktop-rest-1'));for(const state of ['ghost','proposal']){p.buildings[0].runs[0].state=state;assert.ok(!stamp());}
  delete p.buildings[0].runs[0].state;p.buildings[0].runs[0].elements[0].width_in=-1;assert.ok(!stamp());
 }
 for(const e of [{type:'cooktop'},{type:'rangetop'},{type:'range',model:'test'}])assert.ok(!keyInputs({plan:plan([e])}).generator.includes('+cooktop-rest-2'));
 assert.ok(!keyInputs({plan:plan([{type:'rangetop'}])}).generator.includes('+rangetop-doors-1'));
});
await regression('Task 25 appliance geometry and front-only pull-forward at High and Low',async()=>{
 for(const tier of ['high','low']){
  for(const type of ['rangetop','beverage_fridge','wine_column','appliance_bay']){
   const p=plan([{type,upper:{type:'none'}}]),o=await build(p,tier);
   assert.ok(source(o).length,type+' builds');
   const read=s=>localTriangles(o,p,s);
   if(type==='rangetop'){
    assert.equal(slot(o,'counter').length,0,'rangetop cuts counter');
    assert.equal(source(o).reduce((n,m)=>n+(m.geometry.userData.kitchenDrawers||0),0),2);
    near(Math.max(...read('appliance').flatMap(t=>t.v.map(v=>v[2]))),25.5/12);
    assert.equal(read('dark').filter(t=>t.c[1]<3).length,tier==='high'?6*12:0,'six knobs on 36 in unit');
   }else if(type==='beverage_fridge'||type==='wine_column')assert.ok(slot(o,'glass').length,'glass door');
   else {assert.ok(read('doors').some(t=>t.c[1]<1),'bins');assert.ok(slot(o,'counter').length,'counter over bay');}
  }
  const p=plan([{type:'base',width_in:24},{type:'base',width_in:24,forward_in:2},{type:'base',width_in:24}]),o=await build(p,tier);
  near(Math.max(...localTriangles(o,p,'doors').filter(t=>t.c[1]<3).flatMap(t=>t.v.map(v=>v[2]))),26/12);
  const c=localTriangles(o,p,'counter');near(Math.max(...c.flatMap(t=>t.v.map(v=>v[2]))),27.5/12);
  assert.ok(c.some(t=>Math.abs(t.n[0])>.9&&t.c[2]>25.5/12),'counter step has return face');
  near(Math.max(...localTriangles(o,p,'doors').filter(t=>t.c[1]>4).flatMap(t=>t.v.map(v=>v[2]))),1,'uppers stay put');
  const plain=await build(plan([{type:'filler',variant:'plain',upper:{type:'none'}}]),tier);
  const fluted=await build(plan([{type:'filler',variant:'fluted',upper:{type:'none'}}]),tier);
  assert.equal(tris(slot(fluted,'doors'))-tris(slot(plain,'doors')),tier==='high'?3*12:0,'3 flutes or Low plain');
  const ap=plan([{type:'fridge',alcove:true}]),ao=await build(ap,tier);
  assert.ok(localTriangles(ao,ap,'doors').some(t=>t.c[1]>70/12&&t.c[2]>23/12),'alcove bridge at 24 in depth');
 }
});
await regression('Task 25 island front pull-forward grows fit and leaves back row fixed',async()=>{
 for(const tier of ['high','low'])for(const type of ['base','rangetop','beverage_fridge','appliance_bay','filler','sink']){
  const p=islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[12,12],faces:'both',seating:{side:'none'},elements:[{type,width_in:type==='filler'?3:type==='beverage_fridge'?24:36,forward_in:2}]}]);
  const b=p.buildings[0],r=b.runs[0],f=islandFrame(b,r);near(f.counter.lo[1],-3.5/12);near(f.counter.hi[1],49.5/12);
  const o=await build(p,tier),rows=s=>islandLocalTriangles(o,p,s);
  const zero=structuredClone(p);delete zero.buildings[0].runs[0].elements[0].forward_in;const f0=islandFrame(zero.buildings[0],zero.buildings[0].runs[0]);
  assert.deepEqual(f.footprint.slice(2),f0.footprint.slice(2),'back footprint corners stay fixed');
  assert.ok(rows('doors').some(t=>t.c[2]<0)||type==='beverage_fridge','front moved');
  near(Math.max(...rows('doors').flatMap(t=>t.v.map(v=>v[2]))),4,'back row stays 48 in');
  near(Math.max(...rows('counter').flatMap(t=>t.v.map(v=>v[2]))),49.5/12,'back counter unchanged');
  if(type==='rangetop')assert.ok(rows('counter').filter(t=>t.c[0]>0&&t.c[0]<3).every(t=>t.c[2]>=2-1e-4),'only front rangetop cut');
 }
});
await regression('Task 25 sink has separate finish and faucet stays stainless',async()=>{
 for(const tier of ['high','low'])for(const style of ['undermount','apron','drop_in']){
  const p=plan([{type:'sink',style,upper:{type:'none'}}]),o=await build(p,tier);
  assert.ok(slot(o,'sink').length,'sink slot exists');
  assert.ok(localTriangles(o,p,'sink').every(t=>t.c[1]<=36.25/12),'faucet excluded');
  assert.ok(localTriangles(o,p,'appliance').some(t=>t.c[1]>3.5),'faucet remains appliance');
  assert.notEqual(slot(o,'sink')[0].material,slot(o,'appliance')[0].material,'separate draw');
  if(style==='apron'){assert.equal(slot(o,'sink')[0].material.color.getHexString(),'f2f3f5');near(slot(o,'sink')[0].material.roughness,.25);}
 }
});
await regression('Task 25 appliance bay toe kick reaches the floor and follows pull-forward',async()=>{
 for(const tier of ['high','low'])for(const toe_kick of [false,true])for(const forward_in of [0,3]){
  const p=plan([{type:'appliance_bay',forward_in,upper:{type:'none'}}],{style:{toe_kick}}),o=await build(p,tier);
  const toe=localTriangles(o,p,'box').filter(t=>t.v.every(v=>v[1]<=4/12+1e-4)&&t.c[1]<4/12-1e-4);
  assert.ok(toe.length,'box slot reaches floor');near(Math.min(...toe.flatMap(t=>t.v.map(v=>v[1]))),0);
  near(Math.max(...toe.flatMap(t=>t.v.map(v=>v[2]))),(toe_kick?21+forward_in:23.25+forward_in)/12);
  if(toe_kick)near(Math.max(...toe.flatMap(t=>t.v.map(v=>v[1]))),4/12,'toe kick top at 4 in');
 }
});
await regression('Task 25 three-column island ends follow only their own pull-forward at High and Low',async()=>{
 for(const tier of ['high','low'])for(const kind of ['panel','waterfall','legs'])for(const side of ['left','right'])for(const seating of ['none',side])for(const pulled of [0,1,2]){
  const elements=Array.from({length:3},(_,i)=>({type:'base',width_in:24,...(i===pulled?{forward_in:3}:{})}));
  const p=islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[12,12],seating:{side:seating,overhang_in:12},ends:{left:'none',right:'none',[side]:kind},elements}]);
  const o=await build(p,tier),slotName=kind==='panel'?'doors':kind==='waterfall'?'counter':'box';
  const end=islandLocalTriangles(o,p,slotName).filter(t=>(side==='left'?t.c[0]<0:t.c[0]>6)&&t.c[1]<34.5/12-1e-4);
  assert.ok(end.length,kind+' '+side);
  const forward=pulled===(side==='left'?0:2)?3:0;
  // Furniture legs retain the 1.5 in counter reveal; seating-side legs meet the counter front.
  near(Math.min(...end.flatMap(t=>t.v.map(v=>v[2]))),-(forward+(kind==='waterfall'||kind==='legs'&&seating===side?1.5:0))/12);
 }
});
await regression('Task 27 apron stiles close both front slots on walls and islands',async()=>{
 for(const tier of ['high','low'])for(const island of [false,true]){
  const e={type:'sink',width_in:36,style:'apron',upper:{type:'none'}};
  const p=island?islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[10,8],rotation:37,elements:[e]}]):plan([e]);
  const o=await build(p,tier),read=s=>island?islandLocalTriangles(o,p,s):localTriangles(o,p,s);
  // Reflect the island front back into cabinet-depth coordinates.
  const rows=s=>read(s).map(t=>({...t,v:t.v.map(v=>[v[0],v[1],island?2-v[2]:v[2]])}));
  const a=island?0:17,b=a+3,bot=26/12,top=34.5/12;
  for(const [l,r] of [[a,a+1.5/12],[b-1.5/12,b]]){
   const faces=rows('doors').filter(t=>t.v.every(v=>Math.abs(v[2]-2)<1e-4&&v[0]>=l-1e-4&&v[0]<=r+1e-4&&v[1]>=bot-1e-4&&v[1]<=top+1e-4));
   const area=faces.reduce((sum,{v:[u,v,w]})=>sum+Math.abs((v[0]-u[0])*(w[1]-u[1])-(w[0]-u[0])*(v[1]-u[1]))/2,0);
   near(area,(r-l)*(top-bot)); // Whole front rectangle, with no gap.
   const back=rows('box').filter(t=>t.v.every(v=>v[0]>=l-1e-4&&v[0]<=r+1e-4&&v[1]>=bot-1e-4&&v[1]<=top+1e-4));
   assert.ok(back.length,'box stile behind each face');near(Math.min(...back.flatMap(t=>t.v.map(v=>v[2]))),0);near(Math.max(...back.flatMap(t=>t.v.map(v=>v[2]))),23.25/12);
  }
  const lower=rows('doors').filter(t=>t.v.every(v=>v[1]<=bot+1e-4&&v[2]>=23.25/12-1e-4));
  near(Math.min(...lower.flatMap(t=>t.v.map(v=>v[1]))),5/12+(tier==='high'?1/192:0));
 }
});
await regression('Task 27 sink styles and faucets at both tiers',async()=>{
 for(const tier of ['high','low'])for(const style of ['undermount','apron','drop_in']){
  const p=plan([{type:'sink',width_in:36,style,upper:{type:'none'}}]),o=await build(p,tier);
  const sink=localTriangles(o,p,'sink'),faucet=localTriangles(o,p,'appliance'),counter=localTriangles(o,p,'counter'),doors=localTriangles(o,p,'doors');
  assert.ok(faucet.some(t=>t.c[1]>3.5),'faucet exists at '+tier);
  if(style==='apron'){
   assert.ok(!counter.some(t=>t.c[0]>17.125&&t.c[0]<19.875&&t.c[2]>3/12),'no counter strip in front of apron');
   assert.ok(sink.some(t=>t.v.every(v=>Math.abs(v[2]-25.5/12)<1e-4)&&t.c[1]<3),'apron face flush with counter');
   assert.ok(doors.filter(t=>t.c[0]>17.1251&&t.c[0]<19.8749).every(t=>t.v.every(v=>v[1]<=(36-10)/12+.0001)),'doors stop below apron');
  }else if(style==='drop_in')assert.ok(sink.some(t=>Math.abs(t.c[1]-36.25/12)<1e-4),'drop-in rim');
  const baseline=await build(plan([{type:'sink',width_in:36,upper:{type:'none'}}]),tier);
  assert.equal(meshes(o).length,meshes(baseline).length,'sink style adds no draws');
  if(style==='undermount')for(const slotName of ['box','doors','counter','appliance','sink'])assert.deepEqual(verts(slot(o,slotName)),verts(slot(baseline,slotName)),'default undermount fingerprint unchanged');
 }
});
await regression('Task 27 full backsplash per column and canopy floats in front',async()=>{
 for(const type of ['none','shelf','floating_shelf','hood','chimney_hood','microwave']){
  const p=plan([{type:['hood','chimney_hood','microwave'].includes(type)?'range':'base',width_in:30,backsplash:'full',upper:{type}}]),o=await build(p);
  near(Math.max(...localTriangles(o,p,'backsplash').flatMap(t=>t.v.map(v=>v[1]))),type==='microwave'?54/12:9);
  if(type==='hood')assert.ok(localTriangles(o,p,'appliance').filter(t=>t.c[1]>5).every(t=>t.v.every(v=>v[2]>=.375/12-.0001)),'hood is in front of backsplash');
 }
});
await regression('Task 27 range hood to microwave adds zero draws at both tiers',async()=>{
 const {kitchenStats}=await import(file('static/twin/kitchen_cost.js'));
 for(const tier of ['high','low']){
  const stats=[];
  // An ordinary kitchen has cabinets already sharing its box/door material.
  // Keep that context while changing only the fixture above the range.
  for(const type of ['hood','microwave'])stats.push(kitchenStats((await build(plan([{type:'base',width_in:30},{type:'range',width_in:30,upper:{type}}]),tier)).root,{tier}));
  assert.equal(stats[1].draws-stats[0].draws,0,'range hood to microwave draw delta');
  console.log('RANGE_MICROWAVE_COST '+JSON.stringify({tier,hood:stats[0],microwave:stats[1],deltaDraws:stats[1].draws-stats[0].draws}));
 }
});
await regression('Task 27 microwave bottom cabinet and fit red',async()=>{
 for(const tier of ['high','low']){
  const p=plan([{type:'range',width_in:30,upper:{type:'microwave'}}]),o=await build(p,tier);
  const appliance=localTriangles(o,p,'appliance').filter(t=>t.c[1]>4);
  near(Math.min(...appliance.flatMap(t=>t.v.map(v=>v[1]))),54/12);
  near(Math.max(...appliance.flatMap(t=>t.v.map(v=>v[1]))),71/12);
  assert.ok(localTriangles(o,p,'doors').some(t=>t.c[1]>71/12),'cabinet above');
  for(const [extra,width,y] of [[{bottom_in:48},30,5],[{},36,5],[{height_in:24},30,6.1]]){
   const bad=plan([{type:'range',width_in:width,upper:{type:'microwave'}}],{uppers:extra}),red=await build(bad,tier);
   assert.ok(localTriangles(red,bad,'red').some(t=>t.c[1]>y),'microwave issue is red');
  }
 }
});
await regression('Task 27 cooktop-only microwave adds one appliance draw and no shader or texture',async()=>{
 const {kitchenStats}=await import(file('static/twin/kitchen_cost.js'));
 for(const tier of ['high','low']){
  const base=plan([{type:'cooktop',width_in:30,upper:{type:'cabinet'}}],{style:{hardware:'none'}}),p=plan([{type:'cooktop',width_in:30,upper:{type:'microwave'}}],{style:{hardware:'none'}});
  const old=await build(base,tier),o=await build(p,tier),before=kitchenStats(old.root,{tier}),after=kitchenStats(o.root,{tier});
  assert.deepEqual(after,{draws:5,triangles:tier==='high'?432:192,tier});
  assert.equal(after.draws,before.draws+1,'cooktop microwave adds appliance draw');
  const mats=meshes(o).map(m=>m.material);assert.ok(mats.every(m=>m.isMeshStandardMaterial));assert.equal(mats.flatMap(m=>Object.values(m).filter(v=>v?.isTexture)).length,0);
  console.log('COOKTOP_MICROWAVE_COST '+JSON.stringify({tier,...after,deltaDraws:after.draws-before.draws,newShaderPrograms:0,newTextureUnits:0}));
 }
});
await regression('Task 27 separate demo apron and microwave is valid and cost pinned',async()=>{
 const {kitchenStats}=await import(file('static/twin/kitchen_cost.js'));
 assert.ok(config.fixtureDemo.buildings[0].runs.some(r=>r.elements.some(e=>e.type==='sink'&&e.style==='apron')));
 assert.ok(config.fixtureDemo.buildings[0].runs.some(r=>r.elements.some(e=>e.upper?.type==='microwave')));
 for(const tier of ['high','low']){
  const o=await build(config.fixtureDemo,tier),stats=kitchenStats(o.root,{tier});
  assert.deepEqual(stats,{triangles:tier==='high'?3850:1858,draws:8,tier});
  console.log('FIXTURE_DEMO_COST '+JSON.stringify(stats));
 }
});
await regression('drag group starts in the settled building frame and restores source buffers',async()=>{
 const {createRunDrag}=await import(file('static/twin/run_drag.js')),{boxGeometry}=await import(file('static/twin/twin_generator.js'));
 const p=plan(),b=p.buildings[0];b.position=[13,7];b.rotation=37;b.base=2;
 const o=await build(p);o.root.updateMatrixWorld(true);
 const rows=o.pickObjects.get('b:run:0').userData.partObjects,expected=new THREE.Box3();
 for(const row of rows){row.group.updateWorldMatrix(true,false);row.object.geometry.computeBoundingBox();expected.union(row.object.geometry.boundingBox.clone().applyMatrix4(row.group.matrixWorld));}
 const parts=rows.map(r=>r.object),parent=o.groups.levels['b:L'];
 const originals=[];parent.traverse(m=>{if(m.isMesh&&m.geometry?.attributes.position)originals.push([m.geometry.attributes.position,m.geometry.attributes.position.array.slice()]);});
 const drag=createRunDrag({building:b,run:b.runs[0],parent,parts,boxGeometry,tier:'high'});assert.ok(drag);o.root.updateMatrixWorld(true);
 const actual=new THREE.Box3().setFromObject(drag.group);for(const axis of ['x','y','z']){near(actual.min[axis],expected.min[axis]);near(actual.max[axis],expected.max[axis]);}
 drag.dispose();for(const [attribute,values] of originals)assert.deepEqual(attribute.array,values,'cancel restores every source vertex');
});
// Compare visible gesture leaves with source parts in world feet, including
// building yaw/base and the wall/island pivot (not just the group's transform).
const visibleMeshes=root=>{const out=[];root.traverseVisible(o=>{if(o.isMesh)out.push(o);});return out;};
function worldBounds(rows){
 const out=new THREE.Box3();for(const o of rows){o.updateWorldMatrix(true,false);const p=o.geometry.attributes.position;
  for(let i=0;i<p.count;i++)out.expandByPoint(new THREE.Vector3().fromBufferAttribute(p,i).applyMatrix4(o.matrixWorld).divideScalar(.3048));}
 return out;
}
function settledBounds(model){
 const out=new THREE.Box3();for(const row of model.pickObjects.get('b:run:0').userData.partObjects){row.group.updateWorldMatrix(true,false);const p=row.object.geometry.attributes.position;
  for(let i=0;i<p.count;i++)out.expandByPoint(new THREE.Vector3().fromBufferAttribute(p,i).applyMatrix4(row.group.matrixWorld).divideScalar(.3048));}
 return out;
}
function compareDrag(drag,cold){
 const rows=visibleMeshes(drag.group),a=worldBounds(rows),b=settledBounds(cold);
 for(const end of ['min','max'])for(const axis of ['x','y','z'])near(a[end][axis],b[end][axis]);
 assert.equal(tris(rows),tris(source(cold)),'live/settled triangles');
}
await regression('Freestanding tub move, rotate and resized fallback match cold geometry',async()=>{
 const {createRunDrag}=await import(file('static/twin/run_drag.js')),{boxGeometry}=await import(file('static/twin/twin_generator.js'));
 for(const tier of ['high','low'])for(const filler of ['left','right','none']){
  const p=plan([{type:'freestanding_tub',variant:'slipper',filler}],{kind:'bath_floor',host:{floor:'room'},at:[15,12],rotation:37}),b=p.buildings[0],r=b.runs[0];
  b.position=[3,-2];b.rotation=23;b.base=1;
  const o=await build(p,tier),partsFor=id=>source(o,id),drag=createRunDrag({building:b,run:r,parent:o.groups.levels['b:L'],parts:partsFor(r.id),partsFor,boxGeometry,tier});
  assert.ok(drag);
  try{
   const next=structuredClone(p),nb=next.buildings[0],nr=nb.runs[0];nr.at=[16,13];nr.rotation=90;
   const cold=await build(next,tier);assert.equal(drag.update(nb,nr),true);compareDrag(drag,cold);
   nr.elements[0].width_in=72;const resized=await build(next,tier);assert.equal(drag.update(nb,nr),false);drag.preview(nb);compareDrag(drag,resized);
  }finally{drag.dispose();}
 }
});
await regression('moved south, west and rotated island match cold geometry in a posed building',async()=>{
 const {createRunDrag}=await import(file('static/twin/run_drag.js')),{boxGeometry}=await import(file('static/twin/twin_generator.js'));
 for(const kind of ['south','west','island']){
  const p=plan([{type:'base',width_in:36}]),b=p.buildings[0],r=b.runs[0];b.position=[13,7];b.rotation=37;b.base=2;
  if(kind==='west')r.host.wall='west';
  if(kind==='island'){r.kind='island';r.host={floor:'room'};r.at=[12,12];r.rotation=10;}
  const o=await build(p),next=structuredClone(p),nr=next.buildings[0].runs[0];
  if(kind==='island'){nr.at=[14,13];nr.rotation=40;}else nr.at+=kind==='south'?1.75:-2.5;
  const cold=await build(next),partsFor=id=>source(o,id),drag=createRunDrag({building:b,run:r,parent:o.groups.levels['b:L'],parts:partsFor(r.id),partsFor,boxGeometry,tier:'high'});
  try{assert.equal(drag.update(next.buildings[0],nr),true,kind+' transform');compareDrag(drag,cold);}finally{drag.dispose();}
 }
});
await regression('Task 33 dirty fallback returns with one mask and disposed drags ignore queued additions',async()=>{
 const {createRunDrag}=await import(file('static/twin/run_drag.js')),{boxGeometry}=await import(file('static/twin/twin_generator.js'));
 const p=plan(),b=p.buildings[0],o=await build(p),partsFor=id=>source(o,id),wrapper=o.groups.levels['b:L'];
 const drag=createRunDrag({building:b,run:b.runs[0],parent:wrapper,parts:partsFor('run:0'),partsFor,boxGeometry,tier:'high'}),parent=drag.group.parent;
 const next=structuredClone(b);next.openings=[{id:'drag-window',kind:'window',wall:'south',at:18,width:1,sill:4,head:7}];drag.preview(next);
 let masks=0;const counted=e=>{if(e.child===drag.group)masks++;};parent.addEventListener('childadded',counted);
 const late=new THREE.Group();parent.add(late);
 assert.equal(drag.update(b,b.runs[0]),true);assert.equal(masks,1,'dirty fallback-to-transform frame masks once');
 parent.add(new THREE.Group());drag.dispose();const before=masks;await Promise.resolve();assert.equal(masks,before,'disposed microtask does not mask or reattach drag');assert.equal(drag.group.parent,null);
 parent.removeEventListener('childadded',counted);late.removeFromParent();
});
await regression('Task 33 new sink in preview borrows authored appliance tint',async()=>{
 const {createRunDrag}=await import(file('static/twin/run_drag.js')),{boxGeometry}=await import(file('static/twin/twin_generator.js'));
 for(const tier of ['high','low']){
  const p=plan([{type:'dishwasher',upper:{type:'none'}}],{materials:{appliance:{id:'stainless',color:'#182838'}}}),b=p.buildings[0],o=await build(p,tier),partsFor=id=>source(o,id);
  const drag=createRunDrag({building:b,run:b.runs[0],parent:o.groups.levels['b:L'],parts:partsFor('run:0'),partsFor,boxGeometry,tier});
  try{const next=structuredClone(b);next.runs[0].elements=[{type:'sink',upper:{type:'none'}}];drag.preview(next);
   const sinks=visibleMeshes(drag.group).filter(o=>o.userData.bakePart==='kitchen-run-sink');assert.ok(sinks.length);assert.ok(sinks.every(o=>o.material.color.getHexString()==='182838'));
  }finally{drag.dispose();}
 }
});
await regression('Task 25 sink defaults inherit authored appliance finish except apron',async()=>{
 const {createRunDrag}=await import(file('static/twin/run_drag.js')),{boxGeometry}=await import(file('static/twin/twin_generator.js'));
 for(const tier of ['high','low'])for(const style of ['undermount','drop_in','apron'])for(const override of [false,true]){
  const materials={appliance:{id:'stainless',color:'#182838'},...(override?{sink:{id:'stainless',color:'#456789'}}:{})};
  const p=plan([{type:'sink',style,upper:{type:'none'}}],{materials}),b=p.buildings[0],r=b.runs[0],o=await build(p,tier);
  const expected=override?'456789':style==='apron'?'f2f3f5':'182838';
  assert.equal(slot(o,'sink')[0].material.color.getHexString(),expected,'settled sink finish');
  const next=structuredClone(p),nr=next.buildings[0].runs[0];nr.elements[0].forward_in=2;
  const cold=await build(next,tier),partsFor=id=>source(o,id),drag=createRunDrag({building:b,run:r,parent:o.groups.levels['b:L'],parts:partsFor(r.id),partsFor,boxGeometry,tier});
  try{
   assert.equal(drag.update(next.buildings[0],nr),false);drag.preview(next.buildings[0]);compareDrag(drag,cold);
   const sinks=visibleMeshes(drag.group).filter(m=>m.userData.bakePart==='kitchen-run-sink');
   assert.ok(sinks.length);assert.ok(sinks.every(m=>m.material.color.getHexString()===expected),'drag sink finish');
  }finally{drag.dispose();}
 }
});
await regression('Task 25 beverage and single wine handles follow the nearest wall end during live drag',async()=>{
 const {createRunDrag}=await import(file('static/twin/run_drag.js')),{boxGeometry}=await import(file('static/twin/twin_generator.js'));
 for(const tier of ['high','max'])for(const type of ['beverage_fridge','wine_column']){
  const p=plan([{type,upper:{type:'none'}}],{at:10}),b=p.buildings[0],r=b.runs[0],o=await build(p,tier),next=structuredClone(p),nr=next.buildings[0].runs[0];nr.at=25;
 const cold=await build(next,tier),partsFor=id=>source(o,id),drag=createRunDrag({building:b,run:r,parent:o.groups.levels['b:L'],parts:partsFor(r.id),partsFor,boxGeometry,tier});
 try{assert.equal(drag.update(next.buildings[0],nr),false,'handle flips at midpoint');drag.preview(next.buildings[0]);compareDrag(drag,cold);
  const before=localTriangles(o,p,'hardware').filter(t=>t.c[1]<7),after=localTriangles(cold,next,'hardware').filter(t=>t.c[1]<7);
   assert.ok(before.length&&after.length,'appliance handles present below the wine bridge');
  assert.ok(before.every(t=>t.c[0]>9.5),'away from left end');assert.ok(after.every(t=>t.c[0]<23.5),'away from right end');
 }finally{drag.dispose();}
 }
});
await regression('Task 25 flutes racks open bins and alcove door counts obey dimensions',async()=>{
 for(const tier of ['high','low']){
  for(const width_in of [1,3,6]){
   const p=plan([{type:'filler',width_in,variant:'fluted',upper:{type:'none'}}]),o=await build(p,tier);
   const n=Math.max(2,Math.floor((width_in-.25)/.75));assert.equal(tris(slot(o,'doors')),12*(1+(tier==='high'?n:0)));
  }
  const wine=plan([{type:'wine_column',width_in:36,variant:'double'}]),w=await build(wine,tier);
  const rack=localTriangles(w,wine,'box').filter(t=>t.c[1]<7);assert.equal(rack.length,tier==='high'?13*12:0);
  if(tier==='high')assert.ok(rack.some(t=>t.c[2]>23/12),'racks visible between interior and glass');
  const bay=plan([{type:'appliance_bay',upper:{type:'none'}}]),o=await build(bay,tier);
  const bins=localTriangles(o,bay,'doors').filter(t=>t.c[1]<2);assert.equal(bins.length,tier==='high'?2*5*12:2*12,'open boxes at High, solids at Low');
  const b=volumeBounds(slot(o,'doors'));assert.ok(b[1][1]>28/12,'6 in drawer above bins');
  for(const width_in of [24,36]){
   const p=plan([{type:'fridge',width_in,alcove:true}]),o=await build(p,tier);
   assert.equal(source(o).reduce((n,m)=>n+(m.geometry.userData.kitchenDoors||0),0),width_in===24?1:2);
  }
 }
});
await regression('Task 25 live drag fallback rebuilds every new part with settled finishes',async()=>{
 const {createRunDrag}=await import(file('static/twin/run_drag.js')),{boxGeometry}=await import(file('static/twin/twin_generator.js'));
 for(const tier of ['high','low']){
  const p=plan([{type:'sink',style:'apron'},{type:'sink'},{type:'beverage_fridge'},{type:'rangetop',forward_in:2},{type:'filler',variant:'fluted'},{type:'appliance_bay'},{type:'wine_column'},{type:'fridge',alcove:true}]),b=p.buildings[0],r=b.runs[0];r.at=30;
  const o=await build(p,tier),next=structuredClone(p),nr=next.buildings[0].runs[0];nr.elements[3].forward_in=3;
  const cold=await build(next,tier),partsFor=id=>source(o,id),drag=createRunDrag({building:b,run:r,parent:o.groups.levels['b:L'],parts:partsFor(r.id),partsFor,boxGeometry,tier});
  try{
   assert.equal(drag.update(next.buildings[0],nr),false);drag.preview(next.buildings[0]);compareDrag(drag,cold);
   const settled=new Set(source(o).map(m=>m.material));
   assert.ok(visibleMeshes(drag.group).every(m=>settled.has(m.material)),'fallback borrows settled materials, including both sink finishes');
   const ceramic=source(o).find(m=>m.userData.runFinishSlot==='sink-ceramic').material,steel=source(o).find(m=>m.userData.runFinishSlot==='sink').material;
    assert.notEqual(ceramic,steel);assert.ok(visibleMeshes(drag.group).some(m=>m.material===ceramic));assert.ok(visibleMeshes(drag.group).some(m=>m.material===steel));
   }finally{drag.dispose();}
  }
});
await regression('Task 27 apron drop-in and microwave drag fallback match cold geometry',async()=>{
 const {createRunDrag}=await import(file('static/twin/run_drag.js')),{boxGeometry}=await import(file('static/twin/twin_generator.js'));
 for(const tier of ['high','low'])for(const kind of ['apron','drop_in','microwave','island']){
  const p=plan([{type:'sink',width_in:36,style:kind==='island'?'apron':kind==='microwave'?'undermount':kind,upper:{type:'none'}}]),b=p.buildings[0],r=b.runs[0];
  if(kind==='microwave')r.elements=[{type:'range',width_in:30,upper:{type:'microwave'}}];
  if(kind==='island'){r.kind='island';r.host={floor:'room'};r.at=[12,12];r.rotation=37;}
  const o=await build(p,tier),next=structuredClone(p),nr=next.buildings[0].runs[0];nr.elements[0].width_in+=6;
  const cold=await build(next,tier),partsFor=id=>source(o,id),drag=createRunDrag({building:b,run:r,parent:o.groups.levels['b:L'],parts:partsFor(r.id),partsFor,boxGeometry,tier});
  try{assert.equal(drag.update(next.buildings[0],nr),false);drag.preview(next.buildings[0]);compareDrag(drag,cold);}finally{drag.dispose();}
 }
});
await regression('window cuts fall back for one frame and return to the cloned transform',async()=>{
 const {createRunDrag}=await import(file('static/twin/run_drag.js')),{boxGeometry}=await import(file('static/twin/twin_generator.js'));
 const p=plan([{type:'base',width_in:48}]),b=p.buildings[0],r=b.runs[0];b.position=[13,7];b.rotation=37;b.base=2;
 b.openings=[{id:'w',kind:'window',wall:'south',at:22,width:2,sill:4,head:7}];
 const o=await build(p),next=structuredClone(p);next.buildings[0].runs[0].at+=3;
 const cold=await build(next),partsFor=id=>source(o,id),drag=createRunDrag({building:b,run:r,parent:o.groups.levels['b:L'],parts:partsFor(r.id),partsFor,boxGeometry,tier:'high'});
 try{
  assert.equal(drag.update(next.buildings[0],next.buildings[0].runs[0]),false);drag.preview(next.buildings[0]);compareDrag(drag,cold);
  drag.preview(next.buildings[0]);compareDrag(drag,cold);
  assert.equal(drag.update(b,r),true);compareDrag(drag,o);
 }finally{drag.dispose();}
});
await regression('corner and fit-kind changes leave the transform path',async()=>{
 const {createRunDrag}=await import(file('static/twin/run_drag.js')),{boxGeometry}=await import(file('static/twin/twin_generator.js'));
 for(const kind of ['corner','fit']){
  const p=kind==='corner'?cornerPlan('blind'):plan(),b=p.buildings[0],r=b.runs[0],o=await build(p),partsFor=id=>source(o,id);
  const drag=createRunDrag({building:b,run:r,parent:o.groups.levels['b:L'],parts:partsFor(r.id),partsFor,boxGeometry,tier:'high'});
  try{
   const next=structuredClone(b),nr=next.runs[0];
   if(kind==='corner'){nr.at=r.at-.05;assert.equal(drag.update(next,nr),false,'corner stays fixed during a sub-inch slide');}
   nr.at=kind==='corner'?r.at-1:1;
   assert.equal(drag.update(next,nr),false,kind+' eligibility changes');
   drag.preview(next);assert.equal(drag.update(b,r),true,kind+' returns to transform');
  }finally{drag.dispose();}
 }
});
await regression('authored rotated UVs survive cloning and fallback regeneration',async()=>{
 const {createRunDrag}=await import(file('static/twin/run_drag.js')),{boxGeometry}=await import(file('static/twin/twin_generator.js'));
 const p=plan([{type:'base',width_in:36}],{materials:{box:{id:'cabinet',uv:{u:.25,v:.5,rot:90}},doors:{id:'cabinet',uv:{u:.2,v:.1,rot:270}}}}),b=p.buildings[0],o=await build(p);
 const partsFor=id=>source(o,id),drag=createRunDrag({building:b,run:b.runs[0],parent:o.groups.levels['b:L'],parts:partsFor('run:0'),partsFor,boxGeometry,tier:'high'});
 const uvs=rows=>rows.map(o=>Array.from(o.geometry.attributes.uv.array));
 try{
  assert.deepEqual(uvs(visibleMeshes(drag.group)),uvs(source(o)),'cloned UVs are bit exact');
  const next=structuredClone(p);next.buildings[0].runs[0].elements[0].width_in=42;
  const cold=await build(next);assert.equal(drag.update(next.buildings[0],next.buildings[0].runs[0]),false);drag.preview(next.buildings[0]);
  // Static batching may reindex the source. Compare position/normal/UV
  // tuples rather than assuming the same vertex traversal order.
  const attributes=rows=>rows.map(o=>{
   const a=o.geometry.attributes,indices=o.geometry.index?.array||Array.from({length:a.position.count},(_,i)=>i);
   return Array.from(indices,i=>JSON.stringify([a.position.getX(i),a.position.getY(i),a.position.getZ(i),a.normal.getX(i),a.normal.getY(i),a.normal.getZ(i),a.uv.getX(i),a.uv.getY(i)].map(x=>Math.round(x*1e5)/1e5))).sort();
  });
  assert.deepEqual(attributes(visibleMeshes(drag.group)),attributes(source(cold)),'fallback uses settled UV group centre');
 }finally{drag.dispose();}
});
await regression('fallback borrows shared red and newly introduced dark/glass/hood slots',async()=>{
 const {createRunDrag}=await import(file('static/twin/run_drag.js')),{boxGeometry}=await import(file('static/twin/twin_generator.js'));
 const p=plan([{type:'base',width_in:36}]),b=p.buildings[0],o=await build(p),parent=o.groups.levels['b:L'];
 const local=parent.children.find(g=>g.userData.levelKey==='b:L')||parent,shared=local.userData.runDragMaterials;
 const partsFor=id=>source(o,id),drag=createRunDrag({building:b,run:b.runs[0],parent,parts:partsFor('run:0'),partsFor,boxGeometry,tier:'high'});
 try{
  const next=structuredClone(b);next.runs[0].at=1;drag.preview(next);
  assert.ok(visibleMeshes(drag.group).some(o=>o.material===shared.red),'new error slot uses red');
  next.runs[0].at=20;next.runs[0].elements=[{type:'base',width_in:36,upper:{type:'glass'}}];drag.preview(next);
  assert.ok(visibleMeshes(drag.group).some(o=>o.material===shared.glass),'new glass slot');
  next.runs[0].elements=[{type:'range',width_in:36,upper:{type:'chimney_hood'}}];drag.preview(next);
  assert.ok(visibleMeshes(drag.group).some(o=>o.material===shared.dark),'new dark slot');
  assert.ok(visibleMeshes(drag.group).some(o=>o.material===shared.hood),'new hood slot');
  assert.ok(visibleMeshes(drag.group).every(o=>o.material?.isMaterial&&!o.material.isMeshBasicMaterial));
 }finally{drag.dispose();}
});
await regression('fallback clears deferred UV work after a material failure',async()=>{
 const {createRunDrag}=await import(file('static/twin/run_drag.js')),{boxGeometry}=await import(file('static/twin/twin_generator.js'));
 const p=plan([{type:'base',width_in:36}],{materials:{box:{id:'cabinet',uv:{u:.25,v:.5,rot:90}}}}),b=p.buildings[0],o=await build(p),partsFor=id=>source(o,id);
 const drag=createRunDrag({building:b,run:b.runs[0],parent:o.groups.levels['b:L'],parts:partsFor('run:0'),partsFor,boxGeometry,tier:'high'}),finish=slot(o,'box')[0].material;
 const tile=finish.userData.tileFt,descriptor=Object.getOwnPropertyDescriptor(finish.userData,'tileFt');
 try{
  Object.defineProperty(finish.userData,'tileFt',{configurable:true,get(){throw new Error('invented UV failure');}});
  const broken=structuredClone(b);broken.runs[0].elements[0].width_in=48;
  assert.throws(()=>drag.preview(broken),/invented UV failure/);
  Object.defineProperty(finish.userData,'tileFt',{configurable:true,writable:true,value:tile});
  const recovered=structuredClone(b);recovered.runs[0].elements[0].width_in=42;drag.preview(recovered);
  const cold=await build({...p,buildings:[recovered]});compareDrag(drag,cold);
  const uv=rows=>rows.flatMap(o=>{const a=o.geometry.attributes,ix=o.geometry.index?.array||Array.from({length:a.position.count},(_,i)=>i);return Array.from(ix,i=>JSON.stringify([a.uv.getX(i),a.uv.getY(i)].map(v=>Math.round(v*1e5)/1e5)));}).sort();
  assert.deepEqual(uv(visibleMeshes(drag.group)),uv(source(cold)),'failed frame contributes no stale UV bounds');
 }finally{if(descriptor)Object.defineProperty(finish.userData,'tileFt',descriptor);else delete finish.userData.tileFt;drag.dispose();}
});
await regression('door red grows from 2 to 8 inches during a 6 inch slide',async()=>{
 const {createRunDrag}=await import(file('static/twin/run_drag.js')),{boxGeometry}=await import(file('static/twin/twin_generator.js'));
 const p=plan(),b=p.buildings[0],r=b.runs[0];b.openings=[{id:'door',kind:'door',wall:'south',at:21+1/3,width:3,sill:0,head:7}];
 const {runFit}=await import(file('static/twin/kitchen_runs.js'));assert.equal(runFit(b,r).find(i=>i.kind==='door').overrun_in,2);
 const o=await build(p),next=structuredClone(p);next.buildings[0].runs[0].at+=.5;
 assert.equal(runFit(next.buildings[0],next.buildings[0].runs[0]).find(i=>i.kind==='door').overrun_in,8);
 const cold=await build(next),partsFor=id=>source(o,id),drag=createRunDrag({building:b,run:r,parent:o.groups.levels['b:L'],parts:partsFor(r.id),partsFor,boxGeometry,tier:'high'});
 try{
  assert.equal(drag.update(next.buildings[0],next.buildings[0].runs[0]),false);drag.preview(next.buildings[0]);compareDrag(drag,cold);
  const red=visibleMeshes(drag.group).filter(o=>o.userData.bakePart==='kitchen-run-red');assert.ok(red.length);
  assert.deepEqual(volumeBounds(red),volumeBounds(slot(cold,'red')),'live red bounds equal cold red bounds');
 }finally{drag.dispose();}
});
await regression('fallback rebuilds only old/new corner neighbours and retains level-wide UV centre',async()=>{
 const {createRunDrag}=await import(file('static/twin/run_drag.js')),{boxGeometry}=await import(file('static/twin/twin_generator.js'));
 const p=cornerPlan('blind'),b=p.buildings[0],r=b.runs[0],uv={u:.25,v:.5,rot:90};
 for(const run of b.runs)run.materials={box:{id:'cabinet',uv},doors:{id:'cabinet',uv}};
 b.runs.push({id:'run:2',host:{wall:'south',side:'left'},at:28,elements:[{type:'pantry',width_in:48}],materials:{box:{id:'cabinet',uv},doors:{id:'cabinet',uv}}});
 const o=await build(p),partsFor=id=>source(o,id),unmoved=partsFor('run:2').map(o=>o.geometry.attributes.position.array.slice());
 const drag=createRunDrag({building:b,run:r,parent:o.groups.levels['b:L'],parts:partsFor(r.id),partsFor,boxGeometry,tier:'high'});
 const attrs=rows=>rows.flatMap(o=>{const a=o.geometry.attributes,ix=o.geometry.index?.array||Array.from({length:a.position.count},(_,i)=>i);return Array.from(ix,i=>JSON.stringify([a.position.getX(i),a.position.getY(i),a.position.getZ(i),a.uv.getX(i),a.uv.getY(i)].map(v=>Math.round(v*1e5)/1e5)));}).sort();
 try{
  for(const delta of [-.05,-1,0]){
   const next=structuredClone(p);next.buildings[0].runs[0].at+=delta;const cold=await build(next);
   drag.preview(next.buildings[0]);
   const rows=visibleMeshes(drag.group);assert.deepEqual([...new Set(rows.map(o=>o.userData.pieceId))].sort(),['run:0','run:1']);
   assert.equal(tris(rows),tris([...source(cold),...source(cold,'run:1')]));
   assert.deepEqual(attrs(rows),attrs([...source(cold),...source(cold,'run:1')]),'subset attributes match full cold build');
   partsFor('run:2').forEach((o,i)=>assert.deepEqual(o.geometry.attributes.position.array,unmoved[i],'unrelated run untouched'));
  }
 }finally{drag.dispose();}
});
await regression('same-line overlap partners match cold red after three and six inch slides',async()=>{
 const {createRunDrag}=await import(file('static/twin/run_drag.js')),{boxGeometry}=await import(file('static/twin/twin_generator.js'));
 for(const shift of [-.25,-.5,.5]){
  const p=plan(),b=p.buildings[0],r=b.runs[0];r.at=20;
  b.runs.push({...structuredClone(r),id:'run:1',at:22.5}); // 6 in overlap, no corner pair.
  const o=await build(p),next=structuredClone(p);next.buildings[0].runs[0].at+=shift;
  const cold=await build(next),partsFor=id=>source(o,id),drag=createRunDrag({building:b,run:r,parent:o.groups.levels['b:L'],parts:partsFor(r.id),partsFor,boxGeometry,tier:'high'});
  try{
   assert.equal(drag.update(next.buildings[0],next.buildings[0].runs[0]),false);drag.preview(next.buildings[0]);
   for(const id of ['run:0','run:1']){
    const red=visibleMeshes(drag.group).filter(o=>o.userData.pieceId===id&&o.userData.bakePart==='kitchen-run-red');
    if(shift===-.25)assert.ok(tris(red)>0,id+' three inch outward slide stays red');
    assert.deepEqual(volumeBounds(red),volumeBounds(slot(cold,'red',id)),id+' red bounds');
    assert.equal(tris(red),tris(slot(cold,'red',id)),id+' red triangles');
   }
   assert.ok(visibleMeshes(drag.group).some(o=>o.userData.pieceId==='run:1'),'old/new overlap partner rebuilt');
   assert.equal(drag.update(b,r),true,'return to original transform');
  }finally{drag.dispose();}
 }
});
await regression('island overlap partners lose their live red when dragged apart',async()=>{
 const {createRunDrag}=await import(file('static/twin/run_drag.js')),{boxGeometry}=await import(file('static/twin/twin_generator.js'));
 for(const wallRun of [false,true]){
  const p=plan(),b=p.buildings[0],r=b.runs[0];
  if(!wallRun){r.kind='island';r.host={floor:'room'};r.at=[12,12];}
  b.runs.push({id:'run:1',kind:'island',host:{floor:'room'},at:wallRun?[20,2]:[14.5,12],elements:[{type:'base',width_in:36}]});
  const o=await build(p);assert.ok(slot(o,'red','run:1').length,'initial island overlap is red');
  const next=structuredClone(p),nr=next.buildings[0].runs[0];if(wallRun)nr.at-=4;else nr.at=[8,12];
  const cold=await build(next),partsFor=id=>source(o,id),drag=createRunDrag({building:b,run:r,parent:o.groups.levels['b:L'],parts:partsFor(r.id),partsFor,boxGeometry,tier:'high'});
  try{
   assert.equal(drag.update(next.buildings[0],nr),false,'dependent red invalidates transform');drag.preview(next.buildings[0]);
   const partner=visibleMeshes(drag.group).filter(o=>o.userData.pieceId==='run:1');assert.ok(partner.length,'old overlap partner rebuilt');
   const red=partner.filter(o=>o.userData.bakePart==='kitchen-run-red');assert.equal(red.length,0,'partner no longer red');
   assert.deepEqual(volumeBounds(red),volumeBounds(slot(cold,'red','run:1')));
   assert.equal(tris(red),tris(slot(cold,'red','run:1')));assert.equal(tris(partner),tris(source(cold,'run:1')));
  }finally{drag.dispose();}
 }
});
await regression('flush wall ends and abutting runs slide clear for twenty transform frames',async()=>{
 const {createRunDrag}=await import(file('static/twin/run_drag.js')),{boxGeometry}=await import(file('static/twin/twin_generator.js'));
 for(const fixture of ['start','end','abutting']){
  const p=plan(),b=p.buildings[0],r=b.runs[0];r.at=fixture==='start'?runFrame(b,r).line.start+3:fixture==='end'?32:20;
  if(fixture==='abutting')b.runs.push({...structuredClone(r),id:'run:1',at:23});
  const o=await build(p),partsFor=id=>source(o,id),drag=createRunDrag({building:b,run:r,parent:o.groups.levels['b:L'],parts:partsFor(r.id),partsFor,boxGeometry,tier:'high'});
  try{
   const next=structuredClone(b);let fallbackFrames=0;
   for(let i=1;i<=20;i++){next.runs[0].at=r.at+(fixture==='start'?1:-1)*i/120;if(!drag.update(next,next.runs[0])){fallbackFrames++;drag.preview(next);}}
   assert.equal(fallbackFrames,0,fixture+' fallback frames');
  }finally{drag.dispose();}
 }
});
await regression('new hood slot borrows own box before another run or shared defaults',async()=>{
 const {createRunDrag}=await import(file('static/twin/run_drag.js')),{boxGeometry}=await import(file('static/twin/twin_generator.js'));
 const p=plan([{type:'base',width_in:36}],{materials:{box:{id:'cabinet',uv:{u:.2,v:.3,rot:90}}}}),b=p.buildings[0],o=await build(p),partsFor=id=>source(o,id);
 const own=slot(o,'box')[0].material,drag=createRunDrag({building:b,run:b.runs[0],parent:o.groups.levels['b:L'],parts:partsFor('run:0'),partsFor,boxGeometry,tier:'high'});
 try{const next=structuredClone(b);next.runs[0].elements=[{type:'range',width_in:36,upper:{type:'chimney_hood'}}];drag.preview(next);assert.ok(visibleMeshes(drag.group).some(o=>o.userData.bakePart==='kitchen-run-hood'&&o.material===own));}finally{drag.dispose();}
});
await regression('built-in lower and upper depths reach their authored fronts',async()=>{
 const p=plan([{type:'cabinet',depth_in:30,upper:{type:'cabinet',depth_in:18}}],{kind:'built_in'}),o=await build(p);
 const fronts=localTriangles(o,p,'doors');
 near(Math.max(...fronts.filter(t=>t.c[1]<3).flatMap(t=>t.v.map(v=>v[2]))),30/12);
 near(Math.max(...fronts.filter(t=>t.c[1]>4.5).flatMap(t=>t.v.map(v=>v[2]))),18/12);
});
await regression('hood issues colour visible surfaces and uppers mode fills canopy notches',async()=>{
 const p=plan([{type:'base',width_in:36},{type:'range',width_in:36,upper:{type:'chimney_hood'}},{type:'base',width_in:36}]);
 let o=await build(p);const tile=localTriangles(o,p,'backsplash');
 for(const x of [17.1,13.9])assert.ok(tile.some(t=>Math.abs(t.c[0]-x)<.16&&t.c[1]>4.5&&t.c[1]<5.5),'3 in strip');
 p.buildings[0].levels[0].ceiling=6.5;o=await build(p);
 assert.ok(localTriangles(o,p,'red').some(t=>t.c[1]>5.5),'short hood ceiling red');
 p.buildings[0].levels[0].ceiling=9;p.buildings[0].openings=[{id:'w',wall:'south',kind:'window',at:15.5,width:1,sill:5,head:8}];o=await build(p);
 assert.ok(localTriangles(o,p,'red').some(t=>t.c[1]>5.5&&t.c[0]>15&&t.c[0]<16),'hood window red');
 const fridge=plan([{type:'fridge',upper:{type:'stacked'}}]);fridge.buildings[0].levels[0].ceiling=7.5;o=await build(fridge);
 const red=localTriangles(o,fridge,'red');assert.ok(red.length);assert.ok(red.every(t=>t.v.every(v=>v[1]>=6-1e-4)),'red starts above fridge');
});
await regression('kitchen details upper parts at High and Low and conditional hood draw',async()=>{
 for(const tier of ['high','low'])for(const type of ['stacked','chimney_hood','hutch','niche','floating_shelf']){
  const p=plan([{type:type==='chimney_hood'?'range':'base',width_in:36,upper:{type}}],{style:{crown:true}}),o=await build(p,tier);
  assert.ok(source(o).length,type);
  assert.equal(slot(o,'red').length,0,type+' fits');
  assert.equal(slot(o,'hood').length,['chimney_hood','floating_shelf'].includes(type)?1:0,type);
  if(tier==='low')assert.equal(slot(o,'hardware').length,0,type+' no Low hardware');
  if(type==='stacked'){
   near(volumeBounds(slot(o,'box'))[1][1],9);assert.equal(countFronts(o),7,'3 lower + 4 upper tier doors');
   const fronts=localTriangles(o,p,'doors');
   assert.ok(fronts.some(t=>t.c[1]>7.5),'top tier');assert.ok(fronts.some(t=>t.c[1]>4.5&&t.c[1]<7.5),'lower tier');
  }
  if(type==='hutch'){
   assert.ok(localTriangles(o,p,'doors').some(t=>t.c[1]>36/12&&Math.abs(t.c[2]-12/12)<.08));
   const panels=localTriangles(o,p,'box').filter(t=>t.v.every(v=>v[1]>=36/12-1e-4)&&t.v.some(v=>v[2]>.5));
   near(Math.min(...panels.flatMap(t=>t.v.map(v=>v[1]))),36/12);
   assert.ok(panels.some(t=>Math.abs(t.n[0])>.99&&t.v.some(v=>Math.abs(v[1]-36/12)<1e-4)),'hutch side touches counter');
  }
  if(type==='niche')assert.ok(!localTriangles(o,p,'doors').some(t=>t.c[1]>4.5&&t.c[1]<6&&t.c[2]<1.1));
  if(type==='floating_shelf'){assert.equal(tris(slot(o,'hood')),24);near(volumeBounds(slot(o,'hood'))[2][1]-.25,10/12);}
 }
 for(const tier of ['high','low']){
  const merged=await build(plan([{type:'base',width_in:36,upper:{type:'floating_shelf'}},{type:'base',width_in:36,upper:{type:'floating_shelf'}}]),tier);
  assert.equal(tris(slot(merged,'hood')),24,'adjacent boards merge');
  assert.equal(slot(await build(plan(),tier),'hood').length,0);
 }
});
await regression('full backsplash height, hutch neighbour, chimney and window cuts',async()=>{
 for(const type of ['none','shelf','floating_shelf','chimney_hood','cabinet','glass','stacked','niche','hutch']){
  const p=plan([{type:type==='chimney_hood'?'range':'base',width_in:36,upper:{type}}],{backsplash:'full'}),o=await build(p);
  if(type==='hutch')assert.equal(slot(o,'backsplash').length,0);
  else near(volumeBounds(slot(o,'backsplash'))[1][1],['none','shelf','floating_shelf','chimney_hood'].includes(type)?9:4.5);
 }
 const p=plan([{type:'base',width_in:36,upper:{type:'stacked'}},{type:'base',width_in:36,upper:{type:'hutch'}}],{backsplash:'full'});
 let o=await build(p);assert.ok(localTriangles(o,p,'doors').some(t=>t.c[0]<17&&t.c[1]>8),'hutch next to stack reaches ceiling');
 const windowPlan=plan([{type:'range',width_in:36,upper:{type:'chimney_hood'}}],{backsplash:'full'});
 windowPlan.buildings[0].openings=[{id:'w',kind:'window',wall:'south',at:18.5,width:1,sill:4,head:7}];
 o=await build(windowPlan);
 for(const t of localTriangles(o,windowPlan,'backsplash'))assert.ok(!(t.c[0]>18&&t.c[0]<19&&t.c[1]>4&&t.c[1]<7),'window empty');
});
await regression('chimney dimensions, one liner quad and hood material fallback',async()=>{
 for(const tier of ['high','low']){
  const p=plan([{type:'range',width_in:36,upper:{type:'chimney_hood'}}],{materials:{box:{id:'cabinet',color:'#112233'}}}),o=await build(p,tier);
  const hood=localTriangles(o,p,'hood'),v=hood.flatMap(t=>t.v),ys=v.map(p=>p[1]);
  near(Math.min(...ys),66/12);near(Math.max(...ys),9);
  const bottom=v.filter(p=>Math.abs(p[1]-66/12)<1e-4);
  near(Math.max(...bottom.map(p=>p[0]))-Math.min(...bottom.map(p=>p[0])),36/12);
  near(Math.max(...bottom.map(p=>p[2])),21/12);
  for(const y of [78/12,80/12,9-3/12])assert.ok(v.some(p=>Math.abs(p[1]-y)<1e-4),'band at '+y);
  const liner=localTriangles(o,p,'appliance').filter(t=>t.v.every(p=>Math.abs(p[1]-(66-.05)/12)<1e-4));
  assert.equal(liner.length,2,'one steel quad');assert.ok(liner.every(t=>t.n[1]<-.99));
  assert.equal(slot(o,'hood')[0].material.color.getHexString(),'112233');
  const f=runFrame(p.buildings[0],p.buildings[0].runs[0]);
  for(const row of slot(o,'hood')){
   const {position:pos,normal:n,uv}=row.geometry.attributes;
   for(let i=0;i<pos.count;i++){
    const dx=pos.getX(i)-f.face[0],dz=-pos.getZ(i)-f.face[1];
    const x=p.buildings[0].runs[0].at+dx*f.along[0]+dz*f.along[1],z=dx*f.inward[0]+dz*f.inward[1];
    const nx=n.getX(i)*f.along[0]-n.getZ(i)*f.along[1],ax=Math.abs(nx),ay=Math.abs(n.getY(i)),az=Math.abs(n.getX(i)*f.along[1]+n.getZ(i)*f.along[0]);
    near(uv.getX(i),ax>=ay&&ax>=az?z:x);near(uv.getY(i),ay>ax&&ay>=az?z:pos.getY(i)-f.floor);
    if(ax>.5&&ay>.5)assert.ok(Math.abs(uv.getX(i)-uv.getY(i))>1e-6||Math.abs(z-(pos.getY(i)-f.floor))<1e-6,'sloped canopy side has u != v');
   }
  }
  p.buildings[0].runs[0].materials.hood={id:'cabinet',color:'#223344'};
  assert.equal(slot(await build(p,tier),'hood')[0].material.color.getHexString(),'223344');
  p.buildings[0].runs[0].elements[0].upper={type:'hood'};
  assert.equal(slot(await build(p,tier),'hood').length,0,'unused slot adds nothing');
 }
});
await regression('cuttable kitchen detail uppers respect window cuts at both tiers',async()=>{
 for(const tier of ['high','low'])for(const type of ['stacked','hutch','niche','floating_shelf']){
  const p=plan([{type:type==='chimney_hood'?'range':'base',width_in:36,upper:{type}}],{backsplash:'full'});
  p.buildings[0].openings=[{id:'w',kind:'window',wall:'south',at:18.5,width:1,sill:4,head:7}];
  const o=await build(p,tier);
  for(const s of ['box','doors','hood','backsplash'])for(const t of localTriangles(o,p,s)){
   assert.ok(!(t.c[0]>18+1e-4&&t.c[0]<19-1e-4&&t.c[1]>4+1e-4&&t.c[1]<7-1e-4),type+' '+s+' window clear');
  }
 }
});
await regression('detail uppers clear bare and panel fridge boxes and shelf heights stay separate',async()=>{
 for(const tier of ['high','low'])for(const variant of ['bare','panel'])for(const type of ['stacked','niche','floating_shelf']){
  const p=plan([{type:'fridge',width_in:36,variant,upper:{type}}]),o=await build(p,tier);
  const baseline=await build(plan([{type:'fridge',width_in:36,variant,upper:{type:'none'}}]),tier);
  const key=t=>JSON.stringify(t.v.map(v=>v.map(n=>Math.round(n*1e4))));
  for(const s of ['box','doors','hardware','hood']){
   const prior=new Set(localTriangles(baseline,p,s).map(key)),parts=localTriangles(o,p,s).filter(t=>!prior.has(key(t)));
   if(variant==='panel')assert.equal(parts.length,0,type+' panel fridge has no added upper');
   else for(const t of parts){
    if(s==='doors'&&type==='stacked'&&t.v.every(v=>v[0]<=17+.75/12+1e-4||v[0]>=20-.75/12-1e-4)){
     assert.ok(t.v.every(v=>v[1]>=-1e-4&&v[1]<=9+1e-4&&v[2]<=2+1e-4),'stacked fridge panel extends flush to ceiling');continue;
    }
    assert.ok(t.v.every(v=>v[1]>=72/12-1e-4),type+' upper starts above fridge');
    if(s==='box')assert.ok(t.v.every(v=>v[2]<=24/12+1e-4),'fridge-depth upper');
    const bounds=[0,1,2].map(i=>[Math.min(...t.v.map(v=>v[i])),Math.max(...t.v.map(v=>v[i]))]);
    const fridge=[[17,20],[0,70/12],[0,30/12]];
    assert.ok(bounds.some(([lo,hi],i)=>hi<=fridge[i][0]+1e-4||lo>=fridge[i][1]-1e-4),type+' no added part bounds intersect fridge');
   }
  }
 }
 for(const tier of ['high','low']){
  const p=plan([{type:'base',width_in:36,upper:{type:'floating_shelf'}},{type:'fridge',width_in:36,upper:{type:'floating_shelf'}},
   {type:'base',width_in:36,upper:{type:'floating_shelf'}}]),o=await build(p,tier);
  assert.equal(tris(slot(o,'hood')),72,'three separate pairs of boards at different bottoms');
  const boards=localTriangles(o,p,'hood');
  assert.ok(boards.some(t=>Math.abs(t.c[1]-54/12)<1e-4));assert.ok(boards.some(t=>Math.abs(t.c[1]-72/12)<1e-4));
 }
});
await regression('hood neighbour clearance, proud mantel, backsplash strips and low ceilings',async()=>{
 for(const tier of ['high','low']){
  for(const neighbour of ['base','sink','pantry','oven_tower','fridge'])for(const side of ['left','right']){
   const hood={type:'range',width_in:36,upper:{type:'chimney_hood'}},n={type:neighbour,width_in:neighbour==='oven_tower'?30:36,upper:{type:'none'}};
   const p=plan(side==='left'?[hood,n]:[n,hood]),o=await build(p,tier),r=p.buildings[0].runs[0],s=runFrame(p.buildings[0],r).elements.find(s=>s.type==='range');
   const v=localTriangles(o,p,'hood').flatMap(t=>t.v).filter(v=>Math.abs(v[1]-66/12)<1e-4);
   const clear=['base','sink'].includes(neighbour),extra=clear?3/12:0;
   near(Math.min(...v.map(v=>v[0])),s.lo_ft-(side==='left'?extra:0));near(Math.max(...v.map(v=>v[0])),s.hi_ft+(side==='right'?extra:0));
  }
  const p=plan([{type:'base',width_in:36,upper:{type:'stacked'}},{type:'range',width_in:36,upper:{type:'chimney_hood'}},
   {type:'base',width_in:36,upper:{type:'stacked'}}],{backsplash:'full'}),o=await build(p,tier);
  const hood=localTriangles(o,p,'hood'),band=hood.flatMap(t=>t.v).filter(v=>v[1]>=78/12-1e-4&&v[1]<=80/12+1e-4);
  near(Math.max(...band.map(v=>v[2])),12.5/12);
  const at78=band.filter(v=>Math.abs(v[1]-78/12)<1e-4);
  near(Math.max(...at78.map(v=>v[0]))-Math.min(...at78.map(v=>v[0])),(42*.6+1)/12);
  const splash=localTriangles(o,p,'backsplash');
  for(const [lo,hi] of [[17,17.25],[13.75,14]])assert.ok(splash.some(t=>t.c[0]>lo&&t.c[0]<hi&&t.c[1]>7),'full tile in neighbour strip');
  p.buildings[0].openings=[{id:'w',kind:'window',wall:'south',at:17,width:1,sill:5,head:8}];
  const windowed=await build(p,tier);
  for(const t of localTriangles(windowed,p,'backsplash'))assert.ok(!(t.c[0]>16.5&&t.c[0]<17.5&&t.c[1]>5&&t.c[1]<8),'window cuts added strips');
  // Fit colouring subdivides the hood at the window; its solid is preserved.
  const hoodArea=rows=>rows.reduce((sum,t)=>sum+new THREE.Triangle(...t.v.map(v=>new THREE.Vector3(...v))).getArea(),0);
  const hoodRegion=t=>t.c[1]>=66/12-1e-4&&t.c[0]>=14-1e-4&&t.c[0]<=17+1e-4;
  near(hoodArea([...localTriangles(windowed,p,'hood'),...localTriangles(windowed,p,'red').filter(hoodRegion)]),hoodArea(localTriangles(o,p,'hood')));
  delete p.buildings[0].runs[0].backsplash;p.buildings[0].openings=[];
  const normal=await build(p,tier),s=runFrame(p.buildings[0],p.buildings[0].runs[0]).elements[1];
  near(Math.max(...localTriangles(normal,p,'backsplash').filter(t=>t.c[0]>s.lo_ft&&t.c[0]<s.hi_ft).flatMap(t=>t.v.map(v=>v[1]))),66/12);
  for(const inches of [65,66,82]){
   const low=plan([{type:'range',width_in:36,upper:{type:'chimney_hood'}}]);low.buildings[0].levels[0].ceiling=inches/12;
   const drawn=await build(low,tier);
   assert.ok(!localTriangles(drawn,low,'appliance').some(t=>t.v.every(v=>Math.abs(v[1]-(66-.05)/12)<1e-4))||inches>66,'no liner at or below canopy');
   if(slot(drawn,'hood').length)assert.ok(volumeBounds(slot(drawn,'hood'))[1][1]<=inches/12+1e-4,'hood clamped to ceiling');
  }
  const low=plan([{type:'base',width_in:36,upper:{type:'stacked'}}]);low.buildings[0].levels[0].ceiling=6;
  assert.ok(tris(slot(await build(low,tier),'red'))>0,'short stack ceiling draws red');
 }
});
await regression('existing single-wall geometry retains pre-change triangle and bound pins',async()=>{
 const o=await build(plan());
 // Captured from HEAD's wall_face, kitchen_runs and kitchen_run_geometry modules.
 const pins={box:{triangles:72,bounds:[[17,20],[-4.967053879312289e-9,7.5],[.25,2.1875]]},
  doors:{triangles:300,bounds:[[17.00520896911621,19.99479103088379],[.421875,7.494791507720947],[1.1875,2.25]]},
  counter:{triangles:12,bounds:[[17,20],[2.875,3],[.25,2.375]]},
  backsplash:{triangles:12,bounds:[[17,20],[3,4.5],[.25,.28125]]},
  hardware:{triangles:60,bounds:[[18.00173568725586,18.99826431274414],[1.7899305820465088,5.08506965637207],[1.25,2.3333332538604736]]}};
 for(const [s,pin] of Object.entries(pins))assert.deepEqual({triangles:tris(slot(o,s)),bounds:volumeBounds(slot(o,s))},pin,s);
});
await regression('wall-run slot fingerprints include Task 33 panels and preserve unrelated fixtures',async()=>{
 const slotHashes=async(p,tier='high',combineSink=false)=>{
  const o=await build(p,tier),bySlot=new Map();
  for(const r of p.buildings[0].runs){
   for(const part of source(o,r.id)){
    const key=part.userData.bakePart;if(!key?.startsWith('kitchen-run-'))continue;
    let slotName=key.slice('kitchen-run-'.length);if(combineSink&&slotName==='sink')slotName='appliance';
    if(!bySlot.has(slotName))bySlot.set(slotName,[]);
    const g=part.geometry.index?part.geometry.toNonIndexed():part.geometry,pos=g.attributes.position;
    const q=v=>Math.round(v*1e4)||0;
    for(let i=0;i<pos.count;i+=3){
     const tri=[0,1,2].map(j=>`${q(pos.getX(i+j))},${q(pos.getY(i+j))},${q(-pos.getZ(i+j))}`).sort().join(';');
     bySlot.get(slotName).push(`${r.id}:${tri}`);
    }
    if(g!==part.geometry)g.dispose();
   }
  }
  const out={};
  for(const [k,rows] of [...bySlot.entries()].sort((a,b)=>a[0]<b[0]?-1:1)){
   rows.sort();out[k]=createHash('sha256').update(rows.join('\n')).digest('hex').slice(0,16);
  }
  return out;
 };
 const biFixture=()=>{
  const p=plan([],{}),b=p.buildings[0],rect18=[[0,0],[18,0],[18,16],[0,16]];
  b.levels[0].outline=rect18;b.rooms[0].polygon=rect18;
  b.walls=[{id:'south',level:'L',from:[0,0],to:[18,0],height:9,thickness:.5},{id:'east',level:'L',from:[18,0],to:[18,16],height:9,thickness:.5},
   {id:'north',level:'L',from:[18,16],to:[0,16],height:9,thickness:.5},{id:'west',level:'L',from:[0,16],to:[0,0],height:9,thickness:.5}];
  b.fireplaces=[{id:'fire:0',host:{wall:'south',side:'left'},at:9,width_ft:6,band_in:4,mantel:{style:'full'}}];
  b.runs=[{id:'run:0',kind:'built_in',host:{wall:'south',side:'left'},at:3,fill:true,elements:[{type:'cabinet',variant:'doors',upper:{type:'shelf'}}]},
   {id:'run:1',kind:'built_in',host:{wall:'south',side:'left'},at:15,fill:true,elements:[{type:'cabinet',variant:'doors',upper:{type:'shelf'}}]},
   {id:'run:2',kind:'built_in',host:{wall:'east',side:'left'},at:10,top:{height_in:84},elements:[{type:'seat',width_in:48,variant:'cubbies',upper:{type:'lockers'}}]},
   {id:'run:3',kind:'built_in',host:{wall:'north',side:'left'},at:9,fill:true,style:{crown:true},elements:[{type:'tall'},{type:'laundry',width_in:60,variant:'side_by_side',upper:{type:'cabinet'}},{type:'tall'}]}];
  return p;
 };
 // Task 59 panels outside the opening move these run slot buffers; unrelated fixtures stay pinned.
 const expected={
  // Task 25 moves basin triangles from appliance to sink; their union is pinned below.
  kitchen_high:{"appliance":"6893c29219486571","backsplash":"e151e790d9afcf64","box":"816e8f80eae9423c","counter":"b28fe84e6e18cf3e","dark":"42f9dfb5a67edfe7","doors":"8c68d2692ac12e41","hardware":"279dea7d6e6f340c","red":"e40d172459961e8e","sink":"fb3d52df353be670"},
  kitchen_low_non_fridge:{"backsplash":"e151e790d9afcf64","box":"816e8f80eae9423c","counter":"b28fe84e6e18cf3e","dark":"42f9dfb5a67edfe7","doors":"7dbaa3e6b274207e","red":"4fcc884453acec0c","sink":"fb3d52df353be670"},
  lazy_susan_high:{backsplash:'af840e672bfa209f',box:'6e8df07a50b4283d',counter:'de91faeed2899317',doors:'67e783049e1acfd0',hardware:'c1fe689434257ee8'},
  built_in_high:{"appliance":"fee6f6145fdb44e4","back":"1485f12375e2e06b","box":"39478c8b7023256f","dark":"2d576e4a0235d3f8","doors":"0bd37deb214661fe","hardware":"3ec2857eb6259078","seat":"1176d5943ced577a","top":"91c14238c018fdf6"},
  built_in_low:{"appliance":"8c22e264dd4de6ec","back":"1485f12375e2e06b","box":"d4068bea7fc0dff4","dark":"76c82393b90a9c91","doors":"5a28b6230cc2f51f","seat":"1176d5943ced577a","top":"91c14238c018fdf6"},
  single_high:{backsplash:'328d12bcc5c12cd3',box:'5750455d21628243',counter:'2f8ec0748458b3f1',doors:'2bc5eb5c64258fd6',hardware:'742213860abd8a20'},
  single_low:{backsplash:'328d12bcc5c12cd3',box:'5750455d21628243',counter:'2f8ec0748458b3f1',doors:'e07b966a0c267a57'},
 };
 const forwardCorner=cornerPlan('blind');forwardCorner.buildings[0].runs[0].elements[0].forward_in=3;
 const stackedLaundry=builtInPlan([{type:'laundry',variant:'stacked',width_in:30}],{style:{crown:true}});
 // New fixtures pin the pulled-forward corner and the closed laundry bridge.
 const fixes={
  "stacked_fridge_high":{"appliance":"aadee1770de7c001","box":"af6460f3ff118fef","doors":"da8df62f18e8ed1b","hardware":"af0985f007ca637e"},
  "stacked_fridge_low":{"appliance":"aadee1770de7c001","box":"af6460f3ff118fef","doors":"9015deddb19a215d"},
  "glass_stacked_high":{"backsplash": "b9640339e2f6700e", "box": "3ec3271e7cb6682c", "counter": "7c71bbb3f8f4445b", "doors": "9db4342165df0e2d", "glass": "4ffa894fac9e14ff", "hardware": "3b4e6c151a7e773b"},
  "glass_stacked_low":{"backsplash": "b9640339e2f6700e", "box": "3ec3271e7cb6682c", "counter": "7c71bbb3f8f4445b", "doors": "cc308cf57c1b65d9", "glass": "48b01dcde8d0a580"},
  "forward_fridge_high":{"appliance":"1335de727f5d33e3","box":"9fe50441f85bd27d","doors":"291f50dbce1e15f4","hardware":"e76dc6747f868a91"},
  "forward_fridge_low":{"appliance":"1335de727f5d33e3","box":"1a17c9b1e3bcd681","doors":"e85da869c18b7489"},

  "one_panel_fridge_high":{"appliance":"6c6d6e37064fe6ce","box":"c551029d0c956fe9","doors":"3ba1938f90a5e106","hardware":"ef434a4a87257001"},
  "one_panel_fridge_low":{"appliance":"6c6d6e37064fe6ce","box":"0a5c61bd8baec502","doors":"899308a134f3a9df"},
  "short_laundry_high":{"appliance":"441df812811a4330","dark":"58e00a181b4d56ce","hardware":"c07f960d166521cd"},
  "short_laundry_low":{"appliance":"8cf60d8ea4e891a1","dark":"f23f9f4cae0d18ea"},
  forward_corner_high:{'backsplash':'af840e672bfa209f','box':'2b70809c55b120cb','counter':'2bf964bb6c7cd238','doors':'999258de7a835e77','hardware':'d454bc638a9527cc'},
  forward_corner_low:{'backsplash':'af840e672bfa209f','box':'2b70809c55b120cb','counter':'2bf964bb6c7cd238','doors':'bb17ab679c7aa9c8'},
  stacked_laundry_high:{"appliance":"df35d79dac9efeef","back":"df57645c6ec2eb2f","box":"04b29c145fbc4d45","dark":"d24611151b8b0497","doors":"c2e2a43cc3398529","hardware":"717c2b06596c2771"},
  stacked_laundry_low:{"appliance":"42e35f24b1165b78","back":"df57645c6ec2eb2f","box":"ef8023251d0d66b2","dark":"e0e60490c0b377cf","doors":"79ad83084849ddcd"},
 };
 const actualFixes={};
 const {kitchenStats}=await import(file('static/twin/kitchen_cost.js'));
 for(const [name,p] of [['kitchen',kitchen()],['lazy_susan',cornerPlan('lazy_susan')],['built_in',biFixture()],['single',plan()],['forward_corner',forwardCorner],['stacked_laundry',stackedLaundry],['stacked_fridge',plan([{type:'fridge',upper:{type:'stacked'}}],{style:{crown:true}})],['glass_stacked',plan([{type:'base',upper:{type:'stacked'}}],{style:{door:'glass'}})],['forward_fridge',plan([{type:'fridge',forward_in:2}],{style:{crown:true}})],['one_panel_fridge',plan([{type:'fridge',panels:'left'}],{style:{crown:true}})],['short_laundry',builtInPlan([{type:'laundry',variant:'stacked',width_in:30,panels:'none'}],{top:{height_in:84},style:{crown:true}})]])for(const tier of ['high','low']){
  const hashes=await slotHashes(p,tier),stats=kitchenStats((await build(p,tier)).root,{tier});
  console.log('FINGERPRINT_SCENE '+JSON.stringify({name,tier,...stats,hashes}));
  if(['forward_corner','stacked_laundry','one_panel_fridge','short_laundry','stacked_fridge','glass_stacked','forward_fridge'].includes(name))actualFixes[name+'_'+tier]=hashes;
 }
 for(const tier of ['high','low'])console.log('PANEL_OPENING_UNION '+tier+' '+(await slotHashes(kitchen(),tier,true)).appliance);
 for(const [name,pin] of Object.entries(fixes))assert.deepEqual(actualFixes[name],pin,name);
 for(const tier of ['high','low'])assert.equal((await slotHashes(kitchen(),tier,true)).appliance,'5d958cd8d26df379','Task 59 full-width appliances plus sink fingerprint');
 assert.deepEqual(await slotHashes(kitchen(),'high'),expected.kitchen_high,'kitchen_high');
  // Separate pin captured from the task-20 head after the intended bare-fridge split fix.
 const kitchenLowAppliance='6893c29219486571';
  const kLow=await slotHashes(kitchen(),'low');assert.equal(kLow.appliance,kitchenLowAppliance,'Low kitchen appliances');delete kLow.appliance;
 assert.deepEqual(kLow,expected.kitchen_low_non_fridge,'kitchen_low non-appliance');
 assert.deepEqual(await slotHashes(cornerPlan('lazy_susan'),'high'),expected.lazy_susan_high,'lazy_susan_high');
 assert.deepEqual(await slotHashes(biFixture(),'high'),expected.built_in_high,'built_in_high');
 assert.deepEqual(await slotHashes(biFixture(),'low'),expected.built_in_low,'built_in_low');
 assert.deepEqual(await slotHashes(plan(),'high'),expected.single_high,'single_high');
 assert.deepEqual(await slotHashes(plan(),'low'),expected.single_low,'single_low');
});
await regression('kitchen details demo-style cost and materials at High and Low',async()=>{
 const demo=()=>{
  const p=plan([{type:'base',width_in:18,upper:{type:'stacked'}},{type:'range',width_in:30,upper:{type:'chimney_hood'}},
   {type:'base',width_in:18,variant:'drawers',upper:{type:'stacked'}},{type:'pantry',width_in:24},{type:'fridge',width_in:36}],{backsplash:'full'});
  p.buildings[0].runs.push({id:'run:1',host:{wall:'west',side:'left'},at:25.75,elements:[{type:'sink',width_in:36},{type:'dishwasher',width_in:24},
   {type:'base',width_in:18,variant:'drawers',upper:{type:'floating_shelf'}},{type:'base',width_in:36}]});
  return p;
 };
 for(const tier of ['high','low']){
  const p=demo(),o=await build(p,tier),rows=meshes(o).filter(x=>x.userData.snapRanges?.some(r=>r.kind==='run')||x.userData.kind==='run');
  const {kitchenStats}=await import(file('static/twin/kitchen_cost.js'));
  const stats=kitchenStats(o.root,{tier});
  assert.deepEqual(stats,{triangles:tier==='high'?3338:1478,draws:7,tier},'kitchen details cost pin (Task 33 panels +48)');
  const old=structuredClone(p);for(const r of old.buildings[0].runs){delete r.backsplash;for(const e of r.elements)delete e.upper;}
  const base=await build(old,tier),baseRows=meshes(base).filter(x=>x.userData.snapRanges?.some(r=>r.kind==='run')||x.userData.kind==='run');
  assert.equal(stats.draws,baseRows.length+1,'hood slot adds exactly one level draw');
  assert.equal(slot(o,'red').length,0);assert.equal(slot(o,'red','run:1').length,0);
  const textures=new Set(rows.flatMap(x=>Object.values(x.material).filter(v=>v?.isTexture)));
  assert.equal(textures.size,0);assert.ok(rows.every(x=>x.material.isMeshStandardMaterial));
  const programs=new Set(rows.map(x=>JSON.stringify([x.material.type,x.material.defines||{},x.material.customProgramCacheKey()])));
  assert.equal(programs.size,1,'one shared Standard shader configuration');
  console.log('KITCHEN_DETAILS_COST '+JSON.stringify({...stats,programs:programs.size,newShaderPrograms:0,newTextureUnits:textures.size}));
 }
});
function splitSouth(p){
 const b=p.buildings[0],w=b.walls[0];
 b.walls.splice(0,1,{...w,id:'before',from:[0,0],to:[12,0]},
  {...w,from:[12,0],to:[16,0]},{...w,id:'after',from:[16,0],to:[32,0]},
  {...w,id:'far1',from:[12,0],to:[12,-4]},{...w,id:'far2',from:[16,0],to:[16,-4]});
 b.runs[0].at-=12;return p;
}
await regression('joined face preserves single-wall triangles and bounds with one continuous counter',async()=>{
 const p=plan(Array.from({length:4},()=>({type:'base',width_in:48}))),single=await build(p),joined=await build(splitSouth(structuredClone(p)));
 assert.equal(slot(joined,'red').length,0);
 assert.equal(slot(joined,'counter')[0].geometry.userData.kitchenCounterSpans,1);
 for(const s of ['box','doors','counter','backsplash','hardware']){
  assert.equal(tris(slot(joined,s)),tris(slot(single,s)),s+' triangle count');
  assert.deepEqual(volumeBounds(slot(joined,s)),volumeBounds(slot(single,s)),s+' bounds');
  assert.deepEqual(verts(slot(joined,s)),verts(slot(single,s)),s+' continuous buffers');
 }
});
await regression('neighbour window cuts uppers and backsplash, including opening patch',async()=>{
 const {installOpeningPatch}=await import(file('static/twin/opening_patch.js'));
 const p=plan([{type:'sink',width_in:48}]);
 p.buildings[0].openings=[{id:'win',kind:'window',wall:'south',at:18,width:2,sill:3.5,head:7}];
 const single=await build(p),joinedPlan=splitSouth(structuredClone(p)),b=joinedPlan.buildings[0];
 b.openings[0].wall='after';b.openings[0].at-=16;
 const joined=await build(joinedPlan);
 for(const s of ['doors','backsplash','counter'])assert.deepEqual(verts(slot(joined,s)),verts(slot(single,s)),s+' neighbour window');
 const after=structuredClone(joinedPlan);after.buildings[0].openings[0].at+=1;
 const cold=await build(after),entry=joined.buildings.get('b');
 const patch=buildOpeningPatch(after,after.buildings[0],['after'],config.kit,'high',{reuseMaterials:entry.model.materials});await patch.ready;
 for(const s of ['doors','backsplash'])assert.deepEqual(verts(slot(patch,s)),verts(slot(cold,s)),s+' neighbour patch');
 installOpeningPatch(entry.model,patch,new Set(['b:after','b:win','b:run:0']),{domains:entry.domains});
 for(const s of ['doors','backsplash'])assert.deepEqual(verts(slot(entry.model,s)),verts(slot(cold,s)),s+' installed patch');
});
await regression('corner owners qualify before emitting any corner geometry',async()=>{
 for(const [type,width] of [['range',30],['filler',6],['base',30],['base',36]]){
  const p=plan([{type,width_in:width,upper:{type:'none'}}],{at:.25+width/12}),b=p.buildings[0];
  b.runs.push({id:'run:1',host:{wall:'west',side:'left'},at:25.75,elements:[{type:'base',width_in:36,upper:{type:'none'}}]});
  const o=await build(p),valid=type==='base'&&width>=36;
  const parts=source(o),corners=parts.reduce((n,x)=>n+(x.geometry.userData.kitchenCorners||0),0);
  assert.equal(corners,valid?1:0,type+' corner boxes');
  if(valid){assert.ok(slot(o,'counter').length);assert.ok(verts(slot(o,'counter')).some(v=>v[0]<1&&v[2]<1),'counter covers owner corner square');}
  else {
   assert.ok(slot(o,'red').length,type+' has red fit geometry');
   // No extra solid/diagonal/mitre is emitted: ignoring the red slot, the
   // triangles equal the same normal element with no returning arm.
   const alone=structuredClone(p);alone.buildings[0].runs.pop();const normal=await build(alone);
   const keys=rows=>rows.flatMap(row=>{const g=row.geometry.index?row.geometry.toNonIndexed():row.geometry,a=g.attributes.position,out=[];
    for(let i=0;i<a.count;i+=3)out.push([0,1,2].map(j=>[a.getX(i+j),a.getY(i+j),a.getZ(i+j)].map(v=>v.toFixed(4)).join(',')).sort().join(';'));return out;}).sort();
   assert.deepEqual(keys(parts),keys(source(normal)),type+' has no overlapping corner triangles');
  }
 }
});
await regression('procedural appliance and hardware defaults resolve to stainless',async()=>{
 for(const type of ['fridge','dishwasher','range']){
  const o=await build(plan([{type,upper:{type:'none'}}]));
  for(const s of ['appliance','hardware']){
   const m=slot(o,s)[0].material;
   assert.equal(m.color.getHexString(),'b8bcc0',type+' '+s+' stainless colour');
   assert.ok(m.metalness>=.5,type+' '+s+' metallic');
  }
 }
});
function cornerPlan(style,end='end',side='left',toe=true){
 const p=plan([{type:'base',width_in:48,upper:{type:'none'}}],{at:4.25,corners:{[end]:style},style:{door:'slab',hardware:'bar',toe_kick:toe}}),b=p.buildings[0];
 b.runs.push({id:'run:1',host:{wall:'west',side:'left'},at:25.75,elements:[{type:'base',width_in:48,upper:{type:'none'}}]});
 if(end==='start'){b.runs[0].host.wall='west';b.runs[0].at=27.75;b.runs[1].host.wall='south';b.runs[1].at=6.25;}
 if(side==='right')for(const r of b.runs){const w=b.walls.find(w=>w.id===r.host.wall);r.at=Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1])-r.at;r.host.side='right';}
 if(side==='right')for(const w of b.walls)[w.from,w.to]=[w.to,w.from];
 return p;
}
await regression('empty, ghost, proposal and invalid runs emit no kitchen container',()=>{
 for(const kind of ['empty','ghost','proposal','invalid']){
  const b=plan().buildings[0],group=new THREE.Group();
  if(kind==='empty')b.runs=[];
  else if(kind==='invalid')b.runs[0].host.wall='missing';
  else b.runs[0].state=kind;
  const result=buildKitchenRuns({THREE,batch(){assert.fail('empty kitchen must not batch');}},
   {building:b,runs:b.runs,level:b.levels[0],group,tier:'high'});
  assert.equal(result.group,null);assert.equal(group.children.length,0);result.merge();
 }
});
await regression('1 sink interior is clear for eight inches',async()=>{
 const p=plan([{type:'sink',width_in:48,upper:{type:'none'}}]),o=await build(p);
 assert.ok(!localTriangles(o,p,'box').some(({c:[x,y,z]})=>x>16.25&&x<19.75&&z>.25&&z<1.75&&y>3-8/12+1e-4&&y<3),'carcass plugs basin');
 const cap=3-8/12,baseTop=34.5/12,ts=localTriangles(o,p,'box');
 // Both exposed ends and the back close the entire band above the basin cap.
 for(const [axis,plane,normal,width] of [[0,16,-1,23.25/12],[0,20,1,23.25/12],[2,0,-1,4]]){
  const faces=ts.filter(t=>t.n[axis]*normal>.9&&t.v.every(v=>Math.abs(v[axis]-plane)<1e-4&&v[1]>=cap-1e-4&&v[1]<=baseTop+1e-4));
  const area=faces.reduce((sum,t)=>sum+new THREE.Vector3(...t.v[1]).sub(new THREE.Vector3(...t.v[0])).cross(new THREE.Vector3(...t.v[2]).sub(new THREE.Vector3(...t.v[0]))).length()/2,0);
  near(area,width*(baseTop-cap));
 }
});
await regression('2/17 corner fronts face the room on both sides and ends, without a toe hole',async()=>{
 for(const style of ['blind','lazy_susan'])for(const end of ['start','end'])for(const side of ['left','right'])for(const toe of [false,true]){
  const p=cornerPlan(style,end,side,toe),b=p.buildings[0],pair=runCorners(b)[0];assert.ok(pair,`${style}/${end}/${side}`);
  const o=await build(p),f=runFrame(b,b.runs[0]),cx=b.runs[0].at+(pair.corner[0]-f.face[0])*f.along[0]+(pair.corner[1]-f.face[1])*f.along[1];
  const sign=(end==='start'?1:-1)*(side==='left'?-1:1),a=Math.min(cx,cx+sign*2),bb=Math.max(cx,cx+sign*2),ts=localTriangles(o,p,'doors');
  if(style==='lazy_susan'){
   const diagonal=ts.filter(t=>t.c[0]>a&&t.c[0]<bb&&t.n[0]*sign>.6&&t.n[2]>.6);
   assert.ok(diagonal.length,`${end}/${side}: diagonal faces room`);near(Math.min(...diagonal.flatMap(t=>t.v.map(v=>v[1]))),(toe?4/12:0)+1/192);
   assert.ok(!localTriangles(o,p,'box').some(t=>t.c[0]>a+1e-4&&t.c[0]<bb-1e-4&&t.v.some(v=>v[1]>=(toe?4/12:0)-1e-4&&v[1]<=34.5/12+1e-4&&sign*(v[0]-cx)+v[2]>2-.75/12*Math.SQRT2+1e-4)),'carcass stays behind the 0.75 inch diagonal inset');
  }else{
   const fronts=ts.filter(t=>t.n[2]>.9&&t.c[1]<2.8);assert.ok(fronts.length);
   assert.ok(fronts.every(t=>sign*(t.c[0]-cx)>=2-1e-4),'blind door and panel on exposed owner face');
   near(Math.min(...fronts.flatMap(t=>t.v.map(v=>v[1]))),(toe?4/12:0)+1/192);
  }
 }
});
await regression('Task 33 pulled-forward corner owner meets the unchanged corner square',async()=>{
 for(const tier of ['high','low'])for(const end of ['start','end'])for(const side of ['left','right']){
  const p=cornerPlan('blind',end,side),base=await build(p,tier),b=p.buildings[0],r=b.runs[0],f=runFrame(b,r),pair=runCorners(b)[0];
  r.elements[0].forward_in=3;const o=await build(p,tier);
  const cx=r.at+(pair.corner[0]-f.face[0])*f.along[0]+(pair.corner[1]-f.face[1])*f.along[1],sign=(end==='start'?1:-1)*(side==='left'?-1:1),edge=cx+sign*2;
  const carcass=localTriangles(o,p,'box').filter(t=>t.v.every(v=>Math.abs(v[2]-26.25/12)<1e-4)&&t.c[1]>4/12&&t.c[1]<34.5/12);
  assert.ok(carcass.length,'pulled-forward owner carcass front exists');
  const xs=carcass.flatMap(t=>t.v.map(v=>sign*v[0]));near(Math.min(...xs),sign*edge);
  for(const name of ['box','doors','counter'])assert.deepEqual(verts(slot(o,name,'run:1')),verts(slot(base,name,'run:1')),'returning run '+name+' unchanged');
 }
});
await regression('3 Library fits are right handed and oven models occupy only the cavity',async()=>{
 const {mergeGeometries}=await import('three/addons/utils/BufferGeometryUtils.js');
 for(const side of ['left','right'])for(const [type,variant] of [['oven_tower',undefined],['fridge','panel'],['fridge','bare']]){
  const p=plan([{type,model:'invented',...(variant?{variant}:{})}],{style:{door:'slab'}}),b=p.buildings[0];
  if(side==='right'){const w=b.walls[0];[w.from,w.to]=[w.to,w.from];b.runs[0].host.side=side;b.runs[0].at=12;}
  const calls=[],parts=[],finish=new THREE.MeshStandardMaterial(),group=new THREE.Group();
  buildKitchenRuns({THREE,boxGeometry:(...d)=>new THREE.BoxGeometry(...d),bakeMatrix:(g,m)=>g.applyMatrix4(m),
   mergeParts:gs=>mergeGeometries(gs.map(g=>g.index?g.toNonIndexed():g)),
   mesh:(parent,geometry,material,a,s,r,part)=>{const o=new THREE.Mesh(geometry,material);o.userData.bakePart=part;parent.add(o);parts.push(o);return o;},tagPart:o=>o,
   mat:()=>finish,kindMat:()=>finish,kindRef:()=>null,surfaceRef:()=>null,use(){},batch(){},dark:finish,glass:finish,red:()=>finish,
   buildApplianceModel:call=>call.measureOnly?null:calls.push(call)}, {building:b,runs:b.runs,level:b.levels[0],group,tier:'high'});
  assert.equal(calls.length,1);const c=calls[0];near(c.matrix.determinant(),1);
  near(c.depth,type==='fridge'&&variant==='bare'?30/12:24/12);
  if(type==='oven_tower'){
   near(c.height,4);near(c.matrix.elements[13],2);
   const fake={pickObjects:new Map([['b:run:0',{userData:{partObjects:parts.map(object=>({object}))}}]])};
   assert.ok(!localTriangles(fake,p,'doors').some(t=>t.c[1]>2&&t.c[1]<6),'no cabinet doors through cavity');
   assert.ok(!localTriangles(fake,p,'box').some(t=>t.c[1]>2&&t.c[1]<6),'no carcass through model');
  }else if(variant==='panel')assert.equal(parts.filter(o=>o.userData.bakePart==='kitchen-run-box').length,0,'model replaces panel fridge carcass');
 }
});
await regression('4 safe boundary gable retains its material',async()=>{
 const p=plan([{type:'base',width_in:24},{type:'base',width_in:24}],{at:2.25}),o=await build(p);
 const boundary=localTriangles(o,p,'box').filter(t=>t.v.every(v=>Math.abs(v[0]-.25)<1e-4)&&t.n[0]<-.9);
 assert.ok(boundary.length,'safe element end face is not red');
 assert.ok(!localTriangles(o,p,'red').some(t=>t.v.every(v=>Math.abs(v[0]-.25)<1e-4)&&t.n[0]<-.9),'safe face is never red');
});
await regression('5 vertical pulls fit inside their door with one inch margin',async()=>{
 const p=plan([{type:'base',width_in:21}],{style:{door:'slab',hardware:'bar'}}),o=await build(p);
 const handles=localTriangles(o,p,'hardware').filter(t=>t.c[1]<2.375-6/12);
 assert.ok(handles.length);assert.ok(handles.flatMap(t=>t.v).every(v=>v[1]>=5/12+1/192+1/12-1e-4&&v[1]<=2.375-6/12-1/192-1/12+1e-4));
});
await regression('6 cup pull back touches drawer face',async()=>{
 const p=plan([{type:'base',variant:'drawers',upper:{type:'none'}}],{style:{door:'slab',hardware:'cup'}}),o=await build(p);
 near(Math.min(...localTriangles(o,p,'hardware').flatMap(t=>t.v.map(v=>v[2]))),2);
});
await regression('7 panel fridge has toe, bottom and back',async()=>{
 const p=plan([{type:'fridge',variant:'panel',upper:{type:'none'}}]),o=await build(p),ts=localTriangles(o,p,'box');
 assert.ok(ts.some(t=>t.c[0]>17.1&&t.c[0]<19.9&&Math.abs(t.c[1]-4/12)<1e-4),'bottom at toe height');
 assert.ok(ts.some(t=>Math.abs(t.c[2]-1.75)<1e-4&&t.c[1]<4/12),'recessed toe front');
 assert.ok(ts.some(t=>t.c[0]>17.1&&t.c[0]<19.9&&t.c[1]>1&&t.c[1]<6&&Math.abs(t.c[2]-.75/12)<1e-4),'back');
});
await regression('9 no floating fridge bridge or crown at or below 72 inches',async()=>{
 for(const height of [12,24]){const p=plan([{type:'fridge'}],{uppers:{bottom_in:48,height_in:height},style:{crown:true}}),o=await build(p);
 assert.equal(slot(o,'box').length,0);assert.equal(tris(slot(o,'doors')),24,'only two floor-standing panels, no bridge doors');}
});
await regression('10 corner overlap colours counter and full tall height',async()=>{
 for(const type of ['base','pantry']){const p=cornerPlan('blind'),b=p.buildings[0];b.runs[1].at=27.75;b.runs[1].elements=[{type,width_in:48,upper:{type:'none'}}];if(type==='pantry')b.runs[1].elements=[{type,width_in:36,upper:{type:'none'}}];
 const o=await build(p),v=verts(slot(o,'red','run:1'));assert.ok(v.length);near(Math.max(...v.map(v=>v[1])),type==='base'?3:7.5);}
});
await regression('11 tall and upper doors align with base; upper tower pulls are low',async()=>{
 for(const type of ['pantry','oven_tower','fridge','base']){const p=plan([{type,...(type==='fridge'?{variant:'panel'}:{})}],{style:{door:'slab'}}),o=await build(p);
 const ts=localTriangles(o,p,'doors').filter(t=>t.n[2]>.9);assert.ok(ts.length);near(Math.max(...ts.flatMap(t=>t.v.map(v=>v[2]))),2);
 if(type==='oven_tower'){const faces=localTriangles(o,p,'appliance');assert.ok(faces.length);near(Math.max(...faces.flatMap(t=>t.v.map(v=>v[2]))),2);}
 if(type==='base')near(Math.max(...ts.filter(t=>t.c[1]>4.5).flatMap(t=>t.v.map(v=>v[2]))),1);
 if(['pantry','oven_tower'].includes(type)){const cut=type==='pantry'?3.75:6,handles=localTriangles(o,p,'hardware').filter(t=>t.c[1]>cut);assert.ok(handles.length);assert.ok(handles.every(t=>t.c[1]<cut+1));}}
});
await regression('12 hood has no wooden crown',async()=>{
 const p=plan([{type:'range'}],{style:{crown:true}}),o=await build(p);assert.equal(slot(o,'box').length,0);
});
await regression('13 corner backsplashes butt without overlap',async()=>{
 for(const end of ['start','end'])for(const side of ['left','right']){
 const p=cornerPlan('blind',end,side),o=await build(p),b=p.buildings[0],pair=runCorners(b)[0],f=runFrame(b,b.runs[1]),cx=b.runs[1].at+(pair.corner[0]-f.face[0])*f.along[0]+(pair.corner[1]-f.face[1])*f.along[1],sign=(pair.other_end==='start'?1:-1)*(side==='left'?-1:1);
 assert.ok(localTriangles(o,p,'backsplash','run:1').flatMap(t=>t.v).every(v=>sign*(v[0]-cx)>=.375/12-1e-4));}
});
await regression('16 opening patch regenerates upper cuts and installs without duplicate runs',async()=>{
 const {installOpeningPatch}=await import(file('static/twin/opening_patch.js'));
 const {fingerprintScene,diffFingerprints}=await import(file('static/twin/scene_parity.js'));
 const before=plan([{type:'sink',width_in:48}]);before.buildings[0].openings=[{id:'win',kind:'window',wall:'south',at:17,width:1,sill:3.5,head:7}];
 const after=structuredClone(before);after.buildings[0].openings[0].at=19;
 const live=await build(before),cold=await build(after),entry=live.buildings.get('b');
 const patch=buildOpeningPatch(after,after.buildings[0],['south'],config.kit,'high',{reuseMaterials:entry.model.materials});await patch.ready;
 assert.ok(slot(patch,'doors').length,'patch contains kitchen');
 assert.deepEqual(verts(slot(patch,'doors')),verts(slot(cold,'doors')),'patched upper cut matches moved window');
 const owners=new Set(['b:south','b:win','b:run:0']);installOpeningPatch(entry.model,patch,owners,{domains:entry.domains});
 const {createSkyCover,writeWeatherOpen}=await import(file('static/twin/sky/sky_cover.js'));
 writeWeatherOpen(live.root,createSkyCover(after,live.roofSurfaces));
 const sig=root=>new Map([...fingerprintScene(root)].filter(([,v])=>v.owner==='b:run:0'));
 assert.deepEqual(diffFingerprints(sig(live.root),sig(cold.root)),[]);
});
await regression('14 high second window is not marked as a low sill',async()=>{
 const p=plan([{type:'sink',width_in:48}]),b=p.buildings[0];b.openings=[{id:'low',kind:'window',wall:'south',at:16.75,width:1,sill:2.5,head:7},{id:'high',kind:'window',wall:'south',at:19.25,width:1,sill:4,head:7}];
 const o=await build(p);assert.ok(slot(o,'red').length);assert.ok(verts(slot(o,'red')).every(v=>v[0]<17.251));
});
assert.deepEqual(regressions,[]);
for(const [type,spec] of Object.entries(ELEMENT_TYPES))for(const variant of spec.variants.length?spec.variants:[null]){
 const o=await build(plan([{type,...(variant?{variant}:{}),...(type==='wine_column'&&variant==='double'?{width_in:36}:{})}]));
 assert.ok(source(o).length,`${type}/${variant} drawn`);
 const expected=['range','dishwasher','beverage_fridge'].includes(type)||type==='fridge'&&variant==='bare'?'appliance':'box';
 assert.ok(slot(o,expected).length,`${type}/${variant}: ${expected}`);
 assert.equal(o.pickObjects.get('b:run:0').userData.kind,'run');
 assert.equal(o.pickObjects.get('b:run:0').userData.parentPieceId,'room');
}
for(const door of ['slab','shaker','raised','glass'])for(const hardware of ['bar','knob','cup','none']){
 const p=plan(undefined,{style:{door,hardware,crown:true}}),hi=await build(p),lo=await build(p,'low');
 assert.equal(slot(hi,'hardware').length>0,hardware!=='none');assert.equal(slot(lo,'hardware').length,0);
 assert.ok(tris(slot(hi,'doors'))>=tris(slot(lo,'doors')));
 if(door!=='slab')assert.ok(tris(slot(hi,'doors'))>tris(slot(lo,'doors')));
 assert.equal(slot(hi,'glass').length>0,door==='glass');assert.equal(slot(lo,'glass').length,0);
}
// Door width threshold, three drawer fronts and the filler remain distinguishable.
for(const [width,n] of [[21,2],[22,4]])assert.equal(countFronts(await build(plan([{type:'base',width_in:width}]))),n+1);
assert.equal(countFronts(await build(plan([{type:'base',variant:'drawers',upper:{type:'none'}}]))),3);
for(const type of ['cabinet','glass','shelf','none','hood']){
 const o=await build(plan([{type:'cooktop',upper:{type}}]));
 assert.equal(slot(o,'glass').length>0,type==='glass');
 const upper=verts(slot(o,'doors')).filter(p=>p[1]>4.5+1e-4);
 assert.equal(upper.length>0,['cabinet','glass'].includes(type));
 if(type==='shelf')assert.ok(verts(slot(o,'box')).some(p=>Math.abs(p[1]-5.5)<1e-4),'open shelf every 12 inches');
 if(type==='hood')near(volumeBounds(slot(o,'appliance'))[1][0],5);
}
{
 const p=plan(undefined,{materials:{box:{id:'cabinet',color:'#112233'},doors:{id:'cabinet',color:'#223344'},
  counter:{id:'counter',color:'#334455'},backsplash:{id:'ceramic',color:'#445566'},hardware:{id:'stainless',color:'#556677'}}}),o=await build(p);
 for(const [s,color] of [['box','112233'],['doors','223344'],['counter','334455'],['backsplash','445566'],['hardware','556677']])assert.equal(slot(o,s)[0].material.color.getHexString(),color);
}
{
 const p=plan([{type:'base',width_in:24},{type:'dishwasher'},{type:'base',width_in:24},{type:'pantry'},{type:'base',width_in:24}]);
 const o=await build(p);assert.equal(slot(o,'counter')[0].geometry.userData.kitchenCounterSpans,2);
 const x=verts(slot(o,'counter')).map(p=>p[0]);assert.ok(Math.min(...x)<12);near(Math.max(...x),20);
}
{
 const p=plan([{type:'sink',width_in:48}]),b=p.buildings[0];
 b.openings=[{id:'win',kind:'window',wall:'south',at:18,width:2,sill:3.5,head:7}];
 const o=await build(p),upper=verts(slot(o,'doors')).filter(p=>p[1]>=4.5);
 assert.ok(upper.length);assert.ok(upper.every(p=>p[0]<=17.0001||p[0]>=18.9999),'upper cut at jambs');
 for(const [x,y] of verts(slot(o,'backsplash')).map(p=>[p[0],p[1]]))assert.ok(x<=17.0001||x>=18.9999||y<=3.5001,'backsplash stops at sill/jamb');
 near(Math.min(...verts(slot(o,'box')).map(p=>p[1])),0);assert.equal(slot(o,'red').length,0,'base runs under high sill');
 near(Math.min(...verts(slot(o,'sink')).map(p=>p[1])),3-8/12);
}
{
 const p=plan([{type:'base',width_in:36}]),b=p.buildings[0];b.runs[0].at=2;
 const o=await build(p),f=runFrame(b,b.runs[0]);assert.ok(slot(o,'red').length);
 assert.ok(verts(slot(o,'red')).every(p=>p[0]<=f.start+1e-4),'only beyond wall end is red');
 assert.ok(verts(source(o).filter(x=>x.userData.bakePart!=='kitchen-run-red')).every(p=>p[0]>=f.start-1e-4));
 b.levels[0].ceiling=6; b.runs[0].at=10;
 const c=await build(p);assert.ok(verts(slot(c,'red')).every(p=>p[1]>=6-1e-4));
 assert.ok(verts(source(c).filter(x=>x.userData.bakePart!=='kitchen-run-red')).every(p=>p[1]<=6+1e-4));
}
for(const kind of ['door','sill','run','fireplace']){
 const p=plan(),b=p.buildings[0];
 if(kind==='door'||kind==='sill')b.openings=[{id:'cut',level:'L',wall:'south',kind:kind==='door'?'door':'window',at:18.5,width:1,sill:kind==='door'?0:2.5,head:7}];
 if(kind==='run')b.runs.push({id:'run:1',host:{wall:'south',side:'left'},at:18.5,elements:[{type:'base',width_in:12}]});
 if(kind==='fireplace')b.fireplaces=[{id:'fire:0',host:{wall:'south',side:'left'},at:18.5,width_ft:3}];
 const o=await build(p);assert.ok(slot(o,'red').length,kind+' fit has red');
 const v=verts(slot(o,'red')),lo=kind==='run'?17.5:kind==='fireplace'?17:18,hi=kind==='run'?18.5:kind==='fireplace'?20:19;
 assert.ok(v.every(p=>p[0]>=lo-1e-4&&p[0]<=hi+1e-4),kind+' red only within overlap');
 if(kind==='sill')assert.ok(v.every(p=>p[1]>=2.5-1e-4));
}
for(const style of ['blind','lazy_susan']){
 const p=plan([{type:'base',width_in:48}],{at:4.25,corners:{end:style}}),b=p.buildings[0];
 b.runs.push({id:'run:1',host:{wall:'west',side:'left'},at:25.75,elements:[{type:'base',width_in:48}]});
 const pair=runCorners(b)[0];assert.ok(pair);const o=await build(p);
 assert.equal(slot(o,'box')[0].geometry.userData.kitchenCorners,1);assert.equal(slot(o,'box','run:1')[0].geometry.userData.kitchenCorners||0,0);
 const [cx,cy]=pair.corner;
 near(Math.min(...verts(slot(o,'backsplash','run:1')).map(p=>p[2])),cy+.375/12);
 for(const [id,sign] of [['run:0',1],['run:1',-1]]){
  const v=verts(slot(o,'counter',id));assert.ok(v.length);
  assert.ok(v.every(([x,y,z])=>sign*((x-cx)-(z-cy))>=-1e-4),'counter stays on its diagonal half');
  assert.ok(v.some(([x,y,z])=>Math.abs(x-cx-(z-cy))<1e-4&&x>cx+1),'counter meets diagonal');
 }
 // Each half owns exactly half the depth square at the counter top. Boundary
 // vertices alone would miss a hole, doubled face or backwards winding.
 const area=(id)=>{
  let total=0;for(const row of slot(o,'counter',id)){
   const g=row.geometry.index?row.geometry.toNonIndexed():row.geometry,v=verts([{geometry:g}]);
   for(let i=0;i<v.length;i+=3){const t=v.slice(i,i+3);if(!t.every(p=>Math.abs(p[1]-3)<1e-4))continue;
    let poly=t.map(p=>[p[0]-cx,p[2]-cy]);
    for(const [axis,val,sign] of [[0,0,1],[0,2.125,-1],[1,0,1],[1,2.125,-1]]){
     const out=[];for(let j=0;j<poly.length;j++){const a=poly[j],b=poly[(j+1)%poly.length],da=(a[axis]-val)*sign,db=(b[axis]-val)*sign;
      if(da>=-1e-6)out.push(a);if(da*db<0){const f=da/(da-db);out.push(a.map((v,k)=>v+f*(b[k]-v)));}}poly=out;
    }
    total+=Math.abs(poly.reduce((s,a,j)=>{const b=poly[(j+1)%poly.length];return s+a[0]*b[1]-b[0]*a[1];},0))/2;
   }if(g!==row.geometry)g.dispose();
  }return total;
 };
 near(area('run:0'),2.125**2/2);near(area('run:1'),2.125**2/2);
}
// The generator's material batch retains precise per-run picks at both tiers.
function kitchen(){
 const p=plan([{type:'base',width_in:21,upper:{type:'none'}},{type:'sink',width_in:36},{type:'dishwasher',upper:{type:'none'}},
  {type:'range'},{type:'base',variant:'drawers',width_in:24,upper:{type:'none'}},{type:'base',width_in:48,upper:{type:'none'}}],{at:15.5}),b=p.buildings[0];
 b.runs.push({id:'run:1',host:{wall:'west',side:'left'},at:25.75,
  elements:[{type:'base',width_in:24},{type:'fridge'},{type:'oven_tower'},{type:'pantry',width_in:24},{type:'base',width_in:24,upper:{type:'none'}}]});
 b.openings=[{id:'win',kind:'window',wall:'south',at:12.25,width:3,sill:3.5,head:7}];return p;
}
for(const tier of ['high','low']){
 const p=kitchen(),o=await build(p,tier,{editableLevel:'b:L'}),bare=structuredClone(p);bare.buildings[0].runs=[];
 const base=await build(bare,tier,{editableLevel:'b:L'});
 const rows=meshes(o).filter(x=>x.userData.snapRanges?.some(r=>r.kind==='run')||x.userData.kind==='run');
 const {kitchenStats}=await import(file('static/twin/kitchen_cost.js'));
 assert.deepEqual(kitchenStats(o.root,{tier}),{triangles:tris(rows),draws:rows.length,tier});
 for(const id of ['run:0','run:1'])assert.equal(kitchenStats(o.root,{building:'b',run:id,tier}).triangles,tris(source(o,id)),'per-run measured triangle count');
 const measured=kitchenStats(o.root,{tier});o.root.visible=false;
 assert.deepEqual(kitchenStats(o.root,{tier}),measured,'house cost survives hiding a level');
 assert.deepEqual(kitchenStats(o.root,{tier,visibleOnly:true}),{triangles:0,draws:0,tier},'slow-frame cost excludes hidden kitchens');o.root.visible=true;
 assert.ok(rows.length<=8,'slots plus dark and sink');
 assert.equal(rows.length,7,'21-door kitchen adds sink finish and outside-panel overflow draws');
 assert.ok(runFit(p.buildings[0],p.buildings[0].runs[0]).some(i=>i.kind==='wall_end'&&i.overrun_in===1.5),'a formerly full run now overflows by its panels');
 for(const id of ['run:0','run:1'])assert.ok(source(o,id).length);
 const doorCount=['run:0','run:1'].reduce((n,id)=>n+source(o,id).reduce((s,x)=>s+(x.geometry.userData.kitchenDoors||0),0),0);
 assert.equal(doorCount,21,'full fridge opening adds a bridge door to the former 20-door fixture');
 const added=tris(meshes(o))-tris(meshes(base));assert.ok(added<4000,'kitchen triangle budget');
 assert.equal(added,tier==='high'?3192:1368,'kitchen triangle pin (Task 59 includes overflow warning geometry)');
 // Run materials reuse scene Standard materials; no maps, defines or shader hooks are introduced by this builder.
 const textures=new Set(rows.flatMap(x=>Object.values(x.material).filter(v=>v?.isTexture)));
 assert.equal(textures.size,0);assert.ok(rows.every(x=>x.material.isMeshStandardMaterial));
 console.log('COST '+JSON.stringify({tier,draws:rows.length,triangles:added,newShaderPrograms:0,newTextureUnits:textures.size}));
}
{
 const {createPieceVisibility}=await import(file('static/twin/twin_visibility.js'));
 const {createVisibility,postParentId,existingPostIds}=await import(file('static/twin/editor/visibility.js'));
 const {createRoomSelection}=await import(file('static/twin/editor/selection.js'));
 const p=kitchen(),o=await build(p),b=p.buildings[0],rows=meshes(o).filter(x=>x.userData.snapRanges?.some(r=>r.kind==='run'));
 assert.equal(postParentId(b,'run:0'),'room');assert.ok(existingPostIds(p).includes('run:1'));
 const v=createVisibility({storage:null}),pick=o.pickObjects.get('b:run:0').userData;
 v.lock('room');assert.equal(v.isPickable(pick),false);v.unlock('room');assert.equal(v.isPickable(pick),true);
 v.lockKind('room');assert.equal(v.isPickable(pick),false);
 const before=rows.map(x=>Array.from(x.geometry.attributes.position.array)),mask=createPieceVisibility();
 mask.set(['run:0'],[]);mask.apply(o.root);
 assert.ok(rows.some((x,i)=>JSON.stringify(Array.from(x.geometry.attributes.position.array))!==JSON.stringify(before[i])),'one run hidden inside shared batch');
 mask.restore();rows.forEach((x,i)=>assert.deepEqual(Array.from(x.geometry.attributes.position.array),before[i]));
 const selection=createRoomSelection({view:{setSelection(){}},getPlan:()=>p,getModel:()=>p});
 selection.select({kind:'run',id:'run:0',building:'b',level:'L'});assert.equal(selection.current().kind,'run');
 selection.select(null);assert.equal(selection.current().id,'room');
}
// Kitchen slots are shared, so a patch replaces all affected run owners and
// must reproduce the cold build rather than duplicating its neighbours.
{
 const {structurePatch}=await import(file('static/twin/structure_patch.js'));
 const {buildStructurePatch}=await import(file('static/twin/twin_generator.js'));
 const {installOpeningPatch}=await import(file('static/twin/opening_patch.js'));
 const {createSkyCover,writeWeatherOpen}=await import(file('static/twin/sky/sky_cover.js'));
 const {fingerprintScene,diffFingerprints}=await import(file('static/twin/scene_parity.js'));
 const before=kitchen(),after=structuredClone(before);after.buildings[0].runs[0].style={door:'slab'};
 const scope=structurePatch(before.buildings[0],after.buildings[0]);assert.equal(scope.fallback,null);
 const live=await build(before,'high',{editableLevel:'b:L'}),cold=await build(after,'high',{editableLevel:'b:L'}),entry=live.buildings.get('b');
 const patch=buildStructurePatch(after,after.buildings[0],scope,config.kit,'high',{editableLevel:'b:L',reuseMaterials:entry.model.materials,slices:{}});await patch.ready;
 for(const [name,m] of [['live',live],['cold',cold],['patch',patch]])for(const x of meshes(m))assert.ok(Array.from(x.geometry.attributes.position.array).every(Number.isFinite),name+' has finite geometry '+JSON.stringify(x.userData.snapRanges?.map(r=>[r.pieceId,r.bakePart])));
 installOpeningPatch(entry.model,patch,new Set([...scope.owners].map(id=>'b:'+id)),{domains:entry.domains});
 writeWeatherOpen(live.root,createSkyCover(after,live.roofSurfaces));
 assert.deepEqual(diffFingerprints(fingerprintScene(live.root),fingerprintScene(cold.root)),[]);
}
await regression('Ordinary loads retain their initial sky cover and flattened lists',async()=>{
 for(const elements of [[{type:'base',width_in:36}],[{type:'rangetop',width_in:36}]]){
  const o=buildTwin(plan(elements),config.kit,'high');
  const cover=o.skyCover,lights=o.roomLights,notes=o.notes;
  await o.ready;
  assert.equal(o.skyCover,cover,'ready does not regenerate the ordinary-load sky cover');
  assert.equal(o.roomLights,lights,'ready retains ordinary-load room lights');
  assert.equal(o.notes,notes,'ready retains ordinary-load notes');
 }
});
// Invented asymmetric fronts exercise the loaded copy, not just a fit matrix.
{
 const savedFetch=globalThis.fetch,savedBase=window.chfBase,fixtures=new Map();
 const {rememberImport}=await import(file('static/twin/twin_library.js'));
 globalThis.ProgressEvent ||= class ProgressEvent extends Event {constructor(type,init={}){super(type,init);Object.assign(this,init);}};
 function fixture(id,inches,{authored=0,turn=0,anchor=false,fixScale=1}={}){
  const size=inches.map(v=>v*.0254/fixScale),g=new THREE.BoxGeometry(...size).translate(0,size[1]/2,0).toNonIndexed();
  const colors=new Float32Array(g.attributes.position.count*3);
  for(let i=0;i<g.attributes.position.count;i++)colors[i*3]=g.attributes.normal.getZ(i)>.9?1:0;
  g.rotateY(authored*Math.PI/180);g.computeBoundingBox();
  const pos=g.attributes.position.array,buf=Buffer.concat([Buffer.from(pos.buffer),Buffer.from(colors.buffer)]),rawSize=g.boundingBox.getSize(new THREE.Vector3()).toArray();
  fixtures.set(id,JSON.stringify({asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],meshes:[{primitives:[{attributes:{POSITION:0,COLOR_0:1}}]}],
   buffers:[{uri:'data:application/octet-stream;base64,'+buf.toString('base64'),byteLength:buf.byteLength}],
   bufferViews:[{buffer:0,byteLength:pos.byteLength},{buffer:0,byteOffset:pos.byteLength,byteLength:colors.byteLength}],
   accessors:[{bufferView:0,componentType:5126,count:pos.length/3,type:'VEC3',min:g.boundingBox.min.toArray(),max:g.boundingBox.max.toArray()},{bufferView:1,componentType:5126,count:pos.length/3,type:'VEC3'}]}));
  const record={id,kind:'model',files:{[id+'.gltf']:{}},size:rawSize,fix:{turn,height_m:size[1]*fixScale}};
   if(anchor==='down')record.anchors=[{id:'mount',kind:'mount',at:[0,0,0],dir:[0,-1,0]}];
   else if(anchor){const back=new THREE.Vector3(0,0,-1).applyAxisAngle(new THREE.Vector3(0,1,0),authored*Math.PI/180);record.anchors=[{id:'mount',kind:'mount',at:back.clone().multiplyScalar(size[2]/2).add(new THREE.Vector3(0,size[1]/2,0)).toArray(),dir:back.toArray()}];}
  config.kit.manifest[id]=record;rememberImport(record);g.dispose();
 }
 globalThis.fetch=async url=>{const u=typeof url==='string'?url:url?.url||String(url);for(const [id,gltf] of fixtures)if(u.includes(id+'.gltf'))return new Response(gltf,{status:200,headers:{'content-type':'model/gltf+json'}});if(u.startsWith('data:'))return savedFetch(url);throw new Error('Unexpected task45 fetch '+u);};
 window.chfBase='http://localhost/';
 try{
  for(const id of ['rangetop-cold-record','import-rangetop-cold-record'])await regression('Rangetop cold metadata rebuilds cabinet before ready and survives reuse: '+id,async()=>{
   const {forgetImport,modelAssetKey}=await import(file('static/twin/twin_library.js'));
   fixture(id,[36,20,20]);
   const record={...config.kit.manifest[id],model:id+'.gltf',revision:1};
   forgetImport(id);delete config.kit.manifest[id];
   const baseFetch=globalThis.fetch;
   globalThis.fetch=async url=>String(url).endsWith('/models/'+id)?new Response(JSON.stringify(record)):String(url).endsWith('/twin/imports')?new Response(JSON.stringify([record])):baseFetch(url);
   try {
    const p=plan([{type:'rangetop',width_in:36,model:id,variant:'doors',upper:{type:'none'}}]);
    p.buildings.push({...structuredClone(p.buildings[0]),id:'other',position:[40,0],runs:[]});
    const before=JSON.stringify(modelAssetKey(id,config.kit));
    const timing=beginEdit({op:'rangetop-cold-record'});
    const first=buildTwin(p,config.kit,'high',{timing}),untouched=first.buildings.get('other').model;
    await first.ready;
    assert.equal(first.buildings.get('other').model,untouched,'record discovery rebuilds only the affected building');
    assert.notEqual(JSON.stringify(modelAssetKey(id,config.kit)),before,'record discovery changes model key');
    near(Math.max(...localTriangles(first,p,'box').flatMap(t=>t.v).map(v=>v[1])),18/12);
    near(Math.min(...localTriangles(first,p,'model').flatMap(t=>t.v).map(v=>v[1])),18/12);
    const cached=await build(p);
    const bakeCounts=o=>{const rows=meshes({root:bakeSource(o.root)});return {meshes:rows.length,triangles:tris(rows)};};
    assert.deepEqual(bakeCounts(first),bakeCounts(cached),'cold rebuild bake has exactly the cached-first meshes and triangles');
    assert.deepEqual(timing.buildings.map(b=>b.id),['b','other'],'metadata rebuild does not add a second timing row');
    assert.equal(timing.counts.buildings,2,'metadata rebuild does not double-count buildings');
    assert.equal(timing.counts.levels,2,'metadata rebuild does not double-count levels');
    const again=await build(p,'high',{previous:first});again.adoptBuildings();
    assert.deepEqual(again.buildingsReused,['b','other']);
    assert.deepEqual(volumeBounds(slot(again,'box')),volumeBounds(slot(first,'box')));
   }finally{globalThis.fetch=baseFetch;forgetImport(id);}
  });
   for(const type of ['oven_tower','wine_column','microwave'])for(const sized of [true,false])await regression('Appliance opening metadata rebuilds before ready and survives reuse: '+type+' sized='+sized,async()=>{
    const {forgetImport,cachedModelRecord}=await import(file('static/twin/twin_library.js'));
    const id='import-cold-opening-'+type+'-'+sized,low=type==='microwave'?54:type==='wine_column'?0:24,H=type==='microwave'?15:40;
    fixture(id,[24,H,20]);
    const record={...config.kit.manifest[id],model:id+'.gltf',revision:1};
    if(!sized)delete record.size;
    forgetImport(id);delete config.kit.manifest[id];
    if(!sized)rememberImport(record);
    const baseFetch=globalThis.fetch;
    globalThis.fetch=async url=>String(url).endsWith('/models/'+id)?new Response(JSON.stringify(record)):String(url).endsWith('/twin/imports')?new Response(JSON.stringify([record])):baseFetch(url);
    try{
     const e=type==='microwave'?{type:'range',width_in:30,upper:{type,model:id}}:{type,width_in:30,model:id,upper:{type:'none'}};
     const p=plan([e],{style:{door:'slab',hardware:'none'}});
     p.buildings.push({...structuredClone(p.buildings[0]),id:'other',position:[40,0],runs:[]});
     assert.ok(!cachedModelRecord(id,config.kit)?.size,'record starts without cached bounds');
     const timing=beginEdit({op:'cold-opening'}),first=buildTwin(p,config.kit,'high',{timing}),old=first.buildings.get('b').model,untouched=first.buildings.get('other').model;
     await first.ready;
     assert.notEqual(first.buildings.get('b').model,old,'metadata or measured size arrival rebuilds cabinet');
     assert.equal(first.buildings.get('other').model,untouched,'unrelated building is retained');
     const triangles=s=>localTriangles(first,p,s),span=(t,a,b)=>Math.abs(Math.min(...t.v.map(v=>v[1]))-a/12)<1e-4&&Math.abs(Math.max(...t.v.map(v=>v[1]))-b/12)<1e-4;
     assert.ok(triangles('doors').filter(t=>span(t,low,low+H)).length>=8,'both stiles span the fitted model');
     assert.ok(triangles('box').filter(t=>span(t,type==='microwave'?54:type==='wine_column'?0:4,90)).length>=6,'continuous gables and back');
     if(type==='microwave')assert.ok(['box','doors'].flatMap(triangles).every(t=>t.v.every(v=>v[1]>=54/12-1e-4)),'upper has no ledge below its bottom');
     const warm=await build(p),bakeCounts=o=>{const rows=meshes({root:bakeSource(o.root)});return {meshes:rows.length,triangles:tris(rows)};};
     assert.deepEqual(bakeCounts(first),bakeCounts(warm),'cold and warm bake counts match');
     for(const s of ['box','doors','model'])assert.deepEqual(volumeBounds(slot(first,s)),volumeBounds(slot(warm,s)),'cold and warm '+s+' bounds match');
     assert.deepEqual(timing.buildings.map(b=>b.id),['b','other'],'discovery does not double-count timing');
     const again=await build(p,'high',{previous:first});again.adoptBuildings();
     assert.deepEqual(again.buildingsReused,['b','other']);
     assert.deepEqual(bakeCounts(again),bakeCounts(warm),'reused bake retains the refitted cabinet');
    }finally{globalThis.fetch=baseFetch;forgetImport(id);}
   });
   await regression('Disposed cold rangetop rebuild discards never-attached materials',async()=>{
   const {forgetImport}=await import(file('static/twin/twin_library.js'));
   const id='rangetop-discard-record';fixture(id,[36,20,20]);
   const record={...config.kit.manifest[id],model:id+'.gltf',revision:1};
   forgetImport(id);delete config.kit.manifest[id];
   const baseFetch=globalThis.fetch,dispose=THREE.LineDashedMaterial.prototype.dispose;
   let discardedEdges=0,sharedDisposals=0;
   globalThis.fetch=async url=>String(url).endsWith('/models/'+id)?new Response(JSON.stringify(record)):baseFetch(url);
   THREE.LineDashedMaterial.prototype.dispose=function(){++discardedEdges;return dispose.call(this);};
   try{
    const first=buildTwin(plan([{type:'rangetop',width_in:36,model:id}]),config.kit,'high');
    const old=first.buildings.get('b').model;
    // An incomplete reuse cache forces a new, never-attached edge material.
    old.materials.delete('ghostEdges');
    for(const m of old.materials.values())m.addEventListener('dispose',()=>++sharedDisposals);
    // Promise.all's ready handler starts the fresh generation first; this
    // microtask cancels the twin while that generation's asset wait is pending.
    old.ready.then(()=>queueMicrotask(()=>{first.root.userData.disposed=true;}));
    await first.ready;
    assert.equal(first.buildings.get('b').model,old,'discarded replacement is never adopted');
    assert.equal(discardedEdges,1,'generator discard frees the replacement\'s unattached edge material');
    assert.equal(sharedDisposals,0,'discard preserves the original model\'s shared materials');
   }finally{globalThis.fetch=baseFetch;THREE.LineDashedMaterial.prototype.dispose=dispose;forgetImport(id);}
  });
  await regression('Task63 loaded deck models honour mounts, horizontal fit and cabinet depth',async()=>{
   const {runModelFitMessages}=await import(file('static/twin/run_model_fit.js'));
   for(const type of ['cooktop','rangetop'])for(const island of [false,true])for(const tier of ['high','low'])for(const spec of [
    {height:10},{height:10,mount:true},{height:10,mount:true,authored:90,turn:270,fixScale:2},
    {height:10,mount:true,side:true},{height:10,mount:true,authored:90,side:'left'},
    {height:10,wide:true},{height:10,deep:true},{height:10,wide:true,deep:true},{height:10,small:true},...(type==='rangetop'?[{height:3,depth:27},{height:10,mount:true,mountIn:3},{height:20},{height:30},{height:30,deep:true}]:[{height:3,depth:23.5}]),...(island?[{height:3,depth:27,neighbourForward:3},{height:3,depth:36,neighbourForward:3}]:[]),{height:3,depth:30,ownForward:3},{height:3,depth:27,ownForward:3}
   ]){
    const width=type==='cooktop'?28:36,w=spec.wide?width*2:spec.small?width/2:width,d=spec.depth??(spec.deep?48:20),s=Math.min(1,width/w),fw=spec.ownForward??0,slotDepth=(type==='cooktop'?22:25.5)+fw,id='task63-'+fixtures.size;
    fixture(id,[w,spec.height,d],spec);
    const record=config.kit.manifest[id],mountHeight=spec.mountIn??(type==='cooktop'?3:spec.height-2);
    if(spec.mount){record.anchors=[{id:'mount',kind:'mount',at:[0,mountHeight*.0254/(spec.fixScale||1),0],dir:spec.side==='left'?[-1,0,0]:spec.side?[0,0,-1]:[0,-1,0]}];rememberImport(record);}
    const e={type,width_in:type==='cooktop'?30:36,model:id,upper:{type:'none'},...(type==='rangetop'?{variant:'doors'}:{}),...(fw?{forward_in:fw}:{})};
    const p=island?islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[12,12],rotation:37,elements:[e]}]):plan([e]);
    if(spec.neighbourForward)p.buildings[0].runs[0].elements.push({type:'base',width_in:36,forward_in:spec.neighbourForward,upper:{type:'none'}});
    const b=p.buildings[0],o=await build(p,tier),read=slot=>(island?islandLocalTriangles(o,p,slot).filter(t=>slot==='model'||t.c[2]<.1&&t.c[0]>.1&&t.c[0]<2.9):localTriangles(o,p,slot)).flatMap(t=>t.v),v=read('model'),bottom=spec.mount?36-mountHeight*s:type==='cooktop'?36:38-spec.height*s;
    near(Math.min(...v.map(v=>v[1])),bottom/12);near(Math.max(...v.map(v=>v[1])),(bottom+spec.height*s)/12);
    near(Math.max(...v.map(v=>v[0]))-Math.min(...v.map(v=>v[0])),w*s/12);
    near(Math.max(...v.map(v=>v[2]))-Math.min(...v.map(v=>v[2])),d*s/12);
    const front=(type==='cooktop'?1:0)+Math.max(slotDepth,d*s);
    near(Math.min(...v.map(v=>v[2])),(island?24-front:front-d*s)/12);
    near(Math.max(...v.map(v=>v[2])),(island?24-front+d*s:front)/12);
    if(type==='rangetop'){
     const low=Math.max(12,Math.min(30,bottom));
     near(Math.max(...read('box').filter(v=>!island||v[2]<.1).map(v=>v[1])),low/12);
     near(Math.max(...read('doors').filter(v=>!island||v[2]<.1).map(v=>v[1])),low/12-(tier==='high'?1/192:0));
    }
    const messages=runModelFitMessages(b,b.runs[0],config.kit);
    assert.ok(!messages.some(m=>m.includes('tall')),'deck models never shrink for height');
    assert.equal(messages.includes('This rangetop model is deeper than the cabinet below it.'),type==='rangetop'&&bottom<12);
    const label=type==='cooktop'?'Cooktop':'Rangetop';
    assert.equal(messages.some(m=>m.includes('shrunk to')),!!spec.wide,'deck models shrink only for width');
    if(spec.wide)assert.ok(messages.includes(`${label} model is ${w} in wide; shrunk to the ${width} in slot.`));
    // Each column's counter edge is its own: a neighbour's pull-forward never hides the note.
    const overhang=(type==='cooktop'?1:0)+d*s-25.5-fw;
    assert.equal(messages.some(m=>m.includes('past the counter')),overhang>.05,'warn only for scaled depth beyond the counter edge');
    if(overhang>.05)assert.ok(messages.includes(`${label} model is ${(d*s).toFixed(1)} in deep; its front sits ${overhang.toFixed(1)} in past the counter.`));
   }
  });
   for(const spec of [{authored:90,turn:270},{authored:-90,turn:90},{authored:90,anchor:true},{authored:-90,anchor:true},{authored:0}])for(const type of ['fridge','range','microwave'])for(const island of type==='range'?[false,true]:[false]){
   await regression('Task45 roomward front '+JSON.stringify({spec,type,island}),async()=>{
    const id='task45-front-'+fixtures.size;fixture(id,[24,type==='fridge'?60:type==='range'?30:12,20],spec);
    const e={type:type==='microwave'?'range':type,width_in:type==='fridge'?36:30,...(type==='fridge'?{panels:'none'}:{}),upper:{type:type==='microwave'?'microwave':'none'}};
    if(type==='microwave')e.upper.model=id;else e.model=id;
    // Fridges and microwaves are wall-only by contract; the rendered island
    // range cases below provide the real reflected-frame coverage.
    const p=island?islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[12,12],rotation:37,elements:[e]}]):plan([e]);
    const o=await build(p),f=island?islandFrame(p.buildings[0],p.buildings[0].runs[0]):runFrame(p.buildings[0],p.buildings[0].runs[0]);
    const roomward=new THREE.Vector3(f.inward[0],0,-f.inward[1]).multiplyScalar(island?-1:1);let fronts=0;
    for(const row of slot(o,'model')){const g=row.geometry.index?row.geometry.toNonIndexed():row.geometry,a=g.attributes;for(let i=0;i<a.position.count;i+=3){if(a.color.getX(i)<.9)continue;const v=[0,1,2].map(j=>new THREE.Vector3().fromBufferAttribute(a.position,i+j));const n=v[1].sub(v[0]).cross(v[2].sub(v[0])).normalize();assert.ok(n.dot(roomward)>.999,'authored front faces room with right-handed winding');fronts++;}}
    assert.ok(fronts>=2,'front survived load and fit');
    const v=(island?islandLocalTriangles(o,p,'model'):localTriangles(o,p,'model')).flatMap(t=>t.v);near(Math.max(...v.map(v=>v[0]))-Math.min(...v.map(v=>v[0])),2);
    if(type==='microwave')near(Math.min(...v.map(v=>v[1])),54/12);
   });
  }
  for(const width of [30,38])await regression('Task45 real fridge size '+width,async()=>{
   const id='task45-size-'+width;fixture(id,[width,70,30],{fixScale:2});
   const p=plan([{type:'fridge',width_in:36,panels:'none',model:id,upper:{type:'none'}}]),o=await build(p),v=localTriangles(o,p,'model').flatMap(t=>t.v),bounds=[0,1,2].map(k=>[Math.min(...v.map(v=>v[k])),Math.max(...v.map(v=>v[k]))]),s=Math.min(1,36/width);
   near(bounds[0][1]-bounds[0][0],width*s/12);near(bounds[1][1],70*s/12);near(bounds[1][0],0);near(bounds[2][1]-bounds[2][0],30*s/12);near(bounds[2][0],0);near((bounds[0][0]+bounds[0][1])/2,18.5);
  });
  await regression('Task45 Down faucet mount stays upright like no anchor',async()=>{
   const {runModelPlacement,runModelFitMessages}=await import(file('static/twin/run_model_fit.js'));
   const results=[];
   for(const anchor of [false,'down']){
    const id='task45-tap-'+anchor;fixture(id,[4,12,6],{anchor});
    const record=config.kit.manifest[id],raw=record.size,box=new THREE.Box3(new THREE.Vector3(-raw[0]/2,0,-raw[2]/2),new THREE.Vector3(raw[0]/2,raw[1],raw[2]/2));
    const fit=runModelPlacement(box,record,{width:8/12,height:16/12,depth:9.5/12});
    const up=new THREE.Vector3(0,1,0).applyQuaternion(fit.quaternion);near(up.x,0);near(up.y,1);near(up.z,0);
    const p=plan([{type:'sink',faucet_model:id,upper:{type:'none'}}]),b=p.buildings[0];
    assert.deepEqual(runModelFitMessages(b,b.runs[0],config.kit),[]);
    for(const tier of ['high','low']){
     const o=await build(p,tier);results.push(localTriangles(o,p,'model').flatMap(t=>t.v));
    }
   }
   assert.deepEqual(results[0],results[2]);assert.deepEqual(results[1],results[3]);
  });
  await regression('Task45 deep range stays in front of its box back',async()=>{
   const id='task45-deep-range';fixture(id,[30,36,30]);
   for(const tier of ['high','low']){
    const p=plan([{type:'range',width_in:36,model:id,upper:{type:'none'}}]),o=await build(p,tier),v=localTriangles(o,p,'model').flatMap(t=>t.v);
    near(Math.min(...v.map(v=>v[2])),0);near(Math.max(...v.map(v=>v[2])),30/12);
   }
  });
  await regression('Task45 range backguards use room above counter and respect upper bottom',async()=>{
   const {runModelFitMessages}=await import(file('static/twin/run_model_fit.js'));
   for(const height of [36,46,52])for(const island of [false,true])for(const tier of ['high','low']){
    const id='task45-backguard-'+height;fixture(id,[30,height,24]);
    const e={type:'range',width_in:36,model:id,upper:{type:'none'}};
    const p=island?islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[12,12],rotation:37,elements:[e]}]):plan([e]);
    const b=p.buildings[0],o=await build(p,tier),v=(island?islandLocalTriangles(o,p,'model'):localTriangles(o,p,'model')).flatMap(t=>t.v);
    near(Math.max(...v.map(v=>v[1])),Math.min(height,48)/12);
    assert.deepEqual(runModelFitMessages(b,b.runs[0],config.kit),height>48?['Range model is 52 in tall; shrunk to the 48 in slot.']:[]);
   }
   for(const type of ['range','rangetop'])for(const upper of ['none','hood','microwave']){
    const p=plan([{type,model:'invented',upper:{type:upper}}],{uppers:{bottom_in:42,height_in:30}}),b=p.buildings[0],calls=[];
    buildKitchenRuns({THREE,modelSlotsOnly:true,boxGeometry:(...v)=>new THREE.BoxGeometry(...v),bakeMatrix:(g,m)=>g.applyMatrix4(m),use(){},buildApplianceModel:s=>calls.push(s)},
      {building:b,runs:b.runs,level:b.levels[0],group:new THREE.Group(),tier:'low'});
    const call=calls[0];assert.ok(call);if(type==='range')near(call.matrix.elements[13]+call.height,upper==='none'?48/12:42/12);
    else{near(call.restOn.plane,3);near(call.restOn.top,38/12);}
   }
  });
  await regression('Task45 bake marker only for settled valid run models',()=>{
   const stamp=p=>keyInputs({plan:p}).generator.includes('+run-model-mount-1');assert.equal(stamp(plan()),false);
   for(const upper of [false,true]){const p=plan([{type:'range',...(upper?{upper:{type:'microwave',model:'test'}}:{model:'test'})}]);assert.equal(stamp(p),true);for(const state of ['ghost','proposal']){p.buildings[0].runs[0].state=state;assert.equal(stamp(p),false);}delete p.buildings[0].runs[0].state;p.buildings[0].runs[0].host.wall='missing';assert.equal(stamp(p),false);}
  });
 }finally{globalThis.fetch=savedFetch;window.chfBase=savedBase;}
}
await regression('Task 27 real proportion Library fixtures fill their envelopes',async()=>{
 const {kitchenStats}=await import(file('static/twin/kitchen_cost.js'));
 const savedFetch=globalThis.fetch,savedBase=window.chfBase;
 globalThis.ProgressEvent ||= class ProgressEvent extends Event {constructor(type,init={}){super(type,init);Object.assign(this,init);}};
 const sizes={cooktop:[2.5,.3,1.75],cooktop_thin:[2.5,2/12,1.75],cooktop_gas:[2.5,.5,1.75],faucet:[.33,1.33,.75],hood:[2.5,.5,1.67],chimney_hood:[2.5,2.5,1.67],fridge24:[2.5,70/12,2],fridge30:[2.5,70/12,2.5]};
 const fixtures=new Map();
 const {rememberImport}=await import(file('static/twin/twin_library.js'));
 for(const [type,size] of Object.entries(sizes)){
  const id='kitchen-real-'+type+'-fixture',g=new THREE.BoxGeometry(...size).translate(0,size[1]/2,0).toNonIndexed(),pos=g.attributes.position.array,buf=Buffer.from(pos.buffer);
  fixtures.set(id,JSON.stringify({asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],meshes:[{primitives:[{attributes:{POSITION:0}}]}],
   buffers:[{uri:'data:application/octet-stream;base64,'+buf.toString('base64'),byteLength:buf.byteLength}],bufferViews:[{buffer:0,byteLength:buf.byteLength}],
   accessors:[{bufferView:0,componentType:5126,count:pos.length/3,type:'VEC3',min:[-size[0]/2,0,-size[2]/2],max:[size[0]/2,size[1],size[2]/2]}]}));
  config.kit.manifest[id]={kind:'model',files:{[id+'.gltf']:{}},size};rememberImport({id,...config.kit.manifest[id]});g.dispose();
 }
 globalThis.fetch=async url=>{const u=typeof url==='string'?url:url?.url||String(url);
  for(const [id,gltf] of fixtures)if(u.includes(id))return new Response(gltf,{status:200,headers:{'content-type':'model/gltf+json'}});
  if(u.startsWith('data:'))return savedFetch(url);throw new Error('Unexpected real fixture fetch '+u);};
 window.chfBase='http://localhost/';
 try{
  for(const tier of ['high','low'])for(const type of Object.keys(sizes))for(const island of type.startsWith('cooktop')?[false,true]:[false]){
   const upper=['hood','chimney_hood'].includes(type),fridge=type.startsWith('fridge'),cooktop=type.startsWith('cooktop');
   const e={type:upper?'range':fridge?'fridge':cooktop?'cooktop':type==='faucet'?'sink':type,width_in:30,upper:{type:upper?type:'none'}},id='kitchen-real-'+type+'-fixture';
   if(upper)e.upper.model=id;else if(type==='faucet')e.faucet_model=id;else e.model=id;
   const p=island?islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[10,8],rotation:37,elements:[e]}]):plan([e],upper?{backsplash:'full'}:{});
   const o=await build(p,tier),v=(island?islandLocalTriangles(o,p,'model'):localTriangles(o,p,'model')).flatMap(t=>t.v).map(v=>[v[0],v[1],island?2-v[2]:v[2]]);
   assert.ok(v.length,type+' '+tier);const bounds=[0,1,2].map(k=>[Math.min(...v.map(v=>v[k])),Math.max(...v.map(v=>v[k]))]);
   if(cooktop){
    if(type==='cooktop'&&!island)console.log('TASK63_COOKTOP_COST '+JSON.stringify({tier,...kitchenStats(o.root,{tier})}));
    assert.ok(bounds[0][1]-bounds[0][0]>=26/12,'real cooktop fills at least 26 in');near(bounds[2][1],23/12);
    near(bounds[1][0],36/12);
    near(bounds[1][1]-bounds[1][0],sizes[type][1]*28/30);
    assert.ok((island?islandLocalTriangles(o,p,'counter'):localTriangles(o,p,'counter')).some(t=>Math.abs(t.c[0]-(island?1.25:18.75))<1&&t.c[1]===3),'counter stays under model');
   }else if(type==='faucet'){
    assert.ok(bounds[1][1]-bounds[1][0]>=14/12,'real faucet fills at least 14 in');near(bounds[1][0],3);assert.ok(bounds[2][0]>=.5/12-1e-4&&bounds[2][1]<=10/12+1e-4);
    const capped=plan([{...e,upper:{type:'cabinet'}}],{uppers:{bottom_in:48}}),co=await build(capped,tier);
    assert.ok(localTriangles(co,capped,'model').flatMap(t=>t.v).every(v=>v[1]<=4+1e-4),'faucet capped under upper');
   }else if(upper){
    assert.ok(bounds[0][1]-bounds[0][0]>=28/12,'real '+type+' fills at least 28 in');
    assert.ok(bounds[2][0]>=.375/12-1e-4,'hood offset retained');near(bounds[2][1],(type==='hood'?21.375:21)/12);
   }else{
     const depth=sizes[type][2],front=30/12;
    near(bounds[2][1],front);near(bounds[2][0],front-depth);near(bounds[2][1]-bounds[2][0],depth);
    near(bounds[0][1]-bounds[0][0],30/12);
     for(const forward_in of [0,3])for(const panels of ['both','left','right','none']){
      const q=plan([{...e,forward_in,panels}]),built=await build(q,tier),vs=localTriangles(built,q,'model').flatMap(t=>t.v);
      const zMin=Math.min(...vs.map(v=>v[2])),zMax=Math.max(...vs.map(v=>v[2]));
      const fittedDepth=sizes[type][2];
      const fridgeFront=(30+forward_in)/12,panelFront=(24+forward_in)/12;
      if(panels!=='none'){
       const actualPanelFront=Math.max(...localTriangles(built,q,'doors').flatMap(t=>t.v.map(v=>v[2])));
       near(actualPanelFront,panelFront);near(zMax,fridgeFront);
       assert.ok(Math.abs(zMax-actualPanelFront-6/12)<.01/12,`${type} ${tier} ${panels} forward ${forward_in}: model stands 6 in proud of panels`);
       assert.ok(zMin>=-1e-4&&zMax<=fridgeFront+1e-4,'model retains its fridge fit depth');
      }else near(zMax,Math.max((24+forward_in)/12,fittedDepth));
      near(zMax-zMin,fittedDepth);
     }
   }
  }
 }finally{globalThis.fetch=savedFetch;window.chfBase=savedBase;}
});
// Real glTF loading exercises replacement, uniform fit, floor and run ownership.
{
 const savedFetch=globalThis.fetch,savedBase=window.chfBase;
 globalThis.ProgressEvent ||= class ProgressEvent extends Event {constructor(type,init={}){super(type,init);Object.assign(this,init);}};
 const g=new THREE.BoxGeometry(1,2,.5).translate(0,1,0).toNonIndexed(),pos=g.attributes.position.array,colors=new Float32Array(pos.length).fill(.4),buf=Buffer.concat([Buffer.from(pos.buffer),Buffer.from(colors.buffer)]);
 const gltf=JSON.stringify({asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],
  meshes:[{primitives:[{attributes:{POSITION:0,COLOR_0:1}}]}],buffers:[{uri:'data:application/octet-stream;base64,'+buf.toString('base64'),byteLength:buf.byteLength}],
  bufferViews:[{buffer:0,byteOffset:0,byteLength:pos.byteLength},{buffer:0,byteOffset:pos.byteLength,byteLength:colors.byteLength}],accessors:[{bufferView:0,componentType:5126,count:pos.length/3,type:'VEC3',min:[-.5,0,-.25],max:[.5,2,.25]},{bufferView:1,componentType:5126,count:pos.length/3,type:'VEC3'}]});
 globalThis.fetch=async url=>{const u=typeof url==='string'?url:url?.url||String(url);
  if(u.includes('kitchen-fridge')||u.includes('kitchen-lod'))return new Response(gltf,{status:200,headers:{'content-type':'model/gltf+json'}});
  if(u.startsWith('data:'))return savedFetch(url);throw new Error('Unexpected appliance test fetch '+u);};
 window.chfBase='http://localhost/';
 try{
  const {rememberImport}=await import(file('static/twin/twin_library.js'));
  config.kit.manifest['kitchen-fridge']={kind:'model',files:{'kitchen-fridge.gltf':{}},size:[1,2,.5]};
  rememberImport({id:'kitchen-fridge',...config.kit.manifest['kitchen-fridge']});
  for(const tier of ['high','low'])for(const type of ['fridge','dishwasher','range','oven_tower','cooktop','sink','apron','drop_in','hood','chimney_hood','microwave','rangetop','beverage_fridge','wine_column','appliance_bay']){
   const upper=['hood','chimney_hood','microwave'].includes(type),sink=['sink','apron','drop_in'].includes(type);
   const e={type:upper?'range':sink?'sink':type,width_in:['dishwasher','beverage_fridge'].includes(type)?24:30,upper:{type:upper?type:'none'}};
   if(sink)e.style=type==='sink'?'undermount':type;
   if(upper)e.upper.model='kitchen-fridge';else e.model='kitchen-fridge';
   const task25=['rangetop','beverage_fridge','wine_column','appliance_bay'].includes(type);if(task25)e.forward_in=2;
   const p=plan([e]),o=await build(p,tier),v=localTriangles(o,p,'model').flatMap(t=>t.v);assert.ok(v.length,type+' '+tier);
   const front=task25?(type==='rangetop'?27.5:type==='appliance_bay'?25.5:26):type==='fridge'?30:type==='cooktop'?23:sink?type==='apron'?25.5:type==='drop_in'?22:21:type==='hood'?21:type==='chimney_hood'?21:type==='microwave'?15.5:24;
   near(Math.max(...v.map(v=>v[2])),front/12);
   if(task25){
    const bounds=[0,1,2].map(k=>[Math.min(...v.map(v=>v[k])),Math.max(...v.map(v=>v[k]))]);
    const bot=type==='rangetop'?38-e.width_in*2:type==='appliance_bay'?4.75:0,cap=type==='rangetop'?38:type==='wine_column'?84:type==='appliance_bay'?28.5:34.5;
    near(bounds[1][0],bot/12);near(bounds[1][1],(bot+Math.min(cap-bot,(type==='appliance_bay'?e.width_in-1.5:e.width_in)*2))/12);
    near((bounds[0][1]-bounds[0][0])*2,bounds[1][1]-bounds[1][0]);
    near((bounds[2][1]-bounds[2][0])*4,bounds[1][1]-bounds[1][0]);
    if(type==='rangetop'){assert.equal(source(o).reduce((n,m)=>n+(m.geometry.userData.kitchenDrawers||0),0),2);assert.equal(slot(o,'dark').length,0);}
   }
   if(sink){
    const procedural=structuredClone(p);delete procedural.buildings[0].runs[0].elements[0].model;
    const withoutModel=await build(procedural,tier);
    assert.equal(localTriangles(withoutModel,procedural,'sink').length,type==='drop_in'?9*12:5*12,'procedural basin, apron and rim present without model');
    assert.equal(localTriangles(o,p,'sink').length,0,'model replaces entire procedural basin/rim/apron in sink slot');
    assert.ok(localTriangles(o,p,'appliance').some(t=>t.c[1]>3),'faucet retained');
   }
   if(upper)assert.ok(localTriangles(o,p,'dark').every(t=>t.c[1]<4),'upper model replaces microwave door too');
  }
  const faucetPlan=plan([{type:'sink',model:'kitchen-fridge',faucet_model:'kitchen-fridge',upper:{type:'none'}}]),faucet=await build(faucetPlan);
  assert.equal(tris(slot(faucet,'model')),24,'basin and faucet models have distinct lifecycle ids');
  assert.equal(slot(faucet,'appliance').length,0,'faucet model replaces procedural tap');
  const p=plan([{type:'fridge',model:'kitchen-fridge',upper:{type:'none'}}]),o=await build(p);
  assert.equal(slot(o,'appliance').length,0,'Library replaces stainless body');
  assert.equal(slot(o,'hardware').length,0,'Library replaces procedural handles');
  assert.equal(slot(o,'model').length,1);assert.ok(!source(o).some(x=>x.userData.pendingImport));
  const v=verts(slot(o,'model')),bounds=[0,1,2].map(k=>[Math.min(...v.map(p=>p[k])),Math.max(...v.map(p=>p[k]))]);
  near(bounds[1][0],0);near(bounds[0][1]-bounds[0][0],(bounds[1][1]-bounds[1][0])/2);
  near(bounds[2][1]-bounds[2][0],(bounds[1][1]-bounds[1][0])/4);
  near((bounds[0][0]+bounds[0][1])/2,18.4375);near(bounds[2][1],.25+30/12);
  near(bounds[0][1]-bounds[0][0],36/12);
  near(bounds[1][1]-bounds[1][0],(bounds[0][1]-bounds[0][0])*2);
  assert.ok(bounds[1][1]<=p.buildings[0].levels[0].ceiling+1e-4);assert.equal(o.pickObjects.get('b:run:0').userData.kind,'run');
  const importedId='import-kitchen-fridge';
  rememberImport({id:importedId,kind:'furniture',model:'kitchen-fridge.gltf',files:{'kitchen-fridge.gltf':{}},size:[1,2,.5]});
  const imported=await build(plan([{type:'fridge',model:importedId,upper:{type:'none'}}]));
  assert.deepEqual(volumeBounds(slot(imported,'model')),volumeBounds(slot(o,'model')),'furniture import uses built-in box fit');
  assert.equal(tris(slot(imported,'model')),tris(slot(o,'model')));
  const past=plan([{type:'fridge',model:'kitchen-fridge',upper:{type:'none'}}],{at:2}),over=await build(past);
  assert.ok(slot(over,'red').length);assert.ok(verts(slot(over,'red')).every(p=>p[0]<=.25+1e-4));
  const clipped=slot(over,'red').filter(o=>o.geometry.attributes.color);
  assert.ok(clipped.length,'15 clipped Library model retains vertex colour');
  for(const row of clipped){assert.equal(row.geometry.attributes.color.count,row.geometry.attributes.position.count);assert.ok(Array.from(row.geometry.attributes.color.array).every(v=>Math.abs(v-.4)<1e-5));}
    // An unsized record starts with the legacy cavity, then measured bounds
    // close the cabinet before ready, on either wall orientation.
   for(const side of ['left','right'])for(const type of ['oven_tower','fridge']){
    const unsized='import-kitchen-fridge-unsized-'+side;
    rememberImport({id:unsized,kind:'model',model:'kitchen-fridge.gltf',files:{'kitchen-fridge.gltf':{}}});
    const p=plan([{type,model:type==='oven_tower'?unsized:'kitchen-fridge',...(type==='fridge'?{variant:'panel'}:{})}]);
   if(side==='right'){const w=p.buildings[0].walls[0];[w.from,w.to]=[w.to,w.from];p.buildings[0].runs[0].host.side=side;p.buildings[0].runs[0].at=12;}
    const o=buildTwin(p,config.kit,'high');
    if(type==='oven_tower')assert.ok(localTriangles(o,p,'box').every(t=>t.v.every(v=>v[1]<=2.0001)||t.v.every(v=>v[1]>=5.9999)),'unknown model begins with legacy bands');
    await o.ready;
    const v=localTriangles(o,p,'model').flatMap(t=>t.v);assert.ok(v.length);
   if(type==='oven_tower'){
     near(Math.min(...v.map(v=>v[1])),2);near(Math.max(...v.map(v=>v[1])),7);
     assert.ok(localTriangles(o,p,'doors').every(t=>t.v.every(v=>v[1]<=2.0001)||t.v.every(v=>v[1]>=6.9999)),'loaded full-width oven clears doors');
   }else{
    const eps=1e-4,box=localTriangles(o,p,'box'),s=runFrame(p.buildings[0],p.buildings[0].runs[0]).elements[0];
    const band=box.filter(t=>Math.abs(Math.min(...t.v.map(v=>v[1])))<eps&&Math.abs(Math.max(...t.v.map(v=>v[1]))-90/12)<eps);
    assert.ok(band.some(t=>t.v.every(v=>Math.abs(v[2])<eps)),'loaded panel fridge keeps its back through the band');
    for(const x of [s.lo_ft,s.hi_ft])assert.ok(band.some(t=>t.v.every(v=>Math.abs(v[0]-x)<eps)),'loaded panel fridge keeps both gables through the band');
    const bounds=[0,1,2].map(k=>[Math.min(...v.map(v=>v[k])),Math.max(...v.map(v=>v[k]))]);
    const interior=new THREE.Box3(new THREE.Vector3(...bounds.map(b=>b[0]+eps)),new THREE.Vector3(...bounds.map(b=>b[1]-eps)));
    assert.ok(!box.some(t=>interior.intersectsTriangle(new THREE.Triangle(...t.v.map(v=>new THREE.Vector3(...v))))),'loaded panel fridge carcass clears model volume');
   }
  }
  const lodId='import-kitchen-lod',record={kind:'model',model:'model.gltf',files:{'model.gltf':{},'lod1.glb':{},'lod2.glb':{}},
   size:[1,2,.5],lods:[{name:'lod1.glb',triangles:12},{name:'lod2.glb',triangles:12}]};
  config.kit.manifest[lodId]=record;rememberImport({id:lodId,...record});
  const lodPlan=plan([{type:'fridge',model:lodId,upper:{type:'none'}}],{at:2}),lod=await build(lodPlan,'high',{viewing:true});
  let hasLod=false;lod.root.traverse(x=>{if(x.isLOD)hasLod=true;});assert.ok(hasLod,'Library LOD hierarchy retained');
  lod.root.traverse(x=>{if(x.isLOD||x.isMesh&&x.userData.kind==='run'){x.updateWorldMatrix(true,false);assert.ok(x.matrixWorld.determinant()>0,'LOD fit is right handed');}});
  assert.ok(slot(lod,'model').length);assert.ok(slot(lod,'red').length);
  assert.ok(source(lod).every(x=>x.userData.kind==='run'));assert.ok(verts(slot(lod,'red')).every(p=>p[0]<=.25+1e-4));
 }finally{globalThis.fetch=savedFetch;window.chfBase=savedBase;g.dispose();}
}
// Real loader/install path, with an optional gate beyond the placeholder timeout.
async function withDragModels(id,gated,fn){
 const savedFetch=globalThis.fetch,savedBase=window.chfBase,nativeTimeout=globalThis.setTimeout;
 const g=new THREE.BoxGeometry(1,2,.5).translate(0,1,0).toNonIndexed(),pos=g.attributes.position.array,buf=Buffer.from(pos.buffer);
 const gltf=JSON.stringify({asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],meshes:[{primitives:[{attributes:{POSITION:0}}]}],
  buffers:[{uri:'data:application/octet-stream;base64,'+buf.toString('base64'),byteLength:buf.byteLength}],bufferViews:[{buffer:0,byteOffset:0,byteLength:buf.byteLength}],
  accessors:[{bufferView:0,componentType:5126,count:pos.length/3,type:'VEC3',min:[-.5,0,-.25],max:[.5,2,.25]}]});
 let release;const gate=new Promise(r=>release=r);if(!gated)release();
 globalThis.fetch=async url=>{const u=typeof url==='string'?url:url?.url||String(url);
  if(u.includes(id)){await gate;return new Response(gltf,{status:200,headers:{'content-type':'model/gltf+json'}});}
  if(u.startsWith('data:'))return savedFetch(url);throw new Error('Unexpected drag model fetch '+u);};
 window.chfBase='http://localhost/';globalThis.setTimeout=(fn,ms,...args)=>nativeTimeout(fn,ms===15000?15:ms,...args);
 try{
  const {rememberImport}=await import(file('static/twin/twin_library.js'));
  const entry={kind:'model',model:id+'.gltf',files:{[id+'.gltf']:{}},size:[1,2,.5]};
  if(gated){entry.files['lod1.glb']={};entry.files['lod2.glb']={};entry.lods=[{name:'lod1.glb',triangles:12},{name:'lod2.glb',triangles:12}];}
  config.kit.manifest[id]=entry;
  rememberImport({id,...config.kit.manifest[id]});
  await fn({release,nativeTimeout});
 }finally{delete config.kit.manifest[id];release();globalThis.fetch=savedFetch;globalThis.setTimeout=nativeTimeout;window.chfBase=savedBase;g.dispose();}
}
await regression('Library fridge and faucet drag bounds match cold builds on transform and fallback',async()=>{
 const {createRunDrag}=await import(file('static/twin/run_drag.js')),{boxGeometry}=await import(file('static/twin/twin_generator.js'));
 const id='kitchen-drag-settled';
 await withDragModels(id,false,async()=>{
  for(const tier of ['high','low']){
   const p=plan([{type:'fridge',width_in:36,model:id,upper:{type:'none'}},{type:'sink',width_in:36,faucet_model:id,upper:{type:'none'}}]);
   const b=p.buildings[0];b.position=[13,7];b.rotation=37;b.base=2;
   const live=await build(p,tier),models=slot(live,'model');
   assert.equal(live.buildings.get('b').model.pendingFireplaceModels.size,0,'models settle before drag');assert.equal(models.length,2);
   const partsFor=id=>source(live,id),drag=createRunDrag({building:b,run:b.runs[0],parent:live.groups.levels['b:L'],parts:partsFor('run:0'),partsFor,boxGeometry,tier});
   try{
    const moved=structuredClone(p),mb=moved.buildings[0],r=mb.runs[0];r.at+=1.75;
    const compare=async label=>{
     const cold=await build(moved,tier),expected=slot(cold,'model');assert.equal(expected.length,2);
     const copies=visibleMeshes(drag.group).filter(o=>models.some(m=>m.geometry===o.geometry));assert.equal(copies.length,2,label+' clones both models');
     models.forEach((model,i)=>{
      const a=worldBounds(copies.filter(o=>o.geometry===model.geometry)),b=new THREE.Box3();
      // Static batching retains pick parts detached from the scene; their
      // registered group still supplies the cold build's world transform.
      const row=cold.pickObjects.get('b:run:0').userData.partObjects.find(row=>row.object===expected[i]);
      row.group.updateWorldMatrix(true,false);const positions=row.object.geometry.attributes.position;
      for(let j=0;j<positions.count;j++)b.expandByPoint(new THREE.Vector3().fromBufferAttribute(positions,j).applyMatrix4(row.group.matrixWorld).divideScalar(.3048));
      for(const end of ['min','max'])for(const axis of ['x','y','z'])assert.ok(Math.abs(a[end][axis]-b[end][axis])<1e-3,`${tier} ${label} model ${i} ${end}.${axis}: ${a[end][axis]} != ${b[end][axis]}`);
     });
    };
    assert.equal(drag.update(mb,r),true,'plain slide uses transform');await compare('transform');
    // A window over the sink changes eligibility without moving the fixtures within the run.
    mb.openings=[{id:'drag-window',kind:'window',wall:'south',at:r.at-4,width:1,height:2,sill:4}];
    assert.equal(drag.update(mb,r),false,'window cut forces fallback');drag.preview(mb);await compare('fallback');
   }finally{drag.dispose();}
  }
 });
});
await regression('Library model loaded mid-drag remasks and replaces placeholder without an update',async()=>{
 const {createRunDrag}=await import(file('static/twin/run_drag.js')),{boxGeometry}=await import(file('static/twin/twin_generator.js'));
 const id='import-kitchen-drag-late';
 await withDragModels(id,true,async({release,nativeTimeout})=>{
  const p=plan([{type:'fridge',width_in:36,model:id,upper:{type:'none'}}]),b=p.buildings[0],live=await build(p,'high',{viewing:true}),entry=live.buildings.get('b');
  assert.equal(entry.model.pendingFireplaceModels.size,1);
  const partsFor=id=>source(live,id),drag=createRunDrag({building:b,run:b.runs[0],parent:live.groups.levels['b:L'],parts:partsFor('run:0'),partsFor,boxGeometry,tier:'high'});
  let models;const placeholderGeometry=slot(live,'model').find(o=>o.userData.pendingImport)?.geometry;assert.ok(placeholderGeometry,'pending placeholder exists');
  try{
   release();for(let i=0;i<50&&entry.model.pendingFireplaceModels.size;i++)await new Promise(r=>nativeTimeout(r,20));
   assert.equal(entry.model.pendingFireplaceModels.size,0,'gated model installed during drag');
   models=slot(live,'model').filter(o=>!o.userData.pendingImport);assert.ok(models.length,'late LOD model leaves installed');assert.ok(models.every(o=>o.parent),'new model attached under settled run');
   await Promise.resolve();
   assert.ok(models.every(o=>!o.visible),'new settled model is hidden without update');
   const copies=visibleMeshes(drag.group);
   assert.ok(copies.some(o=>models.some(m=>m.geometry===o.geometry)),'late model replaces preview placeholder');
   assert.ok(!copies.some(o=>o.geometry===placeholderGeometry),'old placeholder removed');
  }finally{drag.dispose();}
  assert.ok(models.every(o=>o.visible),'cancel restores late model visibility');
 });
});
// Two late appliances share a run owner, with separate pending identities. A
// structure patch adopts both jobs and cancels the jobs on the former owner.
{
 const savedFetch=globalThis.fetch,savedBase=window.chfBase,nativeTimeout=globalThis.setTimeout;
 const g=new THREE.BoxGeometry(1,2,.5).translate(0,1,0).toNonIndexed(),pos=g.attributes.position.array,buf=Buffer.from(pos.buffer);
 const gltf=JSON.stringify({asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],meshes:[{primitives:[{attributes:{POSITION:0}}]}],
  buffers:[{uri:'data:application/octet-stream;base64,'+buf.toString('base64'),byteLength:buf.byteLength}],bufferViews:[{buffer:0,byteOffset:0,byteLength:buf.byteLength}],
  accessors:[{bufferView:0,componentType:5126,count:pos.length/3,type:'VEC3',min:[-.5,0,-.25],max:[.5,2,.25]}]});
 let release;const gate=new Promise(r=>release=r);
 globalThis.fetch=async url=>{const u=typeof url==='string'?url:url?.url||String(url);if(u.includes('kitchen-late')){await gate;return new Response(gltf,{status:200,headers:{'content-type':'model/gltf+json'}});}if(u.startsWith('data:'))return savedFetch(url);throw new Error('Unexpected late appliance fetch');};
 window.chfBase='http://localhost/';globalThis.setTimeout=(fn,ms,...args)=>nativeTimeout(fn,ms===15000?15:ms,...args);
 try{
  const {rememberImport}=await import(file('static/twin/twin_library.js'));
  const id='kitchen-late';config.kit.manifest[id]={kind:'model',files:{'kitchen-late.gltf':{}},size:[1,2,.5]};rememberImport({id,...config.kit.manifest[id]});
  const p=plan([{type:'fridge',model:id,upper:{type:'none'}},{type:'dishwasher',model:id,upper:{type:'none'}}]);
  const live=await build(p),entry=live.buildings.get('b');assert.equal(entry.model.pendingFireplaceModels.size,2);
  const after=structuredClone(p);after.buildings[0].runs[0].at=18;
  const {structurePatch}=await import(file('static/twin/structure_patch.js'));
  const {buildStructurePatch}=await import(file('static/twin/twin_generator.js'));
  const {installOpeningPatch}=await import(file('static/twin/opening_patch.js'));
  const scope=structurePatch(p.buildings[0],after.buildings[0]);
  const patch=buildStructurePatch(after,after.buildings[0],scope,config.kit,'high',{reuseMaterials:entry.model.materials,slices:{}});await patch.ready;
  assert.equal(patch.pendingFireplaceModels.size,2);
  installOpeningPatch(entry.model,patch,new Set([...scope.owners].map(id=>'b:'+id)),{domains:entry.domains});
  assert.equal(entry.model.pendingFireplaceModels.size,2);assert.equal(patch.pendingFireplaceModels.size,0);
  release();for(let i=0;i<20&&entry.model.pendingFireplaceModels.size;i++)await new Promise(r=>nativeTimeout(r,20));
  assert.equal(entry.model.pendingFireplaceModels.size,0);
  const models=entry.model.pickObjects.get('b:run:0').userData.partObjects.filter(p=>p.object.userData.bakePart==='kitchen-run-model'&&!p.object.userData.pendingImport);
  assert.equal(models.length,2);assert.ok(!(entry.model.pieces.get('b:run:0')||[]).some(x=>x.userData.pendingImport));
  assert.ok(!entry.model.pickObjects.get('b:run:0').userData.partObjects.some(p=>p.object.userData.pendingImport));
 }finally{release();globalThis.fetch=savedFetch;globalThis.setTimeout=nativeTimeout;window.chfBase=savedBase;g.dispose();}
}
// Built-in geometry: lower types & variants, upper types, stacked tiers, nook back,
// face frame, scribe crown, vaulted top, window rules, fill & start_ft, butt corner,
// Library laundry fit, merge count, Low simplifications, and demo cost fixture.
function builtInPlan(elements=[{type:'cabinet'}],extra={}){
 const p=plan(elements,{kind:'built_in',...extra});
 return p;
}
function builtInLocalTriangles(o,p,s,id='run:0'){
 const b=p.buildings[0],r=b.runs.find(r=>r.id===id),f=runFrame(b,r);
 return slot(o,s,id).flatMap(row=>{
  const g=row.geometry.index?row.geometry.toNonIndexed():row.geometry;if(!g.attributes.normal)g.computeVertexNormals();const a=g.attributes,out=[];
  for(let i=0;i<a.position.count;i+=3){
   const v=[0,1,2].map(j=>{const x=a.position.getX(i+j)-f.face[0],z=-a.position.getZ(i+j)-f.face[1];return [f.start_ft+x*f.along[0]+z*f.along[1],a.position.getY(i+j)-f.floor,x*f.inward[0]+z*f.inward[1]];});
   const n=[a.normal.getX(i),a.normal.getY(i),-a.normal.getZ(i)];
   out.push({v,n:[n[0]*f.along[0]+n[2]*f.along[1],n[1],n[0]*f.inward[0]+n[2]*f.inward[1]],c:[0,1,2].map(k=>v.reduce((sum,pt)=>sum+pt[k]/3,0))});
  }if(g!==row.geometry)g.dispose();return out;
 });
}
await regression('built-in every lower type and variant draws with expected slots and dimensions',async()=>{
 const specDepths={cabinet:15,shelves:12,desk:24,seat:18,media:18,laundry:30,hook_rail:1,tall:15,bookcase:12,filler:24};
 for(const [type,spec] of Object.entries(BUILT_IN_TYPES))for(const variant of spec.variants.length?spec.variants:[null]){
  const els=type==='filler'?[{type:'desk',width_in:42,upper:{type:'none'}},{type:'filler',width_in:3}]:[{type,...(variant?{variant}:{}),...(type==='laundry'&&variant==='single'?{width_in:27}:{}),upper:{type:'none'}}];
  const p=builtInPlan(els),o=await build(p);
  assert.ok(source(o).length,`${type}/${variant} drawn`);
  assert.equal(o.pickObjects.get('b:run:0').userData.kind,'run');
  assert.equal(o.pickObjects.get('b:run:0').userData.parentPieceId,'room');
  const expectedDepthIn=specDepths[type];
  const ownFilter=t=>type!=='filler'||t.c[0]<16.5;
  const bodyTris=['box','doors','top','seat','appliance','dark'].flatMap(s=>builtInLocalTriangles(o,p,s)).filter(ownFilter);
  assert.ok(bodyTris.length,`${type}/${variant} body triangles`);
  near(Math.max(...bodyTris.flatMap(t=>t.v.map(v=>v[2]))),expectedDepthIn/12);
  const boxTris=builtInLocalTriangles(o,p,'box').filter(ownFilter);
  if(type==='hook_rail')near(Math.max(...boxTris.flatMap(t=>t.v.map(v=>v[2]))),1/12);
  else if(type==='filler')near(Math.max(...boxTris.flatMap(t=>t.v.map(v=>v[2]))),(expectedDepthIn-3)/12);
  else if(type==='laundry'){
   if(variant==='stacked'){assert.ok(boxTris.length,'bridge carcass exists');assert.ok(boxTris.every(t=>t.v.every(v=>v[1]>=81/12-1e-4)),'stacked laundry box gables only at 81 in and above');}
   else assert.equal(boxTris.length,0,'laundry side gables are finished doors-slot panels');
  }
  else near(Math.max(...boxTris.flatMap(t=>t.v.map(v=>v[2]))),(expectedDepthIn-.75)/12);
  if(type==='seat'){
   assert.ok(slot(o,'seat').length,'seat uses seat wood slot');
   assert.equal(slot(o,'seat')[0].material.color.getHexString(),'a4835f','seat defaults to wood floor kind');
   near(volumeBounds(slot(o,'seat'))[1][1],1.5);
  }
  if(type==='laundry'){
   assert.ok(slot(o,'appliance').length,'laundry draws procedural front-loaders');
   assert.ok(slot(o,'dark').length,'laundry draws dark door drum and control strip');
   assert.equal(slot(o,'appliance')[0].material.color.getHexString(),'f2f3f5','laundry defaults to white appliance finish');
   assert.equal(slot(o,'top').length>0,variant!=='stacked','side_by_side has counter top, stacked has none');
   near(volumeBounds(source(o))[1][1],(variant==='stacked'?108:40)/12);
  }
  if(type==='hook_rail'){
   const b=volumeBounds(slot(o,'box'));
   near(b[1][0],HOOK_RAIL_BAND_IN[0]/12);near(b[1][1],HOOK_RAIL_BAND_IN[1]/12);
   assert.ok(slot(o,'hardware').length>0,'hook_rail has hooks at High');
   const hw=builtInLocalTriangles(o,p,'hardware').filter(t=>t.n[2]>.9&&t.c[2]>2.9/12);
   const xs=[];
   for(const t of hw){const cx=t.c[0];if(!xs.some(v=>Math.abs(v-cx)<.1))xs.push(cx);}
   xs.sort((u,v)=>u-v);
   assert.equal(xs.length,4,'36 in hook rail has 4 hooks');
   for(let j=1;j<xs.length;j++)near(xs[j]-xs[j-1],8/12);
  }
  if(type==='filler'){
   // Filler beside 24 in desk takes deeper neighbour depth (24 in = 2 ft) and reaches run top (9 ft).
   const d=builtInLocalTriangles(o,p,'doors').filter(t=>t.c[0]<16.5);
   assert.ok(d.length,'filler draws in doors slot');
   near(Math.max(...d.flatMap(t=>t.v.map(v=>v[2]))),2);
   near(Math.max(...d.flatMap(t=>t.v.map(v=>v[1]))),9);
  }
  if(['cabinet','shelves','desk','media'].includes(type)){
   assert.ok(slot(o,'top').length,`${type} has top slot`);
   near(volumeBounds(slot(o,'top'))[1][1],spec.top_in/12);
  }
  if(['tall','bookcase'].includes(type))near(volumeBounds(source(o))[1][1],9);
 }
});
await regression('built-in every upper type draws at expected depths and heights',async()=>{
 for(const upper of BUILT_IN_UPPERS){
  const p=builtInPlan([{type:'cabinet',width_in:36,upper:{type:upper}}]);
  const o=await build(p);
  if(upper==='none'){near(volumeBounds(source(o))[1][1],2.5);continue;}
  if(upper==='hooks'){
   near(volumeBounds(slot(o,'back'))[1][1],6);
   assert.ok(slot(o,'hardware').length>0,'hooks upper has hooks at High');
   continue;
  }
  near(volumeBounds(source(o))[1][1],9);
  if(upper==='glass')assert.ok(slot(o,'glass').length>0,'glass upper draws panes');
  if(upper==='panel'||upper==='shelf'||upper==='cubbies'||upper==='lockers')assert.ok(slot(o,'back').length>0,upper+' draws back panel');
  if(upper==='lockers'){
   const upperTris=builtInLocalTriangles(o,p,'box').filter(t=>t.c[1]>2.6);
   near(Math.max(...upperTris.flatMap(t=>t.v.map(v=>v[2]))),14.25/12);
   const upperDoors=builtInLocalTriangles(o,p,'doors').filter(t=>t.c[1]>2.6);
   near(Math.max(...upperDoors.flatMap(t=>t.v.map(v=>v[2]))),15/12);
   const hooks=builtInLocalTriangles(o,p,'hardware').filter(t=>t.n[2]>.9&&t.c[1]>4&&t.c[2]>3.7/12&&t.c[2]<3.8/12);
   const hxs=[];
   for(const t of hooks){const cx=t.c[0];if(!hxs.some(v=>Math.abs(v-cx)<.1))hxs.push(cx);}
   assert.equal(hxs.length,4,'36 in lockers (2 bays) has 2 hooks per bay');
  }
 }
 // 48 in mudroom bench lockers (3 bays of ~15 in) gets 2 hooks per locker bay (6 total).
 {
  const mp=builtInPlan([{type:'seat',width_in:48,variant:'cubbies',upper:{type:'lockers'}}],{top:{height_in:84}});
  const mo=await build(mp);
  const hooks=builtInLocalTriangles(mo,mp,'hardware').filter(t=>t.n[2]>.9&&t.c[1]>4&&t.c[2]>3.7/12&&t.c[2]<3.8/12);
  const hxs=[];
  for(const t of hooks){const cx=t.c[0];if(!hxs.some(v=>Math.abs(v-cx)<.1))hxs.push(cx);}
  hxs.sort((u,v)=>u-v);
  assert.equal(hxs.length,6,'48 in mudroom lockers (3 bays) has 2 hooks per bay (6 total)');
  for(let b=0;b<3;b++){
   const lo=16+1.5/12+b*15/12,hi=lo+15/12;
   assert.equal(hxs.filter(x=>x>lo&&x<hi).length,2,`locker bay ${b} has 2 hooks`);
  }
 }
});
await regression('built-in stacked upper splits top tier to min(18 in, a third)',async()=>{
 // Tall ceiling (9 ft = 108 in): cabinet top 30 + 18 gap = 48 in -> upper height 60 in (with face_frame=false) -> top tier capped at 18 in (split at 90 in = 7.5 ft).
 {
  const p=builtInPlan([{type:'cabinet',width_in:21,upper:{type:'stacked'}}],{style:{door:'slab',face_frame:false}});
  const o=await build(p),upperDoors=builtInLocalTriangles(o,p,'doors').filter(t=>t.n[2]>.9&&t.c[1]>4);
  const ys=upperDoors.flatMap(t=>t.v.map(v=>v[1]));
  const lowTier=upperDoors.filter(t=>t.c[1]<7.5),topTier=upperDoors.filter(t=>t.c[1]>7.5);
  assert.ok(lowTier.length&&topTier.length,'both stacked tiers drawn');
  near(Math.max(...topTier.flatMap(t=>t.v.map(v=>v[1])))-Math.min(...topTier.flatMap(t=>t.v.map(v=>v[1]))),18/12-1/96);
  near(Math.min(...ys),4+1/192);
 }
 // Shorter fixed top (72 in = 6 ft): upper 48..72 in (24 in tall) -> top tier is 24/3 = 8 in (split at 64 in = 5.3333 ft).
 {
  const p=builtInPlan([{type:'cabinet',width_in:21,upper:{type:'stacked'}}],{top:{height_in:72},style:{door:'slab',face_frame:false}});
  const o=await build(p),upperDoors=builtInLocalTriangles(o,p,'doors').filter(t=>t.n[2]>.9&&t.c[1]>4);
  const split=64/12,lowTier=upperDoors.filter(t=>t.c[1]<split),topTier=upperDoors.filter(t=>t.c[1]>split);
  assert.ok(lowTier.length&&topTier.length,'short stacked tiers both drawn');
  near(Math.max(...topTier.flatMap(t=>t.v.map(v=>v[1])))-Math.min(...topTier.flatMap(t=>t.v.map(v=>v[1]))),8/12-1/96);
 }
});
await regression('built-in nook back panel fills closed-upper gap over seat and side-by-side laundry only',async()=>{
 for(const upper of ['cabinet','glass','stacked']){
  const p=builtInPlan([{type:'seat',width_in:60,variant:'drawers',upper:{type:upper}}]);
  const o=await build(p),backs=builtInLocalTriangles(o,p,'back').filter(t=>t.c[1]>1.5&&t.c[1]<3);
  assert.ok(backs.length,'seat + '+upper+' draws nook back panel between 18 and 36 in');
  near(Math.min(...backs.flatMap(t=>t.v.map(v=>v[1]))),1.5);
  near(Math.max(...backs.flatMap(t=>t.v.map(v=>v[1]))),3);
 }
 // Side-by-side laundry with closed upper gets back panel from 40 in to 58 in across laundry width; absent with none and for stacked.
 for(const upper of ['cabinet','glass','stacked']){
  const p=builtInPlan([{type:'laundry',width_in:60,variant:'side_by_side',upper:{type:upper}}]);
  const o=await build(p),backs=builtInLocalTriangles(o,p,'back').filter(t=>t.c[1]>40/12&&t.c[1]<58/12);
  assert.ok(backs.length,'side_by_side laundry + '+upper+' draws back panel in 40..58 in gap');
  near(Math.min(...backs.flatMap(t=>t.v.map(v=>v[1]))),40/12);
  near(Math.max(...backs.flatMap(t=>t.v.map(v=>v[1]))),58/12);
  near(Math.min(...backs.flatMap(t=>t.v.map(v=>v[0]))),14.875);
  near(Math.max(...backs.flatMap(t=>t.v.map(v=>v[0]))),20);
 }
 {
  const noUp=builtInPlan([{type:'laundry',width_in:60,variant:'side_by_side',upper:{type:'none'}}]);
  assert.equal(slot(await build(noUp),'back').length,0,'side_by_side laundry with none upper has no back panel');
  const stk=builtInPlan([{type:'laundry',width_in:30,variant:'stacked',upper:{type:'none'}}]);
  assert.ok(builtInLocalTriangles(await build(stk),stk,'back').every(t=>t.v.every(v=>v[1]>=81/12-1e-4)),'stacked laundry has no nook back below its bridge cabinet');
 }
 const cab=builtInPlan([{type:'cabinet',width_in:36,upper:{type:'cabinet'}}]);
 const co=await build(cab);
 assert.equal(builtInLocalTriangles(co,cab,'back').filter(t=>t.c[1]>2.5&&t.c[1]<4).length,0,'cabinet + cabinet has no nook back panel');
});
await regression('built-in face frame stiles: 1.5 in ends, 0.75+0.75 equal joint, 1.5 in above lower and beside laundry',async()=>{
 const on=builtInPlan([{type:'bookcase',width_in:30},{type:'bookcase',width_in:30}],{style:{face_frame:true}});
 const off=builtInPlan([{type:'bookcase',width_in:30},{type:'bookcase',width_in:30}],{style:{face_frame:false}});
 const oOn=await build(on),oOff=await build(off);
 assert.ok(slot(oOn,'doors').length>0,'face frame draws stiles and rail in doors slot');
 assert.equal(slot(oOff,'doors').length,0,'bookcase without face frame has no doors slot geometry');
 const dt=builtInLocalTriangles(oOn,on,'doors');
 // Top rail sits across top 1.5 in (8.875..9 ft) in doors slot.
 const rail=dt.filter(t=>t.c[1]>9-1.5/12-1e-4);
 assert.ok(rail.length,'top rail present across run top');
 near(Math.min(...rail.flatMap(t=>t.v.map(v=>v[1]))),9-1.5/12);
 near(Math.max(...rail.flatMap(t=>t.v.map(v=>v[1]))),9);
 const stiles=dt.filter(t=>t.n[2]>.9&&t.c[1]<9-1.5/12-1e-4);
 const xExtent=rows=>[Math.min(...rows.flatMap(t=>t.v.map(v=>v[0]))),Math.max(...rows.flatMap(t=>t.v.map(v=>v[0])))];
 // Equal-height bookcase+bookcase on [15, 20], joint at 17.5: 1.5 in ends, 0.75 + 0.75 joint.
 const [l0,l1]=xExtent(stiles.filter(t=>t.c[0]<15.5));near(l0,15);near(l1,15+1.5/12);
 const [r0,r1]=xExtent(stiles.filter(t=>t.c[0]>19.5));near(r0,20-1.5/12);near(r1,20);
 const [jl0,jl1]=xExtent(stiles.filter(t=>t.c[0]>17&&t.c[0]<17.5));near(jl0,17.5-.75/12);near(jl1,17.5);
 const [jr0,jr1]=xExtent(stiles.filter(t=>t.c[0]>17.5&&t.c[0]<18));near(jr0,17.5);near(jr1,17.5+.75/12);
 // Open stepped parts (bookcase + shelves, both 12 in): shared 0.75+0.75 below 28.5 in, 1.5 in on bookcase above 28.5 in.
 {
  const bs=builtInPlan([{type:'bookcase',width_in:24},{type:'shelves',width_in:24,upper:{type:'none'}}],{style:{face_frame:true}});
  const obs=await build(bs),fronts=builtInLocalTriangles(obs,bs,'doors').filter(t=>t.n[2]>.9&&t.c[1]<9-1.5/12-1e-4);
  const atY=(rows,y)=>rows.filter(t=>Math.min(...t.v.map(v=>v[1]))<=y&&Math.max(...t.v.map(v=>v[1]))>=y);
  const [a0,a1]=xExtent(atY(fronts,3).filter(t=>t.c[0]>18&&Math.min(...t.v.map(v=>v[0]))<18+1e-4));near(a0,18);near(a1,18+1.5/12);
  const [b0,b1]=xExtent(atY(fronts,1.5).filter(t=>t.c[0]>18&&Math.min(...t.v.map(v=>v[0]))<18+1e-4));near(b0,18);near(b1,18+.75/12);
  const [s0,s1]=xExtent(atY(fronts,1.5).filter(t=>t.c[0]<18&&Math.max(...t.v.map(v=>v[0]))>18-1e-4));near(s0,18-.75/12);near(s1,18);
 }
 // tall ([18, 20]) + cabinet ([16, 18], with and without an upper): tall's lower-tier stile is 1.5 in from toe to mid
 // so its door meets the stile with gap/2 (no 0.75 in open slot) both below and above 28.5 in.
 for(const upper of ['none','cabinet']){
  const tc=builtInPlan([{type:'tall',width_in:24},{type:'cabinet',width_in:24,upper:{type:upper}}],{style:{door:'slab',face_frame:true}});
  const otc=await build(tc),fronts=builtInLocalTriangles(otc,tc,'doors').filter(t=>t.n[2]>.9&&t.c[1]<9-1.5/12-1e-4);
  const atY=(rows,y)=>rows.filter(t=>Math.min(...t.v.map(v=>v[1]))<=y&&Math.max(...t.v.map(v=>v[1]))>=y);
  const halfGap=1/192;
  for(const ySample of [18/12,32/12]){
   const slice=atY(fronts,ySample).filter(t=>t.c[0]>18&&t.c[2]>14.5/12);
   const stile=slice.filter(t=>Math.min(...t.v.map(v=>v[0]))<18+1e-4);
   const door=slice.filter(t=>Math.min(...t.v.map(v=>v[0]))>18+1e-3&&Math.max(...t.v.map(v=>v[0]))<20-1e-3);
   assert.ok(stile.length&&door.length,`tall+cabinet(${upper}) stile and lower door at y=${ySample}`);
   const [st0,st1]=xExtent(stile), [d0]=xExtent(door);
   near(st0,18);near(st1,18+1.5/12);
   near(d0,st1+halfGap);
  }
  const belowCab=atY(fronts,18/12).filter(t=>t.c[0]<18&&Math.max(...t.v.map(v=>v[0]))>18-1e-4);
  const [bc0,bc1]=xExtent(belowCab);near(bc0,18-.75/12);near(bc1,18);
 }
 // cabinet upper ([18, 20], uBot=48 in) beside laundry upper ([13, 18], uBot=58 in):
 // no gap between stile and door from 58 in to the top on either side of the joint.
 {
  const cl=builtInPlan([{type:'cabinet',width_in:24,upper:{type:'cabinet'}},{type:'laundry',width_in:60,variant:'side_by_side',upper:{type:'cabinet'}}],{style:{door:'slab',face_frame:true}});
  const ocl=await build(cl),uFronts=builtInLocalTriangles(ocl,cl,'doors').filter(t=>t.n[2]>.9&&t.c[2]>11.5/12&&t.c[2]<12.5/12&&t.c[1]<9-1.5/12-1e-4);
  const atY=(rows,y)=>rows.filter(t=>Math.min(...t.v.map(v=>v[1]))<=y&&Math.max(...t.v.map(v=>v[1]))>=y);
  const halfGap=1/192;
  for(const ySample of [53/12,70/12,100/12]){
   const cabSlice=atY(uFronts,ySample).filter(t=>t.c[0]>18);
   const stile=cabSlice.filter(t=>Math.min(...t.v.map(v=>v[0]))<18+1e-4);
   const door=cabSlice.filter(t=>Math.min(...t.v.map(v=>v[0]))>18+1e-3&&Math.max(...t.v.map(v=>v[0]))<20-1e-3);
   assert.ok(stile.length&&door.length,`cabinet upper stile and door at y=${ySample}`);
   const [st0,st1]=xExtent(stile), [d0]=xExtent(door);
   near(st0,18);near(st1,18+1.5/12);
   near(d0,st1+halfGap);
  }
  for(const ySample of [70/12,100/12]){
   const lauSlice=atY(uFronts,ySample).filter(t=>t.c[0]<18);
   const stile=lauSlice.filter(t=>Math.max(...t.v.map(v=>v[0]))>18-1e-4);
   const door=lauSlice.filter(t=>Math.min(...t.v.map(v=>v[0]))>13+1e-3&&Math.max(...t.v.map(v=>v[0]))<18-1e-3);
   assert.ok(stile.length&&door.length,`laundry upper stile and door at y=${ySample}`);
   const [st0,st1]=xExtent(stile), [,d1]=xExtent(door);
   near(st0,18-.75/12);near(st1,18);
   near(d1,st0-halfGap);
  }
 }
 // media (doors, 18 in, boxTop=22.5 in) beside seat (drawers, 18 in, boxTop=16.5 in): no slot below or above 16.5 in.
 {
  const ms=builtInPlan([{type:'media',width_in:36,variant:'doors',upper:{type:'none'}},{type:'seat',width_in:36,variant:'drawers',upper:{type:'none'}}],{style:{door:'slab',face_frame:true}});
  const oms=await build(ms),fronts=builtInLocalTriangles(oms,ms,'doors').filter(t=>t.n[2]>.9);
  const atY=(rows,y)=>rows.filter(t=>Math.min(...t.v.map(v=>v[1]))<=y&&Math.max(...t.v.map(v=>v[1]))>=y);
  const halfGap=1/192;
  for(const ySample of [10/12,20/12]){
   const mSlice=atY(fronts,ySample).filter(t=>t.c[0]>17);
   const stile=mSlice.filter(t=>Math.min(...t.v.map(v=>v[0]))<17+1e-4);
   const door=mSlice.filter(t=>Math.min(...t.v.map(v=>v[0]))>17+1e-3&&Math.max(...t.v.map(v=>v[0]))<20-1e-3);
   assert.ok(stile.length&&door.length,`media+seat stile and door at y=${ySample}`);
   const [st0,st1]=xExtent(stile), [d0]=xExtent(door);
   near(st0,17);near(st1,17+1.5/12);
   near(d0,st1+halfGap);
  }
 }
 // tall ([18, 20]) + laundry ([13, 18]): 1.5 in stile on tall's laundry-facing edge (with both none and cabinet upper).
 for(const upper of ['none','cabinet']){
  const tl=builtInPlan([{type:'tall',width_in:24},{type:'laundry',width_in:60,variant:'side_by_side',upper:{type:upper}}],{style:{door:'slab',face_frame:true}});
  const otl=await build(tl),fronts=builtInLocalTriangles(otl,tl,'doors').filter(t=>t.n[2]>.9&&t.c[2]>14.5/12&&t.c[1]<9-1.5/12-1e-4);
  const edge=fronts.filter(t=>t.c[0]>18&&Math.min(...t.v.map(v=>v[0]))<18+1e-4);
  assert.ok(edge.length,'tall laundry-facing stile with upper '+upper);
  const [e0,e1]=xExtent(edge);near(e0,18);near(e1,18+1.5/12);
  const hiEdge=edge.filter(t=>t.c[1]>5);assert.ok(hiEdge.length);
  const [h0,h1]=xExtent(hiEdge);near(h0,18);near(h1,18+1.5/12);
 }
});
await regression('built-in 75 in shared tall tier gets 4 doors and 1 mullion with face frame, 4 doors and no mullion without',async()=>{
 for(const face_frame of [true,false]){
  const p=builtInPlan([{type:'tall'}],{at:3,fill:true,style:{door:'slab',face_frame}});
  // Clear span [0.25, 6.5] = 6.25 ft = 75 in.
  p.buildings[0].fireplaces=[{id:'fire:0',host:{wall:'south',side:'left'},at:8.5,width_ft:4}];
  const o=await build(p);
  assert.equal(slot(o,'doors')[0].geometry.userData.kitchenDoors,8,'75 in tall has 4 lower + 4 upper doors');
  const midX=3.375;
  const fronts=builtInLocalTriangles(o,p,'doors').filter(t=>t.n[2]>.9&&t.c[1]>3.1&&t.c[1]<9-1.5/12-1e-4);
  const center=fronts.filter(t=>Math.min(...t.v.map(v=>v[0]))<midX&&Math.max(...t.v.map(v=>v[0]))>midX);
  if(face_frame){
   assert.ok(center.length>0,'face-frame 75 in tier has 1 center mullion');
   near(Math.min(...center.flatMap(t=>t.v.map(v=>v[0]))),midX-.75/12);
   near(Math.max(...center.flatMap(t=>t.v.map(v=>v[0]))),midX+.75/12);
   // 2 outer stiles + 1 mullion + 4 doors = 7 distinct x-bands on the upper tier.
   const bands=[];
   for(const t of fronts){
    const lo=Math.min(...t.v.map(v=>v[0])),hi=Math.max(...t.v.map(v=>v[0]));
    if(!bands.some(([a,b])=>Math.abs(a-lo)<1e-3&&Math.abs(b-hi)<1e-3))bands.push([lo,hi]);
   }
   assert.equal(bands.length,7,'2 stiles + 1 mullion + 4 doors on upper tier');
  }else{
   assert.equal(center.length,0,'no mullion when face_frame is off');
   const bands=[];
   for(const t of fronts){
    const lo=Math.min(...t.v.map(v=>v[0])),hi=Math.max(...t.v.map(v=>v[0]));
    if(!bands.some(([a,b])=>Math.abs(a-lo)<1e-3&&Math.abs(b-hi)<1e-3))bands.push([lo,hi]);
   }
   assert.equal(bands.length,4,'4 doors and no stiles/mullion when face_frame is off');
  }
 }
});
await regression('built-in scribe crown meets ceiling with no gap and fixed top agrees with runFit',async()=>{
 // Ceiling-height run with crown: scribe crown ends flush at 9 ft (0 gap), top rail sits directly under it.
 const ceil=builtInPlan([{type:'tall',width_in:24}],{style:{crown:true,face_frame:true}});
 const co=await build(ceil);
 near(volumeBounds(source(co))[1][1],9);
 assert.equal(slot(co,'red').length,0);
 const rail=builtInLocalTriangles(co,ceil,'doors').filter(t=>t.c[1]>9-4.5/12&&t.c[1]<9-3/12+1e-4);
 assert.ok(rail.length,'face-frame rail sits under the 3 in crown');
 // Fixed top at exact ceiling (108 in) with crown: no ceiling overrun, max Y = 9 ft.
 const fixedOk=builtInPlan([{type:'tall',width_in:24}],{top:{height_in:108},style:{crown:true}});
 const fo=await build(fixedOk);
 near(volumeBounds(source(fo))[1][1],9);
 assert.equal(slot(fo,'red').length,0);
 // Fixed top above ceiling (120 in) with crown: top 12 in above 9 ft draws red.
 const fixedOver=builtInPlan([{type:'tall',width_in:24}],{top:{height_in:120},style:{crown:true}});
 const fv=await build(fixedOver);
 assert.ok(slot(fv,'red').length>0,'fixed top above ceiling draws red');
 assert.ok(verts(slot(fv,'red')).every(v=>v[1]>=9-1e-4),'red strictly above ceiling');
 near(volumeBounds(source(fv))[1][1],10);
});
await regression('built-in vaulted ceiling caps top and clips fixed-top overruns to roof',async()=>{
 const p=builtInPlan([{type:'bookcase',width_in:36}],{at:18}),b=p.buildings[0];
 b.rooms[0].flat_ceiling=false;
 b.roof.sections=[{id:'r',kind:'shed',rect:[0,0,32,28],plate:6,pitch:6,low_side:'y0',overhang:0}];
 const expected=runTop(b,b.runs[0]).top_in/12;
 assert.ok(expected<9&&expected>5,'vaulted top is below 9 ft level ceiling: '+expected);
 const o=await build(p);
 near(volumeBounds(source(o))[1][1],expected);
 assert.equal(slot(o,'red').length,0);
 const over=structuredClone(p);over.buildings[0].runs[0].top={height_in:108};
 const ov=await build(over);
 assert.ok(slot(ov,'red').length>0,'fixed top above vaulted roof draws red');
 assert.ok(verts(slot(ov,'red')).every(v=>v[1]>=expected-1e-4),'vaulted red starts at roof limit, not flat ceiling');
});
await regression('built-in window rules: low lower passes under sill, tall over window shows red',async()=>{
 // Window sill 2.5 ft (30 in): seat (18 in) passes with 0 red; tall crosses window and shows red in window span.
 const seatP=builtInPlan([{type:'seat',width_in:48,variant:'drawers',upper:{type:'none'}}],{at:20});
 seatP.buildings[0].openings=[{id:'w',kind:'window',wall:'south',at:18,width:3,sill:2.5,head:7}];
 const so=await build(seatP);
 assert.equal(slot(so,'red').length,0,'seat under 30 in sill passes');
 const tallP=builtInPlan([{type:'tall',width_in:36}],{at:20});
 tallP.buildings[0].openings=[{id:'w',kind:'window',wall:'south',at:18.5,width:2,sill:2.5,head:7}];
 const to=await build(tallP);
 assert.ok(slot(to,'red').length>0,'tall over window shows red');
 const rv=verts(slot(to,'red'));
 assert.ok(rv.every(v=>v[0]>=17.5-1e-4&&v[0]<=19.5+1e-4&&v[1]>=2.5-1e-4&&v[1]<=7+1e-4),'red bounded to window opening');
});
await regression('built-in fill origin uses start_ft, follows moved fireplace, handles under-min and empty span',async()=>{
 // Fill run with mid-span probe at=16 draws across full free span [0.25, 31.75], both left and right sides.
 for(const side of ['left','right']){
  const p=builtInPlan([{type:'bookcase'}],{at:16,fill:true}),b=p.buildings[0];
  b.walls.push({id:'east',level:'L',from:[32,0],to:[32,28],height:9,thickness:.5});
  if(side==='right'){b.walls[0].from=[32,0];b.walls[0].to=[0,0];b.runs[0].host.side='right';b.runs[0].at=16;}
  const o=await build(p),bx=volumeBounds(source(o))[0];
  near(bx[0],.25);near(bx[1],31.75);
  assert.equal(slot(o,'red').length,0);
 }
 // Fill alcove follows fireplace move.
 const fp=builtInPlan([{type:'cabinet',upper:{type:'shelf'}}],{at:4,fill:true});
 fp.buildings[0].fireplaces=[{id:'fire:0',host:{wall:'south',side:'left'},at:10,width_ft:4}];
 const o1=await build(fp);near(volumeBounds(source(o1))[0][0],.25);near(volumeBounds(source(o1))[0][1],8);
 fp.buildings[0].fireplaces[0].at=14;
 const o2=await build(fp);near(volumeBounds(source(o2))[0][0],.25);near(volumeBounds(source(o2))[0][1],12);
 // Fill under minimum draws the whole shared element red.
 const tight=builtInPlan([{type:'bookcase'}],{at:.5,fill:true});
 tight.buildings[0].fireplaces=[{id:'fire:0',host:{wall:'south',side:'left'},at:2.75,width_ft:4}];
 const ot=await build(tight);
 assert.ok(slot(ot,'red').length>0,'under-min fill element draws red');
 assert.equal(source(ot).filter(x=>x.userData.bakePart!=='kitchen-run-red').length,0,'whole under-min element is red');
 // Fill with no free span draws nothing.
 const none=builtInPlan([{type:'bookcase'}],{at:10,fill:true});
 none.buildings[0].fireplaces=[{id:'fire:0',host:{wall:'south',side:'left'},at:10,width_ft:4}];
 const on=await build(none);
 assert.equal(source(on).length,0,'no free span draws nothing');
});
await regression('built-in butt-corner overrun draws red on overlapping arm only',async()=>{
 const p=builtInPlan([{type:'seat',width_in:48,upper:{type:'none'}}],{at:4.25}),b=p.buildings[0];
 // run:0 depth is 18 in (1.5 ft); run:1 starts at corner (27.75) so it overlaps by 1.5 ft.
 b.runs.push({id:'run:1',kind:'built_in',host:{wall:'west',side:'left'},at:27.75,elements:[{type:'cabinet',width_in:36,upper:{type:'none'}}]});
 const o=await build(p);
 assert.equal(slot(o,'red','run:0').length,0,'lower-id butt owner has no red');
 assert.ok(slot(o,'red','run:1').length>0,'butt-corner overrun shows red');
 const rv=verts(slot(o,'red','run:1'));
 assert.ok(rv.every(v=>v[2]<=.25+1.5+1e-4),'red limited to owner depth (18 in)');
 // Starting clear at 1.5 ft from corner clears red.
 b.runs[1].at=27.75-1.5;
 const ok=await build(p);
 assert.equal(slot(ok,'red','run:1').length,0,'clear butt corner has no red');
});
await regression('built-in Low tier flattens fronts, removes pulls and hooks, keeps rail board and drops front reveals',async()=>{
 const p=builtInPlan([{type:'cabinet',width_in:30,upper:{type:'cabinet'}},{type:'hook_rail',width_in:36}],{style:{door:'shaker',hardware:'bar'}});
 const hi=await build(p,'high'),lo=await build(p,'low');
 assert.ok(slot(hi,'hardware').length>0,'High has pulls and hooks');
 assert.equal(slot(lo,'hardware').length,0,'Low removes pulls and hooks');
 assert.ok(tris(slot(hi,'doors'))>tris(slot(lo,'doors')),'Low simplifies shaker doors to flat fronts');
 // Hook rail board stays at Low.
 const loHookBoxes=builtInLocalTriangles(lo,p,'box').filter(t=>t.c[0]<17.5&&t.c[1]>5&&t.c[1]<5.6);
 assert.ok(loHookBoxes.length>0,'hook rail board stays at Low');
 // Low fronts drop the 1/8 in reveal so door edges meet toe/top/stiles cleanly (kitchens and built-ins alike).
 const kPlan=plan([{type:'base',width_in:36,upper:{type:'none'}}],{style:{door:'slab'}});
 const kHi=await build(kPlan,'high'),kLo=await build(kPlan,'low');
 const kHiBounds=volumeBounds(slot(kHi,'doors')),kLoBounds=volumeBounds(slot(kLo,'doors'));
 near(kHiBounds[0][0],17+1/192);near(kHiBounds[0][1],20-1/192);
 near(kLoBounds[0][0],17);near(kLoBounds[0][1],20);
 const biSlab=builtInPlan([{type:'cabinet',width_in:36,upper:{type:'none'}}],{style:{door:'slab',face_frame:false}});
 const biHi=await build(biSlab,'high'),biLo=await build(biSlab,'low');
 const biHiBounds=volumeBounds(slot(biHi,'doors')),biLoBounds=volumeBounds(slot(biLo,'doors'));
 near(biHiBounds[0][0],17+1/192);near(biHiBounds[0][1],20-1/192);
 near(biLoBounds[0][0],17);near(biLoBounds[0][1],20);
});
await regression('ceiling-height built-in adds a carcass top panel closing the top bay without extra draws',async()=>{
 const ceilP=builtInPlan([{type:'cabinet',width_in:36,upper:{type:'shelf'}}],{style:{face_frame:true}});
 const ceilO=await build(ceilP,'high',{editableLevel:'b:L'});
 const ceilBoxes=builtInLocalTriangles(ceilO,ceilP,'box');
 // Ceiling-height shelf upper at 9 ft has a closed carcass top deck at 9 - 2.25/12 ft = 8.8125 ft.
 const topDeck=ceilBoxes.filter(t=>t.n[1]<-.9&&Math.abs(t.c[1]-(9-2.25/12))<1e-4&&t.c[2]>1/12&&t.c[2]<11.25/12);
 assert.ok(topDeck.length>0,'ceiling-height alcove has carcass top panel underside at top - 2.25 in');
 // Crown ceiling-height built-in puts the carcass top panel flush with the top rail under the crown.
 const crownP=builtInPlan([{type:'cabinet',width_in:36,upper:{type:'shelf'}}],{style:{crown:true,face_frame:true}});
 const crownO=await build(crownP,'high',{editableLevel:'b:L'});
 const crownDeck=builtInLocalTriangles(crownO,crownP,'box').filter(t=>t.n[1]<-.9&&Math.abs(t.c[1]-(9-4.5/12))<1e-4);
 assert.ok(crownDeck.length>0,'crowned ceiling-height alcove closes flush under the top rail');
 // Fixed-height built-in does not add the ceiling top panel.
 const fixedP=builtInPlan([{type:'cabinet',width_in:36,upper:{type:'shelf'}}],{top:{height_in:84},style:{face_frame:true}});
 const fixedO=await build(fixedP,'high',{editableLevel:'b:L'});
 const fixedDeck=builtInLocalTriangles(fixedO,fixedP,'box').filter(t=>t.n[1]<-.9&&Math.abs(t.c[1]-(7-2.25/12))<1e-4);
 assert.equal(fixedDeck.length,0,'fixed-height built-in omits ceiling top panel');
});
await regression('built-in Library laundry model fits bay cleanly',async()=>{
 const {mergeGeometries}=await import('three/addons/utils/BufferGeometryUtils.js');
 const p=builtInPlan([{type:'laundry',width_in:60,variant:'side_by_side',model:'invented',upper:{type:'none'}}]),b=p.buildings[0];
 const calls=[],parts=[],finish=new THREE.MeshStandardMaterial(),group=new THREE.Group();
 buildKitchenRuns({THREE,boxGeometry:(...d)=>new THREE.BoxGeometry(...d),bakeMatrix:(g,m)=>g.applyMatrix4(m),
  mergeParts:gs=>mergeGeometries(gs.map(g=>g.index?g.toNonIndexed():g)),
  mesh:(parent,geometry,material,a,s,r,part)=>{const o=new THREE.Mesh(geometry,material);o.userData.bakePart=part;parent.add(o);parts.push(o);return o;},tagPart:o=>o,
  mat:()=>finish,kindMat:()=>finish,kindRef:()=>null,surfaceRef:()=>null,use(){},batch(){},dark:finish,glass:finish,red:()=>finish,whiteAppliance:()=>finish,
  buildApplianceModel:call=>calls.push(call)},{building:b,runs:b.runs,level:b.levels[0],group,tier:'high'});
 assert.equal(calls.length,1);const c=calls[0];near(c.matrix.determinant(),1);
 near(c.depth,30/12);near(c.height,38.5/12);
 assert.equal(parts.filter(o=>o.userData.bakePart==='kitchen-run-appliance').length,0,'Library model replaces procedural washers');
 assert.ok(parts.some(o=>o.userData.bakePart==='kitchen-run-top'),'side_by_side laundry keeps counter top over Library model');
});
await regression('built-ins share per-level kitchen slot batches and only top/back/seat/appliance add draws when used',async()=>{
 const p=kitchen(),b=p.buildings[0];
 // Add a built-in using only cabinet/box/doors/hardware/top/back defaults -> shares existing cabinet & stainless batches (+0 draws).
 b.walls.push({id:'east',level:'L',from:[32,0],to:[32,28],height:9,thickness:.5});
 b.runs.push({id:'run:2',kind:'built_in',host:{wall:'east',side:'left'},at:10,elements:[{type:'cabinet',width_in:36,upper:{type:'shelf'}}]});
 const withCab=await build(p,'high',{editableLevel:'b:L'});
 const countDraws=o=>meshes(o).filter(x=>x.userData.snapRanges?.some(r=>r.kind==='run')||x.userData.kind==='run');
 assert.equal(countDraws(withCab).length,7,'default built-in merges completely into kitchen slot batches');
 // Add a seat -> adds 1 draw for wood seat slot.
 b.runs.push({id:'run:3',kind:'built_in',host:{wall:'east',side:'left'},at:18,elements:[{type:'seat',width_in:48,variant:'cubbies',upper:{type:'lockers'}}]});
 const withSeat=await build(p,'high',{editableLevel:'b:L'});
 assert.equal(countDraws(withSeat).length,8,'seat adds 1 draw when used');
 // Author distinct top and back -> adds 2 draws (top + back).
 b.runs[2].materials={top:{id:'floor',color:'#775533'},back:{id:'interior_wall',color:'#eeeeee'}};
 const withTopBack=await build(p,'high',{editableLevel:'b:L'});
 assert.equal(countDraws(withTopBack).length,10,'distinct top and back add 1 draw each');
});
// Measure the brief's built-in test building (fireplace alcoves + mudroom bench + laundry wall) at High and Low.
{
 const p=plan([],{});
 const b=p.buildings[0];
 const rect18=[[0,0],[18,0],[18,16],[0,16]];
 b.levels[0].outline=rect18;b.rooms[0].polygon=rect18;
 b.walls=[
  {id:'south',level:'L',from:[0,0],to:[18,0],height:9,thickness:.5},
  {id:'east',level:'L',from:[18,0],to:[18,16],height:9,thickness:.5},
  {id:'north',level:'L',from:[18,16],to:[0,16],height:9,thickness:.5},
  {id:'west',level:'L',from:[0,16],to:[0,0],height:9,thickness:.5},
 ];
 b.fireplaces=[{id:'fire:0',host:{wall:'south',side:'left'},at:9,width_ft:6,band_in:4,mantel:{style:'full'}}];
 b.runs=[
  {id:'run:0',kind:'built_in',host:{wall:'south',side:'left'},at:3,fill:true,elements:[{type:'cabinet',variant:'doors',upper:{type:'shelf'}}]},
  {id:'run:1',kind:'built_in',host:{wall:'south',side:'left'},at:15,fill:true,elements:[{type:'cabinet',variant:'doors',upper:{type:'shelf'}}]},
  {id:'run:2',kind:'built_in',host:{wall:'east',side:'left'},at:10,top:{height_in:84},elements:[{type:'seat',width_in:48,variant:'cubbies',upper:{type:'lockers'}}]},
  {id:'run:3',kind:'built_in',host:{wall:'north',side:'left'},at:9,fill:true,style:{crown:true},elements:[{type:'tall'},{type:'laundry',width_in:60,variant:'side_by_side',upper:{type:'cabinet'}},{type:'tall'}]},
 ];
 const {kitchenStats}=await import(file('static/twin/kitchen_cost.js'));
 for(const tier of ['high','low']){
  const o=await build(p,tier,{editableLevel:'b:L'}),bare=structuredClone(p);bare.buildings[0].runs=[];
  const base=await build(bare,tier,{editableLevel:'b:L'});
  for(const r of b.runs)assert.equal(slot(o,'red',r.id).length,0,r.id+' cost fixture has no fit overrun');
  const rows=meshes(o).filter(x=>x.userData.snapRanges?.some(r=>r.kind==='run')||x.userData.kind==='run');
  const added=tris(meshes(o))-tris(meshes(base));
  const stats=kitchenStats(o.root,{tier});
  assert.deepEqual(stats,{triangles:tris(rows),draws:rows.length,tier});
  assert.equal(added,stats.triangles,'built-in cost equals added triangles');
  const textures=new Set(rows.flatMap(x=>Object.values(x.material).filter(v=>v?.isTexture)));
  assert.equal(textures.size,0);assert.ok(rows.every(x=>x.material.isMeshStandardMaterial));
  console.log('BUILT_IN_COST '+JSON.stringify({tier,draws:rows.length,triangles:added,newShaderPrograms:0,newTextureUnits:textures.size}));
 }
}
{
 const p=plan(),stamp=p=>keyInputs({plan:p}).generator;
 assert.ok(stamp(p).includes('+runs-1'));
 assert.ok(!stamp(p).includes('+built-ins-1'));
 for(const state of ['ghost','proposal']){p.buildings[0].runs[0].state=state;assert.ok(!stamp(p).includes('+runs-1'));}
 delete p.buildings[0].runs[0].state;p.buildings[0].runs[0].host.wall='lost';assert.ok(!stamp(p).includes('+runs-1'));
 p.buildings[0].runs=[];assert.ok(!stamp(p).includes('+runs-1'));
 const bi=builtInPlan();
 assert.ok(stamp(bi).includes('+runs-1')&&stamp(bi).includes('+built-ins-1'));
 for(const state of ['ghost','proposal']){bi.buildings[0].runs[0].state=state;assert.ok(!stamp(bi).includes('+built-ins-1'));}
 delete bi.buildings[0].runs[0].state;bi.buildings[0].runs[0].host.wall='lost';assert.ok(!stamp(bi).includes('+built-ins-1'));
 // Settled island alone must not add +runs-1, and adds +islands-1.
 const isl=plan();isl.buildings[0].runs=[{id:'run:0',kind:'island',host:{floor:'room'},at:[6,6],elements:[{type:'base',width_in:36}]}];
 assert.ok(!stamp(isl).includes('+runs-1'),'island does not add +runs-1');
 assert.ok(!stamp(isl).includes('+built-ins-1'),'island does not add +built-ins-1');
 assert.ok(stamp(isl).includes('+islands-1'),'settled island adds +islands-1');
 for(const state of ['ghost','proposal']){isl.buildings[0].runs[0].state=state;assert.ok(!stamp(isl).includes('+islands-1'),state+' island omits +islands-1');}
 delete isl.buildings[0].runs[0].state;isl.buildings[0].runs[0].host.floor='missing';assert.ok(!stamp(isl).includes('+islands-1'),'invalid island omits +islands-1');
 // Settled kitchen run with extension adds +islands-1 (and keeps +runs-1); plain kitchen run omits +islands-1.
 const extP=plan();assert.ok(!stamp(extP).includes('+islands-1'),'plain kitchen run omits +islands-1');
 extP.buildings[0].runs[0].extension={end:'end',length_in:36};
 assert.ok(stamp(extP).includes('+runs-1')&&stamp(extP).includes('+islands-1'),'settled extension adds +islands-1');
 for(const state of ['ghost','proposal']){extP.buildings[0].runs[0].state=state;assert.ok(!stamp(extP).includes('+islands-1'),state+' extension omits +islands-1');}
 delete extP.buildings[0].runs[0].state;extP.buildings[0].runs[0].host.wall='lost';assert.ok(!stamp(extP).includes('+islands-1'),'invalid extension omits +islands-1');
}
function islandRoom(runs,extra={}){
 const outline=[[0,0],[20,0],[20,16],[0,16]];
 return {units:'ft',site:{terraces:[]},materials:{},buildings:[{id:'b',position:[0,0],base:0,materials:{},
  levels:[{id:'L',elevation:0,ceiling:9,outline}],rooms:[{id:'room',level:'L',polygon:outline,...(extra.room||{})}],
  walls:[{id:'south',level:'L',from:[0,0],to:[20,0],height:9,thickness:.5},
   {id:'east',level:'L',from:[20,0],to:[20,16],height:9,thickness:.5},
   {id:'north',level:'L',from:[20,16],to:[0,16],height:9,thickness:.5},
   {id:'west',level:'L',from:[0,16],to:[0,0],height:9,thickness:.5}],
  openings:[],items:[],fixtures:[],stairs:[],runs,roof:{sections:[]}}]};
}
function islandLocalTriangles(o,p,s,id='run:0'){
 const b=p.buildings[0],r=b.runs.find(r=>r.id===id),f=islandFrame(b,r);
 const [loX,loZ]=f.counter.lo,[hiX,hiZ]=f.counter.hi,cx=(loX+hiX)/2,cz=(-(25.5-24)/12+hiZ)/2;
 const ox=f.centre[0]-cx*f.along[0]-cz*f.inward[0],oy=f.centre[1]-cx*f.along[1]-cz*f.inward[1];
 return slot(o,s,id).flatMap(row=>{
  const g=row.geometry.index?row.geometry.toNonIndexed():row.geometry;if(!g.attributes.normal)g.computeVertexNormals();const a=g.attributes,out=[];
  for(let i=0;i<a.position.count;i+=3){
   const v=[0,1,2].map(j=>{const dx=a.position.getX(i+j)-ox,dy=-a.position.getZ(i+j)-oy;
    return [dx*f.along[0]+dy*f.along[1],a.position.getY(i+j)-f.floor,dx*f.inward[0]+dy*f.inward[1]];});
   const n=[a.normal.getX(i),a.normal.getY(i),-a.normal.getZ(i)];
   out.push({v,n:[n[0]*f.along[0]+n[2]*f.along[1],n[1],n[0]*f.inward[0]+n[2]*f.inward[1]],c:[0,1,2].map(k=>v.reduce((sum,pt)=>sum+pt[k]/3,0))});
  }if(g!==row.geometry)g.dispose();return out;
 });
}
await regression('island rotation 0, 90 and 37 match islandFrame within 1e-6 and honour floor offset',async()=>{
 for(const rot of [0,90,37]){
  const p=islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[10,8],rotation:rot,
    ends:{left:'none',right:'legs'},
   elements:[{type:'base',width_in:36},{type:'base',width_in:24,variant:'drawers'}]}],{room:{floor_offset_ft:0.5}});
  const b=p.buildings[0],f=islandFrame(b,b.runs[0]),o=await build(p);
  assert.ok(source(o).length,'island drawn at rot '+rot);
  assert.equal(slot(o,'backsplash').length,0,'island has no backsplash');
  assert.equal(o.pickObjects.get('b:run:0').userData.kind,'run');
  assert.equal(o.pickObjects.get('b:run:0').userData.parentPieceId,'room');
  const cb=volumeBounds(slot(o,'counter'));
  const fpX=f.footprint.map(pt=>pt[0]),fpY=f.footprint.map(pt=>pt[1]);
  assert.ok(Math.abs(cb[0][0]-Math.min(...fpX))<1e-6,`rot ${rot} minX`);
  assert.ok(Math.abs(cb[0][1]-Math.max(...fpX))<1e-6,`rot ${rot} maxX`);
  assert.ok(Math.abs(cb[2][0]-Math.min(...fpY))<1e-6,`rot ${rot} minY`);
  assert.ok(Math.abs(cb[2][1]-Math.max(...fpY))<1e-6,`rot ${rot} maxY`);
  assert.ok(Math.abs(cb[1][0]-(f.floor+34.5/12))<1e-6,`rot ${rot} counter underside`);
  assert.ok(Math.abs(cb[1][1]-(f.floor+3))<1e-6,`rot ${rot} counter top`);
  assert.ok(Math.abs(volumeBounds(source(o))[1][0]-f.floor)<1e-6,`rot ${rot} floor offset`);
 }
});
await regression('island faces both has independent even back doors; one-sided has back panel',async()=>{
 const one=islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[10,8],faces:'front',
  elements:[{type:'base',width_in:36}]}]);
 const oOne=await build(one);
 const backOne=islandLocalTriangles(oOne,one,'doors').filter(t=>t.n[2]>.9&&t.c[2]>2-1e-4);
 assert.ok(backOne.length>0,'one-sided island has finished back panel in doors slot');
 near(Math.min(...backOne.flatMap(t=>t.v.map(v=>v[1]))),0);
 near(Math.max(...backOne.flatMap(t=>t.v.map(v=>v[1]))),34.5/12);
 const both=islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[10,8],faces:'both',seating:{side:'none'},
  elements:[{type:'base',width_in:36},{type:'dishwasher',width_in:24},{type:'range',width_in:30}]}]);
 const oBoth=await build(both);
 const fBoth=islandFrame(both.buildings[0],both.buildings[0].runs[0]);
 const boxB=islandLocalTriangles(oBoth,both,'box').flatMap(t=>t.v);
 near(Math.max(...boxB.map(v=>v[2])),4-0.75/12);
 const backDoors=islandLocalTriangles(oBoth,both,'doors').filter(t=>t.n[2]>.9&&t.c[2]>4-1e-3);
 const backBase=backDoors.filter(t=>t.c[0]<3),backApp=backDoors.filter(t=>t.c[0]>3);
 assert.ok(backBase.length>0&&backApp.length>0,'back doors span the whole island');
 // The independent equal back bays have pulls behind every front column.
 const backHw=islandLocalTriangles(oBoth,both,'hardware').filter(t=>t.c[2]>4);
 assert.ok(backHw.some(t=>t.c[0]<3),'back base doors have pulls');
 assert.ok(backHw.some(t=>t.c[0]>3),'independent back doors behind dishwasher and range have pulls');
 // Range on island draws without hood or uppers (nothing above range backguard 40 in = 3.3333 ft).
 assert.ok(volumeBounds(source(oBoth))[1][1]<=40/12+1e-4,'no uppers or hood on island');
 assert.equal(slot(oBoth,'backsplash').length,0);
 assert.ok(Math.abs(volumeBounds(slot(oBoth,'counter'))[2][1]-Math.max(...fBoth.footprint.map(pt=>pt[1])))<1e-6);
});
await regression('island ends panel, waterfall, legs and none draw accurately including seating-side legs',async()=>{
 // Panel left, none right
 {
  const p=islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[10,8],seating:{side:'none'},ends:{left:'panel',right:'none'},
   elements:[{type:'base',width_in:36}]}]);
  const o=await build(p),dt=islandLocalTriangles(o,p,'doors'),bt=islandLocalTriangles(o,p,'box');
  const leftPanel=dt.filter(t=>t.c[0]<0);assert.ok(leftPanel.length>0,'panel left draws in doors slot');
  near(Math.min(...leftPanel.flatMap(t=>t.v.map(v=>v[1]))),0);
  near(Math.max(...leftPanel.flatMap(t=>t.v.map(v=>v[1]))),34.5/12);
  assert.equal(dt.filter(t=>t.c[0]>3+1e-4).length,0,'none right adds no door panel');
  assert.equal(bt.filter(t=>t.c[0]>3+1e-4).length,0,'none right adds no legs');
 }
 // Waterfall left, legs right (with seating back 12 in)
 {
  const p=islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[10,8],seating:{side:'back',overhang_in:12},ends:{left:'waterfall',right:'legs'},
   elements:[{type:'base',width_in:48}]}]);
  const o=await build(p),f=islandFrame(p.buildings[0],p.buildings[0].runs[0]);
  const wf=islandLocalTriangles(o,p,'counter').filter(t=>t.c[1]<34.5/12-1e-4);
  assert.ok(wf.length>0,'waterfall slab draws in counter slot below counter top');
  near(Math.min(...wf.flatMap(t=>t.v.map(v=>v[1]))),0);
  near(Math.max(...wf.flatMap(t=>t.v.map(v=>v[1]))),34.5/12);
  near(Math.min(...wf.flatMap(t=>t.v.map(v=>v[0]))),f.counter.lo[0]);
  near(Math.max(...wf.flatMap(t=>t.v.map(v=>v[0]))),f.counter.lo[0]+1.5/12);
  near(Math.min(...wf.flatMap(t=>t.v.map(v=>v[2]))),f.counter.lo[1]);
  near(Math.max(...wf.flatMap(t=>t.v.map(v=>v[2]))),f.counter.hi[1]);
  // Legs right: two 3.5 in square legs in box slot under right end corners + 4 in apron between them.
  const rightLegs=islandLocalTriangles(o,p,'box').filter(t=>t.c[0]>4);
  assert.ok(rightLegs.length>0,'legs right draw in box slot');
  near(Math.min(...rightLegs.flatMap(t=>t.v.map(v=>v[1]))),0);
   near(Math.max(...rightLegs.flatMap(t=>t.v.map(v=>v[0]))),4+3.5/12);
   near(Math.min(...rightLegs.flatMap(t=>t.v.map(v=>v[2]))),f.counter.lo[1]+1.5/12);
   near(Math.max(...rightLegs.flatMap(t=>t.v.map(v=>v[2]))),f.counter.hi[1]-1.5/12);
  // Apron between legs is 4 in tall right under counter underside.
   const midApron=rightLegs.filter(t=>t.c[1]>2.5&&t.v.some(v=>v[2]<1)&&t.v.some(v=>v[2]>1));
  assert.ok(midApron.length>0,'apron spans between legs');
  near(Math.min(...midApron.flatMap(t=>t.v.map(v=>v[1]))),30.5/12);
  near(Math.max(...midApron.flatMap(t=>t.v.map(v=>v[1]))),34.5/12);
 }
 // Seating left 18 in with legs left: legs stand at overhang's outer corners (x in [-1.5, -1.5+3.5/12]).
 {
  const p=islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[10,8],seating:{side:'left',overhang_in:18},ends:{left:'legs',right:'none'},
   elements:[{type:'base',width_in:48}]}]);
  const o=await build(p),f=islandFrame(p.buildings[0],p.buildings[0].runs[0]);
  const outerLegs=islandLocalTriangles(o,p,'box').filter(t=>t.c[0]<-1&&t.c[1]<1);
  assert.ok(outerLegs.length>0,'seating-side legs stand at overhang outer corners');
  near(Math.min(...outerLegs.flatMap(t=>t.v.map(v=>v[0]))),f.counter.lo[0]);
  near(Math.max(...outerLegs.flatMap(t=>t.v.map(v=>v[0]))),f.counter.lo[0]+3.5/12);
  near(Math.min(...outerLegs.flatMap(t=>t.v.map(v=>v[2]))),f.counter.lo[1]);
  near(Math.max(...outerLegs.flatMap(t=>t.v.map(v=>v[2]))),f.counter.hi[1]);
 }
});
await regression('island legs and aprons never intersect cabinet, door, drawer or back-panel part bounds',async()=>{
 // These slots contain box primitives, each emitted as twelve consecutive triangles.
 const bounds=ts=>[0,1,2].map(k=>[Math.min(...ts.flatMap(t=>t.v.map(v=>v[k]))),Math.max(...ts.flatMap(t=>t.v.map(v=>v[k])))]);
 const parts=ts=>{assert.equal(ts.length%12,0);return Array.from({length:ts.length/12},(_,i)=>bounds(ts.slice(i*12,i*12+12)));};
 const intersects=(a,b)=>a.every(([lo,hi],k)=>Math.min(hi,b[k][1])-Math.max(lo,b[k][0])>1e-4);
 for(const tier of ['high','low'])for(const faces of ['front','both'])for(const ends of [
  {left:'none',right:'legs'},{left:'legs',right:'none'},{left:'legs',right:'legs'},
 ])for(const demo of [false,true]){
  const p=islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[10,8],faces,ends,
   seating:{side:faces==='both'?'none':'back',overhang_in:12},elements:demo?
    [{type:'sink',width_in:36},{type:'dishwasher',width_in:24},{type:'base',width_in:18,variant:'drawers'}]:
    [{type:'base',width_in:36,variant:'drawers'}]}]);
  const bare=structuredClone(p);bare.buildings[0].runs[0].ends={left:'none',right:'none'};
  const o=await build(p,tier),oBare=await build(bare,tier);
  const cabinet=['box','doors'].flatMap(s=>parts(islandLocalTriangles(oBare,bare,s)));
  const boxes=parts(islandLocalTriangles(o,p,'box'));
  const legs=boxes.filter(b=>Math.abs(b[0][1]-b[0][0]-3.5/12)<1e-4&&
   Math.abs(b[2][1]-b[2][0]-3.5/12)<1e-4&&Math.abs(b[1][0])<1e-4&&Math.abs(b[1][1]-34.5/12)<1e-4);
  const aprons=boxes.filter(b=>Math.abs(b[0][1]-b[0][0]-1.5/12)<1e-4&&Math.abs(b[1][1]-b[1][0]-4/12)<1e-4);
  const endCount=Object.values(ends).filter(e=>e==='legs').length;
  assert.equal(legs.length,endCount*2);
  assert.equal(aprons.length,endCount);
  const bw=p.buildings[0].runs[0].elements.reduce((n,e)=>n+(e.width_in+(['dishwasher'].includes(e.type)?1.5:0))/12,0),bd=faces==='both'?4:2,
   back=faces==='front'?bd+12/12-1.5/12:bd,leg=3.5/12,apronT=1.5/12;
  const expected=[],expectedAprons=[];
  for(const side of ['left','right'])if(ends[side]==='legs'){
   for(const z of [0,back-leg])expected.push([side==='left'?[-leg,0]:[bw,bw+leg],[0,34.5/12],[z,z+leg]]);
   expectedAprons.push([side==='left'?[-leg,-leg+apronT]:[bw+leg-apronT,bw+leg],[30.5/12,34.5/12],[leg,back-leg]]);
  }
  for(let i=0;i<legs.length;i++)for(let k=0;k<3;k++)for(let j=0;j<2;j++)near(legs[i][k][j],expected[i][k][j]);
  for(let i=0;i<aprons.length;i++)for(let k=0;k<3;k++)for(let j=0;j<2;j++)near(aprons[i][k][j],expectedAprons[i][k][j]);
  for(const endPart of [...legs,...aprons])for(const part of cabinet)assert.ok(!intersects(endPart,part),JSON.stringify({tier,faces,ends,demo,endPart,part}));
 }
});
await regression('island seating back 12 in and left 18 in match counter overhang from slot bbox, and sink cut-out is clear',async()=>{
 for(const [seating,axis,expLo,expHi] of [
  [{side:'back',overhang_in:12},2,1.5/12,12/12],
  [{side:'left',overhang_in:18},0,18/12,1.5/12],
 ]){
  const p=islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[10,8],seating,ends:{left:'none',right:'none'},
   elements:[{type:'sink',width_in:36},{type:'cooktop',width_in:36}]}]);
  const o=await build(p),cb=volumeBounds(slot(o,'counter')),bb=volumeBounds(slot(o,'box')),fb=volumeBounds([...slot(o,'box'),...slot(o,'doors')]);
  near((axis===2?fb[axis][0]:bb[axis][0])-cb[axis][0],expLo);
  near(cb[axis][1]-bb[axis][1],expHi);
  // Sink cut-out is clear inside [0.25, 2.75] x [0.25, 1.75] in island local coords.
  const cTris=islandLocalTriangles(o,p,'counter');
  assert.ok(!cTris.some(t=>t.c[0]>.3&&t.c[0]<2.7&&t.c[2]>.3&&t.c[2]<1.7),'sink cut-out clear in island counter');
  assert.ok(slot(o,'sink').length>0,'island sink basin drawn');
  assert.ok(slot(o,'dark').length>0,'island cooktop drawn');
  assert.ok(slot(o,'hardware').length>0,'island faucet & pulls drawn at High');
 }
});
await regression('island visibility, lock and selection work with pick kind run',async()=>{
 const {createPieceVisibility}=await import(file('static/twin/twin_visibility.js'));
 const {createVisibility,postParentId,existingPostIds}=await import(file('static/twin/editor/visibility.js'));
 const {createRoomSelection}=await import(file('static/twin/editor/selection.js'));
 const p=islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[10,8],elements:[{type:'base',width_in:36}]}]);
 const o=await build(p),b=p.buildings[0];
 assert.equal(postParentId(b,'run:0'),'room');
 assert.ok(existingPostIds(p).includes('run:0'));
 const v=createVisibility({storage:null}),pick=o.pickObjects.get('b:run:0').userData;
 assert.equal(pick.kind,'run');assert.equal(pick.parentPieceId,'room');
 v.lock('room');assert.equal(v.isPickable(pick),false);v.unlock('room');assert.equal(v.isPickable(pick),true);
 v.lock('run:0');assert.equal(v.isPickable(pick),false);v.unlock('run:0');assert.equal(v.isPickable(pick),true);
 const rows=meshes(o).filter(x=>x.userData.snapRanges?.some(r=>r.kind==='run'));
 const before=rows.map(x=>Array.from(x.geometry.attributes.position.array)),mask=createPieceVisibility();
 mask.set(['run:0'],[]);mask.apply(o.root);
 assert.ok(rows.some((x,i)=>JSON.stringify(Array.from(x.geometry.attributes.position.array))!==JSON.stringify(before[i])),'island hidden in shared batch');
 mask.restore();rows.forEach((x,i)=>assert.deepEqual(Array.from(x.geometry.attributes.position.array),before[i]));
 const selection=createRoomSelection({view:{setSelection(){}},getPlan:()=>p,getModel:()=>p});
 selection.select({kind:'run',id:'run:0',building:'b',level:'L'});assert.equal(selection.current().kind,'run');
 selection.select(null);assert.equal(selection.current().id,'room');
 selection.focusRoom('room','b');
 selection.select({kind:'run',id:'run:0',building:'b',level:'L'});assert.equal(selection.current().id,'run:0');
});
await regression('kitchen run extension end 36 in draws counter, two 3.5 in legs and 4 in apron, stops backsplash, preserves elements',async()=>{
 const slotKeys=(o,s,filter=null)=>{
  const out=[];
  for(const row of slot(o,s,'run:0')){
   const g=row.geometry.index?row.geometry.toNonIndexed():row.geometry,v=verts([{geometry:g}]);
   for(let i=0;i<v.length;i+=3){const t=v.slice(i,i+3);if(filter&&!filter(t))continue;out.push(t.map(p=>p.map(n=>n.toFixed(4)).join(',')).sort().join(';'));}
   if(g!==row.geometry)g.dispose();
  }return out.sort();
 };
 for(const side of ['left','right']){
  const els=[{type:'base',width_in:36},{type:'sink',width_in:36}];
  const base=plan(els,{at:side==='left'?20:12});
  if(side==='right'){const w=base.buildings[0].walls[0];[w.from,w.to]=[w.to,w.from];base.buildings[0].runs[0].host.side='right';}
  const withExt=structuredClone(base);withExt.buildings[0].runs[0].extension={end:'end',length_in:36};
  const oBase=await build(base),oExt=await build(withExt);
  const fExt=runFrame(withExt.buildings[0],withExt.buildings[0].runs[0]);
  assert.equal(slot(oExt,'red').length,0,side+' fitting extension has no red');
  // Counter reaches extension's far end.
  const cTris=localTriangles(oExt,withExt,'counter');
  near(Math.min(...cTris.flatMap(t=>t.v.map(v=>v[0]))),fExt.left_ft);
  near(Math.max(...cTris.flatMap(t=>t.v.map(v=>v[0]))),fExt.right_ft);
  // Backsplash stops at the last element.
  const bsTris=localTriangles(oExt,withExt,'backsplash');
  const eLo=Math.min(...fExt.elements.map(e=>e.lo_ft)),eHi=Math.max(...fExt.elements.map(e=>e.hi_ft));
  near(Math.min(...bsTris.flatMap(t=>t.v.map(v=>v[0]))),eLo);
  near(Math.max(...bsTris.flatMap(t=>t.v.map(v=>v[0]))),eHi);
  // Extension legs and 4 in apron sit under extension in box slot, nothing stands below apron except the two 3.5 in outer legs.
  const extBoxes=localTriangles(oExt,withExt,'box').filter(t=>t.c[0]>fExt.extension.lo_ft+1e-4&&t.c[0]<fExt.extension.hi_ft-1e-4);
  assert.ok(extBoxes.length>0,side+' extension legs and apron in box slot');
  const farX=side==='left'?fExt.extension.lo_ft:fExt.extension.hi_ft;
  const legTris=extBoxes.filter(t=>t.c[1]<1);
  assert.ok(legTris.length>0,side+' two legs reach floor');
  near(Math.min(...legTris.flatMap(t=>t.v.map(v=>v[1]))),0);
  near(Math.max(...legTris.flatMap(t=>t.v.map(v=>v[0])))-Math.min(...legTris.flatMap(t=>t.v.map(v=>v[0]))),3.5/12);
  const backLeg=legTris.filter(t=>t.c[2]<1),frontLeg=legTris.filter(t=>t.c[2]>1);
  assert.ok(backLeg.length>0&&frontLeg.length>0,side+' both back and front legs present');
  near(Math.max(...backLeg.flatMap(t=>t.v.map(v=>v[2])))-Math.min(...backLeg.flatMap(t=>t.v.map(v=>v[2]))),3.5/12);
  near(Math.max(...frontLeg.flatMap(t=>t.v.map(v=>v[2])))-Math.min(...frontLeg.flatMap(t=>t.v.map(v=>v[2]))),3.5/12);
  const midX=(fExt.extension.lo_ft+fExt.extension.hi_ft)/2;
  const apronMid=extBoxes.filter(t=>t.c[1]>2.5&&t.v.some(v=>v[0]<midX)&&t.v.some(v=>v[0]>midX));
  assert.ok(apronMid.length>0,side+' front apron present');
  near(Math.min(...apronMid.flatMap(t=>t.v.map(v=>v[1]))),30.5/12);
  near(Math.max(...apronMid.flatMap(t=>t.v.map(v=>v[1]))),34.5/12);
  assert.equal(extBoxes.filter(t=>Math.abs(t.c[0]-farX)>4/12&&t.c[1]<30/12).length,0,side+' open underside under extension');
  // Element slots are unchanged from the run without the extension.
  for(const s of ['doors','backsplash','hardware','appliance','sink','dark']){
   assert.deepEqual(slotKeys(oExt,s),slotKeys(oBase,s),`${side} ${s} unchanged by end extension`);
  }
  const fBase=runFrame(base.buildings[0],base.buildings[0].runs[0]);
  const xs=fBase.elements.flatMap(e=>[fBase.face[0]+(e.lo_ft-fBase.start_ft)*fBase.along[0],fBase.face[0]+(e.hi_ft-fBase.start_ft)*fBase.along[0]]);
  const loX=Math.min(...xs),hiX=Math.max(...xs);
  const inElemSpan=t=>{const cx=(t[0][0]+t[1][0]+t[2][0])/3;return cx>=loX-1e-4&&cx<=hiX+1e-4;};
  assert.deepEqual(slotKeys(oExt,'box',inElemSpan),slotKeys(oBase,'box',inElemSpan),`${side} box element bodies unchanged by end extension`);
 }
});
await regression('red overruns on room/overlap islands and extensions; walkway island is not red',async()=>{
 // Room overrun island draws red.
 const pRoom=islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[1,8],elements:[{type:'base',width_in:48}]}]);
 assert.ok(slot(await build(pRoom),'red').length>0,'room overrun island draws red');
 // Overlap island draws red.
 const pOv=islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[10,8],elements:[{type:'base',width_in:48}]},
  {id:'run:1',kind:'island',host:{floor:'room'},at:[12,8],elements:[{type:'base',width_in:48}]}]);
 assert.ok(slot(await build(pOv),'red','run:0').length>0,'overlapping island draws red');
 // Walkway issue island does NOT draw red.
 const pWalk=islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[10,3.8125],elements:[{type:'base',width_in:48}]}]);
 assert.equal(slot(await build(pWalk),'red').length,0,'walkway-only island does not draw red');
 // Extension wall_end overrun draws red only on the overrunning portion.
 const pExt=plan([{type:'base',width_in:36}],{at:5,extension:{end:'end',length_in:36}});
 const oExt=await build(pExt),fExt=runFrame(pExt.buildings[0],pExt.buildings[0].runs[0]);
 assert.ok(slot(oExt,'red').length>0,'extension wall_end draws red');
 assert.ok(verts(slot(oExt,'red')).every(v=>v[0]<=fExt.line.start+1e-4),'only past wall end is red');
});
await regression('island Low tier matches kitchen reductions (no hardware, flat fronts, no reveals)',async()=>{
 const p=islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[10,8],
  elements:[{type:'sink',width_in:36},{type:'base',width_in:36}],style:{door:'shaker',hardware:'bar'}}]);
 const hi=await build(p,'high'),lo=await build(p,'low');
 assert.ok(slot(hi,'hardware').length>0,'High island has pulls and faucet');
 assert.equal(slot(lo,'hardware').length,0,'Low island omits hardware');
 assert.ok(tris(slot(hi,'doors'))>tris(slot(lo,'doors')),'Low island flattens shaker fronts');
 // Slab door reveals drop at Low.
 const pSlab=islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[10,8],ends:{left:'none',right:'none'},
  elements:[{type:'base',width_in:36}],style:{door:'slab'}}]);
 const sHi=await build(pSlab,'high'),sLo=await build(pSlab,'low');
 const frontHi=islandLocalTriangles(sHi,pSlab,'doors').filter(t=>t.n[2]<-.9&&t.c[2]<1);
 const frontLo=islandLocalTriangles(sLo,pSlab,'doors').filter(t=>t.n[2]<-.9&&t.c[2]<1);
 near(Math.min(...frontHi.flatMap(t=>t.v.map(v=>v[0]))),1/192);
 near(Math.min(...frontLo.flatMap(t=>t.v.map(v=>v[0]))),0);
});
await regression('ceiling-height built-ins stay below the drawn flat bevel and vaulted ceiling',async()=>{
 for(const [vaulted,supported] of [[false,false],[false,true],[true,false]]){
  const p=builtInPlan([{type:'bookcase',width_in:36}],{at:18}),b=p.buildings[0];
  b.levels[0].ceiling=10;b.rooms[0].flat_ceiling=!vaulted;b.rooms[0].ceiling_material='ceiling';b.walls.forEach(w=>w.height=10);
  b.roof.sections=[{id:'r',kind:'gable',ridge:'x',rect:[0,0,32,28],plate:10,pitch:6,overhang:0,
   // Vertical underside stays above the storey cut; perpendicular underside
   // bevels below 10 ft, so this supported slab survives the generator's cuts.
   ...(supported?{plate:10.6,pitch:24,support:{kind:'post',count:0},thickness_ft:.5}:{})}];
  const o=await build(p),f=runFrame(b,b.runs[0]);
  const top=volumeBounds(source(o))[1][1];
  // Clip the actual emitted ceiling triangles to the run footprint, sampling their
  // vertices and edge intersections so a triangle spanning the whole run counts.
  const depth=runDepth(b.runs[0])/12;
  const corners=[[f.left_ft,0],[f.right_ft,0],[f.right_ft,depth],[f.left_ft,depth]].map(([at,d])=>
   f.face.map((v,j)=>v+f.along[j]*(at-f.start_ft)+f.inward[j]*d));
  const lo=[0,1].map(k=>Math.min(...corners.map(p=>p[k]))),hi=[0,1].map(k=>Math.max(...corners.map(p=>p[k])));
  const ceiling=source(o,'room').filter(x=>x.userData.part==='ceiling');
  assert.ok(ceiling.length,'generated room ceiling exists '+JSON.stringify({vaulted,supported}));
  const samples=[];
  for(const row of ceiling){
   const g=row.geometry.index?row.geometry.toNonIndexed():row.geometry,v=verts([{geometry:g}]);
   for(let i=0;i<v.length;i+=3){
    let poly=v.slice(i,i+3);
    for(const [axis,edge,sign] of [[0,lo[0],1],[0,hi[0],-1],[2,lo[1],1],[2,hi[1],-1]]){
     const clipped=[];poly.forEach((a,j)=>{const c=poly[(j+1)%poly.length],da=sign*(a[axis]-edge),dc=sign*(c[axis]-edge);
      if(da>=-1e-6)clipped.push(a);if((da<0)!==(dc<0))clipped.push(a.map((v,k)=>v+(c[k]-v)*da/(da-dc)));});poly=clipped;
    }
    samples.push(...poly.map(p=>p[1]));
   }
   if(g!==row.geometry)g.dispose();
  }
  assert.ok(samples.length,'drawn ceiling covers run footprint');
  const lowest=Math.min(...samples);
  assert.ok(top<=lowest+1e-3,JSON.stringify({vaulted,supported,top,lowest}));
  assert.ok(top>lowest-.03,'top still reaches the drawn ceiling');
 }
});
await regression('flat-ceiling bearing stays flat and Low bare fridge keeps door split line',async()=>{
 // A 6:12 roof bearing at the 10 ft ceiling never lowers the room ceiling.
 const p=builtInPlan([{type:'bookcase',width_in:36}],{at:18}),b=p.buildings[0];
 b.levels[0].ceiling=10;b.walls.forEach(w=>w.height=10);
 b.roof.sections=[{id:'r',kind:'gable',ridge:'x',rect:[0,0,32,28],plate:10,pitch:6,overhang:0}];
 const expected=runTop(b,b.runs[0]).top_in/12;
 near(expected,10);
 const o=await build(p);
 near(volumeBounds(source(o))[1][1],expected);
 assert.equal(slot(o,'red').length,0);
 const fixedOver=structuredClone(p);fixedOver.buildings[0].runs[0].top={height_in:120};
 const ov=await build(fixedOver);
 assert.equal(slot(ov,'red').length,0,'120 in fixed top fits the flat ceiling');
 // Low bare fridge keeps its vertical French-door split line (gap = 1/8 in = 1/96 ft).
 const fp=plan([{type:'fridge',variant:'bare',width_in:36,upper:{type:'none'}}]);
 const fHi=await build(fp,'high'),fLo=await build(fp,'low');
 const splitGap=o=>{
  const doors=localTriangles(o,fp,'appliance').filter(t=>t.n[2]>.9&&t.c[1]>22/12+1e-3&&t.c[2]>29.5/12);
  const leftMax=Math.max(...doors.filter(t=>t.c[0]<18.5).flatMap(t=>t.v.map(v=>v[0])));
  const rightMin=Math.min(...doors.filter(t=>t.c[0]>18.5).flatMap(t=>t.v.map(v=>v[0])));
  return rightMin-leftMax;
 };
 near(splitGap(fHi),1/96);
 near(splitGap(fLo),1/96);
});
await regression('Task47 storage-end fingerprints; unrelated island fixture pins unchanged',async()=>{
 const {mergeGeometries}=await import('three/addons/utils/BufferGeometryUtils.js');
 const pins={
  "cabinet_end_high":{"kitchen-run-box":"73c03ad6b91bc2c5","kitchen-run-doors":"0c889cac3c35f978","kitchen-run-hardware":"c96b85651332ef9e","kitchen-run-sink":"18129886cec345df","kitchen-run-appliance":"c6450ba73dfbf76f","kitchen-run-counter":"64201ce1bca2ea5f"},
  "shelves_end_high":{"kitchen-run-box":"c512d0f5f5c09dc6","kitchen-run-doors":"af7ff8d2a225280b","kitchen-run-hardware":"0cdc3a55b99b98ee","kitchen-run-sink":"18129886cec345df","kitchen-run-appliance":"c6450ba73dfbf76f","kitchen-run-counter":"64201ce1bca2ea5f"},
  "cabinet_end_low":{"kitchen-run-box":"73c03ad6b91bc2c5","kitchen-run-doors":"12a5745db5ba7e53","kitchen-run-sink":"18129886cec345df","kitchen-run-appliance":"c6450ba73dfbf76f","kitchen-run-counter":"64201ce1bca2ea5f"},
  "shelves_end_low":{"kitchen-run-box":"c512d0f5f5c09dc6","kitchen-run-doors":"d00e87b6ff37f234","kitchen-run-sink":"18129886cec345df","kitchen-run-appliance":"c6450ba73dfbf76f","kitchen-run-counter":"64201ce1bca2ea5f"},
  "panel_high":{"kitchen-run-box":"98ed6479a8371bea","kitchen-run-doors":"92cb7b7ac543d038","kitchen-run-hardware":"5a6b5297ed074fa5","kitchen-run-sink":"b3cf1bf5b6e5afc9","kitchen-run-appliance":"06af3af6bf1059fe","kitchen-run-counter":"bb7f6a7b8f123183"},
  "waterfall_high":{"kitchen-run-box":"98ed6479a8371bea","kitchen-run-doors":"d802a808bbac874c","kitchen-run-hardware":"5a6b5297ed074fa5","kitchen-run-sink":"b3cf1bf5b6e5afc9","kitchen-run-appliance":"06af3af6bf1059fe","kitchen-run-counter":"1e58056c88c0b9d6"},
  "legs_no_seating_high":{"kitchen-run-box":"3e962f36c5bafbe5","kitchen-run-doors":"d802a808bbac874c","kitchen-run-hardware":"5a6b5297ed074fa5","kitchen-run-sink":"b3cf1bf5b6e5afc9","kitchen-run-appliance":"06af3af6bf1059fe","kitchen-run-counter":"ece8194cc3896dd5"},
  "legs_left_seating_high":{"kitchen-run-box":"eb55cb05080f67d8","kitchen-run-doors":"6ae2ce5a524a0974","kitchen-run-hardware":"66cc0f439e473a61","kitchen-run-sink":"d8189103aeb4cad9","kitchen-run-appliance":"97ee2998f2b499b0","kitchen-run-counter":"247896b8d77c5722"},
  "legs_with_back_seating_high":{"kitchen-run-box":"897b0a8dd68da210","kitchen-run-doors":"0689fa4968ca1ca7","kitchen-run-hardware":"7a3796db516ac2e2","kitchen-run-sink":"ff54f39f937dd55a","kitchen-run-appliance":"3d150f937b981e79","kitchen-run-counter":"b1503ab7c8c61846"},
  "panel_low":{"kitchen-run-box":"98ed6479a8371bea","kitchen-run-doors":"fd831cd559868eba","kitchen-run-sink":"b3cf1bf5b6e5afc9","kitchen-run-appliance":"06af3af6bf1059fe","kitchen-run-counter":"bb7f6a7b8f123183"},
  "waterfall_low":{"kitchen-run-box":"98ed6479a8371bea","kitchen-run-doors":"12ab29ba4c601b0e","kitchen-run-sink":"b3cf1bf5b6e5afc9","kitchen-run-appliance":"06af3af6bf1059fe","kitchen-run-counter":"1e58056c88c0b9d6"},
  "legs_no_seating_low":{"kitchen-run-box":"3e962f36c5bafbe5","kitchen-run-doors":"12ab29ba4c601b0e","kitchen-run-sink":"b3cf1bf5b6e5afc9","kitchen-run-appliance":"06af3af6bf1059fe","kitchen-run-counter":"ece8194cc3896dd5"},
  "legs_left_seating_low":{"kitchen-run-box":"eb55cb05080f67d8","kitchen-run-doors":"255a99c36d22723f","kitchen-run-sink":"d8189103aeb4cad9","kitchen-run-appliance":"97ee2998f2b499b0","kitchen-run-counter":"247896b8d77c5722"},
  "legs_with_back_seating_low":{"kitchen-run-box":"897b0a8dd68da210","kitchen-run-doors":"12c78b0b3dc41bb3","kitchen-run-sink":"ff54f39f937dd55a","kitchen-run-appliance":"3d150f937b981e79","kitchen-run-counter":"b1503ab7c8c61846"}
 };
 for(const tier of ['high','low'])for(const [name,seating,ends] of [
  ['panel',{side:'none'},{left:'panel',right:'panel'}],['waterfall',{side:'none'},{left:'waterfall',right:'waterfall'}],
  ['legs_no_seating',{side:'none'},{left:'legs',right:'legs'}],['legs_left_seating',{side:'left',overhang_in:18},{left:'legs',right:'none'}],
  ['legs_with_back_seating',{side:'back',overhang_in:12},{left:'waterfall',right:'legs'}],
  ['cabinet_end',{side:'back',overhang_in:12},{left:'cabinet',right:'none'}],['shelves_end',{side:'back',overhang_in:12},{left:'shelves',right:'none'}]]){
  const p=islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[12,12],seating,ends,
   elements:[{type:'sink',width_in:36},{type:'dishwasher',width_in:24},{type:'base',width_in:18,variant:'drawers'}]}]),b=p.buildings[0],parts={},finish=new THREE.MeshStandardMaterial();
  const ctx={THREE,boxGeometry:(...d)=>new THREE.BoxGeometry(...d),bakeMatrix:(g,m)=>g.applyMatrix4(m),
   mergeParts:gs=>{const flat=gs.map(g=>g.index?g.toNonIndexed():g),merged=mergeGeometries(flat);for(const g of new Set([...gs,...flat]))g.dispose();return merged;},
   mesh:(parent,g,m,_x,_seed,_ref,part)=>{parts[part]=g;return new THREE.Mesh(g,m);},tagPart:o=>o,
   mat:()=>finish,kindMat:()=>finish,kindRef:()=>null,surfaceRef:()=>null,use(){},batch(){},dark:finish,glass:finish,red:()=>finish};
  buildKitchenRuns(ctx,{building:b,runs:b.runs,level:b.levels[0],group:new THREE.Group(),tier,seed:'pin'});
  const hashes=Object.fromEntries(Object.entries(parts).map(([slot,g])=>[slot,createHash('sha256').update(JSON.stringify(Array.from(g.attributes.position.array).map(x=>Math.round(x*1e4)))).digest('hex').slice(0,16)]));
  assert.deepEqual(hashes,pins[name+'_'+tier],name+' '+tier);
  if(name.endsWith('_end'))console.log('ISLAND_END_COST '+JSON.stringify({name,tier,draws:Object.keys(parts).length,triangles:Object.values(parts).reduce((n,g)=>n+(g.index?.count??g.attributes.position.count)/3,0)}));
  for(const g of Object.values(parts))g.dispose();finish.dispose();
 }
});
await regression('Task 31 back depth, equal even doors, custom drawers shelves and filler at both tiers',async()=>{
 for(const tier of ['high','low'])for(const length of [24,48,78]){
  const p=islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[12,12],faces:'both',back:{depth_in:9},
   ends:{left:'none',right:'none'},elements:length===78?[{type:'base',width_in:30},{type:'dishwasher',width_in:24},{type:'base',width_in:24}]:[{type:'base',width_in:length}]}]);
  const o=await build(p,tier),d=33/12;
  near(Math.max(...islandLocalTriangles(o,p,'box').flatMap(t=>t.v.map(v=>v[2]))),d-.75/12);
  const faces=islandLocalTriangles(o,p,'doors').filter(t=>t.n[2]>.9&&Math.abs(t.c[2]-d)<1e-4);
  const footprint=length+(length===78?1.5:0),n=Math.ceil(footprint/36),doors=n*(footprint/n>24?2:1),width=footprint/12/doors;
  assert.ok(faces.length,'back door faces drawn');
  for(let j=0;j<doors;j++){
   const v=faces.filter(t=>t.c[0]>j*width&&t.c[0]<(j+1)*width).flatMap(t=>t.v);
   assert.ok(v.length,'every equal door exists, including behind dishwasher');
   near(Math.max(...v.map(v=>v[0]))-Math.min(...v.map(v=>v[0])),width-(tier==='high'?1/96:0));
  }
  const custom=structuredClone(p),r=custom.buildings[0].runs[0];
  r.elements=[{type:'base',width_in:36},{type:'dishwasher',width_in:24}];
  r.back.elements=[{type:'base',width_in:30,variant:'drawers'},{type:'shelves',width_in:24},{type:'filler',width_in:6}];
  const c=await build(custom,tier),cd=islandLocalTriangles(c,custom,'doors').filter(t=>t.n[2]>.9&&t.c[2]>d-1e-4);
  assert.ok(cd.some(t=>t.c[0]<2.5),'custom drawers drawn');
   const edging=cd.filter(t=>t.c[0]>2.5&&t.c[0]<4.5);
   assert.equal(edging.length,10,'open shelves have five finished doors-slot edges, with no door faces');
   assert.ok(edging.every(t=>Math.max(...t.v.map(v=>v[0]))-Math.min(...t.v.map(v=>v[0]))<.07||Math.max(...t.v.map(v=>v[1]))-Math.min(...t.v.map(v=>v[1]))<.07),'only narrow gable and shelf edging');
  assert.ok(cd.some(t=>t.c[0]>4.5),'custom filler drawn');
  const shelves=islandLocalTriangles(c,custom,'box').filter(t=>t.n[1]>.9&&t.c[0]>2.6&&t.c[0]<4.4&&t.c[2]>2);
  assert.ok(shelves.length>=6,'two open shelves and their bottom');
 }
});
await regression('Storage ends meet rear doors or seating edge and squeeze even and custom back rows',async()=>{
 const {runFit}=await import(file('static/twin/kitchen_runs.js'));
 for(const tier of ['high','low'])for(const overhang of [0,12,18])for(const backDepth of [9,12,24])for(const sides of [['cabinet','shelves'],['cabinet','panel'],['panel','shelves']])for(const custom of [false,true]){
  const d=15,bw=96,start=sides[0]==='cabinet'?d:0,end=bw-(sides[1]==='shelves'?d:0),span=end-start;
  const p=islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[12,12],faces:'both',
   back:{depth_in:backDepth,...(custom?{elements:[{type:'base',width_in:span/2},{type:'base',width_in:span/2}]}:{})},
   seating:{side:overhang?'back':'none',overhang_in:overhang||12},style:{door:'slab'},ends:{left:sides[0],right:sides[1],depth_in:d},elements:[{type:'base',width_in:48},{type:'base',width_in:48}]}]);
  const b=p.buildings[0],r=b.runs[0],f=islandFrame(b,r),o=await build(p,tier),hi=(24+backDepth)/12;
  assert.ok(!runFit(b,r).some(i=>i.kind==='end'||i.message.startsWith('Back row ')));
  near(f.counter.lo[0],-1.5/12);near(f.counter.hi[0],(bw+1.5)/12);
  const doors=islandLocalTriangles(o,p,'doors'),boxes=islandLocalTriangles(o,p,'box');
  for(const [side,kind] of sides.entries())if(kind!=='panel'){
   const outer=side===0?0:bw/12,inner=side===0?d/12:(bw-d)/12;
   const face=doors.filter(t=>t.n[0]*(side===0?-1:1)>.99&&Math.abs(t.c[0]-outer)<1e-4&&t.c[2]>2+1e-4);
   assert.ok(face.length,'storage front on end plane');
   const v=face.flatMap(t=>t.v);near(Math.min(...v.map(v=>v[2])),2+(tier==='high'&&kind==='cabinet'?1/192:0));
   near(Math.max(...v.map(v=>v[2])),(overhang?f.counter.hi[1]:f.box.hi[1])-(tier==='high'&&kind==='cabinet'?1/192:0));
   const endBoxes=boxes.filter(t=>t.v.every(v=>v[2]>=2-1e-4&&v[0]>=Math.min(outer,inner)-1e-4&&v[0]<=Math.max(outer,inner)+1e-4));
   assert.ok(endBoxes.length,'storage carcass present, no fallback panel');
   near(Math.min(...endBoxes.flatMap(t=>t.v.map(v=>v[0]))),Math.min(outer,inner)+(side===0?.75/12:0));
   near(Math.max(...endBoxes.flatMap(t=>t.v.map(v=>v[0]))),Math.max(outer,inner)-(side===1?.75/12:0));
   assert.ok(!doors.some(t=>Math.abs(t.n[0])>.99&&Math.abs(t.c[0]-inner)<1e-4&&t.c[2]>2+.1&&t.c[2]<hi-.1),'rear row has no finished gable at storage joint');
  }
  const rear=doors.filter(t=>t.n[2]>.99&&Math.abs(t.c[2]-hi)<1e-4&&t.c[0]>start/12+1e-4&&t.c[0]<end/12-1e-4&&t.c[1]>.5);
  const bays=custom?2:Math.ceil(span/36),perBay=span/bays>(custom?21:24)?2:1,total=bays*perBay,w=span/12/total,inset=tier==='high'?1/192:0;
  assert.equal(rear.length,total*2,'recomputed rear doors fill only the squeezed span');
  for(let j=0;j<total;j++){
   const a=start/12+j*w,v=rear.filter(t=>t.c[0]>a&&t.c[0]<a+w).flatMap(t=>t.v);assert.ok(v.length);
   near(Math.min(...v.map(v=>v[0])),a+inset);near(Math.max(...v.map(v=>v[0])),a+w-inset);
  }
  if(custom){
   r.back.elements=[{type:'base',width_in:48},{type:'base',width_in:48}];
   assert.ok(runFit(b,r).some(i=>i.message===`Back row runs ${bw-span} in past the space between the end cabinets.`));
   const over=await build(p,tier),faces=islandLocalTriangles(over,p,'doors').filter(t=>t.n[2]>.99&&Math.abs(t.c[2]-hi)<1e-4
    &&Math.max(...t.v.map(v=>v[0]))-Math.min(...t.v.map(v=>v[0]))>1/12
    &&Math.abs(Math.min(...t.v.map(v=>v[1]))-(4/12+inset))<1e-4&&Math.abs(Math.max(...t.v.map(v=>v[1]))-(34.5/12-inset))<1e-4);
   near(Math.min(...faces.flatMap(t=>t.v.map(v=>v[0]))),start/12+inset);
   near(Math.max(...faces.flatMap(t=>t.v.map(v=>v[0]))),(start+bw)/12-inset,'custom widths are not rescaled');
  }
 }
});
await regression('Storage end bounds and finished backs meet rear doors or seating edge at both tiers',async()=>{
 for(const tier of ['high','low'])for(const faces of ['front','both'])for(const kind of ['cabinet','shelves'])for(const overhang of [0,12]){
  if(faces==='front'&&!overhang)continue; // Covered by the shallow-panel regression.
  // No seating keeps the standard 1.5 in counter lip; authored seating is 6-24 in.
  const p=islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[10,8],faces,back:{depth_in:12},
   seating:{side:overhang?'back':'none',overhang_in:overhang||12},ends:{left:kind,right:kind,depth_in:15},
   elements:[{type:'base',width_in:48},{type:'base',width_in:48}]}]);
  const b=p.buildings[0],f=islandFrame(b,b.runs[0]),o=await build(p,tier),lo=2+(faces==='front'?.75/12:0),hi=faces==='both'&&!overhang?f.box.hi[1]:f.counter.hi[1];
  const boxes=islandLocalTriangles(o,p,'box'),doors=islandLocalTriangles(o,p,'doors'),all=[...boxes,...doors];
  const exact=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${tier} ${faces} ${kind}: ${a} != ${b}`);
  for(const side of ['left','right']){
   const x0=side==='left'?0:8-15/12,x1=side==='left'?15/12:8;
   const inEnd=t=>t.v.every(v=>v[0]>=x0-1e-6&&v[0]<=x1+1e-6&&v[2]>=lo-1e-6);
   const v=all.filter(inEnd).flatMap(t=>t.v);assert.ok(v.length);
   exact(Math.min(...v.map(v=>v[2])),lo);exact(Math.max(...v.map(v=>v[2])),hi);
   exact(Math.min(...v.map(v=>v[0])),x0);exact(Math.max(...v.map(v=>v[0])),x1);
   const back=t=>inEnd(t)&&t.n[2]>.99&&t.v.every(v=>Math.abs(v[2]-hi)<1e-6);
   const panel=doors.filter(back).flatMap(t=>t.v);assert.ok(panel.length,'finished panel on the overhang side');
   exact(Math.min(...panel.map(v=>v[1])),0);exact(Math.max(...panel.map(v=>v[1])),34.5/12);
   assert.ok(!boxes.some(back),'no raw box finish on the exposed back');
  }
  if(faces==='both'){
   const rear=doors.filter(t=>t.n[2]>.99&&Math.abs(t.c[2]-3)<1e-6&&t.c[0]>15/12&&t.c[0]<8-15/12);
   assert.ok(rear.length,'rear row remains between the ends at its original depth');
   assert.ok(!all.some(t=>t.c[0]>15/12+1e-6&&t.c[0]<8-15/12-1e-6&&t.c[2]>3+1e-6),'seating overhang between ends stays open');
  }
 }
});
await regression('Custom rear shelves keep storage-end joints inside the box finish',async()=>{
 for(const tier of ['high','low'])for(const side of ['left','right']){
  const p=islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[12,12],faces:'both',back:{depth_in:12,elements:[{type:'shelves',width_in:48}]},
   seating:{side:'none'},ends:{[side]:'cabinet',depth_in:12},elements:[{type:'base',width_in:30},{type:'base',width_in:30}]}]),o=await build(p,tier),joint=side==='left'?1:4;
  const atJoint=t=>Math.abs(t.n[0])>.99&&Math.abs(t.c[0]-joint)<1e-4&&t.c[2]>2.1&&t.c[2]<2.9&&t.c[1]>.5;
  assert.ok(islandLocalTriangles(o,p,'box').some(atJoint),'inside gable uses box finish');
  assert.ok(!islandLocalTriangles(o,p,'doors').some(atJoint),'no finished outer gable at inside joint');
 }
});
await regression('Task47 full panels and rear storage ends at High and Low',async()=>{
 for(const tier of ['high','low'])for(const kind of ['full_panel','cabinet','shelves'])for(const side of ['left','right']){
  const p=islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[12,12],faces:kind==='full_panel'?'both':'front',back:{depth_in:12},
   seating:{side:'back',overhang_in:18},ends:{left:'none',right:'none',[side]:kind,depth_in:15},elements:[{type:'base',width_in:36}]}]);
  const o=await build(p,tier),f=islandFrame(p.buildings[0],p.buildings[0].runs[0]),baseline=structuredClone(p);baseline.buildings[0].runs[0].ends[side]='none';const prior=await build(baseline,tier);
  const key=t=>JSON.stringify(t.v.map(v=>v.map(n=>Math.round(n*1e4))));
  const end=s=>{const keys=new Set(islandLocalTriangles(prior,baseline,s).map(key));return islandLocalTriangles(o,p,s).filter(t=>!keys.has(key(t)));};
  const v=[...end('box'),...end('doors')].flatMap(t=>t.v);assert.ok(v.length,kind+' end drawn');
  near(Math.min(...v.map(v=>v[2])),kind==='full_panel'?f.counter.lo[1]:0);near(Math.max(...v.map(v=>v[2])),f.counter.hi[1]);
  near(Math.max(...v.map(v=>v[1])),34.5/12);near(Math.min(...v.map(v=>v[1])),0);
  if(kind!=='full_panel'){
   near(f.counter.lo[0],-1.5/12);near(f.counter.hi[0],3+1.5/12);
   const rear=[...end('box'),...end('doors')].filter(t=>t.v.every(v=>v[2]>=f.box.hi[1]+.75/12-1e-4&&v[0]>=-1e-4&&v[0]<=3+1e-4)).flatMap(t=>t.v);
   assert.ok(rear.length,'rear storage drawn');near(Math.min(...rear.map(v=>v[2])),f.box.hi[1]+.75/12);near(Math.max(...rear.map(v=>v[2])),f.counter.hi[1]);
   near(Math.min(...rear.map(v=>v[0])),side==='left'?0:3-15/12);near(Math.max(...rear.map(v=>v[0])),side==='left'?15/12:3);
   near(Math.min(...v.map(v=>v[0])),side==='left'?-.75/12:3-15/12);near(Math.max(...v.map(v=>v[0])),side==='left'?15/12:3+.75/12);
   assert.ok(end('doors').some(t=>side==='left'?t.n[0]<-.9:t.n[0]>.9),'doors face out of end');
  }
  const cb=volumeBounds(slot(o,'counter'));near(cb[0][1]-cb[0][0],f.counter.hi[0]-f.counter.lo[0]);
 }
});
await regression('Task 31 unchecked even back rows tolerate fractional widths and empty elements',async()=>{
 const {mergeGeometries}=await import('three/addons/utils/BufferGeometryUtils.js');
 const raw=(elements,back,tier)=>{
  const p=islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[12,12],faces:'both',back,
   seating:{side:'none'},ends:{left:'none',right:'none'},elements}]),b=p.buildings[0],parts={},finish=new THREE.MeshStandardMaterial();
  const ctx={THREE,boxGeometry:(...d)=>new THREE.BoxGeometry(...d),bakeMatrix:(g,m)=>g.applyMatrix4(m),
   mergeParts:gs=>{const flat=gs.map(g=>g.index?g.toNonIndexed():g),merged=mergeGeometries(flat);for(const g of new Set([...gs,...flat]))g.dispose();return merged;},
   mesh:(parent,g,m,_x,_seed,_ref,part)=>{parts[part]=g;return new THREE.Mesh(g,m);},tagPart:o=>o,
   mat:()=>finish,kindMat:()=>finish,kindRef:()=>null,surfaceRef:()=>null,use(){},batch(){},dark:finish,glass:finish,red:()=>finish};
  buildKitchenRuns(ctx,{building:b,runs:b.runs,level:b.levels[0],group:new THREE.Group(),tier,seed:'unchecked'});
  const result={doors:parts['kitchen-run-doors'].userData.kitchenDoors,positions:Object.fromEntries(Object.entries(parts).map(([k,g])=>[k,Array.from(g.attributes.position.array)]))};
  for(const g of Object.values(parts))g.dispose();finish.dispose();return result;
 };
 for(const tier of ['high','low']){
  const widths=Array(3).fill(24.0000001),rounded=widths.map(w=>Math.round(w*8)/8);
  rounded[2]=72-rounded[0]-rounded[1];
  for(const ws of [widths,rounded]){
   const elements=ws.map(width_in=>({type:'base',width_in})),even=raw(elements,{depth_in:12},tier);
   assert.equal(even.doors,10,'six front doors plus four doors in two even back bays');
   assert.deepEqual(raw(elements,{depth_in:12,elements:[]},tier),even,'unchecked empty custom list draws the even row');
  }
 }
});
await regression('Task 31 storage ends use even supported bays and finished cabinet outer gables',async()=>{
 for(const tier of ['high','low'])for(const kind of ['cabinet','shelves'])for(const side of ['left','right'])for(const [faces,backDepth,overhang] of [['front',24,0],['front',24,12],['both',12,12],['both',24,24]]){
  const p=islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[12,12],faces,back:{depth_in:backDepth},
   seating:{side:overhang?'back':'none',overhang_in:overhang||12},style:{door:'slab'},ends:{left:'none',right:'none',[side]:kind,depth_in:15},elements:[{type:'base',width_in:36}]}]);
  const o=await build(p,tier),f=islandFrame(p.buildings[0],p.buildings[0].runs[0]),lo=2+(faces==='front'?.75/12:0),hi=f.counter.hi[1],length=hi-lo,n=Math.ceil(length*12/36-1e-6),w=length/n;
  const baseline=structuredClone(p);baseline.buildings[0].runs[0].ends[side]='none';const prior=await build(baseline,tier),key=t=>JSON.stringify(t.v.map(v=>v.map(n=>Math.round(n*1e4))));
  const end=s=>{const keys=new Set(islandLocalTriangles(prior,baseline,s).map(key));return islandLocalTriangles(o,p,s).filter(t=>!keys.has(key(t))&&t.v.every(v=>side==='left'?v[0]<=15/12+1e-4:v[0]>=3-15/12-1e-4));},outward=t=>side==='left'?t.n[0]<-.9:t.n[0]>.9;
  const {runFit}=await import(file('static/twin/kitchen_runs.js'));
  if(length<9/12-1e-6){
   assert.ok(runFit(p.buildings[0],p.buildings[0].runs[0]).some(i=>i.message===`No room behind the front run for the ${side} end cabinet; it needs 9 in of counter overhang.`));
   const panel=end('doors').flatMap(t=>t.v);assert.ok(panel.length);assert.equal(end('box').length,0);near(Math.min(...panel.map(v=>v[1])),0);continue;
  }
  if(kind==='cabinet'){
   const doorPlane=side==='left'?0:3,fronts=end('doors').filter(t=>outward(t)&&Math.abs(t.c[0]-doorPlane)<1e-4);
   const doorsPerBay=w*12>21+1e-6?2:1;
   assert.equal(fronts.length,n*doorsPerBay*2,'each equal end bay has one door up to 21 in, otherwise a pair');
   for(let j=0;j<n*doorsPerBay;j++){
    const a=lo+j*length/(n*doorsPerBay),b=a+length/(n*doorsPerBay),v=fronts.filter(t=>t.c[2]>a&&t.c[2]<b).flatMap(t=>t.v);
    assert.ok(v.length);near(Math.max(...v.map(v=>v[2]))-Math.min(...v.map(v=>v[2])),length/(n*doorsPerBay)-(tier==='high'?1/96:0));
   }
   for(const z of [lo,hi]){
    assert.ok(end('doors').some(t=>Math.abs(t.n[2])>.9&&Math.abs(t.c[2]-z)<1e-4&&t.c[1]>.5),'outer gables have the doors finish');
    assert.ok(!end('box').some(t=>Math.abs(t.n[2])>.9&&Math.abs(t.c[2]-z)<1e-4&&t.c[1]>.5),'no raw outer cabinet gable');
   }
  }else{
   const tops=end('box').filter(t=>t.n[1]>.9&&t.c[1]>4.5/12&&t.c[1]<2.5);
   assert.equal(tops.length,n*6,'bottom and two shelves per bay');
   assert.ok(tops.every(t=>Math.max(...t.v.map(v=>v[2]))-Math.min(...t.v.map(v=>v[2]))<=36/12),'no shelf spans more than 36 in');
  }
  for(let j=1;j<n;j++)assert.ok(end('box').some(t=>Math.abs(t.n[2])>.9&&Math.abs(t.c[2]-(lo+j*w))<.8/12&&t.c[1]>1),'interior gables stay in box');
 }
});
await regression('Task 31 conditional bake marker',async()=>{
 const p=islandRoom([{id:'run:0',kind:'island',host:{floor:'room'},at:[12,12],elements:[{type:'base',width_in:36}]}]);
 const stamp=p=>keyInputs({plan:p}).generator,r=p.buildings[0].runs[0];
 assert.ok(!stamp(p).includes('+island-back-ends-1'));
 for(const patch of [{faces:'both'},{faces:'both',seating:{side:'none'}},{ends:{left:'legs'}},{faces:'both',back:{depth_in:12}},{ends:{left:'full_panel'}},{ends:{left:'cabinet'}},{ends:{right:'shelves',depth_in:15}}]){
  const q=structuredClone(p);Object.assign(q.buildings[0].runs[0],patch);assert.ok(stamp(q).includes('+island-back-ends-1'));
  for(const state of ['ghost','proposal']){q.buildings[0].runs[0].state=state;assert.ok(!stamp(q).includes('+island-back-ends-1'));}
  delete q.buildings[0].runs[0].state;q.buildings[0].runs[0].host.floor='missing';assert.ok(!stamp(q).includes('+island-back-ends-1'));
 }
});
await regression('Task 32 table top, four legs and aprons at both tiers',async()=>{
 let highVertices;
 for(const tier of ['high','low'])for(const legs of ['corner','inset'])for(const rotation of [0,37,90]){
  const p=islandRoom([{id:'run:0',kind:'island',form:'table',host:{floor:'room'},at:[10,8],rotation,legs,length_in:72,width_in:36,height_in:30}]);
  const o=await build(p,tier),f=islandFrame(p.buildings[0],p.buildings[0].runs[0]);
  assert.ok(f,'table has a frame');
  const local=s=>verts(slot(o,s)).map(v=>{const dx=v[0]-10,dz=v[2]-8;return [dx*f.along[0]+dz*f.along[1]+3,v[1]-f.floor,dx*f.inward[0]+dz*f.inward[1]+1.5];});
  const top=local('counter');assert.equal(tris(slot(o,'counter')),12);assert.equal(slot(o,'doors').length,0);assert.equal(slot(o,'hardware').length,0);
  near(Math.min(...top.map(v=>v[0])),0);near(Math.max(...top.map(v=>v[0])),6);
  near(Math.min(...top.map(v=>v[2])),0);near(Math.max(...top.map(v=>v[2])),3);
  near(Math.min(...top.map(v=>v[1])),28.5/12);near(Math.max(...top.map(v=>v[1])),30/12);
  const base=local('box'),boxes=[];let cursor=0;for(const n of [24,24,24,24,18,18,18,18]){boxes.push(base.slice(cursor,cursor+n));cursor+=n;}assert.equal(cursor,base.length);
  assert.equal(boxes.length,8,'four legs and four aprons');
  const inset=legs==='inset'?3/12:0,t=3.5/12;
  for(const [i,[x,z]] of [[inset,inset],[6-inset-t,inset],[inset,3-inset-t],[6-inset-t,3-inset-t]].entries()){
   const v=boxes[i];near(Math.min(...v.map(v=>v[0])),x);near(Math.max(...v.map(v=>v[0])),x+t);near(Math.min(...v.map(v=>v[2])),z);near(Math.max(...v.map(v=>v[2])),z+t);near(Math.min(...v.map(v=>v[1])),0);near(Math.max(...v.map(v=>v[1])),28.5/12);
  }
  for(const v of boxes.slice(4)){near(Math.max(...v.map(v=>v[1])),28.5/12);near(Math.min(...v.map(v=>v[1])),24.5/12);}
  const bounds=[
   [inset+t,6-inset-t,inset+.5/12,inset+1.25/12],
   [inset+t,6-inset-t,3-inset-1.25/12,3-inset-.5/12],
   [inset+.5/12,inset+1.25/12,inset+t,3-inset-t],
   [6-inset-1.25/12,6-inset-.5/12,inset+t,3-inset-t],
  ];
  for(const [i,[x0,x1,z0,z1]] of bounds.entries()){
   const v=boxes[i+4];near(Math.min(...v.map(p=>p[0])),x0);near(Math.max(...v.map(p=>p[0])),x1);
   near(Math.min(...v.map(p=>p[2])),z0);near(Math.max(...v.map(p=>p[2])),z1);
  }
  if(legs==='corner'&&rotation===0){
   const vertices={counter:verts(slot(o,'counter')),box:verts(slot(o,'box'))};
   if(tier==='high')highVertices=vertices;else assert.deepEqual(vertices,highVertices,'High and Low vertices match exactly');
  }
 }
});
await regression('Task 32 apron faces have two-dimensional UVs',async()=>{
 for(const tier of ['high','low'])for(const legs of ['corner','inset']){
  const p=islandRoom([{id:'run:0',kind:'island',form:'table',host:{floor:'room'},at:[10,8],legs}]);
  const o=await build(p,tier),uvs=slot(o,'box').flatMap(row=>{
   const g=row.geometry.index?row.geometry.toNonIndexed():row.geometry,uv=g.attributes.uv;
   return Array.from({length:uv.count},(_,i)=>[uv.getX(i),uv.getY(i)]);
  });
  assert.equal(uvs.length,168);
  for(let i=96;i<uvs.length;i+=3)for(const axis of [0,1]){
   const values=uvs.slice(i,i+3).map(uv=>uv[axis]);
   assert.ok(Math.max(...values)-Math.min(...values)>1e-5,`apron triangle ${i/3} UV axis ${axis} spans a range`);
  }
 }
});
await regression('Task 32 table Top and Base finishes survive moving and resizing',async()=>{
 const {createRunDrag}=await import(file('static/twin/run_drag.js')),{boxGeometry}=await import(file('static/twin/twin_generator.js'));
 for(const tier of ['high','low']){
  const p=islandRoom([{id:'run:0',kind:'island',form:'table',host:{floor:'room'},at:[10,8],materials:{top:{color:'#334455'},base:{color:'#112233'}}}]),b=p.buildings[0],o=await build(p,tier);
  for(const [s,c] of [['counter','334455'],['box','112233']])assert.equal(slot(o,s)[0].material.color.getHexString(),c);
  const partsFor=id=>source(o,id),drag=createRunDrag({building:b,run:b.runs[0],parent:o.groups.levels['b:L'],parts:partsFor('run:0'),partsFor,boxGeometry,tier});
  try{
   const next=structuredClone(b);next.runs[0].at=[10.25,8];assert.equal(drag.update(next,next.runs[0]),true,'table moves by the task 24 transform path');
   next.runs[0].length_in=84;assert.equal(drag.update(next,next.runs[0]),false);drag.preview(next);
   for(const [s,c] of [['counter','334455'],['box','112233']]){const rows=visibleMeshes(drag.group).filter(o=>o.userData.bakePart==='kitchen-run-'+s);assert.ok(rows.length);assert.ok(rows.every(o=>o.material.color.getHexString()===c));}
  }finally{drag.dispose();}
 }
});
await regression('Task 32 conditional bake marker',async()=>{
 const p=islandRoom([{id:'run:0',kind:'island',form:'table',host:{floor:'room'},at:[10,8]}]);
 const stamp=p=>keyInputs({plan:p}).generator;
 assert.ok(stamp(p).includes('+island-table-1'));
 for(const state of ['ghost','proposal']){const q=structuredClone(p);q.buildings[0].runs[0].state=state;assert.ok(!stamp(q).includes('+island-table-1'));}
 p.buildings[0].runs[0].width_in=1;assert.ok(!stamp(p).includes('+island-table-1'));
});
await regression('Task 32 demo table cost pin',async()=>{
 const {kitchenStats}=await import(file('static/twin/kitchen_cost.js'));
 assert.ok(config.tableDemo?.buildings,'table demo exists');
 for(const tier of ['high','low']){
  const base=await build(config.kitchenDemo,tier),o=await build(config.tableDemo,tier),before=kitchenStats(base.root,{tier}),after=kitchenStats(o.root,{tier});
  console.log('TABLE_COST '+JSON.stringify({tier,before,after,deltaTriangles:after.triangles-before.triangles}));
  assert.equal(after.draws,before.draws);assert.equal(after.triangles-before.triangles,68);
  const r=config.tableDemo.buildings[0].runs.find(r=>r.form==='table');assert.ok(r);
  const red=(o.pickObjects.get(config.tableDemo.buildings[0].id+':'+r.id)?.userData.partObjects||[]).filter(r=>r.object.userData.bakePart==='kitchen-run-red');assert.equal(red.length,0,'butting table is not red');
  const mats=o=>[...new Set(meshes(o).filter(x=>x.userData.snapRanges?.some(r=>r.kind==='run')||x.userData.kind==='run').map(x=>{const {uuid,metadata,...m}=x.material.toJSON();return JSON.stringify(m);} ))].sort();
  assert.deepEqual(mats(o),mats(base),'0 new programs');assert.equal(new Set(meshes(o).flatMap(x=>Object.values(x.material).filter(v=>v?.isTexture))).size,0);
 }
});
await regression('Task 31 second demo island cost pin',async()=>{
 const {kitchenStats}=await import(file('static/twin/kitchen_cost.js'));
 for(const tier of ['high','low']){
   const p=structuredClone(config.islandDemo),base=await build(config.kitchenDemo,tier),before=kitchenStats(base.root,{tier});
   assert.equal(p.buildings[0].runs.length,config.kitchenDemo.buildings[0].runs.length+1,'real demo seed adds the second island');
  const o=await build(p,tier),stats=kitchenStats(o.root,{tier});
  console.log('ISLAND_BACK_ENDS_COST '+JSON.stringify({tier,before,after:stats,deltaTriangles:stats.triangles-before.triangles}));
   assert.equal(stats.triangles-before.triangles,tier==='high'?1020:420,'rear row fits between two storage ends inside the island length');
  assert.equal(stats.draws,before.draws,'0 new draws');
  const materials=o=>[...new Set(meshes(o).filter(x=>x.userData.snapRanges?.some(r=>r.kind==='run')||x.userData.kind==='run').map(x=>{const {uuid,metadata,...m}=x.material.toJSON();return JSON.stringify(m);} ))].sort();
  assert.deepEqual(materials(o),materials(base),'0 new programs');
  const textures=new Set(meshes(o).flatMap(x=>Object.values(x.material).filter(v=>v?.isTexture)));assert.equal(textures.size,0,'0 new texture units');
 }
});
// Cost: demo island and 36 in extension in existing kitchen fixture house (0 new draws, 0 new programs).
{
 const {kitchenStats}=await import(file('static/twin/kitchen_cost.js'));
 const demoIsland={id:'run:2',kind:'island',host:{floor:'room'},at:[12,10],
  seating:{side:'back',overhang_in:12},ends:{left:'waterfall',right:'legs'},
  elements:[{type:'sink',width_in:36},{type:'dishwasher',width_in:24},{type:'base',width_in:18,variant:'drawers'}]};
 for(const tier of ['high','low']){
  const pBase=kitchen(),pIsl=structuredClone(pBase);pIsl.buildings[0].runs.push(structuredClone(demoIsland));
  const pExt=structuredClone(pIsl);pExt.buildings[0].runs[1].extension={end:'end',length_in:36};
  const oBase=await build(pBase,tier,{editableLevel:'b:L'});
  const oIsl=await build(pIsl,tier,{editableLevel:'b:L'});
  const oExt=await build(pExt,tier,{editableLevel:'b:L'});
  assert.equal(slot(oIsl,'red','run:2').length,0,tier+' demo island has no red');
  assert.equal(slot(oExt,'red','run:1').length,0,tier+' demo extension has no red');
  const sBase=kitchenStats(oBase.root,{tier}),sIsl=kitchenStats(oIsl.root,{tier}),sExt=kitchenStats(oExt.root,{tier});
  assert.equal(sIsl.draws,sBase.draws,tier+' island adds 0 draws when kitchen exists');
  assert.equal(sExt.draws,sBase.draws,tier+' island + extension adds 0 draws when kitchen exists');
  assert.equal(sIsl.triangles-sBase.triangles,tier==='high'?756:384,tier+' island triangle delta (Task 33 dishwasher panels +24)');
  assert.equal(sExt.triangles-sIsl.triangles,58,tier+' extension triangle delta');
  const rowsExt=meshes(oExt).filter(x=>x.userData.snapRanges?.some(r=>r.kind==='run')||x.userData.kind==='run');
   // Material UUIDs differ between builds; compare the complete stable material definitions.
   const materialSet=o=>[...new Set(meshes(o).filter(x=>x.userData.snapRanges?.some(r=>r.kind==='run')||x.userData.kind==='run').map(x=>{
    const {uuid,metadata,...definition}=x.material.toJSON();return JSON.stringify(definition);
   }))].sort();
   const baseMaterials=materialSet(oBase),islandMaterials=materialSet(oIsl),extensionMaterials=materialSet(oExt);
   assert.deepEqual(islandMaterials,baseMaterials,tier+' island uses the same materials/programs');
   assert.deepEqual(extensionMaterials,baseMaterials,tier+' extension uses the same materials/programs');
   const newShaderPrograms=islandMaterials.filter(m=>!baseMaterials.includes(m)).length;
   assert.equal(newShaderPrograms,0,tier+' island adds 0 programs');
  const textures=new Set(rowsExt.flatMap(x=>Object.values(x.material).filter(v=>v?.isTexture)));
  assert.equal(textures.size,0);assert.ok(rowsExt.every(x=>x.material.isMeshStandardMaterial));
  console.log('ISLAND_COST '+JSON.stringify({tier,kitchen:{draws:sBase.draws,triangles:sBase.triangles},
   plusIsland:{draws:sIsl.draws,triangles:sIsl.triangles,deltaTriangles:sIsl.triangles-sBase.triangles},
   plusExtension:{draws:sExt.draws,triangles:sExt.triangles,deltaTriangles:sExt.triangles-sIsl.triangles},
    newShaderPrograms,newTextureUnits:textures.size}));
 }
}
await regression('start extension keeps the same end-corner counter mitre as without it',async()=>{
 for(const side of ['left','right']){
  const base=cornerPlan('blind','end',side),withExt=structuredClone(base);
  withExt.buildings[0].runs[0].extension={end:'start',length_in:24};
  const pair=runCorners(withExt.buildings[0])[0];assert.ok(pair,side+' corner paired');
  const [cx,cy]=pair.corner;
  const oBase=await build(base),oExt=await build(withExt);
  const cornerMitre=o=>{
   const rows=slot(o,'counter','run:0'),out=[];
   for(const row of rows){
    const g=row.geometry.index?row.geometry.toNonIndexed():row.geometry,v=verts([{geometry:g}]);
    for(let i=0;i<v.length;i+=3){
     const t=v.slice(i,i+3);
     if(t.some(p=>p[0]<=cx+2.125+1e-4&&p[2]<=cy+2.125+1e-4))
      out.push(t.map(p=>p.map(n=>n.toFixed(4)).join(',')).sort().join(';'));
    }
    if(g!==row.geometry)g.dispose();
   }
   return out.sort();
  };
  const extVerts=verts(slot(oExt,'counter','run:0'));
  assert.ok(extVerts.every(([x,,z])=>(x-cx)-(z-cy)>=-1e-4),side+' counter stays on its 45 deg diagonal half');
  assert.deepEqual(cornerMitre(oExt),cornerMitre(oBase),side+' corner counter mitre matches without extension');
 }
});
await regression('elements stay put with a start extension (element-slot fingerprints identical)',async()=>{
 const slotKeys=(o,s,filter=null)=>{
  const out=[];
  for(const row of slot(o,s,'run:0')){
   const g=row.geometry.index?row.geometry.toNonIndexed():row.geometry,v=verts([{geometry:g}]);
   for(let i=0;i<v.length;i+=3){
    const t=v.slice(i,i+3);
    if(filter&&!filter(t))continue;
    out.push(t.map(p=>p.map(n=>n.toFixed(4)).join(',')).sort().join(';'));
   }
   if(g!==row.geometry)g.dispose();
  }
  return out.sort();
 };
 for(const side of ['left','right']){
  const els=[{type:'base',width_in:36},{type:'sink',width_in:36},{type:'range',width_in:30}];
  const base=plan(els,{at:20});
  if(side==='right'){
   const w=base.buildings[0].walls[0];[w.from,w.to]=[w.to,w.from];
   base.buildings[0].runs[0].host.side='right';base.buildings[0].runs[0].at=12;
  }
  const withExt=structuredClone(base);
  withExt.buildings[0].runs[0].extension={end:'start',length_in:24};
  const oBase=await build(base),oExt=await build(withExt);
  for(const s of ['doors','backsplash','hardware','appliance','sink','dark']){
   assert.deepEqual(slotKeys(oExt,s),slotKeys(oBase,s),`${side} ${s} slot unchanged by start extension`);
  }
  // Element carcass in box slot stays identical inside the element x-range (allowing extension apron/legs outside it in task 20).
  const fBase=runFrame(base.buildings[0],base.buildings[0].runs[0]);
  const xs=fBase.elements.flatMap(e=>[fBase.face[0]+(e.lo_ft-fBase.start_ft)*fBase.along[0],fBase.face[0]+(e.hi_ft-fBase.start_ft)*fBase.along[0]]);
  const loX=Math.min(...xs),hiX=Math.max(...xs);
  const inElemSpan=t=>{const cx=(t[0][0]+t[1][0]+t[2][0])/3;return cx>=loX-1e-4&&cx<=hiX+1e-4;};
  assert.deepEqual(slotKeys(oExt,'box',inElemSpan),slotKeys(oBase,'box',inElemSpan),`${side} box element bodies unchanged by start extension`);
 }
});
assert.deepEqual(regressions,[]);
console.log('PASS kitchen and built-in elements, styles, tiers, windows, corners, overruns, batching, picks and bake stamp');
"""

if __name__ == '__main__':
    sys.path.insert(0,str(ROOT))
    from tools.demo_seed import kitchen_fixtures_demo_model, kitchen_appliances_demo_model, kitchen_demo_model, island_demo_model
    from tools import demo_seed
    from services.twin_model_bridge import flatten
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    sys.exit(run(DRIVER, {'kit': kit,'fixtureDemo':flatten(kitchen_fixtures_demo_model()),'appliancesDemo':flatten(kitchen_appliances_demo_model()),
                          'kitchenDemo':flatten(kitchen_demo_model()),'islandDemo':flatten(island_demo_model()),
                          'stackedTallDemo':flatten(demo_seed.kitchen_stacked_tall_demo_model()),
                           'endPantryDemo':flatten(demo_seed.kitchen_end_pantry_demo_model()),
                          'bathDemo':flatten(demo_seed.bath_vanities_demo_model()),
                          'wetBathDemo':flatten(demo_seed.bath_vanities_demo_model(wet=True)),
                          'showerOptionsDemo':flatten(demo_seed.bath_vanities_demo_model(wet=True,shower_options=True)),
                          'tableDemo':flatten(demo_seed.kitchen_table_demo_model()) if hasattr(demo_seed,'kitchen_table_demo_model') else None}))
