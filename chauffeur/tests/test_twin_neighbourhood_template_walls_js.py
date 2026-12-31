"""Walls the editor holds in pieces, and the outline after walls moved.

Run from chauffeur/: python tests/test_twin_neighbourhood_template_walls_js.py
Every plan that opens with a wall in pieces is edited piece by piece with the
real editor. Four parts run side by side. --part K runs one of them.
"""
import base64
import collections
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
import twin_street_edits as E

PARTS = 4
PAINT = dict(id='brick_red', color='#ffffff')
BAKED = ('colonial_c', 'saltbox_a', 'bungalow_a', 'suburban_1990s_b')
BAKED_CASES = ('later window', 'delete later window', 'first paint')
# plan, moved wall, feet: the outline worked out by hand from the walls on the
# plan, in the frame of the shipped house. None: as shipped (an upper floor
# still stands there).
SALTBOX = [[-32.1, -16.75], [6.3, -16.75], [6.3, -8.85], [32.1, -8.85], [32.1, 16.75], [-32.1, 16.75]]
GARAGE = lambda y: [*SALTBOX[:2], [6.3, y], [32.1, y], *SALTBOX[4:]]
BACK = lambda y: [*SALTBOX[:4], [32.1, y], [6.3, y], [6.3, 16.75], [-32.1, 16.75]]
MOVES = [('saltbox_a', 'garage-w0', 2, GARAGE(-6.85)), ('saltbox_a', 'garage-w0', 6, GARAGE(-2.85)),
         ('saltbox_a', 'garage-w0', -6, GARAGE(-14.85)), ('saltbox_a', 'garage-w2', 2, BACK(14.75)),
         ('saltbox_a', 'garage-w2', -2, [*SALTBOX[:4], [32.1, 18.75], [6.5, 18.75], [6.5, 16.75], [-32.1, 16.75]]), ('saltbox_a', 'main-w0', 2, 'walls'),
         ('transitional_d', 'rear-w1', 2, None), ('transitional_d', 'rear-w1', -6, 'walls')]


def pieces(b):
    """Each wall that is held in pieces, first piece first."""
    out = collections.defaultdict(list)
    for w in b['walls']:
        out[w['id'].split('~')[0]].append(w)
    return [rows for rows in out.values() if len(rows) > 1 and any('~' in w['id'] for w in rows)]


def paint(wall):
    return lambda b, m: (dict(op='set_material', target=dict(wall=wall, side=side), material=PAINT) for side in ('right', 'left'))


def window(b, wall):
    for width in (2, 1.5, 1):
        for at in E.gaps(b, wall, width):
            yield dict(op='add_opening', wall=wall['id'], kind='window', at=at, width=width, sill=3, head=6)


def cases(b):
    """name: (the wall's id, steps). Only what this plan has room for."""
    out = {}
    for rows in pieces(b):
        whole = rows[0]['id'].split('~')[0]
        rows = sorted(rows, key=lambda w: (w['id'] != whole, w['id']))
        first, later = rows[0], rows[1:]
        def add(name, piece, steps):
            out.setdefault(name, (whole, piece['id'], steps))
        add('first paint', first, [paint(first['id'])])
        add('delete first', first, [lambda b, m, i=first['id']: iter([dict(op='delete', id=i)])])
        for w in later:
            add('later paint', w, [paint(w['id'])])
            add('delete later', w, [lambda b, m, i=w['id']: iter([dict(op='delete', id=i)])])
            if next(window(b, w), None):
                add('later window', w, [paint(w['id']), lambda b, m, w=w: window(b, w)])
            for o in b['openings']:
                if o.get('wall') == w['id'] and o['kind'] == 'window':
                    add('delete later window', w, [lambda b, m, i=o['id']: iter([dict(op='delete', id=i)])])
    return out


