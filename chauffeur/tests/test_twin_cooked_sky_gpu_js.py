"""Manager-run WebGL2 sky proof; --syntax-only never starts a browser."""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = r"""
import {unpackPack} from '/tests/cooked_helpers.js';
import * as THREE from '/static/vendor/three-r187/three.module.js';
import {createPacker,readArray} from '/static/twin/cooked/format.js';
import {writeCookedLight,readSkyFace} from '/static/twin/cooked/light_writer.js';
import {rebuildSky} from '/static/twin/cooked/sky.js';
import {createSky} from '/static/twin/sky/atmosphere.js';
import {createCloudPass} from '/static/twin/sky/cloud_pass.js';
import {createGPUCloudNoise} from '/static/twin/sky/cloud_noise_gpu.js';
const equal=(a,b,message)=>{if(a.constructor!==b.constructor||a.length!==b.length||a.some((v,i)=>v!==b[i]))throw Error(message);};
const pause=()=>new Promise(resolve=>setTimeout(resolve,0));
try {
 const renderer=new THREE.WebGLRenderer({antialias:false}),gl=renderer.getContext();renderer.setSize(96,96);
 if(!gl.getExtension('EXT_color_buffer_float'))throw Error('Float colour targets required');
 const output=new THREE.WebGLRenderTarget(96,96,{depthBuffer:true}),eye=new THREE.PerspectiveCamera(34,1,.1,200);
 renderer.toneMapping=THREE.ACESFilmicToneMapping;renderer.toneMappingExposure=.8;
 const camera={position:[0,0,0],target:[0,1,0],up:[0,0,1],fov:34,near:.1,far:200};
 const palette={up:[1,1,1],side:[.5,.5,.5],down:[.1,.1,.1]};
 async function cook(host,sky) {
  const source={scene:host,sky,renderer,baked:'a'.repeat(32),round:1,lamps:[],glowState:{items:[],bulbs:[]},
   look:{sky:[0,0,0],palettes:{hemi:palette,env:palette},bounce:{direction:[0,1,0],rgb:[0,0,0]}},
   day:{cookSource:()=>({cache:null,current:{sun:{rgb:[0,0,0]}}})},reflections:{texture:null}};
  const scene={version:2,views:[{name:'test',camera,limits:{}}],geometries:[],textures:[],materials:[],draws:[],bindings:{},light:{},report:[{draws:0,triangles:0,left:[]}]},packer=createPacker();
  await writeCookedLight({source,scene,packer,pause});
  const result=await unpackPack(await packer.finish(scene,{baked:source.baked,round:1})),saved=JSON.parse(new TextDecoder().decode(result.files.get(result.cook.scene)));
  const rebuilt=await rebuildSky(saved.light,{files:result.files,readArray,renderer,pause});await rebuilt.ready;
  return {rebuilt,saved};
 }
 const pixels=(host,direction)=>{
  eye.up.set(0,Math.abs(direction[1])>.99?0:1,Math.abs(direction[1])>.99?1:0);eye.lookAt(new THREE.Vector3(...direction));eye.updateMatrixWorld(true);
  renderer.setRenderTarget(output);renderer.render(host,eye);
  const bytes=new Uint8Array(96*96*4);renderer.readRenderTargetPixels(output,0,0,96,96,bytes);return bytes;
 };
 const directions=[[1,0,0],[-1,0,0],[0,1,0],[0,-1,0],[0,0,1],[0,0,-1],[1,.5,1],[-1,.4,-1]];
 function compare(host,rebuilt,dirs=directions) {
  const other=new THREE.Scene();other.background=rebuilt.background;other.backgroundIntensity=host.backgroundIntensity;other.add(rebuilt.object);
  // Include foreground geometry so depth, sky-shell placement and draw order
  // are tested along with the background orientation.
  const cube=new THREE.Mesh(new THREE.BoxGeometry(.4,.4,.4),new THREE.MeshBasicMaterial({color:0x308050}));cube.position.set(.5,.2,-2);host.add(cube);other.add(cube.clone());
  for(const d of dirs)equal(pixels(host,d),pixels(other,d),'Live/rebuilt sky pixels differ toward '+d);
  cube.removeFromParent();cube.geometry.dispose();cube.material.dispose();
 }
 const known=new THREE.WebGLCubeRenderTarget(4,{type:THREE.HalfFloatType,colorSpace:THREE.LinearSRGBColorSpace,
  depthBuffer:false,minFilter:THREE.LinearFilter,magFilter:THREE.LinearFilter,generateMipmaps:false});renderer.initRenderTarget(known);
 const faces=Array.from({length:6},(_,face)=>Uint16Array.from({length:64},(_,i)=>THREE.DataUtils.toHalfFloat(
  i%4===3?1:i%4===0?.05*(face+1)+Math.floor(i/4)%4*.02:i%4===1?.1+Math.floor(i/16)*.03:.6-.07*face)));
 // Include exact half subnormals, negative zero and negative finite numbers.
 faces[0].set([1,0x3ff,0x8000,0x3c00,0xbc00,0x400,0,0x3c00]);
 gl.bindTexture(gl.TEXTURE_CUBE_MAP,renderer.properties.get(known.texture).__webglTexture);
 faces.forEach((bits,i)=>gl.texSubImage2D(gl.TEXTURE_CUBE_MAP_POSITIVE_X+i,0,0,0,4,4,gl.RGBA,gl.HALF_FLOAT,bits));renderer.resetState();
 const host=new THREE.Scene();host.background=known.texture;
 renderer.setRenderTarget(output);renderer.setViewport(3,4,70,72);renderer.setScissor(2,3,60,62);renderer.setScissorTest(true);
 const originalTarget=renderer.getRenderTarget(),originalViewport=renderer.getCurrentViewport(new THREE.Vector4()).toArray();
 const originalRead=gl.createFramebuffer(),pbo=gl.createBuffer();gl.bindFramebuffer(gl.READ_FRAMEBUFFER,originalRead);
 gl.bindBuffer(gl.PIXEL_PACK_BUFFER,pbo);gl.bufferData(gl.PIXEL_PACK_BUFFER,4096,gl.STREAM_READ);
 gl.pixelStorei(gl.PACK_ROW_LENGTH,7);gl.pixelStorei(gl.PACK_SKIP_ROWS,2);gl.pixelStorei(gl.PACK_SKIP_PIXELS,1);
 const unpack=gl.createBuffer();gl.bindBuffer(gl.PIXEL_UNPACK_BUFFER,unpack);gl.bufferData(gl.PIXEL_UNPACK_BUFFER,4096,gl.STREAM_DRAW);
 gl.pixelStorei(gl.UNPACK_ALIGNMENT,8);gl.pixelStorei(gl.UNPACK_ROW_LENGTH,11);gl.pixelStorei(gl.UNPACK_SKIP_ROWS,2);gl.pixelStorei(gl.UNPACK_SKIP_PIXELS,1);
 const activeBefore=gl.getParameter(gl.ACTIVE_TEXTURE),cubeBefore=gl.getParameter(gl.TEXTURE_BINDING_CUBE_MAP);
 const {rebuilt}=await cook(host,{pending:false,object:new THREE.Group()});
 if(renderer.getRenderTarget()!==originalTarget||JSON.stringify(renderer.getCurrentViewport(new THREE.Vector4()).toArray())!==JSON.stringify(originalViewport)
  ||gl.getParameter(gl.READ_FRAMEBUFFER_BINDING)!==originalRead||gl.getParameter(gl.PIXEL_PACK_BUFFER_BINDING)!==pbo
  ||gl.getParameter(gl.PACK_ROW_LENGTH)!==7||gl.getParameter(gl.PACK_SKIP_ROWS)!==2||gl.getParameter(gl.PACK_SKIP_PIXELS)!==1
  ||gl.getParameter(gl.PIXEL_UNPACK_BUFFER_BINDING)!==unpack||gl.getParameter(gl.UNPACK_ALIGNMENT)!==8
  ||gl.getParameter(gl.UNPACK_ROW_LENGTH)!==11||gl.getParameter(gl.UNPACK_SKIP_ROWS)!==2||gl.getParameter(gl.UNPACK_SKIP_PIXELS)!==1
  ||gl.getParameter(gl.ACTIVE_TEXTURE)!==activeBefore||gl.getParameter(gl.TEXTURE_BINDING_CUBE_MAP)!==cubeBefore)throw Error('Cook changed renderer/pack/unpack/read/texture state');
 for(let face=0;face<6;face++) {
  equal(readSkyFace(renderer,known.texture,4,face),faces[face],'Original cube bits');
  equal(readSkyFace(renderer,rebuilt.background,4,face),faces[face],'Rebuilt cube bits');
 }
 gl.bindBuffer(gl.PIXEL_PACK_BUFFER,null);gl.bindFramebuffer(gl.READ_FRAMEBUFFER,null);gl.deleteBuffer(pbo);gl.deleteFramebuffer(originalRead);
 gl.bindBuffer(gl.PIXEL_UNPACK_BUFFER,null);gl.deleteBuffer(unpack);
 gl.pixelStorei(gl.UNPACK_ALIGNMENT,4);gl.pixelStorei(gl.UNPACK_ROW_LENGTH,0);gl.pixelStorei(gl.UNPACK_SKIP_ROWS,0);gl.pixelStorei(gl.UNPACK_SKIP_PIXELS,0);
 gl.pixelStorei(gl.PACK_ROW_LENGTH,0);gl.pixelStorei(gl.PACK_SKIP_ROWS,0);gl.pixelStorei(gl.PACK_SKIP_PIXELS,0);
 renderer.setScissorTest(false);renderer.setViewport(0,0,96,96);output.viewport.set(0,0,96,96);
 compare(host,rebuilt);rebuilt.dispose();known.dispose();
 // The actual live low-tier atmosphere and cloudy celestial builders, using
 // shipped moon/catalogue assets and full deterministic 128/32 noise volumes.
 const noise=createGPUCloudNoise(renderer);
 while(!noise.ready){noise.step(4);if(noise.error)throw noise.error;await pause();}
 const clouds=createCloudPass(renderer,{tier:'low',noise});
 clouds.uniforms.cloudCoverage.value=.55;clouds.uniforms.cloudType.value=1;clouds.uniforms.cloudFade.value=1;
 clouds.uniforms.cloudOffset.value.set(1700,0,-500);
 const sky=createSky(renderer,{tier:'low',clouds});await sky.loadAssets();
 const celestial=new THREE.Scene();celestial.background=sky.clearCube;celestial.add(sky.object);
 const stars=sky.object.getObjectByName('sky-stars'),moon=sky.object.getObjectByName('sky-moon');
 if(!stars.geometry.attributes.position.count||moon.material.uniforms.moonMap.value.image.width<=1)throw Error('Shipped sky assets failed to load');
 const cases=[];
 for(const night of [false,true]) {
  sky.update({sunDir:night?[0,-1,0]:[.2,.9,.3],moonDir:[0,.6,-.8],moonFraction:.7,siderealTime:1.2,latitudeRad:.7,force:true});
  let seconds=1;while(sky.pending){sky.frame(seconds+=.02);await pause();}sky.frame(seconds);
  // Snapshot and replay at the same twinkle instant: only later frame() calls
  // should move stars, never asset loading or noise regeneration.
  const savedUniforms=JSON.stringify(stars.material.uniforms.twinkleTime.value);
  const {rebuilt:nightSky}=await cook(celestial,sky);
  if(JSON.stringify(stars.material.uniforms.twinkleTime.value)!==savedUniforms)throw Error('Cook moved live twinkle');
  compare(celestial,nightSky,[[0,.6,-.8],[.2,.9,.3],[0,1,0],[1,.2,0],[-1,.2,0],[0,.2,1]]);
  cases.push(night?'night-clouds':'day-clouds');nightSky.dispose();
 }
 sky.dispose();clouds.dispose();noise.dispose();output.dispose();renderer.dispose();window.result={ok:true,cases,faces:6,directions:directions.length};
} catch(error) {window.result={ok:false,error:error.stack};}
"""


def syntax_check():
    with tempfile.TemporaryDirectory(prefix='cooked-sky-syntax-') as directory:
        path = Path(directory) / 'gpu.mjs'
        path.write_text(SCRIPT, encoding='utf-8')
        subprocess.run([shutil.which('node'), '--check', str(path)], check=True)
    print('PASS WebGL2 sky test syntax (browser not started)')


if __name__ == '__main__':
    syntax_check()
    if '--syntax-only' not in sys.argv:
        import test_twin_cooked_light_gpu_js as driver
        driver.HTML = '<script type="importmap">{"imports":{"three":"/static/vendor/three-r187/three.module.js","three/addons/":"/static/vendor/three-r187/addons/"}}</script><script type="module">' + SCRIPT + '</script>'
        driver.run_gpu()
