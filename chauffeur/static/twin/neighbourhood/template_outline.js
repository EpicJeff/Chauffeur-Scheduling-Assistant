// The outline of an edited street house. A shipped outline is kept wherever the
// wall behind it still stands; only the parts whose walls moved, went or were
// added are drawn again, from the walls themselves.

const SAME=1e-3;   // the same line
const LOOSE=.35;   // a shipped outline and its wall can stand this far apart
const REACH=[.6,3,6.5]; // and a wall can stop this far short of the next one, or of one that was moved away
const VERTEX=1e-4;
const sub=(a,b)=>[a[0]-b[0],a[1]-b[1]],cross=(a,b)=>a[0]*b[1]-a[1]*b[0],dot=(a,b)=>a[0]*b[0]+a[1]*b[1];
const distance=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
const middle=(a,b)=>[(a[0]+b[0])/2,(a[1]+b[1])/2];
const nearest=(p,a,b)=>{const d=sub(b,a),n=dot(d,d),t=n?Math.max(0,Math.min(1,dot(sub(p,a),d)/n)):0;return [a[0]+d[0]*t,a[1]+d[1]*t];};
const away=(p,a,b)=>distance(p,nearest(p,a,b));
const along=(a,b,c,d)=>{const u=sub(b,a),v=sub(d,c);return Math.abs(cross(u,v))<=.05*Math.hypot(...u)*Math.hypot(...v);};
const area=p=>p.reduce((n,v,i)=>n+cross(v,p[(i+1)%p.length]),0)/2;
const edges=p=>p.map((v,i)=>[v,p[(i+1)%p.length]]);
const solid=w=>w.kind!=='separator'&&!['ghost','proposal'].includes(w.state)&&distance(w.from,w.to)>VERTEX;
const family=id=>id.split('~')[0];
function inside(ring,p){
  if(edges(ring).some(([a,b])=>away(p,a,b)<=SAME))return true;
  let found=false;
  for(const [a,b]of edges(ring))if((a[1]>p[1])!==(b[1]>p[1])&&p[0]<a[0]+(b[0]-a[0])*(p[1]-a[1])/(b[1]-a[1]))found=!found;
  return found;
}
// Where two segments meet or overlap, as points on the first one.
function meetings([a,b],[c,d]){
  const u=sub(b,a),v=sub(d,c),n=cross(u,v),out=[c,d].filter(p=>away(p,a,b)<=VERTEX);
  if(Math.abs(n)>1e-9*Math.hypot(...u)*Math.hypot(...v)){
    const t=cross(sub(c,a),v)/n,s=cross(sub(c,a),u)/n,slackT=VERTEX/Math.hypot(...u),slackS=VERTEX/Math.hypot(...v);
    if(t>=-slackT&&t<=1+slackT&&s>=-slackS&&s<=1+slackS)out.push([a[0]+u[0]*t,a[1]+u[1]*t]);
  }
  return out;
}
// Join wall ends that stop just short of the next wall.
function sew(lines,reach){
  const joins=[];
  for(const line of lines)for(const [p,back]of [[line[0],line[1]],[line[1],line[0]]]){
    const others=lines.filter(l=>l!==line);
    if(others.some(([a,b])=>away(p,a,b)<=VERTEX))continue;
    const d=sub(p,back),n=Math.hypot(...d),tip=[p[0]+d[0]/n*reach,p[1]+d[1]/n*reach];
    const hits=others.flatMap(l=>meetings([p,tip],l)).sort((x,y)=>distance(x,p)-distance(y,p));
    if(hits.length){joins.push([p,hits[0]]);continue;}
    const [q]=others.map(([a,b])=>nearest(p,a,b)).sort((x,y)=>distance(x,p)-distance(y,p));
    if(!q||distance(p,q)>(reach>REACH[0]?reach:LOOSE))continue;
    // Around a corner in two square steps, never across it.
    const square=Math.min(Math.abs(d[0]),Math.abs(d[1]))<=VERTEX,bend=Math.abs(d[0])>Math.abs(d[1])?[q[0],p[1]]:[p[0],q[1]];
    if(square)joins.push([p,bend],[bend,q]);else joins.push([p,q]);
  }
  return lines.concat(joins.filter(([a,b])=>distance(a,b)>VERTEX).map(([a,b])=>[a,b,true]));
}
// The outside ring around all lines, or null when they do not close, when a
// wall is left standing outside it, or when it falls into separate parts. A
// line marked free may stick out: a new wall that leads nowhere is no wing.
function trace(lines,reach){
  lines=sew(lines,reach);
  const points=[],index=p=>{let i=points.findIndex(v=>distance(v,p)<=VERTEX);if(i<0){i=points.length;points.push(p);}return i;};
  const rest=[],next=new Map(),link=(i,j)=>{if(!next.has(i))next.set(i,new Set());next.get(i).add(j);};
  for(const line of lines){
    const [a,b,free]=line,d=sub(b,a);
    const cuts=[a,b,...lines.flatMap(l=>l===line?[]:meetings(line,l))].sort((p,q)=>dot(sub(p,a),d)-dot(sub(q,a),d)).map(index);
    cuts.slice(1).forEach((j,i)=>{if(cuts[i]!==j){link(cuts[i],j);link(j,cuts[i]);if(!free)rest.push(middle(points[cuts[i]],points[j]));}});
  }
  for(let found=true;found;){
    found=false;
    for(const [i,to]of next)if(to.size===1){
      const [j]=to;next.delete(i);next.get(j).delete(i);if(!next.get(j).size)next.delete(j);found=true;
    }
  }
  if(!next.size)return null;
  const start=[...next.keys()].sort((i,j)=>points[i][0]-points[j][0]||points[i][1]-points[j][1])[0];
  // Counter-clockwise, always taking the turn furthest to the outside.
  let at=start,heading=-Math.PI/2,first=null;const ring=[],limit=points.length*4;
  for(let guard=0;;guard++){
    if(guard>limit)return null;
    let best=null,turn=Infinity;
    for(const j of next.get(at)){
      const d=sub(points[j],points[at]);let angle=Math.atan2(d[1],d[0])-(heading+Math.PI);
      while(angle<=1e-7)angle+=2*Math.PI;
      while(angle>2*Math.PI+1e-7)angle-=2*Math.PI;
      if(angle<turn){turn=angle;best=j;}
    }
    if(at===start&&best===first)break;
    first??=best;ring.push(points[at]);
    const d=sub(points[best],points[at]);heading=Math.atan2(d[1],d[0]);at=best;
  }
  // Where a line and a wall stand a hair apart the walk makes a tiny loop.
  for(let i=0;i<ring.length;i++){
    const j=ring.indexOf(ring[i],i+1);if(j<0)continue;
    if(Math.abs(area(ring.slice(i,j)))<LOOSE)ring.splice(i,j-i);
    else if(Math.abs(area([...ring.slice(0,i),...ring.slice(j)]))<LOOSE)ring.splice(0,ring.length,...ring.slice(i,j));
    else return null;
    i=-1;
  }
  if(ring.length<4)return null;
  return rest.every(p=>inside(ring,p)||edges(ring).some(([a,b])=>away(p,a,b)<=LOOSE))?ring:null;
}
// The old corners in their old order, and only real corners between them.
function tidy(ring,old){
  const corners=p=>p.filter((v,i)=>away(v,p[(i+p.length-1)%p.length],p[(i+1)%p.length])>VERTEX);
  const p=corners(ring.map(v=>old.find(o=>distance(o,v)<=VERTEX)||v)),shipped=corners(old);
  if(p.length===shipped.length&&p.every(v=>shipped.includes(v)))return old;
  if(area(p)*area(old)<0)p.reverse();
  const from=p.reduce((best,v,i)=>distance(v,old[0])<distance(p[best],old[0])-VERTEX?i:best,0);
  return [...p.slice(from),...p.slice(0,from)].map(v=>[...v]);
}

