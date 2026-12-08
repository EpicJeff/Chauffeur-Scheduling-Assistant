"""Run GPU-field lattice levels, camera block culling, weather exposure, and pad visibility in Node."""
import sys
from pathlib import Path

from test_twin_untouched_house_js import COMMON
from twin_editor_dom import run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = COMMON + r"""
const B=await import(file('static/twin/yard_grass.js'));
const F=await import(file('static/twin/grass_field.js'));
const LT=await import(file('static/twin/grass_lawn_texture.js'));
const {mountTwin}=await import(file('static/twin/twin_view.js'));
const {disposeObject}=await import(file('static/twin/twin_library.js'));
const FT=.3048,source=new THREE.MeshStandardMaterial();
const plan={buildings:[],site:{lot:square(0,0,40/FT,60/FT)}};

await test('levels_cover_each_visible_clump_once_and_draws_are_bounded',()=>{
 const grass=B.buildGrass(plan,kit(),'high',source);
 try{
  assert.ok(grass.levels.length>=1&&grass.levels.length<=5);
  assert.equal(grass.draws,grass.levels.length);
  const {layout,salt}=grass;
  const cam={x:20/FT,y:30/FT,lift:6};
  const owned=new Map();
  for(let L=0;L<layout.levels.length;L++){
   const ring=layout.levels[L],blocks=F.levelBlocks(layout,L,cam);
   for(let i=0;i<blocks.length;i+=2){
    const bx=blocks[i],by=blocks[i+1];
    for(let local=0;local<F.BLOCK_CELLS*F.BLOCK_CELLS;local+=17){
     const ix=bx+(local%F.BLOCK_CELLS)*ring.stride,iy=by+Math.floor(local/F.BLOCK_CELLS)*ring.stride;
     const [rx,ry]=F.cellRoot(layout,ix,iy,salt),d=Math.hypot(rx-cam.x,ry-cam.y,cam.lift);
     if(F.clumpScale(F.cellSeed(ix,iy,salt),d,layout.near,layout.far)>0&&F.ringOwns(ring,d)){
      const k=`${ix},${iy}`;assert.ok(!owned.has(k),k);owned.set(k,L);
     }
    }
   }
  }
  assert.ok(owned.size>500);
 }finally{disposeObject(grass.mesh);}
});

await test('field_density_is_full_near_zero_past_far_monotone_and_joint_seed_exact',()=>{
 const {near,far}=F.FIELD_TIERS.high;
 assert.equal(F.keepAt(0,near),1);assert.equal(F.keepAt(near,near),1);
 assert.equal(F.clumpScale(.5,near,near,far),1);assert.equal(F.clumpScale(.5,far,near,far),0);
 let last=1;
 for(let d=0;d<=far+10;d+=2){const k=F.keepAt(d,near);assert.ok(k<=last+1e-12);last=k;}
 const f=Math.fround,x=f(12.345),z=f(-98.765);
 const value=f(f(Math.sin(f(f(x*f(12.9898))+f(z*f(78.233)))))*f(43758.5453));
 assert.equal(B.grassSeed(x,z),value-Math.floor(value));
});

await test('real_levels_share_resources_bound_field_cull_blocks_and_restore_after_moving',()=>{
 const grass=B.buildGrass(plan,kit(),'high',source),group=grass.mesh;
 try{
  assert.ok(group.isGroup);assert.equal(grass.draws,grass.tiles.length);assert.ok(grass.draws<=5);
  assert.equal(grass.tiles.reduce((n,t)=>n+t.count,0),grass.instances);
  group.scale.setScalar(FT);group.position.set(3,2,-5);group.rotation.y=.4;group.updateMatrixWorld(true);
  const baseGeo=grass.levels[0].geometry.userData.grassBaseGeometry;
  const lawnTex=grass.levels[0].material.userData.grassUniforms.grassLawn.value;
  for(const tile of grass.levels){
   assert.equal(tile.geometry.userData.grassBaseGeometry,baseGeo);
   assert.equal(tile.material.customProgramCacheKey(),grass.levels[0].material.customProgramCacheKey());
   assert.equal(tile.material.userData.grassUniforms.grassLawn.value,lawnTex);
   assert.equal(tile.frustumCulled,false);assert.equal(tile.receiveShadow,true);assert.equal(tile.castShadow,false);
   assert.ok(tile.boundingBox&&!tile.boundingBox.isEmpty());
   assert.ok(tile.boundingSphere&&tile.boundingSphere.radius>0);
  }
  const camera=new THREE.PerspectiveCamera(50,16/9,.1,1000);
  // High above far radius -> zero blocks submitted.
  camera.position.set(0,200,0);camera.lookAt(0,0,0);camera.updateMatrixWorld(true);
  grass.update(10,null,180,camera);
  assert.equal(grass.levels.reduce((n,t)=>n+t.count,0),0);
  // Looking at the lot from moderate orbit -> blocks submitted and triangles bounded.
  const worldCenter=new THREE.Vector3(20/FT,0,-30/FT).applyMatrix4(group.matrixWorld);
  camera.position.set(worldCenter.x,worldCenter.y+15,worldCenter.z+25);camera.lookAt(worldCenter);camera.updateMatrixWorld(true);
  grass.update(11,null,180,camera);
  const orbitCount=grass.levels.reduce((n,t)=>n+t.count,0);
  assert.ok(orbitCount>0,'orbit camera sees blocks');
  // Looking straight up away from the lot -> every block frustum-culled.
  camera.position.set(0,200,0);camera.lookAt(0,400,0);camera.updateMatrixWorld(true);
  grass.update(12,null,180,camera);
  assert.equal(grass.levels.reduce((n,t)=>n+t.count,0),0,'off-screen lawn blocks are culled');
  // Moving close over the lot restores near level-0 blocks.
  camera.position.set(worldCenter.x,worldCenter.y+2,worldCenter.z+2);camera.lookAt(worldCenter);camera.updateMatrixWorld(true);
  grass.update(13,null,180,camera);
  assert.ok(grass.levels[0].count>0,'close camera restores level 0 blocks');
 }finally{disposeObject(group);}
});

await test('mounted_render_updates_counts_for_viewer_and_editor',async()=>{
 for(const editor of [false,true]){
  location.search='?test=1';const host=new Element();
  if(editor){const shell=new Element();shell.className='editor-shell';shell.append(host);}
  const v=await mountTwin(host,{plan,kit:kit(),tier:'medium',bake:false});
  try{
   const grass=v.scene.getObjectByName('yard').userData.grass;
   v.setCameraState({position:[0,200,0],target:[0,0,0]});v.render();
   const far=grass.tiles.reduce((n,t)=>n+t.count,0);
   assert.equal(far,0,'camera 200 m up is past medium far radius');
   v.setCameraState({position:[10,5,-10],target:[10,0,-10]});v.render();
   assert.ok(grass.tiles.reduce((n,t)=>n+t.count,0)>far);
  }finally{v.dispose();}
 }
});

await test('weather_exposure_uses_lawn_texture_B_without_cloning_geometry',async()=>{
 const {writeWeatherOpen}=await import(file('static/twin/sky/sky_cover.js'));
 const {installWeatherSurface}=await import(file('static/twin/sky/weather_surface.js'));
 const grass=B.buildGrass(plan,kit(),'medium',source),group=grass.mesh;
 try{
  group.scale.setScalar(FT);
  const camera=new THREE.PerspectiveCamera(50,16/9,.1,1000);camera.position.set(10,15,-10);camera.lookAt(10,0,-10);
  grass.update(1,null,180,camera);
  const geosBefore=grass.levels.map(t=>t.geometry);
  const cover={key:'test-cover',staticKey:'test-cover',open:(x,y,z)=>x>20?1:0,staticOpen:(x,y,z)=>x>20?1:0,slabOpen:()=>1};
  writeWeatherOpen(group,cover);
  grass.levels.forEach((t,i)=>assert.equal(t.geometry,geosBefore[i],'weather may not clone level geometry'));
  assert.ok(LT.sampleLawn(grass.raster,10,10)[2]<.01,'covered side reads B ~ 0');
  assert.ok(LT.sampleLawn(grass.raster,100,10)[2]>.99,'open side reads B ~ 1');
  const scene=new THREE.Scene();scene.add(group);const weather=installWeatherSurface(scene);weather.prepare();
  try{
   const shader={uniforms:{},vertexShader:THREE.ShaderLib.standard.vertexShader,fragmentShader:THREE.ShaderLib.standard.fragmentShader};
   grass.levels[0].material.onBeforeCompile(shader,{});
   assert.ok(shader.vertexShader.includes('vWeatherOpen=grassExposure;'));
   assert.ok(!shader.vertexShader.includes('vColor.rgb *= instanceColor.rgb;'));
  }finally{weather.dispose();}
 }finally{disposeObject(group);}
});

await test('hidden_pad_grass_stays_hidden_in_texture_when_camera_moves_closer',async()=>{
 const {createPieceVisibility}=await import(file('static/twin/twin_visibility.js'));
 const padPlan={buildings:[],site:{lot:square(0,0,40/FT,60/FT),terraces:[{id:'pad',polygon:square(20,20,20),height:2,blend:4}]}};
 const grass=B.buildGrass(padPlan,kit(),'medium',source),camera=new THREE.PerspectiveCamera(50,16/9,.1,1000);
 try{
  grass.mesh.scale.setScalar(FT);
  camera.position.set(0,200,0);camera.lookAt(0,0,0);grass.update(1,null,180,camera);
  const visibility=createPieceVisibility();visibility.set(['pad'],[]);visibility.apply(grass.mesh);
  assert.ok(LT.sampleLawn(grass.raster,30,30)[0]<0,'pad interior cleared when hidden');
  camera.position.set(30*FT,5,-30*FT);camera.lookAt(30*FT,0,-30*FT);grass.update(2,null,180,camera);visibility.enforce(grass.mesh);
  assert.ok(LT.sampleLawn(grass.raster,30,30)[0]<0,'pad interior stays cleared as camera approaches');
  visibility.restore();
  assert.ok(LT.sampleLawn(grass.raster,30,30)[0]>0,'pad interior restored when shown');
 }finally{disposeObject(grass.mesh);}
});
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=180)
    print(output)
    sys.exit(code or 0)
