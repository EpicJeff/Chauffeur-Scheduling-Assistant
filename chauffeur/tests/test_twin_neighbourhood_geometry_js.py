"""Pure neighbourhood builders, exercised with real vendored THREE under Node.

Run from chauffeur/: python tests/test_twin_neighbourhood_geometry_js.py
All driver scratch is created by run_node under the system TEMP directory.
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from twin_editor_dom import run_node

ROOT = Path(__file__).resolve().parents[1]

DRIVER = r"""
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {registerHooks} from 'node:module';
const input = JSON.parse(readFileSync(process.argv[2], 'utf8'));
registerHooks({
  resolve(spec, ctx, next) {
    if (spec === 'three') return {url: pathToFileURL(input.root + '/static/vendor/three-r187/three.module.js').href, shortCircuit: true};
    return next(spec, ctx);
  },
  load(url, ctx, next) {
    if (url.startsWith('file:') && url.endsWith('.js')) return {...next(url, {...ctx, format: 'module'}), format: 'module'};
    return next(url, ctx);
  },
});
const g = await import(pathToFileURL(input.root + '/static/twin/neighbourhood/geometry.js').href);
const c = await import(pathToFileURL(input.root + '/static/twin/neighbourhood/contract.js').href);
let failed = 0, passed = 0;
function test(name, fn) {
  try { fn(); passed++; console.log('ok', name); }
  catch (e) { failed++; console.log('FAIL', name, e.stack); }
}
const rect = [-80, -60, 80, 60], edge = (x,y) => 2 + x*.001 + y*.002;
const inside = (x,y,r=rect) => x>r[0]+1e-5 && x<r[2]-1e-5 && y>r[1]+1e-5 && y<r[3]-1e-5;
const ring = (x,y,w,h) => [[x,y],[x+w,y],[x+w,y+h],[x,y+h]];
function house(x,y,roof='gable', angle=0, w=30, d=20) {
  const a=angle*Math.PI/180;
  return {id:`${x}:${y}`, outline:ring(-w/2,-d/2,w,d).map(([u,v]) => [x+u*Math.cos(a)-v*Math.sin(a),y+u*Math.sin(a)+v*Math.cos(a)]),
    height_ft:19, height_source:'map', roof, ridge_deg:angle, estimated:false, tone:.4};
}
function fixture() {
  const n=201, b=Buffer.alloc(n*n*2);
  for(let j=0;j<n;j++) for(let i=0;i<n;i++) b.writeInt16LE(Math.round(((-1200+i*12)*.02+(-1200+j*12)*.01)*10),2*(j*n+i));
  return {status:'ready',version:1,stamp:'synthetic',fetched_at:'2026-12-11T00:00:00Z',missing:[],radius_ft:1100,
    frame:{bearing_deg:0,bearing_source:'default',anchor:'geocode',shift_ft:[0,0]},
    ground:{origin:[-1200,-1200],step_ft:12,cols:n,rows:n,heights_b64:b.toString('base64')},
    roads:[{id:'east-west',cls:'street',width_ft:26,points:[[-600,-100],[0,-100],[600,-100]]},
      {id:'north-south',cls:'street_limited',width_ft:24,points:[[0,-600],[0,-100],[0,600]]}],
    houses:Array.from({length:20},(_,i)=>({...house(-300+(i%5)*125,150+Math.floor(i/5)*60,['gable','hip','flat'][i%3],i%2?30:0),estimated:i===1})),
    cover:[{kind:'wood',rings:[ring(-350,-350,700,700),ring(-155,-35,35,70)]},
      {kind:'water',rings:[ring(180,-250,120,80)]}]};
}
const data=fixture();
test('lawn ground, cover blend band and deterministic low-frequency colour noise',()=>{
 const lawn=[.13,.19,.075],dist=(a,b)=>Math.hypot(...a.map((v,i)=>v-b[i]));
 for(const kind of [null,'grass','wood','crop','park','scrub']){
  const d={...fixture(),cover:kind?[{kind,rings:[ring(-600,-600,1200,1200)]}]:[]};
  const height=g.neighbourhoodHeight(d,rect,edge),opts={height,rect,lawnColour:lawn};
  const geo=g.terrainGeometry(d,opts),p=geo.attributes.position,c=geo.attributes.color;let near=0,far=0;
  for(let i=0;i<p.count;i++){
   const x=p.getX(i),y=-p.getZ(i),d=Math.hypot(x-Math.max(rect[0],Math.min(rect[2],x)),y-Math.max(rect[1],Math.min(rect[3],y)));
   const colour=Array.from(c.array.slice(3*i,3*i+3));
   if(d<2.1){near++;assert.ok(dist(colour,lawn)<.004,'edge stays lawn-coloured');}
   if(kind&&kind!=='grass'&&d>30){far++;const cover=g.COVER_COLOURS[kind];for(let j=0;j<3;j++)assert.ok(Math.abs(colour[j]/cover[j]-1)<=.06001);}
   if(!kind||kind==='grass')for(let j=0;j<3;j++)assert.ok(Math.abs(colour[j]/lawn[j]-1)<=.06001);
  }
  assert.ok(near>20);if(kind&&kind!=='grass')assert.ok(far>100);
  const changed=g.terrainGeometry(d,{...opts,lawnColour:[.2,.3,.1]});assert.notEqual(changed,geo,'lawn colour participates in surface cache');
  assert.deepEqual(g.terrainGeometry(d,opts).attributes.color.array,c.array);
 }
 // The stage clips the axis ray exactly 2 ft beyond the rectangle edge.
 const box=rect,d={...fixture(),cover:[{kind:'wood',rings:[ring(-600,-600,1200,1200)]}]};
 const h=g.neighbourhoodHeight(d,box,edge),geo=g.terrainGeometry(d,{height:h,rect:box,lawnColour:lawn});
 const p=geo.attributes.position,c=geo.attributes.color;let seen=0,values=new Set();
 for(let i=0;i<p.count;i++){
  const x=p.getX(i),y=-p.getZ(i),distance=Math.hypot(x-Math.max(box[0],Math.min(box[2],x)),y-Math.max(box[1],Math.min(box[3],y)));
  const colour=Array.from(c.array.slice(3*i,3*i+3));
  if(distance>1&&distance<7){seen++;assert.ok(dist(colour,lawn)<dist(colour,g.COVER_COLOURS.wood));}
  if(distance>30)values.add((colour[0]/g.COVER_COLOURS.wood[0]).toFixed(4));
 }
 assert.ok(seen>0);assert.ok(values.size>10,'not a flat wash');
 const small=g.terrainGeometry(d,{height:h,rect:box,lawnColour:lawn,radiusFt:82,centre:[0,0]});
 const sp=small.attributes.position,sc=small.attributes.color;let twoFeet=0;
 for(let i=0;i<sp.count;i++)if(Math.abs(sp.getX(i)-82)<1e-5&&Math.abs(sp.getZ(i))<1e-5){
  twoFeet++;const colour=Array.from(sc.array.slice(3*i,3*i+3));assert.ok(dist(colour,lawn)<dist(colour,g.COVER_COLOURS.wood));
 }
 assert.ok(twoFeet>0);
});
test('road shared vertices have identical surface normals, including clipped edges',()=>{
 const d=fixture(),h=g.neighbourhoodHeight(d,rect,edge),geo=g.roadGeometry(d,h,{lot:ring(-30,-20,60,40)});
 const p=geo.attributes.position,n=geo.attributes.normal,seen=new Map();let shared=0,sloped=0;
 for(let i=0;i<p.count;i++){
  const key=[p.getX(i),p.getZ(i)].map(v=>v.toFixed(3)).join(','),normal=[n.getX(i),n.getY(i),n.getZ(i)];
  if(seen.has(key)){shared++;assert.ok(Math.hypot(...normal.map((v,k)=>v-seen.get(key)[k]))<1e-3,`normal seam at ${key}`);}else seen.set(key,normal);
  assert.ok(Math.abs(Math.hypot(...normal)-1)<1e-5&&normal[1]>0);if(Math.abs(normal[0])+Math.abs(normal[2])>.001)sloped++;
 }
 assert.ok(shared>100);assert.ok(sloped>100,'normals follow the slope');
});
function build(d,tier='high',r=450,box=rect,lot) {
  const height=g.neighbourhoodHeight(d,box,edge);
  const terrain=g.terrainGeometry(d,{rect:box,radiusFt:r,tier,height});
  const roads=g.roadGeometry(d,height,{radiusFt:r,tier,lot});
  const {walls,roofs}=g.houseGeometry(d,height,{radiusFt:r});
  return {height,terrain,roads,walls,roofs,cards:g.woodCards(d,height,{radiusFt:r,tier})};
}
const geometries=b=>['terrain','roads','walls','roofs'].map(k=>b[k]);
const tris=geo=>(geo.index?geo.index.count:geo.attributes.position.count)/3;
const counts=b=>Object.fromEntries(['terrain','roads','walls','roofs'].map(k=>[k,tris(b[k])]));
const total=b=>geometries(b).reduce((n,geo)=>n+tris(geo),0);
function vertices(geo) {
  const p=geo.attributes.position, out=[];
  for(let i=0;i<p.count;i++) out.push([p.getX(i),p.getY(i),-p.getZ(i)]);
  return out;
}
function triangles(geo, fn) {
  const vs=vertices(geo), idx=geo.index?.array || Array.from({length:vs.length},(_,i)=>i);
  for(let i=0;i<idx.length;i+=3) fn([vs[idx[i]],vs[idx[i+1]],vs[idx[i+2]]],i/3);
}
function finiteAndClipped(b,r=450,centre=[0,0]) {
  for(const geo of geometries(b)) {
    for(const attr of Object.values(geo.attributes)) for(const v of attr.array) assert.ok(Number.isFinite(v));
    for(const [x,h,y] of vertices(geo)) assert.ok(Math.hypot(x-centre[0],y-centre[1])<=r+1e-4, `${x},${y} past ${r}`);
  }
}
function sameGeometry(a,b) {
  assert.deepEqual(Object.keys(a.attributes),Object.keys(b.attributes));
  for(const key of Object.keys(a.attributes)) assert.deepEqual(a.attributes[key].array,b.attributes[key].array);
  assert.deepEqual(a.index?.array,b.index?.array);
}
function surface(geo) {
  const cells=new Map(),step=48;
  triangles(geo,ts=>{
    const den=(ts[1][0]-ts[0][0])*(ts[2][2]-ts[0][2])-(ts[1][2]-ts[0][2])*(ts[2][0]-ts[0][0]);
    if(Math.abs(den)<1e-6) return; // skirts have no plan area
    const xs=ts.map(p=>p[0]),ys=ts.map(p=>p[2]);
    for(let i=Math.floor(Math.min(...xs)/step);i<=Math.floor(Math.max(...xs)/step);i++)
      for(let j=Math.floor(Math.min(...ys)/step);j<=Math.floor(Math.max(...ys)/step);j++) {
        const key=`${i}:${j}`;if(!cells.has(key)) cells.set(key,[]);cells.get(key).push({ts,den});
      }
  });
  return (x,y)=>{
    for(const {ts:[a,b,c],den} of cells.get(`${Math.floor(x/step)}:${Math.floor(y/step)}`)||[]) {
      const u=((x-a[0])*(c[2]-a[2])-(y-a[2])*(c[0]-a[0]))/den;
      const v=((b[0]-a[0])*(y-a[2])-(b[2]-a[2])*(x-a[0]))/den;
      // Float32 road intersections can round a few microns past a mesh edge.
      // Use a plan-distance tolerance, rather than barycentric units (which
      // amplify rounding arbitrarily in thin outer-ring triangles).
      const tolerance=1e-4;
      if(u*den>=-tolerance*Math.hypot(c[0]-a[0],c[2]-a[2])&&v*den>=-tolerance*Math.hypot(b[0]-a[0],b[2]-a[2])&&(1-u-v)*den>=-tolerance*Math.hypot(c[0]-b[0],c[2]-b[2])) return a[1]+u*(b[1]-a[1])+v*(c[1]-a[1]);
    }
  };
}
test('S1 seam skirts face into the yard, height exact and 1.5 feet deep',()=>{
  for(const tier of ['high','low']) {
    const b=build(data,tier);let faces=0;const tops=new Map();
    const positions=b.terrain.attributes.position,colours=b.terrain.attributes.color,normals=b.terrain.attributes.normal;
    for(let i=0;i<positions.count;i++) if(normals.getY(i)>0) tops.set(`${positions.getX(i)}:${positions.getZ(i)}`,[positions.getY(i),...colours.array.slice(3*i,3*i+3)]);
    triangles(b.terrain,(ts,i)=>{
      const xs=ts.map(p=>p[0]),ys=ts.map(p=>p[2]);
      if(Math.abs((xs[1]-xs[0])*(ys[2]-ys[0])-(ys[1]-ys[0])*(xs[2]-xs[0]))>1e-6) return;
      faces++;
      for(const [x,h,y] of ts) {assert.ok(!inside(x,y));assert.ok(Math.min(Math.abs(h-edge(x,y)),Math.abs(h-edge(x,y)+1.5))<1e-4);}
      const idx=b.terrain.index.array,p=b.terrain.attributes.normal;
      for(let j=0;j<3;j++) {
        const id=idx[3*i+j],top=tops.get(`${ts[j][0]}:${-ts[j][2]}`);assert.ok(top,'skirt shares a surface seam vertex');
        assert.ok(Math.min(Math.abs(ts[j][1]-top[0]),Math.abs(ts[j][1]-top[0]+1.5))<1e-4);
        assert.deepEqual(Array.from(colours.array.slice(3*id,3*id+3)),top.slice(1));
      }
      const nx=p.getX(idx[3*i]),nz=p.getZ(idx[3*i]);
      assert.ok(nx*ts[0][0]-nz*ts[0][2]<0,'skirt faces into yard');
    });
    assert.ok(faces>60&&faces%2===0);
  }
});
test('S2 whole road quads and caps gain no pre-splits inside one terrain cell',()=>{
  const d={...fixture(),roads:[],cover:[]},h=g.neighbourhoodHeight(d,rect,edge);
  const terrain=g.terrainGeometry(d,{height:h,tier:'low'});let road;
  triangles(terrain,ts=>{
    if(road||Math.abs(crossPlan(...ts))<1e-5) return;
    const pairs=ts.map((p,i)=>[p,ts[(i+1)%3]]).sort(([a,b],[c,d])=>Math.hypot(d[0]-c[0],d[2]-c[2])-Math.hypot(b[0]-a[0],b[2]-a[2]));
    const [a,b]=pairs[0],dx=b[0]-a[0],dy=b[2]-a[2],length=Math.hypot(dx,dy);
    const mid=[ts.reduce((s,p)=>s+p[0],0)/3,ts.reduce((s,p)=>s+p[2],0)/3];
    if(length>40&&Math.hypot(...mid)>200) road={cls:'street',width_ft:.02,points:[-1,1].map(sign=>[mid[0]+sign*dx/4,mid[1]+sign*dy/4])};
  });
  assert.ok(road,'fixture supplies a cell longer than twelve feet');
  d.roads=[road];
  assert.equal(tris(g.roadGeometry(d,h,{tier:'low'})),18,'one quad (2) and two eight-wedge caps (16)');
});
function crossPlan(a,b,c) {return (b[0]-a[0])*(c[2]-a[2])-(b[2]-a[2])*(c[0]-a[0]);}
test('S2 terrain-to-roads cache builds once and invalidates every frame input',()=>{
  const d={...fixture(),cover:[]};let heightCalls=0;
  const height=(x,y)=>{heightCalls++;return edge(x,y);};
  const opts={height,rect:[...rect],centre:[0,0],radiusFt:450,tier:'high'};
  g.terrainGeometry(d,opts);const once=heightCalls;assert.ok(once>0);
  const roads=g.roadGeometry(d,height,{...opts,rect:[...rect],centre:[0,0]});
  assert.ok(tris(roads)>0);assert.equal(heightCalls,once,'heightCalls spy: terrain is not rebuilt for roads');
  g.terrainGeometry(d,opts);assert.equal(heightCalls,once,'repeat terrain also reuses the surface');
  for(const change of [{rect:[-81,-60,80,60]},{centre:[1,0]},{radiusFt:400},{tier:'low'},{height:(x,y)=>height(x,y)}]) {
    g.terrainGeometry(d,opts);const before=heightCalls;
    g.roadGeometry(d,change.height||height,{...opts,...change});
    assert.ok(heightCalls>before,`rebuild after ${Object.keys(change)[0]} mismatch`);
  }
  g.terrainGeometry(d,opts);const before=heightCalls;
  g.roadGeometry({...d},height,opts);assert.ok(heightCalls>before,'data identity is part of the cache key');
  // Value snapshots must detect callers mutating their option arrays in place.
  for(const key of ['rect','centre']) {
    g.terrainGeometry(d,opts);const before=heightCalls;opts[key][0]-=1;
    g.roadGeometry(d,height,opts);assert.ok(heightCalls>before,`${key} mutation rebuilds`);opts[key][0]+=1;
  }
});
test('forgetTerrain evicts only the matching cached surface',()=>{
  const d=fixture(),height=g.neighbourhoodHeight(d,rect,edge),opts={rect,height,tier:'low'};
  const old=g.terrainGeometry(d,opts),live=g.terrainGeometry(d,{...opts,radiusFt:400});
  g.forgetTerrain(d,old);assert.equal(g.terrainGeometry(d,{...opts,radiusFt:400}),live,'discarding an older build keeps the newer cache');
  g.forgetTerrain(d,live);assert.notEqual(g.terrainGeometry(d,{...opts,radiusFt:400}),live,'matching discarded surface is not retained');
  g.forgetTerrain({},old); // No entry is harmless.
});
test('S2 bumpy DEM roads share terrain chords on both tiers, vertices and centroids',()=>{
  const d=fixture(),bytes=Buffer.alloc(201*201*2);d.cover=[];
  for(let j=0;j<201;j++) for(let i=0;i<201;i++) bytes.writeInt16LE(Math.round(10*(Math.sin((-1200+i*12)/13)+Math.sin((-1200+j*12)/17))),2*(j*201+i));
  d.ground.heights_b64=bytes.toString('base64');
  for(const tier of ['high','low']) {
    const b=build(d,tier),at=surface(b.terrain),roads=g.roadGeometry(d,b.height,{tier});let checked=0;
    triangles(roads,ts=>{
      for(const [x,h,y] of [...ts,ts[0].map((_,k)=>ts.reduce((n,p)=>n+p[k],0)/3)]) {
        const ground=at(x,y);assert.ok(Number.isFinite(ground),`terrain missing at ${x},${y}`);
        assert.ok(h>=ground+.149-1e-4,`${tier}: road ${h} below terrain ${ground}`);checked++;
      }
    });assert.ok(checked>100);
  }
});
test('S3 card filtering avoids roads/houses without changing surviving seeds; N6 dedupes cells',()=>{
  const d={...data,houses:[],cover:[{kind:'wood',rings:[ring(-350,-350,700,700)]}]},h=g.neighbourhoodHeight(d,rect,edge);
  const before=g.woodCards(d,h),seedMap=new Map();
  for(let i=0;i<before.count;i++) seedMap.set(`${before.offsets[3*i]}:${before.offsets[3*i+2]}`,before.seeds[i]);
  const block=house(-220,-220,'hip',0,100,100),after=g.woodCards({...d,houses:[block]},h);
  assert.ok(after.count<before.count);
  for(let i=0;i<after.count;i++) {
    const x=after.offsets[3*i],y=-after.offsets[3*i+2];assert.ok(!(Math.abs(x+220)<50&&Math.abs(y+220)<50));
    assert.equal(after.seeds[i],seedMap.get(`${x}:${-y}`));
    assert.ok(Math.abs(y+100)>=16&&Math.abs(x)>=15,'card lies on road');
  }
  const overlap={...d,cover:[...d.cover,{kind:'wood',rings:[ring(-300,-300,600,600)]}]},cards=g.woodCards(overlap,h),cells=new Set();
  for(let i=0;i<cards.count;i++) {const key=`${Math.floor(cards.offsets[3*i]/Math.sqrt(450))}:${Math.floor(-cards.offsets[3*i+2]/Math.sqrt(450))}`;assert.ok(!cells.has(key));cells.add(key);}
});
test('S4 explicit frame is mandatory, consistent, and supports off-centre stages',()=>{
  const plain=(x,y)=>edge(x,y),h=g.neighbourhoodHeight(data,rect,edge);
  for(const fn of [opts=>g.terrainGeometry(data,{height:plain,...opts}),opts=>g.roadGeometry(data,plain,opts),opts=>g.houseGeometry(data,plain,opts),opts=>g.woodCards(data,plain,opts)]) assert.throws(()=>fn({}),/rect/i);
  for(const centre of [[55,25],[110,20]]) {
    const opts={rect,centre,radiusFt:100,tier:'low'},d={...data,houses:[house(centre[0]+40,centre[1],'hip',0,10,8)],roads:[{cls:'street',width_ft:12,points:[[centre[0]-200,centre[1]+20],[centre[0]+200,centre[1]+20]]}]};
    const b={terrain:g.terrainGeometry(d,{...opts,height:plain}),roads:g.roadGeometry(d,plain,opts),...g.houseGeometry(d,plain,opts)};
    assert.ok(tris(b.walls)>0&&tris(b.roofs)>0&&tris(b.roads)>0);
    finiteAndClipped(b,100,centre);let seam=0;
    for(const [x,z,y] of vertices(b.terrain)) if(Math.min(Math.abs(x+80),Math.abs(x-80),Math.abs(y+60),Math.abs(y-60))<1e-4) {seam++;assert.ok(Math.min(Math.abs(z-edge(x,y)),Math.abs(z-edge(x,y)+1.5))<1e-4);}
    assert.ok(seam>10);
    triangles(b.terrain,ts=>assert.ok(!inside(ts.reduce((n,p)=>n+p[0],0)/3,ts.reduce((n,p)=>n+p[2],0)/3)));
    const cards=g.woodCards(d,plain,opts);assert.ok(cards.count>0);
    for(let i=0;i<cards.count;i++) assert.ok(Math.hypot(cards.offsets[3*i]-centre[0],-cards.offsets[3*i+2]-centre[1])<=100+1e-4);
  }
  assert.ok(!Object.hasOwn(h,'centre'));
  for(const fn of [opts=>g.terrainGeometry(data,{height:h,...opts}),opts=>g.roadGeometry(data,h,opts),opts=>g.houseGeometry(data,h,opts),opts=>g.woodCards(data,h,opts)]) assert.throws(()=>fn({rect:[-81,-60,80,60]}),/rect/i);
});
test('lot-only road cutout keeps the front street on yard ground, including concave lots',()=>{
  const lot=[[-25,-25],[25,-25],[25,25],[0,25],[0,0],[-25,0]],d={...data,cover:[],roads:[{cls:'street',width_ft:12,points:[[-200,-10],[200,-10]]},{cls:'street',width_ft:12,points:[[-200,10],[200,10]]}]};
  const h=g.neighbourhoodHeight(d,rect,()=>7),roads=g.roadGeometry(d,h,{lot});let yard=0;
  triangles(roads,ts=>{
    for(let i=1;i<8;i++) for(let j=1;j<8-i;j++) {const k=8-i-j,x=(ts[0][0]*i+ts[1][0]*j+ts[2][0]*k)/8,y=(ts[0][2]*i+ts[1][2]*j+ts[2][2]*k)/8;assert.ok(!(x>-25+1e-5&&x<25-1e-5&&y>-25+1e-5&&y<0-1e-5));assert.ok(!(x>0+1e-5&&x<25-1e-5&&y>=0&&y<25-1e-5));}
    for(const [x,z,y] of ts) if(inside(x,y)) {yard++;assert.ok(Math.abs(z-7.15)<1e-4);}
  });assert.ok(yard>0);
  triangles(g.roadGeometry(d,h),ts=>assert.ok(!inside(ts.reduce((n,p)=>n+p[0],0)/3,ts.reduce((n,p)=>n+p[2],0)/3)));
  // A one-foot grade-mark hill over six feet bends across the ribbon as well
  // as along it, so a longitudinal split alone cannot keep the road above it.
  const bumpyEdge=(x,y)=>{const t=Math.max(0,1-Math.hypot(x+50,y+10)/6);return 7+t*t*(3-2*t);};
  const bumpy=g.neighbourhoodHeight(d,rect,bumpyEdge);let probes=0;
  triangles(g.roadGeometry(d,bumpy,{lot}),ts=>{
    for(const [x,z,y] of [...ts,ts[0].map((_,k)=>ts.reduce((s,p)=>s+p[k],0)/3)]) if(inside(x,y)) {
      assert.ok(z>=bumpy(x,y),`in-rect road ${z} below yard ${bumpy(x,y)} at ${x},${y}`);probes++;
    }
    if(ts.every(p=>inside(p[0],p[2]))) for(const axis of [0,2]) assert.ok(Math.max(...ts.map(p=>p[axis]))-Math.min(...ts.map(p=>p[axis]))<=2+1e-4,'in-rect pieces are at most two feet across');
  });assert.ok(probes>100);
});
test('S5 pitched soffits face down and cover the roof rectangle; flat parapets use tall siding',()=>{
  const h=g.neighbourhoodHeight(data,rect,()=>0);
  for(const roof of ['gable','hip']) {
    const d={...data,houses:[house(200,0,roof)]},out=g.houseGeometry(d,h);let area=0;
    triangles(out.roofs,(ts,i)=>{if(out.roofs.attributes.normal.getY(i*3)<-.99) {area+=Math.abs((ts[1][0]-ts[0][0])*(ts[2][2]-ts[0][2])-(ts[1][2]-ts[0][2])*(ts[2][0]-ts[0][0]))/2;assert.ok(ts.every(p=>Math.abs(p[1]-ts[0][1])<1e-5));}});
    assert.ok(Math.abs(area-600)<1e-3);
  }
  const flat=house(200,0,'flat');flat.height_ft=4;const out=g.houseGeometry({...data,houses:[flat]},h),vs=vertices(out.walls),base=Math.min(...vs.map(p=>p[1]))+1;
  assert.ok(Math.max(...vs.map(p=>p[1]))>=base+10-1e-4);
  let parapet=0;triangles(out.walls,ts=>{if(ts.every(p=>p[1]>=base+8-1e-4)) parapet++;});assert.equal(parapet,8);
  const colors=out.walls.attributes.color;for(let i=3;i<colors.array.length;i++) assert.ok(Math.abs(colors.array[i]-colors.array[i%3])<1e-6);
});
test('N2 limited streets sit 0.01 feet above ordinary streets',()=>{
  const road={cls:'street',width_ft:20,points:[[150,0],[250,0]]},d={...data,roads:[road],cover:[]},h=g.neighbourhoodHeight(d,rect,edge);
  const a=vertices(g.roadGeometry(d,h)),b=vertices(g.roadGeometry({...d,roads:[{...road,cls:'street_limited'}]},h));assert.equal(a.length,b.length);
  for(let i=0;i<a.length;i++) assert.ok(Math.abs(b[i][1]-a[i][1]-.01)<1e-5);
});
test('the synthetic payload honours the unchanged contract',()=>assert.deepEqual(c.validateNeighbourhood(data),[]));
const high=build(data), low=build(data,'low');
test('height blend, exact rectangle seam, and upward smooth terrain normals',()=>{
  const h=high.height, map=c.groundSampler(data.ground);
  assert.equal(h(110,0),map(110,0));
  const p=high.terrain.attributes.position, n=high.terrain.attributes.normal;
  let seam=0, far=0;
  for(let i=0;i<p.count;i++) {
    const x=p.getX(i),y=-p.getZ(i),z=p.getY(i);
    if(Math.abs(n.getY(i))<1e-6) continue; // separately checked seam skirts
    const d=Math.hypot(x-Math.max(rect[0],Math.min(rect[2],x)),y-Math.max(rect[1],Math.min(rect[3],y)));
    if(d<1e-4) {
      seam++; assert.ok(Math.abs(z-edge(x,y))<1e-4);
      assert.ok(Math.min(Math.abs(x-rect[0]),Math.abs(x-rect[2]),Math.abs(y-rect[1]),Math.abs(y-rect[3]))<1e-4);
    }
    if(d>=30 && !(x>=180&&x<=300&&y>=-250&&y<=-170)) {far++; assert.ok(Math.abs(z-map(x,y))<1e-4);}
    assert.ok(n.getY(i)>0,'terrain normal points up');
  }
  assert.ok(seam>60); assert.ok(far>100);
});
test('terrain and roads have no triangles intersecting the yard interior',()=>{
  for(const geo of [high.terrain,high.roads,low.terrain]) triangles(geo,ts=>{
    // Interior barycentric probes catch triangles crossing the rectangle even
    // when all three vertices lie on or beyond its edges.
    for(let i=1;i<8;i++) for(let j=1;j<8-i;j++) {
      const k=8-i-j;
      assert.ok(!inside((ts[0][0]*i+ts[1][0]*j+ts[2][0]*k)/8,(ts[0][2]*i+ts[1][2]*j+ts[2][2]*k)/8));
    }
  });
});
test('all attributes finite; every builder respects the circle and defaults',()=>{
  finiteAndClipped(high); finiteAndClipped(low);
  const small=build({...data,radius_ft:200},'max',450); finiteAndClipped(small,200);
  const missing={...data,ground:null,missing:['elevation']}; finiteAndClipped(build(missing));
  const h=g.neighbourhoodHeight(data,rect,edge);
  assert.equal(g.terrainGeometry(data,{rect,height:h}).isBufferGeometry,true);
  assert.equal(g.roadGeometry(data,h,{}).index,null);
});
test('water is flat at the minimum polygon ground height; cover holes use lawn',()=>{
  const p=high.terrain.attributes.position, colours=high.terrain.attributes.color;
  const map=c.groundSampler(data.ground), waterMin=map(180,-250);
  let hole=0,water=0;
  for(let i=0;i<p.count;i++) {
    const x=p.getX(i),y=-p.getZ(i), colour=[colours.getX(i),colours.getY(i),colours.getZ(i)];
    if(x>180&&x<300&&y>-250&&y<-170) {water++;assert.ok(Math.abs(p.getY(i)-waterMin)<1e-4);}
    if(x>-155&&x<-120&&y>-35&&y<35) {
      hole++; for(let j=0;j<3;j++) assert.ok(Math.abs(colour[j]/g.COVER_COLOURS.ground[j]-1)<=.06001);
    }
  }
  assert.ok(hole>0);assert.ok(water>0);
});
test('water minimum includes interior DEM low points off the polygon sampling grid',()=>{
  const pond=structuredClone(data),bytes=Buffer.from(pond.ground.heights_b64,'base64');
  bytes.writeInt16LE(-500,2*(82*201+120)); // (240,-216): not on the pond's 12 ft sampling origin.
  pond.ground.heights_b64=bytes.toString('base64');
  const b=build(pond),p=b.terrain.attributes.position;
  let seen=0;
  for(let i=0;i<p.count;i++) if(p.getX(i)>180&&p.getX(i)<300&&-p.getZ(i)>-250&&-p.getZ(i)<-170) {
    seen++;assert.ok(Math.abs(p.getY(i)+50)<1e-4);
  }
  assert.ok(seen>0);
});
test('every geometry and card array is byte-identical on repeat builds; max is high',()=>{
  for(const second of [build(data),build(data,'max')]) {
    for(const key of ['terrain','roads','walls','roofs']) sameGeometry(high[key],second[key]);
    assert.deepEqual(high.cards,second.cards);
  }
});
test('gable ridge follows the supplied angle; hip ridge is inset; flat has a two foot parapet',()=>{
  const at=g.neighbourhoodHeight(data,rect,()=>0), angle=37, baseHouse=house(200,0,'gable',angle,40,20);
  const ridge=roof=>{
    const out=g.houseGeometry({...data,houses:[{...baseHouse,roof}]},at,{radiusFt:450});
    const vs=vertices(out.roofs), top=Math.max(...vs.map(p=>p[1]));
    const unique=[...new Map(vs.filter(p=>Math.abs(p[1]-top)<1e-4).map(p=>[`${p[0]},${p[2]}`,p])).values()];
    return {out,top,unique};
  };
  const ga=ridge('gable'),hi=ridge('hip'),fl=ridge('flat');
  assert.equal(ga.unique.length,2);assert.equal(hi.unique.length,2);
  const length=r=>Math.hypot(r.unique[1][0]-r.unique[0][0],r.unique[1][2]-r.unique[0][2]);
  assert.ok(length(hi)<length(ga)-10);
  const a=ga.unique[0],b=ga.unique[1], rad=angle*Math.PI/180;
  assert.ok(Math.abs((b[0]-a[0])*Math.sin(rad)-(b[2]-a[2])*Math.cos(rad))<1e-4);
  const minBase=Math.min(...baseHouse.outline.map(p=>at(...p)),at(200,0));
  assert.ok(Math.abs(fl.top-(minBase+baseHouse.height_ft+2))<1e-4);
  const short=g.houseGeometry({...data,houses:[{...baseHouse,height_ft:10}]},at,{radiusFt:450});
  const wallTop=Math.max(...vertices(short.walls).map(p=>p[1]));
  assert.ok(wallTop-minBase>=8-1e-4);
});
test('walls point outward for either outline winding and roofs point up',()=>{
  for(const reverse of [false,true]) for(const roof of ['gable','hip','flat']) {
    const h=house(200,0,roof,31); if(reverse) h.outline.reverse();
    const out=g.houseGeometry({...data,houses:[h]},high.height,{radiusFt:450});
    const p=out.walls.attributes.position,n=out.walls.attributes.normal;
    for(let i=0;i<p.count;i+=3) {
      const x=(p.getX(i)+p.getX(i+1)+p.getX(i+2))/3-200;
      const z=(p.getZ(i)+p.getZ(i+1)+p.getZ(i+2))/3;
      assert.ok(x*n.getX(i)+z*n.getZ(i)>0,'wall normal faces outward');
    }
    const rn=out.roofs.attributes.normal;
    for(let i=0;i<rn.count;i++) assert.ok(rn.getY(i)>=-1e-6||rn.getY(i)<-.999,'roof surfaces face up/outward or are soffits');
  }
});
test('straddling houses are dropped whole, including roof overhang corners',()=>{
  const boundary=house(448,0,'hip'), kept=house(300,0,'gable');
  const a=g.houseGeometry({...data,houses:[boundary,kept]},high.height,{radiusFt:450});
  const b=g.houseGeometry({...data,houses:[kept]},high.height,{radiusFt:450});
  sameGeometry(a.walls,b.walls); sameGeometry(a.roofs,b.roofs);
});
test('house foundations use the lowest vertex/centroid; estimates are 35 percent paler',()=>{
  const h=house(240,80,'hip'), d={...data,houses:[h]};
  const actual=g.houseGeometry(d,high.height,{radiusFt:450});
  const estimated=g.houseGeometry({...d,houses:[{...h,estimated:true}]},high.height,{radiusFt:450});
  const min=Math.min(...h.outline.map(p=>high.height(...p)),high.height(240,80));
  assert.ok(Math.abs(Math.min(...vertices(actual.walls).map(p=>p[1]))-(min-1))<1e-4);
  const a=actual.walls.attributes.color,b=estimated.walls.attributes.color;
  for(let j=0;j<3;j++) assert.ok(Math.abs(b.array[j]-(a.array[j]*.65+[.68,.69,.70][j]*.35))<1e-6);
  assert.deepEqual(actual.walls.attributes.position.array,estimated.walls.attributes.position.array);
});
test('roads drape on terrain cells, fill junctions, colour classes, and handle sharp/repeated points',()=>{
  const roadData={...data,roads:[...data.roads,{id:'sharp',cls:'primary',width_ft:30,points:[[-300,200],[-200,200],[-200,200],[-298,205]]}]};
  const roads=g.roadGeometry(roadData,high.height,{radiusFt:450}), p=roads.attributes.position;
  const at=surface(high.terrain),colours=roads.attributes.color;
  for(let i=0;i<p.count;i++) {
    const lift=Math.abs(colours.getX(i)-.145)<1e-5?.16:.15;
    assert.ok(Math.abs(p.getY(i)-at(p.getX(i),-p.getZ(i))-lift)<1e-4);
  }
  let junction=false;
  triangles(roads,ts=>{
    const area=(a,b,d)=>(b[0]-a[0])*(d[2]-a[2])-(b[2]-a[2])*(d[0]-a[0]);
    const q=[0,0,-100];
    if(ts.every((a,i)=>area(a,ts[(i+1)%3],q)>=-1e-6)) junction=true;
  });
  assert.ok(junction,'crossing centre is covered');
  assert.ok(new Set(Array.from(roads.attributes.color.array).map(v=>v.toFixed(5))).size>=2);
});
test('wood cards respect holes, yard, radius, density, deterministic seeds and both caps',()=>{
  for(const [i,tier] of ['high','low'].entries()) {
    const wood={...data,cover:[{kind:'wood',rings:[ring(-1100,-1100,2200,2200),ring(-200,-200,400,400)]}]};
    const h=g.neighbourhoodHeight(wood,rect,edge), cards=g.woodCards(wood,h,{radiusFt:1100,tier});
    assert.equal(cards.count,g.TIER_LIMITS[tier].cards);
    assert.equal(cards.offsets.length,cards.count*3);
    const quadrants=[0,0,0,0];
    for(let j=0;j<cards.count;j++) {
      const [x,z,ny]=cards.offsets.slice(j*3,j*3+3),y=-ny;
      assert.ok(Math.hypot(x,y)<=1100+1e-4); assert.ok(!inside(x,y));
      assert.ok(!(x>-200&&x<200&&y>-200&&y<200));
      assert.ok(Math.abs(z-h(x,y))<1e-4);
      assert.ok(cards.scales[j]>=.8-1e-6&&cards.scales[j]<=1.25);
      assert.ok(cards.rotations[j]>=0&&cards.rotations[j]<=2*Math.PI);
      quadrants[(x>0?1:0)+(y>0?2:0)]++;
    }
    for(const n of quadrants) assert.ok(n>cards.count*.15,'thinning retains every quadrant');
    assert.deepEqual(cards,g.woodCards(wood,h,{radiusFt:1100,tier}));
  }
});
test('nonzero rectangle centre, tiny stages, empty data and degenerate features stay finite',()=>{
  const box=[120,160,280,280], empty={...data,roads:[],houses:[],cover:[]};
  finiteAndClipped(build(empty,'low',150,box),150,[200,220]);
  const tiny=build(empty,'high',20); finiteAndClipped(tiny,20); assert.equal(tris(tiny.terrain),0);
  const deg={...empty,roads:[{id:'same',cls:'street',width_ft:26,points:[[200,0],[200,0]]}],
    houses:[{...house(200,0),outline:[[200,0],[201,0],[202,0]]}]};
  finiteAndClipped(build(deg));
});
test('a stage cutting through rectangle corners never emits terrain or roads inside the yard',()=>{
  for(const r of [70,90,100]) {
    const b=build(data,'low',r); finiteAndClipped(b,r);
    for(const geo of [b.terrain,b.roads]) triangles(geo,ts=>{
      assert.ok(!inside(ts.reduce((n,p)=>n+p[0],0)/3,ts.reduce((n,p)=>n+p[2],0)/3));
    });
  }
});
test('dense fixture budgets and Node build timings, high and low',()=>{
  const dense={...data,houses:Array.from({length:500},(_,i)=>house(-380+(i%25)*31, -320+Math.floor(i/25)*32,['gable','hip','flat'][i%3],0,20,14)),
    roads:Array.from({length:24},(_,i)=>({id:`dense-${i}`,cls:'street',width_ft:20,points:i%2?[[-600,-360+i*30],[600,-360+i*30]]:[[-360+i*30,-600],[-360+i*30,600]]})),
    cover:[{kind:'wood',rings:[ring(-600,-600,1200,1200)]}]};
  let highTerrain=0;
  for(const tier of ['high','low']) {
    const t=performance.now(),b=build(dense,tier,450,rect,ring(-30,-20,60,40)),ms=performance.now()-t;
    finiteAndClipped(b); assert.ok(total(b)<(tier==='high'?150000:75000));
    // Houses retain the same shells; terrain, roads and cards accept a tier.
    // the low TOTAL budget is half the 150k ceiling, not half any arbitrary
    // fixture's high total. Check the terrain reduction independently.
    if(tier==='high') highTerrain=tris(b.terrain); else assert.ok(tris(b.terrain)<=highTerrain/2);
    console.log('DENSE',tier,JSON.stringify(counts(b)),`total=${total(b)} build_ms=${ms.toFixed(2)}`);
  }
  for(const [tier,b] of [['high',high],['low',low]]) console.log('FIXTURE',tier,JSON.stringify(counts(b)),`total=${total(b)}`);
});
test('tight corners and cul-de-sac inner edges never fold outside the ribbon',()=>{
  const distanceToSegment=(p,a,b)=>{const dx=b[0]-a[0],dy=b[1]-a[1],t=Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/(dx*dx+dy*dy)));return Math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy);};
  for(const points of [[[160,100],[180,100],[180,105],[160,105]],Array.from({length:13},(_,i)=>[200+8*Math.cos(i*Math.PI/6),180+8*Math.sin(i*Math.PI/6)])]) {
    const d={...data,roads:[{cls:'street',width_ft:26,points}]},h=g.neighbourhoodHeight(d,rect,edge);
    const road=g.roadGeometry(d,h,{rect,centre:[0,0]});assert.ok(tris(road)>0);
    triangles(road,ts=>{for(let a=0;a<=8;a++)for(let b=0;b<=8-a;b++){
      const p=[0,2].map(k=>(ts[0][k]*a+ts[1][k]*b+ts[2][k]*(8-a-b))/8);
      assert.ok(Math.min(...points.slice(1).map((q,i)=>distanceToSegment(p,points[i],q)))<=13.01,`outside ribbon at ${p}`);
    }});
  }
});
console.log(`${passed}/${passed+failed} passed`);
if(failed) process.exit(1);
"""


def main():
    code, out = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(out)
    return 1 if code is None else code


if __name__ == '__main__':
    sys.exit(main())
