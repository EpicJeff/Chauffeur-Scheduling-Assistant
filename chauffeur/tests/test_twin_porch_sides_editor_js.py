"""Sides controls through the real editor and local operation path."""
import json
import os
from pathlib import Path
import sys

os.environ.pop('HA_BASE_URL', None)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from twin_editor_dom import run_node
from test_twin_porch_posts_editor_js import DRIVER as POSTS_DRIVER

DRIVER = POSTS_DRIVER.split('// ---------------------------------------------------------------------------\n// 1.')[0] + r"""
const {porchSides} = await import(file('static/twin/porch_sides.js'));
const {porchSidesLine} = await import(file('static/twin/editor/library.js'));
await test('porch Sides controls, lower choices and material slots send sides ops',async()=>{
 const p=makePatioPlan(), bid=p.buildings[0].id, h=await mountRealEditor(p);
 try {
  h.tools.select({pieceId:'patio',buildingId:bid});
  const card=()=>document.getElementById('piece-card');
  const press=async text=>{const b=[...card().querySelectorAll('button')].find(b=>b.textContent===text);assert.ok(b,text);fire(b,'click');await flush();};
  const change=async(label,value)=>{const e=card().querySelector(`[aria-label="${label}"]`);assert.ok(e,label);e.value=String(value);fire(e,'change');await flush();assert.equal(h.ops.at(-1).op,'update_porch_sides');assert.equal(h.ops.at(-1).porch,'patio');};
  await press('Screened');assert.deepEqual(h.ops.at(-1),{op:'update_porch_sides',building:bid,porch:'patio',type:'screened'});
  assert.equal(card().querySelector('[aria-label="Screened"]').getAttribute('aria-pressed'),'true');
  assert.deepEqual([...card().querySelector('[aria-label="Lower"]').querySelectorAll('option')].map(o=>o.value),['pickets','cable','panel','knee_wall','screen']);
  await change('Mid rail (in)',40);assert.equal(h.ops.at(-1).rail_in,40);
  for(const lower of ['pickets','cable','panel']) {
   await change('Lower',lower);
   assert.ok(card().querySelector('[data-material-slot="Lower"]'),lower);
  }
  await change('Lower override tint','#654321');
  assert.deepEqual(h.ops.at(-1).materials.lower,{color:'#654321'});
  await change('Lower','screen');assert.equal(card().querySelector('[data-material-slot="Lower"]'),null);
  await change('Lower','knee_wall');assert.equal(h.ops.at(-1).lower,'knee_wall');
  assert.equal(card().querySelector('[data-material-slot="Lower"]'),null);
  for(const label of ['Frame','Screen','Knee wall'])assert.ok(card().querySelector(`[data-material-slot="${label}"]`),label);
  for(const [slot,key] of [['Frame','frame'],['Screen','screen'],['Knee wall','knee']]) {
   await change(`${slot} override tint`,'#123456');
   assert.deepEqual(h.ops.at(-1).materials[key],{color:'#123456'});
  }
  const count=h.ops.length;
  await change('Mid rail (in)',23);assert.equal(h.ops.length,count);
  assert.equal(card().querySelector('[aria-label="Mid rail (in)"]').getAttribute('aria-invalid'),'true');
  await press('Railing');assert.deepEqual(h.ops.at(-1),{op:'update_porch_sides',building:bid,porch:'patio',type:'railing'});
  assert.equal(porchSides(h.getPlan().buildings[0].porches[0]).lower,'pickets');
  assert.ok(card().querySelector('[data-material-slot="Lower"]'));
  assert.deepEqual([...card().querySelector('[aria-label="Lower"]').querySelectorAll('option')].map(o=>o.value),['pickets','cable','panel']);
  assert.equal(card().querySelector('[data-material-slot="Knee wall"]'),null);
  assert.equal(card().querySelector('[data-material-slot="Screen"]'),null);
  await change('Rail height (in)',38);assert.equal(h.ops.at(-1).rail_in,38);
  await press('Open');assert.equal(h.ops.at(-1).type,'open');
  assert.equal(card().querySelector('[aria-label="Lower"]'),null);
  h.setOnOp(async()=>{throw Error('Choose a settled porch.');});
  await press('Screened');assert.ok(card().textContent.includes('Choose a settled porch.'));
 } finally {h.dispose();}
});
await test('legacy screened porch omits the Lower material slot and switches to railing',async()=>{
 const p=makePatioPlan(),b=p.buildings[0];b.porches[0].screened=true;
 const h=await mountRealEditor(p);
 try {
  h.tools.select({pieceId:'patio',buildingId:b.id});
  const card=()=>document.getElementById('piece-card');
  assert.equal(card().querySelector('[aria-label="Lower"]').value,'screen');
  assert.equal(card().querySelector('[data-material-slot="Lower"]'),null);
  assert.ok(card().querySelector('[data-material-slot="Screen"]'));
  const button=[...card().querySelectorAll('button')].find(b=>b.textContent==='Railing');
  fire(button,'click');await flush();
  assert.deepEqual(h.ops.at(-1),{op:'update_porch_sides',building:b.id,porch:'patio',type:'railing'});
  assert.deepEqual(h.getPlan().buildings[0].porches[0].sides,{type:'railing'});
 } finally {h.dispose();}
});
await test('side toggle redraws without sending when its edge vanished',async()=>{
 const {drawPorchSidesShelf}=await import(file('static/twin/editor/porch_sides_shelf.js'));
 const p=makePatioPlan(),b=p.buildings[0];b.porches[0].sides={type:'screened'};
 const host=document.createElement('div'),sent=[];let redraws=0;
 const record={kind:'porch_side',building:b,porchId:'patio',edge:0};
 const options={getPlan:()=>p,canEdit:()=>true,queue:fn=>fn(),op:operation=>sent.push(operation),
  report:error=>{throw error;},onSaved:()=>{redraws++;host.replaceChildren();drawPorchSidesShelf(host,record,options);}};
 drawPorchSidesShelf(host,record,options);
 const input=host.querySelector('[aria-label="Screen this side"]');assert.ok(input);
 for(const room of [b.rooms.find(r=>r.id==='patio'),b.porches[0]])if(room)room.polygon=[];
 input.checked=false;fire(input,'change');await flush();
 assert.deepEqual(sent,[]);assert.equal(redraws,1);
 assert.equal(host.querySelector('[aria-label="Screen this side"]'),null);
});
await test('side toggle skips and restores only its side, house and open sides omit it',async()=>{
 for(const type of ['screened','railing','open']) {
  const p=makePatioPlan(),b=p.buildings[0];b.porches[0].sides={type};
  const h=await mountRealEditor(p);
  try {
   h.tools.select({kind:'porch_side',pieceId:'patio',buildingId:b.id,edge:0});
   const label=type==='screened'?'Screen this side':'Rail this side';
   let input=document.getElementById('piece-card').querySelector(`[aria-label="${label}"]`);
   if(type==='open'){assert.equal(input,null);continue;}
   assert.ok(input);assert.equal(input.checked,true);
   input.checked=false;fire(input,'change');await flush();
   assert.deepEqual(h.ops.at(-1),{op:'update_porch_sides',building:b.id,porch:'patio',skip:[[8,0]]});
   input=document.getElementById('piece-card').querySelector(`[aria-label="${label}"]`);
   input.checked=true;fire(input,'change');await flush();assert.deepEqual(h.ops.at(-1).skip,[]);
   const next=structuredClone(h.getPlan()),bb=next.buildings[0];
   bb.walls.push({id:'house-side',level:bb.rooms[0].level,kind:'solid',from:[0,0],to:[16,0],height:9,thickness:.5,state:'settled'});
   h.setPlanOnly(next);h.tools.select(null);h.tools.select({kind:'porch_side',pieceId:'patio',buildingId:b.id,edge:0});
   assert.equal(document.getElementById('piece-card').querySelector(`[aria-label="${label}"]`),null);
  } finally {h.dispose();}
 }
});
await test('porch sides Library words use the sides contract',()=>{
 assert.equal(porchSidesLine({}),'Open');
 assert.equal(porchSidesLine({screened:true}),'Screened, screen below 36 in');
 assert.equal(porchSidesLine({sides:{type:'screened',lower:'pickets'}}),'Screened, pickets below 36 in');
 assert.equal(porchSidesLine({sides:{type:'railing',rail_in:40,lower:'cable'}}),'Railing, cable at 40 in');
});
finish();
"""

if __name__ == '__main__':
    from test_twin_awning_materials import patio
    from services import twin_model_bridge as bridge
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'patioPlan': bridge.flatten(patio()),
                                   'household': {}, 'kit': kit}, timeout=180)
    print(output)
    sys.exit(code or 0)
