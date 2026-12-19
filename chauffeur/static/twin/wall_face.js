// Shared wall face frames; keep services/twin_wall_face.py in step.
const EPS=1e-6;
const lost=v=>['ghost','proposal'].includes(v?.state);
const distance=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
function line(wall,points){
  if(wall.joints?.length===2&&wall.joints.every(j=>points.has(j)))return wall.joints.map(j=>points.get(j));
  return [wall.from,wall.to];
}
function resolvedWalls(building){
  // Call-local only: editor operations can mutate walls and joints in place.
  const points=new Map((building.joints||[]).map(j=>[j.id,j.at])),result=[];
  for(const wall of building.walls||[]){
    if(lost(wall)||wall.kind==='separator')continue;
    const [a,b]=line(wall,points);if(!a||!b)continue;
    const length=distance(a,b);if(length<=EPS)continue;
    result.push({wall,a,b,length,along:[(b[0]-a[0])/length,(b[1]-a[1])/length]});
  }
  return result;
}
export function segDist(p,a,b){
  const dx=b[0]-a[0],dy=b[1]-a[1],t=Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/(dx*dx+dy*dy)));
  return Math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy);
}
function clearance(record,point,inward,resolved,includeFarSide=false,outsideCorners=false){
  let width=null,outside=0;
  for(const other of resolved){
    if(other===record||other.wall.level!==record.wall.level)continue;
    const {a:c,b:d,along}=other;
    if(segDist(point,c,d)>EPS)continue;
    if(Math.abs(record.along[0]*along[1]-record.along[1]*along[0])<=1e-4)continue;
    const half=(other.wall.thickness||0)/2; // thickness/2 assumes a square join.
    if(!includeFarSide&&Math.max((c[0]-point[0])*inward[0]+(c[1]-point[1])*inward[1],(d[0]-point[0])*inward[0]+(d[1]-point[1])*inward[1])<=EPS){
      if(outsideCorners)outside=Math.max(outside,half);
      continue;
    }
    width=Math.max(width??0,half);
  }
  // Near-side joins win; only a far-side-only corner extends the usable face.
  return width??-outside;
}
export function contains(polygon,p){
  let hit=false;
  for(let i=0;i<polygon.length;i++){
    const a=polygon[i],b=polygon[(i+1)%polygon.length];
    if((a[1]>p[1])!==(b[1]>p[1])&&p[0]<a[0]+(p[1]-a[1])*(b[0]-a[0])/(b[1]-a[1]))hit=!hit;
  }
  return polygon.length>=3&&hit;
}

export function wallFaceFrame(building,host,at,includeFarSide=false,{outsideCorners=false}={}){
  host=host||{};
  if(!['left','right'].includes(host.side)||!Number.isFinite(at))return null;
  if(typeof host.wall!=='string')return null;
  const resolved=resolvedWalls(building),record=resolved.find(r=>r.wall.id===host.wall);
  return record?frame(building,record,host.side,at,resolved,true,includeFarSide,outsideCorners):null;
}
function frame(building,record,side,at,resolved,clearEnds=false,includeFarSide=false,outsideCorners=false){
  const {wall,a,b,length,along}=record,normal=[-along[1]+0,along[0]+0],sign=side==='left'?1:-1;
  const inward=normal.map(v=>v*sign+0),thickness=wall.thickness||0;
  let offset=0;
  if(wall.exterior&&!wall.footprint&&!wall.joints){
    const mid=a.map((v,i)=>(v+b[i])/2);
    let polys=(building.levels||[]).filter(l=>l.id===wall.level&&l.outline?.length).map(l=>l.outline);
    if(!polys.length)polys=(building.rooms||[]).filter(r=>r.level===wall.level&&!lost(r)).map(r=>r.polygon||[]);
    const positiveOut=!polys.some(p=>contains(p,mid.map((v,i)=>v-normal[i]*.1)));
    offset=(positiveOut?1:-1)*thickness/2;
  }
  const face=a.map((v,i)=>v+along[i]*at+normal[i]*(offset+sign*thickness/2));
  const probe=face.map((v,i)=>v+inward[i]*.25);
  const room=(building.rooms||[]).find(r=>r.level===wall.level&&!lost(r)&&contains(r.polygon||[],probe))||null;
  const level=(building.levels||[]).find(l=>l.id===wall.level)||null;
  return {wall,room,level,a:[...a],b:[...b],along,inward,normal,face,length,
    floor:(level?.elevation||0)+(room?.floor_offset_ft||0),exterior:wall.exterior||false,
    start:(clearEnds?clearance(record,a,inward,resolved,includeFarSide,outsideCorners):0)+0,
    end:length-(clearEnds?clearance(record,b,inward,resolved,includeFarSide,outsideCorners):0)+0};
}

