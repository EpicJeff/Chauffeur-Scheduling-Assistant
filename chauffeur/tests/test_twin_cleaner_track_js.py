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
assert.deepEqual(guessRotation(points.slice(0,19),rooms,anchor,dock,false),{deg:0,score:0});
const coverage=createRoomCoverage(rooms);coverage.append(path.slice(0,3));coverage.append(path.slice(3));
assert.deepEqual(coverage.shares(),roomCoverage(path,rooms));assert.ok(coverage.shares()['["b","r"]']>.6);
console.log('ok map transform, mirror, L fit and incremental coverage');
"""
if __name__ == '__main__': raise SystemExit(run(DRIVER))
