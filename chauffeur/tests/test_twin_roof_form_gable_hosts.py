"""Roof form changes moving gable edges under gable-hosted openings stay on the server path."""
from copy import deepcopy
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services import twin_model_bridge as bridge, twin_model_ops as ops
from twin_editor_dom import run_node
from test_twin_edit_parity_js import DRIVER as PARITY_DRIVER
from test_twin_scene_parity_js import PREFIX

PREPARE_FIXTURE = PARITY_DRIVER.split("const rows=[];", 1)[0] + r"""
process.exit(0);
"""

NODE_DRIVER = PREFIX + r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {planRenderKey}=await import(file('static/twin/scene_parity.js'));
const yardIdle=async v=>{while(v.yardSettling)await new Promise(r=>setTimeout(r,5));if(v.yardError)throw v.yardError;};

// 1. Real Python model ops: ridge x->y with gable window ghosts the window on the server.
{
 const {plan,answer,op}=input.withGable;
 assert.notEqual(plan.buildings[0].openings.find(o=>o.id==='gable-window')?.state,'ghost','fixture gable window starts settled');
 const ghosted=answer.buildings[0].openings.find(o=>o.id==='gable-window');
 assert.equal(ghosted?.state,'ghost','server ghosts the gable window when its gable edge becomes an eave');
 assert.ok((answer.buildings[0].flags||[]).some(f=>f.piece==='gable-window'),'server records a flag for the displaced gable window');
 assert.equal(applyLocal(plan,op),null,'applyLocal returns null so the editor waits for the server');
 location.search='?test=1';const shell=new Element(),host=new Element();shell.className='editor-shell';shell.append(host);
 const v=await mountTwin(host,{plan,kit,tier:'low',bake:false});
 try{
  const other=v.groups.levels['b:L1'];
  const settled=await v.settle(answer,{op:op.op,buildingId:'a'});await yardIdle(v);
  assert.equal(settled.path,'rebuild','server ghosting answer settles via rebuild');
  assert.ok(v.groups.levels['b:L1']===other,'untouched neighbour building retained');
  const parity=await v.verifyParity();
  assert.equal(parity.ok,true,'authoritative ghosted answer matches cold build: '+JSON.stringify(parity.diffs));
 }finally{v.dispose();}
}

// 2. Real Python model ops: ridge x->y with NO gable openings still patches locally and matches the server.
{
 const {plan,answer,op}=input.withoutGable;
 const local=applyLocal(plan,op);
 assert.ok(local,'ridge change without gable openings stays local');
 assert.equal(planRenderKey(local.plan.buildings),planRenderKey(answer.buildings),'local ridge change matches authoritative server answer');
 location.search='?test=1';const shell=new Element(),host=new Element();shell.className='editor-shell';shell.append(host);
 const v=await mountTwin(host,{plan,kit,tier:'low',bake:false});
 try{
  const level=v.groups.levels['a:L1'],other=v.groups.levels['b:L1'];
  const settled=await v.settle(local.plan,{op:op.op,buildingId:'a',levelId:local.level,touched:local.touched});await yardIdle(v);
  assert.equal(settled.path,'patch','ridge change without gable openings settles as a scoped roof patch');
  assert.ok(v.groups.levels['a:L1']===level,'roof patch retains the edited level');
  assert.ok(v.groups.levels['b:L1']===other,'roof patch retains the neighbour building');
  const parity=await v.verifyParity();
  assert.equal(parity.ok,true,'patched ridge change matches cold build: '+JSON.stringify(parity.diffs));
 }finally{v.dispose();}
}

