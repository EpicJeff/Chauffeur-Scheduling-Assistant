"""Run the Baked viewer's load and presentation lifecycle without a browser."""
import sys
from base64 import b64encode

from test_twin_baked_layout_js import ROOT, run
from test_twin_baked_sum_js import SCRIPT as SUM_SCRIPT
from twin_editor_dom import PRELUDE, run_node

NEIGHBOURHOOD = r"""
const THREE=await import('three');
const {buildYard}=await import(file('static/twin/twin_yard.js'));
const {defaultStage}=await import(file('static/twin/stage_settings.js'));
const {drawnBakedReceivers}=await import(file('static/twin/baked/layout.js'));
const {createBakedViewer}=await import(file('static/twin/baked/viewer.js'));
const {disposeObject}=await import(file('static/twin/twin_library.js'));
const plan={buildings:[],materials:{},site:{lot:[[-10,-10],[10,-10],[10,10],[-10,10]],
 hardscape:[{kind:'patio',polygon:[[0,0],[4,0],[4,4],[0,4]],material:'paving'}],
 fence:[{id:'f',polyline:[[-5,0],[-5,5]],height:3}],
 pool:{polygon:[[5,5],[8,5],[8,8],[5,8]],depth:4}}},scene=new THREE.Scene(),root=new THREE.Group();scene.add(root);
const build=async on=>(await buildYard(plan,{materials:{}},'low',{viewing:true,bakedHouse:true,bakedPlantCards:true,
 stage:{...defaultStage(plan,null,31.3),neighbourhood:on}})).group;
const yard=await build(false);root.add(yard);let bindings=0;
const viewer=createBakedViewer({renderer:{domElement:new EventTarget()},scene,camera:()=>null,status(){},wake(){},
 api:async()=>Response.json({key:'same',layout:'same',layers:[]}),modules:{
  validateBaked:m=>m,sourceKey:()=> 'same',lightSumSupported:()=>true,
  loadBakedAtlas:async()=>{bindings++;return {matchedVertices:1,missing:[],source:'same',layoutData:{}};},releaseBakedAtlas(){},
  createTileStore:()=>({dispose(){}}),createDaylight:()=>({ready:true,settled:true,dispose(){}}),
  createLightSum:()=>({settled:true,problems:[],step(){},dispose(){}}),
  createBakedGlow:()=>({setLamps(){},dispose(){}}),createReflections:()=>({apply(){},step(){},dispose(){}}),
  createBakedFrame:()=>({async apply(){},hasState:()=>true,sourceNodes:()=>drawnBakedReceivers(root),setPresented(){},setLight(){},beforeRender(){},dispose(){}}),
  daylightLook:()=>({apply(){}})
 }});
try{
 viewer.light({look:{}});await viewer.rebuild({root,plan});
 const settle=async()=>{for(let i=0;i<5;i++){viewer.step({still:true});await new Promise(r=>setTimeout(r,0));}};
 await settle();assert(viewer.displayed&&!viewer.needsLowLight);const initialBindings=bindings;
 const receivers=drawnBakedReceivers(root),parents=receivers.map(m=>m.parent);
 for(const on of [true,false,true]){
  yard.userData.showNeighbourhood(on);
  viewer.modelsChanged();viewer.step({still:true});
  assert.equal(viewer.status().reason,undefined,'neighbourhood arrival does not report receivers-changed');
  assert.equal(viewer.status().fullLow,false,'Baked never drops to Low');
  assert.equal(viewer.needsLowLight,false);assert.equal(viewer.displayed,true);
  assert.deepEqual(drawnBakedReceivers(root),receivers);assert.deepEqual(receivers.map(m=>m.parent),parents);
  await settle();assert.equal(bindings,initialBindings,'no atlas rebind for scenery');
 }
 console.log('PASS bound Baked survives neighbourhood arrival, removal and return without rebinding');
}finally{viewer.dispose();disposeObject(root);}
"""


