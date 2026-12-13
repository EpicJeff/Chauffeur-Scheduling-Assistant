import {houseFromKit, houseSpecProblems, carvedParts, kitForLot, WALL_FALLBACK, ROOF_FALLBACK} from './kit.js';
// Pure neighbour types. Feet throughout; fit.rotation is radians in the plan
// XY frame (Three uses a positive Y rotation). Plans are centred on their
// front-aligned bounding box, with the street in -Y. Mirror negates local X.
const copy = value => JSON.parse(JSON.stringify(value));
const clamp = v => Math.max(.9, Math.min(1.1, v));
const cross = (a, b, c) => (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
const signedArea = p => p.reduce((a, v, i) => a+v[0]*p[(i+1)%p.length][1]-v[1]*p[(i+1)%p.length][0], 0)/2;
const area = p => Math.abs(signedArea(p));
const bounds = p => [Math.min(...p.map(v=>v[0])), Math.min(...p.map(v=>v[1])), Math.max(...p.map(v=>v[0])), Math.max(...p.map(v=>v[1]))];
function frame(record) {
  const p=record.outline, a=p[record.front], b=p[(record.front+1)%p.length];
  // Winding can change under a mirrored map footprint; the outward side may not.
  const sign=signedArea(p)<0?-1:1, angle=Math.atan2(sign*(b[1]-a[1]),sign*(b[0]-a[0]));
  const c=Math.cos(angle),s=Math.sin(angle),raw=p.map(([x,y])=>[c*x+s*y,-s*x+c*y]),box=bounds(raw);
  const centre=[(box[0]+box[2])/2,(box[1]+box[3])/2];
  return {angle,origin:[c*centre[0]-s*centre[1],s*centre[0]+c*centre[1]],point:([x,y])=>[c*x+s*y-centre[0],-s*x+c*y-centre[1]],
    outline:raw.map(([x,y])=>[x-centre[0],y-centre[1]])};
}
export const housePosition=record=>frame(record).origin;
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
  const exact=types.find(t=>t.record.outline.length===p.length&&t.record.outline.every((v,i)=>v.every((n,k)=>Math.abs(n-p[i][k])<1e-6)));
  if(exact)return {type:exact.id,rotation:f.angle,scale:[1,1],mirror:false,error:0};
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

export function palette(record, spec) {
  return {wall:spec.colours.wall,trim:spec.colours.trim,roof:spec.colours.roof,door:spec.colours.door};
}

const rectangle=([x0,y0,x1,y1])=>[[x0,y0],[x1,y0],[x1,y1],[x0,y1]];
const inRect=(r,x,y)=>x>r[0]-1e-6&&x<r[2]+1e-6&&y>r[1]-1e-6&&y<r[3]+1e-6;
function contains(p,x,y) {
  let inside=false;
  for(let i=0,j=p.length-1;i<p.length;j=i++)if((p[i][1]>y)!==(p[j][1]>y)&&x<(p[j][0]-p[i][0])*(y-p[i][1])/(p[j][1]-p[i][1])+p[i][0])inside=!inside;
  return inside;
}
// Trace the exposed cell edges of a rectangle union. Shared edges cancel,
// so the builder receives one exterior wall loop, never interior block walls.
function unionOutline(rects) {
  const xs=[...new Set(rects.flatMap(r=>[r[0],r[2]]))].sort((a,b)=>a-b),ys=[...new Set(rects.flatMap(r=>[r[1],r[3]]))].sort((a,b)=>a-b),edges=new Map();
  const key=p=>JSON.stringify(p);
  for(let i=0;i<xs.length-1;i++)for(let j=0;j<ys.length-1;j++){
    if(!rects.some(r=>inRect(r,(xs[i]+xs[i+1])/2,(ys[j]+ys[j+1])/2)))continue;
    const p=rectangle([xs[i],ys[j],xs[i+1],ys[j+1]]);
    p.forEach((a,k)=>{const b=p[(k+1)%4],reverse=key([b,a]);if(edges.has(reverse))edges.delete(reverse);else edges.set(key([a,b]),[a,b]);});
  }
  const next=new Map([...edges.values()].map(([a,b])=>[key(a),b])),start=[...edges.values()][0][0],p=[start];
  for(let i=0;i<edges.size;i++){const v=next.get(key(p.at(-1)));if(!v||key(v)===key(start))break;p.push(v);}
  return p.filter((v,i)=>Math.abs(cross(p[(i+p.length-1)%p.length],v,p[(i+1)%p.length]))>1e-6);
}
// The two maximal rectangles of an orthogonal L overlap at its elbow. This
// is the bearing overlap needed by the twin's ordinary valley clipping.
function ellRects(p) {
  // Canonical front rotations can leave sin(PI) dust on an orthogonal L.
  p=p.map(v=>v.map(n=>Math.round(n*1e6)/1e6));
  const xs=[...new Set(p.map(v=>v[0]))].sort((a,b)=>a-b),ys=[...new Set(p.map(v=>v[1]))].sort((a,b)=>a-b),rects=[];
  for(let a=0;a<xs.length-1;a++)for(let b=a+1;b<xs.length;b++)for(let c=0;c<ys.length-1;c++)for(let d=c+1;d<ys.length;d++){
    let valid=true;
    for(let i=a;i<b;i++)for(let j=c;j<d;j++)if(!contains(p,(xs[i]+xs[i+1])/2,(ys[j]+ys[j+1])/2))valid=false;
    if(valid)rects.push([xs[a],ys[c],xs[b],ys[d]]);
  }
  return rects.filter(r=>!rects.some(s=>s!==r&&r[0]>=s[0]&&r[1]>=s[1]&&r[2]<=s[2]&&r[3]<=s[3]));
}

function shellLevel(p,storey,plate=9) {
  const id='L'+storey;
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
  // The builder finds each wall's outside by probing .1 ft off its centreline
  // against the level outline, so the outline is the centreline ring: an
  // outer-face outline turns every wall's siding and battens inward.
  const levels=[{id,name:'Level '+(storey+1),elevation:storey*plate,ceiling:plate,outline:copy(middle)}];
  const walls=levels.flatMap(l=>middle.map((from,i)=>({id:`${l.id}:w${i}`,level:l.id,from,to:middle[(i+1)%p.length],exterior:true,height:plate,thickness:.5,
    footprint:copy([left[i],left[(i+1)%p.length],right[(i+1)%p.length],right[i]]),
    // A face slot makes the builder give the inside its interior material.
    faces:{left:{},right:{}}})));
  return {level:levels[0],walls};
}

export const KIT_MATERIALS=Object.freeze({brick:'red_brick_03',stone:'stacked_stone_wall',stucco:'white_plaster_02',
  plaster:'white_plaster_02',lap_siding:'brown_planks_05',board_and_batten:'board_and_batten',
  asphalt_shingle:'bitumen',clay_tile:'clay_roof_tiles',standing_seam:'standing_seam'});
const materialRef=(key,color,roof=false)=>({id:KIT_MATERIALS[key]||KIT_MATERIALS[roof?ROOF_FALLBACK:WALL_FALLBACK],color});
const rectArea=r=>(r[2]-r[0])*(r[3]-r[1]);
const outlineKind=p=>p.length===6?'L':'rectangle';
function signature(r,s) {
  return [s.kit,s.parts.map(p=>[p.role,p.side||'',p.storeys,p.roof?.form]),s.garage?.doors||0,s.porch?.kind||'',Math.floor(area(r.outline)/500)];
}
const median=rows=>[...rows].sort((a,b)=>area(a.record.outline)-area(b.record.outline)||a.record.id.localeCompare(b.record.id))[Math.floor(rows.length/2)];

export function houseTypes(records,{kits=new Map(),mix=[],tier='high',distance=null,seed=0,near=12}={}) {
  const cap=tier==='low'?8:16;
  distance??=r=>Math.hypot(...frame(r).origin);
  if(!mix.length||!kits.size)return {types:[],assign:{}};
  const rows=[...records].sort((a,b)=>a.id.localeCompare(b.id)).flatMap(original=>{
    const f=frame(original),box=bounds(f.outline),kit=kits.get(kitForLot(mix,`${seed}|${original.id}`));
    if(!kit)return [];
    const spec=houseFromKit(kit,{width_ft:box[2]-box[0],depth_ft:box[3]-box[1]},`${seed}|${original.id}`);
    return spec?[{original,record:{...copy(original),outline:f.outline},spec}]:[];
  });
  // Preserve individual near houses even as more kits join the library.
  // Overfull shared groups merge within a kit before crossing kit boundaries.
  const nearest=tier==='low'?[]:[...rows].sort((a,b)=>distance(a.original)-distance(b.original)||a.record.id.localeCompare(b.record.id))
    .slice(0,Math.max(0,Math.min(near,rows.length,cap-(rows.length>near?1:0))));
  const own=new Set(nearest.map(r=>r.record.id)),groups=new Map();
  for(const row of rows.filter(r=>!own.has(r.record.id))){const key=JSON.stringify(signature(row.record,row.spec));if(!groups.has(key))groups.set(key,[]);groups.get(key).push(row);}
  const clusters=[...groups.entries()].sort(([a],[b])=>a.localeCompare(b)).map(([,v])=>v);
  while(clusters.length>cap-nearest.length){
    let pair=[0,1],best=Infinity;
    for(let i=0;i<clusters.length;i++)for(let j=0;j<i;j++){
      const a=median(clusters[i]),b=median(clusters[j]);
      const d=(a.spec.kit!==b.spec.kit?1e9:0)+Math.abs(area(a.record.outline)-area(b.record.outline))/500
        +(outlineKind(a.record.outline)!==outlineKind(b.record.outline)?100:0)
        +Math.abs(a.spec.parts[0].storeys-b.spec.parts[0].storeys)*20;
      if(d<best){best=d;pair=[j,i];}
    }
    clusters[pair[0]].push(...clusters[pair[1]]);clusters.splice(pair[1],1);
  }
  const make=(group,own)=>{const row=median(group);return {id:(own?'own:':'type:')+row.record.id,
    key:JSON.stringify([signature(row.record,row.spec),row.spec]),own,record:row.record,spec:row.spec};};
  const types=[...nearest.map(r=>make([r],true)),...clusters.map(rs=>make(rs,false))],assign={},used=new Map();
  for(const row of rows){
    const candidates=own.has(row.record.id)?types.filter(t=>t.own&&t.record.id===row.record.id)
      :types.filter(t=>!t.own&&t.spec.kit===row.spec.kit);
    const fit=fitHouse(row.original,candidates.length?candidates:types.filter(t=>!t.own));if(!fit)continue;
    const colors=palette(row.original,row.spec);
    const taken=used.get(fit.type)||new Set(),base=parseInt(colors.wall.slice(1),16);let nonce=0;
    while(taken.has(JSON.stringify(colors)))colors.wall='#'+((base+(++nonce))&0xffffff).toString(16).padStart(6,'0');
    taken.add(JSON.stringify(colors));used.set(fit.type,taken);
    assign[row.record.id]={...fit,position:frame(row.original).origin,palette:colors};
  }
  return {types,assign};
}

function blocksFromSpec(spec,outline) {
  let parts=copy(spec.parts).map((p,index)=>({...p,index}));
  const ell=outline.length===6?ellRects(outline).sort((a,b)=>rectArea(b)-rectArea(a)):null;
  if(ell?.length===2){
    parts[0].rect=ell[0];
    const ts=triangles(outline);
    for(let i=parts.length-1;i>0;i--){const poly=rectangle(parts[i].rect),inside=ts.reduce((n,t)=>n+intersection(poly,t),0);
      if(inside<rectArea(parts[i].rect)*.8)parts.splice(i,1);
      else {const r=parts[i].rect;parts[i].rect=ell.map(e=>[Math.max(r[0],e[0]),Math.max(r[1],e[1]),Math.min(r[2],e[2]),Math.min(r[3],e[3])])
        .filter(r=>r[2]>r[0]&&r[3]>r[1]).sort((a,b)=>rectArea(b)-rectArea(a))[0];}}
    parts.push({...copy(parts[0]),role:'ell',rect:ell[1]});
  }else parts=carvedParts(parts);
  return parts.map((p,i)=>({...p,name:i?p.role:'main',
    count:Math.ceil(p.storeys),ceiling:9}));
}
function roofSection(block,index) {
  const r=block.roof,ridge=r.ridge==='along'?'x':'y',span=ridge==='x'?block.rect[3]-block.rect[1]:block.rect[2]-block.rect[0];
  const s={id:'r'+index,roof:'r'+index,level:'L'+(block.count-1),kind:['gambrel','saltbox'].includes(r.form)?'gable':r.form,
    rect:copy(block.rect),ridge,plate:(block.count-1)*9+(block.storeys%1?(r.form==='gambrel'?0:4.5):9),pitch:r.pitch,overhang:r.eave_ft,
    gutters:{x0:false,x1:false,y0:false,y1:false}};
  if(r.form==='gambrel'){
    s.pitch=Math.max(1,s.pitch);s.gambrel=gambrelFor(span,s.pitch);
  }
  if(r.form==='saltbox'){const sides=ridge==='x'?['y0','y1']:['x0','x1'];s.pitches={[sides[0]]:Math.max(1,r.pitch),[sides[1]]:Math.max(1,r.pitch*.5)};}
  if(s.kind==='shed')s.low_side=ridge==='x'?'y0':'x0';
  return s;
}
function gambrelFor(span,pitch){
  const lower_pitch=Math.min(30,Math.max(18,3*pitch));
  return {break_ft:Math.max(1,Math.min(12,.3*(span/2)*lower_pitch/12)),lower_pitch};
}
function ridgeHeight(s) {
  const span=s.ridge==='x'?s.rect[3]-s.rect[1]:s.rect[2]-s.rect[0];
  if(s.kind==='flat')return s.plate;
  if(s.gambrel)return s.plate+s.gambrel.break_ft+(span/2-s.gambrel.break_ft*12/s.gambrel.lower_pitch)*s.pitch/12;
  if(s.pitches){const [a,b]=Object.values(s.pitches);return s.plate+span*a*b/(12*(a+b));}
  return s.plate+span*s.pitch/(s.kind==='shed'?12:24);
}

export function specPlan(spec,{outline=rectangle(spec.parts[0].rect)}={}) {
  const problems=houseSpecProblems(spec);if(problems.length)throw Error('Invalid house spec: '+problems.join(', '));
  const blocks=blocksFromSpec(spec,outline),solid=blocks.filter(b=>b.role!=='porch'),main=solid[0];
  const levels=[],walls=[],openings=[],porches=[],sections=solid.map(roofSection);
  for(const s of sections.slice(1)){
    const limit=ridgeHeight(sections[0])-.5;
    while(ridgeHeight(s)>limit&&s.pitch>1){s.pitch=Math.max(1,s.pitch-.25);
      if(s.gambrel){const span=s.ridge==='x'?s.rect[3]-s.rect[1]:s.rect[2]-s.rect[0];
        s.gambrel=gambrelFor(span,s.pitch);}
      if(s.pitches)for(const side of Object.keys(s.pitches))s.pitches[side]=Math.max(1,s.pitches[side]-.25);}
    s.plate-=Math.max(0,ridgeHeight(s)-limit);
    // A lower wing may belong to an earlier full level after its ridge cap.
    s.level='L'+Math.max(0,Math.min(Number(s.level.slice(1)),Math.floor((s.plate-.5)/9)));
  }
  const colours=spec.colours,lower=materialRef(spec.cladding.lower,colours.wall),upper=materialRef(spec.cladding.upper,colours.wall);
  const split=spec.cladding.split==='none'?null:{height_ft:spec.cladding.split==='storey'?9:3,material:lower};
  const edgesByStorey=[];
  const reserve=(e,kind,at,width,extra={})=>{if(!e||width<=0)return false;
    if(at-width/2<.75||at+width/2>e.length-.75||e.placed.some(o=>Math.abs(o.at-at)<(o.width+width)/2+(kind==='door'||o.kind==='door'?2:1)))return false;
    e.placed.push({kind,at,width,...extra});return true;};
  function emit(e,o){const {a,dx,dy,wall}=e,shift=(a[0]-wall.from[0])*dx+(a[1]-wall.from[1])*dy;
    const sill=o.kind==='window'?2.5:0,height=o.kind==='window'?Math.min(spec.windows.height_ft,6):7;
    openings.push({...o,id:'o'+openings.length,wall:wall.id,at:o.at+shift,sill,head:sill+height});
  }
  let entry=null,groundEdges=[];
  for(let storey=0;storey<Math.max(...solid.map(b=>b.count));storey++){
    const active=solid.filter(b=>b.count>storey),p=unionOutline(active.map(b=>b.rect)),shell=shellLevel(p,storey);
    const level=shell.level;level.ceiling=active.every(b=>b.storeys%1&&b.count-1===storey)?4.5:9;
    if(active.every(b=>b.storeys%1&&b.count-1===storey))level.half=true;
    if(!storey&&split)level.materials={cladding_split:copy(split)};
    levels.push(level);walls.push(...shell.walls);
    const edges=p.flatMap((start,i)=>{
      const end=p[(i+1)%p.length],len=Math.hypot(end[0]-start[0],end[1]-start[1]),dx=(end[0]-start[0])/len,dy=(end[1]-start[1])/len;
      const axis=Math.abs(dx)>.9?0:1,delta=end[axis]-start[axis],cuts=[0,1];
      for(const block of active)for(const value of [block.rect[axis],block.rect[axis+2]]){const t=(value-start[axis])/delta;if(t>1e-6&&t<1-1e-6)cuts.push(t);}
      const ts=[...new Set(cuts)].sort((a,b)=>a-b);
      return ts.slice(1).map((t,j)=>{
        const point=t=>start.map((n,k)=>n+(end[k]-n)*t),a=point(ts[j]),b=point(t),length=len*(t-ts[j]);
        const mid=[(a[0]+b[0])/2-dy*.1,(a[1]+b[1])/2+dx*.1];
        const owner=[...active].reverse().find(b=>inRect(b.rect,...mid))||main,wall=shell.walls[i],front=dx>.9;
        if(!storey&&split&&spec.cladding.front_only)wall.cladding_split=front?copy(split):null;
        return {a,b,length,dx,dy,owner,wall,front,placed:[]};
      });
    });
    edgesByStorey.push({storey,edges});
    if(!storey){
      groundEdges=edges;
      const fronts=edges.filter(e=>e.front),longest=es=>es.reduce((a,b)=>!a||b.length>a.length?b:a,null);
      let doorEdge=(spec.door.place==='side'?edges.find(e=>Math.abs(e.dy)>.9&&e.owner===main&&e.length>=5):fronts.find(e=>e.owner===main&&e.length>=5))||longest(fronts)||longest(edges);
      const g=spec.garage,garageBlock=g&&(g.part===null?main:blocks.find(b=>b.index===g.part));
      if(g&&garageBlock){
        const width=g.doors*g.width_ft+(g.doors-1)*2;
        const eligible=fronts.filter(e=>e.owner===garageBlock&&e.length>=width+4);
        let e=eligible.find(e=>e!==doorEdge)||eligible[0];
        if(e===doorEdge){const alternate=fronts.find(f=>f!==e&&f.length>=5)||edges.find(f=>Math.abs(f.dy)>.9&&f.length>=5);if(alternate)doorEdge=alternate;}
        if(e){let start=(e.length-width)/2;
          if(e===doorEdge){if(e.length>=width+9){start=2;}else e=null;}
          if(e)for(let j=0;j<g.doors;j++)reserve(e,'garage',start+j*(g.width_ft+2)+g.width_ft/2,g.width_ft,{style:({panel:'raised',carriage:'carriage',flush:'flat'})[g.style]});
        }
      }
      if(doorEdge){
        const desired=doorEdge.length*(spec.door.place==='offset'?1/3:.5);
        const options=[desired,...Array.from({length:Math.ceil(doorEdge.length*2)},(_,i)=>2.25+i*.5)];
        for(const e of [doorEdge,...edges.filter(e=>e!==doorEdge).sort((a,b)=>Number(b.front)-Number(a.front)||b.length-a.length)]){
          const at=options.find(at=>reserve(e,'door',at,3,{style:spec.door.style}));if(at!==undefined){entry={e,at};break;}
        }
      }
    }
    for(const e of edges)for(const o of e.placed)emit(e,o);
  }
  // Porches share one builder, including authored porch parts. Skip a segment
  // if its plan overlaps a garage aperture on that same facade.
  function porch(rect,kind='shed',axis=0,lowSide='y0'){
    const [x0,y0,x1,y1]=rect;
    if(x1-x0<3||y1-y0<2)return;
    if(openings.some(o=>{if(o.kind!=='garage')return false;const w=walls.find(w=>w.id===o.wall);const lo=w.from[0]+o.at-o.width/2;return x1>lo&&x0<lo+o.width&&y1>=w.from[1]-.5&&y0<=w.from[1];}))return;
    const id='porch'+porches.length,width=axis?y1-y0:x1-x0,spans=Math.ceil((width-1)/10);
    const columns=kind==='stoop'?[]:Array.from({length:spans+1},(_,i)=>({at:axis
      ?[lowSide==='x1'?x1-.5:x0+.5,y0+.5+(width-1)*i/spans]:[x0+.5+(width-1)*i/spans,y0+.5],size:.5}));
    porches.push({id,name:'Front porch',level:'L0',polygon:rectangle(rect),floor:1,columns,stairs:[],gutter:false});
    if(kind!=='stoop'){const s={id:id+'-roof',roof:id+'-roof',level:'L0',kind:kind==='portico'?'gable':'shed',rect:copy(rect),ridge:(kind==='portico')!==!!axis?'y':'x',plate:8,pitch:kind==='portico'?4:2,low_side:lowSide,overhang:.5,porch:true,support:{kind:'post',count:0},gutters:{x0:false,x1:false,y0:false,y1:false}};
      s.plate-=Math.max(0,ridgeHeight(s)-ridgeHeight(sections[0])+.5);sections.push(s);return s;}
  }
  for(const b of blocks.filter(b=>b.role==='porch'))porch(b.rect);
  if(spec.porch&&!blocks.some(b=>b.role==='porch')&&entry){
    const front=groundEdges.filter(e=>e.front).sort((a,b)=>Number(b.owner===main)-Number(a.owner===main)||b.length-a.length)[0];
    const placement=!entry.e.front&&!['stoop','portico'].includes(spec.porch.kind)&&front?{e:front,at:front.length/2}:entry;
    const {e,at}=placement,{a,dx}=e;
    if(dx>.9){const [x0,y0,x1]=main.rect,depth=spec.porch.depth_ft,kind=spec.porch.kind,cx=a[0]+at;
      const width=kind==='stoop'?6:kind==='portico'?Math.min(8,e.length-1):kind==='shed'?(x1-x0)*2/3:x1-x0;
      const centre=['stoop','portico'].includes(kind)?cx:(x0+x1)/2;
      const frontRoof=porch([Math.max(a[0],centre-width/2),a[1]-depth,Math.min(e.b[0],centre+width/2),a[1]],kind);
      if(kind==='wrap'){
        const corner=porches.length;
        const cornerRoof=porch([x0-depth,y0-depth,x0,y0],kind);
        const sideRoof=porch([x0-depth,y0,x0,y0+(main.rect[3]-y0)/2],kind,1,'x0');
        if(cornerRoof&&sideRoof&&porches.length===corner+2){
          const joinsFront=frontRoof&&Math.abs(frontRoof.rect[0]-x0)<.01;
          const frontLeg=joinsFront?frontRoof:cornerRoof;
          if(joinsFront){
            sections.splice(sections.indexOf(cornerRoof),1); // Keep its floor; the legs cover its roof.
            const floor=porches[corner];
            floor.columns=floor.columns.filter(c=>Math.hypot(c.at[0]-(x0-.5),c.at[1]-(y0-depth+.5))>.01);
          }
          // Both sheds extend over the corner. The ordinary outside-corner
          // mitre keeps min(front plane, side plane), with one owner at ties.
          // Shared low-edge plate/pitch makes the two runs meet on a hip.
          frontLeg.rect[0]=x0-depth;
          sideRoof.rect[1]=y0-depth;
          const plate=Math.min(frontLeg.plate,sideRoof.plate);
          for(const roof of [frontLeg,sideRoof])Object.assign(roof,{plate,pitch:2,roof:'wrap-roof',roof_group:'wrap-roof'});
        }
      }
    } else if(['stoop','portico'].includes(spec.porch.kind)){
      const {kind,depth_ft:depth}=spec.porch,width=Math.min(kind==='stoop'?6:8,e.length-1);
      const centre=[e.a[0]+e.dx*at,e.a[1]+e.dy*at],out=e.dy>0?1:-1;
      const xs=[centre[0],centre[0]+out*depth],ys=[centre[1]-width/2,centre[1]+width/2];
      porch([Math.min(...xs),ys[0],Math.max(...xs),ys[1]],kind,1,out>0?'x1':'x0');
    }
  }
  const chimneys=[];
  let chimneyWall=null;
  if(spec.chimney){const s=sections[0],[x0,y0,x1,y1]=main.rect,cx=(x0+x1)/2,cy=(y0+y1)/2,ridge=s.ridge==='x';
    const place=spec.chimney.place;
    if(place==='ridge')chimneys.push({at:ridge?[x0+(x1-x0)/3,cy]:[cx,y0+(y1-y0)/3],size_ft:[2.5,2]});
    else {
      // Street-facing y0 is never a candidate. Try the requested face, the
      // opposite gable, then the remaining non-street faces, each just once.
      const right={at:[x1+1,ridge?cy:y0+(y1-y0)/3],axis:0};
      const left={at:[x0-1,ridge?cy:y0+(y1-y0)/3],axis:0};
      const back={at:[ridge?x0+(x1-x0)/3:cx,y1+1],axis:1};
      const side={at:[x0-1,cy],axis:0};
      const candidates=ridge?(place==='end_wall'?[right,left,back]:[back,right,left])
        :(place==='end_wall'?[back,left,right]:[side,back,left,right]);
      // Carving can put an ell or an entry at the old preferred point while
      // leaving room farther along that same exterior face.
      for(const face of [...candidates]){
        const along=1-face.axis,lo=main.rect[along]+2,hi=main.rect[along+2]-2;
        for(let value=lo;value<=hi;value+=2){const at=face.at.slice();at[along]=value;candidates.push({...face,at});}
      }
      const obstacles=[...solid.map(b=>b.rect),...porches.map(p=>bounds(p.polygon)),...sections.filter(s=>s.porch).map(s=>s.rect)];
      // Across-ridge dormers sit on the x0 slope from its wall line; keep a
      // stack (plus 1 ft) out from in front of each one.
      for(const d of dormerSpans(s))if(d.across)obstacles.push([d.rect[0]-3,d.rect[1]-1,d.rect[2],d.rect[3]+1]);
      for(const candidate of candidates){
        const {at,axis}=candidate,along=1-axis,size_ft=axis?[4,2]:[2,4];
        const box=[at[0]-size_ft[0]/2,at[1]-size_ft[1]/2,at[0]+size_ft[0]/2,at[1]+size_ft[1]/2];
        if(box[along]<main.rect[along]-.05||box[along+2]>main.rect[along+2]+.05
          ||obstacles.some(rect=>[0,1].every(k=>Math.min(box[k+2],rect[k+2])-Math.max(box[k],rect[k])>.05)))continue;
        const face=at[axis]<main.rect[axis]?main.rect[axis]:main.rect[axis+2];
        // Garage and entry spans already exist; a stack must not displace them.
        if(openings.some(o=>{const w=walls.find(w=>w.id===o.wall);
          if(Math.abs(w.from[axis]-face)>.3||Math.abs(w.to[axis]-face)>.3)return false;
          const length=Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);
          const centre=w.from[along]+(w.to[along]-w.from[along])*o.at/length;
          return Math.abs(centre-at[along])<3+o.width/2+(o.kind==='door'?2:1);
        }))continue;
        chimneyWall={axis,face,at};
        chimneys.push({at,size_ft});break;
      }
    }
    for(const c of chimneys)Object.assign(c,{id:'chimney',top_ft:2.5,material:materialRef(spec.chimney.material,colours.wall),cap:true});
  }
  // Windows fall around the chosen stack on every storey. Garage/entry and
  // porch placement are complete before choosing it, so none can be lost.
  for(const {storey,edges} of edgesByStorey){
    if(chimneyWall){const {axis,face,at}=chimneyWall;
      for(const e of edges){
        if(Math.abs(e.a[axis]-face)>.05||Math.abs(e.b[axis]-face)>.05)continue;
        const centre=(at[0]-e.a[0])*e.dx+(at[1]-e.a[1])*e.dy;
        // Reserve the 4-ft stack plus 1 ft each side, across split edges and
        // on every storey. Reservations are never emitted as openings.
        if(centre+3>0&&centre-3<e.length)e.placed.push({kind:'chimney',at:centre,width:6});
      }
    }
    for(const e of edges){
      const {length,owner,front}=e,w=spec.windows;
      const half=owner.storeys%1&&owner.count-1===storey;
      const width=w.width_ft,slot=w.paired?2*width+.5:width,spacing=Math.max(w.spacing_ft,slot+2)*(front?1:2);
      if(!half){const n=Math.max(0,Math.floor((length-3-slot)/spacing)+1);
        for(let i=0;i<n;i++){const at=length/2+(i-(n-1)/2)*spacing;
          if(at-slot/2<1.5||at+slot/2>length-1.5||e.placed.some(o=>Math.abs(o.at-at)<(o.width+slot)/2+1.5))continue;
          const ats=w.paired?[at-width/2-.25,at+width/2+.25]:[at];
          // Reserve a pair as a single slot; its two panes have the specified .5-ft gap.
          for(const pos of ats)e.placed.push({kind:'window',at:pos,width,...(front&&w.shutters?{shutters:{style:w.shutters}}:{})});
        }
      }
      for(const o of e.placed.filter(o=>o.kind==='window'))emit(e,o);
    }
  }
  function dormerSpans(s){
    if(!spec.dormers)return [];
    const [x0,y0,x1,y1]=s.rect,across=s.ridge==='y',length=across?y1-y0:x1-x0,span=across?x1-x0:y1-y0;
    const depth=span/2,width=Math.min(6,length/(spec.dormers.count+1)-2);
    if(width<3||depth<3)return [];
    return Array.from({length:spec.dormers.count},(_,i)=>{const c=(across?y0:x0)+length*(i+1)/(spec.dormers.count+1);
      return {across,width,rect:across?[x0,c-width/2,x0+depth,c+width/2]:[c-width/2,y0,c+width/2,y0+depth]};});
  }
  if(spec.dormers){
    const s=sections[0],width=Math.min(6,(s.ridge==='y'?s.rect[3]-s.rect[1]:s.rect[2]-s.rect[0])/(spec.dormers.count+1)-2);
    const pitch=Math.max(1,Math.min(6,(ridgeHeight(s)-s.plate-1)*24/Math.max(3,width)));
    for(const [i,{across,rect}] of dormerSpans(s).entries()){
      const d={id:'d'+i,roof:s.roof,level:s.level,rect,ridge:across?'x':'y',kind:spec.dormers.form,plate:s.plate,pitch,low_side:across?'x0':'y0',overhang:.25,dormer_of:copy(s.rect),gutters:{x0:false,x1:false,y0:false,y1:false}};
      d.plate-=Math.max(0,ridgeHeight(d)-ridgeHeight(s)+1);sections.push(d);
    }
  }
  return {schema:'chauffeur.twin.plan/2',units:'ft',materials:{},site:{},neighbourhoodType:{id:spec.kit},buildings:[{
    id:'neighbour',name:'Neighbour house',position:[0,0],rotation:0,base:0,levels,walls,openings,rooms:[],porches,chimneys,
    roof:{sections,extensions:[]},roofs:[],materials:{siding:upper,roof:materialRef(spec.roof_material,colours.roof,true),
      trim:{id:'painted_trim',color:colours.trim},door:{id:'painted_trim',color:colours.door}},furniture:[],lights:[]}]};
}

export function typePlan(type) {
  const plan=specPlan(type.spec,{outline:type.record.outline});
  plan.neighbourhoodType={id:type.id,own:!!type.own};plan.buildings[0].id=type.id;return plan;
}