// 3. Guard matrix across kind, ridge, low_side, ends, roof unit membership, and non-over-guarding.
{
 const base=input.withGable.plan;
 // kind changes that alter gable edges with a gable window -> null
 for(const value of ['hip','shed','flat']){
  assert.equal(applyLocal(base,{op:'set',building:'a',id:'roof',field:'kind',value}),null,'kind->'+value+' with gable window returns null');
 }
 // ends change removing a gable edge (even on the opposite end) -> null
 assert.equal(applyLocal(base,{op:'set',building:'a',id:'roof',field:'ends',value:{x0:'hip',x1:'gable'}}),null,
  'ends changing gable edge set with gable window returns null');
 // ends change gable->clip keeps the same gable edge set -> still local
 assert.ok(applyLocal(base,{op:'set',building:'a',id:'roof',field:'ends',value:{x0:'clip',x1:'gable'}}),
  'ends gable->clip keeps gable edge set and stays local');
 // low_side change on a shed roof with a gable-hosted opening -> null
 {
  const shed=structuredClone(base);
  const s=shed.buildings[0].roof.sections[0];
  s.kind='shed';s.low_side='x0';delete s.ridge;delete s.ends;
  shed.buildings[0].roofs[0].kind='shed';delete shed.buildings[0].roofs[0].ridge;
  assert.equal(applyLocal(shed,{op:'set',building:'a',id:'roof',field:'low_side',value:'y0'}),null,
   'shed low_side change with gable opening returns null');
  // Same low_side change with no gable opening -> still local
  shed.buildings[0].openings=shed.buildings[0].openings.filter(o=>!o.gable);
  assert.ok(applyLocal(shed,{op:'set',building:'a',id:'roof',field:'low_side',value:'y0'}),
   'shed low_side change without gable opening stays local');
 }
 // Roof unit closure: gable opening on a sibling section sharing roof_group/roof -> null
 {
  const multi=structuredClone(base);
  multi.buildings[0].roof.sections[0].roof_group='unit-1';
  multi.buildings[0].roof.sections.push({id:'roof-leg',roof:'roof-leg',roof_group:'unit-1',kind:'gable',ridge:'x',rect:[12,0,20,12],plate:17,pitch:6,overhang:.5});
  multi.buildings[0].openings.find(o=>o.id==='gable-window').section='roof-leg';
  assert.equal(applyLocal(multi,{op:'set',building:'a',id:'roof',field:'ridge',value:'y'}),null,
   'gable opening on another section in the same roof unit guards the edit');
 }
 // Opening on an unrelated roof unit does not guard this roof's ridge change
 {
  const separate=structuredClone(base);
  separate.buildings[0].roof.sections.push({id:'other-roof',roof:'other-roof',kind:'gable',ridge:'x',rect:[20,0,30,12],plate:17,pitch:6,overhang:.5});
  separate.buildings[0].openings.find(o=>o.id==='gable-window').section='other-roof';
  assert.ok(applyLocal(separate,{op:'set',building:'a',id:'roof',field:'ridge',value:'y'}),
   'gable opening on a different roof unit does not block ridge patch');
 }
 // Non-form fields (pitch, plate, overhang) with a gable window still apply locally
 for(const [field,value] of [['pitch',9],['plate',18],['overhang',1.5]]){
  assert.ok(applyLocal(base,{op:'set',building:'a',id:'roof',field,value}),
   field+' with gable window still applies locally');
 }
 // set_object on a floor-hosted item without a position field must not invent one
 {
  const withItem=structuredClone(base);
  withItem.buildings[0].items.push({id:'floor-chair',asset:'test-chair',host:{floor:'room',u:.5,v:.5},rotation:0,scale:1});
  const local=applyLocal(withItem,{op:'set_object',building:'a',id:'floor-chair',properties:{rotation:45}});
  assert.ok(local,'set_object rotation stays local');
  const edited=local.plan.buildings[0].items.find(i=>i.id==='floor-chair');
  assert.equal(edited.rotation,45);
  assert.equal('position' in edited,false,'set_object does not add spurious position field');
 }
}

console.log('PASS test_twin_roof_form_gable_hosts');
process.exit(0);
"""


def _prepare_pair(with_gable: bool):
    case = 'set_roof_pitch' if with_gable else 'set_roof_kind'
    code, out = run_node(PREPARE_FIXTURE, {'root': ROOT.as_posix(), 'case': case, 'prepare': True}, timeout=45)
    assert code == 0, out
    prepared = json.loads(next(line[8:] for line in out.splitlines() if line.startswith('PREPARE ')))
    plan = prepared['plan']
    plan['units'] = 'ft'
    if not with_gable:
        plan['buildings'][0]['openings'] = [o for o in plan['buildings'][0]['openings'] if not o.get('gable')]
    model, _ = bridge.assemble(plan)
    flat_before = bridge.flatten(model)
    op = {'op': 'set', 'building': 'a', 'id': 'roof', 'field': 'ridge', 'value': 'y'}
    after_model, _ = ops.apply(deepcopy(model), op)
    flat_after = bridge.flatten(after_model)
    return {'plan': flat_before, 'answer': flat_after, 'op': op}


if __name__ == '__main__':
    with_gable = _prepare_pair(True)
    # Prove the server behavior directly in Python too.
    gw = next(o for o in with_gable['answer']['buildings'][0]['openings'] if o['id'] == 'gable-window')
    assert gw.get('state') == 'ghost', gw
    flags = with_gable['answer']['buildings'][0].get('flags', [])
    assert any(f.get('piece') == 'gable-window' for f in flags), flags

    without_gable = _prepare_pair(False)
    assert not any(o.get('gable') for o in without_gable['plan']['buildings'][0]['openings'])

    code, out = run_node(NODE_DRIVER, {
        'root': ROOT.as_posix(),
        'withGable': with_gable,
        'withoutGable': without_gable,
    }, timeout=120)
    print(out)
    sys.exit(code)
