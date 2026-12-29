"""Real mounted twin clock/light flags and editor dial, in node; no Chromium."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from twin_editor_dom import PRELUDE, run_node

DRIVER = PRELUDE + r"""
const {lookAt, modelDirection, resolveSite, previewDate, NIGHT_BRIGHTNESS_DEFAULT, NIGHT_BRIGHTNESS_STORAGE_KEY, readNightBrightness, writeNightBrightness, clampNightBrightness} = await import(file('static/twin/sky/look.js'));
const {mountNightBrightness} = await import(file('static/twin/sky/time_scrub.js'));
const {mountTwin} = await import(file('static/twin/twin_view.js'));
const {createPlace} = await import(file('static/twin/editor/place.js'));
const {mountGlanceSettings} = await import(file('static/twin/live/glance_settings.js'));
await test('mounted neighbour glow responds to clock, owner brightness and unlit on both tiers',async()=>{
 const savedFetch=globalThis.fetch,savedSearch=location.search;
 location.search='?neighbourhood=1';
 // Near enough for Low, which draws no plain-house windows past 100 ft from the lot.
 const houses=Array.from({length:30},(_,i)=>({id:'night-house-'+i,outline:[[130,0],[160,0],[160,20],[130,20]],local:{origin:[130,0],angle_deg:0},
  height_ft:15,height_source:'estimate',estimated:true,storeys:1,plate_ft:10,
  sections:[{kind:'hip',ridge:'x',rect:[0,0,30,20],pitch:6,plate:10,overhang:1}],front:0,
  openings:[{kind:'window',edge:0,at_ft:10,width_ft:3,height_ft:4,sill_ft:2,storey:0}],stoop:null,
  finish:{cladding:'siding',wall:'#aabbcc',roof_material:'roof',roof:'#445566',trim:'#dddccc'},shrubs:[],trees:[]}));
 const map={status:'ready',version:2,style:{name:'Demo',source:'plan',stamp:'style-1'},stamp:'night-test',fetched_at:'2026-12-11T00:00:00Z',missing:['elevation'],radius_ft:1100,
  frame:{bearing_deg:0,bearing_source:'default',anchor:'geocode',shift_ft:[0,0]},ground:null,houses,roads:[],cover:[]};
 globalThis.fetch=async(url,...args)=>String(url).endsWith('api/house/twin/neighbourhood')?{ok:true,json:async()=>map}:savedFetch(url,...args);
 try{for(const tier of ['high','low']){
  const plan=structuredClone(input.plan);plan.site={...plan.site,lot:[[-30,-30],[60,-30],[60,60],[-30,60]]};
  const v=await mountTwin(new Element(),{plan,kit:{materials:{}},tier,bake:false,site:{lat:40,lon:-75,front_bearing_deg:180,source:'home_location'}});
  try{
   assert.equal(await v.neighbourhood.ready,true);
   const mesh=v.neighbourhood.group.getObjectByName('neighbourhood-house-opening-lit'),m=mesh.material,geo=mesh.geometry;
   v.setTime('day');assert.equal(m.emissiveIntensity,0);
   v.setTime('night');assert.ok(m.emissiveIntensity>0);const night=m.emissiveIntensity;
   v.setNightBrightness(0,{persist:false});const dark=m.emissiveIntensity;
   v.setNightBrightness(1,{persist:false});assert.ok(m.emissiveIntensity>night&&night>dark);
   v.setUnlit(true);assert.equal(m.emissiveIntensity,0);v.setUnlit(false);assert.ok(m.emissiveIntensity>night);
   assert.equal(mesh.geometry,geo);assert.equal(mesh.material,m);
  }finally{v.dispose();}
 }}finally{globalThis.fetch=savedFetch;location.search=savedSearch;}
});
await test('neighbour windows share the lamp threshold, ramp at dusk and follow night brightness',()=>{
 for(const nightBrightness of [0,.5,1]){
  let previous=0;
  for(const altitude of [45,6,0,-3,-4,-6,-9,-12,-20]){
   const look=lookAt(altitude,undefined,{nightBrightness});
   if(altitude>=-3)assert.equal(look.windowGlow,0);
   else assert.ok(look.windowGlow>0&&look.lamps);
   assert.ok(look.windowGlow>=previous);previous=look.windowGlow;
  }
 }
 assert.ok(lookAt(-20,undefined,{nightBrightness:1}).windowGlow>lookAt(-20,undefined,{nightBrightness:0}).windowGlow);
});
await test('continuous colour/intensity at all four band edges', () => {
  for (const edge of [-12,-6,0,6]) {
    const a = lookAt(edge - 1e-6, {altitude:.5,fraction:1}), b = lookAt(edge + 1e-6, {altitude:.5,fraction:1});
    for (const key of ['background','ambient','environment','exposure','sunColor','sun','moon']) {
      const aa = [].concat(a[key]), bb = [].concat(b[key]);
      aa.forEach((v,i) => assert.ok(Math.abs(v-bb[i]) < 1e-5, key + ' at ' + edge));
    }
  }
  for (const edge of [-12,-6,0,6]) {
    const a = lookAt(edge - 1e-6, {altitude:.5,fraction:1}, {shadows:true}), b = lookAt(edge + 1e-6, {altitude:.5,fraction:1}, {shadows:true});
    for (const key of ['ambient','environment','sun']) assert.ok(Math.abs(a[key]-b[key]) < 1e-4, 'shadowed ' + key + ' at ' + edge);
  }
  const flat = lookAt(40), lit = lookAt(40, undefined, {shadows:true});
  assert.deepEqual([flat.sun,flat.ambient,flat.environment],[3,1.8,.65],'views without sun shadows keep their fill');
  assert.deepEqual([lit.sun,lit.ambient,lit.environment],[7,.5,.4],'the sun carries the day where it casts shadows');
  assert.deepEqual(lookAt(-20,undefined,{shadows:true}).ambient,lookAt(-20).ambient,'night is the same either way');
  assert.ok(lookAt(-3.01).lamps); assert.ok(!lookAt(-3).lamps);
  assert.equal(lookAt(-20, {altitude:-.1,fraction:1}).moon, 0);
  assert.equal(lookAt(-20, {altitude:1,fraction:0}).moon, 0);
});
await test('front bearing follows the street normal, plan -y / three +z', () => {
  const street = modelDirection(Math.PI, 0, 180);
  street.forEach((v,i) => assert.ok(Math.abs(v-[0,0,1][i]) < 1e-12));
  // Street south: north is plan +y / three -z, east is plan +x / three +x.
  const east = modelDirection(Math.PI/2, 0, 180);
  east.forEach((v,i) => assert.ok(Math.abs(v-[1,0,0][i]) < 1e-12));
  const a = modelDirection(Math.PI, Math.PI/4, 180);
  const b = modelDirection(Math.PI/2, Math.PI/4, 90);
  assert.deepEqual(a,b);
  const back = modelDirection(0,Math.PI/4,180);
  assert.ok(a[0]*back[0] + a[2]*back[2] < 0);
});
await test('default longitude and previews use the site clock and DST', () => {
  const date = new Date('2026-06-21T17:00:00Z');
  const fallback = resolveSite({source:'default',lat:40,lon:null},date);
  assert.equal(fallback.lon,-date.getTimezoneOffset()/60*15);
  const site = {lat:40,lon:-75,timezone:'America/New_York'};
  assert.equal(previewDate(date,'day',site).toISOString(),'2026-06-21T16:00:00.000Z');
  assert.equal(previewDate(date,'night',site).toISOString(),'2026-06-22T03:00:00.000Z');
  assert.equal(previewDate(date,'now',site).toISOString(),date.toISOString());
  assert.equal(previewDate(date,'day',{lon:-75}).toISOString(),'2026-06-21T17:00:00.000Z');
});
let view, minuteTick;
await test('mounted view keeps every light/environment flag at noon dusk midnight', async () => {
  const oldInterval = globalThis.setInterval;
  globalThis.setInterval = (fn,ms) => { if(ms===60000) minuteTick=fn; return oldInterval(fn,ms); };
  try {
  view = await mountTwin(new Element(), {plan:input.plan,kit:{materials:{}},tier:'low',bake:false,
    site:{lat:40,lon:-75,front_bearing_deg:180,source:'home_location',timezone:'America/New_York'}});
  } finally { globalThis.setInterval=oldInterval; }
  const flags = () => {
    const out = [];
    view.scene.traverse(o => {if(o.isLight) out.push([o.uuid,o.visible,o.castShadow]);});
    return {lights:out,environment:!!view.scene.environment};
  };
  assert.equal(view.state.time,'now');
  let warm = 0; view.onTimeLook = () => warm++;
  view.setClock('2026-06-21T17:00:00Z'); const noon = flags(), env = view.scene.environment;
  const cube = view.scene.background;
  assert.ok(cube.isCubeTexture && env.isPMREMTexture,'the viewer draws and lights with the sky');
  const sun = view.scene.getObjectByName('real-sun'), moon = view.scene.getObjectByName('real-moon');
  assert.ok(sun.intensity>0); assert.equal(moon.castShadow,false);
  sun.shadow.needsUpdate = false;
  view.setClock('2026-06-22T00:40:00Z'); assert.deepEqual(flags(),noon);
  view.setClock('2026-06-22T05:00:00Z'); assert.deepEqual(flags(),noon);
  assert.equal(sun.intensity,0); assert.equal(view.scene.environment,env);
  assert.equal(view.scene.background,cube);
  assert.equal(sun.shadow.needsUpdate,false,'no sun shadow refresh within a minute');
  assert.notEqual(view.renderer3.shadowMap.autoUpdate,false,'HA lamp shadows keep renderer updates');
  assert.ok(warm>=3,'time-look callbacks retained');
  const beforeTick=warm; minuteTick(); assert.equal(warm,beforeTick+1,'registered minute callback exercises the clock path');
  assert.ok(view.roomLights.every(l=>l.intensity>=0));
});
await test('the minute clock keeps queued viewer shaders; a changed look starts them again', async () => {
  const proto = Object.getPrototypeOf(view.renderer3), saved = proto.createProgramWarmup, oldInterval = globalThis.setInterval;
  let tick, linked = true, walks = 0, viewer;
  proto.createProgramWarmup = () => { walks++; return [{isReady:() => linked, getUniforms() {}}].values(); };
  globalThis.setInterval = (fn,ms) => { if (ms===60000) tick = fn; return oldInterval(fn,ms); };
  try {
    viewer = await mountTwin(new Element(), {plan:input.plan,kit:{materials:{}},tier:'low',bake:false,
      site:{lat:40,lon:-75,front_bearing_deg:180,source:'home_location',timezone:'America/New_York'}});
    globalThis.setInterval = oldInterval;
    assert.equal(typeof viewer.warmViewerObjects, 'function', 'the viewer owns a shader queue');
    viewer.setClock('2026-06-21T17:00:00Z');
    let looks = 0, done = false; viewer.onTimeLook = () => looks++;
    linked = false; walks = 0;
    viewer.warmViewerObjects(viewer.scene).then(ready => { done = ready; });
    assert.equal(walks, 1);
    tick(); viewer.setClock('2026-06-22T05:00:00Z');
    await new Promise(resolve => setTimeout(resolve, 40));
    assert.equal(walks, 1, 'the queued shaders were not walked again');
    assert.equal(looks, 0); assert.equal(done, false);
    viewer.setUnlit(true);
    await new Promise(resolve => setTimeout(resolve, 5));
    assert.ok(walks >= 2, 'Unlit changes the program keys');
    linked = true;
    // The queue finishes in its own time; a busy PC took 149 ms.
    for (let i = 0; i < 2000 && !done; i++) await new Promise(resolve => setTimeout(resolve, 10));
    assert.equal(done, true);
  } finally { globalThis.setInterval = oldInterval; viewer?.dispose();
    if (saved) proto.createProgramWarmup = saved; else delete proto.createProgramWarmup; }
});
await test('viewer weather updates fixed textures and lights; editor ignores weather', async () => {
  const viewer=await mountTwin(new Element(),{plan:input.plan,kit:{materials:{}},tier:'low',bake:false});
  const host=new Element();host.className='editor-shell';
  const editor=await mountTwin(host,{plan:input.plan,kit:{materials:{}},tier:'low',bake:false});
  let stale=false;const states={'weather.a':{state:'sunny'}};
  try {
    for(const v of [viewer,editor]) {v.live={peek:()=>states,stale:()=>stale,draw(){},stop(){}};v.setTime('day');}
    const cube=viewer.scene.background,env=viewer.scene.environment,sun=viewer.scene.getObjectByName('real-sun');
    const clear=sun.intensity,hemisphere=viewer.scene.children.find(o=>o.isHemisphereLight),fill=hemisphere.intensity,environment=viewer.scene.environmentIntensity;
    states['weather.a'].state='cloudy';states['weather.a'].attributes={cloud_coverage:100};viewer.render();editor.render();
    assert.equal(viewer.scene.background,cube);assert.equal(viewer.scene.environment,env);
    assert.equal(sun.intensity,clear);assert.equal(viewer.clouds.uniforms.cloudCoverage.value,1,'the cloud grid owns extinction');assert.equal(hemisphere.intensity,fill*1.35);assert.equal(viewer.scene.environmentIntensity,environment*1.35);
    assert.equal(editor.scene.getObjectByName('real-sun').intensity,clear,'editor has no live weather');
    states['weather.b']={state:'sunny'};viewer.setWeatherEntity('weather.b');assert.equal(sun.intensity,clear);
    viewer.setWeatherEntity(null);assert.equal(sun.intensity,clear);assert.equal(viewer.clouds.uniforms.cloudCoverage.value,1);
    stale=true;viewer.render();assert.equal(sun.intensity,clear);
    viewer.setTime('night');assert.equal(viewer.scene.background,cube);assert.equal(viewer.scene.environment,env);
    editor.setTime('night');assert.ok(editor.scene.background.isCubeTexture);
    editor.setUnlit(true);assert.equal(editor.scene.environment,null);assert.ok(editor.scene.background.isColor);
    assert.equal(editor.scene.background.getHexString(),'171e27');
    editor.setUnlit(false);assert.ok(editor.scene.background.isCubeTexture);
  } finally {viewer.dispose();editor.dispose();}
});
await test('glance preferences deliver the chosen weather entity to the mounted viewer', async () => {
  const viewer=await mountTwin(new Element(),{plan:input.plan,kit:{materials:{}},tier:'low',bake:false});
  let preferences={weather_entity:'weather.chosen',can_edit:false};
  const settings=mountGlanceSettings(viewer,{configure(){}},{configure(){}},{api:async()=>({ok:true,json:async()=>preferences})});
  try {
    viewer.live={peek:()=>({'weather.first':{state:'sunny',attributes:{friendly_name:'Alpha'}},'weather.chosen':{state:'cloudy',attributes:{friendly_name:'Zulu'}}}),stale:()=>false,draw(){},stop(){}};
    viewer.setTime('day');await settings.reload();
    assert.equal(viewer.scene.getObjectByName('real-sun').intensity,3);assert.equal(viewer.clouds.uniforms.cloudCoverage.value,.85);
    preferences={weather_entity:null,can_edit:false};await settings.reload();
    assert.equal(viewer.scene.getObjectByName('real-sun').intensity,3);
  } finally {settings.stop();viewer.dispose();}
});
await test('preview modes, idle return, minute tick, and clock test hook', async () => {
  const oldTimeout = globalThis.setTimeout, oldClear = globalThis.clearTimeout;
  let idle;
  globalThis.setTimeout = (fn,ms) => ms===120000 ? (idle=fn,12345) : oldTimeout(fn,ms);
  globalThis.clearTimeout = id => id===12345 ? undefined : oldClear(id);
  try {
    view.setTime('day'); assert.equal(view.state.time,'day');
    assert.ok(view.scene.getObjectByName('real-sun').intensity>0);
    view.setTime('night'); assert.equal(view.state.time,'night');
    assert.equal(view.scene.getObjectByName('real-sun').intensity,0);
    idle(); assert.equal(view.state.time,'now');
    view.setTime('day'); view.setTime('now'); assert.equal(view.state.time,'now');
    assert.throws(()=>view.setClock('bad clock'));
    view.setClock(null);
  } finally { globalThis.setTimeout=oldTimeout; globalThis.clearTimeout=oldClear; view.dispose(); }
});
await test('facing dial pointer/keyboard/typed save and reload use the placement path', async () => {
  const el = id => document.getElementById(id), requests=[];
  let sheets = {sources:[],page_roles:[],kinds:[],place:{buildings:[],lot:{front_bearing_deg:180},photo_tags:{}}};
  const place = createPlace({getSheets:()=>sheets,canEdit:()=>true,panel:{message(){}},reload:async()=>{},
    request:async(path,method,body)=>{requests.push({path,method,body});return{};}});
  place.sync(sheets,{});
  const dial=el('place-facing-dial'), degrees=el('place-facing-degrees');
  assert.equal(dial.getAttribute('aria-valuenow'),'180');
  await fire(dial,'keydown',{key:'ArrowRight'}); await fire(dial,'keyup',{key:'ArrowRight'});
  assert.deepEqual(requests.at(-1),{path:'place/lot/placement',method:'PUT',body:{front_bearing_deg:181}});
  degrees.value='90'; await fire(degrees,'input'); await fire(el('place-facing-form'),'submit');
  assert.equal(requests.at(-1).body.front_bearing_deg,90);
  dial.getBoundingClientRect = () => ({left:0,top:0,width:100,height:100});
  await fire(dial,'pointerdown',{pointerId:1,button:0,clientX:50,clientY:0});
  await fire(dial,'pointerup',{pointerId:1}); assert.equal(requests.at(-1).body.front_bearing_deg,0);
  sheets=structuredClone(sheets); sheets.place.lot.front_bearing_deg=271; place.sync(sheets,{});
  assert.equal(degrees.value,'271'); assert.equal(dial.getAttribute('aria-valuenow'),'271');
  assert.equal(el('place-facing-house').style.transform,'rotate(271deg)');
  sheets=structuredClone(sheets); Object.assign(sheets.place.lot,{map_bearing_deg:180,map_bearing_source:'footprint'});
  place.sync(sheets,{site:{front_bearing_deg:180,map_bearing_deg:180,map_bearing_source:'footprint'}});
  assert.equal(degrees.value,'180','map wins over a legacy dial without an override');
  assert.ok(el('place-facing-map-note').textContent.includes('180° (building footprint)'));
  await fire(el('place-facing-map'),'click');
  assert.deepEqual(requests.at(-1),{path:'place/lot/bearing/map',method:'POST',body:{}});
  place.sync(sheets,{site:{front_bearing_deg:271,front_bearing_source:'dial',map_bearing_deg:180,map_bearing_source:'street'}});
  assert.equal(degrees.value,'271','an explicit dial override survives the map');
  assert.ok(el('place-facing-map-note').textContent.includes('nearest street'));
  place.sync(sheets,{site:{front_bearing_deg:210,map_bearing_deg:210,map_bearing_source:'street'}});
  assert.equal(degrees.value,'210','state-only background completion refreshes the dial');
  place.sync(sheets,{site:{front_bearing_deg:271,front_bearing_source:'dial'}});
  assert.equal(el('place-facing-map').disabled,true,'a new location cannot use stale map data from sheets');
  assert.ok(el('place-facing-map-note').textContent.includes('unavailable'));
});
await test('high tier throttles only the sun and invalidates its shadow on rebuild', async () => {
  const previousQuery=location.search; location.search='?test=1&tier=high';
  let high;
  try {
    high = await mountTwin(new Element(), {plan:input.plan,kit:{materials:{}},tier:'high',bake:false});
    const sun=high.scene.getObjectByName('real-sun'), moon=high.scene.getObjectByName('real-moon');
    assert.equal(sun.castShadow,true); assert.equal(sun.shadow.autoUpdate,false);
    assert.equal(moon.castShadow,false); assert.notEqual(high.renderer3.shadowMap.autoUpdate,false);
    sun.shadow.needsUpdate=false;
    high.setClock('2026-06-21T12:00:00Z'); high.setClock('2026-06-22T00:00:00Z');
    assert.equal(sun.shadow.needsUpdate,false);
    high.setClock('2026-06-21T16:00:00Z',{shadows:true});
    assert.equal(sun.shadow.needsUpdate,true,'a capture pinning the clock draws the sun shadow for that clock');
    sun.shadow.needsUpdate=false;
    high.setClock('2026-06-21T16:00:30Z');
    assert.equal(sun.shadow.needsUpdate,false,'the pinned redraw restarts the minute gate');
    high.setView(high.levelKeys()[0]); assert.equal(sun.shadow.needsUpdate,true,'cutaway removes roof shadows');
    sun.shadow.needsUpdate=false;
    high.showLevels([]); assert.equal(sun.shadow.needsUpdate,true,'level visibility invalidates shadow casters');
    sun.shadow.needsUpdate=false;
    await high.rebuild(input.plan); assert.equal(sun.shadow.needsUpdate,true,'changed geometry refreshes shadows');
    sun.shadow.needsUpdate=false;
    high.setTime('day'); assert.equal(sun.shadow.needsUpdate,true,'a chosen time of day shows its shadows at once');
    assert.equal(sun.intensity,7);
    sun.shadow.needsUpdate=false;
    high.setTime('day'); assert.equal(sun.shadow.needsUpdate,false,'the same time again is not a move');
    const texel = 2 * sun.shadow.camera.right / sun.shadow.mapSize.x;
    assert.ok(sun.shadow.radius >= 1 && sun.shadow.radius <= 4);
    assert.ok(sun.shadow.radius * texel <= .0501, 'the soft edge stays within 5 cm');
  } finally { high?.dispose(); location.search=previousQuery; }
});
await test('rooms under a roof take a fraction of the sky, and only where the sun casts shadows', async () => {
  const {disposeObject} = await import(file('static/twin/twin_library.js')), THREE = await import('three');
  const indoor = v => { const out = []; for (const g of Object.values(v.groups.levels)) g.traverse(o => {
    for (const m of [].concat(o.material || [])) if (['interior_wall','floor','ceiling'].includes(m.name)) out.push(m); }); return out; };
  const previousQuery=location.search; location.search='?test=1&tier=high';
  let high, low;
  try {
    high = await mountTwin(new Element(), {plan:input.plan,kit:{materials:{}},tier:'high',bake:false});
    high.setTime('day'); high.render();
    const env = high.scene.environment, rooms = indoor(high);
    assert.ok(env && rooms.length, 'the fixture has rooms and a sky');
    for (const m of rooms) { assert.equal(m.envMap,env); assert.ok(Math.abs(m.envMapIntensity - .3 * .4) < 1e-9); }
    let outdoor = 0; high.scene.traverse(o => { for (const m of [].concat(o.material || [])) if (['siding','roof','trim'].includes(m.name)) { outdoor++; assert.equal(m.envMap,null); } });
    assert.ok(outdoor, 'outside surfaces keep the whole sky');
    high.setTime('night'); high.render();
    for (const m of indoor(high)) assert.ok(Math.abs(m.envMapIntensity - .3 * high.scene.environmentIntensity) < 1e-9);
    await high.rebuild(input.plan); high.setTime('day'); high.render();
    assert.ok(indoor(high).every(m => m.envMap === high.scene.environment), 'a rebuilt house is dimmed again');
    let disposed = 0; env.addEventListener('dispose', () => disposed++);
    const scrap = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshStandardMaterial({envMap: env}));
    disposeObject(scrap); assert.equal(disposed,0,'a discarded surface never takes the sky with it');
    location.search='?test=1&tier=low';
    low = await mountTwin(new Element(), {plan:input.plan,kit:{materials:{}},tier:'low',bake:false});
    low.setTime('day'); low.render();
    assert.ok(indoor(low).length && indoor(low).every(m => m.envMap === null), 'low quality is untouched');
  } finally { high?.dispose(); low?.dispose(); location.search=previousQuery; }
});
await test('night floor is brighter than before, dusk stays continuous/monotonic, and setting range maps as specified', () => {
  const darkest = lookAt(-20, undefined, { nightBrightness: 0 });
  const def = lookAt(-20);
  const brightest = lookAt(-20, undefined, { nightBrightness: 1 });
  // 0 reproduces the original darkest night floor.
  assert.deepEqual(darkest.background, [.035, .055, .10]);
  assert.equal(darkest.ambient, .09);
  assert.equal(darkest.environment, .015);
  assert.equal(darkest.exposure, 1.2);
  // Default (0.5) is clearly brighter than original; 1.0 is brighter still; exposure stays 1.2 so lamps keep contrast.
  assert.ok(def.ambient > darkest.ambient && def.environment > darkest.environment);
  assert.ok(brightest.ambient > def.ambient && brightest.environment > def.environment);
  assert.equal(def.exposure, 1.2); assert.equal(brightest.exposure, 1.2);
  assert.equal(def.lamps, true); assert.equal(brightest.lamps, true);
  // Continuity across all four band edges and monotonicity through dusk for every slider value.
  for (const nb of [0, .25, .5, .75, 1]) {
    for (const shadows of [false, true]) {
      for (const edge of [-12, -6, 0, 6]) {
        const a = lookAt(edge - 1e-6, { altitude: .5, fraction: 1 }, { shadows, nightBrightness: nb });
        const b = lookAt(edge + 1e-6, { altitude: .5, fraction: 1 }, { shadows, nightBrightness: nb });
        for (const key of ['background', 'ambient', 'environment', 'exposure', 'sun', 'moon']) {
          const aa = [].concat(a[key]), bb = [].concat(b[key]);
          aa.forEach((v, i) => assert.ok(Math.abs(v - bb[i]) < 1e-4, `${key} at ${edge} nb=${nb}`));
        }
      }
      let prevAmb = -1, prevEnv = -1;
      for (let alt = -24; alt <= 12; alt += 1) {
        const cur = lookAt(alt, undefined, { shadows, nightBrightness: nb });
        assert.ok(cur.ambient >= prevAmb - 1e-9, `monotonic ambient at ${alt} nb=${nb}`);
        assert.ok(cur.environment >= prevEnv - 1e-9, `monotonic env at ${alt} nb=${nb}`);
        prevAmb = cur.ambient; prevEnv = cur.environment;
      }
      // Daytime is unchanged across the entire slider range.
      const day = lookAt(40, undefined, { shadows, nightBrightness: nb });
      assert.equal(day.ambient, shadows ? .5 : 1.8);
      assert.equal(day.environment, shadows ? .4 : .65);
    }
  }
});
await test('night brightness persistence works and survives throwing localStorage', async () => {
  const store = new Map();
  const good = { getItem: k => store.has(k) ? store.get(k) : null, setItem: (k, v) => store.set(k, String(v)) };
  assert.equal(readNightBrightness(good), NIGHT_BRIGHTNESS_DEFAULT);
  assert.equal(writeNightBrightness(0, good), 0);
  assert.equal(readNightBrightness(good), 0);
  assert.equal(writeNightBrightness(1.7, good), 1);
  assert.equal(readNightBrightness(good), 1);
  assert.equal(writeNightBrightness(-0.4, good), 0);
  assert.equal(readNightBrightness(good), 0);
  store.set(NIGHT_BRIGHTNESS_STORAGE_KEY, 'not-a-number');
  assert.equal(readNightBrightness(good), NIGHT_BRIGHTNESS_DEFAULT);
  assert.equal(clampNightBrightness(NaN), NIGHT_BRIGHTNESS_DEFAULT);
  const broken = { getItem() { throw new Error('SecurityError'); }, setItem() { throw new Error('QuotaExceededError'); } };
  assert.equal(readNightBrightness(broken), NIGHT_BRIGHTNESS_DEFAULT);
  assert.equal(writeNightBrightness(.8, broken), .8);
  // Mounted viewer + slider with a throwing global localStorage.
  const origStorage = Object.getOwnPropertyDescriptor(globalThis, 'localStorage');
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, get() { throw new Error('blocked'); } });
  const host = new Element(), slider = new Element('input'), output = new Element('output');
  slider.id = 'twin-night-brightness'; output.id = 'twin-night-brightness-value';
  document.body.append(host, slider, output);
  let mounted, control;
  try {
    mounted = await mountTwin(host, { plan: input.plan, kit: { materials: {} }, tier: 'low', bake: false });
    mounted.setTime('night');
    control = mountNightBrightness(mounted, slider, { host, output });
    const hemi = mounted.scene.children.find(o => o.isHemisphereLight);
    assert.equal(mounted.nightBrightness, .5);
    assert.equal(slider.value, '50'); assert.equal(output.textContent, '50%');
    const midAmbient = hemi.intensity;
    assert.ok(midAmbient > .09);
    slider.value = '0'; await fire(slider, 'input'); await fire(slider, 'change');
    assert.equal(mounted.nightBrightness, 0);
    assert.equal(hemi.intensity, .09);
    assert.equal(mounted.scene.environmentIntensity, .015);
    assert.equal(output.textContent, '0%');
    slider.value = '100'; await fire(slider, 'input'); await fire(slider, 'change');
    assert.equal(mounted.nightBrightness, 1);
    assert.ok(hemi.intensity > midAmbient);
    assert.equal(output.textContent, '100%');
  } finally {
    control?.stop(); mounted?.dispose(); host.remove(); slider.remove(); output.remove();
    if (origStorage) Object.defineProperty(globalThis, 'localStorage', origStorage);
    else delete globalThis.localStorage;
  }
});
finish();
"""

if __name__ == '__main__':
    plan = json.loads((ROOT / 'tests/fixtures/twin_poolhouse.plan.json').read_text(encoding='utf-8'))
    code, out = run_node(DRIVER, {'root': ROOT.as_posix(), 'plan': plan})
    print(out)
    sys.exit(code or 0)
