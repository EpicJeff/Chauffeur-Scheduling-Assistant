import {templateProblems, templateFootprint, outlineClass, outlineContains, translatePlan, stretchPlan, axisLimit, STRETCH_LIMIT} from './templates.js';
import {planMainFinishes,paintedBrick,UNTINTED_MATERIALS} from './types.js';
import {outlineFromWalls,inside} from './template_outline.js';
import {porchStairFootprint} from '../porch_stairs.js';
import {createRoofHeightQuery} from '../twin_roof.js';
import {roofPoint} from '../roof_supports.js';
import {PORCH_FIREPLACE} from '../porch_fireplaces.js';
import {roomFireplaceFrame, roomFireplaceError} from '../room_fireplaces.js';

const copy=v=>v===undefined?undefined:structuredClone(v), EPS=1e-5;
const object=v=>v&&typeof v==='object'&&!Array.isArray(v);
const equal=(a,b)=>{
  if(typeof a==='number'&&typeof b==='number')return Math.abs(a-b)<=EPS;
  if(a===b)return true;
  if(!a||!b||typeof a!=='object'||typeof b!=='object'||Array.isArray(a)!==Array.isArray(b))return false;
  const keys=Object.keys(a);
  return keys.length===Object.keys(b).length&&keys.every(k=>Object.hasOwn(b,k)&&equal(a[k],b[k]));
};
// Only compare the two editor plans. In particular, a bridge-only record
// which was not edited must never leak back into the authored plan.
function merge(base,opened,edited){
  if(equal(opened,edited))return copy(base);
  if(base===undefined)return copy(edited);
  if(Array.isArray(edited)&&edited.every(v=>object(v)&&typeof v.id==='string')){
    return edited.flatMap(v=>{
      const o=opened?.find(r=>r.id===v.id),b=base?.find(r=>r.id===v.id);
      const next=merge(b,o,v);return next===undefined?[]:[next];
    });
  }
  if(object(edited)&&object(opened)){
    const out={};
    for(const k of new Set([...Object.keys(base||{}),...Object.keys(opened),...Object.keys(edited)])){
      const value=Object.hasOwn(edited,k)?merge(base?.[k],opened[k],edited[k]):
        Object.hasOwn(opened,k)?undefined:copy(base?.[k]);
      if(value!==undefined)out[k]=value;
    }
    return out;
  }
  return copy(edited);
}
const box=p=>[Math.min(...p.map(v=>v[0])),Math.min(...p.map(v=>v[1])),Math.max(...p.map(v=>v[0])),Math.max(...p.map(v=>v[1]))];
const area=p=>Math.abs(p.reduce((n,v,i)=>{const q=p[(i+1)%p.length];return n+v[0]*q[1]-v[1]*q[0];},0)/2);
const outlineError='This outline has too many steps for the street. Simplify the walls and save again.';
const openError='The outside walls of this house do not close. Join them up and save again.';

// A least-area enclosing rectangle, L, T or U has its shoulders at a
// footprint coordinate. Try that finite grid in each street-facing frame.
function fittingOutline(template){
  const foot=templateFootprint(template),minimum=area(foot);
  const found=[],rotate=([x,y],r)=>r===0?[x,y]:r===1?[-y,x]:r===2?[-x,-y]:[y,-x];
  const consider=p=>{const size=area(p);if(size>=minimum-EPS&&size<=minimum*1.15+2*EPS)found.push({p,size});};
  const fits=({p})=>{
    if(!outlineContains(p,foot))return false; // The quickest of the questions below.
    const cls=outlineClass(p);
    return !!cls&&!templateProblems({...template,class:cls,fit_outline:p}).some(e=>e.startsWith('fit_outline')||e.startsWith('class'));
  };
  for(let r=0;r<4;r++){
    const f=foot.map(p=>rotate(p,r)),[a,b,c,d]=box(f);
    const xs=[...new Set(f.map(p=>p[0]))].filter(v=>v>a+EPS&&v<c-EPS).sort((a,b)=>a-b);
    const ys=[...new Set(f.map(p=>p[1]))].filter(v=>v>b+EPS&&v<d-EPS).sort((a,b)=>a-b);
    const add=p=>consider(p.map(v=>rotate(v,(4-r)%4)));
    add([[a,b],[c,b],[c,d],[a,d]]);
    for(const y of ys)for(const [i,x]of xs.entries()){
      add([[x,b],[c,b],[c,d],[a,d],[a,y],[x,y]]);
      for(const z of xs.slice(i+1)){
        add([[a,b],[x,b],[x,y],[z,y],[z,b],[c,b],[c,d],[a,d]]);
        add([[x,b],[z,b],[z,y],[c,y],[c,d],[a,d],[a,y],[x,y]]);
      }
    }
  }
  // Smallest first, so most are never looked at. Of equal ones, the first found.
  const smallest=[...found].sort((a,b)=>a.size-b.size).find(fits);
  return smallest?found.find(c=>c.size<=smallest.size+EPS&&fits(c)).p:null;
}