SCRIPT = r"""
const {createBakedViewer, bakedStatus} = await baked('viewer');
const {Vector3} = await import(file('static/vendor/three-r187/three.module.js'));
const {viewerQuality, pickTier} = await import(file('static/twin/twin_tiers.js'));
const search = value => new URLSearchParams(value);
const {isWeakChip, reflectionPlaceLimit} = await import(file('static/twin/twin_tiers.js'));
const chip = name => ({getExtension:()=>({UNMASKED_RENDERER_WEBGL:1}),getParameter:()=>name});
const strong=chip('Desktop GPU'), weak=chip('V3D 7.1');
assert(isWeakChip(weak,8));assert(isWeakChip(chip('VideoCore VI'),16));
assert(isWeakChip(strong,4));assert(!isWeakChip(strong,8));
assert.equal(pickTier(search(''),weak),'low');
assert.equal(reflectionPlaceLimit(search(''),weak),3);
assert.equal(reflectionPlaceLimit(search('reflections=panel'),strong),3);
assert.equal(reflectionPlaceLimit(search('reflections=full'),weak),Infinity);
assert.equal(reflectionPlaceLimit(search(''),strong),Infinity);
assert(!isWeakChip(strong,5));
assert.equal(pickTier(search('tier=high'),weak),'high','explicit quality keeps precedence');
assert.equal(pickTier(search('reflections=full'),weak),'low','reflection override does not change automatic quality');
const navigatorBefore=Object.getOwnPropertyDescriptor(globalThis,'navigator');
try {
    Object.defineProperty(globalThis,'navigator',{value:{hardwareConcurrency:4},configurable:true});
    assert.equal(pickTier(search(''),strong),'low');
    assert.equal(reflectionPlaceLimit(search(''),strong),3);
} finally {
    if(navigatorBefore)Object.defineProperty(globalThis,'navigator',navigatorBefore);
    else delete globalThis.navigator;
}
assert.equal(viewerQuality(search('tier=low'), 'baked'), 'low');
assert.equal(viewerQuality(search('tier=baked'), 'low'), 'baked');
assert.equal(viewerQuality(search(''), 'baked'), 'baked');
assert.equal(viewerQuality(search(''), 'bogus'), null);
assert.notEqual(pickTier(search('tier=baked')), 'baked');

const calls = [], messages = [], events = new EventTarget(), root = {name: 'house'};
const receiver = () => ({geometry:{attributes:{position:{}}}});
let meshes = [receiver()], layoutReads = 0, steps = 0, advancing = false, recovered = false;
const faults = {};
let hidden = true, complete = false, allowBaked = true, lampRGB, outstanding = 0, clock = 0, manifestKey = 'key';
Object.defineProperty(globalThis, 'performance', {value: {now: () => clock}, configurable: true});
const visibility = new EventTarget();
const retryTimers = new Map(), actualSet = globalThis.setTimeout, actualClear = globalThis.clearTimeout;
globalThis.setTimeout = (fn, delay, ...args) => {
    if (delay < 5000) return actualSet(fn, delay, ...args);
    const id = Symbol();
    retryTimers.set(id, {delay, run() { retryTimers.delete(id); fn(...args); }});
    return id;
};
globalThis.clearTimeout = id => {
    if (typeof id === 'symbol') retryTimers.delete(id);
    else actualClear(id);
};
const own = (name, fields) => {
    outstanding++;
    fields.dispose = () => { outstanding--; calls.push('dispose ' + name); };
    return fields;
};
const layers = [{id:'tv', kind: 'lamp', lamp: 'media_player.tv'}, {id:'removed', kind: 'lamp', lamp: 'light.removed'},
    {id:'sky', kind:'sky'}];
const reflectionLimits = [];
const makeLoader = () => createBakedViewer({
    renderer: {domElement: events}, scene: {}, camera: () => null, events, visibility,
    status: text => messages.push(text), wake() {}, showBaked: () => allowBaked,
    onPresentation: shown => calls.push(shown ? 'suspend Low lightmaps' : 'restore Low lightmaps'),
    withPieces(run) {
        assert.equal(hidden, true);
        hidden = false;
        try { return run(); } finally { hidden = true; }
    },
    api: async (path, {signal}) => {
        assert(!signal.aborted);
        calls.push(path);
        if (faults.hold) await faults.hold;
        if (faults.wait) await new Promise((_, reject) =>
            signal.addEventListener('abort', () => reject(signal.reason), {once: true}));
        if (faults.fetch) throw Error('offline');
        return {ok: !faults.noBake, status: faults.noBake ? 404 : 200,
            json: async () => ({key: manifestKey, layout: 'layout', points: {raw: 1}, layers}),
            arrayBuffer: async () => new ArrayBuffer(1)};
    },
    modules: {
        drawnBakedReceivers: () => meshes,
        validateBaked: manifest => manifest, lightSumSupported: () => !faults.gpu,
        async loadBakedAtlas(node, key, {withPieces, layoutData}) {
            assert.equal(node, root);
            assert.equal(key, 'layout');
            withPieces(() => assert.equal(hidden, false));
            calls.push('layout');
            if (!layoutData) layoutReads++;
            return faults.absent ? null : {missing: faults.missing ? [{vertices: 2}] : [],
                matchedVertices: 100, source: 'current', layoutData: layoutData ?? {key}};
        },
        releaseBakedAtlas() { calls.push('release'); },
        async loadPoints(bytes, {signal}) { assert(!signal.aborted); calls.push('points'); return new Map(); },
        createTileStore: () => own('store', {}),
        createDaylight: () => own('day', {ready: true, settled: true, step() { calls.push('day'); }}),
        createLightSum({store, manifest}) {
            let progress = 0;
            const sum = own('sum', {
                get settled() { return complete; }, get problems() {
                    return faults.oldSky === manifest.key ? ['sky'] : faults.tile ? [faults.tile] : [];
                },
                get progress() { return progress; }, layerRecovered: () => recovered,
                retry() { calls.push('retry lamp'); if (!faults.offline) delete faults.tile; },
                step({moving}) { steps++; if (advancing) progress++; calls.push(moving ? 'moving sum' : 'sum'); return !complete; },
                setLamp(id, rgb) { (lampRGB ??= new Map()).set(id, rgb); },
            });
            const dispose = sum.dispose;
            sum.dispose = () => { dispose(); store.dispose(); };
            return sum;
        },
        createBakedGlow: () => own('glow', {setLamps() { calls.push('glow list'); }, update() {}}),
        createReflections: ({placeLimit}) => {
            reflectionLimits.push(placeLimit);
            return own('reflections', {apply() {}, step() { calls.push('reflection'); return false; }});
        },
        createBakedFrame: () => own('frame', {
            async apply() { if(faults.build)throw Error('build'); calls.push('frame'); }, hasState() { return true; },
            setPresented(value) { calls.push(value ? 'Baked' : 'Low'); },
            setLight(look) { calls.push(look.clock ?? 'sky'); }, beforeRender() { if(faults.draw)throw Error('draw'); },
        }),
        daylightLook: ({clock}) => ({clock, apply() { calls.push('light'); }}),
        sourceKey: () => 'current',
    },
});
window.location.search = '?reflections=panel';
const loader = makeLoader();
window.location.search = '?reflections=full';
loader.light({look: {}});
const lamp = (key, rgb, intensity) => ({key, rgb, intensity, marker: {device_id: key}, position: [0, 1, 0]});
loader.lamps([lamp('media_player.tv', [128, 64, 255], .5), lamp('light.new', [255, 255, 255], 1)], () => true);
await loader.rebuild({root, plan: {}});
assert.equal(reflectionLimits[0],3,'address is read at viewer start, before async loading');
assert(messages.some(text => text?.includes('Loading baked lighting')));
assert(calls.indexOf('api/house/baked') < calls.indexOf('layout'));
assert(calls.indexOf('api/house/baked') < calls.indexOf('points'));
assert(calls.indexOf('frame') < calls.indexOf('light'));
assert(hidden);
assert.deepEqual(lampRGB.get('light.removed'), [0, 0, 0]);
assert(Math.abs(lampRGB.get('media_player.tv')[0] - .10793) < .0001);
loader.step({still: false});
assert(calls.includes('moving sum'), 'the first sum runs during an idle orbit');
assert(!calls.includes('Baked'));
loader.step({still: true});
assert(!calls.includes('Baked'));
complete = true;
clock += 130000;
loader.step({still: false});
assert(calls.includes('Baked'));
assert.deepEqual(calls.slice(-2), ['Baked', 'suspend Low lightmaps']);
assert(messages.some(text => text?.includes('light.new')));
const sums = calls.filter(call => call === 'sum').length;
loader.step({still: true});
assert.equal(calls.filter(call => call === 'sum').length, sums);
allowBaked = false;
loader.beforeRender();
assert.deepEqual(calls.slice(-2), ['Low', 'restore Low lightmaps']);
allowBaked = true;
loader.beforeRender();
assert.deepEqual(calls.slice(-2), ['Baked', 'suspend Low lightmaps']);

// Same root, new complete revision. Keep the old picture through preparation.
manifestKey = 'replacement';
complete = false;
await loader.rebuild({root, plan: {}, key: manifestKey});
assert(calls.includes('api/house/baked/replacement'));
assert.equal(loader.status().key, 'key');
assert.equal(loader.displayed, true);
loader.step({still:false});
assert.equal(loader.status().key, 'key');
complete = true;
loader.step({still:false});
assert.equal(loader.status().key, 'replacement');
assert.equal(outstanding, 6);

// A broken replacement must leave the displayed job and its source masks alone.
for (const failure of ['noBake', 'absent', 'gpu', 'fetch', 'wait']) {
    manifestKey = 'broken-' + failure;
    faults[failure] = true;
    const updating = loader.rebuild({root, plan: {}, key: failure === 'noBake' ? undefined : manifestKey});
    if (failure === 'wait') { clock += 120000; [...retryTimers.values()].find(timer => timer.delay === 120000).run(); }
    await updating;
    assert.equal(loader.status().key, 'replacement', failure);
    assert.equal(loader.displayed, true, failure);
    assert.equal(outstanding, 6, failure);
    delete faults[failure];
}
manifestKey = 'replacement';

// The yard was replaced under the same root. Reuse the decoded layout and
// keep the old frame displayed while Low lights the replacement mesh.
const beforeMeshes = layoutReads;
meshes = [meshes[0], receiver()];
const scopedPlan = {site:{}, buildings:[{id:'b', levels:[{id:'l', elevation:0, ceiling:8}], rooms:[
    {id:'hall', level:'l', polygon:[[-1,-1],[1,-1],[1,1],[-1,1]]},
    {id:'bedroom', level:'l', polygon:[[1,-1],[4,-1],[4,1],[1,1]]},
]}]};
complete = false;
await loader.rebuild({root, plan: scopedPlan, key: manifestKey});
assert(loader.displayed && loader.needsLowLight && loader.status().updating);
assert.equal(layoutReads, beforeMeshes);
advancing = true;
for (let i = 0; i < 1300; i++) {
    clock += 100;
    if (i % 20 === 0) loader.light({clock: `replacement-${i}`});
    const before = steps;
    loader.step({still:false});
    assert(steps - before <= 1, 'a moving frame has one sum slice');
}
assert(loader.displayed && loader.status().updating, 'progress avoids the timeout at 10 fps');
advancing = false;
complete = true;
loader.step({still:true});
loader.step({still:true});
assert(loader.displayed && !loader.needsLowLight);

const glowLists = calls.filter(call => call === 'glow list').length;
loader.modelsChanged(); loader.step({still:true});
assert.equal(calls.filter(call => call === 'glow list').length, glowLists + 1,
    'late fixture lamp list is rebuilt on the next step');

// An anonymous hall light cannot reach a marker in the next room.
const fixture = {...lamp('media_player.tv', [255,255,255], 0), position:new Vector3(.8, 1, 0),
    marker:{device_id:'media_player.tv', building:'b', level:'l', room:'bedroom'},
    emitter:{shape:'point', entity_id:'media_player.tv', output_lm:400 * Math.PI, output_fraction:1,
        position:[.8,1,0], range:18}};
loader.lamps([fixture], () => false);
const evening = {ids:[], rgb:[255,255,255], candela:9 * .6 * .6, position:new Vector3(0,1,0),
    building:'b', level:'l', room:'hall'};
loader.evening([evening]);
assert.deepEqual(lampRGB.get('media_player.tv'), [0,0,0]);
loader.evening([{...evening, room:'bedroom'}]);
assert(Math.abs(lampRGB.get('media_player.tv')[0] - .0324) < 1e-12,
    'a 100 cd authored layer at .0324 matches 3.24 cd from the High recessed lamp');
layers[0].glow = {bulbs:[{position:[.8,1,0]}]};
loader.lamps([], () => false);
loader.evening([evening]);
assert.deepEqual(lampRGB.get('media_player.tv'), [0,0,0], 'a stored bulb cannot light an adjoining room');
loader.evening([{...evening, room:'bedroom'}]);
assert(Math.abs(lampRGB.get('media_player.tv')[0] - .081) < 1e-12, 'a stored bulb in the same room can match');
delete layers[0].glow;
loader.evening([]);

// An error belonging to the shown bake can restore Low while its successor runs.
manifestKey = 'after-missing-sky';
await loader.rebuild({root, plan: {}, key: manifestKey});
faults.oldSky = 'replacement';
complete = false;
loader.light({clock:'read another sky'});
for (let i = 0; i < 4 && loader.displayed; i++) loader.step({still:false});
assert.equal(loader.displayed, false);
assert.equal(loader.status().state, 'loading');
assert.equal(outstanding, 6, 'the successor still owns its resources');
delete faults.oldSky;
complete = true;
loader.step({still:false});
assert.equal(loader.status().key, 'after-missing-sky');

let releaseRead;
faults.hold = new Promise(resolve => { releaseRead = resolve; });
manifestKey = 'after-context-loss';
const preparing = loader.rebuild({root, plan: {}, key: manifestKey});
events.dispatchEvent(new Event('webglcontextlost', {cancelable:true}));
assert.equal(outstanding, 0);
delete faults.hold;
releaseRead();
await new Promise(resolve => setTimeout(resolve, 0));
assert.equal(outstanding, 0, 'the replacement waits to allocate GPU resources');
events.dispatchEvent(new Event('webglcontextrestored'));
await preparing;
loader.step({still:false});
assert.equal(loader.status().key, manifestKey);
assert.equal(calls.filter(path => path === 'api/house/baked/' + manifestKey).length, 1);

// A failed CPU load during loss must allow immediate restoration.
let rejectLostRead;
faults.hold = new Promise((_resolve, reject) => { rejectLostRead = reject; });
manifestKey = 'failed-during-loss';
const lostRead = loader.rebuild({root, plan: {}, key: manifestKey});
events.dispatchEvent(new Event('webglcontextlost', {cancelable:true}));
rejectLostRead(Error('invented offline'));delete faults.hold;
await lostRead;
const beforeRestoreReads=calls.filter(path=>path==='api/house/baked/'+manifestKey).length;
events.dispatchEvent(new Event('webglcontextrestored'));
await new Promise(resolve=>setTimeout(resolve,20));
assert.equal(calls.filter(path=>path==='api/house/baked/'+manifestKey).length,beforeRestoreReads+1);

// Thirty frames a second through ten minutes of an idle orbit.
const reflects = calls.filter(call => call === 'reflection').length;
for (let i = 0; i < 18000; i++) {
    clock += 1000 / 30;
    if (i % 1800 === 0) loader.light({look:{}, clock:`minute-${i / 1800}`});
    if (i === 9000) loader.lamps([], () => false);
    loader.step({still:false});
}
assert(calls.includes('minute-9'));
assert.deepEqual(lampRGB.get('media_player.tv'), [0, 0, 0]);
assert.equal(calls.filter(call => call === 'reflection').length, reflects);

faults.tile = 'tv';
faults.offline = true;
loader.step({still:false});
assert.equal(loader.status().state, 'partial');
assert(messages.at(-1).includes('could not be loaded for media_player.tv'));
assert.equal(loader.displayed, true);
const retryRows = () => [...retryTimers.values()].filter(row => row.delay < 120000);
assert.equal(retryRows()[0].delay, 5000);
retryRows()[0].run();
loader.step({still:false});
assert.equal(retryRows()[0].delay, 10000);
delete faults.offline;
visibility.hidden = false;
visibility.dispatchEvent(new Event('visibilitychange'));
complete = false;
loader.step({still:false});
assert.equal(loader.status().state, 'partial', 'retry alone has not read the lamp');
recovered = true;
loader.step({still:false});
assert.equal(loader.status().state, 'ready');
complete = true;
assert(calls.includes('retry lamp'));
assert.equal(retryRows().length, 0);

recovered = false;
faults.tile = 'tv';
loader.step({still:false});
assert.equal(loader.status().state, 'partial');
loader.lamps([lamp('media_player.tv', [255, 255, 255], 0)], () => false);
retryRows()[0].run();
loader.step({still:false});
assert.equal(loader.status().state, 'ready', 'the lamp can settle while off without reading its tiles');

loader.clear();
for (const failure of ['noBake', 'absent', 'gpu', 'fetch']) {
    faults[failure] = true;
    await loader.rebuild({root, plan: {}});
    assert.equal(outstanding, 0);
    assert.equal(messages.at(-1), bakedStatus[{noBake:'empty', absent:'stale', gpu:'unsupported', fetch:'failed'}[failure]]);
    delete faults[failure];
}
faults.missing = true;
events.dispatchEvent(new Event('online'));
await new Promise(resolve => setTimeout(resolve, 0));
assert.equal(outstanding, 6);
loader.step({still:true});
assert.equal(loader.status().state, 'partial');
assert.equal(messages.at(-1), 'Some pieces do not match the baked lighting, so this screen shows Low.');
delete faults.missing;
for (let n = 0; n < 2; n++) {
    events.dispatchEvent(new Event('webglcontextlost', {cancelable: true}));
    assert.equal(outstanding, 0);
    events.dispatchEvent(new Event('webglcontextrestored'));
    await new Promise(resolve => setTimeout(resolve, 0));
    assert.equal(outstanding, 6);
}
for (let n = 0; n < 2; n++) {
    await loader.rebuild({root, plan: {edition: n}});
    assert.equal(outstanding, 6);
    loader.step({still: true});
}
faults.tile = 'sky';
loader.step({still: true});
assert.equal(outstanding, 0);
assert.equal(messages.at(-1), bakedStatus.failed);
delete faults.tile;
for(const fault of ['build','draw']) {
  faults[fault]=true;
  await loader.rebuild({root,plan:{}});
  if(fault==='draw'){loader.step({still:true});loader.beforeRender();}
  assert.equal(messages.at(-1),bakedStatus.start);assert.equal(outstanding,0);
  delete faults[fault];
}
faults.wait = true;
const pending = loader.rebuild({root, plan: {}});
loader.dispose();
await pending;
assert.equal(outstanding, 0);
assert.equal(retryTimers.size, 0);
delete faults.wait;
const retryLoader=makeLoader();retryLoader.light({look:{}});
retryLoader.clear();
for(let attempt=0;attempt<3;attempt++) {
 if(attempt===0)await retryLoader.rebuild({root,plan:{}});
 retryLoader.step({still:true});retryLoader.fail(Error('invented drawing failure'));
 assert.equal(messages.at(-1),bakedStatus.start);
 assert.equal(!!retryLoader.status().tryingAgain,attempt<2);
 const timers=[...retryTimers.values()];assert.equal(timers.length,attempt<2?1:0);
 if(attempt<2){assert.equal(timers[0].delay,[10000,60000][attempt]);timers[0].run();await new Promise(r=>setTimeout(r,0));}
}
events.dispatchEvent(new Event('online'));await new Promise(r=>setTimeout(r,0));
assert.equal(outstanding,0,'online cannot bypass the drawing retry cap');
retryLoader.clear();assert.equal(retryTimers.size,0);assert(!retryLoader.status().tryingAgain);
retryLoader.dispose();
assert.equal(retryTimers.size,0);
for(const end of ['unsupported','clear','dispose','lost']) {
 const viewer=makeLoader();viewer.light({look:{}});
 if(end==='unsupported')faults.gpu=true;
 await viewer.rebuild({root,plan:{}});
 if(end==='unsupported') {
  assert.equal(retryTimers.size,0);assert(!viewer.status().tryingAgain);delete faults.gpu;
 }else{
  viewer.step({still:true});viewer.fail(Error('invented cleanup failure'));assert.equal(retryTimers.size,1);
  if(end==='lost')events.dispatchEvent(new Event('webglcontextlost',{cancelable:true}));
  else viewer[end]();
  assert.equal(retryTimers.size,0,end+' cancels the scheduled retry');assert(!viewer.status().tryingAgain);
 }
 viewer.dispose();assert.equal(outstanding,0);
}
globalThis.setTimeout = actualSet;
globalThis.clearTimeout = actualClear;
console.log('Baked viewer lifecycle passed');
"""


