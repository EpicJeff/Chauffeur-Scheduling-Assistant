"""Every attributed template: normalize, real build, rigid details and bake gates.

Plain script; Node and Python scratch are confined to TEMP.
"""
import json
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from services.twin_plan import normalize
from tools.neighbourhood_template import compile_trace, derive_openings, stretch_value
from tools.demo_seed import demo_plan, neighbourhood_demo
from twin_editor_dom import run_node
from twin_template_elastic import CHECKS
from test_twin_neighbourhood_template_proof_js import GATES
from test_twin_neighbourhood_types_js import LOADER

# Photo evidence, deliberately independent of the trace compiler. Cross gables
# are named because a main street-facing gable is not itself a cross gable.
EVIDENCE = {
    'craftsman_a': dict(garage=[16], dormers=[], cross=['front-cross', 'entry-cross'], columns=4,
                        storeys=2, reference_author='Thrive Home Builders via U.S. DOE'),
    'craftsman_b': dict(garage=[16], dormers=[], cross=['bay-cross'], columns=4,
                        storeys=2, reference_author='Thrive Home Builders via U.S. DOE'),
    'craftsman_c': dict(garage=[16], dormers=[], cross=['left-cross'], columns=2,
                        storeys=2, reference_author='Philgreen Construction / Revive Properties via U.S. DOE'),
    'craftsman_d': dict(garage=[], dormers=[], cross=[], columns=2,
                        storeys=1, reference_author='Forge Craft Architecture + Design via U.S. DOE'),
    'neo_traditional_a': dict(garage=[9, 16], dormers=[], cross=['front-cross'], columns=1),
    'neo_traditional_b': dict(garage=[], dormers=['front-dormer'], cross=[], columns=3),
    'neo_traditional_c': dict(garage=[], dormers=['right-dormer'], cross=[], columns=4),
    'neo_traditional_d': dict(garage=[], dormers=[], cross=['left-cross-gable'], columns=5),
    'suburban_1990s_a': dict(garage=[9, 16], dormers=[], cross=['body-cross'], columns=4),
    'suburban_1990s_b': dict(garage=[9, 9, 9], dormers=[], cross=[], columns=2),
    'suburban_1990s_c': dict(garage=[9, 9], dormers=['front-dormer'], cross=[], columns=0,
                           piers=['main-w2', 'main-w6']),
    'suburban_1990s_d': dict(garage=[9, 16], dormers=[], cross=['nested-cross', 'entry-cross'], columns=0),
    # The broad lower living roof is a continuous primary run. Its blank right
    # wall can lengthen; the upper attached gable and portico remain rigid.
    'suburban_1990s_e': dict(garage=[10], dormers=[], cross=['living-cross', 'upper-cross'], columns=2),
    'suburban_garage_a': dict(garage=[16], dormers=[], cross=['upper-cross'], columns=2),
    'suburban_garage_b': dict(garage=[16], dormers=[], cross=['left-cross', 'right-cross'], columns=1,
                             reference_author='KB Home via U.S. DOE'),
    'suburban_garage_c': dict(garage=[16], dormers=['left-wall-dormer', 'right-wall-dormer'], cross=[], columns=2,
                             reference_author='One Sky Homes via U.S. DOE'),
}

# Evidenced limits of the authored elastic zones: garage runs and tight front
# units stay fixed. The independent optimizer below recomputes the safe range.
STRETCH_EXCEPTIONS = {
    'neo_traditional_a': (.0617854986, 'main-w0 / left-front: 2 ft start corner; recessed entry porch and front cross stay rigid'),
    'neo_traditional_b': (.0113480559, 'side-attic: 1 ft parent-roof clearance on compression; fixed porch/dormer frontage and 11.5 ft knee plate'),
    'suburban_1990s_a': (.0785340445, 'garage-w0 / garage-double: 2 ft start corner; body-cross and wrap porch rigid'),
    'suburban_1990s_b': (.1281856298, 'garage-w0 / garage-1 / garage-2: 1 ft gap; porch and corner columns rigid'),
    'suburban_1990s_c': (.1777231092, 'main-w0 / wing-front: 2 ft start corner; both brick piers and walled dormer rigid'),
    'suburban_1990s_d': (.1138059894, 'main-w0 / wing-pair: 2 ft start corner; entry and nested gable depths rigid'),
    'suburban_1990s_e': (.1548207010, 'upper-w0 / upper-small-left: 2 ft start corner; upper-cross, portico and side step rigid'),
}

