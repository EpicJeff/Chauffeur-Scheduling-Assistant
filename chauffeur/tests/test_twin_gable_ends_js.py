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
 const front=host.querySelector('[aria-label="Front end fill"]'),back=host.querySelector('[aria-label="Back end fill"]');
 assert.ok(front);assert.deepEqual(front.children.map(c=>c.value),['open','closed','pent']);assert.deepEqual(back.children.map(c=>c.value),['open','pent']);
 front.value='pent';await fire(front,'change');assert.deepEqual(sent,[{y0:'pent'}]);
});
await test('stored shed pent is displayed consistently in both panels',async()=>{
 const {roofSupportShelf}=await import(file('static/twin/editor/roof_support_shelf.js'));
 const {selectionFields}=await import(file('static/twin/editor/selection_fields.js'));
 for(const low_side of ['x0','x1']){
  const b=fixture('shed'),s=b.roof.sections[0];s.low_side=low_side;s.gable_ends={y0:'pent',y1:'pent'};
  const host=new Element();roofSupportShelf(host,s,b,{canEdit:()=>true,save:async()=>{},move:async()=>{},setPlate:async()=>{},setGableEnds:async()=>{},report:e=>{throw e;}});
  const fields=selectionFields({buildings:[b]},[{pieceId:'r',buildingId:'b',kind:'roof'}]);
  for(const [side,label,value] of [['y0','Front end fill','closed'],['y1','Back end fill','open']]){
   const control=host.querySelector('[aria-label="'+label+'"]');assert.ok(control);
   assert.equal(control.value,value);assert.ok(control.children.some(c=>c.value===control.value));
   assert.equal(fields.find(f=>f.key==='gable_ends.'+side).value,value);
  }
 }
});
await test('contract allows closed only over an open porch rake, pent over walls',()=>{
 const b=fixture(),s=b.roof.sections[0];
 assert.ok(walledGableEndChoices(s,b).y0.includes('closed'));
 assert.ok(!walledGableEndChoices(s,b).y1.includes('closed'));
 assert.ok(walledGableEndChoices(s,b).y1.includes('pent'));
 assert.equal(walledGableEndChoices(s,b).x0,undefined);
 s.support={kind:'post'};assert.deepEqual(walledGableEndChoices(s,b),{});
});
await test('shed rakes exclude pent and old pent values still draw closed walls',async()=>{
 for(const low_side of ['x0','x1']){
  const b=fixture('shed'),s=b.roof.sections[0];s.low_side=low_side;
  assert.deepEqual(walledGableEndChoices(s,b),{y0:['open','closed'],y1:['open']});
  for(const style of ['closed','pent']){
   s.gable_ends={y0:style};const out=await build(b);
   assert.ok(parts(out,'gable-end-wall').length,'stored '+style+' keeps shed wall');
   assert.equal(parts(out,'gable-pent').length,0);
   assert.equal(parts(out,'gable-pent-soffit').length,0);
  }
 }
});
await test('closed wall keeps aligned wall thickness and roof underside with outer face flush to beam',async()=>{
 const b=fixture('shed'),s=b.roof.sections[0];s.rect=[-4,-6.6,12,0];s.gable_ends={y0:'closed'};
 b.walls.push({id:'aligned',level:'L1',from:[-4,-6],to:[0,-6],height:8,thickness:.8,exterior:true});
 const out=await build(b),rows=parts(out,'gable-end-wall');assert.ok(rows.length);
 const box=bounds(rows);near(box[0][0],0);near(box[0][1],12.25);near(box[1][0],-6.25);near(box[1][1],-5.45);near(box[2][0],8);
 assert.ok(box[2][1]>9,'wall reaches shed underside');
 const beam=parts(out,'porch-beam').find(r=>bounds([r])[1][1]<-5);near(bounds([beam])[1][0],-6.25);
});
await test('pent fills only rake overhang on porch and walled gable',async()=>{
 for(const side of ['y0','y1']){
 const b=fixture();b.roof.sections[0].gable_ends={[side]:'pent'};
 const out=await build(b),rows=parts(out,'gable-pent');assert.ok(rows.length);
 const box=bounds(rows);near(box[0][0],-1);near(box[0][1],13);
 const soffit=parts(out,'gable-pent-soffit');assert.ok(soffit.length,'pent has an underside');
 const under=bounds(soffit);for(const k of [0,1])for(const end of [0,1])near(under[k][end],box[k][end]);
 const area=rows=>rows.reduce((sum,row)=>{for(let i=0;i<row.v.length;i+=3){const [a,b,c]=row.v.slice(i,i+3);
  sum+=Math.abs((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]))/2;}return sum;},0);
 near(area(soffit),area(rows));
 for(const row of soffit)for(let i=0;i<row.v.length;i+=3){
  const [a,b,c]=row.v.slice(i,i+3);
  assert.ok((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])<0,'soffit faces down');
 }
 if(side==='y0'){near(box[1][0],-7);near(box[1][1],-6);}else{near(box[1][0],0);near(box[1][1],1);}
 // The actual eave fascia follows the signed-slope overhang: 10 - 1 * 6/12.
 near(box[2][0],9.5);near(box[2][1],10);
 for(const row of rows)for(const [x,y,z] of row.v)assert.ok(z<=heightAt(b.roof.sections,x,y)+2e-5,'pent meets the rake slope without protruding');
 assert.ok(parts(out,'gable-pent-fascia').length);assert.equal(out.gutters?.gutters?.filter(g=>g.pent).length||0,0);
 assert.ok(out.roofSurfaces.get('b').eaveAttachments.length,'pent is a weather roof attachment');
 assert.ok(extractEaves({buildings:[b]},out.roofSurfaces).some(e=>e.kind==='attachment'),'pent low edge drips without a gutter');
 }
});
await test('pent uses the wall-plane row even when a different row comes first',async()=>{
 const b=fixture(),s=b.roof.sections[0];s.gable_ends={y0:'pent'};
 const p=b.porches[0];b.porches=[{...structuredClone(p),id:'first',polygon:rect(0,-5.2,3,0)},
  {...p,polygon:rect(6,-6,12,0)}];
 b.walls.push({id:'aligned',level:'L1',from:[6,-6.8],to:[12,-6.8],thickness:.5,exterior:true});
 const {porchRoofEdges}=await import(file('static/twin/porch_beams.js'));
 const rows=porchRoofEdges(b,[s]).filter(r=>r.side==='y0');
 assert.ok(!rows[0].wall);assert.ok(rows.some(r=>r.wall));
 near(bounds(parts(await build(b),'gable-pent'))[1][1],-6.8);
});
await test('walled roof piece and multiple-selection panels show each Ends choice once',async()=>{
 const {createCards}=await import(file('static/twin/editor/cards.js'));
 const {roofArea,roofEdges}=await import(file('static/twin/roof_box_contract.js'));
 const fromSection=s=>({...s,area:roofArea(s),edges:roofEdges(s)});
 const b=fixture(),s=b.roof.sections[0];b.roofs=[fromSection(s)];
 const plan={buildings:[b],site:{}},host=document.getElementById('piece-card');
 const make=selectionStore=>createCards({getPlan:()=>plan,getModel:()=>plan,getLabel:()=>'',canEdit:()=>true,
  select(){},ask(){},op:async()=>{},edit:async()=>{},selectionStore});
 make().draw({pieceId:'r',buildingId:'b',kind:'roof'});
 assert.equal(host.querySelectorAll('h4').filter(n=>textOf(n)==='Ends').length,1);
 assert.equal(host.querySelectorAll('[aria-label="Front end fill"]').length,1);
 assert.equal(host.querySelectorAll('[aria-label="Back end fill"]').length,1);
 const s2={...structuredClone(s),id:'r2',roof:'r2'};b.roof.sections.push(s2);b.roofs.push(fromSection(s2));
 const refs=['r','r2'].map(pieceId=>({pieceId,buildingId:'b',kind:'roof'}));
 make({members:()=>refs,kinds:()=>['roof'],clear(){}}).draw(refs[0]);
 const {selectionFields}=await import(file('static/twin/editor/selection_fields.js'));
 const fields=selectionFields(plan,refs,{getModel:()=>plan});
 for(const side of ['y0','y1'])assert.equal(fields.filter(f=>f.key==='gable_ends.'+side).length,1);
 for(const label of ['Front end','Back end','Front end fill','Back end fill'])assert.equal(host.querySelectorAll('[aria-label="'+label+'"]').length,1,label+' appears once');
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
