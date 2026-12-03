"""Run the real room/porch card and selection fields in the editor DOM."""
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
// Exercise an explicit porch-piece card as well as findPiece's usual room-first
// resolution. Its drawing detail and room deliberately have different values.
registerHooks({resolve(spec,ctx,next){
 if(spec==='./piece_operations.js' && ctx.parentURL===file('static/twin/editor/cards.js'))
  return {url:data(`export * from '${file('static/twin/editor/piece_operations.js')}';
   import {findPiece as realFind} from '${file('static/twin/editor/piece_operations.js')}';
   export function findPiece(...args){const r=realFind(...args);return globalThis.porchPiece && r?.kind==='room'
    ? {...r,kind:'porch',piece:r.building.porches.find(p=>p.id===r.piece.id)} : r;}`),shortCircuit:true};
 return next(spec,ctx);
}});
const {createCards} = await import(file('static/twin/editor/cards.js'));
const {selectionFields} = await import(file('static/twin/editor/selection_fields.js'));
function setup(kind='room', detailOnly=false, editable=true) {
 const room={id:'r',name:'Room',kind,level:'L1',polygon:[[0,0],[10,0],[10,10],[0,10]]};
 const b={id:'b',position:[0,0],levels:[{id:'L1',elevation:0,ceiling:9}],walls:[],rooms:detailOnly?[]:[room],
  porches:detailOnly?[{...room,floor:0,columns:[]}]:[],roof:{sections:[]},stairs:[],openings:[],anchors:[],items:[]};
 const plan={buildings:[b],site:{}},sent=[];
 const host=document.getElementById('piece-card');host.replaceChildren();delete host.dataset.fixtureCard;
 const cards=createCards({getPlan:()=>plan,getLabel:()=>'',canEdit:()=>editable,select(){},ask(){},op:async o=>sent.push(o),
  edit:async o=>{sent.push(o);const owner=b.rooms[0]||b.porches[0];if(o.value===true)delete owner[o.field];else owner[o.field]=o.value;}});
 cards.draw({pieceId:'r',buildingId:'b'});
 return {room,b,plan,host,cards,sent};
}
const checkbox=s=>s.host.querySelectorAll('label').find(n=>textOf(n)==='Flat ceiling')?.querySelector('input');
const settle=async()=>{for(let i=0;i<12;i++)await Promise.resolve();};
for (const kind of ['room','porch']) await test(kind+'_default_toggle_and_refresh',async()=>{
 const s=setup(kind),input=checkbox(s);assert.ok(input,'Flat ceiling checkbox');assert.equal(input.type,'checkbox');assert.equal(input.checked,true);
 input.checked=false;await fire(input,'change');await settle();
 assert.deepEqual(s.sent,[{op:'set',building:'b',piece:'r',field:'flat_ceiling',value:false}]);
 assert.equal(checkbox(s).checked,false);assert.equal(s.room.flat_ceiling,false);
 checkbox(s).checked=true;await fire(checkbox(s),'change');await settle();
 assert.equal(s.sent.at(-1).value,true);assert.equal('flat_ceiling' in s.room,false);assert.equal(checkbox(s).checked,true);
 s.room.flat_ceiling=false;s.cards.draw();assert.equal(checkbox(s).checked,false,'poll refresh');
 delete s.room.flat_ceiling;s.cards.draw();assert.equal(checkbox(s).checked,true,'default after poll');
});
await test('porch_card_exposes_default_checkbox',async()=>{
 // findPiece normally selects a matching room first. A detail-only porch exercises
 // the porch card; without a room owner the detail owns the switch.
 const s=setup('porch',true);assert.ok(checkbox(s));assert.equal(checkbox(s).checked,true);
 assert.equal(checkbox(s).disabled,false,'detail-only porch is editable');
 checkbox(s).checked=false;await fire(checkbox(s),'change');await settle();
 assert.deepEqual(s.sent,[{op:'set',building:'b',piece:'r',field:'flat_ceiling',value:false}]);
 assert.equal(s.b.porches[0].flat_ceiling,false);assert.equal(checkbox(s).checked,false);
 checkbox(s).checked=true;await fire(checkbox(s),'change');await settle();
 assert.deepEqual(s.sent.at(-1),{op:'set',building:'b',piece:'r',field:'flat_ceiling',value:true});
 assert.equal(s.sent.length,2);assert.equal('flat_ceiling' in s.b.porches[0],false);assert.equal(checkbox(s).checked,true);
 const field=selectionFields(s.plan,[{pieceId:'r',buildingId:'b',kind:'porch'}]).find(row=>row.key==='flat_ceiling');
 assert.equal(field.value,true);
 assert.deepEqual(field.operations(false),[{op:'set',building:'b',piece:'r',field:'flat_ceiling',value:false}]);
});
await test('checking_again_after_room_returns_to_default_sends_nothing',async()=>{
 const s=setup(),input=checkbox(s);
 s.room.flat_ceiling=false;s.cards.draw();assert.equal(input.checked,false);
 input.focus();
 try {
  delete s.room.flat_ceiling;s.cards.draw();assert.equal(input.checked,false,'focused value stays put');
  input.checked=true;await fire(input,'change');await settle();assert.deepEqual(s.sent,[]);
 } finally {input.blur();}
});
await test('porch_piece_card_reads_and_saves_its_room_not_detail',async()=>{
 const s=setup('porch');s.b.porches=[{...s.room,floor:0,columns:[],flat_ceiling:false}];
 globalThis.porchPiece=true;
 try {
  // A new card instance forces the explicit porch-piece rendering branch.
  const cards=createCards({getPlan:()=>s.plan,getLabel:()=>'',canEdit:()=>true,select(){},ask(){},op:async()=>{},
   edit:async o=>{s.sent.push(o);if(o.value)delete s.room.flat_ceiling;else s.room.flat_ceiling=false;}});
  cards.draw({pieceId:'r',buildingId:'b'});assert.equal(checkbox(s).checked,true,'room owns the default');
  checkbox(s).checked=false;await fire(checkbox(s),'change');await settle();
  assert.deepEqual(s.sent.at(-1),{op:'set',building:'b',piece:'r',field:'flat_ceiling',value:false});
  checkbox(s).checked=true;await fire(checkbox(s),'change');await settle();
  assert.equal(s.sent.at(-1).value,true);assert.equal('flat_ceiling' in s.room,false);
  assert.equal(s.b.porches[0].flat_ceiling,false,'drawing detail unchanged');
 } finally {globalThis.porchPiece=false;}
});
await test('read_only_room_disables_checkbox_and_saves_nothing',async()=>{
 const s=setup('room',false,false),input=checkbox(s);assert.ok(input);assert.equal(input.disabled,true);
 input.checked=false;await fire(input,'change');await settle();assert.deepEqual(s.sent,[]);
});
await test('selection_fields_share_boolean_default_and_edit',async()=>{
 const s=setup('porch');
 const read=()=>selectionFields(s.plan,[{pieceId:'r',buildingId:'b',kind:'room'}]).find(row=>row.key==='flat_ceiling');
 const field=read();assert.ok(field);assert.equal(field.label,'Flat ceiling');assert.equal(field.type,'checkbox');assert.equal(field.value,true);
 assert.deepEqual(await field.operations(false),[{op:'set',building:'b',piece:'r',field:'flat_ceiling',value:false}]);
 s.room.flat_ceiling=false;assert.equal(read().value,false);
 // The same selection field must use a porch's room even if the drawing
 // detail carries a conflicting value.
 const porch={...s.room,flat_ceiling:true};
 const fields=selectionFields(s.plan,[{pieceId:'r',buildingId:'b',kind:'porch'}],{
  getModel:()=>s.plan,lookup:()=>({piece:porch,kind:'porch',building:s.b})});
 const porchField=fields.find(row=>row.key==='flat_ceiling');assert.equal(porchField.value,false);
 assert.deepEqual(porchField.operations(true),[{op:'set',building:'b',id:'r',field:'flat_ceiling',value:true}]);
});
await test('flatCeilingOn_default_and_false_contract',async()=>{
 const {flatCeilingOn}=await import(file('static/twin/twin_ceilings.js'));
 assert.equal(flatCeilingOn(),true);assert.equal(flatCeilingOn({}),true);assert.equal(flatCeilingOn({flat_ceiling:true}),true);
 assert.equal(flatCeilingOn({flat_ceiling:false}),false);
});
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(output)
    raise SystemExit(1 if code is None else code)
