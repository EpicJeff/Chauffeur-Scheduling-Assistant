import { pointInPolygon } from './mow_coverage.js';
import { roomKey } from './cleaning_rooms.js';

export function mapToPlan({x,y}, anchor, dockAt, rotationDeg=0, mirror=false) {
  const dx=(x-anchor.x)*3.28084*(mirror?-1:1),dy=(y-anchor.y)*3.28084,a=rotationDeg*Math.PI/180;
  return {x:dockAt[0]+dx*Math.cos(a)-dy*Math.sin(a),y:dockAt[1]+dx*Math.sin(a)+dy*Math.cos(a)};
}
const roomBounds=room=>{
  const polygon=room.polygon || [],xs=polygon.map(p=>p[0]),ys=polygon.map(p=>p[1]);
  return {polygon,minX:Math.min(...xs),maxX:Math.max(...xs),minY:Math.min(...ys),maxY:Math.max(...ys)};
};
export function guessRotation(points, rooms, anchor, dockAt, mirror=null, stats=null) {
  if(points.length<20)return {deg:0,mirror:mirror ?? false,score:0};
  const count=Math.min(200,points.length),sample=Array.from({length:count},(_,i)=>points[Math.round(i*(points.length-1)/(count-1))]);
  const bounds=rooms.map(roomBounds);
  const fit=flipped=>{
    let best={deg:0,mirror:flipped,score:0};
    for(let deg=0;deg<360;deg+=5){
      const a=deg*Math.PI/180,c=Math.cos(a),s=Math.sin(a);let inside=0;
      for(const point of sample){
        const dx=(point.x-anchor.x)*3.28084*(flipped?-1:1),dy=(point.y-anchor.y)*3.28084;
        const p={x:dockAt[0]+dx*c-dy*s,y:dockAt[1]+dx*s+dy*c};
        if(stats)stats.points=(stats.points || 0)+1;
        if(bounds.some(r=>{if(stats)stats.roomTests=(stats.roomTests || 0)+1;return p.x>=r.minX && p.x<=r.maxX && p.y>=r.minY && p.y<=r.maxY && pointInPolygon(p,r.polygon);}))inside++;
      }
      const score=inside/count;if(score>best.score)best={deg,mirror:flipped,score};
    }
    return best;
  };
  const best=fit(mirror ?? false);if(mirror!=null)return best;
  const flipped=fit(true);return flipped.score>best.score+.05 ? flipped : best;
}

// Cells and their covered bits live for one path/frame transform. Appending a
// fix tests only the new segment; loading history or changing the frame rebuilds.
export function createRoomCoverage(rooms, radiusFt=.55, cellFt=1) {
  if(!Number.isFinite(cellFt) || cellFt<=0)throw new Error('Use a positive coverage cell size.');
  const grids=rooms.map(room=>{
    const bounds=roomBounds(room),{polygon,minX,minY,maxX,maxY}=bounds;
    const cols=polygon.length?Math.max(0,Math.ceil((maxX-minX)/cellFt-.5)):0,rows=polygon.length?Math.max(0,Math.ceil((maxY-minY)/cellFt-.5)):0;
    const cells=new Uint8Array(cols*rows);let total=0;
    for(let r=0;r<rows;r++)for(let c=0;c<cols;c++)if(pointInPolygon({x:minX+(c+.5)*cellFt,y:minY+(r+.5)*cellFt},polygon)){cells[r*cols+c]=1;total++;}
    return {...bounds,key:roomKey(room),cells,cols,rows,total,count:0};
  });
  let previous=null,iterations=0;
  const radius=radiusFt+cellFt/2,radius2=radius**2;
  return {
    append(points){
      for(const b of points){
        if(!Number.isFinite(b.x) || !Number.isFinite(b.y))continue;
        const a=previous || b,dx=b.x-a.x,dy=b.y-a.y,len=dx*dx+dy*dy;
        const loX=Math.min(a.x,b.x)-radius,hiX=Math.max(a.x,b.x)+radius,loY=Math.min(a.y,b.y)-radius,hiY=Math.max(a.y,b.y)+radius;
        for(const g of grids){
          if(hiX<g.minX || loX>g.maxX || hiY<g.minY || loY>g.maxY)continue;
          const c0=Math.max(0,Math.ceil((loX-g.minX)/cellFt-.5)),c1=Math.min(g.cols-1,Math.floor((hiX-g.minX)/cellFt-.5));
          const r0=Math.max(0,Math.ceil((loY-g.minY)/cellFt-.5)),r1=Math.min(g.rows-1,Math.floor((hiY-g.minY)/cellFt-.5));
          for(let r=r0;r<=r1;r++)for(let c=c0;c<=c1;c++){
            iterations++;const i=r*g.cols+c;if(g.cells[i]!==1)continue;
            const x=g.minX+(c+.5)*cellFt,y=g.minY+(r+.5)*cellFt;
            const t=len?Math.max(0,Math.min(1,((x-a.x)*dx+(y-a.y)*dy)/len)):0;
            if((x-a.x-t*dx)**2+(y-a.y-t*dy)**2<=radius2){g.cells[i]=2;g.count++;}
          }
        }
        previous=b;
      }
    },
    get iterations(){return iterations;},
    shares:()=>Object.fromEntries(grids.map(g=>[g.key,g.total?g.count/g.total:0]))
  };
}
export function roomCoverage(planPoints, rooms, radiusFt=.55, cellFt=1) {
  const coverage=createRoomCoverage(rooms,radiusFt,cellFt);coverage.append(planPoints);return coverage.shares();
}
