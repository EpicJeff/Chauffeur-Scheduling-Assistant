"""WebGL2 bit round trip. --syntax-only does not start a browser."""
import functools
import http.server
import json
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = r"""
import {unpackPack} from '/tests/cooked_helpers.js';
import * as THREE from '/static/vendor/three-r187/three.module.js';
import {WebGLArrayRenderTarget} from '/static/vendor/three-r187/three.core.js';
import {createPacker,readArray} from '/static/twin/cooked/format.js';
import {writeCookedLight,readLightLayer} from '/static/twin/cooked/light_writer.js';
import {rebuildReflections,rebuildSun,uploadReflections} from '/static/twin/cooked/light.js';
import {makePlaceUniformsGroup} from '/static/twin/baked/place_table.js';
import {pack111110} from '/static/twin/cooked/light_bits.js';
const equal=(a,b)=>{if(a.constructor!==b.constructor||a.length!==b.length||a.some((v,i)=>v!==b[i]))throw Error('Light bits differ');};
try {
 const renderer=new THREE.WebGLRenderer({antialias:false}),gl=renderer.getContext();
 if(!gl.getExtension('EXT_color_buffer_float'))throw Error('Float colour targets required');
 const formats=[];
 for(const format of ['R11F_G11F_B10F','RGBA16F']) {
  const half=format==='RGBA16F';
  const target=new WebGLArrayRenderTarget(4,4,3,{format:half?THREE.RGBAFormat:THREE.RGBFormat,type:half?THREE.HalfFloatType:THREE.UnsignedInt101111Type,internalFormat:format,minFilter:THREE.LinearMipmapNearestFilter,magFilter:THREE.LinearFilter,depthBuffer:false,generateMipmaps:false});
  target.texture.mipmaps=[4,2,1].map(size=>({width:size,height:size}));
  const cache=new WebGLArrayRenderTarget(4,4,3,{format:THREE.RedFormat,type:THREE.UnsignedByteType,internalFormat:'R8',minFilter:THREE.NearestFilter,magFilter:THREE.NearestFilter,depthBuffer:false,generateMipmaps:false});
  renderer.initRenderTarget(target);renderer.initRenderTarget(cache);
  const levels=[4,2,1].map((size,level)=>Array.from({length:3},(_,layer)=>half?Uint16Array.from({length:size*size*4},(_,i)=>[0,1,0x3ff,0x400,0x3800,0x3c00,0x7bff,0x8000,0xbc00][(i+layer+level)%9]):Uint32Array.from({length:size*size},(_,i)=>pack111110((i+1)/8,layer+.5,2**(-14-level)))));
  gl.pixelStorei(gl.UNPACK_ALIGNMENT,1);
  gl.bindTexture(gl.TEXTURE_2D_ARRAY,renderer.properties.get(target.texture).__webglTexture);
  levels.forEach((layers,level)=>layers.forEach((data,layer)=>gl.texSubImage3D(gl.TEXTURE_2D_ARRAY,level,0,0,layer,4>>level,4>>level,1,half?gl.RGBA:gl.RGB,half?gl.HALF_FLOAT:gl.UNSIGNED_INT_10F_11F_11F_REV,data)));
  const bytes=Array.from({length:3},(_,layer)=>Uint8Array.from({length:16},(_,i)=>(i*19+layer*83)%256));
  gl.bindTexture(gl.TEXTURE_2D_ARRAY,renderer.properties.get(cache.texture).__webglTexture);
  bytes.forEach((data,layer)=>gl.texSubImage3D(gl.TEXTURE_2D_ARRAY,0,0,0,layer,4,4,1,gl.RED,gl.UNSIGNED_BYTE,data));
  gl.bindTexture(gl.TEXTURE_2D_ARRAY,null);renderer.resetState();
  const h=makePlaceUniformsGroup(32),v=x=>({value:new THREE.Vector3(...x)}),uniforms={bakedPlaceCount:{value:3},bakedSunDir:v([0,1,0]),bakedSunRgb:v([1,2,3]),bakedSkyFillLum:v([.1,.2,.3])};
  ['Centre','Min','Max','Avg'].forEach((name,i)=>uniforms['bakedPlace'+name]=h.group.uniforms[i]);
  const palette={up:[1,2,3],side:[.5,1,1.5],down:[0,0,0]},look={sky:[0,0,0],palettes:{hemi:palette,env:palette},bounce:{direction:[0,1,0],rgb:[1,2,3]}};
  const source={renderer,scene:new THREE.Scene(),baked:'a'.repeat(32),look,lamps:[],time:null,day:{cookSource:()=>({cache,current:{sun:{direction:[0,1,0],rgb:[1,2,3]}}})},reflections:{texture:target.texture,tableCapacity:32,uniforms,stats:()=>({size:4,maxLod:2,format})}};
  const scene={version:2,views:[{name:'test',camera:{position:[0,1,3],target:[0,0,0],up:[0,1,0],fov:40,near:.1,far:100},limits:{}}],geometries:[],textures:[],materials:[],draws:[],bindings:{},light:{},report:[{draws:0,triangles:0,left:[]}]},packer=createPacker();
  await writeCookedLight({scene,packer,source,pause:async()=>{}});
  const finished=await unpackPack(await packer.finish(scene,{baked:source.baked,round:1})),saved=JSON.parse(new TextDecoder().decode(finished.files.get(finished.cook.scene))),options={files:finished.files,readArray};
  const rebuilt=rebuildReflections(saved.light,options),sun=rebuildSun(saved.light,options);
  uploadReflections(renderer,rebuilt);renderer.initTexture(sun.texture);
  for(let level=0;level<3;level++)for(let layer=0;layer<3;layer++) {
   equal(readLightLayer(renderer,rebuilt.texture,4>>level,layer,level,format),levels[level][layer]);
   equal(readLightLayer(renderer,target.texture,4>>level,layer,level,format),levels[level][layer]);
  }
  for(let layer=0;layer<3;layer++)equal(readLightLayer(renderer,sun.texture,4,layer,0,'R8'),bytes[layer]);
  formats.push(format);sun.dispose();rebuilt.dispose();target.dispose();cache.dispose();h.release();
 }
 renderer.dispose();window.result={ok:true,formats};
} catch(error) {window.result={ok:false,error:error.stack};}
"""
HTML = '<script type="importmap">{"imports":{"three":"/static/vendor/three-r187/three.module.js"}}</script><script type="module">' + SCRIPT + '</script>'


