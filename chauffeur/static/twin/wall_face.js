// Shared wall face frames; keep services/twin_wall_face.py in step.
const EPS=1e-6;
const lost=v=>['ghost','proposal'].includes(v?.state);
const distance=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
function line(building,wall){
  if(wall.joints?.length===2){const points=new Map((building.joints||[]).map(j=>[j.id,j.at]));if(wall.joints.every(j=>points.has(j)))return wall.joints.map(j=>points.get(j));}
  return [wall.from,wall.to];
}
function contains(polygon,p){
  let hit=false;
  for(let i=0;i<polygon.length;i++){
    const a=polygon[i],b=polygon[(i+1)%polygon.length];
    if((a[1]>p[1])!==(b[1]>p[1])&&p[0]<a[0]+(p[1]-a[1])*(b[0]-a[0])/(b[1]-a[1]))hit=!hit;
  }
  return polygon.length>=3&&hit;
}

export function wallFaceFrame(building,host,at){
  host=host||{};
  const wall=(building.walls||[]).find(w=>w.id===host.wall&&!lost(w)&&w.kind!=='separator');
  if(!wall||!['left','right'].includes(host.side)||!Number.isFinite(at))return null;
  const [a,b]=line(building,wall);if(!a||!b)return null;
  const length=distance(a,b);if(length<=EPS)return null;
  const along=a.map((v,i)=>(b[i]-v)/length),normal=[-along[1]+0,along[0]+0],sign=host.side==='left'?1:-1;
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
  const clear=point=>Math.max(0,...(building.walls||[]).filter(w=>w!==wall&&w.level===wall.level&&!lost(w)&&w.kind!=='separator').map(w=>{
    const [c,d]=line(building,w);
    if(!c||!d||Math.min(distance(point,c),distance(point,d))>EPS)return 0;
    const length=distance(c,d);
    if(Math.max(...[c,d].map(p=>p.reduce((n,v,i)=>n+(v-point[i])*inward[i],0)))<=EPS)return 0;
    if(length<=EPS||Math.abs(along[0]*(d[1]-c[1])-along[1]*(d[0]-c[0]))/length<=1e-4)return 0;
    return (w.thickness||0)/2;
  }));
  return {wall,room,level,a:[...a],b:[...b],along,inward,normal,face,length,
    floor:(level?.elevation||0)+(room?.floor_offset_ft||0),exterior:wall.exterior||false,start:clear(a),end:length-clear(b)};
}

export function wallFaceLine(building,host){
  const anchor=wallFaceFrame(building,host,0);if(!anchor)return null;
  const dot=(a,b)=>a[0]*b[0]+a[1]*b[1],coordinate=p=>dot(p.map((v,i)=>v-anchor.a[i]),anchor.along);
  const frames=[];
  for(const wall of building.walls||[]){
    if(wall.level!==anchor.wall.level)continue;
    let f=wallFaceFrame(building,{wall:wall.id,side:host.side},0);if(!f)continue;
    const reversed=dot(f.along,anchor.along)<0,side=reversed?(host.side==='left'?'right':'left'):host.side;
    if(reversed)f=wallFaceFrame(building,{wall:wall.id,side},0);
    frames.push([f,{wall:wall.id,offset_ft:coordinate(f.a),reversed,side}]);
  }
  const visited=new Set([host.wall]),walls=[{wall:host.wall,offset_ft:0,reversed:false,side:host.side}],ends=[];
  for(const direction of [-1,1]){
    let current=anchor,point=direction<0?anchor.a:anchor.b;
    while(true){
      let found=null;
      for(const [f,entry] of frames){
        if(visited.has(entry.wall)||Math.min(distance(point,f.a),distance(point,f.b))>EPS)continue;
        const far=distance(point,f.a)>distance(point,f.b)?f.a:f.b;
        if(direction*(coordinate(far)-coordinate(point))<=EPS)continue;
        if(Math.abs(anchor.along[0]*f.along[1]-anchor.along[1]*f.along[0])>=1e-3)continue;
        if(Math.abs(dot(f.face.map((v,i)=>v-anchor.face[i]),anchor.inward))>1/48)continue;
        const blocked=frames.some(([other])=>![current.wall.id,entry.wall].includes(other.wall.id)&&
          Math.min(distance(point,other.a),distance(point,other.b))<=EPS&&
          Math.max(...[other.a,other.b].map(p=>dot(p.map((v,i)=>v-point[i]),anchor.inward)))>EPS);
        if(!blocked){found=[f,entry,far];break;}
      }
      if(!found){const clearance=distance(point,current.a)<=EPS?current.start:current.length-current.end;ends.push(coordinate(point)-direction*clearance);break;}
      const [f,entry,far]=found;current=f;point=far;visited.add(entry.wall);walls.push(entry);
    }
  }
  const low=e=>Math.min(e.offset_ft,e.offset_ft+(e.reversed?-1:1)*frames.find(([,v])=>v.wall===e.wall)[0].length);
  walls.sort((a,b)=>low(a)-low(b));return {walls,start:ends[0],end:ends[1]};
}
