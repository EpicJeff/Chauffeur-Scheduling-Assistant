"""Real Node Properties controls: pool/spa saves, prompts, pickers and read-only."""
import sys
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

DRIVER = PRELUDE.replace("String(error?.message || error)", "String(error?.stack || error)") + r"""
const {selectionFields}=await import(file('static/twin/editor/selection_fields.js'));
const {drawSelectionCard}=await import(file('static/twin/editor/selection_card.js'));
const {drawSiteShapeShelf}=await import(file('static/twin/editor/site_shape_shelf.js'));
const rect=[[0,0],[20,0],[20,20],[0,20]],spa={id:'spa',kind:'spa',polygon:rect,mode:'flush'};
const plan={buildings:[],site:{pool:{id:'pool',polygon:rect,features:[spa]}}};
const ref=kind=>({kind,pieceId:kind==='pool'?'pool':'spa'});
const fields=kind=>selectionFields(plan,[ref(kind)]).filter(f=>f.group==='Water drive');
const field=(kind,key)=>fields(kind).find(f=>f.key==='drive.'+key);
let answers=[],errors=[],ops=[],writable=true;
window.promptInput=async()=>answers.shift();
globalThis.fetch=async url=>new Response(JSON.stringify(String(url).endsWith('card/states')?{reachable:true,states:{'fan.demo':{attributes:{percentage:50,preset_mode:'auto',empty:'',flag:true}}}}:{entities:[{entity_id:'fan.demo',name:'Demo fan'},{entity_id:'sensor.rpm',name:'Demo pump'}]}));
const settle=async()=>{for(let i=0;i<12;i++)await new Promise(r=>setTimeout(r,0));};
await test('pool and spa group, validated values, single shape ops and no mutation',async()=>{
 for(const kind of ['pool','spa']){
  const before=JSON.stringify(plan),rows=fields(kind);assert.deepEqual(rows.map(r=>r.label),['Switch','Sensor','Level (%)','Waves at full','Caustics at full']);
  const level=field(kind,'strength');assert.equal(level.format(level.value),'100');assert.equal(level.parse('25'),.25);
  assert.equal(level.format(.07),'7');
  const operation=level.operations(.25)[0];assert.equal(operation.op,kind==='pool'?'update_site_shape':'update_pool_feature');
  assert.equal(operation.drive.strength,.25);assert.equal(JSON.stringify(plan),before);
  for(const key of ['strength','waves_max','caustics_max'])assert.throws(()=>field(kind,key).parse('101'));
 }
 answers=['percentage','0','100'];const op=(await field('spa','sensor').operations('fan.demo'))[0];
 assert.deepEqual(op.drive,{strength:1,waves_max:1,caustics_max:1,sensor:'fan.demo',sensor_attribute:'percentage',sensor_min:0,sensor_max:100});
 spa.drive=op.drive;
 assert.deepEqual(fields('spa').map(f=>f.label),['Switch','Sensor','Attribute','Sensor min','Sensor max','Level (%)','Waves at full','Caustics at full','Clear water drive']);
 assert.equal(field('spa','clear').operations(true)[0].drive,null);
 const clear=(await field('spa','sensor').operations(''))[0].drive;
 for(const key of ['sensor','sensor_attribute','sensor_min','sensor_max'])assert.ok(!(key in clear));
 assert.equal(spa.drive.sensor,'fan.demo');
 delete plan.site.pool.drive;answers=[null];await assert.rejects(field('pool','sensor').operations('sensor.rpm'),e=>e.cancelled===true);
});
await test('mounted Properties and shelf pickers, attribute suggestions, saves and read-only',async()=>{
 const host=document.createElement('section');document.body.append(host);
 const apply=async operations=>{ops.push(...operations);for(const o of operations){const p=o.op==='update_pool_feature'?spa:plan.site.pool;if(o.drive===null)delete p.drive;else p.drive=o.drive;}};
 const options={selectionStore:{kinds:()=>new Map([['spa',[ref('spa')]]]),clear:()=>{}},refs:[ref('spa')],getPlan:()=>plan,getKit:()=>({}),canEdit:()=>writable,ownSlot:()=>{},applyBatch:apply,report:e=>errors.push(e.message),onSaved:()=>{}};
 drawSelectionCard(host,options);await settle();
 assert.ok(host.querySelector('[aria-label="Switch"]').getAttribute('list'));
 assert.ok(host.querySelector('[aria-label="Sensor"]').getAttribute('list'));
 const attr=host.querySelector('[aria-label="Attribute"]'),list=document.getElementById(attr.getAttribute('list'));
 assert.deepEqual(list.querySelectorAll('option').map(o=>o.value),['percentage']);
 const level=host.querySelector('[aria-label="Level (%)"]');level.value='40';fire(level,'change');await settle();assert.equal(ops.at(-1).drive.strength,.4);
 const shelf=document.createElement('section');document.body.append(shelf);
 drawSiteShapeShelf(shelf,{kind:'spa',piece:spa},{canEdit:()=>writable,queue:fn=>Promise.resolve().then(fn),op:o=>apply([o]),ownSlot:()=>{},report:e=>errors.push(e.message)});
 const waves=shelf.querySelector('[aria-label="Waves at full"]');assert.ok(waves);waves.value='.6';fire(waves,'change');await settle();assert.equal(ops.at(-1).drive.waves_max,.6);
 const n=ops.length;writable=false;host.replaceChildren();drawSelectionCard(host,options);
 for(const label of ['Switch','Sensor','Attribute','Sensor min','Sensor max','Level (%)','Waves at full','Caustics at full'])assert.equal(host.querySelector(`[aria-label="${label}"]`).disabled,true);
 click(host.querySelector('[data-field="drive.clear"]'));await settle();assert.equal(ops.length,n);assert.deepEqual(errors,[]);
});
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': Path(__file__).resolve().parents[1].as_posix()})
    print(output); sys.exit(code or 0)
