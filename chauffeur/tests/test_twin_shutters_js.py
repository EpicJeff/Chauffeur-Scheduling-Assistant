"""Window shutters: casing placement, tier detail, real generator and batch fields."""
import sys
from twin_house_pieces_rig import test

DRIVER = r"""
window.twinObjectSchema=JSON.parse(readFileSync(new URL(file('static/twin/object_schema.json'))));
const h={kind:'window',u0:4,u1:8,v0:2,v1:7,shutters:{style:'panel'}};
const q=detail.shutterBoxes(h);assert.equal(q.length,2);
near(q[0].u+q[0].w/2,4-.345);near(q[1].u-q[1].w/2,8+.345);
near(q[0].h,5.66);near(q[0].w,2);
assert.equal(detail.shutterBoxes({...h,kind:'door'}).length,0);
assert.equal(detail.shutterBoxes({...h,shutters:{style:'louvred'}}).length,2);
assert.ok(detail.shutterParts({...h,shutters:{style:'louvred'}},{tier:'high'})[0].geometry.attributes.position.count>72);
const left={...h,u0:.4,u1:4.4},right={...h,u0:15.6,u1:19.6};
for(const opening of [left,right]) {
  const boxes=detail.shutterBoxes(opening,{start:0,end:20,high:true});
  assert.equal(boxes.length,1,'side without clearance is dropped');
  for(const q of boxes)assert.ok(q.u-q.w/2>=0 && q.u+q.w/2<=20,'inside wall ends');
}
const close={kind:'door',u0:8.8,u1:12,v0:0,v1:8};
const crowded=detail.shutterBoxes(h,{start:0,end:20,neighbours:[h,close],high:true});
assert.ok(crowded.length);
for(const q of crowded)assert.ok(q.u+q.w/2<=close.u0-.345,'neighbour casing stays clear');
const touching={...close,u0:8.7};
assert.equal(detail.shutterBoxes(h,{end:20,neighbours:[touching]}).length,1,'too narrow at neighbour drops that side');
for(const gap of [1,4])for(const high of [false,true]) {
  const a={...h,u0:7,u1:10,shutters:{style:'louvred'}},b={...a,u0:10+gap,u1:13+gap};
  const aBoxes=detail.shutterBoxes(a,{neighbours:[a,b],high});
  const bBoxes=detail.shutterBoxes(b,{neighbours:[a,b],high});
  for(const left of aBoxes)for(const right of bBoxes)
    assert.ok(left.u+left.w/2<=right.u-right.w/2+1e-8,`paired shutters stay disjoint at gap ${gap}`);
  if(gap===1) {
    assert.ok(!aBoxes.some(q=>q.u>10),'tight pair drops the left inner sliver');
    assert.ok(!bBoxes.some(q=>q.u<11),'tight pair drops the right inner sliver');
  }
  if(gap===4) {
    assert.ok(aBoxes.some(q=>q.u>10),'left window retains inner shutter');
    assert.ok(bBoxes.some(q=>q.u<14),'right window retains inner shutter');
  }
}

// Bahama has no side shutters: it consumes only its casing clearance, on either side.
for(const side of [-1,1]) {
  const other={...h,u0:side<0?.3:10,u1:side<0?2:12,shutters:{style:'bahama'}};
  const boxes=detail.shutterBoxes(h,{neighbours:[other]});
  const plain=detail.shutterBoxes(h,{neighbours:[{...other,shutters:null}]});
  assert.deepEqual(boxes,plain);
  assert.ok(boxes.some(q=>side*(q.u-6)>0),'side beside Bahama retains a useful shutter');
}

const {atlasMesh}=await import(file('static/twin/bake/atlas.js'));
function excluded(g) {
  assert.equal(g.userData.bakeExcluded,true);
  const m=new THREE.Mesh(g,new THREE.MeshStandardMaterial());m.userData.merged=true;
  assert.equal(atlasMesh(m),false,'shutters never enter the atlas even when merged');
}
const sample={...h,u1:7};
const triangleCounts={};
for(const style of ['louvred','panel','flat_panel','board_batten','bahama']) {
  triangleCounts[style]={};
  for(const tier of ['high','medium','low']) {
    const opening={...sample,shutters:{style}};
    const parts=detail.shutterParts(opening,{tier});
    assert.equal(parts.length,1,`${style}/${tier} merges by part`);
    const g=parts[0].geometry,pos=g.attributes.position;
    excluded(g);
    const count=(g.index?.count??pos.count)/3;triangleCounts[style][tier]=count;
    assert.ok(count>0);
    if(tier==='low')assert.equal(count,style==='bahama'?12:24);
    if(style==='louvred')assert.ok(count<=({high:1000,medium:450,low:24})[tier]);
    g.computeBoundingBox();
    assert.ok(g.boundingBox.min.z>=-1e-5,`${style}/${tier} never goes behind the wall`);
    if(style!=='bahama') {near(g.boundingBox.min.z,0);assert.ok(g.boundingBox.max.z<=1.25/12+1/12+1e-5);}
    if(style==='louvred')assert.ok(g.boundingBox.max.z<=1.25/12+1e-5,'slats fit within the frame depth');
    const dogs=detail.shutterParts({...opening,shutters:{style,dogs:true}},{tier}).filter(p=>p.part==='shutter_hardware');
    assert.equal(dogs.length,tier==='low'||style==='bahama'?0:1);
    for(const {geometry:g} of dogs){excluded(g);assert.ok((g.index?.count??g.attributes.position.count)/3<=200);}
    if(style==='bahama'&&tier!=='low') {
      // Arms are the final two boxes: all four rear corners at z=0,
      // no vertical run, anchored on the side casings near the panel ends.
      for(let arm=0;arm<2;arm++) {
        const pts=Array.from({length:36},(_,j)=>new THREE.Vector3().fromBufferAttribute(pos,pos.count-72+arm*36+j));
        const bounds=new THREE.Box3().setFromPoints(pts);
        near(bounds.min.z,0);near(bounds.max.y-bounds.min.y,.75/12);
        near((bounds.min.x+bounds.max.x)/2,arm===0?sample.u0-.165:sample.u1+.165);
      }
    }
    // Box UVs measure physical feet on all tiers, including tilted louvres.
    // Raised-panel bevels intentionally use planar projected UVs.
    {
      const uv=g.attributes.uv;
      for(let i=0;i<pos.count;i+=3)for(const j of [1,2]) {
        const nz=Math.abs(g.attributes.normal.getZ(i));
        if(style==='panel' && nz>1e-5 && nz<.99999)continue;
        const a=new THREE.Vector3().fromBufferAttribute(pos,i),b=new THREE.Vector3().fromBufferAttribute(pos,i+j);
        near(a.distanceTo(b),Math.hypot(uv.getX(i+j)-uv.getX(i),uv.getY(i+j)-uv.getY(i)),'box UV density');
      }
    }
  }
}
assert.equal(triangleCounts.panel.medium,triangleCounts.panel.high,'both tiers share the open-backed frustum');
console.log('TRIANGLES '+JSON.stringify(triangleCounts));
const bahama=detail.shutterBoxes({...sample,shutters:{style:'bahama'}});
assert.equal(bahama.length,1);near(bahama[0].w,3.69);near(bahama[0].h,1.75);near(bahama[0].v+bahama[0].h/2,7.345);
for(const panels of [1,3]) {
  const boxes=detail.shutterBoxes({...h,panels,shutters:{style:'panel',width_ft:3}});
  for(const box of boxes)near(box.w,panels===1?3:4/3);
}
const packageBoxes=detail.shutterBoxes({...h,u1:12,panels:3,unit_widths:[1.5,4,2.5],shutters:{style:'panel',width_ft:4}});
assert.deepEqual(packageBoxes.map(b=>b.w),[1.5,2.5]);
const p=house(),b=p.buildings[0];

b.openings=[6,20,34].map((at,i)=>({id:'win'+i,kind:'window',wall:'w0',at,width:3,sill:2,head:7,shutters:{style:'panel',width_ft:1.25,dogs:true}}));
const t=await build(p);for(const o of b.openings)assert.ok(t.pieces.get('b:'+o.id).some(m=>m.userData.snapRanges?.some(r=>r.pieceId===o.id&&r.part==='shutter')));
for(const o of b.openings)assert.ok(t.pieces.get('b:'+o.id).some(m=>m.userData.snapRanges?.some(r=>r.pieceId===o.id&&r.part==='shutter_hardware')));
for(const o of b.openings)for(const m of new Set(t.pieces.get('b:'+o.id))) {
 const pos=m.geometry.attributes.position;
 for(const r of m.userData.snapRanges||[])if(r.pieceId===o.id&&r.part==='casing')for(let i=r.start;i<r.start+r.count;i++)
   assert.ok(pos.getX(i)>=o.at-o.width/2-.345-1e-5&&pos.getX(i)<=o.at+o.width/2+.345+1e-5,'casing ends at shutter inner edges');
}
// The actual batch receiver set, including its geometry and material, is tier invariant.
const {keyInputs}=await import(file('static/twin/bake/key_inputs.js'));
const plainStamp=keyInputs({plan:house()}).generator;
assert.equal(keyInputs({plan:p}).generator,plainStamp+'+shutters-1');
const nonWindow=house();nonWindow.buildings[0].openings=[{kind:'door',shutters:{style:'panel'}}];
assert.equal(keyInputs({plan:nonWindow}).generator,plainStamp);
const ghostWindow=structuredClone(p);ghostWindow.buildings[0].openings.forEach(o=>o.state='ghost');
assert.equal(keyInputs({plan:ghostWindow}).generator,plainStamp);
let receiverBaseline;
for(const tier of ['high','medium','low']) {
  const fixture=house();
  fixture.buildings[0].openings=['louvred','panel','flat_panel','board_batten','bahama'].map((style,i)=>
    ({id:'tier'+i,kind:'window',wall:i%2?'w2':'w0',at:5+i*6,width:3,sill:2,head:7,shutters:{style,dogs:true}}));
  const built=buildTwin(fixture,kit,tier,{viewing:true});await built.ready;
  const receivers=[];let shutters=0;
  built.root.traverse(m=>{
    if(!m.isMesh)return;
    if(m.userData.snapRanges?.some(r=>['shutter','shutter_hardware'].includes(r.part))) {
      excluded(m.geometry);assert.equal(atlasMesh(m),false);shutters++;
    }
    if(atlasMesh(m))receivers.push(JSON.stringify([m.material.name,m.layers.mask,
      [...m.geometry.attributes.position.array],[...m.geometry.attributes.normal.array],
      [...m.geometry.attributes.uv.array],m.geometry.index?[...m.geometry.index.array]:null]));
  });
  assert.ok(shutters&&receivers.length);
  receivers.sort();
  if(receiverBaseline)assert.deepEqual(receivers,receiverBaseline,`${tier} atlas receivers match High`);
  else receiverBaseline=receivers;
}

// Medium quads face outward after wall reflection and the Bahama tilt;
// triangle winding agrees with their normals, and their lower edge sits out.
for(const style of ['louvred','bahama']) {
  const fixture=house();
  const reversed=fixture.buildings[0].walls.find(w=>w.id==='w2');
  [reversed.from,reversed.to]=[reversed.to,reversed.from];
  fixture.buildings[0].openings=['w0','w2'].map((wall,i)=>
    ({id:'slope'+i,kind:'window',wall,at:10,width:3,sill:2,head:7,shutters:{style}}));
  const built=buildTwin(fixture,kit,'medium',{viewing:true});await built.ready;
  for(const [i,o] of fixture.buildings[0].openings.entries()) {
    let slats=0;
    const expectedY=Math.sin((style==='bahama'?50:30)*Math.PI/180),sign=i===0?1:-1;
    for(const m of new Set(built.pieces.get('b:'+o.id))) {
      const {position:pos,normal:n}=m.geometry.attributes;
      for(const r of m.userData.snapRanges||[])if(r.pieceId===o.id&&r.part==='shutter')for(let k=r.start;k<r.start+r.count;k+=3) {
        if(Math.abs(n.getY(k)-expectedY)>1e-5)continue;
        slats++;assert.ok(sign*n.getZ(k)>.6,'outward on either wall');
        const pts=[0,1,2].map(j=>new THREE.Vector3().fromBufferAttribute(pos,k+j));
        assert.ok(pts[1].clone().sub(pts[0]).cross(pts[2].clone().sub(pts[0])).dot(new THREE.Vector3().fromBufferAttribute(n,k))>0,'front winding');
        const sorted=pts.sort((a,b)=>a.y-b.y);
        assert.ok(sign*sorted[0].z>sign*sorted[2].z,'lower edge points outward');
      }
    }
    assert.ok(slats>0,`${style} slats checked on ${o.wall}`);
  }
  // Undo only the Bahama placement: its slats still lie inside [0,T].
  for(const tier of ['high','medium']) {
    const g=detail.shutterParts({...sample,shutters:{style}},{tier})[0].geometry;
    const pts=g.attributes.position,top=sample.v1+.345;
    const end=style==='bahama'?pts.count-72:pts.count;
    for(let k=0;k<end;k++) {
      const v=new THREE.Vector3().fromBufferAttribute(pts,k);
      if(style==='bahama')v.sub(new THREE.Vector3(0,top,.12)).applyAxisAngle(new THREE.Vector3(1,0,0),20*Math.PI/180);
      assert.ok(v.z>=-1e-5&&v.z<=1.25/12+1e-5,'all slat/frame vertices fit before tilt');
    }
  }
}
const {selectionFields}=await import(file('static/twin/editor/selection_fields.js'));
const fields=selectionFields(p,b.openings.map(o=>({kind:'opening',buildingId:'b',pieceId:o.id})));
const row=fields.find(r=>r.key==='house.shutters');assert.ok(row);assert.equal(row.operations('louvred').length,3);
assert.ok(row.operations('louvred').every(o=>o.field==='shutters'&&o.value.style==='louvred'&&o.value.width_ft===1.25&&o.value.dogs===true));

assert.equal(row.choices.length,6);
const widthRow=fields.find(r=>r.key==='house.shutter_width');assert.ok(widthRow);
assert.equal(widthRow.step,'any');
assert.ok(widthRow.operations(widthRow.parse('0')).every(op=>op.value.width_ft===null&&op.value.dogs===true));
for(const bad of ['0.5','5','NaN',''])assert.throws(()=>widthRow.parse(bad));
const dogRow=fields.find(r=>r.key==='house.shutter_dogs');assert.ok(dogRow);
assert.ok(dogRow.operations(false).every(op=>op.value.dogs===false&&op.value.width_ft===1.25));
const {materialLines}=await import(file('static/twin/editor/library.js'));
for(const shutters of [null,{style:'panel'},{style:'panel',dogs:true},{style:'bahama',dogs:true}]) {
 const labels=materialLines({kind:'opening',building:b,piece:{...b.openings[0],shutters}},p,kit).map(r=>r.label);
 assert.deepEqual(labels,['Frame','Casing','Pane',...(shutters?['Shutters']:[]),...(shutters?.dogs&&shutters.style!=='bahama'?['Shutter hardware']:[])]);
}
const {drawSelectionCard}=await import(file('static/twin/editor/selection_card.js'));
const shell=document.createElement('div');shell.className='editor-shell';document.body.append(shell);
const card=document.createElement('div');
globalThis.fetch=async()=>new Response('[]'); // Imported model choices stay offline.
drawSelectionCard(card,{refs:b.openings.map(o=>({kind:'opening',buildingId:'b',pieceId:o.id})),
 getPlan:()=>p,getKit:()=>kit,canEdit:()=>true,selectionStore:{clear(){},kinds:()=>new Set(['opening'])},ownSlot(){},report:e=>{throw e;}});
const widthInput=[...card.querySelectorAll('input')].find(n=>n.step==='any'&&n.max==='4');
assert.ok(widthInput);assert.equal(widthInput.type,'number');assert.equal(widthInput.value,'1.25');
const bahamaPlan=structuredClone(p);bahamaPlan.buildings[0].openings.forEach(o=>o.shutters.style='bahama');
assert.ok(!selectionFields(bahamaPlan,b.openings.map(o=>({kind:'opening',buildingId:'b',pieceId:o.id}))).some(r=>r.key==='house.shutter_dogs'));
assert.ok(!selectionFields(bahamaPlan,b.openings.map(o=>({kind:'opening',buildingId:'b',pieceId:o.id}))).some(r=>r.key==='house.shutter_width'));
b.openings.forEach((o,i)=>{o.shutters.width_ft=1+i/4;o.shutters.dogs=i!==1;});
const mixed=selectionFields(p,b.openings.map(o=>({kind:'opening',buildingId:'b',pieceId:o.id})));
for(const op of mixed.find(r=>r.key==='house.shutters').operations('board_batten')) {
 const original=b.openings.find(o=>o.id===(op.id||op.piece));
 assert.equal(op.value.width_ft,original.shutters.width_ft);assert.equal(op.value.dogs,original.shutters.dogs);
}
const {housePieceFields}=await import(file('static/twin/editor/house_piece_fields.js'));
for(const shutters of [null,undefined]) {
 const rows=[];housePieceFields({kind:'opening',building:b,piece:{kind:'window',shutters}},(...args)=>rows.push(args),()=>{});
 assert.deepEqual(rows.map(r=>r[0]),['house.transom','house.shutters']);
}
const bounded=house(),bb=bounded.buildings[0];
bb.openings=[{id:'edge',kind:'window',wall:'w2',at:2.4,width:4,sill:2,head:7,shutters:{style:'panel'}},
  {id:'crowded',kind:'window',wall:'w0',at:6,width:4,sill:2,head:7,shutters:{style:'louvred'}},
  {id:'door',kind:'door',wall:'w0',at:10.4,width:3.2,sill:0,head:8}];
const boundedTwin=await build(bounded);
// Exterior walls without an explicit footprint put their outer face on the wall line.
let checked=0;const mountBacks={edge:Infinity,crowded:Infinity};
for(const id of ['edge','crowded'])for(const mesh of new Set(boundedTwin.pieces.get('b:'+id))) {
  const pos=mesh.geometry.attributes.position;
  for(const range of mesh.userData.snapRanges || [])if(range.pieceId===id && range.part==='shutter') {
    checked++;
    for(let i=range.start;i<range.start+range.count;i++) {
      const depth=id==='edge'?-pos.getZ(i)-30:pos.getZ(i);
      mountBacks[id]=Math.min(mountBacks[id],depth);
      assert.ok(depth>=-1e-5&&depth<=1.25/12+1/12+1e-5,`shutter mounted on exterior wall face on either winding: ${id} ${depth} (${pos.getZ(i)})`);
      assert.ok(pos.getX(i)>=-1e-5 && pos.getX(i)<=40+1e-5,'rendered shutter stays on wall');
      if(id==='crowded')assert.ok(pos.getX(i)<=8.455+1e-5,'rendered shutter stays clear of neighbouring casing');
    }
  }
}
for(const depth of Object.values(mountBacks))near(depth,0);
assert.ok(checked>=2,'both bounded windows render shutters');
// Test panel triangles against the actual .18-centred/.33-wide casing solids.
// Bahama arms intentionally meet the side casings; test the panel separately.
const neighbours=[{...h,u0:0,u1:2.4,shutters:null},{...h,u0:8.6,u1:11.6,shutters:null}];
function casings(o) {
  const boxes=[];
  for(const x of [o.u0-.18,o.u1+.18])boxes.push(new THREE.Box3(
    new THREE.Vector3(x-.165,o.v0-.33,0),new THREE.Vector3(x+.165,o.v1+.33,.12)));
  for(const y of [o.v0-.18,o.v1+.18])boxes.push(new THREE.Box3(
    new THREE.Vector3(o.u0-.33,y-.165,0),new THREE.Vector3(o.u1+.33,y+.165,.12)));
  return boxes;
}
for(const style of ['louvred','panel','flat_panel','board_batten','bahama'])for(const tier of ['high','medium','low']) {
  const opening={...sample,shutters:{style}},g=detail.shutterParts(opening,{tier,neighbours})[0].geometry;
  const pos=g.attributes.position,end=pos.count-(style==='bahama'&&tier!=='low'?72:0);
  for(let i=0;i<end;i+=3) {
    const tri=new THREE.Box3().setFromPoints([0,1,2].map(j=>new THREE.Vector3().fromBufferAttribute(pos,i+j)));
    for(const casing of [opening,...neighbours].flatMap(casings))
      assert.ok(['x','y','z'].some(a=>tri.max[a]<=casing.min[a]+1e-5||tri.min[a]>=casing.max[a]-1e-5),`${style}/${tier} panel clears own and neighbouring casings`);
  }
}
console.log('PASS shutter placement, full casing height, louvring tier, real generator, three-window field batch');
"""
if __name__ == '__main__':
    sys.exit(test(DRIVER))