// Follow every list position by record identity, including nested porch parts.
function follow(path,from,to){
  const out=[];
  for(const key of path){
    let next=key;
    if(Array.isArray(from)&&Number.isInteger(key)&&from[key]?.id){
      next=Array.isArray(to)?to.findIndex(v=>v.id===from[key].id):-1;
      if(next<0)return null;
    }
    from=from?.[key];to=to?.[next];out.push(next);
    if(to===undefined)return null;
  }
  return out;
}
const get=(v,path)=>path.reduce((v,k)=>v?.[k],v);
// The brick colours a plan came with. They are the bricks' own look, not paint.
function naturalBricks(plan){
  const found={};
  (function walk(v){
    if(!v||typeof v!=='object')return;
    if(UNTINTED_MATERIALS.includes(v.id)&&typeof v.color==='string'){
      const color=v.color.toLowerCase(),list=found[v.id]??=[];
      if(color!=='#ffffff'&&!list.includes(color))list.push(color);
    }
    Object.values(v).forEach(walk);
  })(plan);
  for(const id of Object.keys(found))if(!found[id].length)delete found[id];
  return found;
}
function finishes(template,base,opened,edited){
  const paths=new Map(),add=p=>{if(typeof get(template.plan,p)?.color==='string')paths.set(JSON.stringify(p),p);};
  const walls=template.plan.buildings[0].walls||[],shipped=new Set(base.plan.buildings[0].walls?.map(w=>w.id));
  for(const p of base.accent_finishes||[]){
    const q=follow(p,base.plan,template.plan);if(q)add(q);
    // Every piece of a wall keeps the fixed colours of the whole wall.
    if(p[2]==='walls'){
      const rows=base.plan.buildings[0].walls;
      for(const [i,w]of walls.entries())if(!shipped.has(w.id)&&parentOf(w,rows)===rows[p[3]])add([...p.slice(0,3),i,...p.slice(4)]);
    }
  }
  const main=planMainFinishes(base.plan),b=base.plan.buildings[0];
  const defaults={...b.materials,siding:main.wall&&{id:main.wall.id,color:main.wall.accent||b.materials?.siding?.color},roof:main.roof&&{id:main.roof.id,color:main.roof.accent||b.materials?.roof?.color}};
  const identity=v=>v&&[v.id,v.color?.toLowerCase()];
  const natural=base.natural_bricks||naturalBricks(base.plan);
  function walk(v,path,role){
    if(!v||typeof v!=='object')return;
    if(typeof v.color==='string'){
      const oldPath=follow(path,edited,opened),old=oldPath&&get(opened,oldPath);
      const q=follow(path,edited,template.plan);
      if(q&&(paintedBrick(natural,v.id,v.color)||!(old?equal(identity(old),identity(v)):equal(identity(defaults[role]||defaults.siding),identity(v)))))add(q);
      return;
    }
    for(const [k,item]of Object.entries(v))walk(item,[...path,Array.isArray(v)?Number(k):k],['materials','faces','plane_materials'].includes(path.at(-1))?k:role);
  }
  walk(edited,[],'siding');
  if(paths.size)template.accent_finishes=[...paths.values()];else delete template.accent_finishes;
  // Kept from the first painted save on, when the plan no longer shows them.
  if(base.natural_bricks||[...paths.values()].some(p=>{const v=get(template.plan,p);return paintedBrick(natural,v.id,v.color);}))
    template.natural_bricks=copy(natural);
}