LIGHT_CHANGES = r"""
const {createBakedViewer} = await baked('viewer');
let clock=0, ready=true, starts=0, low=[], shown=[], notices=[];
Object.defineProperty(globalThis,'performance',{value:{now:()=>clock},configurable:true});
const root={}, mesh={parent:root,geometry:{attributes:{position:{}}},material:{}};
const viewer=createBakedViewer({renderer:{domElement:new EventTarget()},scene:{},camera:()=>null,
    events:null,visibility:null,status:text=>notices.push(text),wake(){},onLowFallback:v=>low.push(v),
    api:async()=>{starts++;return {ok:true,json:async()=>({key:'same',layout:'layout',layers:[]})};},
    modules:{drawnBakedReceivers:()=>[mesh],validateBaked:x=>x,sourceKey:()=> 'source',
        releaseBakedAtlas(){},lightSumSupported:()=>true,
        loadBakedAtlas:async()=>{starts++;return {source:'source',matchedVertices:1,missing:[]};},
        createTileStore:()=>{starts++;return {dispose(){}};},
        createLightSum:()=>{starts++;return {get settled(){return ready;},problems:[],step(){return !ready;},dispose(){}};},
        createDaylight:()=>{starts++;return {ready:true,get settled(){return ready;},step(){return !ready;},dispose(){}};},
        createBakedGlow:()=>({setLamps(){},dispose(){}}),
        createReflections:()=>({apply(){},step(){return false;},dispose(){}}),
        daylightLook:s=>({apply(){shown.push(s);}}),
        createBakedFrame:()=>({apply:async()=>{},hasState:()=>true,setPresented(){},setLight(){},beforeRender(){},dispose(){}})}});
const sky=(exposure,sun,direction,moon=0,moonDirection=[0,1,0])=>({look:{exposure,sun,sunClear:sun,moon},sunDirection:direction,moonDirection});
const night=sky(1,0,[0,-1,0]), day=sky(.1,2,[0,1,0]), cloud=sky(.4,.2,[0,1,0]);
viewer.light(night);await viewer.rebuild({root,plan:{}});viewer.step({still:true});
const count=starts;
const draw=()=>{clock+=16;viewer.step({still:true});viewer.beforeRender();
    if(!viewer.needsLowLight) assert.equal(viewer.shownSky,shown.at(-1),'Baked uses the light applied to its sum');};
for(const next of [day,night,day,cloud]) {
    ready=false;viewer.light(next);
    assert(viewer.needsLowLight,'cover starts synchronously with the new sky');
    assert.equal(viewer.shownSky,null);assert.equal(viewer.shownLook,null);assert.equal(viewer.fresh(),null);
    draw();assert.equal(viewer.status().state,'ready');assert(viewer.status().updating);
    assert.equal(viewer.status().fullLow,false);assert.equal(viewer.status().pieces,0);assert(!viewer.settled());
    for(let i=0;i<4;i++)draw();assert(viewer.needsLowLight);
    ready=true;clock+=500;draw();assert(!viewer.needsLowLight);assert.equal(viewer.shownSky,next);
    assert.deepEqual(low.splice(0),[true,false]);assert.equal(starts,count);
}
// Five scrubbing steps retain one cover and one original deadline.
ready=false;
for(let i=0;i<5;i++){viewer.light(i%2?day:night);draw();clock+=1000;}
assert.deepEqual(low,[true]);clock+=5100;draw();assert(!viewer.needsLowLight);
assert.deepEqual(low.splice(0),[true,false]);assert.equal(starts,count);
ready=true;draw();
// Even sums that finish in one frame do not flicker while scrubbing.
for(let i=0;i<5;i++){viewer.light(i%2?night:day);draw();assert(viewer.needsLowLight);}
assert.deepEqual(low.splice(0),[true]);clock+=500;draw();assert.deepEqual(low.splice(0),[false]);
viewer.light(night);draw();clock+=500;draw();low=[];
viewer.light(sky(1,0,[1,-1,0]));draw();assert.deepEqual(low,[],'invisible night sun does not cover');
viewer.light(sky(1,0,[1,-1,0],0,[1,1,0]));draw();assert.deepEqual(low,[],'unlit moon does not cover');
ready=false;viewer.light(sky(1,0,[1,-1,0],.1,[0,1,0]));draw();
assert(viewer.needsLowLight,'a shining moon changing direction does cover');
assert.equal(starts,count);assert(!notices.some(text=>text.includes('do not match')));
viewer.dispose();console.log('In-place time/weather changes and bounded Low covers passed');
"""

HEALING = r"""
const {createBakedViewer} = await baked('viewer');
let clock=0, gate=true, loads=0, scans=0, reflectionSteps=0, hold, incomplete=false, sumReady=true;
Object.defineProperty(globalThis,'performance',{value:{now:()=>clock},configurable:true});
const root={}, mesh={name:'yard: driveway',parent:root,geometry:{attributes:{position:{count:12}}},material:{}};
const detached={name:'removed piece',geometry:{attributes:{position:{count:777}}}};
const frames=[], looks=[];
const viewer=createBakedViewer({renderer:{domElement:new EventTarget()},scene:{},camera:()=>null,
    events:null,visibility:null,status(){},wake(){},canRebind:()=>gate,
    api:async()=>({ok:true,json:async()=>({key:'saved-85-minute-bake',layout:'layout',layers:[]})}),
    modules:{drawnBakedReceivers(){scans++;return [mesh];},validateBaked:x=>x,sourceKey:()=> 'source',
        releaseBakedAtlas(){},lightSumSupported:()=>true,
        async loadBakedAtlas(){loads++;const missing=incomplete;if(hold)await hold;
            return {source:'source',matchedVertices:incomplete==='majority'?6:100,missing:missing?[{name:mesh.name,vertices:12}]:[]};},
        createTileStore:()=>({dispose(){}}),
        createLightSum:()=>({get settled(){return sumReady;},problems:[],step(){return !sumReady;},dispose(){}}),
        createDaylight:()=>({ready:true,settled:true,dispose(){}}),
        createBakedGlow:()=>({setLamps(){},dispose(){}}),
        createReflections:()=>({apply(){},step(){reflectionSteps++;return false;},dispose(){}}),
        daylightLook:state=>({apply(){looks.push(state.look.exposure);}}),
        createBakedFrame:()=>{const frame={shown:false,apply:async()=>{},hasState:()=>true,sourceNodes:()=>[mesh,detached],
            setPresented(v){this.shown=v;},setLight(){},beforeRender(){},dispose(){this.shown=false;}};
            frames.push(frame);return frame;}}});
const tick=async(ms=16)=>{clock+=ms;viewer.step({still:true});viewer.beforeRender();for(let i=0;i<30;i++)await Promise.resolve();};
viewer.light({look:{exposure:1},sunDirection:[0,1,0]});await viewer.rebuild({root,plan:{}});await tick();
assert.equal(viewer.status().state,'ready');
for(const kind of ['material','map','geometry','buffer']) {
    gate=false;viewer.modelsChanged();
    if(kind==='geometry')mesh.geometry={attributes:{position:{count:12}}};
    else if(kind==='buffer')mesh.geometry.attributes.position.version=1;
    else if(kind==='map')mesh.material.map={source:{data:{},version:1}};
    else if(kind==='image') {mesh.material.map.source.data={};mesh.material.map.source.version++;}
    else mesh.material={};
    await tick();const shape=['geometry','buffer'].includes(kind);
    assert.equal(viewer.status().state,shape?'partial':'ready');
    assert.equal(viewer.status().reason,shape?'receivers-changed':undefined);
    assert.equal(viewer.status().pieces,1);assert.equal(viewer.status().vertices,12);
    assert.equal(frames.some(f=>f.shown),!shape,'only shape changes restore every baked source to full Low');
    const before=loads;gate=true;
    for(let i=0;i<8;i++)await tick(5000);
    assert.equal(loads,before+1);assert.equal(viewer.status().state,'ready');
}
gate=false;mesh.name='';root.userData={itemId:'cabinet '+ 'x'.repeat(200)};mesh.material={};viewer.modelsChanged();await tick();
assert.equal(viewer.status().names[0],root.userData.itemId.slice(0,160),'unnamed mesh inherits a bounded item name');
gate=true;for(let i=0;i<8;i++)await tick(5000);mesh.name='yard: driveway';
// A change during preparation must survive until that replacement presents.
let release;hold=new Promise(resolve=>release=resolve);mesh.material={};viewer.modelsChanged();await tick(5000);
assert(viewer.status().updating);mesh.material.map={};viewer.modelsChanged();await tick();
release();hold=null;
for(let i=0;i<8;i++)await tick(5000);
assert.equal(viewer.status().state,'ready');
// A material arriving after presentation heals without any external notice.
mesh.material.map={};for(let i=0;i<12;i++)await tick(30000);
assert.equal(viewer.status().state,'ready');
// An unmatched receiver never causes repeated rebuilds for the same snapshot.
incomplete=true;mesh.geometry.attributes.position.version++;viewer.modelsChanged();for(let i=0;i<8;i++)await tick(5000);
assert.equal(viewer.status().state,'partial');assert.equal(viewer.status().reason,'receivers-missing');
const before=loads, beforeScans=scans, beforeReflections=reflectionSteps;
for(let i=0;i<18000;i++)await tick(1000/30);
assert.equal(loads,before);assert(scans-beforeScans<20,'backoff avoids walking the house every frame');
assert.equal(reflectionSteps,beforeReflections,'full-Low does not capture invisible Baked reflections');
assert.equal(viewer.status().tryingAgain,false);
const changingLoads=loads;
for(let i=0;i<600;i++) {mesh.material.map={};viewer.modelsChanged();await tick(1000);}
assert(loads-changingLoads<12,'changed snapshots with no better coverage also back off');
// A changed late material can clear the base-incomplete result on another load.
incomplete=false;mesh.material.map={};for(let i=0;i<12;i++)await tick(30000);
assert.equal(viewer.status().state,'ready');
// Large sky changes cover the same sum under the new Low look until it settles.
sumReady=false;viewer.light({look:{exposure:.1},sunDirection:[0,-1,0]});await tick();
assert.equal(viewer.shownLook,null);assert(viewer.needsLowLight);assert(viewer.status().updating);
for(let i=0;i<8;i++)await tick();assert.equal(viewer.shownLook,null);
sumReady=true;for(let i=0;i<8;i++)await tick(100);
assert.equal(viewer.shownLook.exposure,.1);
// A bake rejected by the majority-vertex rule also heals without a notice.
viewer.clear();incomplete='majority';await viewer.rebuild({root,plan:{}});
assert.equal(viewer.status().state,'partial');assert(viewer.status().fullLow);
const rejectedLoads=loads;for(let i=0;i<20;i++)await tick(30000);
assert.equal(loads,rejectedLoads,'the rejected snapshot is not rebuilt forever');
incomplete=false;mesh.material={};for(let i=0;i<12;i++)await tick(30000);
assert.equal(viewer.status().state,'ready');
viewer.dispose();
console.log('Baked healing, bounded checks, full-Low presentation and atomic sky transition passed');
"""

OPENING_PENDING = r"""
const {createBakedViewer}=await baked('viewer');
let clock=0;Object.defineProperty(globalThis,'performance',{value:{now:()=>clock},configurable:true});
for(const beforeFirst of [true,false]) {
 const root={userData:{pendingOpeningModels:true}},scene=new EventTarget();let incomplete=true,loads=0;
 const mesh={name:'invented opening wall',parent:root,geometry:{attributes:{position:{count:24}}},material:{}};
 const viewer=createBakedViewer({renderer:{domElement:new EventTarget()},scene,camera:()=>null,
  events:null,visibility:null,status(){},wake(){},api:async()=>({ok:true,json:async()=>({key:'unchanged',layout:'layout',layers:[]})}),
  modules:{drawnBakedReceivers:()=>[mesh],validateBaked:x=>x,sourceKey:()=> 'source',releaseBakedAtlas(){},lightSumSupported:()=>true,
   async loadBakedAtlas(){loads++;return {source:'source',matchedVertices:100,missing:incomplete?[{name:mesh.name,vertices:24}]:[]};},
   createTileStore:()=>({dispose(){}}),createLightSum:()=>({settled:true,problems:[],step(){},dispose(){}}),
   createDaylight:()=>({ready:true,settled:true,dispose(){}}),createBakedGlow:()=>({setLamps(){},dispose(){}}),
   createReflections:()=>({apply(){},step(){return false;},dispose(){}}),daylightLook:()=>({apply(){}}),
   createBakedFrame:()=>({apply:async()=>{},hasState:()=>true,sourceNodes:()=>[mesh],setPresented(){},setLight(){},beforeRender(){},dispose(){}})}});
 const tick=async(ms=16)=>{clock+=ms;viewer.step({still:true});viewer.beforeRender();for(let i=0;i<30;i++)await Promise.resolve();};
 viewer.light({look:{exposure:1}});await viewer.rebuild({root,plan:{}});await tick();
 assert(!viewer.displayed,'known opening holds the first picture');assert(viewer.status().tryingAgain);
 if(!beforeFirst){await tick(10001);assert(viewer.displayed,'the opening wait is bounded');assert(viewer.status().tryingAgain);}
 root.userData.pendingOpeningModels=false;incomplete=false;mesh.geometry={attributes:{position:{count:36}}};viewer.modelsChanged();
 for(let i=0;i<20;i++)await tick(1000);
 assert.equal(viewer.status().state,'ready');assert.equal(viewer.status().pieces,0);assert.equal(loads,2,'one receiver rebuild heals the opening');
 viewer.dispose();
}
console.log('Pending opening before/after first presentation waits, reports recovery and heals with one receiver rebuild');
"""

