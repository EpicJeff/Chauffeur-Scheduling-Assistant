"""Live wall operations: real scratch-store answers, kept preview and cold parity."""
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
from services import twin_model_bridge as bridge, twin_plan, twin_store
from tools.demo_seed import synthetic_plan
from test_twin_structure_patch_js import DRIVER as STRUCTURE
from twin_editor_dom import run_node

DATA_DIR = Path(os.environ['CHAUFFEUR_DATA_DIR'])


def answers():
    rows = []
    fixture = json.loads((ROOT / 'tests/fixtures/twin_model/household-2026-11-09.json').read_text(encoding='utf-8'))
    for house, seed, bid in [('fixture', fixture, 'pool-house'),
                             ('demo', twin_plan.normalize(synthetic_plan())[0], 'synth-house')]:
        # Same fresh push_round path as the live script, without auth or Chromium.
        with MemoryHouse({'units': 'ft', 'buildings': [], 'site': {}}):
            twin_store.push_round(seed, kind='build')
            model, before = twin_store.current_model(), twin_store.current()
        b = next(b for b in before['buildings'] if b['id'] == bid)
        wall = next(w for w in b['walls'] if w.get('exterior') and w['level'] == 'L1'
                    and (house == 'demo' or w['from'][1] == w['to'][1] == 0
                         and min(w['from'][0], w['to'][0]) < 15.5 < max(w['from'][0], w['to'][0])))
        opening = next(o for o in b['openings'] if o.get('kind') == 'window' and o.get('wall'))
        porch = next(p for p in b['porches'] if p.get('columns'))
        post = porch['columns'][0]
        joint = next(j for j in b['joints'] if j['id'] == wall['joints'][0])
        room = next(r for r in b['rooms'] if r['level'] == 'L1' and r.get('kind') != 'porch' and joint['id'] in r.get('joints', []))
        operations = [dict(op='move_wall', wall=wall['id'], by=1),
                      dict(op='move_hosted', id=opening['id'], at=opening['at'] + .25),
                      dict(op='update_porch_post', porch=porch['id'],
                           post=post.get('id', 'post:' + porch['id'] + ':0'), at=[post['at'][0]+1, post['at'][1]]),
                      dict(op='move_room', room=room['id'], by=[.25, 0]),
                      dict(op='move_joint', joint=joint['id'], to=[joint['at'][0], joint['at'][1]+.25])]
        for operation in operations:
            operation['building'] = bid
            with MemoryHouse(copy.deepcopy(model)), patch.object(main, 'require_parent_token', return_value={'id': 'test-parent'}):
                response = TestClient(main.app).post('/api/house/editor/op', json={'op': operation})
                assert response.status_code == 200, (house, operation['op'], response.text)
                answer = response.json()['plan']
            if house == 'fixture':
                other_floors = lambda p: [r for b in p['buildings'] if b['id'] == bid
                                          for r in b['rooms'] if r['level'] != 'L1']
                assert other_floors(before) == other_floors(answer), (house, operation['op'], 'untouched room caches changed')
            rows.append(dict(house=house, before=before, operation=operation, answer=answer))
    return rows


