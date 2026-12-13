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
const p=house(),b=p.buildings[0];
b.openings=[6,20,34].map((at,i)=>({id:'win'+i,kind:'window',wall:'w0',at,width:3,sill:2,head:7,shutters:{style:'panel'}}));
const t=await build(p);for(const o of b.openings)assert.ok(t.pieces.get('b:'+o.id).some(m=>m.userData.snapRanges?.some(r=>r.pieceId===o.id&&r.part==='shutter')));
const {selectionFields}=await import(file('static/twin/editor/selection_fields.js'));
const fields=selectionFields(p,b.openings.map(o=>({kind:'opening',buildingId:'b',pieceId:o.id})));
const row=fields.find(r=>r.key==='house.shutters');assert.ok(row);assert.equal(row.operations('louvred').length,3);
assert.ok(row.operations('louvred').every(o=>o.field==='shutters'&&o.value.style==='louvred'));
console.log('PASS shutter placement, full casing height, louvring tier, real generator, three-window field batch');
"""
if __name__ == '__main__':
    sys.exit(test(DRIVER))