DRIVER = LOADER.split('const {houseTypes', 1)[0] + r"""
const THREE=await import('three');
const R=await import(file('static/twin/twin_roof.js'));
const {buildTwin,contains}=await import(file('static/twin/twin_generator.js'));
const {bakeType,SLOTS,disposeBuiltTwin}=await import(file('static/twin/neighbourhood/bake.js'));
const T=await import(file('static/twin/neighbourhood/templates.js'));
const {houseTypes,housePosition,typePlan}=await import(file('static/twin/neighbourhood/types.js'));
const {loadKits}=await import(file('static/twin/neighbourhood/kits.js'));
const {kitColours}=await import(file('static/twin/neighbourhood/kit.js'));
const {houseParts}=await import(file('static/twin/neighbourhood/houses.js'));
const {NEAR_MAX,NEAR_FT}=await import(file('static/twin/neighbourhood/view.js'));
const {defaultStage}=await import(file('static/twin/stage_settings.js'));
const {yardRect,lotRect,distanceFromLot}=await import(file('static/twin/yard_bounds.js'));
const {wallFloorProfile,openingFloor}=await import(file('static/twin/twin_floors.js'));
const tri=g=>(g?.index?.count||g?.attributes.position.count||0)/3;
""" + GATES + CHECKS + r"""
function cantileverContinuity(source, b, fit, label) {
 const lower=b.levels.find(l=>l.id==='main');
 const upper=b.levels.filter(l=>l.elevation>lower.elevation);
 const material=new THREE.MeshBasicMaterial();
 try{
  const skin=Object.values(source).filter(g=>['cladding','walls','trim'].includes(g.userData.slot.slot))
    .map(g=>new THREE.Mesh(g,material));
  const point=(x,y,z)=>new THREE.Vector3(x*.3048,(z+b.base)*.3048,-y*.3048);
  const counts={},gaps=[];
  const probe=(name,start,end)=>{
   const count=counts[name]??={checked:0,gaps:0};
   count.checked++;
   const origin=point(...start),delta=point(...end).sub(origin);
   const ray=new THREE.Raycaster(origin,delta.clone().normalize(),0,delta.length());
   if(!ray.intersectObjects(skin,false).length){
    count.gaps++;
    gaps.push(name+' at '+end.map(v=>v.toFixed(2)));
   }
  };
  const inside=([x,y],poly)=>poly.reduce((hit,[ax,ay],i)=>{
   const [bx,by]=poly[(i+1)%poly.length];
   return (ay>y)!==(by>y)&&x<ax+(bx-ax)*(y-ay)/(by-ay)?!hit:hit;
  },false);
  const samples=[.1,.3,.5,.7,.9];
  const lowerWalls=b.walls.filter(w=>w.level===lower.id&&w.exterior);
  const supports=[lower.outline,...lowerWalls.filter(w=>w.footprint?.length).map(w=>w.footprint)];
  // These plans have orthogonal outlines. Their corners partition the
  // footprint into cells that are wholly supported or wholly overhanging.
  // Sample across every exposed cell, including returns and recessed entries.
  for(const level of upper){
   const corners=[...lower.outline,...level.outline];
   const cuts=[0,1].map(axis=>[...new Set(corners.map(p=>p[axis]))].sort((a,b)=>a-b));
   const grid=cuts.map(axis=>axis.slice(1).flatMap((end,i)=>{
    const start=axis[i],width=end-start,inset=Math.min(.05,width*.05);
    return [start+inset,...samples.map(f=>start+f*width),end-inset];
   }));
   const slab=level.elevation-.8;
   for(const x of grid[0])for(const y of grid[1]){
    if(inside([x,y],level.outline)&&!supports.some(poly=>inside([x,y],poly)))
     probe('underside '+level.id,[x,y,slab-.5],[x,y,slab+.01]);
   }
  }
  if(label==='suburban_garage_b'){
   const wall=id=>b.walls.find(w=>w.id===id);
   const slab=upper[0].elevation-.8;
   const garage=wall('garage-w0'),right=wall('main-w1');
   // Probe each wall segment under the two exposed slab cells. Include oblique
   // approaches from the right side of the pocket and from the street.
   const joins=[
    [garage,garage.from,[wall('upper-w0').to[0],garage.to[1]],[0,-1],[.4,0]],
    [wall('garage-w1'),wall('garage-w1').from,wall('garage-w1').to,[1,0],[0,-.35]],
    [wall('main-w0'),wall('main-w0').from,wall('main-w0').to,[0,-1],[.4,0]],
    [right,right.from,wall('upper-w3').from,[-1,0],[0,-.35]],
   ];
   const first=lower.elevation+Math.min(...lowerWalls.map(w=>w.height))+.02;
   const last=slab-.02;
   const heights=[];
   for(let z=first;z<last-1e-8;z+=.03)heights.push(z);
   heights.push(last);
   for(const [w,from,to,normal,angle] of joins)for(const f of samples){
    const face=from.map((v,i)=>v+f*(to[i]-v)+normal[i]*w.thickness/2);
    const end=face.map((v,i)=>v-normal[i]*.02);
    const start=face.map((v,i)=>v+normal[i]*.5);
    for(const z of heights){
     probe(w.id+' across plate',[...start,z],[...end,z]);
     probe(w.id+' angled',[...start.map((v,i)=>v+angle[i]),z-.14],[...end,z]);
    }
   }
   assert.ok(counts['underside upper']?.checked,'Lancaster must exercise the soffit');
  }
  if(Object.keys(counts).length)console.log('CANTILEVER_PROBES '+JSON.stringify({label,fit,counts}));
  assert.equal(gaps.length,0,'exposed slab and wall joins must be closed: '+gaps.join(', '));
 }finally{material.dispose();}
}
let passed=0,failed=0;const variants=[];
const test=async(name,fn)=>{try{await fn();passed++;console.log('ok '+name);}catch(e){failed++;console.log('FAIL '+name+' '+e.stack);}};
const bounds=pp=>[Math.min(...pp.map(p=>p[0])),Math.min(...pp.map(p=>p[1])),Math.max(...pp.map(p=>p[0])),Math.max(...pp.map(p=>p[1]))];
const corners=r=>[[r[0],r[1]],[r[2],r[1]],[r[2],r[3]],[r[0],r[3]]];
const close=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} != ${b}`);
const wallLength=w=>Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);
async function streetWallRays(type, label, onlyWall) {
 const plan=typePlan(type),body=plan.buildings[0],ft=.3048;
 const baked=await bakeType(plan,input.kit,'high');
 const material=new THREE.MeshBasicMaterial(); // Match the street's front-face culling.
 let checked=0;
 const misses=[];
 try {
  const meshes=Object.values(baked.source).filter(g=>g.userData.slot.slot==='cladding')
    .map(g=>new THREE.Mesh(g,material));
  const bearingRoofs=body.roof.sections.filter(s=>!s.porch&&!s.support&&!s.dormer_of);
  for(const w of body.walls.filter(w=>w.exterior&&(!onlyWall||w.id===onlyWall))) {
   const level=body.levels.find(l=>l.id===w.level),length=wallLength(w);
   assert.ok(length>0,w.id+' must retain a wall run');
   const [dx,dy]=w.to.map((v,i)=>(v-w.from[i])/length);
   const right=w.from.map((v,i)=>(v+w.to[i])/2+[dy,-dx][i]*.1);
   const sign=contains(level.outline,right)?-1:1;
   const outward=new THREE.Vector3(sign*dy,0,sign*dx);
   const floor=wallFloorProfile(body,w);
   const openings=body.openings.filter(o=>o.wall===w.id).map(o=>{
    const {offset,step_down_ft}=openingFloor(body,w,o.at);
    return [o.at-o.width/2,o.at+o.width/2,o.sill+offset-step_down_ft,o.head+offset];
   });
   const inset=Math.min(.1,length/10);
   const cuts=[...new Set([inset,length-inset,...openings.flatMap(o=>o.slice(0,2))])]
     .filter(u=>u>=inset&&u<=length-inset).sort((a,b)=>a-b);
   let wallRays=0;
   // Sample away from exact panel seams, which often fall at the midpoint.
   for(let i=1;i<cuts.length;i++)for(const along of [.19,.47,.81].map(f=>cuts[i-1]+f*(cuts[i]-cuts[i-1]))) {
    const x=w.from[0]+dx*along,y=w.from[1]+dy*along;
    const bottom=floor.bottom(along);
    // A half storey follows its bearing roof; a porch roof must never
    // lower the expected wall height in this probe.
    const half=w.footprint?w.thickness/2:0;
    const roof=level.half?R.heightAt(bearingRoofs,x+sign*dy*half,y-sign*dx*half):null;
    const top=Math.min(w.height??level.ceiling,roof===null?Infinity:roof-level.elevation);
    const fractions=[.25,.5,.75],heights=fractions.map(f=>bottom+f*(top-bottom));
    // The affected volume's wall continues above the plate into the gable.
    if(onlyWall&&roof!==null&&roof-level.elevation>top)
     heights.push(...fractions.map(f=>top+f*(roof-level.elevation-top)));
    for(const z of heights) {
     if(openings.some(([a,b,lo,hi])=>along>a&&along<b&&z>=lo&&z<=hi))continue;
     const start=w.thickness/2+.5;
     const origin=new THREE.Vector3(x*ft,(z+level.elevation+(body.base||0))*ft,-y*ft)
       .addScaledVector(outward,start*ft);
     const ray=new THREE.Raycaster(origin,outward.clone().negate(),0,(start+.02)*ft);
     const hit=ray.intersectObjects(meshes,false).some(h=>h.object.geometry.userData.partRanges.some(r=>
       r.kind==='wall_skin'&&h.faceIndex*3>=r.start&&h.faceIndex*3<r.start+r.count));
     checked++;wallRays++;
     if(!hit)misses.push(`${w.id} at ${along.toFixed(2)} ft, height ${z.toFixed(2)} ft`);
    }
   }
   assert.ok(wallRays,w.id+' must get wall rays');
  }
 }finally{baked.dispose();material.dispose();}
 console.log('STREET_WALL_RAYS '+JSON.stringify({label,checked,misses:misses.length}));
 assert.ok(checked>0,label+' must get wall rays');
 assert.equal(misses.length,0,'outside wall rays missed: '+misses.slice(0,10).join(', '));
}

const {kits,templates:kitTemplates,problems}=await loadKits(url=>JSON.parse(readFileSync(url,'utf8')));
assert.deepEqual(problems,[]);
const lot=lotRect(input.demoPlan),demoLot=[lot[0],-lot[3],lot[2],-lot[1]];
const stage=defaultStage(input.demoPlan,input.demo),centre=[stage.centre[0],-stage.centre[1]];
const rect=yardRect(input.demoPlan),demoRect=[rect[0],-rect[3],rect[2],-rect[1]];
const parts=houseParts(input.demo,()=>0,{rect:demoRect,lotRect:demoLot,centre,radiusFt:stage.radius,tier:'high'});
let shells=parts.next();while(!shells.done)shells=parts.next();
const records=shells.value.records,distance=r=>distanceFromLot(housePosition(r),demoLot,centre);
const demoTypes=kit=>houseTypes(records,{kits,templates:kitTemplates,mix:[{kit,weight:1}],
 tier:'high',distance,seed:input.demo.seed??0,near:NEAR_MAX});
const craftsman=demoTypes('craftsman');
await test('Craftsman demo porch keeps its upper front wall',async()=>{
 const id='demo-neighbour-5',fit=craftsman.assign[id];
 assert.ok(fit&&distance(records.find(r=>r.id===id))<=NEAR_FT,'demo lot must get a street bake');
 const type=craftsman.types.find(t=>t.id===fit.type);
 assert.equal(type.spec.template,undefined,'demo lot uses the volume fallback');
 await streetWallRays(type,id,'L1:w7');
});
for(const [kitId,templates] of kitTemplates) {
 const kit=kits.get(kitId),selected=kitId==='craftsman'?craftsman:demoTypes(kitId);
 for(const template of templates) {
  const depth=T.axisLimit(template,'y')*template.depth_ft;
  for(const [fit,delta] of [['authored',[0,0]],['min depth',[0,-depth]],['max depth',[0,depth]]]) {
   const type={id:template.id,own:true,template,spec:{template:template.id,delta,
     colours:kitColours(kit,template.id),optional:template.optional.map(o=>o.id)}};
   const label=template.id+' '+fit;
   await test(label+' street wall skin',()=>streetWallRays(type,label));
  }
 }
 for(const type of selected.types.filter(t=>t.spec.template)) {
  const label=type.spec.template+' demo '+type.record.id+' delta '+JSON.stringify(type.spec.delta);
  await test(label+' street wall skin',()=>streetWallRays(type,label));
 }
}

const stretchOptimum=template=>elasticOptimum(template);
const donorUnit=(template,wall)=>{
 const body=template.plan.buildings[0],level=id=>body.levels.find(l=>l.id===id).elevation;
 const garages=new Set(body.openings.filter(o=>o.kind==='garage').map(o=>o.wall.replace(/-w.*/,'')));
 const shortest=Math.min(...[-1,0,1].map(sign=>{
  const delta=[sign*T.axisLimit(template,'x')*template.frontage_ft,sign*T.axisLimit(template,'y')*template.depth_ft];
  const a=T.stretchPoints([wall.from,wall.to],(template.elastic??template.stretch),delta);return Math.hypot(a[1][0]-a[0][0],a[1][1]-a[0][1]);
 }));
 const house=body.openings.filter(o=>{
  if(!o.wall||o.id.startsWith('derived-')||o.kind!=='window'||o.width<2||/sidelight|transom/i.test(o.id))return false;
  const w=body.walls.find(w=>w.id===o.wall);
  return !garages.has(w.id.replace(/-w.*/,''))&&w.from[1]===w.to[1]&&w.from[0]<w.to[0]
    &&(shortest>=14-1e-7||o.width<=4&&(o.panels??1)<=1);
 });
 const front=house.filter(o=>level(body.walls.find(w=>w.id===o.wall).level)===level(wall.level));
 const rows=front.length?front:house,key=o=>JSON.stringify([o.width,o.sill,o.head,o.split??null,o.panels??1]),counts=new Map();
 for(const o of rows)counts.set(key(o),(counts.get(key(o))||0)+1);
 const pair=o=>o.width>4||(o.panels??1)>1;
 return [...rows].sort((a,b)=>counts.get(key(b))-counts.get(key(a))||Number(pair(a))-Number(pair(b))||a.width-b.width||a.sill-b.sill||a.head-b.head||String(a.split??'').localeCompare(String(b.split??'')))[0]
  ||{width:3,sill:3,head:7.5,panels:1};
};
await test('full-span gates reject hairline splits in every protected feature',()=>{
 const body={roof:{sections:[]},porches:[],chimneys:[],walls:[],openings:[]};
 const zones={x:[[1.01,1.99],[2.01,2.99]],y:[[10,12]]};
 const rect=[1,0,3,4];
 const cases=[
  {...body,porches:[{id:'porch',polygon:corners(rect),columns:[],stairs:[]}]},
  {...body,porches:[{id:'porch',polygon:corners([3,0,7,4]),columns:[{at:[2,2],size:2}],stairs:[]}]},
  {...body,porches:[{id:'porch',polygon:corners([3,0,7,4]),floor:2,columns:[],stairs:[{at:[3,2],width_ft:2}]}]},
  {...body,roof:{sections:[{id:'hosted',rect,dormer_of:[0,0,4,4]}]}},
  {...body,roof:{sections:[{id:'walled/dormer/front',rect}]}},
  {...body,roof:{sections:[{id:'body-cross',rect}]}},
  {...body,chimneys:[{id:'stack',at:[2,2],size_ft:[2,4]}]},
  {...body,walls:[{id:'pier',from:[1,0],to:[3,0]}]},
  {...body,walls:[{id:'step',from:[1.4,0],to:[2.1,0]}]}
 ];
 const expected=i=>i===1?/column span in zone/:i===2?/stair span in zone/:/span in zone/;
 for(const [i,b] of cases.entries())assert.throws(()=>protectedEdges(b,zones,'suburban_1990s_a'),expected(i));
 for(const [i,b] of cases.entries()){
  const swapped=JSON.parse(JSON.stringify(b),(k,v)=>Array.isArray(v)&&v.length===2&&v.every(Number.isFinite)?[v[1],v[0]]:v);
  // Rect coordinate order needs its own axis swap.
  for(const s of swapped.roof.sections)for(const key of ['rect','dormer_of'])if(s[key]){const r=s[key];s[key]=[r[1],r[0],r[3],r[2]];}
  assert.throws(()=>protectedEdges(swapped,{x:zones.y,y:zones.x},'suburban_1990s_a'),expected(i));
 }
});
for(const fixture of input.donorFixtures)await test(fixture.id+' Python / JS donor agreement',()=>{
 const body=fixture.template.plan.buildings[0],windows=body.openings.filter(o=>o.id.startsWith('derived-')&&o.kind==='window');
 assert.ok(windows.length);
 for(const o of windows){
  const w=body.walls.find(w=>w.id===o.wall),donor=donorUnit(fixture.template,w);
  const signature=o=>[o.width,o.sill,o.head,o.split??null,o.panels??1];
  if(fixture.id==='synthetic-default')assert.equal(donor.split,undefined,'synthetic split is absent');
  assert.deepEqual(signature(o),fixture.expected,o.id+' compiler donor');
  assert.deepEqual(signature(donor),fixture.expected,o.id+' set-gate donor');
 }
});
for(const template of input.templates){
 const plan=template.plan,b=plan.buildings[0],label=template.id,evidence=input.evidence[label];
 await test(label+' header / footprint / source',()=>{
  assert.deepEqual(T.templateProblems(template),[]);assert.ok(evidence,'add photo evidence table row');
  assert.equal(T.outlineClass(template.fit_outline??T.templateFootprint(template)),template.class);
  const r=bounds(b.walls.flatMap(w=>[w.from,w.to]));close(r[2]-r[0],template.frontage_ft);close(r[3]-r[1],template.depth_ft);
  const inside=(p,poly)=>{let hit=false;for(let i=0,j=poly.length-1;i<poly.length;j=i++){
   const a=poly[j],d=poly[i],dx=d[0]-a[0],dy=d[1]-a[1],l=Math.hypot(dx,dy);
   if(l&&Math.abs((p[0]-a[0])*dy-(p[1]-a[1])*dx)<1e-6&&((p[0]-a[0])*dx+(p[1]-a[1])*dy)>=-1e-6&&((p[0]-d[0])*dx+(p[1]-d[1])*dy)<=1e-6)return true;
   if((a[1]>p[1])!==(d[1]>p[1])&&p[0]<(d[0]-a[0])*(p[1]-a[1])/(d[1]-a[1])+a[0])hit=!hit;
  }return hit;};
  for(const w of b.walls)for(const p of [w.from,w.to])assert.ok(inside(p,b.levels.find(l=>l.id===w.level).outline),w.id+' agrees with level outline');
  const s=template.source;assert.match(s.url,/^https:\/\//);assert.ok(s.licence&&s.note&&Number.isInteger(s.era));
  assert.match(s.photo.url,/^https:\/\//);assert.ok(s.photo.licence&&s.photo.author);
  if(evidence.reference_author){
   assert.equal(s.photo.reference_only,true);
   assert.equal(s.photo.author,evidence.reference_author);
   assert.equal(s.photo.licence,'reference only (builder photo, DOE case study)');
  }
  assert.deepEqual(T.stretchPlan(plan,(template.elastic??template.stretch),[0,0]),plan);
 });
 await test(label+' stretch range and derived window size',()=>{
  const exception=input.stretchExceptions[label],limit=template.max_stretch??.25,optimum=stretchOptimum(template,evidence);
  console.log('ELASTIC LIMIT '+label+' '+JSON.stringify({limit,optimum,zones:template.elastic}));
  const minimum=/^(craftsman|neo_traditional|suburban_garage)_/.test(label)?.10:.20;
  assert.ok(limit>=minimum||exception,label+' must reach its style minimum or name its evidenced constraint');
  assert.ok(limit<=optimum+1e-8);assert.ok(limit>=optimum-.00002,'use the best safe range');
  if(exception){
   assert.ok(exception[1]);assert.ok(optimum<minimum,'remove unnecessary exception');
   assert.ok(Math.abs(exception[0]-optimum)<1e-6,`exception ${exception[0]} differs from legal optimum ${optimum}`);
   assert.ok(limit<=optimum+1e-8);assert.ok(limit>=optimum-.00002,'use the best safe range');
   console.log('STRETCH EXCEPTION '+label+' '+JSON.stringify({limit,optimum}));
  }
  for(const o of b.openings)if(o.id.startsWith('derived-')&&o.kind==='window'&&o.wall){
   const w=b.walls.find(w=>w.id===o.wall),donor=donorUnit(template,w);
   assert.deepEqual([o.width,o.sill,o.head,o.split,o.panels??1],[donor.width,donor.sill,donor.head,donor.split,donor.panels??1],o.id+' storey donor unit');
  }
 });
 await test(label+' authored cuts clear details and breaks',()=>{
   protectedEdges(b,template.elastic,label);
 });
 const limit=template.max_stretch??.25;
 for(const [sx,sy]of [[0,0],[-1,0],[1,0],[0,-1],[0,1],[-1,-1],[1,1],[-1,1],[1,-1]]){
  const delta=[sx*T.axisLimit(template,'x')*template.frontage_ft,sy*T.axisLimit(template,'y')*template.depth_ft],p=T.stretchPlan(plan,(template.elastic??template.stretch),delta),c=p.buildings[0];
  variants.push(p);
  await test(label+' openings clear lower-level roofs '+[sx,sy],()=>{
   const buried=[];
   for(const o of c.openings){
    const derived=o.id.startsWith('derived-');
    if(!derived&&!label.startsWith('craftsman_'))continue;
    const w=c.walls.find(w=>w.id===o.wall),host=c.roof.sections.find(s=>s.id===o.section);
    const level=c.levels.find(l=>l.id===(w||host).level),sill=(w?level.elevation:host.plate)+o.sill;
    const ends=w?[-1,1].map(sign=>w.from.map((v,k)=>v+(w.to[k]-v)*(o.at+sign*o.width/2)/wallLength(w)))
     :[-1,1].map(sign=>{const k=host.ridge==='x'?1:0,p=host.rect.slice(0,2);p[1-k]=host.rect[1-k+(o.gable==='rear'?2:0)];p[k]=o[k?'y':'x']+sign*o.width/2;return p;});
    for(const s of c.roof.sections.filter(s=>c.levels.find(l=>l.id===s.level).elevation<level.elevation)){
     const samples=Array.from({length:17},(_,j)=>j/16);
     for(const k of [0,1])if(Math.abs(ends[1][k]-ends[0][k])>1e-7)
      for(const v of [s.rect[k],(s.rect[k]+s.rect[k+2])/2,s.rect[k+2]])samples.push((v-ends[0][k])/(ends[1][k]-ends[0][k]));
     if(samples.filter(t=>t>=0&&t<=1).some(t=>{
      const point=ends[0].map((v,k)=>v+(ends[1][k]-v)*t);
      if(derived&&point.some((v,k)=>v<s.rect[k]-1e-7||v>s.rect[k+2]+1e-7))return false;
      const h=R.heightAt([derived?{...s,overhang:0}:s],...point);
      return h!==null&&h>sill-1+1e-7;
     }))buried.push(o.id+' under '+s.id);
    }
   }
   assert.deepEqual(buried,[],'openings below lower-level roofs: '+buried.join(', '));
  });
  // A retains its existing proof-specific clearance gate. Check its gable
  // openings here too, including the rear end, at every fit.
  await test(label+' fitted cuts clear '+(label==='suburban_1990s_a'?'gable openings ':'details and breaks ')+[sx,sy],()=>{
    openingClearances(b,c,label);

  });
  await test(label+' real build / rigid parts '+[sx,sy],async()=>{
   assert.equal(T.outlineClass(template.fit_outline?T.stretchPoints(template.fit_outline,template,delta):T.templateFootprint({...template,plan:p})),template.class,'class preserved at every fit');
   for(const o of b.openings){const n=c.openings.find(n=>n.id===o.id);assert.deepEqual([n.kind,n.width,n.sill,n.head],[o.kind,o.width,o.sill,o.head]);if(n.wall){const w=c.walls.find(w=>w.id===n.wall),l=Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);assert.ok(n.at-n.width/2>=-1e-6&&n.at+n.width/2<=l+1e-6,n.id+' within wall');}}
   for(let i=0;i<b.porches.length;i++){assert.deepEqual(c.porches[i].columns.map(v=>[v.size,v.base_size,v.base_height]),b.porches[i].columns.map(v=>[v.size,v.base_size,v.base_height]));assert.deepEqual(c.porches[i].stairs.map(v=>[v.width_ft,v.riser_in,v.tread_in]),b.porches[i].stairs.map(v=>[v.width_ft,v.riser_in,v.tread_in]));}
   for(const s of b.roof.sections.filter(s=>isDormer(s,evidence))){const n=c.roof.sections.find(n=>n.id===s.id);close(n.rect[2]-n.rect[0],s.rect[2]-s.rect[0]);close(n.rect[3]-n.rect[1],s.rect[3]-s.rect[1]);}
   for(const chimney of b.chimneys||[]){const n=c.chimneys.find(n=>n.id===chimney.id);assert.deepEqual(n.size_ft,chimney.size_ft);assert.equal(n.top_ft,chimney.top_ft);}
   const out=buildTwin(p,input.kit,'high',{viewing:true});
   try{await out.ready;assert.deepEqual(out.errors||[],[]);const rows=[];out.root.traverse(o=>{if(!o.isMesh||o.layers.isEnabled(31))return;for(let p=o;p;p=p.parent)if(p.visible===false)return;rows.push(...(o.userData.snapRanges||o.geometry.userData.snapRanges||[o.userData]));});
    for(const o of c.openings)assert.ok(rows.some(r=>r.pieceId===o.id),o.id+' actual geometry');
    const doors=c.openings.filter(o=>o.kind==='garage');assert.deepEqual(doors.map(o=>o.width).sort((a,b)=>a-b),evidence.garage);
    if(evidence.storeys)assert.equal(new Set(c.levels.map(l=>l.elevation)).size,evidence.storeys);
    assert.deepEqual([...new Set(c.roof.sections.filter(s=>isDormer(s,evidence)).map(s=>s.roof_group||s.id))].sort(),[...evidence.dormers].sort());
    assert.deepEqual(c.roof.sections.filter(s=>/cross/.test(s.id)).map(s=>s.id).sort(),[...evidence.cross].sort());
    for(const s of c.roof.sections.filter(s=>isDormer(s,evidence)||evidence.cross.includes(s.id)))assert.ok(rows.some(r=>r.pieceId===s.id),s.id+' actual roof geometry');
    assert.equal(c.porches.reduce((n,p)=>n+p.columns.length,0),evidence.columns);
    assert.equal(new Set(rows.filter(r=>r.kind==='porch_post'&&r.part==='column').map(r=>r.pieceId)).size,evidence.columns,'built column geometry');
     for(const id of evidence.piers||[]){assert.ok(rows.some(r=>r.pieceId===id),id+' built brick pier');assert.equal(c.walls.find(w=>w.id===id).cladding_split.material.id,'brick_red');close(wallLength(c.walls.find(w=>w.id===id)),2);}
    if(c.porches.some(p=>p.stairs.length))assert.ok(rows.some(r=>/stair/.test(r.kind||'')||/stair/.test(r.part||r.bakePart||'')),'built stair geometry');
   }finally{disposeBuiltTwin(out);}
  });
  if(sx===sy)await test(label+' bake quality / walls / roofs '+[sx,sy],async()=>{
   const bake=await bakeType(p,input.kit,'high');
   try{const world=structuredClone(p),body=world.buildings[0],base=body.base||0;
    // Bake stores world metres as Float32. Probe a floor on that same plane,
    // rather than a fraction of a micrometre below an upward-rounded floor.
    for(const l of body.levels)l.elevation=Math.fround((l.elevation+base)*.3048)/.3048;
    for(const s of body.roof.sections)s.plate+=base;body.base=0;
    console.log('METRICS '+JSON.stringify({id:label,fit:[sx,sy],triangles:Object.values(bake.source).reduce((n,g)=>n+tri(g),0),draws:Object.keys(bake.source).length}));
    if(/^(craftsman|suburban_garage)_/.test(label))cantileverContinuity(bake.source,c,[sx,sy],label);
    quality(bake,label);continuity(bake.source,world,label);roofContinuity(bake.source,world,label);
   }finally{bake.dispose();}
  });
 }
}
console.log(`${passed} template-set checks passed; ${failed} failed`);
console.log('PLANS '+JSON.stringify(variants));if(failed)process.exitCode=1;
"""