// Intervals occupied by rigid features. Roof ends and inside wall corners
// are zero-width barriers; apertures and porch parts protect their full span.
function barriers(b){
  const out=[[],[]],span=(a,z,k)=>out[k].push([Math.min(a,z),Math.max(a,z)]);
  const rect=r=>{if(r)for(const k of [0,1])span(r[k],r[k+2],k);};
  const poly=p=>{if(p?.length)rect(box(p));};
  for(const o of b.openings||[]){
    const w=b.walls?.find(w=>w.id===o.wall);if(!w)continue;
    const len=Math.hypot(...w.to.map((v,k)=>v-w.from[k]));if(!len)continue;
    for(const k of [0,1])span(...[-1,1].map(sign=>w.from[k]+(w.to[k]-w.from[k])*(o.at+sign*o.width/2)/len),k);
  }
  for(const o of b.openings||[])if(o.gable)for(const [k,key]of ['x','y'].entries())
    if(Number.isFinite(o[key]))span(o[key]-o.width/2,o[key]+o.width/2,k);
  // The chimney behind an outside fireplace stands clear of the wall.
  for(const f of b.fireplaces||[]){
    const w=b.walls?.find(w=>w.id===f.host?.wall),len=w&&Math.hypot(...w.to.map((v,k)=>v-w.from[k]));
    if(!len)continue;
    const reach=Math.max((f.width_ft??PORCH_FIREPLACE.width_ft.fallback)/2,(w.thickness||0)+2);
    rect([-1,1].flatMap(sign=>[0,1].map(k=>w.from[k]+(w.to[k]-w.from[k])*f.at/len+sign*reach)));
  }
  for(const s of b.roof?.sections||[]){
    if(s.dormer_of||/dormer/.test(s.roof_group||s.id||''))rect(s.rect);
    else if(s.rect)for(const k of [0,1])for(const v of [s.rect[k],s.rect[k+2]])span(v,v,k);
  }
  for(const e of b.roof?.extensions||[]){
    rect(e.rect);
    for(const key of ['x0','x1','to_x'])if(Number.isFinite(e[key]))span(e[key],e[key],0);
    for(const key of ['y0','y1','to_y'])if(Number.isFinite(e[key]))span(e[key],e[key],1);
  }
  for(const c of [...b.chimneys||[],...b.fixtures||[]]){
    if(c.rect)rect(c.rect);
    else if(c.at){const size=c.size_ft||[c.size||0,c.size||0];rect([...c.at.map((v,k)=>v-size[k]/2),...c.at.map((v,k)=>v+size[k]/2)]);}
  }
  for(const p of b.porches||[]){
    poly(p.polygon);
    for(const c of p.columns||[])if(c.at)rect([...c.at.map(v=>v-(c.size||0)/2),...c.at.map(v=>v+(c.size||0)/2)]);
    for(const s of p.stairs||[])poly(porchStairFootprint(b,p,s));
    for(const f of p.fireplaces||[]){
      const reach=Math.max(f.width_ft??PORCH_FIREPLACE.width_ft.fallback,f.depth_ft??PORCH_FIREPLACE.depth_ft.fallback)/2;
      if(f.at)rect([...f.at.map(v=>v-reach),...f.at.map(v=>v+reach)]);
    }
  }
  for(const p of [b.footprint,...(b.levels||[]).map(l=>l.outline)].filter(Boolean)){
    const signed=p.reduce((n,v,i)=>{const q=p[(i+1)%p.length];return n+v[0]*q[1]-v[1]*q[0];},0);
    p.forEach((v,i)=>{const a=p[(i+p.length-1)%p.length],z=p[(i+1)%p.length];
      if(signed*((v[0]-a[0])*(z[1]-v[1])-(v[1]-a[1])*(z[0]-v[0]))<0)for(const k of [0,1])span(v[k],v[k],k);
    });
  }
  return out.map(v=>v.sort((a,b)=>a[0]-b[0]||a[1]-b[1]));
}
function clearGaps(zones,blocked){
  let gaps=zones;
  for(const [lo,hi]of blocked)gaps=gaps.flatMap(([a,b])=>hi<=a+EPS||lo>=b-EPS?[[a,b]]:
    [[a,Math.min(b,lo)],[Math.max(a,hi),b]].filter(([a,b])=>b-a>EPS));
  return gaps;
}
// The authored zones were checked against the parts the plan shipped with, so
// only a new or moved part can close one. Both follow the house's re-centring.
function zones(template,base,offset){
  setZones(template,base,offset,false);
  // An old window can stand inside an authored zone and meet a new part there.
  if(!stuckAxes(template).length)return;
  setZones(template,base,offset,true);
  // What still cannot stretch stays as drawn. Without it the other direction
  // may be allowed more, so that one is tried again.
  const held=[];
  for(let stuck=stuckAxes(template);stuck.length;stuck=stuckAxes(template)){
    held.push(...stuck);setZones(template,base,offset,true,held);
  }
}
function stuckAxes(template){
  return ['x','y'].filter((axis,k)=>[-1,1].some(sign=>{
    const delta=[0,0];delta[k]=sign*axisLimit(template,axis)*(k?template.depth_ft:template.frontage_ft);
    if(delta[k])try{
      const b=stretchPlan(template.plan,template,delta).buildings[0];
      checkOpenings(b);return !!b.fireplaces?.some(f=>roomFireplaceError(b,f));
    }catch{return true;}
    return false;
  }));
}
function setZones(template,base,offset,every,held=[]){
  const foot=box(templateFootprint(template)),now=barriers(template.plan.buildings[0]);
  const old=barriers(base.plan.buildings[0]).map((v,k)=>v.map(r=>r.map(n=>n+offset[k])));
  const limits=[],fixed=[],elastic={};
  for(const [k,axis]of ['x','y'].entries()){
    const size=foot[k+2]-foot[k],lo=foot[k]+1,hi=foot[k+2]-1,limit=base.max_stretch??STRETCH_LIMIT;
    // A direction the plan holds fixed was fixed for a reason; keep it so.
    if(base.fixed_axes?.includes(axis)||held.includes(axis)){fixed.push(axis);elastic[axis]=[];continue;}
    const authored=(base.elastic?.[axis]||[]).map(r=>r.map(n=>n+offset[k]));
    const fresh=now[k].filter(r=>r[1]-r[0]>EPS&&(every||!old[k].some(v=>v[0]-r[0]<1e-4&&r[1]-v[1]<1e-4)));
    let gaps=clearGaps(authored.map(([a,b])=>[Math.max(a,lo),Math.min(b,hi)]).filter(([a,b])=>b>a+EPS),fresh);
    if(!gaps.length)gaps=clearGaps([[lo,hi]],now[k]).sort((a,b)=>(b[1]-b[0])-(a[1]-a[0])).slice(0,4).sort((a,b)=>a[0]-b[0]);
    const length=gaps.reduce((n,[a,b])=>n+b-a,0);
    // The contract wants the zones longer than the limit, by a hair.
    const capacity=length>limit*size+1.1e-6?length/size:Math.max(0,length/size-2e-6);
    // A plan that shipped with less than 5% keeps it while its zones allow it.
    if(capacity<=EPS||capacity<Math.min(.05,limit)){fixed.push(axis);elastic[axis]=[];}
    else{elastic[axis]=gaps;limits.push(Math.min(limit,capacity));}
  }
  delete template.stretch;template.elastic=elastic;
  if(fixed.length)template.fixed_axes=fixed;else delete template.fixed_axes;
  if(fixed.length===2)delete template.max_stretch;else template.max_stretch=Math.min(...limits);
}

