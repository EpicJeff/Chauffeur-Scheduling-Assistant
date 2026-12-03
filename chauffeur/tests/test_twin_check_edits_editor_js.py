"""Check-mode persistence, idle cancellation and status through the real editor boot."""
from pathlib import Path
import re
import sys
from twin_live_node_rig import run
from test_twin_edit_queue_editor_js import DRIVER as QUEUE_DRIVER, STUBS

ROOT = Path(__file__).resolve().parents[1]
DRIVER = QUEUE_DRIVER.split(' // Real applyOpNow', 1)[0].replace(' const {boot}=', " const storage=new Map(config.persisted ? [['twin-check-edits','true']] : []);globalThis.localStorage={getItem:key=>storage.get(key)??null,setItem:(key,value)=>storage.set(key,value)}; const {boot}=") + r"""
 for(const id of ['houses-panel','cc-confirm-modal','cc-input-modal','cc-choice-modal']){const n=document.getElementById(id);if(n){n.hidden=true;n.classList.add('hidden');}}
 const toggle=document.getElementById('editor-check-edits');
 if(config.persisted){assert.equal(toggle.checked,true);window.dispatchEvent(new Event('pagehide'));console.log('Stored check-mode preference restored on boot');process.exit(0);}
 assert.equal(toggle.checked,false);let calls=0;const tables=[];
 console.table=rows=>tables.push(rows);
 if(config.safety){
  const refreshes=[],seen=[],order=[];
  editorView.settle=async(p,info)=>{seen.push(info.op);editorView.plan=p;return {path:'deform',selection:info.selection,buildings:[info.op==='update_light_fixture'?'other':'b']};};
  editorView.refreshBuildings=async ids=>{refreshes.push(ids);order.push('refresh');};
  editorView.verifyParity=async()=>{calls++;order.push('check');return {ok:true,diffs:[]};};
  await hooks.op({op:'update_effect_fixture',id:'effect-test',change:{at:[14,16,3]}});
  await wait(300);
  await hooks.op({op:'update_light_fixture',entity_id:'light.test',id:'light-test',change:{at:[24,26,4]}});
  await wait(350);assert.equal(refreshes.length,0,'new edit restarts idle');
  document.body.dispatchEvent(new KeyboardEvent('keydown',{bubbles:true,key:'a'}));
  await wait(350);assert.equal(refreshes.length,0,'key input restarts idle with checks off');
  document.body.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,pointerId:9,buttons:1}));
  await wait(700);assert.equal(refreshes.length,0,'held pointer blocks refresh');
  document.body.dispatchEvent(new PointerEvent('pointerup',{bubbles:true,pointerId:9,buttons:0}));
  await until(()=>refreshes.length===1);
  assert.deepEqual(refreshes[0].sort(),['b','other']);assert.equal(calls,0,'parity remains opt-in');
  assert.deepEqual(seen,['update_effect_fixture','update_light_fixture']);
  toggle.checked=true;toggle.dispatchEvent(new Event('change',{bubbles:true}));
  order.length=0;
  await hooks.op({op:'update_effect_fixture',id:'effect-test',change:{at:[16,16,3]}});
  await until(()=>calls===1);assert.deepEqual(order,['refresh','check']);
  // A kept gesture has already moved view.plan, so settle reports no changed levels.
  editorView.settle=async(p,info)=>{seen.push(info.op);editorView.plan=p;return {path:'deform',selection:info.selection,buildings:[]};};
  const operation={op:'move_wall',building:'b',wall:'w',by:1};
  const local=(await import(file('static/twin/editor/local_ops.js'))).applyLocal(sceneOptions.getPlan(),operation).plan;
  editorView.plan=local;
  await hooks.op(operation,{drag:true,local,selection:{pieceId:'w',buildingId:'b'}});
  await until(()=>refreshes.length===3);assert.deepEqual(refreshes[2],['b']);
  assert.equal(seen.filter(op=>op==='move_wall').length,0,'installed preview skips settle');
  await hooks.op({op:'batch',ops:[{op:'update_effect_fixture',id:'effect-test',change:{at:[18,16,3]}},
   {op:'update_light_fixture',entity_id:'light.test',id:'light-test',change:{at:[25,26,4]}}]});
  await until(()=>refreshes.length===4);
  assert.deepEqual(seen.find(Array.isArray),['update_effect_fixture','update_light_fixture'],'batch passes its member op names');
  plan.effect_fixtures[0].at[0]++;record();window.dispatchEvent(new Event('focus'));
  await until(()=>refreshes.length===5);assert.equal(seen.at(-1),null,'foreign polls are unproven');
  assert.deepEqual(domErrors,[]);assert.deepEqual(escaped,[]);
  window.dispatchEvent(new Event('pagehide'));console.log('Safety-net idle, union, held input, op forwarding, kept release and refresh-before-check passed');process.exit(0);
 }
 if(config.refreshFailures){
  let attempts=0,repaired=false;const warnings=[];
  console.warn=(...args)=>warnings.push(args);
  editorView.settle=async(p,info)=>{editorView.plan=p;return {path:'deform',selection:info.selection,buildings:['b']};};
  editorView.refreshBuildings=async ids=>{attempts++;assert.deepEqual(ids,['b']);if(attempts<=2)throw Error('refresh '+attempts);repaired=true;};
  await hooks.op({op:'update_effect_fixture',id:'effect-test',change:{at:[14,16,3]}});
  await until(()=>attempts===3);
  assert.equal(repaired,true,'eventual refresh repairs the scene');
  assert.equal(warnings.length,2,'one report per refresh failure');
  assert.deepEqual(warnings.map(w=>w[1].message),['refresh 1','refresh 2']);
  await hooks.op({op:'set_yard_look',part:'lawn',values:{tint:'#335533'}});
  await wait(750);assert.deepEqual(alerts,[],'later edit never reports old refresh error');
  assert.deepEqual(escaped,[]);window.dispatchEvent(new Event('pagehide'));
  console.log('Two failed refreshes retry and repair without poisoning sceneWork');process.exit(0);
 }
 if(config.refreshCap){
  let attempts=0;console.warn=()=>{};
  editorView.settle=async(p,info)=>{editorView.plan=p;return {path:'deform',selection:info.selection,buildings:['b']};};
  editorView.refreshBuildings=async()=>{attempts++;throw Error('persistent refresh failure');};
  await hooks.op({op:'update_effect_fixture',id:'effect-test',change:{at:[14,16,3]}});
  for(let i=0;i<200&&attempts<11;i++)await wait(50);
  assert.equal(attempts,11,'initial refresh plus ten retries');await wait(750);assert.equal(attempts,11);
  editorView.refreshBuildings=async()=>{attempts++;if(attempts===12)throw Error('one more failure');};
  await hooks.op({op:'set_yard_look',part:'lawn',values:{tint:'#335533'}});
  await until(()=>attempts===13);
  assert.deepEqual(alerts,[]);
  window.dispatchEvent(new Event('pagehide'));console.log('Refresh retries capped at ten; next edit resets the cap');process.exit(0);
 }
 if(config.correction){
  const seen=[],refreshes=[];
  editorView.settle=async(p,info)=>{seen.push(info.op);editorView.plan=p;return {path:'deform',selection:info.selection,buildings:['b']};};
  editorView.refreshBuildings=async ids=>refreshes.push(ids);
  const gate=deferred();holdResponse=gate;
  const save=hooks.op({op:'set_yard_look',part:'lawn',values:{tint:'#335533'}});
  await until(()=>writes.length===1);
  plan.buildings[0].name='Server correction';gate.resolve();await save;
  await until(()=>refreshes.length===1);
  assert.deepEqual(seen,['set_yard_look',null],'server corrections are unproven even after a proven op');
  assert.deepEqual(refreshes,[['b']]);assert.deepEqual(alerts,[]);
  window.dispatchEvent(new Event('pagehide'));console.log('Proven-op server correction receives the safety net');process.exit(0);
 }
 if(config.preview){
  const refreshes=[];let settleCalls=0;
  editorView.refreshBuildings=async ids=>refreshes.push(ids);
  // A gizmo updates view.plan through rebuildLevel, then commits without local.
  const move={op:'move_wall',building:'b',wall:'w',by:1};
  editorView.plan=(await import(file('static/twin/editor/local_ops.js'))).applyLocal(sceneOptions.getPlan(),move).plan;
  const original=editorView.settle;
  editorView.settle=async(...args)=>{settleCalls++;return original(...args);};
  await hooks.op(move,{selection:{pieceId:'w',buildingId:'b'}});
  await until(()=>refreshes.length===1);assert.deepEqual(refreshes,[['b']]);assert.equal(settleCalls,0);
  // An outline-only unproven edit already cold-rebuilt by settle needs no net.
  editorView.settle=async(p,info)=>{editorView.plan=p;return {path:'rebuild',selection:info.selection,buildings:[]};};
  await hooks.op({op:'update_effect_fixture',id:'effect-test',change:{at:[14,16,3]}});
  await wait(750);assert.equal(refreshes.length,1,'cold settle skips duplicate refresh');
  // A top-level deformation repairs generated effects without invalidating buildings.
  editorView.settle=async(p,info)=>{editorView.plan=p;return {path:'deform',selection:info.selection,buildings:[]};};
  await hooks.op({op:'update_effect_fixture',id:'effect-test',change:{at:[16,16,3]}});
  await until(()=>refreshes.length===2);assert.deepEqual(refreshes[1],[]);
  assert.deepEqual(alerts,[]);window.dispatchEvent(new Event('pagehide'));console.log('Preview short circuit, missing-local net, cold settle and top-level repair passed');process.exit(0);
 }
 if(config.localFailure){
  let settleAttempts=0;
  editorView.settle=async(p,info)=>{
   if(++settleAttempts===1)throw Error('local settle failed');
   editorView.plan=p;return {path:'rebuild',selection:info.selection,buildings:[]};
  };
  const {report}=await import(file('static/twin/editor/api.js'));
  await assert.rejects(hooks.op({op:'update_effect_fixture',id:'effect-test',change:{at:[14,16,3]}}).catch(error=>{report(error);throw error;}),/local settle failed/);
  const count=alerts.length;assert.equal(count,1,'caller reports local settle once');
  editorView.settle=async(p,info)=>{editorView.plan=p;return {path:'rebuild',selection:info.selection,buildings:[]};};
  await hooks.op({op:'update_effect_fixture',id:'effect-test',change:{at:[16,16,3]}});
  await wait(750);assert.equal(alerts.length,count,'next edit does not report previous settle failure');
  assert.deepEqual(domErrors,[]);assert.deepEqual(escaped,[]);
  window.dispatchEvent(new Event('pagehide'));console.log('Local settle failure reports once');process.exit(0);
 }
 if(config.retries){
  const waitForCheck=async predicate=>{for(let i=0;i<200&&!predicate();i++)await wait(50);assert.ok(predicate(),'edit check completes within 10 seconds');};
  editorView.verifyParity=async()=>{calls++;return {ok:null,reason:'Not ready'};};
  toggle.checked=true;toggle.dispatchEvent(new Event('change',{bubbles:true}));
  await hooks.op({op:'update_effect_fixture',id:'effect-test',change:{at:[14,16,3]}},{label:'Moving the wall'});
  const skipped='Edit check skipped: the scene did not settle';
  await waitForCheck(()=>document.getElementById('editor-status').textContent===skipped);
  assert.equal(calls,10);
  document.body.dispatchEvent(new KeyboardEvent('keydown',{bubbles:true,key:'a'}));
  await wait(750);assert.equal(calls,10,'retry limit clears the pending check');
  editorView.verifyParity=async()=>{calls++;return calls===11?{ok:null}:{ok:true,diffs:[],ms:1};};
  await hooks.op({op:'update_effect_fixture',id:'effect-test',change:{at:[16,16,3]}},{label:'Another wall move'});
  await wait(100); // Let the save's background state refresh finish before testing parity's status.
  document.getElementById('editor-status').textContent='Keep this status after retry';
  await waitForCheck(()=>calls===12);await wait(750);assert.equal(calls,12,'new edit resets the retry count');
  assert.equal(document.getElementById('editor-status').textContent,'Keep this status after retry');
  assert.deepEqual(domErrors,[]);assert.deepEqual(escaped,[]);
  window.dispatchEvent(new Event('pagehide'));console.log('Not-ready checks stop after 10 attempts and a new edit resets the limit');process.exit(0);
 }
 const diffs=[{owner:'b:w',material:'wall',kind:'changed'},{owner:'b:w',material:'trim',kind:'missing'}];
 editorView.verifyParity=async()=>{calls++;return {ok:false,diffs,ms:1};};
 toggle.checked=true;toggle.dispatchEvent(new Event('change',{bubbles:true}));
 assert.equal(localStorage.getItem('twin-check-edits'),'true');
 const save=hooks.op({op:'update_effect_fixture',id:'effect-test',change:{at:[14,16,3]}},{label:'Moving the wall'});
 await save;await wait(350);assert.equal(calls,0,'wait for idle');
 document.body.dispatchEvent(new KeyboardEvent('keydown',{bubbles:true,key:'a'}));
 await wait(350);assert.equal(calls,0,'key input restarts idle');
 const pointer=new PointerEvent('pointerdown',{bubbles:true,pointerId:9,buttons:1});document.body.dispatchEvent(pointer);
 await wait(650);assert.equal(calls,0,'a held pointer never runs parity');
 document.body.dispatchEvent(new PointerEvent('pointerup',{bubbles:true,pointerId:9,buttons:0}));
 await until(()=>calls===1);assert.equal(document.getElementById('editor-status').textContent,'Edit check: Moving the wall left 1 piece out of date');assert.deepEqual(tables,[diffs]);
 diffs.push({owner:'b:door',material:'door',kind:'changed'});
 await hooks.op({op:'update_effect_fixture',id:'effect-test',change:{at:[15,16,3]}},{label:'Moving two pieces'});
 await until(()=>calls===2);assert.equal(document.getElementById('editor-status').textContent,'Edit check: Moving two pieces left 2 pieces out of date');
 editorView.verifyParity=async()=>{calls++;return {ok:true,diffs:[],ms:1};};
 await hooks.op({op:'update_effect_fixture',id:'effect-test',change:{at:[16,16,3]}},{label:'Another wall move'});
 await wait(100); // The state poll owns its own status update.
 document.getElementById('editor-status').textContent='Keep this status';
 await until(()=>calls===3);assert.equal(document.getElementById('editor-status').textContent,'Keep this status');
 await hooks.op({op:'update_effect_fixture',id:'effect-test',change:{at:[18,16,3]}});
 toggle.checked=false;toggle.dispatchEvent(new Event('change',{bubbles:true}));
 assert.equal(localStorage.getItem('twin-check-edits'),'false');await wait(700);assert.equal(calls,3,'turning off cancels pending check');
 assert.deepEqual(domErrors,[]);assert.deepEqual(escaped,[]);
 window.dispatchEvent(new Event('pagehide'));console.log('Check-mode persistence, idle, drag, mismatch, pass and cancellation passed');process.exit(0);
}catch(error){console.error(error);process.exit(1);}
"""

if __name__ == '__main__':
    ids = sorted(set(re.findall(r'id="([\w-]+)"', (ROOT / 'templates/house_editor.html').read_text(encoding='utf-8'))) | {'piece-card', 'rail-undo', 'rail-redo', 'rail-add-effect', 'editor-save-state', 'rail-select', 'rail-move', 'rail-rotate', 'rail-scale', 'rail-library'})
    failed = 0
    for options in ({}, {'persisted': True}, {'retries': True}, {'safety': True}, {'refreshFailures': True}, {'refreshCap': True}, {'correction': True}, {'preview': True}, {'localFailure': True}):
        failed += bool(run(DRIVER, {'stubs': STUBS, 'ids': ids, 'case': 'check_edits', **options}, timeout=45))
    sys.exit(bool(failed))