DRIVER = r"""
const {templateFromEdit}=await import(file('static/twin/neighbourhood/template_edit.js'));
const {templateProblems,templateFootprint,stretchPlan,axisLimit}=await import(file('static/twin/neighbourhood/templates.js'));
const {outlineFromWalls}=await import(file('static/twin/neighbourhood/template_outline.js'));
const {buildLightHouse}=await import(file('static/twin/neighbourhood/light_builder.js'));
const FT=.3048,out=[],counts={};let failed=0;
const root=id=>id.split('~')[0],length=w=>Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);
const covers=(w,v)=>w&&length(w)>length(v)+.5;
const point=(w,at)=>w.from.map((v,k)=>v+(w.to[k]-v)*at/length(w));
const box=t=>{const p=templateFootprint(t);return [0,1].flatMap(k=>[Math.min(...p.map(v=>v[k])),Math.max(...p.map(v=>v[k]))]);};
// How far the converter moved the house, to keep it in the middle.
const shiftOf=(t,edited)=>{
 const now=edited.buildings[0].walls;
 for(const w of t.plan.buildings[0].walls){const v=now.find(v=>v.id===w.id&&Math.abs(length(v)-length(w))<1e-6);if(v)return w.from.map((n,k)=>n-v.from[k]);}
 throw Error('no wall in common');
};
// The finish on each side of a piece: its own, or the whole wall's while no
// piece of it is there by name.
const finishOf=(b,piece)=>{
 const whole=b.walls.find(w=>w.id===root(piece.id)),pieces=b.walls.some(w=>w.id.startsWith(root(piece.id)+'~'));
 const w=b.walls.find(w=>w.id===piece.id)||(pieces||!covers(whole,piece)?undefined:whole);
 return w&&JSON.stringify([w.faces?.left??null,w.faces?.right??null,w.materials??null,w.cladding_split??null,w.height??null,w.thickness??null]);
};
function sound(t,where,base){
 assert.deepEqual(templateProblems(t),[],where);
 const foot=templateFootprint(t),slanted=t.plan.buildings[0].walls.some(w=>w.kind!=='separator'&&Math.min(...w.to.map((v,k)=>Math.abs(v-w.from[k])))>1e-3);
 if(!slanted)foot.forEach((p,i)=>{const q=foot[(i+1)%foot.length];// One shipped outline is traced a hair off square.
  assert.ok(Math.min(Math.abs(p[0]-q[0]),Math.abs(p[1]-q[1]))<.02||templateFootprint(base).some((a,j,all)=>a.every((v,k)=>Math.abs(all[(j+1)%all.length][k]-v-q[k]+p[k])<1e-4)),where+' slanted outline '+p+' / '+q);});
 for(const [k,axis]of ['x','y'].entries())for(const sign of [-1,1]){
  const d=[0,0];d[k]=sign*axisLimit(t,axis)*(k?t.depth_ft:t.frontage_ft);
  const b=stretchPlan(t.plan,t,d).buildings[0];
  for(const w of b.walls)for(const [i,o]of b.openings.filter(o=>o.wall===w.id).entries()){
   assert.ok(o.at-o.width/2>=-1e-5&&o.at+o.width/2<=length(w)+1e-5,where+' '+axis+sign+' opening off its wall '+o.id);
   for(const v of b.openings.filter(o=>o.wall===w.id).slice(i+1))if(o.head>v.sill+1e-6&&v.head>o.sill+1e-6)
    assert.ok(Math.abs(o.at-v.at)>=(o.width+v.width)/2-1e-5,where+' overlapping '+o.id+' / '+v.id);
  }
 }
}
function apart(b,where,opened){
 const shipped=new Set();try{overlaps(opened,(w,v)=>shipped.add(root(w.id)+' '+root(v.id)));}catch{}
 overlaps(b,(w,v)=>assert.ok(root(w.id)!==root(v.id)&&(shipped.has(root(w.id)+' '+root(v.id))||shipped.has(root(v.id)+' '+root(w.id))),where+' walls on top of each other '+w.id+' / '+v.id));
}
function overlaps(b,found){
 const walls=b.walls.filter(w=>w.kind!=='separator');
 for(const [i,w]of walls.entries())for(const v of walls.slice(i+1))if(w.level===v.level){
  const n=length(w),d=w.to.map((x,k)=>(x-w.from[k])/n),at=p=>[0,1].reduce((s,k)=>s+(p[k]-w.from[k])*d[k],0),off=p=>Math.abs((p[0]-w.from[0])*d[1]-(p[1]-w.from[1])*d[0]);
  if(off(v.from)>.02||off(v.to)>.02)continue;
  const [lo,hi]=[at(v.from),at(v.to)].sort((a,b)=>a-b);
  if(Math.min(hi,n)-Math.max(lo,0)>.08)found(w,v);
 }
}
// Openings by id: where each stands and how it looks.
const shown=b=>new Map(b.openings.map(o=>{const {wall,at,src,...look}=o,w=b.walls.find(w=>w.id===wall);return [o.id,{look,place:w&&point(w,at)}];}));
function sameOpenings(t,edited,opened,base,shift,where){
 const was=shown(opened.buildings[0]);
 const saved=shown(t.plan.buildings[0]),now=shown(edited.buildings[0]),first=shown(base.plan.buildings[0]);
 // The editor keeps the record of a door whose wall was deleted, but shows no door.
 const gable=id=>edited.buildings[0].openings.find(o=>o.id===id).gable;
 for(const [id,o]of [...now])if(!o.place&&!gable(id))now.delete(id);
 assert.deepEqual([...saved.keys()].sort(),[...now.keys()].sort(),where+' doors and windows');
 for(const [id,o]of saved){
  assert.ok(!!o.place===!!now.get(id).place,where+' wall of '+id);
  // Opening a plan can lengthen a wall a little to meet the next one, and its
  // windows with it. What nobody touched stands where it was shipped.
  const still=was.get(id)?.place&&o.place&&Math.hypot(...was.get(id).place.map((v,k)=>v-now.get(id).place[k]))<1e-6;
  if(o.place)assert.ok(Math.hypot(...o.place.map((v,k)=>v-shift[k]-(still?first:now).get(id).place[k]))<(still?.08:.15),where+' moved opening '+id);
  if(first.has(id))assert.deepEqual(o.look,first.get(id).look,where+' look of '+id);
 }
}
// Triangle area of the named slots in the wall's own frame.
function wallArea(parts,w,u0,u1,z0,z1,slots){
 const n=length(w),d=w.to.map((v,k)=>(v-w.from[k])/n);let sum=0;
 for(const p of parts)if(!slots||slots.includes(p.slot))for(let i=0;i<p.index.length;i+=3){
  const t=[0,1,2].map(k=>{const j=p.index[i+k]*3,q=[p.position[j]/FT-w.from[0],-p.position[j+2]/FT-w.from[1]];return [q[0]*d[0]+q[1]*d[1],q[0]*d[1]-q[1]*d[0],p.position[j+1]/FT];});
  if(t.some(v=>Math.abs(v[1])>(w.thickness||.5)/2+.15))continue;
  // Clip to the opening: a wall triangle can be larger than the hole.
  let poly=t.map(v=>[v[0],v[2]]);
  for(const [k,limit,sign]of [[0,u0,1],[0,u1,-1],[1,z0,1],[1,z1,-1]]){
   const next=[];poly.forEach((a,i)=>{const b=poly[(i+1)%poly.length],x=(a[k]-limit)*sign,y=(b[k]-limit)*sign;
    if(x>=0)next.push(a);if((x>=0)!==(y>=0)){const s=x/(x-y);next.push(a.map((v,m)=>v+(b[m]-v)*s));}});poly=next;if(!poly.length)break;
  }
  if(poly.length>2)sum+=Math.abs(poly.reduce((s,a,i)=>{const b=poly[(i+1)%poly.length];return s+a[0]*b[1]-a[1]*b[0];},0))/2;
 }
 return sum;
}
const nearParts=b=>Object.entries(b.source).map(([key,g])=>({key,slot:g.userData.slot.slot,position:g.attributes.position.array,index:g.index.array}));
const farParts=h=>h.meshes.map(m=>({slot:m.slot.slot,position:m.position,index:m.index}));
async function holes(t,where){
 const plan=structuredClone(t.plan);plan.buildings[0].id=t.id;plan.neighbourhoodType={id:t.id,template:t.id};
 const bake=await bakeType(plan,kit,'high'),light=await buildLightHouse(t,kit),b=t.plan.buildings[0];let seen=0;
 try{for(const [kind,parts]of [['near',nearParts(bake)],['far',farParts(light)]])for(const o of b.openings.filter(o=>o.wall&&o.kind==='window')){
  const w=b.walls.find(w=>w.id===o.wall),z=(b.base||0)+(b.levels.find(l=>l.id===w.level).elevation||0);
  // The middle of the window: nothing of the wall may stand in it, and a
  // strip of wall beside or under it must be there.
  if(kind==='far'){
   // A house far away has no holes: each window is a pane on the wall's face.
   const panes=light.meshes.flatMap(m=>m.ranges.filter(r=>r.openingId===o.id).map(r=>({slot:m.slot.slot,position:m.position,index:m.index.slice(r.start,r.start+r.count)})));
   const n=length(w),d=w.to.map((v,k)=>(v-w.from[k])/n);let pane=0;
   for(const p of panes){for(const j of p.index)assert.ok(Math.abs((p.position[j*3]/FT-w.from[0])*d[1]-(-p.position[j*3+2]/FT-w.from[1])*d[0])>(w.thickness||.5)/2-.02,where+' pane behind the wall '+o.id);
    pane+=wallArea([p],{...w,thickness:2},o.at-o.width/2,o.at+o.width/2,z+o.sill,z+o.head);}
   // A narrow sidelight is mostly frame.
   assert.ok(pane>o.width*(o.head-o.sill)*.3,`${where} far window ${o.id}: ${pane}`);seen++;continue;
  }
  const rect=[o.at-o.width*.3,o.at+o.width*.3,z+o.sill+(o.head-o.sill)*.2,z+o.sill+(o.head-o.sill)*.8];
  const covered=wallArea(parts,w,...rect,['cladding']);
  assert.ok(covered<.02,`${where} ${kind} window ${o.id} is walled over: ${covered}`);
  if(o.sill>1)assert.ok(wallArea(parts,w,Math.max(0,o.at-o.width/2),Math.min(length(w),o.at+o.width/2),z,z+o.sill,['cladding','foundation'])>.1,`${where} ${kind} wall under ${o.id}`);
  seen++;
 }}finally{bake.dispose();}
 assert.ok(seen,where+' windows');counts['window holes']=(counts['window holes']||0)+seen;
}
const test=async(label,fn)=>{try{await fn();}catch(e){failed++;console.log('FAIL '+label+': '+e.message.slice(0,700)+(e.cause?' '+e.cause.message:''));}};
for(const {base,opened,edited,name,wall,piece,bake}of input.pieces)await test(base.id+' '+name,async()=>{
 const where=base.id+' '+name,{template:t,notes}=templateFromEdit(base,opened,edited);
 assert.deepEqual(notes,[],where);sound(t,where,base);
 const b=t.plan.buildings[0],now=edited.buildings[0],was=opened.buildings[0],first=base.plan.buildings[0],shift=shiftOf(t,edited);
 apart(b,where,opened.buildings[0]);sameOpenings(t,edited,opened,base,shift,where);
 const saved=rows=>rows.filter(w=>root(w.id)===wall).map(w=>w.id).sort();
 if(name!=='delete later window')assert.deepEqual(saved(b.walls),saved(now.walls),where+' pieces');
 if(name!=='delete later window')for(const w of now.walls.filter(w=>root(w.id)===wall))
  assert.ok(Math.abs(length(w)-length(b.walls.find(v=>v.id===w.id)))<1e-4,where+' length of '+w.id);
 // Every wall that was not touched is there, once, exactly as it was.
 const touched=name==='delete later window'?null:piece;let painted=0;
 for(const w of was.walls.filter(w=>w.kind!=='separator')){
  const end=finishOf(b,w),begin=finishOf(first,w);
  if(w.id===touched){if(/delete/.test(name))assert.ok(!b.walls.some(v=>v.id===w.id),where+' deleted piece is gone');else{assert.notEqual(end,begin,where+' painted');assert.ok(end.includes('brick_red'));painted++;}}
  else assert.equal(end,begin,where+' finish of '+w.id);
 }
 // Fixed colours stay fixed on every piece.
 const fixed=t=>(t.accent_finishes||[]).flatMap(p=>{const w=p[2]==='walls'&&t.plan.buildings[0].walls[p[3]];return w?[[w.id,p.slice(4).join('.')]]:[];});
 for(const [id,path]of fixed(base))for(const w of b.walls)if(root(w.id)===root(id)&&w.id!==touched)
  assert.ok(fixed(t).some(v=>v[0]===w.id&&v[1]===path),where+' fixed colour of '+w.id);
 // Taking a wall away leaves the size; nothing else here changes it either.
 assert.deepEqual([t.frontage_ft,t.depth_ft,templateFootprint(t)],[base.frontage_ft,base.depth_ft,templateFootprint(base)],where+' size');
 if(bake)await holes(t,where);
 out.push({label:where,template:t});counts[name]=(counts[name]||0)+1;
});
for(const {base,opened,edited,wall,by,want}of input.moves)await test(`${base.id} ${wall} ${by}`,async()=>{
 const where=`${base.id} ${wall} ${by}`,{template:t}=templateFromEdit(base,opened,edited),shift=shiftOf(t,edited);sound(t,where,base);
 const old=templateFootprint(base),foot=templateFootprint(t).map(p=>p.map((v,k)=>Math.round((v-shift[k])*1e4)/1e4+0));
 const [x0,x1,y0,y1]=box(t);
 assert.ok(Math.abs(t.frontage_ft-(x1-x0))<1e-4&&Math.abs(t.depth_ft-(y1-y0))<1e-4,where+' size');
 if(want!=='walls')assert.deepEqual(foot,want||old,where);
 // Each outline edge has a wall behind it, unless the shipped one had none
 // either. One short step may join a moved wall to the one it stood beside.
 let steps=0;
 const near=(p,a,b)=>{const d=b.map((v,k)=>v-a[k]),n=d[0]*d[0]+d[1]*d[1],s=n&&Math.max(0,Math.min(1,((p[0]-a[0])*d[0]+(p[1]-a[1])*d[1])/n));return Math.hypot(...p.map((v,k)=>v-a[k]-s*d[k]));};
 foot.forEach((a,i)=>{const b=foot[(i+1)%foot.length];const backed=[.25,.5,.75].every(s=>{const p=a.map((v,k)=>v+(b[k]-v)*s);
  return edited.buildings[0].walls.some(w=>w.kind!=='separator'&&near(p,w.from,w.to)<.4)||old.some((q,j)=>near(p,q,old[(j+1)%old.length])<1e-3&&!opened.buildings[0].walls.some(w=>w.kind!=='separator'&&near(p,w.from,w.to)<.4));});
  if(!backed)assert.ok(++steps===1&&Math.hypot(b[0]-a[0],b[1]-a[1])<3,where+' outline without a wall '+a+' / '+b);});
 console.log(`MOVED ${where}: ${t.class}, ${t.frontage_ft.toFixed(2)} by ${t.depth_ft.toFixed(2)} (shipped ${base.frontage_ft} by ${base.depth_ft}) ${JSON.stringify(foot)}`);
 out.push({label:where,template:t});counts['moved outlines']=(counts['moved outlines']||0)+1;
});
for(const {base,opened,edited}of input.wings)await test(base.id+' wing',async()=>{
 const {template:t}=templateFromEdit(base,opened,edited);sound(t,'wing',base);
 assert.ok(Math.abs(t.frontage_ft-75.3)<1e-4,'frontage '+t.frontage_ft);assert.equal(t.depth_ft,base.depth_ft);
 const shift=shiftOf(t,edited),foot=templateFootprint(t).map(p=>p.map((v,k)=>v-shift[k]));
 for(const p of templateFootprint(base))if(p[0]<32)assert.ok(foot.some(q=>Math.hypot(q[0]-p[0],q[1]-p[1])<1e-4),'an untouched corner stays '+p);
 console.log('WING '+base.id+' '+t.class+' '+t.frontage_ft+' by '+t.depth_ft);out.push({label:base.id+' wing',template:t});counts.wing=1;
});
// The outline alone: nothing changed, and a house left open.
for(const {base,opened}of input.pieces.slice(0,1)){
 const old=templateFootprint(base),walls=opened.buildings[0].walls;assert.equal(outlineFromWalls(old,walls,structuredClone(walls)),old);
}
await test('open walls',async()=>{
 const wall=(id,from,to)=>({id,level:'main',from,to}),was=[wall('a',[0,0],[20,0]),wall('b',[20,0],[20,10]),wall('c',[20,10],[0,10]),wall('d',[0,10],[0,0])],old=was.map(w=>w.from);
 const swing=structuredClone(was);swing[0].from=[0,-8];
 assert.equal(outlineFromWalls(old,was,swing),null,'a corner pulled eight feet apart is not a house');
 assert.deepEqual(outlineFromWalls(old,was,was.slice(1)),old,'a wall taken away leaves the size');
 const deeper=structuredClone(was);deeper[0].from=[0,-2];deeper[0].to=[20,-2];deeper[1].from=[20,-2];deeper[3].to=[0,-2];
 assert.deepEqual(outlineFromWalls(old,was,deeper),[[0,-2],[20,-2],[20,10],[0,10]]);
 assert.equal(outlineFromWalls(old,was,[]),null,'a house without a wall is refused');
 // A room that stands apart is refused on every side, never saved with the old size.
 const room=(x,y,n=10)=>[[x,y],[x+n,y],[x+n,y+n],[x,y+n]].map((v,i,p)=>wall('n'+i,v,p[(i+1)%4]));
 for(const [side,x,y]of [['left',-14,0],['right',24,0],['front',5,-14],['back',5,14]]){
  assert.equal(outlineFromWalls(old,was,[...was,...room(x,y)]),null,'a room apart, '+side);
  assert.equal(outlineFromWalls(old,was,[...was,...room(x,y)],'main'),null,'a room apart on its floor, '+side);
 }
 assert.deepEqual(outlineFromWalls(old,was,[...was,...room(4,2,5)]),old,'a room inside changes nothing');
 assert.deepEqual(outlineFromWalls(old,was,[...was,wall('n',[20,5],[30,5])]),old,'a wall that leads nowhere is no wing');
 // Two new walls joined outside the house are an unfinished room, however they
 // stand; one straight wall is not, in one piece or in two.
 for(const [name,...lines]of [['an open L',[20,2],[30,2],[30,8]],['a U with a gap',[20,2],[30,2],[30,4],null,[30,8],[20,8]],['a corner that stands apart',[24,2],[34,2],[34,8]]]){
  const extra=[];lines.forEach((p,i)=>{if(p&&lines[i+1])extra.push(wall('n'+i,p,lines[i+1]));});
  for(const level of [undefined,'main'])assert.equal(outlineFromWalls(old,was,[...was,...extra],level),null,name);
 }
 assert.deepEqual(outlineFromWalls(old,was,[...was,wall('n0',[20,2],[25,2]),wall('n1',[25,2],[30,2])]),old,'a straight wall in two pieces');
 assert.equal(outlineFromWalls(old,[...was,wall('n0',[20,2],[30,2])],[...was,wall('n0',[20,2],[30,2]),wall('n1',[30,2],[30,8])]),null,'the second wall drawn after the first was saved');
 // A wall moved in keeps its place when another one goes; it never springs back.
 const shallow=(gap,...gone)=>{const out=structuredClone(was);out[0].from[1]=out[0].to[1]=2;out[1].from[1]=2;out[3].to[1]=2+gap;return out.filter(w=>!gone.includes(w.id));};
 const moved=[[0,2],[20,2],[20,10],[0,10]];
 assert.deepEqual(outlineFromWalls(old,was,shallow(0)),moved);
 assert.deepEqual(outlineFromWalls(old,was,shallow(0,'c')),moved,'the wall across was taken away');
 assert.deepEqual(outlineFromWalls(old,was,shallow(0,'d')),moved,'the wall beside it was taken away');
 assert.equal(outlineFromWalls(old,was,shallow(7)),null,'a gap of seven feet beside it');
 // One half of the back wall moved in beside the other, which nobody touched.
 const split=[was[0],was[1],wall('c',[20,10],[10,10]),wall('d',[10,10],[0,10]),was[3],wall('m',[10,0],[10,10])],half=structuredClone(split);
 half[3].from=[10,8];half[3].to=[0,8];half[4].from=[0,8];half[5].to=[10,8];
 assert.deepEqual(outlineFromWalls(old,split,half),[[0,0],[20,0],[20,10],[10,10],[10,8],[0,8]]);
 // An upper floor that hangs two feet past the shipped outline.
 const upper=[[0,-2],[20,-2],[20,10],[0,10]].map((v,i,p)=>({...wall('u'+i,v,p[(i+1)%4]),level:'up'})),two=[...was,...upper];
 const front=(rows,at,y)=>{const out=structuredClone(rows);out[at].from[1]=out[at].to[1]=y;out[at+1].from[1]=y;out[at+3].to[1]=y;return out;};
 assert.deepEqual(outlineFromWalls(old,two,front(two,0,2)),old,'the wall below moved in, the floor above still stands there');
 assert.deepEqual(outlineFromWalls(old,two,front(two,4,-4)),[[0,-4],[20,-4],[20,10],[0,10]],'the floor above moved out');
 assert.deepEqual(outlineFromWalls(old,two,front(two,4,-1)),old,'the floor above moved in, still past the outline');
});
// Ids with a ~ in them. The garage side is held in pieces, or cut again when the
// saved copy is opened; only a number behind the whole wall's id makes a piece.
for(const {base:shipped,opened:first}of input.wings)await test('names of pieces',async()=>{
 const id='garage-w1',cut=(b,from,parts)=>{const i=b.walls.findIndex(w=>w.id===from),w=b.walls[i];b.walls.splice(i,1,...parts.map(([name,lo,hi])=>({...structuredClone(w),id:name,from:[w.from[0],lo],to:[w.to[0],hi]})));for(const o of b.openings.filter(o=>o.wall===from)){const y=w.from[1]+o.at,p=parts.find(p=>y>=p[1]&&y<=p[2]);o.wall=p[0];o.at=y-p[1];}};
 const halves=[[id,-18.7,2],[id+'~2',2,18.7]],again=[[id+'~2',2,10],[id+'~2~2',10,18.7]];
 const saved=structuredClone(shipped),open=structuredClone(first);cut(saved.plan.buildings[0],id,halves);cut(open.buildings[0],id,halves);cut(open.buildings[0],id+'~2',again);
 const roofEdit=o=>{const e=structuredClone(o);for(const p of [o,e])p.buildings[0].roofs=[{id:'r',level:'main',area:[[0,0],[9,0],[9,9],[0,9]],edges:[{wall:id+'~2~2',setting:'sloped'}]}];e.buildings[0].roofs[0].edges[0].setting='open';return e;};
 const {plan}=templateFromEdit(saved,open,roofEdit(open)).template;
 assert.equal(plan.buildings[0].roofs[0].edges[0].wall,id+'~2','the piece it was cut from, not the first one');
 assert.deepEqual(plan.buildings[0].walls,saved.plan.buildings[0].walls);
 const [less,gone]=[structuredClone(saved),structuredClone(open)];for(const b of [less.plan.buildings[0],gone.buildings[0]])b.walls=b.walls.filter(w=>w.id!==id);
 for(const b of [less.plan.buildings[0],gone.buildings[0]])b.openings=b.openings.filter(o=>o.wall!==id);
 assert.equal(templateFromEdit(less,gone,roofEdit(gone)).template.plan.buildings[0].roofs[0].edges[0].wall,id+'~2','still there when the first piece is not');
 // Fixed colours: only for pieces of the wall that had them.
 const paint={id:'brick_red',color:'#884433'},index=saved.plan.buildings[0].walls.findIndex(w=>w.id===id);
 saved.accent_finishes=[...saved.accent_finishes||[],['buildings',0,'walls',index,'faces','right']];
 for(const b of [saved.plan.buildings[0],open.buildings[0]])for(const w of b.walls.filter(w=>w.id.startsWith(id)))w.faces={right:structuredClone(paint)};
 const fixed=t=>(t.accent_finishes||[]).filter(p=>p[2]==='walls').map(p=>t.plan.buildings[0].walls[p[3]].id).filter(v=>v.startsWith(id)).sort();
 const e=structuredClone(open);e.buildings[0].walls.find(w=>w.id===id+'~2~2').faces.left={id:'brick_red',color:'#ffffff'};
 const pieces=templateFromEdit(saved,open,e).template;
 assert.ok(pieces.plan.buildings[0].walls.some(w=>w.id===id+'~2~2'));assert.deepEqual(fixed({...pieces,accent_finishes:pieces.accent_finishes.filter(p=>p.at(-1)==='right')}),[id],'a piece of the plain half stays plain');
 // A wall somebody named that way is no piece.
 const named=structuredClone(first),siding=first.buildings[0].materials.siding,whole=structuredClone(shipped);
 named.buildings[0].walls.push({...structuredClone(first.buildings[0].walls.find(w=>w.id===id)),id:'main-w0~custom',exterior:false,from:[20,0],to:[26,0],footprint:[[20,.25],[26,.25],[26,-.25],[20,-.25]],faces:{right:structuredClone(siding)}});
 const at=whole.plan.buildings[0].walls.findIndex(w=>w.id==='main-w0');whole.plan.buildings[0].walls[at].faces={right:structuredClone(paint)};
 whole.accent_finishes=[...whole.accent_finishes||[],['buildings',0,'walls',at,'faces','right']];
 for(const b of [first.buildings[0],named.buildings[0]])for(const w of b.walls.filter(w=>/^main-w0(~\d+)?$/.test(w.id)))w.faces={right:structuredClone(paint)};
 const kept=templateFromEdit(whole,first,named).template;
 assert.ok(first.buildings[0].walls.some(w=>w.id==='main-w0~2'),'the editor holds this wall in pieces');
 assert.deepEqual(kept.plan.buildings[0].walls.filter(w=>w.id.startsWith('main-w0')).map(w=>w.id).sort(),['main-w0','main-w0~custom'],'the untouched wall stays whole');
 assert.ok(!(kept.accent_finishes||[]).some(p=>p[2]==='walls'&&kept.plan.buildings[0].walls[p[3]].id==='main-w0~custom'));
 counts['piece names']=1;
});
// One direction stays stuck: a slanted wall with a window at its very end.
await test('a stuck direction',async()=>{
 const box=[[-10,-10],[10,-10],[10,10],[-10,10]],wall=(id,from,to)=>({id,level:'main',from,to,height:9,thickness:.5,exterior:true});
 const plan={schema:'chauffeur.twin.plan/2',units:'ft',buildings:[{id:'house',name:'House',position:[0,0],rotation:0,levels:[{id:'main',elevation:0,ceiling:9,outline:box}],
  walls:box.map((p,i)=>wall('w'+i,p,box[(i+1)%4])),openings:[],roof:{sections:[{id:'roof',level:'main',kind:'flat',rect:[-10,-10,10,10],plate:9}],extensions:[]},materials:{siding:{id:'lap_siding_white',color:'#ffffff'}}}]};
 const base={version:1,id:'stuck',class:'rectangle',frontage_ft:20,depth_ft:20,max_stretch:.25,elastic:{x:[[-9,9]],y:[[-9,9]]},optional:[],source:{kind:'owner',licence:'own',era:2000},plan};
 assert.deepEqual(templateProblems(base),[]);
 const edit=blocked=>{const e=structuredClone(plan),b=e.buildings[0],n=Math.hypot(14,4);b.walls.push({...wall('slant',[-9,4],[5,8]),exterior:false});
  b.openings.push({id:'end',wall:'slant',kind:'window',at:n-2.002,width:4,sill:2,head:6});if(blocked)b.openings.push({id:'side',wall:'w1',kind:'window',at:16,width:4,sill:2,head:6});return e;};
 const one=templateFromEdit(base,plan,edit(true)).template;
 assert.deepEqual([one.fixed_axes,one.max_stretch,one.elastic.x],[['x'],.25,[]],'only the stuck direction is fixed');
 assert.ok(one.elastic.y.length);sound(one,'stuck one way',base);
 const both=templateFromEdit(base,plan,edit(false)).template;
 assert.deepEqual([both.fixed_axes,both.max_stretch],[['x','y'],undefined]);sound(both,'stuck both ways',base);counts['stuck directions']=2;
});
// Saving a second time, from the saved copy as the editor opens it.
for(const {label,template,opened}of input.again)await test(label+' again',async()=>{
 assert.deepEqual(templateFromEdit(template,opened,structuredClone(opened)),{template,notes:[]});
 const e=structuredClone(opened);e.buildings[0].materials.siding={...e.buildings[0].materials.siding,color:'#123456'};
 const next=templateFromEdit(template,opened,e).template;
 assert.deepEqual(next.plan.buildings[0].walls,template.plan.buildings[0].walls,'a later edit elsewhere leaves the pieces');
 assert.deepEqual(next.plan.buildings[0].openings,template.plan.buildings[0].openings);counts['second saves']=(counts['second saves']||0)+1;
});
if(input.output)writeFileSync(input.output,JSON.stringify(out));
console.log('COUNTS '+JSON.stringify(counts));process.exitCode=failed?1:0;
"""