MODEL_INPUTS = r"""
const {createBakedViewer} = await baked('viewer');
const {createBakedFrame} = await baked('frame');
const {createPieceVisibility} = await import(file('static/twin/twin_visibility.js'));
const {modelCopies,placePoints} = await baked('model_points');
const {packPoints,compressPoints} = await baked('point_map');
const {readPoints} = await baked('point_reader');
let clock=0;
Object.defineProperty(globalThis,'performance',{value:{now:()=>clock},configurable:true});
for(const beforeFirst of [true,false]) for(const kind of ['image','interleaved image','material','geometry','mesh']) {
    const scene=new THREE.Scene(),root=new THREE.Group();scene.add(root);
    const group=new THREE.Group();group.userData={kind:'furniture',pieceId:'chair'};root.add(group);
    const steady=new THREE.Group();steady.userData={kind:'furniture',pieceId:'steady'};root.add(steady);
    const texture=new THREE.Texture();
    let chair=new THREE.Mesh(new THREE.PlaneGeometry(.25,.25),new THREE.MeshStandardMaterial({map:texture}));
    const imageOnly=kind.endsWith('image');
    if(kind==='interleaved image') {
        const data=new THREE.InterleavedBuffer(chair.geometry.attributes.position.array.slice(),3);
        chair.geometry.setAttribute('position',new THREE.InterleavedBufferAttribute(data,3,0));
    }
    group.add(chair);steady.add(new THREE.Mesh(chair.geometry,chair.material));
    const wall=new THREE.Mesh(new THREE.PlaneGeometry(),new THREE.MeshStandardMaterial());
    wall.userData={kind:'room',pieceId:'wall',buildingId:'b'};root.add(wall);
    wall.geometry.setAttribute('uv3',wall.geometry.attributes.uv.clone());
    wall.geometry.setAttribute('lmLightPage',new THREE.Float32BufferAttribute([0,0,0,0],1));
    const plan={buildings:[],site:{furniture:[{id:'chair',kind:'chair',at:[0,0]},{id:'steady',kind:'chair',at:[0,0]}]}};
    const copies=await modelCopies(root,plan),layout=placePoints(copies,{page:64,pages:1});
    const raw=packPoints(copies,layout),points=await readPoints(await compressPoints(raw),raw.byteLength);
    const manifest={key:'same',layout:'layout',layers:[],page:64,pages:1,points:{raw:raw.byteLength},...layout};
    let starts=0,frames=0,low=[],ready=!beforeFirst,releaseLate;
    const holdLate=beforeFirst&&kind==='geometry'?new Promise(resolve=>releaseLate=resolve):null;
    const sum={texture:new THREE.DataArrayTexture(),get settled(){return ready;},problems:[],step(){return !ready;},dispose(){}};
    const viewer=createBakedViewer({renderer:{domElement:new EventTarget(),compileAsync:async()=>{},getContext:()=>null},
        scene,pieceVisibility:createPieceVisibility(),camera:()=>new THREE.PerspectiveCamera(),events:null,visibility:null,status(){},wake(){},onLowFallback:v=>low.push(v),
        api:async()=>{starts++;return {ok:true,json:async()=>manifest,arrayBuffer:async()=>new ArrayBuffer()};},
        modules:{drawnBakedReceivers:()=>[wall],validateBaked:x=>x,sourceKey:()=> 'source',releaseBakedAtlas(){},lightSumSupported:()=>true,
            loadBakedAtlas:async()=>{starts++;return {source:'source',matchedVertices:1,missing:[],receivers:new Map([[wall,wall.geometry]]),page:64,pages:1};},
            loadPoints:async()=>points,createTileStore:()=>{starts++;return {};},createLightSum:()=>{starts++;return sum;},
            createDaylight:()=>{starts++;return {ready:true,settled:true,dispose(){}};},
            createBakedGlow:()=>({setLamps(){},dispose(){}}),createReflections:()=>({apply(){},step(){},dispose(){}}),daylightLook:()=>({apply(){}}),
            createBakedFrame:options=>{frames++;const frame=createBakedFrame({...options,daylight:null,reflections:null,glow:null});
                if(options.modelNodes&&holdLate){const apply=frame.apply;frame.apply=async()=>{await holdLate;await apply();};}
                return frame;}}});
    viewer.light({look:{exposure:1}});await viewer.rebuild({root,plan});
    if(!beforeFirst)viewer.step({still:true});
    const count=starts;
    if(imageOnly){texture.image={data:new Uint8Array(4),width:1,height:1};texture.needsUpdate=true;
        const wrapper=wall.geometry.clone();wrapper.attributes=wall.geometry.attributes;wall.geometry=wrapper;}
    if(kind==='material')chair.material=chair.material.clone();
    if(kind==='geometry')chair.geometry=chair.geometry.clone();
    if(kind==='mesh'){group.remove(chair);chair=new THREE.Mesh(chair.geometry,chair.material);group.add(chair);}
    viewer.modelsChanged();ready=true;viewer.step({still:true});viewer.beforeRender();
    if(beforeFirst&&!imageOnly)assert(!viewer.displayed,'first presentation waits for the known replacement');
    if(holdLate){clock+=10001;viewer.step({still:true});assert(viewer.displayed,'the first-model hold is bounded at ten seconds');
        assert(!viewer.status().fullLow);releaseLate();}
    for(let i=0;i<12;i++){await new Promise(r=>setTimeout(r,10));viewer.step({still:true});viewer.beforeRender();}
    assert.equal(starts,count,kind+' never allocates another job');
    assert.equal(frames,imageOnly?1:2,kind+' rebuilds only the changed model');
    assert(viewer.displayed);assert.equal(viewer.status().state,'ready');assert(!viewer.status().fullLow);
    assert.deepEqual(low,[]);assert(!chair.layers.isEnabled(0));assert(!steady.children[0].layers.isEnabled(0));
    if(!beforeFirst&&kind==='image') {
        ready=false;viewer.light({look:{exposure:.1}});
        assert(viewer.needsLowLight);assert.equal(chair.layers.mask,1);assert.equal(steady.children[0].layers.mask,1);
        scene.traverse(n=>{if(n.material?.userData.bakedFrame)assert(!n.visible,'the cover leaves no baked copies under Low');});
        viewer.step({still:true});ready=true;
        clock+=510;viewer.step({still:true});
        assert(!viewer.needsLowLight);assert.equal(chair.layers.mask,0);assert.equal(steady.children[0].layers.mask,0);
        assert.deepEqual(low,[true,false]);assert.equal(starts,count);
    }
    viewer.dispose();sum.texture.dispose();
}
console.log('Shared late textures and model-only replacements before/after presentation passed');
"""

MODELS = r"""
const {createBakedViewer} = await baked('viewer');
const {createBakedFrame} = await baked('frame');
const {modelCopies, placePoints} = await baked('model_points');
const {packPoints, compressPoints} = await baked('point_map');
const {readPoints} = await baked('point_reader');
const {markLiveOverlay} = await baked('scene_membership');
const model = id => {
    const group = new THREE.Group();
    group.userData = {kind:'furniture', pieceId:id};
    group.add(new THREE.Mesh(new THREE.PlaneGeometry(.25, .25), new THREE.MeshStandardMaterial()));
    return group;
};
const failures = [];
// Late frames load in slices: wait for their result, not for a fixed time on a busy PC.
// The waits share 40 s, so missing results are reported before the part's own 90 s limit.
let waitLeft = 40000;
const waitFor = async done => { const from = performance.now(), end = from + Math.min(5000, waitLeft);
    do await new Promise(resolve => setTimeout(resolve, 10)); while (!done() && performance.now() < end);
    waitLeft = Math.max(0, waitLeft - (performance.now() - from)); };
for (const kind of ['new glow', 'new glow part', 'main removed', 'late mixed', 'late old glow', 'late known glow', 'new', 'old glow', 'more parts', 'late missing', 'late rejection', 'late retry', 'vehicle', 'robot', 'sensor', 'effect']) {
    const runtimeOnly = ['vehicle', 'robot', 'sensor', 'effect'].includes(kind);
    const oldGlow = kind === 'old glow' || kind === 'late old glow';
    const scene = new THREE.Scene(), root = new THREE.Group();
    scene.add(root);
    const receiver = model('receiver').children[0];
    root.add(receiver);
    const chair = model('chair'), steady = model('steady');
    if (kind === 'late known glow') chair.children[0].material = new THREE.MeshStandardMaterial({emissive:0x223344});
    steady.position.x = 1;
    root.add(chair, steady);
    const plan = {buildings:[], site:{furniture:[{id:'chair', kind:'chair', at:[0, 0]},
        {id:'steady', kind:'chair', at:[1, 0]}]}};
    const copies = await modelCopies(root, plan);
    const layout = placePoints(copies, {page:64, pages:1});
    const raw = packPoints(copies, layout);
    const points = await readPoints(await compressPoints(raw), raw.byteLength);
    if (kind === 'more parts') chair.add(model('chair').children[0].clone());
    if (oldGlow || kind.startsWith('new glow')) {
        const glowing = model('chair').children[0].clone();
        glowing.material = new THREE.MeshStandardMaterial({emissive:0x223344,emissiveIntensity:.2});
        if (kind !== 'new glow') chair.add(glowing);
        const onlyGlow = model('only-glow');
        onlyGlow.children[0].material = glowing.material;
        if (kind !== 'new glow part') root.add(onlyGlow);
    }
    if (kind === 'new' || kind === 'main removed') root.add(model('new'));
    if (['late retry','late mixed','late known glow'].includes(kind)) root.remove(chair);
    let lateAttempts = 0;
    const renderer = {domElement:new EventTarget(), compileAsync: async () => {}, getContext: () => null};
    const sum = {texture:new THREE.DataArrayTexture(), settled:true, problems:[], step(){}, dispose(){}};
    const manifest = {key:'test', layout:'layout', layers:[], page:64, pages:1, points:{raw:raw.byteLength}, ...layout, ...(kind.startsWith('new glow') ? {pointRule:1} : {})};
    const viewer = createBakedViewer({renderer, scene, camera:() => new THREE.PerspectiveCamera(), events:null, status(){}, wake(){},
        api:async() => ({ok:true, json:async() => manifest, arrayBuffer:async() => new ArrayBuffer(0)}),
        modules:{
            drawnBakedReceivers:() => [receiver], validateBaked:body => body, lightSumSupported:() => true,
            loadBakedAtlas:async() => ({source:'source',matchedVertices:1,missing:[],pages:1,page:64,receivers:new Map()}),
            releaseBakedAtlas(){}, sourceKey:() => 'source', loadPoints:async() => points,
            createTileStore:() => ({}), createDaylight:() => ({ready:true,settled:true,dispose(){}}),
            createLightSum:() => sum, createBakedGlow:() => ({setLamps(){},dispose(){}}),
            createReflections:() => ({apply(){},step(){},dispose(){}}), daylightLook:() => ({apply(){}}),
            createBakedFrame(options) {
                const frame = createBakedFrame({...options, reflections:null, daylight:null, glow:null});
                if (options.modelNodes && !['late missing','late mixed'].includes(kind)) {
                    lateAttempts++;
                    if (kind !== 'late retry' || lateAttempts === 1)
                        frame.apply = async () => { throw Error('test late build failure'); };
                }
                return frame;
            },
        }});
    try {
        viewer.light({look:{}});
        await viewer.rebuild({root, plan});
        viewer.step({still:true});
        assert(viewer.displayed);
        if (runtimeOnly || kind.startsWith('late')) {
            assert(!viewer.needsLowLight, 'the healthy chair is baked');
            const overlay = ['late retry','late known glow'].includes(kind) ? chair : model('late');
            if (kind === 'late retry' || kind === 'late mixed') root.remove(chair);
            if (kind === 'vehicle') markLiveOverlay(overlay).userData.twinCars = true;
            if (kind === 'sensor') markLiveOverlay(overlay);
            if (kind === 'robot') overlay.userData.mobileRobot = true;
            if (kind === 'effect') overlay.children[0].userData.effectFixture = true;
            if (kind === 'late mixed') root.add(chair);
            if (kind === 'late old glow') overlay.children[0].material = new THREE.MeshStandardMaterial({emissive:0x223344});
            root.add(overlay);
            viewer.modelsChanged();
            viewer.step({still:true});
            await waitFor(() => viewer.needsLowLight === !(runtimeOnly || oldGlow));
            if (!['late retry','late known glow'].includes(kind)) assert.equal(chair.children[0].layers.isEnabled(0), viewer.needsLowLight,
                'the full-Low safety path restores the healthy chair together with every other source');
            assert(overlay.children[0].layers.isEnabled(0), 'the late mesh still uses its live material');
        }
        assert(viewer.displayed && viewer.needsLowLight === !(runtimeOnly || oldGlow), kind);
        if (kind === 'late old glow') {
            viewer.step({still:true}); await waitFor(() => lateAttempts === 2 && !viewer.needsLowLight);
            assert.equal(lateAttempts,2);
            assert(!viewer.needsLowLight,'old glow stays live after two failed frames');
        }
        if (kind === 'late known glow') {
            viewer.step({still:true});await waitFor(() => lateAttempts === 2);
            assert.equal(lateAttempts,2);
            assert(viewer.needsLowLight,'N1: known legacy glow keeps Low after two failed frames');
        }
        if (kind === 'late mixed' || kind === 'main removed') {
            const removed = root.children.find(n=>n.userData.pieceId===(kind==='late mixed'?'late':'new'));
            root.remove(removed);
            viewer.modelsChanged(); viewer.step({still:true});
            await waitFor(() => !viewer.needsLowLight);
            assert(!viewer.needsLowLight,'removed unknown clears fallback while chair remains');
            assert.equal(viewer.status().state,'ready');
            root.add(removed);
            viewer.modelsChanged(); viewer.step({still:true});
            await waitFor(() => viewer.needsLowLight);
            assert(viewer.needsLowLight,'N2: reattached unknown model must regain fallback');
        }
        if (kind === 'late retry') {
            viewer.step({still:true});
            await waitFor(() => lateAttempts === 2 && !viewer.needsLowLight);
            assert.equal(lateAttempts, 2, 'failed late model retries once');
            assert(!viewer.needsLowLight, 'Low fallback clears after successful retry');
            assert.equal(viewer.status().state, 'ready');
            assert(!chair.children[0].layers.isEnabled(0));
        }
        if (kind === 'old glow') {
            assert.equal(viewer.status().state,'ready','source key, not expanded eligibility, decides stale');
            assert(!chair.children[0].layers.isEnabled(0));
            assert(chair.children[1].layers.isEnabled(0),'old glow part remains live');
        }
        if (kind === 'late rejection') {
            viewer.step({still:true}); await new Promise(resolve=>setTimeout(resolve,10));
            viewer.step({still:true}); await new Promise(resolve=>setTimeout(resolve,10));
            assert.equal(lateAttempts,2,'persistent failure retries only once');
            assert(viewer.needsLowLight);
            const removed = root.children.find(n=>n.userData.pieceId==='late');
            root.remove(removed);
            viewer.modelsChanged(); viewer.step({still:true});
            await waitFor(() => !viewer.needsLowLight);
            assert(!viewer.needsLowLight,'removed failed frame clears fallback');
            root.add(removed);
            viewer.modelsChanged(); viewer.step({still:true});
            await waitFor(() => viewer.needsLowLight);
            assert(viewer.needsLowLight,'N2: reattached failed model must regain fallback');
        }
        assert.equal(steady.children[0].layers.isEnabled(0), viewer.needsLowLight,
            'the unchanged model shares the full-Low or Baked presentation');
        if (viewer.needsLowLight) scene.traverse(node => {
            if (node.isMesh && node.material?.userData?.bakedFrame) assert(!node.visible, 'no Baked copy survives full-Low');
        });
        if (kind === 'new' || kind === 'more parts')
            assert.equal(chair.children[0].layers.isEnabled(0), viewer.needsLowLight, 'all chair parts share the chosen exposure');
    } catch (error) {
        failures.push(kind + ': ' + error.message);
    } finally {
        viewer.dispose();
        sum.texture.dispose();
    }
}
assert.deepEqual(failures, []);
"""


