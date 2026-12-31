"""Which walls of an edited street house are outside walls, and on which face.

Run from chauffeur/: python tests/test_twin_neighbourhood_template_marks_js.py
A wall nobody touched keeps its marks, whatever else was edited, on every plan.
Everything else is worked out from the finished house, so a house saved, opened
again and edited further equals the same house drawn in one go. And every outside
wall of every floor, moved two feet in and out, leaves no hole. Parts run side
by side. --part K runs one of them. --root DIR takes the page code from elsewhere.
"""
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
import twin_street_edits as E
import test_twin_neighbourhood_template_wings_js as W

SWEEPS = 6  # parts for the 42 plans; one more for each group of rooms
SHIFT = [0, 0]  # how far the save moved the house, to keep it in the middle
HERE = lambda p: [p[i] + SHIFT[i] for i in (0, 1)]
BOX = lambda x0, y0, x1, y1: [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def on(wall, p, level):
    a, c = wall['from'], wall['to']
    return wall['level'] == level and wall.get('kind') != 'separator' and math.dist(p, clamp(a, c, p)) < .4


def clamp(a, c, p):
    d = [c[i] - a[i] for i in (0, 1)]
    t = max(0, min(1, sum((p[i] - a[i]) * d[i] for i in (0, 1)) / (d[0] ** 2 + d[1] ** 2)))
    return [a[i] + d[i] * t for i in (0, 1)]


def room(polygon, level='main'):
    return lambda b, m: dict(op='draw_room', level=level, polygon=[HERE(p) for p in polygon])


def wall(a, c, level='main'):
    return lambda b, m: dict(op='add_wall', level=level, **{'from': HERE(a), 'to': HERE(c)})


def roof(p, level='main'):
    """A roof over the room around this point."""
    return lambda b, m: dict(op='roof_over', pitch=4, overhang=1, rooms=[next(
        r['id'] for r in m['rooms'] if r['level'] == level and W.within(r['polygon'], HERE(p)))])


def delete(p, level='main'):
    return lambda b, m: dict(op='delete', id=next(w['id'] for w in b['walls'] if on(w, HERE(p), level)))


def corner(m, p, level='main'):
    near = sorted((math.dist(j['at'], HERE(p)), j['id']) for j in m['joints'] if j['level'] == level)
    assert near[0][0] < .4, (p, near[0])
    return near[0][1]


def move(*pairs):
    return lambda b, m: dict(op='move_joints', joints=[dict(joint=corner(m, p), to=HERE(q)) for p, q in pairs])


def join(p):
    return lambda b, m: dict(op='delete', id=corner(m, p))


WING = W.WING
FLUSH = BOX(32.65, -18.7, 42.65, -8.7)
# name: (plan, before the first save, after it, the same house in one go or None
# for the same steps). Every step finds its walls by where they stand.
AGAIN = {
    'a roof on the wing': ('colonial_c', [room(WING)], [roof([37, -2])], None),
    'a lone wall moved inside': ('colonial_c', [wall([34.65, 0], [42.65, 0])],
                                 [move(([34.65, 0], [18, 0]), ([42.65, 0], [26, 0]))], None),
    'a wall turned round': ('colonial_c', [room(WING), roof([37, -2])],
                            [delete([37, -6]), delete([37, 2]), move(([42.65, -6], [42.65, 2]), ([42.65, 2], [42.65, -6])),
                             wall([32.65, -6], [42.65, -6]), wall([42.65, 2], [32.65, 2])], None),
    'two walls joined': ('colonial_c', [room(FLUSH)], [delete([32.65, -13]), join([32.65, -18.7])],
                         [room(FLUSH), delete([32.65, -13]), delete([20, -18.7]), delete([37, -18.7]), wall([11.85, -18.7], [42.65, -18.7])]),
}
UP_FARM, UP_PRAIRIE = BOX(-11.525, -22, -5.625, -10), BOX(2.5, -18, 14, -4)
# name: (plan, steps, level, the room, has it a roof, a point on a wall inside it)
ROOMS = {
    'a roofed wing': ('colonial_c', [room(WING), roof([37, -2])], 'main', WING, True, None),
    'a roofed inside corner': ('colonial_c', [room(BOX(1.85, -18.7, 11.85, -11.7)), roof([6, -15])], 'main', BOX(1.85, -18.7, 11.85, -11.7), True, None),
    'an open room over a lower roof': ('farmhouse_a', [room(UP_FARM, 'upper'), wall([-11.525, -16], [-5.625, -16], 'upper')], 'upper', UP_FARM, False, [-8.5, -16]),
    'another over a lower roof': ('modern_prairie_a', [room(UP_PRAIRIE, 'upper')], 'upper', UP_PRAIRIE, False, None),
    'an open wing': ('colonial_c', [room(WING)], 'main', WING, False, None),
}
GROUPS = [('again', list(AGAIN)), ('rooms', list(ROOMS)[:2]), ('rooms', list(ROOMS)[2:4]), ('rooms', list(ROOMS)[4:])]

MOVERS = 8  # parts for the moved walls of the 42 plans
# plan, wall that moves, by, wall to look at: an outside wall before and after.
# The roof of the bungalow's dormer comes forward with the wall below, and its new
# front hides the old one, which the far house then leaves out.
BAKED = [('transitional_a', 'upper-w6', 2, 'upper-w6'), ('transitional_d', 'upper-w5', 2, 'upper-w5'), ('craftsman_b', 'upper-w0', 2, 'upper-w0'),
         ('shingle_cottage_b', 'upper-w2', 2, 'upper-w2'), ('shingle_cottage_b', 'upper-w2', -2, 'upper-w2'),
         ('foursquare_a', 'upper-w1', 2, 'front-dormer-w0'), ('bungalow_a', 'main-w0', -2, 'front-dormer-w0'),
         ('contemporary_farmhouse_b', 'main-w1', -2, 'upper-w1'), ('split_level_b', 'garage-w1', -2, 'garage-w1-1')]

HEAD, TAIL = W.DRIVER.split('for(const {base,opened,edited,name,faces,painted}of input.rows)try{')[0], W.DRIVER[W.DRIVER.index('function onLine('):].split('process.exitCode')[0]
DRIVER = HEAD + r"""
const {stretchPlan,axisLimit}=await import(file('static/twin/neighbourhood/templates.js'));
const {writeFileSync}=await import('node:fs');
const marks=w=>[!!w.exterior,w.outside_faces??null],solid=w=>w.kind!=='separator';
const test=async(name,fn)=>{try{await fn();console.log('OK '+name);}catch(e){failed++;console.log('FAIL '+name+': '+(e.stack||e.message).slice(0,1400));}};
// The finished faces of a wall, as directions on the plan: up to two, each
// pointing out. The outline says which one when the wall does not.
const right=w=>{const n=length(w);return [(w.to[1]-w.from[1])/n,(w.from[0]-w.to[0])/n];};
const faces=(b,w)=>{
 if(!w.exterior)return [];const n=right(w),outline=b.levels.find(l=>l.id===w.level).outline,m=w.from.map((v,k)=>(v+w.to[k])/2+n[k]*.1);
 return (w.outside_faces||[outline?.length&&inside(outline,m)?'left':'right']).map(f=>n.map(v=>Math.round(f==='right'?v:-v)).join()).sort();
};
// Foot by foot: the same wall at the same place, seen from the same sides.
function sameWalls(a,b,where){
 for(const [p,q]of [[a,b],[b,a]])for(const w of p.walls.filter(solid))for(let u=.7;u<length(w)-.6;u++){
  const at=point(w,u),twin=q.walls.filter(v=>solid(v)&&v.level===w.level&&near(at,v)<.4&&Math.abs((v.to[0]-v.from[0])*(w.to[1]-w.from[1])-(v.to[1]-v.from[1])*(w.to[0]-w.from[0]))<.1*length(v)*length(w));
  assert.ok(twin.length,where+': no wall at '+at+' for '+w.id);
  assert.ok(twin.some(v=>JSON.stringify(faces(p,w))===JSON.stringify(faces(q,v))),where+': '+w.id+' at '+at.map(v=>v.toFixed(1))+' shows '+JSON.stringify(faces(p,w))+', '+twin.map(v=>v.id+' '+JSON.stringify(faces(q,v))));
 }
}
function near(p,w){const d=w.to.map((v,k)=>v-w.from[k]),n=d[0]*d[0]+d[1]*d[1],s=Math.max(0,Math.min(1,((p[0]-w.from[0])*d[0]+(p[1]-w.from[1])*d[1])/n));return Math.hypot(...p.map((v,k)=>v-w.from[k]-s*d[k]));}
// Nothing that nobody touched may change, and nothing may vanish from the street.
let shown=0;
for(const {base,edits}of input.sweep||[])await test(base.id,async()=>{
 const first=base.plan.buildings[0],shipped=input.bake&&await build(base);
 // The editor opens each outside wall with its siding where the street has it.
 // Half is enough: it cuts a wall under some dormer roofs a little lower. The
 // dormer of prairie_a is left out: it opens under another roof altogether.
 if(shipped){
  const o=structuredClone(edits[0].opened),b=o.buildings[0],bare=[];b.id=base.id;o.neighbourhoodType={id:base.id,template:base.id};
  const bake=await bakeType(o,kit,'high');let looked=0;
  try{
   const parts=nearParts(bake);
   for(const w of b.walls){
    const v=first.walls.find(v=>v.id===w.id);if(!v?.exterior||!solid(v)||Math.abs(length(v)-length(w))>.5||base.id==='prairie_a'&&v.level==='front-dormer')continue;
    const out=faces(first,v),n=right(v);
    for(const side of ['left','right'].filter(s=>out.includes(n.map(k=>Math.round(s==='right'?k:-k)).join())))for(const spot of columns(b,w)){
     const was=surface(shipped.near,v,side,spot),now=surface(parts,w,side,spot);if(was<.5)continue;
     looked++;if(now<Math.min(was,1)*.5)bare.push(`${w.id} ${side} at ${spot[0].toFixed(1)}: ${now.toFixed(2)}, was ${was.toFixed(2)}`);
    }
   }
  }finally{bake.dispose();}
  assert.ok(looked>10,'opened spots: '+looked);assert.deepEqual(bare.slice(0,6),[],'opened');
 }
 for(const {name,opened,edited}of edits){
  const {template:t}=templateFromEdit(base,opened,edited),b=t.plan.buildings[0];
  assert.deepEqual(b.walls.map(w=>[w.id,w.from,w.to,...marks(w)]),first.walls.map(w=>[w.id,w.from,w.to,...marks(w)]),name);
  if(!shipped)continue;
  const house=await build(t),wrong=[];
  for(const w of first.walls.filter(solid)){
   const spots=columns(b,w);
   for(const kind of ['near','far'])for(const side of ['left','right'])for(const spot of spots){
    const was=surface(shipped[kind],w,side,spot),now=surface(house[kind],w,side,spot);if(was>.5)shown++;
    if(now<Math.min(was,1)-.03)wrong.push(`${kind} ${w.id} ${side} at ${spot[0].toFixed(1)}: ${now.toFixed(2)}, was ${was.toFixed(2)}`);
   }
  }
  assert.deepEqual(wrong.slice(0,6),[],name);
 }
});
if(input.sweep)assert.ok(!input.bake||shown>500,'spots seen: '+shown);
// The first save of each house that is opened again.
if(input.output)writeFileSync(input.output,JSON.stringify((input.first||[]).map(({name,base,opened,edited})=>({name,template:templateFromEdit(base,opened,edited).template}))));
for(const {name,saved,opened,later,base,start,whole}of input.again||[])await test(name,async()=>{
 assert.deepEqual(templateFromEdit(saved,opened,structuredClone(opened)),{template:saved,notes:[]},'saved again');
 const painted=structuredClone(opened);painted.buildings[0].materials.siding={...painted.buildings[0].materials.siding,color:'#123456'};
 assert.deepEqual(templateFromEdit(saved,opened,painted).template.plan.buildings[0].walls,saved.plan.buildings[0].walls,'painted after opening it again');
 const two=templateFromEdit(saved,opened,later).template,one=templateFromEdit(base,start,whole).template;
 for(const t of [two,one])assert.deepEqual(templateProblems(t),[]);
 for(const key of ['frontage_ft','depth_ft'])assert.ok(Math.abs(two[key]-one[key])<.02,`${key}: ${two[key]} and ${one[key]}`);
 sameWalls(two.plan.buildings[0],one.plan.buildings[0],name);
});
// A plain box with a wing along its whole right side, under roofs of any height.
if(input.again)await test('roofs over a wing',async()=>{
 const wall=(id,from,to,height=9)=>({id,level:'main',from,to,height,thickness:.5,exterior:true}),ring=(p,...a)=>p.map((v,i)=>wall('w'+i,v,p[(i+1)%p.length],...a));
 const box=[[-10,-10],[10,-10],[10,10],[-10,10]],level=(id,elevation,ceiling,outline)=>({id,elevation,ceiling,outline});
 const flat=(id,rect,plate)=>({id,level:'main',kind:'flat',pitch:0,rect,...plate===undefined?{}:{plate}});
 const plan=height=>({schema:'chauffeur.twin.plan/2',units:'ft',buildings:[{id:'house',name:'House',position:[0,0],rotation:0,levels:[level('main',0,height,box)],
  walls:ring(box,height),openings:[],roof:{sections:[flat('roof',[-10,-10,10,10],height)],extensions:[]},materials:{siding:{id:'lap_siding_white',color:'#ffffff'}}}]});
 const shared=(height,roof,change=()=>{})=>{
  const opened=plan(height),base={version:1,id:'box',class:'rectangle',frontage_ft:20,depth_ft:20,max_stretch:.25,elastic:{x:[[-9,9]],y:[[-9,9]]},optional:[],source:{kind:'owner',licence:'own',era:2000},plan:structuredClone(opened)};
  const edited=structuredClone(opened),b=edited.buildings[0];
  for(const [id,from,to]of [['n0',[10,-10],[18,-10]],['n1',[18,-10],[18,10]],['n2',[18,10],[10,10]]])b.walls.push({...wall(id,from,to),exterior:false});
  if(roof)b.roof.sections.push({...flat('wing',[10,-10,18,10],roof.plate),pitch_source:'default'});change(b);
  const {plan:made}=templateFromEdit(base,opened,edited).template,out=made.buildings[0];
  return {b:out,w1:out.walls.find(w=>w.id==='w1'),wing:out.walls.filter(w=>w.id[0]==='n').map(w=>faces(out,w).length)};
 };
 const open=shared(9);assert.deepEqual([marks(open.w1),open.wing],[[true,['right']],[2,2,2]],'no roof: the house wall still faces out');
 const same=shared(9,{plate:9});assert.deepEqual([marks(same.w1),same.wing],[[false,null],[1,1,1]],'a roof as high as the wall');
 const none=shared(9,{});assert.deepEqual([marks(none.w1),none.wing],[[false,null],[1,1,1]],'a roof that names no height');
 const low=shared(14,{plate:9});assert.deepEqual([marks(low.w1),low.wing],[[true,['right']],[1,1,1]],'the wall stands above the roof that leans on it');
});
// The walls of a drawn room, seen where they can be seen and nowhere else.
for(const {name,base,opened,edited,polygon,level,roofed,divider,all}of input.rooms||[])await test(name,async()=>{
 const {template:t,notes}=templateFromEdit(base,opened,edited),b=t.plan.buildings[0],now=edited.buildings[0];
 assert.deepEqual(notes,[]);assert.deepEqual(templateProblems(t),[]);
 const v=now.walls.find(w=>b.walls.some(x=>x.id===w.id&&Math.abs(length(x)-length(w))<1e-6)),twin=b.walls.find(w=>w.id===v.id),shift=twin.from.map((n,k)=>n-v.from[k]);
 const poly=polygon.map(p=>p.map((n,k)=>n+shift[k])),middle=[0,1].map(k=>(poly[0][k]+poly[2][k])/2),houses={near:await build(t)};
 const edge=(w,i)=>{const e={from:poly[i],to:poly[(i+1)%4]};return w.level===level&&solid(w)&&[.2,.5,.8].every(s=>near(point(w,s*length(w)),e)<.4);};
 const sideOf=w=>{const n=right(w),m=point(w,length(w)/2);return (middle[0]-m[0])*n[0]+(middle[1]-m[1])*n[1]>0?'right':'left';};
 let looked=0,far=0;const wrong=[];
 const covers=async(t,house,flip)=>{
  const b=t.plan.buildings[0],x=p=>flip?[-p[0],p[1]]:p;
  for(const id of ids){
   const w=b.walls.find(w=>w.id===id),m=flip?{...w,from:x(w.from),to:x(w.to)}:w,z=(b.base||0)+b.levels.find(l=>l.id===w.level).elevation;
   for(const kind of ['near','far'])for(const spot of columns(b,w)){
    const look=(kind,strip)=>[sideOf(w),sideOf(w)==='left'?'right':'left'].map(s=>surface(house[kind],m,flip?(s==='left'?'right':'left'):s,strip)),is=id===inside_;looked++;
    if(level==='main'){
     const [inner,outer]=look(kind,spot);
     if(outer<.97)wrong.push(`${kind} ${id} outer at ${spot[0].toFixed(1)}: ${outer.toFixed(2)}`);
     if(!roofed&&inner<.97)wrong.push(`${kind} ${id} inner at ${spot[0].toFixed(1)}: ${inner.toFixed(2)}`);
     continue;
    }
    // Upstairs the lower roof can cut a wall short, on both faces alike, and
    // the far house drops the faces no street can see.
    const [inner,outer]=look(kind,[spot[0],spot[1],z+1,z+2]);
    if(kind==='near'&&(outer<.25||Math.abs(Math.min(1,inner)-Math.min(1,outer))>.05))wrong.push(`near ${id} at ${spot[0].toFixed(1)}: ${inner.toFixed(2)} and ${outer.toFixed(2)}`);
    if(kind==='far'&&!is&&outer>.9)far++;
   }
  }
 };
 const inside_=divider&&b.walls.find(w=>w.level===level&&solid(w)&&near(divider.map((n,k)=>n+shift[k]),w)<.4).id;
 const rim=b.walls.filter(w=>[0,1,2,3].some(i=>edge(w,i))),old=new Set(opened.buildings[0].walls.map(w=>w.id.split('~')[0]));
 const drawn=rim.filter(w=>!old.has(w.id.split('~')[0])),shared=rim.filter(w=>old.has(w.id.split('~')[0])),ids=[...drawn.map(w=>w.id),...inside_?[inside_]:[]];
 assert.ok(drawn.length>=2&&shared.length,JSON.stringify(rim.map(w=>w.id)));
 for(const w of drawn)assert.equal(faces(b,w).length,roofed?1:2,w.id+' '+JSON.stringify(marks(w)));
 for(const w of drawn)if(roofed)assert.notEqual(w.outside_faces?.[0]??(inside(b.levels.find(l=>l.id===level).outline,point(w,length(w)/2).map((v,k)=>v+right(w)[k]*.1))?'left':'right'),sideOf(w),w.id+' faces out');
 if(inside_)assert.equal(faces(b,b.walls.find(w=>w.id===inside_)).length,2,'the wall inside');
 // The house wall behind a roofed room is an inside wall now, unless it stands above that roof.
 if(roofed)for(const w of shared)assert.deepEqual(marks(w),[false,null],w.id+' is inside');
 await covers(t,houses.near);
 if(all){
  // Mirrored as the street mirrors a house: across, with every triangle turned over.
  const flip=parts=>parts.map(p=>({...p,position:Array.from(p.position,(v,i)=>i%3?v:-v),index:Array.from(p.index,(_,i)=>p.index[i%3===1?i+1:i%3===2?i-1:i])}));
  await covers(t,{near:flip(houses.near.near),far:flip(houses.near.far)},true);
  let stretched=0;
  for(const [k,axis]of ['x','y'].entries()){const d=[0,0];d[k]=axisLimit(t,axis)*(k?t.depth_ft:t.frontage_ft)*.9;if(!d[k])continue;stretched++;
   const s={...t,plan:stretchPlan(t.plan,t,d)};assert.deepEqual(s.plan.buildings[0].walls.map(marks),b.walls.map(marks));await covers(s,await build(s));}
  assert.ok(stretched);
 }
 assert.deepEqual(wrong.slice(0,8),[]);assert.ok(looked>(level==='main'?30:20)&&(!divider||far>2),'looked at '+looked+', '+far);console.log(name+': '+looked+' spots'+(far?', '+far+' far':''));
});
// Every outside wall of every floor, moved in and out. What is outside is worked
// out here in its own way: look straight out from a face, at one height. A place
// with no roof and no floor over it is open air. A wall that stands that high, or
// an attic under a roof, ends the look, and so do eight feet under cover.
const roofAt=(s,p)=>{
 const [x0,y0,x1,y1]=s.rect,[x,y]=p,side={x0:x-x0,x1:x1-x,y0:y-y0,y1:y1-y};if(Object.values(side).some(v=>v<0))return null;
 if(s.kind==='flat')return s.plate;
 const ends=s.ridge==='y'?['y0','y1']:['x0','x1'],slopes=s.kind==='shed'?[s.low_side]:Object.keys(side).filter(k=>!ends.includes(k)||(s.ends?.[k]??s.kind)!=='gable');
 return s.plate+Math.min(...slopes.map(k=>{
  const pitch=(s.pitches?.[k]??s.pitch)/12,up=side[k]*pitch+(s.ends?.[k]==='clip'?3:0),low=s.gambrel&&!ends.includes(k)&&s.gambrel.lower_pitch/12;
  return low?Math.min(side[k]*low,up+s.gambrel.break_ft*(1-pitch/low)):up;
 }));
};
function airOf(b){
 const levels=new Map(b.levels.map(l=>[l.id,l])),foot=w=>levels.get(w.level).elevation,head=w=>foot(w)+(w.height??levels.get(w.level).ceiling);
 const walls=b.walls.filter(w=>solid(w)&&levels.has(w.level)),roofs=b.roof.sections.filter(s=>s.rect&&Number.isFinite(s.plate)&&!['ghost','proposal'].includes(s.state));
 const covered=(p,z)=>roofs.some(s=>roofAt(s,p)>=z)||b.levels.some(l=>l.elevation>z&&l.outline&&inside(l.outline,p));
 const cross=(a,b)=>a[0]*b[1]-a[1]*b[0],sub=(a,b)=>a.map((v,k)=>v-b[k]);
 const crosses=(p,q,w)=>{const d=sub(q,p),e=sub(w.to,w.from),n=cross(d,e),f=sub(w.from,p);if(Math.abs(n)<1e-9)return false;const s=cross(f,e)/n,t=cross(f,d)/n;return s>=0&&s<=1&&t>=0&&t<=1;};
 const open=(p,way,z,self)=>{
  const at=d=>p.map((v,k)=>v+way[k]*d),standing=walls.filter(w=>w!==self&&foot(w)<=z&&head(w)>=z);
  for(let d=.4,last=.05;d<=8;last=d,d+=.4){
   const q=at(d);if(standing.some(w=>crosses(at(last),q,w))||roofs.some(s=>s.plate<=z&&roofAt(s,q)>=z))return false;
   if(!covered(q,z))return true;
  }
  return false;
 };
 // A roof of its own storey cuts a wall that stands higher.
 const cut=(w,p)=>{const own=roofs.filter(s=>levels.get(s.level)?.elevation===foot(w)).map(s=>roofAt(s,p)).filter(v=>v!==null);return own.length?Math.max(...own):Infinity;};
 // The feet of a face that some air touches, at any height up to its top.
 return w=>{
  const n=right(w),heights=[];for(let z=foot(w)+1;z<head(w)-.3;z++)heights.push(z);heights.push(head(w)-.3);
  return Math.max(...[-1,1].map(d=>{let feet=0;for(let u=.75;u<length(w)-.5;u+=.5){const p=point(w,u),top=cut(w,p)-.3;if(heights.some(z=>z<=top&&open(p,n.map(v=>v*d),z,w)))feet+=.5;}return feet;}));
 };
}
const outsideSurface=(b,w,parts)=>{const z=(b.base||0)+b.levels.find(l=>l.id===w.level).elevation;return Math.max(...['left','right'].map(s=>surface(parts,w,s,[0,length(w),z,z+w.height])));};
let known=0,agreed=0;
for(const {base,opened,moves}of input.moves||[])await test('moved walls of '+base.id,async()=>{
 const wrong=[];let saved=0,shut=0;const first=base.plan.buildings[0],air=airOf(first);
 for(const w of first.walls)if(w.exterior&&solid(w)&&length(w)>3){known++;if(air(w)>=1)agreed++;}
 for(const {wall,by,edited}of moves){
  let b;try{b=templateFromEdit(base,opened,edited).template.plan.buildings[0];}catch(e){assert.match(e.message,/^(The outside walls of this house do not close|This outline has too many steps|This house cannot be used on the street yet)/);continue;}
  saved++;let around;
  for(const w of b.walls.filter(solid)){
   const whole=w.id.replace(/(~\d+)+$/,''),was=[first.walls,opened.buildings[0].walls].flatMap(rows=>[w.id,whole].map(id=>rows.find(v=>v.id===id))).find(Boolean);if(!was?.exterior||w.exterior||length(w)<1.5)continue;
   const feet=(around??=airOf(b))(w);if(feet>=1)wrong.push(`${wall} by ${by}: ${w.id} is an inside wall with ${feet} ft in the open air`);else shut++;
  }
 }
 console.log(`MOVED ${base.id} ${saved} of ${moves.length} saved, ${shut} walls now inside a room`);
 assert.deepEqual([wrong.length,wrong.slice(0,6)],[0,[]]);assert.ok(saved);
});
// The look itself knows an outside wall when it sees one.
if(input.moves)await test('outside walls the look knows',()=>assert.ok(agreed>=known*.9,agreed+' of '+known));
for(const {base,opened,moves,baked}of input.moves||[])for(const [wall,by,look]of baked)await test(`baked ${base.id} ${wall} ${by}`,async()=>{
 const t=templateFromEdit(base,opened,moves.find(m=>m.wall===wall&&m.by===by).edited).template,house=await build(t),shipped=await build(base),rows=[];
 for(const kind of ['near','far']){const [was,now]=[[base,shipped],[t,house]].map(([t,h])=>{const b=t.plan.buildings[0];return outsideSurface(b,b.walls.find(w=>w.id===look),h[kind]);});rows.push([kind,was,now]);}
 console.log(`BAKED ${base.id} ${wall} ${by} ${look}: `+rows.map(([k,a,c])=>k+' '+a.toFixed(2)+' to '+c.toFixed(2)).join(', '));
 for(const [kind,was,now]of rows)if(kind==='near'||base.id!=='bungalow_a')assert.ok(was>.05&&now>was*.7,`${kind} ${look}: ${now.toFixed(2)}, was ${was.toFixed(2)}`);
 assert.equal(t.plan.buildings[0].walls.find(w=>w.id===look).exterior,true);
});
""" + TAIL + "\nprocess.exitCode=failed?1:0;\n"


def edit(editor, steps, name):
    for i, step in enumerate(steps):
        plan = editor.first(lambda b, m: iter([step(b, m)]), keep=True)
        assert plan, (name, i, editor.refused)
    return plan


def part(index, root):
    from twin_editor_dom import run_node
    from test_twin_neighbourhood_bake_js import SETUP
    from test_twin_neighbourhood_template_walls_js import reopen
    from twin_neighbourhood_template_gate import template_kit
    payload = dict(root=Path(root).as_posix(), kit=template_kit())
    with tempfile.TemporaryDirectory(prefix='template-marks-', ignore_cleanup_errors=True) as scratch, \
            patch.dict(os.environ, CHAUFFEUR_DATA_DIR=scratch):
        from services import twin_street_houses as street, twin_store as store
        with patch.object(store, 'DATA_DIR', scratch):
            if index < SWEEPS:
                rows = []
                for ident in sorted(street.builtins())[index::SWEEPS]:
                    editor, edits = E.Editor(street, store, ident), []
                    for name, places in (('repaint', E.repaint), ('add window', E.add_window)):
                        plan = editor.first(places)
                        assert plan, (ident, name, editor.refused)
                        edits.append(dict(name=name, opened=editor.row['opened'], edited=plan))
                    editor.close()
                    rows.append(dict(base=E.built(ident), edits=edits))
                payload.update(sweep=rows, bake=True)
            elif index >= SWEEPS + len(GROUPS):
                rows = []
                for ident in sorted(street.builtins())[index - SWEEPS - len(GROUPS)::MOVERS]:
                    editor, moves = E.Editor(street, store, ident), []
                    opened = editor.row['opened']
                    for wall in E.outside_walls(opened['buildings'][0]):
                        for by in (2, -2):
                            plan = editor.first(lambda b, m: iter([dict(op='move_wall', wall=wall['id'], by=by)]))
                            if plan:
                                moves.append(dict(wall=wall['id'], by=by, edited=plan))
                    editor.close()
                    rows.append(dict(base=E.built(ident), opened=opened, moves=moves, baked=[row[1:] for row in BAKED if row[0] == ident]))
                payload.update(moves=rows)
            else:
                kind, names = GROUPS[index - SWEEPS]
                if kind == 'rooms':
                    rows = []
                    for name in names:
                        ident, steps, level, polygon, roofed, divider = ROOMS[name]
                        editor = E.Editor(street, store, ident)
                        rows.append(dict(name=name, base=E.built(ident), opened=editor.row['opened'], edited=edit(editor, steps, name),
                                         polygon=polygon, level=level, roofed=roofed, divider=divider, all=name == 'an open wing'))
                        editor.close()
                    payload.update(rooms=rows)
                else:
                    first, rows, output = [], [], Path(scratch) / 'first.json'
                    for name in names:
                        ident, before, after, whole = AGAIN[name]
                        editor = E.Editor(street, store, ident)
                        row = dict(name=name, base=E.built(ident), opened=editor.row['opened'], edited=edit(editor, before, name))
                        editor.reset()
                        row['whole'] = edit(editor, whole or before + after, name + ' in one go')
                        editor.close()
                        first.append(row)
                    code, text = run_node(SETUP + DRIVER, dict(payload, first=first, output=str(output)), timeout=300)
                    assert code == 0, text
                    for row, made in zip(first, json.loads(output.read_text(encoding='utf-8'))):
                        ident = AGAIN[row['name']][0]
                        opened = reopen(street, made['template'])
                        assert all(len(w.get('outside_faces', ['one'])) == 1 for w in opened['buildings'][0]['walls']), 'the editor holds no wall by both faces'
                        editor = Reopened(street, store, ident)
                        SHIFT[:] = shift(row['edited']['buildings'][0], made['template']['plan']['buildings'][0])
                        later = edit(editor, AGAIN[row['name']][2], row['name'] + ' later')
                        editor.close()
                        SHIFT[:] = [0, 0]
                        rows.append(dict(name=row['name'], saved=made['template'], opened=opened, later=later,
                                         base=row['base'], start=row['opened'], whole=row['whole']))
                    payload.update(again=rows)
    code, text = run_node(SETUP + DRIVER, payload, timeout=900)
    print(text)
    assert code is not None, 'Node is required'
    return code


def shift(before, after):
    size = lambda w: math.dist(w['from'], w['to'])
    a, c = next((v, w) for w in after['walls'] for v in before['walls'] if v['id'] == w['id'] and abs(size(v) - size(w)) < 1e-6)
    return [c['from'][i] - a['from'][i] for i in (0, 1)]


class Reopened(E.Editor):
    """Goes on from the copy that was just opened."""

    def __init__(self, street, store, ident):
        self.street, self.store, self.changed = street, store, False
        self.token = street.workspace.set(ident)
        self.row = street.open_work(ident)
        self.start = self.row['round']


def main(root):
    jobs = [subprocess.Popen([sys.executable, __file__, '--part', str(i), '--root', str(root)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding='utf-8', env=dict(os.environ, PYTHONIOENCODING='utf-8')) for i in range(SWEEPS + len(GROUPS) + MOVERS)]
    texts = [job.communicate()[0] for job in jobs]
    print('\n'.join(text.strip() for text in texts))
    good = sum(line.startswith('OK ') for text in texts for line in text.splitlines())
    assert all(job.returncode == 0 for job in jobs) and good == 43 + len(AGAIN) + len(ROOMS) + 42 + MOVERS + len(BAKED), 'a wall is marked wrong'
    print(f'ok outside walls on 42 plans, moved walls on every floor, {len(AGAIN)} houses opened again and {len(ROOMS)} kinds of room')


if __name__ == '__main__':
    page = sys.argv[sys.argv.index('--root') + 1] if '--root' in sys.argv else ROOT
    if '--part' in sys.argv:
        sys.exit(part(int(sys.argv[sys.argv.index('--part') + 1]), page))
    main(page)
