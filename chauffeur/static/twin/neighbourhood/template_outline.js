// The outline of an edited street house. A shipped outline is kept wherever the
// wall behind it still stands; only the parts whose walls moved, went or were
// added are drawn again, from the walls themselves.

const SAME=1e-3;   // the same line
const LOOSE=.35;   // a shipped outline and its wall can stand this far apart
const REACH=[0,.6,3,6.5]; // and a wall can stop this far short of the next one, or of one that was moved away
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
const family=id=>id.replace(/(~\d+)+$/,'');
export function inside(ring,p){
  // Every spot on every wall asks this, so it makes no lists.
  const [x,y]=p;let found=false;
  for(let i=0,j=ring.length-1;i<ring.length;j=i++){
    const [ax,ay]=ring[j],[bx,by]=ring[i],dx=bx-ax,dy=by-ay,n=dx*dx+dy*dy;
    const t=n?Math.max(0,Math.min(1,((x-ax)*dx+(y-ay)*dy)/n)):0,ex=x-ax-dx*t,ey=y-ay-dy*t;
    if(ex*ex+ey*ey<=SAME*SAME)return true;
    if((ay>y)!==(by>y)&&x<ax+dx*(y-ay)/dy)found=!found;
  }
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
// How strictly a line counts. Where two lines cover the same stretch, the
// strictest one wins.
const HELD=0;      // must end up on the outline or inside it
const NEW=1;       // a new wall: that too, unless it leads nowhere
const LENIENT=2;   // may stand outside
// One clean graph of [from,to,kind] lines: each line cut where another meets
// it, and each stretch there once.
function graph(lines){
  const points=[],index=p=>{let i=points.findIndex(v=>distance(v,p)<=VERTEX);if(i<0){i=points.length;points.push(p);}return i;};
  const links=new Map(),next=new Map(),link=(i,j)=>{if(!next.has(i))next.set(i,new Set());next.get(i).add(j);};
  for(const line of lines){
    const [a,b,kind]=line,d=sub(b,a);
    const cuts=[a,b,...lines.flatMap(l=>l===line?[]:meetings(line,l))].sort((p,q)=>dot(sub(p,a),d)-dot(sub(q,a),d)).map(index);
    cuts.slice(1).forEach((j,n)=>{
      const i=cuts[n];if(i===j)return;
      link(i,j);link(j,i);
      const key=Math.min(i,j)+' '+Math.max(i,j);links.set(key,{i,j,kind:Math.min(kind,links.get(key)?.kind??kind)});
    });
  }
  return {points,links:[...links.values()],next};
}
// Join wall ends that stop just short of the next wall. An end is a corner
// with one stretch on it, however many records drew that stretch.
function sew(lines,reach){
  if(!reach)return lines;
  const {points,links,next}=graph(lines),joins=[],met=new Set();
  for(const [i,to]of next){
    if(to.size!==1||met.has(i))continue;
    const p=points[i],back=points[[...to][0]],d=sub(p,back),n=Math.hypot(...d);
    const others=links.filter(l=>l.i!==i&&l.j!==i).map(l=>[points[l.i],points[l.j]]);
    const closest=list=>list.sort((x,y)=>distance(x,p)-distance(y,p))[0];
    const ahead=closest(others.flatMap(l=>meetings([p,[p[0]+d[0]/n*reach,p[1]+d[1]/n*reach]],l)));
    if(ahead){joins.push([p,ahead]);continue;}
    // Never back along the wall itself: that joins it to nothing.
    const q=closest(others.map(([a,b])=>nearest(p,a,b)).filter(q=>Math.abs(cross(sub(q,p),d))/n>VERTEX));
    if(!q||distance(p,q)>(reach>REACH[1]?reach:LOOSE))continue;
    met.add(points.findIndex(v=>distance(v,q)<=VERTEX));
    // Around a corner in two square steps, never across it.
    const square=Math.min(Math.abs(d[0]),Math.abs(d[1]))<=VERTEX,bend=Math.abs(d[0])>Math.abs(d[1])?[q[0],p[1]]:[p[0],q[1]];
    if(square)joins.push([p,bend],[bend,q]);else joins.push([p,q]);
  }
  return lines.concat(joins.filter(([a,b])=>distance(a,b)>VERTEX).map(([a,b])=>[a,b,LENIENT]));
}
// The outside ring around all lines, or null when they do not close, when a
// wall is left standing outside it, or when the house falls into parts.
function trace(lines,reach){
  const {points,links,next}=graph(sew(lines,reach));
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
  // A room that stands apart is a closed loop too, on whichever side it is.
  const counts=l=>l.kind===HELD||l.kind===NEW&&next.get(l.i)?.has(l.j);
  return links.filter(counts).map(l=>middle(points[l.i],points[l.j]))
    .every(p=>inside(ring,p)||edges(ring).some(([a,b])=>away(p,a,b)<=LOOSE))?ring:null;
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
// outside walls do not close or none is left.
export function outlineFromWalls(old,was,now,level){
  const near=(p,[a,b],w)=>along(a,b,w.from,w.to)&&away(p,w.from,w.to)<=LOOSE;
  was=was.filter(solid);now=now.filter(solid);
  if(!now.length)return null;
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
  const kept=[],gone=[],left=[],beyond=[],off=p=>Math.min(...edges(old).map(([a,b])=>away(p,a,b)));
  const outside=p=>!inside(old,p)&&off(p)>LOOSE;
  // A shipped outline can pass over a wall that stands further out.
  const hangs=w=>[w.from,w.to].some(outside);
  const same=(v,w)=>along(v.from,v.to,w.from,w.to)&&[v.from,v.to].some(q=>away(q,w.from,w.to)<=SAME);
  const moved=w=>now.some(v=>v.id===w.id&&!same(v,w));
  // The tail of a wall past one that moved in from its corner, whether the wall
  // was cut short there or went altogether.
  const pulled=(p,w)=>{
    const v=now.find(v=>v.id===w.id);
    return was.some(u=>u!==w&&u.level===w.level&&moved(u)&&[w.from,w.to].some(end=>{
      if(away(end,u.from,u.to)>LOOSE)return false;
      if(v)return dot(sub(p,nearest(p,v.from,v.to)),sub(end,p))>0;
      const {from,to}=now.find(x=>x.id===u.id);
      return [from,to].some(q=>away(q,w.from,w.to)<=LOOSE&&distance(p,end)<distance(nearest(q,w.from,w.to),end));
    }));
  };
  // Another floor that still reaches this place, from its own walls.
  const rings=new Map();
  const reaches=(p,levels)=>[...new Set(now.map(w=>w.level))].filter(l=>!levels.has(l)).some(l=>{
    if(!rings.has(l)){
      const lines=now.filter(w=>w.level===l).map(w=>[w.from,w.to,LENIENT]);let ring=null;
      for(const reach of REACH)if(ring=trace(lines,reach))break;
      rings.set(l,ring);
    }
    const ring=rings.get(l);
    return ring&&(inside(ring,p)||edges(ring).some(([a,b])=>away(p,a,b)<=LOOSE));
  });
  for(const edge of edges(old))for(const part of parts(edge,ends([...was,...now]),LOOSE)){
    const p=middle(...part),behind=was.filter(w=>near(p,part,w));
    if(!behind.length||behind.some(w=>stands(nearest(p,w.from,w.to),w,now)))kept.push([...part,HELD]);
    // Where a wall was only taken away or cut short, the house can still end
    // where it did. Where it was moved, or gave way to one that moved, it ends
    // there only while another floor still stands over the place.
    else if(!behind.some(w=>moved(w)||pulled(p,w)))gone.push([...part,HELD]);
    else if(reaches(p,new Set(behind.map(w=>w.level))))left.push([...part,HELD]);
  }
  const drawn=kept.slice();
  const fresh=w=>!was.some(v=>v.level===w.level&&family(v.id)===family(w.id));
  for(const w of now){
    const line=[w.from,w.to],mine=was.find(v=>v.id===w.id);
    // A wall that hung over the outline still may, until it moves further out.
    const further=()=>outside(middle(...line))&&off(middle(...line))>off(middle(mine.from,mine.to))+SAME;
    const foreign=level!==undefined&&w.level!==level,kind=foreign?LENIENT:fresh(w)?NEW:
      mine&&hangs(mine)&&!further()?LENIENT:HELD;
    const marks=[...ends(was),...old,...edges(old).flatMap(e=>meetings(line,e))];
    for(const part of parts(line,marks,SAME)){
      const p=middle(...part),still=stands(p,w,was),within=inside(old,p);
      // The outline already draws this wall, perhaps a hair beside it.
      if(still&&drawn.some(([a,b])=>along(a,b,...line)&&away(p,a,b)<=LOOSE))continue;
      // Some shipped outlines leave an untouched wall outside. It stays there
      // unless the house cannot be closed without it.
      (!still||within?kept:beyond).push([...part,!still?kind:within&&!foreign?HELD:LENIENT]);
    }
  }
  // Two or more new walls joined outside the house are a room somebody has not
  // finished. One straight wall alone may stand there.
  const free=(w,walls)=>[w.from,w.to].some(p=>!walls.some(v=>v!==w&&v.level===w.level&&away(p,v.from,v.to)<=LOOSE));
  const unfinished=ring=>{
    const out=now.filter(w=>{
      const p=middle(w.from,w.to),v=was.find(v=>v.id===w.id);
      return !inside(ring,p)&&edges(ring).every(([a,b])=>away(p,a,b)>LOOSE)&&(level===undefined||w.level===level)&&(!v||free(v,was));
    });
    return out.some(w=>fresh(w)&&out.some(v=>v!==w&&v.level===w.level&&!along(w.from,w.to,v.from,v.to)
      &&([w.from,w.to].some(p=>away(p,v.from,v.to)<=LOOSE)||[v.from,v.to].some(p=>away(p,w.from,w.to)<=LOOSE))));
  };
  // Where another floor still stands over the line a wall moved in from, the
  // house ends there as before; only then the walls from beyond it count too.
  for(const more of [[],left,beyond])for(const reach of REACH)for(const lines of gone.length?[[],gone]:[[]]){
    const ring=trace([...kept,...more,...lines],reach);
    if(ring)return unfinished(ring)?null:tidy(ring,old);
  }
  // A floor can close against a wall of the floor beside it. When only that one
  // moved, this floor is still as large as its own walls.
  const own=walls=>walls.filter(w=>w.level===level),covers=(a,b)=>a.every(w=>stands(middle(w.from,w.to),w,b)&&[w.from,w.to].every(p=>stands(p,w,b)));
  return level!==undefined&&covers(own(was),own(now))&&covers(own(now),own(was))?old:null;
}
