"""Cleaner placement and schema field hand paths, using the editor's real builders."""
from twin_live_node_rig import run
DRIVER = r"""
window.twinObjectSchema=JSON.parse(readFileSync(root+'/static/twin/object_schema.json'));
const {cleanerEntries}=await import(file('static/twin/live/cleaner_models.js'));
const {itemOperation}=await import(file('static/twin/editor/library.js'));
const room={id:'r',name:'Kitchen',level:'l',polygon:[[0,0],[10,0],[10,10],[0,10]]};
const robot={id:'v',object_kind:'robot_vacuum',asset:'builtin-robot-vacuum',vacuum_entity:'vacuum.v',host:{floor:'r',u:.5,v:.5},skip_rooms:['up']};
const plan={buildings:[{id:'b',rooms:[room,{id:'up',name:'Study',level:'upper'}],items:[robot,{id:'d',object_kind:'cleaner_dock',name:'Home'}]}],site:{}};
for(const entry of cleanerEntries){
 const op=itemOperation({building:plan.buildings[0],piece:room,kind:'room',point:[5,5,0],surface:'floor'},entry);
 assert.equal(op.op,'add_item');assert.equal(op.object_kind,entry.object_kind);assert.deepEqual(op.host,{floor:'r',u:.5,v:.5});
 for(const surface of [null,{kind:'wall'},{kind:'room',surface:'ceiling'},{kind:'room',surface:'wall'}])assert.throws(()=>itemOperation(surface,entry,[1,2]),/floor/);
}
const {selectionFields}=await import(file('static/twin/editor/selection_fields.js'));
const fields=selectionFields(plan,[{kind:'item',pieceId:'v',buildingId:'b'}]);
assert.ok(!fields.some(f=>f.key==='map_mirror'),'mirror has a card control, not a shelf field');
assert.ok(!fields.some(f=>['map_anchor','map_rotation_deg','map_mirror'].includes(f.key)));
assert.deepEqual(fields.find(f=>f.key==='vacuum_entity').entityDomains,['vacuum']);
assert.equal(fields.find(f=>f.key==='vacuum_entity').parse(''),null);
for(const kind of ['robot_vacuum','robot_mop']){
 const specs=window.twinObjectSchema.kinds[kind];assert.ok(!('skip_rooms' in specs));
 assert.equal(specs.dock.label,'Home dock');assert.deepEqual(Object.keys(specs).slice(0,2),['vacuum_entity','dock']);
}
const dockSpecs=window.twinObjectSchema.kinds.cleaner_dock;
assert.deepEqual(Object.keys(dockSpecs),['robot','map_anchor','map_rotation_deg','map_mirror']);
assert.deepEqual(dockSpecs.robot.kind,['robot_vacuum','robot_mop']);
const dockFields=selectionFields(plan,[{kind:'item',pieceId:'d',buildingId:'b'}]);
assert.deepEqual(dockFields.filter(f=>!['name','object_kind'].includes(f.key)).slice(0,3).map(f=>f.key),['robot','map_anchor','map_rotation_deg']);
assert.deepEqual(dockFields.find(f=>f.key==='robot').choices.map(c=>c.value),['','v']);
for(const kind of ['robot_vacuum','robot_mop'])for(const key of ['map_anchor','map_rotation_deg','map_mirror'])assert.ok(!(key in window.twinObjectSchema.kinds[kind]));
assert.deepEqual(fields.filter(f=>!['name','object_kind'].includes(f.key)).slice(0,2).map(f=>f.key),['vacuum_entity','dock']);
assert.ok(!fields.some(f=>f.key.startsWith('skip_rooms')));
const {drawObjectShelf}=await import(file('static/twin/editor/object_shelf.js'));
const host=document.createElement('div'),saved=[];let pending=Promise.resolve();
globalThis.fetch=async()=>({ok:true,json:async()=>[]});
drawObjectShelf(host,{kind:'item',piece:robot,building:plan.buildings[0]},{getPlan:()=>plan,canEdit:()=>true,queue:fn=>pending=pending.then(fn),op:async op=>saved.push(op),report:e=>{throw e;}});
const dock=plan.buildings[0].items[1];
for(const link of ['none','explicit','home','unlinked-ha','pinned']){
 delete dock.robot;delete dock.map_anchor;delete robot.dock;robot.vacuum_entity='vacuum.v';
 if(link==='explicit'||link==='unlinked-ha'||link==='pinned')dock.robot=robot.id;
 if(link==='home')robot.dock=dock.id;
 if(link==='unlinked-ha')delete robot.vacuum_entity;
 if(link==='pinned')dock.map_anchor={x:1,y:2};
 const expected=link==='none'?'Link a robot, then it pins itself when it docks.':
  ['explicit','home'].includes(link)?'Pins itself the next time it docks with the house view open.':undefined;
 assert.equal(selectionFields(plan,[{kind:'item',pieceId:'d',buildingId:'b'}]).find(f=>f.key==='map_anchor').hint,expected);
 const shelf=document.createElement('div');
 drawObjectShelf(shelf,{kind:'item',piece:dock,building:plan.buildings[0]},
  {getPlan:()=>plan,canEdit:()=>true,queue:fn=>pending=pending.then(fn),op:async()=>{},report:e=>{throw e;}});
 assert.equal(shelf.textContent.includes('pins itself')||shelf.textContent.includes('Pins itself'),!!expected);
 if(expected)assert.ok(shelf.textContent.includes(expected));
}
delete dock.map_anchor;delete dock.robot;robot.vacuum_entity='vacuum.v';
assert.equal(host.querySelector('[aria-label="Flip map left/right"]'),null);
assert.ok(!host.textContent.includes('Map anchor'));
const shelfOrder=host.querySelectorAll('input,select,output,[data-library-slot]').map(n=>n.getAttribute('aria-label') || n.dataset.librarySlot).filter(n=>!['Object kind','Name'].includes(n));
assert.deepEqual(shelfOrder.slice(0,2),['Linked HA robot','Home dock']);
assert.equal(host.querySelector('[aria-label="Kitchen"]'),null);assert.ok(host.querySelector('[data-library-slot="Model"]'));
for(const tool of ['add-robot-vacuum','add-robot-mop','add-cleaner-dock'])for(const path of ['static/twin/editor/draw.js','static/twin/editor/library.js','static/twin/editor/icons.js','static/twin/editor/scene_tools.js'])assert.ok(readFileSync(root+'/'+path,'utf8').includes(tool),tool+' '+path);

const {drawSelectionCard}=await import(file('static/twin/editor/selection_card.js'));
const {createSelection}=await import(file('static/twin/editor/selection.js'));
const refs=[{kind:'item',pieceId:'v',buildingId:'b'}],selectionStore=createSelection();selectionStore.set(refs);
const scene=document.createElement('div');scene.id='editor-scene';scene.className='editor-shell';document.body.append(scene);
const current=document.createElement('div');document.body.append(current);
drawSelectionCard(current,{refs,getPlan:()=>plan,getKit:()=>({}),selectionStore,canEdit:()=>true,ownSlot:()=>{},queue:fn=>pending=pending.then(fn),applyBatch:async ops=>saved.push(...ops),report:e=>{throw e;},onSaved:()=>{},removeSelection:()=>{}});
assert.ok(current.querySelector('[data-library-slot="Model"]'));
const cardOrder=current.querySelectorAll('input,select,output,[data-library-slot]').map(n=>n.getAttribute('aria-label') || n.dataset.librarySlot).filter(n=>!['Object kind','Name'].includes(n));
assert.deepEqual(cardOrder.slice(0,2),['Linked HA robot','Home dock']);
assert.equal(current.querySelector('[aria-label="Study"]'),null);
// Partial schemas must not synthesize undefined specs in either editor builder.
const {propertyFields}=await import(file('static/twin/objects.js'));
const fullSchema=window.twinObjectSchema;
for(const kind of ['robot_vacuum','robot_mop'])for(const absent of ['name','dock']){
 window.twinObjectSchema=structuredClone(fullSchema);
 if(absent==='name')delete window.twinObjectSchema.common.name;
 else delete window.twinObjectSchema.kinds[kind].dock;
 robot.object_kind=kind;
 let specs,partialFields;
 assert.doesNotThrow(()=>specs=propertyFields(robot,'item'));
 assert.ok(!Object.hasOwn(specs,absent));
 assert.ok(Object.values(specs).every(spec=>spec!==undefined));
 assert.doesNotThrow(()=>partialFields=selectionFields(plan,refs));
 assert.ok(partialFields.every(spec=>spec!==undefined));
 assert.ok(!partialFields.some(spec=>spec.key===absent));
 assert.doesNotThrow(()=>drawObjectShelf(document.createElement('div'),
  {kind:'item',piece:robot,building:plan.buildings[0]},
  {getPlan:()=>plan,canEdit:()=>true,queue:fn=>pending=pending.then(fn),op:async()=>{},report:e=>{throw e;}}));
}
window.twinObjectSchema=fullSchema;robot.object_kind='robot_vacuum';
// Execute the actual add-tool handlers and refusal path, not just the placement helper.
const {createDraw}=await import(file('static/twin/editor/draw.js'));
const drawSource=readFileSync(root+'/static/twin/editor/draw.js','utf8');
const names=[...drawSource.match(/const drawingTools = \[([^\]]+)\]/)[1].matchAll(/'([^']+)'/g)].map(m=>m[1]);
for(const id of [...names.map(n=>'rail-'+n),'rail-delete','rail-add-level','draw-cancel','draw-note','draw-tools','editor-drag-outline']){
 const node=document.createElement('button');node.id=id;document.body.append(node);
}
const abort=new AbortController(),canvas=document.createElement('canvas'),placed=[];
let floor={building:plan.buildings[0],level:{id:'l'},key:'b:l'},surface=null;
const view={renderer3:{domElement:canvas},controls:{enabled:true},state:{},screenOfFloor:()=>[0,0]};
const tools={floor:()=>floor,setTool:()=>{},selection:()=>[],select:()=>{}};
const draw=createDraw({view,tools,getPlan:()=>plan,op:async op=>placed.push(op),gesture:fn=>fn(),canEdit:()=>true,signal:abort.signal,panel:{message:()=>{}},surfaceAt:()=>surface,groundPoint:()=>[5,5]});
for(const [tool,kind]of [['add-robot-vacuum','robot_vacuum'],['add-robot-mop','robot_mop'],['add-cleaner-dock','cleaner_dock']]){
 await press(document.getElementById('rail-'+tool));
 assert.equal(document.getElementById('draw-note').textContent,`Click a floor to place the ${kind.replaceAll('_',' ')}.`);
 const event=new PointerEvent('pointerdown',{pointerId:9,clientX:10,clientY:10});
 surface=null;draw.pointerDown(event);draw.pointerUp(event,false);await wait(0);assert.equal(placed.length,0,'ground is refused');
 surface={kind:'room',surface:'floor',building:plan.buildings[0],piece:room,point:[5,5,0]};
 draw.pointerDown(event);draw.pointerUp(event,false);await wait(0);assert.equal(placed.pop().object_kind,kind);
}
abort.abort();assert.deepEqual(domErrors,[]);console.log('ok cleaner placement handlers and both robot card field orders');
"""
if __name__ == '__main__': raise SystemExit(run(DRIVER))
