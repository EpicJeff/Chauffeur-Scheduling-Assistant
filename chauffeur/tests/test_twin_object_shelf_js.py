"""Object shelf events and object lamps in the existing real-light pool."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from twin_live_node_rig import PRELUDE, run

DRIVER = r"""
const objects = await import(file('static/twin/objects.js'));
window.twinObjectSchema = JSON.parse(readFileSync(root + '/static/twin/object_schema.json'));
const {drawObjectShelf} = await import(file('static/twin/editor/object_shelf.js'));
// This synthetic model has no parts; the later transport double owns rounds.
const {rememberImport}=await import(file('static/twin/twin_library.js'));
rememberImport({id:'import-chair',revision:1,parts:[]});
const host=document.createElement('div');document.body.append(host);
const record={piece:{id:'chair',at:[1,2]},kind:'furniture',index:0,building:null};
const saved=[];let pending=Promise.resolve();
drawObjectShelf(host,record,{canEdit:()=>true,queue:work=>pending=pending.then(work),op:async op=>saved.push(op),report:error=>{throw error;}});
assert.equal(host.querySelector('[aria-label="Model_materials"]'),null,'part maps need part controls, never a text input');
const {selectionFields}=await import(file('static/twin/editor/selection_fields.js'));
const objectFields=selectionFields({buildings:[],site:{furniture:[record.piece]}},[{kind:'furniture',pieceId:'chair'}]);
assert.ok(objectFields.some(field=>field.key==='scale'));
assert.ok(!objectFields.some(field=>field.key==='model_materials'),'set Properties must not offer part maps as text');
for(const key of ['pitch','roll']) {
 const control=host.querySelector(`[aria-label="${key==='pitch'?'Pitch':'Roll'} (degrees)"]`);
 assert.ok(control,'free shelf '+key);control.value=key==='pitch'?'25.123456':'-18.5';
 control.dispatchEvent(new Event('change'));await pending;
 const operation=saved.pop();assert.equal(operation.op,'set_object');
 assert.equal(operation.properties[key],Number(control.value));Object.assign(record.piece,operation.properties);
 const fields=selectionFields({buildings:[],site:{furniture:[record.piece]}},[{kind:'furniture',pieceId:'chair'}]);
 const row=fields.find(field=>field.key===key);assert.equal(row.value,Number(control.value));
 assert.deepEqual(row.operations(row.parse('32.125'))[0].properties,{[key]:32.125});
}
const building={id:'free-building',levels:[],walls:[],rooms:[],items:[{id:'free-item',asset:'import-chair',position:[1,2,0]}]};
const freeFields=selectionFields({buildings:[building],site:{}},[{kind:'item',pieceId:'free-item',buildingId:building.id}]);
assert.ok(freeFields.some(field=>field.key==='pitch'));assert.ok(freeFields.some(field=>field.key==='roll'));
const hostedItem={...building.items[0],host:{floor:'room',u:.5,v:.5}};
building.items=[hostedItem];
const hostedFields=selectionFields({buildings:[building],site:{}},[{kind:'item',pieceId:'free-item',buildingId:building.id}]);
assert.ok(!hostedFields.some(field=>['pitch','roll'].includes(field.key)));
const hostedShelf=document.createElement('div');
drawObjectShelf(hostedShelf,{piece:hostedItem,kind:'item',building},{canEdit:()=>true,queue:work=>pending=pending.then(work),op:async op=>saved.push(op),report:error=>{throw error;}});
assert.equal(hostedShelf.querySelector('[aria-label="Pitch (degrees)"]'),null);
assert.equal(hostedShelf.querySelector('[aria-label="Roll (degrees)"]'),null);
const clearButton=node=>[...node.querySelectorAll('button')].find(b=>b.textContent==='Clear tilt');
assert.equal(clearButton(hostedShelf),undefined,'clean hosted shelf has no recovery action');
assert.ok(!hostedFields.some(field=>field.key==='clear_tilt'));
assert.ok(!freeFields.some(field=>field.key==='clear_tilt'),'free tilt uses its ordinary fields');
for(const kind of ['item','anchor']) {
 const piece={id:'legacy-'+kind,host:{wall:'wall',at:4,z:2,side:'left'},pitch:20,roll:-12};
 const owner={id:'legacy-building',items:kind==='item'?[piece]:[],anchors:kind==='anchor'?[piece]:[]};
 const record={kind,piece,building:owner},legacy=document.createElement('div');
 const fields=selectionFields({buildings:[owner],site:{}},[{kind,pieceId:piece.id,buildingId:owner.id}]);
 const action=fields.find(f=>f.key==='clear_tilt');assert.equal(action.type,'action');assert.equal(action.label,'Clear tilt');
 const expected={op:'set_object',building:owner.id,id:piece.id,properties:{pitch:0,roll:0}};
 assert.deepEqual(action.operations(true),[expected]);
 drawObjectShelf(legacy,record,{canEdit:()=>true,queue:work=>pending=pending.then(work),op:async op=>saved.push(op),report:error=>{throw error;}});
 assert.ok(clearButton(legacy));await press(clearButton(legacy));await pending;
 assert.deepEqual(saved.pop(),expected,'one clear operation for '+kind);
 const locked=document.createElement('div');
 drawObjectShelf(locked,record,{canEdit:()=>false,queue:work=>pending=pending.then(work),op:async op=>saved.push(op),report:error=>{throw error;}});
 assert.equal(clearButton(locked),undefined,'read-only shelf omits recovery');
 const refs=[{kind,pieceId:piece.id,buildingId:owner.id}],plan={buildings:[owner],site:{}};
 assert.ok(!selectionFields(plan,refs,{canEdit:()=>false}).some(f=>f.key==='clear_tilt'));
 const {selectionCardLayout}=await import(file('static/twin/editor/selection_card.js'));
 const editableLayout=selectionCardLayout(plan,refs,{getKit:()=>({}),canEdit:()=>true});
 const lockedLayout=selectionCardLayout(plan,refs,{getKit:()=>({}),canEdit:()=>false});
 assert.notEqual(editableLayout.structure,lockedLayout.structure,'permission changes redraw selection recovery');
}
const scale=host.querySelector('[aria-label="Scale (factor)"]');assert.ok(scale);scale.value='1.5';scale.dispatchEvent(new Event('change'));await pending;
assert.deepEqual(saved.pop(),{op:'set_object',list:'furniture',index:0,properties:{scale:1.5}});
const tint=host.querySelector('[aria-label="Material tint"]');tint.value='#abcdef';tint.dispatchEvent(new Event('change'));await pending;
assert.equal(saved.pop().properties.tint,'#abcdef');
const shadow=host.querySelector('[aria-label="Casts shadow"]');shadow.checked=false;shadow.dispatchEvent(new Event('change'));await pending;
assert.equal(saved.pop().properties.casts_shadow,false);
assert.ok(host.querySelector('details'));host.remove();
assert.deepEqual(domErrors,[]);console.log('ok actual shelf saves exact scale, tint and shadow through model ops');

