"""Porch beams: invented geometry through the production scene builder."""
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
SETUP = r"""
const {buildTwin}=await import(file('static/twin/twin_generator.js'));
const rect=(x,y,X,Y)=>[[x,y],[X,y],[X,Y],[x,Y]];
function fixture(kind='gable'){
 return {id:'b',position:[0,0],base:0,rotation:0,materials:{},
 levels:[{id:'L1',elevation:0,ceiling:8,outline:rect(0,0,12,12)}],
 walls:[{id:'house',level:'L1',from:[0,0],to:[12,0],height:8,thickness:.6,exterior:true}],
 rooms:[],openings:[],anchors:[],items:[],fixtures:[],lights:[],stairs:[],roofs:[],
 roof:{sections:[{id:'r',roof:'r',level:'L1',kind,rect:[0,-6,12,0],plate:10,pitch:6,ridge:'y',low_side:'x1',overhang:1}],flags:[],extensions:[]},
 porches:[{id:'p',level:'L1',floor:0,polygon:rect(0,-6,12,0),columns:[{at:[0,-6],size:.5},{at:[12,-6],size:.5}]}]};
}
async function build(b){const out=buildTwin({buildings:[b],materials:{},site:{}},{materials:{}},'low',{viewing:false});await out.ready;return out;}
function parts(out,part){const rows=[];out.root.traverse(o=>{if(!o.isMesh||o.layers.isEnabled(31))return;
 const p=o.geometry.attributes.position;for(const r of o.userData.snapRanges||[])if((r.part||r.bakePart)===part){const v=[];for(let i=r.start;i<r.start+r.count;i++)v.push([p.getX(i),-p.getZ(i),p.getY(i)]);rows.push({r,v,material:o.material.name});}});return rows;}
const bounds=rows=>[0,1,2].map(k=>[Math.min(...rows.flatMap(r=>r.v.map(p=>p[k]))),Math.max(...rows.flatMap(r=>r.v.map(p=>p[k])))]);
const near=(a,b)=>assert.ok(Math.abs(a-b)<2e-5,`${a} != ${b}`);
"""
DRIVER = PRELUDE + SETUP + r"""
await test('open edges only, dimensions and flat ceiling height',async()=>{
 const b=fixture(),out=await build(b),beams=parts(out,'porch-beam');
 assert.equal(beams.length,3);for(const row of beams){const z=bounds([row])[2];near(z[0],7.25);near(z[1],8);}
 // Front beam runs through the corner post; side beams butt into its inner face.
 const front=beams.find(row=>bounds([row])[1][1]<-5);assert.ok(front);assert.deepEqual(bounds([front]).slice(0,2),[[-.25,12.25],[-6.25,-5.75]]);
 for(const side of beams.filter(row=>row!==front))near(bounds([side])[1][0],-5.75);
 assert.equal(parts(out,'porch-fascia-extension').length>0,true,'fascia meets beam');
 const connections=parts(out,'porch-fascia-extension');near(bounds(connections)[2][0],8);
 const {FASCIA}=await import(file('static/twin/trim_dims.js'));
 const {heightAt,roofBounds}=await import(file('static/twin/twin_roof.js'));
 for(const row of connections)for(const [x,y,z] of row.v){
  const axis=bounds([row])[1][1]-bounds([row])[1][0]<1e-5?1:0;
  const p=axis?[x,y+FASCIA.proudFt]:[x+(x<0?1:-1)*FASCIA.proudFt,y];
  p[0]=Math.max(-1,Math.min(13,p[0]));p[1]=Math.max(-7,Math.min(1,p[1]));
  const bottom=Math.min(10,heightAt(b.roof.sections,...p))-FASCIA.depthFt;
  assert.ok(z<=Math.max(8,bottom)+2e-5,`apron stops at fascia bottom: ${[x,y,z]} > ${bottom}`);
 }
});
await test('room-only porch beams keep a valid room pick',async()=>{
 const {findPiece}=await import(file('static/twin/editor/piece_operations.js'));
 const b=fixture();b.rooms=[{...b.porches[0],kind:'porch'}];b.porches=[];
 const out=await build(b),beams=parts(out,'porch-beam');assert.equal(beams.length,3);
 assert.ok(out.pieces.has('b:p'));assert.ok(out.pickObjects.has('b:p'));assert.equal(out.pickObjects.get('b:p').userData.kind,'room');
 for(const row of beams){
  assert.equal(row.r.pieceId,'p');assert.equal(row.r.kind,'room');
  const picked=findPiece({buildings:[b]},row.r.pieceId,row.r.buildingId);
  assert.equal(picked.piece,b.rooms[0]);assert.equal(picked.kind,row.r.kind);
 }
});
await test('beams do not widen a room cover box up to the tallest post',async()=>{
 const {createEaveLandingSampler}=await import(file('static/twin/sky/eave_streams.js'));
 const b=fixture();
 // A central post reaches the ridge. Its legacy room cover stays over the
 // porch footprint; the beam's quarter-foot projection must not spread it.
 b.porches[0].columns=[{at:[6,-6],size:.5}];
 b.rooms=[{id:'p',kind:'porch',level:'L1',polygon:rect(0,-6,12,0)}];
 const p={buildings:[b],materials:{},site:{}},out=await build(b);
 const FT=.3048,probe=[-.15*FT,15*FT,3*FT];
 const hit=createEaveLandingSampler(p,out.roofSurfaces)(probe);
 assert.equal(hit.kind,'roof');near(hit.height/FT,9.925);
 const belowRoof=createEaveLandingSampler(p,out.roofSurfaces)([probe[0],9*FT,probe[2]]);
 assert.equal(belowRoof.kind,'roof');near(belowRoof.height/FT,8); // Actual beam top still receives rain.
 b.rooms[0].porch_beam=false;
 const off=await build(b),bare=createEaveLandingSampler(p,off.roofSurfaces)(probe);
 near(hit.height,bare.height);
 assert.equal(parts(out,'porch-beam').length,3,'real beams remain in the scene');
});
await test('switch off removes beam and extensions; legacy beam is not doubled',async()=>{
 const b=fixture();b.roof.sections[0].gable_beam=true;
 assert.equal(parts(await build(b),'porch-beam').length,3);
 b.porches[0].porch_beam=false;const off=await build(b);
 assert.equal(parts(off,'porch-beam').length,0);assert.equal(parts(off,'porch-fascia-extension').length,0);
});
await test('a standalone vaulted porch has no flat pick-box rain receiver',async()=>{
 const {createEaveLandingSampler}=await import(file('static/twin/sky/eave_streams.js'));
 const b=fixture();b.porches[0].flat_ceiling=false;
 const out=await build(b),p={buildings:[b],materials:{},site:{}},FT=.3048;
 const sample=createEaveLandingSampler(p,out.roofSurfaces);
 // Below the vaulted ceiling, the centre is open down to the porch deck.
 const interior=sample([6*FT,9*FT,3*FT]);
 assert.equal(interior.kind,'deck');near(interior.height,0);
 const beam=sample([-.15*FT,9*FT,3*FT]);
 assert.equal(beam.kind,'roof');near(beam.height/FT,8);
});
await test('no roof no beam; supported roof beams share trim batches',async()=>{
 const b=fixture();b.roof.sections=[];assert.equal(parts(await build(b),'porch-beam').length,0);
 b.roof.sections=[{...fixture().roof.sections[0],support:{kind:'post',count:0},thickness_ft:.3}];
 assert.equal(parts(await build(b),'porch-beam').length,3);
});
await test('a turned supported roof keeps beams on its porch edges',async()=>{
 const {roofPoint}=await import(file('static/twin/roof_supports.js'));
 for(const angle of [Math.PI/2,Math.PI/6]){
  const b=fixture(),s=b.roof.sections[0];s.support={kind:'post',count:0};s.roof_frame={origin:[0,0],angle};
  b.porches[0].polygon=b.porches[0].polygon.map(p=>roofPoint(s,p));
  b.walls.forEach(w=>{w.from=roofPoint(s,w.from);w.to=roofPoint(s,w.to);});
  const beams=parts(await build(b),'porch-beam');assert.equal(beams.length,3);
  for(const row of beams)for(const p of row.v){const local=roofPoint(s,p,true);assert.ok(local[0]>=-.25001&&local[0]<=12.25001&&local[1]>=-6.25001&&local[1]<=.25001);}
 }
});
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=120)
    print(output)
    if not code:
        from test_twin_flat_ceiling_card_js import DRIVER as CARD
        card_driver = CARD.split("for (const kind of", 1)[0].replace("textOf(n)==='Flat ceiling'", "textOf(n)==='Beam'") + r"""
await test('Beam card and shared selection field save false and clear true',async()=>{
 const s=setup('porch'),input=checkbox(s);assert.ok(input);assert.equal(input.checked,true);
 input.checked=false;await fire(input,'change');await settle();assert.equal(s.sent.at(-1).field,'porch_beam');assert.equal(s.room.porch_beam,false);
 input.checked=true;await fire(input,'change');await settle();assert.equal(s.sent.at(-1).value,true);assert.equal('porch_beam' in s.room,false);
 const field=selectionFields(s.plan,[{pieceId:'r',buildingId:'b',kind:'room'}]).find(f=>f.key==='porch_beam');assert.ok(field);assert.equal(field.value,true);
 assert.equal(field.operations(false)[0].field,'porch_beam');
 const regular=setup('room');assert.equal(checkbox(regular),undefined,'ordinary rooms have no Beam switch');
 const readonly=setup('porch',false,false);assert.equal(checkbox(readonly).disabled,true);
});
finish();
"""
        code, output = run_node(card_driver, {'root':ROOT.as_posix()})
        print(output)
    raise SystemExit(code)
