"""Wall lower bands, opening holes, defaults, overrides and triangle budget."""
import sys
from twin_house_pieces_rig import test

DRIVER = r"""
const p=house(),b=p.buildings[0],wall=b.walls[0],level=b.levels[0];
b.openings=[{id:'win',wall:'w0',kind:'window',at:20,width:4,sill:2,head:7}];
const wallTriangles=t=>[...new Set(t.pieces.get('b:w0'))].reduce((n,o)=>n+o.userData.snapRanges
  .filter(r=>r.pieceId==='w0').reduce((n,r)=>n+r.count/3,0),0);
const original=await build(p),count=wallTriangles(original);
const lower={height_ft:4,material:{id:'porch_brick',color:'#a12828'}};
level.materials={cladding_split:lower};
assert.deepEqual(detail.lowerCladding(wall,level),lower);
wall.cladding_split={...lower,height_ft:3};assert.equal(detail.lowerCladding(wall,level).height_ft,3);
wall.cladding_split=null;assert.equal(detail.lowerCladding(wall,level),null);
delete wall.cladding_split;
const t=await build(p);
const parts=t.pieces.get('b:w0'),lowerParts=parts.filter(o=>o.material.color?.getHexString()==='a12828');
assert.ok(lowerParts.length,'lower material emitted');
let split=false;
for(const o of lowerParts){const pos=o.geometry.attributes.position;for(const r of o.userData.snapRanges.filter(r=>r.pieceId==='w0'))for(let i=r.start;i<r.start+r.count;i++){assert.ok(pos.getY(i)<=4+1e-5);if(Math.abs(pos.getY(i)-4)<1e-5)split=true;}}
assert.ok(split,'correct split height');
// No exterior triangle in either material spans the window hole.
for(const o of parts){const pos=o.geometry.attributes.position,n=o.geometry.attributes.normal;for(const r of o.userData.snapRanges.filter(r=>r.pieceId==='w0'))for(let i=r.start;i<r.start+r.count;i+=3){
  if(Math.abs(n.getZ(i))<.9)continue;
  const x=(pos.getX(i)+pos.getX(i+1)+pos.getX(i+2))/3,y=(pos.getY(i)+pos.getY(i+1)+pos.getY(i+2))/3;
  assert.ok(!(x>18&&x<22&&y>2&&y<7),'window hole remains open');
}}
// Budget is measured on one outside wall with the crossing window; keep all
// other walls unsplit so the added band is the tested variable.
for(const w of b.walls.slice(1))w.cladding_split=null;
const one=await build(p);assert.ok(wallTriangles(one)<=count*1.1,`${wallTriangles(one)} vs ${count}`);
console.log(`PASS lower band height/material, crossing window, defaults/override/null; wall triangles ${count}->${wallTriangles(one)}`);
"""
if __name__ == '__main__':
    sys.exit(test(DRIVER))