// Hosted items use the card's Size/Turn fields, not the free-object shelf's
// Scale/Yaw fields. Exercise their real save queue and history together.
const {createCards}=await import(file('static/twin/editor/cards.js'));
const {createHistory}=await import(file('static/twin/editor/history.js'));
const card=document.createElement('aside');card.id='piece-card';document.body.append(card);
for(const id of ['rail-undo','rail-redo']){const button=document.createElement('button');button.id=id;document.body.append(button);}
let plan={buildings:[{id:'b',levels:[],walls:[],rooms:[],items:[{id:'imported-chair',kind:'imported',asset:'import-chair',host:{floor:'room',u:.5,v:.5}}]}],site:{}};
const item=()=>plan.buildings[0].items[0],snapshots=new Map([[1,structuredClone(plan)]]),operations=[],reverted=[],alerts=[];
let round=1,releaseSize,holdSize=false,editable=true;
window.showGlobalAlert=text=>alerts.push(text);
const abort=new AbortController();let cards;
const history=createHistory({getRound:()=>round,getBuild:()=>null,canEdit:()=>true,refresh:async()=>cards.draw(),signal:abort.signal});
const commit=operation=>history.perform(async()=>{
 operations.push(operation);
 if(holdSize&&operation.field==='scale'){holdSize=false;await new Promise(resolve=>releaseSize=resolve);}
 plan=structuredClone(plan);
 const changed=[...(plan.buildings[0].items||[]),...(plan.buildings[0].anchors||[])].find(p=>p.id===operation.id);
 if(operation.op==='set_object')Object.assign(changed,operation.properties);else changed[operation.field]=operation.value;
 snapshots.set(++round,structuredClone(plan));cards.draw();
});
cards=createCards({getPlan:()=>plan,getLabel:()=> 'Imported chair',getKit:()=>({}),canEdit:()=>editable,op:commit,edit:commit,ask(){},select(){}});
const selection={pieceId:'imported-chair',buildingId:'b'};
const inputFor=text=>card.querySelectorAll('label').find(label=>label.firstChild?.textContent===text)?.querySelector('input');
const until=async predicate=>{for(let i=0;i<200&&!predicate();i++)await wait(5);assert.ok(predicate(),'shelf save completes');};
globalThis.fetch=window.fetch=async(_url,options)=>{const {round:target}=JSON.parse(options.body);reverted.push(target);plan=structuredClone(snapshots.get(target));snapshots.set(++round,structuredClone(plan));return {ok:true,text:async()=>JSON.stringify({round})};};
cards.draw(selection);assert.equal(item().rotation,undefined);assert.equal(inputFor('Turn').value,'0');
// A previous Size response may arrive while the next field is being typed.
// Browser removal of a focused input does not emit its pending change event.
holdSize=true;const size=inputFor('Size');size.value='150';size.dispatchEvent(new Event('change'));await until(()=>!!releaseSize);
const turn=inputFor('Turn');turn.focus();turn.value='90';turn.dispatchEvent(new InputEvent('input',{bubbles:true}));
releaseSize();await until(()=>item().scale===1.5);await wait(10);
assert.ok(inputFor('Turn')===turn,'finishing Size must retain the focused Turn input');assert.equal(turn.isConnected,true);assert.equal(turn.value,'90');
turn.dispatchEvent(new KeyboardEvent('keydown',{key:'Tab',bubbles:true}));turn.blur();turn.dispatchEvent(new Event('change',{bubbles:true}));
await until(()=>item().rotation===90&&!document.getElementById('rail-undo').disabled);
const savedTurn=inputFor('Turn');savedTurn.dispatchEvent(new Event('change'));savedTurn.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter'}));await wait(10);
assert.deepEqual(operations,[{op:'set',building:'b',id:'imported-chair',field:'scale',value:1.5},{op:'set',building:'b',id:'imported-chair',field:'rotation',value:90}]);
await press(document.getElementById('rail-undo'));await until(()=>reverted.length===1&&!document.getElementById('rail-redo').disabled);
assert.equal(item().rotation,undefined);assert.equal(item().scale,1.5,'one undo removes only Turn');
await press(document.getElementById('rail-undo'));await until(()=>reverted.length===2&&document.getElementById('rail-undo').disabled);
assert.equal(item().scale,undefined);assert.equal(document.getElementById('rail-undo').disabled,true,'Size and Turn added exactly two history steps');
await press(document.getElementById('rail-redo'));await until(()=>reverted.length===3&&!document.getElementById('rail-redo').disabled);
assert.equal(item().scale,1.5);assert.equal(item().rotation,undefined);
await press(document.getElementById('rail-redo'));await until(()=>reverted.length===4&&!document.getElementById('rail-undo').disabled);
assert.equal(item().rotation,90);assert.equal(document.getElementById('rail-redo').disabled,true);assert.deepEqual(alerts,[]);
Object.assign(item(),{pitch:20,roll:-12});snapshots.set(round,structuredClone(plan));cards.draw();
assert.ok(clearButton(card),'single-piece Properties exposes recovery');
editable=false;cards.draw();assert.equal(clearButton(card),undefined,'permission loss removes recovery');
editable=true;cards.draw();assert.ok(clearButton(card),'permission restored redraws recovery');
const count=operations.length;
await press(clearButton(card));await until(()=>item().pitch===0&&item().roll===0);await wait(10);
assert.equal(operations.length,count+1,'one undoable edit clears both angles');
assert.deepEqual(operations.at(-1),{op:'set_object',building:'b',id:'imported-chair',properties:{pitch:0,roll:0}});
assert.equal(clearButton(card),undefined,'recovery disappears after clearing');
await press(document.getElementById('rail-undo'));await until(()=>item().pitch===20&&item().roll===-12);await wait(10);
assert.ok(clearButton(card),'undo restores tilt and recovery');
await press(document.getElementById('rail-redo'));await until(()=>item().pitch===0&&item().roll===0);await wait(10);
assert.equal(clearButton(card),undefined);assert.deepEqual(alerts,[]);
const {planLooks}=await import(file('static/twin/model_looks.js'));
const lowModel={id:'import-chair',revision:2,model:'model.glb',size:[1,1,1],parts_version:1,texture_density:16,
  parts:['seat','base'].map(key=>({key,name:key,has_normal_map:true}))};
