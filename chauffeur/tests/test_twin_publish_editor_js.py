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
 assert.deepEqual(domErrors,[]);assert.deepEqual(escaped,[]);
 window.dispatchEvent(new Event('pagehide'));
 console.log(`${passed}/${passed} publish editor checks passed`);process.exit(0);
}catch(error){console.error(error);process.exit(1);}
"""

if __name__ == '__main__':
    ids = set(re.findall(r'id="([\w-]+)"', (ROOT / 'templates/house_editor.html').read_text(encoding='utf-8')))
    ids.update(['piece-card', 'rail-undo', 'rail-redo', 'rail-add-effect'])
    sys.exit(run(DRIVER, {'stubs': STUBS, 'ids': sorted(ids)}, timeout=45))
