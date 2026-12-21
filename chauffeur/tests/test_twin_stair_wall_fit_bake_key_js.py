"""Stair wall-fit receiver changes invalidate only plans with settled stairs."""
from pathlib import Path
import sys
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const {keyInputs,BAKE_GENERATOR_VERSION,sameKeyInputs}=await import(file('static/twin/bake/key_inputs.js'));
const plan=stairs=>({buildings:[{stairs}],site:{}});
await test('stair_free_plan_keeps_generator_stamp',()=>{
 assert.equal(keyInputs({plan:plan([])}).generator,BAKE_GENERATOR_VERSION);
});
await test('settled_stair_invalidates_previous_bake_once',()=>{
 for(const state of [undefined,'settled']){
  const p=plan([{state}]),now=keyInputs({plan:p});
  assert.equal(now.generator,BAKE_GENERATOR_VERSION+'+stair-wall-fit-2');
  assert.equal(sameKeyInputs({...now,generator:BAKE_GENERATOR_VERSION},now),false);
  assert.equal(sameKeyInputs({...now,generator:now.generator.replace(/2$/, '1')},now),false);
  assert.equal(sameKeyInputs(now,keyInputs({plan:structuredClone(p)})),true);
 }
 assert.equal(keyInputs({plan:{buildings:[{stairs:[]},{stairs:[{state:'settled'}]}]}}).generator,
  BAKE_GENERATOR_VERSION+'+stair-wall-fit-2');
});
await test('ghost_and_proposal_stairs_keep_generator_stamp',()=>{
 assert.equal(keyInputs({plan:plan([{state:'ghost'},{state:'proposal'}])}).generator,BAKE_GENERATOR_VERSION);
});
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(output)
    sys.exit(code or 0)