// `was` and `now` are the walls of the opened and the edited house. A level's
// outline follows its own walls first; without a level every wall counts.
// Returns the old outline when nothing around it changed, null when the
// outside walls do not close.
export function outlineFromWalls(old,was,now,level){
  const near=(p,[a,b],w)=>along(a,b,w.from,w.to)&&away(p,w.from,w.to)<=LOOSE;
  was=was.filter(solid);now=now.filter(solid);
  if(level!==undefined){
    const own=was.filter(w=>w.level===level),borrowed=new Set();
    for(const [a,b]of edges(old))for(const w of was)if(w.level!==level){
      const p=nearest(middle(w.from,w.to),a,b);
      if(near(p,[a,b],w)&&!own.some(v=>near(p,[a,b],v)))borrowed.add(w.level+' '+family(w.id));
    }
    const mine=w=>w.level===level||borrowed.has(w.level+' '+family(w.id));
    was=was.filter(mine);now=now.filter(mine);
  }
  const stands=(p,w,walls)=>walls.some(v=>v.level===w.level&&along(v.from,v.to,w.from,w.to)&&away(p,v.from,v.to)<=SAME);
  const ends=walls=>walls.flatMap(w=>[w.from,w.to]);
  // A line cut wherever another wall ends beside it, so each part is all one thing.
  const parts=([a,b],marks,reach)=>{
    const cuts=[a,...marks.map(p=>[p,nearest(p,a,b)]).filter(([p,q])=>distance(p,q)<=reach).map(v=>v[1]),b]
      .sort((p,q)=>distance(p,a)-distance(q,a)).filter((p,i,all)=>!i||distance(p,all[i-1])>VERTEX);
    return cuts.slice(1).map((q,i)=>[cuts[i],q]);
  };
  const lost=was.some(w=>parts([w.from,w.to],ends(now),SAME).some(part=>!stands(middle(...part),w,now)));
  const added=now.some(w=>parts([w.from,w.to],ends(was),SAME).some(part=>!stands(middle(...part),w,was)));
  if(!lost&&!added)return old;
  const kept=[],gone=[],beyond=[];
  for(const edge of edges(old))for(const part of parts(edge,ends([...was,...now]),LOOSE)){
    const p=middle(...part),behind=was.filter(w=>near(p,part,w));
    if(!behind.length||behind.some(w=>stands(nearest(p,w.from,w.to),w,now)))kept.push(part);
    // Where a wall was only taken away or cut short, the house can still end
    // where it did. Where it was moved, it cannot.
    else if(behind.every(w=>!now.some(v=>v.id===w.id&&!(along(v.from,v.to,w.from,w.to)&&[v.from,v.to].some(q=>away(q,w.from,w.to)<=SAME)))))gone.push(part);
  }
  for(const w of now){
    const free=level!==undefined&&w.level!==level||!was.some(v=>v.level===w.level&&family(v.id)===family(w.id))
      // A shipped outline can pass over a lower wall that stands further out.
      ||was.some(v=>v.id===w.id&&[v.from,v.to].some(p=>!inside(old,p)&&edges(old).every(([a,b])=>away(p,a,b)>LOOSE)));
    const line=[w.from,w.to],marks=[...ends(was),...old,...edges(old).flatMap(e=>meetings(line,e))];
    for(const part of parts(line,marks,SAME)){
      const p=middle(...part);
      // Some shipped outlines leave an untouched wall outside. It stays there
      // unless the house cannot be closed without it.
      (!stands(p,w,was)||inside(old,p)?kept:beyond).push([...part,free]);
    }
  }
  for(const more of [[],beyond])for(const reach of REACH)for(const lines of gone.length?[[],gone]:[[]]){
    const ring=trace([...kept,...more,...lines],reach);
    if(ring)return tidy(ring,old);
  }
  return null;
}
