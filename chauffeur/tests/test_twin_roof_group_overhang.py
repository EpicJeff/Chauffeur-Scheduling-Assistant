"""Grouped porch overhangs stay on the server path; ungrouped overhangs stay local."""
from copy import deepcopy
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / 'tests') not in sys.path:
    sys.path.insert(0, str(ROOT / 'tests'))

from services import twin_model, twin_model_bridge as bridge, twin_model_ops as ops
from twin_editor_dom import run_node
from twin_porch_clip_cases import house
from test_twin_scene_parity_js import PREFIX

WRAP_POLYGON = [[0, 0], [0, -10], [18, -10], [18, 6], [12, 6], [12, 0]]
SINGLE_POLYGON = [[0, 0], [12, 0], [12, -6], [0, -6]]

NODE_DRIVER = PREFIX + r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {planRenderKey}=await import(file('static/twin/scene_parity.js'));
const yardIdle=async v=>{while(v.yardSettling)await new Promise(r=>setTimeout(r,5));if(v.yardError)throw v.yardError;};

// 1. Unequal-depth wraparound shed porch: overhang 1 -> 0.5 and 1 -> 0 stay on server path.
for(const {label,plan,answer,op} of input.wrapOverhangs){
 assert.equal(applyLocal(plan,op),null,label+': applyLocal returns null for grouped roof overhang');
 location.search='?test=1';const shell=new Element(),host=new Element();shell.className='editor-shell';shell.append(host);
 const v=await mountTwin(host,{plan,kit,tier:'low',bake:false});
 try{
  const level=v.groups.levels['B1:L1'];
  const settled=await v.settle(answer,{op:op.op,buildingId:'B1',levelId:'L1',touched:null});await yardIdle(v);
  assert.equal(settled.path,'patch',label+': authoritative server answer settles by scoped patch');
  assert.ok(v.groups.levels['B1:L1']===level,label+': scoped patch retains the edited level');
  const parity=await v.verifyParity();
  assert.equal(parity.ok,true,label+': server answer matches cold build: '+JSON.stringify(parity.diffs));
 }finally{v.dispose();}
}

// 2. Grouped porch pitch edit (no roof_group-wide server effect) stays local and matches Python.
{
 const {plan,answer,op}=input.wrapPitch;
 const local=applyLocal(plan,op);
 assert.ok(local,'grouped porch pitch edit stays local');
 assert.equal(planRenderKey(local.plan.buildings[0].roofs),planRenderKey(answer.buildings[0].roofs),
  'local grouped pitch roof records match Python');
 assert.equal(planRenderKey(local.plan.buildings[0].roof.sections),planRenderKey(answer.buildings[0].roof.sections),
  'local grouped pitch roof sections match Python');
}

// 3. Ungrouped roof overhang edits (1 -> 1.5 and 1 -> 0) stay local and match Python.
for(const {label,plan,answer,op} of input.ungroupedOverhangs){
 const local=applyLocal(plan,op);
 assert.ok(local,label+': ungrouped roof overhang stays local');
 assert.equal(planRenderKey(local.plan.buildings),planRenderKey(answer.buildings),
  label+': local ungrouped overhang matches authoritative Python answer');
 location.search='?test=1';const shell=new Element(),host=new Element();shell.className='editor-shell';shell.append(host);
 const v=await mountTwin(host,{plan,kit,tier:'low',bake:false});
 try{
  const level=v.groups.levels['B1:L1'];
  const settled=await v.settle(local.plan,{op:op.op,buildingId:'B1',levelId:local.level,touched:local.touched});await yardIdle(v);
  assert.equal(settled.path,'patch',label+': ungrouped overhang settles by scoped patch');
  assert.ok(v.groups.levels['B1:L1']===level,label+': scoped patch retains the edited level');
  const parity=await v.verifyParity();
  assert.equal(parity.ok,true,label+': ungrouped overhang matches cold build: '+JSON.stringify(parity.diffs));
 }finally{v.dispose();}
}

// 4. Single-record roof_group (straight porch, one roof record) stays local and matches Python.
{
 const {plan,answer,op}=input.singleGroupOverhang;
 const local=applyLocal(plan,op);
 assert.ok(local,'single-record roof_group overhang stays local');
 assert.equal(planRenderKey(local.plan.buildings),planRenderKey(answer.buildings),
  'local single-record roof_group overhang matches Python');
}

