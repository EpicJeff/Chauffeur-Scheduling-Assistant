"""Real op route/store/bridge answers retain unrelated buildings through settle."""
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='twin_answer_reuse_')
os.environ.pop('HA_BASE_URL', None)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from test_twin_house_save_stable import MemoryHouse, TestClient, main
from services import twin_model_bridge as bridge, twin_model_ops, twin_plan, twin_store
from test_twin_view_settle_js import PREFIX
from twin_editor_dom import run_node
from twin_test_pool import PRIORITY

DRIVER = PRIORITY + PREFIX + r"""
globalThis.__THREE_MESH=T.Mesh;globalThis.__THREE_BOX=T.BoxGeometry;globalThis.__THREE_STD=T.MeshStandardMaterial;
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
for(const {before,operation,answer} of input.answers){
 await test(operation.op+'_real_answer_rebuilds_only_pool_house',async()=>{
  location.search='?test=1';
  const shell=new Element();shell.className='editor-shell';const host=new Element();shell.append(host);
  const v=await mountTwin(host,{plan:before,kit:input.kit,tier:'low',bake:false});
  try{
   await v.setEditableLevel('pool-house:L1');
   const other=v.groups.levels['main-house:L1'];
   const local=applyLocal(before,operation).plan;
   v.rebuildLevel('pool-house','L1',local,null,{keep:true});
   const timing=beginEdit({op:operation.op}),start=performance.now();
   const result=await v.settle(answer,{op:null,timing,buildingId:'pool-house',levelId:'L1'});
   assert.equal(result.path,'rebuild');
   assert.deepEqual(timing.buildings_rebuilt,['pool-house']);
   assert.deepEqual(timing.buildings_reused,['main-house']);
   assert.equal(v.groups.levels['main-house:L1'],other,'retains the exact meshes');
   assert.equal(generations,1,'only the touched building is generated');
   console.log('ANSWER_SCOPE '+JSON.stringify({op:operation.op,path:result.path,rebuilt:timing.buildings_rebuilt,
    reused:timing.buildings_reused,ms:performance.now()-start}));
  }finally{v.dispose();}
 });
}
await test('refresh_without_settle_builds_once_from_the_supplied_answer',async()=>{
 location.search='?test=1';
 const {before,operation}=input.answers[0],local=applyLocal(before,operation).plan;
 const shell=new Element();shell.className='editor-shell';const host=new Element();shell.append(host);
 const v=await mountTwin(host,{plan:before,kit:input.kit,tier:'low',bake:false});
 try{
  await v.setEditableLevel('pool-house:L1');
  v.rebuildLevel('pool-house','L1',local,null,{keep:true});
  const answered=structuredClone(local),timing=beginEdit({op:operation.op});
  const rebuild=v.rebuild.bind(v);
  v.rebuild=(p,options)=>rebuild(p,{...options,timing});
  globalThis.generations=0;
  await v.refreshBuildings(['pool-house'],answered);
  assert.equal(v.plan,answered,'the closure advances to the answered plan');
  assert.deepEqual(timing.buildings_rebuilt,['pool-house']);
  assert.deepEqual(timing.buildings_reused,['main-house']);
  assert.equal(generations,1);
 }finally{v.dispose();}
});
finish();
"""


def server_answers():
    fixture = json.loads((ROOT / 'tests/fixtures/twin_model/household-2026-11-09.json').read_text(encoding='utf-8'))
    model, _ = bridge.assemble(twin_plan.normalize(fixture)[0])
    before = bridge.flatten(model)
    building = next(b for b in before['buildings'] if b['id'] == 'pool-house')
    opening = next(o for o in building['openings'] if o.get('kind') == 'window' and o.get('wall'))
    operations = [dict(op='move_hosted', building=building['id'], id=opening['id'], at=opening['at'] + .25),
                  dict(op='move_wall', building=building['id'], wall=opening['wall'], by=.25)]
    answers = []
    raw_other = next(b for b in model['buildings'] if b['id'] == 'main-house')
    flat_other = next(b for b in before['buildings'] if b['id'] == 'main-house')
    for operation in operations:
        # The standalone bridge path also observes the preservation contract.
        result, _ = twin_model_ops.apply(model, operation)
        assert json.dumps(next(b for b in result['buildings'] if b['id'] == 'main-house')) == json.dumps(raw_other)
        with MemoryHouse(copy.deepcopy(model), persist=True), patch.object(main, 'require_parent_token', return_value={'id': 'test-parent'}):
            response = TestClient(main.app).post('/api/house/editor/op', json={'op': operation})
            assert response.status_code == 200, response.status_code
            answer = response.json()['plan']
            assert not twin_store.current_is_normalized(), 'scoped edit must not certify the other buildings'
            assert json.dumps(next(b for b in twin_store.current_model()['buildings'] if b['id'] == 'main-house')) == json.dumps(raw_other)
            assert json.dumps(next(b for b in answer['buildings'] if b['id'] == 'main-house')) == json.dumps(flat_other)
            # A second request and a disk-cache miss must preserve the same bytes.
            twin_store._invalidate_reads()
            again = TestClient(main.app).post('/api/house/editor/op', json={'op': operation})
            assert again.status_code == 200
            assert json.dumps(next(b for b in again.json()['plan']['buildings'] if b['id'] == 'main-house')) == json.dumps(flat_other)
        answers.append(dict(before=before, operation=operation, answer=answer))
    # Batch scope is the union, never just the last member's building.
    batch = dict(op='batch', ops=operations)
    result, _ = twin_model_ops.apply(model, batch)
    assert json.dumps(next(b for b in result['buildings'] if b['id'] == 'main-house')) == json.dumps(raw_other)
    assert twin_model_ops.normalization_buildings({'op':'batch','ops':[operations[0], {**operations[1], 'building':'main-house'}]}) == {'pool-house','main-house'}
    assert twin_model_ops.normalization_buildings({'op':'batch','ops':[operations[0], {'op':'set_material'}]}) is None
    return answers


if __name__ == '__main__':
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    # Count generations only during correction, after mounting/preview.
    driver = DRIVER.replace("const timing=beginEdit", "globalThis.generations=0;const timing=beginEdit")
    code, out = run_node(driver, {'root': ROOT.as_posix(), 'answers': server_answers(), 'kit': kit}, timeout=120)
    print(out)
    sys.exit(code or 0)
