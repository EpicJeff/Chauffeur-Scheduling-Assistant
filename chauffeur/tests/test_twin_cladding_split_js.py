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
// The exterior face of a short wall bounded by mitres. Each end has a
// zero-area triangle from the corner cut, sharing a vertex with the wall.
function checkMitredBands(positions, minArea=0) {
  const mitredFace=new THREE.BufferGeometry();
  mitredFace.setAttribute('position',new THREE.Float32BufferAttribute(positions,3));
  mitredFace.computeVertexNormals();
  const mitredBands=detail.splitCladdingFace(mitredFace,4);
  assert.ok(mitredBands.every(Boolean),'both cladding bands must be built');
  for(const band of mitredBands) {
    const {position,normal}=band.attributes;
    const point=i=>new THREE.Vector3().fromBufferAttribute(position,i);
    for(let i=0;i<position.count;i+=3) {
      const winding=point(i+1).sub(point(i)).cross(point(i+2).sub(point(i)));
      if(winding.length()/2<=minArea)continue;
      winding.normalize();
      for(let j=i;j<i+3;j++) {
        const n=new THREE.Vector3().fromBufferAttribute(normal,j);
        near(n.length(),1,'mitred wall normal must be unit length');
        near(n.dot(winding),1,'mitred wall normal must agree with winding');
      }
    }
  }
}
const wallFace=[0,0,0,  3,0,0,  3,8,0,  0,0,0,  3,8,0,  0,8,0];
checkMitredBands([...wallFace, 0,0,0,  0,0,0,  0,8,0,  3,0,0,  3,8,0,  3,8,0]);
console.log('PASS short mitred wall cladding normals');
const sliver=[0,0,0,  0,8,0,  -1e-6,8,1e-6];
const failures=[];
for(const [order,positions] of [['first',[...sliver,...wallFace]],['last',[...wallFace,...sliver]]]) {
  try {
    checkMitredBands(positions,1e-4);
    console.log('PASS unit-normal mitre sliver '+order);
  } catch(error) {failures.push(order+': '+error.message);}
}
assert.deepEqual(failures,[]);
const {drawHousePieceSlots,housePieceFields}=await import(file('static/twin/editor/house_piece_fields.js'));
const {idleLibrary}=await import(file('static/twin/editor/slot_row.js'));
const host=document.createElement('section'),saved=[];
function slot() {
  host.replaceChildren();
  drawHousePieceSlots(host,{kind:'wall',piece:wall,building:b},{library:idleLibrary,canEdit:()=>true,save:(...args)=>saved.push(args),ownSlot(){}});
  return host.querySelector('[data-slot-name]').textContent;
}
level.materials.cladding_split={height_ft:3,material:{id:'porch_brick'}};
assert.equal(slot(),'Porch brick, 3 ft (floor default)');
assert.equal(host.querySelector('[data-slot-reset]'),null,'no reset while inheriting');
host.querySelector('[data-slot-clear]').click();await new Promise(r=>setTimeout(r,0));
assert.deepEqual(saved.pop(),['cladding_split',null],'Clear opts out');
wall.cladding_split=null;assert.equal(slot(),'None');
host.querySelector('[data-slot-reset]').click();await new Promise(r=>setTimeout(r,0));
assert.deepEqual(saved.pop(),['cladding_split',{inherit:true}],'Use floor default removes override');
wall.cladding_split={height_ft:4,material:{id:'porch_brick'}};
assert.equal(slot(),'Porch brick, 4 ft');
assert.ok(host.querySelector('[data-slot-reset]'));
delete wall.cladding_split;
const fields=[];housePieceFields({kind:'wall',piece:wall,building:b},(...args)=>fields.push(args),()=>{});
assert.equal(fields.find(f=>f[0]==='house.cladding_height')[2],3,'inherited height is editable');
const {createCards}=await import(file('static/twin/editor/cards.js'));
const cardHost=document.createElement('section');cardHost.id='piece-card';document.body.append(cardHost);
const cards=createCards({getPlan:()=>p,getKit:()=>kit,getLabel:()=>'',canEdit:()=>true,edit(){},op:async()=>{},select(){},ask(){}});
const selection={pieceId:wall.id,buildingId:b.id};cards.draw(selection);
assert.ok(cardHost.textContent.includes('Porch brick, 3 ft (floor default)'));
wall.cladding_split=null;cards.draw(selection);
assert.equal(cardHost.querySelector('[data-library-slot="Lower cladding"] [data-slot-name]').textContent,'None','external opt-out redraws');
assert.ok(cardHost.querySelector('[data-slot-reset]'));
delete wall.cladding_split;cards.draw(selection);
assert.equal(cardHost.querySelector('[data-library-slot="Lower cladding"] [data-slot-name]').textContent,'Porch brick, 3 ft (floor default)','undo restores inherited card');
level.materials.cladding_split.height_ft=5;cards.draw(selection);
assert.ok(cardHost.textContent.includes('Porch brick, 5 ft (floor default)'),'floor default edit refreshes wall card');
cards.dispose();
console.log(`PASS lower band height/material, crossing window, defaults/override/null; wall triangles ${count}->${wallTriangles(one)}`);
"""
if __name__ == '__main__':
    sys.exit(test(DRIVER))
