"""Window shutters: casing placement, tier detail, real generator and batch fields."""
import sys
from twin_house_pieces_rig import test

DRIVER = r"""
window.twinObjectSchema=JSON.parse(readFileSync(new URL(file('static/twin/object_schema.json'))));
const h={kind:'window',u0:4,u1:8,v0:2,v1:7,shutters:{style:'panel'}};
const q=detail.shutterBoxes(h);assert.equal(q.length,2);
near(q[0].u+q[0].w/2,4-.33);near(q[1].u-q[1].w/2,8+.33);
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
for(const q of crowded)assert.ok(q.u+q.w/2<=close.u0-.33,'neighbour casing stays clear');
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

const sample={...h,u1:7};
const triangleCounts={};
for(const style of ['louvred','panel','flat_panel','board_batten','bahama']) {
  triangleCounts[style]={};
  for(const tier of ['high','medium','low']) {
    const opening={...sample,shutters:{style}};
    const parts=detail.shutterParts(opening,{tier});
    assert.equal(parts.length,1,`${style}/${tier} merges by part`);
    const g=parts[0].geometry,pos=g.attributes.position;
    const count=(g.index?.count??pos.count)/3;triangleCounts[style][tier]=count;
    assert.ok(count>0);
    if(tier==='low')assert.equal(count,style==='bahama'?12:24);
    if(style==='louvred')assert.ok(count<=({high:1000,medium:450,low:24})[tier]);
    g.computeBoundingBox();
    if(style!=='bahama') {near(g.boundingBox.min.z,0);assert.ok(g.boundingBox.max.z<=1.25/12+1/12+1e-5);}
    const dogs=detail.shutterParts({...opening,shutters:{style,dogs:true}},{tier}).filter(p=>p.part==='shutter_hardware');
    assert.equal(dogs.length,tier==='low'||style==='bahama'?0:1);
    for(const {geometry:g} of dogs)assert.ok((g.index?.count??g.attributes.position.count)/3<=200);
  }
}
console.log('TRIANGLES '+JSON.stringify(triangleCounts));
const bahama=detail.shutterBoxes({...sample,shutters:{style:'bahama'}});
assert.equal(bahama.length,1);near(bahama[0].w,3.66);near(bahama[0].h,1.75);near(bahama[0].v+bahama[0].h/2,7.33);
for(const panels of [1,3]) {
  const boxes=detail.shutterBoxes({...h,panels,shutters:{style:'panel',width_ft:3}});
  for(const box of boxes)near(box.w,panels===1?3:4/3);
}
const p=house(),b=p.buildings[0];

b.openings=[6,20,34].map((at,i)=>({id:'win'+i,kind:'window',wall:'w0',at,width:3,sill:2,head:7,shutters:{style:'panel',width_ft:1.25,dogs:true}}));
const t=await build(p);for(const o of b.openings)assert.ok(t.pieces.get('b:'+o.id).some(m=>m.userData.snapRanges?.some(r=>r.pieceId===o.id&&r.part==='shutter')));
for(const o of b.openings)assert.ok(t.pieces.get('b:'+o.id).some(m=>m.userData.snapRanges?.some(r=>r.pieceId===o.id&&r.part==='shutter_hardware')));
for(const o of b.openings)for(const m of new Set(t.pieces.get('b:'+o.id))) {
 const pos=m.geometry.attributes.position;
 for(const r of m.userData.snapRanges||[])if(r.pieceId===o.id&&r.part==='casing')for(let i=r.start;i<r.start+r.count;i++)
   assert.ok(pos.getX(i)>=o.at-o.width/2-.33-1e-5&&pos.getX(i)<=o.at+o.width/2+.33+1e-5,'casing ends at shutter inner edges');
}
const {selectionFields}=await import(file('static/twin/editor/selection_fields.js'));
const fields=selectionFields(p,b.openings.map(o=>({kind:'opening',buildingId:'b',pieceId:o.id})));
const row=fields.find(r=>r.key==='house.shutters');assert.ok(row);assert.equal(row.operations('louvred').length,3);
assert.ok(row.operations('louvred').every(o=>o.field==='shutters'&&o.value.style==='louvred'&&o.value.width_ft===1.25&&o.value.dogs===true));

assert.equal(row.choices.length,6);
const widthRow=fields.find(r=>r.key==='house.shutter_width');assert.ok(widthRow);
assert.ok(widthRow.operations(widthRow.parse('0')).every(op=>op.value.width_ft===null&&op.value.dogs===true));
for(const bad of ['0.5','5','NaN',''])assert.throws(()=>widthRow.parse(bad));
const dogRow=fields.find(r=>r.key==='house.shutter_dogs');assert.ok(dogRow);
assert.ok(dogRow.operations(false).every(op=>op.value.dogs===false&&op.value.width_ft===1.25));
const {materialLines}=await import(file('static/twin/editor/library.js'));
for(const shutters of [null,{style:'panel'},{style:'panel',dogs:true}]) {
 const labels=materialLines({kind:'opening',building:b,piece:{...b.openings[0],shutters}},p,kit).map(r=>r.label);
 assert.deepEqual(labels,['Frame','Casing','Pane',...(shutters?['Shutters']:[]),...(shutters?.dogs?['Shutter hardware']:[])]);
}
b.openings.forEach((o,i)=>{o.shutters.width_ft=1+i/4;o.shutters.dogs=i!==1;});
const mixed=selectionFields(p,b.openings.map(o=>({kind:'opening',buildingId:'b',pieceId:o.id})));
for(const op of mixed.find(r=>r.key==='house.shutters').operations('board_batten')) {
 const original=b.openings.find(o=>o.id===(op.id||op.piece));
 assert.equal(op.value.width_ft,original.shutters.width_ft);assert.equal(op.value.dogs,original.shutters.dogs);
}
const {housePieceFields}=await import(file('static/twin/editor/house_piece_fields.js'));
for(const shutters of [null,undefined]) {
 const rows=[];housePieceFields({kind:'opening',building:b,piece:{kind:'window',shutters}},(...args)=>rows.push(args),()=>{});
 assert.deepEqual(rows.map(r=>r[0]),['house.shutters']);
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
      if(id==='crowded')assert.ok(pos.getX(i)<=8.47+1e-5,'rendered shutter stays clear of neighbouring casing');
    }
  }
}
for(const depth of Object.values(mountBacks))near(depth,0);
assert.ok(checked>=2,'both bounded windows render shutters');
console.log('PASS shutter placement, full casing height, louvring tier, real generator, three-window field batch');
"""
if __name__ == '__main__':
    sys.exit(test(DRIVER))
