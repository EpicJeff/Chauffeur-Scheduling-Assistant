"""Pure map transform and incremental coverage."""
from twin_live_node_rig import run
DRIVER = r"""
const {mapToPlan,guessRotation,roomCoverage,createRoomCoverage}=await import(file('static/twin/live/cleaner_track.js'));
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} != ${b}`);
const anchor={x:2,y:3},dock=[10,20];
let p=mapToPlan({x:3,y:3},anchor,dock,90,false);near(p.x,10);near(p.y,23.28084);
p=mapToPlan({x:3,y:3},anchor,dock,90,true);near(p.y,16.71916);
const rooms=[{building:'b',room:'r',polygon:[[0,0],[12,0],[12,4],[4,4],[4,12],[0,12]]}];
const path=[{x:1,y:1},{x:11,y:1},{x:11,y:3},{x:1,y:3},{x:1,y:11},{x:3,y:11},{x:3,y:1}];
const points=Array.from({length:30},(_,i)=>({x:-(i<15?2:2+(i-15)*.15)/3.28084,y:(i<15?2+i*.6:2)/3.28084}));
const fit=guessRotation(points,rooms,{x:0,y:0},[0,0],false);assert.ok(fit.score>.9);assert.ok(fit.deg>180);
assert.deepEqual(guessRotation(points.slice(0,19),rooms,anchor,dock,false),{deg:0,mirror:false,score:0});
const coverage=createRoomCoverage(rooms);coverage.append(path.slice(0,3));coverage.append(path.slice(3));
assert.deepEqual(coverage.shares(),roomCoverage(path,rooms));assert.ok(coverage.shares()['["b","r"]']>.6);
const {pointInPolygon}=await import(file('static/twin/live/mow_coverage.js'));
// Independent, deliberately naive reference: every segment against every cell.
function naive(points,rooms){return Object.fromEntries(rooms.map(room=>{
 const xs=room.polygon.map(p=>p[0]),ys=room.polygon.map(p=>p[1]);let total=0,covered=0;
 for(let y=Math.min(...ys)+.5;y<Math.max(...ys);y++)for(let x=Math.min(...xs)+.5;x<Math.max(...xs);x++){
  if(!pointInPolygon({x,y},room.polygon))continue;total++;
  if(points.some((b,i)=>{const a=points[i-1] || b,dx=b.x-a.x,dy=b.y-a.y,len=dx*dx+dy*dy,t=len?Math.max(0,Math.min(1,((x-a.x)*dx+(y-a.y)*dy)/len)):0;return (x-a.x-t*dx)**2+(y-a.y-t*dy)**2<=1.05**2;}))covered++;
 }return [JSON.stringify([room.building,room.room]),total?covered/total:0];
}));}
const six=Array.from({length:6},(_,i)=>({building:'b',room:'r'+i,polygon:[[i*20,0],[i*20+20,0],[i*20+20,20],[i*20,20]]}));
assert.deepEqual(roomCoverage(path,[...rooms,...six]),naive(path,[...rooms,...six]));
const long=Array.from({length:4000},(_,i)=>({x:1+(i%1180)/10,y:1+Math.floor(i/1180)*2}));
const bounded=createRoomCoverage(six);bounded.append(long);
assert.ok(bounded.iterations<100000,`coverage scanned ${bounded.iterations} cells`);
const stats={};guessRotation(long,six,{x:0,y:0},[0,0],null,stats);
assert.equal(stats.points,72*200*2);assert.ok(stats.roomTests<=72*200*2*6);
const chiral=[{building:'b',room:'c',polygon:[[0,0],[24,0],[24,3],[3,3],[3,12],[0,12]]}];
const mirrored=Array.from({length:80},(_,i)=>i<40?{x:-(1+i*.55)/3.28084,y:1/3.28084}:{x:-1/3.28084,y:(1+(i-40)*.25)/3.28084});
const detected=guessRotation(mirrored,chiral,{x:0,y:0},[0,0]);assert.equal(detected.mirror,true);assert.equal(detected.score,1);
const symmetric=Array.from({length:30},(_,i)=>({x:Math.cos(i)*.5,y:Math.sin(i)*.5}));
assert.equal(guessRotation(symmetric,[{polygon:[[-4,-4],[4,-4],[4,4],[-4,4]]}],{x:0,y:0},[0,0]).mirror,false,'symmetric ties keep unflipped');
console.log(`bounded 4000-point / 6-room: ${bounded.iterations} cell visits, ${stats.points} guess points, ${stats.roomTests} room AABB tests`);
console.log('ok map transform, mirror, L fit and incremental coverage');
"""
if __name__ == '__main__': raise SystemExit(run(DRIVER))
