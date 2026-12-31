import {templateProblems, templateFootprint, outlineClass, translatePlan, STRETCH_LIMIT} from './templates.js';
import {planMainFinishes} from './types.js';
import {porchStairFootprint} from '../porch_stairs.js';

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

// A least-area enclosing rectangle, L, T or U has its shoulders at a
// footprint coordinate. Try that finite grid in each street-facing frame.
function fittingOutline(template){
  const foot=templateFootprint(template),minimum=area(foot);
  let best=null,bestArea=minimum*1.15+EPS;
  const rotate=([x,y],r)=>r===0?[x,y]:r===1?[-y,x]:r===2?[-x,-y]:[y,-x];
  const consider=p=>{
    const size=area(p);if(size<minimum-EPS||size>bestArea+EPS)return;
    const cls=outlineClass(p);if(!cls)return;
    const errors=templateProblems({...template,class:cls,fit_outline:p});
    if(errors.some(e=>e.startsWith('fit_outline')||e.startsWith('class')))return;
    if(!best||size<bestArea-EPS){best=p;bestArea=size;}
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
  return best;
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
function finishes(template,base,opened,edited){
  const paths=new Map(),add=p=>{if(typeof get(template.plan,p)?.color==='string')paths.set(JSON.stringify(p),p);};
  for(const p of base.accent_finishes||[]){const q=follow(p,base.plan,template.plan);if(q)add(q);}
  const main=planMainFinishes(base.plan),b=base.plan.buildings[0];
  const defaults={...b.materials,siding:main.wall&&{id:main.wall.id,color:main.wall.accent||b.materials?.siding?.color},roof:main.roof&&{id:main.roof.id,color:main.roof.accent||b.materials?.roof?.color}};
  const identity=v=>v&&[v.id,v.color?.toLowerCase()];
  function walk(v,path,role){
    if(!v||typeof v!=='object')return;
    if(typeof v.color==='string'){
      const oldPath=follow(path,edited,opened),old=oldPath&&get(opened,oldPath);
      const q=follow(path,edited,template.plan);
      if(q&&!(old?equal(identity(old),identity(v)):equal(identity(defaults[role]||defaults.siding),identity(v))))add(q);
      return;
    }
    for(const [k,item]of Object.entries(v))walk(item,[...path,Array.isArray(v)?Number(k):k],['materials','faces','plane_materials'].includes(path.at(-1))?k:role);
  }
  walk(edited,[],'siding');
  if(paths.size)template.accent_finishes=[...paths.values()];else delete template.accent_finishes;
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
  const foot=box(templateFootprint(template)),now=barriers(template.plan.buildings[0]);
  const old=barriers(base.plan.buildings[0]).map((v,k)=>v.map(r=>r.map(n=>n+offset[k])));
  const limits=[],fixed=[],elastic={};
  for(const [k,axis]of ['x','y'].entries()){
    const size=foot[k+2]-foot[k],lo=foot[k]+1,hi=foot[k+2]-1,limit=base.max_stretch??STRETCH_LIMIT;
    // A direction the plan holds fixed was fixed for a reason; keep it so.
    if(base.fixed_axes?.includes(axis)){fixed.push(axis);elastic[axis]=[];continue;}
    const authored=(base.elastic?.[axis]||[]).map(r=>r.map(n=>n+offset[k]));
    const fresh=now[k].filter(r=>r[1]-r[0]>EPS&&!old[k].some(v=>v[0]-r[0]<1e-4&&r[1]-v[1]<1e-4));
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
    function walk(v){
      if(Array.isArray(v))return v.filter(r=>{
        if(!object(r))return true;
        const bad=Object.entries(kinds).some(([key,kind])=>typeof r[key]==='string'&&known.some(v=>v[kind]?.has(r[key]))&&!ids[kind]?.has(r[key]));
        if(bad)changed=true;return !bad;
      }).map(walk);
      if(object(v))for(const k of Object.keys(v))v[k]=walk(v[k]);
      return v;
    }
    walk(b);
  }
}

export function templateFromEdit(base,opened,edited){
  const id=opened?.buildings?.[0]?.id;
  const building=edited?.buildings?.find(b=>b.id===id);
  if(!id||!building)throw new Error('The house that was opened is missing. Add it back before saving.');
  if(Math.abs((building.rotation||0)%360)>EPS)throw new Error('This house has been turned. Turn it back so the street is at the front before saving.');
  const notes=[];
  if(edited.buildings.length>1)notes.push('Other buildings were left out.');
  const kinds=['site','garden','items','furniture','lights','devices'];
  const e=copy(opened),o=copy(opened);e.buildings=[copy(building)];
  for(const kind of kinds){
    if(!equal(edited[kind],opened[kind])&&edited[kind]!=null)notes.push(`The ${kind} ${['items','lights','devices'].includes(kind)?'were':'was'} left out.`);
    if(!equal(building[kind],opened.buildings[0][kind])&&building[kind]!=null&&!notes.some(n=>n.startsWith(`The ${kind} `)))notes.push(`The ${kind} ${['items','lights','devices'].includes(kind)?'were':'was'} left out.`);
    e.buildings[0][kind]=copy(o.buildings[0][kind]);
    if(e.buildings[0][kind]===undefined)delete e.buildings[0][kind];
  }
  e.buildings[0].name=o.buildings[0].name;
  if(equal(o,e))return {template:copy(base),notes};
  const template=copy(base);template.plan=merge(base.plan,o,e);template.optional=[];
  const b=template.plan.buildings[0];
  // The bridge can split an authored wall around a porch. Once a split
  // carrier is moved, retain that carrier family and its remeasured openings
  // together; a base opening's distance belongs to the unsplit carrier.
  for(const w of base.plan.buildings[0].walls||[]){
    const before=o.buildings[0].walls.find(v=>v.id===w.id),after=e.buildings[0].walls.find(v=>v.id===w.id);
    if(!before||!after||equal([before.from,before.to],[after.from,after.to])||equal([w.from,w.to],[before.from,before.to]))continue;
    const family=id=>id===w.id||id.startsWith(w.id+'~');
    const carriers=e.buildings[0].walls.filter(v=>family(v.id));
    b.walls=b.walls.filter(v=>!family(v.id)).concat(copy(carriers));
    const openingIds=new Set(base.plan.buildings[0].openings.filter(v=>v.wall===w.id).map(v=>v.id));
    b.openings=b.openings.filter(v=>!openingIds.has(v.id)&&!family(v.wall||''))
      .concat(copy(e.buildings[0].openings.filter(v=>family(v.wall||''))));
  }
  const known=[recordIds(base.plan.buildings[0]),recordIds(o.buildings[0])];
  // A porch outlives its roof.
  const sections=new Set((b.roof?.sections||[]).map(s=>s.id));
  for(const p of b.porches||[])if(p.roof&&known.some(v=>v.sections?.has(p.roof))&&!sections.has(p.roof))delete p.roof;
  prune(b,known);
  // Some editor wall operations leave the cached outline alone. Move its
  // matching vertices with the wall endpoints before measuring the house.
  const endpoints=[];
  for(const w of o.buildings[0].walls||[]){
    const after=e.buildings[0].walls.find(v=>v.id===w.id);if(!after)continue;
    for(const key of ['from','to'])if(!equal(w[key],after[key]))endpoints.push({level:w.level,from:w[key],to:after[key]});
  }
  const reshape=(points,level)=>points?.map(p=>copy(endpoints.find(v=>(level===undefined||v.level===level)&&equal(v.from,p))?.to||p));
  if(equal(o.buildings[0].footprint,e.buildings[0].footprint)&&b.footprint)b.footprint=reshape(b.footprint);
  for(const l of b.levels||[]){
    const before=o.buildings[0].levels.find(v=>v.id===l.id),after=e.buildings[0].levels.find(v=>v.id===l.id);
    if(before&&after&&equal(before.outline,after.outline))l.outline=reshape(l.outline,l.id);
  }
  const geometry=body=>({walls:(body.walls||[]).map(w=>({id:w.id,level:w.level,from:w.from,to:w.to,footprint:w.footprint})).sort((a,b)=>a.id.localeCompare(b.id)),
    footprint:body.footprint,levels:(body.levels||[]).map(l=>({id:l.id,outline:l.outline})).sort((a,b)=>a.id.localeCompare(b.id))});
  const wallsChanged=!equal(geometry(o.buildings[0]),geometry(e.buildings[0]));
  const foot=templateFootprint(template);
  if(!foot?.length)throw new Error(outlineError);
  const [x0,y0,x1,y1]=box(foot);
  // Last digits are left alone, so repeated saves never drift.
  const offset=[-(x0+x1)/2,-(y0+y1)/2].map(v=>Math.abs(v)<EPS?0:v),near=(v,was)=>Math.abs(v-was)<EPS?was:v;
  try {template.plan=translatePlan(template.plan,offset);}
  catch(error){throw new Error('This house cannot be used on the street yet: one part uses a position that the street does not understand.');}
  if(template.fit_outline)template.fit_outline=template.fit_outline.map(p=>p.map((v,k)=>v+offset[k]));
  // Building position is an editor placement, not part of a street plan.
  template.plan.buildings[0].position=[0,0];
  template.frontage_ft=near(x1-x0,base.frontage_ft);template.depth_ft=near(y1-y0,base.depth_ft);
  if(wallsChanged){delete template.fit_outline;delete template.derived_openings_skipped;}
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
