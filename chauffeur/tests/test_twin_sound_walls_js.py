"""Occlusion in lot feet, including transformed storeys and openings."""
import sys
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

DRIVER = PRELUDE + r"""
const {wallCrossings:crossings,isIndoor}=await import(file('static/twin/sound/walls.js'));
const square=[[0,0],[10,0],[10,10],[0,10]];
const plan=()=>({buildings:[{id:'b',position:[0,0],levels:[{id:'L',elevation:0,ceiling:8},{id:'U',elevation:10,ceiling:8}],rooms:[{id:'r',level:'L',polygon:square},{id:'u',level:'U',polygon:square}],walls:[{id:'w',level:'L',from:[5,0],to:[5,10]}],openings:[]}]});
await test('one wall, two walls, no wall outdoors and above walls',()=>{
 const p=plan();assert.equal(crossings(p,[2,3,4],[8,3,4]),1);
 p.buildings[0].walls.push({id:'w2',level:'L',from:[7,0],to:[7,10]});p.revision=1;
 assert.equal(crossings(p,[2,3,4],[9,3,4]),2);assert.equal(crossings(p,[2,13,4],[9,13,4]),0);assert.equal(crossings(p,[2,3,9],[9,3,9]),0);
});
await test('door/window span and height halve only the actual opening',()=>{
 const p=plan();p.buildings[0].openings=[{id:'door',level:'L',wall:'w',kind:'door',at:2,width:2,sill:0,head:7}];
 assert.equal(crossings(p,[2,3,4],[8,3,4]),.5);assert.equal(crossings(p,[2,6,4],[8,6,4]),1);assert.equal(crossings(p,[2,3,7.5],[8,3,7.5]),1);
 p.buildings[0].openings[0]={id:'window',level:'L',wall:'w',kind:'window',at:2,width:2,sill:3,head:6};p.revision=1;
 assert.equal(crossings(p,[2,3,4],[8,3,4]),.5);assert.equal(crossings(p,[2,3,2],[8,3,2]),1);
});
await test('floor boundaries only inside the building, not between unrelated outdoor heights',()=>{
 const p=plan();assert.equal(crossings(p,[2,3,4],[2,3,14]),1);assert.equal(crossings(p,[20,3,4],[20,3,14]),0);
 assert.equal(crossings(p,[2,3,14],[2,3,4]),1);
});
await test('raised foundation blocks ground-height paths without openings or upper-storey foundations',()=>{
 const p=plan(),b=p.buildings[0];b.base=1.5;
 b.walls=[{id:'left',level:'L',from:[0,0],to:[0,10]},{id:'right',level:'L',from:[10,0],to:[10,10]},
  {id:'upper',level:'U',from:[5,0],to:[5,10]}];
 b.openings=[{wall:'left',at:0,width:10,sill:-3,head:7},{wall:'right',at:0,width:10,sill:-3,head:7}];
 assert.equal(crossings(p,[-2,3,0],[12,3,0]),2,'foundation is solid down to footprint ground');
 assert.equal(crossings(p,[-2,3,-2],[12,3,-2]),0,'below the foundation is not a wall');
 b.base=0;b.foundation={mode:'auto',offset_ft:1.5};p.revision=1;
 assert.equal(crossings(p,[-2,3,0],[12,3,0]),2,'automatic foundation uses the same datum');
});
await test('building rotation, position and base; indoor excludes porch',()=>{
 const p=plan(),b=p.buildings[0];b.position=[20,30];b.rotation=90;b.base=3;
 assert.equal(crossings(p,[17,32,7],[17,38,7]),1);assert.equal(isIndoor(p,[17,32,7]),true);assert.equal(isIndoor(p,[17,32,12]),false);assert.equal(isIndoor(p,[0,0,4]),false);
 b.rooms[0].kind='porch';p.revision=1;assert.equal(isIndoor(p,[17,32,7]),false);
});
await test('cache invalidates for plan replacement and revision',()=>{
 const p=plan();assert.equal(crossings(p,[2,3,4],[8,3,4]),1);p.buildings[0].walls=[];p.revision=2;assert.equal(crossings(p,[2,3,4],[8,3,4]),0);
 assert.equal(crossings(plan(),[2,3,4],[8,3,4]),1);
});
finish();
"""
if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': Path(__file__).resolve().parents[1].as_posix()})
    print(output)
    sys.exit(code if code is not None else 1)