function checkOpenings(b){
  for(const w of b.walls||[]){
    const length=Math.hypot(...w.to.map((v,k)=>v-w.from[k]));
    const openings=(b.openings||[]).filter(o=>o.wall===w.id);
    for(const [i,o]of openings.entries()){
      if(o.at-o.width/2 < -EPS||o.at+o.width/2 > length+EPS)
        throw new Error('This house cannot be used on the street yet: a door or window extends past the end of its wall.');
      if(openings.slice(i+1).some(v=>o.head>v.sill+EPS&&v.head>o.sill+EPS&&Math.abs(o.at-v.at)<(o.width+v.width)/2-EPS))
        throw new Error('This house cannot be used on the street yet: two doors or windows overlap.');
    }
  }
}

function recordIds(b){
  const ids={};
  function collect(v,key){if(!v||typeof v!=='object')return;if(Array.isArray(v)){ids[key]=new Set([...(ids[key]||[]),...v.map(r=>r?.id).filter(Boolean)]);v.forEach(r=>collect(r,key));}else for(const [k,w]of Object.entries(v))collect(w,k);}
  collect(b,'building');
  return ids;
}
function prune(b,known){
  // Cascading record references: remove a hosted piece with its carrier. Only
  // a record the house used to have counts: a roof section's `roof` is often
  // just a group name, and must never cost the house that section.
  const kinds={level:'levels',wall:'walls',section:'sections',roof:'sections',room:'rooms',porch:'porches'};
  let changed=true;
  while(changed){
    changed=false;
    const ids=recordIds(b);
    function walk(v,name){
      if(Array.isArray(v))return v.filter(r=>{
        if(!object(r))return true;
        // Roof edges are counted by their place in the list, so one stays
        // when the wall under it has gone.
        if(name==='edges'){if(r.wall&&!ids.walls?.has(r.wall))delete r.wall;return true;}
        const bad=Object.entries(kinds).some(([key,kind])=>typeof r[key]==='string'&&known.some(v=>v[kind]?.has(r[key]))&&!ids[kind]?.has(r[key]));
        if(bad)changed=true;return !bad;
      }).map(r=>walk(r));
      if(object(v))for(const k of Object.keys(v))v[k]=walk(v[k],k);
      return v;
    }
    walk(b);
  }
}

// The editor's own bookkeeping: worked out again whenever the plan is opened.
const BOOKKEEPING=['joints','flags','checked_flags','proposals','porches_detail','extensions','fixtures','ha_display',
  'position_from','foundation_src'];
// What the street does not show. The words go into the note after a save.
const LEFT_OUT={
  site:'The site was left out.',garden:'The garden was left out.',items:'The items were left out.',
  furniture:'The furniture was left out.',lights:'The lights were left out.',light_fixtures:'The lights were left out.',
  devices:'The devices were left out.',anchors:'The switches, meters and other equipment were left out.',
  effect_fixtures:'The water and fire effects were left out.',camera_views:'The camera views were left out.',
  climate_zones:'The heating and cooling zones were left out.',runs:'The indoor cabinets were left out.',
  stairs:'The indoor stairs were left out.',solar_zones:'The solar panels were left out.',
};
// Links to the household's own devices and rooms never go into a street plan.
const HOUSEHOLD=['ha_area','fire','entity','device'];
// Where a piece stood before it was edited.
const HISTORY=['read_geometry'];
const empty=v=>v==null||typeof v==='object'&&!Object.keys(v).length;
const drawn=v=>!['ghost','proposal'].includes(v.state);
function unlink(v){
  if(Array.isArray(v))v.forEach(unlink);
  else if(object(v)){for(const k of [...HOUSEHOLD,...HISTORY])delete v[k];Object.values(v).forEach(unlink);}
  return v;
}
// Who made a record is the editor's own note, and can appear on one nobody touched.
function keepSource(now,was){
  if(Array.isArray(now)&&Array.isArray(was))for(const v of now){if(v?.id)keepSource(v,was.find(o=>o?.id===v.id));}
  else if(object(now)&&object(was)){
    if(was.src===undefined)delete now.src;else now.src=copy(was.src);
    for(const [k,v]of Object.entries(now))if(k!=='src')keepSource(v,was[k]);
  }
}
// The editor snaps every porch and room outline to its walls again on each
// save. Unless a wall around it really changed, that is not the person's edit.
function keepOutlines(b,was){
  const near=(p,a,z)=>{const d=z.map((v,k)=>v-a[k]),n=d[0]*d[0]+d[1]*d[1],t=n&&Math.max(0,Math.min(1,((p[0]-a[0])*d[0]+(p[1]-a[1])*d[1])/n));
    return Math.hypot(...p.map((v,k)=>v-a[k]-t*d[k]))<.05;};
  const probes=w=>[w.from,w.from.map((v,k)=>(v+w.to[k])/2),w.to];
  // A wall cut in two still covers the same line.
  const changed=(from,to)=>(from||[]).filter(w=>probes(w).some(p=>!to?.some(v=>v.level===w.level&&near(p,v.from,v.to))));
  const added=changed(b.walls,was.walls),removed=changed(was.walls,b.walls);
  for(const kind of ['rooms','porches'])for(const r of b[kind]||[]){
    const old=was[kind]?.find(v=>v.id===r.id),p=r.polygon;
    if(!p?.length||!old?.polygon||r.level!==old.level||equal(p,old.polygon))continue;
    const edge=v=>p.some((a,i)=>near(v,a,p[(i+1)%p.length]));
    if(!added.some(w=>w.level===r.level&&probes(w).some(edge))
      &&!removed.some(w=>w.level===r.level&&probes(w).some(v=>edge(v)||outlineContains(p,[v]))))r.polygon=copy(old.polygon);
  }
}
// Give the edited house back everything the street leaves out, as it was opened.
function streetParts(e,o,notes){
  const note=text=>{if(!notes.includes(text))notes.push(text);};
  const put=(to,from,key)=>{if(from[key]===undefined)delete to[key];else to[key]=copy(from[key]);};
  const b=e.buildings[0],was=o.buildings[0];
  for(const [to,from]of [[e,o],[b,was]]){
    // Lights are anchors too; do not name them twice.
    for(const [key,text]of Object.entries(LEFT_OUT)){
      const mine=v=>key==='anchors'?(v||[]).filter(a=>a.kind!=='light'):v;
      if(!equal(mine(to[key]),mine(from[key]))&&!empty(to[key]))note(text);
      put(to,from,key);
    }
    for(const key of BOOKKEEPING)put(to,from,key);
    // Adding a piece and taking it away again leaves an empty list behind.
    for(const [key,v]of Object.entries(to))if(Array.isArray(v)&&!v.length&&from[key]===undefined)delete to[key];
  }
  for(const key of new Set([...Object.keys(e),...Object.keys(o)]))if(!['buildings','schema','units'].includes(key))put(e,o,key);
  for(const key of ['flags','choices'])if(b.roof)put(b.roof,was.roof||{},key);
  // Only a fireplace set into an outside wall has a chimney to see outside.
  const outside=f=>drawn(f)&&f.placement==='flush',fires=b.fireplaces||[],indoor=fires.filter(f=>drawn(f)&&!outside(f));
  if(indoor.length&&!equal(fires,was.fireplaces||[]))note(indoor.length===1?'The indoor fireplace was left out.':'The indoor fireplaces were left out.');
  for(const body of [b,was])if(body.fireplaces){
    body.fireplaces=body.fireplaces.filter(outside);if(!body.fireplaces.length)delete body.fireplaces;
  }
  for(const w of [...b.walls||[],...was.walls||[]]){delete w.joints;delete w.flagged;}
  keepOutlines(b,was);keepSource(b,was);
  unlink(b);unlink(was);
}

