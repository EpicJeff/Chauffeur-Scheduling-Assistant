"""The style-kit contract (static/twin/neighbourhood/kit.js) under Node.

Run from chauffeur/: python tests/test_twin_neighbourhood_kit_js.py
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from twin_editor_dom import run_node

ROOT = Path(__file__).resolve().parents[1]


def cape():
    # An invented Cape Cod kit: 1.5 storeys, side gable, dormers, a garage wing.
    roof = {'form': [['gable', 1]], 'ridge': [['along', 1]], 'pitch': [10, 12], 'eave_ft': [0.5, 1]}
    return {
        'version': 1, 'id': 'cape_cod', 'name': 'Cape Cod', 'source': {'kind': 'library'},
        'main': {'storeys': [[1.5, 3], [1, 1]], 'roof': roof},
        'parts': [
            {'role': 'garage', 'chance': 0.5, 'side': [['left', 1], ['right', 1]], 'width': [0.35, 0.45],
             'depth': [0.6, 0.8], 'storeys': [[1, 1]], 'roof': {**roof, 'ridge': [['across', 1]], 'pitch': [6, 8]}},
            {'role': 'porch', 'chance': 0.4, 'side': [['front', 1]], 'width': [0.3, 0.5], 'depth': [0.15, 0.2],
             'storeys': [[1, 1]]},
            {'role': 'ell', 'chance': 0.3, 'side': [['back-left', 1], ['back-right', 1]], 'width': [0.3, 0.4],
             'depth': [0.4, 0.5], 'storeys': [[1, 1]], 'roof': roof},
        ],
        'cladding': {'lower': [['lap_siding', 3], ['shingle_siding', 1]], 'upper': None, 'split': [['none', 1]],
                     'front_only': 0},
        'roof_material': [['asphalt_shingle', 1]],
        'openings': {
            'window': {'width_ft': [2.5, 3], 'height_ft': [4, 4.5], 'spacing_ft': [6, 8],
                       'grid': [['six_over_six', 2], ['none', 1]], 'shutters': 0.6,
                       'shutter_style': [['louvred', 1], ['panel', 1]], 'paired': 0.1},
            'door': {'place': [['centre', 1]], 'style': [['panel', 1]]},
            'garage': {'chance': 0.3, 'doors': [[1, 2], [2, 1]], 'width_ft': [8, 9], 'style': [['carriage', 1], ['panel', 1]]},
        },
        'features': {
            'chimney': {'chance': 0.7, 'place': [['ridge', 1], ['end_wall', 1]], 'material': [['brick', 1]]},
            'porch': {'chance': 0.3, 'kind': [['portico', 1], ['stoop', 2]], 'depth_ft': [4, 6]},
            'dormers': {'chance': 0.5, 'count': [2, 3], 'form': [['gable', 1]]},
        },
        'palette': {'walls': ['#e8e4da', '#c9d3d8', '#d9c9a8'], 'trim': ['#f6f4ef'], 'door': ['#5a1f1b', '#1f2f45'],
                    'roof': ['#3b3a38', '#4a4038'], 'jitter': 0.06},
    }


DRIVER = r"""
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
const input = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const k = await import(pathToFileURL(input.root + '/static/twin/neighbourhood/kit.js').href);
let failed = 0;
const test = (name, fn) => { try { fn(); console.log('ok', name); } catch (e) { failed++; console.log('FAIL', name, e.message); } };
const kit = input.kit, fp = {width_ft: 44, depth_ft: 30};
test('optional template ids: one to eight safe unique names',()=>{
 for(const templates of [['a'],['a','b-2','c_3'],Array.from({length:8},(_,i)=>'t'+i),['x'.repeat(48)]])
  assert.deepEqual(k.kitProblems({...kit,templates}),[]);
 for(const templates of [null,'a',[],['a','a'],['../a'],['A'],[''],['x'.repeat(49)],[1],Array(9).fill(0).map((_,i)=>'t'+i)])
  assert.ok(k.kitProblems({...kit,templates}).includes('templates'),JSON.stringify(templates));
 assert.deepEqual(k.kitProblems(kit),[]);
});


const polyArea=p=>Math.abs(p.reduce((n,a,i)=>{const b=p[(i+1)%p.length];return n+a[0]*b[1]-a[1]*b[0];},0)/2);
const ra=r=>(r[2]-r[0])*(r[3]-r[1]);
const ov=(a,b)=>Math.max(0,Math.min(a[2],b[2])-Math.max(a[0],b[0]))*Math.max(0,Math.min(a[3],b[3])-Math.max(a[1],b[1]));
const attached=(a,b)=>((Math.abs(a[0]-b[2])<1e-6||Math.abs(a[2]-b[0])<1e-6)&&Math.min(a[3],b[3])-Math.max(a[1],b[1])>=4-1e-6)
 ||((Math.abs(a[1]-b[3])<1e-6||Math.abs(a[3]-b[1])<1e-6)&&Math.min(a[2],b[2])-Math.max(a[0],b[0])>=4-1e-6);
