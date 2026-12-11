"""Pure CPU coverage raster, executed in Node."""
from twin_live_node_rig import run

DRIVER = r"""
const {coverageBounds,createCoverage,zoneMask}=await import(file('static/twin/live/mow_coverage.js'));
const square=[[[0,0],[10,0],[10,10],[0,10]]];
assert.deepEqual(coverageBounds(square,1),{minX:-1,minY:-1,maxX:11,maxY:11});
const bounds=coverageBounds(square,0), c=createCoverage(bounds,100);
assert.equal(c.mask.length,10000);assert.ok(c.mask instanceof Uint8Array);
assert.equal(createCoverage(bounds).mask.length,1024*1024);
assert.deepEqual(c.paint({x:2,y:5},{x:8,y:5},1),{x0:15,y0:45,x1:84,y1:54});
assert.equal(c.mask[50*100+50],255);assert.equal(c.mask[44*100+50],0);
assert.equal(c.mask[55*100+50],0,'capsule is ten texels wide');
assert.equal(c.paint({x:-5,y:-5},{x:-2,y:-2},1),null);
const z=zoneMask(square,bounds,100);assert.ok(z.every(v=>v===1));
assert.ok(c.fraction(z)>.06 && c.fraction(z)<.07);
c.clear();assert.equal(c.fraction(z),0);assert.ok(c.mask.every(v=>v===0));
c.paint({x:0,y:0},{x:0,y:0},1);assert.equal(c.mask[0],255);assert.equal(c.mask[99*100],0);
const concave=[[[0,0],[10,0],[10,4],[4,4],[4,10],[0,10]]];
const mask=zoneMask(concave,bounds,100);assert.equal(mask[20*100+80],1);
assert.equal(mask[80*100+20],1);assert.equal(mask[80*100+80],0);
assert.equal(mask.reduce((a,b)=>a+b),6400);
assert.equal(c.fraction(new Uint8Array(10000)),0);
console.log('coverage capsule, bounds, dirty rect, clear, fraction, concavity, orientation passed');
"""

if __name__ == '__main__':
    raise SystemExit(run(DRIVER))
