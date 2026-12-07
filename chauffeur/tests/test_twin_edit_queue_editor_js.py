"""Queue integration through the real editor boot and request layer; no browser."""
from pathlib import Path
import re
import time
from twin_test_pool import PRIORITY, run_cases
import sys
from twin_live_node_rig import run
from test_twin_editor_history_js import DRIVER as HISTORY_DRIVER, STUBS

ROOT = Path(__file__).resolve().parents[1]
STUBS = STUBS.replace('refreshCard(){cards.draw(selection);}', 'refreshCard(){globalThis.onRefreshCard?.();cards.draw(selection);}').replace('return {select,selected:', 'return {clearDragFrame(){},select,selected:').replace('const cards=createCards', 'globalThis.sceneOptions=options;const cards=createCards').replace(
    'export const createDraw=()=>({cancel(){}});', 'export const createDraw=options=>(globalThis.drawOptions=options,{cancel(){}});').replace(
    'export const createTimeline=()=>({sync(){},preview:()=>null});', 'export const createTimeline=()=>({sync(){},preview:()=>null,now:async()=>{}});').replace(
    'export const createSteps=()=>({render(){}});', 'export const createSteps=()=>({render(){},close(){}});').replace(
    'export const createPlace=()=>({sync(){},isOpen:()=>false});',
    'export const createPlace=()=>({sync(sheets,state){globalThis.lastSnapshot=state;},isOpen:()=>false});').replace(
    'dragging:()=>false', 'dragging:()=>globalThis.editorTestDragging?.()||false', 1).replace(
    'dragging:()=>false', 'dragging:()=>globalThis.editorTestLotDragging?.()||false', 1)
STUBS = STUBS.replace('export const createLotTools=()=>(', 'export const createLotTools=options=>(globalThis.lotOptions=options,').replace(
    'export const createTerrainTools=()=>({', 'export const createTerrainTools=()=>({dragging:()=>globalThis.editorTestTerrainDragging?.()||false,').replace(
    '{refresh(){},selected:()=>globalThis.historyLibraryMaterial', '{dragging:()=>globalThis.editorTestLibraryDragging?.()||false,refresh(){},selected:()=>globalThis.historyLibraryMaterial')