const shapes=[
 [[-22,-15],[22,-15],[22,15],[-22,15]],
 [[-30,-20],[30,-20],[30,0],[0,0],[0,20],[-30,20]],
 [[-30,-20],[30,-20],[30,-5],[10,-5],[10,20],[-10,20],[-10,-5],[-30,-5]],
 [[-30,-20],[-15,-20],[-15,5],[15,5],[15,-20],[30,-20],[30,20],[-30,20]]];
test('outline partition: rectangles, L, T, U, dust, skew and vertex limit',()=>{
 for(const [i,p] of shapes.entries()){
  const rs=k.outlineRects(p);assert.ok(rs);assert.equal(rs.length,[1,2,2,3][i]);
  if(!i)assert.deepEqual(rs,[[-22,-15,22,15]]);
  assert.equal(ra(rs[0]),[1320,1200,900,900][i], 'largest rectangle first');
  const inside=(x,y)=>{let yes=false;for(let a=0,b=p.length-1;a<p.length;b=a++)if((p[a][1]>y)!==(p[b][1]>y)&&x<(p[b][0]-p[a][0])*(y-p[a][1])/(p[b][1]-p[a][1])+p[a][0])yes=!yes;return yes;};
  for(const r of rs)for(let x=r[0]+.5;x<r[2];x++)for(let y=r[1]+.5;y<r[3];y++)assert.ok(inside(x,y),'rectangle inside polygon');
  assert.ok(Math.abs(rs.reduce((n,r)=>n+ra(r),0)-polyArea(p))<.01);
  for(let a=0;a<rs.length;a++)for(let b=0;b<a;b++)assert.equal(ov(rs[a],rs[b]),0);
 }
 assert.deepEqual(k.outlineRects(shapes[1].map(([x,y])=>[x+Math.sin(Math.PI)*y,y-Math.sin(Math.PI)*x])),k.outlineRects(shapes[1]));
 assert.deepEqual(k.outlineRects([[-22,-15],[0,-14],[22,-15],[22,15],[-22,15]]),[[-22,-15,22,15]], 'one-foot simplification is inclusive');
 assert.equal(k.outlineRects([[-22,-15],[22,-11.15],[22,15],[-22,11.15]]),null);
 assert.equal(k.outlineRects([[0,0],[50,0],[50,10],[40,10],[40,20],[30,20],[30,30],[20,30],[20,40],[10,40],[10,50],[0,50]]),null, 'partition needs five rectangles');
 assert.equal(k.outlineRects([[0,0],[60,0],[60,10],[50,10],[50,20],[40,20],[40,30],[30,30],[30,40],[20,40],[20,50],[10,50],[10,60],[0,60]]),null);
});
test('real non-integer map lots: every library kit, five seeds, L/T/U, rotation, jog and tilt',()=>{
 const centre=p=>{const xs=p.map(v=>v[0]),ys=p.map(v=>v[1]),x=(Math.min(...xs)+Math.max(...xs))/2,y=(Math.min(...ys)+Math.max(...ys))/2;return p.map(v=>[v[0]-x,v[1]-y]);};
 const real=[];
 for(const p of shapes.slice(1))for(const scale of [51.711/60,1.0137,.98423])real.push(centre(p.map(([x,y])=>[x*scale,y*1.01743])));
 const angle=.713,c=Math.cos(angle),s=Math.sin(angle);
 const rotated=shapes[1].map(([x,y])=>[Number((123.4567+x*c-y*s).toFixed(4)),Number((-98.7654+x*s+y*c).toFixed(4))]);
 const a=rotated[0],b=rotated[1],theta=Math.atan2(b[1]-a[1],b[0]-a[0]);
 real.push(centre(rotated.map(([x,y])=>[x*Math.cos(theta)+y*Math.sin(theta),-x*Math.sin(theta)+y*Math.cos(theta)])));
 real.push(centre([[-30,-20],[0,-20],[0,-19.7],[30,-19.7],[30,0],[0,0],[0,20],[-30,20]]));
 real.push(centre(shapes[1].map(([x,y])=>[x+Math.tan(.3*Math.PI/180)*y,y])));
 const dir=pathToFileURL(input.root+'/static/twin/neighbourhood/kits/');
 for(const id of JSON.parse(readFileSync(new URL('index.json',dir))).kits){
  const kit=JSON.parse(readFileSync(new URL(id+'.json',dir)));
  for(let seed=0;seed<5;seed++)for(const [i,p] of real.entries()){
   const s=k.houseFromKit(kit,p,seed);assert.deepEqual(k.houseSpecProblems(s),[],id+'/'+seed+'/'+i);
   const rs=k.outlineRects(p);assert.ok(rs?.length>1,'map partition exercised '+i);
   const box=[Math.min(...p.map(v=>v[0])),Math.min(...p.map(v=>v[1])),Math.max(...p.map(v=>v[0])),Math.max(...p.map(v=>v[1]))];
   for(const part of s.parts)for(const axis of [0,1])assert.ok(part.rect[axis]>=box[axis]&&part.rect[axis+2]<=box[axis+2]);
   assert.deepEqual([Math.min(...s.parts.map(v=>v.rect[0])),Math.min(...s.parts.map(v=>v.rect[1])),Math.max(...s.parts.map(v=>v.rect[2])),Math.max(...s.parts.map(v=>v.rect[3]))],box,'raw extremes restored exactly');
   for(const axis of [0,1]){
    const seams=rects=>[...new Set(rects.flatMap(r=>[r[axis],r[axis+2]]))].sort((a,b)=>a-b).slice(1,-1);
    assert.deepEqual(seams(s.parts.map(v=>v.rect)),seams(rs),'interior seams unchanged');
   }
  }
 }
});
test('200 seeds across every library kit and rectangle/L/T: validity, fit and attachment',()=>{
 const dir=pathToFileURL(input.root+'/static/twin/neighbourhood/kits/');
 for(const id of JSON.parse(readFileSync(new URL('index.json',dir))).kits){
  const kit=k.upgradeKit(JSON.parse(readFileSync(new URL(id+'.json',dir))));
  for(let seed=0;seed<200;seed++)for(const [shape,p] of shapes.slice(0,3).entries()){
   const s=k.houseFromKit(kit,p,seed),label=id+'/'+seed+'/'+shape;
   assert.deepEqual(s,k.houseFromKit(kit,p,seed));assert.deepEqual(k.houseSpecProblems(s),[],label);
   assert.ok(s.parts.every(v=>v.storeys<=s.parts[0].storeys),label+' storeys never outgrow main');
   for(let a=0;a<s.parts.length;a++)for(let b=0;b<a;b++)assert.ok(ov(s.parts[a].rect,s.parts[b].rect)<=.01,label+' overlap');
   const reached=new Set([0]);let change=true;while(change){change=false;for(let i=1;i<s.parts.length;i++)if(!reached.has(i)&&[...reached].some(j=>attached(s.parts[i].rect,s.parts[j].rect))){reached.add(i);change=true;}}
   assert.equal(reached.size,s.parts.length,label+' attached');
   const total=s.parts.reduce((n,v)=>n+ra(v.rect),0),target=polyArea(p);
   assert.ok(Math.abs(total-target)<=target*(shape?0.000001:k.AREA_TOLERANCE)+.01,label+' area '+total+'/'+target);
   if(!shape)assert.ok(Math.abs(s.parts.filter(v=>v.place==='front').reduce((n,v)=>n+v.rect[2]-v.rect[0],0)-44)<=.5,label+' frontage');
  }
 }
});
test('invented v2 composition resolves forward garage, mirror, raised wing and back ell',()=>{
 const v=k.upgradeKit(kit),roof=v.compositions[0].front[0].roof;
 const volume=(role,width,depth,setback=0,floor=0)=>({role,chance:1,width:[width,width],depth:[depth,depth],setback_ft:[setback,setback],storeys:[[role==='main'?2:1,1]],floor_ft:[floor,floor],roof});
 v.compositions=[{weight:1,mirror:0,front:[volume('garage',.3,1,-6),volume('main',.7,1)],back:[]}];
 const a=k.houseFromKit(v,fp,'v2');assert.equal(a.parts[1].rect[1],-21);assert.equal(a.parts[1].role,'garage');
 const shallow=k.houseFromKit(v,{width_ft:44,depth_ft:20},'v2');assert.equal(shallow.parts[1].rect[1],-14, 'depth-based forward clamp');
 v.compositions[0].mirror=1;const b=k.houseFromKit(v,fp,'v2');assert.equal(b.mirror,true);
 for(let i=0;i<a.parts.length;i++)assert.deepEqual(b.parts[i].rect,[-a.parts[i].rect[2],a.parts[i].rect[1],-a.parts[i].rect[0],a.parts[i].rect[3]]);
 v.compositions=[{weight:1,mirror:0,front:[volume('main',.65,.65),volume('wing',.35,1,0,4)],back:[{...volume('ell',1,.3),behind:0,align:[['centre',1]]}]}];
 const s=k.houseFromKit(v,fp,'raised');assert.equal(s.parts.find(v=>v.role==='wing').floor_ft,4);
 assert.equal(s.parts.find(v=>v.place==='back').rect[1],s.parts[0].rect[3]);
 for(const p of shapes.slice(1)){const s=k.houseFromKit(v,p,'map');assert.equal(s.parts.reduce((n,v)=>n+ra(v.rect),0),polyArea(p));}
 assert.ok(k.houseFromKit(v,fp,'old-object'));
});

