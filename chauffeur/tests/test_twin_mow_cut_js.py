"""Site-wide cut texture lifecycle and fade, executed in Node with real THREE."""
from twin_live_node_rig import run

DRIVER = r"""
const {mowCutUniforms:u,siteCutSize,createSiteCut,cutFade}=await import(file('static/twin/live/mow_cut.js'));
const {coverageBounds}=await import(file('static/twin/live/mow_coverage.js'));
const lot=[[0,0],[100,0],[100,60],[0,60]];
assert.equal(siteCutSize(coverageBounds([lot],2)),416);
assert.equal(siteCutSize({minX:0,minY:0,maxX:404,maxY:64}),1024);
for(const span of [0,.01,.51]){const size=siteCutSize({minX:0,minY:0,maxX:span,maxY:span});assert.ok(size>=2);assert.equal(size%2,0);}
const wrappers=[u.mowCut,u.mowCutXform,u.mowCutFade],zero=u.mowCut.value;
assert.ok(zero.isDataTexture);assert.equal(zero.image.width,1);assert.equal(zero.image.height,1);
assert.deepEqual(zero.image.data,new Uint8Array(2));assert.equal(zero.format,THREE.RGFormat);
assert.equal(zero.type,THREE.UnsignedByteType);assert.equal(zero.internalFormat,'RG8');
assert.equal(zero.minFilter,THREE.NearestFilter);assert.equal(zero.magFilter,THREE.NearestFilter);assert.ok(zero.version>0);
assert.equal(u.mowCutFade.value,0);
const c=createSiteCut(lot);assert.equal(c.size,416);assert.equal(u.mowCut.value,zero);
c.flush(0);c.clear();assert.equal(u.mowCut.value,zero,'clear and flush allocate nothing');
assert.equal(c.paint({x:-20,y:-20},{x:-10,y:-10},1),null);assert.equal(u.mowCut.value,zero);
c.paint({x:5,y:5},{x:5,y:15},2);
const texture=u.mowCut.value;assert.notEqual(texture,zero);assert.ok(texture.isDataTexture);
assert.equal(texture.image.width,c.size);assert.equal(texture.image.height,c.size);assert.equal(texture.image.data,c.coverage.mask);
assert.equal(texture.format,THREE.RGFormat);assert.equal(texture.type,THREE.UnsignedByteType);assert.equal(texture.internalFormat,'RG8');
assert.equal(texture.minFilter,THREE.LinearFilter);assert.equal(texture.magFilter,THREE.LinearFilter);
assert.equal(texture.generateMipmaps,false);assert.equal(texture.flipY,false);
assert.deepEqual(u.mowCutXform.value.toArray(),[-2,-2,1/104,1/64]);
const b=c.bounds,index=2*(Math.floor((10-b.minY)/(b.maxY-b.minY)*c.size)*c.size+Math.floor((5-b.minX)/(b.maxX-b.minX)*c.size));
assert.equal(c.coverage.mask[index],255);assert.equal(c.coverage.mask[index+1],64);
c.flush(0);const version=texture.version;assert.ok(version>0);
c.paint({x:5,y:15},{x:10,y:15},2);c.flush(499);assert.equal(texture.version,version);
c.flush(500);assert.equal(texture.version,version+1);c.flush(1000);assert.equal(texture.version,version+1,'clean flush does not upload');
c.clear();assert.ok(c.coverage.mask.every(v=>v===0));c.flush(999);assert.equal(texture.version,version+1);
c.flush(1000);assert.equal(texture.version,version+2);
c.setFade(.75);assert.equal(u.mowCutFade.value,.75);c.setFade(-1);assert.equal(u.mowCutFade.value,0);c.setFade(2);assert.equal(u.mowCutFade.value,1);
const now=Date.parse('2026-12-10T12:00:00Z');
assert.equal(cutFade(null,now),0);assert.equal(cutFade({end:null},now),1);
assert.equal(cutFade({end:'2026-12-10T00:00:00Z'},now),.5);
assert.equal(cutFade({end:'2026-12-09T11:00:00Z'},now),0);assert.equal(cutFade({end:'2026-12-11T00:00:00Z'},now),1);
let disposed=0;texture.addEventListener('dispose',()=>disposed++);c.dispose();c.dispose();assert.equal(disposed,1);
assert.equal(u.mowCut.value,zero);assert.equal(u.mowCutFade.value,0);assert.deepEqual(u.mowCutXform.value.toArray(),[0,0,1,1]);
assert.deepEqual([u.mowCut,u.mowCutXform,u.mowCutFade],wrappers);
for(let i=0;i<wrappers.length;i++)assert.equal([u.mowCut,u.mowCutXform,u.mowCutFade][i],wrappers[i]);
assert.equal((await import(file('static/twin/live/mow_cut.js'))).mowCutUniforms,u);
console.log('site cut sizing, lazy RG8 paint, heading, throttled upload, clear, fade and disposal passed');
"""

if __name__ == '__main__':
    raise SystemExit(run(DRIVER))
