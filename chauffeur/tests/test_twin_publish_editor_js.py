"""Reset wiring through the real editor boot, request, polling and history lane."""
import re
import sys
from twin_live_node_rig import run
from test_twin_bake_editor_gate_js import DRIVER as GATE_DRIVER, STUBS, ROOT

STUBS = STUBS.replace(
    'export const createStatusChip=()=>({update(){}});',
    '''export const createStatusChip=(_host,options)=>{
      globalThis.publishOptions=options;
      // This starts synchronously, before the editor has created history.
      globalThis.earlyReset=options.post('draft/reset',{});earlyReset.catch(()=>{});
      return {update(){},dispose(){}};
    };''')
DRIVER = GATE_DRIVER.split(' // Real applyOpNow queue scenarios')[0].replace(
    'const state=()=>({plan:', 'const state=()=>({current_round:rounds.at(-1).id,plan:').replace(
    'text:async()=>JSON.stringify(body)', 'text:async()=>JSON.stringify(body),json:async()=>body').replace(
    "'./api.js',", "'./api.js','./bake_queue.js','../bed_plants.js','./bed_card.js',").replace(
    "if(path==='materials')", """if(path==='bake-queue'){
      globalThis.pcQueueReads=(globalThis.pcQueueReads||0)+1;
      if(init.method==='POST'){globalThis.pcQueued=JSON.parse(init.body);return response(200,{id:'pc-job',...pcQueued,state:'queued'});}
      return response(200,{runner:{connected:true},active:null,recent:[]});
    }
    if(path==='bake-queue/jobs/pc-job/cancel'){globalThis.pcCancel=true;return response(200,{id:'pc-job',state:'cancelled'});}
    if(path==='materials')""").replace(
    "if(path==='materials')", """if(path==='twin/draft/reset'){
      if(!globalThis.allowReset)return response(409,{detail:'Reset refused'});
      plan.buildings[0].name='Published house';record();return response(200,{});
    }
    if(path==='materials')""") + r"""
 await assert.rejects(earlyReset,/Reset refused/);
 ok('Back to published before history exists reaches the server without a TypeError');
 const beforeStatus=document.getElementById('editor-status').textContent;
 await assert.rejects(publishOptions.post('draft/reset',{}),/Reset refused/);
 assert.equal(document.getElementById('editor-status').textContent,beforeStatus,'reset errors are left to the chip');
 // Default history users still report failures, and the queue remains usable.
 await assert.rejects(houseOptions.history.perform(async()=>{throw Error('Ordinary history failure');}),/Ordinary history failure/);
 assert.match(document.getElementById('editor-status').textContent,/Ordinary history failure/);
 ok('reset errors have one owner while ordinary history errors retain their status notice');
 const previous=rounds.at(-1).id,beforeSheets=sheetReads;
 globalThis.allowReset=true;
 await publishOptions.post('draft/reset',{});await publishOptions.reset();
 assert.equal(editorView.plan.buildings[0].name,'Published house');
 assert.ok(sheetReads>beforeSheets,'reset reloads sheets');
 await press(document.getElementById('rail-undo'));await until(()=>reverts.length===1);
 assert.equal(reverts[0],previous,'reset remains one undoable history step');
 assert.notEqual(editorView.plan.buildings[0].name,'Published house');
 ok('successful Back to published reloads the house and is undoable');
 await until(()=>publishOptions.queue.connected());
 assert.equal(bakeOptions.background.connected(),true);
 let starts=0;
 const fakeRuntime={key:async()=> 'editor-key',active:()=>true,state:()=>({}),start:()=>starts++};
 await bakeOptions.background.bake(fakeRuntime,false);
 assert.deepEqual(pcQueued,{round:rounds.at(-1).id,key:'editor-key',publish:false,force:false});assert.equal(starts,0);
 assert.equal(publishOptions.queue.active().id,'pc-job','Publish and Bake share the editor queue');
 await publishOptions.queue.cancel('pc-job');assert.equal(pcCancel,true);
 ok('connected editor Bake shares its queue with Publish, uses the draft round and cancels on the PC');
 assert.deepEqual(domErrors,[]);assert.deepEqual(escaped,[]);
 window.dispatchEvent(new Event('pagehide'));
 console.log(`${passed}/${passed} publish editor checks passed`);process.exit(0);
}catch(error){console.error(error);process.exit(1);}
"""

if __name__ == '__main__':
    ids = set(re.findall(r'id="([\w-]+)"', (ROOT / 'templates/house_editor.html').read_text(encoding='utf-8')))
    ids.update(['piece-card', 'rail-undo', 'rail-redo', 'rail-add-effect'])
    sys.exit(run(DRIVER, {'stubs': STUBS, 'ids': sorted(ids)}, timeout=45))