def window_unit_regressions():
    trace = json.loads((ROOT / 'static/twin/neighbourhood/templates/suburban_1990s_a.trace.json').read_text(encoding='utf-8'))

    def windows(t, level):
        result = derive_openings(t)
        rows = [o for wall, oo in result['openings'].items() if wall.startswith(level+'-w')
                for o in oo if o.get('derived') == 'rule' and o['kind'] == 'window']
        assert rows, level+' needs derived windows to exercise donor selection'
        return {(o['width'], o['sill'], o['head'], o.get('split')) for o in rows}

    # A narrower eligible front unit must not beat the more frequent width.
    changed = deepcopy(trace)
    changed['openings']['main-w2'][0]['width'] = 2
    assert windows(changed, 'main') == {(3, 2, 7, 'double_hung')}
    # Wide sidelights/transoms are excluded too, even when their width wins.
    changed = deepcopy(trace)
    for row, label in zip(changed['openings']['main-w2'], ('wide-sidelight', 'wide-transom')):
        row.update(id=label, width=4)
    assert windows(changed, 'main') == {(3, 2, 7, 'double_hung')}
    # No eligible front unit on this storey: reuse the house's qualifying unit.
    changed = deepcopy(trace)
    for wall, rows in changed['openings'].items():
        if wall.startswith('upper-'):
            for row in rows:
                if row.get('derived') != 'rule' and row['kind'] == 'window':
                    row['width'] = 1.5
    assert windows(changed, 'upper') == {(3, 2, 7, 'double_hung')}
    # The house fallback has the same 2 ft floor as the storey selection.
    for width in (2.0, 2.25, 2.49):
        gap = deepcopy(changed)
        for wall, rows in gap['openings'].items():
            if wall.startswith('main-'):
                for row in rows:
                    if row.get('derived') != 'rule' and row['kind'] == 'window':
                        row.update(width=width, sill=2.25, head=6.75, split='fixed')
        assert windows(gap, 'upper') == {(width, 2.25, 6.75, 'fixed')}
    # Width alone must not combine three different units into one majority.
    tuples = deepcopy(trace)
    front = [o for wall, rows in tuples['openings'].items() if wall in ('main-w2', 'main-w6')
             for o in rows if o.get('derived') != 'rule' and o['kind'] == 'window']
    for o, width, head in zip(front, (3, 3, 3, 2.5), (6, 6.5, 7, 7)):
        o.update(width=width, head=head)
    assert windows(tuples, 'main') == {(2.5, 2, 7, 'double_hung')}
    # No qualifying house window: a real 3 x 4.5 ft default, with its own height.
    for rows in changed['openings'].values():
        for row in rows:
            if row.get('derived') != 'rule' and row['kind'] == 'window':
                row['width'] = 1.5
    changed['openings']['upper-w1'] = [dict(id='side-unit', kind='window', at=5,
                                          width=2.25, sill=2, head=7, split='fixed')]
    changed['openings']['garage-w0'].append(dict(id='garage-unit', kind='window', at=5,
                                               width=2.25, sill=2, head=7, split='fixed'))
    assert windows(changed, 'main') == {(3, 3, 7.5, None)}
    print('ok 8 window donor frequency / tuples / exclusions / 2.0-2.49 ft fallback / default regressions', flush=True)