DRIVER = PRIORITY + HISTORY_DRIVER.split(' // Real applyOpNow')[0].replace(
    "async settle(p,{selection=null}={}){settles++;await this.rebuild(p);return {path:'rebuild',selection};}",
    "async settle(p,{selection=null}={}){settles++;if(JSON.stringify(p)===JSON.stringify(this.plan))return {path:'deform',selection,buildings:[]};await this.rebuild(p);return {path:'rebuild',selection,buildings:[]};},async refreshBuildings(ids){(globalThis.safetyRefreshes ||= []).push(ids);}").replace(
    ' const {boot}=', """
 plan.buildings[0].joints=[{id:'j1',level:'L1',at:[0,0]},{id:'j2',level:'L1',at:[10,0]}];
 plan.buildings[0].walls=[{id:'w',level:'L1',joints:['j1','j2'],from:[0,0],to:[10,0]}];
 plan.site.furniture=[{id:'chair',at:[0,0],scale:1}];
 if(config.case==='cross_building_refresh')plan.buildings.push({...structuredClone(plan.buildings[0]),id:'other',anchors:[{id:'old',device:'test-device'}]});
 saved.set(0,structuredClone(plan));
 const {boot}=""").replace(
    "'./device_placement.js']",
    "'./device_placement.js','./edit_queue.js','./local_ops.js','../scene_parity.js']").replace(
    "const writes=[],reverts=[];", "const writes=[],reverts=[];let pollOverride=null,refuse=false,holdAnswer=null,answerReady=false,signOutStatus=null,failResponse=false;").replace(
    "if(path==='editor/state'){stateReads++;return response(200,state());}",
    "if(path.startsWith('editor/state')){stateReads++;return response(200,pollOverride||state());}if(path==='editor/start-over'){plan=null;rounds=[];seq=0;return response(200,{});}").replace(
    "if(op.op==='refuse')", "if(signOutStatus)return signOutStatus===401?{ok:false,status:401,text:async()=> 'Sign in'}:response(signOutStatus,{detail:'Sign in'});if(refuse||op.op==='refuse')").replace(
    "else assert.fail('unexpected mutation '+JSON.stringify(op));",
    "else if(op.op==='place_device')plan=structuredClone(globalThis.crossBuildingLocal);else if(op.op==='move_building')plan.buildings[0].position=[...op.to];else if(['move_wall','set_object','batch'].includes(op.op))plan=(await import(file('static/twin/editor/local_ops.js'))).applyLocal(plan,op).plan;else assert.fail('unexpected mutation '+JSON.stringify(op));").replace(
    "record();return response(200,{...state(),words:'Saved the change.',summary:'Saved the change.'});",
    "record();const answer={...state(),round:rounds.at(-1).id,words:'Saved the change.',summary:'Saved the change.'};if(holdAnswer){answerReady=true;await holdAnswer.promise;}if(failResponse){failResponse=false;throw Error('Offline');}return response(200,answer);") + r"""
 // Real applyOpNow queue scenarios (also the common boot boundary for check-mode tests).
 // Count this release's settles independently of the initial boot/state draw.
 settles=0;
 // This rig deliberately omits real structural settling. Exercise the safety
 // lane with an unproven operation even after the wall corpus earns parity.
 const {PARITY_PROVEN}=await import(file('static/twin/scene_parity.js'));
 const hadWallParity=PARITY_PROVEN.has('move_wall');
 PARITY_PROVEN.delete('move_wall');
 try {
 const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
 for(const id of ['houses-panel','cc-confirm-modal','cc-input-modal','cc-choice-modal']){
  const node=document.getElementById(id);if(node){node.hidden=true;node.classList.add('hidden');}
 }
 for(const name of ['alert','confirm','prompt'])globalThis[name]=window[name]=()=>{throw Error('Browser dialog: '+name);};
 assert.equal(sceneOptions.getPlan().buildings[0].walls.length,1);
 let rebuilds=[];const rebuild=editorView.rebuild;
 editorView.rebuild=async p=>{rebuilds.push(structuredClone(p));await rebuild(p);};
 const operation=config.case==='cross_building_refresh'?{op:'place_device',building:'b',device:'test-device'}:config.case==='outline_object_settles'?{op:'set_object',list:'furniture',index:0,properties:{scale:2}}:{op:'move_wall',building:'b',wall:'w',by:1};
 const selection={pieceId:'w',buildingId:'b'};
 const local=config.case==='cross_building_refresh'?structuredClone(plan):applyLocal(plan,operation).plan;
 if(config.case==='cross_building_refresh'){
  local.buildings[0].anchors=[{id:'new',device:'test-device'}];local.buildings[1].anchors=[{id:'old'}];
  globalThis.crossBuildingLocal=local;
 }
 if(config.case==='dropped_dependencies_share_one_notice')local.buildings[0].walls.push({...local.buildings[0].walls[0],id:'dependent'});
 if(config.case.startsWith('gesture_source_')){
  const source=config.case.slice('gesture_source_'.length).split(':')[0];
  let active=true,pending=true,checks=0;
  globalThis['editorTest'+(source==='Scene'?'':source)+'Dragging']=()=>active;
  if(source==='Fixture'){
   const f={...plan.light_fixtures['light.test'][0],shape:'spot',aim:[25,22,0]};
   historyPlacement.fixtureHandles.aim('light.test',f);
   assert.equal(historyPlacement.fixtureHandles.pointerDown({button:0,pointerId:21,clientX:400,clientY:400}),true);
  }
  assert.equal(editorView.isGestureActive(),true,source+' contributes to the shared gesture guard');
  editorView.hasPendingPreview=()=>pending;
  const settled=[];editorView.settle=async(p,info)=>{settled.push(p);pending=false;editorView.plan=p;return {path:'rebuild',selection:info.selection};};
  editorView.verifyParity=async()=>{checks++;return {ok:true};};
  const toggle=document.getElementById('editor-check-edits');toggle.checked=true;toggle.dispatchEvent(new Event('change'));
  const gate=deferred();holdResponse=gate;
  const save=hooks.op(operation,{local,selection});
  await until(()=>writes.length===1);
  // A differing answer owes a correction even when there was no local settle.
  if(!config.case.endsWith(':equal'))plan.buildings[0].name='Corrected during '+source;
  gate.resolve();await save;await wait(750);
  assert.equal(settled.length,0,'release and correction wait through '+source);
  assert.equal(checks,0,'edit check waits through '+source);
  active=false;
  if(source==='Fixture')await historyPlacement.fixtureHandles.pointerUp({pointerId:21},true);
  document.dispatchEvent(new PointerEvent('pointerup',{bubbles:true,pointerId:21}));
  await until(()=>settled.length===1);await until(()=>checks===1);
  assert.equal(editorView.isGestureActive(),false);
  assert.deepEqual(settled[0],sceneOptions.getPlan());
  assert.deepEqual(domErrors,[]);assert.deepEqual(escaped,[]);
  ok(config.case);window.dispatchEvent(new Event('pagehide'));process.exit(0);
 }
 if(config.case.startsWith('lot_queued_')){
  const before=structuredClone(plan),gate=deferred();holdResponse=gate;
  const building=config.case.includes('building');
  const ops=building?[{op:'move_building',building:'b',to:[12,8]},{op:'move_building',building:'b',to:[14,10]}]:[operation,{...operation,by:2}];
  const save=lotOptions.op(ops);save.catch(()=>{});
  await until(()=>writes.length===1);
  assert.match(document.getElementById('editor-save-state').textContent,/Saving [12] changes?/,'lot saves are visible in queue state');
  assert.deepEqual(sceneOptions.getPlan(),building?before:applyLocal(before,operation).plan,'handled lot op has an immediate preview');
  if(config.case.endsWith('refusal'))refuse=true;
  gate.resolve();
  if(refuse){await assert.rejects(save);await wait(30);assert.deepEqual(sceneOptions.getPlan(),before);assert.deepEqual(editorView.plan,before);}
  else{
   await save;await wait(30);
   const expected=structuredClone(before);
   if(building)expected.buildings[0].position=[14,10];
   assert.deepEqual(editorView.plan,building?expected:applyLocal(applyLocal(before,operation).plan,ops[1]).plan);
   await press(document.getElementById('rail-undo'));await until(()=>reverts.length===1);
   assert.deepEqual(reverts,[0],'all lot rounds own one undo step');
  }
  assert.deepEqual(domErrors,[]);assert.deepEqual(escaped,[]);
  ok(config.case);window.dispatchEvent(new Event('pagehide'));process.exit(0);
 }
 if(config.case.startsWith('settle_lane_')){
  const gate=deferred(),release=deferred(),settled=[];holdResponse=gate;
  let pending=true;editorView.plan=local;editorView.hasPendingPreview=()=>pending;
  editorView.settle=async(p,info)=>{settled.push(structuredClone(p));await release.promise;pending=false;editorView.plan=p;return {path:'rebuild',selection:info.selection};};
  const save=drawOptions.gesture(()=>drawOptions.op(operation));save.catch(()=>{});
  await until(()=>settled.length===1);
  if(config.case==='settle_lane_corrected')plan.buildings[0].name='Correction';
  gate.resolve();await wait(25);release.resolve();await save;await wait(40);
  assert.equal(settled.length,config.case==='settle_lane_equal'?1:2,'one settle per distinct release/answer plan');
  assert.deepEqual(settled[0],local,'the release settles its local plan, never the old queue base');
  assert.equal(new Set(settled.map(p=>JSON.stringify(p))).size,settled.length,'never settle identical content twice');
  assert.deepEqual(editorView.plan,sceneOptions.getPlan());
  assert.deepEqual(domErrors,[]);assert.deepEqual(escaped,[]);
  ok(config.case);window.dispatchEvent(new Event('pagehide'));process.exit(0);
 }
 // Real kept gestures have already installed this preview on the view.
 if(config.case!=='outline_object_settles')editorView.plan=structuredClone(local);
 const gate=deferred();holdResponse=gate;
 const refreshGate=deferred();let refreshStarted=false,idleRefresh,idleTimer;
 if(config.case.startsWith('timing_')){
  editorView.refreshBuildings=async()=>{refreshStarted=true;await refreshGate.promise;};
  const realSetTimeout=globalThis.setTimeout;
  globalThis.setTimeout=(fn,ms,...args)=>{
   const timer=realSetTimeout(fn,ms,...args);
   if(ms===600){idleRefresh=fn;idleTimer=timer;}
   return timer;
  };
 }
 let correctionSettles=[];
 let dragging=false;
 if(['fallback_release_waits_for_equal_answer','corrected_answer_committing_release','corrected_answer_during_next_gesture','fallback_answer_during_next_gesture','equal_answer_during_next_gesture','fallback_answer_after_click','fallback_answer_during_lot_gesture','gesture_end_without_debt'].includes(config.case)){
  PARITY_PROVEN.add('move_wall');
  let pending=!['equal_answer_during_next_gesture','gesture_end_without_debt'].includes(config.case);
  globalThis.queueTestSetPending=value=>{pending=value;};
  editorView.hasPendingPreview=({release=false}={})=>pending&&!release;
  globalThis.editorTestDragging=()=>dragging&&config.case!=='fallback_answer_during_lot_gesture';
  globalThis.editorTestLotDragging=()=>dragging&&config.case==='fallback_answer_during_lot_gesture';
  editorView.settle=async(p,info)=>{
   correctionSettles.push(info);pending=false;editorView.plan=p;
   return {path:'rebuild',selection:info.selection,buildings:[]};
  };
 }
 if(config.case==='gesture_end_without_debt'){
  await sceneOptions.onGestureEnd();await wait(25);
  assert.equal(correctionSettles.length,0,'a plain gesture end never settles without deferred debt');
 }
 if(config.case==='server_correction_remaps_selection'){
  assert.equal(settles,0,'kept release has only scheduled its refresh');
  window.__editor.clickPiece('w','b');editorView.plan=structuredClone(local);
  editorView.settle=async(p,info)=>{
   if(JSON.stringify(p)===JSON.stringify(editorView.plan))return {path:'deform',selection:info.selection,buildings:[]};
   correctionSettles.push(info);editorView.plan=p;
   return {path:'rebuild',selection:{pieceId:'w-new',buildingId:'b',kind:'wall'}};
  };
 }
 if(config.case==='undo_refuses_over_foreign_round_after_replay')holdAnswer=deferred();
 let completed=false;
 const save=hooks.op(operation,{drag:true,...(config.case==='outline_object_settles'?{}:{local}),label:'Moving the wall',selection});
 save.then(()=>completed=true,()=>{});save.catch(()=>{});
 await until(()=>writes.length===1);
 if(['fallback_answer_after_click','fallback_answer_during_lot_gesture','gesture_end_without_debt'].includes(config.case)){
  dragging=true;assert.equal(editorView.isGestureActive(),true);gate.resolve();await save;await wait(30);
  assert.equal(correctionSettles.length,0,'equal answer waits through tool and lot gestures');
  await sceneOptions.onGestureEnd();await wait(25);
  assert.equal(correctionSettles.length,0,'gesture-end callback cannot settle while either owner is dragging');
  dragging=false;assert.equal(editorView.isGestureActive(),false);
  await Promise.all([sceneOptions.onGestureEnd(),sceneOptions.onGestureEnd()]);await wait(30);
  assert.equal(correctionSettles.length,config.case==='gesture_end_without_debt'?0:1,'a no-op release pays deferred debt exactly once');
  assert.equal(editorView.hasPendingPreview(),false);assert.equal(writes.length,1,'no second edit is required');
 }
 if(['fallback_answer_during_next_gesture','equal_answer_during_next_gesture'].includes(config.case)){
  await wait(25);assert.equal(correctionSettles.length,0);
  const nextLocal=applyLocal(local,operation).plan;
  dragging=true;queueTestSetPending(true);editorView.plan=nextLocal;
  gate.resolve();await save;await wait(30);
  assert.equal(correctionSettles.length,0,'equal answer cannot settle the next gesture mid-drag');
  assert.equal(editorView.plan,nextLocal);
  dragging=false;
  const secondGate=deferred();holdResponse=secondGate;
  const second=hooks.op(operation,{drag:true,local:nextLocal,selection});
  await until(()=>writes.length===2);await wait(25);
  assert.equal(correctionSettles.length,config.case==='fallback_answer_during_next_gesture'?1:0,'only deliberately deferred debt is payable before this answer');
  secondGate.resolve();await second;await wait(30);assert.equal(correctionSettles.length,1);
  assert.equal(editorView.hasPendingPreview(),false);
 }
 if(config.case==='corrected_answer_committing_release'){
  const nextLocal=applyLocal(local,operation).plan;
  dragging=true;queueTestSetPending(true);editorView.plan=nextLocal;
  plan.buildings[0].rooms.push({id:'corrected',level:'L1',polygon:[[0,0],[2,0],[0,2]]});
  gate.resolve();await save;await wait(30);
  assert.equal(correctionSettles.length,0,'corrected answer stays deferred under the pointer');
  const expected=applyLocal(sceneOptions.getPlan(),operation).plan,settledPlans=[];
  const settle=editorView.settle;
  editorView.settle=async(p,info)=>{settledPlans.push(structuredClone(p));return settle(p,info);};
  dragging=false;
  const ended=sceneOptions.onGestureEnd();
  const secondGate=deferred();holdResponse=secondGate;
  // The commit can enter after the gesture-end callback through promise lanes.
  const second=Promise.resolve().then(()=>{}).then(()=>hooks.op(operation,{drag:true,selection}));
  await until(()=>writes.length===2);await ended;await wait(30);
  assert.equal(settledPlans.length,1,'committing release pays correction exactly once');
  assert.deepEqual(settledPlans[0],expected,'only the corrected plan including the committed move may settle');
  assert.deepEqual(editorView.plan,expected,'no snap back to the pre-release wall position');
  secondGate.resolve();await second;await wait(30);
  assert.equal(settledPlans.length,1,'equal answer adds no second settle');
 }
 if(config.case==='corrected_answer_during_next_gesture'){
  const nextLocal=applyLocal(local,operation).plan;
  dragging=true;queueTestSetPending(true);editorView.plan=nextLocal;
  plan.buildings[0].rooms.push({id:'corrected',level:'L1',polygon:[[0,0],[2,0],[0,2]]});
  gate.resolve();await save;await wait(30);
  assert.equal(correctionSettles.length,0,'an unequal answer cannot cold-settle during a later drag');
  assert.equal(editorView.plan,nextLocal,'the pointer retains its stretched preview');
  dragging=false;await sceneOptions.onGestureEnd();await wait(30);
  assert.equal(correctionSettles.length,1,'gesture end pays the corrected answer exactly once');
  assert.equal(editorView.plan,sceneOptions.getPlan(),'the settle reads the latest authoritative plan');
 }
 if(config.case==='drag_cancel_serialises_with_correction'){
  const correction=deferred(),calls=[];
  editorView.settle=async(p,info)=>{
   calls.push(p);if(calls.length===1)await correction.promise;
   editorView.plan=p;return {path:'deform',selection:info.selection,buildings:[]};
  };
  plan.buildings[0].name='Correction during drag';
  gate.resolve();await until(()=>calls.length===1);
  const cancel=sceneOptions.onSettle();await wait(25);
  assert.equal(calls.length,1,'cancel waits behind the correction in sceneWork');
  correction.resolve();await cancel;await save;
  assert.equal(calls.length,2);assert.deepEqual(calls[1],sceneOptions.getPlan(),'lane reads the current model');
  assert.equal(editorView.plan.buildings[0].name,'Correction during drag');
 }
 if(config.case==='fallback_release_waits_for_equal_answer'){
  await wait(25);assert.equal(correctionSettles.length,0,'fallback never generates on release');
  gate.resolve();await save;await until(()=>correctionSettles.length===1);
  await wait(30);assert.equal(correctionSettles.length,1,'equal answer settles fallback exactly once');
  assert.equal(editorView.hasPendingPreview(),false);assert.deepEqual(globalThis.safetyRefreshes||[],[]);
 }
 if(config.case==='cross_building_refresh'){
  gate.resolve();await save;await until(()=>globalThis.safetyRefreshes?.length===1);
  assert.deepEqual(safetyRefreshes,[['b','other']],'refresh includes named building and released device building');
 }
 if(config.case==='installed_answer_updates_signature'){
  plan.buildings[0].name='Installed answer';editorView.plan=applyLocal(plan,operation).plan;
  gate.resolve();await save;await until(()=>window.__twinEditTiming?.length===1);
  window.dispatchEvent(new Event('focus'));await wait(40);
  assert.equal(settles,0,'content-equal onChange advances lastScene for subsequent state reads');
  assert.equal(rebuilds.length,0);
 }
 if(config.case==='timing_refresh_waits_for_answer'){
  await wait(750);assert.equal(refreshStarted,false,'expired idle timer waits for the answer');
  gate.resolve();await save;await wait(30);
  await until(()=>window.__twinEditTiming?.length===1);
  assert.equal(window.__twinEditTiming[0].refresh_in_settle,false,'deferred refresh is outside the answer lane');
  await until(()=>refreshStarted);refreshGate.resolve();await wait(20);
 }
 if(config.case==='timing_later_refresh_excluded'){
  // Run the captured idle callback during answer UI drawing, after the lane
  // snapshot and before the settle measurement starts awaiting that snapshot.
  globalThis.onRefreshCard=()=>{globalThis.onRefreshCard=null;clearTimeout(idleTimer);void idleRefresh();};
  gate.resolve();await save;await until(()=>refreshStarted);
  await until(()=>window.__twinEditTiming?.length===1);
  assert.equal(window.__twinEditTiming[0].refresh_in_settle,false,'later refresh is outside the frozen answer lane');
  assert.ok(Number.isFinite(window.__twinEditTiming[0].settle));
  refreshGate.resolve();await wait(20);
 }
 if(config.case==='server_correction_remaps_selection'){
  assert.equal(settles,0,'kept release skipped its local settle');
  // Force the accepted answer to differ from the held preview. The queue's
  // real onChange enters settleView(plan, {}) after replay.
  plan.buildings[0].rooms.push({id:'correction',level:'L1',polygon:[[0,0],[2,0],[0,2]]});
  gate.resolve();await save;await until(()=>correctionSettles.length===1);
  assert.equal(correctionSettles[0].buildingId,'b');assert.equal(correctionSettles[0].levelId,'L1');assert.equal(correctionSettles[0].touched,null);
  assert.deepEqual(correctionSettles[0].selection,{pieceId:'w',buildingId:'b'});
  assert.deepEqual(window.__editor.selected(),{pieceId:'w-new',buildingId:'b',kind:'wall'});
  assert.equal(rebuilds.length,0);
  await wait(800);assert.deepEqual(globalThis.safetyRefreshes||[],[],'correction rebuild cancels the kept release refresh');
  assert.equal(window.__editor.editRefreshIdle(),true,'cancelled refresh leaves the idle lane clear');
 }
 if(config.case==='idle_answer_rebuild' || config.case==='idle_answer_kept'){
  let refreshedPlan=null;
  editorView.refreshBuildings=async(ids,answered)=>{refreshedPlan=answered;(globalThis.safetyRefreshes ||= []).push(ids);};
  await wait(750);
  assert.deepEqual(globalThis.safetyRefreshes||[],[],'600 ms timer never refreshes an outstanding request');
  if(config.case==='idle_answer_rebuild')plan.buildings[0].rooms.push({id:'correction',level:'L1',polygon:[[0,0],[2,0],[0,2]]});
  gate.resolve();await save;await wait(800);
  assert.equal(rebuilds.length,config.case==='idle_answer_rebuild'?1:0,'correction builds once');
  assert.deepEqual(globalThis.safetyRefreshes||[],config.case==='idle_answer_rebuild'?[]:[['b']],
   'rebuild cancels refresh; equal answer refreshes once after the answer');
  if(config.case==='idle_answer_kept')assert.equal(refreshedPlan,sceneOptions.getPlan(),'refresh uses the answered queue plan');
 }
 if(config.case==='idle_failed_request'){
  // Failure must release the idle guard during the queue's retry backoff.
  await wait(750);assert.deepEqual(globalThis.safetyRefreshes||[],[]);
  failResponse=true;gate.resolve();
  await until(()=>globalThis.safetyRefreshes?.length===1);
  assert.equal(completed,false,'offline request is still queued for retry');
  assert.deepEqual(safetyRefreshes,[['b']],'offline preview still gets its repair');
  await save;
 }
 if(config.case==='outline_object_settles'){
  assert.equal(rebuilds.length,1,'outline-only object preview must settle before its answer');assert.equal(editorView.plan.site.furniture[0].scale,2);
  gate.resolve();await save;await wait(30);assert.equal(rebuilds.length,1,'equal answer retains the settled scene');assert.equal(editorView.plan.site.furniture[0].scale,2);
 }
 if(config.case==='kept_release_draws_once'){
  assert.equal(rebuilds.length,0);assert.equal(completed,false);
  assert.equal(document.getElementById('editor-save-state').textContent,'Saving 1 change');
  assert.deepEqual(sceneOptions.getPlan(),local);
  gate.resolve();await save;await wait(25);
  assert.equal(rebuilds.length,0);assert.equal(document.getElementById('editor-save-state').textContent,'Saved');
  await until(()=>globalThis.safetyRefreshes?.length===1);
  assert.equal(settles,0,'installed preview skips release settle');
  assert.deepEqual(safetyRefreshes,[['b']],'one scheduled building safety refresh');
  window.dispatchEvent(new Event('focus'));await wait(30);assert.equal(rebuilds.length,0);
  assert.ok(Number.isFinite(window.__twinEditTiming.at(-1).settle));
 }
 if(config.case==='stale_poll_ignored'){
  seq=11;gate.resolve();await save;await wait(25);
  const before=structuredClone(lastSnapshot),count=rebuilds.length;
  pollOverride={...state(),current_round:11,rounds:[{id:11}],plan:{...plan,site:{stale:true}}};
  window.dispatchEvent(new Event('focus'));await wait(30);
  assert.deepEqual(lastSnapshot,before);assert.equal(rebuilds.length,count);
 }
 if(config.case==='refusal_notice_and_selection'){
  refuse=true;gate.resolve();await assert.rejects(save,/no longer exists/);await wait(30);
  assert.deepEqual(alerts,['Moving the wall was not saved: That opening no longer exists. Reload the house and choose another.']);
  assert.equal(rebuilds.length,1);assert.deepEqual(rebuilds[0],plan);
  assert.deepEqual(window.__editor.selected(),selection);
 }
 if(config.case==='dropped_dependencies_share_one_notice'){
  const next={...operation,wall:'dependent'},nextLocal=applyLocal(local,next).plan;
  editorView.plan=structuredClone(nextLocal);
  const dependent=hooks.op(next,{drag:true,local:nextLocal,label:'Moving the other wall',selection:{pieceId:'dependent',buildingId:'b'}});
  const refused=assert.rejects(save,/no longer exists/),dropped=assert.rejects(dependent,/Missing wall/);
  refuse=true;gate.resolve();await Promise.all([refused,dropped]);await wait(30);
  assert.deepEqual(alerts,['Moving the wall was not saved: That opening no longer exists. Reload the house and choose another.\nAlso undone because it needed that change: Moving the other wall.']);
  assert.equal(rebuilds.length,1);assert.deepEqual(rebuilds[0],plan);
  assert.deepEqual(window.__editor.selected(),selection);assert.equal(writes.length,1);
 }
 if(config.case==='undo_waits_for_in_flight_step'){
  assert.equal(document.getElementById('rail-undo').disabled,false);
  document.body.dispatchEvent(new KeyboardEvent('keydown',{bubbles:true,cancelable:true,key:'z',ctrlKey:true}));
  await wait(20);assert.deepEqual(reverts,[]);gate.resolve();await save;
  await until(()=>reverts.length===1);assert.deepEqual(reverts,[0]);
 }
 if(config.case==='undo_refuses_over_foreign_round_after_replay'){
  gate.resolve();await until(()=>answerReady);
  plan.buildings[0].name='Foreign writer';record();
  window.dispatchEvent(new Event('focus'));await until(()=>lastSnapshot.rounds.at(-1).id===2);
  holdAnswer.resolve();await save;
  document.body.dispatchEvent(new KeyboardEvent('keydown',{bubbles:true,cancelable:true,key:'z',ctrlKey:true}));
  await until(()=>alerts.includes(CHANGED_SINCE));assert.deepEqual(reverts,[]);
 }
 if(config.case==='second_release_is_local_while_first_saves'){
  const secondLocal=applyLocal(local,operation).plan;
  editorView.plan=structuredClone(secondLocal);
  const second=hooks.op(operation,{drag:true,local:secondLocal});
  assert.deepEqual(sceneOptions.getPlan(),secondLocal);
  assert.equal(document.getElementById('editor-save-state').textContent,'Saving 2 changes');
  assert.equal(writes.length,1);assert.equal(rebuilds.length,0);
  gate.resolve();await Promise.all([save,second]);await wait(30);
  assert.equal(writes.length,2);assert.deepEqual(sceneOptions.getPlan(),secondLocal);
  assert.equal(rebuilds.length,0);assert.equal(document.getElementById('editor-save-state').textContent,'Saved');
  await press(document.getElementById('rail-undo'));await until(()=>reverts.length===1);
  assert.deepEqual(reverts,[1]);
 }
 if(config.case==='multi_round_gesture_keeps_its_history_turn'){
  const inGroup=deferred(),continueGroup=deferred();
  const group=drawOptions.gesture(async()=>{
   await drawOptions.op({op:'resize_opening',building:'b',id:'door',width:4});
   inGroup.resolve();await continueGroup.promise;
   await drawOptions.op({op:'resize_opening',building:'b',id:'door',width:5});
  });
  const later=hooks.op(operation,{drag:true,local:applyLocal(local,operation).plan});
  gate.resolve();await save;await until(()=>writes.length===2);await inGroup.promise;continueGroup.resolve();
  let finished=false;Promise.all([group,later]).then(()=>finished=true);
  await until(()=>finished);
  assert.deepEqual(writes.map(w=>w.op.op),['move_wall','resize_opening','resize_opening','move_wall']);
 }
 if(config.case==='queued_unsent_holds_refresh'){
  gate.resolve();await save;
  const entered=deferred(),release=deferred();
  // Own the history lane without an in-flight fetch. The next op is already
  // shown/queued, but send() is still awaiting its history-ready promise.
  const group=drawOptions.gesture(async()=>{entered.resolve();await release.promise;});
  await entered.promise;
  const laterLocal=applyLocal(local,operation).plan;editorView.plan=structuredClone(laterLocal);
  const later=hooks.op(operation,{drag:true,local:laterLocal,
    selection:{pieceId:'w',buildingId:'another-building'}});
  await wait(800);
  assert.equal(writes.length,1,'queued step has not sent');
  assert.deepEqual(globalThis.safetyRefreshes||[],[],'queued unsent step holds refresh');
  release.resolve();await Promise.all([group,later]);
  await until(()=>globalThis.safetyRefreshes?.length===1);
  assert.deepEqual(safetyRefreshes,[['b']],'operation building wins over stale selection');
 }
 if(config.case.startsWith('signed_out_')){
  const later=hooks.op(operation,{drag:true,local:applyLocal(local,operation).plan});
  signOutStatus=Number(config.case.slice(-3));gate.resolve();
  await until(()=>alerts.length===1);
  assert.match(alerts[0],/^Home Assistant signed this tab out\./);
  assert.equal(document.getElementById('editor-save-state').textContent,'2 changes not saved');
  await wait(25);assert.equal(writes.length,1);
  signOutStatus=null;window.dispatchEvent(new Event('focus'));
  await Promise.all([save,later]);assert.equal(alerts.length,1);
  assert.equal(document.getElementById('editor-save-state').textContent,'Saved');
 }
 if(config.case==='raw_sender_does_not_alert'){
  gate.resolve();await save;
  const {sendOp}=await import(file('static/twin/editor/api.js'));
  await assert.rejects(sendOp({op:'refuse'}),error=>error.status===400&&/no longer exists/.test(error.message));
  assert.deepEqual(alerts,[]);
 }
 if(config.case==='start_over_clears_the_queue_base'){
  gate.resolve();await save;await wait(30);
  await press(document.getElementById('menu-start-over'));
  await until(()=>lastSnapshot.rounds.length===0);
  assert.equal(sceneOptions.getPlan(),null);assert.deepEqual(editorView.plan.buildings,[]);
  assert.deepEqual(alerts,[]);
 }
 if(config.case==='leaving_with_unsaved_warns'){
  const pending=new Event('beforeunload',{cancelable:true});window.dispatchEvent(pending);
  assert.ok(pending.defaultPrevented||pending.returnValue==='');
  gate.resolve();await save;const clean=new Event('beforeunload',{cancelable:true});window.dispatchEvent(clean);
  assert.equal(clean.defaultPrevented,false);
 }
 ok(config.case);ok('no_browser_dialogs');
 assert.deepEqual(domErrors,[]);assert.deepEqual(escaped,[]);
 window.dispatchEvent(new Event('pagehide'));console.log(`${passed}/${passed} queue editor checks passed`);
 } finally { if(hadWallParity)PARITY_PROVEN.add('move_wall');else PARITY_PROVEN.delete('move_wall'); }
 process.exit(0);
}catch(error){console.error(error);process.exit(1);}
"""

