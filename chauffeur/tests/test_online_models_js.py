"""Shared online panel: real DOM event paths and staged download protocol."""
import sys
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

DRIVER = PRELUDE + r'''
const m = await import(file('static/twin/online_models.js'));
window.chfBase = '/ingress/';
const calls = [], rows = source => [0,1].map(i => ({source,source_id:source+i,
 name:i ? 'Chair' : '<script>upstream</script>', author:'Invented maker',
 thumbnail:'api/thumb', licence:{label:'CC0',url:'https://example.org/licence'},
 page:'https://example.org/model',triangles:i ? 400001 : 12,tags:['door']}));
const json = x => new Response(JSON.stringify(x));
globalThis.fetch = async (url, opts={}) => {
 calls.push([url,opts]);
 if(url.endsWith('/token')) return json({set:true});
 const u = new URL(url,'https://house.test');
 return json({results:rows(u.pathname.endsWith('sketchfab')?'sketchfab':'polyhaven'),cursor:u.searchParams.has('cursor')?null:'next/page'});
};
const host=document.createElement('section');document.body.append(host);
const life=new AbortController();
const panel=m.mountOnlineModels(host,{onAdd:async()=>{},signal:life.signal});
await panel.search();
assert.deepEqual([...host.querySelectorAll('[data-online-result]')].map(n=>n.dataset.onlineResult),
 ['sketchfab:sketchfab0','polyhaven:polyhaven0','sketchfab:sketchfab1','polyhaven:polyhaven1']);
assert.equal(host.querySelectorAll('script').length,0);
assert.ok(textOf(host).includes('<script>upstream</script>'));
assert.ok(textOf(host).includes('Heavy'));
assert.equal(host.querySelector('[name="sketchfab_api_token"]').value,'');
assert.ok(textOf(host).includes('Token saved'));
const loadingImage=host.querySelector('img');assert.equal(loadingImage.src,'/ingress/api/thumb');
await panel.more();
assert.ok(calls.filter(([u])=>u.includes('cursor=next%2Fpage')).length===2);
for(const source of ['sketchfab','polyhaven']) {
 await panel.search({source,query:'oak door',chip:'Doors'});
 const u=new URL(calls.at(-1)[0],'https://house.test');
 assert.equal(u.pathname,`/ingress/api/house/models/sources/${source}`);
 assert.equal(u.searchParams.get('q'),'oak door');assert.equal(u.searchParams.get('chip'),'Doors');
}
const token=host.querySelector('[name="sketchfab_api_token"]');
assert.equal(token.autocomplete,'new-password');
for (const value of ['', '   ']) {
 token.value=value; const before=calls.length;
 await click(host.querySelector('[data-online-action="save-token"]'));
 assert.equal(calls.length,before,'blank Save sends no request');
 assert.ok(textOf(host).includes('Paste a token first.'));
}
token.value='fake-input-only';
await click(host.querySelector('[data-online-action="save-token"]'));
assert.equal(token.value,'');assert.ok(!textOf(host).includes('fake-input-only'));
assert.equal(JSON.parse(calls.at(-1)[1].body).token,'fake-input-only');
await click(host.querySelector('[data-action="clear-token"]'));
assert.equal(JSON.parse(calls.at(-1)[1].body).token,'');
for (const url of ['javascript:alert(1)','http://example.org/model']) {
 const line=m.sourceLine({site:'sketchfab',page:url,licence:{label:'CC0',url}});
 assert.equal(line.querySelectorAll('[href]').length,0,'unsafe schemes remain text');
 assert.ok(textOf(line).includes('Unknown author'));
}
const noLicence=m.sourceLine({site:'polyhaven',page:'https://example.org/model',licence:{label:'',url:'https://example.org/licence'}});
assert.equal(noLicence.querySelectorAll('a').length,1,'no empty licence link');
life.abort();
const errorHost=document.createElement('section');document.body.append(errorHost);
const errorLife=new AbortController();
globalThis.fetch=async url=>url.endsWith('/token')?json({set:false}):json({results:rows('sketchfab'),cursor:null});
const refused=m.mountOnlineModels(errorHost,{signal:errorLife.signal,onAdd:async()=>{throw new Error('Add your Sketchfab API token first.');}});
await refused.search({source:'sketchfab'});
await click(errorHost.querySelector('[data-action="online-add"]'));
assert.ok(textOf(errorHost).includes('Add your Sketchfab API token first.'));
assert.equal(document.activeElement,errorHost.querySelector('[name="sketchfab_api_token"]'));
globalThis.fetch=async()=>new Response('{}',{status:503});await refused.search();
assert.ok(textOf(errorHost).includes('Online model libraries are not reachable.'));
globalThis.fetch=async()=>json({results:[],cursor:null});await refused.search();
assert.ok(textOf(errorHost).includes('No online models match.'));
for (const failed of ['sketchfab','polyhaven']) {
 globalThis.fetch=async url=>url.includes(`/sources/${failed}?`)?new Response('{}',{status:503})
   :json({results:rows(failed==='sketchfab'?'polyhaven':'sketchfab'),cursor:'next'});
 await refused.search({source:'both'});
 assert.equal(errorHost.querySelectorAll('[data-online-result]').length,2,'answered source remains visible');
 assert.ok(textOf(errorHost).includes(`${failed==='sketchfab'?'Sketchfab':'Poly Haven'} is not reachable right now.`));
 assert.ok(!textOf(errorHost).includes('Online model libraries are not reachable.'));
 globalThis.fetch=async()=>new Response('{}',{status:503});await refused.more();
 assert.equal(errorHost.querySelectorAll('[data-online-result]').length,2,'failed More keeps existing rows');
 assert.ok(textOf(errorHost).includes('Online model libraries are not reachable.'));
}
const pagingCalls=[];
globalThis.fetch=async url=>{pagingCalls.push(url);return json({results:rows(url.includes('/sketchfab?')?'sketchfab':'polyhaven'),cursor:'next'});};
await refused.search({source:'both'});
globalThis.fetch=async url=>{
 pagingCalls.push(url);
 return url.includes('/sketchfab?')?new Response('{}',{status:503}):json({results:rows('polyhaven'),cursor:'next'});
};
await refused.more();
assert.equal(errorHost.querySelectorAll('[data-online-result]').length,6,'partial More appends the answered page');
assert.ok(textOf(errorHost).includes('Sketchfab is not reachable right now.'));
pagingCalls.length=0;await refused.more();
assert.equal(pagingCalls.length,1,'failed source has no next cursor');
assert.ok(pagingCalls[0].includes('/polyhaven?'));
errorLife.abort();

const dragHost=document.createElement('section');document.body.append(dragHost);
const dragLife=new AbortController(),starts=[],adds=[];let finishAdd;
globalThis.fetch=async url=>url.endsWith('/token')?json({set:false}):json({results:[{...rows('sketchfab')[0],licence:{label:''}}],cursor:null});
const dragPanel=m.mountOnlineModels(dragHost,{signal:dragLife.signal,
 onDragStart:(event,row,start)=>starts.push({event,row,start}),
 onAdd:(row,context)=>{adds.push({row,context});return new Promise(resolve=>{finishAdd=resolve;});}});
await dragPanel.search({source:'sketchfab',query:'door',chip:'Doors'});
const result=dragHost.querySelector('[data-online-result]');
assert.equal(result.style.touchAction,'none');assert.equal(result.querySelector('img').draggable,false);
assert.equal(result.querySelector('small').textContent,'Sketchfab, by Invented maker');
await fire(result,'pointerdown',{button:2});assert.equal(starts.length,0);
await fire(result.querySelector('[data-action="online-add"]'),'pointerdown',{button:0});assert.equal(starts.length,0);
const press=await fire(result.querySelector('img'),'pointerdown',{button:0,pointerId:9});
assert.equal(starts.length,1);assert.equal(starts[0].event,press);assert.equal(starts[0].row.source_id,'sketchfab0');
const spot={building:'house',kind:'wall',piece:'wall',point:[2,0,3],ground:[2,1]};
const pending=starts[0].start(spot);
assert.equal(adds.length,1);assert.equal(adds[0].context.place,spot);
assert.equal(adds[0].context.query,'door');assert.equal(adds[0].context.chip,'Doors');assert.equal(adds[0].context.signal,dragLife.signal);
assert.equal(dragHost.querySelector('[data-action="online-add"]').disabled,true);
assert.ok(textOf(dragHost).includes('Starting'));
await starts[0].start(spot);assert.equal(adds.length,1,'a busy result ignores another start');
finishAdd();await pending;assert.ok(textOf(dragHost).includes('Import finished.'));
const adding=click(dragHost.querySelector('[data-action="online-add"]'));
assert.equal(adds.length,2);assert.equal(adds[1].context.place,undefined);
assert.equal(dragHost.querySelector('[data-action="online-add"]').disabled,true);
assert.ok(textOf(dragHost).includes('Starting'));finishAdd();await adding;dragLife.abort();

let polls=0;const progress=[]; calls.length=0;
globalThis.fetch=async(url,opts={})=>{
 calls.push([url,opts]);
 if(opts.method==='POST')return json({job:'job1'});
 if(url.includes('/files/'))return new Response('bytes');
 return json(++polls===1 ? {state:'running',received:5242880,total:10485760} :
 {state:'done',received:10485760,total:10485760,files:[{name:'scene.gltf'},{name:'textures/wood.png'}]});
};
const added=await m.addOnline(rows('polyhaven')[0],{signal:new AbortController().signal,progress:x=>progress.push(x)});
assert.deepEqual(added.files.map(f=>f.name),['scene.gltf','textures/wood.png']);
assert.equal(added.job,'job1');assert.ok(progress.includes('Downloading 5.0 / 10.0 MB'));
assert.ok(calls.some(([u])=>u.endsWith('/files/textures/wood.png')));
globalThis.fetch=async(url,opts={})=> opts.method==='POST'?json({job:'bad'}):json({state:'failed',message:'Specific failure'});
await assert.rejects(m.addOnline(rows('sketchfab')[0],{}),/Specific failure/);
const stop=new AbortController();calls.length=0;
globalThis.fetch=async(url,opts={})=>{
 calls.push([url,opts]);
 if(opts.method==='POST') { queueMicrotask(()=>stop.abort());return json({job:'cancel'}); }
 return json({});
};
await assert.rejects(m.addOnline(rows('polyhaven')[0],{signal:stop.signal}),{name:'AbortError'});
assert.ok(calls.some(([u,o])=>u.endsWith('/cancel')&&o.method==='DELETE'));
const pollingStop=new AbortController();calls.length=0;
globalThis.fetch=async(url,opts={})=>{
 calls.push([url,opts]);
 if(opts.method==='POST')return json({job:'poll-cancel'});
 if(opts.method==='DELETE')return json({});
 setTimeout(()=>pollingStop.abort(),5);return json({state:'running',received:1,total:10});
};
await assert.rejects(m.addOnline(rows('polyhaven')[0],{signal:pollingStop.signal}),{name:'AbortError'});
assert.ok(calls.some(([u,o])=>u.endsWith('/poll-cancel')&&o.method==='DELETE'));
const initial=m.onlineImportOptions(rows('sketchfab')[0],{query:'chair'});
assert.equal(initial.kind,'door');assert.equal(initial.kindReason,'tags');
assert.deepEqual(m.refineOnlineKind(initial.found,[1,2,1],true,'lamp'),{kind:'lamp',from:null});
assert.deepEqual(m.chosenSizeFix(200,.01),{turn:0,height_m:2});
const controller=new AbortController();
const card=m.onlineImportDetails(host,initial,controller);
assert.equal(card.element.querySelector('input').value,'<script>upstream</script>');
const kind=card.element.querySelector('select');kind.value='door';await fire(kind,'change');
card.loaded([1,200,1]);
assert.ok(textOf(card.element).includes('Scale to 6 ft 8 in'));
await click(card.element.querySelector('[data-size-fix]'));
await fire(card.element,'submit');
const answer=await card.promise;
assert.equal(answer.kind,'door');assert.equal(answer.fix.turn,0);assert.ok(Math.abs(answer.fix.height_m-2.032)<1e-8);
const manual=m.onlineImportDetails(host,initial,new AbortController());
const select=manual.element.querySelector('select');select.value='lamp';await fire(select,'change');manual.loaded([1,2,1]);
assert.equal(select.value,'lamp');manual.close();
// Select the actual editor tab, then return to Items. The dock shares this
// same panel and keeps catalogue work out of the Online tab.
const THREE=await import('three');const {createLibrary}=await import(file('static/twin/editor/library.js'));
const dockHost=document.getElementById('library-panel'),entries=document.getElementById('library-entries'),onlineHost=document.getElementById('library-online');
const dockSearch=document.getElementById('library-search'),searchLabel=document.createElement('label');
searchLabel.append(dockSearch);dockHost.append(searchLabel,entries,onlineHost);
for(const name of ['materials','items','online']){const b=document.createElement('button');b.dataset.libraryTab=name;dockHost.append(b);}
globalThis.fetch=async(input,opts={})=>{
 const url=typeof input==='string'?input:input.url;
 if(url.endsWith('/token'))return json({set:true});
 if(url.includes('/sources/'))return json({results:rows(url.includes('sketchfab')?'sketchfab':'polyhaven'),cursor:null});
 if(url.endsWith('/import-settings'))return json({limit_mb:50});
 if(url.endsWith('/imports'))return json([]);
 if(url.endsWith('/materials'))return json({materials:[]});
 if(url.endsWith('/library'))return json({materials:[],items:[],imports:[]});
 throw new Error('Unexpected editor request '+url);
};
const dockLife=new AbortController(),canvas=document.createElement('canvas');
document.getElementById('editor-scene').append(canvas);
const editor=createLibrary({view:{scene:new THREE.Scene(),renderer3:{domElement:canvas},camera:new THREE.PerspectiveCamera(),controls:new EventTarget()},
 kit:{materials:{},manifest:{}},getPlan:()=>({buildings:[],site:{}}),tools:{selection:()=>null},op:async()=>{},canEdit:()=>true,signal:dockLife.signal});
await click(dockHost.querySelector('[data-library-tab="online"]'));await new Promise(r=>setTimeout(r,20));
assert.equal(entries.hidden,true);assert.equal(onlineHost.hidden,false);
assert.equal(searchLabel.hidden,true,'Online hides the dock search and label');
assert.equal(onlineHost.querySelectorAll('[data-online-result]').length,4);
await click(dockHost.querySelector('[data-library-tab="items"]'));await new Promise(r=>setTimeout(r,20));
assert.equal(entries.hidden,false);assert.equal(onlineHost.hidden,true);
assert.equal(searchLabel.hidden,false,'Items restores the dock search');
await click(dockHost.querySelector('[data-library-tab="materials"]'));await new Promise(r=>setTimeout(r,20));
assert.equal(searchLabel.hidden,false,'Materials also shows the dock search');dockLife.abort();
console.log('ok shared online search, paging, token, text safety, download, abort, kind refinement and size fixes');
'''