rememberImport(lowModel);
plan.buildings[0].items.push({...item(),id:'other-chair',texture_density:64});
cards.draw();
const low=card.querySelector('[data-copy-on-low]');
assert.ok(low);assert.equal(!!low.open,false);
const revert=globalThis.fetch;
let reads=0;
globalThis.fetch=async (url,options)=>{
 if (!String(url).endsWith('/api/house/looks')) return revert(url,options);
 reads++;
 const key=planLooks(plan,{records:{'import-chair':lowModel}}).byCopy.get('b:imported-chair');
 return Response.json({version:1,looks:{[key]:{draws:1,original_draws:3,width:512,height:256}}});
};
assert.equal(reads,0);
low.open=true;low.dispatchEvent(new Event('toggle'));await until(()=>reads===1 && low.textContent.includes('Merged: 1 draw instead of 3'));
assert.match(low.textContent,/Uses 64, asked for by another copy/);
document.dispatchEvent(new Event('twin-looks-changed'));await until(()=>reads===2);
assert.equal(low.querySelector('[data-look-field="normal_maps"]').children[0].textContent,'As the model (Auto: on)');
const editLow=async (field,value,expected)=>{
 const control=card.querySelector(`[data-look-field="${field}"]`);
 control.value=value;control.dispatchEvent(new Event('change'));
 await until(()=>item()[field]===expected);
 assert.deepEqual(operations.at(-1),{op:'set_object',building:'b',id:'imported-chair',properties:{[field]:expected}});
};
await editLow('texture_density','32',32);
await editLow('keep_materials','true',true);
await until(()=>card.querySelector('[data-look-field="texture_density"]')?.disabled===false);
await editLow('texture_density','',null);
await editLow('keep_materials','',null);
await editLow('normal_maps','true',true);
await editLow('normal_maps','',null);
globalThis.fetch=revert;
plan.buildings[0].anchors=[{id:'linked-anchor',kind:'switch',device:'sensor.motion',host:{floor:'room',u:.5,v:.5},pitch:20,roll:-12}];
cards.draw({pieceId:'linked-anchor',buildingId:'b'});
assert.ok(clearButton(card),'linked anchor Properties exposes zero-only recovery');
await press(clearButton(card));await until(()=>plan.buildings[0].anchors[0].pitch===0);await wait(10);
assert.deepEqual(operations.at(-1),{op:'set_object',building:'b',id:'linked-anchor',properties:{pitch:0,roll:0}});
assert.equal(clearButton(card),undefined,'linked anchor recovery disappears after clearing');
abort.abort();card.remove();console.log('ok imported item Size then missing-zero Turn to 90 survives a delayed Size save; exactly one history step per edit, undo and redo');