def run_case(case):
    started = time.perf_counter()
    code, output = run(DRIVER, {'stubs': STUBS, 'ids': template_ids(), 'case': case}, timeout=45, capture=True)
    return case, code, output, time.perf_counter() - started


def template_ids():
    ids = sorted(set(re.findall(r'id="([\w-]+)"', (ROOT / 'templates/house_editor.html').read_text(encoding='utf-8'))) | {'piece-card', 'rail-undo', 'rail-redo', 'rail-add-effect', 'editor-save-state', 'rail-move', 'rail-rotate', 'rail-scale'})
    return ids


if __name__ == '__main__':
    started = time.perf_counter()
    failed = 0
    cases = ('fallback_release_waits_for_equal_answer', 'cross_building_refresh', 'queued_unsent_holds_refresh', 'installed_answer_updates_signature', 'timing_refresh_waits_for_answer', 'timing_later_refresh_excluded', 'idle_answer_rebuild', 'idle_answer_kept', 'idle_failed_request', 'outline_object_settles', 'server_correction_remaps_selection', 'kept_release_draws_once', 'stale_poll_ignored', 'refusal_notice_and_selection', 'dropped_dependencies_share_one_notice',
                 'undo_waits_for_in_flight_step', 'undo_refuses_over_foreign_round_after_replay',
                 'second_release_is_local_while_first_saves', 'multi_round_gesture_keeps_its_history_turn',
                 'signed_out_401', 'signed_out_403', 'raw_sender_does_not_alert', 'start_over_clears_the_queue_base', 'leaving_with_unsaved_warns')
    cases = ('corrected_answer_committing_release', 'corrected_answer_during_next_gesture', 'fallback_answer_after_click', 'fallback_answer_during_lot_gesture', 'gesture_end_without_debt', 'fallback_answer_during_next_gesture', 'equal_answer_during_next_gesture', 'drag_cancel_serialises_with_correction') + cases
    cases = tuple('gesture_source_' + source + answer for source in ('Scene', 'Lot', 'Fixture', 'Terrain', 'Library') for answer in ('', ':equal')) + ('lot_queued_saved', 'lot_queued_refusal', 'lot_queued_building_saved', 'lot_queued_building_refusal', 'settle_lane_equal', 'settle_lane_corrected') + cases
    for case, code, output, elapsed in run_cases(run_case, cases):
        print(f'{case}: {elapsed:.2f}s (timeout 45s)')
        print(output, end='')
        failed += bool(code)
    print(f'{len(cases)-failed}/{len(cases)} scenarios; wall time {time.perf_counter()-started:.2f}s')
    sys.exit(bool(failed))
