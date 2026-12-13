"""Task 12: pure types and the server's real plan normalizer. Scratch in TEMP."""
import copy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from twin_editor_dom import run_node


def fixtures():
    from tools.demo_seed import neighbourhood_demo
    from services import twin_neighbourhood_houses as houses
    captured = []
    original = houses.record

    def record(*args, **kwargs):
        captured.append(copy.deepcopy(args[4]))
        return original(*args, **kwargs)

    houses.record = record
    try:
        result = {}
        for style in ('plan', 'brick'):
            data = neighbourhood_demo(style)
            result[style] = dict(records=data['houses'], profile=captured[-1])
        return result
    finally:
        houses.record = original


LOADER = r"""
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {registerHooks} from 'node:module';
const input=JSON.parse(readFileSync(process.argv[2],'utf8'));
const file=p=>pathToFileURL(input.root+'/'+p).href;
registerHooks({resolve(spec,ctx,next){
 if(spec==='three')return {url:file('static/vendor/three-r187/three.module.js'),shortCircuit:true};
 if(spec.startsWith('three/addons/'))return {url:file('static/vendor/three-r187/addons/'+spec.slice(13)),shortCircuit:true};
 return next(spec,ctx);
},load(url,ctx,next){return url.startsWith('file:')&&url.endsWith('.js')?{...next(url,{...ctx,format:'module'}),format:'module'}:next(url,ctx);}});
const {houseTypes,typePlan,specPlan,fitHouse,palette}=await import(file('static/twin/neighbourhood/types.js'));
const {isDormerOf}=await import(file('static/twin/twin_roof.js'));
const {houseFromKit,kitProblems,houseSpecProblems}=await import(file('static/twin/neighbourhood/kit.js'));
const {loadKits,defaultMix}=await import(file('static/twin/neighbourhood/kits.js'));
const loaded=await loadKits(async url=>JSON.parse(readFileSync(url,'utf8'))),kits=loaded.kits,mix=defaultMix(kits);
assert.deepEqual(loaded.problems,[]);assert.equal(kits.size,24);
function kitFixtures(){return [...kits.values()].map(k=>{
 const record=structuredClone(input.fixtures.brick.records[0]);record.outline=[[-26,-18],[26,-18],[26,18],[-26,18]];record.front=0;
 return {id:'kit:'+k.id,key:k.id,own:true,record,spec:houseFromKit(k,{width_ft:52,depth_ft:36},'fixture')};
});}
const ridgeHeight=s=>{const span=s.ridge==='x'?s.rect[3]-s.rect[1]:s.rect[2]-s.rect[0];
 return s.plate+(s.kind==='flat'?0:s.gambrel?s.gambrel.break_ft+(span/2-s.gambrel.break_ft*12/s.gambrel.lower_pitch)*s.pitch/12:s.pitches?span*Object.values(s.pitches).reduce((a,b)=>a*b)/Object.values(s.pitches).reduce((a,b)=>a+b)/12:span*s.pitch/(s.kind==='shed'?12:24));};
const rectArea=r=>(r[2]-r[0])*(r[3]-r[1]);
const overlap=(a,b)=>Math.max(0,Math.min(a[2],b[2])-Math.max(a[0],b[0]))*Math.max(0,Math.min(a[3],b[3])-Math.max(a[1],b[1]));
const areaLoss=new Map();
const stepped=new Set();
function openingChecks(b,label){
 assert.equal(b.openings.filter(o=>o.kind==='door').length,1,label+' one door');
 for(const w of b.walls){const os=b.openings.filter(o=>o.wall===w.id).sort((a,b)=>a.at-b.at),len=Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);
  for(const o of os){assert.ok(o.at-o.width/2>=-.01&&o.at+o.width/2<=len+.01,label+' opening fits');if(o.shutters)assert.equal(o.kind,'window');}
  for(let i=1;i<os.length;i++){const a=os[i-1],c=os[i],gap=c.at-c.width/2-a.at-a.width/2;assert.ok(gap>=-.001,label+' no overlap');if([a.kind,c.kind].includes('door')&&[a.kind,c.kind].includes('garage'))assert.ok(gap>=2-.001);}
 }
 for(const g of b.openings.filter(o=>o.kind==='garage')){const w=b.walls.find(w=>w.id===g.wall),lo=w.from[0]+g.at-g.width/2,hi=lo+g.width;
  for(const p of b.porches){const xs=p.polygon.map(v=>v[0]),ys=p.polygon.map(v=>v[1]);assert.ok(Math.max(...xs)<=lo||Math.min(...xs)>=hi||Math.max(...ys)<w.from[1]-.5||Math.min(...ys)>w.from[1],label+' porch clear of garage');}}
}
"""

