import { pointInPolygon } from './mow_coverage.js';
import { roomKey } from './cleaning_rooms.js';

export function mapToPlan({x,y}, anchor, dockAt, rotationDeg=0, mirror=false) {
  const dx=(x-anchor.x)*3.28084*(mirror?-1:1),dy=(y-anchor.y)*3.28084,a=rotationDeg*Math.PI/180;
  return {x:dockAt[0]+dx*Math.cos(a)-dy*Math.sin(a),y:dockAt[1]+dx*Math.sin(a)+dy*Math.cos(a)};
}
export function guessRotation(points, rooms, anchor, dockAt, mirror=false) {
  if(points.length<20)return {deg:0,score:0};
  let best={deg:0,score:0};
  for(let deg=0;deg<360;deg+=5){
    let inside=0;
    for(const point of points){const p=mapToPlan(point,anchor,dockAt,deg,mirror);if(rooms.some(r=>pointInPolygon(p,r.polygon)))inside++;}
    const score=inside/points.length;if(score>best.score)best={deg,score};
  }
  return best;
}

// Cells and their covered bits live for one path/frame transform. Appending a
// fix tests only the new segment; loading history or changing the frame rebuilds.
export function createRoomCoverage(rooms, radiusFt=.55, cellFt=1) {
  if(!Number.isFinite(cellFt) || cellFt<=0)throw new Error('Use a positive coverage cell size.');
  const grids=rooms.map(room=>{
    const polygon=room.polygon || [],cells=[];
    if(polygon.length){
      const xs=polygon.map(p=>p[0]),ys=polygon.map(p=>p[1]);
      for(let y=Math.min(...ys)+cellFt/2;y<Math.max(...ys);y+=cellFt)
        for(let x=Math.min(...xs)+cellFt/2;x<Math.max(...xs);x+=cellFt)
          if(pointInPolygon({x,y},polygon))cells.push({x,y,covered:false});
    }
    return {key:roomKey(room),cells,count:0};
  });
  let previous=null;
  const radius2=(radiusFt+cellFt/2)**2;
  return {
    append(points){
      for(const b of points){
        if(![b.x,b.y].every(Number.isFinite))continue;
        const a=previous || b,dx=b.x-a.x,dy=b.y-a.y,len=dx*dx+dy*dy;
        for(const grid of grids)for(const c of grid.cells){
          if(c.covered)continue;
          const t=len?Math.max(0,Math.min(1,((c.x-a.x)*dx+(c.y-a.y)*dy)/len)):0;
          if((c.x-a.x-t*dx)**2+(c.y-a.y-t*dy)**2<=radius2){c.covered=true;grid.count++;}
        }
        previous=b;
      }
    },
    shares:()=>Object.fromEntries(grids.map(g=>[g.key,g.cells.length?g.count/g.cells.length:0]))
  };
}
export function roomCoverage(planPoints, rooms, radiusFt=.55, cellFt=1) {
  const coverage=createRoomCoverage(rooms,radiusFt,cellFt);coverage.append(planPoints);return coverage.shares();
}