# Use the existing CPU renderer with the real reflection scheduler (no browser).
from test_twin_baked_reflections_js import NODE_SCRIPT as REFLECTION_SCRIPT

ARRIVAL = (
    REFLECTION_SCRIPT[REFLECTION_SCRIPT.index('    class MockRenderer'):REFLECTION_SCRIPT.index('    const plan =')]
    + r"""
const {createBakedViewer} = await baked('viewer');
const {createReflections} = await baked('reflections');
let now = 1000, reflectionSteps = 0, requests = 0, shown = true, preparing = false, replacementSteps = 0;
Object.defineProperty(globalThis,'performance',{value:{now:()=>now},configurable:true});
const scene = new THREE.Scene(), root = new THREE.Group(); scene.add(root);
const receiver = new THREE.Mesh(new THREE.PlaneGeometry(),new THREE.MeshStandardMaterial()); root.add(receiver);
const room=(id,x,y=0)=>({id,level:y?'upper':'lower',polygon:[[x,0],[x+10,0],[x+10,10],[x,10]]});
const plan={buildings:[{id:'b',position:[0,0],levels:[
    {id:'lower',elevation:0,wall_height:9},{id:'upper',elevation:12,wall_height:9}],
    rooms:[room('main',0),room('lounge',30),room('upper',30,12)]}],site:{lot:[[-10,-10],[50,-10],[50,20],[-10,20]]}};
const camera=new THREE.PerspectiveCamera(40,1,.1,100);
const pose=(x,y=1.5,dx=-1)=>{camera.position.set(x,y,-1.5);camera.lookAt(x+dx,y,-1.5);camera.updateMatrixWorld(true);};
pose(1.5);
const renderer=new MockRenderer(), sum={settled:true,problems:[],step(){return false;},dispose(){}};
let reflections;
const viewer=createBakedViewer({renderer,scene,camera:()=>camera,events:null,visibility:null,status(){},wake(){},showBaked:()=>shown,
    api:async()=>({ok:true,json:async()=>({key:preparing?'replacement':'arrival',layout:'layout',models:[],layers:[]}),arrayBuffer:async()=>new ArrayBuffer()}),
    modules:{validateBaked:x=>x,drawnBakedReceivers:()=>[receiver],lightSumSupported:()=>true,
        loadBakedAtlas:async()=>({source:'source',matchedVertices:1,missing:[]}),releaseBakedAtlas(){},sourceKey:()=> 'source',
        loadPoints:async()=>new Map(),createTileStore:()=>({}),
        createLightSum:()=>preparing?{...sum,settled:false,step(){replacementSteps++;return true;}}:sum,
        createDaylight:()=>({ready:true,settled:true,dispose(){}}),createBakedGlow:()=>({setLamps(){},dispose(){}}),
        daylightLook:()=>({apply(){}}),
        createBakedFrame:()=>({apply:async()=>{},hasState:()=>true,sourceNodes:()=>[receiver],setPresented(){},setLight(){},beforeRender(){},dispose(){}}),
        createReflections(options){
            const store=createReflections({...options,size:128,clock:()=>now});reflections=store;
            return {apply(){store.apply();},request(reason){requests++;store.request(reason);},
                step(args){reflectionSteps++;return store.step(args);},dispose(){store.dispose();}};
        }}});
const step=(still=true)=>{now+=16;return viewer.step({still});};
const quiet=()=>{for(let i=0;i<300;i++)step();};
const idle=()=>{const before=reflectionSteps;for(let i=0;i<100;i++){
        const work=step();if(!preparing)assert.equal(work,false);
    }
    assert.equal(reflectionSteps,before,'no reflection calls or frustum walks while resting');};
viewer.light({look:{}});await viewer.rebuild({root,plan});quiet();idle();
const lounge=reflections.places.find(p=>p.roomId==='lounge');
assert(!lounge.fresh,'lounge starts stale and out of view');
const arrive=(label,move,place)=>{
    const before=reflectionSteps, beforeRequests=requests;
    move(); for(let i=0;i<20;i++)step(false);
    assert.equal(reflectionSteps,before,'moving takes no capture steps');
    const arrived=now; let steps=0;
    while(!place.fresh&&steps<200){step();steps++;}
    assert(place.fresh,`${label}: stale place captured after arrival without a light change`);
    assert.equal(requests,beforeRequests,'camera arrival does not invalidate fresh places or restart light debounce');
    console.log('Reflection arrival cost',JSON.stringify({label,steps,ms:now-arrived,reflectionSteps:reflectionSteps-before}));
    quiet();idle();
};
for (const waiting of [1,10]) {
    reflections.request('immediate');quiet();
    assert(!lounge.fresh);
    const beforeRequests=requests;
    sum.settled=false;pose(10.5);step(false);
    for(let i=0;i<waiting;i++)step();
    sum.settled=true;quiet();
    assert(lounge.fresh,`arrival survives ${waiting} unsettled steps without another move or light request`);
    assert.equal(requests,beforeRequests);idle();
    pose(20,1.5,1);step(false);reflections.request('immediate');quiet();
    assert(!lounge.fresh);
}
// The light becomes unfinished part-way through a capture, without a light request.
for (const drawn of [1,3,8,12]) {
    reflections.request('immediate');quiet();
    assert(!lounge.fresh);
    const before=lounge.captures, beforeRequests=requests;
    pose(10.5);step(false);
    for(let i=0;i<drawn;i++)step();
    assert.equal(lounge.captures,before,'the capture is still in progress');
    sum.settled=false;for(let i=0;i<5;i++)step();
    assert.equal(Boolean(reflections.stats().activeCapture),drawn>=8,'a half-drawn cube is dropped, a drawn one waits');
    sum.settled=true;quiet();
    assert(lounge.fresh,`a capture interrupted after ${drawn} steps is finished`);
    assert.equal(lounge.captures,before+1);assert.equal(requests,beforeRequests);idle();
    pose(20,1.5,1);step(false);reflections.request('immediate');quiet();
    assert(!lounge.fresh);
}
arrive('walk into lounge',()=>pose(10.5),lounge);
const upper=reflections.places.find(p=>p.roomId==='upper');
arrive('up a floor',()=>pose(10.5,12*.3048+1.5),upper);
// Turning in place reveals a previously out-of-view stale place.
pose(20,1.5,1);step(false);quiet();
reflections.request();quiet();
assert(!lounge.fresh,'lounge stays stale while behind the camera');
arrive('turn on the spot',()=>pose(20,1.5,-1),lounge);
// No stale visible place: a move triggers only a single empty probe.
const beforeEmpty=reflectionSteps;step(false);step();idle();
assert.equal(reflectionSteps,beforeEmpty+1,'one empty probe after movement');
// Hidden presentation restored at rest must resume stale work once.
shown=false;viewer.beforeRender();viewer.light({look:{}});quiet();
assert(!lounge.fresh,'hidden presentation has stale reflections');
shown=true;viewer.beforeRender();viewer.modelsChanged();quiet();
assert(lounge.fresh,'pieces shown again resume stale reflection work');idle();
pose(20,1.5,1);step(false);quiet();viewer.light({look:{}});quiet();
assert(!lounge.fresh);
pose(10.5);viewer.viewChanged();quiet();
assert(lounge.fresh,'visibility notice alone resumes stale places without a moving callback');idle();
// S2: the real viewer keeps stepping for one repair after an overdue capture.
const beforeOverdue=lounge.captures;
sum.settled=false;
for(let i=0;i<400;i++) { viewer.light({look:{}});step(); }
assert(lounge.captures>beforeOverdue,'continuous unfinished light gets an overdue capture');
quiet();const overdueCaptures=lounge.captures;
quiet();assert.equal(lounge.captures,overdueCaptures,'no repeated capture while the same sum stays unfinished');
assert(!lounge.fresh,'unfinished light picture still needs repair');
// The repair itself is interrupted once more before it is done.
sum.settled=true;step();sum.settled=false;for(let i=0;i<5;i++)step();
assert.equal(lounge.captures,overdueCaptures);
sum.settled=true;quiet();
assert.equal(lounge.captures,overdueCaptures+1,'viewer services exactly one settled repair');
assert(lounge.fresh);idle();
// The displayed job must still service arrival while a replacement computes.
pose(20,1.5,1);step(false);quiet();viewer.light({look:{}});quiet();
assert(!lounge.fresh);
preparing=true;await viewer.rebuild({root,plan,key:'replacement'});
assert(viewer.status().updating,'a distinct replacement is actually preparing');
sum.settled=false;viewer.viewChanged();const beforeReplacement=replacementSteps;
for(let i=0;i<20;i++)step();
assert.equal(replacementSteps,beforeReplacement+20,'waiting arrival notice does not take turns from replacement while displayed sum is unfinished');
sum.settled=true;

arrive('arrival during replacement',()=>pose(10.5),lounge);
viewer.dispose();
"""
)

BOUNDED_REFLECTIONS = (
    REFLECTION_SCRIPT[REFLECTION_SCRIPT.index('    class MockRenderer'):REFLECTION_SCRIPT.index('    const plan =')]
    + r"""
const {createBakedViewer}=await baked('viewer');
const {createReflections}=await baked('reflections');
window.location.search='?reflections=panel';
let now=1000, stores=[];
Object.defineProperty(globalThis,'performance',{value:{now:()=>now},configurable:true});
const scene=new THREE.Scene(),root=new THREE.Group();scene.add(root);
const receiver=new THREE.Mesh(new THREE.PlaneGeometry(),new THREE.MeshStandardMaterial());root.add(receiver);
const plan={buildings:[{id:'b',levels:[{id:'L',elevation:0,ceiling:9}],rooms:Array.from({length:9},(_,i)=>({
    id:'r'+i,level:'L',polygon:[[i*30,0],[i*30+20,0],[i*30+20,10],[i*30,10]]}))}],
    site:{lot:[[-20,-20],[300,-20],[300,40],[-20,40]]}};
const camera=new THREE.OrthographicCamera(-200,200,200,-200,-500,500);
const pose=i=>{camera.position.set((i*30+10)*.3048,1.5,-5*.3048);
    camera.lookAt(camera.position.x+1,1.5,camera.position.z);camera.updateMatrixWorld(true);};
pose(0);
const sum={settled:true,problems:[],step(){return false;},setLamp(){},dispose(){}};
const viewer=createBakedViewer({renderer:new MockRenderer(),scene,camera:()=>camera,events:null,visibility:null,status(){},wake(){},
    api:async()=>({ok:true,json:async()=>({key:'bounded',layout:'layout',models:[],layers:[{id:'lamp',kind:'lamp',lamp:'light.test'}]})}),
    modules:{validateBaked:x=>x,drawnBakedReceivers:()=>[receiver],lightSumSupported:()=>true,
        loadBakedAtlas:async()=>({source:'source',matchedVertices:1,missing:[]}),releaseBakedAtlas(){},sourceKey:()=> 'source',
        createTileStore:()=>({}),createLightSum:()=>sum,
        createDaylight:()=>({ready:true,settled:true,dispose(){}}),
        createBakedGlow:()=>({setLamps(){},update(){},dispose(){}}),daylightLook:()=>({apply(){}}),
        createBakedFrame:()=>({apply:async()=>{},hasState:()=>true,sourceNodes:()=>[receiver],setPresented(){},setLight(){},beforeRender(){},dispose(){}}),
        createReflections(options){const store=createReflections({...options,clock:()=>now});stores.push(store);return store;}}});
viewer.light({look:{}});await viewer.rebuild({root,plan});
const quiet=()=>{for(let i=0;i<300;i++){now+=16;viewer.step({still:true});}};
quiet();const store=stores[0];
assert.equal(store.stats().placeLimit,3);assert.equal(store.stats().captures,3);assert(viewer.settled());
const undo=viewer.panelTestLamp('light.test');assert.equal(typeof undo,'function');
assert(!viewer.settled());quiet();assert(viewer.settled(),'panel lamp settles with seven uncaptured places');
assert.equal(store.stats().captures,6);assert.equal(store.stats().flatPlaces,7);
for(let i=0;i<20;i++){now+=16;assert.equal(viewer.step({still:true}),false,'no frame/debounce work after bounded lamp round');}
pose(8);viewer.viewChanged();quiet();assert.equal(store.stats().captures,9);assert(viewer.settled());
pose(0);viewer.viewChanged();quiet();assert.equal(store.stats().captures,9,'return through real viewer costs no capture');
undo();quiet();assert(viewer.settled());assert.equal(store.stats().captures,12);
viewer.dispose();console.log('PASS bounded real viewer: lamp settlement, idle loop, view rounds and local lamp restore');
"""
)

