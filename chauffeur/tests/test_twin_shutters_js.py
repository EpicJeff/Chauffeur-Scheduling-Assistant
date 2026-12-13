"""Window shutters: casing placement, tier detail, real generator and batch fields."""
import sys
from twin_house_pieces_rig import test

DRIVER = r"""
const h={kind:'window',u0:4,u1:8,v0:2,v1:7,shutters:{style:'panel'}};
const q=detail.shutterBoxes(h);assert.equal(q.length,2);
near(q[0].u+q[0].w/2,4-.33);near(q[1].u-q[1].w/2,8+.33);
near(q[0].h,5.66);near(q[0].w,2);
assert.equal(detail.shutterBoxes({...h,kind:'door'}).length,0);
assert.equal(detail.shutterBoxes({...h,shutters:{style:'louvred'}}).length,2);
assert.ok(detail.shutterBoxes({...h,shutters:{style:'louvred'}},{high:true}).length>2);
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
const p=house(),b=p.buildings[0];
b.openings=[6,20,34].map((at,i)=>({id:'win'+i,kind:'window',wall:'w0',at,width:3,sill:2,head:7,shutters:{style:'panel'}}));
const t=await build(p);for(const o of b.openings)assert.ok(t.pieces.get('b:'+o.id).some(m=>m.userData.snapRanges?.some(r=>r.pieceId===o.id&&r.part==='shutter')));
const {selectionFields}=await import(file('static/twin/editor/selection_fields.js'));
const fields=selectionFields(p,b.openings.map(o=>({kind:'opening',buildingId:'b',pieceId:o.id})));
const row=fields.find(r=>r.key==='house.shutters');assert.ok(row);assert.equal(row.operations('louvred').length,3);
assert.ok(row.operations('louvred').every(o=>o.field==='shutters'&&o.value.style==='louvred'));
const bounded=house(),bb=bounded.buildings[0];
bb.openings=[{id:'edge',kind:'window',wall:'w2',at:2.4,width:4,sill:2,head:7,shutters:{style:'panel'}},
  {id:'crowded',kind:'window',wall:'w0',at:6,width:4,sill:2,head:7,shutters:{style:'louvred'}},
  {id:'door',kind:'door',wall:'w0',at:10.4,width:3.2,sill:0,head:8}];
const boundedTwin=await build(bounded);
let checked=0;
for(const id of ['edge','crowded'])for(const mesh of new Set(boundedTwin.pieces.get('b:'+id))) {
  const pos=mesh.geometry.attributes.position;
  for(const range of mesh.userData.snapRanges || [])if(range.pieceId===id && range.part==='shutter') {
    checked++;
    for(let i=range.start;i<range.start+range.count;i++) {
      assert.ok(pos.getX(i)>=-1e-5 && pos.getX(i)<=40+1e-5,'rendered shutter stays on wall');
      if(id==='crowded')assert.ok(pos.getX(i)<=8.47+1e-5,'rendered shutter stays clear of neighbouring casing');
    }
  }
}
assert.ok(checked>=2,'both bounded windows render shutters');
console.log('PASS shutter placement, full casing height, louvring tier, real generator, three-window field batch');
"""
if __name__ == '__main__':
    sys.exit(test(DRIVER))
