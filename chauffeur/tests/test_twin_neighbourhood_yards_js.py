"""Map-foot front planting, fitted plans and conservative full-width clearance."""
import json
import sys
from pathlib import Path
from twin_editor_dom import run_node
from test_twin_neighbourhood_woods_js import DRIVER as WOODS
ROOT=Path(__file__).resolve().parents[1]
DRIVER=WOODS.split('const data=')[0]+r"""
const y=await import(file('neighbourhood/yards.js'));
const {createTypeBatches}=await import(file('neighbourhood/batch.js'));
const templates=input.templates;
const colours={wall:'#ddddcc',roof:'#444444',trim:'#ffffff',door:'#777777'};
const diskClear=(p,poly,r)=>{
 let inside=false;for(let i=0,j=poly.length-1;i<poly.length;j=i++){
  const a=poly[i],b=poly[j],dx=b[0]-a[0],dy=b[1]-a[1],d=dx*dx+dy*dy,t=d?Math.max(0,Math.min(1,((p.x-a[0])*dx+(p.y-a[1])*dy)/d)):0;
  assert.ok(Math.hypot(p.x-a[0]-dx*t,p.y-a[1]-dy*t)>r-1e-6,'edge collision');
  if((a[1]>p.y)!==(b[1]>p.y)&&p.x<(b[0]-a[0])*(p.y-a[1])/(b[1]-a[1])+a[0])inside=!inside;
 }assert.ok(!inside,'inside exclusion');
};
const aspects=Array(9).fill(.9);
const {typePlan}=await import(file('neighbourhood/types.js'));
const {houseFromKit,kitColours}=await import(file('neighbourhood/kit.js'));
const {loadKits}=await import(file('neighbourhood/kits.js'));
const {houseGround}=await import(file('neighbourhood/houses.js'));
// Derive door and garage exclusions independently from the source plan.
function doorObstacles(type,fit){
 const b=typePlan(type).buildings[0],bottom=Math.min(...b.levels.map(l=>l.elevation||0)),out=[];
 for(const w of b.walls){const level=b.levels.find(l=>l.id===w.level);if(!level||(level.elevation||0)>bottom+4||w.exterior===false)continue;
  const len=Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]),u=w.to.map((v,i)=>(v-w.from[i])/len);let n=[u[1],-u[0]];
  const poly=level.outline;let signed=0;poly.forEach((a,i)=>{const z=poly[(i+1)%poly.length];signed+=a[0]*z[1]-z[0]*a[1];});if(signed<0)n=n.map(v=>-v);
  for(const o of b.openings.filter(o=>o.wall===w.id&&['door','garage','slider','french'].includes(o.kind))){
   const half=o.kind==='garage'?o.width/2:2,depth=o.kind==='garage'?25:20;
   const a=y.yardTransform(w.from,fit,b),z=y.yardTransform(w.to,fit,b),scale=Math.hypot(z[0]-a[0],z[1]-a[1])/len;
   const tangent=z.map((v,i)=>(v-a[i])/(len*scale)),normal=[tangent[1],-tangent[0]],winding=(signed>0?1:-1)*(fit.mirror?-1:1);
   const span=o.kind==='garage'?half*scale:half;
   out.push([[o.at*scale-span,0],[o.at*scale+span,0],[o.at*scale+span,depth],[o.at*scale-span,depth]].map(([s,d])=>a.map((v,i)=>v+tangent[i]*s+normal[i]*winding*d)));
  }
 }return out;
}
await test('batch matrix and baked building pose agree for mirror and rotation',()=>{
 for(const mirror of [false,true])for(const scale of [[1.08,.93],[.8,.84]]){
  const fit={position:[180,-110],rotation:.73,scale,mirror};
  const b={position:[3,-2],rotation:17},p=[-4,6],a=b.rotation*Math.PI/180;
  const bx=Math.cos(a)*p[0]-Math.sin(a)*p[1]+3,by=Math.sin(a)*p[0]+Math.cos(a)*p[1]-2;
  const material=new THREE.MeshStandardMaterial(),geometry=new THREE.BoxGeometry();
  const batches=createTypeBatches({assign:{a:{...fit,type:'t',palette:colours}},records:[{id:'a',outline:ring(160,-120,40,30)}],height:()=>0,materialFor:()=>({material,colour:'#ffffff'})});
  batches.add({id:'t'},{source:{box:geometry},slots:{box:{slot:'cladding',id:'test',role:'siding'}},dispose(){geometry.dispose();}});
  const matrix=new THREE.Matrix4();batches.meshes[0].getMatrixAt(0,matrix);
  const v=new THREE.Vector3(bx*.3048*(mirror?-1:1),0,-by*.3048).applyMatrix4(matrix),actual=y.yardTransform(p,fit,b);
  assert.ok(Math.hypot(actual[0]-v.x,actual[1]+v.z)<1e-5);batches.dispose();material.dispose();
 }
});
await test('mirrored shrunk garage, yard door point and batch map the same point',async()=>{
 const {garagePoint}=await import(file('neighbourhood/types.js'));
 const template=templates.find(t=>t.plan.buildings[0].openings.some(o=>o.kind==='garage'));assert.ok(template);
 const type={id:'garage-consistency',template,spec:{template:template.id,delta:[0,0],optional:[],colours}};
 const fit={type:type.id,position:[180,-110],rotation:.73,scale:[.8,.84],mirror:true,palette:colours};
 const local=garagePoint(type),expected=garagePoint(type,fit),yard=y.yardTransform(local,fit,typePlan(type).buildings[0]);
 assert.ok(Math.hypot(...yard.map((v,i)=>v-expected[i]))<1e-8);
 const material=new THREE.MeshStandardMaterial(),geometry=new THREE.BoxGeometry(),batches=createTypeBatches({assign:{a:fit},records:[{id:'a',outline:ring(160,-120,40,30)}],height:()=>0,materialFor:()=>({material})});
 batches.add(type,{source:{box:geometry},slots:{box:{slot:'cladding',id:'test'}},dispose(){geometry.dispose();}});
 const matrix=new THREE.Matrix4();batches.meshes[0].getMatrixAt(0,matrix);
 const actual=new THREE.Vector3(-local[0]*.3048,0,-local[1]*.3048).applyMatrix4(matrix);
 assert.ok(Math.hypot(actual.x-expected[0],-actual.z-expected[1])<1e-5);batches.dispose();material.dispose();
});
for(const template of templates)await test('traced '+template.id+' mirrored, rotated and uneven scale',()=>{
 for(const mirror of [false,true]){
  const type={id:template.id,template,spec:{template:template.id,delta:[0,0],optional:template.optional.map(o=>o.id),colours}};
  const fit={position:[180,-100],rotation:.47,scale:[1.06,.95],mirror};
  const record={id:template.id,outline:template.plan.buildings[0].footprint.map(p=>y.yardTransform(p,fit,template.plan.buildings[0])),front:0,shrubs:Array(12).fill([0,0,2]),trees:[[180,-155,25]]};
  const layout=y.yardLayout(record,fit,type),options={record,fit,type,aspects,rect:[-20,-20,20,20],radiusFt:450,data:{houses:[record]}};
  const plants=y.yardPlants(options);assert.deepEqual(plants,y.yardPlants(options));
  for(const [i,p] of plants.shrubs.entries())for(const q of plants.shrubs.slice(0,i))assert.ok(Math.hypot(p.x-q.x,p.y-q.y)>=Math.max(p.h,q.h)*.9/2-1e-6,'stacked beds');
  for(const p of [...plants.shrubs,...plants.trees])for(const poly of doorObstacles(type,fit))diskClear(p,poly,p.shrub?p.h*.9/2:3.5);
  // Independent distance checks against the transformed obstacles; doors and
  // stairs use the actual shared plan flight geometry, never server positions.
  for(const plant of [...plants.shrubs,...plants.trees]){
   const r=plant.shrub?plant.h*.9/2:3,crown=plant.shrub?r:plant.h*.3;
   for(const poly of layout.solids)diskClear(plant,poly,crown);
   for(const c of layout.clearances)diskClear(plant,c.polygon,r+c.pad);
  }
  const free=layout.walls.some(e=>{
   for(let u=.5;u<e.length-.5;u+=.25){const under=e.windows.some(w=>(!w.shared||w.sill<5.25)&&Math.abs(w.at-u)<w.width/2+2),h=under?1.5:3.5,r=h*.9/2,p={x:e.a[0]+e.u[0]*u+e.n[0]*(r+(e.thickness||0)+.2),y:e.a[1]+e.u[1]*u+e.n[1]*(r+(e.thickness||0)+.2)};
    try{for(const poly of layout.solids)diskClear(p,poly,r+.05);for(const c of layout.clearances)diskClear(p,c.polygon,r+c.pad);return true;}catch{}
   }return false;
  });
  if(free)assert.ok(plants.shrubs.length,'free front bed receives planting');
  console.log('YARD_TEMPLATE',template.id,mirror?'mirror':'plain',plants.shrubs.length,plants.trees.length);
 }
});
const shell={id:'shell',outline:ring(100,-100,60,35),front:0,openings:[{edge:0,at_ft:30,width_ft:4,storey:0,kind:'door',sill_ft:0},{edge:0,at_ft:10,width_ft:6,storey:0,kind:'window',sill_ft:2}],shrubs:Array(8).fill([0,0,2]),trees:[[110,-135,25]],stoop:{edge:0,at_ft:30,width_ft:6,depth_ft:4}};
await test('sills cap the absolute shrub top on rising and falling grades',()=>{
 for(const slope of [.025,.08,-.08]){
  const height=(x,z)=>slope*(x+z),record={...shell,openings:[{edge:0,at_ft:30,width_ft:60,kind:'window',sill_ft:3}]};
  const plants=y.yardPlants({record,aspects,height,radiusFt:450}),ground=houseGround(record,height);
  for(const p of plants.shrubs){assert.ok(height(p.x,p.y)+p.h<=ground+3.25+1e-7,'shrub above sill');assert.ok(p.h<=3);}
 }
});
await test('density uses the saved style share',()=>{
 assert.equal(y.yardDensity(0,60),0);assert.equal(y.yardDensity(3,60),.35+.8*.3);assert.equal(y.yardDensity(10,60),1);
});
await test('a tree crown also clears a neighbouring upper-storey overhang',()=>{
 const record={id:'own',outline:ring(-10,0,20,20),trees:[[0,-20,20]]},other={id:'overhang',outline:ring(-80,20,20,20)},fit={position:[0,0],rotation:0,scale:[1,1]};
 const building={levels:[{id:'ground',elevation:0,outline:other.outline},{id:'upper',elevation:9,outline:ring(-80,-100,160,100)}],walls:[],openings:[]};
 const layouts=new Map([[record.id,y.yardLayout(record)],[other.id,y.yardLayout(other,fit,{},building)]]);
 assert.equal(y.yardPlants({record,layouts,data:{houses:[record,other]},radiusFt:450}).trees.length,0);
});
await test('template window tops stay below sills on the demo ground and an eight percent slope',()=>{
 const bytes=Buffer.alloc(201*201*2);for(let z=0;z<201;z++)for(let x=0;x<201;x++)bytes.writeInt16LE(Math.round(((-1200+x*12)*.02+(-1200+z*12)*.01)*10),2*(z*201+x));
 const demoHeight=g.neighbourhoodHeight({ground:{origin:[-1200,-1200],step_ft:12,cols:201,rows:201,heights_b64:bytes.toString('base64')}},[-20,-20,20,20],()=>0);
 for(const height of [demoHeight,(x,z)=>.08*(x+z)]){let checked=0;
  for(const template of templates){const type={id:template.id,template,spec:{template:template.id,delta:[0,0],optional:template.optional.map(o=>o.id),colours}},fit={position:[180,-100],rotation:0,scale:[1,1]},b=typePlan(type).buildings[0];
   const record={id:template.id,outline:b.footprint.map(p=>y.yardTransform(p,fit,b)),shrubs:Array(12).fill([0,0,2])},layout=y.yardLayout(record,fit,type),base=houseGround(record,height);
   for(const p of y.yardPlants({record,fit,type,height,aspects,radiusFt:450}).shrubs)for(const e of layout.walls){const dx=p.x-e.a[0],dz=p.y-e.a[1],along=dx*e.u[0]+dz*e.u[1],out=dx*e.n[0]+dz*e.n[1];
    if(out<0||out>p.h*.9/2+(e.thickness||0)+.6)continue;
    for(const w of e.windows)if(Math.abs(w.at-along)<w.width/2+p.h*.9/2){checked++;assert.ok(height(p.x,p.y)+p.h<=base+w.sill+.250001,'template sill');if(!w.shared||base+w.sill-height(p.x,p.y)<4.75)assert.ok(p.h<=3);}
   }
  }assert.ok(checked>10,'window checks are not vacuous');console.log('SLOPE_WINDOW_PAIRS',checked);
 }
});
await test('a window high above a blank wall leaves its bed alone, a lower one calls for low plants',()=>{
 const outline=[[-20,-10],[20,-10],[20,10],[-20,10]],fit={position:[180,-100],rotation:0,scale:[1,1]},type={id:'stacked'};
 const record={id:'stacked',outline:outline.map(p=>y.yardTransform(p,fit,{})),shrubs:Array(12).fill([0,0,2])};
 const plants=(sill,height=()=>0)=>{
  const wall=level=>({id:level+'-w0',level,from:[-20,-10],to:[20,-10],thickness:.5,exterior:true});
  const openings=sill===null?[]:[{id:'high',wall:'upper-w0',kind:'window',at:20,width:40,sill}];
  const b={base:0,levels:[{id:'ground',elevation:0,outline},{id:'upper',elevation:5,outline}],walls:[wall('ground'),wall('upper')],openings};
  return y.yardPlants({record,fit,type,plan:{buildings:[b]},aspects,height,radiusFt:450}).shrubs;
 };
 const bare=plants(null);
 assert.ok(bare.length&&bare.every(p=>p.h>=3.5),'blank wall takes full plants');
 assert.deepEqual(plants(7),bare,'a sill at 12 ft changes nothing');
 const low=plants(0);assert.ok(low.length&&low.every(p=>p.h<=3),'a sill at 5 ft takes low plants');
 // The same high window comes within reach where the ground climbs to it.
 const height=(x,z)=>.3*(x-160),ground=houseGround(record,height),steep=plants(7,height);
 assert.ok(steep.some(p=>p.x<180&&p.h>=3.5),'low end keeps a full-size plant');
 const top=steep.filter(p=>p.x>=184.5);assert.ok(top.length,'exercise slope top');
 assert.ok(top.every(p=>p.h<=3),'none over three feet near top');
 for(const p of steep)assert.ok(height(p.x,p.y)+p.h<=ground+12.250001,'high sill still caps');
});
await test('a shared window just past the wall end still caps grazing foliage',()=>{
 const outline=[[-20,-10],[20,-10],[20,10],[-20,10]],fit={position:[180,-100],rotation:0,scale:[1,1]};
 const record={id:'end-window',outline:outline.map(p=>y.yardTransform(p,fit,{})),shrubs:Array(12).fill([0,0,2])};
 const b={base:0,levels:[{id:'ground',elevation:0,outline},{id:'upper',elevation:5,outline}],walls:[
  {id:'short',level:'ground',from:[-20,-10],to:[0,-10],thickness:.5,exterior:true},
  {id:'next',level:'upper',from:[0,-10],to:[20,-10],thickness:.5,exterior:true}],
  openings:[{id:'just-past',wall:'next',kind:'window',at:.8,width:1.4,sill:0}]};
 for(const mirror of [false,true]){
  const fitting={...fit,mirror},layout=y.yardLayout(record,fitting,{},b),bed=layout.walls.find(e=>e.wallId==='short');
  assert.ok(bed.windows.some(w=>w.shared&&w.at-w.width/2>bed.length),'retain window outside piece end');
  for(const p of y.yardPlants({record,fit:fitting,type:{},plan:{buildings:[b]},aspects,radiusFt:450}).shrubs){
   const along=(p.x-bed.a[0])*bed.u[0]+(p.y-bed.a[1])*bed.u[1];
   for(const w of bed.windows)if(Math.abs(w.at-along)<w.width/2+p.h*.9/2)assert.ok(p.h<=3,'grazing foliage stays low');
  }
 }
});
await test('a shared window just before the wall start still caps grazing foliage',()=>{
 const outline=[[-20,-10],[20,-10],[20,10],[-20,10]],fit={position:[180,-100],rotation:0,scale:[1,1]};
 const record={id:'end-window',outline:outline.map(p=>y.yardTransform(p,fit,{})),shrubs:Array(12).fill([0,0,2])};
 const b={base:0,levels:[{id:'ground',elevation:0,outline},{id:'upper',elevation:5,outline}],walls:[
  {id:'short',level:'ground',from:[-20,-10],to:[0,-10],thickness:.5,exterior:true},
  {id:'next',level:'upper',from:[-40,-10],to:[-20,-10],thickness:.5,exterior:true}],
  openings:[{id:'just-past',wall:'next',kind:'window',at:19.2,width:1.4,sill:0}]};
 for(const mirror of [false,true]){
  const fitting={...fit,mirror},layout=y.yardLayout(record,fitting,{},b),bed=layout.walls.find(e=>e.wallId==='short');
  assert.ok(bed.windows.some(w=>w.shared&&w.at+w.width/2<0),'retain window before piece start');
  for(const p of y.yardPlants({record,fit:fitting,type:{},plan:{buildings:[b]},aspects,radiusFt:450}).shrubs){
   const along=(p.x-bed.a[0])*bed.u[0]+(p.y-bed.a[1])*bed.u[1];
   for(const w of bed.windows)if(Math.abs(w.at-along)<w.width/2+p.h*.9/2)assert.ok(p.h<=3,'grazing foliage stays low');
  }
 }
});
await test('narrow-bed fallback keeps full-size plants under a high shared window',()=>{
 const hash=text=>{let n=2166136261;for(const c of text)n=Math.imul(n^c.charCodeAt(0),16777619);return n>>>0;};
 const record={id:'narrow-control',outline:ring(-10,0,20,20),shrubs:Array(12).fill([0,0,2])};
 const solids=[ring(-20,0,40,20),ring(-20,-10,19.8,10),ring(3.4,-10,20,10)];
 const bed={a:[0,0],b:[2.2,0],u:[1,0],n:[0,-1],length:2.2,thickness:.5,windows:[{shared:true,at:1.1,width:2.2,sill:12}]};
 const layout={walls:[bed],solids,treeSolids:solids,clearances:[],front:[0,-1]};
 const plants=y.yardPlants({record,layouts:new Map([[record.id,layout]]),aspects,radiusFt:450}).shrubs;
 assert.equal(plants.length,1,'narrow gap receives a plant');
 assert.equal(plants[0].id,hash(record.id+':narrow-bed'),'fallback was exercised');
 assert.equal(plants[0].h,3.5,'high shared window leaves fallback full size');
});
await test('split-level stacked wall windows cap shrubs on eight percent slopes',async()=>{
 const {kits}=await loadKits(url=>JSON.parse(readFileSync(url,'utf8')));
 let checked=0;
 for(let seed=0;seed<40;seed++){
  const kit=kits.get('split_level'),type={id:'split'+seed,record:{outline:ring(-26,-18,52,36)},spec:houseFromKit(kit,{width_ft:52,depth_ft:36},'h'+seed)};
  const b=typePlan(type).buildings[0],fit={position:[180,-100],rotation:0,scale:[1,1]};
  const record={id:'h'+seed,outline:(b.footprint||b.levels[0].outline).map(p=>y.yardTransform(p,fit,b)),shrubs:Array(12).fill([0,0,2])};
  const height=(x,z)=>.08*(x+z),base=houseGround(record,height);
  for(const plant of y.yardPlants({record,fit,type,height,aspects,radiusFt:450}).shrubs){
   for(const o of b.openings.filter(o=>o.kind==='window')){
    const w=b.walls.find(w=>w.id===o.wall),a=y.yardTransform(w.from,fit,b),c=y.yardTransform(w.to,fit,b),len=Math.hypot(c[0]-a[0],c[1]-a[1]);
    const u=[(c[0]-a[0])/len,(c[1]-a[1])/len],dx=plant.x-a[0],dz=plant.y-a[1],along=dx*u[0]+dz*u[1],out=Math.abs(dx*u[1]-dz*u[0]);
    if(out>plant.h*.9/2+.85||Math.abs(along-o.at)>o.width/2+plant.h*.9/2)continue;
    const sill=(b.base||0)+b.levels.find(l=>l.id===w.level).elevation+o.sill;
    checked++;assert.ok(height(plant.x,plant.y)+plant.h<=base+sill+.250001,'stacked sill '+seed);
   }
  }
 }assert.ok(checked>10,'exercise windows over shrubs');
});
await test('front trees stay in their yard on three short-setback streets',()=>{
 for(const setback of [28,24,20]){
  const houses=[],assignments=new Map(),roads=[-220,0,220].map(z=>({width_ft:24,points:[[-430,z],[430,z]]}));
  for(const road of roads)for(const side of [-1,1])for(let i=0;i<12;i++){
   const template=templates[houses.length%templates.length],type={id:template.id,template,spec:{template:template.id,delta:[0,0],optional:template.optional.map(o=>o.id),colours}};
   const b=typePlan(type).buildings[0],xs=b.footprint.map(p=>p[0]),ys=b.footprint.map(p=>p[1]),front=Math.min(...ys),z=road.points[0][1];
   const fit={position:[-350+i*62,side===1?z+12+setback-front:z-12-setback+front],rotation:side===1?0:Math.PI,scale:[1,1]};
   const record={id:'street'+houses.length,outline:b.footprint.map(p=>y.yardTransform(p,fit,b)),shrubs:[],trees:[[fit.position[0]+(i%3-1)*7,z+side*(12+setback-12),18+(houses.length*7%23)]]};
   record.trees.push([record.trees[0][0]+8,record.trees[0][1],record.trees[0][2]]);
   houses.push(record);assignments.set(record.id,{fit,type});
  }
  const data={houses,roads},layouts=new Map(houses.map(r=>[r.id,y.yardLayout(r,assignments.get(r.id).fit,assignments.get(r.id).type)]));
  const dist=(p,poly)=>{try{diskClear({x:p[0],y:p[1]},poly,0);}catch{return 0;}return Math.min(...poly.map((a,i)=>{const b=poly[(i+1)%poly.length],dx=b[0]-a[0],dy=b[1]-a[1],t=Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/(dx*dx+dy*dy)));return Math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy);}));};
  let kept=0,moved=0,shortened=0;
  for(const record of houses){const result=y.yardPlants({record,...assignments.get(record.id),layouts,aspects,data,radiusFt:450});
   for(const [i,p] of result.trees.entries())for(const q of result.trees.slice(0,i))assert.ok(Math.hypot(p.x-q.x,p.y-q.y)>=8-1e-8,'same-house trees remain eight feet apart');
   for(const p of result.trees){kept++;const key=i=>{let n=2166136261;for(const c of record.id+':tree:'+i)n=Math.imul(n^c.charCodeAt(0),16777619);return n>>>0;};
    const old=record.trees.find((_,i)=>key(i)===p.id),travel=Math.hypot(p.x-old[0],p.y-old[1]);if(travel>1e-6)moved++;if(p.h<old[2])shortened++;
    assert.ok(travel<=24+1e-6);assert.ok(p.h>=16);
    for(const road of roads){const z=road.points[0][1];assert.ok((p.y-z)*(old[1]-z)>0,'crossed road');assert.ok(Math.abs(p.y-z)>=16-1e-6);}
    for(const other of houses)if(other!==record){assert.ok(dist([p.x,p.y],record.outline)<=dist([p.x,p.y],other.outline)+1e-6,'nearer neighbour');for(const poly of layouts.get(other.id).treeSolids)diskClear(p,poly,p.h*.3);for(const c of layouts.get(other.id).clearances)diskClear(p,c.polygon,3.5+c.pad);}
   }
  }console.log('SHORT_STREET',JSON.stringify({setback,trees:houses.length,kept,moved,shortened,dropped:houses.length-kept}));
 }
});
await test('shell windings, density, windows and zero shrubs',()=>{
 for(const record of [shell,{...shell,outline:[...shell.outline].reverse(),front:2,openings:[],stoop:null}]){
  const opts={record,aspects,radiusFt:450},a=y.yardPlants(opts);assert.ok(a.shrubs.length);assert.deepEqual(a,y.yardPlants(opts));
  const layout=y.yardLayout(record);for(const p of a.shrubs){for(const poly of layout.solids)diskClear(p,poly,p.h*.9/2);for(const c of layout.clearances)diskClear(p,c.polygon,p.h*.9/2+c.pad);}
  assert.equal(y.yardPlants({...opts,record:{...record,shrubs:[]}}).shrubs.length,0);
 }
 const p=y.yardPlants({record:shell,aspects,radiusFt:450});for(const s of p.shrubs)if(s.x>106&&s.x<114)assert.ok(s.h<=2.25);
});
await test('checkpointed placement equals the pure API',()=>{
 const opts={record:shell,aspects,radiusFt:450},steps=y.yardPlantSteps(opts);let result,count=0;
 do{result=steps.next();count++;}while(!result.done);assert.ok(count>20);assert.deepEqual(result.value,y.yardPlants(opts));
});
await test('tree species obey zero shares and fall back for all brush',()=>{
 for(const family of ['oak','ash','aspen','pine']){
  const trees=y.yardPlants({record:shell,mix:{[family]:1},radiusFt:450}).trees;
  assert.equal(trees.length,1);assert.ok(p.WOOD_LOOKS[trees[0].look].id.startsWith(family));assert.equal(trees[0].h,25);
 }
 assert.ok(y.yardPlants({record:shell,mix:{brush:1},radiusFt:450}).trees.length);
});
await test('roads, water, other houses, lot rectangle and stage exclude full foliage',()=>{
 const opts={record:shell,aspects,radiusFt:450};
 const blocks=[{roads:[{width_ft:40,points:[[60,-108],[200,-108]]}]},{cover:[{kind:'water',rings:[ring(60,-200,200,150)]}]},{houses:[{id:'other',outline:ring(60,-200,200,100)}]}];
 for(const data of blocks)assert.equal(y.yardPlants({...opts,data}).shrubs.length,0);
 assert.equal(y.yardPlants({...opts,rect:[60,-200,260,-60]}).shrubs.length,0);
 assert.equal(y.yardPlants({...opts,radiusFt:50}).shrubs.length,0);
});
await test('yard look is appended, wood positions remain identical with yards removed',()=>{
 assert.equal(p.WOOD_LOOKS[8].season,'evergreen');assert.equal(p.WOOD_LOOKS[8].role,'yard');
 const height=Object.assign(()=>0,{rect:[-20,-20,20,20]}),data={radius_ft:450,cover:[{kind:'wood',rings:[ring(-400,-400,800,800)]}]};
 const woods=p.woodPlacements(data,height),plants=y.yardPlants({record:shell,aspects,radiusFt:450}),both=p.woodPlacements(data,height,{},plants.shrubs);
 assert.deepEqual(both.offsets.slice(0,woods.count*3),woods.offsets);assert.deepEqual(both.looks.slice(0,woods.count),woods.looks);
 assert.ok(![...woods.looks].includes(8));const layout=p.woodAtlasLayout();assert.deepEqual([layout.width,layout.height],[2304,1632]);
 console.log('YARD_ATLAS',layout.width,layout.height,layout.width*layout.height*4*4/3,'bytes with mipmaps');
});
await test('append reuses the first woods pass exactly with and without cap pressure',()=>{
 const height=Object.assign(()=>0,{rect:[-20,-20,20,20]}),data={radius_ft:450,cover:[{kind:'wood',rings:[ring(-400,-400,800,800)]}]};
 for(const n of [1,1600]){
  const extras=Array.from({length:n},(_,i)=>({x:100,y:120,h:20,id:i,look:1,seed:.2,edge:0,yard:true}));extras.push({x:90,y:110,h:2,id:9999,look:8,seed:.3,edge:0,shrub:true});
  const opts={tier:'low'},first=p.woodPlacements(data,height,opts),saved=first.offsets.slice();
  assert.deepEqual(p.appendYardPlants(first,height,opts,extras),p.woodPlacements(data,height,opts,extras));assert.deepEqual(first.offsets,saved);
 }
});
console.log(`${passed}/${passed+failed} passed`);if(failed)process.exit(1);
"""
if __name__=='__main__':
    templates=[json.loads(p.read_text(encoding='utf-8')) for p in sorted((ROOT/'static/twin/neighbourhood/templates').glob('*.json')) if not p.name.endswith('.trace.json')]
    code,out=run_node(DRIVER,{'root':ROOT.as_posix(),'templates':templates},timeout=300)
    print(out)
    sys.exit(1 if code is None else code)