DRIVER = STRUCTURE.split('function stairFixture(', 1)[0] + r"""
globalThis.__THREE_MESH=T.Mesh;globalThis.__THREE_BOX=T.BoxGeometry;globalThis.__THREE_STD=T.MeshStandardMaterial;
Object.assign(kit,input.houseKit);
const {planRenderKey}=await import(file('static/twin/scene_parity.js'));
function diffPaths(a,b,path=''){
 if(JSON.stringify(a)===JSON.stringify(b))return [];
 if(a&&b&&typeof a==='object'&&typeof b==='object')return [...new Set([...Object.keys(a),...Object.keys(b)])].flatMap(k=>diffPaths(a[k],b[k],path+'/'+k));
 return [path];
}
for(const {house,before,operation,answer} of input.answers)await test(house+'_'+operation.op+'_server_answer',async()=>{
 const bid=operation.building,local=applyLocal(before,operation);assert.ok(local,'optimistic operation');
 if(house==='fixture'&&operation.op==='move_wall')assert.equal(planRenderKey(local.plan),planRenderKey(answer),'plain fixture wall release equals the authoritative render contract');
 const b=before.buildings.find(b=>b.id===bid),a=answer.buildings.find(b=>b.id===bid);
 const scope=structurePatch(b,a);
 console.log('SERVER_ANSWER_DIFF '+JSON.stringify({house,op:operation.op,paths:diffPaths(local.plan,answer),fallback:scope?.fallback??null}));
 const v=await mount(before);await v.setEditableLevel(bid+':L1');
 const identities=new Map(before.buildings.map(b=>[b.id,v.groups.levels[b.id+':L1']]));
 try{
  v.rebuildLevel(bid,'L1',local.plan,local.touched,operation.op==='update_porch_post'?{postPreview:true}:{keep:true});
  assert.equal(v.plan,local.plan,'settle starts with the actual optimistic plan');
  globalThis.parityPlans=[];globalThis.structuralPatchCalls=[];
  const result=await v.settle(answer,{op:null,buildingId:bid,levelId:'L1'});await idle(v);
  console.log('SERVER_ANSWER_SETTLE '+JSON.stringify({house,op:operation.op,path:result.path,patches:structuralPatchCalls.length,rebuilds:parityPlans.length}));
  if(operation.op==='move_wall'){
   assert.notDeepEqual(b.roofs,a.roofs,'real answer carries wall-attached roofs');
   assert.deepEqual(before.site,answer.site,'building edit leaves the site alone');
   assert.equal(result.path,'patch','wall server answer must patch');
   assert.equal(parityPlans.length,0,'no full building generation');
   assert.equal(structuralPatchCalls.length,1,'one cold structural patch');
   assert.equal(v.hasPendingPreview(),false,'all preview debt paid');
  }
  for(const [id,identity] of identities)if(id!==bid || result.path!=='rebuild')assert.equal(v.groups.levels[id+':L1'],identity,'retain level '+id);
  if(operation.op==='move_wall'){
   const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
  }
 }finally{v.dispose();delete globalThis.parityPlans;delete globalThis.structuralPatchCalls;}
});
if(input.answers[0].house==='fixture'&&input.answers[0].operation.op==='move_wall'){
await test('released_answer_uses_only_local_to_answer_owners',async()=>{
 const p=corpusFixture(),b=p.buildings[0];
 b.rooms.push({id:'distant',level:'L1',walls:['remote-boundary'],polygon:square(50,50,4),state:'settled'});
 const local=applyLocal(p,{op:'move_wall',building:'a',wall:'w1',by:1}).plan;
 const answer=structuredClone(local);answer.buildings[0].rooms.find(r=>r.id==='distant').floor_offset_ft=.5;
 const delta=structurePatch(local.buildings[0],answer.buildings[0]);
 assert.equal(delta.fallback,null);assert.ok(!delta.walls.has('w1'));
 const v=await mount(p);
 try{
  await v.settle(local);await idle(v);globalThis.structuralPatchCalls=[];
  assert.equal((await v.settle(answer)).path,'patch');await idle(v);
  assert.equal(structuralPatchCalls.length,1);
  assert.deepEqual([...structuralPatchCalls[0].owners].sort(),[...delta.owners].sort(),'never repeat the gesture-start closure');
  const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
  const fallback=structuredClone(answer);fallback.buildings[0].walls[1].height=7;
  fallback.buildings[0].stairs=[{id:'stairs',level:'L1',from:[2,4],to:[8,4],width:2,rise_to:9,risers:12,state:'settled'}];
  assert.equal(structurePatch(answer.buildings[0],fallback.buildings[0]).fallback,'level or stair changes');
  assert.equal((await v.settle(fallback)).path,'rebuild','delta fallback still regenerates');await idle(v);
  assert.equal((await v.verifyParity()).ok,true);
 }finally{v.dispose();delete globalThis.structuralPatchCalls;}
});
}
finish();
"""
DRIVER = DRIVER.replace("return url.startsWith('file:')", r"""
  if(url.endsWith('/twin_view.js')){
    const loaded=next(url,{...ctx,format:'module'});
    let source=String(loaded.source);
    source=source.replace('if (structural.fallback) rebuild = true;',
      `if (structural.fallback) { console.log('SETTLE_REBUILD_REASON '+JSON.stringify({building:after.id,reason:structural.fallback})); rebuild = true; }`);
    source=source.replace('if (!same(fixed(before), fixed(after))) rebuild = true;',
      `if (!same(fixed(before), fixed(after))) { console.log('SETTLE_REBUILD_REASON '+JSON.stringify({building:after.id,reason:'fixed building records',fields:[...new Set([...Object.keys(fixed(before)),...Object.keys(fixed(after))])].filter(k=>!same(fixed(before)[k],fixed(after)[k]))})); rebuild = true; }`);
    source=source.replace('if (!same(gableOpenings(before), gableOpenings(after))) rebuild = true;',
      `if (!same(gableOpenings(before), gableOpenings(after))) { console.log('SETTLE_REBUILD_REASON '+JSON.stringify({building:after.id,reason:'gable opening changes'})); rebuild = true; }`);
    source=source.replace('if (openingWalls.size && openingPatchHasGhost(before, after, openingWalls)) rebuild = true;',
      `if (openingWalls.size && openingPatchHasGhost(before, after, openingWalls)) { console.log('SETTLE_REBUILD_REASON '+JSON.stringify({building:after.id,reason:'ghost opening geometry'})); rebuild = true; }`);
    source=source.replace('if(regenerate) {\n            rebuild=true;',
      `if(regenerate) { console.log('SETTLE_REBUILD_REASON '+JSON.stringify({building:after.id,reason:'post geometry or drainage'})); rebuild=true;`);
    return {...loaded,format:'module',source};
  }
  return url.startsWith('file:')""")


if __name__ == '__main__':
    try:
        kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
        kit['manifest'] = {}
        codes = []
        rows = answers()
        for row in rows:
            code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'answers': [row],
                                          'houseKit': kit}, timeout=300)
            print(output, flush=True)
            assert code is not None, 'Node is required for server-answer regression'
            codes.append(code)
        # Real editor entry point: a provenance-only answer never calls settle
        # or swaps a geometry object after the release has been drawn.
        from test_twin_release_patch_js import DRIVER as RELEASE
        from test_twin_edit_queue_editor_js import STUBS, template_ids
        row = next(r for r in rows if r['house'] == 'demo' and r['operation']['op'] == 'move_wall')
        code, output = run_node(RELEASE, {'root': ROOT.as_posix(), 'row': row, 'houseKit': kit,
            'ids': template_ids(), 'stubs': STUBS, 'equalAnswer': True}, timeout=300)
        print(output, flush=True)
        codes.append(code)
        sys.exit(int(any(codes)))
    finally:
        from services import storage
        storage.db.close()
        gc.collect()
        shutil.rmtree(DATA_DIR)