def donor_fixtures():
    # Both side runs remain 27 ft or longer, so pairs are eligible. Keep
    # dimensions equal in the majority case to test panels in the count key.
    outline = [[0, 0], [40, 0], [40, 30], [0, 30]]
    def unit(width=4, panels=1, split='fixed'):
        return dict(kind='window', width=width, sill=2, head=7, panels=panels, split=split)
    cases = [
        ('synthetic-default', [], [3, 3, 7.5, None, 1]),
        ('single-before-narrower-pair', [unit(3.5, 2), unit()], [4, 2, 7, 'fixed', 1]),
        ('panels-separate-frequency', [unit(3.5, 2), unit(3.5), unit(4), unit(4)], [4, 2, 7, 'fixed', 1]),
        ('null-split-tie', [unit(split=None), unit(split='fixed')], [4, 2, 7, None, 1]),
    ]
    for name, donors, expected in cases:
        trace = dict(id=name, **{'class': 'rectangle'}, source={}, materials={},
                     footprint=outline, levels=[dict(id='main', elevation=0, ceiling=9, outline=outline)],
                     stretch=dict(x=[20], y=[15]), max_stretch=.1, estimates=[],
                     roof_sections=[], porches=[], openings={'main-w0': [
                         dict(o, id=f'front-{i}', at=5+i*8) for i, o in enumerate(donors)]})
        derived = derive_openings(trace)
        yield dict(id=name, expected=expected, template=compile_trace(derived))


