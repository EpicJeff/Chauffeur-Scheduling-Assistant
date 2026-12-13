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
const {houseTypes,typePlan,fitHouse,palette}=await import(file('static/twin/neighbourhood/types.js'));
function massingFixtures(){
 const {records,profile}=input.fixtures.brick,base=structuredClone(houseTypes(records,profile,{tier:'high',seed:39}).types[0]);
 Object.assign(base.record,{outline:[[-26,-18],[26,-18],[26,18],[-26,18]],storeys:2,front:0,stoop:null,openings:[],sections:[{kind:'gable',rect:[-26,-18,26,18],ridge:'x',plate:18,pitch:8,overhang:1}]});
 const kinds=['side-gable-garage','cross-gable','ell','two-plus-wing','porch-front','plain'];
 const types=kinds.map(massing=>({...structuredClone(base),id:'forced:'+massing,outlineClass:'rectangle',massing,massingSeed:'forced:'+massing}));
 const half=structuredClone(types.find(t=>t.massing==='porch-front'));half.id='forced:half-porch';half.record.storeys=1.5;types.push(half);
 const low=structuredClone(types[0]);low.id='forced:low-plate-garage';low.record.plate_ft=7.5;types.push(low);
 for(const [w,d]of [[20,14],[24,16]]){
  const t=structuredClone(half);t.id=`shallow:${w}x${d}`;t.massingSeed='1';t.record.plate_ft=9;
  t.record.outline=[[-w/2,-d/2],[w/2,-d/2],[w/2,d/2],[-w/2,d/2]];types.push(t);
 }
 for(const kind of ['ell','two-plus-wing','cross-gable','side-gable-garage']){
  const t=structuredClone(types.find(t=>t.massing===kind));t.id='garage-record:'+kind;
  t.record.openings=[{kind:'garage',edge:0,at_ft:12,width_ft:kind==='cross-gable'?12:16,height_ft:7,sill_ft:0,storey:0}];types.push(t);
 }
 return {types,profile};
}
const ridgeHeight=s=>s.plate+(s.ridge==='x'?s.rect[3]-s.rect[1]:s.rect[2]-s.rect[0])*s.pitch/24;
function openingChecks(b,label){
 const doors=b.openings.filter(o=>o.kind==='door');assert.equal(doors.length,1,label+' exactly one entry door');
 const front=o=>{const w=b.walls.find(w=>w.id===o.wall);assert.equal(w.level,'L0');assert.ok(w.to[0]>w.from[0]&&Math.abs(w.to[1]-w.from[1])<1e-6,label+' front opening');return w;};
 front(doors[0]);
 for(const g of b.openings.filter(o=>o.kind==='garage')){
  const w=front(g),lo=w.from[0]+g.at-g.width/2,hi=lo+g.width;
  for(const p of b.porches){const xs=p.polygon.map(v=>v[0]),ys=p.polygon.map(v=>v[1]);
   assert.ok(Math.max(...xs)<=lo||Math.min(...xs)>=hi||Math.max(...ys)<w.from[1]-.5||Math.min(...ys)>w.from[1],label+' porch clear of garage');}
 }
 for(const w of b.walls){const os=b.openings.filter(o=>o.wall===w.id).sort((a,b)=>a.at-b.at),len=Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);
  for(const o of os)assert.ok(o.at-o.width/2>=-.01&&o.at+o.width/2<=len+.01,label+' opening fits wall');
  for(let i=1;i<os.length;i++){
   const a=os[i-1],c=os[i],gap=c.at-c.width/2-a.at-a.width/2;
   assert.ok(gap>=-.001,label+' openings do not overlap');
   if([a.kind,c.kind].includes('door')&&[a.kind,c.kind].includes('garage'))assert.ok(gap>=2-.001,label+' garage/door 2ft clearance');
  }
 }
}
"""

DRIVER = LOADER + r"""
const plans=[];
const massings=new Set();let eligible=0,plain=0;
function massingPlan(t,profile){
 const p=typePlan(t,profile),b=p.buildings[0],box=axis=>[Math.min(...t.record.outline.map(v=>v[axis])),Math.max(...t.record.outline.map(v=>v[axis]))];
 assert.deepEqual(p,typePlan(t,profile),'deterministic massing plan');
 assert.ok(['plain','side-gable-garage','cross-gable','ell','two-plus-wing','porch-front'].includes(t.massing));massings.add(t.massing);
 const [x0,x1]=box(0),[y0,y1]=box(1),w=x1-x0,d=y1-y0;
 if(t.outlineClass==='L'||w>=18&&d>=14){eligible++;if(t.massing==='plain')plain++;}
 const points=[...b.levels.flatMap(l=>l.outline),...b.walls.flatMap(w=>w.footprint),...b.porches.flatMap(p=>p.polygon),...b.roof.sections.flatMap(s=>[[s.rect[0],s.rect[1]],[s.rect[2],s.rect[3]]])];
 for(const [x,y]of points)assert.ok(x>=x0-.01&&x<=x1+.01&&y>=y0-.01&&y<=y1+.01,`${t.massing} inside record bounds: ${x},${y}`);
 if(t.massing==='side-gable-garage'){assert.ok(Math.max(w,d)>=44);assert.ok(b.openings.some(o=>o.kind==='garage'));assert.ok(b.roof.sections[1].plate<t.record.plate_ft);assert.ok(new Set(b.roof.sections.map(s=>s.plate)).size>1);}
 if(t.massing==='cross-gable'){assert.ok(w>=30&&d>=26);assert.ok(new Set(b.roof.sections.map(s=>s.ridge)).size>1);assert.ok(b.levels[0].outline.length>4);}
 if(t.massing==='ell'){assert.ok(t.outlineClass==='L'||w>=32&&d>=30);assert.ok(b.levels[0].outline.length>=6);}
 if(t.massing==='two-plus-wing'){assert.ok(Math.max(w,d)>=40&&t.record.storeys>=1.5);assert.equal(b.levels.length,2);assert.ok(new Set(b.roof.sections.map(s=>s.plate)).size>1);}
 if(t.massing==='porch-front'){assert.ok(b.porches.some(p=>p.columns.length>=2));if(t.record.storeys===1.5&&d>=26)assert.ok(b.roof.sections.some(s=>s.dormer_of));}
 if(t.massing!=='plain')for(const [i,s]of b.roof.sections.entries()){
  assert.equal(s.overhang,1);assert.ok(s.pitch>0&&s.pitch<=10);
  if(!s.dormer_of&&!(t.massing==='cross-gable'&&i===1)&&!(t.massing==='porch-front'&&i===1))assert.ok(s.pitch>=6);
 }
 return p;
}
for(const [style,{records,profile}]of Object.entries(input.fixtures))for(const tier of ['high','low']){
 const opts={tier,centre:[0,0],seed:39},a=houseTypes(records,profile,opts);
 assert.deepEqual(a,houseTypes(records,profile,opts));
 assert.deepEqual(a,houseTypes([...records].reverse(),profile,opts),'input order cannot change types');
 assert.ok(a.types.length<=(tier==='high'?16:8));
 const distance=h=>Math.hypot((Math.min(...h.outline.map(p=>p[0]))+Math.max(...h.outline.map(p=>p[0])))/2,(Math.min(...h.outline.map(p=>p[1]))+Math.max(...h.outline.map(p=>p[1])))/2);
 const nearest=[...records].sort((a,b)=>distance(a)-distance(b)||a.id.localeCompare(b.id)).slice(0,12);
 assert.equal(a.types.filter(t=>t.own).length,tier==='high'?12:0);
 if(tier==='high')for(const h of nearest){const t=a.types.find(t=>t.id===a.assign[h.id].type);assert.ok(t.own);assert.equal(t.record.id,h.id);assert.ok(a.assign[h.id].error<1e-7);}
 assert.ok(a.types.some(t=>t.outlineClass==='L'));
 for(const t of a.types){const p=massingPlan(t,profile);plans.push(p);assert.equal(p.buildings.length,1);assert.deepEqual(p.site,{});assert.ok(p.buildings[0].rooms.length===0);}
 for(const h of records){const f=a.assign[h.id];assert.ok(f.scale.every(s=>s>=.9&&s<=1.1));assert.match(f.palette.wall,/^#[0-9a-f]{6}$/);assert.deepEqual(palette(h,profile,39),palette(h,profile,39));}
 console.log('ok deterministic types, caps, own outlines and L',style,tier,a.types.length);
}
assert.ok(massings.size>=4,JSON.stringify([...massings]));assert.ok(plain/eligible<.3,`${plain}/${eligible} eligible plans plain`);
console.log('MASSING_TYPES '+JSON.stringify([...massings]));
for(const type of massingFixtures().types)plans.push(massingPlan(type,massingFixtures().profile));
const tiny=structuredClone(input.fixtures.plan.records[0]);tiny.outline=[[0,0],[14,0],[14,12],[0,12]];tiny.sections=[{...tiny.sections[0],rect:[0,0,14,12]}];tiny.openings=[];tiny.stoop=null;
assert.equal(houseTypes([tiny],input.fixtures.plan.profile,{tier:'low'}).types[0].massing,'plain');
const profile=input.fixtures.plan.profile,base=structuredClone(input.fixtures.plan.records[0]);
base.id='L';base.local={origin:[0,0],angle_deg:0};base.front=0;
base.outline=[[0,0],[40,0],[40,12],[16,12],[16,30],[0,30]];
const other=structuredClone(base);other.id='rectangle';other.outline=[[0,0],[40,0],[40,30],[0,30]];
const types=houseTypes([base,other],profile,{tier:'low',seed:1}).types;
for(const mirror of [false,true])for(const angle of [0,.51,Math.PI/2]){
 const h=structuredClone(base);h.id='copy';h.local.angle_deg=angle*180/Math.PI;h.local.origin=[100,-90];
 h.outline=base.outline.map(([x,y])=>{x*=mirror?-1:1;return [100+x*Math.cos(angle)-y*Math.sin(angle),-90+x*Math.sin(angle)+y*Math.cos(angle)];});
 // Reversing winding must not turn the street-facing side inward.
 const fit=fitHouse(h,types);assert.equal(fit.type,types.find(t=>t.outlineClass==='L').id);assert.ok(fit.error<1e-7,JSON.stringify(fit));assert.equal(fit.mirror,mirror);
 assert.ok(fit.scale.every(s=>s>=.9&&s<=1.1));
}
const dense=Array.from({length:70},(_,i)=>{const h=structuredClone(other);h.id='dense-'+i;h.local.origin=[i%10*20,Math.floor(i/10)*20];h.outline=h.outline.map(([x,y])=>[x+h.local.origin[0],y+h.local.origin[1]]);return h;});
const d=houseTypes(dense,profile,{tier:'low',seed:7});
for(let i=0;i<dense.length;i++)for(let j=0;j<i;j++)assert.notEqual(JSON.stringify([d.assign[dense[i].id].type,d.assign[dense[i].id].palette]),JSON.stringify([d.assign[dense[j].id].type,d.assign[dense[j].id].palette]));
assert.deepEqual(houseTypes([],profile,{tier:'high'}),{types:[],assign:{}});
const varied=dense.map((r,i)=>{const h=structuredClone(r);h.storeys=1+i%4;h.outline=h.outline.map(([x,y])=>[x*(1+i*.1),y]);h.sections[0].kind=['gable','hip','flat'][i%3];if(i%2)h.openings=[{kind:'garage',edge:0,at_ft:12,width_ft:9,height_ft:7,sill_ft:0,storey:0}];return h;});
for(const tier of ['high','low'])assert.ok(houseTypes(varied,profile,{tier,seed:23}).types.length<=(tier==='high'?16:8),'merge overfull signature clusters');
const oversized=structuredClone(other);oversized.outline=oversized.outline.map(([x,y])=>[x*2,y*2]);assert.deepEqual(fitHouse(oversized,types.filter(t=>t.outlineClass==='rectangle')).scale,[1.1,1.1]);
const garage=structuredClone(types.find(t=>t.outlineClass==='rectangle'));
garage.record.openings=[{kind:'garage',edge:0,at_ft:10,width_ft:9,height_ft:7,sill_ft:0,storey:0}];
plans.push(typePlan(garage,profile));
const regressions=[];
function regression(name,fn){try{fn();console.log('ok regression',name);}catch(e){regressions.push(name+': '+e.message);}}
const forced=massingFixtures();
regression('garage records and porch exclusion',()=>{
 openingChecks(plans.at(-1).buildings[0],'garage regression');
 for(const t of forced.types.filter(t=>t.id.startsWith('garage-record:'))){const b=typePlan(t,forced.profile).buildings[0];openingChecks(b,t.id);assert.ok(b.openings.some(o=>o.kind==='garage'),t.id+' garage retained when it fits');}
 for(let seed=0;seed<100;seed++){
  const h=structuredClone(other);h.openings=[{kind:'garage',edge:0,at_ft:12,width_ft:16,height_ft:7,sill_ft:0,storey:0}];
  const t=houseTypes([h],profile,{tier:'high',seed}).types[0];assert.notEqual(t.massing,'porch-front');openingChecks(typePlan(t,profile).buildings[0],`selected ${seed}`);
 }
 // A single ell front can share a wide wall, but must sacrifice the garage on a narrow one.
 for(const [w,garageExpected]of [[40,true],[16,false]]){
  const t=structuredClone(forced.types.find(t=>t.massing==='ell'));t.outlineClass='L';
  t.record.outline=[[0,0],[w,0],[w,12],[8,12],[8,30],[0,30]];
  t.record.openings=[{kind:'garage',width_ft:16}];const b=typePlan(t,profile).buildings[0];openingChecks(b,'L garage '+w);
  assert.equal(b.openings.some(o=>o.kind==='garage'),garageExpected);
 }
 const t=structuredClone(forced.types.find(t=>t.massing==='ell'));t.outlineClass='L';
 t.record.outline=[[0,0],[20,0],[20,12],[30,12],[30,30],[0,30]];t.record.openings=[{kind:'garage',width_ft:16}];
 const b=typePlan(t,profile).buildings[0];openingChecks(b,'alternate entry segment');
 assert.ok(b.openings.some(o=>o.kind==='garage'),'move entry to a short segment to keep garage on the long front');
});
regression('shallow dormer ridge clearance and depth',()=>{
 for(const t of forced.types.filter(t=>t.id.startsWith('shallow:'))){const b=typePlan(t,profile).buildings[0],main=b.roof.sections[0];
  for(const s of b.roof.sections.filter(s=>s.dormer_of)){
   assert.ok(ridgeHeight(s)<=ridgeHeight(main)-1+1e-6,t.id+' dormer below ridge');
   assert.ok(s.rect[3]<=(main.rect[1]+main.rect[3])/2+1e-6,t.id+' dormer stops at ridge');
  }
 }
});
regression('cross-gable ridge below main across sizes and seeds',()=>{
 for(let seed=0;seed<80;seed++)for(const [w,d]of [[30,26],[40,28],[52,36],[70,50]]){
  const t=structuredClone(forced.types.find(t=>t.massing==='cross-gable'));t.massingSeed=String(seed);t.record.outline=[[0,0],[w,0],[w,d],[0,d]];
  const [main,projection]=typePlan(t,profile).buildings[0].roof.sections;
  assert.ok(ridgeHeight(projection)<=ridgeHeight(main)-.5+1e-6,`cross-gable ${seed}/${w}x${d}`);
 }
});
regression('porch column spacing and seeded roof kinds',()=>{
 const kinds=new Set();for(let seed=0;seed<100;seed++){
  const t=structuredClone(forced.types.find(t=>t.massing==='porch-front'));t.massingSeed=String(seed);
  const b=typePlan(t,profile).buildings[0],p=b.porches[0],xs=p.columns.map(c=>c.at[0]).sort((a,b)=>a-b),lo=Math.min(...p.polygon.map(v=>v[0])),hi=Math.max(...p.polygon.map(v=>v[0]));
  assert.ok(xs[0]-lo<=1&&hi-xs.at(-1)<=1,'columns at both ends');for(let i=1;i<xs.length;i++)assert.ok(xs[i]-xs[i-1]<=10,'column spacing <=10ft');
  const roof=b.roof.sections[1];assert.ok(['shed','hip'].includes(roof.kind));kinds.add(roof.kind);
 }assert.deepEqual([...kinds].sort(),['hip','shed']);
});
regression('garage block spans 12 to 24ft',()=>{
 let max=0;for(let seed=0;seed<100;seed++){
  const t=structuredClone(forced.types[0]);t.massingSeed=String(seed);const s=typePlan(t,profile).buildings[0].roof.sections[1],width=s.rect[2]-s.rect[0];
  assert.ok(width>=12&&width<=24);max=Math.max(max,width);
 }assert.ok(max>23,'wide seeded garages use the permitted range');
});
regression('fractional top level preserves full wing below',()=>{
 for(const t of forced.types.filter(t=>t.massing!=='plain')){
  const h=structuredClone(t);h.record.storeys=2.5;const ls=typePlan(h,profile).buildings[0].levels;
  assert.ok(ls.slice(0,-1).every(l=>!l.half),'only top level is half');assert.equal(!!ls.at(-1).half,true);
 }
});
regression('stoop stays on front segment',()=>{
 for(let seed=0;seed<80;seed++){
  const t=structuredClone(forced.types.find(t=>t.massing==='cross-gable'));t.massingSeed=String(seed);t.record.outline=[[0,0],[30,0],[30,26],[0,26]];t.record.stoop={};
  const b=typePlan(t,profile).buildings[0],door=b.openings.find(o=>o.kind==='door'),wall=b.walls.find(w=>w.id===door.wall);
  const edge=b.walls.indexOf(wall),outline=b.levels[0].outline;
  for(const p of b.porches){assert.ok(Math.min(...p.polygon.map(v=>v[0]))>=outline[edge][0]-1e-6);assert.ok(Math.max(...p.polygon.map(v=>v[0]))<=outline[(edge+1)%outline.length][0]+1e-6);}
 }
});
console.log('REGRESSION_FAILURES '+JSON.stringify(regressions));assert.deepEqual(regressions,[]);
console.log('ok rotated/mirrored exact fitting, dense palette separation, empty input');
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