CPU_RENDERER = (
    "const THREE = await import('three'); const {Color, Vector4} = THREE;\n"
    + SUM_SCRIPT[SUM_SCRIPT.index('function packedStep'):SUM_SCRIPT.index('const shape')]
)

MOUNT = CPU_RENDERER + r"""
const loaded = [];
Renderer.prototype.setAnimationLoop = function(loop) { this.animationLoop = loop; };
let flashForTest, weatherSamples;
const weatherModules = {'./sky/cloud_pass.js': ['createCloudPass', 'flash'],
    './sky/precipitation.js': ['createPrecipitation', 'update'],
    './sky/eave_streams.js': ['createEaveStreams', 'update']};
globalThis.bakedWeatherProbe = (spec, original, args) => {
    if (spec === './sky/cloud_pass.js') return flashForTest ?? original(...args);
    weatherSamples?.push({spec, light:[...args.at(-1).light]});
    return original(...args);
};
registerHooks({resolve(spec, ctx, next) {
    if (spec === './baked/viewer.js') {
        const url = next(spec, ctx).url;
        return {url:data(`import {createBakedViewer as real} from '${url}';
            export function createBakedViewer(options) {
                const baked = real(options);
                globalThis.switchBakedLook = displayed => {
                    Object.defineProperty(baked, 'displayed', {configurable:true, value:displayed});
                    options.onPresentation(displayed);
                };
                return baked;
            }`), shortCircuit:true};
    }
    if (!weatherModules[spec] || !ctx.parentURL?.endsWith('/twin_view.js')) return next(spec, ctx);
    const [name, method] = weatherModules[spec];
    const url = next(spec, ctx).url;
    return {url:data(`import {${name} as real} from '${url}'; export * from '${url}'; export const ${name} = (...args) => {
        const controller = real(...args), original = controller.${method};
        return new Proxy(controller, {get(target, key) {
            return key === '${method}' ? (...args) => globalThis.bakedWeatherProbe('${spec}', original, args)
                : Reflect.get(target, key);
        }});
    };`), shortCircuit:true};
}});
registerHooks({load(url, ctx, next) {
    if (url.includes('/static/twin/')) loaded.push(url);
    return next(url, ctx);
}});
const fetchPaths = [];
window.chfBase = '/test-ingress/';
window.twinManifest = {};
globalThis.fetch = async address => {
    const path = String(address);
    fetchPaths.push(path);
    if (path.endsWith('/plants') || path.endsWith('/plant-mixes')) return Response.json({revision:0, species:{}, mixes:{}});
    return new Response(null, {status:404});
};
const {mountTwin} = await import(file('static/twin/twin_view.js'));
const controller = new AbortController();
const makeHost = className => {
    const host = document.createElement('section');
    host.className = className || '';
    document.body.append(host);
    return host;
};
const options = {liveUpdates: false, requiredPlants: controller.signal};
const mount = (extra, className) => mountTwin(makeHost(className), {plan: input.plan,
    kit: structuredClone(input.kit), ...options, ...extra});
const importedBaked = () => loaded.some(url => url.endsWith('/baked/viewer.js'));
for (const tier of ['low', 'medium', 'high', 'max']) {
    location.search = '?test=1';
    const view = await mount({viewer: true, tier, bake: false});
    assert.equal(view.tier, tier);
    assert(!importedBaked());
    view.dispose();
}
location.search = '?test=1&tier=baked';
for (const kind of ['', 'editor-shell']) {
    const view = await mount({tier:'low', bake:false}, kind);
    assert.equal(view.tier, 'low');
    assert(!importedBaked());
    view.dispose();
}
location.search = '?tier=baked';
const runner = await mount({tier: 'low', bakedSource: true, bake: {mount() {}}});
assert(!importedBaked());
let finishStatus;
const statusReady = new Promise(resolve => { finishStatus = resolve; });
const viewer = await mount({viewer: true, bakedStatus: text => {
    if (text.startsWith('There is no')) finishStatus(text);
}, bake: {mount(view) { view.bake = {stop() {}, fresh: () => [], light() {}}; }}});
assert.equal(viewer.tier, 'baked');
assert.equal(viewer.renderTier, 'low');
assert.equal(await statusReady, 'There is no baked lighting for this house yet.');
assert(viewer.bake, 'Low lighting mounts underneath Baked');
assert.equal(viewer.bakedViewer.status().state, 'low', 'mountTwin provides the live getter');
assert.equal(viewer.lightingStatus().step, 'empty');
assert(importedBaked());
assert(fetchPaths.includes('/test-ingress/api/house/baked'));
{
    // Exercise the real animation-loop driver, including synchronous level jumps.
    const baked=viewer.bakedViewer, original=baked.step, update=viewer.controls.update, changed=baked.viewChanged;
    let visibilityNotices=0;
    baked.viewChanged=()=>{visibilityNotices++;changed();};
    const observed=[];
    baked.step=args=>{observed.push(args.still);return original(args);};
    viewer.controls.update=()=>{};
    const frame=()=>viewer.renderer3.animationLoop();
    const arrival=(label,move)=>{
        observed.length=0;move();frame();frame();frame();frame();
        assert.equal(observed[0],false,`${label}: movement is detected`);
        assert.deepEqual(observed.slice(-2),[true,true],`${label}: driver continues through rest`);
    };
    try {
        frame();frame();
        arrival('translation',()=>{viewer.camera.position.x+=1;});
        arrival('turn',()=>{viewer.camera.rotateY(.2);});
        arrival('projection',()=>{viewer.camera.fov+=1;viewer.camera.updateProjectionMatrix();});
        const b=input.plan.buildings[0];
        viewer.showLevels([]);viewer.showLevels(null);
        assert.equal(visibilityNotices,2,'level visibility changes notify Baked without camera movement');
        arrival('immediate level jump',()=>{
            assert(viewer.levels.go({building:b.id,floor:b.levels[0].id},{immediate:true}));
        });
        assert(visibilityNotices>2,'level navigation also notifies Baked');
        observed.length=0;viewer.cameraTransition=true;frame();viewer.cameraTransition=null;frame();
        assert.deepEqual(observed,[false,true],'animated movement ending gets a resting callback');
    } finally {baked.step=original;baked.viewChanged=changed;viewer.controls.update=update;viewer.cameraTransition=null;}
}
{
    // Baked light has shadows, so its sun and fill are High's. The live scene
    // keeps Low's brighter fill until Baked is on screen.
    const given = [], real = viewer.bakedViewer.light;
    viewer.bakedViewer.light = sky => { given.push(sky); real(sky); };
    viewer.setTime('day');
    const {look} = given.at(-1);
    assert.equal(look.sunClear, 7);
    const fill = () => viewer.scene.children.flatMap(node => node.isHemisphereLight ? [node.intensity] : [])[0];
    const lowFill = fill();
    assert(look.ambient < lowFill / 2, `${look.ambient} against ${lowFill}`);
    const baked = viewer.bakedViewer, before = baked.beforeRender;
    const water = viewer.scene.getObjectByName('test-yard');
    let waterSun, atRain, atEaves;
    water.userData.water = {update(_fixtures, _now, {sun}) { waterSun = sun; }};
    weatherSamples = [];
    flashForTest = 1;
    baked.beforeRender = () => { before(); globalThis.switchBakedLook(true); };
    try {
        viewer.render();
        atRain = weatherSamples.find(sample => sample.spec.endsWith('/precipitation.js'));
        atEaves = weatherSamples.find(sample => sample.spec.endsWith('/eave_streams.js'));
        assert.deepEqual([waterSun, fill()], [7, look.ambient + 1.5], 'water and the rendered picture switch before the flash');
        const ambient = viewer.scene.children.find(node => node.isHemisphereLight);
        const sun = viewer.scene.children.find(node => node.isDirectionalLight && node.intensity > 1);
        const moon = viewer.scene.children.find(node => node.isDirectionalLight && node !== sun);
        const expected = (ambient.color.r * ambient.intensity + (sun.color.r * sun.intensity + moon.color.r * moon.intensity) * .6) / Math.PI;
        assert(Math.abs(atRain.light[0] - expected) < 1e-12);
        assert(Math.abs(atEaves.light[0] - expected) < 1e-12);
        // The mounted renderer consumes the shown sum's look, even when a new
        // menu time has already supplied its sky. HEALING controls sum readiness.
        let heldSky = given.at(-1);
        Object.defineProperty(baked, 'shownLook', {configurable:true, get:() => heldSky.look});
        Object.defineProperty(baked, 'shownSky', {configurable:true, get:() => heldSky});
        viewer.setTime('night');
        assert.equal(viewer.renderer3.toneMappingExposure, look.exposure, 'new time retains the old sum exposure');
        const direction = () => sun.position.clone().sub(sun.target.position).normalize().toArray();
        direction().forEach((v,i) => assert(Math.abs(v-heldSky.sunDirection[i])<1e-10));
        heldSky = given.at(-1);
        globalThis.switchBakedLook(true);
        assert.equal(viewer.renderer3.toneMappingExposure, heldSky.look.exposure, 'look swaps when its sum presents');
        direction().forEach((v,i) => assert(Math.abs(v-heldSky.sunDirection[i])<1e-10));
    } finally {
        delete baked.shownLook;
        delete baked.shownSky;
        baked.beforeRender = before;
        delete baked.displayed;
        globalThis.switchBakedLook(false);
        delete baked.displayed;
        delete water.userData.water;
        weatherSamples = flashForTest = undefined;
    }
    viewer.setTime('now');
    viewer.bakedViewer.light = real;
}
location.search = '?test=1&tier=low';
const low = await mount({viewer:true, bake:false});
const {bakedAtlas, captureBakedReceivers, loadBakedAtlas, saveBakedAtlas, storedLayoutKey} =
    await import(file('static/twin/baked/layout.js'));
const {sourceKey} = await import(file('static/twin/baked/source_key.js'));
const {bakedHouseSource} = await import(file('static/twin/baked/bake_job.js'));
const {modelCopies, placePoints} = await import(file('static/twin/baked/model_points.js'));
const {compressPoints, packPoints} = await import(file('static/twin/baked/point_map.js'));
const {readPoints} = await import(file('static/twin/baked/point_reader.js'));
const {createBakedFrame} = await import(file('static/twin/baked/frame.js'));
const {createReflections} = await import(file('static/twin/baked/reflections.js'));
const {createHash} = await import('node:crypto');
const {GLTFLoader} = await import('three/addons/loaders/GLTFLoader.js');
const {createPieceVisibility} = await import(file('static/twin/twin_visibility.js'));
function cost(root) {
    let draws = 0, triangles = 0;
    root.traverse(node => {
        if (!node.isMesh || !node.layers.isEnabled(0)) return;
        const geometry = node.geometry;
        draws += Array.isArray(node.material) ? geometry.groups.length : 1;
        triangles += (geometry.index?.count ?? geometry.attributes.position.count) / 3 * (node.count ?? 1);
    });
    return {draws, triangles};
}
const lowCost = cost(low.houseRoot);
const bakedCost = cost(runner.houseRoot);
assert.deepEqual(cost(viewer.houseRoot), bakedCost);
assert(bakedCost.triangles > lowCost.triangles);
console.log('Demo house source meshes', JSON.stringify({low: lowCost, baked: bakedCost}));

const source = await bakedHouseSource(runner, input.plan, runner.site);
assert.equal(source, await viewer.bakedSourceKey());
assert.throws(() => sourceKey(input.plan, viewer.site));
const named = structuredClone(input.plan);
named.buildings[0].rooms[0].name = 'Office';
assert.equal(source, await bakedHouseSource(runner, named, runner.site));
const changed = structuredClone(input.plan);
changed.buildings[0].rooms[0].floor_material = {id:'test-floor'};
assert.notEqual(source, await bakedHouseSource(runner, changed, runner.site));
const first = await bakedHouseSource(runner, changed, runner.site);
runner.materialManifest['test-floor'] = {revision: 1};
assert.notEqual(first, await bakedHouseSource(runner, changed, runner.site));
const updated = await bakedHouseSource(runner, changed, runner.site);
runner.materialManifest.unrelated = {revision: 99};
assert.equal(updated, await bakedHouseSource(runner, changed, runner.site));
const runnerReceivers = await captureBakedReceivers(runner.houseRoot);
const viewReceivers = await captureBakedReceivers(viewer.houseRoot);
assert.deepEqual([...runnerReceivers.keys()].sort(), [...viewReceivers.keys()].sort());
const runnerAtlas = bakedAtlas(runner.houseRoot, input.plan);
const bakeKey = storedLayoutKey(runnerAtlas, runnerReceivers, source);
let layoutBytes;
await saveBakedAtlas(runnerAtlas, runnerReceivers, async (_url, {body}) => {
    layoutBytes = body;
    return new Response();
}, {source});
const masks = createPieceVisibility(), hidden = viewer.houseRoot;
masks.set([], ['roof']);
masks.apply(hidden);
const withPieces = fn => {
    masks.restore({keepHiddenPads: true});
    try { return fn(); } finally { masks.apply(hidden); }
};
const loadedLayout = await loadBakedAtlas(hidden, bakeKey, {
    signal: controller.signal, api: async () => new Response(layoutBytes), withPieces, isolated: true,
});
assert.deepEqual(loadedLayout.missing, []);
assert.equal(loadedLayout.source, source);
const receiver = [...viewReceivers.values()][0][0].mesh;
assert(loadedLayout.receivers.get(receiver).attributes.lmLightPage);
assert.equal(receiver.geometry.attributes.lmLightPage, undefined, 'Baked never overwrites Low chart coordinates');
await assert.rejects(loadBakedAtlas(hidden, '0'.repeat(32), {
    signal: controller.signal, api: async () => new Response(null, {status:404}), strict:true, isolated:true,
}), /HTTP 404/, 'a missing storage file must be retried by the viewer');
masks.set([], []);
masks.apply(hidden);
const viewerAtlas = bakedAtlas(viewer.houseRoot, input.plan);
assert.equal(storedLayoutKey(viewerAtlas, viewReceivers, source), bakeKey);

const plan = structuredClone(input.plan);
const building = plan.buildings[0];
building.items ||= [];
const seats = [[13, 18.2], [13, 12.6], [6.8, 11.4], [7, 17.5]];
for (const [i, [asset, bytes]] of Object.entries(input.furniture).entries()) {
    const {scene} = await new GLTFLoader().parseAsync(Uint8Array.from(Buffer.from(bytes, 'base64')).buffer, '');
    scene.userData = {kind:'item', buildingId:building.id, pieceId:asset};
    scene.scale.setScalar(1 / .3048);
    scene.position.set(seats[i][0], .02, -seats[i][1]);
    building.items.push({id:asset, asset, host:{floor:'rm1', u:seats[i][0] / 36, v:seats[i][1] / 22}});
    scene.traverse(node => { if (node.geometry) node.geometry.userData.bakeExcluded = true; });
    runner.houseRoot.add(scene);
    const copy = scene.clone(true);
    copy.traverse(node => { if (node.geometry) node.geometry = node.geometry.clone(); });
    viewer.houseRoot.add(copy);
}
async function points(root, atlas) {
    const copies = await modelCopies(root, plan);
    const placements = placePoints(copies, {page: 1024, pages: atlas.room.pages});
    assert(placements.total > 0);
    const raw = packPoints(copies, placements);
    return {raw, models: placements.models, total: placements.total, vertexPages: placements.vertexPages,
        hash: createHash('sha256').update(raw).digest('hex')};
}
const runnerPoints = await points(runner.houseRoot, runnerAtlas);
const viewPoints = await points(viewer.houseRoot, viewerAtlas);
assert.deepEqual(viewPoints, runnerPoints);
const bakedRenderer = new Renderer();
bakedRenderer.getContext = () => undefined;
const sum = {texture: new RendererTypes.DataArrayTexture(), settled: true};
const ref = createReflections({renderer: bakedRenderer, scene: viewer.scene, plan, sum, camera: viewer.camera});
const maskBefore = new Map();
viewer.houseRoot.traverse(node => maskBefore.set(node, node.layers.mask));
const frame = createBakedFrame({renderer: bakedRenderer, scene: viewer.scene, plan, sum,
    points: await readPoints(await compressPoints(viewPoints.raw), viewPoints.raw.byteLength), presented: false, reflections: ref,
    manifest: {page: 1024, pages: runnerAtlas.room.pages, vertexPages: viewPoints.vertexPages, models: viewPoints.models}});
ref.apply(frame);
await frame.apply();
assert(frame.hasState());
maskBefore.forEach((mask, node) => assert.equal(node.layers.mask, mask));
assert.equal(frame.stats().depth.draws, 0);
frame.setPresented(true);
assert(frame.stats().depth.draws > 0);
assert(frame.stats().textureUnits <= 5);
const {color, depth, textureUnits, programs, addedVertexBytes} = frame.stats();
console.log('Demo Baked frame estimates', JSON.stringify({color, depth, textureUnits, programs, addedVertexBytes}));
frame.dispose();
ref.dispose();
sum.texture.dispose();
maskBefore.forEach((mask, node) => assert.equal(node.layers.mask, mask));
const lowReceivers = await captureBakedReceivers(low.houseRoot);
const lowAtlas = bakedAtlas(low.houseRoot, input.plan);
const lowKey = storedLayoutKey(lowAtlas, lowReceivers);
assert.equal(lowKey, '5dc296986af122fce0425d6e83014488', 'the Baked layout of the Low demo house is unchanged for BAKED_LAYOUT_VERSION');
console.log('Demo layout keys and pages', JSON.stringify({
    baked: bakeKey, low: lowKey, pages: runnerAtlas.room.pages,
    modelPoints: {total: runnerPoints.total, vertexPages: runnerPoints.vertexPages, hash: runnerPoints.hash},
}));

// Run the production mode selection against the same layer identities the bake
// exports. GPU work is the only stand-in in this lighting path.
const {mountModes} = await import(file('static/twin/live/modes.js'));
const {bakeLights} = await import(file('static/twin/bake/runtime.js'));
const {createBakedViewer} = await import(file('static/twin/baked/viewer.js'));
const {createLightSum} = await import(file('static/twin/baked/sum.js'));
const room = input.plan.buildings[0].rooms[0], house = input.plan.buildings[0];
const controlsHost = document.createElement('div');
controlsHost.id = 'twin-controls';
document.body.append(controlsHost);
const markers = Array.from({length: 7}, (_, i) => ({
    device_id: `d${i}`, entity_id: `light.d${i}`, kind:'light', placed:true,
    building:house.id, room:room.id, level:room.level, at:[3 + i, 4, 7],
}));
markers[0].accessories = [{kind:'light', entity_id:'light.trim'}];
const liveLayout = {markers, rooms:[{building:house.id, room:room.id, level:room.level}]};
viewer.plan.site.fire_pit = [
    {id:'pit-1', at:[12, 4], radius:2, entity:'switch.fire'},
    {id:'pit-2', at:[16, 4], radius:2, entity:'switch.fire'},
];
const {buildFirePit, fireFlameMaterial} = await import(file('static/twin/fire_pits.js'));
const fireGroup = new THREE.Group();
fireGroup.scale.setScalar(.3048);
viewer.scene.add(fireGroup);
const fireMaterials = new Map();
const firePlain = (name, color, extra = {}) => {
    if (!fireMaterials.has(name)) fireMaterials.set(name, extra.fireShader ? fireFlameMaterial() :
        new THREE.MeshStandardMaterial({name,color,...extra}));
    return fireMaterials.get(name);
};
for (const pit of viewer.plan.site.fire_pit) buildFirePit(fireGroup, pit, 0,
    {id:'fire_pit:' + pit.id, plain:firePlain, mat:() => new THREE.MeshStandardMaterial(), tier:'low'});
const states = Object.fromEntries([...markers.map(marker => [marker.entity_id,{state:'on',attributes:{}}]),
    ['light.trim',{state:'on',attributes:{}}], ['switch.fire',{state:'on',attributes:{}}]]);
const lights = bakeLights(liveLayout, viewer.houseRoot, viewer.plan);
const shared = lights.find(lamp => lamp.members?.includes('d0'));
assert.deepEqual(shared.members, ['d0', 'd0|light.trim']);
assert.equal(lights.find(lamp => lamp.device === 'switch.fire').emitters.length, 2);
const sumRGB = new Map(), visibleLow = [];
let requests = 0, reads = 0, lampUpdates = 0, modeUpdates = 0, glowLists = 0;
const sumRenderer = new CpuRenderer();
const actual = createBakedViewer({
    renderer: sumRenderer, scene: viewer.scene, camera: () => viewer.camera, status() {}, wake() {},
    onPresentation: shown => visibleLow.push(!shown),
    api: async () => Response.json({key:'mode-check', layout:'layout', pages:1, page:64,
        layers:lights.map((lamp,i) => ({id:`lamp-${i}`, lamp:lamp.device, kind:'lamp', scale:1, tiles:[0]}))}),
    modules: {
        validateBaked: manifest => manifest, lightSumSupported: () => true,
        loadBakedAtlas: async () => ({source, matchedVertices:1, missing:[], pages:1, page:64}), releaseBakedAtlas() {},
        sourceKey: () => source,
        createTileStore: () => ({want() {}, dispose() {}, stats:() => ({reads}), async tiles() {
            reads++;
            return {pixels:new Uint8Array(64 * 2048 * 4).fill(200), failed:[]};
        }}),
        createLightSum(options) {
            const sum = createLightSum(options), setLamp = sum.setLamp;
            sum.setLamp = (id, rgb) => {lampUpdates++; sumRGB.set(id, rgb); setLamp(id, rgb);};
            return sum;
        },
        createDaylight: () => ({ready:true, settled:true, dispose() {}, stats() {}}),
        createBakedGlow: () => ({setLamps() {glowLists++;}, update() {}, dispose() {}}),
        createReflections: () => ({apply() {}, request() { requests++; }, step() { return false; }, dispose() {}, stats() {}}),
        createBakedFrame: () => ({apply:async () => {}, setLight() {}, hasState:() => true, hasChangedModels:() => false, sourceNodes:() => [],
            beforeRender() {}, setPresented() {}, dispose() {}, stats() {}}),
        daylightLook: () => ({apply() {}}),
    },
});
const sendLamps = actual.lamps;
let sentLampList;
actual.lamps = (...args) => {
    modeUpdates++;
    if (args[0].length) {
        sentLampList ??= args[0];
        assert.equal(args[0], sentLampList, 'live pushes and changes to lamp levels keep the mounted lamp array');
    }
    return sendLamps(...args);
};
Object.defineProperty(viewer, 'bakedViewer', {configurable:true, value:actual});
const live = {layout: () => liveLayout, peek: () => states, stale: () => false, looks: () => ({}),
    subscribe: () => () => {}};
const mode = mountModes(viewer, live);
mode.setMode('lights');
actual.light({look:{}});
await actual.rebuild({plan:viewer.plan, root:viewer.houseRoot});
let wash;
viewer.scene.traverse(node => { if (node.userData.lightWash) wash = node; });
assert(wash.parent.visible && wash.material.opacity > 0, 'Low still washes overflow lamps while loading');
assert.equal(sumRGB.get(shared.device)[0], 2);
assert.equal(sumRGB.get('switch.fire')[0], 1, 'multi-source fire uses the normalized level');
for (let i = 0; i < 40 && !actual.displayed; i++) {
    actual.step({still:false});
    await Promise.resolve();
}
assert(actual.displayed);
mode.draw();
assert.equal(wash.material.opacity, 0, 'Baked lamp membership clears the wash on presentation');
assert.deepEqual(visibleLow, [false]);
const beforePush = [modeUpdates, glowLists];
mode.update();
assert.deepEqual([modeUpdates, glowLists], beforePush, 'an identical live update leaves the Baked lamp and glow lists cached');
const beforePanel = new Map([...sumRGB].map(([id, rgb]) => [id, [...rgb]]));
const beforePanelStates = JSON.stringify(states);
const undoPanelLamp = mode.panelTestLamp({building:house.id, room:room.id});
assert.equal(typeof undoPanelLamp, 'function');
assert.notDeepEqual(sumRGB, beforePanel, 'one locally overridden baked lamp changes the sum');
undoPanelLamp();
assert.deepEqual(sumRGB, beforePanel, 'the exact baked lamp tints are restored');
assert.equal(JSON.stringify(states), beforePanelStates, 'no device state is changed');
for (const place of [{building:house.id, room:'room-without-lamps'}, {building:'elsewhere', room:'none'}]) {
    const undo = mode.panelTestLamp(place);
    assert.equal(typeof undo, 'function', 'a room without a baked lamp borrows another one');
    assert.notDeepEqual(sumRGB, beforePanel);
    undo();
    assert.deepEqual(sumRGB, beforePanel, 'the borrowed lamp is restored');
}
states['switch.fire'].state = 'off';
mode.update();
assert.deepEqual(sumRGB.get('switch.fire'), [0,0,0]);
states['switch.fire'].state = 'on';
mode.update();
assert.equal(sumRGB.get('switch.fire')[0], 1);
assert.equal(glowLists, beforePush[1], 'lamp levels can change without rebuilding the glow list');
const beforeFlicker = requests;
const beforeUpdates = [lampUpdates, modeUpdates];
const beforeSum = actual.stats().sum;
const originalClock = performance.now;
let fireClock = originalClock.call(performance), flame;
viewer.scene.traverse(node => {if (node.userData.fireFlame && node.visible) flame ??= node;});
assert(flame, 'the running fire has its own animated material');
const beforeTime = flame.material.uniforms.time.value;
try {
    Object.defineProperty(performance, 'now', {configurable:true, value:() => fireClock});
    for (let i = 0; i < 600; i++) {
        fireClock += 100;
        mode.draw();
        actual.step({still:false});
    }
} finally {delete performance.now;}
assert.notEqual(flame.material.uniforms.time.value, beforeTime);
assert.deepEqual([lampUpdates, modeUpdates], beforeUpdates, 'no sum mutations or lamp sync after the fire settles');
assert.deepEqual(actual.stats().sum, beforeSum, '60 seconds at 10 fps adds no batch, restart or read');
assert.equal(requests, beforeFlicker, 'fire flicker does not invalidate reflection captures');
mode.setModes([]);
actual.evening([{ids:['d0'], rgb:[255,201,138], intensity:.25}]);
assert.equal(actual.displayed, true);
assert.equal(sumRGB.get(shared.device)[0], .25, 'the synthetic evening light reaches the shared layer');
assert.deepEqual(sumRGB.get('d1'), [0,0,0]);
actual.evening([{ids:['no-layer'], rgb:[255,201,138], intensity:.25}]);
assert.equal(actual.displayed, true, 'sky and fill keep drawing without a lamp layer');
assert.deepEqual(sumRGB.get(shared.device), [0,0,0]);
mode.stop();
actual.dispose();
delete viewer.bakedViewer;
for (const view of [runner, viewer, low]) view.dispose();

// The public page keeps its initial status visible while Low mounts.
const bootHost = document.getElementById('twin-canvas');
const bootStatus = document.getElementById('twin-status');
bootStatus.hidden = false;
bootStatus.textContent = 'Loading the house preview';
let observedStatus;
const append = bootHost.appendChild.bind(bootHost);
bootHost.appendChild = node => {
    observedStatus ??= Boolean(bootStatus.hidden);
    return append(node);
};
location.search = '?tier=low';
const priorFetch = globalThis.fetch;
const priorInterval = globalThis.setInterval, intervals = [];
globalThis.setInterval = (...args) => {
    const interval = priorInterval(...args);
    intervals.push(interval);
    return interval;
};
globalThis.fetch = async address => {
    const path = String(address);
    if (path.endsWith('/api/house/twin')) return Response.json({plan:input.plan, kit_id:'demo',
        revision:{round:1, kit_id:'demo'}});
    if (path.endsWith('/kit/demo')) return Response.json(input.kit);
    if (path.endsWith('/revision')) return Response.json({round:1, kit_id:'demo'});
    return priorFetch(address);
};
try {
    await import(file('static/twin/twin_view.js') + '?check-loading-order');
    for (let i = 0; i < 200 && !bootStatus.hidden; i++) await new Promise(resolve => setTimeout(resolve, 10));
    assert.equal(observedStatus, false);
    assert.equal(bootStatus.hidden, true);
} finally {
    window.dispatchEvent(new Event('pagehide'));
    window.__twin?.dispose();
    for (const interval of intervals) clearInterval(interval);
    globalThis.setInterval = priorInterval;
    globalThis.fetch = priorFetch;
}
"""