DRIVER = LOADER + r"""

const plans=[];
const chimneyOutlines=[
 [[-26,-18],[26,-18],[26,18],[-26,18]],
 [[-26,-18],[26,-18],[26,0],[0,0],[0,18],[-26,18]],
 [[-26,-18],[0,-18],[0,0],[26,0],[26,18],[-26,18]],
 [[-20,-10],[20,-10],[20,10],[-20,10]],
 [[-26,-18],[26,-18],[26,18],[0,18],[0,0],[-26,0]],
 [[-26,-18],[26,-18],[26,18],[0,18],[0,0],[-26,0]].map(([x,y])=>[-x,y]).reverse()
];
function chimneyChecks(b,label){
 const c=b.chimneys[0],r=b.roof.sections[0].rect;
 assert.ok(c,label+' retains a clear wall chimney');
 const box=[c.at[0]-c.size_ft[0]/2,c.at[1]-c.size_ft[1]/2,c.at[0]+c.size_ft[0]/2,c.at[1]+c.size_ft[1]/2];
 for(const s of b.roof.sections.filter(s=>!s.porch&&!s.dormer_of)){
  assert.ok([0,1].some(k=>Math.min(box[k+2],s.rect[k+2])-Math.max(box[k],s.rect[k])<=.05),label+' chimney outside every solid block');
 }
 const axis=c.size_ft[0]===2?0:1,along=1-axis;
 assert.equal(c.size_ft[axis],2);assert.equal(c.size_ft[along],4);
 assert.ok(Math.min(Math.abs(box[axis+2]-r[axis]),Math.abs(box[axis]-r[axis+2]))<=.1,label+' touches outer face');
 assert.ok(box[along]>=r[along]-.05&&box[along+2]<=r[along+2]+.05,label+' attached along wall span');
 const face=c.at[axis]<r[axis]?r[axis]:r[axis+2];
  assert.ok(axis!==1||c.at[1]>r[3],label+' never on the street facade');
  const porchRects=b.porches.map(p=>[Math.min(...p.polygon.map(v=>v[0])),Math.min(...p.polygon.map(v=>v[1])),Math.max(...p.polygon.map(v=>v[0])),Math.max(...p.polygon.map(v=>v[1]))]);
  for(const rect of [...porchRects,...b.roof.sections.filter(s=>s.porch).map(s=>s.rect)]){
   assert.ok([0,1].some(k=>Math.min(box[k+2],rect[k+2])-Math.max(box[k],rect[k])<=.05),label+' chimney outside every porch footprint/section');
  }
 if(axis===0&&c.at[0]<r[0])for(const d of b.roof.sections.filter(s=>s.dormer_of&&s.low_side==='x0'))
  assert.ok(box[3]<=d.rect[1]-1+.05||box[1]>=d.rect[3]+1-.05,label+' chimney not in front of a dormer');
 for(const o of b.openings){
  const w=b.walls.find(w=>w.id===o.wall),len=Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);
  if(Math.abs(w.from[axis]-face)>.3||Math.abs(w.to[axis]-face)>.3)continue;
  const centre=w.from[along]+(w.to[along]-w.from[along])*o.at/len;
  assert.ok(centre+o.width/2<=box[along]-.5||centre-o.width/2>=box[along+2]+.5,label+' opening clear of chimney');
 }
 openingChecks(b,label);
}
for(const kit of kits.values()){
 assert.deepEqual(kitProblems(kit),[]);const keys=new Set(),typeKeys=new Set();
 for(let i=0;i<50;i++){
  for(const [width_ft,depth_ft] of [[28,24],[44,32],[64,44]]){
   const spec=houseFromKit(kit,{width_ft,depth_ft},'lot'+i),p=specPlan(spec),b=p.buildings[0],label=`${kit.id}/${width_ft}/${i}`;
   assert.deepEqual(houseSpecProblems(spec),[]);assert.deepEqual(p,specPlan(structuredClone(spec)));openingChecks(b,label);
   const main=b.roof.sections[0],solids=b.roof.sections.filter(s=>!s.porch&&!s.dormer_of);
   assert.ok(main.rect[2]-main.rect[0]>=width_ft*.5,label+' main width');
   assert.ok(main.rect[3]-main.rect[1]>=depth_ft*.5,label+' main depth');
   for(const s of solids.slice(1)){
    assert.ok(overlap(main.rect,s.rect)<=.01*rectArea(s.rect),label+' visible solid part');
    if(width_ft===44){stepped.add(kit.id);if(kit.id==='split_level')assert.ok(ridgeHeight(s)<main.plate+1,label+' low wing');}
   }
   assert.ok(!spec.garage||b.openings.some(o=>o.kind==='garage'),label+' garage spec has an opening');
   const parts=spec.parts.slice(1).filter(p=>p.role!=='porch');
   for(let a=0;a<parts.length;a++)for(let c=a+1;c<parts.length;c++)assert.ok(overlap(parts[a].rect,parts[c].rect)<=.01*Math.min(rectArea(parts[a].rect),rectArea(parts[c].rect)),label+' parts do not overlap');
   if(['neo_traditional','suburban_1990s'].includes(kit.id))for(const part of spec.parts.filter(p=>p.side?.startsWith('front'))){
    const s=solids.find(s=>s.rect[0]===part.rect[0]&&s.rect[2]===part.rect[2]);
    if(s){assert.ok(s.rect[3]-s.rect[1]<=depth_ft*.35+1e-6,label+' capped projection depth');assert.ok(main.rect[1]-s.rect[1]>=s.rect[3]-s.rect[1]-1e-6,label+' projects forward');}
   }
   if(spec.parts.slice(1).some(p=>p.side?.startsWith('front')||p.side?.startsWith('back'))){
    const loss=width_ft*depth_ft-solids.reduce((n,s)=>n+rectArea(s.rect),0),key=kit.id+'/'+width_ft;
    const range=areaLoss.get(key)||[Infinity,-Infinity];areaLoss.set(key,[Math.min(range[0],loss),Math.max(range[1],loss)]);
   }
   if(kit.id==='dutch_colonial'){
    assert.ok(main.gambrel.lower_pitch>=18,label+' steep gambrel');
    const span=main.ridge==='x'?main.rect[3]-main.rect[1]:main.rect[2]-main.rect[0],run=main.gambrel.break_ft*12/main.gambrel.lower_pitch;
    assert.ok(run/(span/2)>=.25&&run/(span/2)<=.35,label+' gambrel break run');
    if(spec.parts[0].storeys===1.5)assert.equal(main.plate,9,label+' gambrel encloses half storey');
   }
   assert.equal(b.chimneys.length,spec.chimney?1:0,label+' chimney retained');
   for(const c of b.chimneys){const roof=b.roof.sections.some(s=>c.at[0]>=s.rect[0]&&c.at[0]<=s.rect[2]&&c.at[1]>=s.rect[1]&&c.at[1]<=s.rect[3]);
    const wall=b.walls.some(w=>{const dx=w.to[0]-w.from[0],dy=w.to[1]-w.from[1],t=Math.max(0,Math.min(1,((c.at[0]-w.from[0])*dx+(c.at[1]-w.from[1])*dy)/(dx*dx+dy*dy)));return Math.hypot(c.at[0]-w.from[0]-t*dx,c.at[1]-w.from[1]-t*dy)<=3;});assert.ok(roof||wall,label+' attached chimney');}
   for(const s of b.roof.sections.slice(1).filter(s=>!s.porch))assert.ok(ridgeHeight(s)<ridgeHeight(b.roof.sections[0])+1e-6,label+' capped part');
   for(const s of b.roof.sections.filter(s=>s.gambrel))assert.ok(s.gambrel.break_ft>=1&&s.gambrel.lower_pitch>s.pitch);
   if(width_ft===44)typeKeys.add(JSON.stringify([spec.parts.map(p=>[p.role,p.side,p.rect,p.storeys,p.roof]),spec.garage,spec.porch,spec.cladding,spec.dormers]));plans.push(p);
  }
  const spec=houseFromKit(kit,{width_ft:52,depth_ft:36},'lot'+i);assert.deepEqual(houseSpecProblems(spec),[]);
  for(const [shape,outline] of chimneyOutlines.entries())for(const ridge of ['along','across'])for(const place of ['end_wall','side_wall']){
   const forced=houseFromKit(kit,{width_ft:shape===3?40:52,depth_ft:shape===3?20:36},'lot'+i);
   forced.parts[0].roof.ridge=ridge;forced.chimney={place,material:'brick'};
   if(i%2)forced.door.place='side';
   const b=specPlan(forced,{outline}).buildings[0];
   const label=`${kit.id}/${i}/${shape}/${ridge}/${place}`;
   const without=specPlan({...forced,chimney:null},{outline}).buildings[0];
   assert.equal(b.openings.filter(o=>o.kind==='garage').length,without.openings.filter(o=>o.kind==='garage').length,label+' preserves every garage opening');
   chimneyChecks(b,label);
  }
  for(const outline of [[[-26,-18],[26,-18],[26,18],[-26,18]],[[-26,-18],[26,-18],[26,0],[0,0],[0,18],[-26,18]]]){
   const p=specPlan(spec,{outline}),b=p.buildings[0];assert.deepEqual(p,specPlan(spec,{outline}));openingChecks(b,kit.id+'/'+i);
   if(outline.length===6)assert.equal(b.levels[0].outline.length,6,'L preserved');
   assert.equal((b.chimneys||[]).length,spec.chimney?1:0);
   const main=b.roof.sections[0];for(const d of b.roof.sections.filter(s=>s.dormer_of))assert.ok(isDormerOf(d,main),'dormer belongs to the main roof');for(const s of b.roof.sections.slice(1).filter(s=>!s.porch))assert.ok(ridgeHeight(s)<ridgeHeight(main)+1e-6,'part ridge capped');
   for(const s of b.roof.sections.filter(s=>s.gambrel)){assert.ok(s.gambrel.break_ft>=1);assert.ok(s.gambrel.lower_pitch>s.pitch);}
   plans.push(p);
  }
  keys.add(JSON.stringify(spec));
 }
 assert.ok(keys.size>=5);assert.ok(typeKeys.size>=5,kit.id+' structural type diversity');console.log('ok 50 seeds normalizer plans and 1200 forced wall chimneys',kit.id,typeKeys.size);
}
for(const id of ['split_level','prairie','pueblo','farmhouse','colonial','suburban_1990s','neo_traditional'])assert.ok(stepped.has(id),id+' stepped volume');
console.log('AREA_LOSS '+JSON.stringify(Object.fromEntries(areaLoss)));
const modes=new Map(),collisions=[];
for(const kit of kits.values()){
 const counts=new Map();for(let i=0;i<20;i++){const s=houseFromKit(kit,{width_ft:44,depth_ft:32},'lot'+i);
  const key=JSON.stringify([s.parts[0].storeys,s.parts[0].roof.form,s.parts.slice(1).map(p=>p.role).sort(),s.porch?.kind||null,s.cladding.upper]);counts.set(key,(counts.get(key)||0)+1);}
 const [signature,count]=[...counts].sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0]))[0];
 if(modes.has(signature))collisions.push([modes.get(signature),kit.id]);else modes.set(signature,kit.id);
 console.log('KIT_MODE '+JSON.stringify({kit:kit.id,signature:JSON.parse(signature),count}));
}
console.log('KIT_SIGNATURE_COLLISIONS '+JSON.stringify(collisions));
assert.deepEqual(collisions,[],'library modal signatures are distinct');
// Pin each outline's requested/fallback face without porch/garage obstructions.
const faces=[
 {along:['x1','y1'],across:['y1','x0']},
 {along:['x0','y1'],across:['y1','x0']},
 {along:['x0','y1'],across:['y1','x0']},
 {along:['x1','y1'],across:['y1','x0']},
 {along:['x1','y1'],across:['x0','x0']},
 {along:['x0','y1'],across:['y1','x0']}
];
for(const kit of kits.values())for(let seed=0;seed<50;seed++)for(const [shape,outline] of chimneyOutlines.entries())for(const ridge of ['along','across'])for(const [j,place] of ['end_wall','side_wall'].entries()){
 const s=houseFromKit(kit,{width_ft:shape===3?40:52,depth_ft:shape===3?20:36},'lot'+seed);
 s.parts=[{...s.parts[0],rect:shape===3?[-20,-10,20,10]:[-26,-18,26,18]}];s.parts[0].roof.ridge=ridge;s.chimney={place,material:'brick'};
 s.garage=null;s.porch=null;s.dormers=null;s.door.place='centre';
 const b=specPlan(s,{outline}).buildings[0],c=b.chimneys[0],r=b.roof.sections[0].rect;
 chimneyChecks(b,`face-order/${shape}/${ridge}/${place}`);
 const axis=c.size_ft[0]===2?0:1,face='xy'[axis]+(c.at[axis]<r[axis]?'0':'1');
 assert.equal(face,faces[shape][ridge][j],`chosen face/${shape}/${ridge}/${place}`);
 if(ridge==='across'&&place==='end_wall'&&face==='x0')assert.equal(c.at[1],r[1]+(r[3]-r[1])/3,'off-centre side fallback');
}
// Across-ridge dormers on the x0 slope push a side stack off that wall.
for(const count of [1,2,3])for(const place of ['end_wall','side_wall']){
 const s=houseFromKit(kits.get('ranch'),{width_ft:36,depth_ft:52},'dormers'+count);
 s.parts=[{...s.parts[0],rect:[-18,-26,18,26],roof:{...s.parts[0].roof,ridge:'across'}}];
 s.garage=null;s.porch=null;s.door.place='centre';s.dormers={count,form:'gable'};s.chimney={place,material:'brick'};
 const b=specPlan(s).buildings[0];
 assert.equal(b.roof.sections.filter(s=>s.dormer_of).length,count,'dormers built');
 chimneyChecks(b,`dormers/${count}/${place}`);
 if(place==='side_wall')assert.ok(count%2===0||b.chimneys[0].at[0]>-18,'centred side stack moves off a dormer');
}
// A wrap porch blocks the left fallback after the back gable is obstructed.
{
 const s=houseFromKit(kits.get('ranch'),{width_ft:52,depth_ft:36},'porch-fallback');
 s.parts=[{...s.parts[0],rect:[-10,-8,10,8],roof:{...s.parts[0].roof,ridge:'across'}}];
 s.parts.push({...structuredClone(s.parts[0]),role:'wing',rect:[-10,8,10,12]});
 s.garage=null;s.door.place='centre';s.porch={kind:'wrap',depth_ft:6};s.chimney={place:'end_wall',material:'brick'};
 const b=specPlan(s).buildings[0],c=b.chimneys[0];chimneyChecks(b,'wrap porch/right fallback');
 assert.equal(c.at[0],11,'right side is the last non-street fallback');
 assert.equal(c.at[1],-8+16/3,'right fallback is off-centre');
}
// All non-street faces blocked: omit the chimney; otherwise use a side/back wall.
for(const ridge of ['along','across'])for(const blockedBack of [false,true]){
 const s=houseFromKit(kits.get('ranch'),{width_ft:52,depth_ft:36},'blocked');
 const transform=r=>ridge==='along'?r:[r[1],r[0],r[3],r[2]];
 s.parts=[{...s.parts[0],rect:transform([-10,-8,10,8]),roof:{...s.parts[0].roof,ridge}}];
 for(const rect of [...(ridge==='along'?[[-14,-8,-10,8]]:[]),[10,-8,14,8],...(blockedBack?(ridge==='along'?[[-10,8,10,14]]:[[-10,-14,10,-8],[-10,8,10,14]]):[])])
  s.parts.push({...structuredClone(s.parts[0]),role:'wing',rect:transform(rect)});
 s.chimney={place:'end_wall',material:'brick'};s.garage=null;s.porch=null;s.dormers=null;
 const b=specPlan(s).buildings[0];
 if(blockedBack)assert.equal(b.chimneys.length,0,'omit a chimney with no clear candidate');
 else {chimneyChecks(b,'back fallback/'+ridge);const c=b.chimneys[0];assert.equal(c.at[ridge==='along'?1:0],ridge==='along'?9:-9);}
}
const urls=[];const bad=await loadKits(async url=>{urls.push(url.href);if(url.pathname.endsWith('index.json'))return {version:1,kits:['second','bad','first']};if(url.pathname.endsWith('bad.json'))return {};return {...structuredClone(kits.values().next().value),id:url.pathname.endsWith('first.json')?'first':'second'};});
assert.deepEqual([...bad.kits.keys()],['second','first']);assert.equal(bad.problems.length,1);assert.ok(urls.every(u=>u.startsWith(file('static/twin/neighbourhood/kits/'))));
const records=input.fixtures.plan.records,opts={kits,mix,seed:39,near:8,distance:r=>r.id===records.at(-1).id?-100:Math.hypot(...r.local.origin)};
for(const tier of ['high','low']){
 const a=houseTypes(records,{...opts,tier});assert.deepEqual(a,houseTypes([...records].reverse(),{...opts,tier}));assert.ok(a.types.length<=(tier==='high'?16:8));
 if(tier==='high'){assert.equal(a.types.filter(t=>t.own).length,8);assert.ok(a.types.some(t=>t.own&&t.record.id===records.at(-1).id));}
 const taken=new Set();for(const f of Object.values(a.assign)){const key=JSON.stringify([f.type,f.palette]);assert.ok(!taken.has(key));taken.add(key);assert.ok(f.scale.every(s=>s>=.9&&s<=1.1));}
 for(const t of a.types)plans.push(typePlan(t));
}
const tiny=structuredClone(records[0]);tiny.outline=[[0,0],[10,0],[10,10],[0,10]];tiny.front=0;assert.deepEqual(houseTypes([tiny],opts),{types:[],assign:{}});
assert.deepEqual(houseTypes([],opts),{types:[],assign:{}});

// Exercise every authored form, half level, door placement and material fallback.
const base=houseFromKit(kits.get('ranch'),{width_ft:52,depth_ft:36},'coverage');
for(const storeys of [1,1.5,2,2.5,3])for(const form of ['gable','hip','shed','flat','gambrel','saltbox'])for(const place of ['centre','offset','side']){
 const spec=structuredClone(base);spec.parts=[{...spec.parts[0],storeys,roof:{form,ridge:'along',pitch:6,eave_ft:1}}];
 spec.garage={doors:2,width_ft:9,style:'carriage',part:null};spec.door.place=place;spec.cladding={lower:'brick',upper:'shingle_siding',split:'sill',front_only:true};spec.roof_material='slate';spec.windows.paired=true;
 const p=specPlan(spec),b=p.buildings[0];openingChecks(b,'coverage');assert.equal(b.openings.filter(o=>o.kind==='garage').length,2);
 assert.equal(b.levels.length,Math.ceil(storeys));assert.equal(!!b.levels.at(-1).half,storeys%1===.5);
 assert.equal(b.materials.siding.id,'white_plaster_02');assert.equal(b.materials.roof.id,'standing_seam');
 assert.ok(b.walls.some(w=>w.cladding_split===null));assert.ok(b.openings.filter(o=>o.kind==='garage').every(o=>o.style==='carriage'));
 plans.push(p);
}
// First-use vocabulary must survive actual planning and normalization.
{
 const spec=houseFromKit(kits.get('modern_box'),{width_ft:64,depth_ft:44},'vocabulary');
 spec.parts[0].roof.form='flat';spec.parts.push({role:'bay',side:'back-left',rect:[-32,10,-24,22],storeys:1,roof:{form:'shed',ridge:'along',pitch:3,eave_ft:.5}});
 spec.garage={part:null,doors:3,width_ft:8,style:'flush'};spec.door.place='side';spec.porch=null;
 spec.cladding={lower:'brick',upper:'lap_siding',split:'storey',front_only:false};
 const p=specPlan(spec),b=p.buildings[0];openingChecks(b,'first-use vocabulary');
 assert.equal(b.openings.filter(o=>o.kind==='garage').length,3);assert.equal(b.levels[0].materials.cladding_split.height_ft,9);
 const entry=b.openings.find(o=>o.kind==='door'),wall=b.walls.find(w=>w.id===entry.wall);assert.equal(wall.from[0],wall.to[0],'side entry');
 assert.equal(b.roof.sections[0].kind,'flat');assert.equal(b.roof.sections[1].kind,'shed');plans.push(p);
}

for(const kind of ['stoop','shed','full_width','wrap','portico'])for(const place of ['centre','side']){
 const spec=structuredClone(base);spec.parts=[spec.parts[0]];spec.garage=null;spec.door.place=place;spec.porch={kind,depth_ft:6};
 const p=specPlan(spec);assert.ok(p.buildings[0].porches.length>0);openingChecks(p.buildings[0],kind+'/'+place);
 for(const porch of p.buildings[0].porches){const columns=porch.columns;for(let i=1;i<columns.length;i++)assert.ok(Math.hypot(...columns[i].at.map((v,k)=>v-columns[i-1].at[k]))<=10+.001);}
 plans.push(p);
}
// Sample the actual joined roof envelope, including the outside hip square.
{
 const R=await import(file('static/twin/twin_roof.js'));
 for(const depth_ft of [3,6,12]){
  const s=structuredClone(base);s.parts=[s.parts[0]];s.garage=null;s.dormers=null;s.chimney=null;s.porch={kind:'wrap',depth_ft};
  const b=specPlan(s).buildings[0],raw=b.roof.sections.filter(s=>s.porch),joined=R.mitredSections(R.joinedSections(raw));
  const [x0,y0]=s.parts[0].rect;
  const corner=b.porches.find(p=>p.polygon[0][0]===x0-depth_ft&&p.polygon[0][1]===y0-depth_ft);
  assert.ok(!corner.columns.some(c=>Math.hypot(c.at[0]-(x0-.5),c.at[1]-(y0-depth_ft+.5))<.01),'joined wrap drops inner corner post');
  for(let i=1;i<20;i++){const t=depth_ft*i/20;
   for(const [a,c] of [[[x0-.001,y0-t],[x0+.001,y0-t]],[[x0-t,y0-.001],[x0-t,y0+.001]]]){
    const ha=R.heightAt(joined,...a),hc=R.heightAt(joined,...c);assert.notEqual(ha,null);assert.notEqual(hc,null);assert.ok(Math.abs(ha-hc)<.2,'continuous wrap seam');}
  }
  for(let i=0;i<47;i++)for(let j=0;j<43;j++){
   const x=x0-depth_ft-.4+(s.width_ft+depth_ft+.8)*(i+.31)/47,y=y0-depth_ft-.4+(s.depth_ft/2+depth_ft+.8)*(j+.63)/43;
   const hs=joined.map(s=>R.sectionHeight(s,x,y)).filter(h=>h!==null);
   for(let a=0;a<hs.length;a++)for(let c=a+1;c<hs.length;c++)assert.ok(Math.abs(hs[a]-hs[c])>.05,'no duplicate porch roof skin');
  }
  plans.push(specPlan(s));
 }
 // A garage can suppress the front run; the corner still roofs the side run.
 const s=structuredClone(base);s.parts=[s.parts[0]];s.dormers=null;s.chimney=null;
 s.garage={part:null,doors:3,width_ft:8.5,style:'panel'};s.porch={kind:'wrap',depth_ft:6};
 const p=specPlan(s),b=p.buildings[0],raw=b.roof.sections.filter(s=>s.porch),joined=R.mitredSections(R.joinedSections(raw));
 assert.equal(b.porches.length,2);assert.equal(raw.length,2);openingChecks(b,'garage/wrap');
 const [x0,y0]=s.parts[0].rect;
 for(let i=1;i<20;i++){const x=x0-6*i/20,a=R.heightAt(joined,x,y0-.001),c=R.heightAt(joined,x,y0+.001);
  assert.notEqual(a,null);assert.notEqual(c,null);assert.ok(Math.abs(a-c)<.2,'garage/wrap corner remains covered');}
 plans.push(p);
 // A left garage leaves a front run that starts well away from the corner.
 const short=structuredClone(base);short.parts=[short.parts[0],{...structuredClone(short.parts[0]),role:'garage',side:'front-left',rect:[-26,-18,-6,0],storeys:1}];
 short.garage={part:1,doors:1,width_ft:10,style:'panel'};short.chimney=null;short.dormers=null;short.porch={kind:'wrap',depth_ft:6};
 const partial=specPlan(short),pb=partial.buildings[0],main=pb.roof.sections[0],front=pb.roof.sections.find(s=>s.porch&&s.id==='porch0-roof');
 assert.ok(front.rect[0]>main.rect[0]+.01,'partial front run keeps its start');
 assert.equal(pb.roof.sections.filter(s=>s.porch).length,3,'separate corner roof retained');
 const corner=pb.porches[1];assert.equal(corner.columns.length,2,'unjoined corner retains both posts');
 plans.push(partial);
}
const expanded=new Map(Array.from({length:20},(_,i)=>{const id='future_'+i;return [id,{...structuredClone(kits.get('ranch')),id}];}));
const dense=Array.from({length:60},(_,i)=>({...structuredClone(records[i%records.length]),id:'future-lot-'+i}));
for(const tier of ['high','low']){const types=houseTypes(dense,{kits:expanded,mix:defaultMix(expanded),tier,near:12}).types;assert.ok(types.length<=(tier==='high'?16:8));assert.equal(types.filter(t=>t.own).length,tier==='high'?12:0);}
// Exact rotated and mirrored L fitting, retaining the street-facing side.
const L=structuredClone(records[0]);L.id='L';L.front=0;L.outline=[[0,0],[40,0],[40,12],[16,12],[16,30],[0,30]];
const lt=houseTypes([L],{kits,mix,near:1}).types;
for(const mirror of [false,true])for(const angle of [0,.51,Math.PI/2]){
 const r=structuredClone(L);r.outline=L.outline.map(([x,y])=>{x*=mirror?-1:1;return [100+x*Math.cos(angle)-y*Math.sin(angle),-90+x*Math.sin(angle)+y*Math.cos(angle)];});
 const fit=fitHouse(r,lt);assert.ok(fit.error<1e-7);assert.equal(fit.mirror,mirror);
}
console.log('ok loader, ordering, distance, caps, palettes, null specs');
console.log('PLANS '+JSON.stringify(plans));
"""

if __name__ == '__main__':
    code, out = run_node(DRIVER, dict(root=ROOT.as_posix(), fixtures=fixtures()), timeout=600)
    for line in out.splitlines():
        if line.startswith('PLANS '):
            from services.twin_plan import normalize
            plans = json.loads(line[6:])
            for plan in plans:
                normalized, notes = normalize(plan)
                assert not notes, notes
                b, nb = plan['buildings'][0], normalized['buildings'][0]
                for key in ('walls', 'openings', 'levels', 'porches'):
                    assert len(b[key]) == len(nb[key]), key
                assert len(b['roof']['sections']) == len(nb['roof']['sections'])
            print(f'ok services.twin_plan.normalize: {len(plans)} plans, no dropped parts or notes')
        else:
            print(line)
    sys.exit(1 if code is None else code)
