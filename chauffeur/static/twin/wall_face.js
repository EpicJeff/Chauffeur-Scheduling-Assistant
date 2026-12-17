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
    if(length<=EPS||Math.abs(along[0]*(d[1]-c[1])-along[1]*(d[0]-c[0]))/length<=1e-4)return 0;
    return (w.thickness||0)/2;
  }));
  return {wall,room,level,a:[...a],b:[...b],along,inward,normal,face,length,
    floor:(level?.elevation||0)+(room?.floor_offset_ft||0),exterior:wall.exterior||false,start:clear(a),end:length-clear(b)};
}
