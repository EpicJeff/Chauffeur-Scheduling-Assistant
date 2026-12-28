"""Steady imported emission receives points; live emission and old bakes stay safe."""
from test_twin_baked_layout_js import run

SCRIPT = r"""
const {modelCopies, placePoints, applyPoints, materialSkip, expectsModelPoints} = await baked('model_points');
const {packPoints, compressPoints} = await baked('point_map');
const {readPoints} = await baked('point_reader');
const {createBakedFrame} = await baked('frame');
const root = new THREE.Group(), scene = new THREE.Scene(); scene.add(root);
const plan = {site:{furniture:[{id:'chair', kind:'chair', at:[0,0]}]}};
const solid = new THREE.MeshStandardMaterial({emissive:0x884422, emissiveIntensity:.4});
assert.equal(materialSkip(solid), null, 'steady authored emission receives points');
for (const flag of ['ownGlow','fixtureModelGlow','objectLight']) {
    const live = solid.clone(); live.userData[flag] = true;
    assert.equal(materialSkip(live), 'glow', flag);
}
const live = solid.clone(); live.userData.fixtureModelGlowIds = ['tv'];
assert.equal(materialSkip(live), 'glow');
live.userData = {}; live.emissiveMap = new THREE.Texture();
assert.equal(materialSkip(live), 'glow');
for (const name of ['fixture', 'glass', 'water']) {
    const special = solid.clone(); special.name = name;
    assert(materialSkip(special));
}
const owner = new THREE.Group(); owner.userData = {kind:'furniture',pieceId:'chair'}; root.add(owner);
const plain = new THREE.Mesh(new THREE.PlaneGeometry(.1,.1), new THREE.MeshStandardMaterial()); owner.add(plain);
const oldCopies = await modelCopies(root,plan), oldLayout = placePoints(oldCopies,{page:64});
const oldRaw = packPoints(oldCopies,oldLayout);
const oldPoints = await readPoints(await compressPoints(oldRaw),oldRaw.length);
const sum={texture:new THREE.DataArrayTexture()};
const frameFor=(points,layout)=>createBakedFrame({scene,plan,points,manifest:{page:64,pages:0,...layout},sum,
    renderer:{compileAsync:async()=>{}},camera:new THREE.PerspectiveCamera()});
const before=frameFor(oldPoints,oldLayout); await before.apply();
const oldStats=before.stats(); before.dispose();
const glowing = new THREE.Mesh(new THREE.PlaneGeometry(.1,.1),solid); glowing.position.x=.2; owner.add(glowing);
const driven = [];
for (const flag of ['ownGlow','fixtureModelGlow','objectLight','fixtureModelGlowIds']) {
    const material=solid.clone(); material.userData[flag]=flag==='fixtureModelGlowIds'?['tv']:true;
    material.emissiveIntensity=0; // Live binding remains live even while switched off.
    const mesh=new THREE.Mesh(new THREE.PlaneGeometry(.1,.1),material); owner.add(mesh); driven.push(mesh);
}
const current = await modelCopies(root,plan);
assert.equal(current[0].meshes.length,2);
assert(current[0].meshes.every(mesh=>!driven.includes(mesh.part.node)));
for (const mesh of driven) { mesh.material.emissiveIntensity=3; }
assert.equal((await modelCopies(root,plan))[0].meshes.length,2,'live-driven parts stay excluded when on');
owner.remove(...driven); // Keep the cost comparison to the same two-plane fixture.
const compatible = await applyPoints(root,plan,oldPoints,oldLayout.models);
assert.equal(compatible.needsModelFallback,false,'old bake does not enable whole-house Low');
assert.deepEqual(compatible.lit.flatMap(c=>c.parts.map(p=>p.node)),[plain]);
owner.remove(plain);
const absent = await applyPoints(root,plan,new Map(),[]);
assert.equal(absent.needsModelFallback,false,'old bake with no glowing copy stays live');
owner.add(plain);
const changed = await applyPoints(root,plan,oldPoints,oldLayout.models,{pointRule:1});
assert(changed.changedNodes.includes(glowing),'new rule flags glow added to known copy');
owner.remove(plain);
const addedGlow = await applyPoints(root,plan,new Map(),[],{pointRule:1});
assert(addedGlow.changedNodes.includes(glowing),'new rule flags an all-glowing added copy');
owner.add(plain);
const layout=placePoints(current,{page:64}), raw=packPoints(current,layout);
const points=await readPoints(await compressPoints(raw),raw.length);
// N1: transitional unmarked bakes already contain authored glow points.
const regressions = [];
if (!expectsModelPoints(root,glowing,{models:layout.models}))
    regressions.push('N1: a known glowing owner in an unmarked bake still needs points after a late failure');
assert(!expectsModelPoints(root,glowing,{models:[]}), 'unknown legacy glow remains live');
for(const data of [glowing.userData,glowing.geometry.userData]) {
    data.snapRanges=[{kind:'furniture',pieceId:'range-owner'}];
    assert(expectsModelPoints(root,glowing,{models:[{id:'furniture:range-owner'}]}),'legacy glow accepts known snap-range owner');
    data.snapRanges=[{fixtureModel:'range-lamp'}];
    assert(expectsModelPoints(root,glowing,{models:[{id:'fixture:range-lamp'}]}),'legacy glow accepts a known fixture range');
    data.snapRanges=[{kind:'furniture',pieceId:'range-owner',ghost:true}];
    assert(!expectsModelPoints(root,glowing,{models:[{id:'furniture:range-owner'}]}),'a ghost range covers nothing');
    delete data.snapRanges;
}

// N3: an old bake never covered the glow of an unknown mixed model.
const unknown = await applyPoints(root,plan,new Map(),[]);
if (unknown.changedNodes.length !== 1 || unknown.changedNodes[0] !== plain)
    regressions.push('N3: legacy mixed fallback tracks only the plain part');
assert.deepEqual(regressions, []);
const originalGeometry=plain.geometry;plain.geometry=new THREE.PlaneGeometry(.3,.3);
const mismatched=await applyPoints(root,plan,oldPoints,oldLayout.models);
assert.deepEqual(mismatched.changedNodes,[plain],'N3: legacy shape mismatch also ignores uncovered glow');
plain.geometry.dispose();plain.geometry=originalGeometry;
const legacyUnknown=frameFor(new Map(),{models:[]});await legacyUnknown.apply();
assert(legacyUnknown.hasChangedModels(),'unknown plain part enables fallback');
owner.remove(plain);
assert(!legacyUnknown.hasChangedModels(),'N3: leftover legacy glow does not hold fallback on');
legacyUnknown.dispose();owner.add(plain);
const frame=frameFor(points,layout);
await frame.apply(); frame.beforeRender();
assert(!glowing.layers.isEnabled(0));
const batches=[]; scene.traverse(n=>{if(n.material?.userData.bakedFrame==='model')batches.push(n);});
assert(batches.some(n=>n.geometry.attributes.bakedGlow));
const expected=solid.emissive.toArray().map(v=>v*solid.emissiveIntensity);
const batch=batches.find(n=>n.geometry.attributes.bakedGlow);
const glow=batch.geometry.attributes.bakedGlow;
assert(Array.from({length:glow.count},(_,i)=>[glow.getX(i),glow.getY(i),glow.getZ(i)])
    .some(rgb=>rgb.every((v,k)=>Math.abs(v-expected[k])<1e-7)));
const shader={...THREE.ShaderLib.basic,uniforms:{}}; batch.material.onBeforeCompile(shader);
assert(shader.fragmentShader.includes('diffuseColor.rgb * vBakedLight + vBakedGlow'));
assert(shader.fragmentShader.indexOf('+ vBakedGlow') < shader.fragmentShader.indexOf('#include <tonemapping_fragment>'));
console.log('Steady emission fixture cost',JSON.stringify({points:layout.models.reduce((s,m)=>s+m.count,0)-oldLayout.models.reduce((s,m)=>s+m.count,0),before:oldStats,after:frame.stats()}));
frame.dispose(); sum.texture.dispose();
"""

if __name__ == '__main__':
    run(SCRIPT)