test('v2 composition weights and mirror use their stable seed keys',()=>{
 const v=k.upgradeKit(kit),c=structuredClone(v.compositions[0]);c.front=c.front.filter(v=>v.role==='main');c.back=[];
 v.compositions=[{...structuredClone(c),weight:1,mirror:.3},{...structuredClone(c),weight:3,mirror:.8}];
 const counts=[0,0];for(let seed=0;seed<200;seed++){
  const s=k.houseFromKit(v,fp,seed),key=seed+'|'+v.id+'|';
  const index=k.choose([[0,1],[1,3]],key+'comp');assert.equal(s.composition,index);
  assert.equal(s.mirror,k.roll(key+'mirror')<v.compositions[index].mirror);counts[index]++;
 }
 assert.ok(counts[1]>counts[0]*2,JSON.stringify(counts));
});

test('map front arms choose the nearest forward volume and mirror their roles',()=>{
 const v=k.upgradeKit(kit),main=structuredClone(v.compositions[0].front[0]);main.width=[.4,.4];main.storeys=[[2,1]];
 const arm=role=>({...structuredClone(main),role,width:[.3,.3],setback_ft:[-6,-6],storeys:[[1,1]]});
 v.compositions=[{weight:1,mirror:0,front:[arm('wing'),main,arm('garage')],back:[]}];
 const a=k.houseFromKit(v,shapes[3],'arms');assert.equal(a.parts.find(p=>p.rect[0]===-30&&p.rect[2]===-15).role,'wing');
 assert.equal(a.parts.find(p=>p.rect[0]===15).role,'garage');
 v.compositions[0].mirror=1;const b=k.houseFromKit(v,shapes[3],'arms');
 assert.equal(b.parts.find(p=>p.rect[0]===-30&&p.rect[2]===-15).role,'garage');assert.equal(b.parts.find(p=>p.rect[0]===15).role,'wing');
});
test('all 26 library files validate and carry provenance', () => {
  const directory = pathToFileURL(input.root + '/static/twin/neighbourhood/kits/');
  const index = JSON.parse(readFileSync(new URL('index.json', directory), 'utf8'));
  assert.equal(index.kits.length, 26); assert.equal(new Set(index.kits).size, 26);
  assert.deepEqual(index.kits.slice(0, 4), ['ranch', 'dutch_colonial', 'craftsman', 'suburban_garage']);
  for (const id of index.kits) {
    const library = JSON.parse(readFileSync(new URL(id + '.json', directory), 'utf8'));
    assert.equal(library.id, id); assert.equal(library.version, 2, id + ' native v2'); assert.deepEqual(k.kitProblems(library), [], id);
    assert.equal(library.source.kind, 'library');
    assert.ok(library.source.era?.trim(), id + ' era'); assert.ok(library.source.notes?.trim(), id + ' notes');
  }
});

