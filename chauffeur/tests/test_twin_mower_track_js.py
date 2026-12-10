"""Pure GPS/track contract, run with the vendored JS loader."""
import sys
from twin_live_node_rig import run

DRIVER = r"""
const {gpsToPlan,createTrack,bearingFix}=await import(file('static/twin/live/mower_track.js'));
const {modelDirection}=await import(file('static/twin/sky/look.js'));
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} != ${b}`);
const anchor={lat:40,lon:-75},dock=[12,34],ft=3.28084;
assert.deepEqual(gpsToPlan(anchor,anchor,dock,213,15),{x:12,y:34});
// modelDirection returns world metres; world Z = -plan Y. A model's
// unturned front is -Z, i.e. plan +Y, so heading is its Three yaw in degrees.
for(const front of [0,90,180,213])for(const bearing of [0,90,180,270]){
 const a=bearing*Math.PI/180;
 const fix={lat:anchor.lat+Math.cos(a)/110540,lon:anchor.lon+Math.sin(a)/(111320*Math.cos(anchor.lat*Math.PI/180))};
 const p=gpsToPlan(fix,anchor,dock,front,0),d=modelDirection(a,0,front);
 near(p.x-dock[0],d[0]*ft);near(p.y-dock[1],-d[2]*ft);
 const r=gpsToPlan(fix,anchor,dock,front,90);near(r.x-dock[0],-(p.y-dock[1]));near(r.y-dock[1],p.x-dock[0]);
}
let t=createTrack();t.push({x:0,y:0,t:0});t.push({x:10,y:0,t:2000});
near(t.pose(3000).x,5);near(t.pose(4000).x,10);near(t.pose(2400).heading,270);
assert.equal(t.pose(3000).moving,true);assert.equal(t.pose(4000).moving,false);
t.push({x:10,y:0,t:3000});near(t.pose(3000).x,5); // duplicate must not restart/finish glide
near(t.pose(5000).heading,270);assert.equal(t.pose(123001).stale,true);
t=createTrack();t.push({x:0,y:0,t:0});t.push({x:20,y:0,t:20000});near(t.pose(25000).x,10);
t=createTrack();t.push({x:0,y:0,t:0});
const step=(angle,time)=>{const p=t.pose(time),a=angle*Math.PI/180;t.push({x:p.x-Math.sin(a)*10,y:p.y+Math.cos(a)*10,t:time});};
step(359,1000);near(t.pose(1400).heading,359);step(1,2400);
const halfway=t.pose(2600).heading;assert.ok(halfway<2||halfway>358,`short way: ${halfway}`);near(t.pose(2800).heading,1);
t.push({x:t.pose(4000).x+.1,y:t.pose(4000).y,t:4000});near(t.pose(4400).heading,1);
near(bearingFix({x:1,y:0},{x:0,y:1},[0,0]),90);
near(bearingFix({x:1,y:0},{x:0,y:-1},[0,0]),-90);
near(bearingFix({x:1,y:0},{x:-1,y:0},[0,0]),180);
near(bearingFix({x:12,y:34},{x:12,y:34},dock),0);
t=createTrack();t.push({x:0,y:0,t:1000},1000);t.push({x:10,y:0,t:3000},303000);
near(t.pose(304000).x,5);assert.equal(t.pose(304000).stale,false);
t=createTrack();t.push({x:0,y:0,t:1000},300000);assert.equal(t.pose(300000).stale,true);
// A reset after a docked observation is still the same viewer session. Keep
// HA timestamps for ordering/glide while starting freshness at local receipt.
t=createTrack({ageInitialFix:false});t.push({x:0,y:0,t:1000},300000);
assert.equal(t.pose(300000).stale,false);assert.equal(t.pose(420001).stale,true);
t.push({x:10,y:0,t:3000},500000);near(t.pose(501000).x,5);
console.log('GPS bearings, scale, correction, glide, cap, heading, stale and duplicates passed');
"""

if __name__ == '__main__':
    sys.exit(run(DRIVER))
