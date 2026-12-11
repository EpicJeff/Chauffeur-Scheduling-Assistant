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

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': Path(__file__).resolve().parents[1].as_posix()})
    print(output, end='')
    sys.exit(code if code is not None else 1)