const {mountModes}=await import(file('static/twin/live/modes.js'));
const controls=document.createElement('div');controls.id='twin-controls';document.body.append(controls);
const scene=new THREE.Scene(), lamp=objects.applyObject(new THREE.Mesh(new THREE.BoxGeometry(1,2,1),new THREE.MeshStandardMaterial()),
 {id:'lamp',object_kind:'lamp',light_entity:'light.desk',emissive_color:'#ffffff'},{units:1,id:'b:lamp'});scene.add(lamp);
const canvas=document.createElement('canvas');document.body.append(canvas);
const view={scene,tier:'low',renderer3:{domElement:canvas},camera:new THREE.PerspectiveCamera(),controls:{target:new THREE.Vector3()},
 groups:{levels:{'b:L1':new THREE.Group()}},plan:{buildings:[{id:'b',items:[{id:'lamp',host:{floor:'room',u:.5,v:.5}}],rooms:[{id:'room',level:'L1'}],walls:[],levels:[]}]} };
const states={'light.desk':{state:'on',attributes:{brightness:128,rgb_color:[0,64,255]}}};
const live={layout:()=>({markers:[],rooms:[]}),peek:()=>states,stale:()=>false,rooms:()=>[],subscribe:()=>()=>{},
 energy:()=>({}),setMode(){},getMode:()=> 'all'};