def donor_fixture_regressions():
    fixtures = list(donor_fixtures())
    for fixture in fixtures:
        windows = [o for o in fixture['template']['plan']['buildings'][0]['openings']
                   if o['id'].startswith('derived-') and o['kind'] == 'window']
        assert windows, fixture['id']
        for o in windows:
            assert [o['width'], o['sill'], o['head'], o.get('split'), o.get('panels', 1)] == fixture['expected'], (fixture['id'], o)
    print('ok 4 synthetic default / single-first / panel identity / null split regressions', flush=True)
    return fixtures


def batch_clearance_regression():
    outline = [[0, 0], [60, 0], [60, 30], [0, 30]]
    trace = dict(id='batch-clearance', **{'class': 'rectangle'}, source={}, materials={},
                 footprint=outline, levels=[dict(id='main', elevation=0, ceiling=9, outline=outline)],
                 elastic=dict(x=[[1, 59]], y=[[10, 20]]), max_stretch=.2, estimates=[],
                 roof_sections=[], porches=[], openings={'main-w0': [
                     dict(id=f'front-{i}', kind='window', at=8+i*10, width=4, sill=2, head=7)
                     for i in range(2)]})
    result = derive_openings(trace)
    for wid in ('main-w1', 'main-w3'):
        rows = result['openings'][wid]
        assert len(rows) == 2, (wid, rows)
        for delta in (-6, 0, 6):
            centres = sorted(stretch_value(o['at'], trace['elastic']['y'], delta) for o in rows)
            assert centres[1]-centres[0] >= 5-1e-7, (wid, delta, centres)
    print('ok same-batch openings retain 1 ft separation at compression and expansion', flush=True)


