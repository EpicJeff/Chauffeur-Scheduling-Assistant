"""Light house files (static/twin/neighbourhood/light.js) under Node.

Run from chauffeur/: python tests/test_twin_neighbourhood_light_js.py
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_twin_neighbourhood_types_js import LOADER
from twin_editor_dom import run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = LOADER.split('const {houseTypes', 1)[0] + r"""
const L=await import(file('static/twin/neighbourhood/light.js'));
const {createTypeBatches}=await import(file('static/twin/neighbourhood/batch.js'));
const THREE=await import('three');
let failed=0;
const test=async(name,fn)=>{try{await fn();console.log('ok '+name);}catch(e){failed++;console.log('FAIL '+name+' '+e.stack);}};
const near=(a,b,by)=>{assert.equal(a.length,b.length);a.forEach((v,i)=>assert.ok(Math.abs(v-b[i])<=by,`${i}: ${v} against ${b[i]}`));};
const M=.3048;
// A wall 20 ft wide on the street face and one 4 ft window unit on it.
const quad=(x0,y0,x1,y1,z)=>[x0*M,y0*M,z, x1*M,y0*M,z, x1*M,y1*M,z, x0*M,y1*M,z];
const mesh=(slot,position,ranges=[])=>({slot,position,normal:[0,0,1,0,0,1,0,0,1,0,0,1],uv:[-10,0,10,0,10,9,-10,9],index:[0,1,2,0,2,3],ranges});
const house=()=>({id:'demo_a',hash:'abc',meshes:[
  mesh({slot:'cladding',id:'lap_siding_cedar',role:'siding'},quad(-10,0,10,9,3)),
  mesh({slot:'cladding',id:'lap_siding_cedar',role:'siding',accent:'#112233'},quad(-10,9,10,18,3)),
  mesh({slot:'glass',id:'glass',role:'glass'},quad(-2,3,2,7,3.045),[{openingId:'front-o1',start:0,count:6}])]});
const template={id:'demo_a',elastic:{x:[[-9,-4],[4,9]],y:[[-9,9]]}};
const type=delta=>({id:'type:h1',key:'k',spec:{template:'demo_a',delta},template});