// Each piece the editor cuts from a wall has the whole wall's id with a number
// behind it, on the same floor. The wall itself when it is still there, or else
// the nearest one it was cut from. Any other id with a ~ in it is just a name.
function parentOf(piece,walls){
  const from=(walls||[]).filter(w=>w.level===piece.level&&piece.id.startsWith(w.id)&&/^(~\d+)*$/.test(piece.id.slice(w.id.length)));
  return from.sort((a,b)=>b.id.length-a.id.length)[0];
}
// Opening a plan can cut one of its walls into pieces. While nobody touches
// them the street plan keeps the whole wall. Any difference in the pieces puts
// the pieces themselves in its place, with what stands on them.
function usePieces(b,base,opened,edited){
  const shippedWalls=base.walls||[],byId=rows=>[...rows].sort((a,b)=>a.id.localeCompare(b.id)),ids=rows=>rows.map(w=>w.id).sort();
  // A shipped piece can also have been joined to the wall it came from.
  const cut=new Set(opened.walls.map(w=>parentOf(w,shippedWalls)));
  const holder=new Map(shippedWalls.map(w=>{
    const joined=!cut.has(w)&&parentOf(w,opened.walls);
    return [w,(joined&&parentOf(joined,shippedWalls)||w).id];
  }));
  const group=w=>w&&holder.get(parentOf(w,shippedWalls));
  const mine=(rows,id)=>(rows||[]).filter(w=>group(w)===id);
  // What stood on a piece that was deleted still names it, and goes with it.
  const named=id=>edited.walls.find(w=>w.id===id)||opened.walls.find(w=>w.id===id);
  const hosts=new Set([...b.roof?.sections||[],...b.roofs||[]].map(r=>r.host?.wall));
  for(const id of new Set(shippedWalls.map(group))){
    const shipped=mine(shippedWalls,id),before=mine(opened.walls,id),after=mine(edited.walls,id);
    if(equal(ids(shipped),ids(before)))continue;
    // A roof held by a piece is measured along that piece.
    const untouched=equal(byId(before),byId(after))&&!after.some(w=>hosts.has(w.id));
    if(untouched&&shipped.every(w=>b.walls.some(v=>v.id===w.id)))continue;
    const pieces=copy(untouched?shipped:after);
    if(shipped.every(w=>w.kind===undefined))for(const w of pieces)if(w.kind==='solid')delete w.kind;
    const at=b.walls.findIndex(w=>group(w)===id);
    b.walls=b.walls.filter(w=>group(w)!==id);
    b.walls.splice(at<0?b.walls.length:at,0,...pieces);
    if(untouched)continue;
    for(const [kind,host]of [['openings',o=>o],['fireplaces',f=>f.host]])for(const piece of b[kind]||[]){
      const now=edited[kind]?.find(v=>v.id===piece.id),wall=now&&host(now)?.wall;
      if(wall&&group(named(wall))===id){host(piece).wall=wall;piece.at=now.at;}
    }
  }
  // What names a piece of a wall that stayed whole names the whole wall.
  const has=new Set(b.walls.map(w=>w.id));
  (function rename(v){
    if(!v||typeof v!=='object')return;
    if(typeof v.wall==='string'&&!has.has(v.wall)){
      const piece=edited.walls.find(w=>w.id===v.wall),whole=piece&&parentOf(piece,b.walls);
      if(whole)v.wall=whole.id;
    }
    for(const [k,w]of Object.entries(v))if(!['walls','openings','fireplaces'].includes(k))rename(w);
  })(b);
}
// Something put or moved on one piece of a wall belongs, in the street plan, to
// the whole wall that piece was split from, at its distance along the whole.
function onWholeWalls(b,opened,edited){
  const line=w=>w.to.map((v,k)=>v-w.from[k]),length=v=>Math.hypot(...v);
  for(const [kind,host]of [['openings',o=>o],['fireplaces',f=>f.host]])for(const piece of b[kind]||[]){
    const find=body=>body[kind]?.find(v=>v.id===piece.id),was=find(opened),now=find(edited),id=now&&host(now)?.wall;
    if(!id||was&&was.at===now.at&&host(was)?.wall===id)continue;
    const part=edited.walls.find(w=>w.id===id),whole=part&&parentOf(part,b.walls);
    if(!part||!whole||equal([part.from,part.to],[whole.from,whole.to]))continue;
    const p=line(part),w=line(whole),at=part.from.map((v,k)=>v+p[k]*now.at/length(p)-whole.from[k]);
    host(piece).wall=whole.id;piece.at=(at[0]*w[0]+at[1]*w[1])/length(w);
  }
}

