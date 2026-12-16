"""Execute the lawn raster, half-float wrapper and reference samplers in Node.

All driver inputs and scratch are created by run_node in the system TEMP folder.
Timing includes the owner-house fixture with the twin's generated roof/slab cover.
"""
import sys
import json
import os
import tempfile
from pathlib import Path

from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
PURE_DRIVER = r"""
import {registerHooks} from 'node:module';
import {pathToFileURL} from 'node:url';
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
const input=JSON.parse(readFileSync(process.argv[2]));
const file=p=>pathToFileURL(input.root+'/'+p).href;
registerHooks({resolve(spec,ctx,next){
 if(spec==='three')return {url:file('static/vendor/three-r187/three.module.js'),shortCircuit:true};
 if(spec.startsWith('three/addons/'))return {url:file('static/vendor/three-r187/addons/'+spec.slice(13)),shortCircuit:true};
 return next(spec,ctx);
},load(url,ctx,next){return url.startsWith('file:')&&url.endsWith('.js')?
 {...next(url,{...ctx,format:'module'}),format:'module'}:next(url,ctx);}});
assert.equal(typeof document,'undefined');assert.equal(typeof window,'undefined');
const {rasterLawn,sampleLawn}=await import(file('static/twin/grass_lawn_texture.js'));
const r=rasterLawn({site:{lot:[[0,0],[60,0],[60,40],[0,40]]}});
assert.ok(r.data instanceof Uint16Array);assert.deepEqual(sampleLawn(r,20,20),[8,0,1,1]);
console.log('PASS bare_node_data_path_without_DOM_or_renderer');
"""
DRIVER = PRELUDE + r"""
const THREE = await import('three');
const L = await import(file('static/twin/grass_lawn_texture.js'));
const Y = await import(file('static/twin/yard_grass.js'));
const {groundAt, inPolygon, edgeDistance} = await import(file('static/twin/twin_ground.js'));
const {createSkyCover, writeWeatherOpen} = await import(file('static/twin/sky/sky_cover.js'));
const {PAVER_DEFAULTS} = await import(file('static/twin/paver_layout.js'));
const lawnResults = [];
const lawnTest = (name, fn) => {try {fn(); lawnResults.push(['PASS', name]);} catch(e) {lawnResults.push(['FAIL', name, e.stack]);}};
const square = (x,y,w,h=w) => [[x,y],[x+w,y],[x+w,y+h],[x,y+h]];
const empty = (w=60,h=40) => ({buildings:[],site:{lot:square(0,0,w,h)}});
const near = (a,b,t=1e-6) => assert.ok(Math.abs(a-b)<=t, `${a} != ${b} (tolerance ${t})`);
const centre = (r,x,y) => r.origin.map((o,i) => o+(Math.floor(([x,y][i]-o)/r.texel)+.5)*r.texel);
const fixture = () => ({units:'ft',buildings:[{id:'b',position:[14,14],rotation:25,base:0,
 levels:[{id:'L',elevation:0,ceiling:8,outline:square(0,0,24)}],rooms:[],walls:[],
 porches:[{polygon:square(0,-8,24,8),floor:0}]}],materials:{},site:{lot:square(0,0,110,100),
 terraces:[{id:'pad',polygon:square(65,15,14),height:3,blend:8}],
 hardscape:[{id:'patio',polygon:square(10,62,22,12)},
 {id:'drive',kind:'driveway',polygon:square(0,40,18,12)},
 {id:'deck',kind:'deck',polygon:square(75,38,12)},
 {id:'walk',kind:'path',points:[[38,66],[48,78],[65,74]],width:4,corner:'rounded',radius:3,edging:'curb'}],
 beds:[{id:'bed',polygon:square(85,8,14,9)}],
 pool:{id:'pool',polygon:square(66,60,24,16),coping:1,depth:4,
 features:[{id:'spa',kind:'spa',polygon:square(90,66,8),depth_in:36}]},
 fire_pit:{id:'pit',shape:'round',at:[45,48],radius:3},edges:[],planting:[],furniture:[]}});
// Independent scalar reference, including the current rectangle fast path's
// square margin corners (a Euclidean polygon offset would round those corners).
function distance(p,x,y) {
 if(p.rectangle) {
  const dx=Math.max(p.x0-x,0,x-p.x1),dy=Math.max(p.y0-y,0,y-p.y1);
  return dx||dy ? Math.hypot(dx,dy) : -Math.min(x-p.x0,p.x1-x,y-p.y0,p.y1-y);
 }
 const d=Math.min(...p.polygon.map((a,i)=>edgeDistance([x,y],a,p.polygon[(i+1)%p.len])));
 return (inPolygon(p.polygon,x,y)?-d:d)-p.margin;
}
function covers(plan,spread=1) {return Y.grassCovers(plan).map(p=>Y.prepared(p.polygon,
 p.margin+(p.paver?Y.PAVER_ROOT_MARGIN:p.reach?.24*(spread-1):0)));}
let seed=73921;
const random=()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed/4294967296;};

// Use the same generated roof/slab inputs as the twin, not its fallback roof.
const {buildTwin}=await import(file('static/twin/twin_generator.js'));
const owner=input.owner;
const ownerHouse=buildTwin(owner,{...input.kit,manifest:{}},'high',{viewing:true});
const ownerCover=createSkyCover(owner,ownerHouse.roofSurfaces);
const ownerWithPad=structuredClone(owner);
// The captured owner house has no terraces. Add one isolated 10 ft test pad
// for move/delete/hide checks, leaving the real lot and house unchanged.
if(!ownerWithPad.site.terraces?.length)ownerWithPad.site.terraces=[{id:'edit-pad',polygon:square(65,15,10),height:2,blend:4,
 edges:[{edge:'sharp',wall:{material:'stone',thickness_in:8,above_in:2}}]}];
function edits(p) {
 const pad=p.site.terraces?.[0] || {id:'edit-pad',polygon:square(65,15,10),height:2,blend:4};
 const next=fn=>{const q=structuredClone(p);fn(q);return q;};
 return [
  ['pad_move',next(q=>{if(!q.site.terraces?.length)q.site.terraces=[structuredClone(pad)];q.site.terraces[0].polygon=q.site.terraces[0].polygon.map(([x,y])=>[x+2,y]);}),{}],
  ['pad_add',next(q=>(q.site.terraces??=[]).push({...structuredClone(pad),id:'added',polygon:square(45,70,6)})),{}],
  ['pad_delete',next(q=>{q.site.terraces=(q.site.terraces||[]).slice(1);}),{}],
  ['paver_add',next(q=>(q.site.hardscape??=[]).push({id:'edit-path',kind:'path',points:[[38,80],[48,80]],width:3,pavers:{...PAVER_DEFAULTS}})),{}],
  ['non_grass',next(q=>{q.site.furniture=[{id:'light',at:[2,3]}];}),{}],
  ['hidden_toggle',p,{hiddenPads:[pad.id]}],
  ['lot_changed',next(q=>{q.site.lot[1][0]+=1;}),{}],
  ['lot_shape_changed',next(q=>{q.site.lot.splice(1,0,[(q.site.lot[0][0]+q.site.lot[1][0])/2,q.site.lot[0][1]+2]);}),{}],
  ['sky_changed',p,{cover:{key:'different-sky',open:()=>.375}}],
 ];
}
function medianRuns(label,fn) {
 for(let i=0;i<2;i++)fn();
 const runs=Array.from({length:9},fn),median=xs=>xs.sort((a,b)=>a-b)[4];
 const result={case:label,ms:median(runs.map(r=>r.ms)),timings:Object.fromEntries(
  ['r','g','b','a','pack'].map(c=>[c,median(runs.map(r=>r.timings[c]))]))};
 console.log('OWNER_RASTER '+JSON.stringify(result));return result;
}
lawnTest('owner_house_before_or_after_timings_nine_runs_two_warmups',()=>{
 medianRuns('full',()=>L.rasterLawn(owner,{cover:ownerCover}));
 const previous=L.rasterLawn(ownerWithPad,{cover:ownerCover});
 for(const [label,p,opts] of edits(ownerWithPad).filter(([n])=>['pad_move','paver_add','non_grass','hidden_toggle'].includes(n)))
  medianRuns(label,()=>L.rasterLawn(p,{cover:ownerCover,...opts,previous}));
});
lawnTest('automatic_incremental_matches_full_for_synthetic_and_owner_edits',()=>{
 for(const [label,p,cover] of [['synthetic',fixture(),createSkyCover(fixture())],['owner',ownerWithPad,ownerCover]]) {
  const base=L.rasterLawn(p,{cover}),saved=new Uint16Array(base.data);
  for(const [name,next,opts] of edits(p)) {
   const inc=L.rasterLawn(next,{cover,...opts,previous:base}),full=L.rasterLawn(next,{cover,...opts});
   assert.deepEqual(base.data,saved,'staging an edit must not mutate the live raster');
   assert.equal(inc.data.length,full.data.length);
   for(let k=0;k<full.data.length;k++) {
    const c=k%4,a=THREE.DataUtils.fromHalfFloat(inc.data[k]),b=THREE.DataUtils.fromHalfFloat(full.data[k]);
    if(c===0) {assert.ok(Math.abs(a-b)<=full.texel,`${label}/${name} R at ${k/4%full.width},${Math.floor(k/4/full.width)}: ${a} vs ${b}; regions ${JSON.stringify(inc.regions)}`);if(Math.abs(b)>full.texel)assert.equal(Math.sign(a),Math.sign(b),`${label}/${name} sign at ${k}`);}
    else if(c===2)near(a,b,1e-3);
    else assert.equal(inc.data[k],full.data[k],`${label}/${name} channel ${c} at ${k}`);
   }
   if(name==='non_grass')assert.deepEqual(inc.channels,[],label+' non-grass edit reruns no channel');
   if(name==='sky_changed')assert.deepEqual(inc.channels,['b']);
   if(name.startsWith('lot_'))assert.deepEqual(inc.channels,['r','g','b','a']);
  }
 }
});
lawnTest('explicit_channels_preserve_skipped_input_dependencies',()=>{
 const p=empty(100,100);p.site.terraces=[{id:'t1',polygon:square(10,10,8),height:2,blend:3}];
 const cover1={open:()=>.25},cover2={open:()=>.75};
 const r1=L.rasterLawn(p,{cover:cover1});
 const r2=L.rasterLawn(p,{cover:cover2,hiddenPads:['t1'],previous:r1,channels:['r']});
 near(L.sampleLawn(r2,14.125,14.125)[2],.25);
 const r3=L.rasterLawn(p,{cover:cover2,hiddenPads:['t1'],previous:r2});
 assert.deepEqual(r3.channels,['b']);near(L.sampleLawn(r3,14.125,14.125)[2],.75);
 assert.deepEqual(r3.data,L.rasterLawn(p,{cover:cover2,hiddenPads:['t1']}).data);

 const heightCover={open:(x,y,z)=>Math.max(0,Math.min(1,.5+y/3))};
 const base=L.rasterLawn(p,{cover:heightCover}),q=structuredClone(p);q.site.terraces[0].height=4;
 const gOnly=L.rasterLawn(q,{cover:heightCover,previous:base,channels:['g']});
 const afterG=L.rasterLawn(q,{cover:heightCover,previous:gOnly});
 assert.deepEqual(afterG.channels,['b'],'G must leave the skipped B ground dependency stale');
 assert.deepEqual(afterG.data,L.rasterLawn(q,{cover:heightCover}).data);
 assert.deepEqual(L.rasterLawn(q,{cover:heightCover,previous:afterG}).channels,[]);

 const noMetadata=L.rasterLawn(p,{cover:cover2,previous:{...r1},channels:['r']});
 const repaired=L.rasterLawn(p,{cover:cover2,previous:noMetadata});
 assert.deepEqual(repaired.channels,['r','g','b','a']);
 assert.deepEqual(repaired.data,L.rasterLawn(p,{cover:cover2}).data);
});
lawnTest('B_only_uses_retained_ground_after_terraces_are_removed',()=>{
 const p=empty(24,24);p.site.terraces=[{id:'t',polygon:square(4,4,12),height:4,blend:2}];
 const cover={open:(x,y,z)=>Math.max(0,Math.min(1,.4+y/3))};
 const r1=L.rasterLawn(p,{cover});const q=structuredClone(p);q.site.terraces=[];
 const r2=L.rasterLawn(q,{cover,previous:r1,channels:['b']});
 const r3=L.rasterLawn(p,{cover,previous:r2}),cold=L.rasterLawn(p,{cover});
 for(let j=0;j<r3.height;j++)for(let i=0;i<r3.width;i++) {
  const x=r3.origin[0]+(i+.5)*r3.texel,y=r3.origin[1]+(j+.5)*r3.texel;
  near(L.sampleLawn(r3,x,y)[2],L.sampleLawn(cold,x,y)[2],1e-3);
 }
});
lawnTest('B_shallow_porch_edges_and_tiny_rotations_equal_scalar_at_every_texel',()=>{
 const make=rotation=>({buildings:[{id:'b',position:[0,0],rotation,base:0,
  levels:[{id:'L',elevation:0,ceiling:8,outline:square(5,5,30)}],walls:[],
  rooms:[{id:'porch',kind:'porch',level:'L',polygon:[
   [5.10,10.125-5e-7],[35.10,10.125+5e-7],[35.10,15],[5.10,15]]}]}],site:{lot:square(0,0,40)}});
 for(const angle of [0,.001,.003,.01,.03,.1,.3,1]) {
  const p=make(angle),cover=createSkyCover(p),r=L.rasterLawn(p,{cover});
  if(!angle) {near(cover.open(20.125*.3048,-.04*.3048,-10.125*.3048),1);near(L.sampleLawn(r,20.125,10.125)[2],1);}
  for(let j=0;j<r.height;j++)for(let i=0;i<r.width;i++) {
   const x=r.origin[0]+(i+.5)*r.texel,y=r.origin[1]+(j+.5)*r.texel;
   const expected=THREE.DataUtils.toHalfFloat(cover.open(x*.3048,-.04*.3048,-y*.3048));
   assert.equal(r.data[(j*r.width+i)*4+2],expected,`rotation ${angle} B at ${i},${j}`);
  }
 }
});
lawnTest('incremental_order_in_place_edits_and_compatibility_fallbacks',()=>{
 const p=empty(100,100);p.site.terraces=[
  {id:'a',polygon:square(10,10,8),height:3.001,blend:4},
  {id:'b',polygon:square(14,12,8),height:-1.234,blend:4},
  {id:'c',polygon:square(75,75,5),height:2,blend:2}];
 p.site.beds=[{polygon:square(45,45,5)}];
 const cover={key:'height-sensitive',open:(x,y,z)=>Math.max(0,Math.min(1,.5+y/3))};
 const check=(q,previous,opts={})=>{
  const inc=L.rasterLawn(q,{cover,previous,...opts}),full=L.rasterLawn(q,{cover,...opts});
  for(let k=0;k<full.data.length;k++) {
   if(k%4===0)near(THREE.DataUtils.fromHalfFloat(inc.data[k]),THREE.DataUtils.fromHalfFloat(full.data[k]),full.texel);
   else assert.equal(inc.data[k],full.data[k],`exact channel at ${k}`);
  }
  return inc;
 };
 const base=L.rasterLawn(p,{cover});
 const reordered=structuredClone(p);
 reordered.site.terraces.reverse();reordered.site.terraces[0].height=4;
 check(reordered,base); // reordering unchanged layers AND editing a distant one
 p.site.beds[0].polygon.forEach(pt=>pt[0]+=2);
 const moved=check(p,base);assert.deepEqual(moved.channels,['r']);
 const duplicated=structuredClone(p);duplicated.site.beds.push(structuredClone(p.site.beds[0]));
 check(duplicated,moved);
 const noMetadata={...moved};assert.deepEqual(check(p,noMetadata).channels,['r','g','b','a']);
 const incompatible={...moved,origin:[999,999]};
 assert.deepEqual(check(p,incompatible).channels,['r','g','b','a']);
 const broad=structuredClone(p);broad.site.beds.push({polygon:square(0,0,90)});
 assert.equal(check(broad,moved).regions.r,null,'large dirty areas fall back to full R');
});
lawnTest('B_scanlines_equal_scalar_cover_at_every_texel_including_porch_and_high_ground',()=>{
 const p=fixture();
 p.buildings[0].levels[0].outline=[[0,0],[24,0],[24,10],[10,10],[10,24],[0,24]];
 p.buildings[0].rooms=[{id:'porch',kind:'porch',level:'L',polygon:square(0,0,8)}];
 p.site.terraces.push({id:'above-roof',polygon:square(12,12,8),height:20,blend:5});
 for(const [q,cover] of [[p,createSkyCover(p)],[ownerWithPad,ownerCover]]) {
  const r=L.rasterLawn(q,{cover});
  for(let j=0;j<r.height;j++)for(let i=0;i<r.width;i++) {
   const x=r.origin[0]+(i+.5)*r.texel,y=r.origin[1]+(j+.5)*r.texel;
   const g=Math.fround(groundAt(q,x,y));
   const expected=THREE.DataUtils.toHalfFloat(cover.open(x*.3048,(g-.04)*.3048,-y*.3048));
   assert.equal(r.data[(j*r.width+i)*4+2],expected,`B scalar at ${i},${j}`);
  }
  const custom=L.rasterLawn(q,{cover:{...cover,open:()=>.375}});
  const fallback=L.rasterLawn(q,{cover:{bounds:cover.bounds,open:()=>.375}});
  assert.deepEqual(custom.data,fallback.data,'a replaced sampler must bypass the built-in interior proof');
 }
});

lawnTest('extent_texel_transform_and_huge_lot_cap',()=>{
 const r=L.rasterLawn(empty());
 assert.deepEqual([r.width,r.height,r.origin,r.texel],[274,194,[-4.25,-4.25],.25]);
 assert.deepEqual(L.lawnTextureTransform(r),[-4.25,-4.25,1/68.5,1/48.5]);
 assert.ok(r.data instanceof Uint16Array);assert.equal(r.data.length,r.width*r.height*4);
 const h=L.rasterLawn(empty(1000,700));
 assert.equal(h.width,2048);assert.ok(h.height<=2048);assert.ok(h.texel>.25);
 near(h.origin[0],-4-h.texel);assert.ok(h.width*h.texel>=1008+2*h.texel-1e-9);
});
lawnTest('R_matches_renderer_sign_and_distance_for_mixed_covers',()=>{
 const p=fixture();
 p.site.hardscape.push({id:'pavers',kind:'path',points:[[5,92],[40,92]],width:3,pavers:{...PAVER_DEFAULTS}});
 p.site.terraces[0].edges=[{edge:'sharp',wall:{material:'stone',thickness_in:8,above_in:2}}];
 const spread=1.7,r=L.rasterLawn(p,{reachSpread:spread}),ps=covers(p,spread);
 let checked=0,edgeChecked=0;
 for(let i=0;i<7000;i++) {
  const x=random()*110,y=random()*100,ds=ps.map(c=>distance(c,x,y));
  const exact=Math.min(...ds),actual=L.sampleLawn(r,x,y)[0];
  const blocked=ps.some(c=>Y.contains(c,x,y));
  if(Math.abs(exact)>r.texel/2) {assert.equal(actual>0,!blocked,`${x},${y}: ${actual} vs ${exact}`);checked++;}
  // Inside a cover, only compare its nearest contour if that contour is
  // exposed. An adjacent cover can hide it even if this point is in just one
  // polygon (the pool/spa join is such a case). Test union interiors separately.
  const closest=ps[ds.indexOf(exact)],eps=1e-5;
  const gx=(distance(closest,x+eps,y)-distance(closest,x-eps,y))/(2*eps);
  const gy=(distance(closest,x,y+eps)-distance(closest,x,y-eps))/(2*eps);
  const exposed=exact>=0||!ps.some(c=>c!==closest&&Y.contains(c,x-exact*gx,y-exact*gy));
  if(Math.abs(exact)<2 && exposed) {
   near(actual,exact,r.texel);edgeChecked++;
  }
 }
 assert.ok(checked>6000);assert.ok(edgeChecked>500);
});
lawnTest('overlaps_and_subtexel_covers_keep_exposed_contours',()=>{
 const p=empty();p.site.beds=[{polygon:square(10,10,12,5)},{polygon:square(16,10,12,5)},
 {polygon:square(35.01,10,.04,15)}];
 const r=L.rasterLawn(p);
 near(L.sampleLawn(r,16,12.5)[0],-2.9,.25);
 near(L.sampleLawn(r,36,20)[0],.55,.25);
 const thin=empty();thin.site.terraces=[{id:'thin',polygon:square(35.01,10,.04,15),height:0,blend:0}];
 const t=L.rasterLawn(thin,{hiddenPads:['thin']});
 // No texel centre lands in this cover. Its exact edge seeds must still
 // propagate accurate distances outside the narrow correction band.
 near(L.sampleLawn(t,36,20)[0],.95,.02);near(L.sampleLawn(t,34,20)[0],1.01,.02);
});
lawnTest('concave_margins_reject_self_occluded_contour_seeds',()=>{
 const pool=empty();pool.site.pool={coping:1,
  polygon:[[0,0],[20,0],[20,10],[10,10],[10,20],[0,20]]};
 const r=L.rasterLawn(pool);
 near(L.sampleLawn(r,10.75,10.75)[0],-Math.hypot(.65,.65),r.texel);
 near(L.sampleLawn(r,10.625,10.625)[0],-Math.hypot(.775,.775),r.texel);
 // A .6 ft notch is completely closed by the bed's .4 ft margin. Its
 // only open boundary is at the mouth, where the two rounded tips meet.
 const bed=empty();bed.site.beds=[{polygon:[
  [5,5],[15,5],[15,15],[10.6,15],[10.6,10],[10,10],[10,15],[5,15]]}];
 const b=L.rasterLawn(bed),mouth=15+Math.sqrt(.4**2-.3**2);
 for(const y of [10.5,11,12,12.5,13,14,14.75])
  near(L.sampleLawn(b,10.3,y)[0],y-mouth,b.texel);
});
lawnTest('distance_sweeps_match_exact_random_disjoint_cover_field',()=>{
 // Thin, disjoint rectangles produce sub-texel contour seeds. Compare every
 // texel to brute force, including all eight octants and the full 8 ft range.
 let state=29451;
 const rand=()=>{state=(Math.imul(state,1664525)+1013904223)>>>0;return state/4294967296;};
 for(let trial=0;trial<3;trial++) {
  const p=empty(24,20);p.site.beds=[];
  for(let j=0;j<3;j++)for(let i=0;i<3;i++)p.site.beds.push({
   polygon:square(2+i*8+rand(),2+j*7+rand(),.02+rand()*.15,.02+rand()*.15)});
  const r=L.rasterLawn(p),ps=covers(p);
  for(let j=0;j<r.height;j++)for(let i=0;i<r.width;i++) {
   const x=r.origin[0]+(i+.5)*r.texel,y=r.origin[1]+(j+.5)*r.texel;
   const exact=Math.max(-8,Math.min(8,...ps.map(c=>distance(c,x,y))));
   near(L.sampleLawn(r,x,y)[0],exact,r.texel);
  }
 }
});
lawnTest('distance_sweeps_preserve_WNW_and_ESE_nearest_seeds',()=>{
 for(const sign of [-1,1]) {
  const p=empty(45,45),points=[[20.875,20.875],[20.875+sign*.825,20.875+sign*2.025]];
  p.site.terraces=points.map(([x,y],id)=>({id,polygon:square(x,y,.0001),height:0,blend:0}));
  const r=L.rasterLawn(p,{hiddenPads:[0,1]});
  const ps=p.site.terraces.map(p=>Y.prepared(p.polygon,0));
  for(let j=0;j<r.height;j++)for(let i=0;i<r.width;i++) {
   const x=r.origin[0]+(i+.5)*r.texel,y=r.origin[1]+(j+.5)*r.texel;
   const exact=Math.max(-8,Math.min(8,...ps.map(c=>distance(c,x,y))));
   near(L.sampleLawn(r,x,y)[0],exact,r.texel);
  }
 }
});
lawnTest('covers_beyond_the_texture_still_contribute_distances',()=>{
 const p=empty();p.site.beds=[{polygon:square(-20,-20,100,14)}];
 const r=L.rasterLawn(p);
 near(L.sampleLawn(r,10,-4)[0],1.6,.02);
 // Both corners of an overlapping pair are outside the texture; their hidden
 // internal edges must not become seeds when the perimeter is sampled.
 p.site.beds=[{polygon:square(-30,-20,130,10)},{polygon:square(-30,-15,130,9)}];
 const a=L.rasterLawn(p);near(L.sampleLawn(a,10,-4)[0],1.6,.02);
 p.site.beds=[{polygon:square(-50,-20,150,70)},{polygon:square(-50,-10,150,70)}];
 const inside=L.rasterLawn(p);
 near(L.sampleLawn(inside,30,43)[0],-8);near(L.sampleLawn(inside,30,-3)[0],-8);
 // Covers beyond range on either axis have empty texel spans. None should
 // seed the perimeter on the other axis or affect any of the texture's R.
 p.site.beds=[{polygon:square(-100,-100,300,10)},{polygon:square(-100,100,300,10)},
  {polygon:square(-100,-100,10,300)},{polygon:square(100,-100,10,300)}];
 const far=L.rasterLawn(p);
 for(let k=0;k<far.width*far.height;k++)assert.equal(THREE.DataUtils.fromHalfFloat(far.data[k*4]),8);
});
lawnTest('hidden_pad_only_clears_its_own_polygon',()=>{
 const p=empty();p.site.terraces=[{id:'raised',polygon:square(10,10,10),height:2,blend:4}];
 assert.ok(L.sampleLawn(L.rasterLawn(p),15,15)[0]>0);
 const r=L.rasterLawn(p,{hiddenPads:['raised','missing']});
 assert.ok(L.sampleLawn(r,15,15)[0]<0);assert.ok(L.sampleLawn(r,25,15)[0]>0);
 for(const polygon of [[],[[30,10]],[[30,10],[35,10]]]) {
  const invalid=empty();invalid.site.terraces=[{id:'bad',polygon,height:0,blend:0}];
  const a=L.rasterLawn(invalid,{hiddenPads:['bad']});
  near(L.sampleLawn(a,30,10)[0],8);
 }
});
lawnTest('sloped_and_corner_blend_ground_at_every_texel_and_incremental_reach',()=>{
 const p=empty();p.site.terraces=[{id:'slope',polygon:square(15,15,12),height:1,blend:0,
  rise_ft:[0,2,3,-1],blends:[2,4,8,12]}];
 let r=L.rasterLawn(p);
 const check=r=>{for(let j=0;j<r.height;j++)for(let i=0;i<r.width;i++){
  const x=r.origin[0]+(i+.5)*r.texel,y=r.origin[1]+(j+.5)*r.texel;
  near(L.sampleLawn(r,x,y)[1],groundAt(p,x,y),.004);
 }};
 check(r);p.site.terraces[0].rise_ft=[2,0,-1,3];p.site.terraces[0].blends=[15,12,4,2];
 r=L.rasterLawn(p,{previous:r});check(r);
 assert.deepEqual(r.data,L.rasterLawn(p).data);
 delete p.site.terraces[0].rise_ft;check(L.rasterLawn(p));
});
lawnTest('array_rectangle_MVC_bands_and_order_equal_ground_at_every_texel',()=>{
 const p=empty(30,25),base={id:'a',polygon:square(5.13,4.27,7.29,6.83),height:-2.5,
  rise_ft:[0,3,1,-2],blends:[0,2.3,6.1,4.7]};
 const check=r=>{const samplers=p.site.terraces.every(a=>Y.prepared(a.polygon,0).rectangle)
  ?p.site.terraces.map(L.__test.arrayRectangleGround):null;
 for(let j=0;j<r.height;j++)for(let i=0;i<r.width;i++){
  const x=r.origin[0]+(i+.5)*r.texel,y=r.origin[1]+(j+.5)*r.texel;
  near(L.sampleLawn(r,x,y)[1],groundAt(p,x,y),.004);
   if(samplers)near(samplers.reduce((z,sample)=>sample(x,y,z),0),groundAt(p,x,y),1e-9);
 }
 if(samplers)for(const a of p.site.terraces)for(const [x,y] of a.polygon)for(const d of [0,1e-10,-1e-10,1e-8,-1e-8]){
  near(samplers.reduce((z,sample)=>sample(x+d,y-d,z),0),groundAt(p,x+d,y-d),1e-9);
 }};
 for(const reverse of [false,true])for(const sharp of [false,true]){
  const a=structuredClone(base);a.edges=Array.from({length:4},(_,i)=>({edge:sharp&&i%2?'sharp':'slope'}));
  if(reverse){a.polygon.reverse();a.rise_ft.reverse();a.blends.reverse();}
  p.site.terraces=[a,{...structuredClone(base),id:'b',height:1,polygon:square(9.73,8.41,8,5)}];
  let r=L.rasterLawn(p);check(r);
  p.site.terraces.reverse();r=L.rasterLawn(p,{previous:r});check(r);assert.deepEqual(r.data,L.rasterLawn(p).data);
 }
 // Exact edge/corner texels, including zero blends and sharp sides.
 p.site.terraces=[{...base,polygon:square(5.125,4.125,7.5,6.5),blends:[0,0,0,0],edges:Array(4).fill({edge:'sharp'})}];
 check(L.rasterLawn(p));
 // Concave array pads retain groundAt; mixed bins use the exact fallback.
 p.site.terraces.push({id:'ell',height:1,rise_ft:[1,0,2,-1,3,1],blends:[1,3,2,4,0,5],
  polygon:[[12,4],[20,4],[20,7],[15,7],[15,15],[12,15]]});check(L.rasterLawn(p));
 p.site.terraces=[{...base,polygon:square(-1000,8.125-1e-8,2000,2e-8)}];check(L.rasterLawn(p));
});
lawnTest('marks_override_pads_in_direct_boxes_and_bin_fallback',()=>{
 for(const fallback of [false,true]) {
  const p=empty(60,50);
  p.site.terraces=[{id:'flat',polygon:square(5,5,40),height:1,blend:8},
   {id:'slope',polygon:square(30,15,15),height:2,rise_ft:[0,1,2,1],blends:[4,6,8,10]}];
  // A sharp flat pad has no array sampler, forcing the per-bin groundAt path.
  if(fallback)p.site.terraces[0].edges=[{edge:'sharp'},{},{},{}];
  p.site.grade_marks=[{id:'point',kind:'point',points:[[15.125,15.125]],heights:[4],blends:[10]},
   {id:'line',kind:'line',points:[[25,35],[50,35]],heights:[3,4],blends:[6,8]}];
  const check=r=>{for(let j=0;j<r.height;j++)for(let i=0;i<r.width;i++) {
   const x=r.origin[0]+(i+.5)*r.texel,y=r.origin[1]+(j+.5)*r.texel;
   near(L.sampleLawn(r,x,y)[1],groundAt(p,x,y),.004);
  }};
  let r=L.rasterLawn(p);check(r);near(L.sampleLawn(r,15.125,15.125)[1],4,.004);
  p.site.grade_marks[0]={...p.site.grade_marks[0],heights:[2]};
  r=L.rasterLawn(p,{previous:r});check(r);assert.deepEqual(r.data,L.rasterLawn(p).data);
  p.site.terraces.reverse();r=L.rasterLawn(p,{previous:r});check(r);
  assert.deepEqual(r.data,L.rasterLawn(p).data,'reordered pads retain marks last');
 }
});
lawnTest('array_G_double_storage_is_clipped_to_pad_reach_and_dirty_region',()=>{
 const p=empty(110,100);p.site.terraces=[{id:'a',polygon:square(40,30,8),height:1,
  rise_ft:[0,1,2,0],blends:[2,2,2,2]},
  {id:'off-lot',polygon:square(300,300,8),height:3,rise_ft:[0,1,0,2],blend:4}];
 const Native=globalThis.Float64Array,lengths=[];
 globalThis.Float64Array=new Proxy(Native,{construct(target,args){const a=new target(...args);lengths.push(a.length);return a;}});
 try{
  const full=L.rasterLawn(p);assert.ok(Math.max(...lengths)<full.width*full.height/20,'full raster double storage excludes untouched lawn');
  p.site.terraces[0].rise_ft[1]=2;lengths.length=0;
  const partial=L.rasterLawn(p,{previous:full}),d=partial.regions.g;
  assert.ok(d,'incremental update has a dirty rectangle');
  assert.ok(Math.max(...lengths)<=(d.x1-d.x0)*(d.y1-d.y0),'double storage fits dirty region');
  assert.deepEqual(partial.data,L.rasterLawn(p).data);
  p.site.terraces.shift();assert.deepEqual(L.rasterLawn(p,{previous:partial}).data,L.rasterLawn(p).data,'empty clipped reach resets removed pad');
 }finally{globalThis.Float64Array=Native;}
});
lawnTest('G_matches_ground_at_centres_and_bilinear_on_slopes',()=>{
 const p=empty();p.site.terraces=[{id:'p',polygon:square(20,15,10),height:3,blend:6,
 edges:[{edge:'sharp'}, {}, {}, {}]}, {id:'q',polygon:square(25,20,4),height:4,blend:3}];
 const r=L.rasterLawn(p);
 for(let i=0;i<1200;i++) {
  const [x,y]=centre(r,random()*60,random()*40);
  near(L.sampleLawn(r,x,y)[1],groundAt(p,x,y),.005);
 }
 for(const [x,y] of [[20.03,20.3],[30.8,20.4],[35.2,25.1],[20,14.6],[22,15.4],[15,20]])
  near(L.sampleLawn(r,x,y)[1],groundAt(p,x,y),.01);
});
lawnTest('B_matches_real_instance_exposure_and_plan_to_world_units',()=>{
 const p=empty(),b={id:'b',position:[10,10],base:0,rotation:0,
 levels:[{id:'L',elevation:0,ceiling:8,outline:square(0,0,10)}],rooms:[],walls:[],
 roof:{sections:[{id:'roof',kind:'flat',rect:[0,0,10,10],plate:8,overhang:2}]}};
 p.buildings=[b];p.site.terraces=[{id:'p',polygon:square(8,8,15),height:1,blend:3}];
 const cover=createSkyCover(p),r=L.rasterLawn(p,{cover});
 const points=[[9,15],[7,15],[6.5,15],[5,15],[15,15],[25,25]];
 const g=new THREE.BoxGeometry(.1,.1,.1),m=new THREE.MeshStandardMaterial();
 const mesh=new THREE.InstancedMesh(g,m,points.length),matrix=new THREE.Matrix4();
 points.forEach(([x,y],i)=>mesh.setMatrixAt(i,matrix.makeTranslation(x,groundAt(p,x,y)-.04,-y)));
 mesh.scale.setScalar(.3048);const root=new THREE.Group().add(mesh);root.updateMatrixWorld(true);
 writeWeatherOpen(root,cover);
 points.forEach(([x,y],i)=>near(L.sampleLawn(r,x,y)[2],mesh.geometry.attributes.weatherOpen.getX(i),.05));
 for(const c of [null,createSkyCover(empty())]) {
  const e=L.rasterLawn(empty(),{cover:c});near(L.sampleLawn(e,15,15)[2],1);
 }
 g.dispose();m.dispose();
});
lawnTest('B_bounds_limit_calls_and_preserve_unbounded_cover_fallback',()=>{
 const p=empty(),bounds={x0:3.1,x1:4.2,z0:-5.4,z1:-4.1};
 const inside=(x,z)=>x>=bounds.x0-.6&&x<=bounds.x1+.6&&z>=bounds.z0-.6&&z<=bounds.z1+.6;
 let calls=0;
 const r=L.rasterLawn(p,{cover:{bounds,open(x,y,z){
  assert.ok(inside(x,z),`outside bounds: ${x},${z}`);near(y,-.04*.3048);
  calls++;return .375;
 }}});
 let expected=0;
 for(let j=0;j<r.height;j++)for(let i=0;i<r.width;i++) {
  const x=r.origin[0]+(i+.5)*r.texel,y=r.origin[1]+(j+.5)*r.texel;
  const hit=inside(x*.3048,-y*.3048);if(hit)expected++;
  near(L.sampleLawn(r,x,y)[2],hit?.375:1);
 }
 assert.equal(calls,expected);assert.ok(calls<r.width*r.height/10);
 // Empty and entirely off-lot bounds must leave the pre-filled exposure open.
 for(const bounds of [{x0:Infinity,x1:-Infinity,z0:Infinity,z1:-Infinity},
  {x0:100,x1:101,z0:100,z1:101}]) {
  const a=L.rasterLawn(p,{cover:{bounds,open(){assert.fail('unexpected cover.open');}}});
  near(L.sampleLawn(a,15,15)[2],1);
 }
 let fullCalls=0;
 const a=L.rasterLawn(p,{cover:{open(){fullCalls++;return .625;}}});
 assert.equal(fullCalls,a.width*a.height);near(L.sampleLawn(a,15,15)[2],.625);
});
lawnTest('A_matches_rectangular_and_polygon_lot_rims_without_cover_test',()=>{
 for(const lot of [square(0,0,60,40),[[0,0],[60,0],[40,40],[0,40]]]) {
  const p=empty();p.site.lot=lot;p.site.beds=[{polygon:square(5,5,10)}];const r=L.rasterLawn(p);
  for(const pt of [[10,10],[-1,10],[-2,10],[-3.5,10],[-4.2,10],[-2,-2],[45,30],[62,10]]) {
   const [x,y]=centre(r,...pt),d=inPolygon(lot,x,y)?0:Math.min(...lot.map((a,i)=>edgeDistance([x,y],a,lot[(i+1)%lot.length])));
   const t=1-d/4,want=d>=4?0:d===0?1:.35+.65*t*t*(3-2*t);
   near(L.sampleLawn(r,x,y)[3],want,.001);
  }
 }
});
lawnTest('texture_wrapper_half_float_round_trip_and_bilinear_clamp',()=>{
 const r=L.rasterLawn(empty()),t=L.lawnTexture(r);
 assert.equal(t.image.data,r.data);assert.equal(t.type,THREE.HalfFloatType);assert.equal(t.format,THREE.RGBAFormat);
 assert.equal(t.minFilter,THREE.LinearFilter);assert.equal(t.magFilter,THREE.LinearFilter);
 assert.equal(t.wrapS,THREE.ClampToEdgeWrapping);assert.equal(t.wrapT,THREE.ClampToEdgeWrapping);
 assert.equal(t.generateMipmaps,false);assert.equal(t.flipY,false);assert.ok(t.version>0);
 const values=[[-8,-.000001,1,0],[.125,3.001,.49,.35],[8,65504,.1234,1],[-0,-65504,.9999,.8]];
 const data=new Uint16Array(values.flat().map(THREE.DataUtils.toHalfFloat));
 const small={width:2,height:2,origin:[0,0],texel:1,data};
 for(let j=0;j<2;j++)for(let i=0;i<2;i++) {
  const sample=L.sampleLawn(small,i+.5,j+.5);
  sample.forEach((v,k)=>assert.ok(v===THREE.DataUtils.fromHalfFloat(data[(j*2+i)*4+k])));
 }
 const middle=L.sampleLawn(small,1,1);
 middle.forEach((v,k)=>near(v,values.reduce((n,_,i)=>n+THREE.DataUtils.fromHalfFloat(data[i*4+k]),0)/4));
 assert.deepEqual(L.sampleLawn(small,-100,-100),L.sampleLawn(small,.5,.5));t.dispose();
 // Encoding is byte-identical to the vendored three conversion, including a
 // non-exact pad height and denormal half values.
 for(const height of [3.001,-2.345,0.000001,-0.00001]) {
  const p=empty();p.site.terraces=[{polygon:square(0,0,60,40),height,blend:0}];const a=L.rasterLawn(p);
  const i=(Math.floor(a.height/2)*a.width+Math.floor(a.width/2))*4+1;
  assert.equal(a.data[i],THREE.DataUtils.toHalfFloat(height));
 }
});
lawnTest('fixture_timing_total_and_channel_split',()=>{
 const p=fixture(),cover=createSkyCover(p);
 for(let i=0;i<3;i++)L.rasterLawn(p,{cover});
 const runs=Array.from({length:5},()=>L.rasterLawn(p,{cover})).sort((a,b)=>a.ms-b.ms),r=runs[2];
 console.log('LAWN_RASTER '+JSON.stringify({fixture:'test_twin_yard_grass_js.make (110x100 ft)',
  width:r.width,height:r.height,ms:r.ms,timings:r.timings,samples:runs.map(s=>s.ms)}));
 assert.ok(r.ms<150,`raster median ${r.ms}ms exceeds 150ms`);
 for(const key of ['r','g','b','a','pack'])assert.ok(Number.isFinite(r.timings[key]));
});
lawnTest('partial_channel_updates_equal_full_raster_bit_for_bit',()=>{
 const p=fixture();
 p.buildings[0].roof={sections:[{id:'roof',kind:'gable',rect:[0,0,24,24],plate:8,pitch:4,ridge:'x',overhang:2}]};
 const coverA=createSkyCover(p);
 const base=L.rasterLawn(p,{cover:coverA});

 // Sky-cover change: B-only partial update equals full raster bit for bit (including over terraced ground).
 const pMovedRoof=structuredClone(p);
 pMovedRoof.buildings[0].position=[45,12];
 const coverB=createSkyCover(pMovedRoof);
 const partialB=L.rasterLawn(p,{cover:coverB,previous:base,channels:['b']});
 const fullB=L.rasterLawn(p,{cover:coverB});
 assert.deepEqual(partialB.data,fullB.data,'B-only partial update must equal full raster bit for bit');
 assert.equal(partialB.timings.r,0);assert.equal(partialB.timings.g,0);assert.equal(partialB.timings.a,0);

 // Clearing sky cover back to null via B-only partial update equals full raster bit for bit.
 const partialNullB=L.rasterLawn(p,{cover:null,previous:partialB,channels:['b']});
 const fullNullB=L.rasterLawn(p,{cover:null});
 assert.deepEqual(partialNullB.data,fullNullB.data,'B-only partial clear must equal full raster bit for bit');

 // Hidden-pad toggle: R+A partial update and R-only partial update equal full raster bit for bit.
 const partialRA=L.rasterLawn(p,{cover:coverA,hiddenPads:['pad'],previous:base,channels:['r','a']});
 const partialR=L.rasterLawn(p,{cover:coverA,hiddenPads:['pad'],previous:base,channels:['r']});
 const fullPad=L.rasterLawn(p,{cover:coverA,hiddenPads:['pad']});
 assert.deepEqual(partialRA.data,fullPad.data,'R+A partial update must equal full raster bit for bit');
 assert.deepEqual(partialR.data,fullPad.data,'R-only partial update must equal full raster bit for bit');
 assert.equal(partialRA.timings.g,0);assert.equal(partialRA.timings.b,0);

 // Restoring hidden pad back to [] via R+A partial update equals original base bit for bit.
 const restoredRA=L.rasterLawn(p,{cover:coverA,hiddenPads:[],previous:partialRA,channels:['r','a']});
 assert.deepEqual(restoredRA.data,base.data,'R+A restore must equal original raster bit for bit');
});
console.log(JSON.stringify(lawnResults));
"""


if __name__ == '__main__':
    os.environ.pop('HA_BASE_URL', None)
    os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='chauffeur_lawn_')
    sys.path.insert(0, str(ROOT))
    from services.twin_model_bridge import assemble, flatten
    owner = flatten(assemble(json.loads((ROOT / 'tests/fixtures/twin_model/household-2026-11-09.json').read_text(encoding='utf-8')))[0])
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    code, output = run_node(PURE_DRIVER, {'root': ROOT.as_posix()})
    print(output)
    if code is None or code:
        sys.exit(code or 1)
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'owner': owner, 'kit': kit}, timeout=180)
    print(output)
    if code is None:
        sys.exit(1)
    if code:
        sys.exit(code)
    rows = json.loads(output.strip().splitlines()[-1])
    sys.exit(1 if any(row[0] == 'FAIL' for row in rows) else 0)
