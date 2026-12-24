"""Open-sky regression: generated household geometry, scalar shaders and editor paths."""
import json
from pathlib import Path
import sys

from test_twin_weather_surface_js import PREFIX
from twin_editor_dom import run_node

ROOT = Path(__file__).resolve().parents[1]
assert "const THREE=await import('three');" in PREFIX
DRIVER = PREFIX.replace("const THREE=await import('three');", r"""
registerHooks({load(url,ctx,next){
 const loaded=next(url,ctx);
 return url.endsWith('/sky/sky_cover.js')?{...loaded,source:String(loaded.source)+'\nexport {written};'}:loaded;
}});
const THREE=await import('three');
""", 1) + r"""
const {existsSync}=await import('node:fs');
assert.ok(existsSync(new URL(file('static/twin/sky/sky_cover.js'))),'open-to-sky cover model exists');
const {createSkyCover,writeWeatherOpen,writeWeatherOpenSliced,retainWeatherRanges,written}=await import(file('static/twin/sky/sky_cover.js'));
const {installWeatherSurface,WEATHER_GLSL}=await import(file('static/twin/sky/weather_surface.js'));
const {createPieceVisibility}=await import(file('static/twin/twin_visibility.js'));
const {mergeStatic}=await import(file('static/twin/twin_generator.js'));
const {buildYard}=await import(file('static/twin/twin_yard.js'));
const {createPrecipitation,createSplashSampler}=await import(file('static/twin/sky/precipitation.js'));
globalThis.__THREE_MESH=THREE.Mesh;globalThis.__THREE_BOX=THREE.BoxGeometry;globalThis.__THREE_STD=THREE.MeshStandardMaterial;
window.location={href:'http://house.test/house/editor'};
const FT=.3048,close=(a,b)=>assert.ok(Math.abs(a-b)<1e-5,`${a} != ${b}`);
const plan={buildings:[{id:'b',position:[10,20],rotation:30,levels:[{id:'L1',elevation:0,ceiling:10,outline:[[0,0],[10,0],[10,10],[0,10]]}],
 rooms:[],walls:[],roof:{sections:[{id:'r',kind:'gable',rect:[0,0,10,10],plate:10,pitch:4,overhang:2,ridge:'x'}]}}]};
const world=(x,y,z)=>{const a=Math.PI/6;return [(10+x*Math.cos(a)-y*Math.sin(a))*FT,z*FT,-(20+x*Math.sin(a)+y*Math.cos(a))*FT];};
await test('shallow_porch_crossings_never_certify_scalar_open_points',()=>{
 const p={buildings:[{id:'b',position:[0,0],levels:[{id:'L',elevation:0,ceiling:8,
  outline:[[5,5],[35,5],[35,35],[5,35]]}],walls:[],rooms:[{id:'porch',kind:'porch',level:'L',
  polygon:[[5.10,10.125-5e-7],[35.10,10.125+5e-7],[35.10,15],[5.10,15]]}]}]};
 const cover=createSkyCover(p),x=20.125*FT,z=-10.125*FT,y=-.04*FT;
 assert.equal(cover.open(x,y,z),1);
 let certified=false;
 cover.interiorSpans(z,(lo,hi,below)=>{
  if(x>=lo&&x<=hi&&y<below)certified=true;
  for(let k=0;k<=100;k++)assert.equal(cover.open(lo+(hi-lo)*k/100,y,z),0,'certified span is closed');
 });
 assert.equal(certified,false,'on-edge porch tolerance must defer to scalar open');
});
await test('indoor_box_proof_matches_every_vertex_query',()=>{
 let seed=7;const random=()=>(seed=(seed*16807)%2147483647)/2147483647;
 const L=[[0,0],[30,0],[30,12],[14,12],[14,26],[0,26]];
 const porch={id:'porch',kind:'porch',level:'L',polygon:[[20,4],[30,4],[30,12],[20,12]]};
 const house=(id,position,rotation,rooms=[porch])=>({id,position,rotation,levels:[{id:'L',elevation:0,ceiling:9,outline:L}],rooms,walls:[],
  roof:{sections:[{id:'r',kind:'gable',rect:[0,0,30,26],plate:9,pitch:5,overhang:2,ridge:'x'},
   {id:'low',kind:'shed',rect:[30,0,36,12],low_side:'x1',plate:6,pitch:2,overhang:1}]}});
 let proven=0,open=0,tall=0;
 for(const buildings of [[house('a',[0,0],0)],[house('a',[12,-7],33)],[house('a',[0,0],0),house('c',[24,20],15,[])]]){
  const plan={buildings},fast=createSkyCover(plan),slow=createSkyCover(plan);slow.boxIndoor=()=>null;
  let calls=0;const prove=fast.boxIndoor;fast.boxIndoor=function(box){const limit=prove.call(this,box);if(limit!==null){calls++;if(box.max.y>=limit)tall++;}return limit;};
  const make=()=>{const root=new THREE.Group(),b=buildings[0],angle=b.rotation*Math.PI/180;
   for(let i=0;i<260;i++){
    const w=.2+random()*3,g=new THREE.BoxGeometry(w,.2+random()*3,.2+random()*3,2,2,2);
    // Corners, wall lines and the eave are all hit; every tenth copy sits on an edge.
    const x=i%10?-3+random()*36:w/2,y=-3+random()*32,h=random()*13;
    const mesh=new THREE.Mesh(g,new THREE.MeshStandardMaterial());mesh.rotation.y=random()*6;
    if(i%10===0)mesh.rotation.y=angle;
    mesh.position.set(b.position[0]+x*Math.cos(angle)-y*Math.sin(angle),h,-(b.position[1]+x*Math.sin(angle)+y*Math.cos(angle)));
    if(i%17===0)mesh.userData.kind='roof';
    root.add(mesh);}
   // One batch per ten boxes, each box owned by a range, as building batches are.
   const batch=new THREE.Group();
   for(let i=0;i<150;i+=10){
    const parts=root.children.slice(i,i+10).map(m=>{m.updateMatrix();return m.geometry.toNonIndexed().applyMatrix4(m.matrix);});
    const size=parts[0].attributes.position.count,g=new THREE.BufferGeometry();
    for(const name of ['position','normal'])g.setAttribute(name,new THREE.Float32BufferAttribute(parts.flatMap(q=>[...q.attributes[name].array]),3));
    const mesh=new THREE.Mesh(g,new THREE.MeshStandardMaterial());
    mesh.userData.snapRanges=parts.map((q,j)=>({buildingId:b.id,pieceId:'p'+j,kind:j===3?'roof':'trim',start:j*size,count:size}));
    batch.add(mesh);
   }
   while(batch.children.length)root.add(batch.children[0]);
   root.scale.setScalar(FT);return root;};
  const start=seed,quick=make();seed=start;const exact=make();
  writeWeatherOpen(quick,fast);writeWeatherOpen(exact,slow);
  quick.children.forEach((mesh,i)=>{const other=exact.children[i],A=written.get(mesh),B=written.get(other);
   assert.deepEqual([...mesh.geometry.attributes.position.array],[...other.geometry.attributes.position.array],'mesh '+i+' keeps its vertices');
   assert.deepEqual([...mesh.geometry.attributes.weatherOpen.array],[...other.geometry.attributes.weatherOpen.array],'mesh '+i+' exposure');
   assert.deepEqual([...A.base],[...B.base]);assert.deepEqual([...A.faces],[...B.faces],'mesh '+i+' indoor witness');
   const boxes=s=>[...s.rangeBounds].map(([k,v])=>[k,v.indoor,v.box.min.toArray(),v.box.max.toArray()]);
   assert.deepEqual(boxes(A),boxes(B),'mesh '+i+' owner bounds');
   if(B.base.some(v=>v>0))open++;});
  proven+=calls;
  assert.equal(fast.boxIndoor(new THREE.Box3()),null,'empty bounds cannot certify a mesh');
  assert.equal(fast.boxIndoor(new THREE.Box3(new THREE.Vector3(NaN,0,0),new THREE.Vector3(1,1,1))),null,
    'nonfinite bounds cannot certify a mesh');
  assert.equal(prove.call({staticOpen(){}},new THREE.Box3(new THREE.Vector3(1,1,-2),new THREE.Vector3(1.1,1.1,-1.9))),null,'a custom sampler keeps its own answers');
 }
 assert.ok(proven>60,'many boxes are proven indoors: '+proven);assert.ok(tall>5,'some above the lowest roof: '+tall);assert.ok(open>60,'and many see the sky: '+open);
});
await test('indoor_box_declines_at_a_low_awning_and_slab_edges',()=>{
 const outline=[[0,0],[12,0],[12,12],[0,12]], b={id:'b',position:[0,0],rooms:[],walls:[],
  levels:[{id:'ground',elevation:0,ceiling:9,outline},{id:'upper',elevation:9,ceiling:8,outline}]};
 const panel=(x0,z0,x1,z1,left,right)=>[x0,z0,left,x1,z0,right,x1,z1,right,x0,z0,left,x1,z1,right,x0,z1,left];
 const cover=createSkyCover({buildings:[b]},new Map([['b',{
  coverPositions:panel(-2,2,3,8,4,5),slabPositions:panel(-2,2,0,8,9,9)}]]));
 const point=(x,y,z)=>new THREE.Vector3(x*FT,y*FT,-z*FT);
 const box=(x0,y0,z0,x1,y1,z1)=>new THREE.Box3().setFromPoints([point(x0,y0,z0),point(x1,y1,z1)]);
 const under=box(1,1,3,2,3,7), through=box(1,3,3,2,10,7), edge=box(-.2,2,3,.2,3,4);
 assert.notEqual(cover.boxIndoor(under),null);
 assert.equal(cover.boxIndoor(through),null,'a range crossing the awning and floor must sample');
 assert.equal(cover.boxIndoor(edge),null,'the upper slab meets the edge of the indoor footprint');
 assert.equal(cover.staticOpen(...point(1,2,4).toArray()),0);
 assert.equal(cover.staticOpen(...point(1,7,4).toArray()),1);
});
await test('owner_regrouped_cover_keeps_cold_yard_clip_bytes',()=>{
 for(const receiver of ['terrain','hardscape','porch','deck']){
 const b={id:'b',position:[0,0],levels:[],rooms:[],walls:[],roof:{sections:[]}};
 const rectangle=(x0,z0,x1,z1,h)=>[x0,z0,h,x1,z0,h,x1,z1,h,x0,z0,h,x1,z1,h,x0,z1,h];
 const roof=[...rectangle(0,0,4,5,8),...rectangle(3,3,9,7,9)];
 const slab=[...rectangle(1,-2,6,1,3),...rectangle(7,4,11,9,4)];
 const cover=(r,s)=>createSkyCover({buildings:[b]},new Map([['b',{coverPositions:r,slabPositions:s}]]));
 const make=()=>{
  let geometry=new THREE.PlaneGeometry(6,6).rotateX(-Math.PI/2).translate(1,0,-1);
  const building=receiver==='porch'||receiver==='deck';
  if(building)geometry=geometry.toNonIndexed();
  const mesh=new THREE.Mesh(geometry,new THREE.MeshStandardMaterial());
  if(building)mesh.userData.snapRanges=[{buildingId:'b',pieceId:receiver,kind:receiver,start:0,count:geometry.attributes.position.count}];
  const root=new THREE.Group().add(mesh);if(!building)root.userData.yardPart=receiver;return root;
 };
 const coldCover=cover(roof,slab),cold=make();writeWeatherOpen(cold,coldCover);
  const clipped=cold.children[0].geometry;
  assert.ok((clipped.index?.count||clipped.attributes.position.count)>6,receiver+' crosses drip lines and is clipped');
 const reverse=a=>Array.from({length:a.length/9},(_,i)=>a.slice(i*9,i*9+9)).reverse().flat();
 const live=make();writeWeatherOpen(live,coldCover);
 for(const next of [cover(reverse(roof),slab),cover(roof,reverse(slab)),cover(reverse(roof),reverse(slab))]){
  const fresh=make();writeWeatherOpen(fresh,next);writeWeatherOpen(live,next);
  const edges=c=>c.clipEdges().outer.map(e=>JSON.stringify(e)).sort();
  assert.deepEqual(edges(next),edges(coldCover),'owner regrouping keeps the same drip lines');
  for(const root of [fresh,live]){
   const actual=root.children[0].geometry,expected=cold.children[0].geometry;
   assert.deepEqual(actual.index&&[...actual.index.array],expected.index&&[...expected.index.array],receiver+' indices keep exact cold bytes');
   for(const name of ['position','normal','uv','weatherOpen'])
    assert.deepEqual([...actual.attributes[name].array],[...expected.attributes[name].array],receiver+' '+name+' keeps exact cold bytes');
   if(receiver==='porch'||receiver==='deck')assert.deepEqual(root.children[0].userData.snapRanges,cold.children[0].userData.snapRanges,receiver+' ranges keep exact cold bytes');
  }
 }
 }
});
await test('incremental_drip_graph_equals_cold_for_disconnected_and_joining_components',async()=>{
 const {buildingRoofMesh}=await import(file('static/twin/sky/eave_streams.js'));
 const building=(id,x)=>({id,position:[x,0],levels:[{id:'L1',elevation:0,ceiling:8,outline:[[0,0],[12,0],[12,12],[0,12]]}],
  rooms:[],walls:[],roof:{sections:[{id:'r',kind:'flat',rect:[0,0,12,12],plate:8,overhang:.5}]}});
 let p={buildings:[building('left',0),building('right',40)]};
 const left=buildingRoofMesh(p.buildings[0]);
 const snapshots=()=>new Map(p.buildings.map((b,i)=>[b.id,{coverPositions:(i?buildingRoofMesh(b):left).positions,slabPositions:[]}]));
 let roofs=snapshots(),cover=createSkyCover(p,roofs);
 const make=()=>{const root=new THREE.Group(),mesh=new THREE.Mesh(new THREE.PlaneGeometry(24,10).rotateX(-Math.PI/2).translate(8,0,-2),new THREE.MeshStandardMaterial());
  mesh.userData.kind='porch';root.add(mesh);return root;};
 const live=make();writeWeatherOpen(live,cover);
 const edges=c=>c.clipEdges().outer.map(e=>JSON.stringify(e)).sort();
 for(const [x,plate] of [[41,8],[41,9],[12,8],[11.5,8],[40,8]]){
  p=structuredClone(p);p.buildings[1].position[0]=x;p.buildings[1].roof.sections[0].plate=plate;
  roofs=snapshots();cover=createSkyCover(p,roofs);writeWeatherOpen(live,cover);
  const copied=new Map([...roofs].map(([id,s])=>[id,{coverPositions:s.coverPositions.slice(),slabPositions:[]} ]));
  const coldCover=createSkyCover(p,copied),cold=make();writeWeatherOpen(cold,coldCover);
  assert.deepEqual(edges(cover),edges(coldCover),'exact cold edge graph after move/height/join');
  const a=live.children[0].geometry,b=cold.children[0].geometry;
  for(const name of ['position','normal','uv','weatherOpen'])assert.deepEqual([...a.attributes[name].array],[...b.attributes[name].array],name+' after reclip');
 }
});
await test('cancelled_edge_preparation_retries_the_reused_graph_exactly',async()=>{
 const previous=createSkyCover(plan);previous.clipEdges();
 const next=createSkyCover(plan,null,previous),empty=new THREE.Group();
 let current=true,paused=false,edgeSlices=0,edgeYields=0;
 assert.equal(await writeWeatherOpenSliced(empty,next,1,null,{budget:0,prepareEdges:true,
  isCurrent:()=>current,isPaused:()=>paused,
  onSlice:r=>{if(r.phase==='edges'){edgeSlices++;paused=true;}},
  yieldFrame:async()=>{if(edgeSlices){edgeYields++;assert.ok(paused,'gesture pauses graph work');paused=false;current=false;}}}),false);
 assert.equal(edgeSlices,1,'new revision cancels a partial graph');assert.equal(edgeYields,1);
 assert.equal(await writeWeatherOpenSliced(empty,next,1,null,{prepareEdges:true}),true);
 assert.deepEqual(next.clipEdges(),createSkyCover(plan).clipEdges(),'cancelled graph retries exactly');
});
await test('retained_duplicate_raw_edges_keep_each_source_and_detect_removed_copies',async()=>{
 registerHooks({load(url,ctx,next){
  const loaded=next(url,ctx);
  return url.endsWith('/sky_cover.js?edge-retention')?{...loaded,source:String(loaded.source)+'\nexport {retainedEdgePieces,packPieces};'}:loaded;
 }});
 const {retainedEdgePieces,packPieces}=await import(file('static/twin/sky/sky_cover.js')+'?edge-retention');
 const edge={ax:0,az:0,bx:2,bz:0},other={ax:20,az:0,bx:22,bz:0};
 const raw=[edge,edge,other],pieces=raw.map((e,source)=>({a:[e.ax,e.az],b:[e.bx,e.bz],tx:1,tz:0,nx:0,nz:1,len:2,coverX:e.ax,coverZ:0,source,highY:3}));
 const reuse={raw:new Float64Array(raw.flatMap(e=>[e.ax,e.az,e.bx,e.bz])),pieces:packPieces(pieces),dirty:[[19,23,-1,1]]};
 const retained=retainedEdgePieces(raw,reuse,()=>4);
 assert.deepEqual(retained.pieces.map(p=>p.source),[0,1],'duplicate old sources retain distinct new sources');
 assert.deepEqual(retained.affected,[false,false,true]);
 const dirtyDuplicates=retainedEdgePieces(raw,{...reuse,dirty:[[-1,3,-1,1]]},()=>4);
 assert.deepEqual(dirtyDuplicates.affected,[true,true,false],'both duplicate sources recompute when dirty');
 assert.deepEqual(dirtyDuplicates.pieces.map(p=>p.source),[2]);
 const reordered=retainedEdgePieces([other,edge,edge],reuse,()=>4);
 assert.deepEqual(reordered.pieces.map(p=>p.source),[1,2],'source matching follows reordered duplicate occurrences');
 const removed=retainedEdgePieces([edge,other],reuse,()=>4);
 assert.equal(removed.affected[0],true,'removing one duplicate dirties the surviving source for recomputation');
});
await test('deferred_yard_branch_receives_the_same_final_exposure',()=>{
 const cover=createSkyCover(plan),root=new THREE.Group(),yard=new THREE.Group();root.add(yard);
 const mesh=new THREE.Mesh(new THREE.BoxGeometry(1,1,1),new THREE.MeshStandardMaterial());yard.add(mesh);
 let syncs=0;yard.userData.syncBakeCover=()=>syncs++;
 writeWeatherOpen(root,cover,1,null,{exclude:yard});assert.equal(syncs,0);assert.equal(mesh.geometry.attributes.weatherOpen,undefined);
 writeWeatherOpen(yard,cover);assert.equal(syncs,1);assert.ok(mesh.geometry.attributes.weatherOpen);
});
await test('patch_retains_owner_history_and_resamples_only_dirty_ranges',async()=>{
 const {retainWeatherRanges}=await import(file('static/twin/sky/sky_cover.js'));
 const make=()=>{
  const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute([0,0,0,1,0,0,0,0,1, 20,0,0,21,0,0,20,0,1, 40,0,0,41,0,0,40,0,1],3));
  const mesh=new THREE.Mesh(g,new THREE.MeshStandardMaterial());mesh.userData.kind='room';
  mesh.userData.snapRanges=['edited','reader','reader'].map((pieceId,i)=>({buildingId:'b',pieceId,kind:'room',start:i*3,count:3}));
  return new THREE.Group().add(mesh);
 };
 const root=make(),mesh=root.children[0],p={buildings:[]},cover=createSkyCover(p);
 writeWeatherOpen(root,cover);
 const retain=retainWeatherRanges(mesh,new Set(['b:edited'])),old=mesh.geometry;
 mesh.geometry=old.clone();mesh.geometry.attributes.position.setY(0,1);mesh.geometry.attributes.position.needsUpdate=true;
 retain();old.dispose();
 let samples=0;const sample=cover.staticOpen;cover.staticOpen=(...args)=>{samples++;return sample(...args);};
 writeWeatherOpen(root,cover);assert.equal(samples,3,'only replaced owner sampled after buffer replacement');
 const before=Array.from(mesh.geometry.attributes.weatherOpen.array);
 // A slab change covers an unpatched receiver. Its retained base samples must
 // still be valid when the slab leaves again on the following edit.
 const roofPlan={buildings:[{id:'b',position:[0,0],levels:[{id:'L1',elevation:0,ceiling:10,outline:[[60,0],[61,0],[61,1],[60,1]]}],rooms:[],walls:[],roof:{sections:[]}}]};
 const slab=[19/FT,1/FT,3/FT,22/FT,1/FT,3/FT,19/FT,-2/FT,3/FT,22/FT,1/FT,3/FT,22/FT,-2/FT,3/FT,19/FT,-2/FT,3/FT];
 for(const positions of [slab,[]]){
  const next=createSkyCover(roofPlan,new Map([['b',{coverPositions:[],slabPositions:positions}]]));
  const rebuilt=make();rebuilt.children[0].geometry.attributes.position.setY(0,1);
  rebuilt.children[0].geometry.attributes.position.needsUpdate=true;
  writeWeatherOpen(rebuilt,next,1,root);
  writeWeatherOpen(root,next);
  const cold=make();cold.children[0].geometry.attributes.position.setY(0,1);writeWeatherOpen(cold,createSkyCover(roofPlan,new Map([['b',{coverPositions:[],slabPositions:positions}]])));
  assert.deepEqual([...mesh.geometry.attributes.weatherOpen.array],[...cold.children[0].geometry.attributes.weatherOpen.array],'unpatched changed-cover receiver equals cold');
  assert.deepEqual([...rebuilt.children[0].geometry.attributes.weatherOpen.array],[...cold.children[0].geometry.attributes.weatherOpen.array],'a new attribute receives retained range values as well as sample history');
 }
 assert.deepEqual([...mesh.geometry.attributes.weatherOpen.array],before,'removed cover restores exposure from retained static samples');
});
await test('pending_owner_debt_does_not_mask_full_buffer_or_instance_edits',()=>{
 for(const mode of ['full-buffer','cleared-ranges','instanced']){
  const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute([0,0,0,1,0,0,0,0,1,20,0,0,21,0,0,20,0,1],3));
  const mesh=mode==='instanced'?new THREE.InstancedMesh(g,new THREE.MeshStandardMaterial(),2):new THREE.Mesh(g,new THREE.MeshStandardMaterial());
  mesh.userData.kind='room';mesh.userData.snapRanges=[{buildingId:'b',pieceId:'edited',kind:'room',start:0,count:3},{buildingId:'b',pieceId:'kept',kind:'room',start:3,count:3}];
  const root=new THREE.Group().add(mesh),cover=createSkyCover({buildings:[]});
  cover.staticOpen=(_x,y)=>y<1?1:0;writeWeatherOpen(root,cover);
  if(mode==='instanced')written.get(mesh).invalid=new Uint8Array([1,0]);
  else {const retain=retainWeatherRanges(mesh,new Set(['b:edited']));mesh.geometry=g.clone();retain();}
  const position=mesh.geometry.attributes.position;
  position.setY(mode==='instanced'?0:3,2);position.needsUpdate=true;
  if(mode==='cleared-ranges'){position.addUpdateRange(9,3);position.clearUpdateRanges();}
  let samples=0;const sample=cover.staticOpen;cover.staticOpen=(...a)=>{samples++;return sample(...a);};
  writeWeatherOpen(root,cover);
  assert.equal(samples,mode==='instanced'?2:6,mode+' resamples every vertex when bounds of the edit are unknown');
  if(mode!=='instanced')assert.equal(mesh.geometry.attributes.weatherOpen.getX(3),0,'the moved retained vertex receives its new exposure');
 }
});
await test('atlas_receiver_prepares_both_drip_graphs_through_sliced_steps',async()=>{
 const b={id:'b',position:[0,0],levels:[],rooms:[],walls:[],roof:{sections:[]}};
 const rectangle=x=>[x,0,8,x+4,0,8,x+4,4,8,x,0,8,x+4,4,8,x,4,8];
 const cover=x=>createSkyCover({buildings:[b]},new Map([['b',{coverPositions:rectangle(x),slabPositions:[]}]]));
 const previous=cover(0),next=cover(1),root=new THREE.Group();
 const mesh=new THREE.Mesh(new THREE.PlaneGeometry(6,6).rotateX(-Math.PI/2).translate(1,0,-1),new THREE.MeshStandardMaterial());
 mesh.userData.kind='porch';root.add(mesh);writeWeatherOpen(root,previous);
 mesh.geometry=mesh.geometry.clone();mesh.geometry.setAttribute('lmRoom',new THREE.Float32BufferAttribute(new Float32Array(mesh.geometry.attributes.position.count),1));
 const original=next.edgeSteps;let prepared=false,yields=0;
 next.edgeSteps=function*(){yields++;yield 'atlas-edge-checkpoint';yield* original();prepared=true;};
 const read=next.clipEdges;next.clipEdges=(...a)=>{assert.ok(prepared,'no synchronous graph read before sliced preparation');return read(...a);};
 assert.equal(await writeWeatherOpenSliced(root,next,1,null,{budget:0,yieldFrame:async()=>{}}),true);
 assert.ok(yields>0,'atlas-bound receiver uses edgeSteps');
 const cold=new THREE.Group().add(new THREE.Mesh(new THREE.PlaneGeometry(6,6).rotateX(-Math.PI/2).translate(1,0,-1),mesh.material));
 cold.children[0].userData.kind='porch';writeWeatherOpen(cold,cover(1));
 for(const name of ['position','weatherOpen'])assert.deepEqual([...mesh.geometry.attributes[name].array],[...cold.children[0].geometry.attributes[name].array],name+' atlas recut equals cold');
});
await test('rotated real roof overhang, .6 metre edge, indoor volume and upward roof faces',()=>{
 const cover=createSkyCover(plan);
 close(cover.open(...world(5,5,1)),0);close(cover.open(...world(-1,5,0)),0);
 close(cover.open(...world(-2-.3/FT,5,0)),.5);close(cover.open(...world(-2-.6/FT,5,0)),1);
 close(cover.open(...world(5,5,30)),1);
 const roof=cover.roofHeight(...world(5,5,0));assert.ok(roof>10*FT);
 close(cover.open(world(5,5,0)[0],roof,world(5,5,0)[2],true),1);
 assert.equal(cover.blocked(...world(5,5,1)),true);assert.equal(cover.blocked(...world(5,5,30)),false);
});
await test('attribute survives merge, visibility collapse/restore, transforms and instance ownership',()=>{
 const cover=createSkyCover(plan),root=new THREE.Group(),mat=new THREE.MeshStandardMaterial(),shared=new THREE.BoxGeometry(.1,.1,.1);
 for(const [i,point] of [world(5,5,1),world(30,30,1)].entries()){
  const o=new THREE.Mesh(shared,mat);o.position.fromArray(point);o.userData.pieceId='p'+i;root.add(o);
 }
 writeWeatherOpen(root,cover);mergeStatic(root);
 const o=root.children[0],a=o.geometry.attributes.weatherOpen;assert.ok(a);
 const before=Array.from(a.array);assert.ok(before.includes(0)&&before.includes(1));
 const vis=createPieceVisibility();vis.set(['p0'],[]);vis.apply(root);assert.deepEqual(Array.from(a.array),before);
 vis.restore();assert.deepEqual(Array.from(a.array),before);
 const g=new THREE.BoxGeometry(.1,.1,.1),inst=new THREE.InstancedMesh(g,mat,2);
 inst.setMatrixAt(0,new THREE.Matrix4().makeTranslation(...world(5,5,1)));
 inst.setMatrixAt(1,new THREE.Matrix4().makeTranslation(...world(30,30,1)));root.add(inst);writeWeatherOpen(inst,cover);
 assert.ok(inst.geometry.attributes.weatherOpen.isInstancedBufferAttribute);
 assert.deepEqual(Array.from(inst.geometry.attributes.weatherOpen.array),[0,1]);
});
await test('actual upper slab triangles cover outside the footprint, with an open deck beside them',()=>{
 const p={buildings:[{id:'b',levels:[{id:'L1',elevation:0,ceiling:8,outline:[[0,0],[2,0],[2,2],[0,2]]}],walls:[],rooms:[]}]};
 const cover=createSkyCover(p,new Map([['b',{coverPositions:[],slabPositions:[10,0,10,20,0,10,10,10,10]}]]));
 close(cover.open(12*FT,2*FT,-2*FT),0);close(cover.open(25*FT,2*FT,-2*FT),1);close(cover.open(12*FT,11*FT,-2*FT),1);
 close(cover.open(NaN,0,0),0);
 const surface={coverPositions:[],slabPositions:[10,0,10,20,0,10,10,10,10]},roofs=new Map([['b',surface]]);
 const object=new THREE.Mesh(new THREE.BoxGeometry(.05,.05,.05),new THREE.MeshStandardMaterial());object.position.set(12*FT,2*FT,-2*FT);
 const before=createSkyCover(p,roofs);writeWeatherOpen(object,before);const attribute=object.geometry.attributes.weatherOpen;
 assert.ok(attribute.array.every(v=>v===0));
 surface.slabPositions=[30,0,10,40,0,10,30,10,10];const after=createSkyCover(p,roofs);
 assert.equal(after.staticKey,before.staticKey,'moving only a slab retains the static roof cache');
 writeWeatherOpen(object,after);assert.equal(object.geometry.attributes.weatherOpen,attribute);
 assert.ok(attribute.array.every(v=>v===1),'a moved slab uncovers an unchanged receiver through the cache');
});
await test('household floors, rugs, sofa, stairs, walls and porch are dry; deck, lawn and roof open',async()=>{
 const {rememberImport}=await import(file('static/twin/twin_library.js'));
 const poolHouse=input.plan.buildings.find(b=>b.id==='pool-house'),room=poolHouse.rooms.find(r=>r.kind!=='porch'&&r.state!=='ghost');
 const asset='import-'+'a'.repeat(32),vertices=new Float32Array([-.3,0,-.2,.3,0,-.2,0,.4,.2]);
 const doc={asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],meshes:[{primitives:[{attributes:{POSITION:0}}]}],
  buffers:[{uri:'mesh.bin',byteLength:36}],
  bufferViews:[{buffer:0,byteOffset:0,byteLength:36}],accessors:[{bufferView:0,componentType:5126,count:3,type:'VEC3',min:[-.3,0,-.2],max:[.3,.4,.2]}]};
 rememberImport({id:asset,model:'model.gltf',files:{'model.gltf':true,'mesh.bin':true}});
 const previousFetch=globalThis.fetch;globalThis.ProgressEvent=class {constructor(type,values){this.type=type;Object.assign(this,values);}};
 globalThis.fetch=async request=>{const url=String(typeof request==='string'?request:request.url);
  return url.includes('/'+asset+'/')?new Response(url.includes('mesh.bin')?Buffer.from(vertices.buffer):JSON.stringify(doc),{status:200}):previousFetch(request);
 };
 poolHouse.items=[{id:'sky-sofa',asset,host:{floor:room.id,u:.45,v:.45}},{id:'sky-rug',asset,host:{floor:room.id,u:.55,v:.55},scale_axes:[1,.01,1]}];
 const twin=buildTwin(input.plan,input.kit,'high',{viewing:true});await twin.ready;
 globalThis.fetch=previousFetch;
 for(const id of ['sky-sofa','sky-rug']){
  const objects=twin.pieces.get('pool-house:'+id);assert.ok(objects?.length,`real imported ${id} rendered`);
  let samples=0;for(const o of objects)for(const r of o.userData.snapRanges||[{start:0,count:o.geometry.attributes.position.count,pieceId:id}])
   if(r.pieceId===id)for(let i=r.start;i<r.start+r.count;i++){close(o.geometry.attributes.weatherOpen.getX(i),0);samples++;}
  assert.ok(samples>0);
 }
 const yard=await buildYard(input.plan,input.kit,'low',{skyCover:twin.skyCover});
 const porch=poolHouse.rooms.find(r=>r.kind==='porch');assert.ok(porch);
 assert.ok(twin.skyCover);let indoor=0,roofs=0,openYard=0,openDeck=0,openLawn=0;const evidence={};
 twin.root.updateMatrixWorld(true);
 twin.root.traverse(o=>{
  if(!o.isMesh||o.layers.isEnabled(31)||!o.geometry.attributes.position)return;
  const attr=o.geometry.attributes.weatherOpen;assert.ok(attr,`attribute on ${o.name}/${o.material?.name}`);
  const pos=o.geometry.attributes.position,norm=o.geometry.attributes.normal;
  for(const r of o.userData.snapRanges||[{start:0,count:pos.count,...o.userData}]){
   let zero=0,one=0;
   for(let i=r.start;i<r.start+r.count;i++){
    const p=new THREE.Vector3().fromBufferAttribute(pos,i).applyMatrix4(o.matrixWorld),v=attr.getX(i);
    assert.ok(Number.isFinite(v)&&v>=0&&v<=1);if(v===0)zero++;if(v===1)one++;
    if(r.buildingId==='pool-house'&&r.kind==='room'&&r.pieceId===porch.id)close(v,0);
    if(twin.skyCover.interior(p.x,p.y,p.z)&&r.kind!=='roof'){close(v,0);indoor++;}
    if(r.kind==='roof'&&norm?.getY(i)>.55&&v===1)roofs++;
   }
   if(zero)evidence[`${r.buildingId}:${r.kind}:${r.pieceId}:${r.part||''}`]=zero;
  }
 });
 yard.group.traverse(o=>{if(o.isMesh){const a=o.geometry.attributes.weatherOpen;assert.ok(a);for(let i=0;i<a.count;i++){
  const v=a.getX(i);assert.ok(Number.isFinite(v)&&v>=0&&v<=1);if(v===1){openYard++;
   if(['lawn','terrain_lawn'].includes(o.material?.name))openLawn++;
   if((o.userData.snapRanges||[]).some(r=>r.kind==='hardscape'&&i>=r.start&&i<r.start+r.count))openDeck++;
  }
 }}});
 assert.ok(indoor>100);assert.ok(roofs>10);assert.ok(openYard>100);
 assert.ok(openDeck>0,'open household paving receives weather');assert.ok(openLawn>0,'open lawn receives weather');
 assert.ok(Object.keys(evidence).some(k=>k.startsWith('pool-house:stair:')));
 assert.ok(Object.keys(evidence).some(k=>k.startsWith('pool-house:room:'+porch.id)));
 const {heightAt}=await import(file('static/twin/twin_roof.js'));
 const {buildingBase,buildingFootprint,inPolygon}=await import(file('static/twin/twin_ground.js'));
 let extensionSamples=0;
 for(const b of input.plan.buildings){const p=twin.roofSurfaces.get(b.id).coverPositions,angle=(b.rotation||0)*Math.PI/180;
  for(let i=0;i<p.length;i+=9){const x=(p[i]+p[i+3]+p[i+6])/3,y=(p[i+1]+p[i+4]+p[i+7])/3,h=(p[i+2]+p[i+5]+p[i+8])/3;
   if(heightAt(b.roof.sections,x,y)!==null||inPolygon(buildingFootprint(b),x,y))continue;
   const wx=((b.position?.[0]||0)+x*Math.cos(angle)-y*Math.sin(angle))*FT,wz=-((b.position?.[1]||0)+x*Math.sin(angle)+y*Math.cos(angle))*FT;
   close(twin.skyCover.open(wx,(buildingBase(input.plan,b)+h)*FT-.1,wz),0);extensionSamples++;
  }
 }
 assert.ok(extensionSamples>0,'real generated awnings cover points outside section roofs and building footprints');
 console.log('SKY_COVER_HOUSEHOLD',JSON.stringify({indoor,roofs,openYard,openDeck,openLawn,extensionSamples,pieces:Object.keys(evidence).length,poolHouse:Object.fromEntries(Object.entries(evidence).filter(([k])=>k.startsWith('pool-house:')&&!k.includes('opening:')))}));
 yard.group.userData.releasePlants?.();
});
await test('all weather terms use exposure, fallback is 1, keys and budgets stay fixed',()=>{
 const scene=new THREE.Scene(),m=new THREE.MeshStandardMaterial(),o=new THREE.Mesh(new THREE.BoxGeometry(),m);scene.add(o);
 const layer=installWeatherSurface(scene);layer.prepare();assert.equal(m.defaultAttributeValues.weatherOpen[0],1);
 const renderer=new Renderer();renderer.toneMapping=THREE.ACESFilmicToneMapping;const cache=programs(renderer),keys=[];
 for(const weather of [{neutral:true},{precip:'rain',rate:1,wetness:1,puddles:1},{precip:'snow',snow_cm:8}]){
  layer.update(weather,2);const shader=programSource(renderer,cache,scene,o,makeLights());keys.push(shader.key);
  assert.ok(shader[2].includes('vWeatherOpen'));assert.ok(!/uniform\s+\w+\s+weatherOpen/.test(shader[2]));
  assert.ok(shader[2].includes('weatherExposure('));
  for(const term of ['weatherWet=weatherExposure(weatherSurface.x,vWeatherOpen)',
    'weatherS=weatherExposure(weatherSnow(weatherUp,weatherSurface.y,weatherEdgeValue),vWeatherOpen)',
    'weatherP=weatherExposure(weatherPuddle(weatherUp,weatherSurface.z,weatherEdgeValue),vWeatherOpen)',
    'weatherRingWeight=smoothstep(.9,.98,weatherUp)*weatherExposure(1.0,vWeatherOpen)',
    'if(weatherRingWeight>0.0)weatherSlope=weatherRipple(vWeatherWorld.xz)*weatherRingWeight'])assert.ok(shader[2].includes(term),term);
 }
 assert.equal(new Set(keys).size,1);
 o.geometry.setAttribute('weatherOpen',new THREE.Float32BufferAttribute(new Float32Array(o.geometry.attributes.position.count),1));
 assert.equal(programSource(renderer,cache,scene,o,makeLights()).key,keys[0],'attribute presence and covered values do not change program keys');
 o.geometry.attributes.weatherOpen.array.fill(1);
 assert.equal(programSource(renderer,cache,scene,o,makeLights()).key,keys[0],'open values keep the same program');
 const body=WEATHER_GLSL.match(/float weatherExposure\(float value, float openSky\) \{([\s\S]*?)\n\}/)[1];
 const exposure=new Function('clamp',`return (value,openSky)=>{${body}}`)((v,a,b)=>Math.max(a,Math.min(b,v)));
 for(const value of [0,.1,.5,1]){close(exposure(value,0),0);close(exposure(value,1),value);close(exposure(value,.5),value*.5);}
 layer.dispose();
});
await test('editor rebuildLevel and settle regenerate exposure after a hosted item moves outdoors',async()=>{
 const el=new Element();el.closest=selector=>selector==='.editor-shell'?el:null;
 const v=await mountTwin(el,{plan:structuredClone(input.plan),kit:input.kit,tier:'low',bake:false});
 const values=()=>{const out=[];v.scene.traverse(o=>{
  for(const r of o.userData.snapRanges||[])if(r.pieceId==='sky-sofa')for(let i=r.start;i<r.start+r.count;i++)out.push(o.geometry.attributes.weatherOpen.getX(i));
  if(o.userData.pieceId==='sky-sofa'&&!o.userData.snapRanges&&o.geometry?.attributes.weatherOpen)out.push(...o.geometry.attributes.weatherOpen.array);
 });return out;};
 assert.ok(values().length);assert.ok(values().every(x=>x===0));
 const flat=structuredClone(v.plan),b=flat.buildings.find(b=>b.id==='pool-house'),item=b.items.find(i=>i.id==='sky-sofa');
 item.host={ground:true,at:[200,200]};
 v.rebuildLevel(b.id,b.levels[0].id,flat,{items:['sky-sofa']});
 assert.ok(values().every(x=>x===1));
 const inside=structuredClone(flat);inside.buildings.find(building=>building.id===b.id).items.find(i=>i.id==='sky-sofa').host=input.plan.buildings.find(b=>b.id==='pool-house').items[0].host;
 await v.settle(inside,{buildingId:b.id,levelId:b.levels[0].id,touched:{items:['sky-sofa']}});
 assert.ok(values().length);assert.ok(values().every(x=>x===0));
 const yard=v.scene.getObjectByName('yard'),snapshot=[];
 yard.traverse(o=>{if(o.geometry?.attributes.weatherOpen)snapshot.push([o,Array.from(o.geometry.attributes.weatherOpen.array)]);});
 const roofPlan=structuredClone(v.plan),roof=roofPlan.buildings.find(building=>building.id===b.id).roof.sections[0];
 roof.overhang=(roof.overhang||0)+4;
 await v.rebuild(roofPlan);
 assert.equal(v.scene.getObjectByName('yard'),yard,'a roof edit reuses the existing yard');
 assert.ok(snapshot.some(([o,values])=>values.some((x,i)=>x!==o.geometry.attributes.weatherOpen.getX(i))),'reused yard receives the edited roof cover');
 v.dispose();
});
await test('coverTop is exactly where blocked starts, on the real household',()=>{
 const cover=createSkyCover(input.plan);let covered=0,open=0,checked=0;
 let seed=7;const rnd=()=>(seed=(seed*16807)%2147483647)/2147483647;
 const f=cover.heightField();const [x0,z0,x1,z1]=f.bounds;
 for(let i=0;i<4000;i++){
  const x=x0+rnd()*(x1-x0),z=z0+rnd()*(z1-z0),top=cover.coverTop(x,z);
  for(const y of [top-.05,top+.05,rnd()*12]){
   if(!Number.isFinite(y))continue;checked++;
   const blocked=cover.blocked(x,y,z),expected=Number.isFinite(top)&&y<top-.002;
   assert.equal(blocked,expected,`blocked(${x},${y},${z}) ${blocked} but coverTop ${top}`);
   blocked?covered++:open++;
  }
 }
 assert.ok(covered>500&&open>500,`both covered and open points were sampled (${covered}/${open})`);
 const i=Math.floor(f.width/2),j=Math.floor(f.height/2),cx=x0+(i+.5)*f.cell,cz=z0+(j+.5)*f.cell,t=cover.coverTop(cx,cz);
 close(f.data[j*f.width+i],Number.isFinite(t)?t-.002:-1e4);
 console.log(`  coverTop agrees with blocked at ${checked} points; field ${f.width}x${f.height} @ ${f.cell} m`);
});
await test('falling particles cull below cover on the GPU, with no per-drop CPU work',()=>{
 const p=createPrecipitation(new THREE.Scene(),{random:()=>.5});p.setPlan(plan);
 assert.equal(p.objects.rain.geometry.attributes.precipOpen,undefined,'no per-drop open attribute is uploaded');
 const camera=new THREE.PerspectiveCamera();camera.position.fromArray(world(-20,5,6));
 p.update(0,{precip:'rain',rate:1},camera);
 const tex=p.uniforms.precipCover.value,b=p.uniforms.precipCoverBounds.value;
 assert.ok(tex?.isDataTexture&&tex.image.width>1&&tex.image.height>1,'the cover height field is baked while it rains');
 // The shader's lookup, in JS: the texel under an indoor point holds a height above it.
 const [x,y,z]=world(5,5,1),u=(x-b.x)/(b.z-b.x),v=(z-b.y)/(b.w-b.y);
 const h=tex.image.data[(Math.floor(v*tex.image.height)*tex.image.width+Math.floor(u*tex.image.width))*2];
 assert.ok(y<h,`indoor drop is below the baked cover (${y} < ${h})`);
 const [ox,oy,oz]=world(-2-1/FT,5,1),ou=(ox-b.x)/(b.z-b.x),ov=(oz-b.y)/(b.w-b.y);
 const outside=ou<0||ov<0||ou>=1||ov>=1?-1e4:tex.image.data[(Math.floor(ov*tex.image.height)*tex.image.width+Math.floor(ou*tex.image.width))*2];
 assert.ok(oy>outside,'a drop beyond the eave edge stays open');
 const vs=p.objects.rain.material.vertexShader;
 assert.ok(vs.includes('if(precipitationCovered(world))')&&vs.includes('texture2D(precipCover,uv).r'),'the vertex shader culls covered drops');
 const before=tex;p.update(1/60,{precip:'rain',rate:1},camera);assert.equal(p.uniforms.precipCover.value,before,'no rebake per frame');
 p.setPlan(structuredClone(plan));p.update(2/60,{precip:'rain',rate:1},camera);assert.notEqual(p.uniforms.precipCover.value,before,'a new cover rebakes');
 p.dispose();
});
await test('a part moved under the scaled twin root keeps its samples (adoption does not resample)',()=>{
 // Owner startup trace 2026-11-20: reused yard parts were resampled vertex by vertex
 // because the cache compared raw matrices and worldScale, not where vertices land.
 const cover=createSkyCover(plan);let calls=0;const counted={...cover,staticOpen:(...a)=>{calls++;return cover.staticOpen(...a);}};
 const yard=new THREE.Group(),inner=new THREE.Group();inner.position.set(3,0,-7);inner.rotation.y=.4;yard.add(inner);
 const mesh=new THREE.Mesh(new THREE.PlaneGeometry(60,60,8,8).rotateX(-Math.PI/2),new THREE.MeshStandardMaterial());
 mesh.position.set(-4,0,2);inner.add(mesh);
 writeWeatherOpen(yard,counted,FT);const first=calls,values=Array.from(mesh.geometry.attributes.weatherOpen.array);
 assert.ok(first>0,'the build samples every vertex');
 const twinRoot=new THREE.Group();twinRoot.scale.setScalar(FT);const site=new THREE.Group();twinRoot.add(site);site.add(yard);
 writeWeatherOpen(yard,counted,1);
 assert.equal(calls,first,'same world positions: no resample after adoption');
 assert.deepEqual(Array.from(mesh.geometry.attributes.weatherOpen.array),values,'values kept');
 // A real move still resamples.
 mesh.position.x+=5;writeWeatherOpen(yard,counted,1);assert.ok(calls>first,'a moved mesh resamples');
});
await test('inPolygon answers exactly as before, on edges, vertices and near misses',async()=>{
 const {inPolygon,edgeDistance}=await import(file('static/twin/twin_ground.js'));
 const old=(poly,x,y)=>{let inside=false;for(let i=0,j=poly.length-1;i<poly.length;j=i++){const a=poly[j],b=poly[i];
  if(edgeDistance([x,y],a,b)<1e-9)return true;if((a[1]>y)!==(b[1]>y)&&x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0])inside=!inside;}return inside;};
 const polys=[[[0,0],[10,0],[10,10],[0,10]],[[0,0],[7,1],[9,6],[4,9],[1,5]],[[0,0],[10,0],[10,4],[4,4],[4,10],[0,10]],[[1e-7,0],[3,1e-8],[2,2]]];
 let seed=7;const rand=()=>(seed=(seed*16807)%2147483647)/2147483647;
 let checked=0;
 for(const poly of polys){
  const pts=[];for(const [x,y] of poly)pts.push([x,y],[x+1e-10,y],[x+1e-8,y-1e-8]);
  for(let i=0;i<poly.length;i++){const a=poly[i],b=poly[(i+1)%poly.length];for(const t of [0,.25,.5,1])pts.push([a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t]);}
  for(let k=0;k<400;k++)pts.push([rand()*14-2,rand()*14-2]);
  for(const [x,y] of pts){assert.equal(inPolygon(poly,x,y),old(poly,x,y),`${JSON.stringify(poly)} ${x},${y}`);checked++;}
 }
 assert.ok(checked>1600);
});
await test('paved walkway under a rotated roof edge follows the projected drip line within 0.15 m with bounded vertices',async()=>{
 const {terrainSlabGeometry}=await import(file('static/twin/twin_terrain_mesh.js'));
 const {pathSurfacePolygons}=await import(file('static/twin/path_shapes.js'));
 for(const rot of [0,357.6,20,45]){
  const p={buildings:[{id:'b',position:[10,10],rotation:rot,levels:[{id:'L1',elevation:0,ceiling:10,outline:[[0,0],[20,0],[20,10],[0,10]]}],
   rooms:[],walls:[],roof:{sections:[{id:'r',kind:'gable',rect:[0,0,20,10],plate:10,pitch:4,overhang:2,ridge:'x'}]}}],
   site:{hardscape:[{id:'walk',kind:'path',points:[[4,6],[36,6]],width:6}]}};
  const cover=createSkyCover(p),poly=pathSurfacePolygons(p.site.hardscape[0])[0];
  const geo=terrainSlabGeometry(p,poly,'high',0,.3),before=geo.attributes.position.count;
  const mesh=new THREE.Mesh(geo,new THREE.MeshStandardMaterial()),root=new THREE.Group();
  root.scale.setScalar(FT);root.add(mesh);writeWeatherOpen(root,cover,1);
  const after=mesh.geometry.attributes.position.count;
  assert.ok(after-before<before*.5,`bounded vertex growth at rot=${rot}: ${before}->${after}`);
  const pos=mesh.geometry.attributes.position,norm=mesh.geometry.attributes.normal,open=mesh.geometry.attributes.weatherOpen;
  const tri=[new THREE.Vector3(),new THREE.Vector3(),new THREE.Vector3()];
  let maxErr=0,maxUnderLeak=0;
  for(let i=0;i<pos.count;i+=3){
   if(norm.getY(i)<.9)continue;
   const ov=[open.getX(i),open.getX(i+1),open.getX(i+2)];
   for(let k=0;k<3;k++)tri[k].fromBufferAttribute(pos,i+k).multiplyScalar(FT);
   for(let a=0;a<=4;a++)for(let b=0;b<=4-a;b++){
    const wa=a/4,wb=b/4,wc=(4-a-b)/4;
    const x=wa*tri[0].x+wb*tri[1].x+wc*tri[2].x,y=wa*tri[0].y+wb*tri[1].y+wc*tri[2].y,z=wa*tri[0].z+wb*tri[1].z+wc*tri[2].z;
    const interp=wa*ov[0]+wb*ov[1]+wc*ov[2],exact=cover.open(x,y,z);
    maxErr=Math.max(maxErr,Math.abs(interp-exact));
    if(exact===0)maxUnderLeak=Math.max(maxUnderLeak,interp);
   }
  }
  assert.ok(maxUnderLeak<1e-4,`no under-roof wetting leak at rot=${rot}: ${maxUnderLeak}`);
  assert.ok(maxErr*.6<.15,`wet/open boundary within 0.15 m of projected drip line at rot=${rot}: ${(maxErr*.6).toFixed(4)}m`);
  // Repeated roof edit re-clips cleanly from the base mesh without accumulating vertices.
  const grown=structuredClone(p);grown.buildings[0].roof.sections[0].overhang=4;
  const grownCover=createSkyCover(grown);
  writeWeatherOpen(root,grownCover,1);
  assert.ok(mesh.geometry.attributes.position.count-before<before*.6,'roof edit does not accumulate split vertices');
  // In-place editor deformation updates weatherOpen without reverting to unclipped geometry.
  const deformedGeo=mesh.geometry,dpos=deformedGeo.attributes.position;
  for(let i=0;i<dpos.count;i++)dpos.setZ(i,dpos.getZ(i)+40);
  dpos.needsUpdate=true;
  writeWeatherOpen(root,grownCover,1);
  assert.equal(mesh.geometry,deformedGeo,'in-place deformation keeps deformed geometry');
  assert.ok(Array.from(mesh.geometry.attributes.weatherOpen.array).every(v=>v===1),'deformed open mesh resamples weatherOpen to 1');
  mesh.geometry.dispose();
 }
});
finish();
"""

if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))
    from services.twin_model_bridge import assemble, flatten
    household = json.loads((ROOT / 'tests/fixtures/twin_model/household-2026-11-09.json').read_text(encoding='utf-8'))
    plan = flatten(assemble(household)[0])
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'plan': plan, 'kit': kit}, timeout=180)
    print(output)
    sys.exit(code)
