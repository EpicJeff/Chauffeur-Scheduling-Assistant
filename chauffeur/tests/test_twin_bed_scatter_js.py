"""Pure bed scatter contract, executed by Node against the shipped ES module."""
import json
from pathlib import Path
import sys
from twin_editor_dom import run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = r"""
import assert from 'node:assert/strict';
import {registerHooks} from 'node:module';
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
const input=JSON.parse(readFileSync(process.argv[2],'utf8'));
const file=p=>pathToFileURL(input.root+'/'+p).href;
registerHooks({load(url,ctx,next){return url.endsWith('.js')?{...next(url,{...ctx,format:'module'}),format:'module'}:next(url,ctx);}});
const {scatterBed}=await import(file('static/twin/bed_scatter.js'));
const table=(await import(file('static/twin/plant_mix_fields.js'))).default;
assert.deepEqual(table,input.table,'browser and server table parity');
const results=[];let checks=0;
async function test(name,fn){checks++;try{await fn();console.log('PASS '+name);}catch(e){results.push(name);console.log('FAIL '+name+' '+e.stack);}}
const rect=(w=24,h=16)=>[[0,0],[w,0],[w,h],[0,h]];
const bed=(polygon=rect())=>({id:'bed-test',polygon,plants:{seed:17}});
const row=(id='r-1234abcd',extra={})=>({id,plant:{preset:'Bush 1'},...extra});
const mix=(rows=[row()],extra={})=>({rows,fill:1,inset_ft:.5,...extra});
const dist=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
function edge(p,poly){return Math.min(...poly.map((a,i)=>{const b=poly[(i+1)%poly.length],dx=b[0]-a[0],dy=b[1]-a[1],t=Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/(dx*dx+dy*dy||1)));return dist(p,[a[0]+t*dx,a[1]+t*dy]);}));}
function inside(p,poly){let hit=false;for(let i=0,j=poly.length-1;i<poly.length;j=i++){const a=poly[i],b=poly[j];if((a[1]>p[1])!==(b[1]>p[1])&&p[0]<(b[0]-a[0])*(p[1]-a[1])/(b[1]-a[1])+a[0])hit=!hit;}return hit;}
const radius=(p,m)=>Math.max(...p.size.slice(0,2))/2*(m.rows.find(r=>r.id===p.row)?.spacing??1);
function packed(plants,m){for(let i=0;i<plants.length;i++)for(let j=0;j<i;j++)assert.ok(dist(plants[i].at,plants[j].at)+1e-9>=radius(plants[i],m)+radius(plants[j],m),'footprint overlap');}
await test('determinism, defaults, bounds, facing and stable keys',()=>{
 const b=bed(),m=mix(),copy=JSON.stringify([b,m]),a=scatterBed(b,m),again=scatterBed(b,m);
 assert.equal(JSON.stringify(a),JSON.stringify(again));assert.equal(JSON.stringify([b,m]),copy);
 assert.ok(a.plants.length>15,'a useful spread of plants');
 assert.deepEqual(a.plants.map(p=>p.key),a.plants.map(p=>p.key).sort());
 assert.equal(new Set(a.plants.map(p=>p.key)).size,a.plants.length);
 for(const p of a.plants){assert.ok(inside(p.at,b.polygon));assert.ok(edge(p.at,b.polygon)>=.5-1e-9);
  assert.equal(p.size[0],p.size[1]);assert.equal(p.size[1],p.size[2]);assert.ok(p.size[0]>=1.5&&p.size[0]<=2.5);
  assert.ok(p.rotation>=0&&p.rotation<360);assert.ok(Number.isInteger(p.seed)&&p.seed>=0&&p.seed<=2147483647);}
 const explicit=mix(m.rows.map(r=>({...Object.fromEntries(table.row_fields.map(f=>[f.path,f.default])),...r})),Object.fromEntries(table.mix_fields.map(f=>[f.path,f.default])));
 assert.deepEqual(scatterBed(b,{}),{plants:[],truncated:false});
 assert.deepEqual(scatterBed(b,{rows:m.rows}),scatterBed(b,explicit));packed(a.plants,m);
 const flat=mix([row('r-1234abcd',{random_facing:false,keep_proportions:false,width_ft:[1,3],depth_ft:[1,3],height_ft:[1,3]})]);
 const varied=scatterBed(b,flat).plants;assert.ok(varied.length>10);assert.ok(varied.every(p=>p.rotation===0));assert.ok(varied.some(p=>p.size[0]!==p.size[1]));
 assert.notEqual(JSON.stringify(a),JSON.stringify(scatterBed({...b,plants:{seed:18}},m)));
});
await test('fill is a subset without resampling',()=>{
 const b=bed(),m=mix(),full=scatterBed(b,m),thin=scatterBed(b,{...m,fill:.4});
 const byKey=new Map(full.plants.map(p=>[p.key,p]));assert.ok(thin.plants.length>0&&thin.plants.length<full.plants.length);
 for(const p of thin.plants)assert.deepEqual(p,byKey.get(p.key));assert.equal(thin.truncated,full.truncated);
});
await test('edge, centre and anywhere bands including clump members',()=>{
 for(const place of ['edge','centre','anywhere']){
  const b=bed(),m=mix([row('r-1234abcd',{place,edge_band_ft:3,clump:[3,6]})]),a=scatterBed(b,m);
  assert.ok(a.plants.length>5,place);
  for(const p of a.plants){const d=edge(p.at,b.polygon);if(place==='edge')assert.ok(d<=3+1e-9);if(place==='centre')assert.ok(d>3);}
  packed(a.plants,m);
 }
});
await test('fixed clumps form rings within size and spread bounds',()=>{
 // Touching members must survive floating point noise in the ring calculation.
 for(const bounds of [[2,2],[3,3],[4,4],[2,4]]){
  const b=bed(rect(1000,1000));b.plants.seed=2;
  const r=row('r-1234abcd',{width_ft:[8,8],depth_ft:[8,8],height_ft:[2,2],clump:bounds,clump_spread:0});
  const m=mix([r]),plants=scatterBed(b,m).plants,ordered=[...plants].sort((a,b)=>Number(a.key.split(':')[1])-Number(b.key.split(':')[1]));
  assert.ok(ordered.length>bounds[1]);let count=1;
  while(count<ordered.length&&Math.abs(dist(ordered[0].at,ordered[count].at)-8)<1e-7)count++;
  assert.ok(count>=bounds[0]&&count<=bounds[1],`clump count ${count} in ${bounds}`);packed(plants,m);
 }
 for(const spread of [.5,1]){
  const b=bed(rect(1000,1000));b.plants.seed=2;
  const r=row('r-1234abcd',{width_ft:[8,8],depth_ft:[8,8],clump:[2,2],clump_spread:spread});
  const ordered=scatterBed(b,mix([r])).plants.sort((a,b)=>Number(a.key.split(':')[1])-Number(b.key.split(':')[1]));
  const ring=dist(ordered[0].at,ordered[1].at);assert.ok(ring>=8&&ring<=8*(1+2*spread));
 }
});
await test('blockers, circles, holes and stored pins',()=>{
 const b=bed(rect(30,24)),m=mix([row('r-1234abcd',{spacing:1.3})]);
 const pin={row:'r-1234abcd',at:[12,12],size:[3,4,5],rotation:36,seed:99};b.plants.pins=[pin];b.plants.holes=[[5,5,3]];
 const blocker=[[18,0],[23,0],[23,20],[18,20]],circle={at:[8,17],r:3};
 const a=scatterBed(b,m,{blockers:[blocker],circles:[circle]});assert.ok(a.plants.length>5);
 assert.deepEqual(a.plants.find(p=>p.pinned),{key:'pin:0',...pin,pinned:true});
 const gen=a.plants.filter(p=>!p.pinned);
 packed(gen,m);
 const phys=p=>Math.max(...p.size.slice(0,2))/2;
 for(const p of gen){const r=radius(p,m);assert.ok(!inside(p.at,blocker));assert.ok(edge(p.at,blocker)+1e-9>=r);assert.ok(dist(p.at,circle.at)>=circle.r);assert.ok(dist(p.at,pin.at)+1e-9>=phys(p)+phys(pin));assert.ok(dist(p.at,[5,5])>=3);}
 assert.deepEqual(scatterBed(b,{...m,fill:.1}).plants.find(p=>p.pinned),{key:'pin:0',...pin,pinned:true});
 assert.deepEqual(scatterBed(b,mix([])).plants,[{key:'pin:0',...pin,pinned:true}]);
});
await test('row B size changes preserve distant row A',()=>{
 const b=bed(rect(40,40)),a=row('r-aaaaaaaa',{place:'edge',edge_band_ft:1,width_ft:[.5,.5],depth_ft:[.5,.5],clump:[1,1]}),
       r=row('r-bbbbbbbb',{place:'centre',edge_band_ft:8,width_ft:[1,1],depth_ft:[1,1],clump:[1,1]});
 const first=scatterBed(b,mix([a,r])).plants,second=scatterBed(b,mix([a,{...r,width_ft:[2,2],depth_ft:[2,2]}])).plants;
 const A=first.filter(p=>p.row===a.id),B=[...first,...second].filter(p=>p.row===r.id);
 assert.ok(A.length>5&&B.length>5);assert.ok(A.every(p=>B.every(q=>dist(p.at,q.at)>2)));
 assert.deepEqual(second.filter(p=>p.row===a.id),A);
});
await test('zero weight, empty, concave and either winding',()=>{
 assert.deepEqual(scatterBed(bed(),mix([])),{plants:[],truncated:false});
 assert.deepEqual(scatterBed(bed(),mix([row('r-1234abcd',{weight:0})])),{plants:[],truncated:false});
 const poly=[[0,0],[24,0],[24,6],[6,6],[6,24],[0,24]];
 for(const polygon of [poly,[...poly].reverse()]){
  const b=bed(polygon),m=mix(),plants=scatterBed(b,m).plants;assert.ok(plants.length>10);
  assert.ok(plants.every(p=>inside(p.at,poly)&&edge(p.at,poly)>=.5-1e-9));packed(plants,m);
 }
});
await test('plant and grid limits report truncation before fill thinning',()=>{
 const huge=bed(rect(100000,100000)),m=mix([row('r-1234abcd',{width_ft:[.2,.2],depth_ft:[.2,.2],clump:[12,12]})]);
 const a=scatterBed(huge,m);assert.equal(a.truncated,true);assert.equal(a.plants.length,2000);
 const thin=scatterBed(huge,{...m,fill:.1});assert.equal(thin.truncated,true);assert.ok(thin.plants.length<2000);
 const blocked=scatterBed(bed(rect(200,200)),m,{blockers:[rect(200,200)]});
 assert.deepEqual(blocked,{plants:[],truncated:true},'grid budget alone also truncates');
 const below=scatterBed(bed(rect(199,125)),m,{blockers:[rect(199,125)]});
 assert.deepEqual(below,{plants:[],truncated:false},'an exhausted grid below the cap is complete');
});
await test('tiny plants can fill a small bed',()=>{
 const b=bed(rect(3,3)),m=mix([row('r-1234abcd',{width_ft:[.2,.2],depth_ft:[.2,.2],clump:[1,1]})],{inset_ft:.1});
 const a=scatterBed(b,m);assert.ok(a.plants.length>50,'proposal spacing must permit the smallest footprints');packed(a.plants,m);
});
await test('normal beds complete densely and quickly',()=>{
 const m=mix([row('r-aaaaaaaa',{place:'centre',width_ft:[2,3],depth_ft:[2,3]}),
              row('r-bbbbbbbb',{place:'edge',width_ft:[.8,1.2],depth_ft:[.8,1.2]})]);
 const rotate=p=>p.map(([x,y])=>[(x-y)/Math.SQRT2,(x+y)/Math.SQRT2]);
 for(const [label,polygon,minimum] of [['12x4',rect(12,4),12],['15x10',rect(15,10),40],
      ['24x16',rect(24,16),85],['30x4 rotated 45deg',rotate(rect(30,4)),30],['60x40',rect(60,40),300]]){
  const b=bed(polygon),start=performance.now(),a=scatterBed(b,m),ms=performance.now()-start;
  console.log(`SCATTER ${label}: ${a.plants.length} plants, truncated=${a.truncated}, ${ms.toFixed(3)} ms`);
  assert.equal(a.truncated,false,label);assert.ok(a.plants.length>=minimum,`${label}: sensible count`);packed(a.plants,m);
  if(label==='15x10')assert.ok(ms<150,`15x10 scatter ${ms} ms`);
 }
 // With no inset, all 400 sq ft are available to the coverage benchmark.
 const b=bed(rect(20,20)),shrubs=mix([row('r-1234abcd',{width_ft:[2,2],depth_ft:[2,2],clump:[1,1]})],{inset_ft:0});
 const a=scatterBed(b,shrubs),coverage=a.plants.length*Math.PI/400;
 console.log(`SCATTER 20x20 shrubs: ${a.plants.length} plants, coverage=${(coverage*100).toFixed(2)}%, truncated=${a.truncated}`);
 assert.equal(a.truncated,false);assert.ok(coverage>=.55,`footprint coverage ${coverage}`);packed(a.plants,shrubs);
 // Compare area scaling with a uniform mix. Edge-only small plants scale with
 // perimeter, so their share naturally falls as a bed grows in both axes.
 const small=scatterBed(bed(rect(15,10)),shrubs),large=scatterBed(bed(rect(60,40)),shrubs);
 console.log(`SCATTER uniform shrubs density: 15x10=${small.plants.length}, 60x40=${large.plants.length}, ratio=${(large.plants.length/small.plants.length).toFixed(3)}`);
 assert.equal(small.truncated,false);assert.equal(large.truncated,false);
 assert.ok(large.plants.length>=.8*small.plants.length*16,'large-bed density scales with area');
});
await test('beds narrower than twice the inset return immediately',()=>{
 for(const polygon of [rect(2,100000),rect(100000,2)]){
  const start=performance.now(),a=scatterBed(bed(polygon),mix(undefined,{inset_ft:1.5}));
  assert.deepEqual(a,{plants:[],truncated:false});assert.ok(performance.now()-start<50);
 }
});
await test('a hole on a clump anchor removes only the anchor and keeps its ring',()=>{
 // Under post-filter semantics, sampling ignores holes so a hole sized to the
 // anchor removes only that anchor while its clump ring stays at the same keys/positions.
 const b=bed(rect(100,100));b.plants.seed=2;
 const r=row('r-1234abcd',{width_ft:[4,4],depth_ft:[4,4],height_ft:[2,2],clump:[4,4],clump_spread:.2});
 const m=mix([r]);
 const base=scatterBed(b,m).plants;
 const ordered=[...base].sort((a,c)=>Number(a.key.split(':')[1])-Number(c.key.split(':')[1]));
 const anchor=ordered[0],ring=ordered.slice(1,4);
 assert.ok(ring.every(p=>dist(p.at,anchor.at)>=4-1e-9),'ring sits outside anchor footprint');
 const withHole={...b,plants:{...b.plants,holes:[[anchor.at[0],anchor.at[1],2]]}};
 const after=scatterBed(withHole,m);
 assert.equal(after.truncated,false);
 assert.equal(after.plants.find(p=>p.key===anchor.key),undefined,'anchor is removed by the hole');
 for(const member of ring)assert.deepEqual(after.plants.find(p=>p.key===member.key),member,'ring member stays untouched');
 assert.equal(after.plants.length,base.length-1,'only the anchor was removed');
});
await test('hand edits keep untouched keys, positions and sizes stable at spacing 0.5 and 2.0',()=>{
 const phys=p=>Math.max(...p.size.slice(0,2))/2;
 for(const spacing of [0.5,2.0]){
  const m=mix([
   row('r-aaaaaaaa',{width_ft:[1.5,2.5],depth_ft:[1.5,2.5],height_ft:[1.5,2.5],clump:[2,4],spacing}),
   row('r-bbbbbbbb',{width_ft:[1.0,1.6],depth_ft:[1.0,1.6],height_ft:[1.0,1.6],clump:[1,3],spacing}),
  ],{fill:0.85,inset_ft:0.5});
  const baseBed=bed(rect(24,16));
  const before=scatterBed(baseBed,m).plants;
  assert.ok(before.length>10,`have plants at spacing ${spacing}`);
  const byKey=new Map(before.map(p=>[p.key,p]));
  const target=before[Math.floor(before.length/2)];
  const holeR=Math.max(0.1,Math.min(20,Math.max(target.size[0],target.size[1])/2*spacing));
  // 1) One hole sized by spacing-scaled footprint removes ONLY target.
  const afterHole=scatterBed({...baseBed,plants:{...baseBed.plants,holes:[[target.at[0],target.at[1],holeR]]}},m).plants;
  assert.equal(afterHole.length,before.length-1,`hole removes exactly one plant at spacing ${spacing}`);
  for(const p of afterHole)assert.deepEqual(p,byKey.get(p.key),`untouched key ${p.key} after hole at spacing ${spacing}`);
  assert.equal(afterHole.find(p=>p.key===target.key),undefined);
  // 2) One pin move (hole at old spot + pin at new spot) only drops generated plants physically overlapping the pin.
  const dest=[target.at[0]+0.8,target.at[1]+0.6];
  const movedPin={row:target.row,at:dest,size:[...target.size],rotation:target.rotation,seed:target.seed};
  const afterPin=scatterBed({...baseBed,plants:{...baseBed.plants,holes:[[target.at[0],target.at[1],holeR]],pins:[movedPin]}},m).plants;
  assert.deepEqual(afterPin.find(p=>p.pinned),{key:'pin:0',...movedPin,pinned:true});
  const expectedAfterPin=before.filter(p=>p.key!==target.key&&dist(p.at,dest)+1e-10>=phys(p)+phys(movedPin));
  assert.deepEqual(afterPin.filter(p=>!p.pinned),expectedAfterPin,`pin move touches only target and physically overlapped plants at spacing ${spacing}`);
  // 3) One new circle (hand plant / device) drops only plants whose centre lies inside circle.r.
  const circle={at:[target.at[0],target.at[1]],r:Math.max(0.5,0.18*target.size[2])};
  const afterCircle=scatterBed(baseBed,m,{circles:[circle]}).plants;
  const expectedAfterCircle=before.filter(p=>dist(p.at,circle.at)>=circle.r);
  assert.deepEqual(afterCircle,expectedAfterCircle,`circle drops only centres inside r at spacing ${spacing}`);
 }
});
await test('capped sampling reaches the whole outline and exact budget is complete',()=>{
 const b=bed([[180,0],[200,0],[200,200],[0,200],[0,180],[180,180]]);
 const a=scatterBed(b,mix());assert.ok(a.plants.length>0);assert.equal(a.truncated,true);
 const full=bed(rect(200,125));
 assert.deepEqual(scatterBed(full,mix(),{blockers:[full.polygon]}),{plants:[],truncated:false});
});
await test('shuffle and mix edits keep holes empty and pins in place',()=>{
 const b=bed(rect(20,16));
 const pin={row:'r-1234abcd',at:[10,8],size:[2,2,2.5],rotation:42,seed:123};
 b.plants.holes=[[5,5,2.5]];
 b.plants.pins=[pin];
 const m1=mix([row('r-1234abcd',{width_ft:[1.5,2],depth_ft:[1.5,2]})]);
 for(const nextSeed of [17,18,999]){
  const shuffled=scatterBed({...b,plants:{...b.plants,seed:nextSeed}},m1);
  assert.deepEqual(shuffled.plants.find(p=>p.pinned),{key:'pin:0',...pin,pinned:true},'pin survives shuffle '+nextSeed);
  assert.ok(shuffled.plants.filter(p=>!p.pinned).every(p=>dist(p.at,[5,5])>=2.5),'hole stays empty on shuffle '+nextSeed);
 }
 const mEdited=mix([row('r-1234abcd',{width_ft:[1,1.2],depth_ft:[1,1.2],spacing:.8}),row('r-2222bbbb',{width_ft:[1.5,2],depth_ft:[1.5,2],weight:3})],{fill:.7});
 const edited=scatterBed(b,mEdited);
 assert.deepEqual(edited.plants.find(p=>p.pinned),{key:'pin:0',...pin,pinned:true},'pin survives mix edit');
 assert.ok(edited.plants.filter(p=>!p.pinned).every(p=>dist(p.at,[5,5])>=2.5),'hole stays empty after mix edit');
 const mRowGone=mix([row('r-2222bbbb',{width_ft:[1.5,2],depth_ft:[1.5,2]})]);
 const gone=scatterBed(b,mRowGone);
 assert.equal(gone.plants.some(p=>p.pinned),false,'pin for deleted row is dropped');
});
await test('pin from drops original and clearing holes never duplicates a far-moved pin',()=>{
 const b=bed(rect(24,16));
 const m=mix([row('r-1234abcd',{width_ft:[2,2.5],depth_ft:[2,2.5],height_ft:[2,2.5],spacing:1.1})]);
 const base=scatterBed(b,m).plants;
 const target=base.find(p=>p.at[0]>=3&&p.at[0]<=10&&p.at[1]>=3&&p.at[1]<=10);
 assert.ok(target,'found target generated plant');
 const farDest=[target.at[0]+8,target.at[1]+4];
 const from=[target.at[0],target.at[1],radius(target,m)];
 const pin={row:target.row,at:farDest,size:[...target.size],rotation:target.rotation,seed:target.seed,from};
 const moved=scatterBed({...b,plants:{...b.plants,holes:[],pins:[pin]}},m).plants;
 assert.equal(moved.find(p=>p.key===target.key),undefined,'pin.from drops the original generated plant');
 const pinOut=moved.find(p=>p.pinned);
 assert.ok(pinOut,'pin is present');
 assert.equal(Object.hasOwn(pinOut,'from'),false,'output pin object omits from');
 const matching=moved.filter(p=>p.row===target.row&&p.seed===target.seed&&JSON.stringify(p.size)===JSON.stringify(target.size));
 assert.equal(matching.length,1,'far-moved pin yields exactly one plant with that row, size and seed after holes:[]');
 assert.deepEqual(matching[0].at,farDest);
});
console.log(`${checks-results.length}/${checks} passed`);process.exit(results.length?1:0);
"""


def main():
    table = json.loads((ROOT / 'static/twin/plant_mix_fields.json').read_text(encoding='utf8'))
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'table': table})
    print(output)
    return 1 if code is None else code


if __name__ == '__main__':
    sys.exit(main())