// The editor marks every wall a person draws as an inside wall, and the street
// shows outside walls only. So the finished house itself says which walls can
// be seen from outside: those with open air beside them, at any height. Nothing
// is remembered from an earlier save, so nothing can go stale.
const STEP=1,BESIDE=.45; // feet between two looks at a wall, and from its line to the air beside it
const UNDER=.25; // the highest look, this far under the top of the wall
// Is there open air at a point of this house, at a height?
function openAir(body){
  const levels=body.levels||[],floors=levels.filter(l=>l.outline?.length),top=l=>l.elevation+(l.ceiling??9);
  const roofs=(body.roof?.sections||[]).filter(s=>drawn(s)&&s.rect?.length===4).map(section=>{
    const floor=levels.find(l=>l.id===section.level);
    if(Number.isFinite(section.plate))return {section,floor};
    // A roof that names no height stands on the walls of its floor.
    return {section:{...section,plate:top(floor||levels.reduce((a,b)=>top(b)>top(a)?b:a))},floor};
  });
  // The roof of a room is one of its own storey. One further down is no roof for
  // the rooms upstairs, however high its ridge comes up beside them, unless it
  // stands on their walls. One further up hangs over the air above the room.
  const ownRoof=(l,{section,floor})=>!floor?Math.abs(section.plate-top(l))<=2:
    Math.abs(floor.elevation-l.elevation)<=EPS||floor.elevation<l.elevation&&section.plate>=top(l)-2;
  const higherRoof=(l,{section,floor})=>floor?floor.elevation>l.elevation+EPS:section.plate>top(l)+2;
  const pick=test=>new Map(levels.map(l=>[l,roofs.filter(r=>test(l,r)).map(r=>r.section)]));
  const own=pick(ownRoof),higher=pick(higherRoof),heightOf=createRoofHeightQuery();
  // An eave is no cover for the ground beside the house.
  const over=(s,p)=>{const q=s.roof_frame?roofPoint(s,p,true):p;return q.every((v,k)=>v>=s.rect[k]-EPS&&v<=s.rect[k+2]+EPS);};
  const cover=(sections,p)=>heightOf(sections.filter(s=>over(s,p)),...p);
  const levelOf=w=>levels.find(l=>l.id===w.level),height=(w,l)=>l.elevation+(w.height??l.ceiling??9);
  // Is there open air here beside this wall, at each height? A room without a
  // roof of its own is still indoors under a roof further up, but only up to the
  // floor above it, or as high as this wall of its own goes.
  const openAt=(w,p)=>{
    const here=floors.filter(l=>inside(l.outline,p)),lids=new Map();
    const lid=room=>{
      if(!lids.has(room))lids.set(room,cover(own.get(room),p)??Math.min(Math.max(top(room)+1,room.id===w.level?height(w,room):0),cover(higher.get(room),p)??-Infinity));
      return lids.get(room);
    };
    const roomAt=z=>{let room=null;for(const l of here)if(l.elevation<=z&&(!room||l.elevation>room.elevation))room=l;return room;};
    const open=z=>{const room=roomAt(z);return !room||lid(room)<z&&!(z<=top(room)+1&&here.some(l=>l.elevation>z));};
    // A roof that reaches out over the lower roof beside it leaves a strip of air
    // between the two, up to where its own slope starts.
    const between=z=>{
      const roofs=own.get(roomAt(z))?.filter(s=>over(s,p))||[],up=roofs.filter(s=>heightOf([s],...p)>=z);
      return up.length>0&&up.length<roofs.length&&up.every(s=>s.plate>z);
    };
    return {open,strip:z=>open(z)||between(z)};
  };
  // The heights where a wall stands at this point: a roof can cut it lower. The
  // last one is just under its top, for a strip that a lower roof leaves open.
  const cutting=new Map(levels.map(l=>[l,[...own.get(l),...higher.get(l)]]));
  const heights=(w,p)=>{
    const level=levelOf(w),foot=level.elevation,head=Math.min(height(w,level),heightOf(cutting.get(level),...p)??Infinity),low=[];
    for(let z=foot+1;z<=head-1;z+=STEP)low.push(z);
    return {low:low.length?low:[(foot+Math.max(foot,head))/2],last:Math.max(foot,head-UNDER)};
  };
  return {openAt,heights,outline:id=>levels.find(l=>l.id===id)?.outline,has:id=>levels.some(l=>l.id===id)};
}
const span=w=>Math.hypot(...w.to.map((v,k)=>v-w.from[k]));
const toRight=w=>{const n=span(w);return [(w.to[1]-w.from[1])/n,(w.from[0]-w.to[0])/n];};
// The spots to look at along a wall, on its line and on both its faces.
function spots(w){
  const n=toRight(w),steps=Math.max(4,Math.ceil(span(w)/STEP));
  return Array.from({length:steps},(_,i)=>{
    const p=w.from.map((v,k)=>v+(w.to[k]-v)*(i+.5)/steps),beside=d=>p.map((v,k)=>v+n[k]*d);
    return {p,left:beside(-BESIDE),right:beside(BESIDE)};
  });
}
// The face the twin takes for the outside one when nothing else is said.
function usualFace(air,w){
  const n=toRight(w),outline=air.outline(w.level);
  return outline?.length&&inside(outline,w.from.map((v,k)=>(v+w.to[k])/2+n[k]*.1))?'left':'right';
}
// The faces with open air beside them, the main one first: gables and trim go there.
function openFaces(air,w){
  const rows=spots(w).map(r=>({...r,...air.heights(w,r.p)}));
  const seen=look=>['left','right'].filter(side=>
    rows.filter(r=>look(r,air.openAt(w,r[side]))).length*span(w)/rows.length>=Math.min(.5,span(w)/2));
  // The strip under the top only matters on a wall with nothing else to show.
  let faces=seen((r,air)=>r.low.some(air.open));if(!faces.length)faces=seen((r,air)=>air.strip(r.last));
  return usualFace(air,w)==='right'?faces.reverse():faces;
}
const facesOf=(air,w)=>!w.exterior?[]:w.outside_faces||[usualFace(air,w)];
function markFaces(air,w,faces){
  w.exterior=!!faces.length;
  if(!w.exterior)delete w.cladding_split; // Lower cladding belongs to outside walls.
  if(faces.length===2||faces.length&&faces[0]!==usualFace(air,w))w.outside_faces=[...faces];else delete w.outside_faces;
}
function outsideWalls(b,base){
  const now=openAir(b),was=openAir(base),shape=w=>[w.level,w.kind||'solid',w.height,w.from,w.to];
  // Nothing changed beside this stretch: the same air at the same places.
  const still=w=>spots(w).every(r=>{
    const heights=[was,now].flatMap(air=>{const {low,last}=air.heights(w,r.p);return [...low,last];});
    return ['left','right'].every(side=>{const a=was.openAt(w,r[side]),b=now.openAt(w,r[side]);return heights.every(z=>a.open(z)===b.open(z)&&a.strip(z)===b.strip(z));});
  });
  // The stretch of a shipped wall that a piece of it covers, on the shipped
  // line: the editor moves a line by up to .3 ft when it opens a plan.
  const stretch=(w,v)=>{
    const n=span(v),d=v.to.map((x,k)=>(x-v.from[k])/n),at=p=>[0,1].reduce((s,k)=>s+(p[k]-v.from[k])*d[k],0);
    const [a,z]=[w.from,w.to].map(at),off=p=>Math.abs((p[0]-v.from[0])*d[1]-(p[1]-v.from[1])*d[0]);
    if(z<=a||off(w.from)>.35||off(w.to)>.35||a<-.35||z>n+.35)return null;
    const point=s=>v.from.map((x,k)=>x+d[k]*Math.max(0,Math.min(n,s)));
    return {...v,from:point(a),to:point(z)};
  };
  for(const w of b.walls||[]){
    const v=parentOf(w,base.walls);
    if(v&&equal(shape(w),shape(v))&&(!span(w)||!now.has(w.level)||usualFace(now,w)===usualFace(was,v)&&still(v))){
      // Nobody touched this wall or what is beside it.
      for(const key of ['exterior','outside_faces'])if(v[key]===undefined)delete w[key];else w[key]=copy(v[key]);
      continue;
    }
    if(w.kind==='separator'||!drawn(w)||!now.has(w.level)||!span(w)){delete w.outside_faces;continue;}
    let faces=openFaces(now,w);
    // A few shipped walls are marked by hand, against the rule. A piece of one
    // keeps that mark until something beside it changes.
    const part=v&&v.kind!=='separator'&&stretch(w,v);
    if(part&&still(part)&&!equal(facesOf(was,v),openFaces(was,v)))faces=facesOf(was,v);
    markFaces(now,w,faces);
  }
}