ENVIRONMENT_HOOKS = r"""
const environmentRequests=[], skyControllers=[];
let samplerCount=0, holdMeasurement=false;
registerHooks({resolve(spec,ctx,next){
 if(spec==='./sky/environment_light.js'&&ctx.parentURL?.endsWith('/twin_view.js')){
  const url=next(spec,ctx).url;
  return {url:data(`export * from '${url}'; export const createEnvironmentLight=(renderer)=>globalThis.environmentSampler(renderer);`),shortCircuit:true};
 }
 if(spec==='./sky/atmosphere.js'&&ctx.parentURL?.endsWith('/twin_view.js')){
  const url=next(spec,ctx).url;
  return {url:data(`export * from '${url}'; import {createSky as real} from '${url}'; export const createSky=(...args)=>globalThis.environmentSky(real(...args));`),shortCircuit:true};
 }
 return next(spec,ctx);
}});
globalThis.environmentSampler=renderer=>{
 samplerCount++;
 return {measure(texture,side){return new Promise(resolve=>{
  environmentRequests.push({texture,side,resolve});if(!holdMeasurement)resolve(null);
 });},dispose(){}};
};
globalThis.environmentSky=sky=>{
 const control={sky,pending:false,refresh:false};skyControllers.push(control);
 Object.defineProperty(sky,'pending',{get:()=>control.pending});
 sky.frame=()=>{const result=control.refresh;control.refresh=false;control.pending=false;return result;};
 return sky;
};
// Change clear weather metadata independently of the sky, as live wind or
// temperature updates do. The real preview controller still triggers the step.
globalThis.clearTemperature=10;
registerHooks({resolve(spec,ctx,next){
 if(spec==='./sky/weather.js'&&ctx.parentURL?.endsWith('/twin_view.js')){
  const url=next(spec,ctx).url;
  return {url:data(`export * from '${url}'; import {createWeatherPreview as real} from '${url}';
   export const createWeatherPreview=(...args)=>{const p=real(...args),get=p.get;
    p.get=()=>{const w=get();return w?.preview==='clear'?{...w,temperatureC:globalThis.clearTemperature}:w;};return p;};`),shortCircuit:true};
 }
 return next(spec,ctx);
}});
"""