export function wallFaceLine(building,host,{outsideCorners=false}={}){
  if(!host||!['left','right'].includes(host.side)||typeof host.wall!=='string')return null;
  let resolved=resolvedWalls(building);const record=resolved.find(r=>r.wall.id===host.wall);if(!record)return null;
  resolved=resolved.filter(r=>r.wall.level===record.wall.level);
  const anchor=frame(building,record,host.side,0,resolved);
  const dot=(a,b)=>a[0]*b[0]+a[1]*b[1],coordinate=p=>dot(p.map((v,i)=>v-anchor.a[i]),anchor.along);
  const visited=new Set([host.wall]),walls=[{wall:host.wall,offset_ft:0,reversed:false,side:host.side}],ends=[],endPoints=[];
  const lengths=new Map(resolved.map(r=>[r.wall.id,r.length]));
  for(const direction of [-1,1]){
    let current=record,point=direction<0?anchor.a:anchor.b;
    while(true){
      let found=null;
      for(const candidate of resolved){
        if(typeof candidate.wall.id!=='string'||visited.has(candidate.wall.id)||Math.min(distance(point,candidate.a),distance(point,candidate.b))>EPS)continue;
        const far=distance(point,candidate.a)>distance(point,candidate.b)?candidate.a:candidate.b;
        if(direction*(coordinate(far)-coordinate(point))<=EPS)continue;
        if(Math.abs(anchor.along[0]*candidate.along[1]-anchor.along[1]*candidate.along[0])>=1e-3)continue;
        const reversed=dot(candidate.along,anchor.along)<0,side=reversed?(host.side==='left'?'right':'left'):host.side;
        const f=frame(building,candidate,side,0,resolved);
        if([0,f.length].some(at=>Math.abs(dot(f.face.map((v,i)=>v+f.along[i]*at-anchor.face[i]),anchor.inward))>1/48))continue;
        const blocked=resolved.some(other=>other!==current&&other!==candidate&&
          segDist(point,other.a,other.b)<=EPS&&
          Math.max(...[other.a,other.b].map(p=>dot(p.map((v,i)=>v-point[i]),anchor.inward)))>EPS);
        if(!blocked){found=[candidate,{wall:candidate.wall.id,offset_ft:coordinate(f.a)+0,reversed,side},far];break;}
      }
      if(!found){ends.push(coordinate(point)-direction*clearance(current,point,anchor.inward,resolved,false,outsideCorners)+0);endPoints.push([...point]);break;}
      const [f,entry,far]=found;current=f;point=far;visited.add(entry.wall);walls.push(entry);
    }
  }
  const low=e=>Math.min(e.offset_ft,e.offset_ft+(e.reversed?-1:1)*lengths.get(e.wall));
  walls.sort((a,b)=>low(a)-low(b));return {walls,start:ends[0],end:ends[1],a_point:endPoints[0],b_point:endPoints[1]};
}

export function wallFaceRects(building,level,bounds=null){
  const resolved=resolvedWalls(building).filter(r=>r.wall.level===level),rects=[];
  for(const record of resolved){
    if(bounds){
      const {a,b}=record,t=record.wall.thickness||0;
      if(Math.max(a[0],b[0])+t<bounds[0]||Math.min(a[0],b[0])-t>bounds[2]
        ||Math.max(a[1],b[1])+t<bounds[1]||Math.min(a[1],b[1])-t>bounds[3])continue;
    }
    const lf=frame(building,record,'left',0,resolved),rf=frame(building,record,'right',0,resolved);
    const [ax,ay]=lf.along,len=lf.length,la=lf.face,ra=rf.face;
    rects.push([ra,[ra[0]+ax*len,ra[1]+ay*len],[la[0]+ax*len,la[1]+ay*len],la]);
  }
  return rects;
}
