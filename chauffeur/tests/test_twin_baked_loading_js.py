"""Slow-panel regressions with invented receivers and a deterministic main thread."""
from test_twin_baked_layout_js import run

SLICES = r"""
const {loadingPause} = await import(file('static/twin/loading_budget.js'));
let at=0, delay=2, yields=0, progress=0;
const pause=loadingPause({now:()=>at,wait:async()=>{yields++;at+=delay;},onProgress:()=>progress++});
at=19;await pause();assert.equal(yields,0);
at=20;await pause();assert.equal(yields,1);
at+=19;assert(!pause.due());at++;assert(pause.due());await pause();
delay=100;at+=20;await pause();at+=99;assert(!pause.due());at++;assert(pause.due());await pause();
delay=3000;at+=100;await pause();at+=249;assert(!pause.due());at++;assert(pause.due());await pause();
delay=1;at+=250;await pause();at+=19;assert(!pause.due());at++;assert(pause.due());
assert.equal(progress,yields);
const {budget}=await baked('model_points');const clock=budget(pause);
assert(clock.due());await clock.yield();at+=19;assert(!clock.due());at++;assert(clock.due());
console.log('PASS shared adaptive slices: fast 20 ms, slow 100 ms, capped 250 ms, model budget');
"""

VIEWER = r"""
const {createBakedViewer}=await baked('viewer');
let at=0, seq=0;const timers=new Map();
Object.defineProperty(globalThis,'performance',{value:{now:()=>at},configurable:true});
globalThis.setTimeout=(f,ms)=>{timers.set(++seq,{f,at:at+ms});return seq;};
globalThis.clearTimeout=id=>timers.delete(id);
const flush=async()=>{for(let i=0;i<60;i++)await Promise.resolve();};
async function advance(ms){at+=ms;for(const [id,t] of [...timers])if(t.at<=at){timers.delete(id);t.f();}await flush();}
function harness(){
 const root={}, make=(name,count)=>({name,parent:root,geometry:{attributes:{position:{count,array:[],version:0}}},material:{color:{r:1,g:1,b:1}}});
 const a=make('invented porch',12),b=make('invented roof',24);let meshes=[a,b],hold,fail=false,missing=false,ready=true,dayReady=true,advancing=false,reads=0,points=0,pulse,notify,tiles=0;
 const frames=[],notices=[],visibility=new EventTarget();
 const viewer=createBakedViewer({renderer:{domElement:new EventTarget()},scene:{},camera:()=>null,events:null,visibility,
  status:t=>notices.push(t),wake(){},api:async(path,{signal})=>{if(path.endsWith('points.bin')){points++;return {ok:true,arrayBuffer:async()=>new ArrayBuffer(1)};}
    return {ok:true,json:async()=>({key:'invented-bake',layout:'invented-layout',points:{raw:1},layers:[]})};},
  modules:{drawnBakedReceivers:()=>meshes,validateBaked:x=>x,sourceKey:()=> 'source',releaseBakedAtlas(){},lightSumSupported:()=>true,
   async loadBakedAtlas(node,key,{layoutData,onProgress}){pulse=onProgress;if(!layoutData)reads++;if(hold)await hold;
    const missingNode=missing==='second'?b:a;
    return {layoutData:layoutData??{key},source:'source',matchedVertices:36,missingNodes:missing?[missingNode]:[],missing:missing?[{name:missingNode.name,vertices:missing==='majority'?72:missingNode.geometry.attributes.position.count}]:[]};},loadPoints:async()=>new Map(),
   createTileStore:()=>({dispose(){}}),createLightSum:({onChange})=>{notify=onChange;return {get progress(){return tiles;},get settled(){return ready;},problems:[],step(){if(advancing)tiles++;return !ready;},dispose(){}};},
   createDaylight:()=>({step(){return !dayReady;},get ready(){return dayReady;},get settled(){return dayReady;},dispose(){}}),createBakedGlow:()=>({setLamps(){},dispose(){}}),
   createReflections:()=>({apply(){},step:()=>false,dispose(){}}),daylightLook:()=>({apply(){}}),
   createBakedFrame:()=>{const frame={shown:false,async apply(){if(fail)throw Error('invented failure');},hasState:()=>true,
    setPresented(v){this.shown=v;},setLight(){},beforeRender(){},dispose(){this.shown=false;}};frames.push(frame);return frame;}}});
 viewer.light({look:{}});
 const tick=async()=>{viewer.step({still:true});viewer.beforeRender();await flush();};
 return {viewer,a,b,root,frames,notices,visibility,tick,get reads(){return reads;},get points(){return points;},
  pulse:()=>pulse(),tile(){tiles++;notify();},set hold(v){hold=v;},set fail(v){fail=v;},set missing(v){missing=v;},set ready(v){ready=v;},set dayReady(v){dayReady=v;},set advancing(v){advancing=v;},set meshes(v){meshes=v;}};
}
// Finished slices keep a ten-minute CPU load alive; a hung read fails at 120 s.
h=harness();h.hold=new Promise(r=>release=r);const loading=h.viewer.rebuild({root:h.root,plan:{}});await flush();
for(let i=0;i<10;i++){await advance(60000);h.pulse();assert.equal(h.viewer.status().state,'loading');}
release();await loading;await h.tick();assert.equal(h.viewer.status().state,'ready');h.viewer.dispose();
h=harness();h.hold=new Promise(r=>release=r);const hung=h.viewer.rebuild({root:h.root,plan:{}});await flush();
await advance(119999);assert.equal(h.viewer.status().state,'loading');await advance(1);assert.equal(h.viewer.status().step,'failed');
release();await hung;h.viewer.dispose();
// First light has the same inactivity rule even at three seconds per frame.
h=harness();h.ready=false;await h.viewer.rebuild({root:h.root,plan:{}});await advance(120000);
assert.equal(h.viewer.status().step,'failed');h.viewer.dispose();
h=harness();h.ready=false;h.advancing=true;await h.viewer.rebuild({root:h.root,plan:{}});
for(let i=0;i<200;i++){await advance(3000);await h.tick();assert.equal(h.viewer.status().state,'loading');}
h.ready=true;await h.tick();assert.equal(h.viewer.status().state,'ready');h.viewer.dispose();
// Completed tile reads count even when no animation frame runs between them.
h=harness();h.ready=false;await h.viewer.rebuild({root:h.root,plan:{}});
for(let i=0;i<10;i++){await advance(60000);h.tile();assert.equal(h.viewer.status().state,'loading');}
h.ready=true;await h.tick();assert.equal(h.viewer.status().state,'ready');h.viewer.dispose();
// Lamp progress after the first sum settles cannot hide stuck daylight.
h=harness();h.dayReady=false;await h.viewer.rebuild({root:h.root,plan:{}});await h.tick();
for(let i=0;i<3;i++){await advance(40000);h.tile();await h.tick();}
assert.equal(h.viewer.status().step,'failed');h.viewer.dispose();
// Finish-only differences at the very first presentation are accepted, then refreshed.
h=harness();h.hold=new Promise(r=>release=r);const initial=h.viewer.rebuild({root:h.root,plan:{}});await flush();
h.a.material.map={};release();h.hold=null;await initial;await h.tick();
assert(!h.viewer.needsLowLight);assert(h.frames.some(f=>f.shown));for(let i=0;i<4;i++)await h.tick();
assert.equal(h.viewer.status().pieces,0);assert(!h.notices.some(t=>t.includes('shows Low')));h.viewer.dispose();
// Finishes stay visible during refresh and through failed attempts, without notices.
h=harness();await h.viewer.rebuild({root:h.root,plan:{}});await h.tick();const old=h.frames[0];
let finish;h.hold=new Promise(r=>finish=r);h.a.material.map={};h.viewer.modelsChanged();await h.tick();
assert.equal(h.viewer.status().state,'ready');assert.equal(h.viewer.status().fullLow,false);assert(old.shown);
assert.deepEqual(h.viewer.status().changed,{map:1});assert.equal(h.viewer.status().pieces,1);assert.equal(h.viewer.status().vertices,12);
finish();h.hold=null;await flush();await h.tick();assert(!old.shown);assert(h.frames.at(-1).shown);
assert(!h.notices.some(t=>t.includes('shows Low')));
h.fail=true;h.a.material.alphaMap={};h.viewer.modelsChanged();await h.tick();assert(h.frames.some(f=>f.shown));
await advance(5000);await flush();assert(h.frames.some(f=>f.shown));h.fail=false;await advance(10000);await flush();for(let i=0;i<4;i++)await h.tick();
assert.equal(h.viewer.status().pieces,0);
h.missing=true;h.a.material={};h.viewer.modelsChanged();for(let i=0;i<4;i++)await h.tick();
assert(h.frames.some(f=>f.shown),'an incomplete finish refresh must keep the accepted Baked binding');assert(!h.viewer.needsLowLight);
h.viewer.dispose();
// Shape changes during preparation show all Low, then reuse both decoded inputs.
h=harness();h.hold=new Promise(r=>release=r);const shape=h.viewer.rebuild({root:h.root,plan:{}});await flush();
h.a.geometry.attributes.position.version++;release();h.hold=null;await shape;await h.tick();
assert(h.viewer.status().fullLow);assert.deepEqual(h.viewer.status().changed,{position:1});assert.equal(h.viewer.status().pieces,1);
assert.equal(h.viewer.status().totalPieces,2);assert.equal(h.viewer.status().vertices,12);assert(h.frames.every(f=>!f.shown));
await advance(5000);await h.tick();await h.tick();assert.equal(h.viewer.status().state,'ready');assert.equal(h.reads,1);assert.equal(h.points,1);
// Membership and each field count receivers once, with a union total for gone pieces.
let end;h.hold=new Promise(r=>end=r);h.a.parent={};h.a.material={map:{},alphaMap:{},color:{r:.5,g:.5,b:.5}};
h.meshes=[h.a,{name:'invented gable',parent:h.root,geometry:{attributes:{position:{count:6}}},material:{}}];
h.viewer.modelsChanged();await h.tick();assert.deepEqual(h.viewer.status().changed,{parent:1,material:1,map:1,alphaMap:1,colour:1,gone:1,added:1});
assert.equal(h.viewer.status().pieces,3);assert.equal(h.viewer.status().vertices,42);assert.equal(h.viewer.status().totalPieces,3);
end();h.viewer.dispose();
h=harness();h.a.name=h.b.name='invented shared name';h.missing='second';h.hold=new Promise(r=>release=r);
const duplicateNames=h.viewer.rebuild({root:h.root,plan:{}});await flush();h.a.material.map={};release();h.hold=null;
await duplicateNames;await h.tick();assert.equal(h.viewer.status().pieces,2,'a changed and an unmatched mesh with the same name count separately');
assert.equal(h.viewer.status().vertices,36);assert.deepEqual(h.viewer.status().changed,{map:1});h.viewer.dispose();
// A rejected first attempt also retains decoded inputs, before any active job exists.
h=harness();h.missing='majority';await h.viewer.rebuild({root:h.root,plan:{}});assert(h.viewer.status().fullLow);
h.missing=false;h.a.geometry.attributes.position.version++;h.viewer.modelsChanged();await advance(5000);
for(let i=0;i<4;i++)await h.tick();assert.equal(h.viewer.status().state,'ready');assert.equal(h.reads,1);assert.equal(h.points,1);h.viewer.dispose();
console.log('PASS progress deadlines, quiet finishes, failure retries, shape recovery, CPU reuse and exact counts');
"""

# Keep the independent failures visible: an early progress failure must not hide
# finish, reuse or diagnostic regressions.
_markers = ['// Finished slices', '// Finishes stay visible', '// Shape changes',
            '// Membership', '// A rejected first attempt']
_setup = VIEWER[:VIEWER.index(_markers[0])]
_cases = []
for index, marker in enumerate(_markers):
    begin = VIEWER.index(marker)
    end = VIEWER.index(_markers[index + 1]) if index + 1 < len(_markers) else len(VIEWER)
    before = ''
    if marker == '// Membership':
        before = 'h=harness();await h.viewer.rebuild({root:h.root,plan:{}});await h.tick();\n'
    _cases.append((_setup + 'let h,release;\n' + before + VIEWER[begin:end]))

if __name__ == '__main__':
    failures = []
    scripts = [('slices', SLICES)] + list(zip(
        ['progress and presentation', 'finishes', 'shape reuse', 'counts', 'rejected reuse'], _cases))
    for name, script in scripts:
        try:
            run(script)
            print('PASS ' + name)
        except AssertionError:
            failures.append(name)
    assert not failures, failures
