"""Pure v2 house meshes, run with Node and scratch under system TEMP."""
from pathlib import Path
import sys
from twin_editor_dom import run_node
from test_twin_neighbourhood_geometry_js import DRIVER as GEOMETRY

ROOT = Path(__file__).resolve().parents[1]
DRIVER = GEOMETRY.split('const data=fixture();')[0] + r"""
const {houseParts,tint,accentTint}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/houses.js').href);
const {sectionHeight,planes}=await import(pathToFileURL(input.root+'/static/twin/twin_roof.js').href);
const {lotRect,yardRect,distanceFromLot}=await import(pathToFileURL(input.root+'/static/twin/yard_bounds.js').href);
function build(h,opts={},height=()=>3){const gen=houseParts({...fixture(),houses:h},height,{rect:[-10,-10,10,10],...opts});let step,yields=0;do{step=gen.next();if(!step.done)yields++;}while(!step.done);return {...step.value,yields};}
const points=p=>Array.from({length:p.positions.length/3},(_,i)=>p.positions.slice(3*i,3*i+3));
const triangles=out=>[...out.parts.values()].reduce((n,p)=>n+p.indices.length/3,0);
const shell=out=>({...out,parts:new Map([...out.parts].filter(([k])=>!k.startsWith('opening')))});
const openingTriangles=out=>['opening','opening-lit'].reduce((n,key)=>n+(out.parts.get(key)?.indices.length||0)/3,0);

test('plain picks preserve geometry and give doors and garages their own exact colours',()=>{
 const h=house(150,0,'gable',0,40,30);h.openings=[{kind:'garage',edge:0,at_ft:23,width_ft:5,height_ft:7,sill_ft:0,storey:0},{kind:'door',edge:0,at_ft:16,width_ft:3,height_ft:7,sill_ft:0,storey:0}];
 for(const tier of ['low','medium','high','max']){
  const original=build([h],{tier}),picks={colours:{wall:'#000000',roof:'#ffffff',trim:'#ff0066',door:'#00ff00',garage:'#0000ff'}};
  const painted=build([h],{tier,picksFor:()=>picks});
  for(const [key,p]of original.parts){const q=painted.parts.get(key);assert.deepEqual(q.positions,p.positions);assert.deepEqual(q.indices,p.indices);assert.deepEqual(q.normals,p.normals);}
  assert.ok(painted.parts.get('wall:siding').colours.every(v=>v===0));assert.ok(painted.parts.get('roof:roof').colours.every(v=>v===1));
  assert.deepEqual(painted.parts.get('opening').colours.slice(0,3),[0,1,0]);
  const trim=painted.parts.get('trim').colours;assert.ok(trim.some((v,i)=>i%3===2&&v===1&&trim[i-1]===0&&trim[i-2]===0));
 }
});

test('plaster mean reaches white and charcoal in sRGB',()=>{
 const mean='#8e887b',white='#f4f1ea',charcoal='#303235';
 const srgb=v=>v<=.0031308?12.92*v:1.055*v**(1/2.4)-.055;
 const check=(finish,rgb)=>rgb.forEach((v,i)=>assert.ok(Math.abs(srgb(v*tint(mean)[i])-srgb(tint(finish)[i]))<=1/255));
 check(white,tint(white,mean,true));
 check(charcoal,accentTint(charcoal,mean,'white_plaster_02','house',0));
 assert.deepEqual(tint('#ffffff','#363636'),[1.4,1.4,1.4]);
 assert.deepEqual(tint('#000000','#f4f1ea'),[.6,.6,.6]);
});
test('mapped limits scale the whole tint in linear light',()=>{
 const mean='#604631';
 for(const [finish,limit] of [['#e0d9c8',6],['#120906',.1]]){
  const raw=tint(finish).map((value,i)=>value/tint(mean)[i]);
  const actual=tint(finish,mean,true);
  assert.ok(Math.abs(Math.max(...actual)-limit)<1e-9);
  actual.forEach((value,i)=>assert.ok(Math.abs(value-raw[i]*limit/Math.max(...raw))<1e-9));
 }
 assert.deepEqual(tint('#000000',mean,true),[0,0,0]);
});
const distanceCentre=[40,-30];
test('shared lot bounds omit grade reach; rectangle distance handles interior, corners and missing lot',()=>{
 const p={site:{lot:ring(-50,20,100,150),grade_marks:[{blends:[120]}]}};
 assert.deepEqual(lotRect(p),[-50,20,50,170]);assert.deepEqual(yardRect(p),[-170,-100,170,290]);
 const r=lotRect(p),flipped=[r[0],-r[3],r[2],-r[1]];
 assert.equal(distanceFromLot([0,-95],flipped,distanceCentre),0);
 assert.equal(distanceFromLot([50,-170],flipped,distanceCentre),0);
 assert.equal(distanceFromLot([80,-210],flipped,distanceCentre),50);
 assert.equal(distanceFromLot([0,80],flipped,distanceCentre),100);
 for(const p of [{},{site:{lot:[]}},{site:{lot:[[0,0],[1,1]]}}]){
  assert.equal(lotRect(p),null);assert.equal(yardRect(p),null);
  assert.equal(distanceFromLot([43,-26],lotRect(p),distanceCentre),5);
 }
});
function distanceHouse(distance,kind='hip'){
 const h=house(distanceCentre[0]+distance,distanceCentre[1],kind,0,40,30);h.id='distance-house';h.front=2;
 h.openings=Array.from({length:8},(_,j)=>({kind:'window',edge:j%4,at_ft:5+Math.floor(j/4)*8,width_ft:3,height_ft:4,sill_ft:2,storey:0}));
 h.stoop={edge:2,at_ft:20,width_ft:6,depth_ft:4,height_ft:1};
 h.shrubs=[[h.local.origin[0],-50,2]];h.trees=[[h.local.origin[0],-60,20]];return h;
}
test('shell detail and low openings measure from the lot rectangle in the centre frame',()=>{
 const lotRect=[-10,-105,90,45],opts={centre:distanceCentre,lotRect};
 // The rectangle reaches 50 ft farther than the centre on the house's x axis.
 const near=distanceHouse(250),far=distanceHouse(250.001);
 assert.deepEqual(build([near],opts),build([near],{...opts,nearFt:1000}));
 assert.deepEqual(shell(build([far],opts)),shell(build([far],{...opts,tier:'low'})));
 assert.equal(openingTriangles(build([distanceHouse(150)],{...opts,tier:'low'})),4);
 assert.equal(openingTriangles(build([distanceHouse(150.001)],{...opts,tier:'low'})),0);
 const inside=distanceHouse(30);
 assert.equal(build([inside],{...opts,nearFt:0}).houses,0,'the owner lot excludes map houses');
 assert.equal(build([inside],{...opts,tier:'low',lowOpeningsFt:0}).houses,0);
});
test('lot excludes houses on both tiers, while terrain padding keeps its neighbours',()=>{
 const lotRect=[-50,-170,50,-20],rect=[-100,-220,100,30];
 const neighbours=[house(0,-210),house(0,20)],inside=house(0,-95);
 for(const tier of ['high','low']){
  const out=build([...neighbours,inside],{rect,lotRect,tier});
  assert.equal(out.houses,2);assert.equal(out.yields,3);
  assert.deepEqual(out.parts,build(neighbours,{rect,lotRect,tier}).parts);
  assert.equal(build(neighbours,{rect,tier}).houses,0,'without a lot retain legacy rectangle culling');
 }
});
test('high detail follows each outline centroid: 100 ft full, 260 ft low shell with every opening kept',()=>{
 const opts={tier:'high',centre:distanceCentre};
 for(const kind of ['gable','hip','flat']){
  const near=distanceHouse(100,kind),far=distanceHouse(260,kind),hi=build([near],opts),distant=build([far],opts),low=build([far],{...opts,tier:'low'});
  assert.equal(hi.houses,1);assert.equal(distant.houses,1);
  assert.deepEqual(shell(distant),shell(low),'far high uses the same low builders and planting');
  assert.ok(triangles(hi)>triangles(distant));assert.equal(distant.parts.has('trim'),false,'no opening borders, fascia or stoop');
  const openings=[...['opening','opening-lit'].flatMap(key=>points(distant.parts.get(key)||{positions:[]}))];
  assert.equal(openings.length,32,'all eight window quads, no borders');
  assert.ok(openingTriangles(distant)>openingTriangles(low));
  assert.deepEqual(build([near,far],opts).parts.get('wall:siding').indices.length,
    hi.parts.get('wall:siding').indices.length+distant.parts.get('wall:siding').indices.length,'detail is per house in one build');
 }
 let litHouses=0;
 for(let i=0;i<24;i++){
  const h=distanceHouse(260);h.id='distance-night-'+i;
  const out=build([h],opts),lit=out.parts.get('opening-lit');
  assert.deepEqual(out,build([h],opts),'distance selection is deterministic');
  if(lit){litHouses++;assert.ok(lit.indices.length<=18);}
 }
 assert.ok(litHouses>0,'exercise lit windows on occupied far houses');
});
test('low houses beyond 300 ft omit all openings including lit windows and garage faces',()=>{
 let selected=0;
 for(let i=0;i<24;i++){
  const h=distanceHouse(320);h.id='distance-night-'+i;
  h.openings.push({kind:'garage',edge:h.front,at_ft:25,width_ft:6,height_ft:7,sill_ft:0,storey:0});
  const out=build([h],{tier:'low',centre:distanceCentre});
  assert.equal(out.houses,1);assert.equal(out.parts.has('opening'),false);assert.equal(out.parts.has('opening-lit'),false);assert.equal(out.parts.has('trim'),false);
  const enabled=build([h],{tier:'low',centre:distanceCentre,lowOpeningsFt:320});
  if(enabled.parts.has('opening-lit'))selected++;
  assert.ok(triangles(enabled)>triangles(out));
  assert.equal(out.shrubs,undefined);assert.deepEqual(out.trees,enabled.trees);
 }
 assert.ok(selected>0,'exercise suppression of otherwise lit windows');
});
test('detail and opening options honour inclusive distance boundaries and stage centre',()=>{
 const opts={centre:distanceCentre},near=distanceHouse(100),far=distanceHouse(260);
 assert.deepEqual(build([far],{...opts,nearFt:260}),build([far],{...opts,nearFt:1000}));
 assert.deepEqual(shell(build([near],{...opts,nearFt:99})),shell(build([near],{...opts,tier:'low'})));
 assert.deepEqual(build([distanceHouse(200)],opts),build([distanceHouse(200)],{...opts,nearFt:1000}));
 assert.deepEqual(shell(build([distanceHouse(200.001)],opts)),shell(build([distanceHouse(200.001)],{...opts,tier:'low'})));
 assert.deepEqual(build([far],{...opts,lowOpeningsFt:0}),build([far],opts),'low opening cutoff does not apply to high tier');
 const low={...opts,tier:'low'};
 assert.equal(openingTriangles(build([distanceHouse(300)],low)),4);
 assert.equal(openingTriangles(build([distanceHouse(300.001)],low)),0);
 assert.equal(openingTriangles(build([near],{...low,lowOpeningsFt:99})),0);
 assert.equal(openingTriangles(build([near],{...low,lowOpeningsFt:100,nearFt:0})),4);
 assert.deepEqual(shell(build([far],{...opts,nearFt:0})),shell(build([far],{...opts,tier:'low'})));
});
test('every rotated roof triangle winds upward and agrees with its plane and stored normals',()=>{
 for(const kind of ['hip','gable','L','cross'])for(const tier of ['high','low']){
  const h=house(150,100,kind==='hip'?'hip':'gable',37,40,30);
  if(kind==='L'){
   h.sections[0].rect=[-20,-15,20,0];h.sections.push({...h.sections[0],ridge:'y',rect:[-20,0,0,25]});
   h.outline=[[-20,-15],[20,-15],[20,0],[0,0],[0,25],[-20,25]].map(p=>c.housePoint(h,p));
  }else if(kind==='cross')h.sections.push({...h.sections[0],ridge:'y',rect:[-10,-20,10,20]});
  const roof=build([h],{tier}).parts.get('roof:'+h.finish.roof_material),ps=points(roof),a=37*Math.PI/180;
  const local=([x,y,z])=>[(x-150)*Math.cos(a)+(-z-100)*Math.sin(a),-(x-150)*Math.sin(a)+(-z-100)*Math.cos(a)];
  for(let i=0;i<roof.indices.length;i+=3){
   const ids=roof.indices.slice(i,i+3),vs=ids.map(j=>ps[j]),u=vs[1].map((v,k)=>v-vs[0][k]),v=vs[2].map((v,k)=>v-vs[0][k]);
   const n=[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]],len=Math.hypot(...n);assert.ok(len>1e-8);
   n.forEach((_,k)=>n[k]/=len);assert.ok(n[1]>0,kind+' '+tier+' upward');
   for(const id of ids)assert.ok(n.reduce((s,v,k)=>s+v*roof.normals[3*id+k],0)>.99);
   assert.ok(h.sections.some(sec=>planes(sec).some(p=>{
    if(!vs.every(q=>Math.abs(q[1]-3-p[0]*local(q)[0]-p[1]*local(q)[1]-p[2])<1e-6))return false;
    const expected=[-p[0]*Math.cos(a)+p[1]*Math.sin(a),1,p[0]*Math.sin(a)+p[1]*Math.cos(a)],l=Math.hypot(...expected);
    return n.reduce((s,v,k)=>s+v*expected[k]/l,0)>.99;
   })),kind+' agrees with transformed plane');
  }
 }
});
test('seeded warm windows select about 35 percent of houses, 1..3 visible windows, never doors',()=>{
 for(const tier of ['high','low']){
  let selected=0;
  for(let i=0;i<400;i++){
   const h=house(150,0);h.id='night-house-'+i;
   h.openings=Array.from({length:8},(_,j)=>({kind:'window',edge:j%4,at_ft:5+Math.floor(j/4)*8,width_ft:3,height_ft:4,sill_ft:2,storey:0}));
   h.openings.push({kind:'garage',edge:0,at_ft:23,width_ft:5,height_ft:7,sill_ft:0,storey:0},{kind:'door',edge:0,at_ft:16,width_ft:3,height_ft:7,sill_ft:0,storey:0});
   const out=build([h],{tier}),lit=out.parts.get('opening-lit'),n=(lit?.indices.length||0)/6;
   assert.deepEqual(build([h],{tier}).parts.get('opening-lit'),lit,'repeat selection is stable');
   if(n){selected++;assert.ok(n>=1&&n<=3);assert.ok(points(lit).every(p=>p[1]>=5));}
   const total=[out.parts.get('opening'),lit].reduce((n,p)=>n+(p?.indices.length||0)/6,0);assert.equal(total,tier==='low'?3:9);
  }
  assert.ok(selected>110&&selected<170,'35% occupancy: '+selected);
  assert.deepEqual(build([house(150,0)],{tier}),build([house(150,0)],{tier}));
 }
});
test('rotated fascia, gable ends and both parapet sides face outward',()=>{
 const angle=37*Math.PI/180;
 const local=([x,y,z])=>[(x-150)*Math.cos(angle)+(-z-100)*Math.sin(angle),y-3,-(x-150)*Math.sin(angle)+(-z-100)*Math.cos(angle)];
 const normal=([x,y,z])=>[x*Math.cos(angle)-z*Math.sin(angle),y,-x*Math.sin(angle)-z*Math.cos(angle)];
 for(const kind of ['hip','gable','flat']){
  const h=house(150,100,kind,37,40,30),out=build([h]);
  const p=out.parts.get(kind==='flat'?'wall:'+h.finish.cladding:'trim');assert.ok(p);
  for(let i=0;i<p.positions.length;i+=3){
   const v=local(p.positions.slice(i,i+3)),n=normal(p.normals.slice(i,i+3));
   if(kind!=='flat'){assert.ok(v[0]*n[0]+v[2]*n[2]>0,'fascia outward');continue;}
   if(v[1]<=10+1e-6)continue; // Main wall, tested separately.
   if(n[1]>.9)continue; // Parapet cap faces up.
   const outer=Math.abs(n[0])>.9?Math.abs(Math.abs(v[0])-21.5)<1e-6:Math.abs(Math.abs(v[2])-16.5)<1e-6;
   assert.ok((v[0]*n[0]+v[2]*n[2])*(outer?1:-1)>0,'parapet outer/inner outward');
  }
  const wall=out.parts.get('wall:'+h.finish.cladding);
  for(let i=0;i<wall.positions.length;i+=3){
   const v=local(wall.positions.slice(i,i+3)),n=normal(wall.normals.slice(i,i+3));
   if(kind==='gable'&&v[1]>10+1e-6)assert.ok(v[0]*n[0]+v[2]*n[2]>0,'gable outward');
  }
 }
});
for(const kind of ['gable','hip','flat','cross'])test(kind+' roof matches twin planes, covers its rectangle and reaches the overhang',()=>{
 const h=house(150,0,kind==='cross'?'gable':kind,0,40,30);
 if(kind==='cross')h.sections.push({...h.sections[0],ridge:'y',rect:[-10,-20,10,20]});
 const out=build([h]);assert.equal(out.houses,1);assert.equal(out.yields,1);
 const roof=out.parts.get('roof:'+h.finish.roof_material);assert.ok(roof.indices.length>0);
 for(const [x,z,ny] of points(roof))assert.ok(h.sections.some(s=>{const v=sectionHeight(s,x-150,-ny);return v!==null&&Math.abs(z-3-v)<.01;}));
 const ps=points(roof);assert.ok(Math.abs(Math.min(...ps.map(p=>p[0]))-(150-20-h.sections[0].overhang))<.001);
 // Every point on a dense grid has a roof triangle; no cracks at plane cuts.
 const covered=(x,y)=>{for(let i=0;i<roof.indices.length;i+=3){const [a,b,c]=roof.indices.slice(i,i+3).map(j=>ps[j]);const cross=(p,q)=>(q[0]-p[0])*(y+p[2])-(q[2]-p[2])*(-1)*(x-p[0]);const signs=[[a,b],[b,c],[c,a]].map(([p,q])=>cross(p,q));if(signs.every(v=>v>=-1e-6)||signs.every(v=>v<=1e-6))return true;}return false;};
 for(let x=131;x<170;x+=3)for(let y=-14;y<15;y+=3)assert.ok(covered(x,y),`${x},${y} uncovered`);
});
test('openings use edge distance, storey floor, outward .02 offset; low keeps front only',()=>{
 const h=house(150,0,'gable',0,40,30);h.openings=[{kind:'window',edge:0,at_ft:10,width_ft:4,height_ft:5,sill_ft:2,storey:1},{kind:'door',edge:1,at_ft:8,width_ft:3,height_ft:7,sill_ft:0,storey:0}];h.sections[0].plate=20;
 const hi=build([h]),lo=build([h],{tier:'low'}),p=points(hi.parts.get('opening'));
 assert.deepEqual(p.slice(0,4).map(v=>v[0]),[138,142,142,138]);
 for(const v of p.slice(0,4)){assert.ok(Math.abs(-v[2]+15.02)<1e-6);assert.ok(v[1]>=15&&v[1]<=20);}
 assert.equal(lo.parts.get('opening').indices.length,6);assert.equal(lo.parts.has('trim'),false);
});
test('whole-house culling, yard centroid, base minimum and generator yield per input',()=>{
 const h=house(150,0),out=build([h,house(449,0),house(0,0)]);assert.equal(out.yields,3);assert.equal(out.houses,1);
 const culled=build([h],{radiusFt:166});assert.equal(culled.houses,0);
 const low=build([h],{},(x,y)=>x/10+y/10);const wall=points(low.parts.get('wall:'+h.finish.cladding));
 assert.ok(Math.abs(Math.min(...wall.map(p=>p[1]))-(12.5-1))<1e-6);
});
test('tint is linear, catalogue relative and clamped',()=>{
 const linear=n=>n<=.04045?n/12.92:((n+.055)/1.055)**2.4;
 assert.deepEqual(tint('#808080','#808080'),[1,1,1]);assert.deepEqual(tint('#ffffff','#010101'),[1.4,1.4,1.4]);assert.deepEqual(tint('#000000','#ffffff'),[.6,.6,.6]);
 assert.ok(Math.abs(tint('#808080',null)[0]-linear(128/255))<1e-12);
 assert.ok(Math.abs(tint('#888888','#808080')[0]-linear(136/255)/linear(128/255))<1e-12);
});
test('outward wall normals for either winding, local roof frame rotates into plan, and stoops are high only',()=>{
 for(const reverse of [false,true]){
  const h=house(150,100,'gable',37,40,30);if(reverse)h.outline.reverse();
  const out=build([h]),p=out.parts.get('wall:'+h.finish.cladding);
  for(let i=0;i<p.positions.length;i+=3){const [x,z,ny]=p.positions.slice(i,i+3),n=p.normals.slice(i,i+3);assert.ok((x-150)*n[0]+(ny+100)*n[2]>0);}
  const a=37*Math.PI/180,roof=out.parts.get('roof:'+h.finish.roof_material);
  for(const [x,z,ny] of points(roof)){const dx=x-150,dy=-ny-100;const v=sectionHeight(h.sections[0],Math.round((dx*Math.cos(a)+dy*Math.sin(a))*1e7)/1e7,Math.round((-dx*Math.sin(a)+dy*Math.cos(a))*1e7)/1e7);assert.ok(Math.abs(z-3-v)<.01);}
 }
 const h=house(150,0);h.shrubs=[];h.stoop={edge:0,at_ft:15,width_ft:6,depth_ft:4,height_ft:1};
 const hi=build([h]);assert.ok(hi.parts.get('trim').indices.length>=36);assert.equal(build([h],{tier:'low'}).parts.has('trim'),false);
 const tr=hi.parts.get('trim'),ps=points(tr);let top=0;
 for(let i=0;i<tr.indices.length;i+=3){const ids=tr.indices.slice(i,i+3);if(ids.every(j=>Math.abs(ps[j][1]-4)<1e-7)){top++;assert.ok(tr.normals[ids[0]*3+1]>.99);}}
 assert.equal(top,2,'stoop top faces up');
});
test('repeat output is identical including planting; high reference is 300..700 triangles',()=>{
 const h=house(150,0,'gable',0,40,30);h.openings=Array.from({length:8},(_,i)=>({kind:'window',edge:i%4,at_ft:7+Math.floor(i/4)*10,width_ft:4,height_ft:5,sill_ft:2,storey:0}));
 h.shrubs=[[140,-18,2],[145,-18,1.5]];h.trees=[[160,-30,25]];
 const a=build([h]),b=build([h]);assert.deepEqual(a,b);assert.equal(a.shrubs,undefined);assert.equal(a.trees[0][2],25);
 const n=o=>[...o.parts.values()].reduce((n,p)=>n+p.indices.length/3,0),hi=n(a),lo=n(build([h],{tier:'low'}));
 console.log('HOUSE_TRIANGLES',JSON.stringify({high:hi,low:lo}));assert.ok(hi>=300&&hi<=700);assert.ok(lo<hi*.65);
});
console.log(`${passed}/${passed+failed} passed`);if(failed)process.exit(1);
"""
if __name__ == '__main__':
    code, out = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(out)
    sys.exit(1 if code is None else code)
