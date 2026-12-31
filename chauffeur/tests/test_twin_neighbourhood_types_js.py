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
},load(url,ctx,next){
 const loaded=url.startsWith('file:')&&url.endsWith('.js')?{...next(url,{...ctx,format:'module'}),format:'module'}:next(url,ctx);
 // Observe cluster membership at type construction without production telemetry.
 if(url.endsWith('/neighbourhood/types.js')){
  const source=String(loaded.source),marker='const make=(group,own)=>{';assert.ok(source.includes(marker));
  return {...loaded,source:source.replace(marker,marker+'globalThis.observeTypeRows?.(group,own);')};
 }
 return loaded;
}});
const {houseTypes,typePlan,specPlan,fitHouse,palette}=await import(file('static/twin/neighbourhood/types.js'));
const {isDormerOf}=await import(file('static/twin/twin_roof.js'));
const {houseFromKit,kitProblems,houseSpecProblems,upgradeKit}=await import(file('static/twin/neighbourhood/kit.js'));
const {loadKits,defaultMix}=await import(file('static/twin/neighbourhood/kits.js'));
const {materialRef,KIT_MATERIALS,UNTINTED_MATERIALS}=await import(file('static/twin/neighbourhood/types.js'));
const {finishTint}=await import(file('static/twin/neighbourhood/houses.js'));
const manifest=JSON.parse(readFileSync(input.root+'/twin_library/manifest.json','utf8'));
assert.deepEqual([...UNTINTED_MATERIALS].sort(),Object.keys(manifest).filter(id=>manifest[id].tintable===false).sort());
for(const [key,id]of Object.entries(KIT_MATERIALS)){
 assert.ok(manifest[id],key+' maps to a retained manifest entry');
 const ref=materialRef(key,'#335577');assert.equal(ref.id,id);
 assert.equal(ref.color,manifest[id].tintable===false?'#ffffff':'#335577');
 if(manifest[id].tintable===false)for(let seed=0;seed<25;seed++){
  const a=finishTint('#ff0000','#ffffff',id,'house'+seed),b=finishTint('#00ff00','#999999',id,'house'+seed);
  assert.deepEqual(a,b);assert.equal(a[0],a[1]);assert.equal(a[1],a[2]);assert.ok(a.every(v=>v>=.94&&v<=1.06));
 }
}
const loaded=await loadKits(async url=>url.pathname.endsWith('/api/house/twin/street-houses')?{copies:[]}:JSON.parse(readFileSync(url,'utf8'))),kits=loaded.kits,mix=defaultMix(kits);
assert.deepEqual(loaded.problems,[]);assert.equal(kits.size,26);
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

 for(const g of b.openings.filter(o=>o.kind==='garage')){
  const w=b.walls.find(w=>w.id===g.wall),len=Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]),u=w.to.map((n,k)=>(n-w.from[k])/len);
  const ends=[-1,1].map(sign=>w.from.map((n,k)=>n+u[k]*(g.at+sign*g.width/2)));
  const aperture=[Math.min(...ends.map(v=>v[0]))-Math.abs(u[1])*.5,Math.min(...ends.map(v=>v[1]))-Math.abs(u[0])*.5,
   Math.max(...ends.map(v=>v[0]))+Math.abs(u[1])*.5,Math.max(...ends.map(v=>v[1]))+Math.abs(u[0])*.5];
  for(const p of b.porches){const xs=p.polygon.map(v=>v[0]),ys=p.polygon.map(v=>v[1]);
   assert.ok(Math.max(...xs)<=aperture[0]||Math.min(...xs)>=aperture[2]||Math.max(...ys)<=aperture[1]||Math.min(...ys)>=aperture[3],label+' porch clear of garage');}
 }

}
"""

DRIVER = LOADER + r"""

const regressionErrors=[];
function regression(name,fn){try{fn();console.log('ok regression',name);}catch(e){regressionErrors.push(name);console.log('FAIL regression',name,e.stack);}}
const T=await import(file('static/twin/neighbourhood/templates.js'));
const K=await import(file('static/twin/neighbourhood/kit.js'));
const templateA=JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/suburban_1990s_a.json'));
const suburban=kits.get('suburban_1990s'),templateMap=new Map([[suburban.id,[templateA]]]);
const templateOptions={kits,mix:[{kit:suburban.id,weight:1}],templates:templateMap,seed:39,near:0};
const templateLot=(id,p=T.templateFootprint(templateA))=>({...structuredClone(input.fixtures.plan.records[0]),id,outline:structuredClone(p),front:0});

const {createHash:parityHash}=await import('node:crypto');
regression('a plan fixed both ways can be selected, built and shrunk',()=>{
 const template=structuredClone(templateA);template.fixed_axes=['x','y'];template.elastic={x:[],y:[]};delete template.stretch;delete template.max_stretch;
 const options={kits,templates:new Map([[suburban.id,[template]]]),mix:[{kit:suburban.id,weight:1}],seed:39};
 for(const scale of [1,.85]){
  const lot=templateLot('fixed-both',T.templateFootprint(template).map(p=>p.map(v=>v*scale)));
  const selected=houseTypes([lot],options),type=selected.types[0];
  assert.equal(type.spec.template,template.id);assert.deepEqual(type.spec.delta,[0,0]);
  assert.equal(typePlan(type).buildings[0].walls.length,template.plan.buildings[0].walls.length);
  if(scale<1)assert.ok(selected.assign[lot.id].scale.some(v=>v<1));
 }
});
regression('own style is byte-identical to HEAD',()=>{
 const r=templateLot('own-parity');
 const result=houseTypes([r],{kits,templates:templateMap,mix:[{kit:suburban.id,weight:1}],seed:39});
 assert.equal(parityHash('sha256').update(JSON.stringify(result)).digest('hex'),'42b83fe1c3b1fd251c1ce04df300e85d93ba8edc52fcc9e7e3cb9eafc02adeb3');
});
regression('borrow mix then any, deterministically, without template eviction',()=>{
 const empty={...structuredClone(suburban),id:'empty',templates:[]},ks=new Map(kits);ks.set(empty.id,empty);
 const lots=Array.from({length:120},(_,i)=>templateLot('borrow-'+i));
 const options={...templateOptions,kits:ks,mix:[{kit:'empty',weight:1}],near:12};
 const result=houseTypes(lots,options);
 assert.equal(Object.keys(result.assign).length,120);assert.equal(result.template_lots,120);
 assert.ok(result.types.every(t=>t.spec.kit===suburban.id&&t.spec.template===templateA.id));
 assert.deepEqual(result,houseTypes([...lots].reverse(),options));
 const mixed=houseTypes(lots,{...options,mix:[{kit:'empty',weight:.999999},{kit:suburban.id,weight:.000001}]});
 assert.equal(mixed.template_lots,120);
});
regression('120 distinct template types are retained, 40 volume styles cap at 16',()=>{
 const ks=new Map(),ts=new Map(),mix=[],lots=[];
 for(let i=0;i<120;i++){const id='style-'+i,t={...structuredClone(templateA),id:'plan-'+i};ks.set(id,{...structuredClone(suburban),id});ts.set(id,[t]);mix.push({kit:id,weight:1});}
 for(const [index,{kit}]of mix.entries()){
  let id;for(let attempt=0;;attempt++){id=`many-${index}-${attempt}`;if(K.kitForLot(mix,`39|${id}`)===kit)break;}
  lots.push(templateLot(id));
 }
 const options={kits:ks,templates:ts,mix,seed:39,near:0},result=houseTypes(lots,options);
 assert.equal(result.types.length,120);assert.equal(result.template_lots,120);assert.equal(Object.keys(result.assign).length,120);
 assert.deepEqual(result,houseTypes([...lots].reverse(),options));
 const volumeMix=mix.slice(0,40),volumes=lots.slice(0,40).map(r=>({...r,outline:[[-26,-18],[26,-18],[26,18],[-26,18]]}));
 const volume=houseTypes(volumes,{kits:ks,mix:volumeMix,seed:39,near:0});
 assert.equal(Object.keys(volume.assign).length,40);assert.ok(volume.types.length<=16);assert.ok(volume.types.every(t=>!t.spec.template));
});
regression('shrink accepts .8 and rejects below; ordinary fit wins',()=>{
 const size=[templateA.frontage_ft,templateA.depth_ft],minimum=size.map((v,i)=>v*(1-T.axisLimit(templateA,i?'y':'x'))*.9);
 const rect=(sx,sy)=>[[-sx/2,-sy/2],[sx/2,-sy/2],[sx/2,sy/2],[-sx/2,sy/2]];
 const pick=T.pickShrunkTemplate([templateA],rect(minimum[0]*.8,minimum[1]),'');
 assert.ok(pick);assert.ok(Math.abs(pick.scale[0]-.8)<1e-9);assert.equal(pick.scale[1],1);
 assert.equal(T.pickShrunkTemplate([templateA],rect(minimum[0]*.799,minimum[1]),''),null);
 const lots=[templateLot('shrunk',rect(minimum[0]*.8,minimum[1]))];
 const selected=houseTypes(lots,templateOptions),fit=selected.assign.shrunk;
 assert.ok(Math.abs(fit.scale[0]-.8)<1e-9);assert.equal(fit.scale[1],1);
 assert.equal(houseTypes([templateLot('normal')],templateOptions).assign.normal.scale[0],1);
});

