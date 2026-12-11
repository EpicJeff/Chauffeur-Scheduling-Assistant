"""Execute the mower shelf and shared selection fields with the existing node rig."""
from twin_live_node_rig import run

DRIVER = r"""
window.twinObjectSchema = JSON.parse(readFileSync(root + '/static/twin/object_schema.json'));
const {drawObjectShelf} = await import(file('static/twin/editor/object_shelf.js'));
const {selectionFields} = await import(file('static/twin/editor/selection_fields.js'));
const {rememberImport} = await import(file('static/twin/twin_library.js'));
rememberImport({id:'import-mower',revision:1,parts:[]});
const mower={id:'robot',asset:'import-mower',object_kind:'mower',at:[1,2]};
const plan={buildings:[],site:{furniture:[mower,
 {id:'dock',name:'Robot home',object_kind:'mower_dock',at:[2,3]},
 {id:'chair',name:'Chair',object_kind:'furniture',at:[3,4]}]}};
const requests=[],saved=[];let pending=Promise.resolve();
globalThis.fetch=async url=>{requests.push(url);return {ok:true,json:async()=>[
 {entity_id:'lawn_mower.robot',attributes:{friendly_name:'Robot'}},
 {entity_id:'light.wrong',attributes:{friendly_name:'Wrong domain'}}]};};
const host=document.createElement('div');document.body.append(host);
drawObjectShelf(host,{kind:'furniture',piece:mower,index:0},{getPlan:()=>plan,canEdit:()=>true,
 queue:work=>pending=pending.then(work),op:async op=>saved.push(op),report:error=>{throw error;}});
await wait(0);
const entity=host.querySelector('[aria-label="Linked HA mower"]');assert.ok(entity);
assert.ok(requests.some(url=>url.endsWith('domain=lawn_mower')));
const list=host.querySelector('datalist');
assert.deepEqual([...list.querySelectorAll('option')].map(o=>o.value),['lawn_mower.robot']);
entity.value='lawn_mower.robot';entity.dispatchEvent(new Event('change'));await pending;
assert.deepEqual(saved.pop().properties,{mower_entity:'lawn_mower.robot'});
entity.value='';entity.dispatchEvent(new Event('change'));await pending;
assert.deepEqual(saved.pop().properties,{mower_entity:null});
const dock=host.querySelector('[aria-label="Dock"]');assert.equal(dock.tagName,'SELECT');
assert.deepEqual([...dock.querySelectorAll('option')].map(o=>[o.value,o.textContent]),[['','None'],['dock','Robot home']]);
dock.value='dock';dock.dispatchEvent(new Event('change'));await pending;
assert.deepEqual(saved.pop().properties,{dock:'dock'});
const {objectReferenceChoices}=await import(file('static/twin/objects.js'));
assert.deepEqual(objectReferenceChoices({...plan,buildings:[{items:[
 {id:'garage',name:'Garage dock',object_kind:'mower_dock'},
 {id:'ghost',object_kind:'mower_dock',state:'ghost'},
 {id:'chair',object_kind:'furniture'}]}]},'mower_dock'),[['','None'],['dock','Robot home'],['garage','Garage dock']]);
assert.equal(host.querySelector('[aria-label="GPS anchor"]').textContent,'Not pinned');
const anchorHint='Pins itself the next time it docks with the house view open.';
assert.ok(!host.textContent.includes(anchorHint),'no hint without a linked entity');
mower.mower_entity='lawn_mower.robot';mower.dock='dock';
const unpinned=document.createElement('div');
drawObjectShelf(unpinned,{kind:'furniture',piece:mower,index:0},{getPlan:()=>plan,canEdit:()=>true,
 queue:work=>pending=pending.then(work),op:async op=>saved.push(op),report:error=>{throw error;}});
assert.equal(unpinned.querySelector('[aria-label="GPS anchor"]').textContent,'Not pinned');
assert.ok(unpinned.textContent.includes(anchorHint));
const refs=[{kind:'furniture',pieceId:'robot'}];
let fields=selectionFields(plan,refs);
assert.equal(fields.find(f=>f.key==='gps_anchor').type,'readonly');
assert.equal(fields.find(f=>f.key==='gps_anchor').display,'Not pinned');
assert.equal(fields.find(f=>f.key==='gps_anchor').hint,anchorHint);
const noDockHint='Link a dock, then it pins itself the next time it docks with the house view open.';
mower.dock=null;
const noDock=document.createElement('div');
drawObjectShelf(noDock,{kind:'furniture',piece:mower,index:0},{getPlan:()=>plan,canEdit:()=>true,
 queue:work=>pending=pending.then(work),op:async op=>saved.push(op),report:error=>{throw error;}});
assert.ok(noDock.textContent.includes(noDockHint));
assert.equal(selectionFields(plan,refs).find(f=>f.key==='gps_anchor').hint,noDockHint);
mower.dock='dock';

assert.deepEqual(fields.find(f=>f.key==='dock').choices,[{value:'',label:'None'},{value:'dock',label:'Robot home'}]);
assert.deepEqual(fields.find(f=>f.key==='mower_entity').entityDomains,['lawn_mower']);
assert.equal(fields.find(f=>f.key==='mower_entity').parse(''),null);
assert.equal(fields.find(f=>f.key==='bearing_fix_deg').group,'Advanced');
mower.gps_anchor={lat:40,lon:-73};mower.dock=null;
fields=selectionFields(plan,refs);assert.equal(fields.find(f=>f.key==='gps_anchor').display,'Pinned');
assert.equal(fields.find(f=>f.key==='gps_anchor').hint,undefined);
assert.deepEqual(fields.find(f=>f.key==='gps_anchor').operations({lat:0,lon:0}),[]);
assert.deepEqual(fields.find(f=>f.key==='dock').operations('dock')[0].properties,{dock:'dock'});
assert.equal(fields.find(f=>f.key==='deck_width_m').label,'Cut width (m)');
const {drawSelectionCard,selectionCardLayout}=await import(file('static/twin/editor/selection_card.js'));
const {createSelection}=await import(file('static/twin/editor/selection.js'));
const selectionStore=createSelection();selectionStore.set(refs);
const selected=document.createElement('div');document.body.append(selected);
const options={refs,getPlan:()=>plan,getKit:()=>({}),selectionStore,canEdit:()=>true,
 ownSlot:()=>{},applyBatch:async ops=>saved.push(...ops),queue:work=>pending=pending.then(work),
 report:error=>{throw error;},onSaved:()=>{},removeSelection:()=>{}};
const selectedCard=drawSelectionCard(selected,options);await wait(0);
assert.equal(selected.querySelector('[aria-label="GPS anchor"]').textContent,'Pinned');
const anchorLabel=selected.querySelector('[aria-label="GPS anchor"]').parentElement;
assert.notEqual(anchorLabel.parentElement.children[anchorLabel.parentElement.children.indexOf(anchorLabel)+1]?.tagName,'P','no empty readonly hint before it is defined');
assert.ok(!selected.textContent.includes(anchorHint));
assert.ok(selected.querySelector('[aria-label="Linked HA mower"]').getAttribute('list'));
const selectedDock=selected.querySelector('[aria-label="Dock"]');selectedDock.value='dock';
selectedDock.dispatchEvent(new Event('change'));await pending;await wait(0);
assert.deepEqual(saved.pop().properties,{dock:'dock'});
mower.dock='dock';mower.gps_anchor=null;
selectedCard.update(selectionCardLayout(plan,refs,options),refs);
assert.equal(selected.querySelector('[aria-label="GPS anchor"]').textContent,'Not pinned');
assert.ok(selected.textContent.includes(anchorHint));
mower.dock=null;selectedCard.update(selectionCardLayout(plan,refs,options),refs);
assert.ok(selected.textContent.includes(noDockHint),'existing card updates when dock is unlinked');
mower.dock='dock';selectedCard.update(selectionCardLayout(plan,refs,options),refs);
assert.ok(selected.textContent.includes(anchorHint));
mower.gps_anchor={lat:40,lon:-73};selectedCard.update(selectionCardLayout(plan,refs,options),refs);
assert.ok(!selected.textContent.includes(anchorHint),'pinning removes hint on the existing card');
mower.gps_anchor=null;mower.mower_entity=null;selectedCard.update(selectionCardLayout(plan,refs,options),refs);
assert.ok(!selected.textContent.includes(anchorHint),'unlinking removes hint on the existing card');
mower.mower_entity='lawn_mower.robot';selectedCard.update(selectionCardLayout(plan,refs,options),refs);
assert.ok(selected.textContent.includes(anchorHint),'linking restores the unpinned hint');
// The subscription must accept mower entities even when absent in the first poll.
let stream;
globalThis.EventSource=class {constructor(){stream=this;}close(){}};
const sources={robot:{mower:'lawn_mower.robot',position:'device_tracker.robot',battery:'sensor.charge',progress:'sensor.progress'}};
const t=await rig({devices:[],layoutExtra:{mower_sources:sources}});
try {
 assert.deepEqual(t.live.layout().mower_sources,sources);
 assert.ok(stream);
 for(const eid of Object.values(sources.robot)) {
  stream.onmessage({data:JSON.stringify({entity_id:eid,state:{state:'42',attributes:{}}})});
  assert.equal(t.live.peek()[eid].state,'42');
 }
 const before=liveModule.layoutKey(t.live.layout());
 assert.notEqual(before,liveModule.layoutKey({...t.live.layout(),mower_sources:{}}));
 assert.notEqual(before,liveModule.layoutKey({...t.live.layout(),can_edit_house:!t.live.layout().can_edit_house}),'role change remounts the live layer');
} finally {t.cleanup();delete globalThis.EventSource;}
assert.deepEqual(domErrors,[]);
console.log('ok mower shelf, rendered selection card, GPS refresh and live source subscription');
// Built-in placements take the same floor/ground operations and the Model slot
// replaces just the asset, preserving the object identity and mower links.
const {itemOperation}=await import(file('static/twin/editor/library.js'));
const {mowerEntries}=await import(file('static/twin/live/mower_models.js'));
for (const entry of mowerEntries) {
 const site=itemOperation(null,entry,[4,5]);
 assert.deepEqual(site,{op:'add_site_item',list:'furniture',asset:entry.id,object_kind:entry.object_kind,at:[4,5]});
 const room={id:'r',polygon:[[0,0],[10,0],[10,10],[0,10]]};
 const floor=itemOperation({building:{id:'b'},piece:room,kind:'room',point:[5,5,0],surface:'floor'},entry);
 assert.equal(floor.op,'add_item');assert.equal(floor.asset,entry.id);assert.equal(floor.object_kind,entry.object_kind);
 assert.deepEqual(floor.host,{floor:'r',u:.5,v:.5});
 assert.throws(()=>itemOperation({kind:'wall'},entry,[1,2]),/floor or the ground/);
}
let chosen={id:'import-mower',kind:'mower',name:'Picked mower'};
const library={selected:()=>chosen,onSelect:()=>()=>{},reveal:async()=>{}};
mower.asset='builtin-mower';
const slotHost=document.createElement('div');document.body.append(slotHost);
drawObjectShelf(slotHost,{kind:'furniture',piece:mower,index:0},{getPlan:()=>plan,canEdit:()=>true,
 library,queue:work=>pending=pending.then(work),op:async op=>{saved.push(op);Object.assign(mower,op.properties);},report:error=>{throw error;}});
await wait(0);
const slot=slotHost.querySelector('[data-library-slot="Model"]');assert.ok(slot);
assert.equal(slot.querySelector('[data-slot-name]').textContent,'Robot mower');
await press(slot.querySelector('[data-slot-use]'));await pending;await wait(0);
assert.deepEqual(saved.pop().properties,{asset:'import-mower'});assert.equal(mower.object_kind,'mower');
await press(slot.querySelector('[data-slot-clear]'));await pending;
assert.deepEqual(saved.pop().properties,{asset:'builtin-mower'});
// The active multi-selection card exposes the same slot (not just the legacy shelf).
const current=document.createElement('div');document.body.append(current);
drawSelectionCard(current,{...options,library});await wait(0);
const currentSlot=current.querySelector('[data-library-slot="Model"]');assert.ok(currentSlot);
await press(currentSlot.querySelector('[data-slot-use]'));await pending;await wait(0);
assert.deepEqual(saved.pop().properties,{asset:'import-mower'});
assert.deepEqual(domErrors,[]);
console.log('ok built-in library placement and both Model slot hand paths');
"""

if __name__ == '__main__':
    raise SystemExit(run(DRIVER))
