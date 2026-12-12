// Pure neighbour types. Feet throughout; fit.rotation is radians in the plan
// XY frame (Three uses a positive Y rotation). Plans are centred on their
// front-aligned bounding box, with the street in -Y. Mirror negates local X.
const copy = value => JSON.parse(JSON.stringify(value));
const clamp = v => Math.max(.9, Math.min(1.1, v));
const cross = (a, b, c) => (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
const signedArea = p => p.reduce((a, v, i) => a+v[0]*p[(i+1)%p.length][1]-v[1]*p[(i+1)%p.length][0], 0)/2;
const area = p => Math.abs(signedArea(p));
const bounds = p => [Math.min(...p.map(v=>v[0])), Math.min(...p.map(v=>v[1])), Math.max(...p.map(v=>v[0])), Math.max(...p.map(v=>v[1]))];
function hash(value) {
  let h=2166136261;
  for(const c of String(value)){h^=c.charCodeAt(0);h=Math.imul(h,16777619);}
  return h>>>0;
}
const random = key => hash(key)/4294967296;

function frame(record) {
  const p=record.outline, a=p[record.front], b=p[(record.front+1)%p.length];
  // Winding can change under a mirrored map footprint; the outward side may not.
  const sign=signedArea(p)<0?-1:1, angle=Math.atan2(sign*(b[1]-a[1]),sign*(b[0]-a[0]));
  const c=Math.cos(angle),s=Math.sin(angle),raw=p.map(([x,y])=>[c*x+s*y,-s*x+c*y]),box=bounds(raw);
  const centre=[(box[0]+box[2])/2,(box[1]+box[3])/2];
  return {angle,origin:[c*centre[0]-s*centre[1],s*centre[0]+c*centre[1]],point:([x,y])=>[c*x+s*y-centre[0],-s*x+c*y-centre[1]],
    outline:raw.map(([x,y])=>[x-centre[0],y-centre[1]])};
}
function canonical(record) {
  const f=frame(record),r=copy(record),a=record.local.angle_deg*Math.PI/180,c=Math.cos(a),s=Math.sin(a);
  const point=([x,y])=>f.point([record.local.origin[0]+c*x-s*y,record.local.origin[1]+s*x+c*y]);
  r.outline=f.outline;r.local={origin:[0,0],angle_deg:0};
  const ca=Math.cos(a-f.angle),sa=Math.sin(a-f.angle);
  const endKey=k=>{
    const v=k[0]==='x'?[k[1]==='0'?-1:1,0]:[0,k[1]==='0'?-1:1];
    const x=ca*v[0]-sa*v[1],y=sa*v[0]+ca*v[1];
    return Math.abs(x)>Math.abs(y)?'x'+(x<0?'0':'1'):'y'+(y<0?'0':'1');
  };
  r.sections=r.sections.map(section=>{
    const [x0,y0,x1,y1]=section.rect;
    const out={...section,rect:bounds([[x0,y0],[x1,y0],[x1,y1],[x0,y1]].map(point)),
      ridge:Math.abs(section.ridge==='x'?ca:sa)>.5?'x':'y'};
    if(section.ends)out.ends=Object.fromEntries(Object.entries(section.ends).map(([k,v])=>[endKey(k),v]));
    delete out.gutters;return out;
  });
  return r;
}
function outlineClass(record) {
  const p=record.outline,sign=signedArea(p)<0?-1:1;
  return p.some((v,i)=>sign*cross(p[(i+p.length-1)%p.length],v,p[(i+1)%p.length])<-.001)?'L':'rectangle';
}
function signature(r) {
  return [outlineClass(r),Math.floor(area(r.outline)/500),r.storeys,
    [...new Set(r.sections.map(s=>s.kind))].sort().join('+')+(r.sections.length>1?':cross':''),
    r.openings.some(o=>o.kind==='garage')?1:0];
}
function median(records) {
  return [...records].sort((a,b)=>area(a.outline)-area(b.outline)||a.id.localeCompare(b.id))[Math.floor(records.length/2)];
}
function makeType(records,profile,seed,own=false) {
  const original=median(records),r=canonical(original),key=JSON.stringify(signature(original));
  const id=(own?'own:':'type:')+original.id,roll=k=>random(`${seed}|${id}|${k}`);
  const choices=profile.cladding?.slice(0,3)||[];
  if(choices.length){
    let v=roll('cladding')*choices.reduce((n,c)=>n+(c.weight??1),0);
    r.finish.cladding=(choices.find(c=>(v-=c.weight??1)<=0)||choices.at(-1)).material;
  }
  r.finish.roof_material=profile.roof_materials?.[Math.floor(roll('roof')*profile.roof_materials.length)]||r.finish.roof_material;
  // Re-space windows from the profile, preserving doors/garages and their clearance.
  r.openings=r.openings.filter(o=>o.kind!=='window');
  const w=profile.window||{},spacing=(w.spacing_ft||8)*(.9+.2*roll('rhythm'));
  for(let edge=0;edge<r.outline.length;edge++){
    const a=r.outline[edge],b=r.outline[(edge+1)%r.outline.length],length=Math.hypot(b[0]-a[0],b[1]-a[1]);
    const width=w.width_ft||3,n=Math.max(0,Math.floor((length-4-width)/(spacing*(edge===r.front?1:2)))+1);
    for(let storey=0;storey<Math.floor(r.storeys);storey++)for(let j=0;j<n;j++){
      const at=length/2+(j-(n-1)/2)*spacing*(edge===r.front?1:2);
      if(r.openings.some(o=>o.edge===edge&&o.storey===storey&&Math.abs(o.at_ft-at)<(o.width_ft+width)/2+1.5))continue;
      const height=Math.min(w.height_ft||4.5,r.plate_ft-3);
      r.openings.push({kind:'window',edge,at_ft:at,width_ft:width,height_ft:height,sill_ft:2.5,storey});
    }
  }
  const door=r.openings.find(o=>o.kind==='door');
  r.stoop=door&&roll('stoop')<(profile.stoop??.5)?{edge:door.edge,at_ft:door.at_ft,width_ft:6,depth_ft:4,height_ft:1}:null;
  return {id,key,outlineClass:outlineClass(r),own,record:r,porch:!!r.stoop&&roll('porch')<.35};
}

// Ear clipping + convex triangle clipping gives exact symmetric difference for
// both concave Ls and rectangles, including arbitrary rotations (no raster fit).
function triangles(poly) {
  const p=signedArea(poly)<0?[...poly].reverse():[...poly],out=[];
  while(p.length>3){
    let found=false;
    for(let i=0;i<p.length;i++){
      const a=p[(i+p.length-1)%p.length],b=p[i],c=p[(i+1)%p.length];
      if(cross(a,b,c)<=1e-9)continue;
      if(p.some(v=>v!==a&&v!==b&&v!==c&&cross(a,b,v)>=-1e-9&&cross(b,c,v)>=-1e-9&&cross(c,a,v)>=-1e-9))continue;
      out.push([a,b,c]);p.splice(i,1);found=true;break;
    }
    if(!found)throw new Error('Neighbour outline cannot be triangulated.');
  }
  if(p.length===3)out.push(p);return out;
}
function intersection(subject,clip) {
  let p=subject;
  for(let i=0;i<3&&p.length;i++){
    const a=clip[i],b=clip[(i+1)%3],next=[];
    for(let j=0;j<p.length;j++){
      const u=p[j],v=p[(j+1)%p.length],du=cross(a,b,u),dv=cross(a,b,v),iu=du>=-1e-9,iv=dv>=-1e-9;
      if(iu)next.push(u);
      if(iu!==iv){const t=du/(du-dv);next.push([u[0]+t*(v[0]-u[0]),u[1]+t*(v[1]-u[1])]);}
    }
    p=next;
  }
  return p.length>=3?area(p):0;
}
export function fitHouse(record, types) {
  const f=frame(record),p=f.outline,box=bounds(p),target=triangles(p),targetArea=area(p);
  let best=null;
  for(const type of types){
    const q=type.record.outline,b=bounds(q),initial=[clamp((box[2]-box[0])/(b[2]-b[0])),clamp((box[3]-box[1])/(b[3]-b[1]))];
    for(const mirror of [false,true]){
      // For front-aligned orthogonal outlines, overlap is piecewise bilinear
      // between vertex alignments, so an optimum lies on these scale breaks.
      const candidates=axis=>[...new Set([initial[axis],.9,1,1.1,...p.flatMap(v=>q.map(w=>v[axis]/(w[axis]*(axis===0&&mirror?-1:1)))).filter(v=>Number.isFinite(v)&&v>=.9&&v<=1.1)])];
      for(const sx of candidates(0))for(const sy of candidates(1)){
      const scale=[sx,sy];
      const shape=q.map(([x,y])=>[x*scale[0]*(mirror?-1:1),y*scale[1]]),ts=triangles(shape);
      const overlap=target.reduce((sum,a)=>sum+ts.reduce((n,b)=>n+intersection(a,b),0),0);
      const error=Math.max(0,(targetArea+area(shape)-2*overlap)/targetArea);
      if(!best||error<best.error-1e-9)best={type:type.id,rotation:f.angle,scale,mirror,error};
      }
    }
  }
  return best;
}

export function palette(record, profile, seed=0) {
  const key=`${seed}|${record.id}|${profile.stamp||''}`;
  const colour=(values,role,fallback)=>{
    const v=values?.length?values[Math.floor(random(key+role)*values.length)]:fallback;
    return '#'+[1,3,5].map((i,k)=>Math.max(0,Math.min(255,parseInt(v.slice(i,i+2),16)+Math.floor(random(key+role+k)*13)-6)).toString(16).padStart(2,'0')).join('');
  };
  return {wall:colour(profile.wall_colours,'wall','#c3c6c2'),trim:colour([profile.trim_colour||'#f4f3ef'],'trim'),roof:colour(profile.roof_colours,'roof','#3a2e27')};
}

export function houseTypes(records, profile, {tier='high',centre=[0,0],seed=0}={}) {
  const ordered=[...records].sort((a,b)=>a.id.localeCompare(b.id)),cap=tier==='low'?8:16;
  const distance=r=>{const p=frame(r).origin;return Math.hypot(p[0]-centre[0],p[1]-centre[1]);};
  const nearest=tier==='low'?[]:[...ordered].sort((a,b)=>distance(a)-distance(b)||a.id.localeCompare(b.id)).slice(0,12);
  const own=new Set(nearest.map(r=>r.id)),groups=new Map();
  for(const r of ordered.filter(r=>!own.has(r.id))){const key=JSON.stringify(signature(r));if(!groups.has(key))groups.set(key,[]);groups.get(key).push(r);}
  const clusters=[...groups.entries()].sort(([a],[b])=>a.localeCompare(b)).map(([,rs])=>rs);
  // Merge nearest categorical clusters only when the finite type budget requires it.
  while(clusters.length>cap-own.size){
    let pair=[0,1],best=Infinity;
    for(let i=0;i<clusters.length;i++)for(let j=0;j<i;j++){
      const a=signature(median(clusters[i])),b=signature(median(clusters[j]));
      const d=(a[0]!==b[0]?100:0)+Math.abs(a[1]-b[1])+(a[2]!==b[2]?20:0)+(a[3]!==b[3]?10:0)+(a[4]!==b[4]?5:0);
      if(d<best){best=d;pair=[j,i];}
    }
    clusters[pair[0]].push(...clusters[pair[1]]);clusters.splice(pair[1],1);
  }
  const types=[...nearest.map(r=>makeType([r],profile,seed,true)),...clusters.map(rs=>makeType(rs,profile,seed))];
  const assign={},used=new Map();
  for(const r of ordered){
    const candidates=own.has(r.id)?types.filter(t=>t.own&&t.record.id===r.id):types.filter(t=>!t.own);
    const fit=fitHouse(r,candidates),colors=palette(r,profile,seed);
    // A stronger invariant than the 40-ft rule: no repeated palette for ANY
    // instance of a type. Resolve quantized jitter collisions deterministically.
    const taken=used.get(fit.type)||new Set();let nonce=0,base=parseInt(colors.wall.slice(1),16);
    while(taken.has(JSON.stringify(colors)))colors.wall='#'+((base+(++nonce))&0xffffff).toString(16).padStart(6,'0');
    taken.add(JSON.stringify(colors));used.set(fit.type,taken);assign[r.id]={...fit,position:frame(r).origin,palette:colors};
  }
  return {types,assign};
}

export function typePlan(type, profile) {
  const r=type.record,p=copy(r.outline),plate=r.plate_ft,count=Math.max(1,Math.floor(r.storeys));
  // The generator's upper-floor siding rims use the connected model's mitred
  // wall footprints. Without them the lower wall stops .8 ft below the next
  // level but there is no rim to close that band (plain brick exposes it).
  const offset=distance=>p.map((v,i)=>{
    const a=p[(i+p.length-1)%p.length],b=p[(i+1)%p.length];
    const before=Math.hypot(v[0]-a[0],v[1]-a[1]),after=Math.hypot(b[0]-v[0],b[1]-v[1]);
    const n=[-(v[1]-a[1])/before,(v[0]-a[0])/before],m=[-(b[1]-v[1])/after,(b[0]-v[0])/after];
    const scale=distance/(1+n[0]*m[0]+n[1]*m[1]);
    return [v[0]+(n[0]+m[0])*scale,v[1]+(n[1]+m[1])*scale];
  });
  const sign=Math.sign(signedArea(p)),middle=offset(sign*.25),inner=offset(sign*.5);
  const left=sign>0?inner:p,right=sign>0?p:inner;
  const levels=Array.from({length:count},(_,i)=>({id:'L'+i,name:'Level '+(i+1),elevation:i*plate,ceiling:plate,outline:copy(p),...(r.storeys%1&&i===count-1?{half:true}:{})}));
  const walls=levels.flatMap(l=>middle.map((from,i)=>({id:`${l.id}:w${i}`,level:l.id,from,to:middle[(i+1)%p.length],exterior:true,height:plate,thickness:.5,
    footprint:copy([left[i],left[(i+1)%p.length],right[(i+1)%p.length],right[i]]),
    // A face slot makes the builder give the inside its interior material.
    faces:{left:{},right:{}}})));
  const openings=r.openings.filter(o=>o.storey<count).map((o,i)=>{
    const a=p[o.edge],b=p[(o.edge+1)%p.length],length=Math.hypot(b[0]-a[0],b[1]-a[1]);
    const shift=((a[0]-middle[o.edge][0])*(b[0]-a[0])+(a[1]-middle[o.edge][1])*(b[1]-a[1]))/length;
    return {id:'o'+i,wall:`L${o.storey}:w${o.edge}`,at:o.at_ft+shift,width:o.width_ft,sill:o.sill_ft,head:o.sill_ft+o.height_ft,kind:o.kind,...(o.kind==='window'&&profile.window?.grids?{grids:true}:{})};
  });
  const sections=r.sections.map((s,i)=>{
    const section={...copy(s),id:'r'+i,roof:'r'+i,level:levels.at(-1).id,gutters:{x0:false,x1:false,y0:false,y1:false}};
    // Records include all four edge labels; plans accept ridge-end choices only.
    if(section.ends)section.ends=Object.fromEntries(Object.entries(section.ends).filter(([k])=>k[0]===section.ridge));
    return section;
  });
  const porches=[];
  if(r.stoop){
    const o=r.stoop,a=p[o.edge],b=p[(o.edge+1)%p.length],len=Math.hypot(b[0]-a[0],b[1]-a[1]),dx=(b[0]-a[0])/len,dy=(b[1]-a[1])/len,sign=signedArea(p)>0?1:-1;
    const point=(along,depth)=>[a[0]+dx*along+sign*dy*depth,a[1]+dy*along-sign*dx*depth];
    const w=type.porch?Math.min(len-2,o.width_ft*2):o.width_ft,depth=type.porch?Math.max(6,o.depth_ft):o.depth_ft;
    const poly=[point(o.at_ft-w/2,0),point(o.at_ft-w/2,depth),point(o.at_ft+w/2,depth),point(o.at_ft+w/2,0)];
    porches.push({id:'stoop',name:type.porch?'Front porch':'Front stoop',level:levels[0].id,polygon:poly,floor:o.height_ft,columns:type.porch?[{at:poly[1],size:.5},{at:poly[2],size:.5}]:[],stairs:[],gutter:false});
    if(type.porch)sections.push({id:'porch-roof',roof:'porch-roof',level:levels[0].id,kind:'shed',rect:bounds(poly),low_side:Math.abs(dx)>Math.abs(dy)?(sign*dx>0?'y0':'y1'):(sign*dy>0?'x1':'x0'),pitch:2,plate:Math.max(7.5,plate-.5),overhang:.5,gutters:{x0:false,x1:false,y0:false,y1:false}});
  }
  return {schema:'chauffeur.twin.plan/2',units:'ft',materials:{},site:{},neighbourhoodType:{id:type.id,own:!!type.own},buildings:[{
    id:type.id,name:'Neighbour house',position:[0,0],rotation:0,base:0,levels,walls,openings,rooms:[],porches,
    roof:{sections,extensions:[]},roofs:[],materials:{siding:{id:r.finish.cladding,color:r.finish.wall},roof:{id:r.finish.roof_material,color:r.finish.roof},trim:{id:'painted_trim',color:r.finish.trim}},furniture:[],lights:[]}]};
}
