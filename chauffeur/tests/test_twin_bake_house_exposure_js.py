"""Check neutral-house exposure reuse through the actual atlas and lamp inputs."""
import sys
from copy import deepcopy
from pathlib import Path

from test_twin_bake_tier_key_js import fixture
from test_twin_tree_once_js import PREFIX
from twin_editor_dom import run_node


DRIVER = PREFIX + r"""
registerHooks({load(url, ctx, next) {
  const loaded = next(url, ctx);
  if (!url.endsWith('/sky/sky_cover.js')) return loaded;
  return {...loaded,source:String(loaded.source)
    .replace('  Object.assign(record,{key,staticKey,', `
      const staticOpen=cover.staticOpen;
      cover.staticOpen=(...args)=>{globalThis.rainQueries++;return staticOpen(...args);};
      Object.assign(record,{key,staticKey,`)
    .replace('  const coverState=coverStates.get(cover);', `
      if (globalThis.coldNeutralExposure && typeof sampleSource !== 'undefined') sampleSource=null;
      const coverState=coverStates.get(cover);`)
    .replace('      if (sampleMatch) {','      if (sampleMatch) { globalThis.rainHits++;')
    .replace('          if(receiver.userData.snapRanges)o.userData.snapRanges=receiver.userData.snapRanges;',`
      globalThis.clippedMeshes++;
      if(receiver.userData.snapRanges)o.userData.snapRanges=receiver.userData.snapRanges;`)};
}});
const {buildTwin}=await import(file('static/twin/twin_generator.js'));
const {bakeSource,releaseBakeSource}=await import(file('static/twin/bake/source.js'));
const {buildAtlas}=await import(file('static/twin/bake/atlas.js'));
const {atlasJob,encodeAtlas,packAtlas,covered}=await import(file('static/twin/bake/atlas_transport.js'));
const {bakeLayout}=await import(file('static/twin/bake/baker.js'));
const {disposeObject}=await import(file('static/twin/twin_library.js'));
const kit={materials:{siding:{color:'#c0c0c0'}, accent:{color:'#263734'},
  profiled:{asset:'board_and_batten',color:'#3c4a42'}},manifest:{}};
const layout={room:{density:2,page:256,gutter:2}};
const lights=input.plan.buildings.map(b=>({device:b.id,building:b.id,level:'L1',room:'r',
  at:[4,6,7],range:25}));

async function visit(plan,tier,mode,cold) {
  globalThis.rainQueries=0;
  globalThis.rainHits=0;
  globalThis.clippedMeshes=0;
  globalThis.coldNeutralExposure=cold;
  const drawn=buildTwin(plan,kit,tier,mode);
  await drawn.ready;
  drawn.adoptBuildings();
  try {
    globalThis.rainQueries=0;
    globalThis.clippedMeshes=0;
    const job=atlasJob(drawn.root,plan,layout);
    await Promise.resolve(); // let the neutral provider's ready pass run
    const queries=globalThis.rainQueries, hits=globalThis.rainHits, clipped=globalThis.clippedMeshes;
    const atlas=buildAtlas(drawn.root,plan,layout);
    const packed=packAtlas(atlas,covered(bakeSource(drawn.root)));
    const lamps=bakeLayout(atlas,layout,lights).entries;
    assert.equal(Object.keys(lamps).length,lights.length,'one working lamp per building');
    assert.ok(job.meshes.some(m=>m.geometry.attributes.weatherOpen),'weatherOpen is sent to worker');
    return {queries,hits,clipped,cacheKey:job.cacheKey,uvKey:job.uvKey,atlasKey:atlas.key,lamps,
      worker:await encodeAtlas(job,{compress:false}),result:await encodeAtlas(packed,{compress:false})};
  } finally {releaseBakeSource(drawn.root);disposeObject(drawn.root);}
}

for (const mode of [{viewing:true},{editableLevel:'b:L1'}]) {
  for (const finish of ['default','chosen','profiled']) {
    const plan=structuredClone(input.plan);
    if (finish==='chosen') plan.buildings[0].materials={siding:{id:'accent'}};
    if (finish==='profiled') plan.buildings[0].materials={siding:{id:'profiled'}};
    for (const tier of (mode.viewing ? ['low','medium','high','max'] : ['high'])) {
      await test(`${mode.viewing?'viewer':'editor'} ${finish} ${tier}`,async()=>{
        const before=await visit(plan,tier,mode,true), after=await visit(plan,tier,mode,false);
        const {queries,hits,...rest}=after;
        const {queries:baseline,hits:unused,...reference}=before;
        for (const key of ['worker','result']) {
          assert.equal(Buffer.compare(rest[key],reference[key]),0,key+' bytes');
          delete rest[key]; delete reference[key];
        }
        assert.deepEqual(rest,reference,'atlas and UV keys and all lamp entries');
        console.log(`    staticOpen ${baseline} -> ${queries}, ${hits} geometry sample hits, ${rest.clipped} clipped meshes`);
        if (baseline) {
          assert.ok(rest.clipped>0,'the neutral build exercises cover-edge clipping');
          assert.ok(hits>0,'neutral meshes reuse drawn samples');
          assert.ok(queries<baseline,'fewer cover queries');
        } else {
          assert.ok(mode.viewing && finish==='default' && ['high','max'].includes(tier),'only the clone skips sampling');
        }
      });
    }
  }
}
finish();
"""


def main():
    plan = fixture(tier_details=True)
    main = plan['buildings'][0]
    main['roof']['sections'][0].update(kind='gable', ridge='x')
    main['roof']['sections'].append(dict(id='porch-roof', kind='shed', level='L1',
        rect=[1, -5, 11, 0], low_side='y0', plate=7, pitch=3, overhang=1))
    main['porches'] = [dict(id='porch', level='L1', floor=0.5,
        polygon=[[0, -7], [12, -7], [12, 0], [0, 0]],
        columns=[dict(at=[1.33, -4.67], size=.67), dict(at=[10.67, -4.67], size=.67)])]
    plan['site']['terraces'].append(dict(id='porch-pad', height=.25, blend=1,
        polygon=[[-2, -8], [13, -8], [13, -3], [-2, -3]]))
    for ident, at, rotation in [('side', [18, 2], 22), ('rear', [4, 23], 90)]:
        other = deepcopy(main)
        other.update(id=ident, position=at, rotation=rotation)
        plan['buildings'].append(other)
    code, output = run_node(DRIVER, {'root': Path(__file__).resolve().parents[1].as_posix(), 'plan': plan},
                            timeout=240, below_normal=True)
    print(output, end='')
    return code


if __name__ == '__main__':
    sys.exit(main())
