"""Pure CPU coverage raster, executed in Node."""
from twin_live_node_rig import run

DRIVER = r"""
const {coverageBounds,createCoverage,zoneMask,pointInPolygon}=await import(file('static/twin/live/mow_coverage.js'));
const square=[[[0,0],[10,0],[10,10],[0,10]]];
assert.deepEqual(coverageBounds(square,1),{minX:-1,minY:-1,maxX:11,maxY:11});
const bounds=coverageBounds(square,0), c=createCoverage(bounds,100);
assert.equal(c.mask.length,20000);assert.ok(c.mask instanceof Uint8Array);
assert.equal(createCoverage(bounds).mask.length,1024*1024*2);
const cutAt=(x,y)=>c.mask[2*(y*100+x)],headingAt=(x,y)=>c.mask[2*(y*100+x)+1];
assert.deepEqual(c.paint({x:2,y:5},{x:8,y:5},1),{x0:15,y0:45,x1:84,y1:54});
assert.equal(cutAt(50,50),255);assert.equal(cutAt(50,44),0);
assert.equal(cutAt(50,55),0,'capsule is ten texels wide');
assert.equal(c.paint({x:-5,y:-5},{x:-2,y:-2},1),null);
const z=zoneMask(square,bounds,100);assert.ok(z.every(v=>v===1));
assert.equal(c.fraction(z),680/10000,'same fraction as the original one-channel capsule fixture');
const oldFraction=zones=>{let cut=0,total=0;for(let i=0;i<zones.length;i++)if(zones[i]){total++;if(c.mask[2*i])cut++;}return total?cut/total:0;};
assert.equal(c.fraction(z),oldFraction(z),'headings do not count as extra cut texels');
// Adjacent back-and-forth passes bend in opposite directions; repaint is latest-wins.
c.paint({x:8,y:6},{x:2,y:6},1);
assert.equal(cutAt(50,60),255);assert.equal(headingAt(50,50),0);assert.equal(headingAt(50,60),128);
c.paint({x:5,y:6},{x:5,y:6},1);assert.equal(headingAt(50,60),128,'a stationary fix preserves the bend');
c.paint({x:5,y:6},{x:5,y:7},1);assert.equal(headingAt(50,60),64,'latest moving pass overwrites the heading');
c.paint({x:5,y:7},{x:5,y:6},1);assert.equal(headingAt(50,60),191,'negative angles wrap to [0, 2PI)');
assert.equal(c.fraction(z),oldFraction(z));
c.clear();assert.equal(c.fraction(z),0);assert.ok(c.mask.every(v=>v===0));
c.paint({x:0,y:0},{x:0,y:0},1);assert.equal(cutAt(0,0),255);assert.equal(cutAt(0,99),0);assert.equal(headingAt(0,0),0);
const concave=[[[0,0],[10,0],[10,4],[4,4],[4,10],[0,10]]];
const mask=zoneMask(concave,bounds,100);assert.equal(mask[20*100+80],1);
assert.equal(mask[80*100+20],1);assert.equal(mask[80*100+80],0);
assert.equal(mask.reduce((a,b)=>a+b),6400);
assert.equal(c.fraction(mask),20/6400);assert.equal(c.fraction(mask),oldFraction(mask));
assert.equal(c.fraction(new Uint8Array(10000)),0);
// Reference the original per-texel algorithm, including overlap (union, not XOR),
// reversed winding, repeated closing vertices, and edges through texel centres.
const oldZoneMask=(polygons,b,size)=>{
 const mask=new Uint8Array(size*size),dx=(b.maxX-b.minX)/size,dy=(b.maxY-b.minY)/size;
 for(let y=0;y<size;y++)for(let x=0;x<size;x++)
  if(polygons.some(p=>pointInPolygon({x:b.minX+(x+.5)*dx,y:b.minY+(y+.5)*dy},p)))mask[y*size+x]=1;
 return mask;
};
const centred=[[.5,.5],[8.5,.5],[8.5,8.5],[.5,8.5],[.5,.5]];
for(const polygons of [square,concave,[...square,...concave],
 [centred,[[2,2],[6,2],[2,6]]],concave.map(p=>p.slice().reverse()),
 [[[-3,-1],[12,8],[2,12]]],[]]){
 for(const size of [10,31,100])assert.deepEqual(zoneMask(polygons,bounds,size),oldZoneMask(polygons,bounds,size));
}
const large=Array.from({length:3},(_,z)=>Array.from({length:40},(_,i)=>{
 const angle=i*Math.PI/20,r=i%2?8:10;return [z*8+r*Math.cos(angle),r*Math.sin(angle)];
}));
const largeBounds=coverageBounds(large,1);
const started=performance.now(),largeMask=zoneMask(large,largeBounds,1024),elapsed=performance.now()-started;
assert.ok(largeMask.some(Boolean));assert.ok(elapsed<100,`scanline mask took ${elapsed.toFixed(2)} ms (limit 100 ms)`);
console.log(`zoneMask 3 x 40 vertices at 1024: ${elapsed.toFixed(2)} ms`);
console.log('coverage capsule, bounds, dirty rect, clear, fraction, concavity, orientation passed');
"""

if __name__ == '__main__':
    raise SystemExit(run(DRIVER))