export function templateFromEdit(base,opened,edited){
  const id=opened?.buildings?.[0]?.id;
  const building=edited?.buildings?.find(b=>b.id===id);
  if(!id||!building)throw new Error('The house that was opened is missing. Add it back before saving.');
  if(Math.abs((building.rotation||0)%360)>EPS)throw new Error('This house has been turned. Turn it back so the street is at the front before saving.');
  // A roof held by a wall turns with it; the street can only stretch straight ones.
  if(building.roof?.sections?.some(s=>Math.abs(s.roof_frame?.angle||0)>EPS))
    throw new Error('A roof on this house is turned at an angle, because the wall that holds it is slanted. Straighten that wall and save again.');
  const notes=[];
  if(edited.buildings.length>1)notes.push('Other buildings were left out.');
  const e={...copy(edited),buildings:[copy(building)]},o=copy(opened);
  streetParts(e,o,notes);
  e.buildings[0].name=o.buildings[0].name;
  if(equal(o,e))return {template:copy(base),notes};
  const template=copy(base);template.plan=merge(base.plan,o,e);template.optional=[];
  const b=template.plan.buildings[0];
  // A dormer is measured along the edge of its roof, so the two go together.
  if(b.dormers?.length&&!b.roofs)b.roofs=copy(e.buildings[0].roofs);
  usePieces(b,base.plan.buildings[0],o.buildings[0],e.buildings[0]);
  // A fireplace is only drawn in a room, and most street plans name none.
  for(const f of e.buildings[0].fireplaces||[]){
    const room=roomFireplaceFrame(e.buildings[0],f)?.room;
    if(!room||!b.fireplaces?.some(v=>v.id===f.id)||b.rooms?.some(r=>r.id===room.id))continue;
    const {joints,...kept}=copy(room);(b.rooms??=[]).push(kept);
  }
  onWholeWalls(b,o.buildings[0],e.buildings[0]);
  for(const s of b.roof?.sections||[])s.pitch_source??='default';
  const known=[recordIds(base.plan.buildings[0]),recordIds(o.buildings[0])];
  // A porch outlives its roof.
  const sections=new Set((b.roof?.sections||[]).map(s=>s.id));
  for(const p of b.porches||[])if(p.roof&&known.some(v=>v.sections?.has(p.roof))&&!sections.has(p.roof))delete p.roof;
  prune(b,known);
  // The editor leaves the saved outlines alone when walls move, so they are
  // drawn again from the outside walls before the house is measured.
  const reshape=(points,level)=>{
    const next=outlineFromWalls(points,o.buildings[0].walls||[],e.buildings[0].walls||[],level);
    if(!next)throw new Error(openError);
    return copy(next);
  };
  if(equal(o.buildings[0].footprint,e.buildings[0].footprint)&&b.footprint)b.footprint=reshape(b.footprint);
  for(const l of b.levels||[]){
    const before=o.buildings[0].levels.find(v=>v.id===l.id),after=e.buildings[0].levels.find(v=>v.id===l.id);
    if(l.outline?.length&&before&&after&&equal(before.outline,after.outline))l.outline=reshape(l.outline,l.id);
  }
  outsideWalls(b,base.plan.buildings[0]);
  const geometry=body=>({walls:(body.walls||[]).map(w=>({id:w.id,level:w.level,from:w.from,to:w.to,footprint:w.footprint})).sort((a,b)=>a.id.localeCompare(b.id)),
    footprint:body.footprint,levels:(body.levels||[]).map(l=>({id:l.id,outline:l.outline})).sort((a,b)=>a.id.localeCompare(b.id))});
  const wallsChanged=!equal(geometry(o.buildings[0]),geometry(e.buildings[0]));
  const foot=templateFootprint(template);
  if(!foot?.length)throw new Error(outlineError);
  const [x0,y0,x1,y1]=box(foot);
  // Last digits are left alone, so repeated saves never drift.
  const offset=[-(x0+x1)/2,-(y0+y1)/2].map(v=>Math.abs(v)<EPS?0:v),near=(v,was)=>Math.abs(v-was)<EPS?was:v;
  try {template.plan=translatePlan(template.plan,offset);}
  catch(error){throw new Error('This house cannot be used on the street yet: one part uses a position that the street does not understand.',{cause:error});}
  if(template.fit_outline)template.fit_outline=template.fit_outline.map(p=>p.map((v,k)=>v+offset[k]));
  // Building position is an editor placement, not part of a street plan.
  template.plan.buildings[0].position=[0,0];
  template.frontage_ft=near(x1-x0,base.frontage_ft);template.depth_ft=near(y1-y0,base.depth_ft);
  if(wallsChanged)delete template.derived_openings_skipped;
  if(!equal(foot,templateFootprint(base)))delete template.fit_outline;
  template.class=outlineClass(template.fit_outline||templateFootprint(template));
  if(!template.class){
    const candidate=fittingOutline(template);
    if(!candidate)throw new Error(outlineError);
    template.fit_outline=candidate;template.class=outlineClass(candidate);
  }
  if(!b.foundation)delete template.street_slab;
  checkOpenings(template.plan.buildings[0]);
  zones(template,base,offset);
  finishes(template,base,o,e);
  const errors=templateProblems(template);
  const words={version:'the plan version is not supported',id:'the plan needs a valid name',source:'the source information is incomplete',
    plan:'it needs one house plan in feet',footprint:'the walls need a usable outline','footprint centre':'the wall outline could not be centred',
    frontage_ft:'the width could not be measured',depth_ft:'the depth could not be measured',class:'the outline has no supported shape',
    'class does not match footprint':'the shape does not match the walls',max_stretch:'the clear stretch zones are too short',
    fixed_axes:'the directions that stay fixed are invalid','elastic.x':'there is no clear space to stretch the width',
    'elastic.y':'there is no clear space to stretch the depth'};
  if(errors.length)throw new Error('This house cannot be used on the street yet: '+errors.map(e=>words[e]||
    (e.startsWith('accent_finishes')?'a kept colour no longer belongs to a finish':e.startsWith('fit_outline')?'the simpler outline does not fit the walls':'a part of the house needs repair')).join('; ')+'.');
  return {template,notes};
}