ENVIRONMENT = MOUNT[:MOUNT.index("for (const tier of")].replace(
    "const {mountTwin}", ENVIRONMENT_HOOKS + "\nconst {mountTwin}") + r"""
const flush=async()=>{for(let i=0;i<20;i++)await Promise.resolve();};
for(const tier of ['high','low','medium','max']){
 location.search='?test=1&tier='+tier;
 const view=await mount({viewer:true,tier,bake:false});
 skyControllers.at(-1).refresh=true;view.renderer3.animationLoop();
 assert.equal(samplerCount,0,'no sampler or extra measurement draw outside Baked');view.dispose();
}
location.search='?test=1&tier=baked';
const view=await mount({viewer:true,bake:{mount(view){view.bake={stop(){},fresh:()=>[],light(){}};}}}),control=skyControllers.at(-1);
for(let i=0;i<200&&!view.bakedViewer;i++)await new Promise(resolve=>setTimeout(resolve,10));
await flush();assert.equal(samplerCount,1);assert(view.bakedViewer,'real Baked viewer mounted');
assert(view.stats().environmentLight,'correction and count available before a bake is stored');
const lights=[];view.bakedViewer.light=sky=>lights.push(sky);
holdMeasurement=true;
const frame=()=>view.renderer3.animationLoop();
view.setWeatherPreview('clear');view.setClock('2026-06-21T16:00:00Z');await flush();
globalThis.clearTemperature=11;view.setClock('2026-06-21T16:05:00Z');await flush();
assert.deepEqual(view.stats().environmentLight.correction,{top:[1,1,1],bottom:[1,1,1]},'clear-to-clear metadata change keeps identity after time moves');
lights.length=0;
const before=environmentRequests.length;
control.refresh='drift';frame();await flush();assert.equal(environmentRequests.length,before,'drift never measures');
control.pending=true;view.setWeatherPreview('snow');await flush();
assert.equal(environmentRequests.length,before,'unfinished cube never measures');
assert.equal(lights.length,1,'weather supplies old correction immediately');
control.refresh=true;frame();await flush();assert.equal(environmentRequests.length,before+1,'weather measures once after completion');
const cpu=lights.at(-1).skyIrradiance,measured={top:cpu.top.map(v=>v*2),bottom:cpu.bottom.map(v=>v*3),side:[1,2,3]};
environmentRequests.at(-1).resolve(measured);await flush();
assert.equal(lights.length,2,'weather relights at most twice');
assert.deepEqual(lights.at(-1).skyIrradiance,{top:measured.top,bottom:measured.bottom});
const correction=view.stats().environmentLight.correction;
for(const [h,value] of [['top',2],['bottom',3]])correction[h].forEach(v=>assert(Number.isFinite(v)&&v>value*.8,`${h} ${v}`));
view.setClock('2026-06-21T16:00:00Z');await flush();
const startLight=lights.at(-1).skyIrradiance;
for(let step=1;step<=100;step++) {
 const minute=step<=50?step:100-step;
 view.setClock(new Date(Date.UTC(2026,5,21,16,minute)).toISOString());await flush();
}
for(const h of ['top','bottom'])lights.at(-1).skyIrradiance[h].forEach((v,i)=>assert(Math.abs(v-startLight[h][i])<=.01*Math.max(1e-9,startLight[h][i]),'scrub returns without drift'));
for(let minute=0;minute<10;minute++){
 const calls=lights.length;view.setClock(new Date(Date.UTC(2026,5,21,16,minute)).toISOString());await flush();
 const sky=lights.at(-1),applied=sky.skyIrradiance,stepCorrection=view.stats().environmentLight.correction;
 const pending=environmentRequests.at(-1);
 pending.resolve({top:applied.top.map(v=>v*1.01),bottom:applied.bottom,side:[1,2,3]});await flush();
 assert.equal(lights.length,calls+1,'minute has its existing light call only');
 assert.deepEqual(view.stats().environmentLight.correction,stepCorrection);
}
// Fog's own sky is several times a clear one: the light holds until fog is measured.
const heldTop=lights.at(-1).skyIrradiance.top,heldBottom=lights.at(-1).skyIrradiance.bottom;
view.setWeatherPreview('fog');await flush();
for(const [h,held] of [['top',heldTop],['bottom',heldBottom]]){const peak=Math.max(...held);
 lights.at(-1).skyIrradiance[h].forEach((v,i)=>assert(Math.abs(v-held[i])<=.05*peak,`weather change keeps the ${h} light: ${v} for ${held[i]}`));}
view.setWeatherPreview('snow');await flush();
view.setClock('2026-06-21T16:11:00Z');const replaced=environmentRequests.at(-1);
view.setClock('2026-06-21T16:12:00Z');let calls=lights.length;
replaced.resolve(measured);await flush();assert.equal(lights.length,calls,'new sky ignores late old sample');
const kept=view.stats().environmentLight.correction;
environmentRequests.at(-1).resolve(null);await flush();assert.deepEqual(view.stats().environmentLight.correction,kept);
view.setWeatherPreview('fog');await flush();
// Accept a fog measurement, so the held CPU light and correction are both fog's.
const fogCpu=lights.at(-1).skyIrradiance;
environmentRequests.at(-1).resolve({top:fogCpu.top.map(v=>v*1.4),bottom:fogCpu.bottom.map(v=>v*1.4),side:[1,2,3]});await flush();
assert(lights.at(-1).fog>0,'unlit regression starts from fog, whose CPU sky differs from clear');
const count=environmentRequests.length;
view.setUnlit(true);control.refresh=true;frame();await flush();assert.equal(environmentRequests.length,count);
assert(view.state.unlit);const beforeUnlit=lights.at(-1).skyIrradiance;view.setWeatherPreview('clear');await flush();assert.equal(view.weather.clouds.coverage,0);assert(view.state.unlit);
view.setUnlit(false);await flush();
for(const h of ['top','bottom'])lights.at(-1).skyIrradiance[h].forEach((v,i)=>assert(Math.abs(v-beforeUnlit[h][i])<1e-6,'unlit weather holds light'));
view.setClock('2026-06-21T16:13:00Z');const lost=environmentRequests.at(-1);calls=lights.length;
view.renderer3.domElement.dispatchEvent(new Event('webglcontextlost',{cancelable:true}));
lost.resolve(measured);await flush();assert.equal(lights.length,calls,'context loss ignores late sample');
control.refresh=true;frame();await flush();assert.equal(environmentRequests.at(-1),lost,'no measurement during context loss');
view.renderer3.domElement.dispatchEvent(new Event('webglcontextrestored'));await flush();
environmentRequests.at(-1).resolve(null);await flush();
const late=environmentRequests.at(-1),beforeLate=lights.length;
view.holdDrawing();late.resolve(measured);await flush();assert.equal(lights.length,beforeLate,'held draw ignores late result');
view.dispose();late.resolve(measured);await flush();
console.log('PASS mounted Baked: drift, deferred weather, correction, ten minute steps, unlit, held, disposed; other tiers never sample');
"""

if __name__ == '__main__':
    from test_twin_yard_reuse_js import PREFIX as YARD_PREFIX
    code, output = run_node(YARD_PREFIX + NEIGHBOURHOOD, {'root': ROOT.as_posix()})
    print(output, end='')
    assert code == 0
    failures = []
    for name, script in [('bounded reflections', BOUNDED_REFLECTIONS), ('pending opening', OPENING_PENDING), ('light changes', LIGHT_CHANGES), ('model inputs', MODEL_INPUTS), ('healing', HEALING), ('lifecycle', SCRIPT), ('models', MODELS), ('arrival', ARRIVAL)]:
        try:
            run(script)
        except AssertionError:
            failures.append(name)
    assert not failures, failures
    sys.path.insert(0, str(ROOT))
    from services.twin_library import kit
    from tools.demo_seed import demo_furniture_glbs, demo_plan

    furniture = {key: b64encode(data).decode('ascii') for key, (_, _, data) in demo_furniture_glbs().items()}
    plan = demo_plan()
    for opening in plan['buildings'][0]['openings']:
        if opening['kind'] == 'window':
            opening.update(grille_rows=2, grille_cols=2)
    code, output = run_node(PRELUDE + ENVIRONMENT, {'root': ROOT.as_posix(), 'plan': plan,
                            'kit': kit('modern_farmhouse')}, timeout=300)
    print(output, end='')
    assert code == 0
    code, output = run_node(PRELUDE + MOUNT, {'root': ROOT.as_posix(), 'plan': plan,
                            'kit': kit('modern_farmhouse'), 'furniture': furniture}, timeout=300)
    print(output, end='')
    assert code == 0
