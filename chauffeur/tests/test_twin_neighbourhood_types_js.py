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
assert.deepEqual(loaded.problems,[]);assert.equal(kits.size,4);
function kitFixtures(){return [...kits.values()].map(k=>{
 const record=structuredClone(input.fixtures.brick.records[0]);record.outline=[[-26,-18],[26,-18],[26,18],[-26,18]];record.front=0;
 return {id:'kit:'+k.id,key:k.id,own:true,record,spec:houseFromKit(k,{width_ft:52,depth_ft:36},'fixture')};
});}
const ridgeHeight=s=>{const span=s.ridge==='x'?s.rect[3]-s.rect[1]:s.rect[2]-s.rect[0];
 return s.plate+(s.kind==='flat'?0:s.gambrel?s.gambrel.break_ft+(span/2-s.gambrel.break_ft*12/s.gambrel.lower_pitch)*s.pitch/12:span*s.pitch/24);};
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
 [[-20,-10],[20,-10],[20,10],[-20,10]]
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
 for(const o of b.openings){
  const w=b.walls.find(w=>w.id===o.wall),len=Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);
  if(Math.abs(w.from[axis]-face)>.3||Math.abs(w.to[axis]-face)>.3)continue;
  const centre=w.from[along]+(w.to[along]-w.from[along])*o.at/len;
  assert.ok(centre+o.width/2<=box[along]-.5||centre-o.width/2>=box[along+2]+.5,label+' opening clear of chimney');
 }
 openingChecks(b,label);
}
for(const kit of kits.values()){
 assert.deepEqual(kitProblems(kit),[]);const keys=new Set();
 for(let i=0;i<50;i++){
  const spec=houseFromKit(kit,{width_ft:52,depth_ft:36},'lot'+i);assert.deepEqual(houseSpecProblems(spec),[]);
  for(const [shape,outline] of chimneyOutlines.entries())for(const ridge of ['along','across'])for(const place of ['end_wall','side_wall']){
   const forced=houseFromKit(kit,{width_ft:shape===3?40:52,depth_ft:shape===3?20:36},'lot'+i);
   forced.parts[0].roof.ridge=ridge;forced.chimney={place,material:'brick'};
   if(i%2)forced.door.place='side';
   const b=specPlan(forced,{outline}).buildings[0],main=b.roof.sections[0],c=b.chimneys[0],r=main.rect;
   const label=`${kit.id}/${i}/${shape}/${ridge}/${place}`;
   chimneyChecks(b,label);
   if(shape!==0&&shape!==3)continue; // L blocks may require the back-wall fallback.
   const box=[c.at[0]-c.size_ft[0]/2,c.at[1]-c.size_ft[1]/2,c.at[0]+c.size_ft[0]/2,c.at[1]+c.size_ft[1]/2];
   const overlap=[0,1].map(k=>Math.min(box[k+2],r[k+2])-Math.max(box[k],r[k]));
   assert.ok(overlap.some(n=>n<=.05),label+' chimney outside main block');
   const xFace=(place==='end_wall')===(main.ridge==='x'),axis=xFace?0:1,along=1-axis;
   assert.equal(c.size_ft[axis],2,label+' 2 ft deep');assert.equal(c.size_ft[along],4,label+' 4 ft along wall');
   assert.ok(Math.min(Math.abs(box[axis+2]-r[axis]),Math.abs(box[axis]-r[axis+2]))<=.1,label+' touches outer face');
   assert.ok(box[along]>=r[along]-.05&&box[along+2]<=r[along+2]+.05,label+' attached along wall span');
   if(place==='side_wall'){
    assert.ok(xFace||Math.abs(box[1]-r[3])<=.1,label+' avoids street facade');
    if(!xFace)assert.ok(Math.abs(c.at[0]-(r[0]+r[2])/2)>1,label+' off-centre back wall');
   }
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
 assert.ok(keys.size>=5);console.log('ok 50 seeds normalizer plans and 800 forced wall chimneys',kit.id,keys.size);
}
// Both gable ends blocked: use the off-centre back wall, or omit if it too is blocked.
for(const ridge of ['along','across'])for(const blockedBack of [false,true]){
 const s=houseFromKit(kits.get('ranch'),{width_ft:52,depth_ft:36},'blocked');
 const transform=r=>ridge==='along'?r:[r[1],r[0],r[3],r[2]];
 s.parts=[{...s.parts[0],rect:transform([-10,-8,10,8]),roof:{...s.parts[0].roof,ridge}}];
 for(const rect of [[-14,-8,-10,8],[10,-8,14,8],...(blockedBack?[ridge==='along'?[-10,8,10,14]:[-10,-14,10,-8]]:[])])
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

for(const kind of ['stoop','shed','full_width','wrap','portico'])for(const place of ['centre','side']){
 const spec=structuredClone(base);spec.parts=[spec.parts[0]];spec.garage=null;spec.door.place=place;spec.porch={kind,depth_ft:6};
 const p=specPlan(spec);assert.ok(p.buildings[0].porches.length>0);openingChecks(p.buildings[0],kind+'/'+place);
 for(const porch of p.buildings[0].porches){const columns=porch.columns;for(let i=1;i<columns.length;i++)assert.ok(Math.hypot(...columns[i].at.map((v,k)=>v-columns[i-1].at[k]))<=10+.001);}
 plans.push(p);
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
    code, out = run_node(DRIVER, dict(root=ROOT.as_posix(), fixtures=fixtures()))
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
