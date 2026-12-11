"""Mowing overlays and hand controls executed with real THREE and DOM events."""
from twin_live_node_rig import run

DRIVER = r"""
const {mountMowing,registerMowing,hasMowing}=await import(file('static/twin/live/mow_zones.js'));
let definition;registerMowing(m=>definition=m);
assert.equal(definition.id,'mowing');assert.ok(definition.foreground({kind:'lawn_mower'}));
const checks=[],check=(n,f)=>checks.push([n,f]);
const {modes}=await import(file('static/twin/live/modes.js'));
async function fixture(count=3,modeIds=modes().map(m=>m.id).filter(id=>id!=='all')){
 const t=await rig({devices:[]});t.live.stop();
 const zones=Array.from({length:count},(_,i)=>({id:'z'+i,name:'Zone '+i,mower:i===2?'n':'m',area:'area'+i,
 polygon:[[i*12,0],[i*12+10,0],[i*12+10,10],[i*12,10],[i*12,0]]}));
 t.view.plan.site={mow_zones:zones,furniture:[{id:'m',object_kind:'mower',name:'Clover',mower_entity:'lawn_mower.m'},
 {id:'n',object_kind:'mower',name:'Fern',mower_entity:'lawn_mower.n'}]};
 t.stale=false;t.available=true;t.blocked=null;t.sent=[];t.reply={ok:true,areas:['Front lawn']};
 t.current={layout:()=>({available:t.available}),peek:()=>({'lawn_mower.m':{attributes:{supported_features:7}},'lawn_mower.n':{attributes:{supported_features:1}}}),
 stale:()=>t.stale,hitMarker:()=>t.marker};
 t.areaReads=0;
 const api=async(url,opts)=>{if(!opts?.body){t.areaReads++;if(t.areaError)throw Error('Temporary area failure');return {ok:true,json:async()=>({ha:t.areaOffline?false:t.available,supported:!t.blocked,reason:t.blocked,areas:[]})};}
 t.sent.push({url,body:JSON.parse(opts.body)});return {ok:t.reply.ok,status:t.reply.status ?? (t.reply.ok?200:502),json:async()=>t.reply};};
 window.chfBase='/ingress/demo/';window.chfControlFetch=api;globalThis.fetch=api;
 t.effect=mountMowing({view:t.view,live:t.current,modeIds});t.effect.update(new Set(['mowing']));await wait(0);
 t.sheet=()=>document.querySelector('[data-mowing-bar]');t.labels=()=>document.querySelector('.twin-mowing-labels');
 t.button=name=>[...t.sheet().querySelectorAll('button')].find(b=>b.textContent===name);
 t.choose=async(i,extra={})=>{const p=new THREE.Vector3((i*12+5)*.3048,.015,-5*.3048).project(t.camera);
 await t.tapAt([(p.x+1)*700,(1-p.y)*500],extra);};
 t.dispose=()=>{t.effect.stop();t.cleanup();delete window.chfBase;};return t;
}
check('two merged draws, draped vertices, face map and colour-only selection',async()=>{
 const t=await fixture();try{
 const objects=t.effect.warmObjects();assert.equal(objects.length,2);const tint=objects.find(o=>o.isMesh),lines=objects.find(o=>o.isLineSegments);
 assert.ok(lines);assert.equal(tint.geometry.attributes.position.count,18);assert.deepEqual(tint.userData.zoneTriangles,['z0','z0','z1','z1','z2','z2']);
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
 let sceneTaps=0;const sceneTap=()=>sceneTaps++;t.canvas=t.view.renderer3.domElement;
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
 t.effect.update(mode);assert.equal(t.effect.key().note,'Choose Mowing to select zones.');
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
 assert.equal(tint.userData.zoneTriangles.length,4);
 for(let i=0;i<tint.geometry.attributes.position.count;i++)assert.ok(Math.abs(tint.geometry.attributes.position.getY(i)-(3*.3048+.015))<1e-6);
 t.effect.stop();t.view.tier='high';const warmed=new Set();let compiles=0;
 t.view.renderer3.compileAsync=async(scene)=>{compiles++;scene.traverse(o=>{if(o.userData.twinMode==='mowing'){assert.equal(o.visible,true);warmed.add(o);}});};
 t.live=await liveModule.mountLive(t.view,{api:t.api});assert.equal(warmed.size,2);
 const count=compiles,geometry=[...warmed].map(o=>o.geometry);t.live.setMode('mowing');t.live.setMode('security');
 assert.equal(compiles,count,'mode toggles compile nothing');assert.deepEqual([...warmed].map(o=>o.geometry),geometry);assert.ok([...warmed].every(o=>!o.visible));
 }finally{t.dispose();}
});
let passed=0;for(const[n,f]of checks){try{await f();passed++;console.log('ok '+n);}catch(e){console.error('FAIL '+n,e.stack);}}
assert.equal(passed,checks.length);assert.deepEqual(domErrors,[]);
"""

if __name__ == '__main__':
    raise SystemExit(run(DRIVER))
