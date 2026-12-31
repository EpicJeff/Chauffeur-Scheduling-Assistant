"""Lost-edit regression: real editor boot, mutations, history, API and cards.

Only transport, the renderer and unrelated panels are doubles. Fixture markers
use the real device placement and fixture editor. No browser.
"""
from pathlib import Path
import re
import sys
from twin_live_node_rig import run

ROOT = Path(__file__).resolve().parents[1]

STUBS = r"""
import {createCards} from 'CARDS_URL';
export const mountTwin=async()=>globalThis.editorView;
export const mountSlowFrameGuard=()=>{};
export const mountViewMode=()=>{};
export const mountLightPreview=()=>null;
export const mountGameView=()=>{};
export const runDirector=async()=>{};
export const createPanel=()=>({message(){},readOnly(){},events(){},reset(){},dispose(){}});
export function createSceneTools(options){
 let selection=null,delegate=null,members=[];
 const selectionStore={members:()=>members,kinds:()=>new Map([['opening',members]]),clear:()=>select(null),set(refs){
  members=refs;selection=refs[0]||null;
  // Scene tools notify the delegate before drawing a multi-selection card.
  if(refs.length>1)delegate?.selectionChanged?.({id:'__selection_set__'});
  cards.draw(selection);
  if(refs.length<=1)delegate?.selectionChanged?.({id:selection?.pieceId});
 }};
 const cards=createCards({...options,selectionStore,getLabel:()=> 'this piece',getSelection:()=>({}),ask(){},select});
 function select(value){selectionStore.set(value?.pieceId?[value]:[]);}
 return {select,selectionStore,selectedMembers:()=>members,setTool(){},selected:()=>selection,selection:()=>({}),floor:()=>({building:options.getPlan().buildings[0]}),refresh(){delegate?.selectionChanged?.({id:selection?.pieceId,refreshing:true});cards.draw(selection);},refreshCard(){cards.draw(selection);},
   haLink:{state:()=>({available:false,devices:[]}),setPlacement(value){globalThis.historyPlacement=value;}},
   clipboard:globalThis.historyTestClipboard,drawFloors(){},delegate(value){delegate=value;},dragging:()=>false,refreshLink:async()=>{},handles:()=>[]};
}
export const createDraw=()=>({cancel(){}});
export const createLotTools=()=>({cancel(){globalThis.historyLotCancels=(globalThis.historyLotCancels||0)+1;},dragging:()=>false,handles:()=>[]});
export const createTerrainTools=()=>({refresh(){},cancel(){},selectionChanged(){}});
export const streetView=()=>null,streetSegment=()=>null;
export const createRoofTools=()=>({cancel(){},addDormer(){}});
export const createLibrary=options=>(globalThis.libraryOptions=options,globalThis.historyLibraryListeners=new Set(),{refresh(){},selected:()=>globalThis.historyLibraryMaterial||null,onSelect(fn){historyLibraryListeners.add(fn);return()=>historyLibraryListeners.delete(fn);},reveal:async()=>{}});
export const createFlags=()=>({refresh(){globalThis.sceneRenders++;}});
export const createPauses=()=>({sync(){},current:()=>null,dismissed:()=>false,dismiss(){}});
export const applyRegistration=(_,p)=>p,invertRegistration=(_,p)=>p;
export const createTimeline=()=>({sync(){},preview:()=>null});
export const createPlace=()=>({sync(){},isOpen:()=>false});
export const createBuildGhosts=()=>({clear(){},sync(){},settle(){},count:()=>0});
export const createStatusChip=()=>({update(){}});
export const createBakeQueue=()=>({connected:()=>false,setRound(){},dispose(){}});
export const createLookQueue=options=>(globalThis.lookQueueOptions=options,{
 request(reason){(globalThis.lookRequests ||= []).push(reason);},dispose(){globalThis.lookQueueDisposed=true;}
});
export const rememberBedPlantNote=()=>{};
export const startEditorBake=()=>{};
export const startFinishedLightBake=()=>{};
export const createSteps=()=>({render(){},open(){},close(){},activate(){}});
export const createChecks=()=>({sync(){},dismiss(){}});
export const mountHouses=options=>(globalThis.houseOptions=options,{sync(){}});
"""

