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
from test_twin_cooked_viewer_js import FIXTURE

SCRIPT = r"""
import * as THREE from '/static/vendor/three-r187/three.module.js';
import {installLoadWorker} from '/static/twin/cooked/load_worker.js';
import {mountCooked} from '/static/twin/cooked/viewer.js';
import {configureHouseRenderer} from '/static/twin/renderer_settings.js';
import {createLightSum} from '/static/twin/baked/sum.js';
import {createTileStore} from '/static/twin/baked/tile_store.js';
import {applySum,rebuildLamps} from '/static/twin/cooked/light.js';
const file=p=>'/'+p,baked=n=>import('/static/twin/baked/'+n+'.js');
""" + FIXTURE + r"""
try {
 // A deterministic tile endpoint double: both live and cooked use the real sum.
 window.Worker=class {
  constructor(url) {
   if(String(url).includes('load_worker.js')) {
    this.scope={postMessage:(data,transfer)=>{const moved=structuredClone(data,{transfer});queueMicrotask(()=>this.onmessage?.({data:moved}));}};
    installLoadWorker(this.scope,{fetch:url=>request(new URL(url).pathname.slice(1))});
   }
  }
  postMessage(m){if(this.scope){queueMicrotask(()=>this.scope.onmessage({data:m}));return;}if(m.type!=='tiles')return;const pixels=new Uint8Array(Math.ceil(m.requests.length/32)*64*2048*4).fill(255);
   queueMicrotask(()=>this.onmessage?.({data:{id:m.id,pixels,failed:[]}}));}
  terminate(){this.scope?.onmessage({data:{type:'cancel'}});}
 };
 const live=new THREE.WebGLRenderer({antialias:true});configureHouseRenderer(live);live.setSize(128,128);
 const store=createTileStore({key,layers:manifest.layers,base:location.origin+'/'});
 const sum=createLightSum({renderer:live,manifest,store});
 const f=await fixture(live,sum,true);applySum(f.scene.light,sum);const lamps=rebuildLamps(f.scene.light,{sum,diffusers:f.referenceDiffusers});
 const settle=async s=>{const end=performance.now()+30000;while(!s.settled){s.step({still:true});if(performance.now()>end)throw Error('sum timeout');await new Promise(r=>setTimeout(r,16));}};
 await settle(sum);
 const el=document.createElement('div');el.style.cssText='width:128px;height:128px';document.body.append(el);
 const request=async path=>path==='api/house/cooked'?Response.json(f.packed.cook):path.startsWith('api/house/baked/')?Response.json(manifest):new Response(f.packed.files.get(path.split('/').at(-1)));
 const cooked=mountCooked(el,{api:request,base:location.origin+'/'});await cooked.ready;
 const pixels=r=>{const data=new Uint8Array(128*128*4);r.getContext().readPixels(0,0,128,128,r.getContext().RGBA,r.getContext().UNSIGNED_BYTE,data);return data;};
 const compare=async()=>{
  const a=new THREE.PerspectiveCamera();a.aspect=1;
  for(let i=0;i<f.views.length;i++){
   const v=f.views[i];v.show();a.position.fromArray(v.camera.position);a.up.fromArray(v.camera.up);a.fov=v.camera.fov;a.near=v.camera.near;a.far=v.camera.far;a.lookAt(new THREE.Vector3(...v.camera.target));a.updateProjectionMatrix();
   live.render(f.host,a);const expected=pixels(live);cooked.go(v.name,{immediate:true});cooked.render();
   await new Promise(requestAnimationFrame);const got=pixels(cooked.renderer);
   if(got.some((value,j)=>value!==expected[j]))throw Error('Pixels differ in '+v.name);
  }
 };
 // Measure linked GPU programs, as well as the CPU builder-key gate.
 const added=f.host.children.filter(m=>['clear pane','frozen stone','lamp diffuser'].includes(m.name));
 const programCamera=new THREE.PerspectiveCamera(38,1,.1,100);programCamera.position.set(0,0,4);
 added.forEach(m=>m.visible=false);live.render(f.host,programCamera);const basePrograms=live.info.programs.length;
 added.forEach(m=>m.visible=true);live.render(f.host,programCamera);
 if(live.info.programs.length-basePrograms>3)throw Error('Low pieces added more than three GPU programs');
 const warmed=cooked.stats();
 if(!f.scene.draws.some(d=>d.diffusers?.length))throw Error('Missing saved diffuser');
 if(!f.scene.materials.some(m=>m.options.rich==='glass'))throw Error('Missing saved pane');
 if(!f.scene.materials.some(m=>m.type==='low'&&m.params.vertexColors))throw Error('Missing vertex-lit piece');
 await compare();
 const swapped=cooked.stats();
 for(const name of ['programs','geometries','textures','bufferBytes'])if(warmed[name]!==swapped[name])throw Error('View allocated '+name);
 for(const change of [{id:'lamp',on:false},{id:'lamp',on:true,rgb:[.2,.7,1]}]){
  lamps.setLamps([change]);cooked.setLamps([change]);await settle(sum);
  const end=performance.now()+30000;while(!cooked.settled()){if(performance.now()>end)throw Error('cooked lamp timeout');await new Promise(r=>setTimeout(r,16));}
  await compare();
 }
 // Diagnostic variants are compiled before their warm-up. No new linked
 // program may appear while their measured frames draw.
 const {createCookedStages}=await import('/static/twin/cooked/panel_stages.js');
 const enter=createCookedStages(cooked);
 for(const name of ['no-reflections','no-textures']) {
  const undo=[],stage=await enter(name,{defer:f=>undo.push(f)});
  stage.beforeDraw();cooked.renderer.render(cooked.scene,cooked.camera);stage.afterDraw();
  const programs=cooked.renderer.info.programs.length;
  for(let i=0;i<5;i++){stage.frame(i*16);stage.beforeDraw();cooked.renderer.render(cooked.scene,cooked.camera);stage.afterDraw();}
  if(cooked.renderer.info.programs.length!==programs)throw Error(name+' compiled inside the measured window');
  undo.reverse().forEach(f=>f());
 }
 await compare();
 const before=cooked.stats();cooked.dispose();sum.dispose();live.dispose();
 if(cooked.renderer.info.memory.geometries||cooked.renderer.info.memory.textures||cooked.renderer.info.programs.length)throw Error('Cooked GPU resources leaked');
 window.result={ok:true,before};
} catch(error){window.result={ok:false,error:error.stack};}
"""
HTML = '<script type="importmap">{"imports":{"three":"/static/vendor/three-r187/three.module.js","three/addons/":"/static/vendor/three-r187/addons/"}}</script><script type="module">' + SCRIPT + '</script>'


def syntax_check():
    with tempfile.TemporaryDirectory(prefix='cooked-viewer-syntax-') as directory:
        path = Path(directory) / 'gpu.mjs'
        path.write_text(SCRIPT, encoding='utf-8')
        subprocess.run([shutil.which('node'), '--check', str(path)], check=True)
    print('PASS WebGL2 cooked viewer test syntax (browser not started)')


def run_gpu():
    from playwright.sync_api import sync_playwright

    class Handler(http.server.SimpleHTTPRequestHandler):
        def do_GET(self):
            if self.path == '/cooked-viewer-test':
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
            page.goto(f'http://127.0.0.1:{server.server_port}/cooked-viewer-test')
            page.wait_for_function('window.result !== undefined', timeout=90000)
            result = page.evaluate('window.result')
            browser.close()
            assert result['ok'], result
            print('PASS WebGL2 cooked/live pixels', json.dumps(result))
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == '__main__':
    import sys
    syntax_check()
    if '--syntax-only' not in sys.argv:
        run_gpu()