// Modal resolved massing, rather than JSON spelling, must distinguish the styles.
// No allowed pairs: the library idioms can all be expressed distinctly in v2.
const allowedStructurePairs = new Map();
test('library massing is distinct across 60 resolved seeds and follows the style idioms',()=>{
 const dir=pathToFileURL(input.root+'/static/twin/neighbourhood/kits/'),modes=new Map(),all=new Map();
 for(const id of JSON.parse(readFileSync(new URL('index.json',dir))).kits){
  const kit=JSON.parse(readFileSync(new URL(id+'.json',dir))),counts=new Map(),specs=[];
  assert.equal(kit.version,2,id);assert.deepEqual(k.kitProblems(kit),[],id);
  assert.ok(kit.compositions.some(c=>c.front.length+(c.back?.length||0)>=2)||id==='modern_box',id+' multi-volume option');
  for(const c of kit.compositions)assert.equal(c.mirror,['cape_cod','colonial','georgian_brick','foursquare'].includes(id)?0:.5,id+' mirror');
  for(let seed=0;seed<60;seed++){
   const s=k.houseFromKit(kit,{width_ft:44,depth_ft:32},seed);specs.push(s);
   assert.deepEqual(k.houseSpecProblems(s),[],id+'/'+seed);
   const structure=JSON.stringify(s.parts.map(v=>[v.role,v.storeys,v.floor_ft>0,v.roof.form,Math.sign(v.rect[1]-s.parts[0].rect[1])]));
   counts.set(structure,(counts.get(structure)||0)+1);
  }
  const mode=[...counts].sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0]))[0][0];
  for(const [other,structure]of modes)if(mode===structure)assert.ok(allowedStructurePairs.has([other,id].sort().join('/')),other+' and '+id+' share '+mode);
  modes.set(id,mode);all.set(id,specs);
 }
 const every=(id,check)=>all.get(id).forEach((s,i)=>assert.ok(check(s,s.parts[0]),id+'/'+i+' idiom'));
 const some=(id,check)=>assert.ok(all.get(id).some(s=>check(s,s.parts[0])),id+' variant');
 const forward=(p,m)=>p.rect[1]<m.rect[1];
 every('ranch',(s,m)=>m.storeys===1&&m.roof.ridge==='along');
 some('ranch',(s,m)=>s.parts.some(v=>v.role==='garage'&&forward(v,m)));
 some('ranch',(s,m)=>s.parts.some(v=>v.role==='garage'&&v.side_entry&&v.rect[1]===m.rect[1]));
 every('raised_ranch',(s,m)=>m.floor_ft>=3&&s.parts.some(v=>v.role==='garage'&&v.floor_ft===0));
 every('split_level',(s,m)=>m.storeys===2&&s.parts.some(v=>v.role==='wing'&&v.storeys===1&&v.floor_ft>=3));
 every('cape_cod',(s,m)=>m.storeys===1.5);some('cape_cod',s=>s.parts.some(v=>v.role==='connector'));
 every('colonial',(s,m)=>m.storeys===2&&s.parts.some(v=>v.role==='wing'&&v.storeys<=1.5&&v.rect[1]>m.rect[1]));
 some('georgian_brick',(s,m)=>{const wings=s.parts.filter(v=>v.role==='wing');return wings.length===2&&wings.every(v=>v.storeys===1&&v.rect[1]>m.rect[1])&&wings[0].rect[2]<=m.rect[0]&&wings[1].rect[0]>=m.rect[2];});
 every('dutch_colonial',(s,m)=>m.roof.form==='gambrel'&&m.roof.ridge==='along');
 every('saltbox',(s,m)=>m.roof.form==='saltbox');some('saltbox',s=>s.parts.some(v=>v.role==='ell'&&v.place==='back'&&v.roof.form==='shed'));
 every('farmhouse',(s,m)=>m.storeys===2&&s.parts.some(v=>v.role==='ell'&&[1,1.5].includes(v.storeys)));
 every('contemporary_farmhouse',(s,m)=>m.storeys===2&&s.cladding.lower==='board_and_batten'&&s.parts.some(v=>['wing','garage'].includes(v.role)&&v.storeys===1&&v.rect[1]>m.rect[1]));
 every('craftsman',(s,m)=>m.storeys===1.5&&m.roof.ridge==='across');
 every('bungalow',(s,m)=>[1,1.5].includes(m.storeys)&&m.roof.ridge==='across');some('bungalow',s=>s.parts.some(v=>v.role==='ell'&&v.place==='back'));
 every('foursquare',(s,m)=>m.storeys===2&&m.roof.form==='hip');
 every('modern_prairie',(s,m)=>m.storeys===2&&m.roof.form==='gable'&&m.roof.ridge==='across'&&m.roof.pitch>=3.5&&m.roof.pitch<=4.5&&m.roof.eave_ft>=2.5&&s.parts.some(v=>v.role==='wing'&&v.storeys===1&&v.roof.form==='hip'&&v.roof.pitch<=3.5&&v.roof.eave_ft>=2.5)&&!s.chimney&&!s.dormers);
 every('prairie',(s,m)=>m.storeys===2&&s.parts.filter(v=>v.role==='wing').length===2&&s.parts.every(v=>v.roof.form==='hip'&&v.roof.pitch<=4));
 every('mid_century',(s,m)=>m.storeys===1&&s.parts.some(v=>v.role==='garage'&&v.rect[1]<=m.rect[1]));
 every('minimal_traditional',(s,m)=>m.storeys===1&&s.parts.some(v=>v.role==='projection'&&forward(v,m)&&v.roof.ridge==='across'));
 every('modern_box',(s,m)=>m.storeys===2&&['flat','shed'].includes(m.roof.form));
 every('neo_traditional',(s,m)=>m.storeys===2&&s.parts.some(v=>v.role==='projection'&&forward(v,m)&&v.roof.ridge==='across')&&s.parts.some(v=>v.role==='garage'&&(forward(v,m)||v.side_entry)));
 every('suburban_1990s',(s,m)=>m.storeys===2&&s.parts.some(v=>v.role==='garage'&&(forward(v,m)||v.side_entry)));
 some('suburban_1990s',s=>s.garage?.doors===2);
 every('suburban_garage',(s,m)=>s.parts.filter(v=>v.role==='garage').every(v=>forward(v,m)));some('suburban_garage',s=>s.parts.some(v=>v.role==='garage'));
 every('transitional',(s,m)=>m.storeys===2&&m.roof.form==='hip'&&m.roof.pitch<=5&&s.parts.some(v=>v.role==='projection'&&v.storeys===2&&forward(v,m))&&s.parts.some(v=>v.role==='garage'&&v.storeys===1&&v.roof.form==='hip'&&forward(v,m))&&['lap_siding_smooth','stone'].includes(s.cladding.lower)&&s.cladding.upper==='board_and_batten'&&!s.chimney&&!s.dormers);
 every('pueblo',(s,m)=>s.parts.every(v=>v.roof.form==='flat')&&s.parts.some(v=>v.storeys!==m.storeys)&&s.parts.some(v=>forward(v,m))&&s.parts.some(v=>v.rect[1]>m.rect[1]));
 every('spanish_revival',(s,m)=>m.storeys===1&&s.roof_material==='clay_tile'&&s.parts.some(v=>v.role==='wing'&&forward(v,m)));
 every('shingle_cottage',(s,m)=>['gambrel','gable'].includes(m.roof.form)&&s.parts.some(v=>v.role==='wing'&&v.storeys!==m.storeys));
 every('tudor_revival',(s,m)=>m.roof.pitch>=9&&s.parts.some(v=>v.role==='projection'&&forward(v,m)&&v.roof.ridge==='across'&&v.roof.pitch>=9));
});

