"""Real op route/store/bridge answers retain unrelated buildings through settle."""
import copy
import gc
import json
import os
from pathlib import Path
import shutil
import sys
from unittest.mock import patch

os.environ.pop('HA_BASE_URL', None)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from test_twin_house_save_stable import MemoryHouse, TestClient, main
DATA_DIR = Path(os.environ['CHAUFFEUR_DATA_DIR'])
from services import twin_edit, twin_model, twin_model_bridge as bridge, twin_model_ops, twin_plan, twin_store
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

POOLED_DRIVER = PRIORITY + PREFIX + r"""
globalThis.__THREE_MESH=T.Mesh;globalThis.__THREE_BOX=T.BoxGeometry;globalThis.__THREE_STD=T.MeshStandardMaterial;
location.search='?test=1';
const shell=new Element();shell.className='editor-shell';const host=new Element();shell.append(host);
const v=await mountTwin(host,{plan:input.answers[0].before,kit:input.kit,tier:'low',bake:false});
const rebuild=v.rebuild.bind(v);let activeTiming;
v.rebuild=(p,options)=>rebuild(p,{...options,timing:activeTiming});
try{
 await v.setEditableLevel('pool-house:L1');
 const other=v.groups.levels['main-house:L1'];
 for(const {name,answer} of input.answers){
  await test(name+'_route_answer_retains_main_house',async()=>{
   globalThis.generations=0;
   const timing=activeTiming=beginEdit({op:name});
   const result=await v.settle(answer,{op:null,timing,buildingId:'pool-house',levelId:'L1'});
   if(result.path!=='rebuild'){
    // Successive pooled answers can be equal or deform in place. Exercise the
    // same safety refresh the editor schedules for an unproven correction.
    assert.equal(generations,0);
    assert.equal(v.groups.levels['main-house:L1'],other);
    await v.refreshBuildings(['pool-house'],answer);
   }
   assert.deepEqual(timing.buildings_rebuilt,['pool-house']);
   assert.deepEqual(timing.buildings_reused,['main-house']);
   assert.equal(v.groups.levels['main-house:L1'],other);
   assert.equal(generations,1,'only pool-house is generated');
  });
 }
}finally{v.dispose();}
finish();
"""


def scoped_answers(raw):
    from twin_scoped_ops_cases import cases
    model, operations = cases(raw)
    covered = {op['op'] for op in operations}
    assert twin_model_ops._BUILDING_LOCAL_OPS <= covered, twin_model_ops._BUILDING_LOCAL_OPS - covered
    before = bridge.flatten(model)
    raw_other = json.dumps(next(b for b in model['buildings'] if b['id'] == 'main-house'))
    flat_other = json.dumps(next(b for b in before['buildings'] if b['id'] == 'main-house'))
    answers = []
    for operation in operations:
        name = operation['op'] + ('_legacy' if 'piece' in operation else '') + (
            '_' + operation.get('id', operation.get('piece')).split(':')[-1] if operation['op'] == 'delete' else '')
        assert twin_model_ops.normalization_buildings(operation, model) == {'pool-house'}, name
        result, _ = twin_edit.apply_model(model, operation)
        assert json.dumps(next(b for b in result['buildings'] if b['id'] == 'main-house')) == raw_other, name
        with MemoryHouse(model), patch.object(main, 'require_parent_token', return_value={'id': 'test-parent'}):
            response = TestClient(main.app).post('/api/house/editor/op', json={'op': operation})
            assert response.status_code == 200, (name, response.text)
            answer = response.json()['plan']
            assert not twin_store.current_is_normalized(), name
            assert json.dumps(next(b for b in twin_store.current_model()['buildings'] if b['id'] == 'main-house')) == raw_other, name
            assert json.dumps(next(b for b in answer['buildings'] if b['id'] == 'main-house')) == flat_other, name
        answers.append(dict(name=name, before=before, answer=answer))
        print('SCOPED_ROUTE', name, flush=True)
    # Broad operations and ambiguous legacy deletes must never inherit a scope.
    for operation in [dict(op='place_device'), dict(op='unplace_device'), dict(op='set_ha_display'),
                      dict(op='set', field='ha_area'), dict(op='add_anchor', device='test-device'),
                      dict(op='add_equipment', device='test-device'), dict(op='set_material', target={'site': True}),
                      dict(op='set_object', list='furniture'), dict(op='delete', piece='pool-house'),
                      dict(op='move_to'), dict(op='delete_building'), dict(op='registration'),
                      dict(op='update_light_fixture'), dict(op='set_solar_source'), dict(op='update_pad')]:
        assert twin_model_ops.normalization_buildings({**operation, 'building': 'pool-house'}, model) is None, operation['op']
    bound = copy.deepcopy(model)
    next(b for b in bound['buildings'] if b['id'] == 'pool-house')['anchors'][-1]['device'] = 'test-device'
    assert twin_model_ops.normalization_buildings(dict(op='delete', building='pool-house', id='scope:anchor'), bound) is None
    # Retaining a record also retains its top-level metadata, before _list's
    # provenance cleanup. It must not require a second deep copy to do that.
    unusual = copy.deepcopy(raw)
    other = next(b for b in unusual['buildings'] if b['id'] == 'main-house')
    other.update(state='reader-cached', confidence=2, src={'person': True, 'reader_note': 'retain'})
    original = json.dumps(other)
    result = twin_model.normalize(unusual, building_ids={'pool-house'})[0]
    assert json.dumps(next(b for b in result['buildings'] if b['id'] == 'main-house')) == original
    assert json.dumps(other) == original, 'normalize never mutates its input'
    return answers