DRIVER = r"""
let passed=0;const ok=text=>{passed++;console.log('  ok '+text);};
try {
 const THREE=await import('three');
 globalThis.sceneRenders=0;
 for(const id of config.ids){const node=document.createElement('div');node.id=id;document.body.append(node);}
 const alerts=[];window.showGlobalAlert=text=>alerts.push(text);window.promptConfirm=async()=>true;
 location.search='?test=1';
 const {createHistory,CHANGED_SINCE}=await import(file('static/twin/editor/history.js'));
 const deferred=()=>{let resolve;const promise=new Promise(r=>resolve=r);return {promise,resolve};};
 const until=async predicate=>{for(let i=0;i<200&&!predicate();i++)await wait(5);assert.ok(predicate(),'operation completes within the test deadline');};

 // The shared owner must serialize work itself, including work outside cards.
 let round='a',entered=[],editable=true;
 const firstGate=deferred(),abort=new AbortController();
 const h=createHistory({getRound:()=>round,getBuild:()=>null,canEdit:()=>editable,refresh:async()=>{},signal:abort.signal});
 const first=h.perform(async()=>{entered.push(round);await firstGate.promise;round='b';return 1;});
 const second=h.perform(async()=>{entered.push(round);round='c';return 2;});
 // Observe rejection immediately too, so the pre-fix failure is diagnostic.
 const both=Promise.all([first,second]);both.catch(()=>{});
 await wait(10);assert.deepEqual(entered,['a']);firstGate.resolve();assert.deepEqual(await both,[1,2]);
 assert.deepEqual(entered,['a','b']);abort.abort();
 ok('back-to-back mutations wait and the second runs against the first completed round');

 // Boot the actual editor with the actual history/API/cards. The fake server
 // stores complete rounds and honours op, legacy edit and revert requests.
 let plan={buildings:[{id:'b',name:'House',base:2,levels:[{id:'L1',elevation:0,ceiling:10}],rooms:[],walls:[],roofs:[],
  solar_zones:[{id:'z',roof:'roof',plane:[0,0,10],rect:[28,28,32,34]}],
  openings:[{id:'door',kind:'door',width:3,sill:0,head:7,at:4,state:'ghost'}]}],site:{},
  effect_fixtures:[{id:'effect-test',type:'fountain',shape:'point',ref:'floor',building:'b',level:'L1',at:[10,12,1],offset_ft:.5}],
  light_fixtures:{'light.test':[{id:'light-test',shape:'point',ref:'floor',building:'b',level:'L1',at:[20,22,2],offset_ft:.25}]}};
 let seq=0,rounds=[{id:0}],saved=new Map([[0,structuredClone(plan)]]),holdResponse=null,holdRender=null;
 const writes=[],reverts=[];let sheetReads=0,stateReads=0,failSheets=false,sessionStarts=0,settles=0;
 const response=(status,body)=>({ok:status<400,status,text:async()=>JSON.stringify(body)});
 let publishedRound=0;
 const state=()=>({plan:structuredClone(plan),model:structuredClone(plan),rounds:structuredClone(rounds),cost:{},build:null,published:{round:publishedRound}});
 const record=()=>{const id=++seq;saved.set(id,structuredClone(plan));rounds.push({id});return id;};
 const piece=id=>plan.buildings[0].solar_zones.concat(plan.buildings[0].openings).find(p=>p.id===id);
 globalThis.fetch=window.fetch=async(url,init={})=>{
  const path=String(url).split('api/house/')[1];
  if(path==='materials')return response(200,{materials:[]});
  if(path==='editor/library')return response(200,{materials:[],items:[]});
  if(path==='twin/weather-state')return response(200,{lawn:{grass_type:'cool'}});
  if(path==='editor/start-over'&&!config.case){plan={buildings:[],site:{}};rounds=[];record();return response(200,state());}
  if(path==='editor/sheets'){sheetReads++;if(failSheets)throw Error('Sheets temporarily unavailable');return response(200,{sources:[],page_roles:[],place:{buildings:[{id:'b'}]}});}
  if(path==='twin/kit/modern_farmhouse')return response(200,{});
  if(path==='twin/revision')return {...response(200),json:async()=>({round:publishedRound,looks:'new manifest'})};
  if(path==='editor/state'){stateReads++;return response(200,state());}
  if(path==='editor/session'){sessionStarts++;return response(200,{cleaned:250,saved:{name:'Before cleanup 2026-11-16'}});}
  if(path==='twin/revert'){
   const {round}=JSON.parse(init.body);reverts.push(round);plan=structuredClone(saved.get(round));return response(200,{round:record()});
  }
  const body=JSON.parse(init.body),op=body.op||body.edit;writes.push({path,op:structuredClone(op)});
  if(holdResponse){const gate=holdResponse;holdResponse=null;await gate.promise;}
  if(op.op==='refuse')return response(400,{error:'That opening no longer exists. Reload the house and choose another.'});
  if(op.op==='update_effect_fixture')Object.assign(plan.effect_fixtures.find(f=>f.id===op.id),op.change);
  else if(op.op==='update_light_fixture')Object.assign(plan.light_fixtures[op.entity_id].find(f=>f.id===op.id),op.change);
  else if(op.op==='update_solar_zone')Object.assign(piece(op.id),op);
  else if(op.op==='set_solar_source')plan.solar_source_roof=op.roof;
  else if(op.op==='resize_opening')piece(op.id).width=op.width;
  else if(op.op==='set_material'){
   const building=plan.buildings.find(b=>b.id===op.target.building);
   (building.materials||={})[op.target.role]=op.material;
  }
  else if(op.op==='set_yard_look'){
   const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
   plan=applyLocal(plan,op).plan;
  }
  else if(op.op==='accept')for(const id of op.pieces)piece(id).state='settled';
  else if(op.op==='set')piece(op.id||op.piece)[op.field]=op.value;
  else assert.fail('unexpected mutation '+JSON.stringify(op));
  record();return response(200,{...state(),words:'Saved the change.',summary:'Saved the change.'});
 };
 const canvas=document.createElement('canvas');document.body.append(canvas);
 globalThis.editorView={scene:new THREE.Group(),renderer3:{domElement:canvas},camera:new THREE.PerspectiveCamera(),controls:{enabled:true},
  plan:null,state:{time:'now',unlit:false},afterNextRender:async()=>{},
  acceptPlan(p){this.plan=p;},
  async settle(p,{selection=null}={}){settles++;await this.rebuild(p);return {path:'rebuild',selection};},
  setTime(time){this.state.time=time;},setUnlit(on){this.state.unlit=on;},dispose(){},rebuild:async (p,options)=>{
  editorView.rebuildOptions=options;
  editorView.plan=p;if(holdRender){const gate=holdRender;holdRender=null;await gate.promise;}
 }};
 const {createClipboard}=await import(file('static/twin/editor/clipboard.js'));
 globalThis.historyTestClipboard=createClipboard({getPlan:()=>({buildings:[],site:{planting:[{id:'reset-plant',at:[20,20]}]}})});
 assert.ok(config.stubs.includes('CARDS_URL'),'stub module patch exists');
 const stubs='data:text/javascript,'+encodeURIComponent(config.stubs.replace('CARDS_URL',file('static/twin/editor/cards.js')));
 const realBakeQueue=await import(file('static/twin/editor/bake_queue.js')),stubBakeQueue=await import(stubs);
 for(const key of ['createBakeQueue','startEditorBake','startFinishedLightBake']){
  assert.equal(typeof realBakeQueue[key],'function','real bake queue export '+key);
  assert.equal(typeof stubBakeQueue[key],'function','stub matches real bake queue export '+key);
 }
 registerHooks({resolve(spec,ctx,next){
  if(ctx.parentURL===file('static/twin/editor/editor.js')&&!['./api.js','./history.js','./lighting.js','./edit_queue.js','./local_ops.js','./icons.js','./dock.js','./dialog.js','./context_menu.js','./house_materials.js','./visibility.js','./device_placement.js','../bed_plants.js','../scene_parity.js','./scene_search_target.js'].includes(spec))return {url:stubs,shortCircuit:true};
  return next(spec,ctx);
 }});
 const {boot}=await import(file('static/twin/editor/editor.js'));await boot();assert.ok(window.__editor.ready, alerts.join('\n'));
 assert.equal(sessionStarts,1);
 assert.deepEqual(alerts,['Older history was cleared. A copy of the house was saved as Before cleanup 2026-11-16.']);alerts.length=0;
 ok('editor starts one session and reports its saved cleanup copy');
 assert.ok(lookRequests.includes('opened'));
 const requestsAtOpen=lookRequests.length, readsAtOpen=stateReads;
 document.dispatchEvent(new Event('chf-twin-update'));await wait(5);
 assert.equal(lookRequests.length,requestsAtOpen,'a look manifest event does not requeue');
 assert.equal(stateReads,readsAtOpen,'a look manifest event does not reload the draft');
 publishedRound=1;document.dispatchEvent(new Event('chf-twin-update'));
 await until(()=>lookRequests.length===requestsAtOpen+1);
 assert.equal(lookRequests.at(-1),'published');
 document.dispatchEvent(new Event('chf-server-update'));
 assert.equal(lookRequests.at(-1),'chf-server-update');
 ok('look requests follow published and Library changes while look list events leave the draft alone');
 assert.equal(libraryOptions.history,houseOptions.history,'Library shares the editor history owner');
 await libraryOptions.refreshModels();assert.equal(editorView.rebuildOptions,undefined);
 ok('model-record refresh uses ordinary rebuild even without a new house round');
 assert.equal(editorView.state.time,'day');assert.equal(editorView.state.unlit,false);
 const hooks=window.__twinEditor,card=document.getElementById('piece-card');
 const button=text=>card.querySelectorAll('button').find(b=>b.textContent===text);
 const current=()=>rounds.at(-1).id;

 // Real applyOpNow -> local_ops -> device placement -> fixture marker meshes.
 // Use a floor reference and offset so these assert resolved scene coordinates,
 // rather than just copying the fixture's stored `at`. A renderScene pass
 // would repair stale markers and hide the regression, so count its flags hook.
 await wait(20); // Let boot's asynchronous HA-link refresh finish first.
 const marker=id=>editorView.scene.getObjectByName('editor-light-fixtures').children.find(m=>m.userData.fixtureId===id);
 const assertPosition=(id,at)=>{
  assert.ok(marker(id),id+' has an editor marker');
  const expected=[at[0]*.3048,at[2]*.3048,-at[1]*.3048];
  marker(id).position.toArray().forEach((v,i)=>assert.ok(Math.abs(v-expected[i])<1e-9,
   `${id} marker axis ${i}: expected ${expected[i]}, got ${v}`));
 };
 assertPosition('effect-test',[10,12,3.5]);assertPosition('light-test',[20,22,4.25]);
 for(const [operation,resolved] of [
  [{op:'update_effect_fixture',id:'effect-test',change:{at:[14,16,3]}},[14,16,5.5]],
  [{op:'update_light_fixture',entity_id:'light.test',id:'light-test',change:{at:[24,26,4]}},[24,26,6.25]],
 ]){
  const renders=sceneRenders,beforeSettles=settles,reads=stateReads;
  await hooks.op(operation);
  assertPosition(operation.id,resolved);
  await until(()=>stateReads>reads); // Include the save's background refreshState.
  assertPosition(operation.id,resolved);
  assert.equal(settles,beforeSettles+1,'one local scene settle');
  assert.equal(sceneRenders,renders,'fixture move must not need renderScene');
  ok(operation.op+' refreshes its real resolved marker without renderScene');
 }

 const zoneResize=hooks.op({op:'update_solar_zone',building:'b',id:'z',rect:[28,28,36,34]});
 // Hold the rebuild after the real op response updates the card, exactly as
 // Chromium did: the count is new while perform() is still awaiting render.
 // Set the gate synchronously before the request continuation runs.
 const renderGate=deferred();holdRender=renderGate;
 window.__editor.clickPiece('z','b');await until(()=>card.textContent.includes('2 panels'));
 const beforeSource=writes.length;await press(button('Solar ribbon starts here'));
 assert.equal(writes.length,beforeSource);assert.equal(plan.solar_source_roof,undefined);
 renderGate.resolve();await zoneResize;await until(()=>editorView.plan.solar_source_roof==='roof');
 assert.deepEqual(piece('z').rect,[28,28,36,34]);assert.equal(writes.at(-1).op.op,'set_solar_source');
 assert.deepEqual(alerts,[]);
 ok('actual solar card source click survives the resize save and delayed rebuild');

 await until(()=>!document.getElementById('rail-undo').disabled);
 await press(document.getElementById('rail-undo'));await until(()=>reverts.length===1&&!document.getElementById('rail-redo').disabled);
 assert.equal(plan.solar_source_roof,undefined);assert.deepEqual(piece('z').rect,[28,28,36,34]);
 await press(document.getElementById('rail-redo'));await until(()=>reverts.length===2&&!document.getElementById('rail-undo').disabled);
 assert.equal(plan.solar_source_roof,'roof');assert.deepEqual(piece('z').rect,[28,28,36,34]);
 ok('queued edits keep distinct fresh-round undo and redo steps');
 // Keep a building selected, as in Scene > Change the house > House materials.
 // Real refresh notifications must preserve both the page and its live slots.
 window.__editor.clickPiece('b','b');
 const lotCancels=globalThis.historyLotCancels||0;
 await press(document.getElementById('menu-house-materials'));
 assert.equal(historyLotCancels,lotCancels+1,'opening House materials cancels the Lot draw tool');
 const shelf=document.getElementById('house-materials'),pane=shelf.querySelector('[data-library-slot="Panes"]');
 const subscriptions=historyLibraryListeners.size;
 const assertShelf=()=>{
  assert.equal(shelf.hidden,false);assert.equal(shelf.parentElement.hidden,false);
  assert.equal(shelf.querySelector('[data-library-slot="Panes"]'),pane,'refresh keeps the same slot');
  assert.equal(historyLibraryListeners.size,subscriptions,'slot subscriptions remain live');
  assert.ok(subscriptions>0);
 };
 const chooseMaterial=id=>{globalThis.historyLibraryMaterial={kind:'material',id,name:id};for(const fn of historyLibraryListeners)fn();};
 chooseMaterial('test-pane');
 const materialWrites=writes.length,materialReverts=reverts.length;
 await press(pane.querySelector('[data-slot-use]'));
 await until(()=>writes.length===materialWrites+1&&!document.getElementById('rail-undo').disabled);
 assert.equal(writes.at(-1).op.op,'set_material');assert.deepEqual(plan.buildings[0].materials.pane,{id:'test-pane'});
 assertShelf();ok('selected-building material save keeps House materials and its slots alive');
 await press(document.getElementById('rail-undo'));await until(()=>reverts.length===materialReverts+1&&!document.getElementById('rail-redo').disabled);
 assert.equal(plan.buildings[0].materials?.pane,undefined);assertShelf();
 await press(document.getElementById('rail-redo'));await until(()=>reverts.length===materialReverts+2&&!document.getElementById('rail-undo').disabled);
 assert.deepEqual(plan.buildings[0].materials.pane,{id:'test-pane'});assertShelf();
 ok('selected-building Undo and Redo keep House materials and its slots alive');
 const pollRenders=sceneRenders;await window.__editor.pollNow();assert.ok(sceneRenders>pollRenders,'idle poll renders the scene');assertShelf();
 // An active slot must still react to Library changes after all three paths.
 chooseMaterial('other-pane');assert.equal(pane.querySelector('[data-slot-use]').textContent,'Use other-pane');
 assert.equal(pane.querySelector('[data-slot-use]').disabled,false);
 ok('idle poll render preserves House materials and active Library slot listeners');
 await press(document.getElementById('properties-back'));
 assert.equal(shelf.hidden,true);assert.equal(shelf.children.length,0);
 globalThis.historyLibraryMaterial=null;
 // The real materials Properties page feeds the same op/history lane as piece edits.
 const yardPreviews=[];editorView.previewYardLook=p=>yardPreviews.push(p);editorView.grassDensityBudget=()=>null;editorView.tier='high';
 const yardWrites=writes.length,yardReverts=reverts.length;
 await press(document.getElementById('menu-house-materials'));
 const cut=document.getElementById('house-materials').querySelectorAll('input').find(n=>n.name==='lawn_cut');assert.ok(cut,JSON.stringify({content:document.getElementById('house-materials').textContent,alerts,domErrors}));
 cut.value='.7';cut.dispatchEvent(new Event('input',{bubbles:true}));await wait(10);
 assert.equal(yardPreviews.at(-1).site.look.lawn.cut,.7);assert.equal(writes.length,yardWrites);
 cut.dispatchEvent(new Event('change',{bubbles:true}));
 await until(()=>writes.length===yardWrites+1&&!document.getElementById('rail-undo').disabled);
 assert.deepEqual(writes.at(-1).op,{op:'set_yard_look',part:'lawn',values:{cut:.7}});
 await press(document.getElementById('rail-undo'));await until(()=>reverts.length===yardReverts+1&&!document.getElementById('rail-redo').disabled);
 assert.equal(plan.site.look,undefined);assert.equal(cut.value,'0.33');
 await press(document.getElementById('rail-redo'));await until(()=>reverts.length===yardReverts+2&&!document.getElementById('rail-undo').disabled);
 assert.equal(plan.site.look.lawn.cut,.7);assert.equal(cut.value,'0.7');
 cut.value='.9';cut.dispatchEvent(new Event('input',{bubbles:true}));await wait(10);
 assert.equal(yardPreviews.at(-1).site.look.lawn.cut,.9);
 await press(document.getElementById('properties-back'));
 assert.equal(yardPreviews.at(-1).site.look.lawn.cut,.7,'leaving Properties restores the saved look');
 assert.equal(writes.length,yardWrites+1,'closing a preview does not save a round');
 ok('yard slider previews without a round and release creates one undoable redoable editor step');

 const materials=document.getElementById('house-materials'),lawnCut=()=>materials.querySelectorAll('input').find(n=>n.name==='lawn_cut');
 assert.equal(materials.hidden,true);assert.equal(materials.children.length,0);
 await press(document.getElementById('menu-house-materials'));
 const reopenedCut=lawnCut();assert.ok(reopenedCut);assert.notEqual(reopenedCut,cut);assert.equal(reopenedCut.value,'0.7');
 let reveals=0;const heading=document.getElementById('properties-heading'),oldScroll=heading.scrollIntoView;
 heading.scrollIntoView=()=>reveals++;
 await press(document.getElementById('menu-house-materials'));
 assert.equal(lawnCut(),reopenedCut);assert.equal(reveals,0,'re-press keeps the Properties scroll place');heading.scrollIntoView=oldScroll;
 reopenedCut.value='.9';reopenedCut.dispatchEvent(new Event('input',{bubbles:true}));await wait(10);
 window.__editor.clickPiece('door','b');
 assert.equal(materials.hidden,true);assert.equal(materials.children.length,0);
 assert.equal(yardPreviews.at(-1).site.look.lawn.cut,.7,'selection restores the saved preview');
 window.__editor.clickPiece(null,null);
 assert.equal(materials.hidden,true);assert.equal(document.getElementById('properties-empty').hidden,false);
 assert.equal(writes.length,yardWrites+1,'leaving and reopening create no rounds');
 ok('real House materials rebuilds on reopen, keeps place on re-press and cannot return after deselection');

 await press(document.getElementById('menu-house-materials'));
 window.__twinEditor.selectionStore.set([{pieceId:'door',buildingId:'b'},{pieceId:'z',buildingId:'b'}]);
 assert.equal(materials.hidden,true);assert.equal(materials.children.length,0);
 assert.equal(document.getElementById('properties-crumbs').textContent,'Selected pieces');
 assert.equal(card.parentElement.hidden,false);
 window.__twinEditor.selectionStore.clear();assert.equal(document.getElementById('properties-empty').hidden,false);
 ok('real editor selection delegate yields House materials to reveal:false multi-select and never restores it');

 for(const arm of [()=>historyPlacement.arm({device_id:'test-device',name:'Test device'},'wall'),()=>historyPlacement.fixtureHandles.add('light.test','point')]){
  arm();assert.equal(document.getElementById('device-options').parentElement.hidden,false);
  await press(document.getElementById('menu-house-materials'));
  assert.equal(materials.hidden,false);assert.equal(materials.parentElement.hidden,false);
  assert.equal(document.getElementById('device-options').parentElement.hidden,true);
  assert.equal(document.getElementById('device-tools').hidden,true);assert.equal(historyPlacement.fixtureHandles.active(),false);
  await press(document.getElementById('properties-back'));
 }
 assert.equal(writes.length,yardWrites+1);
 ok('real editor cancels device and fixture placement before showing House materials');

 window.__editor.clickPiece('door','b');
 const responseGate=deferred();holdResponse=responseGate;
 const resize=hooks.op({op:'resize_opening',building:'b',id:'door',width:5});
 await until(()=>writes.at(-1).op.op==='resize_opening');
 const beforeAccept=writes.length;await press(button('Looks right'));assert.equal(writes.length,beforeAccept);
 responseGate.resolve();await resize;await until(()=>piece('door').state==='settled');
 assert.equal(piece('door').width,5);assert.equal(writes.at(-1).path,'editor/edit');assert.equal(writes.at(-1).op.op,'accept');
 ok('an opening card button waits behind an in-flight handle op and uses the legacy edit path');

 await until(()=>!document.getElementById('rail-undo').disabled);
 const errorGate=deferred();holdResponse=errorGate;
 const lead=hooks.op({op:'resize_opening',building:'b',id:'door',width:6});
 const failure=hooks.op({op:'refuse'});const observed=failure.then(()=>assert.fail('refusal must reject'),error=>error.message);
 const recovery=hooks.op({op:'resize_opening',building:'b',id:'door',width:7});
 errorGate.resolve();await lead;assert.match(await observed,/no longer exists/);
 assert.match(document.getElementById('editor-status').textContent,/That opening no longer exists/);
 await recovery;assert.equal(piece('door').width,7);
 assert.equal(alerts.length,1);assert.match(alerts[0],/no longer exists/);
 ok('a queued refusal reaches the caller and plain status line while the following edit still lands');

 const beforeLoad=current(),beforeSheets=sheetReads,beforeReverts=reverts.length;
 await press(document.getElementById('menu-house-materials'));assert.equal(materials.hidden,false);
 await houseOptions.history.perform(async()=>{
  plan.buildings[0].name='Loaded house';const round=record();await houseOptions.afterLoad({round});
 });
 assert.ok(sheetReads>beforeSheets,'loading refreshes Your place');
 assert.equal(materials.hidden,true);assert.equal(materials.children.length,0);
 const afterLoadSheets=sheetReads;
 await press(document.getElementById('rail-undo'));await until(()=>reverts.length===beforeReverts+1&&!document.getElementById('rail-redo').disabled);
 assert.equal(reverts.at(-1),beforeLoad);assert.ok(sheetReads>afterLoadSheets,'Undo reloads the restored Your place too');
 assert.notEqual(editorView.plan.buildings[0].name,'Loaded house');
 ok('real editor load and Undo both refresh model and Your place');
 const beforeFailedLoad=current();
 failSheets=true;
 await assert.rejects(houseOptions.history.perform(async()=>{
  plan.buildings[0].name='Loaded before read failed';const round=record();await houseOptions.afterLoad({round});
 }),/Sheets temporarily unavailable/);
 failSheets=false;
 assert.equal(document.getElementById('rail-undo').disabled,false,'a completed load remains undoable after a read failure');
 const beforeUndoFailure=reverts.length;
 await press(document.getElementById('rail-undo'));await until(()=>reverts.length===beforeUndoFailure+1&&!document.getElementById('rail-redo').disabled);
 assert.equal(reverts.at(-1),beforeFailedLoad);
 ok('load remains undoable when its following sheet read fails');

 const count=reverts.length;plan.buildings[0].name='Someone else changed this';record();
 await press(document.getElementById('rail-undo'));await wait(30);
 assert.equal(reverts.length,count);assert.equal(alerts.at(-1),CHANGED_SINCE);
 ok('external rounds still prevent undo from overwriting another edit');
 historyTestClipboard.copy([{kind:'planting',pieceId:'reset-plant'}]);assert.ok(historyTestClipboard.contents());
 await press(document.getElementById('menu-house-materials'));assert.equal(materials.hidden,false);
 await press(document.getElementById('menu-start-over'));await until(()=>historyTestClipboard.contents()===null);
 assert.equal(materials.hidden,true);assert.equal(materials.children.length,0);
 ok('Fix round 1: Start over clears the real session clipboard');
 document.hidden=true;document.dispatchEvent(new Event('visibilitychange'));
 document.hidden=false;document.dispatchEvent(new Event('visibilitychange'));
 assert.equal(lookRequests.at(-1),'visible');
 assert.deepEqual(domErrors,[]);assert.deepEqual(escaped,[]);
 window.dispatchEvent(new Event('pagehide'));
 assert.equal(lookQueueDisposed,true);
 console.log(`${passed}/${passed} mutation history checks passed`);process.exit(0);
}catch(error){console.error(error);process.exit(1);}
"""


if __name__ == '__main__':
    ids = set(re.findall(r'id="([\w-]+)"', (ROOT / 'templates/house_editor.html').read_text(encoding='utf-8')))
    ids.update(['piece-card', 'rail-undo', 'rail-redo', 'rail-add-effect',
                'rail-move', 'rail-rotate', 'rail-scale'])
    sys.exit(run(DRIVER, {'stubs': STUBS, 'ids': sorted(ids)}, timeout=45))