test('the sample kit validates', () => assert.deepEqual(k.kitProblems(kit), []));
test('rectangle carving drops oversized strips and caps front/back depth', () => {
  const main={role:'main',rect:[-22,-16,22,16]},part=(side,rect)=>({role:'wing',side,rect});
  const original=[main,part('left',[-22,-16,2,16])];
  assert.equal(k.carvedParts(original).length,1,'more than half the width is dropped');
  assert.deepEqual(original[0].rect,[-22,-16,22,16],'input remains the map box');
  const blocks=k.carvedParts([main,part('front',[-6,-16,6,8]),part('back',[-6,-8,6,16])]);
  assert.equal(blocks.length,2,'opposing strips that leave less than half depth are dropped');
  assert.deepEqual(blocks[0].rect,[-22,-4.800000000000001,22,16]);
  assert.equal(blocks[1].rect[3]-blocks[1].rect[1],32*.35);
});
test('resolved specs reject overlapping solid parts', () => {
  const s=k.houseFromKit(kit,fp,'overlap');s.parts=[s.parts[0]];s.garage=null;
  const part={...structuredClone(s.parts[0]),role:'wing',side:'front-left',rect:[-22,-15,-8,-6]};
  s.parts.push(part,{...part,side:'front',rect:[-18,-15,-4,-6]});
  assert.ok(k.houseSpecProblems(s).includes('parts overlap'));
});
test('kit problems are named per part', () => {
  const cases = {
    'version': x => { x.version = 3; },
    'id': x => { x.id = 'Cape Cod'; },
    'source': x => { x.source = {kind: 'web'}; },
    'main.storeys': x => { x.main.storeys = [[4, 1]]; },
    'main.roof.form': x => { x.main.roof.form = [['mansard', 1]]; },
    'main.roof.pitch': x => { x.main.roof.pitch = [12, 10]; },
    'parts.0.side': x => { x.parts[0].side = [['left', 0]]; },
    'parts.1.size': x => { x.parts[1].width = [0, 0.5]; },
    'parts.2.role': x => { x.parts[2].role = 'tower'; },
    'cladding': x => { x.cladding.lower = [['vinyl', 1]]; },
    'roof_material': x => { x.roof_material = [['thatch', 1]]; },
    'openings.window': x => { x.openings.window.shutters = 2; },
    'openings.door': x => { x.openings.door.style = []; },
    'openings.garage': x => { x.openings.garage.doors = [[4, 1]]; },
    'features.chimney': x => { x.features.chimney.place = [['roof', 1]]; },
    'features.porch': x => { x.features.porch.depth_ft = [1, 2]; },
    'features.dormers': x => { x.features.dormers.form = [['eyebrow', 1]]; },
    'palette': x => { x.palette.walls = ['beige']; },
  };
  for (const [part, spoil] of Object.entries(cases)) {
    const x = structuredClone(kit); spoil(x); assert.deepEqual(k.kitProblems(x), [part], part);
  }
  assert.deepEqual(k.kitProblems(null), ['not an object']);
});
test('v2 kits: the upgraded sample validates and keeps shared fields', () => {
  const v2 = k.upgradeKit(kit);
  assert.equal(v2.version, k.KIT_VERSION); assert.equal(v2.version, 2);
  assert.deepEqual(k.kitProblems(v2), []);
  assert.equal(kit.version, 1, 'upgrade copies'); assert.equal(k.upgradeKit(v2), v2, 'v2 passes through');
  assert.ok(!('main' in v2) && !('parts' in v2));
  const [c] = v2.compositions;
  // Garage offered left or right -> one row beside the main, mirrored half the time.
  assert.deepEqual(c.front.map(v => v.role), ['main', 'garage']); assert.equal(c.mirror, 0.5);
  assert.deepEqual(c.front[1].setback_ft, [0, 0], 'a deep side garage stays on the main face');
  assert.equal(c.front[1].side_entry, 0);
  // The ell (back-left or back-right) sits behind the main; the porch part folds into features.
  assert.deepEqual(c.back.map(v => [v.role, v.behind]), [['ell', 0]]);
  assert.deepEqual(c.back[0].align, [['left', 1], ['right', 1]]);
  assert.equal(v2.features.porch.chance, 0.4);
  assert.deepEqual(v2.palette, kit.palette); assert.deepEqual(v2.openings, kit.openings);
});
test('v2 upgrade: front parts stand forward, shallow side parts set back, left-only stays left', () => {
  const x = structuredClone(kit);
  x.parts = [{...kit.parts[0], side: [['front-left', 1]], depth: [0.3, 0.4]},
    {...kit.parts[2], role: 'wing', side: [['right', 1]], depth: [0.4, 0.5]}];
  const c = k.upgradeKit(x).compositions[0];
  assert.deepEqual(c.front.map(v => v.role), ['garage', 'main', 'wing']); assert.equal(c.mirror, 0);
  assert.deepEqual(c.front[0].setback_ft, [-6, -2]); assert.deepEqual(c.front[2].setback_ft, [2, 6]);
  assert.deepEqual(c.back, []);
});
test('v2 every library kit upgrades to a valid composition', () => {
  const directory = pathToFileURL(input.root + '/static/twin/neighbourhood/kits/');
  for (const id of JSON.parse(readFileSync(new URL('index.json', directory), 'utf8')).kits) {
    const v2 = k.upgradeKit(JSON.parse(readFileSync(new URL(id + '.json', directory), 'utf8')));
    assert.deepEqual(k.kitProblems(v2), [], id);
  }
});
test('v2 composition problems are named per volume', () => {
  const base = k.upgradeKit(kit);
  const cases = {
    'compositions': x => { x.compositions = []; },
    'compositions.0.weight': x => { x.compositions[0].weight = 0; },
    'compositions.0.mirror': x => { x.compositions[0].mirror = 2; },
    'compositions.0.volumes': x => { x.compositions[0].back.push(...Array(2).fill(x.compositions[0].back[0])); },
    'compositions.0.front.1.role': x => { x.compositions[0].front[1].role = 'tower'; },
    'compositions.0.front.1.width': x => { x.compositions[0].front[1].width = [0, 0.4]; },
    'compositions.0.front.1.setback_ft': x => { x.compositions[0].front[1].setback_ft = [-20, 0]; },
    'compositions.0.front.1.depth': x => { x.compositions[0].front[1].depth = [0.5, 1.5]; },
    'compositions.0.front.1.floor_ft': x => { x.compositions[0].front[1].floor_ft = [0, 8]; },
    'compositions.0.front.1.side_entry': x => { x.compositions[0].front[1].side_entry = 1.5; },
    'compositions.0.front.0.side_entry': x => { x.compositions[0].front[0].side_entry = 0.5; },
    'compositions.0.back.0.align': x => { x.compositions[0].back[0].align = [['middle', 1]]; },
    'compositions.0.back.0.behind': x => { x.compositions[0].back[0].behind = 5; },
    'compositions.0.back.0.width': x => { x.compositions[0].back[0].width = [0.1, 0.5]; },
    'compositions.0.main': x => { x.compositions[0].front[0].setback_ft = [-2, 0]; },
    'compositions.0.front.1.roof.form': x => { x.compositions[0].front[1].roof.form = [['mansard', 1]]; },
  };
  for (const [part, spoil] of Object.entries(cases)) {
    const x = structuredClone(base); spoil(x); assert.deepEqual(k.kitProblems(x), [part], part);
  }
  const two = structuredClone(base); two.compositions[0].front[1].role = 'main'; delete two.compositions[0].front[1].side_entry;
  assert.deepEqual(k.kitProblems(two), ['compositions.0.main'], 'exactly one main');
  const nomain = structuredClone(base); nomain.compositions[0].front[0].chance = 0.5;
  assert.deepEqual(k.kitProblems(nomain), ['compositions.0.main'], 'the main always appears');
});
test('a porch part needs no roof; other parts do', () => {
  const x = structuredClone(kit); delete x.parts[1].roof; assert.deepEqual(k.kitProblems(x), []);
  delete x.parts[0].roof; assert.deepEqual(k.kitProblems(x), ['parts.0.roof']);
});
test('mixes name known kits once with positive weights', () => {
  assert.deepEqual(k.mixProblems([{kit: 'cape_cod', weight: 2}, {kit: 'ranch', weight: 1}], ['cape_cod', 'ranch']), []);
  assert.deepEqual(k.mixProblems([], ['ranch']), ['empty']);
  assert.deepEqual(k.mixProblems([{kit: 'ranch', weight: 0}, {kit: 'ranch', weight: 1}, {kit: 'tudor', weight: 1}], ['ranch']),
    ['weight 0', 'duplicate 1', 'kit 2']);
});
test('choose honours weights and never picks a zero weight', () => {
  const counts = {a: 0, b: 0, c: 0};
  for (let i = 0; i < 4000; i++) counts[k.choose([['a', 3], ['b', 1], ['c', 0]], 'w' + i)]++;
  assert.equal(counts.c, 0);
  assert.ok(counts.a / counts.b > 2.4 && counts.a / counts.b < 3.7, JSON.stringify(counts));
  const lots = {cape_cod: 0, ranch: 0};
  for (let i = 0; i < 2000; i++) lots[k.kitForLot([{kit: 'cape_cod', weight: 1}, {kit: 'ranch', weight: 1}], 'lot' + i)]++;
  assert.ok(lots.cape_cod > 850 && lots.ranch > 850, JSON.stringify(lots));
});
test('houseFromKit is deterministic per seed and valid', () => {
  const a = k.houseFromKit(kit, fp, 'lot-7'), b = k.houseFromKit(structuredClone(kit), {...fp}, 'lot-7');
  assert.deepEqual(a, b);
  assert.deepEqual(Object.keys(a).sort(), [...k.HOUSE_SPEC_FIELDS].sort());
  assert.deepEqual(k.houseSpecProblems(a), []);
  assert.equal(a.parts[0].role, 'main'); assert.equal(a.parts[0].rect[1], -15);
});
test('one kit yields many distinct houses, all valid and inside the footprint', () => {
  const seen = new Set(), roles = new Set(), extras = {garage: 0, chimney: 0, dormers: 0, shutters: 0};
  for (let i = 0; i < 200; i++) {
    const s = k.houseFromKit(kit, {width_ft: 36 + i % 20, depth_ft: 26 + i % 9}, 'lot-' + i);
    assert.deepEqual(k.houseSpecProblems(s), [], 'lot-' + i);
    assert.ok(s.parts.length <= 1 + k.MAX_PARTS);
    assert.ok(s.parts.every(p=>['front','back','map'].includes(p.place)), 'volume places');
    for (const p of s.parts.slice(1)) {
      roles.add(p.role);
      assert.ok(p.storeys <= s.parts[0].storeys, 'a part never outgrows the main block');
      if (p.role === 'porch') assert.ok(p.side.startsWith('front') && p.roof === null);
    }
    if (s.garage) { extras.garage++; const w = s.garage.part === null ? s.width_ft : s.parts[s.garage.part].rect[2] - s.parts[s.garage.part].rect[0];
      assert.ok(w >= s.garage.doors * s.garage.width_ft + (s.garage.doors + 1) * 2, 'garage doors fit their wall'); }
    if (s.chimney) extras.chimney++;
    if (s.dormers) extras.dormers++;
    if (s.windows.shutters) extras.shutters++;
    if (s.porch) assert.ok(!s.parts.some(p => p.role === 'porch'), 'porch feature only without a porch part');
    seen.add(JSON.stringify([s.parts.map(p => [p.role, p.side, p.storeys, p.roof?.pitch]), s.cladding.lower, s.colours.wall,
      s.windows.grid, !!s.chimney, !!s.dormers]));
  }
  assert.ok(seen.size >= 150, 'distinct houses ' + seen.size);
  assert.deepEqual([...roles].sort(), ['ell', 'garage']);
  for (const [name, n] of Object.entries(extras)) assert.ok(n > 20 && n < 190, name + ' ' + n);
});
test('chance 0 and 1 are exact', () => {
  const x = structuredClone(kit);
  x.features.chimney.chance = 0; x.openings.window.shutters = 1; x.parts[0].chance = 1; x.main.storeys = [[1, 1]];
  x.features.dormers.chance = 0;
  for (let i = 0; i < 50; i++) {
    const s = k.houseFromKit(x, fp, i);
    assert.equal(s.chimney, null); assert.ok(s.windows.shutters); assert.equal(s.dormers, null);
    assert.equal(s.parts[1].role, 'garage');
  }
});
test('a half storey always gets dormers', () => {
  const x = structuredClone(kit); x.main.storeys = [[1.5, 1]]; x.features.dormers.chance = 0;
  for (let i = 0; i < 20; i++) assert.ok(k.houseFromKit(x, fp, i).dormers);
});
test('a split cladding picks an upper; none repeats the lower', () => {
  const x = structuredClone(kit); x.cladding = {lower: [['brick', 1]], upper: [['lap_siding', 1]], split: [['sill', 1]], front_only: 1};
  assert.deepEqual(k.kitProblems(x), []);
  const s = k.houseFromKit(x, fp, 1); assert.deepEqual(s.cladding, {lower: 'brick', upper: 'lap_siding', split: 'sill', front_only: true});
  x.cladding.split = [['none', 1]]; assert.equal(k.houseFromKit(x, fp, 1).cladding.upper, 'brick');
});
test('a tiny footprint gets no house', () => {
  assert.equal(k.houseFromKit(kit, {width_ft: 10, depth_ft: 30}, 1), null);
});
test('colours jitter within the kit range', () => {
  const one = structuredClone(kit); one.palette.walls = ['#e8e4da'];
  const seen = new Set();
  for (let i = 0; i < 100; i++) {
    const c = k.houseFromKit(one, fp, i).colours.wall; seen.add(c);
    assert.match(c, /^#[0-9a-f]{6}$/);
    for (const [j, base] of [[1, 0xe8], [3, 0xe4], [5, 0xda]].map(([j, b]) => [j, b]))
      assert.ok(Math.abs(parseInt(c.slice(j, j + 2), 16) - base) <= Math.ceil(base * 0.06), c);
  }
  assert.ok(seen.size > 20, 'jitter varies one colour ' + seen.size);
  const x = structuredClone(kit); x.palette.walls = ['#e8e4da']; x.palette.jitter = 0;
  assert.equal(k.houseFromKit(x, fp, 3).colours.wall, '#e8e4da');
});

test('resolved floor offsets, side entries and overlaps include the main',()=>{
 const base=k.houseFromKit(kit,fp,'validation');
 for(const change of [s=>s.parts[0].floor_ft=7,s=>s.parts[0].side_entry=true]){
  const s=structuredClone(base);change(s);assert.ok(k.houseSpecProblems(s).includes('parts'));
 }
 const s=structuredClone(base);s.parts=[s.parts[0],{...structuredClone(s.parts[0]),role:'connector'}];s.garage=null;
 assert.ok(k.houseSpecProblems(s).includes('parts overlap'));
});
test('spec problems are named', () => {
  const s = k.houseFromKit(kit, fp, 'lot-7');
  const cases = {
    parts: x => { x.parts[0].rect = [-40, -15, 22, 15]; },
    cladding: x => { x.cladding.upper = 'vinyl'; },
    windows: x => { x.windows.shutters = 'fake'; },
    colours: x => { x.colours.door = 'red'; },
    garage: x => { x.garage={part:0,doors:1,width_ft:9,style:'panel'}; },
  };
  for (const [part, spoil] of Object.entries(cases)) {
    const x = structuredClone(s); spoil(x); assert.deepEqual(k.houseSpecProblems(x), [part], part);
  }
});
if (failed) { console.log(failed + ' failed'); process.exit(1); }
"""


def main():
    code, out = run_node(DRIVER, {'root': ROOT.as_posix(), 'kit': cape()})
    print(out)
    if code is None:
        return 0
    return code


if __name__ == '__main__':
    sys.exit(main())