def part(index):
    from twin_editor_dom import run_node
    from test_twin_neighbourhood_bake_js import SETUP
    from twin_neighbourhood_template_gate import template_kit
    setup = SETUP if 'writeFileSync' in SETUP else "import {writeFileSync} from 'node:fs';\n" + SETUP
    bad = 0
    with tempfile.TemporaryDirectory(prefix='template-walls-', ignore_cleanup_errors=True) as scratch, \
            patch.dict(os.environ, CHAUFFEUR_DATA_DIR=scratch):
        from services import twin_street_houses as street, twin_store as store, twin_plan
        with patch.object(store, 'DATA_DIR', scratch):
            rows, moves, wings = [], [], []
            for ident in sorted(street.builtins())[index::PARTS]:
                editor, base = E.Editor(street, store, ident), E.built(ident)
                opened = editor.row['opened']
                for name, (wall, piece, steps) in cases(opened['buildings'][0]).items():
                    editor.reset()
                    plan = [editor.first(step, keep=True) for step in steps][-1]
                    if plan is None:
                        print(f'REFUSED {name}: {ident} {piece}: {editor.refused}')
                        continue
                    print(f'EDITED {ident}|{name}')
                    rows.append(dict(base=base, opened=opened, edited=plan, name=name, wall=wall, piece=piece,
                                     bake=ident in BAKED and name in BAKED_CASES))
                for which, wall, by, want in MOVES:
                    if which == ident:
                        plan = editor.first(lambda b, m: iter([dict(op='move_wall', wall=wall, by=by)]))
                        assert plan, (ident, wall, by, editor.refused)
                        moves.append(dict(base=base, opened=opened, edited=plan, wall=wall, by=by, want=want))
                if ident == 'colonial_c':
                    level = E.ground(opened['buildings'][0])['id']
                    plan = editor.first(lambda b, m: iter([dict(op='draw_room', level=level,
                        polygon=[[32.65, 0], [42.65, 0], [42.65, 8], [32.65, 8]])]))
                    assert plan, editor.refused
                    wings.append(dict(base=base, opened=opened, edited=plan))
                editor.close()
            output = Path(scratch) / 'templates.json'
            inputs = dict(root=ROOT.as_posix(), kit=template_kit(), pieces=rows, moves=moves, wings=wings, again=[], output=str(output))
            code, text = run_node(setup + DRIVER, inputs, timeout=900)
            print(text)
            assert code is not None, 'Node is required'
            again = []
            for case in json.loads(output.read_text(encoding='utf-8')) if output.exists() else []:
                template = case['template']
                if twin_plan.normalize(template['plan']) != (template['plan'], []):
                    print('FAIL', case['label'], 'needs repairs', twin_plan.normalize(template['plan'])[1])
                    bad = 1
                again.append(dict(case, opened=reopen(street, template)))
            more, text = run_node(setup + DRIVER, dict(inputs, pieces=[], moves=[], wings=[], again=again, output=None))
            print(text)
    return code or more or bad