const ranchTemplate=JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/raised_ranch_b.json'));
const ranchOptions={kits,mix:[{kit:'raised_ranch',weight:1}],templates:new Map([['raised_ranch',[ranchTemplate]]]),seed:39};
const ranchFoot=T.templateFootprint(ranchTemplate);
function garageDoor(type){
 const b=typePlan(type).buildings[0],doors=b.openings.filter(o=>o.kind==='garage');
 assert.ok(doors.length,'fixture draws a garage');
 return doors.reduce((centre,o)=>{
  const w=b.walls.find(w=>w.id===o.wall),dx=w.to[0]-w.from[0],dy=w.to[1]-w.from[1],length=Math.hypot(dx,dy);
  return [centre[0]+(w.from[0]+o.at*dx/length)/doors.length,centre[1]+(w.from[1]+o.at*dy/length)/doors.length];
 },[0,0]);
}
function worldDoor(type,fit){
 const [x,y]=garageDoor(type),c=Math.cos(fit.rotation),s=Math.sin(fit.rotation);
 const lx=x*fit.scale[0]*(fit.mirror?-1:1),ly=y*fit.scale[1];
 return [fit.position[0]+c*lx-s*ly,fit.position[1]+s*lx+c*ly];
}
for(const angle of [0,.51,Math.PI/2])for(const clockwise of [false,true])for(const sign of [1,-1]){
 regression('raised ranch '+angle+' clockwise='+clockwise+' downhill='+sign,()=>{
  const c=Math.cos(angle),s=Math.sin(angle),origin=[85,-110];
  const foot=T.stretchPoints(ranchFoot,ranchTemplate,[0,2]);
  if(clockwise)foot.reverse().push(foot.shift(),foot.shift());
  const lot=templateLot('slope',foot.map(([x,y])=>[origin[0]+c*x-s*y,origin[1]+s*x+c*y]));
  const localX=(x,y)=>c*(x-origin[0])+s*(y-origin[1]),samples=[];
  const {types,assign,sampledPoints}=houseTypes([lot],{...ranchOptions,height:(x,y)=>{samples.push([x,y]);return -sign*localX(x,y);}});
  assert.equal(types[0].spec.template,ranchTemplate.id);
  const door=worldDoor(types[0],assign[lot.id]);
  assert.ok(sign*localX(...door)>10,'garage door world position is on the downhill end');
  assert.equal(samples.length,2);
  assert.deepEqual(sampledPoints,samples);
  assert.ok(samples.some(p=>Math.hypot(p[0]-door[0],p[1]-door[1])<1e-6),'sample reaches the stretched door');
 });
}
regression('clear asymmetric outline takes precedence over ground',()=>{
 const lot=templateLot('clear-L',T.templateFootprint(templateA));
 const base=houseTypes([lot],templateOptions);
 assert.equal(base.types[0].spec.template,templateA.id);
 assert.ok(Math.abs(garageDoor(base.types[0])[0])>2);
 for(const sign of [-1,1]){
  const {sampledPoints,...result}=houseTypes([lot],{...templateOptions,height:x=>sign*x});
  assert.deepEqual(result,base);assert.deepEqual(sampledPoints,[]);
 }
});
regression('colonial fits a trace and preserves procedural fallback',()=>{
 const kit='colonial',id='colonial_c';
 const template=JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/'+id+'.json'));
 assert.deepEqual(kits.get(kit).templates,[id]);
 const options={kits,mix:[{kit,weight:1}],templates:new Map([[kit,[template]]]),seed:39};
 const fitting=templateLot(id,template.fit_outline??T.templateFootprint(template));
 assert.equal(houseTypes([fitting],options).types[0].spec.template,id);
 const rectangle=templateLot('colonial-rectangle',[[-15,-12],[15,-12],[15,12],[-15,12]]);
 const fallback=houseTypes([rectangle],options);
 assert.equal(fallback.types[0].spec.template,undefined);
 assert.deepEqual(fallback,houseTypes([rectangle],{...options,templates:new Map()}));
});
regression('ranch fits the deep ell and falls back for a short ell',()=>{
 const kit='ranch',id='ranch_b';
 const template=JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/'+id+'.json'));
 assert.deepEqual(kits.get(kit).templates,[id]);
 const options={kits,mix:[{kit,weight:1}],templates:new Map([[kit,[template]]]),seed:39};
 const fitting=templateLot(id,template.fit_outline);
 assert.equal(houseTypes([fitting],options).types[0].spec.template,id);
 const short=templateLot('ranch-short-ell',template.fit_outline.map(([x,y])=>[x,Math.min(y,10)]));
 assert.equal(T.outlineClass(short.outline),'L');
 const fallback=houseTypes([short],options);
 assert.equal(fallback.types[0].spec.template,undefined);
 assert.deepEqual(fallback,houseTypes([short],{...options,templates:new Map()}));
});
regression('shingle cottage keeps its shake roof and falls back for a rectangle',()=>{
 const kit='shingle_cottage',id='shingle_cottage_b';
 const template=JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/'+id+'.json'));
 assert.deepEqual(kits.get(kit).templates,[id]);
 const options={kits,mix:[{kit,weight:1}],templates:new Map([[kit,[template]]]),seed:39};
 const fitting=templateLot(id,template.fit_outline);
 const fitted=houseTypes([fitting],options).types[0];
 assert.equal(fitted.spec.template,id);
 assert.equal(typePlan(fitted).buildings[0].materials.roof.id,'cedar_shake_roof');
 const rectangle=templateLot('cottage-rectangle',[[-15,-12],[15,-12],[15,12],[-15,12]]);
 const fallback=houseTypes([rectangle],options);
 assert.equal(fallback.types[0].spec.template,undefined);
 assert.deepEqual(fallback,houseTypes([rectangle],{...options,templates:new Map()}));
});
regression('street slabs without other accents receive stable per-lot variation',()=>{
 for(const id of ['neo_traditional_a','neo_traditional_c']){
  const kit='neo_traditional',template=JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/'+id+'.json'));
  assert.ok(template.street_slab);assert.equal(template.accent_finishes,undefined);
  const options={kits,mix:[{kit,weight:1}],templates:new Map([[kit,[template]]]),seed:39};
  const selected=houseTypes([templateLot(id,T.templateFootprint(template))],options).types[0];
  assert.equal(selected.spec.template,id);
  assert.deepEqual(selected.accentJitter,kits.get(kit).palette.jitter);
 }
});
for(const kit of ['foursquare','farmhouse'])regression(kit+' fitting lot picks its installed photo trace',()=>{
 const id=kit+'_a',template=JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/'+id+'.json'));
 const options={kits,mix:[{kit,weight:1}],templates:new Map([[kit,[template]]]),seed:39};
 assert.deepEqual(kits.get(kit).templates,[id]);
 assert.equal(houseTypes([templateLot(id,T.templateFootprint(template))],options).types[0].spec.template,id);
});
regression('Tudor outline picks the installed trace',()=>{
 const kit='tudor_revival',id='tudor_revival_a';
 const template=JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/'+id+'.json'));
 const options={kits,mix:[{kit,weight:1}],templates:new Map([[kit,[template]]]),seed:39};
 assert.deepEqual(kits.get(kit).templates,[id]);
 assert.equal(houseTypes([templateLot(id,T.templateFootprint(template))],options).types[0].spec.template,id);
});
regression('Bungalow outline picks the measured porch and dormer',()=>{
 const kit='bungalow',id='bungalow_a',template=JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/'+id+'.json'));
 const options={kits,mix:[{kit,weight:1}],templates:new Map([[kit,[template]]]),seed:39};
 assert.deepEqual(kits.get(kit).templates,[id]);
 const type=houseTypes([templateLot(id,T.templateFootprint(template))],options).types[0];
 assert.equal(type.spec.template,id);
 assert.equal(typePlan(type).buildings[0].porches[0].columns.length,2);
});
regression('Cape Cod outline picks the measured roof instead of the procedural kit',()=>{
 const kit='cape_cod',id='cape_cod_a';
 const template=JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/'+id+'.json'));
 assert.deepEqual(kits.get(kit).templates,[id]);
 const options={kits,mix:[{kit,weight:1}],templates:new Map([[kit,[template]]]),seed:39};
 const fitting=templateLot(id,T.templateFootprint(template));
 const fitted=houseTypes([fitting],options).types[0];
 assert.equal(fitted.spec.template,id);
 assert.equal(typePlan(fitted).buildings[0].materials.door.color,'#38929f');
 const small=templateLot('small-cape',[[-9,-15],[9,-15],[9,15],[-9,15]]);
 assert.deepEqual(houseTypes([small],options),houseTypes([small],{...options,templates:new Map()}));
});

for(const [kit,id] of [['modern_prairie','modern_prairie_a'],['prairie','prairie_a'],['saltbox','saltbox_a']])regression(id+' fitting lot selects its photo trace',()=>{
 const template=JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/'+id+'.json'));
 assert.deepEqual(kits.get(kit).templates,[id]);
 const options={kits,mix:[{kit,weight:1}],templates:new Map([[kit,[template]]]),seed:39};
 for(const f of [-1,0,1]){
  const delta=['x','y'].map((axis,i)=>f*T.axisLimit(template,axis)*[template.frontage_ft,template.depth_ft][i]);
  const lot=templateLot(id,T.stretchPoints(T.templateFootprint(template),template,delta));
  assert.equal(houseTypes([lot],options).types[0].spec.template,id,id+' fit '+f);
 }
});