PLACEMENT = PRELUDE + r'''
// Stub only the import queue boundary: real cards, document pointer events,
// picking, catalogue updates and itemOperation all execute unchanged.
registerHooks({resolve(spec,ctx,next){
 if(spec==='./imports.js' && ctx.parentURL?.endsWith('/editor/library.js'))
  return {url:data('export const mountImports = (...args) => globalThis.testImports(...args);'),shortCircuit:true};
 return next(spec,ctx);
}});
const THREE=await import('three'),{createLibrary}=await import(file('static/twin/editor/library.js'));
const {FT}=await import(file('static/twin/twin_generator.js'));
const panel=document.getElementById('library-panel'),entries=document.getElementById('library-entries'),online=document.getElementById('library-online');
panel.append(entries,online,document.getElementById('library-search'));
for(const name of ['materials','items','online']){const b=document.createElement('button');b.dataset.libraryTab=name;panel.append(b);}
const canvas=document.createElement('canvas');document.getElementById('editor-scene').append(canvas);
canvas.getBoundingClientRect=()=>({left:0,top:0,width:200,height:200});
let under=canvas;document.elementFromPoint=()=>under;
const json=x=>new Response(JSON.stringify(x));
const row={source:'polyhaven',source_id:'demo',name:'Demo model',author:'Maker',thumbnail:'api/thumb',licence:{label:''},tags:[]};
globalThis.fetch=async(url,opts={})=>{
 if(url.endsWith('/token'))return json({set:true});
 if(url.includes('/sources/'))return json({results:[row],cursor:null});
 if(url.endsWith('/library'))return json({materials:[],items:[],imports:accepted});
 if(url.endsWith('/materials'))return json({materials:[]});
 throw Error('unexpected '+url);
};
const wall={id:'wall',from:[0,0],to:[10,0],level:'L1',thickness:.5};
const room={id:'room',level:'L1',polygon:[[-10,-10],[10,-10],[10,10],[-10,10]]};
let plan,hit,resolveImport,rejectImport,optionsSeen,imports=0,editable=true,accepted=[];
globalThis.testImports=({changed})=>({add:async(files,options)=>{
 imports++;optionsSeen=options;
 const entry=await new Promise((resolve,reject)=>{resolveImport=resolve;rejectImport=reject;});
 accepted.push(entry);await changed(entry,{added:true,online:true,place:options.place});
 if(entry.fixFailure)throw Object.assign(Error('Size fix failed.'),{acceptedEntry:entry});
 return entry;
}});
const pause=()=>new Promise(r=>setTimeout(r,20));
for(const scenario of ['wall','wall-local-y','wall-high','wall-ray','updated-wall','floor','ground','ground-rejected-pick','door-ground','opening-door','pool-water','pool-plant','spa-water','changed-wall','changed-building','cancel','failure','op-failure','fix-failure','teardown','outside','short','readonly','slot','pointercancel','plain-add']){
 plan={buildings:[{id:'house',position:[0,0],levels:[{id:'L1',elevation:0,ceiling:8}],walls:[structuredClone(wall)],rooms:[structuredClone(room)]}],site:{lot:[[-50,-50],[50,-50],[50,50],[-50,50]]}};
 hit=scenario==='floor'?{building:'house',kind:'room',id:'room',point:[0,0,0]}:
  ['ground','door-ground','outside'].includes(scenario)?null:{building:'house',kind:'wall',id:'wall',point:[1,1,0]};
 if(scenario==='wall-ray')delete hit.point;
 if(scenario==='wall-local-y')plan.buildings[0].walls[0].to=[0,10];
 if(scenario==='wall-high'){
  plan.buildings[0].base=2;plan.buildings[0].levels[0].elevation=10;hit.point=[1,20,0];
 }
 if(scenario==='opening-door'){
  plan.buildings[0].openings=[{id:'window',wall:'wall',kind:'window'}];
  hit={building:'house',kind:'opening',id:'window',part:'pane',point:[1,1,0]};
 }
 if(['pool-water','pool-plant','spa-water'].includes(scenario)){
  plan.site.pool={id:'pool',features:[{id:'spa',kind:'spa'}]};
  hit={kind:scenario==='spa-water'?'spa':'pool',id:scenario==='spa-water'?'spa':'pool',part:'water',point:[2,3,4]};
 }
 if(scenario==='ground-rejected-pick')hit={kind:'tree',id:'tree',point:[2,3,4]};
 if(scenario==='outside')plan.site.lot=[[90,90],[100,90],[100,100],[90,100]];
 const life=new AbortController(),scene=new THREE.Scene(),camera=new THREE.PerspectiveCamera(50,1,.1,100);
 camera.position.set(0,5,8);camera.lookAt(0,0,0);camera.updateProjectionMatrix();
 const ops=[];const editor=createLibrary({view:{scene,camera,renderer3:{domElement:canvas},controls:new EventTarget(),pick:(x,y,opts)=>{assert.equal(opts.modelParts,false);return hit;}},
  kit:{materials:{},manifest:{}},getPlan:()=>plan,tools:{selection:()=>null},canEdit:()=>editable,signal:life.signal,
  op:async operation=>{if(scenario==='op-failure')throw Error('Placement refused.');ops.push(operation);}});
 await click(panel.querySelector('[data-library-tab="online"]'));await pause();
 const card=online.querySelector('[data-online-result]'),before=imports;
 if(scenario==='plain-add'){
  const adding=click(card.querySelector('[data-action="online-add"]'));
  assert.equal(optionsSeen.place,undefined);assert.equal(scene.children.length,0,'plain Add has no ghost');
  resolveImport({id:'import-x',name:'Added model',kind:'furniture',thumbnail_url:'/demo.png'});await adding;
  assert.equal(online.hidden,true);assert.equal(entries.hidden,false,'plain Add still switches to Items');
  assert.equal(editor.selected().id,'import-x');assert.equal(ops.length,0);life.abort();continue;
 }
 await fire(card,'pointerdown',{button:0,pointerId:1,clientX:10,clientY:10});
 assert.equal(editor.dragging(),true);
 let slotEvents=0;
 if(scenario==='slot') {under=document.createElement('section');under.dataset.librarySlot='model';under.addEventListener('chf-library-slot-drag',()=>slotEvents++);}
 if(scenario==='readonly')editable=false;
 await fire(document,'pointermove',{pointerId:1,clientX:100,clientY:100});
 await fire(document,scenario==='pointercancel'?'pointercancel':'pointerup',{pointerId:1,clientX:scenario==='short'?11:100,clientY:scenario==='short'?11:100});
 editable=true;under=canvas;
 assert.equal(slotEvents,0,'online drags never reach slot rows');
 assert.equal(editor.dragging(),false);
 if(['outside','short','readonly','slot','pointercancel'].includes(scenario)){
  assert.equal(imports,before,scenario+' starts no download');assert.equal(scene.children.length,0);life.abort();continue;
 }
 assert.equal(imports,before+1);assert.equal(scene.children.length,1,'ghost while import pending: '+scenario);
 const ghost=scene.children[0];assert.equal(ghost.isLineSegments,true);
 assert.equal(ghost.layers.mask,1<<29,'ghost uses the editor overlay layer');
 assert.ok(ghost.geometry.boundingBox===null);ghost.geometry.computeBoundingBox();
 const size=ghost.geometry.boundingBox.getSize(new THREE.Vector3());
 assert.ok(Math.abs(size.y-(hit?.kind==='wall'?7:2)*FT)<1e-6);
 if(hit?.kind==='wall'){
  const elevation=(plan.buildings[0].base||0)+plan.buildings[0].levels[0].elevation;
  assert.ok(Math.abs(ghost.position.y-size.y/2-elevation*FT)<1e-6,'wall ghost stands on the level floor');
  if(hit.point){assert.ok(Math.abs(ghost.position.x-hit.point[0])<1e-6);assert.ok(Math.abs(ghost.position.z-hit.point[2])<1e-6);}
 }
 else if(hit?.building&&hit.point)assert.ok(ghost.position.distanceTo(new THREE.Vector3(...hit.point).add(new THREE.Vector3(0,size.y/2,0)))<1e-6);
 if(scenario==='wall-local-y')assert.ok(Math.abs(ghost.rotation.y-Math.PI/2)<1e-6,'long side follows local Y wall about positive world Y');
 if(['ground-rejected-pick','pool-water','pool-plant','spa-water'].includes(scenario)){
  const at=optionsSeen.place.ground;
  assert.ok(ghost.position.distanceTo(new THREE.Vector3(at[0]*FT,size.y/2,-at[1]*FT))<1e-6,'building-free picks use the ground point');
 }
 if(scenario==='wall-ray')assert.ok(ghost.position.distanceTo(new THREE.Vector3(0,size.y/2,0))<1e-6,'ghost uses the ray-plane intersection when pick has no drawn point');
 assert.equal(optionsSeen.place.building,hit?.building);
 assert.equal(typeof optionsSeen.place.piece,hit&&hit.kind!=='tree'?'string':'undefined','spot keeps ids');
 let disposed=0;ghost.geometry.addEventListener('dispose',()=>disposed++);ghost.material.addEventListener('dispose',()=>disposed++);
 if(scenario==='changed-wall')plan.buildings[0].walls=[];
 if(scenario==='changed-building')plan.buildings=[];
 if(scenario==='updated-wall')plan.buildings[0].walls=[{...wall,from:[-5,0]}];
 if(scenario==='teardown') {life.abort();assert.equal(scene.children.length,0,'teardown removes pending ghost immediately');}
 if(scenario==='cancel')rejectImport(new DOMException('Import cancelled.','AbortError'));
 else if(scenario==='failure')rejectImport(Error('Download failed.'));
 else resolveImport({id:'import-x',name:'Demo model',kind:scenario==='pool-plant'?'plant':['wall','wall-local-y','wall-high','wall-ray','updated-wall','door-ground','opening-door','changed-wall','changed-building','op-failure','fix-failure'].includes(scenario)?'door':'furniture',fixFailure:scenario==='fix-failure',
  thumbnail_url:'/demo.png',source:{site:'sketchfab',author:'Maker',licence:{label:''}}});
 await pause();assert.equal(scene.children.length,0,scenario+' removes ghost');assert.equal(disposed,2,'geometry and material disposed once');
 assert.equal(online.hidden,false);assert.equal(entries.hidden,true,'placed adds stay Online');assert.equal(editor.selected(),null);
 if(['wall','wall-local-y','wall-high','wall-ray','updated-wall','fix-failure'].includes(scenario)) {assert.equal(ops.length,1);assert.equal(ops[0].op,'add_opening');assert.equal(ops[0].wall,'wall');assert.equal(ops[0].model,'import-x');
  if(scenario==='fix-failure')assert.ok(textOf(online).includes('Size fix failed.'));
  if(scenario==='updated-wall')assert.equal(ops[0].at,5,'placement uses the current wall object');
 }
 else if(scenario==='floor') {assert.equal(ops[0].op,'add_item');assert.equal(ops[0].asset,'import-x');assert.equal(ops[0].host.floor,'room');}
 else if(['ground','ground-rejected-pick','pool-plant'].includes(scenario)) {assert.equal(ops[0].op,'add_site_item');assert.equal(ops[0].asset,'import-x');
  if(scenario==='pool-plant')assert.equal(ops[0].list,'planting');
 }
 else {assert.equal(ops.length,0,scenario+' places nothing');
  const message=['door-ground','opening-door'].includes(scenario)?'Drop doors and windows onto a wall.':['pool-water','spa-water'].includes(scenario)?'Drop this model onto a floor or the ground.':scenario.startsWith('changed-')?'The spot you dropped on has changed. Drag the model from Items.':scenario==='cancel'?'Import cancelled.':scenario==='failure'?'Download failed.':scenario==='op-failure'?'Placement refused.':null;
  if(message)assert.ok(textOf(online).includes(message),scenario+' reports '+message);
  if(['opening-door','pool-water','spa-water'].includes(scenario))assert.ok(!textOf(online).includes('The spot you dropped on has changed.'),'unsupported surfaces keep the itemOperation error');
 }
 if(scenario==='wall'){
  await click(panel.querySelector('[data-library-tab="items"]'));await pause();
  const tile=entries.querySelector('[data-item="import-x"]');assert.ok(tile,'placed model stays in Items');
  assert.equal(tile.title,'From Sketchfab, by Maker','tooltip has no empty licence separator');
 }
 life.abort();
}
console.log('ok online drag placement, ghost disposal, cancellation, failure, changed spots and Online tab');
'''