def main():
    batch_clearance_regression()
    window_unit_regressions()
    donor_rows = donor_fixture_regressions()
    paths = sorted((ROOT / 'static/twin/neighbourhood/templates').glob('*.json'))
    templates = [json.loads(p.read_text(encoding='utf-8')) for p in paths if not p.name.endswith('.trace.json')]
    assert set(EVIDENCE) <= {t['id'] for t in templates}, 'photo evidence rows must have matching templates'
    assert set(STRETCH_EXCEPTIONS) <= {t['id'] for t in templates}, 'remove stale stretch exceptions'
    compiled = {}
    for t in templates:
        assert normalize(t['plan']) == (t['plan'], []), t['id']
        trace_path = ROOT / f'static/twin/neighbourhood/templates/{t["id"]}.trace.json'
        trace = json.loads(trace_path.read_text(encoding='utf-8'))
        compiled[t['id']] = compile_trace(trace)
        assert compiled[t['id']] == t, f'{t["id"]}: offline compiler must reproduce the template'
        derived = derive_openings(trace)
        assert derived == trace, f'{t["id"]}: persisted derived trace must be current'
        if t['id'] == 'craftsman_c':
            patios = [(wall, o['width']) for wall, rows in derived['openings'].items()
                      for o in rows if o['id'].startswith('derived-patio-')]
            assert patios == [('main-w5', 6)], 'Stanley patio slider uses the rear end of the clear left wall'
        for wall, rows in trace['openings'].items():
            evidenced = [o for o in rows if o.get('derived') != 'rule']
            assert [o for o in derived['openings'][wall] if o.get('derived') != 'rule'] == evidenced
        assert all(o.get('derived') == 'rule' for rows in derived['openings'].values()
                   for o in rows if o['id'].startswith('derived-'))
    from services import twin_house_saves, twin_store
    from services.twin_model_bridge import flatten
    from tools.neighbourhood_template import refresh_house_exports
    exports = 0
    with tempfile.TemporaryDirectory(prefix='chauffeur_template_set_') as scratch, patch.object(twin_store, 'DATA_DIR', scratch):
        for t in templates:
            # Use the compiler CLI's exact serializer and platform newlines.
            path = Path(scratch) / f'{t["id"]}.json'
            path.write_text(json.dumps(compiled[t['id']], indent=2, ensure_ascii=False)+'\n', encoding='utf-8')
            assert path.read_bytes() == (ROOT / 'static/twin/neighbourhood/templates' / path.name).read_bytes(), path.name+' compiled byte parity'
        for path in (ROOT / 'tests/fixtures').glob('neighbourhood_template_suburban_1990s_a*.house.json'):
            (Path(scratch) / path.name).write_bytes(path.read_bytes())
        for t in templates:
            refresh_house_exports(t, Path(scratch))
        for path in sorted(Path(scratch).glob('*.house.json')):
            document = json.loads(path.read_text(encoding='utf-8'))
            assert path.read_bytes() == (ROOT / 'tests/fixtures' / path.name).read_bytes(), path.name+' fresh export byte parity'
            saved = twin_house_saves.upload(path.read_bytes(), None)
            assert not saved['notes'], (path.name, saved['notes'])
            uploaded = flatten(twin_house_saves.download(saved['save']['id'])['model'])
            openings = lambda p: [(o['id'], o['kind'], o['width'], o['sill'], o['head'])
                                  for b in p['buildings'] for o in b['openings']]
            assert openings(uploaded) == openings(document['model']), path.name
            exports += 1
    print(f'ok {exports} demo house exports reproduce and pass upload/download validation', flush=True)
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    manifest = json.loads((ROOT / 'twin_library/manifest.json').read_text(encoding='utf-8'))
    kit['manifest'] = {k: {**v, 'files': {}} for k, v in manifest.items()}
    code, output = run_node(DRIVER, dict(root=ROOT.as_posix(), templates=templates, kit=kit, evidence=EVIDENCE,
                                       stretchExceptions=STRETCH_EXCEPTIONS, donorFixtures=donor_rows,
                                       demo=neighbourhood_demo('plan'), demoPlan=demo_plan()), timeout=900)
    for line in output.splitlines():
        if not line.startswith('PLANS '):
            print(line)
    assert code is not None, 'Node is required'
    plans = json.loads(next(line[6:] for line in output.splitlines() if line.startswith('PLANS ')))
    for p in plans:
        assert normalize(p) == (p, []), p['buildings'][0]['id']
    print(f'ok {len(templates)} authored and {len(plans)} stretched plans preserve all normalized records and ids')
    return code


if __name__ == '__main__':
    sys.exit(main())
