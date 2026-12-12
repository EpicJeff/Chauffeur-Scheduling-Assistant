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
function build(d,tier='high',r=450,box=rect) {
  const height=g.neighbourhoodHeight(d,box,edge);
  const terrain=g.terrainGeometry(d,{rect:box,radiusFt:r,tier,height});
  const roads=g.roadGeometry(d,height,{radiusFt:r});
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
test('the synthetic payload honours the unchanged contract',()=>assert.deepEqual(c.validateNeighbourhood(data),[]));
const high=build(data), low=build(data,'low');
test('height blend, exact rectangle seam, and upward smooth terrain normals',()=>{
  const h=high.height, map=c.groundSampler(data.ground);
  assert.equal(h(110,0),map(110,0));
  const p=high.terrain.attributes.position, n=high.terrain.attributes.normal;
  let seam=0, far=0;
  for(let i=0;i<p.count;i++) {
    const x=p.getX(i),y=-p.getZ(i),z=p.getY(i);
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
test('water is flat at the minimum polygon ground height; cover holes use bare ground',()=>{
  const p=high.terrain.attributes.position, colours=high.terrain.attributes.color;
  const map=c.groundSampler(data.ground), waterMin=map(180,-250);
  let hole=0,water=0;
  for(let i=0;i<p.count;i++) {
    const x=p.getX(i),y=-p.getZ(i), colour=[colours.getX(i),colours.getY(i),colours.getZ(i)];
    if(x>180&&x<300&&y>-250&&y<-170) {water++;assert.ok(Math.abs(p.getY(i)-waterMin)<1e-4);}
    if(x>-155&&x<-120&&y>-35&&y<35) {
      hole++; for(let j=0;j<3;j++) assert.ok(Math.abs(colour[j]-g.COVER_COLOURS.ground[j])<1e-6);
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
    for(let i=0;i<rn.count;i++) assert.ok(rn.getY(i)>=-1e-6,'roof surfaces face up or outward');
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
test('roads drape at twelve feet, fill junctions, colour classes, and handle sharp/repeated points',()=>{
  const roadData={...data,roads:[...data.roads,{id:'sharp',cls:'primary',width_ft:30,points:[[-300,200],[-200,200],[-200,200],[-298,205]]}]};
  const roads=g.roadGeometry(roadData,high.height,{radiusFt:450}), p=roads.attributes.position;
  for(let i=0;i<p.count;i++) assert.ok(Math.abs(p.getY(i)-high.height(p.getX(i),-p.getZ(i))-.15)<1e-4);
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
    assert.deepEqual(cards,g.woodCards({...wood,houses:[]},h,{radiusFt:1100,tier}));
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
    const t=performance.now(),b=build(dense,tier),ms=performance.now()-t;
    finiteAndClipped(b); assert.ok(total(b)<(tier==='high'?150000:75000));
    // Only terrain/cards accept a tier. Houses/roads remain the same shells;
    // the low TOTAL budget is half the 150k ceiling, not half any arbitrary
    // fixture's high total. Check the terrain reduction independently.
    if(tier==='high') highTerrain=tris(b.terrain); else assert.ok(tris(b.terrain)<=highTerrain/2);
    console.log('DENSE',tier,JSON.stringify(counts(b)),`total=${total(b)} build_ms=${ms.toFixed(2)}`);
  }
  for(const [tier,b] of [['high',high],['low',low]]) console.log('FIXTURE',tier,JSON.stringify(counts(b)),`total=${total(b)}`);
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