IMPORTS = PRELUDE + r'''
// Execute the real import card/acceptance path; model IO and optional LOD work
// are doubles so this test needs no network, GPU or staged household files.
registerHooks({resolve(spec,ctx,next){
 if(ctx.parentURL?.endsWith('/editor/imports.js')){
  const replacements={
   '../twin_library.js':`export const importedModels=async()=>[]; export const modelRecord=async()=>globalThis.importEntry;
    export const rememberImport=()=>{},forgetImport=()=>{},disposeObject=()=>{}; export const loadModel=async()=>globalThis.importModel;`,
   '../model_levels.js':`export const uploadFiles=async()=>globalThis.importEntry,thumbnail=()=>'data:image/png;base64,AA==',
    generateVersions=async()=>[],pendingLevels=()=>[];`,
   '../model_lods.js':`export const frame=async()=>{},idle=async()=>{};`,
  };
  if(replacements[spec])return {url:data(replacements[spec]),shortCircuit:true};
 }
 return next(spec,ctx);
}});
const THREE=await import('three'),{mountImports}=await import(file('static/twin/editor/imports.js'));
const canvas=document.createElement('canvas');document.getElementById('editor-scene').append(canvas);
const json=x=>new Response(JSON.stringify(x)),place={building:'house',kind:'wall',piece:'wall',point:[1,0,1],ground:[1,0]};
for(const scenario of ['accepted','fix-conflict','fix-failure','fix-abort','cancel']){
 const life=new AbortController(),changes=[],requests=[];let fixAttempts=0;
 globalThis.importEntry={id:'import-real',name:'Demo door',kind:'door',revision:1};
 globalThis.importModel=new THREE.Mesh(new THREE.BoxGeometry(1,200,1),new THREE.MeshBasicMaterial());
 globalThis.fetch=async(url,opts={})=>{
  requests.push([url,opts]);
  if(url.endsWith('/import-settings'))return json({limit_mb:50});
  if(opts.method==='PATCH'){
   const body=JSON.parse(opts.body);
   if(body.fix){
    fixAttempts++;
    if(scenario==='fix-failure')return new Response('{}',{status:500});
    if(scenario==='fix-abort')throw new DOMException('Import cancelled.','AbortError');
    if(scenario==='fix-conflict'&&fixAttempts<3)return new Response('{}',{status:409});
   }
   Object.assign(importEntry,body);return json(importEntry);
  }
  if(opts.method==='DELETE')return json({});
  throw Error('Unexpected import request '+url);
 };
 const queue=mountImports({canvas,kit:{},canEdit:()=>true,signal:life.signal,changed:async(entry,context)=>changes.push({entry,context})});
 const pending=queue.add(async()=>({files:[new File(['demo'],'door.glb')],job:'test/job ?#'}),{online:true,name:'Demo door',kind:'door',place});
 const settled=pending.then(value=>({value}),error=>({error}));
 await new Promise(r=>setTimeout(r,20));
 const card=document.body.querySelector('[data-online-import]');assert.ok(card);
 if(scenario==='cancel')await click(card.querySelector('[data-action="cancel-online-import"]'));
 else {
  if(scenario.startsWith('fix-'))await click(card.querySelector('[data-size-fix]'));
  await fire(card,'submit');
 }
 const result=await settled;
 if(['accepted','fix-conflict'].includes(scenario)){
  assert.equal(result.value.id,'import-real','add returns the accepted model');assert.equal(result.error,undefined);
  assert.equal(changes.length,1);assert.equal(changes[0].context.place,place);assert.equal(changes[0].context.online,true);
  if(scenario==='fix-conflict')assert.equal(fixAttempts,3,'size fix retries revision conflicts');
 } else if(scenario==='fix-failure'){
  assert.ok(result.error.message.includes('size fix could not be saved'));
  assert.equal(result.error.acceptedEntry.id,'import-real');assert.equal(changes[0].context.place,place);
 } else {
  assert.equal(result.error.name,'AbortError');assert.equal(result.error.acceptedEntry,undefined);
  assert.equal(changes.length,0,'cancel or abort never places');
 }
 if(scenario!=='cancel')assert.ok(!requests.some(([u,o])=>o.method==='DELETE'&&u.includes('/imports/')),'accepted model stays in Library');
 if(scenario==='cancel')assert.ok(requests.some(([u,o])=>o.method==='DELETE'&&u.endsWith('/online/jobs/test%2Fjob%20%3F%23')),'job cleanup encodes the job id');
 life.abort();
}
console.log('ok real editor import returns entry, forwards place, retries fix conflicts and preserves aborts');
'''

if __name__ == '__main__':
    for driver in (DRIVER, PLACEMENT, IMPORTS):
        code, output = run_node(driver, {'root': Path(__file__).resolve().parents[1].as_posix()})
        print(output, end='')
        if code != 0:
            sys.exit(code if code is not None else 1)
