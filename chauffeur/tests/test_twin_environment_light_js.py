"""PMREM diffuse sampling, RGBE transport and cancellation; then the real shader in a browser."""
import http.server
from pathlib import Path
import socketserver
import sys
import threading

from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const THREE=await import('three');
const module=()=>import(file('static/twin/sky/environment_light.js'));
const flush=async()=>{for(let i=0;i<12;i++)await Promise.resolve();};
function harness() {
 const r=new Renderer(), gl={lost:false,ready:false,fail:false,deleted:0,reads:0,
  PIXEL_PACK_BUFFER:1,PIXEL_PACK_BUFFER_BINDING:2,STREAM_READ:3,RGBA:4,UNSIGNED_BYTE:5,
  SYNC_GPU_COMMANDS_COMPLETE:6,SYNC_FLUSH_COMMANDS_BIT:7,WAIT_FAILED:8,TIMEOUT_EXPIRED:9,
  isContextLost(){return this.lost;},getParameter(){return 'original-pbo';},
  createBuffer:()=>({}),bindBuffer(){},bufferData(){},readPixels(){this.reads++;},
  fenceSync:()=>({}),flush(){},clientWaitSync(){return this.fail?8:this.ready?10:9;},
  deleteSync(){this.deleted++;},deleteBuffer(){this.deleted++;},
  getBufferSubData(_target,_offset,bytes){bytes.set([128,64,32,129,64,32,16,129,32,16,8,129]);}};
 r.getContext=()=>gl;r.draws=[];r.render=function(s){this.draws.push(s.children[0].material);this.info.render.calls++;if(this.fail)throw Error('draw');};
 const env=new THREE.WebGLCubeRenderTarget(16).texture;env.isPMREMTexture=true;env.mipmaps=[{width:16},{width:8},{width:4}];
 return {r,gl,env};
}
const soon=p=>Promise.race([p,new Promise((_,reject)=>setTimeout(()=>reject(Error('promise did not finish')),500))]);
await test('carry uses anchored colour, is reversible, and preserves identity',async()=>{
 const {carryEnvironmentCorrection,applyEnvironmentCorrection}=await module();
 const cpu={top:[1,2,3],bottom:[.2,.3,.4]}, correction={top:[3,2,1],bottom:[2,3,4]};
 for(const w of [0,.5,1]) {
  for(let step=0;step<=100;step++) {
   const t=step<=50?step:100-step, next={top:[1+t*.1,2+t*.02,3+t*.01],bottom:[.2+t*.01,.3,.4]};
   const c=carryEnvironmentCorrection(cpu,next,correction,w,0);
   if(step===100)assert.deepEqual(c,correction);
   assert.deepEqual(carryEnvironmentCorrection(cpu,next,{top:[1,1,1],bottom:[1,1,1]},w,0),{top:[1,1,1],bottom:[1,1,1]});
  }
 }
 const next={top:[3,2,1],bottom:[.4,.3,.2]}, light=applyEnvironmentCorrection(next,carryEnvironmentCorrection(cpu,next,correction,1,0));
 assert.ok(Math.abs(light.top[0]/light.top[2]-1)<1e-12);
 assert(Object.values(carryEnvironmentCorrection({top:[0,0,0],bottom:[0,0,0]},next,correction,1,1)).flat().every(Number.isFinite));
});
await test('clear hours force identity; cloudy identity has hysteresis',async()=>{
 const {environmentCorrection,correctionChanged}=await module();
 const cpu={top:[1,1,1],bottom:[1,1,1]},id={top:[1,1,1],bottom:[1,1,1]};
 for(const hour of [2,4,8,60])for(const scale of [.9,1.1])assert.deepEqual(environmentCorrection(cpu,{top:[scale,scale,scale],bottom:[scale,scale,scale]},id,true),id);
 let prev=environmentCorrection(cpu,{top:[1.2,1.2,1.2],bottom:[1.2,1.2,1.2]},id),changes=0;
 for(let i=0;i<20;i++) {const v=1+(i%2?.045:.039),next=environmentCorrection(cpu,{top:[v,v,v],bottom:[v,v,v]},prev);if(correctionChanged(cpu,prev,next)){changes++;prev=next;}}
 assert(changes<=1);
});
await test('clear weather metadata changes preserve identity only between two clear skies',async()=>{
 const {carryEnvironmentCorrection,applyEnvironmentCorrection}=await module();
 const cpu={top:[1,2,3],bottom:[.2,.3,.4]},next={top:[1.1,2.3,3.5],bottom:[.3,.4,.5]},id={top:[1,1,1],bottom:[1,1,1]};
 assert.deepEqual(carryEnvironmentCorrection(cpu,next,id,0,0,true,true),id);
 for(const [cloud,fog,wasClear] of [[1,0,true],[0,1,true],[0,0,false]]){
  const c=carryEnvironmentCorrection(cpu,next,id,cloud,fog,true,wasClear);
  assert.notDeepEqual(c,id);assert.deepEqual(applyEnvironmentCorrection(next,c),cpu);
 }
});
await test('errors from drawing between pass and poll are drained before the read',async()=>{
 const {createEnvironmentLight}=await module(),{r,gl,env}=harness();let errors=[],calls=0;
 gl.getError=()=>{calls++;return errors.shift()||0;};gl.ready=true;
 const pass=createEnvironmentLight(r),p=pass.measure(env);errors=[1282,1280,0];
 assert((await soon(p))?.top,'unrelated intervening errors must not discard good pixels');
 assert(calls>=6);pass.dispose();
});
await test('poll error drain is bounded on a broken context',async()=>{
 const {createEnvironmentLight}=await module(),{r,gl,env}=harness();gl.ready=true;
 const pass=createEnvironmentLight(r),p=pass.measure(env);let calls=0;gl.getError=()=>{calls++;return 1282;};
 assert.equal(await soon(p),null);assert(calls>=16&&calls<=17,'bounded drain plus the read error check');pass.dispose();
});
for(const first of [true,false])await test('real sampler restores in either listener order '+first,async()=>{
 const {createEnvironmentLight}=await module(),{r,gl,env}=harness();let pass,p;
 const request=()=>{p=pass.measure(env);};
 if(first)r.domElement.addEventListener('webglcontextrestored',request);
 pass=createEnvironmentLight(r);
 if(!first)r.domElement.addEventListener('webglcontextrestored',request);
 gl.lost=true;r.domElement.dispatchEvent(new Event('webglcontextlost'));
 gl.lost=false;gl.ready=true;r.domElement.dispatchEvent(new Event('webglcontextrestored'));
 assert((await soon(p))?.top);pass.dispose();
});
await test('stale GL error is drained before sampling and target state restores last',async()=>{
 const {createEnvironmentLight}=await module(),{r,gl,env}=harness();gl.ready=true;let errors=[1282,0];gl.getError=()=>errors.shift()||0;
 const original=r.setRenderTarget.bind(r),target=new THREE.WebGLRenderTarget(4,4);
 r.setRenderTarget=(t,...args)=>{original(t,...args);if(t===target){r.boundViewport='target';}};
 const viewport=r.setViewport.bind(r);r.setViewport=(...args)=>{viewport(...args);r.boundViewport='canvas';};
 r.setRenderTarget(target);const pass=createEnvironmentLight(r),p=pass.measure(env);
 assert.equal(r.boundViewport,'target');assert((await soon(p))?.top);pass.dispose();
});
await test('RGBE black and .0005 to 100 round trip',async()=>{
 const {encodeRGBE,decodeRGBE}=await module();
 for(const value of [0,.0005,.001,.1,1,10,100]) {
  const rgb=[value,value*.5,value*.25],round=decodeRGBE(encodeRGBE(rgb));
  round.forEach((v,i)=>assert.ok(Math.abs(v-rgb[i])<=Math.max(1e-12,value*.008)));
 }
});
await test('clear correction is exactly identity; cloudy equals measured; night is finite',async()=>{
 const {environmentCorrection,applyEnvironmentCorrection}=await module();
 const cpu={top:[.1,.2,.3],bottom:[.02,.03,.04]},clear={top:[.102,.198,.306],bottom:[.0204,.0294,.0408]};
 assert.deepEqual(applyEnvironmentCorrection(cpu,environmentCorrection(cpu,clear)),cpu);
 const measured={top:[.35,.34,.33],bottom:[.1,.12,.13],side:[.2,.2,.2]};
 const lit=applyEnvironmentCorrection(cpu,environmentCorrection(cpu,measured));
 for(const h of ['top','bottom'])lit[h].forEach((v,i)=>assert.ok(Math.abs(v-measured[h][i])<1e-12));
 assert(!('side' in lit));
 // Real numbers of a clear midday sky: red is 7% off, 2% of the hemisphere's light.
 const day={top:[.0864,.1546,.2859],bottom:[.491,.514,.331]};
 assert.deepEqual(applyEnvironmentCorrection(day,environmentCorrection(day,{top:[.0922,.1608,.2902],bottom:[.490,.514,.333]})),day);
 const tiny={top:[0,1e-30,1e-9],bottom:[0,0,0]};
 const night=applyEnvironmentCorrection(tiny,environmentCorrection(tiny,measured));
 assert(Object.values(night).flat().every(v=>Number.isFinite(v)&&v>=0));
});
await test('correction threshold ignores stable cloudy minute samples and null',async()=>{
 const {environmentCorrection,correctionChanged}=await module();
 const cpu={top:[.1,.2,.3],bottom:[.02,.03,.04]},m={top:[.35,.34,.33],bottom:[.1,.12,.13]};
 const first=environmentCorrection(cpu,m);
 assert(correctionChanged(cpu,{top:[1,1,1],bottom:[1,1,1]},first));
 for(let minute=0;minute<10;minute++)assert(!correctionChanged(cpu,first,environmentCorrection(cpu,{top:m.top.map(v=>v*1.01),bottom:m.bottom})));
 assert.deepEqual(environmentCorrection(cpu,null,first),first);
});
await test('samples the PMREM at its last mip; async bytes and full state restored',async()=>{
 const {createEnvironmentLight}=await module(),{r,gl,env}=harness();
 const target=new THREE.WebGLRenderTarget(4,4);r.setRenderTarget(target,3,2);r.xr.enabled=true;r.autoClear=false;
 r.setViewport(2,3,4,5);r.setScissor(3,4,5,6);r.setScissorTest(true);const info={...r.info.render};
 const pass=createEnvironmentLight(r),p=pass.measure(env,[1,0,0]);
 assert.equal(r.draws.length,1);const mat=r.draws[0];
 assert(!mat.fragmentShader.includes('#include'),'the viewer rewrites shared chunks');
 assert.equal(mat.defines.ENVMAP_MAX_LOD,'2.0');
 assert.equal(r.target,target);assert.equal(r.face,3);assert.equal(r.mip,2);assert(r.xr.enabled);assert.equal(r.autoClear,false);
 assert.deepEqual(r.viewport.toArray(),[2,3,4,5]);assert.deepEqual(r.scissor.toArray(),[3,4,5,6]);assert(r.scissorTest);assert.deepEqual(r.info.render,info);
 let done=false;p.then(()=>done=true);await flush();assert(!done,'fence is not ready');
 gl.ready=true;const result=await soon(p);assert(result.top[0]>0);assert(result.side[0]>0);assert.equal(gl.reads,1);assert.equal(gl.deleted,2);pass.dispose();
});
await test('throwing draw restores renderer state and returns null without retry',async()=>{
 const {createEnvironmentLight}=await module(),{r,env}=harness();r.fail=true;
 r.setViewport(1,2,3,4);r.setScissor(4,3,2,1);r.setScissorTest(true);r.autoClear=false;r.xr.enabled=true;
 const target={};r.setRenderTarget(target,2,1);const info={...r.info.render},pass=createEnvironmentLight(r);
 assert.equal(await pass.measure(env),null);assert.equal(r.target,target);assert.equal(r.face,2);assert.equal(r.mip,1);
 assert.equal(r.autoClear,false);assert(r.xr.enabled);assert(r.scissorTest);assert.deepEqual(r.viewport.toArray(),[1,2,3,4]);assert.deepEqual(r.scissor.toArray(),[4,3,2,1]);assert.deepEqual(r.info.render,info);
 await flush();assert.equal(r.draws.length,1);pass.dispose();
});
await test('one flight replaces waiting request and drops old result',async()=>{
 const {createEnvironmentLight}=await module(),{r,gl,env}=harness(),pass=createEnvironmentLight(r);
 const first=pass.measure(env),second=pass.measure(env),third=pass.measure(env);
 assert.equal(await soon(first),null);assert.equal(await soon(second),null);assert.equal(r.draws.length,1);
 gl.ready=true;assert((await soon(third)).top);assert.equal(r.draws.length,2);pass.dispose();
});
for(const reason of ['dispose','context loss','failed read'])await test('late result after '+reason+' is null without rejection',async()=>{
 const {createEnvironmentLight}=await module(),{r,gl,env}=harness(),pass=createEnvironmentLight(r);
 const p=pass.measure(env);
 if(reason==='dispose')pass.dispose();
 if(reason==='context loss'){gl.lost=true;r.domElement.dispatchEvent(new Event('webglcontextlost'));}
 if(reason==='failed read')gl.fail=true;
 assert.equal(await soon(p),null);gl.ready=true;await new Promise(resolve=>setTimeout(resolve,20));assert.equal(r.draws.length,1);pass.dispose();
});
await test('a GPU copy error keeps the last fill instead of returning black',async()=>{
 const {createEnvironmentLight}=await module(),{r,gl,env}=harness(),pass=createEnvironmentLight(r);
 gl.ready=true;gl.getError=()=>0;
 gl.getBufferSubData=()=>{gl.getError=()=>1282;};
 assert.equal(await soon(pass.measure(env)),null);pass.dispose();
});
await test('a fence that never signals is bounded and its promise ends',async()=>{
 const {createEnvironmentLight}=await module(),{r,env}=harness(),pass=createEnvironmentLight(r);
 const originalSet=setTimeout,originalClear=clearTimeout,timers=new Map();let serial=0;
 globalThis.setTimeout=fn=>{timers.set(++serial,fn);return serial;};globalThis.clearTimeout=id=>timers.delete(id);
 try {
  let result='pending';pass.measure(env).then(value=>result=value);
  for(let i=0;i<300&&timers.size;i++){const [id,fn]=timers.entries().next().value;timers.delete(id);fn();}
  await flush();assert.equal(result,null);assert.equal(timers.size,0);
 } finally {pass.dispose();globalThis.setTimeout=originalSet;globalThis.clearTimeout=originalClear;}
});
await test('lost context without a DOM event also ends the pending promise',async()=>{
 const {createEnvironmentLight}=await module(),{r,gl,env}=harness(),pass=createEnvironmentLight(r);
 const p=pass.measure(env);gl.lost=true;assert.equal(await soon(p),null);pass.dispose();
});
finish();
"""

GPU_HTML = r"""<!doctype html><html><head><script type="importmap">{"imports":{"three":"./vendor/three-r187/three.module.js"}}</script></head><body><script type="module">
import * as THREE from 'three';
import {createEnvironmentLight} from './twin/sky/environment_light.js';
import {sampleSkyIrradiance, createSky} from './twin/sky/atmosphere.js';
window.runGpuTests = async () => {
    // The viewer's weather and cloud code add varyings to this chunk before anything is drawn.
    THREE.ShaderChunk.common += '\nvarying vec3 vWeatherWorld;\n';
    const renderer = new THREE.WebGLRenderer(), pmrem = new THREE.PMREMGenerator(renderer), out = {};
    const pass = createEnvironmentLight(renderer), programs = [];
    renderer.debug.onShaderError = (gl, program, vertex, fragment) => programs.push([gl.getProgramInfoLog(program), gl.getShaderInfoLog(vertex), gl.getShaderInfoLog(fragment)].join('|'));
    // What a white matt surface facing a direction is lit with, drawn by three itself.
    const target = new THREE.WebGLRenderTarget(4, 4, {type: THREE.FloatType});
    async function matt(environment, direction) {
        const scene = new THREE.Scene(); scene.environment = environment;
        const mesh = new THREE.Mesh(new THREE.PlaneGeometry(4, 4), new THREE.MeshLambertMaterial({color: 0xffffff}));
        mesh.lookAt(new THREE.Vector3(...direction)); scene.add(mesh);
        const camera = new THREE.PerspectiveCamera(20, 1, .1, 10);
        camera.position.set(...direction).multiplyScalar(2); camera.up.set(1, 0, 0); camera.lookAt(0, 0, 0);
        renderer.setRenderTarget(target); renderer.render(scene, camera); renderer.setRenderTarget(null);
        const px = new Float32Array(4); await renderer.readRenderTargetPixelsAsync(target, 1, 1, 1, 1, px);
        mesh.geometry.dispose(); mesh.material.dispose(); return [...px.slice(0, 3)];
    }
    const room = new THREE.Scene();
    room.add(new THREE.Mesh(new THREE.BoxGeometry(10, 10, 10), new THREE.ShaderMaterial({side: THREE.BackSide,
        vertexShader: 'varying vec3 d; void main(){ d = position; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
        fragmentShader: 'varying vec3 d; void main(){ vec3 n = normalize(d); gl_FragColor = vec4(n.y > 0.0 ? vec3(3.0, 1.5, 0.75) : vec3(0.02, 0.04, 0.08), 1.0); gl_FragColor.rgb += max(0.0, n.x) * 0.5; }'})));
    const lot = pmrem.fromScene(room);
    out.lot = {got: await pass.measure(lot.texture, [1, 0, 0]), want: {top: await matt(lot.texture, [0, 1, 0]), bottom: await matt(lot.texture, [0, -1, 0]), side: await matt(lot.texture, [1, 0, 0])}};
    // A clear sky at midday: measured and calculated light must agree, or a clear day would change.
    const sunDir = [.3, .9, .316], sky = createSky(renderer, {tier: 'low'}), state = {sunDir, moonDir: [0, -1, 0], moonFraction: 0, overcast: 0, fog: 0};
    sky.update({...state, force: true});
    out.sky = {got: await pass.measure(sky.environment, [-.3, 0, -.316]), want: sampleSkyIrradiance(state)};
    out.programs = programs; out.glError = renderer.getContext().getError();
    pass.dispose(); return out;
};
</script></body></html>
"""


def run_gpu():
    from playwright.sync_api import sync_playwright
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(ROOT / 'static'), **kwargs)

        def do_GET(self):
            if self.path != '/test_environment.html':
                return super().do_GET()
            data = GPU_HTML.encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    with socketserver.ThreadingTCPServer(('127.0.0.1', 0), Handler) as httpd:
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(args=['--use-angle=d3d11', '--enable-gpu', '--ignore-gpu-blocklist'])
                page = browser.new_page()
                errors = []
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.goto(f'http://127.0.0.1:{httpd.server_address[1]}/test_environment.html')
                page.wait_for_function('() => window.runGpuTests', timeout=30000)
                res = page.evaluate('window.runGpuTests()')
                browser.close()
        finally:
            httpd.shutdown()
    print('GPU', res)
    assert not errors, errors
    assert not res['programs'], res['programs']
    assert res['glError'] == 0, res
    for name, sides, limit in (('lot', ('top', 'bottom', 'side'), .02), ('sky', ('top', 'bottom'), .04)):
        for side in sides:
            peak = max(res[name]['want'][side])
            for got, want in zip(res[name]['got'][side], res[name]['want'][side]):
                assert abs(got - want) <= limit * peak, (name, side, res[name])
    print('PASS real shader: matches a matt surface lit by three, and the calculated clear sky')


if __name__ == '__main__':
    code, out = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(out)
    if code:
        sys.exit(code)
    run_gpu()
