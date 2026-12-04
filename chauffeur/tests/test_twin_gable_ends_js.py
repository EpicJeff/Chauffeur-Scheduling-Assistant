"""Closed porch rake ends and flush pent roofs, without private fixtures."""
from test_twin_porch_beams_js import ROOT, PRELUDE, SETUP, run_node

DRIVER = PRELUDE + SETUP + r"""
const {walledGableEndChoices}=await import(file('static/twin/roof_box_contract.js'));
const {heightAt}=await import(file('static/twin/twin_roof.js'));
const {extractEaves}=await import(file('static/twin/sky/eave_streams.js'));
await test('walled roof Ends shelf exposes and saves only allowed choices',async()=>{
 const {roofSupportShelf}=await import(file('static/twin/editor/roof_support_shelf.js'));
 const b=fixture(),roof=b.roof.sections[0],host=new Element(),sent=[];
 roofSupportShelf(host,roof,b,{canEdit:()=>true,save:async()=>{},move:async()=>{},setPlate:async()=>{},setGableEnds:async v=>sent.push(v),report:e=>{throw e;}});
 const front=host.querySelector('[aria-label="Front end"]'),back=host.querySelector('[aria-label="Back end"]');
 assert.ok(front);assert.deepEqual(front.children.map(c=>c.value),['open','closed','pent']);assert.deepEqual(back.children.map(c=>c.value),['open','pent']);
 front.value='pent';await fire(front,'change');assert.deepEqual(sent,[{y0:'pent'}]);
});
await test('contract allows closed only over an open porch rake, pent over walls',()=>{
 const b=fixture(),s=b.roof.sections[0];
 assert.ok(walledGableEndChoices(s,b).y0.includes('closed'));
 assert.ok(!walledGableEndChoices(s,b).y1.includes('closed'));
 assert.ok(walledGableEndChoices(s,b).y1.includes('pent'));
 assert.equal(walledGableEndChoices(s,b).x0,undefined);
 s.support={kind:'post'};assert.deepEqual(walledGableEndChoices(s,b),{});
});
await test('closed wall follows aligned wall plane, thickness and roof underside',async()=>{
 const b=fixture('shed'),s=b.roof.sections[0];s.rect=[-4,-6.6,12,0];s.gable_ends={y0:'closed'};
 b.walls.push({id:'aligned',level:'L1',from:[-4,-6],to:[0,-6],height:8,thickness:.8,exterior:true});
 const out=await build(b),rows=parts(out,'gable-end-wall');assert.ok(rows.length);
 const box=bounds(rows);near(box[0][0],0);near(box[0][1],12);near(box[1][0],-6.4);near(box[1][1],-5.6);near(box[2][0],8);
 assert.ok(box[2][1]>9,'wall reaches shed underside');
 const beam=parts(out,'porch-beam').find(r=>bounds([r])[1][1]<-5);near(bounds([beam])[1][0],-6.25);
});
await test('pent fills only rake overhang on porch and walled gable',async()=>{
 for(const side of ['y0','y1']){
 const b=fixture();b.roof.sections[0].gable_ends={[side]:'pent'};
 const out=await build(b),rows=parts(out,'gable-pent');assert.ok(rows.length);
 const box=bounds(rows);near(box[0][0],-1);near(box[0][1],13);
 if(side==='y0'){near(box[1][0],-7);near(box[1][1],-6);}else{near(box[1][0],0);near(box[1][1],1);}
 // The actual eave fascia follows the signed-slope overhang: 10 - 1 * 6/12.
 near(box[2][0],9.5);near(box[2][1],10);
 for(const row of rows)for(const [x,y,z] of row.v)assert.ok(z<=heightAt(b.roof.sections,x,y)+2e-5,'pent meets the rake slope without protruding');
 assert.ok(parts(out,'gable-pent-fascia').length);assert.equal(out.gutters?.gutters?.filter(g=>g.pent).length||0,0);
 assert.ok(out.roofSurfaces.get('b').eaveAttachments.length,'pent is a weather roof attachment');
 assert.ok(extractEaves({buildings:[b]},out.roofSurfaces).some(e=>e.kind==='attachment'),'pent low edge drips without a gutter');
 }
});
await test('turned walled roof keeps end choices and geometry in its frame',async()=>{
 const {roofPoint}=await import(file('static/twin/roof_supports.js'));
 const b=fixture(),s=b.roof.sections[0];s.roof_frame={origin:[0,0],angle:Math.PI/6};s.gable_ends={y0:'pent'};
 b.porches[0].polygon=b.porches[0].polygon.map(p=>roofPoint(s,p));b.porches[0].columns.forEach(c=>c.at=roofPoint(s,c.at));
 b.walls.forEach(w=>{w.from=roofPoint(s,w.from);w.to=roofPoint(s,w.to);});
 assert.ok(walledGableEndChoices(s,b).y0.includes('closed'));
 const out=await build(b),pent=parts(out,'gable-pent'),wall=parts(out,'gable-end-wall');assert.ok(pent.length);assert.ok(wall.length);
 const box=bounds(pent.map(r=>({...r,v:r.v.map(p=>roofPoint(s,p,true))})));near(box[0][0],-1);near(box[0][1],13);near(box[1][0],-7);near(box[1][1],-6);
});
finish();
"""
if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=120)
    print(output)
    raise SystemExit(code)