console.log('PASS test_twin_roof_group_overhang');
process.exit(0);
"""


def _wrap_model():
    model, _ = ops.apply(
        house([[0, 0], [12, 0], [12, 12], [0, 12]]),
        dict(op='add_porch', building='B1', level='L1', host_wall='cw0', roof='shed', polygon=WRAP_POLYGON),
    )
    model, _ = twin_model.normalize(model)
    b = model['buildings'][0]
    by_side = {}
    for record in b['roofs']:
        section = ops.roofs.to_sections(record)[0]
        by_side[section['low_side']] = record['id']
    assert set(by_side) == {'y0', 'x1'}, by_side
    return model, by_side['y0'], by_side['x1']


def _ungrouped_model():
    model, _ = ops.apply(
        house([[0, 0], [12, 0], [12, 12], [0, 12]]),
        dict(op='roof_over', building='B1', rooms=['clip-house'], pitch=6, overhang=1),
    )
    model, _ = twin_model.normalize(model)
    roof = model['buildings'][0]['roofs'][0]
    assert 'roof_group' not in roof, roof
    return model, roof['id']


def _single_group_porch_model():
    model, _ = ops.apply(
        house([[0, 0], [12, 0], [12, 12], [0, 12]]),
        dict(op='add_porch', building='B1', level='L1', host_wall='cw0', roof='shed', polygon=SINGLE_POLYGON),
    )
    model, _ = twin_model.normalize(model)
    roofs = model['buildings'][0]['roofs']
    assert len(roofs) == 1 and roofs[0].get('roof_group'), roofs
    return model, roofs[0]['id']


def _pair(model, op):
    flat_before = bridge.flatten(model)
    after_model, _ = ops.apply(deepcopy(model), op)
    flat_after = bridge.flatten(after_model)
    return after_model, {'plan': flat_before, 'answer': flat_after, 'op': op}


if __name__ == '__main__':
    wrap_model, front_id, side_id = _wrap_model()

    # Verify initial unequal-depth wraparound geometry from Python.
    before_roofs = {r['id']: r for r in wrap_model['buildings'][0]['roofs']}
    assert before_roofs[front_id]['overhang'] == 1 and before_roofs[side_id]['overhang'] == 1
    assert abs(before_roofs[front_id]['derived_overhangs']['1'] - 0.6) < 1e-6
    assert abs(before_roofs[side_id]['derived_overhangs']['1'] - 0.6) < 1e-6

    # 1 -> 0.5: Python changes BOTH legs' overhang and re-derives derived_overhangs to 0.3.
    op_half = dict(op='set', building='B1', id=side_id, field='overhang', value=0.5)
    after_half, pair_half = _pair(wrap_model, op_half)
    half_roofs = {r['id']: r for r in after_half['buildings'][0]['roofs']}
    assert half_roofs[front_id]['overhang'] == 0.5 and half_roofs[side_id]['overhang'] == 0.5, half_roofs
    assert abs(half_roofs[front_id]['derived_overhangs']['1'] - 0.3) < 1e-6, half_roofs[front_id]
    assert abs(half_roofs[side_id]['derived_overhangs']['1'] - 0.3) < 1e-6, half_roofs[side_id]

    # 1 -> 0: Python changes BOTH legs' overhang to 0 and clears derived_overhangs/overhang_ft.
    op_zero = dict(op='set', building='B1', id=side_id, field='overhang', value=0)
    after_zero, pair_zero = _pair(wrap_model, op_zero)
    zero_roofs = {r['id']: r for r in after_zero['buildings'][0]['roofs']}
    assert zero_roofs[front_id]['overhang'] == 0 and zero_roofs[side_id]['overhang'] == 0, zero_roofs
    assert 'derived_overhangs' not in zero_roofs[front_id] and 'derived_overhangs' not in zero_roofs[side_id], zero_roofs
    assert all('overhang_ft' not in e for r in zero_roofs.values() for e in r['edges']), zero_roofs

    # Grouped pitch edit: Python changes only the edited leg, leaving sibling untouched.
    op_pitch = dict(op='set', building='B1', id=front_id, field='pitch', value=5)
    after_pitch, pair_pitch = _pair(wrap_model, op_pitch)
    pitch_roofs = {r['id']: r for r in after_pitch['buildings'][0]['roofs']}
    assert pitch_roofs[front_id]['pitch'] == 5
    assert pitch_roofs[side_id] == before_roofs[side_id]

    # Ungrouped roof overhang edits: 1 -> 1.5 and 1 -> 0.
    ungrouped_model, ungrouped_id = _ungrouped_model()
    _, pair_ug_pos = _pair(ungrouped_model, dict(op='set', building='B1', id=ungrouped_id, field='overhang', value=1.5))
    _, pair_ug_zero = _pair(ungrouped_model, dict(op='set', building='B1', id=ungrouped_id, field='overhang', value=0))

    # Single-record roof_group porch roof overhang edit: 1 -> 1.5.
    single_model, single_id = _single_group_porch_model()
    _, pair_single = _pair(single_model, dict(op='set', building='B1', id=single_id, field='overhang', value=1.5))

    code, out = run_node(NODE_DRIVER, {
        'root': ROOT.as_posix(),
        'wrapOverhangs': [
            {'label': 'wrap overhang 1->0.5', **pair_half},
            {'label': 'wrap overhang 1->0', **pair_zero},
        ],
        'wrapPitch': pair_pitch,
        'ungroupedOverhangs': [
            {'label': 'ungrouped overhang 1->1.5', **pair_ug_pos},
            {'label': 'ungrouped overhang 1->0', **pair_ug_zero},
        ],
        'singleGroupOverhang': pair_single,
    }, timeout=120)
    print(out)
    sys.exit(code)