def normalized_certificates(raw):
    model = twin_model.normalize(raw)[0]
    building = next(b for b in model['buildings'] if b['id'] == 'pool-house')
    opening = next(o for o in building['openings'] if o.get('wall') and o.get('kind') == 'window')
    move = dict(op='move_hosted', building='pool-house', id=opening['id'], at=opening['at'] + .25)
    with MemoryHouse(model), patch.object(main, 'require_parent_token', return_value={'id': 'test-parent'}):
        # A full publication supplies the real certificate, just as a preceding edit does.
        twin_store.update_model(lambda current: current)
        client = TestClient(main.app)
        for operation in (move, dict(op='delete', building='pool-house', id=opening['id'])):
            response = client.post('/api/house/editor/op', json={'op': operation})
            assert response.status_code == 200, response.text
            assert twin_store.current_is_normalized(), operation['op']
        # Tombstone writes have happened. The next edit still skips the pre-edit
        # normalization; only update_model's publication pass is needed.
        with patch.object(twin_model, 'normalize', wraps=twin_model.normalize) as normalize:
            response = client.post('/api/house/editor/op', json={'op': dict(
                op='set', building='pool-house', id=building['rooms'][0]['id'], field='name', value='Edited room')})
            assert response.status_code == 200, response.text
            assert normalize.call_count == 1, normalize.call_count
            assert twin_store.current_is_normalized()
    from test_twin_model_ops_more import _two_rooms
    from services import twin_register
    building = _two_rooms()
    for name in ('walls', 'rooms', 'levels'):
        for piece in building[name]:
            piece['src'] = dict(sheet='test-sheet', page=1, step='draft')
    model = twin_model.normalize(dict(units='ft', buildings=[building], site={}))[0]
    state = dict(sources=[dict(id='test-sheet', pages=1)], registrations=[dict(
        source='test-sheet', page=1, level='L1', reg=twin_register.make(1))])
    with MemoryHouse(model, state=state), patch.object(main, 'require_parent_token', return_value={'id': 'test-parent'}):
        twin_store.update_model(lambda current: current)
        client = TestClient(main.app)
        response = client.post('/api/house/editor/op', json={'op': dict(
            op='registration', source='test-sheet', page=1, level='L1',
            reg=twin_register.make(1, offset=(1, 0)))})
        assert response.status_code == 200, response.text
        assert twin_store.current_is_normalized(), 'registration metadata must retain the publication certificate'
        with patch.object(twin_model, 'normalize', wraps=twin_model.normalize) as normalize:
            response = client.post('/api/house/editor/op', json={'op': dict(
                op='move_wall', building='B1', wall='e', by=-.25)})
            assert response.status_code == 200, response.text
            assert normalize.call_count == 1, normalize.call_count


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
    try:
        kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
        kit['manifest'] = {}
        driver = DRIVER.replace("const timing=beginEdit", "globalThis.generations=0;const timing=beginEdit")
        code, out = run_node(driver, {'root': ROOT.as_posix(), 'answers': server_answers(), 'kit': kit}, timeout=120)
        print(out)
        raw = bridge.assemble(twin_plan.normalize(json.loads((ROOT / 'tests/fixtures/twin_model/household-2026-11-09.json').read_text(encoding='utf-8')))[0])[0]
        normalized_certificates(raw)
        answers = scoped_answers(raw)
        pooled_code, out = run_node(POOLED_DRIVER, {'root': ROOT.as_posix(), 'answers': answers, 'kit': kit}, timeout=240)
        print(out)
        sys.exit(code or pooled_code or 0)
    finally:
        from services import storage
        storage.db.close()
        gc.collect()  # Collect closed TestClient worker-thread SQLite handles on Windows.
        shutil.rmtree(DATA_DIR)