const modes=mountModes(view,live);modes.setMode('lights');
let rows=modes.lights();assert.equal(rows.length,1);assert.equal(rows[0].device,'object:b:lamp');assert.equal(rows[0].real,true);
assert.deepEqual(rows[0].rgb,[0,64,255]);assert.ok(Math.abs(lamp.material.emissiveIntensity-128/255)<.00001);
const pool=[];scene.traverse(o=>{if(o.isPointLight)pool.push(o);});assert.equal(pool.length,4);
const material=lamp.material;states['light.desk'].state='off';modes.update();assert.equal(material.emissiveIntensity,0);
states['light.desk'].state='on';modes.update();assert.equal(lamp.material,material);assert.equal(pool.filter(l=>l.parent).length,4);
view.groups.levels['b:L1'].visible=false;modes.draw();assert.equal(modes.lights()[0].real,false);
modes.stop();console.log('ok linked object lamp follows HA state in the same fixed four-light pool, retains material and follows floor visibility');
// A view that glows what is brighter than white draws the lit shade and bulb above white.
view.emitterGain=3;view.groups.levels['b:L1'].visible=true;
const bright=mountModes(view,live);bright.setMode('lights');
assert.ok(Math.abs(lamp.material.emissiveIntensity-3*128/255)<.00001);
const bulbs=scene.children.filter(o=>o.isMesh&&o.material.isMeshBasicMaterial&&o.geometry.type==='SphereGeometry'&&o.visible);
assert.equal(bulbs.length,1);assert.ok(Math.abs(bulbs[0].material.color.b-3)<.00001);assert.equal(bulbs[0].material.color.r,0);
assert.equal(bright.lights()[0].intensity,128/255,'the lamp itself is no brighter');
bright.stop();controls.remove();console.log('ok a glowing view draws the lit shade and bulb three times brighter and leaves the lamp output alone');
"""

if __name__ == '__main__':
    sys.exit(run(DRIVER, timeout=90))