await test('round trip keeps shape, slots and window ids',()=>{
  const source=house(),back=L.decodeLight(L.encodeLight(source));
  assert.equal(back.id,'demo_a');assert.equal(back.hash,'abc');assert.equal(back.meshes.length,3);
  back.meshes.forEach((m,i)=>{const s=source.meshes[i];assert.deepEqual(m.slot,s.slot);assert.deepEqual([...m.index],s.index);assert.deepEqual(m.ranges,s.ranges);
    near([...m.position],s.position,.0011);near([...m.normal],s.normal,.01);near([...m.uv],s.uv,.001);});
});
await test('a view into a larger buffer decodes',()=>{
  const bytes=L.encodeLight(house()),wide=new Uint8Array(bytes.length+7);wide.set(bytes,3);
  assert.equal(L.decodeLight(wide.subarray(3,3+bytes.length)).meshes.length,3);
});
await test('damaged and impossible files are refused',()=>{
  const bytes=L.encodeLight(house());
  assert.throws(()=>L.decodeLight(bytes.subarray(0,bytes.length-4)),/Truncated/);
  assert.throws(()=>L.decodeLight(new TextEncoder().encode('<!doctype html>')),/Not a light house/);
  const bad=edit=>{const h=house();edit(h);return ()=>L.encodeLight(h);};
  assert.throws(bad(h=>h.meshes[0].position[0]=NaN),/non-finite/);
  assert.throws(bad(h=>h.meshes[0].position[0]=70),/range/);
  assert.throws(bad(h=>h.meshes[0].index[0]=4),/index/);
  assert.throws(bad(h=>h.meshes[1].slot={...h.meshes[0].slot}),/duplicate/);
  assert.throws(bad(h=>h.hash=''),/plan hash/);
});
await test('a light house stretches as its plan does',()=>{
  const data=L.decodeLight(L.encodeLight(house())),baked=L.lightBake(type([4,0]),data),g=Object.values(baked.source);
  assert.deepEqual(Object.keys(baked.source),Object.keys(baked.slots));assert.equal(g.length,3);
  g[0].computeBoundingBox();near([g[0].boundingBox.min.x/M,g[0].boundingBox.max.x/M],[-12,12],.01);
  g[2].computeBoundingBox();near([g[2].boundingBox.min.x/M,g[2].boundingBox.max.x/M],[-2,2],.01);
  assert.ok(Math.abs(g[0].boundingBox.max.z-3)<.002,'the street face stays towards +z');
  near([...L.lightBake(type([0,0]),data).source[Object.keys(baked.source)[0]].attributes.position.array],house().meshes[0].position,.0011);
  assert.throws(()=>L.lightBake({...type([0,0]),spec:{template:'other',delta:[0,0]}},data),/is not other/);
  let freed=0;g.forEach(x=>x.addEventListener('dispose',()=>freed++));baked.dispose();baked.dispose();assert.equal(freed,3);
});
await test('a light house goes through the shared batches, mirrored and lit',()=>{
  const data=L.decodeLight(L.encodeLight(house())),t=type([0,0]);
  const outline=[[-10,-9],[10,-9],[10,9],[-10,9]],records=['h1','h2'].map(id=>({id,outline,front:0}));
  const palette={wall:'#aabbcc',trim:'#ffffff',roof:'#444444',door:'#553322'};
  const fit=mirror=>({type:t.id,rotation:0,scale:[1,1],mirror,position:[0,0],palette});
  const batches=createTypeBatches({assign:{h1:fit(false),h2:fit(true)},records,height:()=>0,materialFor:()=>({material:new THREE.MeshStandardMaterial(),colour:null})});
  assert.deepEqual(batches.add(t,L.lightBake(t,data)).sort(),['h1','h2']);
  const wall=batches.meshes.find(m=>m.userData.slot==='cladding');assert.equal(wall.userData.triangles,8,'both sidings share one batch');
  assert.equal(batches.meshes.find(m=>m.userData.slot==='glass').userData.triangles,4);batches.dispose();
});
await test('both fixed axes keep light geometry and reject nonzero stretch',()=>{
 const data=L.decodeLight(L.encodeLight(house())),t=type([0,0]);
 t.template={fixed_axes:['x','y'],elastic:{x:[],y:[]}};
 const baked=L.lightBake(t,data);
 near([...Object.values(baked.source)[0].attributes.position.array],house().meshes[0].position,.0011);
 baked.dispose();t.spec.delta=[1,0];assert.throws(()=>L.lightBake(t,data),/fixed/);
});
await test('loading checks the id and retries nothing it was handed',async()=>{
  const bytes=L.encodeLight(house());let asked='';
  assert.equal((await L.loadLight('demo_a',async url=>{asked=String(url);return bytes.buffer;})).id,'demo_a');
  assert.ok(asked.endsWith('/static/twin/neighbourhood/light/demo_a.bin'),asked);
  await assert.rejects(L.loadLight('demo_b',async()=>bytes),/holds demo_a/);
  await assert.rejects(L.loadLight('../x',async()=>bytes),/Invalid/);
});
await test('the browser builder imports without a Node hash and stops before allocating',async()=>{
  registerHooks({resolve(spec,ctx,next){
    if(spec==='node:crypto'&&ctx.parentURL.includes('light_builder.js'))throw Error('Node crypto in browser builder');
    return next(spec,ctx);
  }});
  const builder=await import(file('static/twin/neighbourhood/light_builder.js'));
  assert.deepEqual(Object.keys(builder),['buildLightHouse']);
  const abort=new AbortController();abort.abort();let progress=0,pauses=0;
  await assert.rejects(builder.buildLightHouse({}, {}, {hash:'caller-header',signal:abort.signal,
    pause:async()=>pauses++,onProgress:()=>progress++}),{name:'AbortError'});
  assert.equal(progress,0);assert.equal(pauses,0);
});
console.log(failed?failed+' FAILED':'light houses ok');process.exitCode=failed?1:0;
"""


def test_light_files():
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(output)
    if code is None:
        return
    assert code == 0


if __name__ == '__main__':
    test_light_files()