for(const id of ['transitional_a','transitional_d'])regression(id+' fitting lot selects its photo trace',()=>{
 const kit='transitional',templates=kits.get(kit).templates.map(name=>JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/'+name+'.json')));
 assert.deepEqual(kits.get(kit).templates,['transitional_a','transitional_d']);
 const template=templates.find(t=>t.id===id),options={kits,mix:[{kit,weight:1}],templates:new Map([[kit,templates]]),seed:39};
 for(const f of [-1,0,1]){
  const delta=[0,f*T.axisLimit(template,'y')*template.depth_ft];
  const fitting=templateLot(id,T.stretchPoints(T.templateFootprint(template),template,delta));
  const type=houseTypes([fitting],options).types[0];assert.equal(type.spec.template,id,id+' fit '+f);
 }
 const small=templateLot('too-small-'+id,[[-8,-10],[8,-10],[8,10],[-8,10]]);
 assert.deepEqual(houseTypes([small],options),houseTypes([small],{...options,templates:new Map()}));
});

regression('Dutch Colonial outline picks the traced gambrel and wing',()=>{
 const kit='dutch_colonial',id='dutch_colonial_a';
 const template=JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/'+id+'.json'));
 assert.deepEqual(kits.get(kit).templates,[id]);
 const options={kits,mix:[{kit,weight:1}],templates:new Map([[kit,[template]]]),seed:39};
 const fitting=templateLot(id,T.templateFootprint(template));
 const fitted=houseTypes([fitting],options).types[0];
 assert.equal(fitted.spec.template,id);
 const [body]=typePlan(fitted).buildings;
 assert.equal(body.roof.sections.find(s=>s.id==='main-gambrel').gambrel.lower_pitch,30);
 assert.equal(template.plan.buildings[0].materials.siding.color,'#7086a0','photo swatch');
 assert.equal(body.materials.siding.color,fitted.spec.colours.wall,'lot palette');
 assert.equal(body.materials.siding.accent,undefined);
 assert.ok(body.levels.every(level=>!level.materials?.siding));
 assert.equal(body.roof.sections.find(s=>s.id==='main-gambrel').materials?.siding,undefined);
 const small=templateLot('small-dutch',[[-14,-9],[14,-9],[14,9],[-14,9]]);
 assert.deepEqual(houseTypes([small],options),houseTypes([small],{...options,templates:new Map()}));
});
regression('downhill fit limits overhang and still flips a raised ranch',()=>{
 const mid=JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/mid_century_a.json'));
 const midOptions={kits,mix:[{kit:'mid_century',weight:1}],templates:new Map([['mid_century',[mid]]]),seed:39};
 for(const [template,options,foot,flips] of [
  [mid,midOptions,T.templateFootprint(mid).map(([x,y])=>[1.6*x,1.1*y]),false],
  [ranchTemplate,ranchOptions,ranchFoot,true],
  [ranchTemplate,ranchOptions,T.stretchPoints(ranchFoot,ranchTemplate,[0,2]),true],
 ]){
  const lot=templateLot(template.id,foot),base=houseTypes([lot],options),fit=base.assign[lot.id];
  const x=worldDoor(base.types[0],fit)[0]-fit.position[0];
  const actual=houseTypes([lot],{...options,height:xPos=>Math.sign(x)*.2*xPos}).assign[lot.id];
  if(flips)assert.equal(actual.mirror,!fit.mirror,template.id);
  else assert.deepEqual(actual,fit,template.id);
 }
});
regression('unusable slope or no height preserves the original fit',()=>{
 const lot=templateLot('fallback-slope',ranchFoot),base=houseTypes([lot],ranchOptions),x=garageDoor(base.types[0])[0];
 for(const height of [undefined,null,()=>0,xPos=>xPos*.5/(2*x),xPos=>xPos<0?NaN:xPos]){
  const {sampledPoints,...result}=houseTypes([lot],{...ranchOptions,height});
  assert.deepEqual(result,base);assert.equal(sampledPoints?.length,height?2:undefined);
 }
 for(const centred of [false,true]){
  const t=structuredClone(ranchTemplate),b=t.plan.buildings[0],g=b.openings.find(o=>o.kind==='garage'),w=b.walls.find(w=>w.id===g.wall);
  b.openings=b.openings.filter(o=>o.kind!=='garage');
  if(centred){g.at=1-w.from[0];b.openings.push(g);}
  const opts={...ranchOptions,templates:new Map([['raised_ranch',[t]]])};
  assert.deepEqual(houseTypes([lot],{...opts,height:()=>assert.fail('ineligible garage sampled')}),{...houseTypes([lot],opts),sampledPoints:[]});
 }
});
const THREE=await import('three');
const {createTypeBatches}=await import(file('static/twin/neighbourhood/batch.js'));
regression('opposite slopes share a type and batch outward garage faces',()=>{
 const lots=[templateLot('plain',ranchFoot),templateLot('opposite',ranchFoot.map(([x,y])=>[x+80,y]))];
 const height=x=>x<40?-x:x-80,opts={...ranchOptions,near:0,height};
 const result=houseTypes(lots,opts),{types,assign}=result;
 assert.deepEqual(result,houseTypes([...lots].reverse(),opts));
 assert.equal(types.length,1);assert.equal(types[0].own,false);
 assert.ok(worldDoor(types[0],assign.plain)[0]>10);
 assert.ok(worldDoor(types[0],assign.opposite)[0]<70);
 const [x,y]=garageDoor(types[0]),material=new THREE.MeshBasicMaterial({side:THREE.FrontSide});
 const door=new THREE.BoxGeometry(8*.3048,7*.3048,.1).translate(x*.3048,3.5*.3048,-y*.3048);
 const batch=createTypeBatches({assign,records:lots,height,materialFor:()=>({material,colour:'#ffffff'})});
 try{
  batch.add(types[0],{source:{door},slots:{door:{slot:'garage',id:'door'}},dispose(){door.dispose();}});
  assert.equal(batch.meshes.length,1);
  const [mesh]=batch.meshes;
  assert.equal(mesh.instanceCount,2);
  assert.equal(mesh.userData.geometryCount,2);
  mesh.updateMatrixWorld(true);
  for(const lot of lots){
   const [wx,wy]=worldDoor(types[0],assign[lot.id]),instance=mesh.userData.instances.find(i=>i.house===lot.id);
   const matrix=new THREE.Matrix4();mesh.getMatrixAt(instance.id,matrix);
   const ray=new THREE.Raycaster(new THREE.Vector3(wx,matrix.elements[13]+3.5,-wy+10),new THREE.Vector3(0,0,-1));
   assert.ok(ray.intersectObject(mesh).some(hit=>hit.batchId===instance.id),'front garage face is outward');
  }
 }finally{batch.dispose();material.dispose();}
});
regression('kit garage volume follows the downhill end',()=>{
 const opts={kits,mix:[{kit:'suburban_garage',weight:1}],seed:39};
 const lot=templateLot('volume',[[-34,-20],[34,-20],[34,20],[-34,20]]);
 for(const sign of [1,-1]){
  const {types,assign}=houseTypes([lot],{...opts,height:x=>-sign*x});
  assert.equal(types[0].spec.template,undefined);
  assert.ok(types[0].spec.garage,'fixture includes a garage part');
  assert.ok(sign*worldDoor(types[0],assign[lot.id])[0]>2,'volume garage is downhill');
 }
});
regression('template selection, stretched plan, optional records and material ids',()=>{
 const t=structuredClone(templateA),b=t.plan.buildings[0];
 // Synthetic options exercise top-level and nested roof records, even though the
 // five authored houses currently keep all their evidenced details.
 (b.chimneys??=[]).push({id:'optional-chimney',at:[-30,0],size_ft:[2,2],top_ft:2.5});
 t.optional=[{id:'remove',chance:0,records:[b.walls[0].id,...b.openings.filter(o=>o.wall===b.walls[0].id).map(o=>o.id),b.porches[0].id,b.roof.sections.at(-1).id,'optional-chimney']},
  {id:'keep',chance:1,records:[b.openings[1].id]}];
 b.materials.trim.id='brick_red';
 const sourcePlan=structuredClone(t.plan);
 const p=T.stretchPoints(T.templateFootprint(t),(t.elastic??t.stretch),[2,-2]);
 const result=houseTypes([templateLot('template',p)],{...templateOptions,templates:new Map([[suburban.id,[t]]])});
 const type=result.types[0];assert.equal(type.spec.template,t.id);assert.deepEqual(type.spec.delta,[2,-2]);assert.deepEqual(type.spec.optional,['keep']);
 assert.deepEqual(type.record.outline,p);assert.equal(type.key.includes('buildings'),false,'template reference stays out of key JSON');
 const expected=T.stretchPlan(t.plan,(t.elastic??t.stretch),[2,-2]),eb=expected.buildings[0],remove=new Set(t.optional[0].records);
 for(const key of ['walls','openings','porches','chimneys'])eb[key]=eb[key].filter(r=>!remove.has(r.id));eb.roof.sections=eb.roof.sections.filter(r=>!remove.has(r.id));
 for(const [role,c]of Object.entries({siding:'wall',trim:'trim',door:'door',roof:'roof'}))eb.materials[role].color=UNTINTED_MATERIALS.includes(eb.materials[role].id)?'#ffffff':type.spec.colours[c];
 eb.materials.shutter.accent=true;
 expected.neighbourhoodType={id:type.id,own:false};eb.id=type.id;
 assert.deepEqual(typePlan(type),expected);assert.deepEqual(t.plan,sourcePlan,'source plan never mutated');
 assert.equal(Object.hasOwn(typePlan(type).neighbourhoodType,'volume'),false,'traced templates do not use volume geometry');
 assert.equal(result.template_lots,1);assert.equal(result.fallback_lots,0);
});
regression('neo traditional kit picks each attributed plan and clamps fixed widths',()=>{
 const kit=kits.get('neo_traditional');assert.deepEqual(kit.templates,['neo_traditional_a','neo_traditional_b','neo_traditional_c','neo_traditional_d']);
 const templates=kit.templates.map(id=>JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/'+id+'.json')));
 for(const t of templates){
 const lot=templateLot('neo',t.fit_outline??T.templateFootprint(t));
 const result=houseTypes([lot],{kits,mix:[{kit:kit.id,weight:1}],templates:new Map([[kit.id,templates]]),seed:39,near:1});
 const selected=result.types[0];assert.equal(selected.spec.template,t.id);
 if(t.id==='neo_traditional_d')assert.deepEqual(selected.spec.delta,[0,0]);
 else assert.ok(selected.spec.delta.every(v=>Math.abs(v)<1e-9),'authored dimensions, within coordinate rounding');
 assert.equal(result.template_lots,1);assert.equal(result.fallback_lots,0);
 const actual=T.templateFootprint({...t,plan:typePlan(selected)}),expected=T.templateFootprint(t);
 if(t.id==='neo_traditional_d')assert.deepEqual(actual,expected);
 else {assert.equal(actual.length,expected.length);for(const [i,p]of actual.entries())for(const k of [0,1])assert.ok(Math.abs(p[k]-expected[i][k])<1e-9);}
 if(!t.fixed_axes?.includes('x'))continue;
 const wider={...lot,id:'neo-wide',outline:lot.outline.map(([x,y])=>[x*1.05,y])};
 const clamped=houseTypes([wider],{kits,mix:[{kit:kit.id,weight:1}],templates:new Map([[kit.id,[t]]]),seed:39,near:1}).types[0];
 assert.equal(clamped.spec.template,t.id);assert.equal(clamped.spec.delta[0],0);assert.doesNotThrow(()=>typePlan(clamped));
 }
});
regression('suburban garage kit picks the best matching traced plan',()=>{
 const kit=kits.get('suburban_garage');
 assert.deepEqual(kit.templates,['suburban_garage_a','suburban_garage_b','suburban_garage_c']);
 const templates=kit.templates.map(id=>JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/'+id+'.json')));
 for(const t of templates){
  const lot=templateLot(t.id,t.fit_outline??T.templateFootprint(t));
  const result=houseTypes([lot],{kits,mix:[{kit:kit.id,weight:1}],templates:new Map([[kit.id,templates]]),seed:39,near:1});
  const selected=result.types[0];
  assert.equal(selected.spec.template,t.id);
  assert.equal(selected.spec.delta[0],0);
  assert.equal(result.template_lots,1);
  assert.equal(result.fallback_lots,0);
 }
});
regression('craftsman lots pick their best matching attributed templates',()=>{
 const kit=kits.get('craftsman');
 assert.deepEqual(kit.templates,['craftsman_a','craftsman_b','craftsman_c','craftsman_d']);
 const templates=kit.templates.map(id=>JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/'+id+'.json')));
 for(const t of templates){
  const lot=templateLot(t.id,t.fit_outline??T.templateFootprint(t));
  const result=houseTypes([lot],{kits,mix:[{kit:kit.id,weight:1}],templates:new Map([[kit.id,templates]]),seed:39,near:1});
  assert.equal(result.types[0].spec.template,t.id);
  assert.equal(result.template_lots,1);
  assert.equal(result.fallback_lots,0);
 }
});
regression('contemporary farmhouse lots pick their best matching attributed templates',()=>{
 const kit=kits.get('contemporary_farmhouse');
 assert.deepEqual(kit.templates,['contemporary_farmhouse_a','contemporary_farmhouse_b','contemporary_farmhouse_c']);
 const templates=kit.templates.map(id=>JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/'+id+'.json')));
 for(const t of templates){
  const lot=templateLot(t.id,t.fit_outline??T.templateFootprint(t));
  const result=houseTypes([lot],{kits,mix:[{kit:kit.id,weight:1}],templates:new Map([[kit.id,templates]]),seed:39,near:1});
  assert.equal(result.types[0].spec.template,t.id);
  assert.equal(result.types[0].spec.delta[0],0);
  assert.equal(result.template_lots,1);
  assert.equal(result.fallback_lots,0);
 }
});
regression('modern box lots pick their best matching attributed templates',()=>{
 const kit=kits.get('modern_box');
 assert.deepEqual(kit.templates,['modern_box_a','modern_box_b']);
 const templates=kit.templates.map(id=>JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/'+id+'.json')));
 for(const template of templates){
  const lot=templateLot(template.id,template.fit_outline??T.templateFootprint(template));
  const result=houseTypes([lot],{kits,mix:[{kit:kit.id,weight:1}],
   templates:new Map([[kit.id,templates]]),seed:39,near:1});
  assert.equal(result.types[0].spec.template,template.id);
  assert.equal(result.types[0].spec.delta[0],0);
  assert.equal(result.template_lots,1);
  assert.equal(result.fallback_lots,0);
 }
});
regression('a split-level lot picks the matching Blackburn Street template',()=>{
 const kit=kits.get('split_level');
 assert.deepEqual(kit.templates,['split_level_a','split_level_b','split_level_c']);
 const templates=kit.templates.map(id=>JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/'+id+'.json')));
 const template=templates.find(t=>t.id==='split_level_b');
 const lot=templateLot(template.id,T.templateFootprint(template));
 const result=houseTypes([lot],{kits,mix:[{kit:kit.id,weight:1}],
   templates:new Map([[kit.id,templates]]),seed:39,near:1});
 assert.equal(result.types[0].spec.template,template.id);
 assert.deepEqual(result.types[0].spec.delta,[0,0]);
 assert.equal(result.template_lots,1);
 assert.equal(result.fallback_lots,0);
});
regression('raised-ranch lots pick the traced raised entries',()=>{
 const kit=kits.get('raised_ranch');
 assert.deepEqual(kit.templates,['raised_ranch_b','raised_ranch_a']);
 const templates=kit.templates.map(id=>JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/'+id+'.json')));
 for(const template of templates){
  const lot=templateLot(template.id,T.templateFootprint(template));
  const result=houseTypes([lot],{kits,mix:[{kit:kit.id,weight:1}],
    templates:new Map([[kit.id,templates]]),seed:39,near:1});
  assert.equal(result.types[0].spec.template,template.id);
  assert.deepEqual(result.types[0].spec.delta,[0,0]);
  assert.equal(result.template_lots,1);
  assert.equal(result.fallback_lots,0);
 }
});
regression('mid-century lots pick the traced houses',()=>{
 const kit=kits.get('mid_century');
 assert.deepEqual(kit.templates,['mid_century_a','mid_century_b']);
 const templates=kit.templates.map(id=>JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/'+id+'.json')));
 for(const template of templates){
  const lot=templateLot(template.id,T.templateFootprint(template));
  const result=houseTypes([lot],{kits,mix:[{kit:kit.id,weight:1}],
    templates:new Map([[kit.id,templates]]),seed:39,near:1});
  assert.equal(result.types[0].spec.template,template.id);
  assert.deepEqual(result.types[0].spec.delta,[0,0]);
  assert.equal(result.template_lots,1);
  assert.equal(result.fallback_lots,0);
 }
});
regression('template option rolls and palettes use the stable lot key',()=>{
 const t=structuredClone(templateA);t.optional=[{id:'entry',chance:.35,records:[t.plan.buildings[0].openings[0].id]}];
 const options={...templateOptions,templates:new Map([[suburban.id,[t]]])};
 const seen=new Set();
 for(let seed=0;seed<20;seed++){
  const type=houseTypes([templateLot('optional')],{...options,seed}).types[0],key=`${seed}|optional`;
  const optional=K.roll(`${key}|opt|entry`)<.35?['entry']:[];seen.add(optional.length);
  assert.deepEqual(type.spec.optional,optional);assert.deepEqual(type.spec.colours,houseFromKit(suburban,T.templateFootprint(t),key).colours);
  assert.deepEqual(JSON.parse(type.key)[0],[suburban.id,'template',t.id,0,0,optional]);
 }
 assert.equal(seen.size,2);
});
regression('template fit rejection retains the original volume spec bytes',()=>{
 // This 30 x 24 ft lot is over 10% below A's compression limit, so still falls back.
 const result=houseTypes([templateLot('fallback',[[-15,-12],[15,-12],[15,12],[-15,12]])],templateOptions);
 assert.equal(result.types[0].spec.template,undefined);
 const type=result.types[0];
 assert.deepEqual(typePlan({...type,own:true}).neighbourhoodType,{id:type.id,own:true,volume:true},'volume fallback keeps its geometry marker');
 assert.deepEqual(specPlan(type.spec).neighbourhoodType,{id:type.spec.kit,volume:true},'direct volume plans keep their geometry marker');
 assert.equal(result.template_lots,0);assert.equal(result.fallback_lots,1);
 globalThis.fallbackSpec=result.types[0].spec;
});
regression('template and volume mixing stays deterministic, capped and palette distinct',()=>{
 // The 18 tiny lots remain excluded; the 18 authored-size lots still take A.
 const lots=Array.from({length:36},(_,i)=>templateLot('street-'+String(i).padStart(2,'0'),
  (i%2?T.templateFootprint(templateA):[[-15,-12],[15,-12],[15,12],[-15,12]]).map(([x,y])=>[x+i*30,y])));
 for(const tier of ['high','low']){
  const opts={...templateOptions,tier},result=houseTypes(lots,opts);
  assert.deepEqual(result,houseTypes([...lots].reverse(),opts));assert.ok(result.types.length<=16);
  assert.ok(result.types.some(t=>t.spec.template));assert.ok(result.types.some(t=>!t.spec.template));
  assert.equal(result.template_lots,18);assert.equal(result.fallback_lots,18);
  assert.equal(result.template_lots+result.fallback_lots,Object.keys(result.assign).length);
  for(let i=0;i<lots.length;i++)for(let j=0;j<i;j++)if(Math.abs(i-j)*30<40){
   const a=result.assign[lots[i].id],b=result.assign[lots[j].id];assert.notEqual(JSON.stringify([a.type,a.palette]),JSON.stringify([b.type,b.palette]));
  }
 }
});
regression('clamped plans stay centred on translated rotated footprints with parallel fronts',()=>{
 const foot=T.templateFootprint(templateA),size=[templateA.frontage_ft,templateA.depth_ft],limits=[T.axisLimit(templateA,'x'),T.axisLimit(templateA,'y')];
 const close=(a,b,label)=>assert.ok(Math.abs(a-b)<1e-6,label+': '+a+' != '+b);
 for(const factors of [[1.5,1.5],limits.map(limit=>(1-limit)*.95),[1.5,.95]])for(const angle of [0,.51,Math.PI/2]){
  const c=Math.cos(angle),s=Math.sin(angle),origin=[123,-87];
  const lot=templateLot('clamped',foot.map(([x,y])=>{x*=factors[0];y*=factors[1];return [origin[0]+c*x-s*y,origin[1]+s*x+c*y];}));
  const result=houseTypes([lot],{...templateOptions,near:1}),type=result.types[0],fit=result.assign[lot.id];
  assert.equal(type.spec.template,templateA.id,'out-of-range lot uses the clamped plan');
  type.spec.delta.forEach((d,k)=>close(d,Math.max(-limits[k],Math.min(limits[k],factors[k]-1))*size[k],'delta respects each axis limit'));
  assert.equal(result.template_lots,1);assert.equal(result.fallback_lots,0);
  assert.equal(type.own,true);assert.deepEqual(fit.scale,[1,1],'own template keeps rigid features at authored size');
  assert.ok(fit.error>0,'clamped fit retains its overlap error');
  const outline=type.record.outline;
  for(let k=0;k<2;k++){
   close((Math.min(...outline.map(p=>p[k]))+Math.max(...outline.map(p=>p[k])))/2,0,'local centre');
   close(fit.position[k],origin[k],'map footprint centre');
  }
  close(fit.rotation,angle,'street alignment');
  // The instance's scale and optional X mirror preserve the centred footprint.
  const fc=Math.cos(fit.rotation),fs=Math.sin(fit.rotation);
  const world=outline.map(([x,y])=>{x*=fit.scale[0]*(fit.mirror?-1:1);y*=fit.scale[1];return [fit.position[0]+fc*x-fs*y,fit.position[1]+fs*x+fc*y];});
  const aligned=world.map(([x,y])=>[c*(x-origin[0])+s*(y-origin[1]),-s*(x-origin[0])+c*(y-origin[1])]);
  for(let k=0;k<2;k++)close((Math.min(...aligned.map(p=>p[k]))+Math.max(...aligned.map(p=>p[k])))/2,0,'placed centre in street frame');
  const front=world[1].map((n,k)=>n-world[0][k]),street=lot.outline[1].map((n,k)=>n-lot.outline[0][k]);
  close((front[0]*street[1]-front[1]*street[0])/(Math.hypot(...front)*Math.hypot(...street)),0,'placed front remains parallel to map street face');
 }
});
regression('shared clamped template still scales to fit its lot',()=>{
 const lot=templateLot('shared-clamped',T.templateFootprint(templateA).map(([x,y])=>[x*1.5,y*1.5]));
 const result=houseTypes([lot],templateOptions),type=result.types[0],fit=result.assign[lot.id];
 assert.equal(type.own,false);assert.equal(type.spec.template,templateA.id);
 assert.notDeepEqual(fit.scale,[1,1],'shared templates retain their instance fit scale');
 assert.ok(fit.scale.every(s=>s>1&&s<=1.1));
});
regression('mirrored own clamped template keeps its mirror and authored scale',()=>{
 const lot=templateLot('own-clamped',T.templateFootprint(templateA).map(([x,y])=>[x*1.5,y*1.5]));
 const result=houseTypes([lot],{...templateOptions,near:1}),type=result.types[0];
 assert.equal(type.own,true);assert.equal(type.spec.template,templateA.id);
 const mirrored={...lot,outline:lot.outline.map(([x,y])=>[-x,y])};
 const fit=fitHouse(mirrored,[type]);
 assert.equal(fit.mirror,true);assert.deepEqual(fit.scale,[1,1]);
});
regression('own fit without a spec retains ordinary instance scaling',()=>{
 const lot=templateLot('no-spec',T.templateFootprint(templateA).map(([x,y])=>[x*1.5,y*1.5]));
 const type={id:'no-spec',own:true,record:templateLot('type')};
 const fit=fitHouse(lot,[type]);
 assert.notDeepEqual(fit.scale,[1,1]);assert.ok(fit.scale.every(s=>s>1&&s<=1.1));
});
regression('all templates and four kits stay homogeneous under High and Low caps',()=>{
 const allTemplates=suburban.templates.map(id=>JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/'+id+'.json')));
 assert.equal(allTemplates.length,5,'fixture covers all five authored suburban templates');
 const mix=[suburban.id,'ranch','colonial','bungalow'].map(kit=>({kit,weight:1}));
 const options={...templateOptions,mix,templates:new Map([[suburban.id,allTemplates]])};
 const lots=[],expected=new Map();let serial=0;
 function add(kit,template,count){
  for(let n=0;n<count;n++){
   let selected,lot;
   for(let attempt=0;attempt<10000;attempt++){
    const id='cap-'+String(serial++).padStart(5,'0');
    if(K.kitForLot(mix,`${options.seed}|${id}`)!==kit)continue;
    const p=template?T.templateFootprint(template):[[-15,-12],[15,-12],[15,12],[-15,12]];
    lot=templateLot(id,p.map(([x,y])=>[x+lots.length*100,y]));
    selected=houseTypes([lot],{...options,near:0}).types[0];
    if(selected&&selected.spec.template===template?.id)break;
    selected=null;
   }
   assert.ok(selected,'fixture can select '+kit+'/'+template?.id);
   expected.set(lot.id,selected.spec);lots.push(lot);
  }
 }
 // Twelve own houses include all templates; nine shared kit/template classes
 // exceed Low's eight slots and High's four remaining slots.
 for(let i=0;i<12;i++)add(suburban.id,allTemplates[i%allTemplates.length],1);
 for(const t of allTemplates)add(suburban.id,t,3);
 add(suburban.id,null,1);
 for(const kit of ['ranch','colonial','bungalow'])add(kit,null,4);
 const order=new Map(lots.map((lot,i)=>[lot.id,i]));
 for(const [tier,near]of [['high',12],['low',0]]){
  const groups=[];globalThis.observeTypeRows=(rows,own)=>groups.push({rows,own});
  let result;
  try{result=houseTypes(lots,{...options,tier,near,distance:r=>order.get(r.id)});}
  finally{delete globalThis.observeTypeRows;}
  assert.equal(groups.length,result.types.length,'cluster hook observes every constructed type');
  assert.ok(result.types.filter(t=>!t.spec.template).length<=16,'volume-only cap at every tier');
  assert.equal(result.types.filter(t=>t.own).length,near);
  assert.equal(Object.keys(result.assign).length,lots.length,'evicted rows still get assignments');
  for(const {rows}of groups)for(const row of rows){
   assert.equal(row.spec.kit,rows[0].spec.kit,'one kit per cluster');
   assert.equal(row.spec.template,rows[0].spec.template,'one template (or volume) per cluster');
  }
  for(const type of result.types.filter(t=>t.own)){
   assert.equal(type.spec.template,expected.get(type.record.id).template);
   assert.ok(type.spec.template,'near fixture includes traced templates');
   assert.equal(Object.getOwnPropertyDescriptor(type,'template').enumerable,false);
   assert.equal(type.template.id,type.spec.template);
   assert.equal(Object.hasOwn(typePlan(type).neighbourhoodType,'volume'),false);
  }
  const byId=new Map(result.types.map(t=>[t.id,t]));
  const assignedTemplateCount=Object.values(result.assign).filter(f=>byId.get(f.type).spec.template).length;
  assert.equal(result.template_lots,assignedTemplateCount,'counter follows assigned types');
  assert.equal(result.fallback_lots,lots.length-assignedTemplateCount);
  for(const lot of lots){
   const assigned=byId.get(result.assign[lot.id].type),spec=expected.get(lot.id);
   if(assigned.own)continue;
   const sameKit=result.types.filter(t=>!t.own&&t.spec.kit===spec.kit);
   const exact=sameKit.filter(t=>t.spec.template===spec.template);
   const sameClass=sameKit.filter(t=>!!t.spec.template===!!spec.template);
   const preferred=exact.length?exact:sameClass.length?sameClass:sameKit.length?sameKit:result.types.filter(t=>!t.own);
   assert.ok(preferred.includes(assigned),'assignment follows kit, template, then class preference');
  }
  assert.deepEqual(result,houseTypes([...lots].reverse(),{...options,tier,near,distance:r=>order.get(r.id)}));
 }
});
regression('template clustering preserves High deltas on Low',()=>{
  const range=.9*T.axisLimit(templateA,'x')*templateA.frontage_ft;
  const depthRange=.9*T.axisLimit(templateA,'y')*templateA.depth_ft;
 const lots=Array.from({length:12},(_,i)=>templateLot('delta-'+i,
   T.stretchPoints(T.templateFootprint(templateA),templateA,[-range+2*range*i/11,(i%2?1:-1)*depthRange]).map(([x,y])=>[x+i*150,y])));
 const groups=[];globalThis.observeTypeRows=(rows,own)=>groups.push({rows,own});let result;
 try{result=houseTypes(lots,{...templateOptions,tier:'low'});}
 finally{delete globalThis.observeTypeRows;}
 assert.equal(groups.length,result.types.length);assert.deepEqual(result,houseTypes(lots,{...templateOptions,tier:'high'}));
 assert.equal(result.template_lots,12);assert.equal(result.fallback_lots,0);
 assert.ok(result.types.length>8,'Low keeps the same traced types as High');
 for(const {rows}of groups)assert.ok(rows.every(r=>r.spec.template===templateA.id));
 assert.deepEqual(result,houseTypes([...lots].reverse(),{...templateOptions,tier:'low'}));
});
regression('template recolouring tolerates missing material roles and materials',()=>{
 for(const missing of ['trim','door','materials']){
  const t=structuredClone(templateA);
  if(missing==='materials')delete t.plan.buildings[0].materials;else delete t.plan.buildings[0].materials[missing];
  const original=structuredClone(t.plan);
  const type=houseTypes([templateLot('missing-'+missing)],{...templateOptions,templates:new Map([[suburban.id,[t]]])}).types[0];
  assert.equal(type.spec.template,t.id);assert.doesNotThrow(()=>typePlan(type));assert.deepEqual(t.plan,original);
 }
});
regression('kitColours preserves the old inline palette for fifty seeds',()=>{
 const jitter=(c,amount,key)=>{if(!amount)return c.toLowerCase();const f=1+(K.roll(key)*2-1)*amount;return '#'+[1,3,5].map(i=>Math.max(0,Math.min(255,Math.round(parseInt(c.slice(i,i+2),16)*f))).toString(16).padStart(2,'0')).join('');};
 for(let seed=0;seed<50;seed++){
  const key=`${seed}|${suburban.id}|`,p=suburban.palette,old={};
  for(const [role,list]of Object.entries({wall:p.walls,trim:p.trim,door:p.door,roof:p.roof}))old[role]=jitter(list[Math.floor(K.roll(key+role)*list.length)],p.jitter,key+role+'j');
  assert.deepEqual(K.kitColours(suburban,seed),old);assert.deepEqual(houseFromKit(suburban,{width_ft:52,depth_ft:36},seed).colours,old);
 }
});
{
 const {createHash}=await import('node:crypto');
 if(globalThis.fallbackSpec)assert.equal(createHash('sha256').update(JSON.stringify(globalThis.fallbackSpec)).digest('hex'),'2774b647a9ace57e3599731e9f5b52bd68b7d1699c561a2bf030e94884d3b546');
}
// Loader errors are isolated to a template; a usable kit remains available.
{
 const k={...structuredClone(suburban),templates:['z_good','a_good','broken','missing','mismatch']};
 const loaded=await loadKits(async url=>{if(url.pathname.endsWith('/api/house/twin/street-houses'))return {copies:[]};
  if(url.pathname.endsWith('/index.json'))return {version:1,kits:[k.id]};
  if(url.pathname.includes('/kits/'))return k;
  const id=url.pathname.split('/').at(-1).slice(0,-5);
  if(id==='missing')throw Error('not found');if(id==='broken')return {};
  return {...structuredClone(templateA),id:id==='mismatch'?'other':id};
 });
 regression('template loader isolates invalid, missing and mismatched files and sorts ids',()=>{
  assert.equal(loaded.kits.get(k.id),k);assert.ok(loaded.templates instanceof Map);
  assert.deepEqual(loaded.templates.get(k.id).map(t=>t.id),['a_good','z_good']);
  assert.equal(loaded.problems.length,3);
  for(const id of ['broken','missing','mismatch'])assert.ok(loaded.problems.some(p=>p.startsWith(k.id+'/'+id+': ')));
  assert.match(loaded.problems.find(p=>p.includes('/mismatch:')),/id does not match/);
  assert.deepEqual(k.templates,['z_good','a_good','broken','missing','mismatch']);
 });
}
const realShapes=[
 [[-30,-20],[30,-20],[30,0],[0,0],[0,20],[-30,20]],
 [[-30,-20],[30,-20],[30,-5],[10,-5],[10,20],[-10,20],[-10,-5],[-30,-5]],
 [[-30,-20],[-15,-20],[-15,5],[15,5],[15,-20],[30,-20],[30,20],[-30,20]]];
regression('rotated non-integer L/T/U and survey noise through houseTypes/typePlan',()=>{
 const angle=.713,c=Math.cos(angle),s=Math.sin(angle);
 const variants=[...realShapes.map(p=>p.map(([x,y])=>[x*51.711/60,y*1.01743])),
  [[-30,-20],[0,-20],[0,-19.7],[30,-19.7],[30,0],[0,0],[0,20],[-30,20]],
  realShapes[0].map(([x,y])=>[x+Math.tan(.3*Math.PI/180)*y,y])];
 for(const [i,p] of variants.entries()){
  const r={...structuredClone(input.fixtures.plan.records[0]),id:'real-'+i,front:0,
   outline:p.map(([x,y])=>[Number((123.4567+x*c-y*s).toFixed(4)),Number((-98.7654+x*s+y*c).toFixed(4))])};
  const result=houseTypes([r],{kits,mix,near:1});assert.equal(result.types.length,1);
  const spec=result.types[0].spec;assert.deepEqual(houseSpecProblems(spec),[]);assert.ok(spec.parts.length>1);
  assert.ok(typePlan(result.types[0]).buildings[0].walls.length);
  assert.equal(result.dropped_specs,0);
 }
});
regression('rectangle, T and U keep distinct types under clustering pressure',()=>{
 const k=upgradeKit(structuredClone(kits.get('ranch'))),v=k.compositions[0].front.find(v=>v.role==='main');
 v.storeys=[[1,1]];k.compositions=[{weight:1,mirror:0,front:[v],back:[]}];k.features.porch.chance=0;k.features.chimney.chance=0;
 const raw=[[[-30,-20],[30,-20],[30,20],[-30,20]],...realShapes.slice(1)];
 const area=p=>Math.abs(p.reduce((n,a,i)=>{const b=p[(i+1)%p.length];return n+a[0]*b[1]-a[1]*b[0];},0)/2);
 const shapes=raw.map(p=>p.map(([x,y])=>[x*2400/area(p),y]));
 shapes.forEach(p=>assert.ok(Math.abs(area(p)-2400)<1e-6));
 const lots=Array.from({length:48},(_,i)=>({...structuredClone(input.fixtures.plan.records[0]),id:'kind-'+i,front:0,outline:shapes[i%3].map(([x,y])=>[x*(1+(i%4)*.1),y/(1+(i%4)*.1)])}));
 const result=houseTypes(lots,{kits:new Map([[k.id,k]]),mix:[{kit:k.id,weight:1}],near:0,tier:'low'});
 const sets=shapes.map((_,kind)=>new Set(lots.filter((_,i)=>i%3===kind).map(r=>result.assign[r.id].type)));
 for(const kind of [1,2])assert.ok([...sets[kind]].every(id=>!sets[0].has(id)),'concave lots never use rectangle type');
});
regression('invalid specs are dropped and counted without losing good houses',()=>{
 const good=upgradeKit(structuredClone(kits.get('ranch'))),bad=structuredClone(good);bad.id='bad_spec';
 bad.compositions.forEach(c=>c.front.forEach(v=>{v.floor_ft=[7,7];}));
 const rows=Array.from({length:30},(_,i)=>({...structuredClone(input.fixtures.plan.records[0]),id:'drop-'+i,front:0,outline:[[-30,-20],[30,-20],[30,20],[-30,20]]}));
 const goodOnly=houseTypes(rows,{kits:new Map([[good.id,good]]),mix:[{kit:good.id,weight:1}],near:0});
 const allBad=houseTypes(rows,{kits:new Map([[bad.id,bad]]),mix:[{kit:bad.id,weight:1}],near:0});
 assert.equal(goodOnly.dropped_specs,0);assert.equal(allBad.dropped_specs,rows.length);assert.deepEqual(allBad.types,[]);assert.deepEqual(allBad.assign,{});
 const mixed=houseTypes(rows,{kits:new Map([[good.id,good],[bad.id,bad]]),mix:[{kit:good.id,weight:1},{kit:bad.id,weight:1}],near:0});
 assert.ok(mixed.dropped_specs>0&&mixed.dropped_specs<rows.length);assert.equal(Object.keys(mixed.assign).length+mixed.dropped_specs,rows.length);
 mixed.types.forEach(type=>assert.ok(typePlan(type).buildings.length));
});
regression('sandwiched side-entry garage requires usable street frontage',()=>{
 const k=upgradeKit(structuredClone(kits.get('ranch'))),main=structuredClone(k.compositions[0].front.find(v=>v.role==='main'));
 const volume=(role,width)=>({...structuredClone(main),role,chance:1,width:[width,width],depth:[1,1],setback_ft:[0,0],storeys:[[role==='main'?2:1,1]],floor_ft:[0,0],...(role==='garage'?{side_entry:1}:{})});
 k.openings.garage={chance:1,doors:[[1,1]],width_ft:[10,10],style:[['panel',1]]};
 for(const mirror of [0,1])for(const garageWidth of [.2,.35]){
  k.compositions=[{weight:1,mirror,front:[volume('main',.45),volume('garage',garageWidth),volume('wing',.55-garageWidth)],back:[]}];
  for(let seed=0;seed<5;seed++){
   const spec=houseFromKit(k,{width_ft:60,depth_ft:40},seed),b=specPlan(spec).buildings[0];
   assert.equal(!!spec.garage,garageWidth===.35,'away side blocked; street width decides');
   assert.equal(b.openings.filter(o=>o.kind==='garage').length,spec.garage?.doors||0);
  }
 }
});
regression('ridge cap lowers a cramped raised wing to ground',()=>{
 const s=houseFromKit(kits.get('ranch'),{width_ft:60,depth_ft:40},'low-main');
 s.parts=[{...s.parts[0],rect:[-30,-20,10,20],storeys:1,floor_ft:0,roof:{form:'flat',ridge:'along',pitch:0,eave_ft:0}},
  {...structuredClone(s.parts[0]),role:'wing',rect:[10,-20,30,20],storeys:1,floor_ft:4,roof:{form:'gable',ridge:'across',pitch:6,eave_ft:0}}];
 s.garage=null;s.chimney=null;s.dormers=null;s.porch=null;
 const before=structuredClone(s),b=specPlan(s).buildings[0];assert.deepEqual(s,before,'spec is immutable');
 assert.ok(b.roof.sections[1].plate>=7);assert.ok(!b.levels.some(l=>l.elevation===4),'cramped raised floor removed');
});
regression('ridge cap measures the upper storey of a two-storey raised wing',()=>{
 const s=houseFromKit(kits.get('ranch'),{width_ft:60,depth_ft:40},'two-storey-raised');
 s.parts=[{...s.parts[0],rect:[-30,-20,10,20],storeys:2,floor_ft:0,roof:{form:'flat',ridge:'along',pitch:0,eave_ft:0}},
  {...structuredClone(s.parts[0]),role:'wing',rect:[10,-20,30,20],storeys:2,floor_ft:6,roof:{form:'flat',ridge:'along',pitch:0,eave_ft:0}}];
 s.garage=null;s.chimney=null;s.dormers=null;s.porch=null;
 const before=structuredClone(s),b=specPlan(s).buildings[0];assert.deepEqual(s,before,'spec is immutable');
 assert.ok(b.roof.sections[1].plate-9>=7,'upper storey has usable headroom');
 assert.ok(!b.levels.some(l=>[6,15].includes(l.elevation)),'cramped raised floors removed');
});
regression('legacy main garage keeps an alternate entry on the main street face',()=>{
 const s=houseFromKit(kits.get('ranch'),{width_ft:60,depth_ft:40},'legacy-entry');
 s.parts=[{...s.parts[0],rect:[-30,-20,30,20],storeys:2,floor_ft:0},
  {...structuredClone(s.parts[0]),role:'wing',rect:[-8,-26,8,-20],storeys:1,floor_ft:0}];
 s.garage={part:null,doors:1,width_ft:10,style:'panel'};s.chimney=null;s.dormers=null;s.porch=null;
 const b=specPlan(s).buildings[0],door=b.openings.find(o=>o.kind==='door'),w=b.walls.find(w=>w.id===door.wall);
 assert.equal(b.openings.filter(o=>o.kind==='garage').length,1);
 assert.equal(w.from[1],w.to[1]);assert.ok(Math.abs(w.from[1]+20)<.3,'main front, never the forward wing');
});
const raisedEntryPlans=[];
const {porchStairFootprint}=await import(file('static/twin/porch_stairs.js'));
regression('raised ranch street entry and landing meet the raised main floor',()=>{
 for(let seed=0;seed<20;seed++){
  const spec=houseFromKit(kits.get('raised_ranch'),{width_ft:44,depth_ft:32},'raised-entry'+seed);
  // A raised entrance also needs a landing when this seed has no porch.
  if(seed%2===0)spec.porch=null;
  const plan=specPlan(spec),b=plan.buildings[0],doors=b.openings.filter(o=>o.kind==='door');raisedEntryPlans.push(plan);
  assert.equal(doors.length,1);const door=doors[0],wall=b.walls.find(w=>w.id===door.wall),level=b.levels.find(l=>l.id===wall.level);
  assert.equal(level.elevation,spec.parts[0].floor_ft,'entry wall starts at the raised floor');
  assert.equal(level.elevation+door.sill,spec.parts[0].floor_ft,'absolute entry sill equals main floor');
  assert.equal(door.head-door.sill,7);assert.notEqual(wall.faces?.right?.id,'patio_concrete','entry never on foundation');
  volumeChecks(spec,b,'raised entry/'+seed);
  const length=Math.hypot(wall.to[0]-wall.from[0],wall.to[1]-wall.from[1]),x=wall.from[0]+(wall.to[0]-wall.from[0])*door.at/length;
  const landing=b.porches.find(p=>p.floor===spec.parts[0].floor_ft&&p.polygon.some(v=>v[1]===spec.parts[0].rect[1])&&Math.min(...p.polygon.map(v=>v[0]))<=x-1.5&&Math.max(...p.polygon.map(v=>v[0]))>=x+1.5);
  assert.ok(landing,'entry has a raised landing');assert.equal(landing.level,wall.level);assert.equal(landing.stairs.length,1,'steps reach grade');
  const flight=porchStairFootprint(b,{...landing,kind:'porch'},landing.stairs[0],landing,0);
  assert.ok(flight,'stairs attach to the landing');assert.ok(Math.max(...flight.map(v=>v[1]))<=Math.min(...landing.polygon.map(v=>v[1])),'stairs lead toward the street');
 }
});
regression('split-level wing stays one wall run across unrelated roof breaks',()=>{
 for(const seed of ['wall-0','wall-1','wall-2']){
  const spec=houseFromKit(kits.get('split_level'),{width_ft:52,depth_ft:36},seed),b=specPlan(spec).buildings[0];
  const wing=spec.parts.find(p=>p.role==='wing'),front=b.walls.filter(w=>Math.abs(w.from[1]-(wing.rect[1]+.25))<1e-6&&Math.abs(w.to[1]-w.from[1])<1e-6);
  const wall=front.find(w=>Math.min(w.from[0],w.to[0])<(wing.rect[0]+wing.rect[2])/2&&Math.max(w.from[0],w.to[0])>(wing.rect[0]+wing.rect[2])/2&&b.levels.find(l=>l.id===w.level).elevation===wing.floor_ft);
  assert.ok(wall,'raised wing has its own floor wall');assert.equal(wall.height,9,'garage roof cannot split the wing wall');
  const x=wing.rect[0]<spec.parts[0].rect[0]?wing.rect[0]+.25:wing.rect[2]-.25;
  const side=b.walls.find(w=>Math.abs(w.from[0]-x)<1e-6&&Math.abs(w.to[0]-x)<1e-6&&b.levels.find(l=>l.id===w.level).elevation===9);
  assert.ok(side,'wing side becomes exposed above the garage');
  const level=b.levels.find(l=>l.id===side.level);assert.equal(level.elevation+level.ceiling,wing.floor_ft+9,'wing band ends at its eave, not the main ceiling');
 }
});
regression('pueblo sub-thickness rear return resolves to a flush joint',()=>{
 const spec=houseFromKit(kits.get('pueblo'),{width_ft:52,depth_ft:36},'fixture'),before=structuredClone(spec),b=specPlan(spec).buildings[0];
 assert.deepEqual(spec,before,'joint resolution does not mutate the spec');
 for(const w of b.walls)assert.ok(Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1])>.5,'no unbuildable sliver return or remote-volume split');
 const main=b.roof.sections[0],wing=b.roof.sections.find(s=>s.id==='r2');assert.equal(wing.rect[3],main.rect[3],'roof and wall joint agree');
});
// Exercise the actual generator: an ell knee wall must meet its cross-gable
// at the half-storey plate, even beside a taller full-storey main block.
{
 const THREE=await import('three'),{bakeType}=await import(file('static/twin/neighbourhood/bake.js'));
 const kit=JSON.parse(readFileSync(input.root+'/twin_kits/modern_farmhouse.json','utf8'));
 const manifest=JSON.parse(readFileSync(input.root+'/twin_library/manifest.json','utf8'));
 kit.manifest=Object.fromEntries(Object.entries(manifest).map(([id,value])=>[id,{...value,files:{}}]));
 const spec=houseFromKit(kits.get('farmhouse'),{width_ft:52,depth_ft:36},'fixture'),plan=specPlan(spec),b=plan.buildings[0];
 const baked=await bakeType(plan,kit,'high'),material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
 try{regression('farmhouse ell closes at the half-storey plate beside the main',()=>{
  const ell=spec.parts[1].rect,meshes=Object.values(baked.source).filter(g=>['cladding','walls','trim','roof'].includes(g.userData.slot.slot)).map(g=>new THREE.Mesh(g,material));
  const x=ell[2],y=ell[1]+.5;
  for(const height of [13.49,13.5,13.51,14,16]){
   const ray=new THREE.Raycaster(new THREE.Vector3((x+1)*.3048,height*.3048,-y*.3048),new THREE.Vector3(-1,0,0),0,2*.3048);
   assert.ok(ray.intersectObjects(meshes,false).length,'ell skin at '+height+' ft');
  }
 });}finally{material.dispose();baked.dispose();}
}
assert.deepEqual(regressionErrors,[],'task 27/28 regression checks');

const plans=[...raisedEntryPlans];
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

const rectangle=[[-22,-15],[22,-15],[22,15],[-22,15]],ell=[[-30,-20],[30,-20],[30,0],[0,0],[0,20],[-30,20]];
function volumeChecks(spec,b,label){
 openingChecks(b,label);
 const main=spec.parts[0].rect,entry=b.openings.find(o=>o.kind==='door'),wall=b.walls.find(w=>w.id===entry.wall);
 const length=Math.hypot(wall.to[0]-wall.from[0],wall.to[1]-wall.from[1]);
 const point=wall.from.map((n,k)=>n+(wall.to[k]-n)*entry.at/length);
 assert.equal(wall.from[1],wall.to[1],label+' entry is street-facing');
 assert.equal(b.openings.filter(o=>o.kind==='garage').length,spec.garage?.doors||0,label+' garage spec fulfilled');
 if(wall.from[1]===wall.to[1]){
  assert.ok(Math.abs(point[1]-main[1])<=.3,label+' entry on main street face');
  assert.ok(!spec.parts.slice(1).some(v=>point[0]+1.5>v.rect[0]&&point[0]-1.5<v.rect[2]&&v.rect[1]<point[1]),label+' entry reachable');
 }
 for(let i=0;i<b.walls.length;i++)for(let j=0;j<i;j++){
  const a=b.walls[i],c=b.walls[j],al=b.levels.find(l=>l.id===a.level),cl=b.levels.find(l=>l.id===c.level);
  if(Math.min(al.elevation+a.height,cl.elevation+c.height)-Math.max(al.elevation,cl.elevation)<=.001)continue;
  const dx=a.to[0]-a.from[0],dy=a.to[1]-a.from[1],len=Math.hypot(dx,dy);
  if(Math.abs((c.from[0]-a.from[0])*dy-(c.from[1]-a.from[1])*dx)/len>.001||Math.abs((c.to[0]-a.from[0])*dy-(c.to[1]-a.from[1])*dx)/len>.001)continue;
  const ats=[c.from,c.to].map(v=>((v[0]-a.from[0])*dx+(v[1]-a.from[1])*dy)/len).sort((a,b)=>a-b);
  assert.ok(Math.min(len,ats[1])-Math.max(0,ats[0])<=.1,label+' no doubled exterior walls');
 }
 for(const door of b.openings.filter(o=>o.kind==='garage')){
  const w=b.walls.find(w=>w.id===door.wall),len=Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);
  const pos=w.from.map((v,k)=>v+(w.to[k]-v)*door.at/len);
  assert.ok(spec.parts.some(v=>v.role==='garage'&&pos[0]>=v.rect[0]-.3&&pos[0]<=v.rect[2]+.3&&pos[1]>=v.rect[1]-.3&&pos[1]<=v.rect[3]+.3),label+' door belongs to garage volume');
 }
}
for(const kit of kits.values()){
 assert.deepEqual(kitProblems(kit),[]);const keys=new Set(),structural=new Set();
 for(let i=0;i<20;i++)for(const outline of [rectangle,ell]){
  const spec=houseFromKit(kit,outline,'lot'+i),plan=specPlan(spec,{outline}),b=plan.buildings[0],label=kit.id+'/'+i+'/'+outline.length;
  assert.deepEqual(houseSpecProblems(spec),[]);assert.deepEqual(plan,specPlan(structuredClone(spec),{outline}));
  volumeChecks(spec,b,label);assert.equal(b.roof.sections.filter(s=>!s.porch&&!s.dormer_of).length,spec.parts.length);
  for(let n=0;n<spec.parts.length;n++)assert.deepEqual(b.roof.sections[n].rect,spec.parts[n].rect,label+' spec owns rect');
  for(const section of b.roof.sections.slice(1))assert.ok(ridgeHeight(section)<ridgeHeight(b.roof.sections[0])+1e-6,label+' ridge cap');
  for(const d of b.roof.sections.filter(s=>s.dormer_of))assert.ok(isDormerOf(d,b.roof.sections[0]));
  for(const c of b.chimneys){if(spec.chimney.place!=='ridge')chimneyChecks(b,label);}
  keys.add(JSON.stringify(spec));if(outline===rectangle)structural.add(JSON.stringify([spec.parts,spec.garage,spec.porch,spec.cladding,spec.dormers]));plans.push(plan);
 }
 assert.ok(keys.size>=20);assert.ok(structural.size>=5,kit.id+' structural diversity');console.log('ok 20 seeds rectangle/L, doors, walls, chimneys, roofs',kit.id);
}

const modes=new Map(),collisions=[];
for(const kit of kits.values()){
 const counts=new Map();for(let i=0;i<20;i++){const s=houseFromKit(kit,{width_ft:44,depth_ft:32},'lot'+i);
  const key=JSON.stringify([s.parts[0].storeys,s.parts[0].roof.form,s.parts.slice(1).map(p=>p.role).sort(),s.porch?.kind||null,s.cladding.upper]);counts.set(key,(counts.get(key)||0)+1);}
 const [signature,count]=[...counts].sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0]))[0];
 if(modes.has(signature))collisions.push([modes.get(signature),kit.id]);else modes.set(signature,kit.id);
 console.log('KIT_MODE '+JSON.stringify({kit:kit.id,signature:JSON.parse(signature),count}));
}
console.log('KIT_SIGNATURE_COLLISIONS '+JSON.stringify(collisions));assert.deepEqual(collisions,[],'library modal signatures stay distinct');
// Forced wall chimneys still search every main face around all volume obstacles.
for(const kit of kits.values())for(let seed=0;seed<5;seed++)for(const outline of chimneyOutlines)for(const ridge of ['along','across'])for(const place of ['end_wall','side_wall']){
 const spec=houseFromKit(kit,outline,'forced'+seed);spec.parts[0].roof.ridge=ridge;spec.chimney={place,material:'brick'};
 const b=specPlan(spec).buildings[0];if(b.chimneys.length)chimneyChecks(b,kit.id+'/forced');
 const without=specPlan({...spec,chimney:null}).buildings[0];
 assert.equal(b.openings.filter(o=>o.kind==='garage').length,without.openings.filter(o=>o.kind==='garage').length);
}
// Invented split-level + forward garage, including side-entry fallback and wrap.
const split=houseFromKit(kits.get('ranch'),{width_ft:60,depth_ft:40},'split');
split.parts=[{...split.parts[0],rect:[-30,-20,10,20],storeys:2,floor_ft:0},
 {...structuredClone(split.parts[0]),role:'wing',place:'front',rect:[10,-20,30,20],storeys:1,floor_ft:4}];
split.garage=null;split.chimney=null;split.dormers=null;
const splitPlan=specPlan(split),sb=splitPlan.buildings[0];
assert.equal(sb.buildings,undefined);assert.ok(sb.levels.some(l=>l.id==='V1L0'&&l.elevation===4));
assert.ok(sb.walls.some(w=>w.level==='V1L0'&&w.from[0]>9));
assert.ok(sb.levels.find(l=>l.id==='V1L0').outline.every(v=>v[0]>=10),'raised floor belongs to wing');
assert.ok(sb.walls.some(w=>w.height===4&&w.faces?.right?.id==='patio_concrete'),'concrete foundation reaches raised floor');
assert.ok(sb.roof.sections[1].plate>=4);volumeChecks(split,sb,'split');plans.push(splitPlan);

{
 const s=structuredClone(split);s.porch=null;s.parts=[{...s.parts[0],rect:[-10,-20,10,20]},
 {...structuredClone(s.parts[1]),rect:[-30,-20,-10,20],storeys:2},
 {...structuredClone(s.parts[1]),rect:[10,-20,30,20],storeys:2}];
 const p=specPlan(s),b=p.buildings[0];assert.equal(new Set(b.levels.map(l=>l.id)).size,b.levels.length,'separate raised wings have unique physical-band IDs');
 assert.ok(b.levels.some(l=>l.id==='V1L0'&&l.elevation===4));assert.ok(b.levels.some(l=>l.id==='V2L0'&&l.elevation===4));
 volumeChecks(s,b,'two raised wings');plans.push(p);
}
for(const side_entry of [false,true]){
 const forward=structuredClone(split);forward.parts[1]={...forward.parts[1],role:'garage',rect:[10,-26,30,14],floor_ft:0,side_entry};
 forward.garage={part:1,doors:1,width_ft:10,style:'panel'};forward.porch={kind:'wrap',depth_ft:6};
 const p=specPlan(forward),b=p.buildings[0];volumeChecks(forward,b,'forward/'+side_entry);
 assert.ok(b.walls.some(w=>w.from[1]<-20&&w.to[1]<-20),'forward wall');
 const o=b.openings.find(o=>o.kind==='garage'),w=b.walls.find(w=>w.id===o.wall);assert.ok(o);
 assert.equal(w.from[0]===w.to[0],side_entry,'away side or street');plans.push(p);
}

{
 const s=structuredClone(split);s.parts[1]={...s.parts[1],role:'garage',rect:[10,-20,30,-5],floor_ft:0,side_entry:true};
 s.garage={part:1,doors:1,width_ft:12,style:'panel'};s.porch=null;
 const p=specPlan(s),b=p.buildings[0],o=b.openings.find(o=>o.kind==='garage'),w=b.walls.find(w=>w.id===o.wall);
 assert.equal(w.from[1],w.to[1],'short side face falls back to street');volumeChecks(s,b,'side fallback');plans.push(p);
}

// The wrap corner of a U cannot cover the left arm's side garage aperture.
for(const mirror of [0,1]){
 const k=upgradeKit(structuredClone(kits.get('ranch'))),main=structuredClone(k.compositions[0].front.find(v=>v.role==='main'));
 main.width=[.4,.4];main.storeys=[[2,1]];
 const arm=role=>({...structuredClone(main),role,width:[.3,.3],setback_ft:[-6,-6],storeys:[[1,1]],...(role==='garage'?{side_entry:1}:{})});
 k.compositions=[{weight:1,mirror,front:[arm('garage'),main,arm('wing')],back:[]}];
 const outline=[[-30,-20],[-15,-20],[-15,5],[15,5],[15,-20],[30,-20],[30,20],[-30,20]],s=houseFromKit(k,outline,'u-side');
 s.garage={part:s.parts.findIndex(v=>v.role==='garage'),doors:1,width_ft:10,style:'panel'};s.porch={kind:'wrap',depth_ft:12};
 s.chimney=null;s.dormers=null;const p=specPlan(s),b=p.buildings[0];volumeChecks(s,b,'U side-entry porch');
 const garage=b.openings.find(o=>o.kind==='garage'),wall=b.walls.find(w=>w.id===garage.wall);
 assert.equal(wall.from[0],wall.to[0]);assert.ok(mirror?wall.from[0]>29:wall.from[0]<-29,'side entry faces away from main');plans.push(p);
}
// Left neighbour blocks the wrap return. The main street run stays clear.
{
 const s=structuredClone(split);s.parts[1]={...s.parts[1],rect:[-50,-20,-30,20],floor_ft:0};
 s.width_ft=100;s.parts[0].rect=[-30,-20,50,20];s.porch={kind:'wrap',depth_ft:6};
 const p=specPlan(s);assert.ok(p.buildings[0].porches.every(p=>p.polygon.every(v=>v[0]>=-30)), 'wrap returns along the open right side');
 assert.ok(p.buildings[0].porches.some(p=>p.polygon.some(v=>v[0]>50)), 'right return built');plans.push(p);
}
const proceduralDutch=structuredClone(kits.get('dutch_colonial'));
delete proceduralDutch.templates;
const urls=[];const bad=await loadKits(async url=>{if(url.pathname.endsWith('/api/house/twin/street-houses'))return {copies:[]};urls.push(url.href);if(url.pathname.endsWith('index.json'))return {version:1,kits:['second','bad','first']};if(url.pathname.endsWith('bad.json'))return {};return {...proceduralDutch,id:url.pathname.endsWith('first.json')?'first':'second'};});
assert.deepEqual([...bad.kits.keys()],['second','first']);assert.equal(bad.problems.length,1);assert.ok(urls.every(u=>u.startsWith(file('static/twin/neighbourhood/kits/'))));
const records=input.fixtures.plan.records,opts={kits,mix,seed:39,near:8,distance:r=>r.id===records.at(-1).id?-100:Math.hypot(...r.local.origin)};
for(const tier of ['high','low']){
 const a=houseTypes(records,{...opts,tier});assert.deepEqual(a,houseTypes([...records].reverse(),{...opts,tier}));assert.ok(a.types.length<=16);
 if(tier==='high'){assert.equal(a.types.filter(t=>t.own).length,8);assert.ok(a.types.some(t=>t.own&&t.record.id===records.at(-1).id));}
 const taken=new Set();for(const f of Object.values(a.assign)){const key=JSON.stringify([f.type,f.palette]);assert.ok(!taken.has(key));taken.add(key);assert.ok(f.scale.every(s=>s>=.9&&s<=1.1));}
 for(const t of a.types)plans.push(typePlan(t));
}
const tiny=structuredClone(records[0]);tiny.outline=[[0,0],[10,0],[10,10],[0,10]];tiny.front=0;assert.deepEqual(houseTypes([tiny],opts),{types:[],assign:{},dropped_specs:0,template_lots:0,fallback_lots:0});
assert.deepEqual(houseTypes([],opts),{types:[],assign:{},dropped_specs:0,template_lots:0,fallback_lots:0});


// Every roof form and half storey survives real normalization; outline option
// cannot override the volume layout any more.
const base=houseFromKit(kits.get('ranch'),{width_ft:52,depth_ft:36},'coverage');
for(const storeys of [1,1.5,2,2.5,3])for(const form of ['gable','hip','shed','flat','gambrel','saltbox'])for(const place of ['centre','offset','side']){
 const spec=structuredClone(base);spec.parts=[{...spec.parts[0],rect:[-26,-18,26,18],storeys,roof:{form,ridge:'along',pitch:6,eave_ft:1}}];
 spec.garage=null;spec.door.place=place;spec.cladding={lower:'brick',upper:'shingle_siding',split:'sill',front_only:true};spec.roof_material='slate';
 const p=specPlan(spec),b=p.buildings[0];openingChecks(b,'coverage');
 assert.equal(b.levels.length,Math.ceil(storeys));assert.equal(!!b.levels.at(-1).half,storeys%1===.5);
 assert.equal(b.materials.siding.id,'shingle_siding');assert.equal(b.materials.roof.id,'slate_roof');
 assert.deepEqual(specPlan(spec,{outline:ell}),p,'only spec decides volumes');plans.push(p);
}
for(const kind of ['stoop','shed','full_width','wrap','portico'])for(const place of ['centre','side']){
 const spec=structuredClone(base);spec.parts=[{...spec.parts[0],rect:[-26,-18,26,18]}];spec.garage=null;spec.door.place=place;spec.porch={kind,depth_ft:6};
 const p=specPlan(spec);assert.ok(p.buildings[0].porches.length>0);openingChecks(p.buildings[0],kind+'/'+place);plans.push(p);
}
// Keep the actual joined wrap-roof seam and duplicate-skin proof.
{
 const R=await import(file('static/twin/twin_roof.js'));
 for(const depth_ft of [3,6,12]){
  const spec=structuredClone(base);spec.parts=[{...spec.parts[0],rect:[-26,-18,26,18]}];spec.garage=null;spec.dormers=null;spec.chimney=null;spec.porch={kind:'wrap',depth_ft};
  const b=specPlan(spec).buildings[0],raw=b.roof.sections.filter(s=>s.porch),joined=R.mitredSections(R.joinedSections(raw));
  const [x0,y0]=spec.parts[0].rect;
  for(let i=1;i<20;i++){const t=depth_ft*i/20;for(const [a,c] of [[[x0-.001,y0-t],[x0+.001,y0-t]],[[x0-t,y0-.001],[x0-t,y0+.001]]]){
   const ha=R.heightAt(joined,...a),hc=R.heightAt(joined,...c);assert.notEqual(ha,null);assert.notEqual(hc,null);assert.ok(Math.abs(ha-hc)<.2,'continuous wrap seam');}}
  for(let i=0;i<47;i++)for(let j=0;j<43;j++){
   const x=x0-depth_ft-.4+(spec.width_ft+depth_ft+.8)*(i+.31)/47,y=y0-depth_ft-.4+(spec.depth_ft/2+depth_ft+.8)*(j+.63)/43;
   const hs=joined.map(s=>R.sectionHeight(s,x,y)).filter(h=>h!==null);
   for(let a=0;a<hs.length;a++)for(let c=a+1;c<hs.length;c++)assert.ok(Math.abs(hs[a]-hs[c])>.05,'no duplicate porch roof skin');
  }
  plans.push(specPlan(spec));
 }
}

// Identical geometry still has distinct composition/mirror type signatures.
{
 const k=upgradeKit(structuredClone(kits.get('ranch'))),v=k.compositions[0].front.find(v=>v.role==='main');
 v.storeys=[[1,1]];v.roof={form:[['gable',1]],ridge:[['along',1]],pitch:[6,6],eave_ft:[1,1]};
 k.features.porch.chance=0;k.compositions=[{weight:1,mirror:0,front:[v],back:[]},{weight:1,mirror:0,front:[structuredClone(v)],back:[]}];
 const lots=Array.from({length:32},(_,i)=>({...structuredClone(records[0]),id:'composition-'+i,outline:rectangle,front:0}));
 const opts={kits:new Map([[k.id,k]]),mix:[{kit:k.id,weight:1}],near:0,seed:0};
 const picks=houseTypes(lots,opts).types;assert.equal(picks.length,2,'composition is a separate signature');
 assert.deepEqual(new Set(picks.map(t=>t.spec.composition)),new Set([0,1]));
 k.compositions=[{...k.compositions[0],mirror:.5}];
 assert.equal(houseTypes(lots,opts).types.length,2,'mirror is a separate signature');
}
const expanded=new Map(Array.from({length:20},(_,i)=>{const id='future_'+i;return [id,{...structuredClone(kits.get('ranch')),id}];}));
const dense=Array.from({length:60},(_,i)=>({...structuredClone(records[i%records.length]),id:'future-lot-'+i}));
for(const tier of ['high','low']){const types=houseTypes(dense,{kits:expanded,mix:defaultMix(expanded),tier,near:12}).types;assert.ok(types.length<=16);assert.equal(types.filter(t=>t.own).length,12);}
// Exact rotated and mirrored L fitting, retaining the street-facing side.
const L=structuredClone(records[0]);L.id='L';L.front=0;L.outline=[[0,0],[40,0],[40,12],[16,12],[16,30],[0,30]];
const lt=houseTypes([L],{kits,mix,near:1}).types;
for(const mirror of [false,true])for(const angle of [0,.51,Math.PI/2]){
 const r=structuredClone(L);r.outline=L.outline.map(([x,y])=>{x*=mirror?-1:1;return [100+x*Math.cos(angle)-y*Math.sin(angle),-90+x*Math.sin(angle)+y*Math.cos(angle)];});
 const fit=fitHouse(r,lt);assert.ok(fit.error<1e-7);assert.equal(fit.mirror,mirror);
}
console.log('ok loader, ordering, distance, caps, palettes, null specs');
for(const type of lt){
 const before=typePlan(type),changed=typePlan(type,{wall:'stucco',roof:'slate'});
 assert.equal(changed.buildings[0].materials.siding.id,'white_plaster_02');
 assert.equal(changed.buildings[0].materials.roof.id,'slate_roof');
 assert.deepEqual(typePlan(type),before);
 assert.deepEqual(changed.buildings[0].chimneys,before.buildings[0].chimneys);
}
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
