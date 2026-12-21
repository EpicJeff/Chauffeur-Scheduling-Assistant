"""Real generator regression for the ceiling-to-slab band around stair cuts."""
import os
from pathlib import Path
import sys
import tempfile

os.environ.pop('HA_BASE_URL', None)
os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='stair_band_')
from test_twin_stair_trimmed_hole_js import DRIVER as TRIM_DRIVER
from twin_editor_dom import run_node

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DRIVER = TRIM_DRIVER.split("await test('crossing_stair_cuts_actual_slab_and_lower_ceiling'")[0] + r'''
// Load the current generator with just the former cut-edge call restored.
registerHooks({resolve(spec,ctx,next){return spec==='pre-band-generator'
 ? {url:file('static/twin/twin_generator.js')+'?pre-band',shortCircuit:true}:next(spec,ctx);},
 load(url,ctx,next){if(!url.endsWith('?pre-band'))return next(url,ctx);
  const r=next(url.split('?')[0],ctx);return {...r,source:r.source.replace(
   'draw(local[cutLevel.id], stairCutEdges(stair, cut, cutLevel, floor, cutOutlines));',
   'draw(local[cutLevel.id], stairHoleEdges(stairOpening(stair, .01, cut), floor - FLOOR_SLAB_FT, floor, cutOutlines));')};}});
const old=await import('pre-band-generator');
function bandFixture({ceiling=8,crossing=false,split=false,sloped=false,height=ceiling}={}){
 const p=trimFixture(crossing?'crossing':'inside'),b=p.buildings[0];
 b.levels[0].ceiling=ceiling;b.levels[1].elevation=10;
 for(const w of b.walls)if(w.level==='L1')w.height=height;
 Object.assign(b.stairs[0],{rise_to:10,risers:16,ceiling:sloped?'sloped':'flat'});
 if(split){b.rooms=b.rooms.filter(r=>r.level!=='L1');b.rooms.push(
  {id:'low',level:'L1',polygon:square(0,0,8,3),ceiling:7.5,flat_ceiling:true},
  {id:'high',level:'L1',polygon:square(8,0,12,3),flat_ceiling:true});}
 return p;
}
function edges(out,id='s'){
 const pos=positions(out,id,'ceiling'),rows=[];
 for(let i=0;i<pos.length;i+=9){const t=[0,3,6].map(k=>pos.slice(i+k,i+k+3));
  if(polyArea(t.map(v=>v.slice(0,2)))<1e-6&&Math.max(...t.map(v=>v[2]))>Math.min(...t.map(v=>v[2]))+.001)rows.push(t);}
 return rows;
}
function covered(rows,a,b,z0,z1){
 const d=b.map((v,i)=>v-a[i]),len=Math.hypot(...d);
 const selected=rows.filter(t=>t.every(p=>Math.abs((p[0]-a[0])*d[1]-(p[1]-a[1])*d[0])<1e-4
  &&(p[0]-a[0])*d[0]+(p[1]-a[1])*d[1]>=-1e-4
  &&(p[0]-b[0])*d[0]+(p[1]-b[1])*d[1]<=1e-4));
 let area=0;for(const t of selected){
  const u=t[1].map((v,i)=>v-t[0][i]),v=t[2].map((v,i)=>v-t[0][i]);
  // The tests below inspect an exact height range, clipping the wall rectangle
  // in edge-distance/height space rather than counting coplanar vertices.
  let poly=t.map(p=>[((p[0]-a[0])*d[0]+(p[1]-a[1])*d[1])/len,p[2]]);
  for(const [height,sign] of [[z0,1],[z1,-1]]){
   const next=[];for(let j=0;j<poly.length;j++){
    const p=poly[j],q=poly[(j+1)%poly.length],dp=sign*(p[1]-height),dq=sign*(q[1]-height);
    if(dp>=0)next.push(p);if((dp>=0)!==(dq>=0))next.push(p.map((x,k)=>x+(q[k]-x)*dp/(dp-dq)));
   }poly=next;
  }area+=polyArea(poly);
 }
 near(area,len*(z1-z0));
}
await test('all_four_cut_edges_reach_lower_flat_ceiling',async()=>{
 const p=bandFixture(),b=p.buildings[0],out=await build(p),hole=C.stairOpening(b.stairs[0],.01,{start:0,elevation:10});
 for(let i=0;i<hole.length;i++)covered(edges(out),hole[i],hole[(i+1)%hole.length],8,9.2);
});
await test('room_override_splits_edge_at_room_boundary',async()=>{
 const p=bandFixture({split:true}),b=p.buildings[0],out=await build(p),hole=C.stairOpening(b.stairs[0],.01,{start:0,elevation:10});
 for(const y of [hole[0][1],hole[2][1]]){
  covered(edges(out),[hole[0][0],y],[8,y],7.5,9.2);
  covered(edges(out),[8,y],[hole[1][0],y],8,9.2);
 }
 assert.ok(edges(out).filter(t=>t.every(v=>v[0]>=8+1e-4)).every(t=>t.every(v=>v[2]>=8-1e-5)));
});
await test('trimmed_opening_closes_interior_and_short_wall_line',async()=>{
 const p=bandFixture({crossing:true}),out=await build(p),b=p.buildings[0];
 const hole=C.stairOpening(b.stairs[0],.01,{start:0,elevation:10});
 for(const x of [hole[0][0],hole[1][0]])covered(edges(out),[x,0],[x,3],8,9.2);
 for(const y of [0,3])covered(edges(out),[hole[0][0],y],[hole[1][0],y],8,9.2);
 // The real wall profile stays at 8 here; its original refit does not fill the band.
 const tall=bandFixture({crossing:true,height:10}),tallOut=await build(tall);
 for(const y of [0,3])assert.ok(!edges(tallOut).some(t=>t.every(v=>Math.abs(v[1]-y)<1e-5)), 'slab-height walls already close this side');
});
await test('sloped_soffit_does_not_replace_the_band_below_slab',async()=>{
 const p=bandFixture({sloped:true}),b=p.buildings[0],out=await build(p),hole=C.stairOpening(b.stairs[0],.01,{start:0,elevation:10});
 for(let i=0;i<hole.length;i++)covered(edges(out),hole[i],hole[(i+1)%hole.length],8,9.2);
});
await test('roof_fitted_wall_closes_only_its_exposed_band',()=>{
 const hole=square(2,-1,12,5),outline=square(0,0,20,3);
 const pos=C.stairHoleEdges(hole,9.2,10,[outline],{
  ceilings:[{polygon:outline,z:8}],
  walls:[{polygon:square(0,-.25,20,.5),height:p=>8+p[0]/10}],
 });
 for(let i=0;i<pos.length;i+=9){const tri=[0,3,6].map(k=>pos.slice(i+k,i+k+3));
  if(!tri.every(p=>Math.abs(p[1])<1e-5))continue;
  assert.ok(tri.every(p=>p[0]<=12+1e-5),'wall already closes the band above this crossing');
  assert.ok(tri.every(p=>p[2]>=8+p[0]/10-1e-5),'face stays above the fitted wall');
 }
});
await test('no_band_geometry_is_byte_identical',async()=>{
 for(const crossing of [false,true]){
  const p=bandFixture({ceiling:9.2,crossing}),now=await build(p),prior=await build(p,kit(),old);
  assert.deepEqual(signature(now),signature(prior));
 }
});
await test('no_flat_ceiling_keeps_slab_only_edges',async()=>{
 const p=bandFixture();p.buildings[0].rooms[0].flat_ceiling=false;
 assert.deepEqual(signature(await build(p)),signature(await build(p,kit(),old)));
});
await test('triangle_deltas',async()=>{
 for(const [name,p] of [['two_foot_band',bandFixture({ceiling:7.2})],['wall_fit_demo_model',input.demo]]){
  const now=await build(p),prior=await build(p,kit(),old);
  const materials=out=>[...new Set(rendered(out).map(o=>o.material.name))].sort();
  assert.deepEqual(materials(now),materials(prior));
  const count=out=>rendered(out).reduce((n,o)=>n+(o.geometry.index?.count??o.geometry.attributes.position.count)/3,0);
  console.log('BAND_TRIANGLES '+JSON.stringify({name,before:count(prior),after:count(now),delta:count(now)-count(prior),drawDelta:rendered(now).length-rendered(prior).length}));
 }
});
await test('wall_fit_demo_band_is_one_quad',async()=>{
 const out=await build(input.demo);
 const band=edges(out,'demo-wall-fit').filter(t=>t.every(p=>Math.abs(p[1]-20)<1e-5 && p[2]<=9.2+1e-5));
 console.log('WALL_FIT_BAND_TRIANGLES '+band.length);
 assert.equal(band.length,2,'Merge the flat trimmed outline band into one quad');
});
await test('distant_wall_panels_do_not_add_height_crossings',()=>{
 C.stairHoleEdges(square(2,-1,12,5),9.2,10,[square(0,0,20,3)],{
  ceilings:[{polygon:square(0,0,20,3),z:8}],
  walls:[{polygon:square(100,100,10,10),height:()=>assert.fail('Distant panel height was sampled')}],
 });
});
finish();
'''

if __name__ == '__main__':
    from tools.demo_seed import wall_fit_demo_model
    from services.twin_model_bridge import flatten
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'demo': flatten(wall_fit_demo_model())}, timeout=180)
    print(output)
    sys.exit(code or 0)
