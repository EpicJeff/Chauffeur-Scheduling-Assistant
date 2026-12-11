"""Count actual injected standard-shader/key pairs, including lightmap clones."""
import sys
from twin_live_node_rig import run

DRIVER = r"""
const {buildFirePit,fireFlameMaterial}=await import(file('static/twin/fire_pits.js'));
const {patchLightmaps,lightmapUniforms}=await import(file('static/twin/bake/lightmap_material.js'));
const scene=new THREE.Group(),cache=new Map();
const plain=(name,color,extra={})=>{
 if(!cache.has(name))cache.set(name,extra.fireShader?fireFlameMaterial():new THREE.MeshStandardMaterial({name,color,...extra}));
 return cache.get(name);
};
for(let i=0;i<2;i++)buildFirePit(scene,{id:'pit'+i,at:[i*8,0],radius:2,fuel:'wood',entity:'switch.'+i},0,
 {id:'pit'+i,plain,mat:()=>new THREE.MeshStandardMaterial()});
const originals=['fire embers','fire logs','fire log ends'].map(n=>cache.get(n));
const compile=m=>{
 const shader={uniforms:{},vertexShader:THREE.ShaderLib.standard.vertexShader,fragmentShader:THREE.ShaderLib.standard.fragmentShader};
 m.onBeforeCompile(shader);return {key:m.customProgramCacheKey(),shader};
};
const signature=m=>{const {key,shader}=compile(m);return key+'\n'+shader.vertexShader+'\n'+shader.fragmentShader;};
const count=ms=>new Set(ms.map(signature)).size;
// Match runtime.patch's clone contract: the same hook, key and live uniform refs.
const clones=originals.map(m=>{
 const c=m.clone();c.userData.fireEmbers=m.userData.fireEmbers;
 c.onBeforeCompile=m.onBeforeCompile;c.customProgramCacheKey=m.customProgramCacheKey;c.onBeforeRender=m.onBeforeRender;return c;
});
const unbaked=count(originals),withClones=count([...originals,...clones]);
const page=new THREE.DataArrayTexture(new Uint8Array(64),4,4,1);
const baked=clones.slice(1);
patchLightmaps(baked,{banks:[page]},lightmapUniforms(1,4));
const bakedCount=count(baked),total=count([...originals,...baked]);
console.log(`FIRE_PROGRAM_PAIRS ${JSON.stringify({unbaked,withClones,baked:bakedCount,total})}`);
assert.equal(unbaked,1,'ember, bark and end-grain share identical injected source and key');
assert.equal(withClones,1,'plain clones add no variants');assert.equal(bakedCount,1,'bake-clone logs share one variant');
assert.equal(total,2,'only the required unbaked and lightmapped programs remain');
const shaders=originals.map(compile);
for(let i=0;i<originals.length;i++)assert.equal(shaders[i].shader.uniforms.emberLevels,originals[i].userData.fireEmbers.levels);
for(const g of scene.children.filter(m=>m.geometry?.attributes.emberData).map(m=>m.geometry))
 assert.equal(g.attributes.emberData.itemSize,3,'pulse versus log mode is vertex data');
for(const mesh of scene.children.filter(m=>m.geometry?.attributes.emberData)){
 const attr=mesh.geometry.attributes.emberData,isEmber=mesh.material.name==='fire embers';
 for(let i=0;i<attr.count;i++)assert.equal(attr.getZ(i),isEmber?1:0);
}
// Execute the injected expressions: logs keep the .25 upward-normal mask,
// embers keep their individual pulse, and every switched-off slot is zero.
const source=compile(originals[0]).shader;
const levelExpression=source.vertexShader.match(/vEmberLevel=([^;]+);/)[1];
const pulseExpression=source.fragmentShader.match(/totalEmissiveRadiance\*=([^;]+);/)[1];
const smoothstep=(a,b,x)=>{const t=Math.max(0,Math.min(1,(x-a)/(b-a)));return t*t*(3-2*t);};
const mix=(a,b,t)=>a+(b-a)*t;
const level=new Function('emberLevels','emberData','normal','vEmberPulse','mix','smoothstep',
 'const int=Math.trunc;return '+levelExpression+';');
const glow=new Function('vEmberLevel','vEmberPulse','emberTime','vEmberPhase','mix','fireEmberPulse',
 'return '+pulseExpression+';');
const {fireEmberPulse}=await import(file('static/twin/effects/fire_flicker.js'));
for(const mode of [0,1])for(const on of [0,1])for(const up of [0,.4,1]){
 const l=level([on],{y:0},{y:up},mode,mix,smoothstep);
 const expected=on*(mode?fireEmberPulse(2,1):.25*smoothstep(.1,.7,up));
 assert.ok(Math.abs(glow(l,mode,2,1,mix,fireEmberPulse)-expected)<1e-9);
}
console.log('PASS ember/log program sharing and lightmap clone families');
"""

if __name__ == '__main__':
    sys.exit(run(DRIVER))
