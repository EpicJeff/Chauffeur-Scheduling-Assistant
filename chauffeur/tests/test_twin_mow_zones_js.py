"""Mowing overlays and hand controls executed with real THREE and DOM events."""
from twin_live_node_rig import run

DRIVER = r"""
const {mountMowing,registerMowing,hasMowing}=await import(file('static/twin/live/mow_zones.js'));
const {mowCutUniforms}=await import(file('static/twin/live/mow_cut.js'));
const {groundAt}=await import(file('static/twin/twin_ground.js'));
const {terrainGeometry}=await import(file('static/twin/twin_terrain_mesh.js'));
const zeroCut=mowCutUniforms.mowCut.value;
function sitePixel(x,y,channel=0){
 const tex=mowCutUniforms.mowCut.value,[minX,minY,invX,invY]=mowCutUniforms.mowCutXform.value.toArray();
 return tex.image.data[2*(Math.floor((y-minY)*invY*tex.image.height)*tex.image.width+Math.floor((x-minX)*invX*tex.image.width))+channel];
}
let definition;registerMowing(m=>definition=m);
assert.equal(definition.id,'mowing');assert.equal(definition.icon,'grass');assert.ok(definition.foreground({kind:'lawn_mower'}));
const checks=[],check=(n,f)=>checks.push([n,f]);
const {modes}=await import(file('static/twin/live/modes.js'));
async function fixture(count=3,modeIds=modes().map(m=>m.id).filter(id=>id!=='all')){
 const t=await rig({devices:[]});t.live.stop();
 const zones=Array.from({length:count},(_,i)=>({id:'z'+i,name:'Zone '+i,mower:i===2?'n':'m',area:'area'+i,
 polygon:[[i*12,0],[i*12+10,0],[i*12+10,10],[i*12,10],[i*12,0]]}));
 t.view.plan.site={lot:[[-5,-5],[40,-5],[40,15],[-5,15]],mow_zones:zones,furniture:[{id:'m',object_kind:'mower',name:'Clover',mower_entity:'lawn_mower.m'},
 {id:'n',object_kind:'mower',name:'Fern',mower_entity:'lawn_mower.n'}]};
 t.stale=false;t.available=true;t.blocked=null;t.sent=[];t.reply={ok:true,areas:['Front lawn']};
 t.states={'lawn_mower.m':{state:'mowing',attributes:{supported_features:7}},'lawn_mower.n':{state:'docked',attributes:{supported_features:1}},'sensor.progress':{state:'63'}};
 t.sources={};t.progress=new Map();t.job=null;t.jobReads=0;
 t.view.mowerPlanPoint=(id,{lat,lon})=>({x:lon,y:lat});t.view.setMowerJobProgress=(id,p)=>t.progress.set(id,p);
 t.current={layout:()=>({available:t.available,mower_sources:t.sources}),peek:()=>t.states,
 stale:()=>t.stale,hitMarker:()=>t.marker};
 t.areaReads=0;
 const api=async(url,opts)=>{if(url.endsWith('/job')){t.jobReads++;t.jobUrl=url;return {ok:true,json:async()=>({ha:t.available,job:url.includes('/m/')?t.job:(t.jobN || null)})};}
 if(!opts?.body){t.areaReads++;if(t.areaError)throw Error('Temporary area failure');return {ok:true,json:async()=>({ha:t.areaOffline?false:t.available,supported:!t.blocked,reason:t.blocked,areas:[]})};}
 t.sent.push({url,body:JSON.parse(opts.body)});return {ok:t.reply.ok,status:t.reply.status ?? (t.reply.ok?200:502),json:async()=>t.reply};};
 window.chfBase='/ingress/demo/';window.chfControlFetch=api;globalThis.fetch=api;
 t.effect=mountMowing({view:t.view,live:t.current,modeIds});t.effect.update(new Set(['mowing']));await wait(0);
 t.sheet=()=>document.querySelector('[data-mowing-bar]');t.labels=()=>document.querySelector('.twin-mowing-labels');
 t.button=name=>[...t.sheet().querySelectorAll('button')].find(b=>b.textContent===name);
 t.choose=async(i,extra={})=>{const p=new THREE.Vector3((i*12+5)*.3048,.015,-5*.3048).project(t.camera);
 await t.tapAt([(p.x+1)*700,(1-p.y)*500],extra);};
 t.dispose=()=>{t.effect.stop();t.cleanup();delete window.chfBase;};return t;
}
check('zone taps release document controls and claim scene taps; drags stay unselected',async()=>{
 const t=await fixture(1),events=new AbortController();let releases=0,sceneTaps=0,claimed=false;
 try{
 document.addEventListener('pointerup',e=>{if(e.target===t.canvas){releases++;claimed=e.defaultPrevented;}},{signal:events.signal});
 t.canvas.addEventListener('pointerup',e=>{if(!e.defaultPrevented)sceneTaps++;},{signal:events.signal});
 await t.choose(0);
 assert.equal(releases,1,'zone pointerup must bubble to document controls');assert.equal(claimed,true);
 assert.equal(t.sheet().hidden,false);assert.match(t.sheet().textContent,/Zone 0/);assert.equal(sceneTaps,0);
 await t.choose(0);assert.equal(t.sheet().hidden,true);
 const p=new THREE.Vector3(5*.3048,.015,-5*.3048).project(t.camera),at=[(p.x+1)*700,(1-p.y)*500];
 t.pointer('pointerdown',at);t.pointer('pointermove',[at[0]+7,at[1]]);t.pointer('pointerup',at);
 assert.equal(t.sheet().hidden,true,'drag returning to its start still selects nothing');assert.equal(releases,3);
 }finally{events.abort();t.dispose();}
});
check('earlier canvas claims preserve zone selection and still release document controls',async()=>{
 const t=await fixture(1),events=new AbortController();let claim=true,releases=0;
 try{
 t.effect.stop();
 document.addEventListener('pointerup',e=>{if(e.target===t.canvas){releases++;assert.equal(e.defaultPrevented,true);}},{signal:events.signal});
 // Register before mounting zones so the rig dispatches the capture claim first too.
 t.canvas.addEventListener('pointerup',e=>{if(claim)e.preventDefault();},{capture:true,signal:events.signal});
 t.effect=mountMowing({view:t.view,live:t.current,modeIds:modes().map(m=>m.id).filter(id=>id!=='all')});
 t.effect.update(new Set(['mowing']));await wait(0);
 await t.choose(0);
 assert.equal(releases,1,'a claimed zone tap must reach document controls');
 assert.ok(!t.sheet() || t.sheet().hidden,'an earlier claim must prevent zone selection');
 claim=false;await t.choose(0);
 assert.equal(t.sheet().hidden,false);assert.match(t.sheet().textContent,/Zone 0/);
 claim=true;await t.tapAt([100,900]);
 assert.equal(releases,3,'a claimed empty-ground tap must reach document controls');
 assert.equal(t.sheet().hidden,false,'an earlier claim must not clear the selected zone');
 assert.match(t.sheet().textContent,/Zone 0/);
 // The same empty-ground tap clears selection when no earlier layer claims it.
 events.abort();await t.tapAt([100,900]);assert.equal(t.sheet().hidden,true);
 }finally{events.abort();t.dispose();}
});
check('blade tiers leave only faint uncut coverage; Low keeps cut colour and sheen',async()=>{
 const {TIERS}=await import(file('static/twin/twin_tiers.js'));
 const {COVERAGE_UNCUT_ALPHA_BLADES}=await import(file('static/twin/live/mow_zones.js'));
 assert.equal(COVERAGE_UNCUT_ALPHA_BLADES,.30);
 for(const tier of Object.keys(TIERS)){
  const t=await fixture(1);try{
   t.view.tier=tier;t.job={start:'tier',end:null,areas:['area0'],runs:[[[1,5,1],[2,5,9]]]};
   t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);
   const material=t.effect.warmObjects().find(o=>o.userData.mowCoverage).material,fs=material.fragmentShader;
   assert.deepEqual(Object.keys(material.uniforms),['mask']);
   assert.equal((fs.match(/uniform sampler2D/g)||[]).length,1);
   const alpha=fs.match(/mix\(([0-9.]+),([0-9.]+),cut\)/);assert.ok(alpha);
   assert.deepEqual(alpha.slice(1).map(Number),TIERS[tier].lawnBlades>0?[.3,0]:[.34,.5]);
   if(TIERS[tier].lawnBlades>0){assert.doesNotMatch(fs,/texelFetch|sheen|cutGreen/);}
   else {assert.match(fs,/1\.0\+0\.34\*sheen/);}
   const source=fs, version=material.version;
   t.effect.draw(new Set(['security']));t.effect.draw(new Set(['mowing']));
   assert.equal(material.fragmentShader,source);assert.equal(material.version,version);
  }finally{t.dispose();}
 }
});
check('docked mower refetches until end arrives, then fades without more polls',async()=>{
 const t=await fixture(1),realNow=Date.now;let now=Date.parse('2026-12-10T12:00:00Z');Date.now=()=>now;
 try{
 t.job={start:'open-job',end:null,areas:['area0'],runs:[[[1,5,1],[2,5,9]]]};
 t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);t.effect.draw(new Set(['security']));
 assert.equal(mowCutUniforms.mowCutFade.value,1);
 t.states['lawn_mower.m'].state='docked';t.effect.draw(new Set(['security']));
 const reads=t.jobReads;
 t.job={...t.job,end:new Date(now).toISOString()};
 now+=60000;t.effect.draw(new Set(['security']));await wait(0);t.effect.draw(new Set(['security']));
 assert.equal(t.jobReads,reads+1,'docked unfinished job must poll for its end');
 assert.ok(mowCutUniforms.mowCutFade.value<1);
 const faded=mowCutUniforms.mowCutFade.value;
 now+=3600000;t.effect.draw(new Set(['security']));await wait(0);
 assert.ok(mowCutUniforms.mowCutFade.value<faded);
 assert.equal(t.jobReads,reads+1,'finished job stops polling');
 }finally{Date.now=realNow;t.dispose();}
});
check('actual built grass controls trim and yard rebuilds refresh it',async()=>{
 const t=await fixture(1);try{
 t.view.tier='high';let built=false;t.view.hasGrassBlades=()=>built;
 t.job={start:'grass',end:null,areas:['area0'],runs:[[[1,5,1],[2,5,9]]]};
 t.host.dispatchEvent(new CustomEvent('twinyardrebuilt'));await wait(0);
 let fs=t.effect.warmObjects().find(o=>o.userData.mowCoverage).material.fragmentShader;
 assert.match(fs,/cutGreen/);assert.match(fs,/mix\(0\.34,0\.5,cut\)/);
 built=true;t.host.dispatchEvent(new CustomEvent('twinyardrebuilt'));await wait(0);
 fs=t.effect.warmObjects().find(o=>o.userData.mowCoverage).material.fragmentShader;
 assert.doesNotMatch(fs,/cutGreen/);assert.match(fs,/mix\(0\.3,0\.0,cut\)/);
 }finally{t.dispose();}
});
check('site CPU mask stays lazy with no job or no strokes until the first paint',async()=>{
 const t=await fixture(1),Bytes=globalThis.Uint8Array;
 const {siteCutSize}=await import(file('static/twin/live/mow_cut.js'));
 const {coverageBounds}=await import(file('static/twin/live/mow_coverage.js'));
 const size=siteCutSize(coverageBounds([t.view.plan.site.lot],2));let allocations=0;
 globalThis.Uint8Array=class extends Bytes{constructor(...args){super(...args);if(args[0]===size*size*2)allocations++;}};
 try{
 t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);
 assert.equal(allocations,0);assert.equal(mowCutUniforms.mowCut.value,zeroCut);
 t.job={start:'empty',end:null,areas:['area0'],runs:[]};
 t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);
 assert.equal(allocations,0);assert.equal(mowCutUniforms.mowCut.value,zeroCut);
 t.host.dispatchEvent(new CustomEvent('twinmowerfix',{detail:{id:'m',x:5,y:5,t:1,state:'mowing'}}));
 assert.equal(allocations,1);assert.equal(sitePixel(5,5),255);
 t.host.dispatchEvent(new CustomEvent('twinmowerfix',{detail:{id:'m',x:6,y:5,t:2,state:'mowing'}}));assert.equal(allocations,1);
 }finally{globalThis.Uint8Array=Bytes;t.dispose();}
});
check('unchanged job answers do not clear or repaint the site cut',async()=>{
 const t=await fixture(1),realNow=Date.now;let now=100000;Date.now=()=>now;
 try{
 t.job={start:'stable',end:null,areas:['area0'],runs:[[[1,5,1],[3,5,9]]]};
 t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);t.effect.draw(new Set(['security']));
 const mask=mowCutUniforms.mowCut.value.image.data,fill=mask.fill;let clears=0;
 mask.fill=function(...args){clears++;return fill.apply(this,args);};
 const reads=t.jobReads,version=mowCutUniforms.mowCut.value.version;
 t.job=structuredClone(t.job);now+=60000;t.effect.draw(new Set(['security']));await wait(0);t.effect.draw(new Set(['security']));
 assert.equal(t.jobReads,reads+1);assert.equal(clears,0);assert.equal(mowCutUniforms.mowCut.value.version,version);
 // A point inserted in the middle of a run must still fill a websocket gap.
 t.job={...t.job,runs:[[[1,5,1],[2,9,5],[3,5,9]]]};
 now+=60000;t.effect.draw(new Set(['security']));await wait(0);t.effect.draw(new Set(['security']));
 assert.equal(clears,1);assert.equal(sitePixel(5,9),255);
 t.job={...t.job,end:new Date(now).toISOString()};now+=60000;t.effect.draw(new Set(['security']));await wait(0);
 assert.equal(clears,1,'end-only change needs fade, not mask repaint');
 }finally{Date.now=realNow;t.dispose();}
});
check('gap fill keeps the newest heading across overlapping mowers',async()=>{
 const t=await fixture(3),realNow=Date.now;let now=100000;Date.now=()=>now;
 try{
 t.view.plan.site.mow_zones[2].polygon=t.view.plan.site.mow_zones[0].polygon;
 t.job={start:'m',end:null,areas:['area0'],runs:[[[1,5,1],[2,5,9]]]};
 t.jobN={start:'n',end:new Date(now).toISOString(),areas:['area2'],runs:[[[3,5,9],[4,5,1]]]};
 t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);
 assert.equal(sitePixel(5,5,1),128);
 now+=60000;t.effect.draw(new Set(['security']));await wait(0);
 assert.equal(sitePixel(5,5,1),128,'older refetched M history cannot overwrite newer N heading');
 }finally{Date.now=realNow;t.dispose();}
});
check('site cut paints history and live fixes outside Mowing; fade and teardown',async()=>{
 const t=await fixture(1),realNow=Date.now;let now=Date.parse('2026-12-10T12:00:00Z');Date.now=()=>now;
 try{
 t.effect.update(new Set(['security']));assert.equal(mowCutUniforms.mowCut.value,zeroCut);
 t.job={start:'cut',end:new Date(now-6*3600000).toISOString(),areas:['area0'],runs:[[[1,5,1],[2,5,9]]]};
 t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);t.effect.draw(new Set(['security']));
 assert.equal(sitePixel(5,5),255);assert.equal(mowCutUniforms.mowCutFade.value,.75);
 assert.ok(t.effect.warmObjects().every(o=>!o.visible),'existing overlays stay hidden');
 now+=60000;t.effect.draw(new Set(['security']));await wait(0);assert.ok(Math.abs(mowCutUniforms.mowCutFade.value-(.75-1/1440))<1e-10,'fade advances without a state change');
 t.job={...t.job,end:null};now+=60000;t.effect.draw(new Set(['security']));await wait(0);t.effect.draw(new Set(['security']));
 assert.equal(mowCutUniforms.mowCutFade.value,1);
 for(const [y,time]of [[5,3],[9,4]])t.host.dispatchEvent(new CustomEvent('twinmowerfix',{detail:{id:'m',x:9,y,t:time,state:'mowing'}}));
 assert.equal(sitePixel(9,7),255,'live segment paints the site texture in Security');
 const texture=mowCutUniforms.mowCut.value,version=texture.version;
 t.effect.draw(new Set(['security']));assert.equal(texture.version,version+1,'first live strokes upload after the idle interval');
 t.host.dispatchEvent(new CustomEvent('twinmowerfix',{detail:{id:'m',x:5,y:9,t:5,state:'mowing'}}));
 t.effect.draw(new Set(['security']));assert.equal(texture.version,version+1,'new strokes wait for the next upload interval');
 now+=500;t.effect.draw(new Set(['security']));assert.equal(texture.version,version+2);
 t.job=null;now+=60000;t.effect.draw(new Set(['security']));await wait(0);t.effect.draw(new Set(['security']));
 assert.ok(texture.image.data.every(v=>v===0));assert.equal(mowCutUniforms.mowCutFade.value,0);
 t.effect.stop();assert.equal(mowCutUniforms.mowCut.value,zeroCut);assert.equal(mowCutUniforms.mowCutFade.value,0);
 }finally{Date.now=realNow;t.dispose();}
});
check('new job and null job erase only that mower; rebuild and missing lot lifecycle',async()=>{
 const t=await fixture(3),realNow=Date.now;let now=100000;Date.now=()=>now;
 try{
 t.job={start:'old-m',end:null,areas:['area0'],runs:[[[1,5,1],[2,5,9]]]};
 t.jobN={start:'n',end:null,areas:['area2'],runs:[[[1,5,25],[2,5,33]]]};
 t.states['lawn_mower.n'].state='mowing';
 t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);t.effect.draw(new Set(['security']));
 assert.equal(sitePixel(5,5),255);assert.equal(sitePixel(29,5),255);
 t.host.dispatchEvent(new CustomEvent('twinmowerfix',{detail:{id:'n',x:33,y:9,t:3,state:'mowing'}}));
 t.job={start:'new-m',end:null,areas:['area0'],runs:[[[4,1,1],[5,1,9]]]};
 t.states['lawn_mower.m'].state='docked';t.effect.draw(new Set(['security']));
 t.states['lawn_mower.m'].state='mowing';t.effect.draw(new Set(['security']));await wait(0);
 assert.equal(sitePixel(5,5),0,'new job clears old mower M strokes');assert.equal(sitePixel(5,1),255);
 assert.equal(sitePixel(29,5),255,'other mower history survives');assert.equal(sitePixel(33,7),255,'other mower live strokes survive');
 t.job=null;now+=60000;t.effect.draw(new Set(['security']));await wait(0);
 assert.equal(sitePixel(5,1),0);assert.equal(sitePixel(29,5),255);assert.equal(sitePixel(33,7),255);
 const old=mowCutUniforms.mowCut.value;let disposed=0;old.addEventListener('dispose',()=>disposed++);
 t.view.plan.site.lot=[[-10,-10],[50,-10],[50,20],[-10,20]];
 t.host.dispatchEvent(new CustomEvent('twinyardrebuilt'));await wait(0);
 assert.equal(disposed,1);assert.notEqual(mowCutUniforms.mowCut.value,old);
 assert.deepEqual(mowCutUniforms.mowCutXform.value.toArray(),[-12,-12,1/64,1/34]);assert.equal(sitePixel(29,5),255);
 delete t.view.plan.site.lot;t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);
 assert.equal(mowCutUniforms.mowCut.value,zeroCut);assert.ok(t.effect.warmObjects().some(o=>o.userData.mowCoverage),'no lot preserves coverage overlays');
 }finally{Date.now=realNow;t.dispose();}
});
check('site repaint merges remaining mower history and live strokes in time order',async()=>{
 const t=await fixture(3),realNow=Date.now;let now=100000;Date.now=()=>now;
 try{
 t.job={start:'m',end:null,areas:['area0'],runs:[]};
 t.jobN={start:'n',end:null,areas:['area2'],runs:[[[1,5,25],[2,5,33]]]};
 t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);
 for(const [x,y,time]of [[33,5,3],[25,5,4]])t.host.dispatchEvent(new CustomEvent('twinmowerfix',{detail:{id:'n',x,y,t:time,state:'mowing'}}));
 assert.equal(sitePixel(29,5,1),128);
 t.job={...t.job,start:'reset'};now+=60000;t.effect.draw(new Set(['security']));await wait(0);
 assert.equal(sitePixel(29,5),255);assert.equal(sitePixel(29,5,1),128,'replayed older history cannot override live heading');
 }finally{Date.now=realNow;t.dispose();}
});
check('two merged draws, draped vertices, face map and colour-only selection',async()=>{
 const t=await fixture();try{
 const objects=t.effect.warmObjects();assert.equal(objects.length,2);const tint=objects.find(o=>o.isMesh),lines=objects.find(o=>o.isLineSegments);
 assert.ok(lines);assert.equal(tint.geometry.attributes.position.count,1800);
 assert.deepEqual(tint.userData.zoneTriangles,['z0','z1','z2'].flatMap(id=>Array(200).fill(id)));
 assert.equal(tint.userData.zoneTriangles.length,tint.geometry.attributes.position.count/3);
 assert.equal(tint.material.depthWrite,false);assert.equal(tint.material.vertexColors,true);assert.equal(tint.material.map,null);
 assert.equal(tint.material.forceSinglePass,true,'transparent DoubleSide must remain one draw');
 const geometry=tint.geometry,colors=geometry.attributes.color.array.slice();await t.choose(0);
 assert.match(t.sheet().textContent,/Zone 0/);assert.notDeepEqual(colors,geometry.attributes.color.array);assert.equal(tint.geometry,geometry);
 await t.choose(1,{shiftKey:true});assert.match(t.sheet().textContent,/Zone 0/);assert.match(t.sheet().textContent,/Zone 1/);
 await t.choose(0,{shiftKey:true});assert.doesNotMatch(t.sheet().textContent,/Zone 0/);
 await t.choose(1);assert.equal(t.sheet().hidden,true,'ordinary repeat tap toggles off');
 await t.choose(0);const p=new THREE.Vector3(17*.3048,.015,-5*.3048).project(t.camera);await t.holdAt([(p.x+1)*700,(1-p.y)*500],520);
 assert.match(t.sheet().textContent,/Zone 0/);assert.match(t.sheet().textContent,/Zone 1/);
 t.effect.update(new Set(['security']));assert.ok(objects.every(o=>!o.visible));assert.equal(t.labels().hidden,true);assert.equal(t.sheet().hidden,true);
 t.effect.update(new Set(['mowing']));t.effect.draw(new Set(['mowing']));assert.ok(objects.every(o=>o.visible));assert.equal(t.labels().hidden,false);
 t.marker={kind:'light'};await t.choose(2);assert.doesNotMatch(t.sheet().textContent,/Zone 2/);t.marker=null;
 await t.tapAt([100,900]);assert.equal(t.sheet().hidden,true);
 const model=new THREE.Mesh(new THREE.BoxGeometry(2,1,2),new THREE.MeshBasicMaterial());model.position.set(5*.3048,1,-5*.3048);t.view.scene.add(model);
 await t.choose(0);assert.equal(t.sheet().hidden,true,'a model in front of the zone keeps its tap');model.removeFromParent();model.geometry.dispose();model.material.dispose();
 t.pointer('pointerdown',[700,500]);t.pointer('pointermove',[720,500]);t.pointer('pointerup',[700,500]);
 assert.equal(t.sheet().hidden,true,'orbit drags do not become selection taps');
 }finally{t.dispose();}
});
check('sloped zones and coverage share the lawn lattice and sampled outlines',async()=>{
 for(const tier of [undefined,'high','low']){
 const t=await fixture(2);try{
 const FT=.3048,LIFT=.015,padEdge=4.25;
 t.view.tier=tier;
 t.view.plan.site.terraces=[{polygon:[[padEdge,-2],[20,-2],[20,12],[padEdge,12]],height:3}];
 t.job={start:'slope',end:null,areas:['area0','area1'],runs:[]};
 t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);
 const objects=t.effect.warmObjects(),tint=objects.find(o=>o.isMesh&&!o.userData.mowCoverage);
 const lines=objects.find(o=>o.isLineSegments),coverage=objects.filter(o=>o.userData.mowCoverage);
 assert.equal(objects.length,3);assert.equal(coverage.length,1);
 const count=g=>(g.index?.count ?? g.attributes.position.count)/3;
 const expected=t.view.plan.site.mow_zones.map(zone=>{
  const g=terrainGeometry(t.view.plan,zone.polygon.slice(0,-1),tier??'high');const n=count(g);g.dispose();return n;
 });
 assert.deepEqual(tint.userData.zoneTriangles,expected.flatMap((n,i)=>Array(n).fill('z'+i)));
 assert.equal(tint.userData.zoneTriangles.length,count(tint.geometry));
 assert.equal(tint.userData.zoneVertices.length,tint.geometry.attributes.position.count);
 tint.userData.zoneVertices.forEach((id,i)=>assert.equal(id,tint.userData.zoneTriangles[Math.floor(i/3)]));
 function onGround(mesh,lift){
  const p=mesh.geometry.attributes.position;
  for(let i=0;i<p.count;i++)assert.ok(Math.abs(p.getY(i)-(groundAt(t.view.plan,p.getX(i)/FT,-p.getZ(i)/FT)*FT+lift))<1e-4,'vertex follows local ground');
  return Array.from({length:p.count},(_,i)=>[p.getX(i)/FT,-p.getZ(i)/FT]);
 }
 const fillPoints=onGround(tint,LIFT);assert.ok(fillPoints.length>8);
 assert.ok(fillPoints.some(([x,y])=>Math.abs(x-padEdge)<1e-6&&y>0&&y<10),'interior pad-edge vertices');
 const edgePoints=onGround(lines,LIFT);
 for(const y of [0,10])assert.ok(edgePoints.some(([x,yy])=>Math.abs(x-padEdge)<2e-6&&Math.abs(yy-y)<1e-6),'outline samples the pad crossing');
 // Consecutive pairs run forwards along each edge, including inserted crossings.
 for(let i=0;i<edgePoints.length;i+=2){const [a,b]=edgePoints.slice(i,i+2);assert.ok(Math.hypot(b[0]-a[0],b[1]-a[1])<=1.00001);}
 const coveredPoints=onGround(coverage[0],LIFT+.006);
 assert.equal(count(coverage[0].geometry),expected.reduce((a,b)=>a+b,0));
 assert.ok(coveredPoints.some(([x,y])=>Math.abs(x-padEdge)<1e-6&&y>0&&y<10));
 for(const value of coverage[0].geometry.attributes.uv.array)assert.ok(value>=0&&value<=1,'coverage UV within bounds');
 console.log('triangles sloped '+(tier??'fallback')+': before 2+2, after '+expected.join('+')+', coverage '+count(coverage[0].geometry));
 }finally{t.dispose();}
 }
});
check('visible disabled reasons and grouping',async()=>{
 for(const reason of ['offline','unsupported','unlinked']){const t=await fixture();try{
 if(reason==='offline')t.available=false;
 if(reason==='unsupported'){t.blocked='This integration cannot mow by area.';t.effect.stop();t.effect=mountMowing({view:t.view,live:t.current,modeIds:modes().map(m=>m.id).filter(id=>id!=='all')});t.effect.update(new Set(['mowing']));}
 if(reason==='unlinked')t.view.plan.site.mow_zones[0].area=null;
 await t.choose(0);await wait(0);assert.equal(t.button('Mow').disabled,true);
 assert.match(t.sheet().textContent,reason==='offline'?/Home Assistant is not connected\./:reason==='unsupported'?/This integration cannot mow by area\./:/Link Zone 0 to a mower map area in the editor\./);
 }finally{t.dispose();}}
 const t=await fixture();try{await t.choose(0);await t.choose(2,{shiftKey:true});assert.equal(t.sheet().querySelectorAll('[data-mowing-mower]').length,2);
 assert.equal(t.sheet().querySelectorAll('button').filter(b=>b.textContent==='Stop').length,1);
 }finally{t.dispose();}
});
check('Mow, Stop and Dock requests, success and refusal',async()=>{
 const t=await fixture();try{
 await t.choose(0);await press(t.button('Stop'));await press(t.button('Dock'));
 assert.deepEqual(t.sent.slice(0,2).map(s=>s.body),['pause','dock'].map(service=>({domain:'lawn_mower',service,data:{entity_id:'lawn_mower.m'}})));
 assert.ok(t.sent.every(s=>s.url==='/ingress/demo/api/ha/card/service'));
 await press(t.button('Mow'));assert.deepEqual(t.sent.at(-1),{url:'/ingress/demo/api/house/twin/mowers/m/mow',body:{zones:['z0']}});
 assert.equal(t.sheet().hidden,true);assert.ok(t.alerts.includes('Mowing Front lawn'));
 await t.choose(0);t.reply={ok:false,detail:'The mower is charging.'};await press(t.button('Mow'));assert.match(t.sheet().textContent,/The mower is charging\./);
 assert.equal(t.sheet().hidden,false);
 t.reply={ok:false,status:403,detail:{message:'Area switches are disabled on this panel.',needs:'permission'}};
 await press(t.button('Mow'));assert.match(t.sheet().textContent,/Area switches are disabled on this panel\./);
 }finally{t.dispose();}
});
check('All draws zones but preserves scene taps; Mowing arms selection',async()=>{
 const t=await fixture();try{
 let sceneTaps=0;const sceneTap=e=>{if(!e.defaultPrevented)sceneTaps++;};t.canvas=t.view.renderer3.domElement;
 t.canvas.addEventListener('pointerup',sceneTap);
 for(const mode of ['all',new Set(['lights','climate','energy','security','mowing'])]){
 t.effect.update(mode);await t.choose(0);assert.ok(!t.sheet() || t.sheet().hidden);
 assert.ok(t.effect.warmObjects().every(o=>o.visible));
 }
 assert.equal(sceneTaps,2,'All must not stop the ring scene tap');
 t.effect.update(new Set(['mowing']));await t.choose(0);assert.equal(t.sheet().hidden,false);assert.equal(sceneTaps,2);
 assert.match(t.sheet().textContent,/Zone 0/);
 assert.ok([...t.labels().querySelectorAll('span')].every(n=>n.getAttribute('aria-pressed')===null));
 t.canvas.removeEventListener('pointerup',sceneTap);
 }finally{t.dispose();}
});
check('legend explains whether zones can be selected',async()=>{
 const t=await fixture();try{
 for(const mode of ['all',new Set(modes().map(m=>m.id).filter(id=>id!=='all'))]){
 t.effect.update(mode);assert.equal(t.effect.key().note,'Hold Mowing to select zones.');
 }
 t.effect.update(new Set(['mowing']));assert.match(t.effect.key().note,/^Tap a zone to select\./);
 }finally{t.dispose();}
});
check('All uses the registered ids when another mode is added',async()=>{
 const {isAllModes,modeName}=await import(file('static/twin/live/mode_state.js'));
 const ids=[...modes().map(m=>m.id).filter(id=>id!=='all'),'extra'];
 const partial=new Set(ids.slice(0,-1)),all=new Set(ids);
 assert.equal(modeName(partial,ids),'custom');assert.equal(isAllModes(partial,ids),false);
 assert.equal(isAllModes(all,ids),true);assert.equal(isAllModes('all',ids),true);
 const t=await fixture(1,ids);try{
 t.effect.update(all);await t.choose(0);assert.ok(!t.sheet() || t.sheet().hidden);
 t.effect.update(partial);await t.choose(0);assert.equal(t.sheet().hidden,false,'custom selection permits zone taps');
 }finally{t.dispose();}
});
check('failed and offline areas retry after 30 seconds and on stale recovery',async()=>{
 for(const failure of ['areaError','areaOffline']){
 const t=await fixture();const realNow=Date.now;let now=realNow();Date.now=()=>now;
 try{
 t[failure]=true;await t.choose(0);assert.equal(t.button('Mow').disabled,true);assert.equal(t.areaReads,1);
 t[failure]=false;now+=29999;t.effect.update(new Set(['mowing']));await wait(0);assert.equal(t.areaReads,1);
 now+=1;t.effect.update(new Set(['mowing']));await wait(0);
 assert.equal(t.areaReads,2);assert.equal(t.button('Mow').disabled,false);
 t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);assert.equal(t.areaReads,3,'rebuild clears successful entries too');
 t[failure]=true;t.host.dispatchEvent(new CustomEvent('twinyardrebuilt'));await wait(0);assert.equal(t.button('Mow').disabled,true);
 t.stale=true;t.effect.update(new Set(['mowing']));t[failure]=false;t.stale=false;t.effect.update(new Set(['mowing']));await wait(0);
 assert.equal(t.button('Mow').disabled,false);assert.equal(t.areaReads,5);
 }finally{Date.now=realNow;t.dispose();}
 }
});
check('offline mower alone does not mount the mode rig',async()=>{
 assert.equal(hasMowing({site:{furniture:[{object_kind:'mower'}]}}),false);
 const t=await rig({devices:[]});t.live.stop();t.view.plan.site={furniture:[{id:'m',object_kind:'mower'}]};
 try{t.live=await liveModule.mountLive(t.view,{api:async()=>({ok:true,json:async()=>({available:false})})});
 assert.equal(t.live,null);assert.equal(document.querySelector('[data-mode="mowing"]'),null);
 }finally{t.cleanup();}
});
check('no zones allocate no geometry, offline mode and retained mower path',async()=>{
 const t=await fixture(0);try{assert.equal(t.effect.warmObjects().length,0);}finally{t.dispose();}
 const t2=await rig({devices:[]});t2.live.stop();t2.view.plan.site={mow_zones:[{id:'z',polygon:[[0,0],[10,0],[0,10]]}],furniture:[{id:'m',object_kind:'mower',at:[20,20]}]};
 t2.live=await liveModule.mountLive(t2.view,{api:async()=>({ok:true,json:async()=>({available:false})})});
 try{assert.ok(t2.live);assert.ok(document.querySelector('[data-mode="mowing"]'));t2.live.setMode('mowing');
 const {mountMowers}=await import(file('static/twin/live/mowers.js'));const layer=mountMowers({view:t2.view,live:t2.live});layer.draw();
 t2.live.setMode('security');assert.ok(document.querySelector('[data-mower-label="m"]'));layer.stop();
 }finally{t2.cleanup();}
});
check('ground draping, concave triangles and warm-up through real modes',async()=>{
 const t=await fixture(1);try{
 t.view.plan.site.mow_zones[0].polygon=[[0,0],[10,0],[10,4],[4,4],[4,10],[0,10]];
 t.view.plan.site.terraces=[{polygon:[[-1,-1],[11,-1],[11,11],[-1,11]],height:3,blend:0}];
 t.host.dispatchEvent(new CustomEvent('twinyardrebuilt'));const tint=t.effect.warmObjects().find(o=>o.isMesh);
 assert.equal(tint.userData.zoneTriangles.length,128);
 const p=tint.geometry.attributes.position;
 for(let i=0;i<p.count;i+=3){
  const x=(p.getX(i)+p.getX(i+1)+p.getX(i+2))/(3*.3048),y=-(p.getZ(i)+p.getZ(i+1)+p.getZ(i+2))/(3*.3048);
  assert.ok(x<=4+1e-6||y<=4+1e-6,'triangles stay outside the concave cutout');
 }
 for(let i=0;i<tint.geometry.attributes.position.count;i++)assert.ok(Math.abs(tint.geometry.attributes.position.getY(i)-(3*.3048+.015))<1e-6);
 t.effect.stop();t.view.tier='high';const warmed=new Set();let compiles=0;
 t.view.renderer3.compileAsync=async(scene)=>{compiles++;scene.traverse(o=>{if(o.userData.twinMode==='mowing'){assert.equal(o.visible,true);warmed.add(o);}});};
 t.live=await liveModule.mountLive(t.view,{api:t.api});assert.equal(warmed.size,2);
 const count=compiles,geometry=[...warmed].map(o=>o.geometry);t.live.setMode('mowing');t.live.setMode('security');
 assert.equal(compiles,count,'mode toggles compile nothing');assert.deepEqual([...warmed].map(o=>o.geometry),geometry);assert.ok([...warmed].every(o=>!o.visible));
 }finally{t.dispose();}
});
check('modeIds is mandatory',async()=>{
 const t=await fixture(0);try{assert.throws(()=>mountMowing({view:t.view,live:t.current}),/mountMowing needs modeIds/);}finally{t.dispose();}
});
check('job coverage fetch, draped single draw, progress, live gaps, throttle and disposal',async()=>{
 const t=await fixture(1);const realNow=Date.now;let now=100000;Date.now=()=>now;
 try{
 t.job={start:'job1',end:null,areas:['area0'],runs:[[[1,5,1],[2,5,9]]]};
 t.sources.m={progress:'sensor.progress'};t.host.dispatchEvent(new CustomEvent('twinyardrebuilt'));await wait(0);
 const meshes=()=>t.effect.warmObjects().filter(o=>o.userData.mowCoverage);
 assert.equal(meshes().length,1);let mesh=meshes()[0],texture=mesh.material.uniforms.mask.value;
 assert.equal(t.jobUrl,'/ingress/demo/api/house/twin/mowers/m/job');
 assert.equal(mesh.geometry.attributes.position.count,600);assert.equal(texture.format,THREE.RGFormat);
 assert.equal(texture.internalFormat,'RG8');assert.equal(texture.image.data.length,1024*1024*2);assert.equal(texture.minFilter,THREE.LinearFilter);assert.equal(texture.generateMipmaps,false);
 assert.equal(texture.flipY,false);assert.ok(texture.image.data.some(v=>v===255));assert.equal(t.progress.get('m'),63);
 assert.deepEqual(Object.keys(mesh.material.uniforms),['mask'],'only one texture uniform');
 assert.equal(mesh.material.glslVersion,THREE.GLSL3);
 assert.equal(mesh.material.forceSinglePass,true);assert.equal(mesh.material.transparent,true);assert.equal(mesh.material.depthWrite,false);
 assert.equal(mesh.material.polygonOffset,true);assert.equal(mesh.material.polygonOffsetFactor,-2);assert.equal(mesh.material.polygonOffsetUnits,-2);
 assert.equal(mesh.renderOrder,3.5);assert.equal(mesh.userData.noOcclusion,true);assert.equal(mesh.userData.reflectionExclude,true);
 // The Node rig has real THREE materials but no WebGL context: inspect the mounted shader.
 const vs=mesh.material.vertexShader,fs=mesh.material.fragmentShader;
 assert.match(vs,/modelMatrix\s*\*\s*vec4\(position/);
 assert.match(fs,/texture\(mask,\s*vMaskUV\)\.r/,'cut remains linearly filtered');
 assert.match(fs,/vec2 nearest=texelFetch\(mask,texel,0\)\.rg/,'read cut and heading from the same nearest texel');
 assert.match(fs,/heading=nearest\.g\*/,'heading bypasses linear interpolation at the wrap seam');
 assert.match(fs,/heading\s*=.*6\.283185/);
 assert.match(fs,/vec2\(cos\(heading\),\s*-sin\(heading\)\)/,'plan Y is negative world Z');
 assert.match(fs,/cameraPosition\.xz\s*-\s*vWorldPos\.xz/);
 assert.match(fs,/-dot\(bendDir,\s*toCamera\)\s*\/\s*max\(length\(cameraPosition\s*-\s*vWorldPos\),\s*(?:0?\.001|1e-3)\)/,'sheen fades with view elevation');
 assert.match(fs,/step\(0\.5,\s*nearest\.r\)/,'sheen uses the nearest texel cut value, not the filtered edge');
 assert.match(fs,/1\.0\+0\.34\*sheen/,'keep the manager-tuned sheen strength');
 assert.match(fs,/valueNoise\(vWorldPos\.xz/,'uncut variation uses fixed metre coordinates');
 assert.match(fs,/out vec4 coverageColor/);

 t.effect.draw(new Set(['mowing']));const version=texture.version;
 const fix=(x,y,state='mowing',time=now)=>t.host.dispatchEvent(new CustomEvent('twinmowerfix',{detail:{id:'m',x,y,t:time,state}}));
 fix(9,5);fix(9,1,'mowing',now+1);t.effect.draw(new Set(['mowing']));assert.equal(texture.version,version);
 now+=499;t.effect.draw(new Set(['mowing']));assert.equal(texture.version,version);
 now++;t.effect.draw(new Set(['mowing']));assert.equal(texture.version,version+1);
 const before=texture.image.data.slice();fix(1,9,'paused');fix(9,9,'returning');
 assert.deepEqual(texture.image.data,before,'paused and returning never paint');
 t.states['lawn_mower.m'].state='paused';t.effect.draw(new Set(['mowing']));t.states['lawn_mower.m'].state='mowing';
 fix(1,9,'mowing',now+2); // a dot, not a diagonal across the pause
 const b=mesh.userData.coverageBounds,ix=Math.floor((5-b.minX)/(b.maxX-b.minX)*1024),iy=Math.floor((3-b.minY)/(b.maxY-b.minY)*1024);
 assert.equal(texture.image.data[2*(iy*1024+ix)],0);
 t.effect.update(new Set(['security']));assert.equal(mesh.visible,false);t.effect.update(new Set(['mowing']));assert.equal(mesh.visible,true);
 t.stale=true;t.effect.draw(new Set(['mowing']));assert.equal(mesh.visible,false,'HA loss hides coverage');
 t.stale=false;t.effect.draw(new Set(['mowing']));assert.equal(mesh.visible,true);
 let disposed=0;for(const resource of [mesh.geometry,mesh.material,texture])resource.addEventListener('dispose',()=>disposed++);
 t.job={start:'job2',end:null,areas:['area0'],runs:[]};t.states['lawn_mower.m'].state='docked';t.effect.draw(new Set(['mowing']));
 t.states['lawn_mower.m'].state='mowing';t.effect.draw(new Set(['mowing']));await wait(0);
 assert.equal(disposed,3);mesh=meshes()[0];assert.ok(mesh.material.uniforms.mask.value.image.data.every(v=>v===0));
 t.states['sensor.progress'].state='unavailable';now+=500;t.effect.draw(new Set(['mowing']));assert.equal(t.progress.get('m'),0);
 let ended=0;for(const r of [mesh.geometry,mesh.material,mesh.material.uniforms.mask.value])r.addEventListener('dispose',()=>ended++);
 t.effect.stop();assert.equal(ended,3);assert.equal(t.progress.get('m'),null);
 }finally{Date.now=realNow;t.dispose();}
});
check('coverage has one warmed mesh and sampler per mower with a job',async()=>{
 const t=await fixture(3);try{
 let compiles=0;
 t.view.renderer3.compileAsync=async scene=>{compiles++;assert.ok(scene.children.some(o=>o.visible && o.userData.mowCoverage));};
 t.job={start:'m-job',end:null,areas:['area0'],runs:[[[1,5,1],[2,5,9]]]};
 t.jobN={start:'n-job',end:null,areas:['area2'],runs:[[[1,5,25],[2,5,33]]]};
 t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);
 const meshes=t.effect.warmObjects().filter(o=>o.userData.mowCoverage);
 assert.equal(meshes.length,2);assert.equal(compiles,2);
 assert.deepEqual(meshes.map(o=>o.userData.mower).sort(),['m','n']);
 for(const mesh of meshes){
 assert.equal(mesh.visible,true);assert.deepEqual(Object.keys(mesh.material.uniforms),['mask']);
 const tex=mesh.material.uniforms.mask.value;assert.equal(tex.image.data.byteLength,2097152);
 }
 t.jobN=null;t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);
 assert.equal(t.effect.warmObjects().filter(o=>o.userData.mowCoverage).length,1);
 }finally{t.dispose();}
});
check('history joins the first live fix; paused gaps never bridge',async()=>{
 const t=await fixture(1);try{
 t.job={start:'join',end:null,areas:['area0'],runs:[[[1,1,1],[2,1,9]]]};
 t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);
 const mesh=t.effect.warmObjects().find(o=>o.userData.mowCoverage),data=mesh.material.uniforms.mask.value.image.data,b=mesh.userData.coverageBounds;
 const at=(x,y)=>data[2*(Math.floor((y-b.minY)/(b.maxY-b.minY)*1024)*1024+Math.floor((x-b.minX)/(b.maxX-b.minX)*1024))];
 const fix=(x,y,state,time)=>t.host.dispatchEvent(new CustomEvent('twinmowerfix',{detail:{id:'m',x,y,state,t:time}}));
 fix(9,3,'mowing',3);assert.equal(at(9,2),255,'opening mid-job continues from the history endpoint');
 fix(9,3,'paused',4);fix(1,9,'mowing',5);assert.equal(at(5,6),0,'resume starts a new run');
 }finally{t.dispose();}
});
check('history refresh preserves the latest travel heading, including newer history',async()=>{
 const t=await fixture(1);const realNow=Date.now;let now=100000;Date.now=()=>now;
 try{
 t.job={start:'heading',end:null,areas:['area0'],runs:[[[1,5,1],[2,5,9]]]};
 t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);
 const mesh=t.effect.warmObjects().find(o=>o.userData.mowCoverage),data=mesh.material.uniforms.mask.value.image.data,b=mesh.userData.coverageBounds;
 const heading=(x,y)=>data[2*(Math.floor((y-b.minY)/(b.maxY-b.minY)*1024)*1024+Math.floor((x-b.minX)/(b.maxX-b.minX)*1024))+1];
 const fix=(x,y,time)=>t.host.dispatchEvent(new CustomEvent('twinmowerfix',{detail:{id:'m',x,y,state:'mowing',t:time}}));
 fix(1,5,3);assert.equal(heading(5,5),128,'live return pass bends to -X');
 now+=60000;t.effect.draw(new Set(['mowing']));await wait(0);
 assert.equal(heading(5,5),128,'replaying older history cannot replace a later live heading');
 t.job={...t.job,runs:[...t.job.runs,[[4,1,5],[5,9,5]]]};
 now+=60000;t.effect.draw(new Set(['mowing']));await wait(0);
 assert.equal(heading(5,5),64,'history newer than the live pass takes precedence');
 }finally{Date.now=realNow;t.dispose();}
});
check('live fixes during history refresh retain state-only pause boundaries',async()=>{
 const t=await fixture(1);const realNow=Date.now;let now=100000;Date.now=()=>now;
 try{
 t.job={start:'queue',end:null,areas:['area0'],runs:[[[1,1,1],[2,1,9]]]};
 t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);
 const mesh=t.effect.warmObjects().find(o=>o.userData.mowCoverage),data=mesh.material.uniforms.mask.value.image.data,b=mesh.userData.coverageBounds;
 const at=(x,y)=>data[2*(Math.floor((y-b.minY)/(b.maxY-b.minY)*1024)*1024+Math.floor((x-b.minX)/(b.maxX-b.minX)*1024))];
 let release;globalThis.fetch=async()=>({ok:true,json:()=>new Promise(r=>release=r)});
 now+=60000;t.effect.draw(new Set(['mowing']));await wait(0);
 const fix=(x,y,time)=>t.host.dispatchEvent(new CustomEvent('twinmowerfix',{detail:{id:'m',x,y,state:'mowing',t:time}}));
 fix(9,3,3);t.states['lawn_mower.m'].state='paused';t.effect.draw(new Set(['mowing']));
 t.states['lawn_mower.m'].state='mowing';t.effect.draw(new Set(['mowing']));fix(1,9,5);
 release({ha:true,job:t.job});await wait(0);assert.equal(at(9,2),255);assert.equal(at(5,6),0);
 }finally{Date.now=realNow;t.dispose();}
});
check('path fallback includes capsules that cross a zone with both fixes outside',async()=>{
 const t=await fixture(1);try{
 t.job={start:'crossing',end:null,areas:null,runs:[[[1,5,-2],[2,5,12]]]};
 t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);
 const mesh=t.effect.warmObjects().find(o=>o.userData.mowCoverage);
 assert.ok(mesh);assert.deepEqual(mesh.userData.mowZones,['z0']);assert.ok(t.progress.get('m')>0);
 }finally{t.dispose();}
});
check('deck width setting, offline coverage and late response teardown',async()=>{
 const t=await fixture(1);try{
 t.job={start:'width',end:null,areas:['area0'],runs:[[[1,5,1],[2,5,9]]]};
 t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);const narrow=t.progress.get('m');
 t.view.plan.site.furniture[0].deck_width_m=.80;t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);
 assert.ok(t.progress.get('m')>narrow*1.8,'configured deck doubles the painted swath');
 t.available=false;const reads=t.jobReads;t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);
 assert.equal(t.jobReads,reads);assert.equal(t.effect.warmObjects().filter(o=>o.userData.mowCoverage).length,0);
 t.available=true;let release;globalThis.fetch=async()=>({ok:true,json:()=>new Promise(r=>release=r)});
 t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);t.effect.stop();release({ha:true,job:t.job});await wait(0);
 assert.equal(t.effect.warmObjects().length,0);
 }finally{t.dispose();}
});
check('chosen zones use area keys, then path fallback; sensor fallback and polling',async()=>{
 const t=await fixture(2);const realNow=Date.now;let now=100000;Date.now=()=>now;
 try{
 t.job={start:'fallback',end:null,areas:null,runs:[[[1,5,1],[2,5,9]]]};
 t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);
 let mesh=t.effect.warmObjects().find(o=>o.userData.mowCoverage);
 assert.deepEqual(mesh.userData.mowZones,['z0']);assert.ok(t.progress.get('m')>0 && t.progress.get('m')<25);
 const reads=t.jobReads;now+=59999;t.effect.draw(new Set(['mowing']));await wait(0);assert.equal(t.jobReads,reads);
 now++;t.effect.draw(new Set(['mowing']));await wait(0);assert.equal(t.jobReads,reads+1);
 t.job={start:'areas',end:null,areas:['area1'],runs:[[[1,5,1],[2,5,9]]]};
 t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);mesh=t.effect.warmObjects().find(o=>o.userData.mowCoverage);
 assert.deepEqual(mesh.userData.mowZones,['z1']);assert.equal(t.progress.get('m'),0);
 t.job={start:'unmatched',end:null,areas:['unknown'],runs:[[[1,5,1],[2,5,9]]]};
 t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);mesh=t.effect.warmObjects().find(o=>o.userData.mowCoverage);
 assert.deepEqual(mesh.userData.mowZones,['z0']);
 t.job=null;t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);
 assert.equal(t.effect.warmObjects().filter(o=>o.userData.mowCoverage).length,0);
 }finally{Date.now=realNow;t.dispose();}
});
check('failed GPS projection bails once until the mower layer, job or plan changes',async()=>{
 const t=await fixture(1);const realNow=Date.now;let now=100000;Date.now=()=>now;
 let mowerLayer;
 try{
 const {mountMowers}=await import(file('static/twin/live/mowers.js'));
 const mower=t.view.plan.site.furniture[0];mower.at=[0,0];assert.equal(mower.gps_anchor,undefined);
 mowerLayer=mountMowers({view:t.view,live:()=>t.current});mowerLayer.draw();
 const project=t.view.mowerPlanPoint;let calls=0;
 t.view.mowerPlanPoint=(...args)=>{calls++;return project(...args);};
 t.job={start:'no-anchor',end:null,areas:['area0'],runs:[Array.from({length:1000},(_,i)=>[i,5,1+i/1000])]};
 t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);
 assert.equal(calls,1,'stop at the first null, without projecting the remaining history');
 for(let i=0;i<200;i++)t.effect.draw(new Set(['mowing']));
 assert.equal(calls,1,'missing anchor must not retry every frame');
 t.job={...t.job,start:'new-job'};now+=60000;t.effect.draw(new Set(['mowing']));await wait(0);
 assert.equal(calls,2,'a new job can retry');
 for(let i=0;i<200;i++)t.effect.draw(new Set(['mowing']));assert.equal(calls,2);
 t.host.dispatchEvent(new CustomEvent('twinyardrebuilt'));await wait(0);assert.equal(calls,3,'a plan rebuild can retry');
 let ready=false;t.view.mowerPlanPoint=()=>{calls++;return ready?{x:5,y:5}:null;};
 t.effect.draw(new Set(['mowing']));assert.equal(calls,4,'a replaced mower layer can retry');
 for(let i=0;i<200;i++)t.effect.draw(new Set(['mowing']));assert.equal(calls,4);
 ready=true;t.view.plan=structuredClone(t.view.plan);t.effect.draw(new Set(['mowing']));await wait(0);
 assert.ok(t.effect.warmObjects().some(o=>o.userData.mowCoverage),'changed plan recovers projection');
 }finally{mowerLayer?.stop();Date.now=realNow;t.dispose();}
});
check('docked mower without a job does not poll; start and rebuild still fetch',async()=>{
 const t=await fixture(1);const realNow=Date.now;let now=100000;Date.now=()=>now;
 try{
 t.states['lawn_mower.m'].state='docked';t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);
 const reads=t.jobReads;
 for(let i=0;i<5;i++){now+=60000;t.effect.draw(new Set(['mowing']));await wait(0);}
 assert.equal(t.jobReads,reads);
 t.states['lawn_mower.m'].state='mowing';t.effect.draw(new Set(['mowing']));await wait(0);assert.equal(t.jobReads,reads+1);
 now+=60000;t.effect.draw(new Set(['mowing']));await wait(0);assert.equal(t.jobReads,reads+2,'mowing polls even before a job appears');
 t.host.dispatchEvent(new CustomEvent('twinyardrebuilt'));await wait(0);assert.equal(t.jobReads,reads+3);
 }finally{Date.now=realNow;t.dispose();}
});
check('stale mount loads a docked finished job once fresh, then stops polling',async()=>{
 const t=await fixture(1);const realNow=Date.now;let now=100000;Date.now=()=>now;
 try{
 t.effect.stop();t.stale=true;t.states['lawn_mower.m'].state='docked';t.jobReads=0;
 t.job={start:'finished',end:'done',areas:['area0'],runs:[[[1,5,1],[2,5,9]]]};
 let layoutReads=0;const layout=t.current.layout;t.current.layout=()=>{layoutReads++;return layout();};
 t.effect=mountMowing({view:t.view,live:t.current,modeIds:modes().map(m=>m.id).filter(id=>id!=='all')});
 await wait(0);assert.equal(t.jobReads,0,'stale mount does not fetch');
 const staleReads=layoutReads;for(let i=0;i<5;i++)t.effect.draw(new Set(['mowing']));
 assert.equal(layoutReads,staleReads,'stale frames do not read (clone) the layout');t.current.layout=layout;
 t.stale=false;t.effect.draw(new Set(['mowing']));await wait(0);
 assert.equal(t.jobReads,1,'first fresh tick fetches at once');
 assert.ok(t.effect.warmObjects().some(o=>o.userData.mowCoverage));assert.ok(t.progress.get('m')>0);
 for(let i=0;i<5;i++){now+=60000;t.effect.draw(new Set(['mowing']));await wait(0);}
 assert.equal(t.jobReads,1,'answered docked mower does not poll');
 }finally{Date.now=realNow;t.dispose();}
});
check('unanswered docked jobs retry failed and HA-offline fetches every minute',async()=>{
 for(const failure of ['throw','offline','partial']){
 const t=await fixture(1);const realNow=Date.now;let now=100000;Date.now=()=>now;
 try{
 t.effect.stop();t.states['lawn_mower.m'].state='docked';let reads=0,fail=true;
 globalThis.fetch=async()=>{reads++;if(fail && failure==='throw')throw Error('temporary failure');
 return {ok:true,json:async()=>(failure==='partial'?(fail?{ha:true,partial:true,job:{start:'s',end:'e',runs:[]}}:{ha:true,job:null}):{ha:!fail,job:null})};};
 t.effect=mountMowing({view:t.view,live:t.current,modeIds:modes().map(m=>m.id).filter(id=>id!=='all')});await wait(0);
 assert.equal(reads,1);
 now+=59999;t.effect.draw(new Set(['mowing']));await wait(0);assert.equal(reads,1);
 now++;t.effect.draw(new Set(['mowing']));await wait(0);assert.equal(reads,2,'unanswered job retries at 60 s');
 fail=false;now+=60000;t.effect.draw(new Set(['mowing']));await wait(0);assert.equal(reads,3);
 now+=60000;t.effect.draw(new Set(['mowing']));await wait(0);assert.equal(reads,3,'ha:true with no job is answered');
 }finally{Date.now=realNow;t.dispose();}
 }
});
check('progress caches rebuild sources and reads changing sensor states without cloning layout each frame',async()=>{
 const t=await fixture(1);try{
 t.job={start:'sources',end:null,areas:['area0'],runs:[]};
 t.sources={m:{progress:'sensor.progress'}};
 let layoutReads=0;const layout=t.current.layout;t.current.layout=()=>{layoutReads++;return structuredClone(layout());};
 t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);assert.equal(t.progress.get('m'),63);
 const reads=layoutReads;
 t.states['sensor.progress'].state='71';
 for(let i=0;i<100;i++)t.effect.draw(new Set(['mowing']));
 assert.equal(t.progress.get('m'),71);assert.equal(layoutReads,reads,'frames do not clone layout for progress');
 t.sources={};
 t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);assert.equal(t.progress.get('m'),0);
 }finally{t.dispose();}
});
check('same-start empty history keeps existing mask and progress',async()=>{
 const t=await fixture(1);const realNow=Date.now;let now=100000;Date.now=()=>now;
 try{
 t.job={start:'kept',end:null,areas:['area0'],runs:[[[1,5,1],[2,5,9]]]};
 t.host.dispatchEvent(new CustomEvent('twinrebuilt'));await wait(0);
 const mesh=t.effect.warmObjects().find(o=>o.userData.mowCoverage),texture=mesh.material.uniforms.mask.value;
 const mask=texture.image.data.slice(),percent=t.progress.get('m'),reads=t.jobReads;
 assert.ok(percent>0);
 t.job={start:'kept',end:null,runs:[]};now+=60000;t.effect.draw(new Set(['mowing']));await wait(0);
 assert.equal(t.jobReads,reads+1);assert.ok(t.effect.warmObjects().includes(mesh));
 assert.equal(mesh.material.uniforms.mask.value,texture);assert.deepEqual(texture.image.data,mask);
 assert.equal(t.progress.get('m'),percent);
 }finally{Date.now=realNow;t.dispose();}
});
check('tuning constants emit float literals and retain fractional precision',async()=>{
 // Load an isolated copy with integer colours/alpha/sheen and a fine noise scale.
 registerHooks({load(url,ctx,next){
  const result=next(url,ctx);
  if(!url.endsWith('mow_zones.js?integer-tuning'))return result;
  const source=String(result.source)
   .replace('COVERAGE_CUT_GREEN = [.22, .58, .26]','COVERAGE_CUT_GREEN = [1, 0, 1]')
   .replace('COVERAGE_UNCUT_TINT = [.33, .38, .17]','COVERAGE_UNCUT_TINT = [0, 1, 0]')
   .replace('COVERAGE_SHEEN_STRENGTH = .34','COVERAGE_SHEEN_STRENGTH = 0')
   .replace('COVERAGE_NOISE_SCALE_M = 1.0, COVERAGE_NOISE_STRENGTH = .14','COVERAGE_NOISE_SCALE_M = .750123, COVERAGE_NOISE_STRENGTH = 1')
   .replace('COVERAGE_ALPHA = .5, COVERAGE_UNCUT_ALPHA = .34','COVERAGE_ALPHA = 1, COVERAGE_UNCUT_ALPHA = 0');
  return {...result,source};
 }});
 const {mountMowing:tunedMount}=await import(file('static/twin/live/mow_zones.js')+'?integer-tuning');
 const t=await fixture(1);try{
 t.effect.stop();t.job={start:'tuning',end:null,areas:['area0'],runs:[]};
 t.effect=tunedMount({view:t.view,live:t.current,modeIds:modes().map(m=>m.id).filter(id=>id!=='all')});await wait(0);
 const fs=t.effect.warmObjects().find(o=>o.userData.mowCoverage).material.fragmentShader;
 assert.match(fs,/vec3\(1\.0,0\.0,1\.0\)\*\(1\.0\+0\.0\*sheen\)/);
 assert.match(fs,/vec3\(0\.0,1\.0,0\.0\)\*\(1\.0\+1\.0\*mottling\)/);
 assert.match(fs,/vWorldPos\.xz\/0\.750123/,'the formatter must not round a tuned value');
 assert.match(fs,/mix\(0\.0,1\.0,cut\)/);
 }finally{t.dispose();}
});
let passed=0;for(const[n,f]of checks){try{await f();passed++;console.log('ok '+n);}catch(e){console.error('FAIL '+n,e.stack);}}
assert.equal(passed,checks.length);assert.deepEqual(domErrors,[]);
"""

if __name__ == '__main__':
    raise SystemExit(run(DRIVER))