def syntax_check():
    with tempfile.TemporaryDirectory(prefix='cooked-light-syntax-') as directory:
        path = Path(directory) / 'gpu.mjs'
        path.write_text(SCRIPT, encoding='utf-8')
        subprocess.run([shutil.which('node'), '--check', str(path)], check=True)
    print('PASS WebGL2 light test syntax (browser not started)')


def run_gpu():
    from playwright.sync_api import sync_playwright

    class Handler(http.server.SimpleHTTPRequestHandler):
        def do_GET(self):
            if self.path == '/cooked-light-test':
                data = HTML.encode()
                self.send_response(200)
                self.send_header('Content-Type', 'text/html')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            else:
                super().do_GET()

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Handler, directory=str(ROOT)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=['--use-angle=d3d11', '--enable-gpu', '--ignore-gpu-blocklist'])
            page = browser.new_page()
            # A module that cannot load never sets window.result: report it instead of waiting.
            page.add_init_script("addEventListener('error', e => { window.result ??= {ok: false, error: e.message || 'script did not load'}; }, true)")
            page.goto(f'http://127.0.0.1:{server.server_port}/cooked-light-test')
            page.wait_for_function('window.result !== undefined', timeout=90000)
            result = page.evaluate('window.result')
            browser.close()
            assert result['ok'], result
            print('PASS WebGL2 light bits', json.dumps(result))
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == '__main__':
    import sys
    syntax_check()
    if '--syntax-only' not in sys.argv:
        run_gpu()