def reopen(street, template):
    """The saved copy as the editor shows it."""
    ident = template['id']
    row = street.open_work(ident)
    light = base64.b64encode((street.ASSETS / 'light' / (ident + '.bin')).read_bytes()).decode()
    street.save_copy(ident, dict(round=row['round'], generation=row['generation'], template=template, light=light, thumbnail=None))
    return street.open_work(ident, 'copy')['opened']


def main():
    jobs = [subprocess.Popen([sys.executable, __file__, '--part', str(i)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding='utf-8', env=dict(os.environ, PYTHONIOENCODING='utf-8')) for i in range(PARTS)]
    texts = [job.communicate()[0] for job in jobs]  # All of them, before any check can raise.
    counts, edited = collections.Counter(), collections.defaultdict(set)
    for text in texts:
        for line in text.splitlines():
            if line.startswith('COUNTS '):
                counts.update(json.loads(line[7:]))
            elif line.startswith('EDITED '):
                ident, name = line[7:].split('|')
                edited[name].add(ident)
            elif line.strip():
                print(line)
    print(', '.join(f'{name}: {n}' for name, n in counts.items()))
    assert all(job.returncode == 0 for job in jobs), 'an edited wall did not save'
    for name in ('first paint', 'later paint', 'delete first', 'delete later'):
        assert len(edited[name]) == counts[name] == 28, (name, len(edited[name]), counts[name])
    for name in ('later window', 'delete later window'):
        print(name, 'on', len(edited[name]), 'plans')
        assert counts[name] == len(edited[name]) >= 15, (name, counts[name])
    assert counts['moved outlines'] == len(MOVES) and counts['wing'] == 1 and counts['window holes'] > 0
    assert counts['piece names'] == 1 and counts['stuck directions'] == 2 * 2 * PARTS
    print('ok walls in pieces and moved outlines become street plans')


if __name__ == '__main__':
    if '--part' in sys.argv:
        sys.exit(part(int(sys.argv[-1])))
    main()
